"""A quest stage's zone is not necessarily its reward's location."""
from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.search_projection import structured_fact_for_evidence
from elden_rag.domain.acquisition import quest_reward_region_conflict, sanitize_acquisition_dict
from elden_rag.interfaces.seo_pages import _render_acquisition_section
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


CRAB = "er:goods:820"
STONE = "er:goods:10168"
ZONE = "湖之利耶尼亚"
REGIONAL = CatalogQuery(regions=["Liurnia"], acquisition_types=["quest_reward"])
QUEST = CatalogQuery(acquisition_types=["quest_reward"])
REQUEST = SearchRequest(ZONE + "支线奖励", filters=StructuredFilters(region=ZONE, acquisition_type="quest_reward"))


@pytest.fixture
def stage_reward():
    config = Path(__file__).resolve().parents[3] / "config/quest_sources.json"
    sources = json.loads(config.read_text(encoding="utf-8"))["import_sources"]
    refs = [{"kind": "fact", "source_id": name, "revision": sources[key]["revision"]}
            for name, key in (("er_quest_tracker", "er_quest_tracker"), ("questpath_lang_zh_cn", "questpath_lang"),
                              ("questpath_lang_en", "questpath_lang"))]
    return {
        "build_id": "test", "acquisition_id": "er:quest-acquisition:boggart.s3.6cb2867ee6e9",
        "entity_id": CRAB, "acquisition_type": "quest_reward", "region": ZONE, "location": None,
        "source_entity_id": "er:npc:133100", "earliest_stage": "er:quest:boggart:stage:s3",
        "verification_status": "pending_region", "source_refs": refs,
    }


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("conflict", [True, False])
def test_same_region_decision_in_details_search_and_static_reading(stage_reward, conflict):
    row = dict(stage_reward, evidence_type="acquisition")
    row["source_refs"].append({"kind": "fact", "source_id": "p9_full_mapping", "revision": "v1"})
    if not conflict:
        row["verification_status"] = "verified"
    svc = EntryDetailService(SimpleNamespace(repository=SimpleNamespace(public_only=False, build_id="test")))
    record = svc.project_acquisition(row).model_dump(mode="json")
    expected = None if conflict else ZONE
    assert record["region"] == expected
    for source in (row, dict(row, payload={"region": ZONE, "earliest_stage": row["earliest_stage"]})):
        fact = structured_fact_for_evidence(source)
        assert fact.get("region") == expected and fact["earliest_stage"] == row["earliest_stage"]
    assert row["region"] == ZONE
    for lang, label in (("zh", "支线获取线索"), ("en", "Quest clue")):
        rendered = _render_acquisition_section({"records": [record]}, lang, dataset_id="eldenring")
        assert label in rendered
        assert (ZONE in rendered) is not conflict
        assert "er:quest" not in rendered


@pytest.mark.synthetic_contract
def test_conflict_requires_complete_reviewed_stage_and_source_evidence(stage_reward):
    row = dict(stage_reward, region_zh=ZONE)
    assert quest_reward_region_conflict(row)
    cleaned = sanitize_acquisition_dict(row)
    assert cleaned["region"] is cleaned["region_zh"] is None
    assert cleaned["earliest_stage"] == row["earliest_stage"]
    assert cleaned["source_entity_id"] == row["source_entity_id"]
    assert row["region"] == ZONE
    route = RouteQuery.from_request(REQUEST, {})
    assert not route.metadata_matches(row)
    assert not route.matches(row)
    assert RouteQuery.from_request(SearchRequest("支线奖励"), {"method": "quest_reward"}).matches(row)
    refs = row["source_refs"]
    for update in (
        {"acquisition_id": "independent"}, {"entity_id": STONE}, {"source_entity_id": "other"},
        {"earliest_stage": "er:quest:boggart:stage:s2"}, {"verification_status": "verified"},
        {"location": "Ruin"}, {"location_zh": "遗迹"}, {"source_refs": None},
        {"source_refs": refs[:-1]}, {"source_refs": [*refs, dict(refs[0], source_id="new_survey")]},
        {"source_refs": [dict(refs[0], revision="new"), *refs[1:]]},
    ):
        supported = {**row, **update}
        assert not quest_reward_region_conflict(supported)
        assert sanitize_acquisition_dict(supported)["region"] == ZONE
    projected = {k: v for k, v in row.items() if k != "verification_status"}
    assert route.matches(projected)


class _Repository:
    build_id = "test"
    public_only = False

    def __init__(self, path, *rows):
        self.database_path = path / "test.sqlite3"
        self.rows = rows

    def iter_entities(self):
        for eid in dict.fromkeys(r["entity_id"] for r in self.rows):
            yield {"entity_id": eid, "entity_type": "item", "is_dlc": False, "name_zh": eid,
                   "identity_id": CRAB if eid == "variant" else eid, "identity_primary": eid != "variant"}

    def iter_alias_records(self):
        return iter(())

    iter_facts = iter_stats = iter_alias_records

    def iter_acquisitions(self):
        return iter(self.rows)

    def iter_retrieval_acquisitions(self):
        for row in self.rows:
            yield {key: value for key, value in row.items() if key != "source_refs"}

    def acquisitions_for_entities(self, members):
        return {eid: [row for row in self.rows if row["entity_id"] == eid] for eid in members}


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("prepared", [False, True])
def test_stale_postings_cannot_override_full_rows_or_remove_another_method(tmp_path, stage_reward, prepared):
    repo = _Repository(
        tmp_path, stage_reward, dict(stage_reward, acquisition_id="chest", acquisition_type="chest"),
        dict(stage_reward, acquisition_id="other", entity_id="other"),
    )
    if prepared:
        with closing(CatalogService(repo)) as catalog:
            catalog.write_projection()
        StructuredRetriever(repo).write_projection()
    with closing(CatalogService(repo)) as catalog:
        assert catalog.prepared is prepared
        assert catalog.db.execute("SELECT region FROM acquisition WHERE entity_id=? AND method='quest_reward'",
                                  (CRAB,)).fetchone()[0] == "Liurnia"
        assert catalog.eligible_entity_ids(REGIONAL) == {"other"}
        assert catalog.browse(REGIONAL)["total"] == 1
        assert catalog.browse(CatalogQuery(query=CRAB, regions=["Liurnia"], acquisition_types=["quest_reward"]))["total"] == 0
        assert catalog.eligible_entity_ids(QUEST) == {CRAB, "other"}
        assert catalog.eligible_entity_ids(CatalogQuery(regions=["Liurnia"])) == {CRAB, "other"}
        assert catalog.eligible_entity_ids(CatalogQuery(regions=["Liurnia"], acquisition_types=["chest"])) == {CRAB}
        assert catalog.browse(CatalogQuery(query=CRAB, acquisition_types=["quest_reward"]))["facets"]["regions"] == []
    channel = StructuredRetriever(repo)
    assert channel.prepared is prepared
    assert channel._acquisitions[0]["region"] == ZONE
    route = RouteQuery.from_request(REQUEST, {})
    assert channel.matching_acquisition_ids(REQUEST, route.metadata_matches) == {"other": {"other"}}
    assert RouteMatches.find(route, REQUEST, channel).by_owner == {"other": ("other",)}
    assert {r.entity_id for r in channel.retrieve(REQUEST, association_only=True)} == {"other"}
    method = RouteQuery.from_request(SearchRequest("支线奖励"), {"method": "quest_reward"})
    assert RouteMatches.find(method, REQUEST, channel).by_owner[CRAB] == (stage_reward["acquisition_id"],)


@pytest.mark.synthetic_contract
@pytest.mark.parametrize(("update", "has_region"), [
    ({}, False), ({"verification_status": "verified"}, True), ({"location": "A real place"}, True),
])
def test_compact_rows_missing_review_metadata_use_the_original_evidence(tmp_path, stage_reward, update, has_region):
    class Compact(_Repository):
        def iter_retrieval_acquisitions(self):
            yield {key: stage_reward[key] for key in ("entity_id", "acquisition_id", "acquisition_type", "region")}

    repo = Compact(tmp_path, {**stage_reward, **update})
    expected = {CRAB} if has_region else set()
    with closing(CatalogService(repo)) as catalog:
        assert catalog.eligible_entity_ids(REGIONAL) == expected
    channel = StructuredRetriever(repo)
    route = RouteQuery.from_request(REQUEST, {})
    assert channel.matching_acquisition_ids(REQUEST, route.metadata_matches).keys() == expected
    assert RouteMatches.find(route, REQUEST, channel).by_owner.keys() == expected


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("owner", [CRAB, "variant"])
def test_independent_quest_evidence_for_the_article_survives(tmp_path, stage_reward, owner):
    repo = _Repository(tmp_path, stage_reward, dict(stage_reward, entity_id=owner, acquisition_id="independent"))
    with closing(CatalogService(repo)) as catalog:
        assert catalog.eligible_entity_ids(REGIONAL) == {CRAB, owner}
        assert catalog.browse(REGIONAL)["total"] == 1
    route = RouteQuery.from_request(REQUEST, {})
    assert RouteMatches.find(route, REQUEST, StructuredRetriever(repo)).by_owner == {owner: ("independent",)}


@pytest.mark.private_current
def test_current_vanilla_conflicts_are_limited_to_the_two_reviewed_stages():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("Set ELDEN_RAG_MAP_TEST_ROOT to the vanilla release containing rag and detail")
    unaffected = {"er:goods:830", "er:goods:204000"}
    reviewed = {CRAB, STONE}
    with closing(DetailReadOnlyRepository.open_current(Path(root) / "detail")) as repo, closing(CatalogService(repo)) as catalog:
        rows = repo.acquisitions_for_entities(sorted(reviewed | unaffected))
        conflicts = [row["entity_id"] for batch in rows.values() for row in batch if quest_reward_region_conflict(row)]
        assert sorted(conflicts) == sorted(reviewed)
        assert reviewed | unaffected <= catalog.eligible_entity_ids(QUEST)
        assert catalog.eligible_entity_ids(REGIONAL) & (reviewed | unaffected) == unaffected
        regions = catalog.browse(CatalogQuery(exact_names=[catalog.article_names[STONE]]))["facets"]["regions"]
        assert regions and "Liurnia" not in {item["value"] for item in regions}
    with closing(ReadOnlyRepository.open_current(Path(root) / "rag")) as repo:
        channel = StructuredRetriever(repo)
        route = RouteQuery.from_request(REQUEST, {})
        owners = RouteMatches.find(route, REQUEST, channel).by_owner
        assert owners.keys() & (reviewed | unaffected) == unaffected
        hits = {r.entity_id for r in channel.retrieve(REQUEST, association_only=True)}
        assert hits & (reviewed | unaffected) == unaffected

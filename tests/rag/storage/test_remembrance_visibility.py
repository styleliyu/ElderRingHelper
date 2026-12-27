"""Runtime exchange visibility must not rewrite audit records or shared projections."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.structured import StructuredRetriever
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage import relation_reads
from elden_rag.storage.relation_reads import RemembranceOffers


pytestmark = pytest.mark.synthetic_contract
ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "tests/fixtures/synthetic_release/release-manifest.json"
METHOD = "remembrance_exchange"
HIDDEN, VISIBLE = "demo:weapon:ember-blade", "demo:shield:tide-shield"


def test_release_check_requires_pinned_original_and_matching_search_baseline():
    pins = json.loads((ROOT / "config/rag/catalog-release.json").read_bytes())["player-v5"]
    rag, detail = pins["eldenring"]["rag"], pins["eldenring"]["detail"]
    repo = SimpleNamespace(
        build_id=rag[0], manifest={"database_sha256": rag[1]},
        public_only=False, is_mod_guide=False, verified_database_identity=(1, 2, 3, 4),
    )
    assert relation_reads._current_original(repo)
    for key, value in (("_overlay_mode", True), ("is_mod_guide", True), ("verified_database_identity", None),
                       ("public_only", True), ("build_id", "historic")):
        changed = SimpleNamespace(**(vars(repo) | {key: value}))
        assert not relation_reads._current_original(changed)
    for ds in ("convergence", "the-hollow-throne"):
        repo.build_id, repo.manifest["database_sha256"] = pins[ds]["rag"]
        assert not relation_reads._current_original(repo)
    repo.build_id = detail[0]
    repo.manifest = dict(database_sha256=detail[1], options={"detail_game_version": "1.17.1"},
                         rag_baseline=dict(build_id=rag[0], database_sha256=rag[1]))
    assert relation_reads._current_original(repo)
    repo.manifest["rag_baseline"]["database_sha256"] = "b" * 64
    assert not relation_reads._current_original(repo)


def test_forward_and_both_reverse_paths_share_offers_and_preserve_raw_rows(monkeypatch):
    from elden_rag.storage import topic_remembrances

    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE acquisitions(
            build_id, acquisition_id, entity_id, acquisition_type, requirements_json,
            prerequisites_json DEFAULT '[]', source_tags_json DEFAULT '[]', source_refs_json DEFAULT '[]'
        )""")
        material = json.dumps([dict(entity_id="material", quantity=1)])
        db.executemany("INSERT INTO acquisitions VALUES (?,?,?,?,?,'[]','[]','[]')", [
            ("test", "excluded", HIDDEN, METHOD, material), ("test", "visible", VISIBLE, METHOD, material),
            ("test", "elsewhere", HIDDEN, "pickup", "[]"), ("old", "stale", HIDDEN, METHOD, material),
        ])
        db.execute("PRAGMA query_only=ON")
        repo = object.__new__(ReadOnlyRepository)
        repo._connection, repo._overlay_mode, repo.public_only = db, False, False
        repo._current_manifest = {"active_build_id": "test"}
        checked = []

        def visible(row):
            assert row["requirements"][0]["entity_id"] == "material"
            checked.append(row["acquisition_id"])
            return row["acquisition_id"] == "visible"

        monkeypatch.setattr(relation_reads, "_current_original", lambda candidate: candidate is repo)
        monkeypatch.setattr(topic_remembrances, "is_remembrance_exchange", visible)
        forward = repo.acquisitions_for_entities([HIDDEN, VISIBLE])
        assert [r["acquisition_id"] for r in forward[HIDDEN]] == ["elsewhere"]
        assert repo.remembrance_rewards("material") == forward[VISIBLE]
        assert repo.remembrance_rewards("material", use_legacy_sql=True) == forward[VISIBLE]
        assert sorted(checked) == ["excluded", "visible"]
        assert len(list(repo.iter_acquisitions())) == 3


def test_unrelated_release_keeps_its_evidence_and_explicit_exclusions_do_not_escape():
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        key = next(repo.iter_acquisitions())["acquisition_id"]
        assert repo.exchange_offers is None and not repo.excluded_acquisition_ids
        assert repo.get_evidence(key) == repo.get_evidence_many([key])[key]
        repo.exchange_offers = RemembranceOffers(frozenset({key}), frozenset())
        assert repo.get_evidence(key) is None and not repo.get_evidence_many([key])
        assert next(repo.iter_acquisitions())["acquisition_id"] == key


@pytest.mark.parametrize("prepared", [False, True])
def test_structured_matching_and_catalog_facets_use_the_same_approved_rows(tmp_path, monkeypatch, prepared):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        original = next(repo.iter_acquisitions())
        rows = [
            dict(original, acquisition_id=aid, entity_id=owner, acquisition_type=method, region="Limgrave")
            for aid, owner, method in (
                ("excluded", HIDDEN, METHOD), ("visible", VISIBLE, METHOD), ("elsewhere", HIDDEN, "pickup"),
            )
        ]
        monkeypatch.setattr(repo, "iter_retrieval_acquisitions", lambda: iter(rows))
        monkeypatch.setattr(repo, "database_path", tmp_path / "knowledge.sqlite3")
        if prepared:
            with closing(CatalogService(repo)) as catalog:
                assert catalog.browse(CatalogQuery(acquisition_types=[METHOD]))["total"] == 2
                catalog.write_projection()
            StructuredRetriever(repo).write_projection()
        repo.exchange_offers = RemembranceOffers(frozenset({"excluded"}), frozenset({(VISIBLE, "Limgrave")}))
        with closing(CatalogService(repo)) as catalog:
            assert catalog.prepared is prepared
            query = CatalogQuery(acquisition_types=[METHOD], regions=["Limgrave"])
            assert catalog.eligible_entity_ids(query) == {VISIBLE}
            assert [item["id"] for item in catalog.browse(query)["items"]] == [VISIBLE]
            assert catalog.browse(CatalogQuery(acquisition_types=[METHOD, "pickup"]))["total"] == 2
            facets = catalog.facets_for_query(CatalogQuery(), base_entity_ids=catalog._all_entity_ids)
            assert next(x["count"] for x in facets["acquisition_types"] if x["value"] == METHOD) == 1
        channel = StructuredRetriever(repo)
        assert channel.prepared is prepared
        request = SearchRequest(METHOD, filters=StructuredFilters(acquisition_type=METHOD))
        assert channel.matching_acquisition_ids(request, lambda row: row["acquisition_type"] == METHOD) == {
            VISIBLE: {"visible"},
        }
        for association in (True, False):
            hits = channel.retrieve(request, association_only=association)
            assert [hit.entity_id for hit in hits] == [VISIBLE]
        assert {r["acquisition_id"] for r in channel._acquisitions} == {"excluded", "visible", "elsewhere"}

"""A disputed landmark does not invalidate the rest of a recorded item route."""
from __future__ import annotations

from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path

import pytest

from elden_rag.application.acquisition_search import RouteMatches, _verified_routes
from elden_rag.application.catalog import CatalogService
from elden_rag.application.entry_detail_service import EntryDetailService
from elden_rag.application.map_routes import MapQuery, MapReader
from elden_rag.application.search_projection import structured_fact_for_evidence
from elden_rag.application.search_service import SearchService
from elden_rag.domain import acquisition
from elden_rag.retrieval import structured
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.detail_repository import DetailReadOnlyRepository


FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
_DUNGEON_LINKS = {
    "7770681": "er:place:30000",
    "7770682": "er:place:30010",
    "7770684": "er:place:30110",
    "7770685": "er:place:30040",
    "7770686": "er:place:30200",
}


@pytest.fixture
def disputed(tmp_path, monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        repo.database_path = tmp_path / "knowledge.sqlite3"
        row = dict(next(repo.iter_acquisitions()), location="Lost Ruins", region="Limgrave",
                   acquisition_type="pickup")
        owner = row["entity_id"]
        independent = dict(row, acquisition_id="demo:other", location="North Gate")
        keys = next(repo.iter_retrieval_acquisitions()).keys()
        postings = [{key: item[key] for key in keys} for item in (row, independent)]
        monkeypatch.setattr(acquisition, "_LANDMARK_BUILDS", (repo.build_id,))
        monkeypatch.setattr(acquisition, "_LANDMARK_CONFLICTS", {
            (owner, row["source_record_id"]): acquisition._landmark_fingerprint(row),
        })
        monkeypatch.setattr(structured, "DISPUTED_PLACE_MEMBERS", {owner})
        monkeypatch.setattr(repo, "iter_retrieval_acquisitions", lambda: iter(postings))
        monkeypatch.setattr(repo, "acquisitions_for_entities", lambda ids: {owner: (row, independent)})
        yield repo, row, postings


@pytest.mark.synthetic_contract
def test_only_the_complete_same_edition_record_loses_its_location(disputed):
    _, row, postings = disputed
    localized = dict(row, location_zh="遗迹", region_zh="宁姆格福")
    clean = acquisition.sanitize_acquisition_dict(localized)
    assert clean["location"] is clean["location_zh"] is None
    assert clean["region"] == "Limgrave" and clean["region_zh"] == "宁姆格福"
    assert clean["source_refs"] == row["source_refs"]
    assert localized["location"] == "Lost Ruins" and localized["location_zh"] == "遗迹"
    assert acquisition.disputed_acquisition_field(postings[0]) is None
    for change in (
        {"build_id": "different"}, {"entity_id": "other"}, {"member_id": "other"},
        {"region": "another"}, {"location": "North Gate"}, {"source_flag_id": "other"},
        {"local_param_row_id": "111000"}, {"acquisition_id": "other"}, {"source_record_id": "other"},
        {"acquisition_type": "chest"}, {"verification_status": "revised"}, {"source_refs": None},
        {"source_refs": [dict(row["source_refs"][0], revision="later")]},
    ):
        revised = {**localized, **change}
        assert acquisition.disputed_acquisition_field(revised) is None
        assert acquisition.sanitize_acquisition_dict(revised)["location"] == revised["location"]


@pytest.mark.synthetic_contract
@pytest.mark.parametrize("prepared", [False, True])
def test_filtering_removes_only_the_disputed_posting(disputed, prepared):
    repo, row, postings = disputed
    if prepared:
        structured.StructuredRetriever(repo).write_projection()
    channel = structured.StructuredRetriever(repo)
    assert channel.prepared is prepared
    request = SearchRequest("Lost Ruins", filters=StructuredFilters(location="Lost Ruins"))
    for association in (False, True):
        assert channel.retrieve(request, association_only=association) == ()
    assert not channel.acquisition_keyword_matches(request, ("宁姆格福", "lost", "遗迹"))
    region = replace(request, filters=StructuredFilters(region="Limgrave"))
    ids = RouteMatches.find(RouteQuery.from_request(region, {}), region, channel).by_owner
    assert set(ids[row["entity_id"]]) == {row["acquisition_id"], "demo:other"}
    gate = replace(request, filters=StructuredFilters(location="North Gate"))
    assert RouteMatches.find(RouteQuery.from_request(gate, {}), gate, channel).by_owner == {
        row["entity_id"]: ("demo:other",),
    }
    assert channel._acquisitions[0]["location"] == postings[0]["location"] == "Lost Ruins"


@pytest.mark.synthetic_contract
def test_independent_correction_of_a_compact_row_takes_precedence(disputed):
    repo, _, postings = disputed
    postings[0]["location"] = "Updated Gate"
    channel = structured.StructuredRetriever(repo)
    assert channel._acquisition_rows()[0]["location"] == "Updated Gate"


@pytest.fixture(scope="module")
def vanilla_root():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("Set ELDEN_RAG_MAP_TEST_ROOT to the vanilla release containing rag and detail")
    return Path(root)


@pytest.mark.private_current
def test_current_landmark_disputes_preserve_region_and_route_identity(vanilla_root):
    expected = {"7770574", "7770602", "7773743", "7773758", "7773755", *_DUNGEON_LINKS}
    with (closing(ReadOnlyRepository.open_current(vanilla_root / "rag")) as search,
          closing(DetailReadOnlyRepository.open_current(vanilla_root / "detail")) as detail,
          closing(SearchService(search, quest_projection_repository=detail)) as finder,
          closing(SearchService(detail, defer_retrieval=True)) as lookup,
          closing(CatalogService(detail)) as catalog):
        reader = MapReader()
        service = EntryDetailService(lookup)
        channel = finder.retrievers["structured"]

        def routes(**filters):
            return reader.read(catalog, detail, dataset_id="eldenring", permitted=True, query=MapQuery(**filters),
                               places=False, limit=10, cursor=None)

        def conflicts(repo):
            rows = [row for row in repo.iter_acquisitions()
                    if acquisition.disputed_acquisition_field(row) == "location"]
            assert len(rows) == len(expected) and {row["source_record_id"] for row in rows} == expected
            return {row["acquisition_id"]: row for row in rows}

        assert routes().total == 8120
        disputed_rows = conflicts(detail)
        assert disputed_rows.keys() == conflicts(search).keys()
        for aid, row in disputed_rows.items():
            member = row["entity_id"]
            location, region = row["location"], row["region"]
            landmark = location.rsplit(" - ", 1)[-1].split(" ", 1)[-1]
            if row["source_record_id"] == "7773755":
                assert location == f"{region} :: {catalog.article_names_en[member]}"
                landmark = location
            raw = search.get_evidence(aid)
            entry = service.get_detail(catalog.article_for_member(member))
            section, = (s for s in entry.sections if s.kind == "acquisition")
            record, = (r for r in section.data.records if r.acquisition_id == aid)
            assert record.region == region and record.source_refs
            assert record.location is record.location_zh is None
            assert location not in entry.model_dump_json()
            entity = {"entity_id": member, "name_en": catalog.article_names_en[member]}
            assert not _verified_routes([row], entity, detail.build_id)
            for source in (raw, dict(raw, payload={"region": region, "location": location, "location_zh": "test"})):
                fact = structured_fact_for_evidence(source)
                assert fact["region"] == region and "location" not in fact and "location_zh" not in fact
            request = SearchRequest(catalog.article_names[member], allowed_entity_ids=frozenset({member}),
                                    filters=StructuredFilters(region=region, location=landmark))
            rule = RouteQuery.from_request(request, {})
            assert not rule.metadata_matches(raw) and not rule.matches(raw)
            assert not channel.matching_acquisition_ids(request, rule.metadata_matches)
            assert not RouteMatches.find(rule, request, channel).by_owner
            assert finder.search(request).status == "no_results"
            regional = replace(request, filters=StructuredFilters(region=region))
            query = RouteQuery.from_request(regional, {})
            assert aid in RouteMatches.find(query, regional, channel).by_owner[member]
            result = finder.search(regional)
            assert result.ordered_result_ids == [member]
            evidence, = (e for g in result.groups for hit in g.results for e in hit.evidence if e.evidence_id == aid)
            assert evidence.structured_fact["region"] == region and evidence.source_refs
            assert location not in result.model_dump_json()
            route, = routes(acquisition_id=aid).items
            assert route.route_id == filter_hash(("map-routes-v1", "eldenring", detail.build_id,
                                                  detail.manifest["database_sha256"], "acquisition", aid))
            assert route.member_id == member and route.method == row["acquisition_type"]
            assert route.region_status == "derived" and route.precision == "region"
            assert route.location is route.location_zh is None
            assert routes(route_id=route.route_id, region=region).items == (route,)
            assert routes(entity_id=member, location=landmark).total == 0
            assert routes(acquisition_id=aid, q=landmark).total == 0
            assert row["location"] == raw["location"] == location
            if place := _DUNGEON_LINKS.get(row["source_record_id"]):
                link, = routes(entity_id=member, place_id=place).items
                assert (link.source_kind, link.evidence_scope, link.precision) == ("place_link", "article", "place")
                assert link.acquisition_id is link.member_id is None
                assert link.route_id != route.route_id and route.place_id is None
                for owner, target, relation in ((member, place, "location"), (place, member, "item")):
                    geography, = (s for s in service.get_detail(owner).sections if s.kind == "geography")
                    assert any(edge.entity_id == target and edge.relation == relation
                               for edge in geography.data.links)


@pytest.mark.private_current
def test_current_unresolved_and_independent_landmarks_remain_available(vanilla_root):
    controls = {
        "7770027",  # No unique scene.
        "7770580",  # Several placements share one flag.
        "7770683",  # Two graces share a name.
        "7772955",  # The nearest grace is on an adjacent tile.
        "7773728",  # The named place agrees with the item's area.
        "7774308",  # Independent pickup on the same member as 7770684.
    }
    with (closing(ReadOnlyRepository.open_current(vanilla_root / "rag")) as search,
          closing(DetailReadOnlyRepository.open_current(vanilla_root / "detail")) as detail,
          closing(SearchService(detail, defer_retrieval=True)) as lookup,
          closing(CatalogService(detail)) as catalog):
        reader, service = MapReader(), EntryDetailService(lookup)
        channel = structured.StructuredRetriever(search)
        rows = [r for r in detail.iter_acquisitions() if r["source_record_id"] in controls]
        assert len(rows) == len(controls) and {row["source_record_id"] for row in rows} == controls
        for row in rows:
            aid, member = row["acquisition_id"], row["entity_id"]
            raw = search.get_evidence(aid)
            assert acquisition.disputed_acquisition_field(row) is None
            assert structured_fact_for_evidence(raw)["location"] == row["location"]
            record = service.project_acquisition(row)
            assert record.location == row["location"] and record.region == row["region"]
            landmark = row["location"].rsplit(" - ", 1)[-1].split(" ", 1)[-1]
            article = catalog.article_for_member(member)
            request = SearchRequest(catalog.article_names[article], allowed_entity_ids=frozenset({member}),
                                    filters=StructuredFilters(location=landmark))
            rule = RouteQuery.from_request(request, {})
            assert aid in RouteMatches.find(rule, request, channel).by_owner[member]
            route, = reader.read(catalog, detail, dataset_id="eldenring", permitted=True, places=False,
                                 query=MapQuery(acquisition_id=aid, q=landmark), limit=10, cursor=None).items
            assert route.member_id == member and route.entity_id == article
            assert route.precision == "text" and route.location and route.location_zh

        for repo in (search, detail):
            shared = [r for r in repo.acquisitions_for_entities(["er:goods:8913"])["er:goods:8913"]
                      if r["source_flag_id"] == "400106"]
            assert len(shared) == 2
            assert {r["local_param_row_id"]: acquisition.disputed_acquisition_field(r) for r in shared} == {
                "101060": "location", "111000": None,
            }

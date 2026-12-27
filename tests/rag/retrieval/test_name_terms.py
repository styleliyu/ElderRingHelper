"""Separate title fragments and acquisition region constraints in the actual search pipeline."""
from __future__ import annotations

from contextlib import closing
import os
from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import ExactRetriever, SearchRequest
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.fusion import fuse_candidates
from elden_rag.retrieval.name_terms import regional_title, title_matches
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.local_repairs import LocalRepairPair, use_repairs


_FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
_BLADE = "demo:weapon:ember-blade"
_STAG = "demo:creature:glass-stag"


@pytest.fixture
def weapon(monkeypatch):
    with ReadOnlyRepository.open_manifest(_FIXTURE) as repo:
        original = next(repo.iter_acquisitions())
        rows = [
            {**original, "acquisition_id": "local", "region": "Limgrave", "acquisition_type": "pickup"},
            {**original, "acquisition_id": "far", "region": "Liurnia", "acquisition_type": "merchant"},
        ]
        monkeypatch.setattr(repo, "iter_retrieval_acquisitions", lambda: iter(rows))
        monkeypatch.setattr(repo, "acquisitions_for_entities", lambda ids: {_BLADE: tuple(rows)} if _BLADE in ids else {})
        previous = repo.get_evidence_many

        def evidence(ids):
            ids = tuple(ids)
            result = previous(ids)
            result.update({row["acquisition_id"]: dict(row, evidence_type="acquisition")
                           for row in rows if row["acquisition_id"] in ids})
            return result

        monkeypatch.setattr(repo, "get_evidence_many", evidence)
        with closing(SearchService(repo)) as service:
            yield service, rows


@pytest.mark.parametrize("query,expected", [
    ("焰 短 刃", _BLADE), ("焰 刃", _BLADE), ("短 刃 焰", _BLADE), ("ＢＬＡＤＥ  Emberstar", _BLADE),
    ("Stag Glass", _STAG), ("Glass Stag", _STAG),
])
def test_one_formal_title_beats_full_coverage_body_text_without_claiming_equality(query, expected):
    with ReadOnlyRepository.open_manifest(_FIXTURE) as repo:
        request = SearchRequest(query, require_all_terms=True)
        candidate, = ExactRetriever(repo).retrieve(request)
        assert candidate.entity_id == expected
        assert candidate.diagnostics["primary_name_match_kind"] == "contains"
        assert candidate.diagnostics["all_terms"] and candidate.diagnostics["matched_terms"] == tuple(request.query.split())
        body = Candidate("body", "bm25", ("all_terms",), 10000, ("body-text",), repo.build_id,
                         diagnostics={"all_terms": True, "matched_terms": tuple(request.query.split())})
        ranked = fuse_candidates((body, candidate), query=request.query, query_terms=request.query.split())
        assert ranked.candidates[0].entity_id == expected and not ranked.candidates[0].features.exact_match


@pytest.mark.parametrize("query", [
    "焰 刃 未知", "焰星 星", "焰 焰", "焰 star", "焰 blade", "Ember Blade", "Star Blade", "Glass Tag", "Blade +2",
])
def test_no_fragment_candidate_from_word_tails_overlap_mixed_titles_or_missing_terms(query):
    with ReadOnlyRepository.open_manifest(_FIXTURE) as repo:
        request = SearchRequest(query)
        assert not title_matches(request, repo.find_name_contains, tuple(request.query.split()))


def test_cannot_mix_form_members_or_read_outside_the_scope_of_the_current_repository():
    entities = [
        {"entity_id": key, "name_en": title, "name_zh": "合成", "entity_type": kind,
         "is_dlc": dlc, "identity_id": "same", "form_id": key}
        for key, title, kind, dlc in (
            ("one", "Pearl", "weapon", 0), ("two", "Chisel", "weapon", 0),
            ("wrong-type", "Chisel of Pearl", "talisman", 0), ("dlc", "Pearl Chisel", "weapon", 1),
            ("other", "Chisel of Pearl", "weapon", 0),
        )
    ]

    def finder(text, **kwargs):
        assert text == "chisel" and kwargs["content_scope"] == "base"
        assert kwargs["entity_types"] == ("weapon",) and kwargs["allowed_entity_ids"] == allowed
        return tuple({"entity_id": e["entity_id"], "entity": e} for e in entities)

    allowed = frozenset({"one", "two", "wrong-type", "dlc"})
    request = SearchRequest("Pearl Chisel", entity_types=("weapon",), content_scope="base", allowed_entity_ids=allowed)
    assert not title_matches(request, finder, ("pearl", "chisel"))


def test_region_inside_a_formal_name_does_not_prove_an_acquisition_filter():
    entity = {"entity_id": "one", "entity_type": "weapon", "is_dlc": 0, "name_en": "Chisel of Limgrave's Moon"}

    def finder(text, **kwargs):
        return ({"entity_id": "one", "entity": entity},)

    assert regional_title(SearchRequest("Limgrave Chisel Moon"), finder) is None
    assert regional_title(SearchRequest("Limgrave Caelid Chisel Moon"), finder) is None


@pytest.mark.parametrize("query,region,expected", [
    ("宁姆格福 焰 短 刃", "limgrave", "local"), ("焰 短刃 宁姆格福", "limgrave", "local"),
    ("焰 宁姆格福 短刃", "limgrave", "local"), ("宁姆格福 焰星短刃", "limgrave", "local"),
    ("Limgrave blade Emberstar", "limgrave", "local"), ("Emberstar Blade Liurnia of the Lakes", "liurnia", "far"),
])
@pytest.mark.parametrize("strict", [False, True])
def test_sourced_region_and_name_use_only_the_matching_acquisition_row(weapon, query, region, expected, strict):
    service, _ = weapon
    response = service.search(SearchRequest(query, require_all_terms=strict))
    assert response.ordered_result_ids == [_BLADE]
    assert response.query_conditions["route"] == {"region": region}
    assert [e.evidence_id for g in response.groups for row in g.results for e in row.evidence
            if e.evidence_type == "acquisition"] == [expected]


@pytest.mark.parametrize("invalid", [
    {"build_id": "another-build"}, {"entity_id": _STAG}, {"source_refs": []}, {"region": "Caelid"},
])
def test_title_cannot_bypass_missing_or_misbound_acquisition_evidence(weapon, invalid):
    service, rows = weapon
    rows[0].update(invalid)
    result = service.search(SearchRequest("宁姆格福 焰 短刃"))
    assert not result.total and not result.weak_total


def test_region_name_does_not_override_explicit_filters_or_establish_place_from_a_different_row(weapon):
    service, _ = weapon
    query = "宁姆格福 焰 短刃"
    wrong = service.search(SearchRequest(query, filters={"region": "Liurnia"}))
    assert wrong.status == "ambiguous" and not wrong.total
    for filters in ({"acquisition_type": "merchant"}, {"location": "nonexistent"}):
        assert not service.search(SearchRequest(query, filters=filters)).total
    assert not service.search(SearchRequest(query, allowed_entity_ids=frozenset())).total
    assert not service.search(SearchRequest(query, content_scope="dlc")).total
    assert not service.search(SearchRequest(query, entity_types=("shield",))).total
    assert not service.search(SearchRequest("焰 短刃", filters={"region": "Caelid"})).total
    assert service.search(SearchRequest("焰 短刃", filters={"region": "Limgrave"})).ordered_result_ids == [_BLADE]
    for options in ({"automatic_conditions": False}, {"ignored_conditions": ("route:region",)}):
        plan = service.planner.plan(SearchRequest(query, **options))
        assert "regional_title" not in plan.matched_rules


@pytest.mark.private_current
def test_current_original_words_and_regions_with_quest_projections():
    root = os.environ.get("ELDEN_RAG_MAP_TEST_ROOT")
    if not root:
        pytest.skip("requires the current local vanilla rag/detail parent")
    with (
        ReadOnlyRepository.open_current(Path(root) / "rag") as repo,
        DetailReadOnlyRepository.open_current(Path(root) / "detail") as detail,
        closing(SearchService(repo, quest_projection_repository=detail, quest_enabled=True,
                              quest_search_enabled=True)) as service,
    ):
        service.serving_dataset_id = "eldenring"
        for query, target in (
            ("夜 火 剑", "er:weapon:2140000"), ("night flame sword", "er:weapon:2140000"),
            ("宁姆格福 黄金树 恩惠", "er:accessory:1040"), ("Limgrave Erdtree Favor", "er:accessory:1040"),
            ("Erdtree’s Favor Limgrave", "er:accessory:1040"),
        ):
            for strict in (False, True):
                result = service.search(SearchRequest(query, limit_per_group=20, require_all_terms=strict))
                assert result.ordered_result_ids[0] == target
                if result.query_conditions.get("route"):
                    assert result.ordered_result_ids == [target]
                    assert any(e.evidence_type == "acquisition" for g in result.groups for row in g.results
                               for e in row.evidence)
        assert not service.search(SearchRequest("盖利德 夜 火 剑")).total
        pair = LocalRepairPair(repo, detail)
        for query, target in (
            ("亚坛高原 玛雷家 行刑剑", "er:weapon:3150000"),
            ("亚坛高原 奥陶琵斯 大剑", "er:weapon:3060000"),
        ):
            request = SearchRequest(query, require_all_terms=True)
            assert not service.search(request).total
            with use_repairs((repo, pair), (detail, pair)):
                result = service.search(request)
                assert result.ordered_result_ids == [target]
                ids = [e.evidence_id for g in result.groups for row in g.results for e in row.evidence
                       if e.evidence_type == "acquisition"]
                assert len(ids) == 1 and repo.get_evidence(ids[0])["entity_id"] == target
            assert not service.search(request).total

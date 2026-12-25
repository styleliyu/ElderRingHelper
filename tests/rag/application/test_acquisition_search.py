from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import SearchRequest
from elden_rag.retrieval.evidence_hydrator import EvidenceContract
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.storage import ReadOnlyRepository


FIXTURE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
WEAPON = "demo:weapon:ember-blade"


@pytest.fixture
def merchant(monkeypatch):
    with ReadOnlyRepository.open_manifest(FIXTURE) as repo:
        source = next(repo.iter_acquisitions())

        def route(key, method, region, runes=None, requirement=None, **extra):
            return {
                **source, "acquisition_id": key, "acquisition_type": method, "region": region,
                "requirements": [{"currency": "runes", "quantity": runes}] if runes is not None else [],
                "prerequisites": [{"summary_zh": requirement}] if requirement else [], **extra,
            }

        paths = [
            route("far", "merchant", "Caelid", 40, "完成祭坛巡礼"),
            route("drop", "enemy_drop", "Limgrave", None, "完成祭坛巡礼"),
            route("local", "merchant", "Limgrave", 410, "点燃烛台"),
            route("empty", "merchant", None, 0, "完成祭坛巡礼"),
            route("unpriced", "merchant", "Liurnia", requirements=[
                {"currency": "runes"}, {"currency": "token", "quantity": 1},
            ]),
            route("unsigned", "merchant", "Limgrave", 10, source_refs=[]),
            route("wrongbuild", "merchant", "Limgrave", 10, build_id="other"),
            route("technical", "merchant", "Altus", 10, "解锁事件旗标 12345678"),
            route("dlc", "merchant", "Scadu Altus", 1),
        ]
        monkeypatch.setattr(repo, "iter_retrieval_acquisitions", lambda: iter(paths))
        monkeypatch.setattr(repo, "acquisitions_for_entities", lambda ids: {WEAPON: tuple(paths)} if WEAPON in ids else {})
        previous = repo.get_evidence_many

        def evidence(ids):
            loaded = previous(ids)
            loaded.update({r["acquisition_id"]: dict(r, evidence_type="acquisition") for r in paths
                           if r["acquisition_id"] in ids})
            return loaded

        monkeypatch.setattr(repo, "get_evidence_many", evidence)
        yield SearchService(repo)


def _acquisition_ids(result):
    return [entry.evidence_id for group in result.groups for item in group.results
            for entry in item.evidence if entry.evidence_type == "acquisition"]


@pytest.mark.parametrize("query", [
    "宁姆格福商人出售且售价不超过410卢恩的武器",
    "weapons sold in Limgrave for under 411 runes",
    "在宁姆格福商人处能买到的武器，前置条件为「点燃烛台」",
    'weapons sold in Limgrave that require "点燃烛台"',
])
def test_all_acquisition_requirements_hold_for_the_same_owned_path(merchant, query):
    result = merchant.search(SearchRequest(query))
    assert result.total == 1
    assert _acquisition_ids(result) == ["local"]
    assert result.query_conditions["route"]["method"] == "merchant"


@pytest.mark.parametrize("query", [
    "在宁姆格福商人处能买到的武器，售价低于410卢恩",
    "宁姆格福商人出售的武器，前置为「完成祭坛巡礼」",
    'weapons sold in Limgrave that require "完成祭坛巡礼"',
    "weapons sold in Liurnia for under 20 runes",
    "weapons from merchants in Altus Plateau for under 10 runes",
    "亚坛高原商人出售且有前置说明的武器",
])
def test_missing_unowned_or_mixed_routes_do_not_support_a_result(merchant, query):
    response = merchant.search(SearchRequest(query))
    assert response.status == "no_results"
    assert not response.total and not response.weak_total


def test_catalogue_scope_is_intersected_with_spoken_route_not_an_independent_owner(merchant):
    request = "售价不超过100卢恩的武器"
    assert not merchant.search(SearchRequest(request, catalog_regions=("Limgrave",))).total
    assert _acquisition_ids(merchant.search(SearchRequest(
        request, catalog_regions=("盖利德",), catalog_acquisition_types=("merchant",),
    ))) == ["far"]
    assert merchant.search(SearchRequest(request, catalog_acquisition_types=("enemy_drop",))).status == "ambiguous"
    conflict = SearchRequest("宁姆格福商人出售的武器", filters={"region": "Caelid"})
    assert merchant.search(conflict).status == "ambiguous"
    assert merchant.search(SearchRequest(request, allowed_entity_ids=frozenset())).total == 0


def test_explicit_route_filters_keep_an_exact_named_item_and_a_single_matching_path(merchant):
    exact = SearchRequest("Ember Blade", filters={"region": "宁姆格福", "acquisition_type": "merchant"})
    assert _acquisition_ids(merchant.search(exact)) == ["local"]
    assert not merchant.search(SearchRequest("Ember Blade", filters={"region": "Liurnia",
                                                                   "acquisition_type": "enemy_drop"})).total


def test_removing_one_unmet_condition_does_not_remove_the_other_restrictions(merchant):
    query = "宁姆格福商人出售，售价低于300卢恩的武器"
    assert not merchant.search(SearchRequest(query)).total
    relaxed = merchant.search(SearchRequest(query, ignored_conditions=("route:price",)))
    assert _acquisition_ids(relaxed) == ["local"]


def test_hydration_does_not_reattach_other_paths_or_override_the_evidence_contract(merchant):
    config = replace(HybridConfig.from_toml(Path("config/rag/hybrid-serving.toml")),
                     enabled=True, evidence_hydration=True)
    service = SearchService(merchant.repository, hybrid_engine=HybridEngine(config))
    request = SearchRequest("weapons sold in Limgrave for under 500 runes")
    response = service.search(request, evidence_contract=EvidenceContract("acquisition", ("acquisition",)))
    assert _acquisition_ids(response) == ["local"]
    restricted = service.search(request, evidence_contract=EvidenceContract("detail", ("description",)))
    assert not _acquisition_ids(restricted)
    need_two = EvidenceContract("acquisition", ("acquisition",), minimum_evidence_count=2)
    assert not service.search(request, evidence_contract=need_two).total


def test_verified_acquisition_rows_are_reused_only_within_the_matching_request(merchant, monkeypatch):
    repo = merchant.repository
    previous = repo.get_evidence_many
    calls = []

    def record(ids):
        calls.extend(ids)
        return previous(ids)

    monkeypatch.setattr(repo, "get_evidence_many", record)
    local = SearchRequest("宁姆格福商人出售的武器")
    far = SearchRequest("盖利德商人出售的武器")
    assert _acquisition_ids(merchant.search(local)) == ["local"]
    assert _acquisition_ids(merchant.search(far)) == ["far"]
    assert not calls
    merchant.reuse_hydrated_evidence = False
    assert _acquisition_ids(merchant.search(local)) == ["local"]
    assert calls == ["local"]

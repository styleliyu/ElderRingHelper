"""Guide text can answer prose queries but cannot certify equipment comparisons."""

from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.application.guide_conditions import guide_search_request
from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.storage import ReadOnlyRepository


@pytest.fixture
def guide():
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repo:
        repo.is_mod_guide = True
        with SearchService(repo) as service:
            yield service


@pytest.mark.parametrize("query", [
    "重量小于五的武器", "长刀 重量低于5", "武器出血60以上", "力量需求小于25",
    "Giant-Crusher weight < 5", "FP cost below 15", "weapons weighing less than 4",
])
def test_guide_numeric_queries_explain_why_text_matches_do_not_prove_compliance(guide, query):
    result = guide.search(SearchRequest(query))
    assert result.status == "ambiguous" and not result.groups and not result.weak_results
    assert "数值表" in result.query_conditions["issues"][0]
    assert "per-item stats" in result.query_conditions["issues_en"][0]
    condition = next(c for c in result.query_conditions["applied"] if c["id"].startswith("condition:"))
    retry = guide.search(SearchRequest(query, ignored_conditions=(condition["id"],)))
    assert not retry.query_conditions.get("issues")
    text = guide.search(SearchRequest(query, automatic_conditions=False))
    assert not text.query_conditions.get("issues")


@pytest.mark.parametrize("query", ["武器+12", "焰星短刃+12", "满强化的刀", "S faith scaling weapons"])
def test_guide_upgrade_queries_never_derive_levels_from_prose(guide, query):
    result = guide.search(SearchRequest(query))
    assert result.status == "ambiguous" and not result.groups and not result.weak_results
    assert "no verified upgrade data" in result.query_conditions["issues_en"][0]


@pytest.mark.parametrize("constraint", [
    {"filters": StructuredFilters(stat_field="weight", stat_max=5)},
    {"numeric_conditions": (NumericPredicate("weight", "lt", 5),)},
    {"condition_branches": ((NumericPredicate("weight", "lt", 5),),)},
])
def test_manual_guide_constraint_survives_disabling_inference(guide, constraint):
    result = guide.search(SearchRequest("焰星短刃", automatic_conditions=False, **constraint))
    assert result.status == "ambiguous"
    assert "per-item stats" in result.query_conditions["issues_en"][0]
    assert not result.groups and not result.weak_results


@pytest.mark.parametrize("query", [
    "v1.7.3 的装备改动", "第二阶段", "如何触发出血", "武器出血", "背包容量提升20%",
    "level 60 unlocks", "Version 2.5", "20% more damage", "three changes to bleed",
])
def test_guide_patch_versions_requirements_and_effects_still_search_as_text(query):
    assert guide_search_request(SearchRequest(query)).automatic_conditions is False


@pytest.mark.parametrize("query", ["只看本体的武器", "非DLC的武器", "DLC-only weapons"])
def test_explicit_scope_restrictions_are_not_ordinary_guide_prose(guide, query):
    request = SearchRequest(query, supports_content_scope=False)
    result = guide.search(request)
    assert not result.groups and "cannot reliably" in result.query_conditions["issues_en"][0]
    for retry in ({"ignored_conditions": ("scope",)}, {"automatic_conditions": False}):
        plain = guide.search(SearchRequest(query, supports_content_scope=False, **retry))
        assert not plain.query_conditions.get("issues")
    prose = guide.search(SearchRequest("DLC changes", supports_content_scope=False))
    assert not prose.query_conditions.get("issues")

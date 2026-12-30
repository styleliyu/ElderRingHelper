"""Guide text can answer prose queries but cannot certify equipment comparisons."""

from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.application.guide_conditions import guide_search_request
from elden_rag.answering import AnswerService, FakeProvider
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


@pytest.mark.parametrize("query", [
    "不带出血的武器", "禁止有出血的直剑", "武器，排除已知出血", "武器，没有中毒和冻伤",
    "不要智信需求的武器", "不需要智力或信仰的直剑", "不带出血的盾牌", "weapons without bleed",
])
@pytest.mark.parametrize("has_numeric_facts", [False, True])
def test_guide_text_cannot_replace_a_zero_condition_written_without_digits(guide, query, has_numeric_facts):
    if has_numeric_facts:
        guide.guide_numeric_filter = lambda conditions, kinds: None
    result = guide.search(SearchRequest(query))
    assert result.status == "ambiguous" and not result.groups and not result.weak_results
    assert result.query_conditions["branches"] and result.query_conditions["issues_en"]
    answer = AnswerService(FakeProvider(), search_service=guide).answer_from_search_response(result)
    assert answer.status == "insufficient_evidence" and not answer.generation_diagnostics["provider_invoked"]
    ignored = tuple(c["id"] for c in result.query_conditions["applied"] if c["id"].startswith("condition:"))
    for options in ({"ignored_conditions": ignored}, {"automatic_conditions": False}):
        retry = guide.search(SearchRequest(query, **options))
        assert not retry.query_conditions.get("issues") and not retry.query_conditions.get("branches")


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


@pytest.mark.parametrize("query", [
    "焰星短刃不消耗专注值吗", "焰星短刃耗蓝低于十二吗", "焰星短刃的战技耗蓝吗",
    "焰星短刃伤害提升20%吗", "焰星短刃提升攻击力两成吗", "焰星短刃的力量需求是多少",
    "焰星短刃满级什么补正", "Emberstar Blade 满级伤害多少", "焰星短刃售价是多少",
    "焰星短刃要多少力量", "焰星短刃二十四点灵巧够吗", "焰星短刃要几秒冷却",
    "Does Emberstar Blade require 14 dexterity?", "How much STR is needed for Emberstar Blade?",
    "How much does Emberstar Blade weigh?", "Does Emberstar Blade deal twenty percent more damage?",
    "Does Emberstar Blade cost twenty runes?", "Does Emberstar Blade need any FP?",
    "Is Emberstar Blade free to cast?", "How long does Emberstar Blade last?",
])
def test_named_guide_value_questions_retain_the_entry_with_a_bilingual_caveat(guide, query):
    result = guide.search(SearchRequest(query))
    assert result.status == "ok" and result.total == 1
    entry, = result.groups[0].results
    assert entry.entity_id == "demo:weapon:ember-blade"
    assert not entry.matching_configurations
    conditions = result.query_conditions
    assert not conditions["issues"] and not conditions["branches"]
    assert len(conditions["notices"]) == len(conditions["notices_en"]) == 1
    assert "核对" in conditions["notices"][0] and "指南" in conditions["notices"][0]
    assert "guide" in conditions["notices_en"][0] and "check" in conditions["notices_en"][0]


@pytest.mark.parametrize("query", [
    "焰星短刃", "焰星", "Emberstar Blade", "焰星短刃怎么获得", "焰星短刃的战技是什么", "焰星短刃有什么用",
    "焰星短刃v2.1有改动吗", "焰星短刃在2.0版伤害改了吗", "满级角色如何使用焰星短刃", "焰星短刃会有多重攻击吗",
    "焰星短刃适合力量流派吗", "焰星短刃是消耗品吗", "What type of damage does Emberstar Blade do?",
    "Does Emberstar Blade do fire damage?", "What is the skill of Emberstar Blade?",
    "有哪些能提高20%伤害的短刀", "How much does Unlisted Foil weigh?",
])
def test_lookup_prose_patch_numbers_and_missing_guide_entries_do_not_claim_a_stat_check(guide, query):
    conditions = guide.search(SearchRequest(query)).query_conditions
    assert not conditions.get("notices") and not conditions.get("notices_en")


def test_guide_caveat_respects_retractions_and_active_equipment_filters(guide):
    query = "焰星短刃伤害提升20%吗"
    result = guide.search(SearchRequest(query))
    assert result.query_conditions["question"]["kind"] == "subject"
    for options in ({"ignored_conditions": ("question",)}, {"allowed_entity_ids": frozenset()}):
        retry = guide.search(SearchRequest(query, **options))
        assert not retry.query_conditions.get("notices")
    blocked = guide.search(SearchRequest("焰星短刃重量低于5吗"))
    assert blocked.status == "ambiguous" and "数值表" in blocked.query_conditions["issues"][0]
    assert not blocked.query_conditions["notices"]
    retry = guide.search(SearchRequest("焰星短刃重量低于5吗", ignored_conditions=("condition:1",)))
    assert not retry.query_conditions["issues"] and not retry.query_conditions["notices"]


def test_game_entries_do_not_inherit_guide_caveats():
    fixture = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(fixture) as repo, SearchService(repo) as service:
        result = service.search(SearchRequest("How much does Emberstar Blade weigh?"))
    assert result.status == "ok" and result.query_conditions["question"]["kind"] == "subject"
    assert not result.query_conditions.get("notices")

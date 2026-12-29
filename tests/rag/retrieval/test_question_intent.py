"""Contrastive examples for player goals, independent of the channel plan."""
from __future__ import annotations

import pytest

from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


@pytest.fixture()
def planner() -> QueryPlanner:
    return QueryPlanner(mention_resolver=MentionResolver(entities={
        key: dict(entity_id=key, entity_type=kind, name_zh=zh, name_en=en)
        for key, kind, zh, en in [
            ("claymore", "weapon", "苍岩大剑", "Azure Claymore"),
            ("fang", "weapon", "灰牙短刀", "Cinder Fang"),
            ("ash", "ash_of_war", "崩山斩", "Mountain Cleave"),
            ("ring", "talisman", "力量的传说", "Tale of Strength"),
            ("name", "item", "哪里有光", "Where Is Light"),
            ("lord", "boss", "月下之王", "Lord of the Moon"),
        ]
    }))


@pytest.mark.parametrize(("query", "goals"), [
    ("苍岩大剑", ["lookup"]),
    ("打开苍岩大剑的词条", ["lookup"]),
    ("哪里有光", ["lookup"]),
    ("Where Is Light", ["lookup"]),
    ("力量的传说在哪拿", ["acquisition"]),
    ("Where do I get Azure Claymore?", ["acquisition"]),
    ("苍岩大剑的力量要求多少", ["detail"]),
    ("苍岩大剑的战技是什么", ["detail"]),
    ("苍岩大剑重量", ["detail"]),
    ("苍岩大剑 的 重量。", ["detail"]),
    ("苍岩大剑：重量", ["detail"]),
    ("苍岩大剑，重量", ["detail"]),
    ("苍岩大剑和灰牙短刀重量对比", ["relation"]),
    ("苍岩大剑重量低于8", ["filter"]),
    ("How much strength does Azure Claymore require?", ["detail"]),
    ("力量需求不超过20的大剑", ["filter"]),
    ("苍岩大剑需要的力量低于20吗", ["filter"]),
    ("Which greatswords can use Mountain Cleave?", ["filter"]),
    ("哪些大剑能装崩山斩", ["filter"]),
    ("火焰过后留下蓝色细雨的那把剑叫什么", ["description"]),
    ("找像扇子一样的大剑，重量低于10", ["description", "filter"]),
    ("苍岩大剑和灰牙短刀有什么区别", ["relation"]),
    ("Is Cinder Fang related to Lord of the Moon?", ["relation"]),
    ("刚才那个怎么拿", ["clarify"]),
    ("If she left already, did I ruin his quest?", ["clarify"]),
    ("进门要把他先打败吗，我没见过他", ["clarify"]),
    ("Show me entries about blind travellers who followed a trail", ["description"]),
    ("I want weapons with S scaling in faith", ["filter"]),
    ("Is 20 enough?", ["clarify"]),
    ("重量不要超过……", ["clarify"]),
    ("帮我把苍岩大剑写进游戏背包", ["unsupported"]),
])
def test_question_goals_preserve_the_direction_of_the_request(planner, query, goals):
    plan = planner.plan(query)
    assert plan.diagnostics["intent_analysis"]["goals"] == goals


@pytest.mark.parametrize(("query", "subjects"), [
    ("苍岩大剑在哪里，灰牙短刀要多少灵巧？", [[0], [1]]),
    ("苍岩大剑在哪里， 要多少灵巧？", [[0], [0]]),
    ("Where is Azure Claymore and how heavy is it?", [[0], [0]]),
    ("苍岩大剑在哪里；  灰牙短刀的战技是什么？", [[0], [1]]),
    ("苍岩大剑在哪里，还有 灰牙短刀的战技是什么？", [[0], [1]]),
])
def test_independent_questions_reuse_only_an_unambiguous_subject(planner, query, subjects):
    plan = planner.plan(query)
    parsed = plan.diagnostics["intent_analysis"]
    assert parsed["goals"] == ["acquisition", "detail"]
    assert [p["subjects"] for p in parsed["parts"]] == subjects
    for part in parsed["parts"]:
        start, end = part["span"]
        assert 0 <= start < end <= len(plan.normalized_query)


def test_comparison_does_not_bind_a_pronoun_to_the_last_entity(planner):
    parsed = planner.plan("苍岩大剑和灰牙短刀的区别，还有它在哪？").diagnostics["intent_analysis"]
    assert parsed["parts"][0]["subjects"] == [0, 1]
    assert parsed["parts"][-1]["subjects"] == []
    assert "clarify" in parsed["goals"]


def test_many_numeric_bounds_stay_on_one_equipment_profile(planner):
    plan = planner.plan("重量小于10且力量需求不超过20的大剑")
    assert plan.diagnostics["intent_analysis"]["goals"] == ["filter"]
    assert len(plan.diagnostics["query_conditions"]["branches"][0]) == 2


def test_explicit_manual_limits_are_retained(planner):
    filters = StructuredFilters(stat_field="weight", stat_max=5)
    plan = planner.plan(SearchRequest("苍岩大剑的重量多少", filters=filters, entity_types=("weapon",)))
    assert plan.request.filters.stat_max == 5
    assert plan.request.entity_types == ("weapon",)

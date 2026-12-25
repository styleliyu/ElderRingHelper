"""A scope modifier changes the whole search or asks for clarification."""
from __future__ import annotations

import pytest

from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


@pytest.mark.parametrize(("prefix", "scope"), [
    ("非DLC", "base"), ("排除 DLC 的", "base"), ("不含黄金树幽影的", "base"),
    ("不要dlc的", "base"), ("只看原版", "base"), ("仅限本体，", "base"),
    ("不是DLC而是本体，", "base"), ("本体以外的", "dlc"), ("不要本体的", "dlc"),
    ("仅看黄金树幽影里的", "dlc"), ("非原版", "dlc"),
    ("本体和DLC都行，", "all"), ("DLC 或者本体均可，", "all"),
    ("本体、黄金树幽影都可以，", "all"), ("包括DLC在内的", "all"),
])
def test_scope_does_not_invert_or_take_over_a_weight_limit(prefix, scope):
    plan = QueryPlanner().plan(prefix + "防具重量小于4")
    conditions = plan.diagnostics["query_conditions"]
    assert plan.content_scope == plan.request.content_scope == scope
    assert plan.entity_types == ("armor",)
    assert not conditions["issues"] and not conditions["disjunction"]
    assert conditions["branches"] == [[{"field": "weight", "operator": "lt", "value": 4.0, "upper": None}]]
    chips = [item for item in conditions["applied"] if item["id"] == "scope"]
    assert len(chips) == (scope != "all")
    if chips:
        assert chips[0]["label_en"] == ("Base game" if scope == "base" else "DLC")


@pytest.mark.parametrize(("query", "scope"), [
    ("non-DLC weapons with weight below 8", "base"),
    ("Base-game only weapons under 8 weight", "base"),
    ("weapons under 8 weight excluding the DLC", "base"),
    ("weapons under 8 weight not from the DLC", "base"),
    ("weapons under 8 weight without DLC", "base"),
    ("weapons under 8 weight outside the base game", "dlc"),
    ("DLC-only weapons under 8 weight", "dlc"),
    ("weapons under 8 weight from the base game or DLC", "all"),
    ("weapons under 8 weight including DLC", "all"),
])
def test_english_scope_with_equipment(query, scope):
    plan = QueryPlanner().plan(query)
    conditions = plan.diagnostics["query_conditions"]
    assert plan.content_scope == scope
    assert plan.entity_types == ("weapon",)
    assert not conditions["issues"] and not conditions["disjunction"]
    assert len(conditions["branches"]) == 1
    assert conditions["branches"][0][0]["field"] == "weight"


@pytest.mark.parametrize("query", [
    "只看本体，限定DLC，防具重量小于4", "不要本体，也不要DLC，重量小于3的防具",
    "本体重量小于4的防具或DLC重量小于7的防具",
    "base game only, DLC only weapons under 8 weight",
    "weapons with weight under 3 in the base game or weight under 7 in the DLC",
])
def test_conflicting_or_branch_specific_scopes_are_not_arbitrarily_chosen(query):
    plan = QueryPlanner().plan(query)
    conditions = plan.diagnostics["query_conditions"]
    assert plan.content_scope == "all"
    assert any("DLC" in issue for issue in conditions["issues"])
    assert any("DLC" in issue for issue in conditions["issues_en"])


def test_manual_scope_stays_authoritative_and_disabling_an_exclusion_keeps_the_number():
    planner = QueryPlanner()
    query = "排除DLC的武器，重量小于6"
    conflict = planner.plan(SearchRequest(query, content_scope="dlc"))
    assert conflict.content_scope == "dlc"
    assert "冲突" in conflict.diagnostics["query_conditions"]["issues"][0]
    undone = planner.plan(SearchRequest(query, ignored_conditions=("scope",)))
    conditions = undone.diagnostics["query_conditions"]
    assert undone.content_scope == "all" and not conditions["issues"]
    assert conditions["branches"][0][0]["value"] == 6
    assert all(item["id"] != "scope" for item in conditions["applied"])
    manual = planner.plan(SearchRequest("本体或DLC都行，重量小于6的武器", content_scope="dlc"))
    assert manual.content_scope == "dlc" and not manual.diagnostics["query_conditions"]["issues"]


@pytest.mark.parametrize("query", ["wildlcard", "our ADLC weapon", "base attack power", "dlcish"])
def test_only_full_english_scope_tokens_are_filters(query):
    assert QueryPlanner().plan(query).content_scope == "all"


def test_complete_title_and_quotation_do_not_create_an_implied_scope():
    data = {"er:weapon:1": {"entity_id": "er:weapon:1", "entity_type": "weapon", "name_zh": "原版测试剑"}}
    planner = QueryPlanner(mention_resolver=MentionResolver(entities=data))
    assert planner.plan("原版测试剑").content_scope == "all"
    assert planner.plan("重量小于6的武器，前置条件为「进入DLC」").content_scope == "all"

"""Independent development probes for typed sentence structure and configuration binding."""
from __future__ import annotations

import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


def _structured(request):
    plan = QueryPlanner().plan(request)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"], parsed
    assert only_condition_target(parsed["description"]), parsed
    assert plan.intent_name == "structured_filter"
    return plan, parsed


@pytest.mark.parametrize("query", [
    "寒冷质变强化到十五级，灵巧需要不超过二十四点的刺剑",
    "寒冷 质变 强化 + 15 级 的 刺剑，灵巧 需求 不高于 24 点",
    "找一把刺剑，质变为寒冷，强化等级：十五，灵巧要求 24 点以内",
    "寒冷质变+15的刺剑，需要二十四点以下灵巧",
    "Cold-infused thrusting swords upgraded to level 15 with dex requirements of 24 points or less",
    "Thrusting swords with cold affinity at +15 that need at most 24 points of dexterity",
    "Show me +15 cold infused thrusting swords requiring 24 dex or less",
])
def test_configuration_and_requirement_follow_terms_in_either_order(query):
    plan, parsed = _structured(query)
    assert plan.entity_types == ("weapon",)
    assert parsed["weapon_types"] == [15]
    assert parsed["equipment"] == {"affinity": "cold", "upgrade_level": 15}
    assert parsed["branches"] == [[NumericPredicate("requirements.dexterity", "between", -1e308, 24).as_dict()]]


@pytest.mark.parametrize(("query", "field", "low", "high", "category"), [
    ("法杖，智力需求在二十点到三十点之间", "requirements.intelligence", 20, 30, [57]),
    ("法杖，所需智力介于20 点和三十点之间", "requirements.intelligence", 20, 30, [57]),
    ("Glintstone staves requiring between 20 and 30 points of INT", "requirements.intelligence", 20, 30, [57]),
    ("出血积累值在 40 到 55 点之间的双头剑", "status_buildup.bleed", 40, 55, [14]),
    ("Twinblades with blood loss buildup between 40 and 55 points", "status_buildup.bleed", 40, 55, [14]),
    ("找消耗不超过 19 点专注值的祷告", "fp_cost", -1e308, 19, []),
    ("消耗十九点以下FP的祷告", "fp_cost", -1e308, 19, []),
    ("Incantations that cost at most 19 points of FP", "fp_cost", -1e308, 19, []),
    ("重量不超过 7.25 个单位的重刺剑", "weight", -1e308, 7.25, [16]),
    ("Heavy thrusting swords weighing up to 7.25 units", "weight", -1e308, 7.25, [16]),
])
def test_surface_units_do_not_change_comparison_semantics(query, field, low, high, category):
    _, parsed = _structured(query)
    assert parsed["weapon_types"] == category
    assert parsed["branches"] == [[NumericPredicate(field, "between", low, high).as_dict()]]


@pytest.mark.parametrize(("query", "category"), [
    ("+18轻大剑，灵巧需求小于20", 93),
    ("强化 + 18 级的轻大剑，灵巧需求小于20", 93),
    ("+18 light greatswords requiring under 20 dex", 93),
    ("Light great swords at +18 with dex below 20", 93),
])
def test_upgrade_shorthand_is_anchored_to_the_requested_equipment_class(query, category):
    _, parsed = _structured(query)
    assert parsed["equipment"] == {"upgrade_level": 18}
    assert parsed["weapon_types"] == [category]
    assert parsed["branches"] == [[NumericPredicate("requirements.dexterity", "lt", 20).as_dict()]]


@pytest.mark.parametrize("query", [
    "短剑，重量低于5，或者力量小于17且灵巧小于12",
    "Daggers with weight < 5, or STR < 17 and DEX < 12",
    "重量低于5或者力量小于17并且灵巧小于12的短剑",
    "Daggers weighing under 5 or requiring under 17 STR and under 12 DEX",
])
def test_mixed_grouping_keeps_visible_alternatives_and_respects_cancellation(query):
    _, parsed = _structured(query)
    assert parsed["weapon_types"] == [1]
    choices = {choice["id"]: choice["label"] for choice in parsed["choices"]}
    assert set(choices) == {"group:and_first", "group:or_first"}
    assert parsed["interpretation"] == choices["group:and_first"]
    weight = NumericPredicate("weight", "lt", 5).as_dict()
    strength = NumericPredicate("requirements.strength", "lt", 17).as_dict()
    dexterity = NumericPredicate("requirements.dexterity", "lt", 12).as_dict()
    assert parsed["branches"] == [[weight], [strength, dexterity]]
    _, alternate = _structured(SearchRequest(query, ignored_conditions=("group:or_first",)))
    assert alternate["interpretation"] == choices["group:or_first"]
    assert alternate["branches"] == [[weight, dexterity], [strength, dexterity]]
    _, reduced = _structured(SearchRequest(query, ignored_conditions=(parsed["applied"][2]["id"],)))
    assert not reduced["choices"] and not reduced["issues"]
    assert reduced["branches"] == [[weight], [strength]]


@pytest.mark.parametrize("query", [
    "短剑，(重量低于5或者力量小于17)且灵巧小于12",
    "Daggers with (weight under 5 or strength < 17) and dexterity < 12",
    "短剑，重量低于5或者力量小于17，且灵巧小于12",
])
def test_explicit_sentence_boundary_or_parentheses_scope_the_alternatives(query):
    _, parsed = _structured(query)
    assert not parsed["choices"]
    assert parsed["weapon_types"] == [1]
    assert [[p["field"] for p in branch] for branch in parsed["branches"]] == [
        ["weight", "requirements.dexterity"], ["requirements.strength", "requirements.dexterity"],
    ]


@pytest.mark.parametrize("query", [
    "短剑或直剑，重量不超过五",
    "重量不超过五的短剑、直剑",
    "重量不超过五的短剑或者直剑",
    "Daggers or straight swords weighing at most 5",
    "List daggers and straight swords with weight no higher than 5",
])
def test_explicit_class_list_is_a_union_not_a_numeric_disjunction(query):
    plan, parsed = _structured(SearchRequest(query, manual_weapon_types=(3,)))
    assert plan.entity_types == ("weapon",)
    assert parsed["weapon_types"] == [1, 3]
    assert not parsed["disjunction"] and len(parsed["branches"]) == 1
    assert plan.request.manual_weapon_types == (3,)
    assert [chip["id"] for chip in parsed["applied"]].count("type") == 1
    _, revoked = _structured(SearchRequest(query, ignored_conditions=("type",)))
    assert not revoked["weapon_types"] and not revoked["entity_types"]


@pytest.mark.parametrize("query", ["直剑", "straight swords", "Show me straight swords"])
def test_explicit_numeric_selection_can_supply_the_filter_for_a_bare_class(query):
    manual = NumericPredicate("weight", "lt", 1.8)
    plan, parsed = _structured(SearchRequest(query, numeric_conditions=(manual,)))
    assert parsed["weapon_types"] == [3] and not parsed["branches"]
    assert plan.request.numeric_conditions == (manual,)
    assert plan.entity_types == ("weapon",)


@pytest.mark.parametrize("query", [
    "力量需求不足12%的直剑", "直剑，重量小于3公斤", "Daggers weighing under 3 kg",
    "强化到十二或十四级的直剑", "直剑，强化等级至少13", "短剑，重量低于6或寒冷质变",
    "short swords with weight under 4 or unknown damage", "直剑，重量小于3或灵巧小于十二或",
])
def test_unrepresentable_units_ranges_or_unbound_alternatives_require_clarification(query):
    assert parse_conditions(query).issues


@pytest.mark.parametrize("query", [
    "护符 +2", "Smithing Stone +1", "强化一击", "获得 +8 点力量的护符", "gain +5 strength on a dagger",
    "Ancient Lance +5", "防止出血的道具",
])
def test_positive_bonus_and_literal_name_are_not_equipment_selectors(query):
    parsed = parse_conditions(query)
    assert not parsed.equipment and not parsed.branches


def test_manual_filter_does_not_break_protected_single_name_or_opt_out():
    resolver = MentionResolver(entities={
        "a": {"entity_id": "a", "name_en": "Straight Sword", "entity_type": "weapon"},
    })
    planner = QueryPlanner(mention_resolver=resolver)
    chosen = (NumericPredicate("weight", "gt", 3),)
    exact = planner.plan(SearchRequest("Straight Sword", numeric_conditions=chosen))
    assert exact.entity_anchor_ids == ("a",)
    assert not exact.diagnostics["query_conditions"]["applied"]
    plural = planner.plan(SearchRequest("Straight swords", numeric_conditions=chosen))
    assert not plural.entity_anchor_ids
    assert plural.diagnostics["query_conditions"]["weapon_types"] == [3]
    literal = planner.plan(SearchRequest("Straight swords", numeric_conditions=chosen, automatic_conditions=False))
    assert not literal.diagnostics["query_conditions"]["applied"]
    assert literal.request.numeric_conditions == chosen


@pytest.mark.parametrize(("spoken", "manual", "expected"), [
    ("共享数值", "default_pve", "shared"), ("PvE", "default_pve", "pve"),
    ("默认数值", "shared", "shared"), ("默认 PvE", "pve", "pve"),
    ("PvP", "any", "pvp"), ("PvP", "pvp", "pvp"),
])
def test_overlapping_stat_contexts_narrow_without_conflicting(spoken, manual, expected):
    plan, _ = _structured(SearchRequest(f"{spoken}，出血积累低于25的短剑", stat_context=manual))
    assert plan.stat_context == plan.request.stat_context == expected


@pytest.mark.parametrize(("spoken", "manual"), [
    ("共享数值", "pve"), ("PvP", "default_pve"), ("默认数值", "pvp"),
])
def test_disjoint_stat_contexts_still_need_clarification(spoken, manual):
    request = SearchRequest(f"{spoken}，重量低于6的直剑", stat_context=manual)
    assert QueryPlanner().plan(request).diagnostics["query_conditions"]["issues"]
    unbound = SearchRequest(request.query, stat_context=manual, ignored_conditions=("context",))
    plan, _ = _structured(unbound)
    assert plan.stat_context == manual


@pytest.mark.parametrize("query", [
    "重量低于4的短剑或重量低于8的直剑",
    "Daggers with weight <3 or straight swords with weight <6",
    "普通质变+16且未强化的直剑", "未强化的双头剑+12，重量小于7", "+10 双头剑 自带出血",
    "Cold infused daggers +12, unupgraded",
])
def test_incompatible_configuration_or_branch_scoped_class_is_never_silently_relaxed(query):
    assert parse_conditions(query).issues


@pytest.mark.parametrize(("query", "fields"), [
    ("Daggers with weight < 4 bleed buildup > 15", ["weight", "status_buildup.bleed"]),
    ("Daggers with bleed buildup > 20 weight < 5", ["status_buildup.bleed", "weight"]),
    ("Daggers with strength >20 weight under 4", ["requirements.strength", "weight"]),
])
def test_an_adjacent_field_with_its_own_bound_does_not_steal_a_previous_comparison(query, fields):
    _, parsed = _structured(query)
    assert [[p["field"] for p in branch] for branch in parsed["branches"]] == [fields]

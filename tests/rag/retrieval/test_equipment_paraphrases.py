"""Equipment conditions stay tied to an explicit status, class and configuration."""
from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryPlanner
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions


@pytest.mark.parametrize(("query", "category", "field"), [
    ("Claws suitable for a sleep build", 37, "sleep"),
    ("Which crossbows work with a madness build?", 55, "madness"),
    ("Looking for daggers to use in a scarlet rot build", 1, "scarlet_rot"),
    ("适合玩催眠流的拳头", 35, "sleep"),
    ("玩癫狂流可以用什么大盾？", 69, "madness"),
    ("长弓，适合猩红腐败流", 51, "scarlet_rot"),
    ("哪些钩爪适合睡眠流派？", 37, "sleep"),
])
def test_build_paraphrases_require_measured_buildup(query, category, field):
    plan = QueryPlanner().plan(query)
    data = plan.diagnostics["query_conditions"]
    assert not data["issues"]
    assert data["weapon_types"] == [category]
    assert data["branches"] == [[{"field": f"status_buildup.{field}", "operator": "gt", "value": 0.0, "upper": None}]]
    assert data["notices"]
    assert only_condition_target(data["description"]), data
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize("query", [
    "Claws with sleep build-up over 22",
    "Claws with sleep build up greater than 22",
    "Claws that inflict more than 22 sleep buildup",
    "催眠累计多于二十二的钩爪",
])
def test_threshold_is_not_replaced_with_a_build_default(query):
    actual = parse_conditions(query)
    ref = parse_conditions("钩爪，催眠积累大于22")
    assert not actual.issues
    assert actual.branches == ref.branches
    assert actual.weapon_types == (37,)
    assert not actual.notices
    assert only_condition_target(actual.description)


@pytest.mark.parametrize("query", [
    "Crossbows with intrinsic madness buildup",
    "Crossbows that naturally inflict madness",
    "天生带有发狂积累的弩",
    "原生带有癫狂的弩",
])
def test_native_effect_requires_standard_and_zero(query):
    actual = parse_conditions(query)
    assert not actual.issues
    assert actual.equipment == {"affinity": "standard", "upgrade_level": 0}
    assert actual.weapon_types == (55,)
    assert actual.branches == parse_conditions("发狂积累大于0的弩").branches


@pytest.mark.parametrize("query", [
    "Claws without innate sleep buildup", "Claws without intrinsic sleep", "不自带催眠积累的钩爪",
])
def test_absent_at_base_is_not_absent_on_any_later_upgrade(query):
    actual = parse_conditions(query)
    assert not actual.issues
    assert actual.equipment == {"affinity": "standard", "upgrade_level": 0}
    assert actual.weapon_types == (37,)
    ((predicate,),) = actual.branches
    assert predicate.field == "status_buildup.sleep"
    assert predicate.matches({"status_buildup": {"sleep": 0}})
    assert not predicate.matches({"status_buildup": {}})
    assert not predicate.matches({"status_buildup": {"sleep": 3}})


@pytest.mark.parametrize("query", [
    "Longbows excluding madness buildup", "Longbows, exclude madness", "排除已知带发狂的长弓",
])
def test_explicit_exclusion_retains_unknown_configurations_but_warns(query):
    parsed = parse_conditions(query)
    assert not parsed.issues
    ((predicate,),) = parsed.branches
    assert predicate.field == "status_buildup.madness"
    assert predicate.matches({"status_buildup": {}})
    assert not predicate.matches({"status_buildup": {"madness": 3}})
    assert parsed.notices


@pytest.mark.parametrize("query", ["排除发狂的长弓", "不要带发狂的长弓", "长弓，发狂不要"])
def test_chinese_absence_requires_recorded_zero_buildup(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and not parsed.notices
    ((predicate,),) = parsed.branches
    assert predicate.field == "status_buildup.madness"
    assert predicate.matches({"status_buildup": {"madness": 0}})
    assert not predicate.matches({"status_buildup": {}})
    assert not predicate.matches({"status_buildup": {"madness": 3}})


@pytest.mark.parametrize("query", [
    "Claws infused with lightning and upgraded to +16 with weight under 3.75",
    "Lightning-infused claws at upgrade level 16, weight < 3.75",
    "雷电质变强化至16级且重量低于3.75的钩爪",
])
def test_explicit_infusion_and_upgrade_survive_combining_with_weight(query):
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.equipment == {"affinity": "lightning", "upgrade_level": 16}
    assert parsed.weapon_types == (37,)
    assert parsed.branches == parse_conditions("重量低于3.75的钩爪").branches
    assert only_condition_target(parsed.description)


@pytest.mark.parametrize("query", [
    "weapons against a sleep build", "防御发狂流的盾牌", "weapons without sleep resistance",
    "Claw of the Sleepwalker", "How do I resist scarlet rot buildup?", "sleep buildup on claws",
    "没有睡眠抗性的护符", "自带中毒抗性的盾牌",
])
def test_build_intent_is_not_inferred_from_a_counter_or_source_name(query):
    parsed = parse_conditions(query)
    assert not parsed.branches and not parsed.equipment


@pytest.mark.parametrize("query", [
    "claws with innate sleep and magic infusion", "未强化且强化至16级的钩爪",
    "incantations requiring over 20 faith or 15 strength", "claws that do not have sleep buildup over 22",
])
def test_incompatible_or_incomplete_constraints_request_clarification(query):
    assert parse_conditions(query).issues

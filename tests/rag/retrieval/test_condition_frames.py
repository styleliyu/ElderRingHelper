"""Filter-only wording must keep its constraints and any genuine description."""
from __future__ import annotations

import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


@pytest.mark.parametrize(("query", "category"), [
    ("麻烦帮忙找几把重量小于9的直剑吧", 3),
    ("请问有没有重量低于9的特大剑？", 7),
    ("帮我列几个重量不到九的直剑类武器", 3),
    ("重量低于九的直剑都有哪些呢", 3),
    ("请筛选出重量低于9的圣印记", 61),
    ("有哪些重量小于9的曲剑武器", 9),
    ("直剑类，重量小于9", 3),
    ("找重量<9的武器（直剑类）", 3),
    ("麻烦列一下 重量小于9 的 小盾牌", 65),
    ("小盾类 盾牌，重量低于9", 65),
    ("找把大曲剑吧，重量小于9", 11),
    ("请推荐三把重量低于9的直剑", 3),
    ("找找重量低于9的轻大剑", 93),
    ("找一把重量 < 9 的 特 大 剑", 7),
    ("Could you give me a few straight swords with a weight under 9?", 3),
    ("Please list three straight swords that weigh less than 9 units", 3),
    ("Are there any straight swords with a weight below 9?", 3),
    ("Do you have any daggers with weight under 9?", 1),
    ("How about a few daggers weighing under 9?", 1),
    ("Which straight swords are under 9 in weight?", 3),
])
def test_framing_is_not_a_corpus_keyword(query, category):
    plan = QueryPlanner().plan(query)
    data = plan.diagnostics["query_conditions"]
    assert not data["issues"], data
    assert only_condition_target(data["description"]), data["description"]
    assert data["weapon_types"] == [category]
    assert data["branches"] == [[NumericPredicate("weight", "lt", 9).as_dict()]]
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize(("query", "scope", "context"), [
    ("仅看本体，重量小于10的武器", "base", "any"),
    ("仅限原版，重量小于10的武器", "base", "any"),
    ("原版里有哪些重量不超过10的盾牌", "base", "any"),
    ("Base game small shields with weight under 3", "base", "any"),
    ("DLC weapons using shared stats with weight under 6", "dlc", "shared"),
    ("武器（PvP），重量不到5", "all", "pvp"),
])
def test_scope_frame_is_kept_as_metadata_not_descriptive_text(query, scope, context):
    plan = QueryPlanner().plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and parsed["branches"]
    assert (plan.content_scope, plan.stat_context) == (scope, context)
    assert only_condition_target(parsed["description"])
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize(("query", "operator"), [
    ("有没有自带出血的双头剑", "gt"),
    ("请问有没有天生带出血的双头剑？", "gt"),
    ("没有自带出血的双头剑", "eq"),
    ("有没有不自带出血的双头剑", "eq"),
    ("Are there twinblades with innate bleed buildup?", "gt"),
    ("Are there any twinblades without innate bleed buildup?", "eq"),
])
def test_yes_no_question_does_not_invert_innate_effects(query, operator):
    parsed = parse_conditions(query)
    assert parsed.branches == ((NumericPredicate("status_buildup.bleed", operator, 0),),)
    assert not parsed.issues and only_condition_target(parsed.description)
    assert parsed.equipment == {"affinity": "standard", "upgrade_level": 0}


@pytest.mark.parametrize("query", [
    "适合出血流，重量小于5的双头剑",
    "双头剑，重量小于5，适合走出血流派",
    "重量小于5的双头剑，适合出血流",
    "Twinblades suitable for a bleed build and weighing under 5",
])
def test_status_build_keeps_explicit_class_and_other_filters(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.weapon_types == (14,)
    assert not parsed.equipment
    assert only_condition_target(parsed.description)
    assert len(parsed.branches) == 1
    assert set(parsed.branches[0]) == {
        NumericPredicate("status_buildup.bleed", "gt", 0), NumericPredicate("weight", "lt", 5),
    }


@pytest.mark.parametrize("query", [
    "直剑，灵巧需求20点及以下", "灵巧需求要不超过20点的直剑",
    "直剑，灵巧需求二十点及以下",
    "Straight swords, requiring no more than 20 points of dexterity",
])
def test_comparison_particle_is_consumed_only_with_a_typed_attribute(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.weapon_types == (3,)
    assert only_condition_target(parsed.description)
    assert parsed.branches == ((NumericPredicate("requirements.dexterity", "between", -1e308, 20),),)


@pytest.mark.parametrize(("query", "expected"), [
    ("Straight swords +18 with weight below 5", {"upgrade_level": 18}),
    ("Which straight swords are +18 and require at most 15 dex?", {"upgrade_level": 18}),
    ("Any cold-affinity axes at upgrade level +12 with dex under 15?", {"affinity": "cold", "upgrade_level": 12}),
    ("重量不到5的血质变+12直剑", {"affinity": "blood", "upgrade_level": 12}),
    ("在血质变且强化到十二级时，重量不到5的直剑", {"affinity": "blood", "upgrade_level": 12}),
])
def test_equipment_shorthand_is_preserved_with_an_independent_comparison(query, expected):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.equipment == expected
    assert parsed.branches and only_condition_target(parsed.description)


@pytest.mark.parametrize("query", [
    "+5 strength on a dagger", "a +4 buff for straight swords", "+12 点力量的盾牌",
    "gain +3 dex with a cold-infused claw", "武器提升 +10 点力量", "长剑之主 +4",
    "weapon +5 strength bonus", "武器 +5 点力量", "daggers +2 DEX",
])
def test_explicit_bonus_or_name_is_not_an_upgrade_level(query):
    parsed = parse_conditions(query)
    assert "upgrade_level" not in (parsed.equipment or {})


@pytest.mark.parametrize(("query", "fragment"), [
    ("请推荐重量低于6的带蓝色纹路的直剑", "蓝色纹路"),
    ("请找重量小于4的三把剑图案的盾牌", "三把剑图案"),
    ("Please list three curved swords with a weight below 8 that are made of glass", "glass"),
    ("Daggers with weight under 6 and an engraving of three stars", "three stars"),
    ("重量不到4的近卫直剑", "近卫直剑"),
    ("重量不到5的提升精力恢复速度的护符", "精力恢复速度"),
])
def test_descriptive_subject_is_not_erased_as_framing(query, fragment):
    parsed = parse_conditions(query)
    assert fragment in parsed.description and not only_condition_target(parsed.description)


def test_explicit_class_marker_disambiguates_a_class_from_a_same_named_weapon():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "a": {"entity_id": "a", "name_zh": "轻大剑", "entity_type": "weapon"},
        "b": {"entity_id": "b", "name_zh": "琥珀轻大剑", "entity_type": "weapon"},
    }))
    for query in ("找重量低于5的轻大剑类", "重量低于5的轻大剑有哪些"):
        plan = planner.plan(query)
        assert not plan.entity_anchor_ids and plan.intent_name == "structured_filter"
        assert plan.diagnostics["query_conditions"]["weapon_types"] == [93]
    assert planner.plan("轻大剑").entity_anchor_ids == ("a",)
    assert planner.plan("轻大剑，重量低于5").entity_anchor_ids == ("a",)
    assert planner.plan("重量低于5的琥珀轻大剑").entity_anchor_ids == ("b",)


def test_prerequisite_question_is_affirmative_and_retains_the_route():
    parsed = parse_conditions("有没有前置说明的武器")
    assert not parsed.issues and parsed.route == {"prerequisite": True}
    assert parsed.entity_types == ("weapon",)


@pytest.mark.parametrize("query", ["应对出血流，重量低于6的盾牌", "免疫睡眠流的武器，重量小于6"])
def test_a_counter_is_not_a_buildup_requirement_even_when_a_class_appears_in_a_second_clause(query):
    assert parse_conditions(query).branches == ((NumericPredicate("weight", "lt", 6),),)

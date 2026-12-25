"""Named gear, category lists and acquisition phrases need different scopes."""
from __future__ import annotations

import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


@pytest.mark.parametrize(("query", "slot"), [
    ("请找重量不超过六的头盔", "head"),
    ("找一顶重量低于3的头盔", "head"),
    ("头部防具，重量不到4", "head"),
    ("身体防具重量小于9", "body"),
    ("胸甲，重量在3到7之间", "body"),
    ("重量小于3的臂甲", "arms"),
    ("请找一双重量低于5的护手", "arms"),
    ("找手部的防具，重量在2到3之间", "arms"),
    ("请推荐两件重量小于7的腿甲", "legs"),
    ("重量不高于5的腿部装备", "legs"),
    ("List helmets with a weight below 6", "head"),
    ("Which head armour weighs less than 4?", "head"),
    ("Body armor weighing at most 9", "body"),
    ("Chest pieces with weight between 3 and 7", "body"),
    ("Show me gauntlets that weigh under 3", "arms"),
    ("Find two pairs of gauntlets weighing between 2 and 6", "arms"),
    ("Arm armour weighing under 5", "arms"),
    ("Greaves weighing between 2 and 5", "legs"),
    ("Leg armor weighing less than 7", "legs"),
])
def test_slot_is_a_filter_only_when_the_query_has_an_explicit_condition(query, slot):
    plan = QueryPlanner().plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and not parsed.get("route")
    assert parsed["armor_slots"] == [slot] and not parsed["weapon_types"]
    assert len(parsed["branches"]) == 1 and parsed["branches"][0][0]["field"] == "weight"
    assert plan.entity_types == ("armor",) and plan.intent_name == "structured_filter"
    assert only_condition_target(parsed["description"])


@pytest.mark.parametrize("query", [
    "头盔、护手或臂甲，重量不超过4",
    "重量不超过4的头盔和手套",
    "Helms or gauntlets weighing at most 4",
    "Which head and arm armour weighs at most 4?",
])
def test_union_deduplicates_slot_aliases_without_creating_stat_branches(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.armor_slots == ("head", "arms")
    assert not parsed.disjunction and len(parsed.branches) == 1
    assert sum(chip["id"] == "type" for chip in parsed.applied) == 1
    revoked = parse_conditions(query, ignored=("type",))
    assert not revoked.issues and not revoked.armor_slots and not revoked.entity_types
    assert revoked.branches == parsed.branches


@pytest.mark.parametrize("query", [
    "头盔，重量小于4或腿甲，重量大于6",
    "重量小于4的头盔或重量大于6的腿甲",
    "Helms, weight under 4 or greaves, weight above 6",
    "Helms or shields with weight below 8",
    "重量不超过5的护臂和短剑",
])
def test_branch_specific_and_cross_dimension_filters_stop_instead_of_widening(query):
    assert parse_conditions(query).issues


def test_shared_slot_list_does_not_change_numeric_or_or_manual_predicates():
    spoken = parse_conditions("头盔或护腿，重量小于2或重量大于7")
    assert not spoken.issues and spoken.disjunction
    assert spoken.armor_slots == ("head", "legs") and len(spoken.branches) == 2
    manual = (NumericPredicate("weight", "lt", 7),)
    plan = QueryPlanner().plan(SearchRequest("Helmets or greaves", numeric_conditions=manual))
    assert plan.request.numeric_conditions == manual
    assert plan.diagnostics["query_conditions"]["armor_slots"] == ["head", "legs"]
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize(("query", "slot", "method"), [
    ("商人出售的头盔", "head", "merchant"),
    ("能从敌人身上刷到的护腿", "legs", "enemy_drop"),
    ("Chest armour from chests", "body", "chest"),
    ("Chest plates sold by merchants", "body", "merchant"),
    ("Which chest armor is sold by merchants?", "body", "merchant"),
    ("胸甲，重量小于5，来自宝箱", "body", "chest"),
    ("Gauntlets dropped by enemies", "arms", "enemy_drop"),
])
def test_chest_armor_is_not_a_loot_chest(query, slot, method):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.route == {"method": method}
    assert parsed.armor_slots == (slot,) and only_condition_target(parsed.description)


@pytest.mark.parametrize("query", [
    "头盔或手套可以购买吗", "商人出售的头盔或手套",
    "Helms or gauntlets sold by merchants", "头盔或手套，商人出售，重量小于5",
])
def test_shared_method_accepts_a_slot_union(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.route == {"method": "merchant"}
    assert parsed.armor_slots == ("head", "arms") and only_condition_target(parsed.description)


@pytest.mark.parametrize("query", [
    "商人出售或宝箱获得的头盔", "商人出售的头盔或宝箱里的手套",
    "Helmets sold by merchants or from chests", "头盔，商人出售或任意获得",
])
def test_slot_list_must_not_hide_different_routes_or_an_unverified_alternative(query):
    assert parse_conditions(query).issues


def test_proper_names_unfiltered_words_and_opt_out_do_not_add_armor_filters():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "a": {"entity_id": "a", "name_zh": "风铃头盔", "name_en": "Wind Helm", "entity_type": "armor"},
    }))
    for phrase in ("风铃头盔，重量低于4", "Wind Helm weighing under 4", "Wind Helm"):
        plan = planner.plan(phrase)
        assert plan.entity_anchor_ids == ("a",)
        assert not plan.diagnostics["query_conditions"].get("armor_slots")
    for phrase in ("头盔", "护手", "材料", "消耗品", "helmets", "leg armor", "黑骑士的头盔"):
        assert not parse_conditions(phrase).applied
    assert not parse_conditions("重量不超过6的风铃头盔").armor_slots
    assert not parse_conditions("重量不超过6的头盔", enabled=False).applied
    assert not parse_conditions("chests in Caelid").armor_slots
    assert parse_conditions("找双头剑，重量低于5").weapon_types == (14,)


@pytest.mark.parametrize(("query", "kind"), [
    ("商人出售的消耗品", "consumable"), ("Consumables sold by vendors", "consumable"),
    ("能捡到的材料", "material"), ("Crafting materials from chests", "material"),
    ("材料，能从商人处购买", "material"),
])
def test_specific_goods_do_not_expand_to_the_whole_item_family(query, kind):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.route
    assert parsed.entity_types == (kind,)
    assert only_condition_target(parsed.description)

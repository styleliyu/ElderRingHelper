"""Labels are a presentation of recognized filters, not another source of predicates."""
from __future__ import annotations

import json

import pytest

from elden_rag.domain.equipment import FIELD_LABELS, NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.condition_labels import numeric_label, qualifier_chip, target_chip
from elden_rag.retrieval.condition_language import group_conditions, grouped_branches
from elden_rag.retrieval.condition_targets import ARMOR_TARGETS, WEAPON_TARGETS, ConditionTarget, condition_target
from elden_rag.retrieval.conditions import parse_conditions
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.route_frames import METHODS


def test_named_weapon_comparison_preserves_chinese_and_reversible_condition_id():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "demo": {"entity_id": "demo", "name_en": "Granite-Crusher", "name_zh": "岩锤", "entity_type": "weapon"},
    }))
    query = "Granite-Crusher weight < 10"
    result = planner.plan(query).diagnostics["query_conditions"]
    condition, = result["applied"]
    assert condition == {"id": "condition:2", "label": "重量 < 10", "label_en": "Weight < 10"}
    assert result["interpretation"] == condition["label"]
    assert result["interpretation_en"] == condition["label_en"]
    predicate = NumericPredicate("weight", "lt", 10).as_dict()
    assert result["branches"] == [[predicate]]
    assert result["clauses"] == (({"kind": "numeric", "predicate": predicate, "label": "重量 < 10"},),)
    for request in (SearchRequest(query, ignored_conditions=(condition["id"],)),
                    SearchRequest(query, automatic_conditions=False)):
        removed = planner.plan(request).diagnostics["query_conditions"]
        assert not removed["applied"] and not removed["branches"]
        assert not removed.get("interpretation_en")


@pytest.mark.parametrize(("query", "label"), [
    ("weight > 2.125", "Weight > 2.125"),
    ("重量等于四点五", "Weight = 4.5"),
    ("weight <= 0.123456789", "Weight ≤ 0.123456789"),
    ("精力消耗不低于八", "Stamina cost ≥ 8"),
    ("sorceries with FP cost between 3 and 4", "3 ≤ FP cost ≤ 4"),
    ("灵巧要求二十四点以下的刺剑", "Dexterity requirement ≤ 24"),
    ("Glintstone staves requiring between 20 and 30 points of INT", "20 ≤ Intelligence requirement ≤ 30"),
    ("出血积累介于40和55的双头剑", "40 ≤ Bleed buildup ≤ 55"),
    ("重量介于-1e308至1e308", "-1e+308 ≤ Weight ≤ 1e+308"),
    ("重量不低于-1e308", "Weight ≥ -1e+308"),
    ("重量不超过1e308", "Weight ≤ 1e+308"),
])
def test_numeric_operators_units_and_precision_use_the_parsed_bound(query, label):
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.applied[0]["label_en"] == parsed.interpretation_en == label
    assert json.loads(json.dumps(parsed.as_dict(), allow_nan=False))["interpretation_en"] == label


def test_every_supported_numeric_field_has_a_stable_english_label():
    names = {numeric_label(NumericPredicate(field, "eq", 1)) for field in FIELD_LABELS}
    assert len(names) == len(FIELD_LABELS)
    assert all(name and name.isascii() and name.endswith(" = 1") for name in names)


@pytest.mark.parametrize(("query", "label", "known_only"), [
    ("weapons without bleed", "Bleed buildup = 0", True),
    ("weapons excluding bleed", "Bleed buildup ≤ 0 (unknown allowed)", False),
    ("不要带冻伤的武器", "Frostbite buildup = 0", True),
    ("排除冻伤的武器", "Frostbite buildup = 0", True),
    ("排除已知带冻伤的武器", "Frostbite buildup ≤ 0 (unknown allowed)", False),
    ("不带猩红腐败的武器", "Scarlet Rot buildup = 0", True),
])
def test_exclusions_distinguish_zero_from_a_missing_measurement(query, label, known_only):
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.applied[0]["label_en"] == parsed.interpretation_en == label
    assert parsed.branches[0][0].matches({}) is not known_only
    assert bool(parsed.notices_en) is not known_only
    assert len(parsed.notices_en) == len(parsed.notices)


def test_choices_follow_the_same_group_and_cancellation_as_their_chinese_labels():
    query = "Daggers with weight < 5, or STR < 17 and DEX < 12"
    parsed = parse_conditions(query)
    default = "(Weight < 5 or (Strength requirement < 17 and Dexterity requirement < 12))"
    alternative = "((Weight < 5 or Strength requirement < 17) and Dexterity requirement < 12)"
    first, second = parsed.choices
    assert parsed.interpretation == first["label"]
    assert parsed.interpretation_en == first["label_en"] == default
    assert second["id"] == "group:or_first" and second["label_en"] == alternative
    assert len(parsed.as_dict()["notices_en"]) == len(parsed.notices) == 1
    switched = parse_conditions(query, ignored=(second["id"],))
    assert switched.choices == parsed.choices
    assert switched.interpretation == second["label"] and switched.interpretation_en == alternative
    assert [len(branch) for branch in switched.branches] == [2, 2]
    middle = parse_conditions(query, ignored=(parsed.applied[1]["id"],))
    assert [choice["label_en"] for choice in middle.choices] == [
        "(Weight < 5 or Dexterity requirement < 12)", "(Weight < 5 and Dexterity requirement < 12)",
    ]
    removed = parse_conditions(query, ignored=(parsed.applied[2]["id"],))
    assert not removed.choices and not removed.notices_en
    assert removed.interpretation_en == "(Weight < 5 or Strength requirement < 17)"


def test_effects_and_shared_bounds_are_rendered_from_the_pruned_tree():
    parsed = parse_conditions("(重量小于5或者恢复血量)且灵巧需求大于10的武器")
    assert parsed.interpretation_en == "((Weight < 5 or Restores HP) and Dexterity requirement > 10)"
    assert parsed.interpretation == "((重量小于5 或 恢复生命) 且 灵巧需求大于10)"
    assert parsed.applied[2]["label_en"] == "Restores HP"
    assert parse_conditions("武器，重量不低于5且不超过7").interpretation_en == "(Weight ≥ 5 and Weight ≤ 7)"
    assert parse_conditions("重量低于5或强化跳跃攻击的护符").interpretation_en == "(Weight < 5 or Boosts jump attacks)"


@pytest.mark.parametrize(("query", "target"), [
    ("weapons weighing less than 10", "Weapon"),
    ("Daggers or straight swords weighing at most 5", "Dagger or Straight Sword"),
    ("head and leg armor under 5 weight", "Head armor or Leg armor"),
    ("满强化信仰补正达到S的法杖", "Glintstone Staff"),
    ("灵巧需求不超过12的太刀", "Katana"),
    ("重量小于10的护手", "Arm armor"),
    ("重量不超过8的盾牌", "Shield"),
])
def test_class_labels_retain_unions_subtypes_and_slots(query, target):
    parsed = parse_conditions(query)
    label, = (item for item in parsed.applied if item["id"] == "type")
    assert label["label_en"] == target
    assert not any(item["id"] == "type" for item in parse_conditions(query, ignored=("type",)).applied)


def test_resolved_subtypes_and_slots_are_complete_and_unrecognized_unions_fall_back_whole():
    for noun in (*WEAPON_TARGETS, *ARMOR_TARGETS):
        target = condition_target(noun, filtered=True, disjunction=False)
        assert target_chip(target)["label_en"].isascii()
    unknown = ConditionTarget("未知组合", ("weapon",), (57, 999))
    assert target_chip(unknown) == {"id": "type", "label": "未知组合"}


def test_equipment_and_price_labels_do_not_add_numeric_conditions():
    parsed = parse_conditions("寒冷质变强化到十五级，灵巧需要不超过二十四点的刺剑")
    assert [item["label_en"] for item in parsed.applied] == [
        "Cold affinity", "Upgrade level +15", "Dexterity requirement ≤ 24", "Thrusting Sword",
    ]
    assert parsed.interpretation_en == "Dexterity requirement ≤ 24"
    assert parsed.equipment == {"affinity": "cold", "upgrade_level": 15}
    scaling = parse_conditions("满强化信仰补正达到S的武器")
    assert [item["label_en"] for item in scaling.applied] == [
        "Faith scaling S", "Highest recorded upgrade level", "Weapon",
    ]
    price = parse_conditions("售价不超过五百卢恩的武器")
    assert price.applied[0]["label_en"] == "Price ≤ 500 runes"
    assert not price.branches and not price.interpretation_en
    assert not parse_conditions("不要太重的武器").branches


def test_partial_translation_is_not_presented_as_a_complete_condition():
    spans = [(0, 1, {"kind": "effect", "label": "甲"}), (2, 3, {"kind": "effect", "label": "乙"})]
    partial = group_conditions("甲或乙", spans, labels_en={0: "First"})
    assert partial.interpretation == "(甲 或 乙)" and not partial.interpretation_en
    assert grouped_branches("甲或乙", spans) == (partial.clauses, partial.interpretation, False)
    assert "interpretation_en" not in parse_conditions("重量介于7和5").as_dict()
    unknown = {"id": "route:method", "label": "未知途径"}
    assert qualifier_chip(unknown, {"method": "unregistered"}) == unknown


@pytest.mark.parametrize(("place", "english"), [
    ("巨人山顶", "Mountaintops of the Giants"),
    ("史东薇尔城", "Stormveil Castle"),
    ("利耶尼亚", "Liurnia of the Lakes"),
    ("幽影亚坛", "Scadu Altus"),
    ("Crumbling Farum Azula", "Crumbling Farum Azula"),
    ("Weeping", "Weeping Peninsula"),
])
def test_region_chips_expand_known_names_without_rewriting_the_matched_text(place, english):
    parsed = parse_conditions(f"在「{place}」可以买到的武器")
    region, = (item for item in parsed.applied if item["id"] == "route:region")
    assert region == {"id": "route:region", "label": f"在「{place}」", "label_en": f"Region “{english}”"}


def test_route_chips_explain_all_five_filters_and_cancel_only_the_selected_one():
    query = "Weapons sold at “Kestrel HQ” in Mt Gelmir for 80–90 runes with prerequisite “Visit Camp B”"
    parsed = parse_conditions(query)
    assert not parsed.issues
    labels = {item["id"]: item["label_en"] for item in parsed.applied}
    assert labels == {
        "route:region": "Region “Mt. Gelmir”", "route:location": "Location contains “Kestrel HQ”",
        "route:price": "80 ≤ Price ≤ 90 runes", "route:method": "Sold by a merchant",
        "route:prerequisite": "Prerequisite is “Visit Camp B”", "type": "Weapon",
    }
    removed = parse_conditions(query, ignored=("route:location",))
    assert removed.route == {k: v for k, v in parsed.route.items() if k != "location"}
    assert list(removed.applied) == [item for item in parsed.applied if item["id"] != "route:location"]


def test_literal_places_and_prerequisites_are_not_translated_as_regions_or_generic_requirements():
    parsed = parse_conditions("武器，地点「幽影亚坛」，前置「持有苔色信物」")
    assert parsed.route == {"location": "幽影亚坛", "prerequisite": "持有苔色信物"}
    assert [item["label_en"] for item in parsed.applied] == [
        "Location contains “幽影亚坛”", "Prerequisite is “持有苔色信物”", "Weapon",
    ]
    generic = parse_conditions("weapons with a documented prerequisite")
    assert generic.applied[0]["label_en"] == "Documented prerequisite"
    unknown = qualifier_chip({"id": "route:region", "label": "在夜雀桥"}, {"region": "夜雀桥 HQ"})
    assert unknown["label_en"] == "Region “夜雀桥 HQ”"


def test_verified_and_quoted_places_display_the_same_selected_location_value():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "port": {"entity_id": "port", "name_en": "Gull Pier", "name_zh": "白鸥渡口", "entity_type": "location"},
    }))
    for query in ("在白鸥渡口可以买到的武器", "Weapons sold at Gull Pier", 'Weapons sold at "Gull Pier"'):
        result = planner.plan(query).diagnostics["query_conditions"]
        place = result["route"]["location"]
        label, = (item for item in result["applied"] if item["id"] == "route:location")
        assert label["label_en"] == f"Location contains “{place}”"


def test_each_supported_acquisition_method_has_a_distinct_english_label():
    item = {"id": "route:method", "label": "来源"}
    labels = {qualifier_chip(item, {"method": method})["label_en"] for method in METHODS}
    assert len(labels) == len(METHODS) and all(label.isascii() for label in labels)

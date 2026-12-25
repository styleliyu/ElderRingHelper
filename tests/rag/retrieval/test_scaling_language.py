"""Graded weapon scaling is independent of numeric attribute requirements."""
from __future__ import annotations

import pytest

from elden_rag.domain.equipment import NumericPredicate
from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


def _structured(query):
    plan = QueryPlanner().plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"], parsed
    assert only_condition_target(parsed["description"]), parsed["description"]
    assert plan.intent_name == "structured_filter"
    return parsed


@pytest.mark.parametrize("query", [
    "普通质变，满强化，智力补正至少 A，信仰补正 S，重量小于 5 的法杖",
    "强化到满级的法杖，普通质变，信仰补正为 S 级，智力补正 A 及以上，重量低于五",
    "Fully upgraded staves with standard affinity, S scaling in Faith and INT scaling A or better, weight < 5",
    "Staves with faith scaling of S and at least A-grade intelligence scaling at max upgrade level, "
    "standard affinity, weight under 5",
])
def test_scaling_and_amounts_select_one_equipment_configuration(query):
    parsed = _structured(query)
    assert parsed["weapon_types"] == [57]
    assert parsed["equipment"] == {
        "scaling.faith": "S", "scaling.intelligence": ">=A", "affinity": "standard", "upgrade_level": "max",
    }
    assert parsed["branches"] == [[NumericPredicate("weight", "lt", 5).as_dict()]]


@pytest.mark.parametrize(("query", "key", "grade"), [
    ("S级信仰补正的圣印记", "faith", "S"),
    ("力量的能力补正等级不低于 B 的武器", "strength", ">=B"),
    ("直剑，灵巧补正 A 级或以上", "dexterity", ">=A"),
    ("直剑，灵巧补正 A 或更高", "dexterity", ">=A"),
    ("智力补正≥Ｓ＋＋的法杖", "intelligence", ">=S++"),
    ("感应补正 S- 的短剑", "arcane", "S-"),
    ("力量 U 补正的大剑", "strength", "U"),
    ("武器，敏捷补正是S+", "dexterity", "S+"),
    ("Weapons with S scaling in faith", "faith", "S"),
    ("Daggers with STR scaling >= A", "strength", ">=A"),
    ("Weapons with A or higher DEX scaling", "dexterity", ">=A"),
    ("S+ Arcane scaling on weapons", "arcane", "S+"),
    ("Weapons with S-ranked Faith scaling", "faith", "S"),
    ("Scaling in intelligence: S- on staves", "intelligence", "S-"),
    ("Weapons that scale S in dexterity", "dexterity", "S"),
    ("Weapons with faith scaling of at least B", "faith", ">=B"),
    ("Weapons with ARC scaling Z", "arcane", "Z"),
])
def test_grades_are_preserved_for_validation_against_the_selected_library(query, key, grade):
    parsed = _structured(query)
    assert parsed["equipment"] == {f"scaling.{key}": grade}
    assert not parsed["branches"]


@pytest.mark.parametrize("query", [
    "+10 太刀，灵巧需求低于18，灵巧补正S+",
    "太刀，灵巧 S+ 补正，强化+10，灵巧要求 < 18",
    "Katanas with S+ dex scaling at +10 and dex below 18",
    "+10 katanas with DEX scaling S+ and dexterity requirement < 18",
    "太刀+10时灵巧补正S+，灵巧要求<18", "太刀强化到10后灵巧补正S+，灵巧需求小于18",
])
def test_exact_upgrade_and_scaling_plus_signs_remain_distinct(query):
    parsed = _structured(query)
    assert parsed["weapon_types"] == [13]
    assert parsed["equipment"] == {"scaling.dexterity": "S+", "upgrade_level": 10}
    assert parsed["branches"] == [[NumericPredicate("requirements.dexterity", "lt", 18).as_dict()]]


@pytest.mark.parametrize("query", [
    "满强化的直剑，重量小于5", "直剑在最高强化等级时，重量小于5",
    "Straight swords when fully upgraded, weight < 5", "Straight swords at maximum upgrade level, weight < 5",
])
def test_highest_recorded_level_is_not_a_fixed_numeric_level(query):
    parsed = _structured(query)
    assert parsed["equipment"] == {"upgrade_level": "max"}
    assert parsed["weapon_types"] == [3]


@pytest.mark.parametrize("query", [
    "满级时力量补正 A 的直剑", "满强的直剑，力量补正 A", "强化至最高后力量补正 A 的直剑",
    "Straight swords with strength scaling A at max level",
    "Straight swords with strength scaling A when upgraded to maximum level",
])
def test_short_maximum_requires_a_weapon_scaling_context(query):
    parsed = _structured(query)
    assert parsed["weapon_types"] == [3]
    assert parsed["equipment"] == {"scaling.strength": "A", "upgrade_level": "max"}


def test_chips_are_localized_and_removing_one_preserves_the_other_configuration_fields():
    query = "满强化，寒冷质变，力量补正S，灵巧补正至少A的太刀"
    parsed = _structured(query)
    chips = {chip["id"]: chip for chip in parsed["applied"]}
    assert chips["equipment:scaling:dexterity"]["label_en"] == "Dexterity scaling ≥ A"
    assert chips["equipment:scaling:strength"]["label_en"] == "Strength scaling S"
    assert chips["equipment:level"]["label"] == "已收录最高强化等级"
    assert chips["equipment:level"]["label_en"] == "Highest recorded upgrade level"
    ignored = ("equipment:level", "equipment:scaling:dexterity")
    reduced = _structured(SearchRequest(query, ignored_conditions=ignored))
    assert reduced["equipment"] == {"scaling.strength": "S", "affinity": "cold"}


@pytest.mark.parametrize("query", [
    "可购买的武器，力量补正A或以上", "Purchase weapons with STR scaling A or better",
])
def test_grade_suffix_is_not_an_alternative_to_the_acquisition_condition(query):
    parsed = _structured(query)
    assert parsed["route"]["method"] == "merchant"
    assert parsed["equipment"] == {"scaling.strength": ">=A"}


def test_shared_grade_does_not_consume_an_independent_attribute_comparison():
    parsed = _structured("Daggers with S scaling in faith and strength below 20")
    assert parsed["equipment"] == {"scaling.faith": "S"}
    assert parsed["branches"] == [[NumericPredicate("requirements.strength", "lt", 20).as_dict()]]


@pytest.mark.parametrize("query", [
    "信仰补正 S，智力至少 A 的法杖", "信仰 S 且智力 A 以上补正的法杖",
    "Staves with S scaling in faith and INT >= A", "Staves with Faith scaling S and intelligence at least A",
])
def test_an_adjacent_grade_can_share_the_scaling_marker(query):
    parsed = _structured(query)
    assert parsed["equipment"] == {"scaling.faith": "S", "scaling.intelligence": ">=A"}
    assert parsed["weapon_types"] == [57]


@pytest.mark.parametrize("query", [
    "信仰补正S且（重量小于3或力量小于12）的直剑",
    "Straight swords with S faith scaling and (weight < 3 or STR < 12)",
])
def test_a_separate_numeric_disjunction_can_share_a_grade(query):
    parsed = _structured(query)
    assert parsed["equipment"] == {"scaling.faith": "S"}
    assert len(parsed["branches"]) == 2 and parsed["weapon_types"] == [3]


@pytest.mark.parametrize("query", [
    "力量和灵巧补正均至少B的直剑或短剑",
    "Daggers or straight swords with strength and dexterity scaling of at least B",
    "Daggers or straight swords with strength and dexterity scaling both at least B",
])
def test_shared_bound_has_independent_chips_and_does_not_split_class_union(query):
    parsed = _structured(query)
    assert parsed["equipment"] == {"scaling.strength": ">=B", "scaling.dexterity": ">=B"}
    assert set(parsed["weapon_types"]) == {1, 3}
    assert {chip["id"] for chip in parsed["applied"]} == {
        "equipment:scaling:strength", "equipment:scaling:dexterity", "type",
    }
    reduced = _structured(SearchRequest(query, ignored_conditions=("equipment:scaling:dexterity",)))
    assert reduced["equipment"] == {"scaling.strength": ">=B"}


@pytest.mark.parametrize("query", [
    "信仰补正S或智力补正A的直剑", "信仰或智力补正S的直剑", "感应补正B或A的武器",
    "武器，力量补正为B，力量补正至少A", "武器，灵巧补正不是S", "排除智力补正A的法杖",
    "力量补正大于A的武器", "智力补正低于B的法杖", "感应补正>= 的短剑",
    "力量补正A以下的直剑", "力量补正 A/B 的直剑", "满强化且未强化的武器", "满强化 +15 直剑",
    "只要力量补正 A 或灵巧补正 B", "信仰补正从 A 到 S 的武器", "智力补正A至S的法杖",
    "信仰补正S+-的武器", "补正S的武器", "S scaling weapons", "weapons with STR scaling A and B",
    "要么力量补正A要么灵巧补正B的短剑", "武器，力量补正A与智力补正B二选一",
    "信仰补正 S，智力 < A 的法杖", "力量补正A，力量S的直剑",
    "（信仰补正S且重量小于3）或力量小于12的直剑", "信仰补正S的直剑或带火的大剑",
    "Daggers with (faith scaling S and weight < 5) or STR < 10", "Weapons with STR scaling SS",
    "Daggers with S faith scaling and weight < 5 or STR < 10", "力量补正介于A与S的武器",
    "Weapons with faith scaling S or dex scaling B", "Weapons with S or A scaling in dex",
    "Weapons with DEX scaling below B", "Weapons with STR scaling <= A", "Weapons without S scaling in dex",
    "Weapons with S scaling in faith or weight under 5", "Weapons with strength or dex scaling A",
    "Fully upgraded weapons at +12", "Weapons with INT scaling A and INT scaling S",
])
def test_ambiguous_unsupported_or_incompatible_restrictions_are_never_silent(query):
    assert parse_conditions(query).issues


@pytest.mark.parametrize("query", [
    "直剑的力量补正是多少", "力量补正比较好的大剑", "哪个职业满级后信仰最高", "S级武器",
    "How does faith scaling work?", "a strength scaling weapon", "the strength scaling of a sword",
    "A short sword", "a weapon that scales with INT", "a dagger with a strength scaling bonus",
    "a weapon giving +5 strength", "What is the max upgrade level of this staff?",
    "the faith scaling of a large sword", "I need a faith scaling greatsword", "a faith scaling skill",
    "the weapon's strength scaling", "满级后如何升级", "最高强化等级是多少",
    "Faith S and INT A", "力量A和灵巧S", "a faith scaling bonus on a staff",
])
def test_ordinary_description_or_question_requires_no_grade_or_configuration(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and not parsed.equipment and not parsed.has_condition_syntax


def test_scaling_respects_named_entities_opt_out_and_retains_other_descriptions():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "a": {"entity_id": "a", "name_zh": "信仰补正S", "entity_type": "weapon"},
        "b": {"entity_id": "b", "name_en": "Great Katana", "entity_type": "weapon"},
    }))
    exact = planner.plan("信仰补正S")
    assert exact.entity_anchor_ids == ("a",) and not exact.diagnostics["query_conditions"]["applied"]
    plural = planner.plan("Great katanas with S scaling in faith")
    assert not plural.entity_anchor_ids and plural.diagnostics["query_conditions"]["weapon_types"] == [94]
    opted_out = planner.plan(SearchRequest("武器，力量补正S", automatic_conditions=False))
    assert not opted_out.diagnostics["query_conditions"]["applied"]
    described = parse_conditions("找一把信仰补正 A，重击时有火焰的直剑")
    assert "重击时有火焰" in described.description and described.equipment == {"scaling.faith": "A"}

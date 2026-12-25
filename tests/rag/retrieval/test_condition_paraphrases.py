"""Operator position and inflection must not change a typed equipment search."""
from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


@pytest.mark.parametrize(("reference", "request_text"), [
    ("力量需求小于28的大弓", "Greatbows that need fewer than 28 STR"),
    ("信仰至少27的圣印记", "Sacred seals requiring no less than 27 faith"),
    ("灵巧介于19到24的反手剑", "Backhand blades needing between 19 and 24 dex"),
    ("消耗专注值不超过26的祷告", "Incantations costing up to 26 FP"),
    ("消耗专注值不超过24的祷告", "Incantations that cost 24 FP or less"),
    ("重量低于4.75的长弓", "Longbows that weigh less than 4.75"),
    ("重量高于23.5的特大武器", "Colossal weapons heavier than 23.5"),
    ("重量不超过4.25的弩", "Crossbows that are no heavier than 4.25"),
    ("重量至少18的弩炮", "Ballistas weighing 18 or more"),
    ("重量不高于6.25的小盾", "Could you list all small shields weighing up to 6.25?"),
    ("智力不低于27的法杖", "I'm looking for glintstone staves with INT >= 27"),
    ("重量介于11和14的大弓", "请列出重量在十一到十四之间的大弓"),
    ("重量最多4.5的长弓", "推荐几张重量最多4.5的长弓吧"),
    ("灵巧小于33的调香瓶", "能不能帮我找一些灵巧需求不到三十三的调香瓶？"),
    ("精力消耗少于25的重刺剑", "Heavy thrusting swords costing less than 25 stamina"),
])
def test_numeric_paraphrase_preserves_comparison_and_target(reference, request_text):
    expected = parse_conditions(reference)
    assert expected.branches and not expected.issues
    plan = QueryPlanner().plan(request_text)
    actual = plan.diagnostics["query_conditions"]
    assert not actual["issues"], actual
    assert actual["branches"] == expected.as_dict()["branches"]
    assert tuple(actual["weapon_types"]) == expected.weapon_types
    assert plan.entity_types == expected.entity_types
    assert only_condition_target(actual["description"]), actual
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize(("noun", "category"), [
    ("great bows", 53), ("long bows", 51), ("cross-bows", 55), ("great shields", 69),
    ("great swords", 5), ("light great swords", 93), ("great axes", 19),
    ("glintstone staves", 57), ("staffs", 57), ("staves", 57), ("staff", 57),
    ("backhand blades", 92), ("hand-to-hand arts", 88),
])
def test_english_class_spelling_preserves_specificity(noun, category):
    parsed = parse_conditions(f"Find {noun} with weight above 1.25")
    assert not parsed.issues
    assert parsed.weapon_types == (category,)
    assert only_condition_target(parsed.description)


def test_two_postposed_attributes_must_match_the_same_configuration():
    parsed = parse_conditions("sacred seals that require more than 31 faith and less than 13 arcane")
    assert not parsed.issues
    (branch,) = parsed.branches
    assert [pred.field for pred in branch] == ["requirements.faith", "requirements.arcane"]
    def accepts(faith, arcane):
        row = {"requirements": {"faith": faith, "arcane": arcane}}
        return all(pred.matches(row) for pred in branch)
    assert not accepts(31, 12)
    assert not accepts(32, 13)
    assert accepts(32, 12)
    assert not accepts(32, None)


@pytest.mark.parametrize("phrase", [
    "glintstone staffs that cost under 12 unknowns",
    "sacred seals requiring less than 11 vigor",
    "greatbows not weighing more than 22",
    "light great swords with weight at most 11 or over 27 stamina recovery",
])
def test_unknown_or_negated_modifiers_are_not_discarded(phrase):
    assert parse_conditions(phrase).issues


def test_descriptive_text_and_singular_names_survive_frame_normalization():
    phrase = "Can you list crossbows made of bone with weight under 9?"
    parsed = parse_conditions(phrase)
    assert "bone" in parsed.description
    assert not only_condition_target(parsed.description)
    parser = QueryPlanner(mention_resolver=MentionResolver(entities={
        "x": {"entity_id": "x", "name_en": "Staff of Ash", "entity_type": "weapon"},
    }))
    assert parser.plan("Staff of Ash").entity_anchor_ids == ("x",)
    assert parser.plan("Staff of Ash with weight above 1.25").entity_anchor_ids == ("x",)
    manual = parser.plan(SearchRequest(phrase, automatic_conditions=False))
    assert not manual.diagnostics["query_conditions"]["applied"]


@pytest.mark.parametrize(("query", "reference"), [
    ("sacred seals with INT >= 21 FAI <= 35", "智力至少21且信仰不超过35的圣印记"),
    ("greatbows that weigh over 7 but under 15", "重量大于7且重量小于15的大弓"),
    ("小盾重量至少1.25但是小于4", "小盾重量至少1.25且重量小于4"),
    ("claws with weight below 1.75 or above 3.5", "钩爪重量低于1.75或重量高于3.5"),
    ("手套，重量大于2小于9", "手套，重量大于2且重量小于9"),
    ("daggers weighing less than or equal to 2.75", "重量不高于2.75的短剑"),
    ("torches requiring greater than or equal to 9 STR", "力量大于等于9的火把"),
])
def test_compact_bounds_bind_to_the_right_field(query, reference):
    first = parse_conditions(query)
    second = parse_conditions(reference)
    assert not first.issues and not second.issues
    assert first.branches and first.branches == second.branches
    assert first.weapon_types == second.weapon_types
    assert first.disjunction == second.disjunction


def test_cancelling_the_second_bound_preserves_only_the_first_bound():
    text = "greatbows weighing at least 9 but under 16"
    first = parse_conditions(text)
    assert len(first.branches[0]) == 2
    removed = parse_conditions(text, ignored=(first.applied[1]["id"],))
    assert not removed.issues
    assert removed.branches == parse_conditions("重量至少9的大弓").branches
    assert only_condition_target(removed.description)


@pytest.mark.parametrize("query", [
    "crossbows with INT >= 21 and < 28 vigor", "重量至少1.2.3的火把",
    "throwing blades with weight over 2,100", "longbows with weight under 2.5 or more",
])
def test_malformed_comparisons_never_commit_a_partial_number(query):
    assert parse_conditions(query).issues

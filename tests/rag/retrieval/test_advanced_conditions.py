from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.pagination import filter_hash


@pytest.mark.parametrize(("query", "kind", "categories"), [
    ("大盾，重量10以下", "shield", (69,)),
    ("找把重量在3到8的曲剑", "weapon", (9,)),
    ("请帮我找一把力量需求低于十五的特大剑类武器", "weapon", (7,)),
    ("轻大剑，灵巧不超过二十", "weapon", (93,)),
    ("DLC大刀，感应不超过30", "weapon", (94,)),
    ("find katanas with weight under 7 and dexterity requirement <= 21", "weapon", (13,)),
    ("pve longbows with str < 18", "weapon", (51,)),
    ("Great katanas weighing less than 12", "weapon", (94,)),
    ("Small shields with strength at most 11", "shield", (65,)),
    ("bleed buildup >= 18 on curved greatswords", "weapon", (11,)),
    ("消耗FP不高于15的祷告", "incantation", ()),
])
def test_typed_filter_keeps_prefix_suffix_and_explicit_category(query, kind, categories):
    plan = QueryPlanner().plan(query)
    conditions = plan.diagnostics["query_conditions"]
    assert not conditions["issues"]
    assert conditions["branches"]
    assert plan.entity_types == (kind,)
    assert tuple(conditions["weapon_types"]) == categories
    assert only_condition_target(conditions["description"])
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize(("query", "field", "value", "below", "at", "above"), [
    ("weight under 2.5", "weight", 2.5, True, False, False),
    ("weight between 2 and 3", "weight", 2, False, True, True),
    ("FP cost no more than 35", "fp_cost", 35, True, True, False),
    ("灵巧需求至多二十三", "requirements.dexterity", 23, True, True, False),
    ("dexterity required is at least 12", "requirements.dexterity", 12, False, True, True),
    ("weapons with bleed buildup of at least 40", "status_buildup.bleed", 40, False, True, True),
    ("流血累计超过50的武器", "status_buildup.bleed", 50, False, False, True),
    ("冻伤累积不低于二十五", "status_buildup.frost", 25, False, True, True),
])
def test_bilingual_comparisons_use_same_row_semantics(query, field, value, below, at, above):
    parsed = parse_conditions(query)
    assert not parsed.issues
    ((predicate,),) = parsed.branches
    assert predicate.field == field
    def matches(number):
        row = number
        for key in reversed(field.split(".")):
            row = {key: row}
        return predicate.matches(row)
    assert [matches(value + offset) for offset in (-1, 0, 1)] == [below, at, above]
    assert not matches(None)


def test_mixed_english_boolean_operators_remain_distinct():
    parsed = parse_conditions("weapons with weight < 2 or str <= 12 and dex > 15")
    assert not parsed.issues
    assert parsed.choices
    assert [[p.field for p in branch] for branch in parsed.branches] == [
        ["weight"], ["requirements.strength", "requirements.dexterity"],
    ]
    removed = parse_conditions("weapons with weight < 2 or str <= 12 and dex > 15",
                               ignored=(parsed.applied[-2]["id"],))
    assert not removed.issues
    assert all(p.field != "requirements.dexterity" for branch in removed.branches for p in branch)


def test_planner_and_cursor_keep_selected_route_dimensions():
    plain = SearchRequest("weapons with weight < 10")
    request = SearchRequest(plain.query, catalog_regions=("Caelid",), catalog_acquisition_types=("chest",))
    plan = QueryPlanner().plan(request)
    assert plan.request.catalog_regions == ("Caelid",)
    assert plan.request.catalog_acquisition_types == ("chest",)
    assert filter_hash(plain) != filter_hash(request)


def test_unrelated_english_names_and_unsupported_bounds_are_not_silently_rewritten():
    parser = QueryPlanner(mention_resolver=MentionResolver(entities={
        "p": {"entity_id": "p", "name_en": "Weight of the Moon", "entity_type": "item"},
        "k": {"entity_id": "k", "name_en": "Pilgrim's Great Katana", "entity_type": "weapon"},
    }))
    for name in ("Weight of the Moon", "Pilgrim's Great Katana"):
        plan = parser.plan(name)
        assert not plan.diagnostics["query_conditions"]["applied"]
        assert plan.entity_anchor_ids
    assert not parse_conditions("where do I buy a katana?").weapon_types
    assert parse_conditions("greatswords with damage over 300").issues
    assert parse_conditions("strength requirement 20 on shields").issues
    assert not parser.plan(SearchRequest("weight < 3 on daggers", automatic_conditions=False)).diagnostics[
        "query_conditions"
    ]["applied"]


def test_plural_class_in_a_filter_does_not_anchor_the_singular_named_weapon():
    parser = QueryPlanner(mention_resolver=MentionResolver(entities={
        "great": {"entity_id": "great", "name_en": "Great Katana", "entity_type": "weapon"},
    }))
    plan = parser.plan("Great katanas weighing less than 12")
    assert not plan.entity_anchor_ids
    assert plan.entity_types == ("weapon",)
    assert plan.diagnostics["query_conditions"]["weapon_types"] == [94]
    assert parser.plan("Great Katana").entity_anchor_ids == ("great",)
    assert parser.plan("Great Katana weight < 12").entity_anchor_ids == ("great",)


@pytest.mark.parametrize("query", [
    "护符 +2", "Longsword +3", "获得 +2 力量的途径", "Smithing Stone +1", "Sword and Shield",
])
def test_unrelated_plus_suffix_and_conjunction_are_not_configuration_filters(query):
    parsed = parse_conditions(query)
    assert not parsed.equipment
    assert not parsed.has_condition_syntax
    assert parsed.description == query


@pytest.mark.parametrize("query", [
    "weapons with weight not under 10", "weapons with unknown power exactly 10",
    "daggers with weight under 7 and not bleed > 5",
])
def test_unsupported_english_requirements_never_become_looser_filters(query):
    assert parse_conditions(query).issues

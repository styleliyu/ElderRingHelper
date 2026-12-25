"""Cross-language route predicates, exclusion combinations and manual scopes."""
from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredFilters
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


@pytest.mark.parametrize(("query", "method", "region", "categories"), [
    ("Which small shields can I purchase at the Roundtable Hold?", "merchant", "roundtable hold", (65,)),
    ("Sacred seals sold by vendors", "merchant", None, (61,)),
    ("长弓能在商店买到吗？", "merchant", None, (51,)),
    ("What greatbows are dropped by an enemy in Stormveil Castle?", "enemy_drop", "stormveil", (53,)),
    ("我想找能从小怪身上刷到的短剑", "enemy_drop", None, (1,)),
    ("Can I pick up any throwing blades in Gravesite Plain?", "pickup", "gravesite", (91,)),
    ("在幽影城里能捡到的钩爪", "pickup", "shadow keep", (37,)),
    ("Torches found in chests", "chest", None, (87,)),
    ("哪些弩能通过打开宝箱获得？", "chest", None, (55,)),
    ("Staves obtained as quest rewards", "quest_reward", None, (57,)),
    ("Which greatbows can I get by exchanging remembrances?", "remembrance_exchange", None, (53,)),
    ("大盾可以用追忆换取吗？", "remembrance_exchange", None, (69,)),
    ("What incantations are available as boss rewards?", "boss_reward", None, ()),
])
def test_classified_acquisition_only_uses_evidence_for_the_named_method(query, method, region, categories):
    plan = QueryPlanner().plan(query)
    parsed = plan.diagnostics["query_conditions"]
    expected_route = {"method": method}
    if region is not None:
        expected_route["region"] = region
    assert not parsed["issues"]
    assert parsed.get("route") == expected_route
    assert tuple(parsed["weapon_types"]) == categories
    assert only_condition_target(parsed["description"]), parsed
    assert plan.intent_name == "structured_filter"


@pytest.mark.parametrize(("query", "operator"), [
    ("small shields priced at most 4,275 runes", "le"),
    ("crossbows for sale at 4,275 runes or less", "le"),
    ("greatbows costing 4275 runes or more", "ge"),
    ("staves purchased for fewer than 4,275 runes", "lt"),
    ("圣印记，售价不多于4275卢恩", "le"),
])
def test_currency_comparators_do_not_create_disjunctions(query, operator):
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.route["price"] == {"operator": operator, "value": 4275}
    assert not parsed.branches and not parsed.disjunction
    assert only_condition_target(parsed.description)


def test_supported_negative_configuration_can_combine_with_a_positive_route():
    parsed = parse_conditions("daggers sold by merchants without poison buildup")
    assert not parsed.issues
    assert parsed.route == {"method": "merchant"}
    ((predicate,),) = parsed.branches
    assert predicate.field == "status_buildup.poison"
    assert predicate.matches({"status_buildup": {"poison": 0}})
    assert not predicate.matches({"status_buildup": {}})


@pytest.mark.parametrize("manual", [
    {"catalog_acquisition_types": ("pickup", "boss_reward")},
    {"catalog_regions": ("Leyndell", "Mt. Gelmir")},
    {"filters": StructuredFilters(acquisition_type="quest_reward")},
    {"filters": StructuredFilters(region="亚坛高原")},
])
def test_disjoint_manual_and_natural_route_should_explain_conflict(manual):
    planner = QueryPlanner()
    text = "talismans from chests in Siofra River"
    plan = planner.plan(SearchRequest(text, **manual))
    assert plan.diagnostics["query_conditions"]["issues"]
    assert plan.is_ambiguous
    ignored = planner.plan(SearchRequest(text, ignored_conditions=("route:region", "route:method"), **manual))
    assert not ignored.diagnostics["query_conditions"]["issues"]


@pytest.mark.parametrize("manual", [
    {"catalog_acquisition_types": ("pickup", "chest")},
    {"catalog_regions": ("Leyndell", "希芙拉河")},
    {"catalog_regions": ("vendor custom area",)},
    {"filters": StructuredFilters(region="Siofra River")},
])
def test_matching_or_unrecognized_manual_keys_cannot_prove_a_route_conflict(manual):
    query = SearchRequest("talismans from chests in Siofra River", **manual)
    assert not QueryPlanner().plan(query).diagnostics["query_conditions"]["issues"]


def test_classified_route_cannot_capture_a_proper_name_or_negated_method():
    parser = QueryPlanner(mention_resolver=MentionResolver(entities={
        "v": {"entity_id": "v", "name_en": "Vendor's Lucky Torch", "entity_type": "weapon"},
        "c": {"entity_id": "c", "name_en": "Crossbow", "entity_type": "weapon"},
    }))
    assert parser.plan("Vendor's Lucky Torch").entity_anchor_ids == ("v",)
    requested = parser.plan("crossbows sold by merchants")
    assert not requested.entity_anchor_ids
    assert requested.diagnostics["query_conditions"]["weapon_types"] == [55]
    assert parse_conditions("incantations not sold by merchants").issues
    assert not parse_conditions("Where can I buy a crossbow?").weapon_types
    assert not parse_conditions("Ancient chest armor with weight above 10").route

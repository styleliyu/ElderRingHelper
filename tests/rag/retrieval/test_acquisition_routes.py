"""Bilingual acquisition clauses and their same-record evidence contract."""
from __future__ import annotations

from dataclasses import replace

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest, StructuredFilters
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.route_query import RouteQuery


@pytest.fixture
def planner():
    names = {
        "knife": ("青松短剑", "Green Dagger", "weapon"),
        "camp": ("青松营地", "Pine Camp", "location"),
        "region": ("宁姆格福", "Limgrave", "location"),
        "pass": ("白松通行证", "Letter from Pine", "item"),
        "token": ("商人掉落的纪念章", "Merchant's Dropped Badge", "talisman"),
        "a": ("风岭村庄", "Breeze Hamlet", "location"),
        "b": ("风岭村庄", "Breeze Hamlet", "shield"),
    }
    return QueryPlanner(mention_resolver=MentionResolver(entities={
        eid: {"entity_id": eid, "name_zh": zh, "name_en": en, "entity_type": kind}
        for eid, (zh, en, kind) in names.items()
    }))


@pytest.mark.parametrize(("zh", "en", "kind", "route"), [
    ("宁姆格福商店里有哪些武器能买？", "Which weapons can I buy from shops in Limgrave?",
     "weapon", {"method": "merchant", "region": "limgrave"}),
    ("在商店能买到哪些盾牌", "What shields do the merchants sell?", "shield", {"method": "merchant"}),
    ("盖利德哪些盾牌能打怪掉？", "Which shields do enemies drop in Caelid?",
     "shield", {"method": "enemy_drop", "region": "caelid"}),
    ("从小怪身上掉的材料", "Materials dropped by monsters", "material", {"method": "enemy_drop"}),
    ("怪物会掉落哪些武器", "What weapons can drop from mobs?", "weapon", {"method": "enemy_drop"}),
    ("哪些护符是完成支线给的？", "What talismans are rewards for completing quests?",
     "talisman", {"method": "quest_reward"}),
    ("哪些武器可以从箱子里开出来", "Which weapons can be looted from a chest?", "weapon", {"method": "chest"}),
    ("地上能捡到的短剑", "Daggers found as ground pickups", "weapon", {"method": "pickup"}),
    ("宁姆格福能拿到哪些护符", "What talismans are obtainable in Limgrave?", "talisman", {"region": "limgrave"}),
    ("可购买且有前置要求的武器", "Purchasable weapons that have a prerequisite",
     "weapon", {"method": "merchant", "prerequisite": True}),
])
def test_source_first_and_reward_first_keep_structured_retrieval(planner, zh, en, kind, route):
    for query in (zh, en):
        plan = planner.plan(query)
        parsed = plan.diagnostics["query_conditions"]
        assert not parsed["issues"] and parsed["route"] == route
        assert plan.intent_name == "structured_filter" and plan.entity_types == (kind,)
        assert only_condition_target(parsed["description"]) and not plan.entity_anchor_ids


@pytest.mark.parametrize(("text", "amount", "operator"), [
    ("哪些法杖能花不到2,000卢恩买到", 2000, "lt"),
    ("Staves bought for less than 2,000 runes", 2000, "lt"),
    ("花一千五百卢恩以内能买到的盾", 1500, "le"),
    ("Which shields can be bought for 1500 runes or less?", 1500, "le"),
    ("能买到的短剑，价格在1500卢恩以内", 1500, "le"),
    ("哪些武器只要300卢恩就可以买到", 300, "eq"),
    ("Which weapons can I purchase for exactly 300 runes?", 300, "eq"),
])
def test_currency_stays_out_of_stat_conditions(text, amount, operator):
    parsed = parse_conditions(text)
    assert parsed.route == {"method": "merchant", "price": {"operator": operator, "value": amount}}
    assert not parsed.issues and not parsed.branches and only_condition_target(parsed.description)


@pytest.mark.parametrize("text", [
    "售价在500到1,000卢恩之间的护符", "护符价格至少500卢恩且不超过一千卢恩",
    "Talismans priced between 500 and 1,000 runes", "Talismans costing at most 1000 runes and at least 500 runes",
    "Talismans sold in shops and priced from 500 to 1000 runes", "售价五百卢恩到一千卢恩的护符",
    "护符售价不超过1000卢恩但不低于500卢恩",
])
def test_inclusive_price_interval_is_one_independently_removable_filter(text):
    parsed = parse_conditions(text)
    assert not parsed.issues and not parsed.branches and only_condition_target(parsed.description)
    assert parsed.route["price"] == {"operator": "between", "value": 500, "upper": 1000}
    prices = [item for item in parsed.applied if item["id"] == "route:price"]
    assert len(prices) == 1 and prices[0]["label_en"] == "500 ≤ Price ≤ 1000 runes"
    ignored = parse_conditions(text, ignored=("route:price",))
    assert not ignored.issues and "price" not in (ignored.route or {})


@pytest.mark.parametrize("text", [
    "Weapons priced between 1000 and 500 runes", "售价500.25卢恩的法杖", "武器售价500卢恩或600卢恩",
    "Weapons sold for -20 runes", "Weapons priced between 10 runes and 100 runes or less",
    "武器售价小于800卢恩且至少300卢恩", "Weapons priced above 200 runes and at most 500 runes",
    "Weapons sold after defeating the gatekeeper", "Weapons with prerequisite “Open the gates",
    "护符的前置为「关闭城门”", "法杖，地点「」且在商店出售", "Shields bought without completing a quest",
    "Weapons sold by merchants or dropped by monsters", "宁姆格福开箱或盖利德打怪掉的武器",
    'Weapons sold at "Pine Camp', "能在“青松营地买到的武器", "Shields with prerequisite Gate Letter",
    "What weapons drop from bosses?", "哪些材料是首领掉落的", "Weapons that enemies never drop",
    "怪物掉落的武器，售价500卢恩", "Weapons priced below 500 runes dropped by enemies",
    "武器不买只靠宝箱", "Weapons I do not have to buy",
])
def test_malformed_amounts_or_ambiguous_requirements_never_fall_back_to_a_weaker_filter(text):
    assert parse_conditions(text).issues


@pytest.mark.parametrize(("text", "key"), [
    ("我不想要商人卖的材料", "method"), ("Weapons not sold in shops", "method"),
    ("不要商店里出售的武器", "method"), ("Shields I can’t buy from vendors", "method"),
    ("不是小怪掉的材料", "method"), ("Materials excluding drops from enemies", "method"),
    ("非宁姆格福获取的武器", "region"), ("Weapons sold outside Limgrave", "region"),
    ("不在宁姆格福买到的护符", "region"), ("Talismans not sold in Limgrave", "region"),
    ("宁姆格福以外能拿到的护符", "region"), ("Weapons without a prerequisite", "prerequisite"),
])
def test_excluding_a_source_or_region_never_applies_its_positive_chip(text, key):
    parsed = parse_conditions(text)
    assert parsed.issues and key not in (parsed.route or {})
    assert all(item["id"] != f"route:{key}" for item in parsed.applied)


@pytest.mark.parametrize("text", [
    "武器升级花费500卢恩", "Upgrading daggers costs 800 runes", "敌人掉落500卢恩的机制", "Enemies drop 500 runes",
    "商人出售武器的剧情背景", "Lore behind the weapons merchants sell",
    "商店里买到的短剑流派怎么配装", "How to build around weapons sold by merchants",
    "商人的铃珠怎么获得", "Why do enemies drop items?", "宁姆格福的商人都在哪里", "How do I get to Limgrave?",
    "商人掉落的纪念章", "Green Dagger", "青松营地", "Pine Camp", "Where can I buy Green Dagger?",
])
def test_names_other_costs_and_explanations_do_not_imply_row_filters(planner, text):
    assert "route" not in planner.plan(text).diagnostics["query_conditions"]


@pytest.mark.parametrize(("text", "place"), [
    ("青松短剑能在青松营地买到吗", "青松营地"),
    ("青松短剑，能在「青松营地」买到吗", "青松营地"),
    ('Can I buy Green Dagger at "Pine Camp"?', "pine camp"),
    ("Green Dagger sold at Pine Camp", "pine camp"),
])
def test_verified_location_is_not_a_second_reward(planner, text, place):
    plan = planner.plan(text)
    assert plan.entity_anchor_ids == ("knife",)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["description"] and not parsed["issues"]
    assert parsed["route"] == {"method": "merchant", "location": place}
    ignored = planner.plan(SearchRequest(text, ignored_conditions=("route:location",)))
    assert ignored.entity_anchor_ids == ("knife",)
    assert ignored.diagnostics["query_conditions"]["route"] == {"method": "merchant"}
    disabled = planner.plan(SearchRequest(text, automatic_conditions=False))
    assert "route" not in disabled.diagnostics["query_conditions"]


@pytest.mark.parametrize("text", [
    "青松短剑能在白松通行证买到吗", "青松短剑能在风岭村庄买到吗", "武器能在远方的营地买到吗",
    "Weapons sold at Breeze Hamlet", "Weapons sold at Moon Camp", "青松营地的商人出售什么武器",
])
def test_ambiguous_non_place_and_unmarked_names_cannot_become_location_filters(planner, text):
    assert "location" not in planner.plan(text).diagnostics["query_conditions"].get("route", {})


@pytest.mark.parametrize(("text", "fragment"), [
    ("商店里买到的武器，带蓝色光环", "蓝色光环"), ("Weapons sold in shops with a blue halo", "blue halo"),
])
def test_merchant_scope_keeps_unrelated_description_in_the_search_query(planner, text, fragment):
    plan = planner.plan(text)
    assert plan.diagnostics["query_conditions"]["route"] == {"method": "merchant"}
    assert fragment in plan.request.query and plan.intent_name == "entity_detail"


def test_price_and_equipment_predicates_can_coexist_without_treating_the_price_as_an_upgrade_cost():
    parsed = parse_conditions("满强化重量低于5且价格低于500卢恩的武器")
    assert not parsed.issues and parsed.route == {"price": {"operator": "lt", "value": 500}}
    assert parsed.equipment["upgrade_level"] == "max"
    assert parsed.branches[0][0].field == "weight"


def test_manual_and_parsed_places_price_and_prerequisite_need_the_same_sourced_row(planner):
    text = 'Weapons sold at "Pine Camp" in Limgrave for 500–1000 runes with prerequisite “Letter from Pine”'
    request = SearchRequest(text, filters=StructuredFilters(location="North"),
                            catalog_regions=("Limgrave", "Caelid"), catalog_acquisition_types=("merchant", "chest"))
    plan = planner.plan(request)
    assert not plan.entity_anchor_ids and plan.intent_name == "structured_filter"
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and parsed["route"]["prerequisite"] == "letter from pine"
    query = RouteQuery.from_request(request, parsed["route"])
    row = {
        "region": "Limgrave", "location": "North gate of Pine Camp", "acquisition_type": "merchant",
        "source_refs": [{"record_id": "proof"}], "prerequisites": [{"summary_en": "Letter from Pine"}],
    }

    def price(*amounts):
        return [{"currency": "runes", "quantity": value} for value in amounts]

    for amount in (500, 680, 1000):
        assert query.matches(dict(row, requirements=price(amount)))
    good = dict(row, requirements=price(500))
    for wrong in (
        {"location": "Pine Camp"}, {"location": "North gate"}, {"region": "Caelid"},
        {"acquisition_type": "chest"}, {"source_refs": []}, {"prerequisites": [{"text": "Another letter"}]},
        {"prerequisites": [{"text": "Letter from Pine village"}]}, {"requirements": []},
        {"requirements": price(499)}, {"requirements": price(1001)}, {"requirements": price(500, 680)},
    ):
        assert not query.matches({**good, **wrong})
    conflict = replace(request, catalog_acquisition_types=("chest",))
    assert planner.plan(conflict).is_ambiguous
    with pytest.raises(ValueError):
        RouteQuery.from_request(conflict, parsed["route"])
    relaxed = replace(request, ignored_conditions=("route:location", "route:prerequisite"))
    remaining = RouteQuery.from_request(relaxed, planner.plan(relaxed).diagnostics["query_conditions"]["route"])
    assert remaining.matches(dict(good, location="North gate", prerequisites=[]))
    assert not remaining.matches(dict(good, location="Pine Camp"))

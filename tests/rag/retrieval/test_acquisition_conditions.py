from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.acquisition_language import canonical_catalog_regions
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


def test_catalogue_region_aliases_resolve_only_to_existing_dataset_keys():
    available = {"Altus": "亚坛高原", "Scadu Altus": "幽影亚坛", "Limgrave": "宁姆格福", "C": "白崖"}
    assert canonical_catalog_regions(["宁姆格福", "Limgrave", "altus plateau", "白崖"], available) == [
        "Limgrave", "Altus", "C",
    ]
    assert canonical_catalog_regions(["亚坛高原", "Scadu Altus"], tuple(available)) == ["Altus", "Scadu Altus"]
    assert canonical_catalog_regions(["Liurnia"], ("湖之利耶尼亚",)) == ["湖之利耶尼亚"]
    assert canonical_catalog_regions([], {}) == []
    for values in (["?unknown"], ["Limgrave", "Liurnia"], [" "], ["坛"]):
        with pytest.raises(ValueError, match="区域"):
            canonical_catalog_regions(values, available)
    repeated = {"X": "云峰", "Y": "云峰"}
    with pytest.raises(ValueError, match="多个"):
        canonical_catalog_regions(["云峰"], repeated)
    assert canonical_catalog_regions(["Y"], repeated) == ["Y"]


@pytest.mark.parametrize(("text", "region", "method", "kind"), [
    ("在宁姆格福商人处能买到的武器", "limgrave", "merchant", "weapon"),
    ("盖利德的敌人掉落的盾牌", "caelid", "enemy_drop", "shield"),
    ("从湖之利耶尼亚的宝箱获得的护符", "liurnia", "chest", "talisman"),
    ("亚坛高原可以拾取的武器", "altus", "pickup", "weapon"),
    ("weapons sold by merchants in Limgrave", "limgrave", "merchant", "weapon"),
    ("shields dropped by enemies in Liurnia of the Lakes", "liurnia", "enemy_drop", "shield"),
    ("talismans from chests in Scadu Altus", "scadu altus", "chest", "talisman"),
    ("weapons from merchants in Altus Plateau", "altus", "merchant", "weapon"),
])
def test_acquisition_nouns_keep_the_requested_category(text, region, method, kind):
    plan = QueryPlanner().plan(text)
    conditions = plan.diagnostics["query_conditions"]
    assert not conditions["issues"]
    assert conditions["route"] == {"region": region, "method": method}
    assert only_condition_target(conditions["description"])
    assert plan.intent_name == "structured_filter"
    assert plan.entity_types == (kind,)


@pytest.mark.parametrize(("query", "op", "value"), [
    ("售价不超过五百卢恩的武器", "le", 500),
    ("在宁姆格福可以买到的武器，价格低于1000卢恩", "lt", 1000),
    ("商人售卖，2500卢恩以内的武器", "le", 2500),
    ("weapons sold in Limgrave for under 500 runes", "lt", 500),
    ("weapons costing at most 1,500 runes", "le", 1500),
    ("weapons costing exactly 30 runes", "eq", 30),
])
def test_merchant_price_does_not_turn_into_an_equipment_stat(query, op, value):
    parsed = parse_conditions(query)
    assert not parsed.issues
    assert parsed.as_dict()["route"]["price"] == {"operator": op, "value": value}
    assert not parsed.branches
    assert only_condition_target(parsed.description)
    assert "route:price" in {chip["id"] for chip in parsed.applied}


@pytest.mark.parametrize("query", [
    "宁姆格福或盖利德商人出售的武器", "掉落或购买的武器",
    "需要前置的相反情况，无前置的商人物品", "没有前置条件的武器",
    "weapons sold in Limgrave without prerequisites", "weapons sold for under -1 runes",
    "击败首领之后才能买的武器", "售价不超过300美元的武器",
])
def test_unprovable_or_conflicting_route_does_not_degrade_to_broad_recall(query):
    assert parse_conditions(query).issues


def test_route_expressions_are_not_entity_mentions_and_are_reversible():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "place": {"entity_id": "place", "name_zh": "宁姆格福", "name_en": "Limgrave",
                  "entity_type": "location"},
        "item": {"entity_id": "item", "name_en": "Autumn Blade", "entity_type": "weapon"},
        "name": {"entity_id": "name", "name_zh": "流浪商人的铃珠", "entity_type": "item"},
    }))
    text = 'Autumn Blade sold in Limgrave for at most 900 runes'
    plan = planner.plan(text)
    assert plan.entity_anchor_ids == ("item",)
    assert plan.diagnostics["query_conditions"]["route"]["region"] == "limgrave"
    ignored = planner.plan(SearchRequest(text, ignored_conditions=("route:region",)))
    assert "region" not in ignored.diagnostics["query_conditions"]["route"]
    assert not planner.plan(SearchRequest(text, automatic_conditions=False)).diagnostics[
        "query_conditions"
    ].get("route")
    for name in ("流浪商人的铃珠", "Limgrave", "宁姆格福"):
        exact = planner.plan(name)
        assert exact.entity_anchor_ids
        assert "route" not in exact.diagnostics["query_conditions"]
    assert not parse_conditions("how do I get this?").applied
    assert not parse_conditions("在哪里买").applied

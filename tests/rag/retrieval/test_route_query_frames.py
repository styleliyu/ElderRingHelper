"""Route filters must respect names, exclusions and genuine descriptive clauses."""
from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryPlanner, SearchRequest
from elden_rag.retrieval.conditions import only_condition_target, parse_conditions
from elden_rag.retrieval.mention import MentionResolver


@pytest.fixture
def planner():
    return QueryPlanner(mention_resolver=MentionResolver(entities={
        "blade": {"entity_id": "blade", "name_zh": "水纹短剑", "name_en": "Ripple Leaf", "entity_type": "weapon"},
        "badge": {"entity_id": "badge", "name_zh": "商人出售的徽记", "entity_type": "item"},
        "token": {"entity_id": "token", "name_zh": "非商人出售的武器", "entity_type": "item"},
        "limgrave": {"entity_id": "limgrave", "name_zh": "宁姆格福", "entity_type": "location"},
        "pass": {"entity_id": "pass", "name_zh": "白松通行证", "entity_type": "item"},
        "pass_key": {"entity_id": "pass_key", "name_zh": "白松通行证钥匙", "entity_type": "item"},
    }))


@pytest.mark.parametrize("query", [
    "不从商人处购买的武器", "非商人出售的武器", "不靠小怪掉落的材料",
    "除了商人出售以外的武器", "不能通过商人购买的武器", "排除宝箱获得的短剑",
    "武器，别从商人处购买", "不在宁姆格福商人处购买的武器", "并非通过宝箱获得的材料",
])
def test_negative_source_is_never_applied_as_a_positive_filter(query):
    parsed = parse_conditions(query)
    assert parsed.issues
    assert "method" not in (parsed.route or {})
    assert not any(chip["id"] == "route:method" for chip in parsed.applied)


def test_positive_correction_and_exact_names_take_precedence(planner):
    corrected = parse_conditions("不是商人出售而是宝箱获得的武器")
    assert not corrected.issues and corrected.route == {"method": "chest"}
    for query, eid in (("非商人出售的武器", "token"), ("商人出售的徽记", "badge")):
        plan = planner.plan(query)
        assert plan.entity_anchor_ids == (eid,) and not plan.is_ambiguous
        assert "route" not in plan.diagnostics["query_conditions"]
    plan = planner.plan("商人出售的徽记能在宁姆格福捡到吗")
    assert plan.entity_anchor_ids == ("badge",)
    assert plan.diagnostics["query_conditions"]["route"] == {"method": "pickup", "region": "limgrave"}


@pytest.mark.parametrize(("query", "kind", "method"), [
    ("商人出售", "weapon", "merchant"),
    ("商人出售，重量低于4", "weapon", "merchant"),
    ("可以从宝箱获得", "weapon", "chest"),
    ("小怪掉落", "material", "enemy_drop"),
    ("敌人掉落，来自宁姆格福", "material", "enemy_drop"),
    ("Sold by vendors", "talisman", "merchant"),
])
def test_manual_result_class_supplies_a_missing_subject(planner, query, kind, method):
    plan = planner.plan(SearchRequest(query, entity_types=(kind,)))
    conditions = plan.diagnostics["query_conditions"]
    assert not conditions["issues"] and conditions["route"]["method"] == method
    assert plan.entity_types == (kind,) and plan.intent_name == "structured_filter"
    assert only_condition_target(conditions["description"])
    disabled = planner.plan(SearchRequest(query, entity_types=(kind,), automatic_conditions=False))
    assert not disabled.diagnostics["query_conditions"].get("route")
    assert disabled.entity_types == (kind,)


@pytest.mark.parametrize(("query", "method"), [
    ("水纹短剑能买到吗", "merchant"), ("水纹短剑，商人出售", "merchant"),
    ("商人出售的水纹短剑", "merchant"), ("水纹短剑能从宝箱获得吗", "chest"),
    ("Ripple Leaf dropped by enemies", "enemy_drop"),
])
def test_resolved_name_can_be_the_subject_without_becoming_a_category(planner, query, method):
    plan = planner.plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and parsed["route"] == {"method": method}
    assert plan.entity_anchor_ids == ("blade",) and not parsed["weapon_types"]
    assert "水纹短剑" in plan.request.query or "ripple leaf" in plan.request.query
    for request in (SearchRequest(query, ignored_conditions=("route:method",)),
                    SearchRequest(query, automatic_conditions=False)):
        assert not planner.plan(request).diagnostics["query_conditions"].get("route")


@pytest.mark.parametrize("query", [
    "水纹短剑在哪里买到", "哪里可以购买水纹短剑", "水纹短剑怎么获得",
    "Where can I buy Ripple Leaf?", "How do I purchase Ripple Leaf?",
])
def test_ordinary_location_questions_keep_name_lookup(planner, query):
    plan = planner.plan(SearchRequest(query, entity_types=("weapon",)))
    assert plan.entity_anchor_ids == ("blade",)
    assert not plan.diagnostics["query_conditions"].get("route")


@pytest.mark.parametrize(("query", "types", "slots", "weapons", "fragment"), [
    ("商人出售的头盔，带蓝色纹路", ("armor",), ("head",), (), "蓝色纹路"),
    ("头盔，商人出售，带蓝色纹路", ("armor",), ("head",), (), "蓝色纹路"),
    ("带蓝色纹路的头盔，商人出售", ("armor",), ("head",), (), "蓝色纹路"),
    ("手部防具，重量低于4，边缘发光", ("armor",), ("arms",), (), "边缘发光"),
    ("重量小于6的头盔或护腿，带金色纹路", ("armor",), ("head", "legs"), (), "金色纹路"),
    ("商人出售的头盔和护腿，带蓝色纹路", ("armor",), ("head", "legs"), (), "蓝色纹路"),
    ("短剑，重量小于6，带黄色纹路", ("weapon",), (), (1,), "黄色纹路"),
    ("小怪掉落的材料，能做药", ("material",), (), (), "做药"),
    ("武器，商人出售，带蓝色纹路", ("weapon",), (), (), "蓝色纹路"),
    ("Daggers sold by vendors, with yellow markings", ("weapon",), (), (1,), "yellow markings"),
])
def test_a_separate_description_preserves_explicit_categories(query, types, slots, weapons, fragment):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.entity_types == types
    assert parsed.armor_slots == slots and parsed.weapon_types == weapons
    assert fragment in parsed.description and not only_condition_target(parsed.description)


@pytest.mark.parametrize("query", [
    "商人出售的头盔或宝箱里的护腿，带蓝色纹路",
    "重量小于2的头盔或重量大于5的护腿，带蓝色纹路",
])
def test_a_description_cannot_join_different_constraints_from_separate_branches(query):
    assert parse_conditions(query).issues


@pytest.mark.parametrize("query", [
    "头盔，护腿，重量低于4", "重量不到4的头盔,护腿",
    "重量低于4的头盔，护腿，带蓝纹", "Helmets, greaves weighing less than 4",
])
def test_a_comma_separated_list_keeps_the_last_member(query):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.armor_slots == ("head", "legs")


@pytest.mark.parametrize(("query", "kind", "method"), [
    ("哪些武器是开宝箱获得的", "weapon", "chest"),
    ("材料中哪些是小怪掉落的", "material", "enemy_drop"),
])
def test_copula_next_to_a_method_is_not_a_description(query, kind, method):
    parsed = parse_conditions(query)
    assert not parsed.issues and parsed.route == {"method": method}
    assert parsed.entity_types == (kind,) and only_condition_target(parsed.description)


@pytest.mark.parametrize("query", [
    "白松通行证，前置为「白松通行证」",
    "前置为「白松通行证」的白松通行证",
    "前置为「白松通行证」，  白松通行证",
    "白 松 通行证，  前置为「白松通行证」",
])
def test_a_target_mention_masks_its_own_span_only(planner, query):
    plan = planner.plan(query)
    parsed = plan.diagnostics["query_conditions"]
    assert not parsed["issues"] and parsed["route"] == {"prerequisite": "白松通行证"}
    assert plan.entity_anchor_ids == ("pass",)
    assert only_condition_target(parsed["description"])
    assert plan.request.query.count("白松通行证") == 1


def test_qualifier_name_does_not_steal_a_longer_target_or_a_second_qualifier(planner):
    plan = planner.plan("前置为「白松通行证」的白松通行证钥匙")
    assert plan.entity_anchor_ids == ("pass_key",)
    assert plan.diagnostics["query_conditions"]["route"] == {"prerequisite": "白松通行证"}
    repeated = planner.plan("前置为「白松通行证」，前置为「白松通行证」的武器")
    assert not repeated.entity_anchor_ids
    assert repeated.diagnostics["query_conditions"]["route"] == {"prerequisite": "白松通行证"}

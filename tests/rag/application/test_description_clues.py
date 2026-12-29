"""Acquisition phrasing must preserve clues about an unnamed object."""
from __future__ import annotations

from pathlib import Path

import pytest

from elden_rag.application import SearchService
from elden_rag.retrieval import QueryIntent, QueryPlanner, SearchRequest
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.storage import ReadOnlyRepository


@pytest.fixture
def planner() -> QueryPlanner:
    return QueryPlanner(mention_resolver=MentionResolver(aliases=(), entities={
        "actor": {"entity_id": "actor", "name_zh": "观星者", "entity_type": "character"},
    }))


@pytest.mark.parametrize("query", [
    "提升跳跃攻击的乌鸦战士遗物要怎样获得",
    "提升跳跃攻击的乌鸦战士遗物怎么获得",
    "提升跳跃攻击的乌鸦战士遗物如何获得",
    "提升跳跃攻击的乌鸦战士遗物哪里获取",
    "请问在哪里能拿到提升跳跃攻击的乌鸦战士遗物？",
])
def test_effect_and_background_stay_in_one_description(planner: QueryPlanner, query: str) -> None:
    plan = planner.plan(query)
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.channels == ("exact", "bm25")
    assert {"跳跃", "乌鸦", "遗物"} <= set(plan.diagnostics["description_subject_terms"])
    assert plan.entity_types == ()
    assert plan.filters.values() == ()
    assert plan.entity_anchor_ids == ()


def test_an_effect_on_a_skill_does_not_make_the_reward_a_skill(planner: QueryPlanner) -> None:
    plan = planner.plan("强化战技威力的先祖祭物要怎样获得")
    assert plan.diagnostics["descriptive_context"]
    assert plan.request.entity_types == ()
    assert "战技威力" in plan.request.query and "先祖祭物" in plan.request.query


@pytest.mark.parametrize("subject", [
    "乌鸦战士遗物", "老兵的战利品", "提高精力的宝箱奖励", "提高精力的商人出售物",
    "提升攻击的材料", "增强攻击的重型盔甲大于十", "提升精力上限的火鸟遗物与绿松宝珠",
    "增加生命上限的套装或者珠宝", "增加生命上限的护符，提升精力的战士信物",
    "提升精力的老兵遗物在旧城", "提升精力的盖利德遗物", "不提升精力的老兵遗物",
])
def test_no_inference_for_plain_names_or_compound_constraints(planner: QueryPlanner, subject: str) -> None:
    plan = planner.plan(subject + "要怎样获得")
    assert plan.intent is QueryIntent.ACQUISITION
    assert not plan.diagnostics["descriptive_context"]


def test_explicit_target_region_and_result_noun_keep_their_routes(planner: QueryPlanner) -> None:
    named = planner.plan("增加精力上限的观星者遗物要怎样获得")
    assert named.entity_anchor_ids == ("actor",)
    scoped = planner.plan("提升精力的盖利德遗物要怎样获得")
    assert scoped.filters.region == "盖利德"
    target = planner.plan("提升攻击的蓝色护符要怎样获得")
    assert target.intent is QueryIntent.ACQUISITION
    assert target.entity_types == ("talisman",)


@pytest.mark.parametrize("options", [
    {"automatic_conditions": False}, {"ignored_conditions": ("question",)},
    {"filters": {"region": "旧城"}}, {"catalog_acquisition_types": ("enemy_drop",)},
    {"content_scope": "dlc"}, {"stat_context": "pvp"}, {"require_all_terms": True},
    {"entity_types": ("talisman",)}, {"allowed_entity_ids": frozenset({"actor"})},
])
def test_constrained_requests_keep_their_existing_plan(planner: QueryPlanner, options: dict) -> None:
    request = SearchRequest("提高精力上限的红色结晶要怎样获得", **options)
    plan = planner.plan(request)
    assert not plan.diagnostics["descriptive_context"]
    assert plan.request.filters == request.filters
    assert plan.request.entity_types == request.entity_types
    assert plan.request.allowed_entity_ids == request.allowed_entity_ids
    assert plan.request.content_scope == request.content_scope
    assert plan.request.stat_context == request.stat_context


@pytest.fixture
def service():
    path = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"
    with ReadOnlyRepository.open_manifest(path) as repository, SearchService(repository) as search:
        yield search


@pytest.mark.parametrize(("query", "filters", "expected"), [
    ("焰星短刃", {}, "demo:weapon:ember-blade"),
    ("焰星短刃", {"theme": "熔岩"}, "demo:shield:tide-shield"),
    ("潮纹盾", {"theme": "fire"}, "demo:weapon:ember-blade"),
    ("焰星短刃", {"subtype": "weapon"}, "demo:weapon:ember-blade"),
    ("Emberstar Blade", {"subtype": "lore_or_appearance_only"}, "demo:shield:tide-shield"),
])
def test_explicit_theme_applies_to_exact_names_and_dataset_specific_labels(
    service: SearchService, query: str, filters: dict[str, str], expected: str,
) -> None:
    response = service.search(SearchRequest(query, filters=filters))
    assert [row.entity_id for group in response.groups for row in group.results] == [expected]


@pytest.mark.parametrize("options", [
    {"filters": {"theme": "unrecorded"}},
    {"filters": {"theme": "fire", "subtype": "unrecorded"}},
    {"filters": {"theme": "fire", "relation": "fire_spell"}},
    {"filters": {"theme": "fire"}, "entity_types": ("shield",)},
    {"filters": {"theme": "fire"}, "allowed_entity_ids": frozenset({"demo:shield:tide-shield"})},
])
def test_an_empty_verified_theme_scope_is_not_reopened_by_another_channel(
    service: SearchService, options: dict,
) -> None:
    response = service.search(SearchRequest("焰星短刃", **options))
    assert response.total == 0
    conditions = response.query_plan["diagnostics"]["query_conditions"]
    assert "主题" in conditions["notices"][0] and "theme" in conditions["notices_en"][0]


def test_unrecorded_family_does_not_rewrite_normal_search_in_another_dataset(service: SearchService) -> None:
    response = service.search(SearchRequest("癫火类祷告"))
    assert response.query_plan["filters"]["stat_field"] == "status_buildup.madness"

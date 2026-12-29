"""Result nouns inside Chinese acquisition questions with a descriptive subject."""
from __future__ import annotations

import pytest

from elden_rag.retrieval import QueryIntent, QueryPlanner, SearchRequest
from elden_rag.retrieval.base import StructuredFilters
from elden_rag.retrieval.mention import MentionResolver


_QUESTION = "增加精力上限的金色琉璃升级饰品在哪里能拿到"


@pytest.fixture
def planner() -> QueryPlanner:
    resolver = MentionResolver(aliases=(), entities={
        "actor": {"entity_id": "actor", "name_zh": "观星者", "entity_type": "character"},
        "spell": {"entity_id": "spell", "name_zh": "霜月的祷告", "entity_type": "incantation"},
    })
    return QueryPlanner(mention_resolver=resolver)


@pytest.mark.parametrize(("query", "kind"), [
    (_QUESTION, "talisman"),
    ("大幅提高生命上限的白色圆形饰品应去哪里取得", "talisman"),
    ("想让精力回得更快，鸟形的护符应到什么地点寻找", "talisman"),
    ("想让精力回得更快，鸟形护符应到什么地点寻找", "talisman"),
    ("请问哪里能拿到增加生命上限的金色饰品？", "talisman"),
    ("提升魔法攻击力的蓝色护符在哪里能拿到", "talisman"),
    ("能格挡魔法的盾牌怎么获得", "shield"),
    ("恢复生命的祷告在哪里获得", "incantation"),
    ("减少消耗的蓝色魔法怎么获得", "sorcery"),
    ("能召唤两名侍者的骨灰怎样入手", "spirit_ash"),
    ("提升攻击力的武器在哪里能获得", "weapon"),
    ("飞鸟外形的护符在哪", "talisman"),
    ("增加精力上限的蓝色护符怎么拿", "talisman"),
    ("能反弹魔法的盾牌获取地点", "shield"),
])
def test_result_noun_survives_obtain_question(planner: QueryPlanner, query: str, kind: str) -> None:
    plan = planner.plan(SearchRequest(query, limit=80, retain_results=True))
    assert plan.entity_types == (kind,)
    assert plan.request.entity_types == (kind,)
    assert plan.filters.values() == ()
    assert plan.diagnostics["explicit_entity_types"] is False
    assert not plan.diagnostics["query_conditions"]["applied"]


def test_acquisition_route_and_description_route_are_kept(planner: QueryPlanner) -> None:
    assert planner.plan(_QUESTION).intent is QueryIntent.ENTITY_DETAIL
    assert planner.plan("大幅提高生命上限的白色圆形饰品应去哪里取得").intent is QueryIntent.ACQUISITION


@pytest.mark.parametrize("query", [
    "在学院教授魔法的旅人在哪里能拿到",
    "霜月的护符在哪里能拿到",
    "增加生命上限的古老赠礼在哪里能拿到",
    "增加精力的护符，提升生命的祷告在哪里能拿到",
    "增加生命的护符及蓝色祷告在哪里能拿到",
    "能够增加生命上限的护符和魔法在哪里能拿到",
    "增加生命上限的装备或者强化饰品应去哪里取得",
    "哪里能拿到增加精力的金色饰品在哪里能拿到",
    "制作提升攻击的金色饰品应去哪里取得",
    "增加生命的护符需要什么材料",
    "不要增加生命值的金色饰品应去哪里取得",
    "没有前置的金色饰品应去哪里取得",
    "可以从商人购买的金色饰品在哪里能拿到",
    "重量小于三的金色饰品在哪里能拿到",
    "提升魔法威力的护符如何入手",
])
def test_skip_unclear_compound_or_constrained_questions(planner: QueryPlanner, query: str) -> None:
    assert planner.plan(query).entity_types == ()


@pytest.mark.parametrize(("query", "anchor"), [
    ("增加精力上限的观星者的金色饰品在哪里能拿到", "actor"),
    ("增加生命上限的霜月的祷告在哪里能拿到", "spell"),
])
def test_name_anchor_is_not_reinterpreted_as_a_class(planner: QueryPlanner, query: str, anchor: str) -> None:
    plan = planner.plan(query)
    assert plan.entity_anchor_ids == (anchor,)
    assert plan.entity_types == ()


@pytest.mark.parametrize("options", [
    {"automatic_conditions": False}, {"ignored_conditions": ("type",)},
    {"ignored_conditions": ("question",)}, {"filters": StructuredFilters(region="旧城")},
    {"manual_weapon_types": (12,)}, {"manual_armor_slots": ("legs",)},
    {"catalog_regions": ("旧城",)}, {"catalog_acquisition_types": ("enemy_drop",)},
    {"content_scope": "dlc"}, {"stat_context": "pve"}, {"allowed_entity_ids": frozenset({"spell"})},
    {"require_all_terms": True}, {"semantic_queries": ("篝火",)},
])
def test_manual_scope_or_disabled_inference_is_respected(planner: QueryPlanner, options: dict[str, object]) -> None:
    assert planner.plan(SearchRequest(_QUESTION, **options)).entity_types == ()


def test_respect_explicit_type_guide_mode_and_missing_resolver(planner: QueryPlanner) -> None:
    assert planner.plan(_QUESTION, entity_types=("weapon",)).entity_types == ("weapon",)
    guide = QueryPlanner(mention_resolver=planner.mention_resolver, guide_text=True)
    assert guide.plan(_QUESTION).entity_types == ()
    assert QueryPlanner().plan(_QUESTION).entity_types == ()

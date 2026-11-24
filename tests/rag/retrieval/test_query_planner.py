"""Contract tests for the deterministic P1-T9 query planner."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.base import SearchRequest, StructuredFilters

from elden_rag.retrieval import (
    QueryIntent,
    QueryPlanner,
    load_query_rules,
    plan_query,
)


ROOT = Path(__file__).resolve().parents[3]


def _content_planner() -> QueryPlanner:
    resolver = MentionResolver(
        aliases=(),
        entities={
            "actor": {"entity_id": "actor", "name_zh": "观星者", "entity_type": "character"},
            "spell": {"entity_id": "spell", "name_zh": "霜月的祷告", "entity_type": "incantation"},
        },
    )
    return QueryPlanner(mention_resolver=resolver)


@pytest.mark.parametrize("query", [
    "在荒野教授魔法的旅人",
    "为旧日王朝寻找继承人的旅者",
    "旅人说我们能够继续前行",
    "观星者研究魔法学院",
    "旅人担心修习魔法会改变命运吗",
])
def test_descriptions_use_content_without_inferred_type_exclusion(query: str) -> None:
    plan = _content_planner().plan(query)
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.entity_types == ()
    assert plan.filters.values() == ()
    assert plan.channels == ("exact", "bm25")


def test_description_cannot_cancel_explicit_type_or_structured_filter() -> None:
    planner = _content_planner()
    query = "在荒野教授魔法的旅人"
    scoped = planner.plan(SearchRequest(query, entity_types=("sorcery",)))
    assert scoped.entity_types == ("sorcery",)
    constrained = planner.plan(SearchRequest(query, filters=StructuredFilters(stat_field="fp_cost")))
    assert constrained.intent is QueryIntent.STRUCTURED_FILTER
    assert constrained.filters.stat_field == "fp_cost"


@pytest.mark.parametrize("query", [
    "消耗专注值并释放扇形冲击的碎片是什么",
    "使用专注值让附近的人恢复血量的道具是哪种",
    "消耗耐力后持续喷火的装置叫什么",
])
def test_resource_cues_inside_identification_descriptions_are_not_numeric_filters(query) -> None:
    planner = _content_planner()
    plan = planner.plan(query)
    assert plan.intent is QueryIntent.ENTITY_DETAIL
    assert plan.filters.values() == ()
    constrained = planner.plan(SearchRequest(query, filters={"stat_field": "fp_cost"}))
    assert constrained.intent is QueryIntent.STRUCTURED_FILTER
    assert constrained.filters.stat_field == "fp_cost"


@pytest.mark.parametrize("query,field", [
    ("观星者的专注值消耗是什么", "fp_cost"),
    ("观星者的重量是多少", "weight"),
    ("观星者的物理攻击力是什么", "damage_types.physical"),
])
def test_actual_numeric_properties_keep_their_route(query, field) -> None:
    plan = _content_planner().plan(query)
    assert plan.intent is QueryIntent.STRUCTURED_FILTER
    assert plan.filters.stat_field == field


def test_literal_names_and_acquisition_questions_keep_their_routes() -> None:
    planner = _content_planner()
    assert planner.plan("霜月的祷告").intent is QueryIntent.EXACT_ENTITY
    # A known full name already identifies the lookup. Its type words must
    # not exclude another entity sharing that name.
    assert planner.plan("霜月的祷告").entity_types == ()
    assert planner.plan("旅者的短剑在哪里").intent is QueryIntent.ACQUISITION
    assert planner.plan("回声短剑QX19").intent is QueryIntent.EXACT_ENTITY


def test_a_type_word_inside_a_misspelled_english_name_is_not_an_entity_anchor():
    resolver = MentionResolver(entities={
        "generic": {"entity_id": "generic", "name_zh": "巨剑", "name_en": "Greatsword", "entity_type": "weapon"},
    })
    planner = QueryPlanner(mention_resolver=resolver)
    plan = planner.plan("Banshed Knight's Greatsword")
    assert plan.intent is QueryIntent.EXACT_ENTITY
    assert not plan.entity_anchor_ids and not plan.form_anchor_ids and not plan.identity_anchor_ids
    assert plan.mention_matches
    assert planner.plan("Greatsword").entity_anchor_ids == ("generic",)
    question = planner.plan("What is the Greatsword")
    assert question.intent is QueryIntent.ENTITY_DETAIL
    assert question.entity_anchor_ids == ("generic",)


def test_dev_golden_intents_are_classified_without_database_access() -> None:
    planner = QueryPlanner()
    records = [
        json.loads(line)
        for line in (ROOT / "evals" / "p1" / "dev.jsonl").read_text(encoding="utf-8").splitlines()
    ]

    assert len(records) == 96
    mismatches = [
        (record["query_id"], record["intent"], planner.plan(record["query"]).intent.value)
        for record in records
        if planner.plan(record["query"]).intent.value != record["intent"]
    ]
    assert mismatches == []


def test_specialized_routes_keep_structured_filters_explainable() -> None:
    planner = QueryPlanner()

    acquisition = planner.plan("黑刀在哪里")
    assert acquisition.intent is QueryIntent.ACQUISITION
    assert acquisition.anchor == "黑刀"
    assert acquisition.channels == ("exact", "structured", "bm25")

    theme = planner.plan("会造成火焰伤害的夜与火之剑")
    assert theme.intent is QueryIntent.THEME
    assert theme.filters.theme == "fire"
    assert theme.filters.relation == "actual_fire_damage"
    assert theme.anchor == "夜与火之剑"
    assert theme.relationship_enabled is False

    stats = planner.plan("黑刀的属性要求")
    assert stats.intent is QueryIntent.STRUCTURED_FILTER
    assert stats.filters.stat_field == "requirements"
    assert stats.anchor == "黑刀"

    frost = planner.plan("冻伤武器")
    assert frost.intent is QueryIntent.STRUCTURED_FILTER
    assert frost.filters.stat_field == "status_buildup.frost"
    assert frost.entity_types == ("weapon",)

    magic = planner.plan("有魔力攻击力的大剑")
    assert magic.filters.stat_field == "damage_types.magic"
    assert magic.entity_types == ("weapon",)


def test_multi_keyword_plan_tries_full_coverage_before_partial_terms() -> None:
    plan = plan_query("黑刀 阴谋之夜")

    assert plan.intent is QueryIntent.MULTI_KEYWORD
    assert plan.request is not None
    assert plan.request.require_all_terms is False
    assert plan.keywords == ("黑刀", "阴谋之夜")
    assert plan.coverage_passes[0].require_all_terms is True
    assert plan.coverage_passes[0].terms == plan.keywords
    assert all(step.label == "partial_terms" for step in plan.coverage_passes[1:])


def test_ambiguity_and_empty_results_are_explicit() -> None:
    planner = QueryPlanner()

    ambiguous = planner.plan("拉塔恩")
    assert ambiguous.status == "ambiguous"
    assert ambiguous.is_ambiguous
    assert ambiguous.ambiguous_terms == ("拉塔恩",)

    empty = planner.plan("月光自动步枪")
    assert empty.status == "empty"
    assert empty.request is None
    assert empty.channels == ()


def test_scope_only_qualifier_resolves_shared_name_without_guessing_the_dlc_form():
    rows = {
        name: {"entity_id": name, "entity_type": "boss", "name_zh": "旧王", "identity_id": "royal",
               "form_id": name, "is_dlc": scope}
        for name, scope in (("base", False), ("late", True), ("phase", True), ("unknown", None))
    }
    planner = QueryPlanner(mention_resolver=MentionResolver(entities=rows))
    for query in ("旧王（本体）", "本体的旧王"):
        plan = planner.plan(query)
        assert plan.intent is QueryIntent.EXACT_ENTITY
        assert plan.request.query == "旧王"
        assert plan.request.allowed_entity_ids == {"base"}
        assert not plan.diagnostics["query_conditions"]["issues"]
    assert planner.plan("旧王（DLC）").is_ambiguous
    manual = planner.plan(SearchRequest("旧王", content_scope="base"))
    assert manual.request.allowed_entity_ids == {"base"}
    revoked = planner.plan(SearchRequest("旧王（本体）", ignored_conditions=("scope",)))
    assert revoked.is_ambiguous and revoked.content_scope == "all"
    assert revoked.request.query == "旧王"
    conflict = planner.plan(SearchRequest("旧王（本体）", content_scope="dlc"))
    assert conflict.diagnostics["query_conditions"]["issues"]


def test_relationship_layer_is_opt_in_and_scope_context_are_parsed() -> None:
    planner = QueryPlanner()

    relationship = planner.plan("菈妮和伊吉是什么关系")
    assert relationship.intent is QueryIntent.RELATIONSHIP
    assert relationship.relationship_enabled
    assert relationship.keywords == ("菈妮", "伊吉")

    question = planner.plan("赛尔维斯与菈妮敌对吗")
    assert question.intent is QueryIntent.RELATIONSHIP
    assert question.relationship_enabled
    assert question.keywords == ("赛尔维斯", "菈妮")

    ordinary = planner.plan("黑刀")
    assert ordinary.relationship_enabled is False

    scoped = planner.plan("DLC远方之恢复")
    assert scoped.content_scope == "dlc"
    assert scoped.anchor == "远方之恢复"

    pvp = planner.plan("火焰啊赐予我力量PvP专用数值")
    assert pvp.stat_context == "pvp"
    assert pvp.filters.stat_field is None


def test_rules_are_versioned_and_unknown_question_uses_generic_fallback() -> None:
    rules = load_query_rules()
    assert rules.schema_version == 1
    assert rules.config_version == "p1-query-rules-v1"
    assert "," in rules.separators
    assert len(rules.sha256) == 64

    fallback = QueryPlanner(rules).plan("这个为什么完全没有对应内容")
    assert fallback.intent is QueryIntent.GENERIC
    assert fallback.fallback is True

    explicit = QueryPlanner(rules).plan("黑刀", filters={"theme": "fire"})
    assert explicit.intent is QueryIntent.THEME
    assert explicit.relationship_enabled is False

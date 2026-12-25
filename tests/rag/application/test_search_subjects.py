"""Routing must preserve explicit scope and checkable conditions."""
from __future__ import annotations

import pytest

from elden_rag.application.search_subjects import focus_question
from elden_rag.retrieval.base import SearchRequest, StructuredFilters
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


def _route(text: str, **options):
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "blade": dict(entity_id="blade", entity_type="weapon", name_zh="寒铁大剑", name_en="Cold Iron Blade"),
        "club": dict(entity_id="club", entity_type="weapon", name_zh="锈蚀铁锤", name_en="Rusted Maul"),
    }))
    request = SearchRequest(text, **options)
    return focus_question(planner.plan(request), request)


@pytest.mark.parametrize(("query", "channels"), [
    ("Where can I get Cold Iron Blade?", ("exact", "structured")),
    ("寒铁大剑哪里获得", ("exact", "structured")),
    ("寒铁大剑的力量需求是多少", ("exact",)),
    ("Show me the entry for Cold Iron Blade.", ("exact",)),
    ("寒铁大剑的战技是什么", ("exact",)),
])
def test_ask_about_one_item_retrieves_that_item(query, channels):
    plan = _route(query)
    assert plan.request.allowed_entity_ids == frozenset({"blade"})
    assert plan.original_query == SearchRequest(query).query
    assert plan.channels == channels
    assert not plan.diagnostics["descriptive_context"]
    assert not plan.diagnostics["query_conditions"]["branches"]


@pytest.mark.parametrize("text", [
    "想去银叶庭院打决斗，入口在什么地方？",
    "搜银叶庭院这个地点，别跳到攻略",
])
def test_named_guide_places_do_not_require_game_acquisition_tables(text):
    resolver = MentionResolver(entities={
        "place": dict(entity_id="place", entity_type="location", name_zh="银叶庭院", name_en="Silverleaf Court"),
    })
    planner = QueryPlanner(guide_text=True, mention_resolver=resolver)
    request = SearchRequest(text, automatic_conditions=False)
    plan = focus_question(planner.plan(request), request)
    assert plan.request.allowed_entity_ids == {"place"}
    assert plan.diagnostics.get("focused_question")
    assert not plan.diagnostics.get("guide_description")
    assert not plan.diagnostics.get("description_match_terms")


def test_multiple_names_in_one_lookup_keep_both_anchors():
    plan = _route("Show both entries, Cold Iron Blade and Rusted Maul")
    assert plan.request.allowed_entity_ids == frozenset({"blade", "club"})


def test_catalog_exclusions_and_types_are_never_widened():
    plan = _route("寒铁大剑在哪拿", allowed_entity_ids=frozenset({"club"}), entity_types=("shield",),
                  content_scope="dlc")
    assert plan.request.allowed_entity_ids == frozenset()
    assert plan.request.entity_types == ("shield",)
    assert plan.content_scope == "dlc"


@pytest.mark.parametrize("query", [
    "寒铁大剑重量低于5吗", "有没有像寒铁大剑一样的武器", "寒铁大剑和锈蚀铁锤的区别",
    "哪些战灰能装在寒铁大剑上", "寒铁大剑是在锈蚀铁锤旁边捡的吗",
])
def test_description_filter_or_second_subject_does_not_trigger_name_only_lookup(query):
    assert not _route(query).diagnostics.get("focused_question")


def test_manual_constraints_survive_even_when_the_player_asks_a_question():
    plan = _route("寒铁大剑多少重量", filters=StructuredFilters(stat_field="weight", stat_max=5))
    assert plan.request.filters.stat_max == 5
    assert not plan.diagnostics.get("focused_question")


@pytest.mark.parametrize(("text", "field"), [
    ("刚才那个在哪里", "issues"),
    ("把我刚刚那把找出来", "issues"),
    ("帮我把寒铁大剑放进游戏背包", "notices"),
])
def test_unanswerable_requests_do_not_trigger_a_wide_retrieval(text, field):
    plan = _route(text)
    assert plan.diagnostics["question_stopped"]
    assert plan.diagnostics["query_conditions"][field]
    assert not plan.channels


def test_queries_with_distinct_subjects_keep_both_entries_for_their_separate_questions():
    plan = _route("寒铁大剑在哪拿，锈蚀铁锤多少重量")
    assert plan.request.allowed_entity_ids == frozenset({"blade", "club"})
    assert plan.diagnostics["query_conditions"]["question"] == {
        "kind": "subject", "goals": ["acquisition", "detail"], "subjects": ["寒铁大剑", "锈蚀铁锤"],
    }


def test_unresolved_followup_leaves_the_first_request_available():
    plan = _route("寒铁大剑和锈蚀铁锤有什么区别，还有它在哪？")
    message = plan.diagnostics["query_conditions"]["question"]
    assert message["kind"] == "partial" and message["message_en"]
    assert plan.channels and not plan.diagnostics.get("focused_question")


def test_reversing_question_focus_preserves_manual_scope():
    plan = _route("寒铁大剑怎么拿", entity_types=("weapon",), ignored_conditions=("question",))
    assert not plan.diagnostics.get("focused_question")
    assert plan.request.entity_types == ("weapon",)


@pytest.mark.parametrize("text", [
    "Which axe gains fire damage when its blade turns red?",
    "What's that skill where you leap, turn and hit the ground?",
    "戴着它能让我跳得更高，那件护符叫什么？",
])
def test_pronouns_with_descriptive_evidence_can_still_identify_an_item(text):
    assert not _route(text).diagnostics.get("question_stopped")


def test_a_bare_ambiguous_title_still_requires_its_scope_after_question_focus():
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        scope: dict(entity_id=scope, entity_type="boss", name_zh="拉塔恩", is_dlc=scope == "dlc")
        for scope in ("base", "dlc")
    }))
    bare = SearchRequest("拉塔恩")
    plan = planner.plan(bare)
    assert plan.is_ambiguous and plan.mention_matches
    assert focus_question(plan, bare).is_ambiguous
    for query, scope in (("非DLC的拉塔恩", "base"), ("拉塔恩（DLC）", "dlc")):
        request = SearchRequest(query)
        focused = focus_question(planner.plan(request), request)
        assert not focused.is_ambiguous
        assert focused.request.allowed_entity_ids == {scope}

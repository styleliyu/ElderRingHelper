"""Distinguish clues in one complete player query from missing chat history."""
from __future__ import annotations

import pytest

from elden_rag.application.guide_conditions import guide_search_request
from elden_rag.application.search_subjects import focus_question
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner


def _route(text: str) -> QueryPlan:
    resolver = MentionResolver(entities={
        "er:location:a": dict(entity_id="er:location:a", entity_type="location",
                              name_zh="银叶庭院", name_en="Silverleaf Court"),
        "er:weapon:1": dict(entity_id="er:weapon:1", entity_type="weapon",
                            name_zh="寒铁大剑", name_en="Cold Iron Blade"),
    })
    request = guide_search_request(SearchRequest(text))
    planner = QueryPlanner(guide_text=True, mention_resolver=resolver)
    return focus_question(planner.plan(request), request)


@pytest.mark.parametrize("text", [
    "想买商人的四件仪式装备，他还没搬去山顶，这时先打城主有风险吗？",
    "想拿商人的银色项链，他还没搬到山顶，会消失吗？",
    "For FP on weapon hits, should I pick Magic or Sacred infusion? What does the other one restore?",
])
def test_a_prior_clause_can_supply_the_missing_subject(text: str) -> None:
    plan = _route(text)
    assert plan.diagnostics["guide_description"]
    assert plan.channels and not plan.diagnostics.get("question_stopped")
    assert plan.request.allowed_entity_ids is None


@pytest.mark.parametrize("text", [
    "刚才那个，他在哪里？",
    "我还有一个问题，那个怎么拿？",
    "That one, what does the other one restore?",
    "Thanks for the help, what about the other one?",
    "先帮我把银色项链放进背包，它的效果怎么样？",
])
def test_conversation_filler_and_game_actions_do_not_unlock_free_text(text: str) -> None:
    plan = _route(text)
    assert plan.diagnostics["question_stopped"]
    assert not plan.channels


def test_asking_about_enemies_at_a_place_does_not_restrict_results_to_the_place() -> None:
    plan = _route("How much HP do the three guards each have in the boss fight at Silverleaf Court?")
    assert plan.diagnostics["guide_contextual_mention"]
    assert plan.request.allowed_entity_ids is None
    assert plan.channels


def test_named_item_specific_values_still_keep_the_item_as_subject() -> None:
    plan = _route("How much HP does Cold Iron Blade restore?")
    assert plan.request.allowed_entity_ids == {"er:weapon:1"}
    assert not plan.diagnostics.get("guide_contextual_mention")

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from elden_rag.application.intent_routing import assist_question, configured_classifier
from elden_rag.application.search_subjects import focus_question
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.intent_classifier import BGE_MODEL, BGE_REVISION, DIMENSIONS, IntentPrediction
from elden_rag.retrieval.mention import MentionResolver
from elden_rag.retrieval.planner import QueryPlanner


def _plan(text: str, **options):
    planner = QueryPlanner(mention_resolver=MentionResolver(entities={
        "blade": dict(entity_id="blade", entity_type="weapon", name_zh="寒铁大剑", name_en="Cold Iron Blade"),
        "club": dict(entity_id="club", entity_type="weapon", name_zh="锈蚀铁锤", name_en="Rusted Maul"),
    }))
    request = SearchRequest(text, **options)
    return planner.plan(request), request


def _model(goal, margin=2.0, features="text"):
    return SimpleNamespace(features=features, predict=Mock(return_value=IntentPrediction(goal, margin)))


@pytest.mark.parametrize("query, options", [
    ("寒铁大剑", {}), ("Cold Iron Blade bonus", {}), ("武器", {}),
    ("寒铁大剑和锈蚀铁锤", {}), ("智力补正S的武器", {}),
    ("武器重量低于4", {}), ("寒铁大剑哪里拿，怎么用", {}),
    ("细雨", {"ignored_conditions": ("question",)}),
    ("细雨", {"manual_weapon_types": (1,)}),
])
def test_classifier_skips_hard_or_reversible_routing(query, options):
    plan, request = _plan(query, **options)
    model = _model("unsupported")
    assert assist_question(plan, request, model, None) is plan
    model.predict.assert_not_called()


@pytest.mark.parametrize("goal", ["lookup", "detail", "acquisition"])
def test_confident_named_question_keeps_the_callers_entity_scope(goal):
    plan, request = _plan("寒铁大剑妙处", allowed_entity_ids=frozenset({"blade", "club"}))
    assisted = assist_question(plan, request, _model(goal), None)
    focused = focus_question(assisted, request)
    assert focused.question.goals == (goal,)
    assert focused.request.allowed_entity_ids == {"blade"}
    assert focused.diagnostics["query_conditions"]["question"]["kind"] == "subject"
    assert plan.diagnostics["intent_analysis"]["parts"][0]["reason"] == "named_phrase"


@pytest.mark.parametrize("goal", ["clarify", "unsupported"])
def test_cautious_hints_are_reversible_and_bilingual(goal):
    plan, request = _plan("迷雾")
    result = assist_question(plan, request, _model(goal), None)
    assert result.diagnostics["question_stopped"] and not result.channels
    hint = result.diagnostics["query_conditions"]["question"]
    assert hint["kind"] == goal and hint["message_en"] and hint["message"]
    assert result.diagnostics["intent_assist"]["applied"]


@pytest.mark.parametrize("goal", ["filter", "description", "relation", "lookup", "acquisition", "detail"])
def test_predictions_cannot_invent_filters_entities_or_relation_endpoints(goal):
    plan, request = _plan("迷雾")
    result = focus_question(assist_question(plan, request, _model(goal), None), request)
    assert result.request == plan.request and result.channels == plan.channels
    assert result.diagnostics["query_conditions"] == plan.diagnostics["query_conditions"]


def test_low_margin_and_model_drift_keep_existing_plan():
    plan, request = _plan("迷雾")
    result = assist_question(plan, request, _model("unsupported", 1.4999), None)
    assert result.question == plan.question and result.channels == plan.channels
    assert result.diagnostics["intent_assist"]["reason"] == "low_margin"
    model = _model("unsupported", features="text-bge")
    adapter = SimpleNamespace(
        candidate=SimpleNamespace(model_id=BGE_MODEL, revision="new", embedding_dimension=DIMENSIONS),
        encode=Mock(side_effect=RuntimeError("sensitive implementation detail")),
    )
    vector = SimpleNamespace(adapter=adapter)
    result = assist_question(plan, request, model, vector)
    assert result.question == plan.question
    adapter.encode.assert_not_called()
    adapter.candidate.revision = BGE_REVISION
    result = assist_question(plan, request, model, vector)
    assert result.diagnostics["intent_assist"]["reason"] == "inference_unavailable"
    assert "sensitive" not in str(result.diagnostics)
    adapter.encode = Mock(return_value=[[1.0] + [0.0] * (DIMENSIONS - 1)])
    result = assist_question(plan, request, model, vector)
    adapter.encode.assert_called_once_with([plan.normalized_query], is_query=True, instruction_mode="plain", batch_size=1)
    assert result.diagnostics["question_stopped"]


def test_classifier_requires_explicit_model_and_digest(monkeypatch):
    monkeypatch.delenv("ELDEN_RAG_INTENT_MODEL", raising=False)
    monkeypatch.delenv("ELDEN_RAG_INTENT_SHA256", raising=False)
    assert configured_classifier() is None
    monkeypatch.setenv("ELDEN_RAG_INTENT_MODEL", "unused")
    with pytest.raises(ValueError, match="configured together"):
        configured_classifier()

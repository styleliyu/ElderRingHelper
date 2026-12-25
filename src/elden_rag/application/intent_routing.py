"""Optional tie-breaker for single-clause questions left open by the planner."""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
import os
from pathlib import Path
from typing import Any

from elden_rag.application.search_subjects import explicit_conditions, question_notice
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.intent_classifier import (
    BGE_MODEL, BGE_REVISION, DIMENSIONS, IntentClassifier, IntentPrediction, load_intent_classifier,
)
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.question_intent import QuestionIntent
from elden_rag.retrieval.vector import VectorRetriever


# Training and offline evaluation use the gap between the top two logits.
_MIN_MARGIN = 1.5
_OPEN_REASONS = frozenset({"uncertain", "domain_topic", "named_phrase"})


@lru_cache(maxsize=2)
def _pinned(path: Path, sha256: str) -> IntentClassifier:
    return load_intent_classifier(path, sha256)


def configured_classifier() -> IntentClassifier | None:
    path = os.environ.get("ELDEN_RAG_INTENT_MODEL")
    digest = os.environ.get("ELDEN_RAG_INTENT_SHA256")
    if not path and not digest:
        return None
    if not path or not digest:
        raise ValueError("the intent model and its SHA-256 must be configured together")
    return _pinned(Path(path).resolve(), digest)


def _eligible(plan: QueryPlan, request: SearchRequest) -> bool:
    question = plan.question
    if (not question or len(question.parts) != 1 or question.parts[0].reason not in _OPEN_REASONS
            or plan.is_empty or plan.is_ambiguous or not plan.request or plan.skill is not None or plan.relationship_enabled):
        return False
    if (len(plan.mention_matches) > 1 or plan.diagnostics.get("partial_english_name")
            or "question" in request.ignored_conditions or explicit_conditions(request)
            or {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules)):
        return False
    conditions = plan.diagnostics.get("query_conditions", {})
    return not any(conditions.get(k) for k in (
        "applied", "issues", "equipment", "route", "branches", "clauses", "preferences", "weapon_types", "armor_slots",
    ))


def _predict(
    model: IntentClassifier, plan: QueryPlan, vector: VectorRetriever | None,
) -> IntentPrediction | None:
    names = tuple(m["normalized_text"] for m in plan.mention_matches)
    if model.features == "text":
        return model.predict(plan.original_query, names)
    adapter = getattr(vector, "adapter", None)
    candidate = getattr(adapter, "candidate", None)
    if (getattr(candidate, "model_id", None) != BGE_MODEL
            or getattr(candidate, "revision", None) != BGE_REVISION
            or getattr(candidate, "embedding_dimension", None) != DIMENSIONS):
        return None
    batch = adapter.encode([plan.normalized_query], is_query=True, instruction_mode="plain", batch_size=1)
    if len(batch) != 1:
        return None
    return model.predict(plan.original_query, names, batch[0])


def _annotate(plan: QueryPlan, state: dict[str, Any]) -> QueryPlan:
    return replace(plan, diagnostics={**plan.diagnostics, "intent_assist": state})


def assist_question(
    plan: QueryPlan, request: SearchRequest, model: IntentClassifier, vector: VectorRetriever | None,
) -> QueryPlan:
    if not _eligible(plan, request):
        return plan
    assert plan.question is not None
    state: dict[str, Any] = {"features": model.features, "applied": False}
    try:
        prediction = _predict(model, plan, vector)
    except (RuntimeError, OSError, ValueError, TypeError, ArithmeticError):
        return _annotate(plan, {**state, "reason": "inference_unavailable"})
    if prediction is None:
        return _annotate(plan, {**state, "reason": "missing_features"})
    goal = prediction.goal
    state.update(goal=goal, margin=round(prediction.margin, 4))
    if prediction.margin < _MIN_MARGIN:
        return _annotate(plan, {**state, "reason": "low_margin"})

    original = plan.question.parts[0]
    state.update(applied=True, previous=original.reason)
    part = replace(original, goals=(goal,), reason="intent_classifier")
    question = QuestionIntent((part,))
    plan = replace(
        plan, question=question, diagnostics={
            **plan.diagnostics, "intent_analysis": question.as_dict(), "intent_assist": state,
        },
    )
    # Never invent a comparison value, relation endpoint or item ID. The
    # normal name resolver remains the only source of a direct lookup.
    if goal == "clarify":
        return question_notice(
            plan, "clarify", message="请补充要找的对象或条件，也可以按原句搜索。",
            message_en="Name the entry or add a condition. You can also search the original query.",
        )
    if goal == "unsupported":
        return question_notice(
            plan, "unsupported", message="这句话可能超出当前资料库的范围。可以换个说法，或按原句搜索。",
            message_en="This may be outside the library’s scope. Rephrase or search the original query.",
        )
    return plan

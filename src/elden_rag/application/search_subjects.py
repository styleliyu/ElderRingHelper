"""Apply a recognized player question without widening the caller's search scope."""
from __future__ import annotations

from dataclasses import replace
import re
from typing import Any

from elden_rag.application.guide_conditions import asks_for_guide_value
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.guide_text import has_other_guide_clues
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.planner import CoveragePass, QueryPlan


def explicit_conditions(request: SearchRequest) -> bool:
    return bool(
        request.filters.values() or request.numeric_conditions or request.condition_branches
        or request.manual_weapon_types or request.manual_armor_slots or request.catalog_regions
        or request.catalog_acquisition_types
    )


def question_notice(
    plan: QueryPlan,
    kind: str,
    *,
    subjects: tuple[str, ...] = (),
    message: str = "",
    message_en: str = "",
) -> QueryPlan:
    """Keep the original query available for a one-click retry without the inferred goal."""
    conditions = dict(plan.diagnostics["query_conditions"])
    summary: dict[str, Any] = {
        "kind": kind, "subjects": list(subjects),
        "goals": list(plan.question.goals) if plan.question else [],
    }
    if message:
        field = "issues" if kind == "clarify" else "notices"
        conditions[field] = [*conditions.get(field, ()), message]
        if message_en:
            conditions[field + "_en"] = [*conditions.get(field + "_en", ()), message_en]
        summary.update(message=message, message_en=message_en)
    conditions["question"] = summary
    diagnostics = {**plan.diagnostics, "query_conditions": conditions}
    if kind in {"clarify", "unsupported"}:
        return replace(plan, channels=(), coverage_passes=(), diagnostics={**diagnostics, "question_stopped": True})
    return replace(plan, diagnostics=diagnostics)


_CLAUSE_BOUNDARY = re.compile(r"[，,;；。！？!?]")


def _self_contained_guide_question(plan: QueryPlan, reasons: set[str]) -> bool:
    if not plan.diagnostics.get("guide_description") or not reasons <= {"missing_context", "missing_subject"}:
        return False
    conditions = plan.diagnostics["query_conditions"]
    if any(conditions.get(key) for key in ("issues", "route", "branches", "equipment", "clauses", "preferences")):
        return False
    # A follow-up like "what about the other one?" can refer to a full
    # description in the preceding clause of this same request.
    text = plan.original_query.casefold()
    for boundary in _CLAUSE_BOUNDARY.finditer(text):
        if not text[boundary.end():].strip(" ?？。!"):
            continue
        if has_other_guide_clues(text, ((boundary.start(), len(text)),)):
            return True
    return False


def focus_question(plan: QueryPlan, request: SearchRequest) -> QueryPlan:
    question = plan.question
    if not question or not plan.request or "question" in request.ignored_conditions or explicit_conditions(request):
        return plan
    goals = set(question.goals)
    reasons = {part.reason for part in question.parts}
    conditions = plan.diagnostics["query_conditions"]
    if "game_action" in reasons:
        return question_notice(
            plan, "unsupported" if goals == {"unsupported"} else "partial",
            message="资料库只能查阅资料，无法操作游戏、存档或背包。",
            message_en="Search can look up information. It cannot change your game, saves or inventory.",
        )
    if "clarify" in goals and not conditions.get("issues"):
        kind = "clarify" if goals == {"clarify"} else "partial"
        if "missing_value" in reasons:
            return question_notice(
                plan, kind, message="请补充比较条件中的数值。",
                message_en="Enter the missing value for the comparison.",
            )
        if {"missing_context", "missing_subject"} & reasons:
            if goals == {"clarify"} and _self_contained_guide_question(plan, reasons):
                return plan
            return question_notice(
                plan, kind, message="请说明要查询的词条名称或描述它的特征。",
                message_en="Please name the entry or describe its features.",
            )

    if plan.diagnostics.get("guide_target"):
        return plan
    if not plan.mention_matches or not goals <= {"lookup", "detail", "acquisition"}:
        return plan
    if plan.intent is QueryIntent.AMBIGUOUS or plan.relationship_enabled:
        return plan
    if {"known_full_name", "scoped_name_lookup"} & set(plan.matched_rules):
        return plan
    if not reasons & {"name", "name_request", "source_question", "named_question", "intent_classifier"}:
        return plan
    if any(conditions.get(k) for k in ("issues", "route", "branches", "equipment", "clauses", "preferences")):
        return plan
    if plan.diagnostics.get("guide_description"):
        spans = tuple((m["span"][0], m["span"][1]) for m in plan.mention_matches if m.get("span"))
        ids = [eid for mention in plan.mention_matches for eid in mention["entity_ids"]]
        location_only = bool(ids) and all(eid.startswith("er:location:") for eid in ids)
        value_question = asks_for_guide_value(conditions.get("description") or "")
        if (location_only or not value_question) and has_other_guide_clues(plan.normalized_query, spans):
            return replace(plan, diagnostics={**plan.diagnostics, "guide_contextual_mention": True})
    if len(plan.mention_matches) > 1 and goals != {"lookup"}:
        if any(len(p.subjects) != 1 for p in question.parts):
            return plan
        if {p.subjects[0] for p in question.parts} != set(range(len(plan.mention_matches))):
            return plan
    return _focus_names(plan, request, goals)


def _focus_names(plan: QueryPlan, request: SearchRequest, goals: set[str]) -> QueryPlan:
    assert plan.request is not None
    ids = tuple(dict.fromkeys(eid for m in plan.mention_matches for eid in m["entity_ids"]))
    if not ids:
        return plan
    scope = frozenset(ids)
    if plan.request.allowed_entity_ids is not None:
        scope &= plan.request.allowed_entity_ids
    names = tuple(dict.fromkeys(m["normalized_text"] for m in plan.mention_matches))
    target = " ".join(names)
    types = request.entity_types or (plan.entity_types if len(ids) > 1 and len(names) == 1 else ())
    focused = replace(
        plan.request, query=target, allowed_entity_ids=scope,
        entity_types=types, filters=request.filters, semantic_queries=(),
    )
    if "acquisition" in goals:
        intent = QueryIntent.ACQUISITION
    elif "detail" in goals:
        intent = QueryIntent.ENTITY_DETAIL
    else:
        intent = QueryIntent.EXACT_ENTITY

    plan = question_notice(plan, "subject", subjects=names)
    # Read the route for the same resolved IDs, retaining the title if this
    # edition only has the guide entry and no structured acquisition records.
    channels = ("exact", "structured") if "acquisition" in goals else ("exact",)
    diagnostics = dict(plan.diagnostics)
    conditions = dict(diagnostics["query_conditions"])
    if not types:
        conditions.update(
            entity_types=[], armor_slots=[], weapon_types=[],
            applied=[item for item in conditions["applied"] if item["id"] != "type"],
        )
    diagnostics["query_conditions"] = conditions
    for key in ("guide_description", "guide_english_clues", "guide_preferred_kind",
                "description_match_terms", "description_subject_terms"):
        diagnostics.pop(key, None)
    return replace(
        plan, request=focused, intent=intent, fallback=False, keywords=names, anchor=target,
        entity_anchor_ids=ids, form_anchor_ids=plan.form_anchor_ids if len(names) == 1 else (),
        filters=request.filters, entity_types=types, channels=channels,
        coverage_passes=(CoveragePass(names, target, False, len(names), "question_subject"),),
        matched_rules=(*plan.matched_rules, "question_subject"),
        reasons=(*plan.reasons, "resolved the subject of a named question in the selected dataset"),
        diagnostics={
            **diagnostics, "descriptive_context": False, "partial_english_name": False,
            "description_rewrites": None, "focused_question": True,
        },
    )

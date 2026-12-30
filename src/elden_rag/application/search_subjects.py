"""Apply a recognized player question without widening the caller's search scope."""
from __future__ import annotations

from dataclasses import replace
import re
from typing import Any

from elden_rag.application.guide_conditions import asks_for_guide_value
from elden_rag.domain.alias_keys import alias_lookup_key
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.guide_text import has_other_guide_clues
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.mention import MentionResolver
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
_QUOTED_SUBJECT = re.compile(
    r"(?:请问|帮我找|给我找|查找|查询|搜索)?\s*"
    r'(?P<title>「[^「」]+」|『[^『』]+』|“[^“”]+”|"[^"]+")\s*'
    r"(?:(?P<source>(?:怎么|如何|在哪[里儿]?)(?:获得|获取|入手|拿到?|买到?)?|哪里获得|的?获取方式)"
    r"|(?P<detail>的?(?:重量|属性|效果|面板|详情)|有多重|多重)|这(?:把武器|件装备|个道具))?[?？。!！]?"
)
_TITLE_NUMBER = re.compile(r"\+\s*[0-9]+$")
_UNMATCHED_NUMBER = re.compile(
    r"\s*\+\s*([0-9]+)\s*(?=$|\.$|[?!。:」”]|的|怎么|如何|哪|在|有|从|能|什么|是|位置|效果|获取|获得|入手|"
    r"好用|重量|多重|重不重|重多少|属性|面板|详情|说明|(?:['’]s\s+)?(?:location|effects?|stats?|where|how|"
    r"weigh(?:s|t)?|details?|description)\b)"
)


def quoted_subject(plan: QueryPlan, request: SearchRequest) -> QueryPlan | None:
    """A direct title lookup cannot borrow a substring or a result for the question alone."""
    if (not request.automatic_conditions or not plan.request or request.semantic_queries
            or "question" in request.ignored_conditions):
        return None
    match = _QUOTED_SUBJECT.fullmatch(plan.normalized_query)
    if not match:
        return None
    start, end = match.span("title")
    exact = tuple(
        mention for mention in plan.mention_matches
        if tuple(mention["span"]) in ((start, end), (start + 1, end - 1)) and mention["entity_ids"]
    )
    if not exact:
        return question_notice(
            plan, "clarify", message="当前库未能核实引号里的完整名称。请核对名称，或去掉引号按描述搜索。",
            message_en="This library could not confirm the quoted name. Check it or search without quotes.",
        )
    conditions = plan.diagnostics["query_conditions"]
    if plan.skill or plan.relationship_enabled or any(
        conditions.get(key) for key in ("issues", "route", "equipment", "branches", "clauses")
    ):
        return None
    goal = "acquisition" if match["source"] else "detail" if match["detail"] else "lookup"
    return _focus_names(replace(plan, mention_matches=exact), request, {goal})


def numbered_title(plan: QueryPlan, request: SearchRequest, resolver: MentionResolver | None) -> QueryPlan | None:
    """A number in a title is distinct from a weapon configuration or a stat bonus."""
    if (resolver is None or plan.request is None or len(plan.mention_matches) != 1
            or plan.skill or request.semantic_queries):
        return None
    mention, = plan.mention_matches
    ids = tuple(mention["entity_ids"])
    if not ids or not {"name_zh", "name_en"}.intersection(mention["alias_types"]):
        return None
    start, end = mention["span"]
    if "equipment:subject" in request.ignored_conditions and plan.diagnostics.get("condition_subject_ids"):
        return None
    if start == 0 and end == len(plan.normalized_query) and _TITLE_NUMBER.search(plan.normalized_query):
        # Keep every exact homonym, but never let +10 through as a prefix match for +1.
        scope = frozenset(ids)
        if plan.request.allowed_entity_ids is not None:
            scope &= plan.request.allowed_entity_ids
        return replace(plan, request=replace(plan.request, allowed_entity_ids=scope))
    if not request.automatic_conditions or "question" in request.ignored_conditions:
        return None
    if _TITLE_NUMBER.search(mention["normalized_text"]):
        # A manual filter skips normal question focus. Keep a direct question on
        # this rank without replacing a separately removable equipment subject.
        conditions = plan.diagnostics["query_conditions"]
        if (explicit_conditions(request) and plan.question and len(plan.question.parts) == 1
                and plan.question.parts[0].reason in {"source_question", "named_question"}
                and not plan.relationship_enabled and not plan.diagnostics.get("condition_subject_ids")
                and not any(conditions.get(k) for k in ("issues", "route", "branches", "equipment", "clauses"))):
            return _focus_names(plan, request, set(plan.question.goals))
        return None
    if not (number := _UNMATCHED_NUMBER.match(plan.normalized_query, end)):
        return None
    # A mechanic may cite the same name as an alias. Only formal names establish the item type.
    entities = resolver.entities_for_ids(ids)
    title = alias_lookup_key(mention["normalized_text"])
    kinds = {
        entity.get("entity_type") for entity in entities.values()
        if any(alias_lookup_key(entity.get(field) or "") == title for field in ("name_zh", "name_en"))
    }
    if kinds != {"talisman"}:
        return None
    return question_notice(
        plan, "clarify", message=f"当前库没找到这枚护符的 +{number[1]} 版本。请核对编号。",
        message_en=f"No +{number[1]} version of this talisman was found in this library. Check or remove the number.",
    )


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
    filters = request.filters
    # A named stat needs evidence for that field on the resolved item, even
    # though the exact-name request no longer contains the property words.
    if (goals == {"detail"} and len(ids) == 1 and plan.filters.stat_field
            and len(plan.filters.values()) == 1 and "structured" in plan.channels):
        filters = plan.filters
    focused = replace(
        plan.request, query=target, allowed_entity_ids=scope,
        entity_types=types, filters=filters, semantic_queries=(),
    )
    if "acquisition" in goals:
        intent = QueryIntent.ACQUISITION
    elif "detail" in goals:
        intent = QueryIntent.ENTITY_DETAIL
    else:
        intent = QueryIntent.EXACT_ENTITY

    plan = question_notice(plan, "subject", subjects=names)
    channels = ("exact", "structured") if "acquisition" in goals or filters.stat_field else ("exact",)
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
        filters=filters, entity_types=types, channels=channels,
        coverage_passes=(CoveragePass(names, target, False, len(names), "question_subject"),),
        matched_rules=(*plan.matched_rules, "question_subject"),
        reasons=(*plan.reasons, "resolved the subject of a named question in the selected dataset"),
        diagnostics={
            **diagnostics, "descriptive_context": False, "partial_english_name": False,
            "description_rewrites": None, "focused_question": True,
        },
    )

"""Join a resolved ability to equipment inside the currently selected dataset."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from elden_rag.application.search_subjects import question_notice
from elden_rag.retrieval.condition_labels import target_chip
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.intent import QueryIntent
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.retrieval.skill_question import SkillQuestion
from elden_rag.retrieval.structured import StructuredRetriever


@dataclass(frozen=True, slots=True)
class Binding:
    mode: str
    target_id: str
    evidence_id: str | None = None


SkillMatches = dict[str, tuple[Binding, ...]]

_PROMPTS = {
    "unresolved": ("请填写当前库中完整的战技名或战灰名。", "Enter the full skill or Ash of War name in this dataset."),
    "negative": ("只能核对有明确记录的组合，请改查自带或可以装配的装备。",
                 "Only recorded bindings can be checked. Ask which equipment has or accepts the skill."),
    "multiple": ("请每次查询一种战技和一种绑定方式。", "Ask about one skill and one binding type at a time."),
    "target": ("请明确要查询的武器或盾牌类型。", "Specify a weapon or shield category."),
    "residual": ("有条件无法与战技记录一同核验，请拆开查询。",
                 "Some conditions cannot be checked against the same binding. Search for them separately."),
}


def focus_skill(plan: QueryPlan, request: SearchRequest, *, guide: bool) -> QueryPlan:
    assert plan.skill is not None and plan.request is not None
    skill = plan.skill
    conditions = dict(plan.diagnostics["query_conditions"])
    target = skill.target
    types = ("ash_of_war",) if skill.return_ashes else target.entity_types or ("weapon", "shield")
    if request.entity_types:
        types = tuple(kind for kind in types if kind in request.entity_types)
    issue = skill.issue
    if guide and issue == "unresolved":
        return question_notice(
            plan, "unsupported",
            message="这份指南里没有找到对应的战技或战灰，无法核验该组合。可按原句查找说明。",
            message_en="No corresponding skill or Ash of War was identified in this guide. Try the original wording.",
        )
    if not issue and (not types or request.manual_armor_slots or skill.return_ashes and request.manual_weapon_types):
        issue = "target"
    if not issue and any(k not in {"stat_field", "stat_min", "stat_max", "region", "acquisition_type"}
                         for k, _ in request.filters.values()):
        issue = "residual"
    if issue:
        zh, en = _PROMPTS[issue]
        return question_notice(plan, "clarify", message=zh, message_en=en)

    scope = plan.request.allowed_entity_ids
    if skill.owner_ids and not skill.return_ashes:
        owners = frozenset(skill.owner_ids)
        scope = owners if scope is None else scope & owners
    focused = replace(plan.request, entity_types=types, allowed_entity_ids=scope,
                      filters=request.filters, semantic_queries=())
    applied = [item for item in conditions["applied"] if item["id"] != "type"]
    if target.label:
        applied.append(target_chip(target))
    conditions.update(applied=applied, entity_types=list(types), weapon_types=list(target.weapon_types))
    return replace(
        plan, request=focused, intent=QueryIntent.STRUCTURED_FILTER, fallback=False, keywords=(), anchor=None,
        entity_anchor_ids=(), form_anchor_ids=(), identity_anchor_ids=(), relationship_enabled=False,
        filters=request.filters, entity_types=types, channels=("structured",), coverage_passes=(),
        matched_rules=(*plan.matched_rules, "skill_binding"),
        reasons=(*plan.reasons, "select equipment with a recorded binding for the requested ability"),
        diagnostics={
            **plan.diagnostics, "query_conditions": conditions, "descriptive_context": False,
            "partial_english_name": False, "description_rewrites": None, "focused_question": True,
        },
    )


def _guide_owners(detail: Any, skill: SkillQuestion) -> SkillMatches:
    modes = {"fixed_skill": "default", "default_skill": "default", "compatible_ash": "compatible"}
    results: dict[str, list[Binding]] = {}
    links = getattr(detail, "guide_links", None)
    if not callable(links):
        return {}
    for link in links():
        mode = modes.get(link.kind)
        if skill.return_ashes and mode == "compatible" and link.source_id in skill.owner_ids:
            results.setdefault(link.target_id, []).append(Binding("ash", link.source_id, link.evidence_id))
        elif mode and (skill.generic or link.target_id in skill.skill_ids) and skill.mode in ("any", mode):
            results.setdefault(link.source_id, []).append(Binding(mode, link.target_id, link.evidence_id))
    return {eid: tuple(rows) for eid, rows in results.items()}


def _recorded_owners(detail: Any, skill: SkillQuestion) -> SkillMatches | None:
    if skill.generic:
        read = getattr(detail, "equipment_with_skill_bindings", None)
        owners = read(mode=skill.mode, exclude=skill.excluded_ids) if callable(read) else None
        if owners is None:
            return None
        return {owner: (Binding(skill.mode, ""),) for owner in owners}
    if skill.return_ashes:
        read = getattr(detail, "eligible_weapon_ashes", None)
        ashes = read(skill.owner_ids[0]) if callable(read) else None
        if ashes is None:
            return None
        return {eid: (Binding("ash", skill.owner_ids[0]),) for eid in ashes}
    match = getattr(detail, "eligible_skill_owners", None)
    hits = match(skill.skill_ids, mode=skill.mode) if callable(match) else None
    if hits is None:
        return None
    return {
        owner: tuple(Binding(hit.mode, hit.ash_id or hit.skill_id) for hit in bindings)
        for owner, bindings in hits.items() if bindings
    }


def skill_scope(
    plan: QueryPlan, detail: Any, structured: StructuredRetriever, *, guide: bool,
) -> tuple[QueryPlan, SkillMatches | None]:
    assert plan.request is not None and plan.skill is not None
    skill = plan.skill
    names = (skill.name,) if skill.name else ()
    hits = _guide_owners(detail, skill) if guide else _recorded_owners(detail, skill)
    if guide and not hits:
        return question_notice(
            plan, "unsupported", subjects=names,
            message="这份指南没有明确记载该组合，可按原句查找相关说明。",
            message_en="This guide has no verified entry for that binding. Try the original wording.",
        ), None
    if hits is None:
        return question_notice(
            plan, "unsupported", subjects=names,
            message="当前库缺少该类战技绑定记录，无法判断装备是否兼容。",
            message_en="This dataset lacks the binding records needed to check equipment compatibility.",
        ), None

    candidates = frozenset(hits)
    if plan.request.allowed_entity_ids is not None:
        candidates &= plan.request.allowed_entity_ids
    limited = replace(plan.request, allowed_entity_ids=candidates)
    eligible = structured.eligible_entity_ids(limited) if candidates else frozenset()
    matches = {eid: hits[eid] for eid in eligible}
    plan = replace(plan, request=replace(limited, allowed_entity_ids=eligible))
    if not eligible:
        return question_notice(
            plan, "partial", subjects=names, message="当前范围内没有符合全部条件的战技记录。",
            message_en="No recorded bindings match all the selected conditions.",
        ), matches
    if skill.generic:
        if guide:
            return question_notice(
                plan, "partial", message="只列出本版指南有明确记载的装备，详情可查原句和适用版本。",
                message_en="Only documented equipment is listed. See each guide entry for wording and version.",
            ), matches
        kind = "swappable" if skill.mode == "compatible" else "innate"
        return question_notice(plan, kind), matches
    if skill.return_ashes and not guide:
        return question_notice(plan, "weapon_ashes", subjects=names), matches
    if guide:
        return question_notice(
            plan, "partial", subjects=names,
            message=f"仅列出本版指南明确记载的「{skill.name}」相关组合，请在详情查看原句和适用版本。",
            message_en=f"Only bindings documented for “{skill.name}” in this guide are shown. See each entry for wording and version.",
        ), matches
    modes = {hit.mode for rows in matches.values() for hit in rows}
    kind = "default_skill" if modes == {"default"} else "compatible" if modes == {"compatible"} else "skill"
    noticed = question_notice(plan, kind, subjects=names)
    if len(skill.skill_ids) > 1:
        noticed.diagnostics["query_conditions"]["question"]["same_name_count"] = len(skill.skill_ids)
    return noticed, matches

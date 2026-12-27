"""Resolve user constraints before running the lexical and vector channels."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.article_intents import focus_character_request
from elden_rag.application.configuration_search import (
    ConfigurationMatches, ConfigurationQuery, configuration_issue, restrict_equipment_subjects,
)
from elden_rag.application.guide_conditions import (
    GuideNumericFilter, guide_configuration_issue, guide_numeric_remainder, guide_numeric_supported, guide_numeric_text,
)
from elden_rag.application.intent_routing import assist_question
from elden_rag.application.mod_fact_lookup import ReviewedAnswer
from elden_rag.application.search_projection import directional_place_lookup
from elden_rag.application.search_subjects import focus_question
from elden_rag.application.search_timing import SearchTiming
from elden_rag.application.skill_search import SkillMatches, focus_skill, skill_scope
from elden_rag.domain.weapon_scaling import ScalingUnavailable
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.conditions import only_condition_target
from elden_rag.retrieval.intent_classifier import IntentClassifier
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner
from elden_rag.retrieval.route_query import RouteQuery
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage.equipment_filtering import DISPLAY_LIMIT


_PLAYER_CONFIGURATION_ROWS = 4096
_ROW_BUDGET_BYTES = 2048


def add_notice(conditions: dict[str, Any], zh: str, en: str) -> None:
    """The player switches languages only when the two lists have matching positions."""
    conditions["notices"] = [*conditions.get("notices", ()), zh]
    conditions["notices_en"] = [*conditions.get("notices_en", ()), en]


@dataclass(frozen=True, slots=True)
class PreparedQuery:
    plan: QueryPlan
    conditions: dict[str, Any]
    retained_limit: int
    configurations: ConfigurationMatches | None = None
    routes: RouteMatches | None = None
    stopped: Literal["conditions", "configurations"] | None = None
    skills: SkillMatches | None = None
    guide_numeric: bool = False

    @property
    def form_boundary_ids(self) -> tuple[str, ...]:
        # Relationships also return the other endpoint of a matched form.
        return () if self.plan.relationship_enabled else self.plan.form_anchor_ids

    @property
    def condition_only(self) -> bool:
        plan = self.plan
        if self.skills is not None:
            return True
        return bool(self.configurations or self.routes or self.guide_numeric) and (
            only_condition_target(str(self.conditions.get("description") or ""))
            and (plan.diagnostics.get("condition_subject_ids") or not (
                plan.entity_anchor_ids or plan.form_anchor_ids or plan.identity_anchor_ids
            ))
            and not (plan.filters.theme or plan.filters.relation or plan.filters.subtype)
        )

    def for_configuration_pages(self, max_bytes: int) -> PreparedQuery:
        """Size only a player's structured equipment pass. The cache still measures actual bytes."""
        if (not self.configurations or not self.condition_only or self.routes or self.skills is not None
                or self.guide_numeric or self.plan.relationship_enabled or self.conditions.get("preferences")
                or any(atom["kind"] != "numeric" for branch in self.conditions.get("clauses", ()) for atom in branch)):
            return self
        # Reserve space for each identity's complete display allowance, including variants.
        rows = min(_PLAYER_CONFIGURATION_ROWS, max_bytes // _ROW_BUDGET_BYTES)
        limit = min(len(self.configurations.rows), rows // DISPLAY_LIMIT)
        return replace(self, retained_limit=limit) if limit > self.retained_limit else self


def _plan_query(
    request: SearchRequest, planner: QueryPlanner, detail: Any, classifier: IntentClassifier | None,
    vector: VectorRetriever | None,
) -> QueryPlan:
    plan = planner.plan(request)
    if plan.skill is not None:
        return focus_skill(plan, request, guide=planner.guide_text is True)
    if classifier is not None and (request.automatic_conditions or planner.guide_text is True):
        plan = assist_question(plan, request, classifier, vector)
        if plan.diagnostics.get("question_stopped"):
            return plan
    plan = focus_question(plan, request)
    if plan.diagnostics.get("question_stopped") or plan.diagnostics.get("focused_question"):
        return plan
    if (plan.request is not None and not plan.diagnostics.get("query_conditions", {}).get("issues")
            and not plan.diagnostics.get("query_conditions", {}).get("route")
            and not request.filters.values() and not request.numeric_conditions and not request.condition_branches
            and (not request.entity_types or "location" in request.entity_types)):
        place = directional_place_lookup(plan, detail)
        if place is not None:
            entity_id, name = place
            lookup = planner.plan(replace(request, query=name, content_scope=plan.content_scope,
                                               allowed_entity_ids=frozenset((entity_id,))))
            plan = replace(lookup, original_query=plan.original_query, diagnostics={
                **lookup.diagnostics, "query_conditions": plan.diagnostics["query_conditions"],
                "directional_place_match": entity_id,
            })
    return plan


def _weapon_scope(
    plan: QueryPlan, conditions: dict[str, Any], request: SearchRequest, detail: Any,
) -> QueryPlan:
    return _subtype_scope(plan, conditions, conditions.get("weapon_types"), request.manual_weapon_types,
                          getattr(detail, "eligible_weapon_types", None), "武器类型")


def _subtype_scope(
    plan: QueryPlan, conditions: dict[str, Any], automatic: list[Any] | None,
    manual: tuple[Any, ...], matcher: Any, label: str,
) -> QueryPlan:
    if not automatic or plan.request is None or conditions.get("issues"):
        return plan
    selected = [kind for kind in automatic if kind in manual] if manual else automatic
    if not selected:
        conditions["issues"] = [f"输入中的{label}与手动选择冲突，请调整其中一项。"]
        return plan
    eligible = matcher(selected) if callable(matcher) else None
    if eligible is None:
        conditions["issues"] = [f"当前资料无法可靠核对该{label}，请撤销自动条件或改写类别。"]
        return plan
    if plan.request.allowed_entity_ids is not None:
        eligible &= plan.request.allowed_entity_ids
    return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible))


def _equipment_subject_scope(
    plan: QueryPlan, conditions: dict[str, Any], subjects: tuple[str, ...], structured: Any,
) -> QueryPlan:
    request = plan.request
    if request is None or "equipment:subject" in request.ignored_conditions:
        return plan
    mentions = tuple(plan.diagnostics.get("condition_subject_mentions") or plan.mention_matches)
    eligible = restrict_equipment_subjects(request, structured, subjects, mentions)
    names = list(plan.diagnostics["condition_subject_names"])
    conditions["equipment_subjects"] = names
    label = {
        "id": "equipment:subject",
        "label": "只核对" + "、".join(f"「{name}」" for name in names),
        "label_en": "Check only " + ", ".join(f"“{name}”" for name in names),
    }
    conditions["applied"] = [label, *conditions.get("applied", ())]
    if not eligible:
        add_notice(conditions, "指定装备不在当前筛选范围内。", "The named equipment is outside the selected filters.")
    return replace(plan, request=replace(request, allowed_entity_ids=eligible),
                   diagnostics={**plan.diagnostics, "query_conditions": conditions})


def _guide_numeric_scope(
    plan: QueryPlan, request: SearchRequest, conditions: dict[str, Any],
    matcher: GuideNumericFilter, structured: Any,
) -> tuple[QueryPlan, bool]:
    if (not request.automatic_conditions or not conditions.get("branches") or plan.request is None
            or request.numeric_conditions or request.condition_branches
            or conditions.get("equipment") or request.filters.values()):
        return plan, False
    matches = matcher(conditions, plan.request.entity_types) if guide_numeric_supported(plan, conditions) else None
    if matches is None:
        conditions.update(
            issues=["当前图鉴无法在所选类别中核实全部条件。请调整筛选条件，或关闭自动识别后搜索原文。"],
            issues_en=["This guide cannot verify every condition for the selected types. "
                       "Adjust the filters or disable automatic conditions to search the text."],
        )
        return plan, False
    eligible = matches & structured.eligible_entity_ids(plan.request)
    if not eligible:
        add_notice(conditions, "没有已核实的图鉴条目满足这些条件。", "No verified guide entries meet these conditions.")
    return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                   diagnostics={**plan.diagnostics, "query_conditions": conditions,
                                "numeric_eligible_count": len(eligible)}), True


def _guide_numeric_retrieval(plan: QueryPlan, conditions: dict[str, Any], planner: QueryPlanner) -> QueryPlan:
    """Search remaining words normally, keeping the verified range and its condition chips."""
    assert plan.request is not None and plan.request.allowed_entity_ids is not None
    text = guide_numeric_remainder(conditions["description"], has_type=bool(conditions.get("entity_types")))
    if not text or plan.mention_matches:
        return plan
    # The numeric part has already been proved. Asking for the comparison to
    # occur in prose as well would reject even exact keyword matches.
    residual = planner.plan(replace(plan.request, query=text, automatic_conditions=False))
    if residual.request is None or residual.is_empty:
        return plan
    eligible = plan.request.allowed_entity_ids
    if residual.request.allowed_entity_ids is not None:
        eligible &= residual.request.allowed_entity_ids
    return replace(
        residual, original_query=plan.original_query,
        request=replace(residual.request, allowed_entity_ids=eligible),
        diagnostics={**residual.diagnostics, "query_conditions": conditions, "numeric_eligible_count": len(eligible)},
    )


def _route_scope(
    plan: QueryPlan, conditions: dict[str, Any], request: SearchRequest,
    retrievers: dict[str, Any], timing: SearchTiming,
) -> tuple[QueryPlan, RouteMatches | None]:
    routes = None
    if plan.request is not None and not conditions.get("issues"):
        route_started = timing.begin()
        try:
            route_query = RouteQuery.from_request(request, conditions.get("route") or {})
        except ValueError as exc:
            conditions["issues"] = [*conditions.get("issues", ()), str(exc)]
        else:
            if route_query is not None:
                routes = RouteMatches.find(route_query, plan.request, retrievers["structured"])
                plan = replace(plan, request=replace(plan.request, allowed_entity_ids=frozenset(routes.by_owner)))
                if not routes.by_owner:
                    add_notice(conditions, "没有一条有来源的获取记录同时满足全部路线条件。",
                               "No documented acquisition route meets all of these conditions.")
        timing.end_sub("configuration_filtering", "acquisition", route_started)
    if conditions.get('issues') or routes is not None:
        plan = replace(plan, diagnostics={**plan.diagnostics, 'query_conditions': conditions})
    return plan, routes


def prepare_query(
    request: SearchRequest,
    *,
    planner: QueryPlanner,
    detail: Any,
    retrievers: dict[str, Any],
    player_results_enabled: bool,
    timing: SearchTiming,
    classifier: IntentClassifier | None = None,
    vector: VectorRetriever | None = None,
    reviewed: ReviewedAnswer | None = None,
    guide_numeric_filter: GuideNumericFilter | None = None,
) -> PreparedQuery:
    planning_started = timing.begin()
    planning_request = request
    if planner.guide_text is True and guide_numeric_filter and request.automatic_conditions and not reviewed:
        text = guide_numeric_text(request.query)
        if text != request.query:
            planning_request = replace(request, query=text)
    plan = reviewed.plan(request, planner) if reviewed else _plan_query(planning_request, planner, detail, classifier, vector)
    if not reviewed and planner.guide_text is not True:
        plan = focus_character_request(plan, request, retrievers.get("structured"))
    if planning_request is not request:
        plan = replace(plan, original_query=request.query)
    timing.end("planning", planning_started)
    configurations_started = timing.begin()
    conditions = dict(plan.diagnostics.get('query_conditions') or {})
    if plan.diagnostics.get("question_stopped"):
        timing.end("configuration_filtering", configurations_started)
        return PreparedQuery(plan, conditions, request.limit, stopped="conditions")
    configuration_query = None
    guide_numeric = False
    if planner.guide_text is True and not conditions.get("issues"):
        if guide_numeric_filter is not None:
            plan, guide_numeric = _guide_numeric_scope(
                plan, request, conditions, guide_numeric_filter, retrievers["structured"],
            )
        if not guide_numeric and not conditions.get("issues") and (issue := guide_configuration_issue(request, conditions)):
            conditions.update(issues=[issue[0]], issues_en=[issue[1]])
    subjects = tuple(plan.diagnostics.get("condition_subject_ids") or ())
    numeric_subject = bool(plan.skill or subjects) and (
        request.filters.stat_min is not None or request.filters.stat_max is not None
    )
    if not guide_numeric and (conditions.get("branches") or conditions.get("equipment") or request.numeric_conditions or numeric_subject
            or request.condition_branches) and plan.request is not None:
        try:
            configuration_query = ConfigurationQuery.from_request(plan.request, conditions)
        except ValueError as exc:
            conditions["issues"] = [*conditions.get("issues", ()), str(exc)]
    if ((conditions.get("armor_slots") and request.manual_weapon_types)
            or (conditions.get("weapon_types") and request.manual_armor_slots)):
        conditions["issues"] = [*conditions.get("issues", ()), "防具部位与武器类型冲突，请调整其中一项。"]
    if not guide_numeric:
        plan = _weapon_scope(plan, conditions, request, detail)
        plan = _subtype_scope(plan, conditions, conditions.get("armor_slots"), request.manual_armor_slots,
                              getattr(detail, "eligible_armor_slots", None), "防具部位")
    if (subjects and (configuration_query or guide_numeric) and plan.request is not None and not conditions.get("issues")
            and plan.skill is None and not plan.relationship_enabled):
        plan = _equipment_subject_scope(plan, conditions, subjects, retrievers["structured"])
    skills = None
    if plan.skill is not None and not conditions.get("issues"):
        plan, skills = skill_scope(plan, detail, retrievers["structured"], guide=planner.guide_text is True)
        conditions = dict(plan.diagnostics["query_conditions"])
        if plan.diagnostics.get("question_stopped") or not skills:
            timing.end("configuration_filtering", configurations_started)
            return PreparedQuery(plan, conditions, request.limit, stopped="conditions")
    plan, routes = _route_scope(plan, conditions, request, retrievers, timing)
    if plan.is_empty or conditions.get("issues") or (
        plan.request is not None and plan.request.allowed_entity_ids == frozenset()
    ):
        timing.end("configuration_filtering", configurations_started)
        return PreparedQuery(plan, conditions, request.limit, stopped="conditions")

    assert plan.request is not None
    if guide_numeric:
        plan = _guide_numeric_retrieval(plan, conditions, planner)
    matched = None
    if configuration_query:
        # Armor stats live in the structured rows. The separate equipment
        # projection covers only weapons, shields and ammunition.
        matched = ConfigurationMatches(configuration_query, None if plan.entity_types == ("armor",) else detail)
        try:
            matched.find(plan.request, retrievers["structured"])
        except ScalingUnavailable as error:
            zh, en = configuration_issue(error)
            conditions.update(issues=[zh], issues_en=[en])
            plan = replace(plan, diagnostics={**plan.diagnostics, "query_conditions": conditions})
            timing.end("configuration_filtering", configurations_started)
            return PreparedQuery(plan, conditions, request.limit, stopped="conditions")
        eligible = frozenset(matched.rows)
        plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
        if not eligible:
            timing.end("configuration_filtering", configurations_started)
            if conditions.get("equipment_subjects"):
                add_notice(conditions, "没有可核实的配置同时满足这些条件。",
                           "No verified configuration meets all of these conditions.")
            else:
                add_notice(conditions, "没有符合全部条件的词条，请调整筛选条件。",
                           "No entries meet all of these conditions. Try adjusting the filters.")
            return PreparedQuery(plan, conditions, request.limit, stopped="configurations")
    elif plan.filters.stat_min is not None or plan.filters.stat_max is not None:
        eligible = retrievers["structured"].eligible_numeric_entities(plan.request)
        plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
    timing.end('configuration_filtering', configurations_started)
    retained_limit = 80 if player_results_enabled and plan.diagnostics.get('descriptive_context') else request.limit
    plan = replace(plan, request=replace(plan.request, limit=max(request.limit, retained_limit)))
    return PreparedQuery(plan, conditions, retained_limit, matched, routes, skills=skills, guide_numeric=guide_numeric)

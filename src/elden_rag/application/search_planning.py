"""Resolve user constraints before running the lexical and vector channels."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Literal

from elden_rag.application.acquisition_search import RouteMatches
from elden_rag.application.configuration_search import ConfigurationMatches, ConfigurationQuery
from elden_rag.application.search_projection import directional_place_lookup
from elden_rag.application.search_timing import SearchTiming
from elden_rag.retrieval.base import SearchRequest
from elden_rag.retrieval.conditions import only_condition_target
from elden_rag.retrieval.planner import QueryPlan, QueryPlanner
from elden_rag.retrieval.route_query import RouteQuery


@dataclass(frozen=True, slots=True)
class PreparedQuery:
    plan: QueryPlan
    conditions: dict[str, Any]
    retained_limit: int
    configurations: ConfigurationMatches | None = None
    routes: RouteMatches | None = None
    stopped: Literal["conditions", "configurations"] | None = None

    @property
    def form_boundary_ids(self) -> tuple[str, ...]:
        # Relationships also return the other endpoint of a matched form.
        return () if self.plan.relationship_enabled else self.plan.form_anchor_ids

    @property
    def condition_only(self) -> bool:
        plan = self.plan
        return bool(self.configurations or self.routes) and (
            only_condition_target(str(self.conditions.get("description") or ""))
            and not (plan.entity_anchor_ids or plan.form_anchor_ids or plan.identity_anchor_ids)
            and not (plan.filters.theme or plan.filters.relation or plan.filters.subtype)
        )


def _plan_query(request: SearchRequest, planner: QueryPlanner, detail: Any) -> QueryPlan:
    plan = planner.plan(request)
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
    weapon_types = conditions.get("weapon_types")
    if not weapon_types:
        return plan
    if request.manual_weapon_types:
        manual = set(request.manual_weapon_types)
        weapon_types = [kind for kind in weapon_types if kind in manual]
        if not weapon_types:
            conditions["issues"] = [*conditions.get("issues", ()), "输入中的武器类型与手动选择冲突，请调整其中一项。"]
            return plan
    matcher = getattr(detail, "eligible_weapon_types", None)
    if not callable(matcher):
        conditions["issues"] = [*conditions.get("issues", ()), "当前资料无法可靠核对该武器类型，请撤销自动条件或改写类别。"]
        return plan
    if plan.request is None:
        return plan
    eligible = matcher(weapon_types)
    if plan.request.allowed_entity_ids is not None:
        eligible &= plan.request.allowed_entity_ids
    return replace(plan, request=replace(plan.request, allowed_entity_ids=eligible))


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
                    conditions["notices"] = [*conditions.get("notices", ()), "没有一条有来源的获取记录同时满足全部路线条件。"]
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
) -> PreparedQuery:
    planning_started = timing.begin()
    plan = _plan_query(request, planner, detail)
    timing.end("planning", planning_started)
    configurations_started = timing.begin()
    conditions = dict(plan.diagnostics.get('query_conditions') or {})
    configuration_query = None
    if (conditions.get("branches") or conditions.get("equipment") or request.numeric_conditions
            or request.condition_branches) and plan.request is not None:
        try:
            configuration_query = ConfigurationQuery.from_request(plan.request, conditions)
        except ValueError as exc:
            conditions["issues"] = [*conditions.get("issues", ()), str(exc)]
    plan = _weapon_scope(plan, conditions, request, detail)
    plan, routes = _route_scope(plan, conditions, request, retrievers, timing)
    if plan.is_empty or conditions.get("issues") or (
        plan.request is not None and plan.request.allowed_entity_ids == frozenset()
    ):
        timing.end("configuration_filtering", configurations_started)
        return PreparedQuery(plan, conditions, request.limit, stopped="conditions")

    assert plan.request is not None
    matched = None
    if configuration_query:
        matched = ConfigurationMatches(configuration_query, detail)
        matched.find(plan.request, retrievers["structured"])
        eligible = frozenset(matched.rows)
        plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
        if not eligible:
            timing.end("configuration_filtering", configurations_started)
            conditions["notices"] = ["没有符合全部条件的词条，请调整筛选条件。"]
            return PreparedQuery(plan, conditions, request.limit, stopped="configurations")
    elif plan.filters.stat_min is not None or plan.filters.stat_max is not None:
        eligible = retrievers["structured"].eligible_numeric_entities(plan.request)
        plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                       diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
    timing.end('configuration_filtering', configurations_started)
    retained_limit = 80 if player_results_enabled and plan.diagnostics.get('descriptive_context') else request.limit
    plan = replace(plan, request=replace(plan.request, limit=max(request.limit, retained_limit)))
    return PreparedQuery(plan, conditions, retained_limit, matched, routes)

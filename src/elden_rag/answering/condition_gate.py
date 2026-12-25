"""Check explicit search requirements against evidence that survived selection."""
from __future__ import annotations

from elden_rag.application.acquisition_search import RouteQuery
from elden_rag.application.search_service import SearchResponse
from elden_rag.domain.answer import Evidence, EvidenceBundle
from elden_rag.domain.equipment import NumericPredicate, matches_selection
from elden_rag.retrieval.base import SearchRequest, StructuredFilters, numeric_bounds_allow


def _supports_route(item: Evidence, route: RouteQuery) -> bool:
    fact = item.structured_fact or {}
    if item.evidence_type != "acquisition" or not fact.get("acquisition_id"):
        return False
    return route.matches({
        **fact,
        "source_refs": [ref.model_dump(exclude_none=True) for ref in item.source_refs],
    })


def unmet_condition(response: SearchResponse, bundle: EvidenceBundle) -> str | None:
    if not bundle.is_generatable:
        return None
    conditions = response.query_conditions
    branches = conditions.get("branches") or ()
    selected = conditions.get("equipment") or {}
    filters = StructuredFilters.from_mapping(response.request.get("filters"))
    # A text-only alternative does not need a stat. Navigation hints are not
    # user constraints and cannot make an ordinary question unanswerable.
    needs_stat = bool(
        (branches and all(branches)) or selected
        or filters.stat_min is not None or filters.stat_max is not None
    )
    route = None
    if conditions.get("route") or filters.region or filters.location or filters.acquisition_type:
        route = RouteQuery.from_request(
            SearchRequest(query=bundle.query, filters=filters), conditions.get("route") or {},
        )
    if not needs_stat and route is None:
        return None

    direct = [item for item in bundle.evidence if item.entity_id and item.strength == "direct"]
    stats = set()
    if needs_stat:
        alternatives = tuple(tuple(NumericPredicate(**atom) for atom in branch) for branch in branches)
        for item in direct:
            fact = item.structured_fact or {}
            if item.evidence_type != "stat" or not matches_selection(fact, selected):
                continue
            if not numeric_bounds_allow(fact, filters):
                continue
            if not alternatives or any(all(predicate.matches(fact) for predicate in branch) for branch in alternatives):
                stats.add(item.entity_id)
        if not stats:
            return "missing_configuration_evidence"
    if route is not None:
        routes = {item.entity_id for item in direct if _supports_route(item, route)}
        if not routes:
            return "missing_acquisition_evidence"
        if needs_stat and stats.isdisjoint(routes):
            return "disjoint_condition_owners"
    return None

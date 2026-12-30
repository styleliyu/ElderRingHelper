"""Check explicit search requirements against evidence that survived selection."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any

from elden_rag.domain.answer import Evidence, EvidenceBundle
from elden_rag.domain.equipment import NumericPredicate, matches_selection
from elden_rag.domain.equipment_evidence import CONFIGURATION_PREFIX
from elden_rag.domain.search import SearchResponse
from elden_rag.domain.search_scope import allowed_stat_contexts
from elden_rag.domain.weapon_scaling import ScalingUnavailable, scaling_layout
from elden_rag.retrieval.base import (
    SearchRequest, StructuredFilters, numeric_bounds_allow, validate_condition_limits, validate_numeric_predicates,
)
from elden_rag.retrieval.configuration_lists import CONFIGURATION_EXCLUSION_KEYS
from elden_rag.retrieval.route_query import RouteQuery

from .evidence_scope import claim_scope_failures


def _supports_route(item: Evidence, route: RouteQuery) -> bool:
    fact = item.structured_fact or {}
    if item.evidence_type != "acquisition" or not fact.get("acquisition_id"):
        return False
    return route.matches({
        **fact,
        "source_refs": [ref.model_dump(exclude_none=True) for ref in item.source_refs],
    })


def _supports_selection(item: Evidence, selected: Mapping[str, str | int]) -> bool:
    fact = item.structured_fact or {}
    if CONFIGURATION_EXCLUSION_KEYS.isdisjoint(selected):
        return matches_selection(fact, selected)

    # Reuse the exact input validation used to search the complete series.
    # An exclusion requires both real axes on a verified vanilla detail row.
    from elden_rag.storage.configuration_exclusions import _split_selection
    from elden_rag.storage.weapon_matrix import AFFINITIES

    if (not item.evidence_id.startswith(CONFIGURATION_PREFIX) or "inherited_from" in fact
            or any(ref.dataset not in (None, "eldenring") for ref in item.source_refs)
            or not {"EquipParamWeapon", "ReinforceParamWeapon"} <= {ref.table for ref in item.source_refs}):
        return False
    try:
        positive, excluded_affinities, excluded_levels = _split_selection(selected)
        if scaling_layout(item.game_version or "").dataset != "eldenring":
            return False
    except (ScalingUnavailable, TypeError):
        return False
    affinity, level = fact.get("affinity"), fact.get("upgrade_level")
    return (
        affinity in AFFINITIES and affinity not in excluded_affinities
        and type(level) is int and 0 <= level <= 25 and level not in excluded_levels
        and matches_selection(fact, positive)
    )


@dataclass(frozen=True, slots=True)
class ConditionProof:
    reason: str | None = None
    evidence_ids: frozenset[str] | None = None


def _predicates(atoms: Any) -> tuple[NumericPredicate, ...]:
    if not isinstance(atoms, (list, tuple)):
        raise ValueError("invalid numeric predicates")
    predicates = tuple(NumericPredicate(**atom) for atom in atoms)
    validate_numeric_predicates(predicates)
    return predicates


def _measured(field: str, fact: Mapping[str, Any]) -> bool:
    value: Any = fact
    for key in field.split("."):
        value = value.get(key) if isinstance(value, Mapping) else None
    return type(value) in (float, int) and math.isfinite(value)


def _proves(predicate: NumericPredicate, fact: Mapping[str, Any]) -> bool:
    # Browsing may keep an unknown value. A claim about a bound requires a measurement.
    if predicate.operator == "not_gt" and not _measured(predicate.field, fact):
        return False
    return predicate.matches(fact)


def condition_proof(
    response: SearchResponse, bundle: EvidenceBundle, *, request: SearchRequest | None = None,
    require_route: bool = False, required_fields: tuple[str, ...] = (),
) -> ConditionProof:
    if not bundle.is_generatable:
        return ConditionProof()
    try:
        return _condition_proof(response, bundle, request, require_route, required_fields)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        return ConditionProof("invalid_search_conditions")


def unmet_condition(
    response: SearchResponse, bundle: EvidenceBundle, *, request: SearchRequest | None = None,
) -> str | None:
    return condition_proof(response, bundle, request=request).reason


def _condition_proof(
    response: SearchResponse, bundle: EvidenceBundle, request: SearchRequest | None,
    require_route: bool, required_fields: tuple[str, ...],
) -> ConditionProof:
    conditions = response.query_conditions
    if (conditions.get("issues")
            or (conditions.get("question") or {}).get("kind") in {"partial", "unsupported", "clarify"}):
        return ConditionProof("incomplete_question")
    groups = conditions.get("branches", ())
    bounds = request.numeric_conditions if request else response.request.get("numeric_conditions", ())
    alternatives = request.condition_branches if request else response.request.get("condition_branches", ())
    validate_condition_limits(groups, alternatives, bounds)
    branches = tuple(_predicates(group) for group in groups)
    selected = conditions.get("equipment") or {}
    filters = request.filters if request else StructuredFilters.from_mapping(response.request.get("filters"))
    manual = bounds if request else _predicates(bounds)
    choices = alternatives if request else tuple(_predicates(group) for group in alternatives)
    # A text-only alternative does not need a stat. Navigation hints are not
    # user constraints and cannot make an ordinary question unanswerable.
    needs_stat = bool(
        required_fields or (branches and all(branches)) or selected or manual or (choices and all(choices))
        or filters.stat_min is not None or filters.stat_max is not None
    )
    route = None
    if require_route or conditions.get("route") or filters.region or filters.location or filters.acquisition_type:
        route = RouteQuery.from_request(
            request or SearchRequest(
                query=bundle.query, filters=filters,
                catalog_regions=tuple(response.request.get("catalog_regions", ())),
                catalog_acquisition_types=tuple(response.request.get("catalog_acquisition_types", ())),
            ), conditions.get("route") or {}, require_route=require_route,
        )
    if not needs_stat and route is None:
        return ConditionProof()

    direct = [item for item in bundle.evidence if item.entity_id and item.strength == "direct"]
    stats = []
    if needs_stat:
        if not CONFIGURATION_EXCLUSION_KEYS.isdisjoint(selected):
            scopes = (response.request, response.query_plan, response.query_plan.get("diagnostics"), bundle.diagnostics)
            if any(scope.get("dataset_id") not in (None, "eldenring") for scope in scopes if isinstance(scope, Mapping)):
                return ConditionProof("missing_configuration_evidence")
        requested = request.stat_context if request else response.request.get("stat_context", "any")
        context = response.query_plan.get("stat_context") or requested
        contexts = allowed_stat_contexts(context)
        if requested != "any":
            contexts &= allowed_stat_contexts(requested)
        for item in direct:
            fact = item.structured_fact or {}
            if item.evidence_type != "stat" or not _supports_selection(item, selected):
                continue
            if not all(_measured(field, fact) for field in required_fields):
                continue
            if ("context" in fact or context != "any" or requested != "any") and fact.get("context") not in contexts:
                continue
            if not numeric_bounds_allow(fact, filters) or not all(_proves(p, fact) for p in manual):
                continue
            if choices and not any(all(_proves(p, fact) for p in branch) for branch in choices):
                continue
            if not branches or any(all(_proves(p, fact) for p in branch) for branch in branches):
                stats.append(item)
        if not stats:
            return ConditionProof("missing_configuration_evidence")
    routes = []
    if route is not None:
        routes = [item for item in direct if _supports_route(item, route)]
        if not routes:
            return ConditionProof("missing_acquisition_evidence")
        if needs_stat:
            pairs = [(stat, source) for stat in stats for source in routes if stat.entity_id == source.entity_id]
            if not pairs:
                return ConditionProof("disjoint_condition_owners")
            failures = [claim_scope_failures(pair, bundle) for pair in pairs]
            if all(failures):
                if all("mixed_evidence_version" in reasons for reasons in failures):
                    return ConditionProof("disjoint_condition_versions")
                return ConditionProof("disjoint_condition_scopes")
            return ConditionProof(evidence_ids=frozenset(
                item.evidence_id for pair, failure in zip(pairs, failures, strict=True) if not failure for item in pair
            ))
    return ConditionProof(evidence_ids=frozenset(item.evidence_id for item in (*stats, *routes)))

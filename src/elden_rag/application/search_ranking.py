"""Combine lexical and vector results, then validate their evidence before display."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
import time
from typing import Any

from elden_rag.application.search_channels import ChannelResults, accepts_keyword
from elden_rag.application.search_planning import PreparedQuery
from elden_rag.application.search_projection import hydration_failures
from elden_rag.application.search_timing import SearchTiming
from elden_rag.retrieval.admission import annotate_admission
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.evidence_hydrator import (
    EvidenceContract, EvidenceHydrator, HydrationResult, evidence_contract_for_plan,
)
from elden_rag.retrieval.fusion import FusedCandidate, FusionResult, fuse_candidates
from elden_rag.retrieval.hybrid import HybridEngine, HybridFusionResult, vector_route_allowed
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import ReadOnlyRepository


@dataclass(frozen=True, slots=True)
class RankedSearch:
    raw: dict[str, list[Candidate]]
    candidates: tuple[FusedCandidate, ...]
    weak_candidates: tuple[FusedCandidate, ...]
    hydration: HydrationResult | None
    unavailable_evidence: dict[str, str]
    vector_allowed: bool
    location_post_filter: bool
    hybrid: bool
    backend: str
    latency_ms: dict[str, float]
    degraded_reason: str | None


def _fetch_vectors(
    retriever: VectorRetriever, engine: HybridEngine, primary: ChannelResults, *,
    post_filter: bool, timing: SearchTiming, subtimings: dict[str, float], latency: dict[str, float],
) -> tuple[Candidate, ...]:
    request = primary.plan.request
    assert request is not None
    started = time.perf_counter()
    kwargs: dict[str, Any] = {}
    retrieve = getattr(retriever, "retrieve", None)
    timed = getattr(retriever, "retrieve_with_timings", None)
    internal_timing = timing.enabled and callable(timed) and accepts_keyword(timed, "timing_sink")
    if post_filter and callable(retrieve) and accepts_keyword(retrieve, "post_filter_entity_types"):
        if not internal_timing or accepts_keyword(timed, "post_filter_entity_types"):
            kwargs["post_filter_entity_types"] = True
    try:
        if engine.config.vector_search_k > request.limit:
            request = replace(request, limit=engine.config.vector_search_k)
        if internal_timing:
            return timed(request, timing_sink=subtimings, **kwargs)
        return retriever.retrieve(request, **kwargs)
    finally:
        latency["vector"] = (time.perf_counter() - started) * 1000
        if timing.enabled and not internal_timing:
            subtimings["store_search"] = latency["vector"]


def _add_vectors(
    primary: ChannelResults, prepared: PreparedQuery, engine: HybridEngine | None,
    retriever: VectorRetriever | None, *, post_filter: bool, timing: SearchTiming,
) -> tuple[bool, str | None, dict[str, float]]:
    started = timing.begin()
    plan, raw = primary.plan, primary.raw
    latency: dict[str, float] = {}
    subtimings: dict[str, float] = {}
    allowed = False
    degraded = None
    if engine is not None and engine.enabled and not plan.diagnostics.get("focused_question"):
        if retriever is None:
            degraded = "vector backend is not attached"
        elif (not primary.condition_only and not primary.literal_location
                and vector_route_allowed(plan, engine.config)
                and (engine.config.admission_mode in {"hard_anchor_competitive", "hard_anchor_rrf"}
                     or not raw["exact"])):
            try:
                vectors = _fetch_vectors(
                    retriever, engine, primary, post_filter=post_filter,
                    timing=timing, subtimings=subtimings, latency=latency,
                )
            except Exception as exc:
                degraded = f"vector route unavailable: {type(exc).__name__}"
            else:
                allowed = True
                vectors = annotate_admission(vectors, plan, channel="vector", config=engine.config)
                forms = set(prepared.form_boundary_ids)
                raw["vector"].extend(c for c in vectors if not forms or c.entity_id in forms)
    timing.end("vector", started)
    for name in ("embedding", "store_search"):
        timing.set_sub("vector", name, subtimings.get(name, 0.0))
    if not allowed and raw.get("bm25"):
        # Drop only the extra lexical candidates admitted for hybrid competition.
        raw["bm25"] = [c for c in raw["bm25"] if not c.diagnostics.get("p22_bm25_override")]
    return allowed, degraded, latency


def _with_budget(engine: HybridEngine, *, retained_limit: int, fusion_limit: int) -> HybridEngine:
    if fusion_limit <= engine.config.output_k:
        return engine
    config = replace(
        engine.config, output_k=fusion_limit, fetch_k=max(retained_limit, engine.config.fetch_k),
    )
    return HybridEngine(config, enabled=engine.enabled)


def _fuse(
    primary: ChannelResults, engine: HybridEngine | None, *, build_id: str, vector_allowed: bool,
    player_results_enabled: bool, retained_limit: int,
) -> tuple[dict[str, list[Candidate]], FusionResult | HybridFusionResult]:
    plan, raw = primary.plan, primary.raw
    assert plan.request is not None
    if plan.request.allowed_entity_ids is not None:
        for channel, values in raw.items():
            raw[channel] = [c for c in values if c.entity_id in plan.request.allowed_entity_ids]
    kwargs = dict(
        query=plan.normalized_query, query_terms=plan.keywords,
        relationship_enabled=plan.relationship_enabled, build_id=build_id,
    )
    if engine is None:
        return raw, fuse_candidates(raw, **kwargs)
    fusion_limit = retained_limit
    if plan.diagnostics.get("descriptive_context") and not primary.condition_only:
        raw = {channel: [
            replace(c, diagnostics={**c.diagnostics, "admission_class": "competitive"}) for c in candidates
        ] for channel, candidates in raw.items()}
        if player_results_enabled:
            # Check description support before trimming the bounded union to the final identity budget.
            fusion_limit = max(retained_limit, len({c.entity_id for rows in raw.values() for c in rows}))
    engine = _with_budget(engine, retained_limit=retained_limit, fusion_limit=fusion_limit)
    return raw, engine.fuse(raw, vector_allowed=vector_allowed, **kwargs)


def _hydrate(
    primary: ChannelResults, prepared: PreparedQuery, evidence_contract: EvidenceContract | None,
    hydrator: EvidenceHydrator, candidates_to_hydrate: tuple[FusedCandidate, ...], timing: SearchTiming,
) -> HydrationResult:
    routes, plan = prepared.routes, primary.plan
    clauses = prepared.conditions.get("clauses") or ()
    acquisition_matches = primary.acquisition_matches
    effects = tuple(dict.fromkeys(
        atom["label"] for clause in clauses for atom in clause if atom["kind"] == "effect"
    ))
    hydration_callable = hydrator.hydrate
    hydration_kwargs: dict[str, Any] = {}
    if timing.enabled and accepts_keyword(hydration_callable, "collect_timings"):
        hydration_kwargs["collect_timings"] = True
    hydration_contract = evidence_contract
    if hydration_contract is None and (acquisition_matches or routes is not None):
        default_contract = evidence_contract_for_plan(plan)
        hydration_contract = replace(default_contract, evidence_types=tuple(dict.fromkeys(
            ("acquisition", *default_contract.evidence_types),
        )))
    elif hydration_contract is None and effects and all(
        any(atom["kind"] == "effect" for atom in clause) for clause in clauses
    ):
        hydration_contract = EvidenceContract("entity_detail", ("description",))
    if hydration_contract is not None:
        if not accepts_keyword(hydration_callable, "contract"):
            raise TypeError("evidence hydrator does not accept an explicit contract")
        hydration_kwargs["contract"] = hydration_contract
    query = " ".join(effects)
    return hydration_callable(
        replace(plan, normalized_query=query) if query else plan, candidates_to_hydrate, **hydration_kwargs,
    )


def rank_candidates(
    primary: ChannelResults, prepared: PreparedQuery, *,
    repository: ReadOnlyRepository, engine: HybridEngine | None, vector_retriever: VectorRetriever | None,
    evidence_hydrator: EvidenceHydrator | None, player_results_enabled: bool,
    evidence_contract: EvidenceContract | None, timing: SearchTiming,
) -> RankedSearch:
    plan = primary.plan
    post_filter = bool(
        engine is not None and engine.config.location_entity_type_post_filter
        and plan.intent.value == "location" and not plan.diagnostics.get("explicit_entity_types", False)
        and not prepared.conditions.get("entity_types")
    )
    vector_allowed, degraded_reason, latency = _add_vectors(
        primary, prepared, engine, vector_retriever, post_filter=post_filter, timing=timing,
    )
    started = timing.begin()
    raw, fusion = _fuse(
        primary, engine, build_id=repository.build_id, player_results_enabled=player_results_enabled,
        retained_limit=prepared.retained_limit, vector_allowed=vector_allowed,
    )
    timing.end("fusion", started)
    hybrid = bool(engine is not None and getattr(fusion, "enabled", False))
    backend = engine.config.backend if engine is not None and hybrid else "p1"
    main_candidates, weak_candidates = fusion.candidates, fusion.weak_candidates
    conditions, routes = prepared.conditions, prepared.routes
    hydration = None
    unavailable_evidence = {}
    hydration_started = timing.begin()
    clauses = conditions.get("clauses") or ()
    semantic_conditions = any(atom["kind"] == "effect" for clause in clauses for atom in clause)
    allow_routes = evidence_contract is None or "acquisition" in evidence_contract.evidence_types
    if routes is not None:
        minimum = evidence_contract.minimum_evidence_count if evidence_contract is not None else 1
        main_candidates = routes.bind(main_candidates, allow_routes=allow_routes, minimum=minimum)
        weak_candidates = routes.bind(weak_candidates, allow_routes=allow_routes, minimum=minimum)
    hybrid_hydration = (
        hybrid and engine is not None and engine.config.evidence_hydration and evidence_hydrator is not None
    )
    if (hybrid_hydration or semantic_conditions or plan.diagnostics.get("guide_description")
            or (routes is not None and evidence_contract is not None)):
        candidates_to_hydrate = (*main_candidates, *weak_candidates)
        hydration = _hydrate(
            primary, prepared, evidence_contract,
            evidence_hydrator or EvidenceHydrator(repository, cache_size=0), candidates_to_hydrate, timing,
        )
        accepted = {candidate.entity_id: candidate for candidate in hydration.candidates}
        main_candidates = tuple(
            accepted[candidate.entity_id]
            for candidate in main_candidates
            if candidate.entity_id in accepted
        )
        weak_candidates = tuple(
            accepted[candidate.entity_id]
            for candidate in weak_candidates
            if candidate.entity_id in accepted
        )
        if routes is not None:
            qualified = hydration.evidence_rows_by_id
            main_candidates = routes.bind(main_candidates, allow_routes=allow_routes,
                                          qualified=qualified, minimum=minimum)
            weak_candidates = routes.bind(weak_candidates, allow_routes=allow_routes,
                                          qualified=qualified, minimum=minimum)
        if hydration.rejected:
            unavailable_evidence = hydration_failures(repository, hydration, candidates_to_hydrate)
            if unavailable_evidence and degraded_reason is None:
                degraded_reason = "one or more candidates failed evidence hydration"
    timing.end("evidence_hydration", hydration_started)
    stages = hydration.diagnostics.get("stage_timings_ms") if hydration is not None else None
    for name in ("entity_prefetch", "supplemental_id_prefetch", "evidence_materialization_and_validation"):
        if isinstance(stages, Mapping):
            timing.set_sub("evidence_hydration", name, stages.get(name))
        timing.ensure_sub("evidence_hydration", name)
    return RankedSearch(
        raw, main_candidates, weak_candidates, hydration, unavailable_evidence,
        vector_allowed, post_filter, hybrid, backend, latency, degraded_reason,
    )

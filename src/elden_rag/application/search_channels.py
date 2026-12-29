"""Collect bounded textual and structured candidates before vector rank fusion."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
import inspect
from typing import Any

from elden_rag.application.article_intents import relationship_candidates
from elden_rag.application.condition_candidates import condition_candidates
from elden_rag.application.search_planning import PreparedQuery, add_notice
from elden_rag.application.search_timing import SearchTiming
from elden_rag.retrieval.base import Candidate, SearchRequest
from elden_rag.retrieval.guide_text import lexical_query
from elden_rag.retrieval.hybrid import HybridEngine, vector_route_allowed
from elden_rag.retrieval.planner import QueryPlan
from elden_rag.storage import ReadOnlyRepository


def accepts_keyword(callable_obj: Any, name: str) -> bool:
    try:
        parameters = inspect.signature(callable_obj).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD or parameter.name == name
        for parameter in parameters
    )


@dataclass(frozen=True, slots=True)
class ChannelResults:
    plan: QueryPlan
    raw: dict[str, list[Candidate]]
    acquisition_matches: tuple[Candidate, ...]
    quest_count: int
    literal_location: bool
    condition_only: bool


def _coverage_requests(plan: QueryPlan) -> list[SearchRequest]:
    assert plan.request is not None
    if not plan.coverage_passes:
        return [plan.request]
    return [
        SearchRequest(
            step.query,
            entity_types=plan.request.entity_types,
            content_scope=plan.request.content_scope,
            stat_context=plan.request.stat_context,
            limit=plan.request.limit,
            require_all_terms=step.require_all_terms,
            filters=plan.request.filters,
            limit_per_group=plan.request.limit_per_group,
            allowed_entity_ids=plan.request.allowed_entity_ids,
            allow_local_descriptions=plan.request.allow_local_descriptions,
        )
        for step in plan.coverage_passes
    ]


def _channel_order(
    plan: QueryPlan, *, literal: bool, condition_only: bool, related: bool, association: bool,
) -> tuple[str, ...]:
    if condition_only and plan.skill is not None:
        return ()
    if plan.intent.value == "structured_filter" and plan.stat_context == "pvp":
        return ("structured",)
    if related:
        return ()
    if literal:
        return ("exact", "bm25")
    if condition_only:
        return ()
    if plan.intent.value == "multi_keyword" and not plan.diagnostics.get("descriptive_context"):
        # Restrict broad theme rows to plans that support acquisition associations.
        return ("exact", "structured", "bm25") if association else ("exact", "bm25")
    return plan.channels


def _exact_arguments(plan: QueryPlan, retrieve: Callable[..., Any], literal: bool) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if plan.form_anchor_ids:
        kwargs.update(anchor_entity_ids=plan.form_anchor_ids, anchor_kind="form",
                      anchor_reason="explicit form mention in long query")
    elif plan.entity_anchor_ids:
        kwargs.update(anchor_entity_ids=plan.entity_anchor_ids, anchor_kind="entity",
                      anchor_reason="explicit entity mention in long query")
    if plan.intent.value not in {"exact_entity", "ambiguous"} and not literal and accepts_keyword(retrieve, "allow_fuzzy"):
        kwargs["allow_fuzzy"] = False
    return kwargs


def _mark_weak_name_matches(candidates: tuple[Candidate, ...]) -> tuple[Candidate, ...]:
    return tuple(
        replace(candidate, diagnostics={
            **candidate.diagnostics,
            "weak": True,
            "admission_class": "weak",
            "admission_reason": "partial text overlap does not establish the queried name",
        })
        if candidate.diagnostics.get("surface_term_coverage", 1.0) < 1.0 else candidate
        for candidate in candidates
    )


@dataclass(frozen=True, slots=True)
class PrimaryChannels:
    repository: ReadOnlyRepository
    retrievers: Mapping[str, Any]
    hybrid_engine: HybridEngine | None
    allow_full_text: bool
    quests: Callable[[QueryPlan], tuple[Candidate, ...]]
    relations: Callable[..., list[Candidate]]
    annotate: Callable[..., tuple[Candidate, ...]]

    def collect(self, request: SearchRequest, prepared: PreparedQuery, timing: SearchTiming) -> ChannelResults:
        plan = prepared.plan
        assert plan.request is not None
        matched = prepared.configurations
        conditions, routes = prepared.conditions, prepared.routes
        retained_limit = prepared.retained_limit
        p1_started = timing.begin()
        raw: dict[str, list[Candidate]] = defaultdict(list)
        condition_only = prepared.condition_only
        if plan.diagnostics.get("relation_scope"):
            started = timing.begin()
            records = relationship_candidates(plan, self.retrievers["structured"])
            raw["structured"].extend(self._filter(records, plan.request.allowed_entity_ids, ()))
            timing.end_sub("p1_retrieval", "structured", started)
            timing.end("p1_retrieval", p1_started)
            for channel in ("exact", "bm25", "quest_projection"):
                timing.ensure_sub("p1_retrieval", channel)
            return ChannelResults(plan, raw, (), 0, False, True)
        if condition_only:
            direct, count = condition_candidates(
                self.retrievers["structured"], configurations=matched, routes=routes, skills=prepared.skills,
                build_id=self.repository.build_id, limit=retained_limit,
                guide_numeric_ids=plan.request.allowed_entity_ids if prepared.guide_numeric else None,
            )
            raw["structured"].extend(direct)
            if prepared.skills is not None and conditions["question"]["kind"] == "skill":
                conditions["question"]["bindings"] = {
                    row.entity_id: [field for field in row.matched_fields if field in {"default_skill", "compatible_ash"}]
                    for row in direct
                }
            if count > retained_limit:
                add_notice(
                    conditions,
                    f"共有 {count} 个候选词条，本次最多保留 {retained_limit} 个。可添加条件缩小范围。",
                    f"Found {count} possible matches. Showing up to {retained_limit}. Add filters to narrow the results.",
                )
                conditions["matched_identity_count"] = count
                conditions["retained_limit"] = retained_limit
                plan = replace(plan, diagnostics={**plan.diagnostics, "query_conditions": conditions})
        engine = self.hybrid_engine
        enabled = engine is not None and engine.enabled
        supplement = bool(engine is not None and enabled and engine.config.relation_endpoint_supplement)
        relations = []
        if plan.relationship_enabled:
            anchors = (*plan.entity_anchor_ids, *plan.form_anchor_ids) if supplement else ()
            relations = self.relations(plan, timing=timing, anchor_ids=anchors)
        raw["structured"].extend(relations)
        literal = (
            plan.intent.value == "location"
            and not plan.diagnostics.get("descriptive_context")
            and not plan.filters.values()
            and not plan.diagnostics.get("explicit_entity_types")
            and not plan.entity_anchor_ids
        )
        association = bool(engine is not None and enabled and engine.config.config_version.startswith("p2_5-")
                           and plan.intent.value == "multi_keyword")
        channels = _channel_order(
            plan, literal=literal, condition_only=condition_only, related=bool(relations), association=association,
        )
        if not self.allow_full_text:
            channels = tuple(channel for channel in channels if channel in {"exact", "structured"})
        competitive = bool(
            engine is not None and enabled
            and engine.config.admission_mode in {"hard_anchor_competitive", "hard_anchor_rrf"}
            and vector_route_allowed(plan, engine.config)
        )
        self._run_passes(
            request, plan, raw, timing, channels,
            literal=literal, competitive=competitive, association=association, form_ids=set(prepared.form_boundary_ids),
        )
        acquisitions = self._add_acquisitions(request, plan, prepared, raw, condition_only)
        quest_count = self._add_quests(request, plan, raw, timing, prepared.form_boundary_ids)
        if "quest_step_order" in plan.diagnostics and quest_count == len(raw["structured"]) == 1:
            candidate = raw["structured"][0]
            matches = candidate.diagnostics.get("quest_matches") or ()
            if len(matches) == 1:
                plan = replace(plan, diagnostics={**plan.diagnostics, "quest_step_match": {
                    "entity_id": candidate.entity_id, "stage_id": matches[0]["stage_id"],
                }})
        if plan.relationship_enabled and supplement:
            self._supplement_relations(plan, raw, timing)
        timing.end("p1_retrieval", p1_started)
        for channel in ("exact", "structured", "bm25", "quest_projection"):
            timing.ensure_sub("p1_retrieval", channel)
        return ChannelResults(plan, raw, acquisitions, quest_count, literal, condition_only)

    def _run_passes(
        self, request: SearchRequest, plan: QueryPlan, raw: dict[str, list[Candidate]], timing: SearchTiming,
        channels: tuple[str, ...], *, literal: bool, competitive: bool, association: bool, form_ids: set[str],
    ) -> None:
        for pass_request in _coverage_requests(plan):
            pass_has_candidates = False
            for channel in channels:
                channel_started = timing.begin()
                protected = bool(
                    (plan.intent.value in {"exact_entity", "ambiguous"} and raw["exact"])
                    or (plan.intent.value in {"acquisition", "theme", "structured_filter", "location"}
                        and raw["structured"])
                )
                if channel == "bm25" and protected and not competitive:
                    continue
                candidates = self._retrieve(
                    channel, plan, pass_request, literal=literal, association=association,
                    override=competitive and protected,
                )
                candidates = self._filter(candidates, request.allowed_entity_ids, form_ids)
                raw[channel].extend(candidates)
                if candidates and (plan.intent.value != "multi_keyword" or channel in {"exact", "bm25"}):
                    pass_has_candidates = True
                timing.end_sub("p1_retrieval", channel, channel_started, accumulate=True)
            # A successful full-term pass takes precedence over partial combinations.
            if pass_has_candidates:
                break

    def _retrieve(
        self, channel: str, plan: QueryPlan, request: SearchRequest, *,
        literal: bool, association: bool, override: bool,
    ) -> tuple[Candidate, ...]:
        retrieve = self.retrievers[channel].retrieve
        kwargs = {}
        if channel == "exact":
            kwargs = _exact_arguments(plan, retrieve, literal)
        if channel == "structured" and association:
            assert self.hybrid_engine is not None
            if accepts_keyword(retrieve, "association_only"):
                kwargs["association_only"] = True
            request = replace(request, limit=max(request.limit, self.hybrid_engine.config.vector_search_k))
        if channel == "bm25" and (clues := plan.diagnostics.get("guide_english_clues")):
            request = replace(request, query=lexical_query(clues))
        candidates = self.annotate(retrieve(request, **kwargs), plan, channel=channel)
        if channel == "bm25" and (plan.intent.value == "exact_entity" or literal):
            candidates = _mark_weak_name_matches(candidates)
        if channel == "structured" and association:
            linked = tuple(c for c in candidates if any(
                str(field).startswith("acquisition.") for field in c.matched_fields
            ))
            if linked:
                candidates = linked
        if channel == "bm25" and override:
            candidates = tuple(
                replace(c, diagnostics={**c.diagnostics, "p22_bm25_override": True}) for c in candidates
            )
        return candidates

    def _filter(
        self,
        candidates: tuple[Candidate, ...],
        allowed: frozenset[str] | None,
        forms: set[str] | tuple[str, ...],
    ) -> tuple[Candidate, ...]:
        if forms:
            candidates = tuple(c for c in candidates if c.entity_id in forms)
        if allowed is not None:
            candidates = tuple(c for c in candidates if c.entity_id in allowed)
        if bool(getattr(self.repository, "public_only", False)):
            candidates = tuple(p for c in candidates if (p := self._public_candidate(c)) is not None)
        return candidates

    def _add_acquisitions(
        self, request: SearchRequest, plan: QueryPlan, prepared: PreparedQuery,
        raw: dict[str, list[Candidate]], condition_only: bool,
    ) -> tuple[Candidate, ...]:
        matched = prepared.configurations
        branches = matched.query.branches if matched else ()
        form_boundary_ids = prepared.form_boundary_ids
        acquisition_matches = ()
        acquisition_reader = getattr(self.retrievers.get("structured"), "acquisition_keyword_matches", None)
        if (callable(acquisition_reader) and plan.intent.value == "multi_keyword" and not condition_only
                and not request.filters.values() and not branches
                and not plan.diagnostics.get("descriptive_context") and not form_boundary_ids):
            acquisition_matches = acquisition_reader(plan.request, plan.keywords)
            if acquisition_matches:
                if bool(getattr(self.repository, "public_only", False)):
                    acquisition_matches = tuple(
                        projected for candidate in acquisition_matches
                        if (projected := self._public_candidate(candidate)) is not None
                    )
                raw["structured"][0:0] = self.annotate(acquisition_matches, plan, channel="structured")
        return acquisition_matches

    def _add_quests(
        self, request: SearchRequest, plan: QueryPlan, raw: dict[str, list[Candidate]], timing: SearchTiming,
        form_ids: tuple[str, ...],
    ) -> int:
        started = timing.begin()
        quests = self._filter(self.quests(plan), request.allowed_entity_ids, form_ids)
        raw["structured"].extend(quests)
        timing.end_sub("p1_retrieval", "quest_projection", started)
        return len(quests)

    def _supplement_relations(
        self, plan: QueryPlan, raw: dict[str, list[Candidate]], timing: SearchTiming,
    ) -> None:
        endpoint_ids = tuple(
            dict.fromkeys(
                candidate.entity_id
                for channel in ("exact", "structured", "bm25")
                for candidate in raw[channel]
            )
        )
        endpoint_relation_candidates = self.relations(
            plan,
            timing=timing,
            endpoint_ids=endpoint_ids,
        )
        existing_relation_keys = {
            (candidate.entity_id, evidence_id)
            for candidate in raw["structured"]
            for evidence_id in candidate.diagnostics.get("relationship_ids", ())
        }
        supplemented: list[Candidate] = []
        for candidate in endpoint_relation_candidates:
            relation_ids = tuple(
                str(value)
                for value in candidate.diagnostics.get("relationship_ids", ())
                if str(value)
            )
            if any(
                (candidate.entity_id, relation_id) not in existing_relation_keys
                for relation_id in relation_ids
            ):
                supplemented.append(candidate)
                existing_relation_keys.update(
                    (candidate.entity_id, relation_id)
                    for relation_id in relation_ids
                )
        if supplemented:
            # The structured channel has a fixed fetch budget.  Relation
            # evidence is a protected supplement, so it must be visible
            # before ordinary lexical rows rather than appended after the
            # budget and discarded by RRF admission.
            raw["structured"][0:0] = supplemented

    def _public_candidate(self, candidate: Candidate) -> Candidate | None:
        if candidate.diagnostics.get("quest_projection"):
            # Quest projection rows are intentionally evidence-light: their
            # source labels are already path-free and their readable text is
            # release-filtered by the repository query.
            if candidate.diagnostics.get("quest_visibility") == "public_only":
                return candidate
            return None
        evidence_ids = tuple(
            evidence_id
            for evidence_id in candidate.evidence_ids
            if self.repository.get_evidence(evidence_id) is not None
        )
        if not evidence_ids:
            return None
        return Candidate(
            entity_id=candidate.entity_id,
            channel=candidate.channel,
            matched_fields=candidate.matched_fields,
            raw_score=candidate.raw_score,
            evidence_ids=evidence_ids,
            build_id=candidate.build_id,
            reasons=candidate.reasons,
            diagnostics=candidate.diagnostics,
        )

"""One read-only search service used by every P1 interface."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from copy import copy
from dataclasses import replace
from functools import cached_property, partial
from pathlib import Path
import json
import re
import unicodedata
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, ValidationError

from elden_rag import __version__
from elden_rag.application.acquisition_search import (
    DescriptionAcquisition, PairedRouteReader, RouteMatches, RouteQuery, attach_description_acquisition,
)
from elden_rag.application.catalog_conditions import scalar
from elden_rag.application.condition_candidates import verify_configuration_members
from elden_rag.application.configuration_evidence import attach_configuration_evidence, recheck_configuration_evidence
from elden_rag.application.configuration_search import display_configuration_rows
from elden_rag.application.intent_routing import configured_classifier
from elden_rag.application.search_channels import PrimaryChannels
from elden_rag.application.search_facets import equipment_projection, equipment_revision
from elden_rag.application.search_relationships import recheck_relationships
from elden_rag.application.guide_conditions import GuideNumericFilter, add_guide_value_notice, guide_search_request
from elden_rag.application.mod_fact_lookup import ModFactLookup
from elden_rag.application.legendary_lookup import LEGENDARY_ARMAMENT_RULE, legendary_target
from elden_rag.application.search_keyword_evidence import attach_keyword_evidence, title_description_matches
from elden_rag.application.search_public_stats import verified_configurations
from elden_rag.application.search_planning import PreparedQuery, add_notice, guide_zero_filter, prepare_query
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.application.related_candidates import formal_relation_candidates, quest_projection_candidates
from elden_rag.application.search_projection import (
    description_has_subject_support,
    description_coverage_scores,
    description_matches,
    description_relation_matches,
    description_purpose_adjustment,
    description_clause_hits,
    is_credible_name_correction,
    is_fuzzy_name_match,
    evidence_supports_entity as _evidence_supports_entity,
    live_member_evidence,
    local_place_sources,
    prepare_guide_query,
    projection_evidence_map,
    public_detail_row,
    public_relation,
    public_source_ref,
    quest_source_refs,
    structured_fact_for_evidence as _structured_fact_for_evidence,
)
from elden_rag.application.search_ranking import rank_candidates
from elden_rag.application.search_resources import open_search_resources
from elden_rag.application.search_timing import SearchTiming as _SearchTiming
from elden_rag.application.search_results import SearchResults, player_sort_key, annotate_same_names
from elden_rag.config import Profile
from elden_rag.domain.answer import Evidence
from elden_rag.domain.search import (
    API_SCHEMA_VERSION,
    EntityResponse,
    EvidenceView,
    ResultGroup,
    ResultPreview,
    ResultView,
    SearchResponse,
)
from elden_rag.retrieval import (
    BM25Retriever,
    ExactRetriever,
    QueryPlanner,
    MentionResolver,
    SearchRequest,
    StructuredRetriever,
    fold_candidates,
    paginate_groups,
)
from elden_rag.retrieval.admission import annotate_admission
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.base import (
    allowed_stat_contexts, content_scope_allows, current_reader, current_record, shared_game_search,
)
from elden_rag.retrieval.evidence_hydrator import EvidenceContract, EvidenceHydrator, HydrationResult
from elden_rag.retrieval.hybrid import HybridEngine
from elden_rag.retrieval.intent_classifier import IntentClassifier
from elden_rag.retrieval.name_terms import current_alias
from elden_rag.retrieval.trace import build_stage_trace
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.retrieval.pagination import CursorMismatch, filter_hash
from elden_rag.storage import ReadOnlyRepository


_QUEST_SEARCH_CANDIDATE_CAP = 200


class IndexNotReady(RuntimeError):
    """Raised when no validated immutable build can serve a request."""


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = API_SCHEMA_VERSION
    build_id: str | None
    status: Literal["ready", "not_ready"]
    profile: str | None = None
    detail: str | None = None
    retrieval_profile: str | None = None
    backend: str | None = None
    degraded_reason: str | None = None
    answering_status: Literal["ready", "disabled", "unavailable"] | None = None
    answering_provider: str | None = None


class VersionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = API_SCHEMA_VERSION
    build_id: str | None
    application_version: str = __version__
    answer_schema_version: int = 1
    answer_runtime_version: str = "p3-answer-runtime-v1"


class SearchService:
    """Coordinate planning, retrieval, fusion, folding and response projection."""

    def __init__(
        self,
        repository: ReadOnlyRepository,
        *,
        profile: Profile = Profile.LOCAL_FULL,
        owns_repository: bool = False,
        hybrid_engine: HybridEngine | None = None,
        vector_retriever: VectorRetriever | None = None,
        intent_classifier: IntentClassifier | None = None,
        evidence_hydrator: EvidenceHydrator | None = None,
        detailed_timing: bool | None = None,
        reuse_hydrated_evidence: bool = True,
        quest_enabled: bool = False,
        quest_search_enabled: bool | None = None,
        quest_projection_repository: ReadOnlyRepository | None = None,
        owns_quest_projection_repository: bool = False,
        player_results_enabled: bool = True,
        defer_retrieval: bool = False,
        mount_context: Any | None = None,
    ) -> None:
        if profile is not Profile.LOCAL_FULL:
            raise ValueError("only local-full is supported")
        self.repository = repository
        self.search_results = SearchResults()
        self.mod_fact_lookup: ModFactLookup | None = None
        self.guide_numeric_filter: GuideNumericFilter | None = None
        self.player_results_enabled = player_results_enabled
        self.quest_projection_repository = quest_projection_repository or repository
        self.profile = profile
        self._owns_repository = owns_repository
        self._owns_quest_projection_repository = owns_quest_projection_repository
        self.hybrid_engine = hybrid_engine
        self.vector_retriever = vector_retriever
        self.intent_classifier = intent_classifier
        self.detailed_timing = bool(
            getattr(getattr(hybrid_engine, "config", None), "stage_timing", False)
            if detailed_timing is None
            else detailed_timing
        )
        self.reuse_hydrated_evidence = bool(reuse_hydrated_evidence)
        repository_quest_search = getattr(
            self.quest_projection_repository, "quest_search_enabled", False
        )
        if callable(repository_quest_search):
            repository_quest_search = repository_quest_search()
        self.quest_enabled = bool(quest_enabled)
        self._quest_search_enabled = (
            bool(repository_quest_search)
            if quest_search_enabled is None
            else bool(quest_search_enabled)
        )
        self.quest_search_candidate_cap = _QUEST_SEARCH_CANDIDATE_CAP
        self.evidence_hydrator = evidence_hydrator or (
            EvidenceHydrator(repository) if hybrid_engine is not None else None
        )
        self._owns_vector_retriever = False
        self._owns_vector_adapter = False
        self._mount_context = mount_context
        # The resolver is built once from immutable repository metadata.  It
        # is intentionally absent from the public request schema and can be
        # removed to recover the historical P1 planner behavior.
        # Detail-only projections read rows directly; they never need a second
        # copy of the planner, aliases or structured search indexes.
        try:
            if not defer_retrieval:
                self.planner
                self.retrievers
        finally:
            self._mount_context = None

    @cached_property
    def planner(self) -> QueryPlanner:
        return QueryPlanner(
            mention_resolver=MentionResolver(self.repository),
            guide_text=getattr(self.repository, "is_mod_guide", False),
        )

    @cached_property
    def retrievers(self) -> dict[str, Any]:
        return {
            "exact": ExactRetriever(self.repository),
            "structured": StructuredRetriever(
                self.repository,
                mount_context=getattr(self, "_mount_context", None),
            ),
            "bm25": BM25Retriever(self.repository),
        }

    @classmethod
    def open(
        cls,
        *,
        output_root: Path | str = Path("artifacts/rag"),
        config_path: Path | str | None = None,
        project_root: Path | str = Path.cwd(),
        hybrid_config_path: Path | str | None = None,
        vector_manifest_path: Path | str | None = None,
        embedding_adapter: Any | None = None,
        model_cache_dir: Path | str | None = None,
        hybrid_enabled: bool | None = None,
        runtime_manifest_path: Path | str | None = None,
        detailed_timing: bool | None = None,
        reuse_hydrated_evidence: bool = True,
        quest_enabled: bool | None = None,
        quest_search_enabled: bool | None = None,
        player_results_enabled: bool | None = None,
        data_root: Path | str | None = None,
        detail_output_root: Path | str | None = None,
        mount_context: Any | None = None,
    ) -> "SearchService":
        with open_search_resources(
            output_root=output_root,
            config_path=config_path,
            project_root=project_root,
            hybrid_config_path=hybrid_config_path,
            vector_manifest_path=vector_manifest_path,
            embedding_adapter=embedding_adapter,
            model_cache_dir=model_cache_dir,
            hybrid_enabled=hybrid_enabled,
            runtime_manifest_path=runtime_manifest_path,
            quest_enabled=quest_enabled,
            quest_search_enabled=quest_search_enabled,
            player_results_enabled=player_results_enabled,
            data_root=data_root,
            detail_output_root=detail_output_root,
            mount_context=mount_context,
        ) as resources:
            active = cls(
                resources.repository,
                player_results_enabled=resources.player_results_enabled,
                profile=resources.profile,
                owns_repository=True,
                hybrid_engine=resources.hybrid_engine,
                vector_retriever=resources.vector_retriever,
                intent_classifier=configured_classifier(),
                detailed_timing=detailed_timing,
                reuse_hydrated_evidence=reuse_hydrated_evidence,
                quest_enabled=resources.quest_enabled,
                quest_search_enabled=resources.quest_search_enabled,
                quest_projection_repository=resources.quest_projection_repository,
                owns_quest_projection_repository=resources.quest_projection_repository is not None,
                mount_context=mount_context,
            )
            active._owns_vector_retriever = resources.vector_retriever is not None
            active._owns_vector_adapter = active._owns_vector_retriever and embedding_adapter is None
            return active

    @property
    def quest_search_enabled(self) -> bool:
        """The projection switch can never override the master feature gate."""
        return self.quest_enabled and self._quest_search_enabled

    @quest_search_enabled.setter
    def quest_search_enabled(self, enabled: bool) -> None:
        self._quest_search_enabled = bool(enabled)

    @property
    def build_id(self) -> str:
        return self.repository.build_id

    def close(self) -> None:
        # Detach all owned resources before invoking any fallible cleanup,
        # including cache clearing and lookup of optional vector components.
        actions: list[Callable[[], None]] = [lambda: self.search_results.clear()]
        if self._owns_vector_retriever:
            self._owns_vector_retriever = False
            retriever, self.vector_retriever = self.vector_retriever, None

            def close_part(name: str) -> None:
                close = getattr(getattr(retriever, name, None), "close", None)
                if callable(close):
                    close()

            actions.append(partial(close_part, "store"))
            if self._owns_vector_adapter:
                self._owns_vector_adapter = False
                actions.append(partial(close_part, "adapter"))
        repository, projection = self.repository, self.quest_projection_repository
        if self._owns_repository:
            self._owns_repository = False
            actions.append(lambda: repository.close())
        if self._owns_quest_projection_repository:
            self._owns_quest_projection_repository = False
            if projection is not repository:
                actions.append(lambda: projection.close())

        errors: list[BaseException] = []
        for action in actions:
            try:
                action()
            except BaseException as exc:
                errors.append(exc)
        if errors:
            first, *secondary = errors
            if secondary:
                if first.__cause__ is not None:
                    secondary.insert(0, first.__cause__)
                raise first from BaseExceptionGroup("Additional search cleanup failures", secondary)
            raise first

    @contextmanager
    def temporary_quest_projection(
        self,
        repository: ReadOnlyRepository | None,
        *,
        enabled: bool | None = None,
    ) -> Iterator[None]:
        """Borrow a projection for a mount that unwinds before either owner closes."""
        if repository is None and enabled is None:
            yield
            return
        original = self.quest_projection_repository
        owned = self._owns_quest_projection_repository
        search_enabled = self._quest_search_enabled
        try:
            if repository is not None:
                self.quest_projection_repository = repository
                self._owns_quest_projection_repository = False
            if enabled is not None:
                self.quest_search_enabled = enabled
            yield
        finally:
            self.quest_projection_repository = original
            self._owns_quest_projection_repository = owned
            self._quest_search_enabled = search_enabled

    def attach_quest_projection(
        self,
        repository: ReadOnlyRepository,
        *,
        enabled: bool | None = None,
    ) -> None:
        """Attach an additive projection without replacing the P1 search build."""

        if repository is None:
            raise TypeError("quest projection repository is required")
        if self.quest_projection_repository is repository:
            if enabled is not None:
                self.quest_search_enabled = bool(enabled)
            return
        if (
            self._owns_quest_projection_repository
            and self.quest_projection_repository is not self.repository
            and self.quest_projection_repository is not repository
        ):
            self.quest_projection_repository.close()
        self.quest_projection_repository = repository
        self._owns_quest_projection_repository = False
        if enabled is not None:
            self.quest_search_enabled = bool(enabled)

    def __enter__(self) -> "SearchService":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def _candidate_entities(
        self, ids: tuple[str, ...], hydration: HydrationResult | None,
    ) -> dict[str, Mapping[str, Any]]:
        """Reuse validated entity reads only inside this search and repository."""
        prefetched = {}
        hydrator = self.evidence_hydrator
        if isinstance(hydrator, EvidenceHydrator) and hydrator.repository is self.repository:
            prefetched = hydrator.entity_rows(hydration)
        missing = tuple(eid for eid in ids if eid not in prefetched)
        loaded = {}
        if missing:
            get_many = getattr(self.repository, "get_entities_many", None)
            if callable(get_many):
                loaded = get_many(missing)
            else:
                loaded = {eid: self.repository.get_entity(eid) for eid in missing}
        return {eid: prefetched[eid] if eid in prefetched else loaded[eid]
                for eid in ids if eid in prefetched or eid in loaded}

    def search(
        self,
        request: SearchRequest,
        *,
        evidence_contract: EvidenceContract | None = None,
        trace_sink: list[dict[str, Any]] | None = None,
    ) -> SearchResponse:
        guide = getattr(self.repository, "is_mod_guide", False)
        original_request = request
        if guide and not guide_zero_filter(request):
            request = guide_search_request(request, scope_table=self.planner.rules.table("content_scope"),
                                           has_numeric_facts=self.guide_numeric_filter is not None)
        retain = request.retain_results and self.player_results_enabled and evidence_contract is None
        resuming = retain and request.cursor is not None

        def read_scope() -> tuple[str, bool, tuple[Any, ...]]:
            reader = self.repository
            detail = self.quest_projection_repository
            binding = (
                id(reader), getattr(reader, "public_only", False), getattr(reader, "is_mod_guide", False),
                getattr(self, "serving_dataset_id", None), getattr(reader, "acquisition_revision", ""),
                id(detail), getattr(detail, "build_id", None), self.quest_enabled, self.quest_search_enabled,
                detail is reader or current_reader(detail),
            )
            return reader.build_id, not shared_game_search(request, reader), binding

        initial_scope = read_scope()
        initial_build, full_text, _ = initial_scope

        def withdrawn_page() -> SearchResponse:
            if request.cursor is not None:
                raise CursorMismatch("资料或查询范围已变化，请重新搜索。")
            return SearchResponse(
                build_id=initial_build, status="no_results", request=self._request_dict(request),
                query_plan={}, total=0, group_totals={}, groups=[], weak_total=0, weak_results=[],
                ordered_result_ids=[], degraded_reason="search_source_changed",
            )

        if not current_reader(self.repository):
            return withdrawn_page()
        fingerprint = filter_hash(request)
        if not retain:
            fingerprint = filter_hash({
                "request": fingerprint,
                "dataset": getattr(self, "serving_dataset_id", None),
                "detail": getattr(self.quest_projection_repository, "build_id", None),
                "quests": (self.quest_enabled, self.quest_search_enabled),
                "acquisition": getattr(self.repository, "acquisition_revision", ""),
            })
        if not full_text:
            # A retained page skips planning. Bind both cursor paths to the public projection.
            fingerprint = filter_hash({"request": fingerprint, "shared_game_themes": 1})
        if resuming and not legendary_target(request):
            return self._resume_search(request, fingerprint)
        reviewed = self.mod_fact_lookup.resolve(original_request) if guide and self.mod_fact_lookup else None
        timing = _SearchTiming(self.detailed_timing)
        # A public request can share a local game reader. Its full-text and vector
        # indexes contain local passages even when previews are hidden.
        engine = self.hybrid_engine if full_text else None
        vector = self.vector_retriever if full_text else None
        prepared = prepare_query(
            request, planner=self.planner, detail=self.quest_projection_repository,
            retrievers=self.retrievers, player_results_enabled=self.player_results_enabled, timing=timing,
            classifier=self.intent_classifier, vector=vector, allow_full_text=full_text,
            reviewed=reviewed, guide_numeric_filter=self.guide_numeric_filter if guide else None,
        )
        if prepared.stopped:
            if request.cursor is not None:
                raise CursorMismatch("专题依据已变化，请重新搜索。")
            if not current_reader(self.repository) or read_scope() != initial_scope:
                return withdrawn_page()
            return self._empty_search(request, prepared, timing, engine)
        plan = prepared.plan
        assert plan.request is not None
        if LEGENDARY_ARMAMENT_RULE in plan.matched_rules:
            # The editorial list or its citations can be withdrawn within the same build.
            fingerprint = filter_hash({"request": fingerprint, LEGENDARY_ARMAMENT_RULE: sorted(plan.request.allowed_entity_ids)})
        if resuming:
            return self._resume_search(request, fingerprint)
        conditions, routes = prepared.conditions, prepared.routes
        matched = prepared.configurations
        equipment_search = bool(
            matched or prepared.skills is not None or conditions.get("preferences")
            or request.manual_weapon_types or request.manual_armor_slots
            or conditions.get("weapon_types") or conditions.get("armor_slots")
        )
        if not retain and not guide and equipment_search:
            binding = equipment_revision(self.repository, self.quest_projection_repository)
            if binding:
                fingerprint = filter_hash({"request": fingerprint, "equipment": binding})
        configuration_query = matched.query if matched else None
        matching_configurations = matched.rows if matched else {}
        retained_limit = prepared.retained_limit
        form_boundary_ids = prepared.form_boundary_ids
        # Enlarge only the preverified identity list. Ranking keeps the original channel budgets.
        channel_query = prepared
        if retain:
            channel_query = prepared.for_configuration_pages(self.search_results.max_bytes)
        primary = PrimaryChannels(
            self.repository, self.retrievers, engine, allow_full_text=full_text,
            quests=self._quest_projection_candidates, relations=self._timed_formal_relation_candidates,
            annotate=self._annotate_admission if full_text else partial(annotate_admission, config=None),
        ).collect(request, channel_query, timing)
        plan = primary.plan
        hydrator = self.evidence_hydrator
        paired = None
        if (engine is not None and evidence_contract is None and type(hydrator) is EvidenceHydrator
                and hydrator.repository is self.repository and plan.intent.value == "acquisition"
                and not plan.is_ambiguous and conditions.get("description")):
            paired = self._paired_route_reader(request, plan.as_dict(), conditions)
            if paired is not None:
                # Preserve the hydrator's locked ID cache and ownership token.
                # Never replace a reader on the shared service.
                hydrator = copy(hydrator)
                hydrator.repository = paired
        ranked = rank_candidates(
            primary, prepared, repository=self.repository, engine=engine,
            vector_retriever=vector, evidence_hydrator=hydrator,
            player_results_enabled=self.player_results_enabled, evidence_contract=evidence_contract, timing=timing,
        )
        condition_only, literal_location_lookup = primary.condition_only, primary.literal_location
        acquisition_match_ids = {item.entity_id for item in primary.acquisition_matches}
        main_candidates, weak_candidates = ranked.candidates, ranked.weak_candidates
        hydration = ranked.hydration
        clauses = conditions.get("clauses") or ()
        semantic_conditions = any(atom["kind"] == "effect" for clause in clauses for atom in clause)
        folding_started = timing.begin()
        if matched is not None:
            owners = {c.entity_id for c in (*main_candidates, *weak_candidates)}
            matched.load(owners)
            members = {member for eid in owners for member in matched.siblings.get(eid, ())}
            verify_configuration_members(matched, owners | members)
            # Deferred eligibility alone is not row evidence, even for facets.
            main_candidates = tuple(c for c in main_candidates if matching_configurations.get(c.entity_id))
            weak_candidates = tuple(c for c in weak_candidates if matching_configurations.get(c.entity_id))
        effect_entities = {}
        if semantic_conditions and hydration is not None:
            effect_entities = self._candidate_entities(
                tuple(dict.fromkeys(c.entity_id for c in (*main_candidates, *weak_candidates))), hydration,
            )
        if clauses and hydration is not None:
            def matching_clauses(candidate):
                hits = description_clause_hits(clauses, candidate, hydration.evidence_rows_by_id,
                    entity=effect_entities.get(candidate.entity_id)
                    or self.retrievers['structured'].entity_metadata(candidate.entity_id))
                if configuration_query and configuration_query.automatic:
                    rows = matching_configurations.get(candidate.entity_id, ())
                    rows = tuple({**row, 'branches': sorted(set(row['branches']) & hits)} for row in rows
                                 if set(row['branches']) & hits)
                    matching_configurations[candidate.entity_id] = rows
                    return bool(rows)
                return bool(hits)
            main_candidates = tuple(c for c in main_candidates if matching_clauses(c))
            weak_candidates = tuple(c for c in weak_candidates if matching_clauses(c))
        unsupported_descriptions = ()
        if hydration is not None and plan.diagnostics.get('descriptive_context'):
            guide_query = (
                prepare_guide_query(replace(plan, original_query=plan.request.query) if prepared.guide_numeric else plan)
                if plan.diagnostics.get('guide_description') and not semantic_conditions else None
            )

            def supported(candidate):
                return description_has_subject_support(
                    plan, candidate, hydration.evidence_rows_by_id, guide_query=guide_query,
                    entity=self.retrievers['structured'].entity_metadata(candidate.entity_id),
                )

            unsupported_descriptions = tuple(
                c for c in main_candidates if not condition_only and not semantic_conditions and not supported(c)
            )
            unsupported_ids = {candidate.entity_id for candidate in unsupported_descriptions}
            main_candidates = tuple(candidate for candidate in main_candidates if candidate.entity_id not in unsupported_ids)
            if not semantic_conditions:
                weak_candidates = tuple(c for c in weak_candidates if supported(c))
        if plan.request.allowed_entity_ids is not None:
            main_candidates = tuple(c for c in main_candidates if c.entity_id in plan.request.allowed_entity_ids)
            weak_candidates = tuple(c for c in weak_candidates if c.entity_id in plan.request.allowed_entity_ids)
        if hydration is not None and plan.diagnostics.get('descriptive_context'):
            instructions = tuple(c for c in main_candidates if description_purpose_adjustment(
                plan, c, hydration.evidence_rows_by_id,
                entity=self.retrievers['structured'].entity_metadata(c.entity_id)) < 0)
            if instructions:
                instruction_ids = {c.entity_id for c in instructions}
                main_candidates = tuple(c for c in main_candidates if c.entity_id not in instruction_ids)
                weak_candidates = tuple({c.entity_id: c for c in (*weak_candidates, *instructions)}.values())
                add_notice(conditions, "相关使用说明列在较弱相关结果中，不作为具备该用途的道具。",
                           "Related instructions appear under weaker matches. They do not confirm that an item has this use.")
        name_suggestions_only = (
            plan.intent.value in {"exact_entity", "ambiguous", "entity_detail"}
            or literal_location_lookup
        ) and not plan.diagnostics.get('descriptive_context')
        suppressed_weak_count = 0
        if name_suggestions_only:
            corrections = tuple(candidate for candidate in main_candidates if is_fuzzy_name_match(candidate))
            main_candidates = tuple(candidate for candidate in main_candidates if not is_fuzzy_name_match(candidate))
            proposed = (*weak_candidates, *corrections)
            fuzzy_config = getattr(self.retrievers.get("exact"), "fuzzy_config", None)
            weak_candidates = tuple(
                replace(candidate, reasons=(*candidate.reasons, "名称可能输入有误，请确认是否为该词条"))
                for candidate in proposed if is_credible_name_correction(candidate, fuzzy_config)
            )
            suppressed_weak_count = len(proposed) - len(weak_candidates)
        if request.verified_place and not request.verified_place.role:
            weak_candidates = tuple(c for c in main_candidates if "exact" in c.channels)
            main_candidates = ()
            if weak_candidates:
                add_notice(conditions, "未能核实所选地点类型。下方仅列出同名地点。",
                           "The requested place type could not be verified. Only same-name places are listed below.")
        all_candidates = tuple((*main_candidates, *weak_candidates))
        entity_ids = tuple(dict.fromkeys(candidate.entity_id for candidate in all_candidates))
        families = matched if matched and matched.siblings and not form_boundary_ids else None
        if families:
            entity_ids = tuple(dict.fromkeys(
                eid for key in entity_ids for eid in (key, *families.siblings.get(key, ()))
            ))
        if effect_entities:
            entities = {eid: effect_entities.get(eid) for eid in entity_ids}
        else:
            entities = self._candidate_entities(entity_ids, hydration)
        if not current_reader(self.repository):
            entities = {}
        else:
            entities = {eid: entity for eid, entity in entities.items()
                        if current_record(self.repository, entity, eid)}
        main_candidates = tuple(item for item in main_candidates if item.entity_id in entities)
        weak_candidates = tuple(item for item in weak_candidates if item.entity_id in entities)
        display_repository = self.quest_projection_repository
        if not guide and (equipment_search or not request.allow_local_descriptions
                          or getattr(self.repository, "public_only", False) is True):
            display_repository = equipment_projection(request, self.repository, display_repository) or self.repository
        display_entities = None
        if entity_ids and self.player_results_enabled and display_repository is not self.repository:
            display_entities = display_repository.get_entities_many(entity_ids)
            for entity_id, display in display_entities.items():
                if entity_id in entities and current_record(display_repository, display, entity_id):
                    entities[entity_id] = {**entities[entity_id], **{key: display[key] for key in
                        ('entity_type', 'subcategory', 'identity_id', 'identity_primary', 'form_id') if key in display}}
        if self.player_results_enabled:
            # Reuse verified equality aliases and entity names, never body text.
            exact_ids = {
                str(row["entity_id"])
                for row in self.repository.find_alias_matches(request.normalized_query, limit=10000)
                if row["entity_id"] in entities and current_alias(
                    self.repository, row if "entity" in row else {**row, "entity": entities[row["entity_id"]]},
                )
            } if main_candidates else set()
            query_key = unicodedata.normalize("NFKC", request.normalized_query).casefold()
            mixed_clues = set()
            if (full_text and not guide and main_candidates and " " in query_key
                    and getattr(self.repository, "public_only", None) is False
                    and not condition_only and not plan.relationship_enabled and not plan.is_ambiguous
                    and not conditions.get("issues") and not conditions.get("preferences")):
                mixed_clues = title_description_matches(
                    request, entities, build=self.build_id, type_terms=self.planner.rules.table("entity_types"),
                )
            numeric_terms = tuple(dict.fromkeys(re.findall(r"\d+(?:\.\d+)?(?:%|秒|点)",
                str(plan.diagnostics.get("description_rewrites") or plan.normalized_query)))) if plan.diagnostics.get("descriptive_context") else ()
            description_counts = {candidate.entity_id: description_matches(plan, candidate, hydration.evidence_rows_by_id,
                entity=entities.get(candidate.entity_id)) for candidate in main_candidates} if hydration is not None else {}
            description_coverage = description_coverage_scores(
                plan, main_candidates, hydration.evidence_rows_by_id, entities=entities,
            ) if hydration is not None and plan.diagnostics.get('descriptive_context') else {}
            weights = {}
            if 'weight_asc' in conditions.get('preferences', ()):
                if matched is not None:
                    for eid in entity_ids:
                        values = (scalar(row.get("values") or {}, "weight") for row in matching_configurations.get(eid, ()))
                        weight = min((value for value in values if value is not None), default=None)
                        if weight is not None:
                            weights[eid] = weight
                else:
                    contexts = allowed_stat_contexts(plan.stat_context)
                    # On a detail-only mount entity_weights reads detail_records,
                    # while a search mount supplies independent structured stats.
                    if full_text or not callable(getattr(self.repository, "matching_equipment_configurations", None)):
                        weights = self.repository.entity_weights(frozenset(entity_ids), contexts)
                    if display_repository is not self.repository:
                        weights.update(display_repository.entity_weights(frozenset(entity_ids), contexts))
                add_notice(conditions, "仅将本次相关候选按已知重量优先排列；没有设定重量上限，未知重量靠后。",
                           "Matches are sorted by weight, with unknown weights last. No maximum weight was set.")

            def player_rank(candidate: Any) -> Any:
                entity = entities.get(candidate.entity_id) or {}
                names = [
                    unicodedata.normalize("NFKC", str(entity.get(key) or "")).casefold()
                    for key in ("name_zh", "name_en")
                ]
                if candidate.entity_id in acquisition_match_ids:
                    tier = 5
                elif query_key and query_key in names:
                    tier = 4
                elif candidate.entity_id in exact_ids:
                    tier = 3
                elif candidate.entity_id in mixed_clues or query_key and any(query_key in name for name in names):
                    tier = 2
                else:
                    tier = 1
                # Keep the established order within each player-facing tier.
                matches = description_counts.get(candidate.entity_id, 0)
                coverage = description_coverage.get(candidate.entity_id, 0.0)
                ranks = candidate.diagnostics.get('channel_ranks', {})
                description_score = (0.5 / (5 + ranks.get('vector', 10000))
                    + 0.3 / (5 + ranks.get('bm25', 10000)) + 0.2 * coverage
                ) if plan.diagnostics.get('descriptive_context') else 0
                if hydration is not None and plan.diagnostics.get('descriptive_context'):
                    description_score += 0.15 * description_relation_matches(plan, candidate, hydration.evidence_rows_by_id, entity=entity)
                    description_score += description_purpose_adjustment(plan, candidate, hydration.evidence_rows_by_id, entity=entity)
                    preferred = plan.diagnostics.get("guide_preferred_kind")
                    if preferred and entity.get("entity_type") == preferred:
                        description_score += 0.10
                return replace(candidate, diagnostics={
                    **candidate.diagnostics, "player_name_tier": tier,
                    "player_description_matches": matches,
                    "player_description_score": description_score,
                    "player_weight_missing": bool('weight_asc' in conditions.get('preferences', ()) and candidate.entity_id not in weights),
                    "player_weight": weights.get(candidate.entity_id, 0.0),
                    "player_description_numeric_matches": sum(
                        any(re.search(r"(?<![\d.])" + re.escape(term), str((hydration.evidence_rows_by_id.get(eid) or {}).get("text") or ""))
                            for eid in candidate.evidence_ids) for term in numeric_terms
                    ) if hydration is not None else 0,
                })

            main_candidates = tuple(player_rank(item) for item in main_candidates)
        if families:
            main_candidates = families.display_members(main_candidates, entities)
            main_candidates = tuple(item for item in main_candidates if item.entity_id in entities)
        folded = fold_candidates(
            main_candidates,
            entities,
            form_anchor_ids=form_boundary_ids,
            cross_type_identities=self.player_results_enabled,
            prefer_primary_affinities=bool(self.player_results_enabled and plan.diagnostics.get("descriptive_context")),
        )
        weak_folded = fold_candidates(
            weak_candidates,
            entities,
            form_anchor_ids=form_boundary_ids,
            cross_type_identities=self.player_results_enabled,
        )
        folded = replace(folded, groups=annotate_same_names(folded.groups, entities))
        main_group_ids = {group.group_id for group in folded.groups}
        weak_folded = replace(weak_folded, groups=tuple(
            group for group in weak_folded.groups if group.group_id not in main_group_ids
        ))
        if self.player_results_enabled and plan.diagnostics.get('descriptive_context') and not condition_only:
            folded = replace(folded, groups=tuple(sorted(folded.groups, key=player_sort_key)[:retained_limit]))
            weak_folded = replace(weak_folded, groups=tuple(sorted(weak_folded.groups, key=player_sort_key)[:retained_limit]))
        grouped: dict[str, tuple[Any, ...]] = folded.by_type()
        group_totals = {kind: len(items) for kind, items in grouped.items()}
        if self.player_results_enabled:
            grouped = {"__main__": folded.groups}
        if weak_folded.groups:
            grouped["__weak__"] = weak_folded.groups
        page = paginate_groups(
            grouped,
            limit_per_group=request.limit_per_group,
            cursor=request.cursor,
            build_id=self.build_id,
            filter_hash_value=(
                filter_hash({"request": fingerprint, "ranking": "p10-natural-conditions-v7"})
                if self.player_results_enabled else fingerprint
            ),
            key=player_sort_key if self.player_results_enabled else None,
        )
        timing.end("folding_and_pagination", folding_started)
        result_groups: list[ResultGroup] = []
        weak_results: list[ResultView] = []
        projection_started = timing.begin()
        evidence_ids = tuple(
            dict.fromkeys(
                evidence_id
                for group_page in page.groups.values()
                for group in group_page.items
                for evidence_id in group.evidence_ids
            )
        )
        projection_read_started = timing.begin()
        evidence_map, projection_diagnostics = self._projection_evidence_map(
            evidence_ids,
            hydration=hydration if hydration is not None else routes,
        )
        if paired is not None and hydration is not None and not self.reuse_hydrated_evidence:
            evidence_map.update(paired.refresh(evidence_ids, evidence_map))
        timing.end_sub(
            "response_projection",
            "evidence_repository_read",
            projection_read_started,
        )
        for name, group_page in page.groups.items():
            projected = [
                self._project_result(item, evidence_map=evidence_map, entity=entities.get(item.entity_id),
                                     allow_local_descriptions=request.allow_local_descriptions and full_text)
                for item in group_page.items
            ]
            if name == "__weak__":
                weak_results = projected
            elif name == "__main__":
                page_by_type = defaultdict(list)
                for item in projected:
                    page_by_type[item.entity_type].append(item)
                for entity_type, results in page_by_type.items():
                    result_groups.append(ResultGroup(
                        name=entity_type, total=group_totals[entity_type], results=results,
                    ))
            else:
                result_groups.append(
                    ResultGroup(name=name, total=group_page.total, results=projected)
                )
        total = folded.total
        status: Literal["ok", "no_results", "ambiguous"]
        if plan.is_ambiguous:
            status = "ambiguous"
        elif total == 0:
            status = "no_results"
            if not full_text and plan.diagnostics.get("descriptive_context") and not conditions.get("notices"):
                add_notice(conditions, "公开目录不支持按正文描述查找。可改用词条名称或分类筛选。",
                           "The public catalogue cannot search entry descriptions. Try a name or category filter.")
        else:
            status = "ok"
        plan_payload = self._plan_dict(plan.as_dict())
        plan_diagnostics = dict(plan_payload.get("diagnostics", {}))
        active_hybrid = ranked.hybrid
        plan_diagnostics.update(
            {
                "retrieval_profile": "hybrid" if active_hybrid else "p1",
                "backend": ranked.backend,
                "vector_allowed": ranked.vector_allowed,
                "vector_admitted": bool(ranked.raw.get("vector")),
                "vector_entity_type_filter": "post_filter" if ranked.location_post_filter else "pre_filter",
                "evidence_hydration": hydration.as_dict() if hydration is not None else None,
                "unavailable_evidence": ranked.unavailable_evidence,
                "unsupported_description_ids": [candidate.entity_id for candidate in unsupported_descriptions],
                "name_suggestions_only": name_suggestions_only,
                "suppressed_weak_count": suppressed_weak_count,
                "admission_mode": engine.config.admission_mode if engine is not None else "p1",
                "quest_search": {
                    "enabled": self.quest_search_enabled,
                    "candidate_cap": self.quest_search_candidate_cap,
                    "candidate_count": primary.quest_count,
                },
            }
        )
        if paired is not None and paired.route_only and hydration is not None:
            # The retained template keeps only the keys. Later reads may not
            # upgrade these independently recovered routes to descriptive hits.
            plan_diagnostics["evidence_hydration"]["route_only_ids"] = sorted(paired.route_only)
        if timing.enabled:
            plan_diagnostics["evidence_projection"] = projection_diagnostics
        plan_payload["diagnostics"] = plan_diagnostics
        response = SearchResponse(
            build_id=self.build_id,
            status=status,
            request=self._request_dict(request),
            query_plan=plan_payload,
            total=total,
            group_totals=group_totals,
            groups=result_groups,
            weak_total=weak_folded.total,
            weak_results=weak_results,
            next_cursor=page.next_cursor,
            query_conditions=conditions,
            ordered_result_ids=(
                [item.entity_id for item in page.groups["__main__"].items]
                if self.player_results_enabled else None
            ),
            retrieval_profile="hybrid" if active_hybrid else "p1",
            backend=ranked.backend,
            channel_latency_ms=ranked.latency_ms,
            degraded_reason=ranked.degraded_reason,
        )
        response._strong_entity_ids = frozenset(
            eid
            for item in folded.groups
            for eid in (item.entity_id, *item.variant_entity_ids)
        )
        if reviewed and reviewed.entity_id in response._strong_entity_ids:
            response._reviewed_fact = (reviewed.entity_id, reviewed.fact)
        elif guide and status == "ok":
            add_guide_value_notice(plan, response.query_conditions, response._strong_entity_ids)
        if matching_configurations:
            for group in response.groups:
                for result in group.results:
                    result.matching_configurations = display_configuration_rows(
                        (v["entity_id"] for v in result.variants), matching_configurations,
                    )
            if request.include_configuration_sources and request.allow_local_descriptions:
                attach_configuration_evidence(response, self.repository, display_repository)
        if evidence_contract is None:
            attach_description_acquisition(
                response, request, self.repository, display_repository, entities, evidence_map,
                dataset=getattr(self, "serving_dataset_id", None), display_entities=display_entities,
                project_description=self._project_description,
                hydrated_rows=(
                    hydration.evidence_rows_by_id if hydration is not None and self.reuse_hydrated_evidence else None
                ),
            )
            attach_keyword_evidence(
                response, request, self.repository, display_repository, entities, display_entities=display_entities,
                structured=self.retrievers.get("structured"), dataset=getattr(self, "serving_dataset_id", None),
            )
        # A source can disappear during projection. Do not retain its IDs or emit a stage trace.
        if not current_reader(self.repository) or read_scope() != initial_scope:
            return withdrawn_page()
        if retain and response.next_cursor:
            response.next_cursor = self.search_results.retain(
                main=sorted(folded.groups, key=player_sort_key), weak=sorted(weak_folded.groups, key=player_sort_key),
                configurations=matching_configurations, template=response, version=self._results_version(),
                fingerprint=fingerprint, limit=request.limit_per_group,
            )
            if response.next_cursor is None:
                response.query_conditions = {**response.query_conditions, 'retention_unavailable': True}
                add_notice(response.query_conditions, "本次排序结果超过临时保留容量，后续批次未保留；请缩小范围重新搜索。",
                           "These results exceed the temporary storage limit. Narrow your search to see more matches.")
                response.query_plan["diagnostics"]["query_conditions"] = response.query_conditions
        # Delay timing finalization until the response object exists so the
        # measured projection stage includes model validation/construction.
        timing.end("response_projection", projection_started)
        self._attach_timing(response.query_plan, timing)
        if trace_sink is not None:
            trace_sink.append(
                build_stage_trace(
                    plan=plan,
                    raw_by_channel=ranked.raw,
                    name_suggestions_only=name_suggestions_only,
                    excluded_reasons={
                        "unsupported_description": len(unsupported_descriptions),
                        "suppressed_weak_name": suppressed_weak_count,
                        "hydration_rejected": len(hydration.rejected) if hydration is not None else 0,
                    },
                    main_candidates=main_candidates,
                    weak_candidates=weak_candidates,
                    stage_timings_ms=response.query_plan.get("diagnostics", {}).get("stage_timings_ms"),
                    has_numeric_conditions=configuration_query is not None or prepared.guide_numeric,
                )
            )
        return response

    def _empty_search(
        self, request: SearchRequest, prepared: PreparedQuery, timing: _SearchTiming, engine: HybridEngine | None,
    ) -> SearchResponse:
        conditions = prepared.conditions
        projection_started = timing.begin()
        active = engine if engine is not None and engine.enabled else None
        report_backend = prepared.stopped == "conditions"
        response = SearchResponse(
            build_id=self.build_id,
            status="ambiguous" if conditions.get("issues") else "no_results",
            query_conditions=conditions,
            request=self._request_dict(request),
            query_plan=self._plan_dict(prepared.plan.as_dict()),
            total=0, group_totals={}, groups=[], weak_total=0, weak_results=[],
            retrieval_profile=("hybrid" if active else "p1") if report_backend else None,
            backend=(active.config.backend if active else "p1") if report_backend else None,
        )
        if report_backend:
            timing.end("response_projection", projection_started)
        self._attach_timing(response.query_plan, timing)
        return response

    def _results_version(self) -> str:
        parts = [self.build_id, self.quest_projection_repository.build_id,
                 str(getattr(self, 'serving_dataset_id', ''))]
        # Revision-only readers have no cursor store. Every retained page
        # additionally belongs to the live readers and effective search mode.
        cache = getattr(self, "search_results", None)
        if cache is not None:
            parts.extend((cache.reader_version(self.repository), cache.reader_version(self.quest_projection_repository),
                          str(self.quest_enabled), str(self.quest_search_enabled)))
        version = "|".join(parts)
        if binding := equipment_revision(self.repository, self.quest_projection_repository):
            version += "|" + binding
        revision = getattr(self.repository, "acquisition_revision", "")
        return f"{version}|{revision}" if revision else version

    def _paired_route_reader(
        self, request: SearchRequest, plan: Mapping[str, Any], conditions: Mapping[str, Any],
    ) -> PairedRouteReader | None:
        if (not request.allow_local_descriptions or getattr(self, "serving_dataset_id", None) not in (None, "eldenring")
                or request.entity_types and "talisman" not in request.entity_types
                or self.repository is self.quest_projection_repository
                or not callable(getattr(self.repository, "get_evidence_many", None))):
            return None
        description = DescriptionAcquisition.from_plan(request, plan, conditions)
        if description is None:
            return None
        return PairedRouteReader(self.repository, self.quest_projection_repository, request, plan, description)

    def _resume_search(self, request: SearchRequest, fingerprint: str) -> SearchResponse:
        version = self._results_version()
        entry, main, weak, cursor = self.search_results.page(request.cursor, version=version,
            fingerprint=fingerprint, limit=request.limit_per_group)
        groups = (*main, *weak)
        ids = tuple(dict.fromkeys(eid for group in groups for eid in group.variant_entity_ids))
        entities = self.repository.get_entities_many(ids)
        if not current_reader(self.repository) or not current_reader(self.quest_projection_repository):
            raise CursorMismatch("资料已撤回，请重新搜索。")
        for group in groups:
            for member in group.variants:
                record = entities.get(member.entity_id)
                if (not current_record(self.repository, record, member.entity_id)
                        or not content_scope_allows(record.get("is_dlc"), request.content_scope)
                        or request.allowed_entity_ids is not None and member.entity_id not in request.allowed_entity_ids):
                    raise CursorMismatch("当前页的词条或范围已变化，请重新搜索。")
        evidence_ids = tuple(dict.fromkeys(eid for group in groups for eid in group.evidence_ids))
        # Retained pages contain IDs, never route payloads. Recheck the visible
        # owners against this build before reusing any acquisition evidence.
        route = RouteQuery.from_request(request, entry.template.query_conditions.get("route") or {})
        routes = None
        if route is not None and self.reuse_hydrated_evidence:
            routes = RouteMatches.find(route, replace(request, allowed_entity_ids=frozenset(ids)),
                                       self.retrievers["structured"])
        evidence_map, _ = self._projection_evidence_map(evidence_ids, hydration=routes)
        template = entry.template
        if template.query_plan.get("intent") == "acquisition" and template.query_conditions.get("description"):
            paired = self._paired_route_reader(request, template.query_plan, template.query_conditions)
            if paired is not None:
                evidence_map.update(paired.refresh(evidence_ids, evidence_map, retained=template))
        for group in groups:
            for key in group.evidence_ids:
                row = evidence_map.get(key)
                if row is not None and not any(
                    key in member.candidate.evidence_ids and live_member_evidence(self.repository, row, key, member.entity_id)
                    for member in group.variants
                ):
                    raise CursorMismatch("当前页的证据已变化，请重新搜索。")

        local_descriptions = request.allow_local_descriptions and not shared_game_search(request, self.repository)

        def project(group):
            result = self._project_result(group, evidence_map=evidence_map, entity=entities.get(group.entity_id),
                                          allow_local_descriptions=local_descriptions)
            for variant in result.variants:
                current = entities[variant["entity_id"]]
                if "is_dlc" in current:
                    variant["is_dlc"] = None if current["is_dlc"] is None else bool(current["is_dlc"])
            result.matching_configurations = display_configuration_rows(group.variant_entity_ids, entry.configurations)
            return result

        by_type = defaultdict(list)
        for group in main:
            by_type[group.entity_type].append(project(group))
        response = entry.template.model_copy(update={
            'request': self._request_dict(request),
            'groups': [ResultGroup(name=kind, total=entry.template.group_totals.get(kind, len(rows)), results=rows)
                       for kind, rows in by_type.items()],
            'weak_results': [project(group) for group in weak],
            'ordered_result_ids': [group.entity_id for group in main], 'next_cursor': cursor,
            'channel_latency_ms': {},
        }, deep=True)
        attach_description_acquisition(
            response, request, self.repository, self.quest_projection_repository, entities, evidence_map,
            dataset=getattr(self, "serving_dataset_id", None), project_description=self._project_description,
        )
        attach_keyword_evidence(
            response, request, self.repository, self.quest_projection_repository, entities,
            structured=vars(self).get("retrievers", {}).get("structured"), dataset=getattr(self, "serving_dataset_id", None),
        )
        if request.include_configuration_sources and request.allow_local_descriptions and entry.configurations:
            reader = equipment_projection(request, self.repository, self.quest_projection_repository)
            if reader is not None:
                attach_configuration_evidence(response, self.repository, reader)
        if (entry.configurations and getattr(self.repository, "public_only", False) is True
                and not getattr(self.repository, "is_mod_guide", False)):
            visible = {eid: entry.configurations[eid] for eid in ids if entry.configurations.get(eid)}
            if visible and visible != verified_configurations(self.repository, visible):
                raise CursorMismatch("当前页的公开数值来源已变化，请重新搜索。")
        if (self._results_version() != version or not current_reader(self.repository)
                or not current_reader(self.quest_projection_repository)):
            raise CursorMismatch("资料或查询范围已变化，请重新搜索。")
        return response

    def _quest_projection_candidates(self, plan: Any) -> tuple[Candidate, ...]:
        if not self.quest_search_enabled:
            return ()
        if "quest_step_order" in plan.diagnostics:
            detail = self.quest_projection_repository
            baseline = getattr(detail, "manifest", {}).get("rag_baseline") or {}
            if (getattr(self.repository, "public_only", None) is not False
                    or baseline.get("build_id") != self.build_id or not baseline.get("database_sha256")
                    or baseline["database_sha256"] != self.repository.manifest.get("database_sha256")):
                return ()
        return quest_projection_candidates(
            plan, repository=self.quest_projection_repository, build_id=self.build_id,
            limit=self.quest_search_candidate_cap, public_only=self.repository.public_only,
        )

    def _timed_formal_relation_candidates(
        self,
        plan: Any,
        *,
        timing: _SearchTiming,
        anchor_ids: tuple[str, ...] = (),
        endpoint_ids: tuple[str, ...] = (),
    ) -> list[Candidate]:
        started = timing.begin()
        values = self._formal_relation_candidates(
            plan.keywords,
            query=plan.normalized_query,
            entity_types=plan.entity_types,
            anchor_ids=anchor_ids,
            endpoint_ids=endpoint_ids,
        )
        timing.end_sub(
            "p1_retrieval",
            "structured",
            started,
            accumulate=True,
        )
        allowed = getattr(plan.request, "allowed_entity_ids", None)
        return [c for c in values if allowed is None or c.entity_id in allowed]

    def _formal_relation_candidates(
        self,
        keywords: tuple[str, ...],
        *,
        query: str | None = None,
        entity_types: tuple[str, ...] = (),
        anchor_ids: tuple[str, ...] = (),
        endpoint_ids: tuple[str, ...] = (),
    ) -> list[Candidate]:
        return formal_relation_candidates(
            self.repository, self.build_id, keywords, query=query, entity_types=entity_types,
            anchor_ids=anchor_ids, endpoint_ids=endpoint_ids,
        )

    def get_entity(self, entity_id: str) -> EntityResponse:
        return self.get_entity_projection(entity_id)

    def get_entity_projection(
        self,
        entity_id: str,
        *,
        include_facts: bool = True,
        include_stats: bool = True,
        include_evidence: bool = True,
        include_relations: bool = True,
        acquisition_types: frozenset[str] | None = None,
    ) -> EntityResponse:
        """Load requested detail inputs through the same visibility checks as get_entity."""
        entity = self.repository.get_entity(entity_id)
        if entity is None:
            return EntityResponse(
                build_id=self.build_id,
                status="unknown_entity",
                entity=None,
            )
        public = bool(getattr(self.repository, "public_only", False))
        # Structured rows have no per-row public bit. Both the release and
        # the active SQLite file need to be bound, including on partial reads.
        structured = not public or getattr(self.repository, "verified_public_release", False) is True
        aliases = list(self.repository.aliases_for_entity(entity_id))
        facts = list(self.repository.facts_for_entities((entity_id,)).get(entity_id, ())) if structured and include_facts else []
        stats = list(self.repository.stats_for_entities((entity_id,)).get(entity_id, ())) if structured and include_stats else []
        acquisitions = []
        if structured and (acquisition_types is None or entity.get("entity_type") in acquisition_types):
            member_reader = getattr(self.repository, 'article_member_ids', None)
            members = member_reader(entity_id) if callable(member_reader) else (entity_id,)
            acquisition_rows = self.repository.acquisitions_for_entities(members)
            acquisitions = [row for member in members for row in acquisition_rows.get(member, ())]
        chunks = self.repository.chunks_for_entity(entity_id, limit=100) if include_evidence else ()
        evidence = [
            self._project_evidence(
                str(chunk["evidence_id"]), entity_id=entity_id,
                row={"evidence_type": "chunk", **chunk},
            )
            for chunk in chunks
            if chunk.get("evidence_id")
        ]
        relations = list(self.repository.relations_for_entity(entity_id)) if include_relations else []
        if public:
            aliases = [self._public_detail_row(value) for value in aliases]
            if structured and getattr(self.repository, "verified_public_release", False) is True:
                facts = [self._public_detail_row(value) for value in facts]
                stats = [self._public_detail_row(value) for value in stats]
                acquisitions = [
                    self._public_detail_row(
                        value,
                        drop=("local_param_row_id", "source_flag_id", "source_record_id"),
                    )
                    for value in acquisitions
                ]
            else:
                facts = []
                stats = []
                acquisitions = []
            relations = [self._public_relation(relation) for relation in relations]
        endpoint_ids = {
            str(value)
            for relation in relations
            for value in (
                relation.get("source_entity_id"),
                relation.get("target_entity_id"),
            )
            if value and str(value) != entity_id
        }
        related_entities = list(
            self.repository.get_entities_many(sorted(endpoint_ids)).values()
        ) if endpoint_ids else []
        return EntityResponse(
            build_id=self.build_id,
            status="found",
            entity=entity,
            aliases=aliases,
            facts=facts,
            stats=stats,
            acquisitions=acquisitions,
            evidence=[item for item in evidence if item is not None],
            relations=relations,
            related_entities=related_entities,
        )

    def health(self) -> HealthResponse:
        hybrid_enabled = self.hybrid_engine is not None and self.hybrid_engine.enabled
        return HealthResponse(
            build_id=self.build_id,
            status="ready",
            profile=self.profile.value,
            retrieval_profile="hybrid" if hybrid_enabled else "p1",
            backend=(self.hybrid_engine.config.backend if hybrid_enabled and self.hybrid_engine is not None else "p1"),
            degraded_reason=(
                "vector backend is not attached"
                if hybrid_enabled and self.vector_retriever is None
                else None
            ),
        )

    def version(self) -> VersionResponse:
        return VersionResponse(build_id=self.build_id)

    def _project_result(
        self,
        group: Any,
        *,
        evidence_map: Mapping[str, Mapping[str, Any]] | None = None,
        entity: Mapping[str, Any] | None = None,
        allow_local_descriptions: bool = False,
    ) -> ResultView:
        candidate = group.representative
        id_parts = str((entity or {}).get("identity_id") or "").split(":")
        npc_display = (
            len(id_parts) >= 6
            and id_parts[:3] == ["er", "identity", "entry"]
            and id_parts[3] != "eldenring"
            and id_parts[4] == "npc"
        )
        if evidence_map is None:
            evidence_map, _ = self._projection_evidence_map(group.evidence_ids, hydration=None)
        # A missing batch entry is authoritative. Do not fetch it again from
        # a possibly different revision or let a sibling supply its preview.
        projected_evidence: list[EvidenceView] = []
        variants = []
        projected_keys: set[str] = set()
        live = current_reader(self.repository)
        for member in group.variants:
            visible_ids = []
            for key in member.candidate.evidence_ids:
                row = evidence_map.get(key)
                if not live or not row or not live_member_evidence(self.repository, row, key, member.entity_id):
                    continue
                visible_ids.append(key)
                if key in projected_keys or not (npc_display or member.entity_id == candidate.entity_id):
                    continue
                item = self._project_evidence(key, entity_id=member.entity_id, row=row)
                if item is not None:
                    projected_evidence.append(item)
                    projected_keys.add(key)
            variants.append({**member.as_dict(), "evidence_ids": visible_ids})
        hit_channels: list[str] = []
        channel_diagnostics = candidate.diagnostics.get("channel_diagnostics", {})
        for channel in candidate.channels:
            diagnostics = channel_diagnostics.get(channel, {}) if isinstance(channel_diagnostics, Mapping) else {}
            values = diagnostics if isinstance(diagnostics, list) else [diagnostics]
            reported = tuple(
                str(value.get("hit_channel"))
                for value in values
                if isinstance(value, Mapping) and value.get("hit_channel")
            )
            for value in reported or (channel,):
                if value not in hit_channels:
                    hit_channels.append(value)
        source_refs: list[dict[str, Any]] = []
        seen_source_refs: set[str] = set()
        for item in projected_evidence:
            for source_ref in item.source_refs:
                key = json.dumps(source_ref, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                if key not in seen_source_refs:
                    seen_source_refs.add(key)
                    source_refs.append(source_ref)
        for source_ref in self._quest_source_refs(candidate):
            key = json.dumps(source_ref, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            if key not in seen_source_refs:
                seen_source_refs.add(key)
                source_refs.append(source_ref)
        if not source_refs and allow_local_descriptions:
            source_refs = local_place_sources(self.repository, group, entity)
        preview = self._result_preview(entity, projected_evidence, evidence_map or {})
        same_name_hint = (preview.text.split('\n')[0][:120] if preview is not None and group.diagnostics.get('same_name_difference') else None)
        return ResultView(
            group_id=group.group_id,
            entity_id=group.entity_id,
            entity_type=group.entity_type,
            display_name=group.display_name,
            score=group.score,
            channels=list(candidate.channels),
            matched_fields=list(candidate.matched_fields),
            reasons=list(candidate.reasons),
            variants=variants,
            evidence=projected_evidence,
            canonical_key=group.group_id,
            hit_channels=hit_channels,
            source_refs=source_refs,
            preview=preview,
            same_name_hint=same_name_hint,
        )

    def _project_description(
        self, row: ResultView, entity: Mapping[str, Any], chunk: Mapping[str, Any],
    ) -> ResultView | None:
        """Stage the original text without changing the result until its route is verified."""
        key = chunk["evidence_id"]
        if (not current_reader(self.repository) or not current_record(self.repository, entity, row.entity_id)
                or not live_member_evidence(self.repository, chunk, key, row.entity_id)):
            return None
        try:
            hit = self._project_evidence(key, entity_id=row.entity_id, row=chunk)
        except ValidationError:
            return None
        if hit is None or hit.structured_fact is not None:
            return None
        preview = self._result_preview(entity, [hit], {key: chunk})
        if preview is None:
            return None
        return row.model_copy(update={"evidence": [hit], "source_refs": hit.source_refs, "preview": preview})

    @staticmethod
    def _result_preview(
        entity: Mapping[str, Any] | None,
        evidence: list[EvidenceView],
        rows: Mapping[str, Mapping[str, Any]],
    ) -> ResultPreview | None:
        """Only an entity's own description, supported by accessible text.

        A linked chunk can mention several entities; that association alone
        cannot turn another item's skill or dialogue into this one's summary.
        """
        if not entity:
            return None
        description = str(entity.get("description") or "").strip()
        if not description:
            return None
        entity_id = str(entity.get("entity_id") or "")
        for item in evidence:
            row = rows.get(item.evidence_id, {})
            if (
                _evidence_supports_entity(row, entity_id)
                and item.text and description in item.text
            ):
                if entity.get("entity_type") == "mechanic":
                    description = player_mechanic_text(description)
                    if not description:
                        return None
                summary = " ".join(description.split("\n\n", 1)[0].split())
                return ResultPreview(
                    text=summary[:257] + "…" if len(summary) > 260 else summary,
                    evidence_ids=[item.evidence_id], kind="description",
                )
        return None

    def _projection_evidence_map(
        self,
        evidence_ids: tuple[str, ...],
        *,
        hydration: Any | None,
    ) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any]]:
        return projection_evidence_map(
            self.repository, evidence_ids, hydration=hydration,
            reuse_hydrated_evidence=self.reuse_hydrated_evidence,
        )

    @staticmethod
    def _attach_timing_payload(
        plan_diagnostics: dict[str, Any],
        timing: _SearchTiming,
    ) -> None:
        if not timing.enabled:
            return
        plan_diagnostics.update(timing.diagnostics())

    @classmethod
    def _attach_timing(
        cls,
        plan_payload: dict[str, Any],
        timing: _SearchTiming,
    ) -> None:
        if not timing.enabled:
            return
        diagnostics = dict(plan_payload.get("diagnostics", {}))
        cls._attach_timing_payload(diagnostics, timing)
        plan_payload["diagnostics"] = diagnostics

    def _annotate_admission(
        self,
        candidates: tuple[Candidate, ...],
        plan: Any,
        *,
        channel: str,
    ) -> tuple[Candidate, ...]:
        config = self.hybrid_engine.config if self.hybrid_engine is not None else None
        return annotate_admission(candidates, plan, channel=channel, config=config)

    _quest_source_refs = staticmethod(quest_source_refs)

    def _project_evidence(
        self,
        evidence_id: str,
        *,
        entity_id: str | None = None,
        row: Mapping[str, Any] | None = None,
    ) -> EvidenceView | None:
        row = row if row is not None else self.repository.get_evidence(evidence_id)
        if row is None:
            return None
        if entity_id is not None and not _evidence_supports_entity(row, entity_id):
            return None
        if (
            bool(getattr(self.repository, "public_only", False))
            and row.get("publicly_releasable") is not None
            and not bool(row.get("publicly_releasable"))
        ):
            return None
        source_refs = row.get("source_refs") or row.get("sources") or []
        if not isinstance(source_refs, list):
            source_refs = list(source_refs) if isinstance(source_refs, tuple) else []
        source_refs = [
            {**source, 'kind': 'opinion'}
            if isinstance(source, Mapping) and source.get('dataset') in {
                'project_reviewed_biography', 'project_reviewed_dialogue_choices',
            } else source
            for source in source_refs
        ]
        if bool(getattr(self.repository, "public_only", False)):
            source_refs = [self._public_source_ref(value) for value in source_refs]
        resolved_id = str(
            row.get("evidence_id")
            or row.get("fact_id")
            or row.get("stat_id")
            or row.get("acquisition_id")
            or row.get("relationship_id")
            or evidence_id
        )
        return EvidenceView(
            evidence_id=resolved_id,
            chunk_id=row.get("chunk_id"),
            entity_id=entity_id or row.get("entity_id"),
            evidence_type=str(row.get("evidence_type", "unknown")),
            evidence_kind=row.get("evidence_kind"),
            text=row.get("text"),
            structured_fact=_structured_fact_for_evidence(row),
            source_refs=source_refs,
            game_version=row.get("game_version"),
            strength=row.get("evidence_strength"),
            publicly_releasable=(
                bool(row["publicly_releasable"])
                if row.get("publicly_releasable") is not None
                else True
                if bool(getattr(self.repository, "public_only", False))
                else None
            ),
        )

    _public_source_ref = staticmethod(public_source_ref)

    @classmethod
    def _public_relation(cls, relation: Mapping[str, Any]) -> dict[str, Any]:
        return public_relation(relation, source_ref_projector=cls._public_source_ref)

    @classmethod
    def _public_detail_row(
        cls, row: Mapping[str, Any], *, drop: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        return public_detail_row(row, drop=drop, source_ref_projector=cls._public_source_ref)

    def verified_relationship_page(self, response: SearchResponse) -> SearchResponse | None:
        """Recheck the formal records on a detached local page before using them in an answer."""
        return recheck_relationships(response, self.repository, self.planner, self.retrievers.get("structured"))

    def verified_configuration_evidence(self, response: SearchResponse, selected: tuple[Evidence, ...]) -> bool:
        repository, detail = self.repository, self.quest_projection_repository
        return (recheck_configuration_evidence(response, selected, repository, detail)
                and self.repository is repository and self.quest_projection_repository is detail)

    def _request_dict(self, request: SearchRequest) -> dict[str, Any]:
        # A frozen response may outlive the mount that produced it.
        dataset = getattr(self, "serving_dataset_id", None)
        return {
            **({"dataset_id": dataset} if dataset else {}),
            "query": request.query,
            "entity_types": list(request.entity_types),
            "content_scope": request.content_scope,
            "stat_context": request.stat_context,
            "limit": request.limit,
            "limit_per_group": request.limit_per_group,
            "require_all_terms": request.require_all_terms,
            "filters": dict(request.filters.values()),
            **({"numeric_conditions": [item.as_dict() for item in request.numeric_conditions]}
               if request.numeric_conditions else {}),
            **({"condition_branches": [[item.as_dict() for item in branch] for branch in request.condition_branches]}
               if request.condition_branches else {}),
            **({"catalog_regions": list(request.catalog_regions)} if request.catalog_regions else {}),
            **({"catalog_acquisition_types": list(request.catalog_acquisition_types)}
               if request.catalog_acquisition_types else {}),
            **({"allow_local_descriptions": False} if not request.allow_local_descriptions else {}),
            "cursor": request.cursor,
            "automatic_conditions": request.automatic_conditions,
            "ignored_conditions": list(request.ignored_conditions),
            "retain_results": request.retain_results,
        }

    @staticmethod
    def _plan_dict(value: dict[str, Any]) -> dict[str, Any]:
        diagnostics = dict(value.get("diagnostics", {}))
        if "config_path" in diagnostics:
            diagnostics["config_path"] = "config/rag/query-rules.toml"
        return {**value, "diagnostics": diagnostics}


__all__ = [
    "API_SCHEMA_VERSION",
    "EntityResponse",
    "EvidenceView",
    "HealthResponse",
    "IndexNotReady",
    "ResultGroup",
    "ResultView",
    "SearchResponse",
    "SearchService",
    "VersionResponse",
]

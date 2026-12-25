"""One read-only search service used by every P1 interface."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from functools import cached_property
import inspect
from pathlib import Path
import json
import os
import logging
import re
import time
import unicodedata
from typing import Any, Literal, Mapping

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from elden_rag import __version__
from elden_rag.application.acquisition_search import RouteMatches, RouteQuery
from elden_rag.application.condition_candidates import condition_candidates
from elden_rag.application.configuration_search import ConfigurationMatches, ConfigurationQuery
from elden_rag.application.mechanic_presentation import player_mechanic_text
from elden_rag.application.search_projection import (
    description_has_subject_support,
    description_coverage_scores,
    description_matches,
    description_relation_matches,
    description_purpose_adjustment,
    description_clause_hits,
    directional_place_lookup,
    hydration_failures,
    is_credible_name_correction,
    is_fuzzy_name_match,
    evidence_supports_entity as _evidence_supports_entity,
    projection_evidence_map,
    public_detail_row,
    public_relation,
    public_source_ref,
    quest_source_refs,
    structured_fact_for_evidence as _structured_fact_for_evidence,
)
from elden_rag.application.search_timing import SearchTiming as _SearchTiming
from elden_rag.application.search_results import SearchResults, player_sort_key, annotate_same_names
from elden_rag.config import Profile, load_config, resolve_data_access
from elden_rag.domain.entry_images import EntryImage
from elden_rag.retrieval import (
    BM25Retriever,
    ExactRetriever,
    QueryPlanner,
    MentionResolver,
    SearchRequest,
    StructuredRetriever,
    fold_candidates,
    fuse_candidates,
    paginate_groups,
)
from elden_rag.retrieval.base import Candidate
from elden_rag.retrieval.base import allowed_stat_contexts
from elden_rag.retrieval.conditions import only_condition_target
from elden_rag.retrieval.evidence_hydrator import EvidenceContract, EvidenceHydrator, evidence_contract_for_plan
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine, vector_route_allowed
from elden_rag.retrieval.trace import build_stage_trace
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.retrieval.embedding import (
    EmbeddingCandidate,
    EmbeddingError,
    EmbeddingProtocol,
    SentenceTransformerEmbeddingAdapter,
    OnnxEmbeddingAdapter,
)
from elden_rag.retrieval.pagination import filter_hash
from elden_rag.retrieval.query import normalize_user_query
from elden_rag.storage import (
    DetailReadOnlyRepository,
    NumpyVectorStore,
    ReadOnlyRepository,
    RepositoryVersionError,
)
from elden_rag.storage.vector_store import OverlayNumpyVectorStore, open_vector_store


API_SCHEMA_VERSION = "p1-search-v1"


_QUEST_SEARCH_CANDIDATE_CAP = 200
_QUEST_EVIDENCE_LABELS = {
    "guide": "攻略提示",
    "game_script": "游戏脚本已验证",
    "reviewed_derivation": "人工审核推导",
    "unknown": "尚未验证",
}


def _accepts_keyword(callable_obj: Any, name: str) -> bool:
    try:
        parameters = inspect.signature(callable_obj).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD or parameter.name == name
        for parameter in parameters
    )


class IndexNotReady(RuntimeError):
    """Raised when no validated immutable build can serve a request."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceView(_Model):
    evidence_id: str
    chunk_id: str | None = None
    entity_id: str | None = None
    evidence_type: str
    evidence_kind: str | None = None
    text: str | None = None
    structured_fact: dict[str, Any] | None = None
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    game_version: str | None = None
    strength: str | None = None
    publicly_releasable: bool | None = None


class ResultPreview(_Model):
    text: str
    evidence_ids: list[str]
    kind: Literal["description", "effect", "context"]


class ResultView(_Model):
    group_id: str
    entity_id: str
    entity_type: str
    display_name: str
    name_en: str | None = None
    score: float
    channels: list[str]
    matched_fields: list[str]
    reasons: list[str]
    variants: list[dict[str, Any]]
    evidence: list[EvidenceView]
    canonical_key: str | None = None
    hit_channels: list[str] = Field(default_factory=list)
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    preview: ResultPreview | None = None
    image: EntryImage | None = None
    equipment_hint: dict[str, int | float | dict[str, float] | None] | None = None
    article_entity_id: str | None = None
    article_name: str | None = None
    matching_configurations: list[dict[str, Any]] = Field(default_factory=list)
    same_name_hint: str | None = None
    disambiguation_hint: str | None = None
    disambiguation_hint_en: str | None = None
    mod_diff: str | None = None


class ResultGroup(_Model):
    name: str
    total: int
    results: list[ResultView]


class SearchResponse(_Model):
    schema_version: str = API_SCHEMA_VERSION
    build_id: str
    status: Literal["ok", "no_results", "ambiguous"]
    request: dict[str, Any]
    query_plan: dict[str, Any]
    total: int
    group_totals: dict[str, int]
    groups: list[ResultGroup]
    weak_total: int
    weak_results: list[ResultView]
    next_cursor: str | None = None
    retrieval_profile: str | None = None
    backend: str | None = None
    channel_latency_ms: dict[str, float] = Field(default_factory=dict)
    degraded_reason: str | None = None
    ordered_result_ids: list[str] | None = None
    query_conditions: dict[str, Any] = Field(default_factory=dict)
    result_scope: str = "搜索结果"
    facets: dict[str, list[dict[str, Any]]] | None = None
    facet_scope: Literal["strong_matches", "unavailable"] | None = None
    requested_scope: Literal["all", "base", "dlc"] | None = None
    effective_scope: Literal["all", "base", "dlc"] | None = None
    scope_adjusted: bool = False
    scope_adjusted_reason: str | None = None
    scope_capability: dict[str, Any] | None = None
    _strong_entity_ids: frozenset[str] = PrivateAttr(default_factory=frozenset)


class EntityResponse(_Model):
    schema_version: str = API_SCHEMA_VERSION
    build_id: str
    status: Literal["found", "unknown_entity"]
    entity: dict[str, Any] | None
    aliases: list[dict[str, Any]] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)
    stats: list[dict[str, Any]] = Field(default_factory=list)
    acquisitions: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[EvidenceView] = Field(default_factory=list)
    relations: list[dict[str, Any]] = Field(default_factory=list)
    related_entities: list[dict[str, Any]] = Field(default_factory=list)


class HealthResponse(_Model):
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


class VersionResponse(_Model):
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
        self.player_results_enabled = player_results_enabled
        self.quest_projection_repository = quest_projection_repository or repository
        self.profile = profile
        self._owns_repository = owns_repository
        self._owns_quest_projection_repository = owns_quest_projection_repository
        self.hybrid_engine = hybrid_engine
        self.vector_retriever = vector_retriever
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
        return QueryPlanner(mention_resolver=MentionResolver(self.repository))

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
        quest_projection_repository: ReadOnlyRepository | None = None
        owns_quest_projection_repository = False
        if config_path is None:
            profile = Profile.LOCAL_FULL
        else:
            config = load_config(config_path)
            if player_results_enabled is None:
                player_results_enabled = config.search.player_results_enabled
            profile = config.profile
            if quest_enabled is None:
                quest_enabled = config.search.quest_enabled
            if quest_search_enabled is None:
                quest_search_enabled = config.search.quest_search_enabled
        # The data environment remains mandatory for the local-full
        # profile, while the derived SQLite root stays an explicit CLI/API
        # option.  No public manifest is considered as a fallback.
        if config_path is not None:
            resolve_data_access(config, project_root=project_root,
                environ={**os.environ, config.root_env: str(Path(data_root).resolve())} if data_root is not None else None)

        detail_root: Path | None = None
        if config_path is not None and config.detail.enabled:
            detail_root = (
                Path(detail_output_root).resolve()
                if detail_output_root is not None
                else (Path(project_root) / config.detail.output_root).resolve()
            )

        auto_hybrid = (
            config_path is not None
            and profile is Profile.LOCAL_FULL
            and config.search.hybrid_enabled
            and hybrid_config_path is None
            and hybrid_enabled is not False
        )
        if auto_hybrid:
            hybrid_config_path = Path(project_root) / "config/rag/hybrid-serving.toml"
            vector_manifest_path = vector_manifest_path or os.environ.get("ELDEN_RAG_VECTOR_MANIFEST")
            runtime_manifest_path = runtime_manifest_path or os.environ.get("ELDEN_RAG_ONNX_MANIFEST")
            if vector_manifest_path is None:
                # Peek current-manifest.json so vector store / ONNX loading can
                # overlap with SQLite SHA-256 verification.
                try:
                    root_resolved = Path(output_root).resolve()
                    current_manifest = json.loads((root_resolved / "current-manifest.json").read_text(encoding="utf-8"))
                    db_rel = current_manifest.get("database_path")
                    if isinstance(db_rel, str) and db_rel:
                        db_resolved = (root_resolved / db_rel).resolve()
                        if db_resolved.is_relative_to(root_resolved):
                            vector_manifest_path = db_resolved.parent / "hybrid/vector-manifest.json"
                except (OSError, UnicodeError, ValueError, TypeError):
                    pass

        hybrid_engine: HybridEngine | None = None
        vector_retriever: VectorRetriever | None = None
        if hybrid_config_path is not None:
            hybrid_config = HybridConfig.from_toml(hybrid_config_path)
            hybrid_engine = HybridEngine(hybrid_config, enabled=hybrid_enabled)

        preparse_error: Exception | None = None
        manifest_path: Path | None = None
        manifest: dict[str, Any] | None = None
        candidate: EmbeddingCandidate | None = None
        protocol: EmbeddingProtocol | None = None
        effective_runtime_manifest = runtime_manifest_path
        want_vector = (
            hybrid_engine is not None
            and hybrid_engine.enabled
            and vector_manifest_path is not None
        )
        if want_vector:
            try:
                manifest_path = Path(vector_manifest_path).resolve()
                parsed_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if not isinstance(parsed_manifest, dict) or not isinstance(parsed_manifest.get("selection", {}), dict):
                    raise ValueError("invalid vector manifest metadata")
                manifest = parsed_manifest
                if embedding_adapter is None:
                    effective_runtime_manifest = (
                        effective_runtime_manifest
                        or manifest.get("selection", {}).get("runtime_manifest_path")
                    )
                    candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
                    protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
            except (EmbeddingError, ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
                preparse_error = exc

        def _build_adapter() -> Any:
            assert candidate is not None and protocol is not None
            if effective_runtime_manifest is not None:
                return OnnxEmbeddingAdapter(
                    candidate,
                    protocol,
                    runtime_manifest_path=effective_runtime_manifest,
                )
            return SentenceTransformerEmbeddingAdapter(
                candidate,
                protocol,
                model_cache_dir=model_cache_dir,
            )

        need_adapter_task = (
            want_vector and preparse_error is None and embedding_adapter is None and manifest is not None
        )
        vector_backend = str(manifest.get("backend") or "") if manifest is not None else ""
        need_numpy_store_task = (
            want_vector
            and preparse_error is None
            and manifest is not None
            and manifest_path is not None
            and vector_backend in {"numpy_mmap_sidecar", "numpy_overlay_mmap_sidecar"}
        )

        # Overlap independent GIL-releasing I/O and SHA-256 verification across
        # RAG SQLite, detail SQLite, ONNX runtime, and NumPy/Overlay vector sidecar.
        task_count = 1 + int(detail_root is not None) + int(need_adapter_task) + int(need_numpy_store_task)
        detail_future: Future[DetailReadOnlyRepository] | None = None
        adapter_future: Future[Any] | None = None
        store_future: Future[Any] | None = None
        if task_count > 1:
            with ThreadPoolExecutor(max_workers=task_count) as pool:
                repo_future = pool.submit(
                    ReadOnlyRepository.open_current,
                    output_root,
                    mount_context=mount_context,
                )
                if detail_root is not None:
                    detail_future = pool.submit(
                        DetailReadOnlyRepository.open_current,
                        detail_root,
                        mount_context=mount_context,
                    )
                if need_adapter_task:
                    adapter_future = pool.submit(_build_adapter)
                if need_numpy_store_task:
                    assert manifest_path is not None
                    if vector_backend == "numpy_overlay_mmap_sidecar":
                        store_future = pool.submit(
                            OverlayNumpyVectorStore.open,
                            manifest_path,
                            mount_context=mount_context,
                        )
                    else:
                        store_future = pool.submit(NumpyVectorStore.open, manifest_path)
                try:
                    repository = repo_future.result()
                except Exception:
                    for pending in (detail_future, store_future):
                        if pending is not None:
                            try:
                                opened = pending.result()
                                opened.close()
                            except Exception:
                                pass
                    if adapter_future is not None:
                        try:
                            adapter_future.result()
                        except Exception:
                            pass
                    raise
                if detail_future is not None:
                    try:
                        quest_projection_repository = detail_future.result()
                        owns_quest_projection_repository = True
                    except (RepositoryVersionError, FileNotFoundError, OSError, ValueError):
                        quest_projection_repository = None
                        owns_quest_projection_repository = False
                if want_vector:
                    preopened_store: Any | None = None
                    try:
                        if preparse_error is not None:
                            raise preparse_error
                        adapter = adapter_future.result() if adapter_future is not None else embedding_adapter
                        if store_future is not None:
                            preopened_store = store_future.result()
                            selected_mode = str(preopened_store.manifest.get("query_instruction_mode") or "plain")
                            vector_retriever = VectorRetriever(
                                repository,
                                store=preopened_store,
                                adapter=adapter,
                                enabled=True,
                                instruction_mode=selected_mode,
                            )
                            preopened_store = None
                        else:
                            vector_retriever = VectorRetriever.open(
                                repository,
                                store_opener=open_vector_store,
                                manifest_path=str(vector_manifest_path),
                                adapter=adapter,
                                mount_context=mount_context,
                            )
                    except (EmbeddingError, ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
                        if preopened_store is not None:
                            preopened_store.close()
                        elif store_future is not None:
                            try:
                                store_future.result().close()
                            except Exception:
                                pass
                        vector_retriever = None
                        logging.getLogger(__name__).warning("Hybrid unavailable; using lexical/structured retrieval: %s", exc)
        else:
            repository = ReadOnlyRepository.open_current(output_root, mount_context=mount_context)
            if detail_root is not None:
                try:
                    quest_projection_repository = DetailReadOnlyRepository.open_current(
                        detail_root,
                        mount_context=mount_context,
                    )
                    owns_quest_projection_repository = True
                except (RepositoryVersionError, FileNotFoundError, OSError, ValueError):
                    quest_projection_repository = None
                    owns_quest_projection_repository = False
            if auto_hybrid and vector_manifest_path is None:
                vector_manifest_path = repository.database_path.parent / "hybrid/vector-manifest.json"
            if hybrid_engine is not None and hybrid_engine.enabled and vector_manifest_path is not None:
                adapter = embedding_adapter
                try:
                    if preparse_error is not None:
                        raise preparse_error
                    if adapter is None:
                        if candidate is None or protocol is None:
                            fallback_path = Path(vector_manifest_path).resolve()
                            fallback_manifest = json.loads(fallback_path.read_text(encoding="utf-8"))
                            if not isinstance(fallback_manifest, dict) or not isinstance(fallback_manifest.get("selection", {}), dict):
                                raise ValueError("invalid vector manifest metadata")
                            effective_runtime_manifest = (
                                effective_runtime_manifest
                                or fallback_manifest.get("selection", {}).get("runtime_manifest_path")
                            )
                            candidate = EmbeddingCandidate.from_mapping(fallback_manifest["candidate"])
                            protocol = EmbeddingProtocol.from_mapping(fallback_manifest["protocol"])
                        adapter = _build_adapter()
                    vector_retriever = VectorRetriever.open(
                        repository,
                        store_opener=open_vector_store,
                        manifest_path=str(vector_manifest_path),
                        adapter=adapter,
                        mount_context=mount_context,
                    )
                except (EmbeddingError, ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
                    vector_retriever = None
                    logging.getLogger(__name__).warning("Hybrid unavailable; using lexical/structured retrieval: %s", exc)

        if hybrid_config_path is not None:
            active = cls(
                repository,
                player_results_enabled=player_results_enabled is not False,
                profile=profile,
                owns_repository=True,
                hybrid_engine=hybrid_engine,
                vector_retriever=vector_retriever,
                detailed_timing=detailed_timing,
                reuse_hydrated_evidence=reuse_hydrated_evidence,
                quest_enabled=bool(quest_enabled),
                quest_search_enabled=quest_search_enabled,
                quest_projection_repository=quest_projection_repository,
                owns_quest_projection_repository=owns_quest_projection_repository,
                mount_context=mount_context,
            )
            active._owns_vector_retriever = vector_retriever is not None
            return active
        return cls(
            repository,
            player_results_enabled=player_results_enabled is not False,
            profile=profile,
            owns_repository=True,
            detailed_timing=detailed_timing,
            reuse_hydrated_evidence=reuse_hydrated_evidence,
            quest_enabled=bool(quest_enabled),
            quest_search_enabled=quest_search_enabled,
            quest_projection_repository=quest_projection_repository,
            owns_quest_projection_repository=owns_quest_projection_repository,
            mount_context=mount_context,
        )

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
        self.search_results.clear()
        if self._owns_vector_retriever and self.vector_retriever is not None:
            store = getattr(self.vector_retriever, "store", None)
            if store is not None and hasattr(store, "close"):
                store.close()
        if self._owns_repository:
            self.repository.close()
        if (
            self._owns_quest_projection_repository
            and self.quest_projection_repository is not self.repository
        ):
            self.quest_projection_repository.close()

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

    def search(
        self,
        request: SearchRequest,
        *,
        evidence_contract: EvidenceContract | None = None,
        trace_sink: list[dict[str, Any]] | None = None,
    ) -> SearchResponse:
        if request.cursor and request.retain_results and self.player_results_enabled and evidence_contract is None:
            return self._resume_search(request)
        timing = _SearchTiming(self.detailed_timing)
        planning_started = timing.begin()
        plan = self.planner.plan(request)
        if (plan.request is not None and not plan.diagnostics.get("query_conditions", {}).get("issues")
                and not plan.diagnostics.get("query_conditions", {}).get("route")
                and not request.filters.values() and not request.numeric_conditions and not request.condition_branches
                and (not request.entity_types or "location" in request.entity_types)):
            place = directional_place_lookup(plan, self.quest_projection_repository)
            if place is not None:
                entity_id, name = place
                lookup = self.planner.plan(replace(request, query=name, content_scope=plan.content_scope,
                                                   allowed_entity_ids=frozenset((entity_id,))))
                plan = replace(lookup, original_query=plan.original_query, diagnostics={
                    **lookup.diagnostics, "query_conditions": plan.diagnostics["query_conditions"],
                    "directional_place_match": entity_id,
                })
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
        branches = configuration_query.branches if configuration_query else ()
        if conditions.get('weapon_types'):
            weapon_types = conditions['weapon_types']
            matcher = getattr(self.quest_projection_repository, 'eligible_weapon_types', None)
            if request.manual_weapon_types and not set(request.manual_weapon_types).intersection(weapon_types):
                conditions['issues'] = [*conditions.get('issues', []), '输入中的武器类型与手动选择冲突，请调整其中一项。']
            elif not callable(matcher):
                conditions['issues'] = [*conditions.get('issues', []), '当前资料无法可靠核对该武器类型，请撤销自动条件或改写类别。']
            elif plan.request is not None:
                eligible = matcher(weapon_types)
                if plan.request.allowed_entity_ids is not None:
                    eligible &= plan.request.allowed_entity_ids
                plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible))
        routes = None
        if plan.request is not None and not conditions.get("issues"):
            route_started = timing.begin()
            try:
                route_query = RouteQuery.from_request(request, conditions.get("route") or {})
            except ValueError as exc:
                conditions["issues"] = [*conditions.get("issues", ()), str(exc)]
            else:
                if route_query is not None:
                    routes = RouteMatches.find(route_query, plan.request, self.retrievers["structured"])
                    plan = replace(plan, request=replace(plan.request, allowed_entity_ids=frozenset(routes.by_owner)))
                    if not routes.by_owner:
                        conditions["notices"] = [*conditions.get("notices", ()), "没有一条有来源的获取记录同时满足全部路线条件。"]
            timing.end_sub("configuration_filtering", "acquisition", route_started)
        if conditions.get('issues') or routes is not None:
            plan = replace(plan, diagnostics={**plan.diagnostics, 'query_conditions': conditions})
        if plan.is_empty or (plan.request is not None and plan.request.allowed_entity_ids == frozenset()) or conditions.get('issues'):
            timing.end("configuration_filtering", configurations_started)
            projection_started = timing.begin()
            query_plan = self._plan_dict(plan.as_dict())
            response = SearchResponse(
                build_id=self.build_id,
                status="ambiguous" if conditions.get('issues') else "no_results",
                query_conditions=conditions,
                request=self._request_dict(request),
                query_plan=query_plan,
                total=0,
                group_totals={},
                groups=[],
                weak_total=0,
                weak_results=[],
                retrieval_profile=(
                    "hybrid"
                    if self.hybrid_engine is not None and self.hybrid_engine.enabled
                    else "p1"
                ),
                backend=(
                    self.hybrid_engine.config.backend
                    if self.hybrid_engine is not None and self.hybrid_engine.enabled
                    else "p1"
                ),
            )
            # Include response-model construction in the final top-level
            # projection stage before serializing the timing payload.
            timing.end("response_projection", projection_started)
            self._attach_timing(response.query_plan, timing)
            return response
        assert plan.request is not None
        matched = None
        matching_configurations = {}
        if configuration_query:
            matched = ConfigurationMatches(configuration_query, self.quest_projection_repository)
            matched.find(plan.request, self.retrievers["structured"])
            matching_configurations = matched.rows
            eligible = frozenset(matching_configurations)
            plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                           diagnostics={**plan.diagnostics, 'numeric_eligible_count': len(eligible)})
            if not eligible:
                timing.end('configuration_filtering', configurations_started)
                conditions['notices'] = ['没有符合全部条件的词条，请调整筛选条件。']
                response = SearchResponse(build_id=self.build_id, status='no_results', request=self._request_dict(request),
                    query_plan=self._plan_dict(plan.as_dict()), query_conditions=conditions,
                    total=0, group_totals={}, groups=[], weak_total=0, weak_results=[])
                self._attach_timing(response.query_plan, timing)
                return response
        elif plan.filters.stat_min is not None or plan.filters.stat_max is not None:
            eligible = self.retrievers["structured"].eligible_numeric_entities(plan.request)
            plan = replace(plan, request=replace(plan.request, allowed_entity_ids=eligible),
                           diagnostics={**plan.diagnostics, "numeric_eligible_count": len(eligible)})
        timing.end('configuration_filtering', configurations_started)
        retained_limit = 80 if self.player_results_enabled and plan.diagnostics.get('descriptive_context') else request.limit
        plan = replace(plan, request=replace(plan.request, limit=max(request.limit, retained_limit)))
        # A form anchor is a result boundary for ordinary entity queries, but
        # a relationship answer necessarily contains the other endpoint too.
        # Applying the form-only filter to a relationship route used to drop
        # that endpoint even when the confirmed relation row supported it.
        form_boundary_ids = (
            plan.form_anchor_ids if not plan.relationship_enabled else ()
        )
        p1_started = timing.begin()
        raw: dict[str, list[Candidate]] = defaultdict(list)
        condition_only = bool(configuration_query or routes) and (
            only_condition_target(str(conditions.get("description") or ""))
            and not (plan.entity_anchor_ids or plan.form_anchor_ids or plan.identity_anchor_ids)
            and not (plan.filters.theme or plan.filters.relation or plan.filters.subtype)
        )
        if condition_only:
            direct, count = condition_candidates(
                self.retrievers["structured"], configurations=matched, routes=routes,
                build_id=self.build_id, limit=retained_limit,
            )
            raw["structured"].extend(direct)
            if count > retained_limit:
                conditions["notices"] = [
                    *conditions.get("notices", ()),
                    f"共有 {count} 个候选词条，本次最多保留 {retained_limit} 个。可添加条件缩小范围。",
                ]
                conditions["matched_identity_count"] = count
                conditions["retained_limit"] = retained_limit
                plan = replace(plan, diagnostics={**plan.diagnostics, "query_conditions": conditions})
        quest_projection_count = 0
        p25_relation_supplement = bool(
            self.hybrid_engine is not None
            and self.hybrid_engine.enabled
            and self.hybrid_engine.config.relation_endpoint_supplement
        )
        relation_candidates = (
            self._timed_formal_relation_candidates(
                plan,
                timing=timing,
                anchor_ids=(
                    (
                        *plan.entity_anchor_ids,
                        *plan.form_anchor_ids,
                    )
                    if p25_relation_supplement
                    else ()
                ),
            )
            if plan.relationship_enabled
            else []
        )
        raw["structured"].extend(relation_candidates)
        passes = plan.coverage_passes or ()
        if not passes:
            passes = ()
        requests = [plan.request]
        if passes:
            requests = [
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
                )
                for step in passes
            ]
        literal_location_lookup = (
            plan.intent.value == "location"
            and not plan.diagnostics.get("descriptive_context")
            and not plan.filters.values()
            and not plan.diagnostics.get("explicit_entity_types")
            and not plan.entity_anchor_ids
        )
        channels = () if condition_only else plan.channels
        if literal_location_lookup:
            channels = ("exact", "bm25")
        if relation_candidates:
            channels = ()
        elif plan.intent.value == "multi_keyword" and not condition_only and not plan.diagnostics.get('descriptive_context'):
            # Multi-keyword intersection is ranked from lexical term coverage.
            # Structured rows describe one field at a time and add broad theme
            # noise while repeating a full table scan for every fallback pass.
            # P2.5 additionally admits the structured association route: a
            # multi-keyword query can describe an acquisition location that is
            # absent from the item's text (for example, a Chinese region and
            # an English Church location in the immutable metadata).
            p25_structured_association = bool(
                self.hybrid_engine is not None
                and self.hybrid_engine.enabled
                and self.hybrid_engine.config.config_version.startswith("p2_5-")
            )
            channels = (
                ("exact", "structured", "bm25")
                if p25_structured_association
                else ("exact", "bm25")
            )
        if plan.intent.value == "structured_filter" and plan.stat_context == "pvp":
            # An explicit PvP numeric request must never fall back to lexical
            # prose or shared/PvE evidence when no PvP structured row exists.
            channels = ("structured",)
        p22_admission = (
            self.hybrid_engine is not None
            and self.hybrid_engine.enabled
            and self.hybrid_engine.config.admission_mode
            in {"hard_anchor_competitive", "hard_anchor_rrf"}
        )
        p22_competitive_bm25 = (
            p22_admission
            and vector_route_allowed(plan, self.hybrid_engine.config)  # type: ignore[union-attr]
        )
        for pass_request in requests:
            pass_has_candidates = False
            for channel in channels:
                channel_started = timing.begin()
                skip_bm25_for_p1 = (
                    (
                        plan.intent.value in {"exact_entity", "ambiguous"}
                        and raw["exact"]
                    )
                    or (
                        plan.intent.value
                        in {"acquisition", "theme", "structured_filter", "location"}
                        and raw["structured"]
                    )
                )
                if channel == "bm25" and skip_bm25_for_p1 and not p22_competitive_bm25:
                    continue
                retrieve_kwargs: dict[str, Any] = {}
                if channel == "exact":
                    if plan.form_anchor_ids:
                        retrieve_kwargs = {
                            "anchor_entity_ids": plan.form_anchor_ids,
                            "anchor_kind": "form",
                            "anchor_reason": "explicit form mention in long query",
                        }
                    elif plan.entity_anchor_ids:
                        retrieve_kwargs = {
                            "anchor_entity_ids": plan.entity_anchor_ids,
                            "anchor_kind": "entity",
                            "anchor_reason": "explicit entity mention in long query",
                        }
                if channel == "exact" and plan.intent.value not in {"exact_entity", "ambiguous"} and not literal_location_lookup and _accepts_keyword(
                    self.retrievers[channel].retrieve, "allow_fuzzy",
                ):
                    # Typo matching belongs to name lookup. Structured and
                    # content questions already have their own recall paths.
                    retrieve_kwargs["allow_fuzzy"] = False
                if (
                    channel == "structured"
                    and self.hybrid_engine is not None
                    and self.hybrid_engine.enabled
                    and self.hybrid_engine.config.config_version.startswith("p2_5-")
                    and plan.intent.value == "multi_keyword"
                    and _accepts_keyword(
                        self.retrievers[channel].retrieve,
                        "association_only",
                    )
                ):
                    # P2.5's wide structured budget is for acquisition
                    # associations.  Let the retriever use field indexes for
                    # region/location rows while retaining its historical
                    # route for multi-keyword theme queries.
                    retrieve_kwargs["association_only"] = True
                retrieval_request = pass_request
                if (
                    channel == "structured"
                    and self.hybrid_engine is not None
                    and self.hybrid_engine.enabled
                    and self.hybrid_engine.config.config_version.startswith("p2_5-")
                    and plan.intent.value == "multi_keyword"
                ):
                    retrieval_request = replace(
                        pass_request,
                        limit=max(
                            pass_request.limit,
                            self.hybrid_engine.config.vector_search_k,
                        ),
                    )
                candidates = self.retrievers[channel].retrieve(
                    retrieval_request,
                    **retrieve_kwargs,
                )
                candidates = self._annotate_admission(
                    candidates,
                    plan,
                    channel=channel,
                )
                if channel == "bm25" and (plan.intent.value == "exact_entity" or literal_location_lookup):
                    # A few matching n-grams do not identify an unknown name.
                    # Preserve them in the existing weak partition, including
                    # when Vector is disabled and P1 fusion handles the result.
                    candidates = tuple(
                        replace(candidate, diagnostics={
                            **candidate.diagnostics,
                            "weak": True,
                            "admission_class": "weak",
                            "admission_reason": "partial text overlap does not establish the queried name",
                        })
                        if candidate.diagnostics.get("surface_term_coverage", 1.0) < 1.0
                        else candidate
                        for candidate in candidates
                    )
                if (
                    channel == "structured"
                    and self.hybrid_engine is not None
                    and self.hybrid_engine.enabled
                    and self.hybrid_engine.config.config_version.startswith("p2_5-")
                    and plan.intent.value == "multi_keyword"
                ):
                    acquisition_candidates = tuple(
                        candidate
                        for candidate in candidates
                        if any(
                            str(field).startswith("acquisition.")
                            for field in candidate.matched_fields
                        )
                    )
                    if acquisition_candidates:
                        # The structured retriever may also return theme facts
                        # for the same region.  Those facts are not the
                        # acquisition association being asked for and can
                        # consume the fixed structured fetch budget before a
                        # valid location row reaches fusion.
                        candidates = acquisition_candidates
                if channel == "bm25" and p22_competitive_bm25 and skip_bm25_for_p1:
                    candidates = tuple(
                        replace(
                            candidate,
                            diagnostics={
                                **candidate.diagnostics,
                                "p22_bm25_override": True,
                            },
                        )
                        for candidate in candidates
                    )
                if form_boundary_ids:
                    form_ids = set(form_boundary_ids)
                    candidates = tuple(
                        candidate
                        for candidate in candidates
                        if candidate.entity_id in form_ids
                    )
                if request.allowed_entity_ids is not None:
                    candidates = tuple(c for c in candidates if c.entity_id in request.allowed_entity_ids)
                if bool(getattr(self.repository, "public_only", False)):
                    candidates = tuple(
                        projected
                        for candidate in candidates
                        if (projected := self._public_candidate(candidate)) is not None
                    )
                raw[channel].extend(candidates)
                if plan.intent.value == "multi_keyword":
                    pass_has_candidates = pass_has_candidates or (
                        channel in {"exact", "bm25"} and bool(candidates)
                    )
                else:
                    pass_has_candidates = pass_has_candidates or bool(candidates)
                timing.end_sub(
                    "p1_retrieval",
                    channel,
                    channel_started,
                    accumulate=True,
                )
            # Coverage passes are an ordered fallback plan: once the full-term
            # pass succeeds, executing every partial combination only adds
            # noise and makes three-term searches several seconds slower.
            if pass_has_candidates:
                break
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
                raw["structured"][0:0] = self._annotate_admission(acquisition_matches, plan, channel="structured")
        acquisition_match_ids = {item.entity_id for item in acquisition_matches}
        quest_projection_started = timing.begin()
        quest_candidates = self._quest_projection_candidates(plan)
        if request.allowed_entity_ids is not None:
            quest_candidates = tuple(c for c in quest_candidates if c.entity_id in request.allowed_entity_ids)
        if form_boundary_ids:
            form_ids = set(form_boundary_ids)
            quest_candidates = tuple(
                candidate
                for candidate in quest_candidates
                if candidate.entity_id in form_ids
            )
        if bool(getattr(self.repository, "public_only", False)):
            quest_candidates = tuple(
                projected
                for candidate in quest_candidates
                if (projected := self._public_candidate(candidate)) is not None
            )
        raw["structured"].extend(quest_candidates)
        quest_projection_count = len(quest_candidates)
        timing.end_sub(
            "p1_retrieval",
            "quest_projection",
            quest_projection_started,
        )
        if plan.relationship_enabled and p25_relation_supplement:
            # A relationship question can contain role words instead of a
            # catalog alias (for example “半狼骑士…哪位女巫”).  When lexical or
            # structured P1 retrieval has already returned both endpoints,
            # close the database-backed relation loop before fusion so the
            # endpoint entities carry the confirmed relation row as evidence.
            endpoint_ids = tuple(
                dict.fromkeys(
                    candidate.entity_id
                    for channel in ("exact", "structured", "bm25")
                    for candidate in raw[channel]
                )
            )
            endpoint_relation_candidates = self._timed_formal_relation_candidates(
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
        timing.end("p1_retrieval", p1_started)
        for channel in ("exact", "structured", "bm25", "quest_projection"):
            timing.ensure_sub("p1_retrieval", channel)
        degraded_reason: str | None = None
        channel_latency_ms: dict[str, float] = {}
        vector_allowed = False
        vector_stage_started = timing.begin()
        vector_subtimings: dict[str, float] = {}
        vector_timing_available = False
        if self.hybrid_engine is not None and self.hybrid_engine.enabled:
            if self.vector_retriever is None:
                degraded_reason = "vector backend is not attached"
            else:
                # Exact identity and formal relation routes are already
                # resolved by protected P1 channels and must not be
                # semantically displaced.
                p22_admission = self.hybrid_engine.config.admission_mode in {
                    "hard_anchor_competitive",
                    "hard_anchor_rrf",
                }
                vector_allowed = (
                    not condition_only
                    and not literal_location_lookup
                    and vector_route_allowed(plan, self.hybrid_engine.config)
                    and (p22_admission or not bool(raw["exact"]))
                )
                if vector_allowed:
                    started = time.perf_counter()
                    location_post_filter = bool(
                        self.hybrid_engine.config.location_entity_type_post_filter
                        and plan.intent.value == "location"
                        and not plan.diagnostics.get("explicit_entity_types", False)
                        and not conditions.get('entity_types')
                    )
                    vector_retrieve_kwargs: dict[str, Any] = {}
                    retrieve_callable = getattr(self.vector_retriever, "retrieve", None)
                    if location_post_filter and callable(retrieve_callable) and _accepts_keyword(
                        retrieve_callable,
                        "post_filter_entity_types",
                    ):
                        vector_retrieve_kwargs["post_filter_entity_types"] = True
                    try:
                        timed_retrieve = getattr(
                            self.vector_retriever, "retrieve_with_timings", None
                        )
                        if (
                            self.detailed_timing
                            and callable(timed_retrieve)
                            and _accepts_keyword(timed_retrieve, "timing_sink")
                        ):
                            vector_timing_available = True
                            timed_vector_kwargs = dict(vector_retrieve_kwargs)
                            if (
                                "post_filter_entity_types" in timed_vector_kwargs
                                and not _accepts_keyword(
                                    timed_retrieve,
                                    "post_filter_entity_types",
                                )
                            ):
                                timed_vector_kwargs.pop("post_filter_entity_types", None)
                            vector_request = self._vector_request(plan.request)
                            vector_candidates = timed_retrieve(
                                vector_request,
                                timing_sink=vector_subtimings,
                                **timed_vector_kwargs,
                            )
                        else:
                            vector_request = self._vector_request(plan.request)
                            vector_candidates = self.vector_retriever.retrieve(
                                vector_request,
                                **vector_retrieve_kwargs,
                            )
                    except Exception as exc:  # atomic route failure -> complete P1 fallback
                        vector_allowed = False
                        degraded_reason = f"vector route unavailable: {type(exc).__name__}"
                    else:
                        vector_candidates = self._annotate_admission(
                            vector_candidates,
                            plan,
                            channel="vector",
                        )
                        if form_boundary_ids:
                            form_ids = set(form_boundary_ids)
                            vector_candidates = tuple(
                                candidate
                                for candidate in vector_candidates
                                if candidate.entity_id in form_ids
                        )
                        raw["vector"].extend(vector_candidates)
                    channel_latency_ms["vector"] = (time.perf_counter() - started) * 1000.0
                    if self.detailed_timing and not vector_timing_available:
                        # An injected legacy retriever may not expose internal
                        # boundaries.  Attribute its measured call to the
                        # store stage while retaining the complete vector time.
                        vector_subtimings["store_search"] = channel_latency_ms["vector"]
        timing.end("vector", vector_stage_started)
        for name in ("embedding", "store_search"):
            timing.set_sub("vector", name, vector_subtimings.get(name, 0.0))

        if not vector_allowed and raw.get("bm25"):
            # If a P2.2 semantic route cannot attach a working Vector result,
            # remove only the BM25 candidates that were admitted beyond the
            # frozen P1 skip rule before invoking the atomic P1 fallback.
            raw["bm25"] = [
                candidate
                for candidate in raw["bm25"]
                if not candidate.diagnostics.get("p22_bm25_override")
            ]

        fusion_started = timing.begin()
        if plan.request.allowed_entity_ids is not None:
            for channel, values in raw.items():
                raw[channel] = [c for c in values if c.entity_id in plan.request.allowed_entity_ids]
        if self.hybrid_engine is not None:
            if plan.diagnostics.get('descriptive_context') and not condition_only:
                raw = {channel: [replace(c, diagnostics={**c.diagnostics, 'admission_class': 'competitive'})
                                 for c in candidates] for channel, candidates in raw.items()}
            # Description support and player ranking must see the bounded
            # retrieved union before the final identity budget cuts it down.
            # Otherwise a lexical match below RRF's output limit never gets
            # its owned prose checked, even when almost all earlier hits fail.
            fusion_limit = (max(retained_limit, len({c.entity_id for candidates in raw.values() for c in candidates}))
                            if self.player_results_enabled and plan.diagnostics.get('descriptive_context') and not condition_only
                            else retained_limit)
            engine = (HybridEngine(replace(self.hybrid_engine.config, output_k=fusion_limit, fetch_k=max(retained_limit, self.hybrid_engine.config.fetch_k)))
                      if fusion_limit > self.hybrid_engine.config.output_k else self.hybrid_engine)
            fusion = engine.fuse(
                raw,
                query=plan.normalized_query,
                query_terms=plan.keywords,
                relationship_enabled=plan.relationship_enabled,
                build_id=self.build_id,
                vector_allowed=vector_allowed,
            )
            main_candidates = fusion.candidates
            weak_candidates = fusion.weak_candidates
            backend = (
                self.hybrid_engine.config.backend
                if fusion.enabled
                else "p1"
            )
        else:
            fusion = fuse_candidates(
                raw,
                query=plan.normalized_query,
                query_terms=plan.keywords,
                relationship_enabled=plan.relationship_enabled,
                build_id=self.build_id,
            )
            main_candidates = fusion.candidates
            weak_candidates = fusion.weak_candidates
            backend = "p1"
        timing.end("fusion", fusion_started)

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
        hybrid_hydration = (self.hybrid_engine is not None and fusion.enabled
                            and self.hybrid_engine.config.evidence_hydration and self.evidence_hydrator is not None)
        if hybrid_hydration or semantic_conditions or (routes is not None and evidence_contract is not None):
            # Exact condition requests deliberately skip vectors. An explicit
            # evidence contract still applies to this structured-only path.
            hydrator = self.evidence_hydrator or EvidenceHydrator(self.repository, cache_size=0)
            hydration_callable = hydrator.hydrate
            hydration_kwargs = {}
            if self.detailed_timing and _accepts_keyword(hydration_callable, "collect_timings"):
                hydration_kwargs["collect_timings"] = True
            hydration_contract = evidence_contract
            if hydration_contract is None and (acquisition_matches or routes is not None):
                default_contract = evidence_contract_for_plan(plan)
                hydration_contract = replace(default_contract, evidence_types=tuple(dict.fromkeys(
                    ("acquisition", *default_contract.evidence_types),
                )))
            elif hydration_contract is None and semantic_conditions and all(
                any(atom["kind"] == "effect" for atom in clause) for clause in clauses
            ):
                hydration_contract = EvidenceContract("entity_detail", ("description",))
            if hydration_contract is not None:
                if not _accepts_keyword(hydration_callable, "contract"):
                    raise TypeError("evidence hydrator does not accept an explicit contract")
                hydration_kwargs["contract"] = hydration_contract
            candidates_to_hydrate = (*main_candidates, *weak_candidates)
            evidence_query = " ".join(dict.fromkeys(
                atom["label"] for clause in clauses for atom in clause if atom["kind"] == "effect"
            ))
            hydration = hydration_callable(
                replace(plan, normalized_query=evidence_query) if evidence_query else plan,
                candidates_to_hydrate,
                **hydration_kwargs,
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
                unavailable_evidence = hydration_failures(self.repository, hydration, candidates_to_hydrate)
                if unavailable_evidence and degraded_reason is None:
                    degraded_reason = "one or more candidates failed evidence hydration"
        timing.end("evidence_hydration", hydration_started)
        if hydration is not None:
            hydration_stage_timings = hydration.diagnostics.get("stage_timings_ms", {})
            if isinstance(hydration_stage_timings, Mapping):
                for name in (
                    "entity_prefetch",
                    "supplemental_id_prefetch",
                    "evidence_materialization_and_validation",
                ):
                    timing.set_sub(
                        "evidence_hydration",
                        name,
                        hydration_stage_timings.get(name),
                    )
        for name in (
            "entity_prefetch",
            "supplemental_id_prefetch",
            "evidence_materialization_and_validation",
        ):
            timing.ensure_sub("evidence_hydration", name)
        folding_started = timing.begin()
        if matched is not None:
            matched.load(c.entity_id for c in (*main_candidates, *weak_candidates))
        effect_entities = {}
        if semantic_conditions and hydration is not None:
            effect_entities = self.repository.get_entities_many(
                tuple(dict.fromkeys(c.entity_id for c in (*main_candidates, *weak_candidates)))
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
            unsupported_descriptions = tuple(candidate for candidate in main_candidates if not condition_only and not semantic_conditions and not description_has_subject_support(
                plan, candidate, hydration.evidence_rows_by_id,
                entity=self.retrievers['structured'].entity_metadata(candidate.entity_id),
            ))
            unsupported_ids = {candidate.entity_id for candidate in unsupported_descriptions}
            main_candidates = tuple(candidate for candidate in main_candidates if candidate.entity_id not in unsupported_ids)
            if plan.diagnostics.get('descriptive_context'):
                weak_candidates = tuple(candidate for candidate in weak_candidates if semantic_conditions or description_has_subject_support(
                    plan, candidate, hydration.evidence_rows_by_id,
                    entity=self.retrievers['structured'].entity_metadata(candidate.entity_id)))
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
                conditions['notices'] = [*conditions.get('notices', ()),
                    '相关使用说明列在较弱相关结果中，不作为具备该用途的道具。']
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
        all_candidates = tuple((*main_candidates, *weak_candidates))
        entity_ids = tuple(dict.fromkeys(candidate.entity_id for candidate in all_candidates))
        get_entities_many = getattr(self.repository, "get_entities_many", None)
        if effect_entities:
            entities = {eid: effect_entities.get(eid) for eid in entity_ids}
        elif callable(get_entities_many):
            entities = get_entities_many(entity_ids)
        else:
            entities = {
                candidate.entity_id: self.repository.get_entity(candidate.entity_id)
                for candidate in all_candidates
            }
        display_repository = self.quest_projection_repository
        if self.player_results_enabled and display_repository is not self.repository:
            display_entities = display_repository.get_entities_many(entity_ids)
            for entity_id, display in display_entities.items():
                if entity_id in entities and entities[entity_id] is not None:
                    entities[entity_id] = {**entities[entity_id], **{key: display[key] for key in
                        ('entity_type', 'subcategory', 'identity_id', 'identity_primary', 'form_id') if key in display}}
        if self.player_results_enabled:
            # Reuse verified equality aliases and entity names, never body text.
            exact_ids = {
                str(row["entity_id"])
                for row in self.repository.find_alias_matches(request.normalized_query, limit=10000)
            }
            query_key = unicodedata.normalize("NFKC", request.normalized_query).casefold()
            numeric_terms = tuple(dict.fromkeys(re.findall(r"\d+(?:\.\d+)?(?:%|秒|点)",
                str(plan.diagnostics.get("description_rewrites") or plan.normalized_query)))) if plan.diagnostics.get("descriptive_context") else ()
            description_counts = {candidate.entity_id: description_matches(plan, candidate, hydration.evidence_rows_by_id,
                entity=entities.get(candidate.entity_id)) for candidate in main_candidates} if hydration is not None else {}
            description_coverage = description_coverage_scores(
                plan, main_candidates, hydration.evidence_rows_by_id, entities=entities,
            ) if hydration is not None and plan.diagnostics.get('descriptive_context') else {}
            weights = {}
            if 'weight_asc' in conditions.get('preferences', ()):
                weights = self.repository.entity_weights(frozenset(entity_ids), allowed_stat_contexts(plan.stat_context))
                weights.update(self.quest_projection_repository.entity_weights(frozenset(entity_ids), allowed_stat_contexts(plan.stat_context)))
                conditions['notices'] = [*conditions.get('notices', ()), '仅将本次相关候选按已知重量优先排列；没有设定重量上限，未知重量靠后。']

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
                elif query_key and any(query_key in name for name in names):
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
                filter_hash({"request": filter_hash(request), "ranking": "p10-natural-conditions-v7"})
                if self.player_results_enabled else filter_hash(request)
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
        timing.end_sub(
            "response_projection",
            "evidence_repository_read",
            projection_read_started,
        )
        for name, group_page in page.groups.items():
            projected = [
                self._project_result(item, evidence_map=evidence_map, entity=entities.get(item.entity_id))
                for item in group_page.items
            ]
            if name == "__weak__":
                weak_results = projected
            elif name == "__main__":
                totals = folded.by_type()
                page_by_type = defaultdict(list)
                for item in projected:
                    page_by_type[item.entity_type].append(item)
                for entity_type, results in page_by_type.items():
                    result_groups.append(ResultGroup(
                        name=entity_type, total=len(totals[entity_type]), results=results,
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
        else:
            status = "ok"
        plan_payload = self._plan_dict(plan.as_dict())
        plan_diagnostics = dict(plan_payload.get("diagnostics", {}))
        active_hybrid = bool(
            self.hybrid_engine is not None and getattr(fusion, "enabled", False)
        )
        plan_diagnostics.update(
            {
                "retrieval_profile": "hybrid" if active_hybrid else "p1",
                "backend": backend,
                "vector_allowed": vector_allowed,
                "vector_admitted": bool(raw.get("vector")),
                "vector_entity_type_filter": (
                    "post_filter"
                    if (
                        self.hybrid_engine is not None
                        and self.hybrid_engine.config.location_entity_type_post_filter
                        and plan.intent.value == "location"
                        and not plan.diagnostics.get("explicit_entity_types", False)
                        and not conditions.get('entity_types')
                    )
                    else "pre_filter"
                ),
                "evidence_hydration": hydration.as_dict() if hydration is not None else None,
                "unavailable_evidence": unavailable_evidence,
                "unsupported_description_ids": [candidate.entity_id for candidate in unsupported_descriptions],
                "name_suggestions_only": name_suggestions_only,
                "suppressed_weak_count": suppressed_weak_count,
                "admission_mode": (
                    self.hybrid_engine.config.admission_mode
                    if self.hybrid_engine is not None
                    else "p1"
                ),
                "quest_search": {
                    "enabled": self.quest_search_enabled,
                    "candidate_cap": self.quest_search_candidate_cap,
                    "candidate_count": quest_projection_count,
                },
            }
        )
        if timing.enabled:
            plan_diagnostics["evidence_projection"] = projection_diagnostics
        plan_payload["diagnostics"] = plan_diagnostics
        response = SearchResponse(
            build_id=self.build_id,
            status=status,
            request=self._request_dict(request),
            query_plan=plan_payload,
            total=total,
            group_totals={name: len(items) for name, items in folded.by_type().items()},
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
            backend=backend,
            channel_latency_ms=channel_latency_ms,
            degraded_reason=degraded_reason,
        )
        response._strong_entity_ids = frozenset(
            eid
            for item in folded.groups
            for eid in (item.entity_id, *item.variant_entity_ids)
        )
        if matching_configurations:
            for group in response.groups:
                for result in group.results:
                    rows = [dict(row, entity_id=row.get('entity_id') or v['entity_id']) for v in result.variants
                            for row in matching_configurations.get(v['entity_id'], ())]
                    result.matching_configurations = rows[:8]
        if request.retain_results and self.player_results_enabled and evidence_contract is None and response.next_cursor:
            response.next_cursor = self.search_results.retain(
                main=sorted(folded.groups, key=player_sort_key), weak=sorted(weak_folded.groups, key=player_sort_key),
                configurations=matching_configurations, template=response, version=self._results_version(),
                fingerprint=filter_hash(request), limit=request.limit_per_group,
            )
            if response.next_cursor is None:
                response.query_conditions = {**response.query_conditions, 'retention_unavailable': True,
                    'notices': [*response.query_conditions.get('notices', []), '本次排序结果超过临时保留容量，后续批次未保留；请缩小范围重新搜索。']}
        # Delay timing finalization until the response object exists so the
        # measured projection stage includes model validation/construction.
        timing.end("response_projection", projection_started)
        self._attach_timing(response.query_plan, timing)
        if trace_sink is not None:
            trace_sink.append(
                build_stage_trace(
                    plan=plan,
                    raw_by_channel=raw,
                    name_suggestions_only=name_suggestions_only,
                    excluded_reasons={
                        "unsupported_description": len(unsupported_descriptions),
                        "suppressed_weak_name": suppressed_weak_count,
                        "hydration_rejected": len(hydration.rejected) if hydration is not None else 0,
                    },
                    main_candidates=main_candidates,
                    weak_candidates=weak_candidates,
                    stage_timings_ms=response.query_plan.get("diagnostics", {}).get("stage_timings_ms"),
                    has_numeric_conditions=configuration_query is not None,
                )
            )
        return response

    def _results_version(self) -> str:
        return '|'.join((self.build_id, self.quest_projection_repository.build_id,
                         str(getattr(self, 'serving_dataset_id', ''))))

    def _resume_search(self, request: SearchRequest) -> SearchResponse:
        entry, main, weak, cursor = self.search_results.page(request.cursor, version=self._results_version(),
            fingerprint=filter_hash(request), limit=request.limit_per_group)
        groups = (*main, *weak)
        ids = tuple(dict.fromkeys(eid for group in groups for eid in group.variant_entity_ids))
        entities = self.repository.get_entities_many(ids)
        evidence_ids = tuple(dict.fromkeys(eid for group in groups for eid in group.evidence_ids))
        # Retained pages contain IDs, never route payloads. Recheck the visible
        # owners against this build before reusing any acquisition evidence.
        route = RouteQuery.from_request(request, entry.template.query_conditions.get("route") or {})
        routes = None
        if route is not None and self.reuse_hydrated_evidence:
            routes = RouteMatches.find(route, replace(request, allowed_entity_ids=frozenset(ids)),
                                       self.retrievers["structured"])
        evidence_map, _ = self._projection_evidence_map(evidence_ids, hydration=routes)

        def project(group):
            result = self._project_result(group, evidence_map=evidence_map, entity=entities.get(group.entity_id))
            result.matching_configurations = [dict(row, entity_id=row.get('entity_id') or v.entity_id) for v in group.variants
                for row in entry.configurations.get(v.entity_id, ())][:8]
            return result

        by_type = defaultdict(list)
        for group in main:
            by_type[group.entity_type].append(project(group))
        return entry.template.model_copy(update={
            'request': self._request_dict(request),
            'groups': [ResultGroup(name=kind, total=entry.template.group_totals.get(kind, len(rows)), results=rows)
                       for kind, rows in by_type.items()],
            'weak_results': [project(group) for group in weak],
            'ordered_result_ids': [group.entity_id for group in main], 'next_cursor': cursor,
            'channel_latency_ms': {},
        }, deep=True)

    def _quest_projection_candidates(self, plan: Any) -> tuple[Candidate, ...]:
        """Read the bounded quest projection without entering the old indexes."""

        if not self.quest_search_enabled or plan.request is None:
            return ()
        # An explicit non-character filter is a caller boundary.  Inferred
        # entity types remain eligible because a location/stage query should
        # still be able to return the character whose quest contains it.
        if (
            bool(plan.diagnostics.get("explicit_entity_types"))
            and plan.entity_types
            and "character" not in plan.entity_types
        ):
            return ()
        projection_repository = self.quest_projection_repository
        search = getattr(projection_repository, "search_quest_projection", None)
        if not callable(search):
            return ()
        terms = tuple(
            dict.fromkeys(
                normalize_user_query(str(value))
                for value in (plan.keywords or (plan.normalized_query,))
                if normalize_user_query(str(value))
            )
        )
        if not terms:
            return ()
        try:
            rows = search(
                terms,
                scope=plan.content_scope,
                limit=self.quest_search_candidate_cap,
            )
        except TypeError:
            # Keep injected read-only test repositories compatible with the
            # small pre-P4 method shape while the real repository remains
            # explicit about scope and the hard candidate cap.
            try:
                rows = search(terms, limit=self.quest_search_candidate_cap)
            except Exception:
                return ()
        except Exception:
            # The additive route is fail-closed: a malformed optional
            # projection must not take down the established P1 search path.
            return ()

        grouped: dict[str, dict[str, Any]] = {}
        for row in rows or ():
            if not isinstance(row, Mapping):
                continue
            entity_id = str(row.get("entity_id") or "")
            quest_id = str(row.get("quest_id") or "")
            if not entity_id or not quest_id:
                continue
            search_text = normalize_user_query(str(row.get("search_text") or ""))
            matched_terms = tuple(term for term in terms if term in search_text)
            if not matched_terms:
                continue
            stage_id_value = row.get("stage_id")
            stage_id = str(stage_id_value) if stage_id_value else None
            bucket = grouped.setdefault(
                entity_id,
                {
                    "matched_terms": set(),
                    "matched_fields": [],
                    "matches": {},
                    "source_refs": {},
                    "evidence_levels": set(),
                    "scope": str(row.get("scope") or "base_game"),
                },
            )
            bucket["matched_terms"].update(matched_terms)
            for field_name in row.get("projection_fields") or ():
                value = str(field_name)
                if value and value not in bucket["matched_fields"]:
                    bucket["matched_fields"].append(value)
            match_key = (quest_id, stage_id or "")
            bucket["matches"].setdefault(
                match_key,
                {
                    "quest_id": quest_id,
                    "stage_id": stage_id,
                    "scope": str(row.get("scope") or bucket["scope"]),
                },
            )
            for source_ref in row.get("source_labels") or ():
                if not isinstance(source_ref, Mapping):
                    continue
                source_id = str(source_ref.get("source_id") or "")
                if not source_id:
                    continue
                safe_ref = {
                    "source_id": source_id,
                    "revision": str(source_ref.get("revision") or ""),
                    "kind": str(source_ref.get("kind") or "fact"),
                }
                ref_key = json.dumps(safe_ref, ensure_ascii=False, sort_keys=True)
                bucket["source_refs"][ref_key] = safe_ref
            bucket["evidence_levels"].update(
                str(value)
                for value in row.get("evidence_levels") or ()
                if str(value)
            )

        candidates: list[Candidate] = []
        for entity_id, bucket in grouped.items():
            matched = tuple(sorted(bucket["matched_terms"]))
            coverage = len(matched) / len(terms)
            matches = tuple(
                bucket["matches"][key]
                for key in sorted(bucket["matches"])
            )
            source_refs = tuple(
                bucket["source_refs"][key]
                for key in sorted(bucket["source_refs"])
            )
            evidence_levels = tuple(sorted(bucket["evidence_levels"]))
            target_reasons = tuple(
                "支线阶段命中："
                + str(item["quest_id"])
                + (f" / {item['stage_id']}" if item.get("stage_id") else "")
                for item in matches
            )
            label_reasons = tuple(
                f"证据标签：{_QUEST_EVIDENCE_LABELS.get(level, level)}"
                for level in evidence_levels
            )
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel="structured",
                    matched_fields=tuple(bucket["matched_fields"]),
                    raw_score=1.0 + coverage + min(0.25, len(matches) / 1000),
                    evidence_ids=(),
                    build_id=self.build_id,
                    reasons=(*target_reasons, *label_reasons),
                    diagnostics={
                        "entity_type": "character",
                        "quest_projection": True,
                        "quest_visibility": "public_only"
                        if projection_repository.public_only
                        else "local_only",
                        "quest_matches": matches,
                        "quest_source_refs": source_refs,
                        "quest_evidence_levels": evidence_levels,
                        "matched_terms": matched,
                        "query_terms": terms,
                        "all_terms": len(matched) == len(terms),
                        "term_coverage": coverage,
                        "hit_channel": "questline",
                        "quest_scope": bucket["scope"],
                    },
                )
            )
        candidates.sort(
            key=lambda candidate: (
                -int(candidate.diagnostics.get("all_terms", False)),
                -float(candidate.diagnostics.get("term_coverage", 0.0)),
                -candidate.raw_score,
                candidate.entity_id,
            )
        )
        return tuple(candidates)

    def _vector_request(self, request: SearchRequest) -> SearchRequest:
        """Expose the configured semantic Top-K to the fusion stage.

        P1 uses the request limit as its channel budget.  P2.5 has a separate
        frozen ``vector_search_k`` budget: the vector channel must return all
        semantic Top200 candidates so post-filtering and admission can decide
        what belongs in the final Top20.  This only changes the private
        request sent to the attached vector retriever.
        """

        if self.hybrid_engine is None:
            return request
        search_k = int(self.hybrid_engine.config.vector_search_k)
        if search_k <= request.limit:
            return request
        return replace(request, limit=search_k)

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
        """Project curated relation rows for named or embedded endpoints.

        Relationship questions are often phrased as ``半狼布莱泽侍奉的
        主人`` rather than as a separator-delimited list.  Use exact alias
        lookups for the extracted terms first, then inspect only the alias
        metadata for aliases embedded in the normalized query.  This keeps
        the route database-backed and deterministic without treating prose
        co-occurrence as a relationship.
        """

        anchor_groups: list[set[str]] = [
            {
                str(row["entity_id"])
                for row in self.repository.find_entities_by_alias(keyword, limit=20)
            }
            for keyword in keywords
        ]
        anchor_groups.extend(
            {str(entity_id)}
            for entity_id in anchor_ids
            if str(entity_id)
        )
        normalized_query = normalize_user_query(query or "")
        if normalized_query:
            embedded: dict[str, set[str]] = defaultdict(set)
            for row in self.repository.iter_alias_records():
                alias = str(row.get("normalized_alias") or "")
                if alias and alias in normalized_query:
                    embedded[alias].add(str(row["entity_id"]))
            anchor_groups.extend(embedded.values())

        # Overlapping aliases (for example a full title and its short form)
        # are alternatives for one endpoint, not separate relation endpoints.
        merged_groups: list[set[str]] = []
        for group in anchor_groups:
            if not group:
                continue
            overlaps = [existing for existing in merged_groups if existing & group]
            if overlaps:
                combined = set(group)
                for existing in overlaps:
                    combined.update(existing)
                    merged_groups.remove(existing)
                merged_groups.append(combined)
            else:
                merged_groups.append(set(group))
        anchor_groups = merged_groups
        anchor_ids = set().union(*anchor_groups) if anchor_groups else set()
        endpoint_id_set = {str(entity_id) for entity_id in endpoint_ids if str(entity_id)}
        relation_lookup_ids = endpoint_id_set or anchor_ids
        if not relation_lookup_ids:
            return []
        relations = {
            str(row["relationship_id"]): row
            for entity_id in relation_lookup_ids
            for row in self.repository.relations_for_entity(entity_id, limit=10000)
            if (
                (
                    endpoint_id_set
                    and {
                        str(row.get("source_entity_id") or ""),
                        str(row.get("target_entity_id") or ""),
                    } <= endpoint_id_set
                    and str(row.get("certainty") or "").casefold() == "confirmed"
                    and str(row.get("assertion_type") or "") == "direct_fact"
                )
                or (
                    not endpoint_id_set
                    and (
                        (
                            str(row.get("certainty") or "").casefold() == "confirmed"
                            and str(row.get("assertion_type") or "") == "direct_fact"
                        )
                        or (
                            str(row.get("certainty") or "").casefold() == "high"
                            and str(row.get("assertion_type") or "") == "plot_inference"
                            and bool(row.get("inference_note"))
                        )
                    )
                )
            )
            and (
                endpoint_id_set
                or len(anchor_groups) < 2
                or all(
                    {
                        str(row["source_entity_id"]),
                        str(row["target_entity_id"]),
                    }
                    & group
                    for group in anchor_groups
                )
            )
        }
        candidates: list[Candidate] = []
        for relationship_id, row in sorted(relations.items()):
            endpoints = (str(row["source_entity_id"]), str(row["target_entity_id"]))
            for entity_id in endpoints:
                entity = self.repository.get_entity(entity_id)
                if entity_types and (
                    entity is None or str(entity.get("entity_type") or "") not in entity_types
                ):
                    continue
                candidates.append(
                    Candidate(
                        entity_id=entity_id,
                        channel="structured",
                        matched_fields=("relationship",),
                        raw_score=100.0,
                        evidence_ids=(relationship_id,),
                        build_id=self.build_id,
                        reasons=(f"正式关系记录命中: {relationship_id}",),
                        diagnostics={
                            "entity_type": (
                                str(entity.get("entity_type") or "unknown")
                                if isinstance(entity, Mapping)
                                else "unknown"
                            ),
                            "relation_layer": "direct",
                            "relationship_ids": (relationship_id,),
                            "required_relationship_ids": (relationship_id,),
                            "confirmed_relation": (
                                str(row.get("certainty") or "").casefold() == "confirmed"
                                and str(row.get("assertion_type") or "") == "direct_fact"
                            ),
                            "relation_endpoints": endpoints,
                            "relation_candidate_source": (
                                "p2_5_endpoint_supplement"
                                if endpoint_id_set
                                else "formal_alias"
                            ),
                            "matched_terms": keywords,
                        },
                    )
                )
        return candidates

    def get_entity(self, entity_id: str) -> EntityResponse:
        entity = self.repository.get_entity(entity_id)
        if entity is None:
            return EntityResponse(
                build_id=self.build_id,
                status="unknown_entity",
                entity=None,
            )
        aliases = list(self.repository.aliases_for_entity(entity_id))
        facts = list(self.repository.facts_for_entities((entity_id,)).get(entity_id, ()))
        stats = list(self.repository.stats_for_entities((entity_id,)).get(entity_id, ()))
        member_reader = getattr(self.repository, 'article_member_ids', None)
        members = member_reader(entity_id) if callable(member_reader) else (entity_id,)
        acquisition_rows = self.repository.acquisitions_for_entities(members)
        acquisitions = [row for member in members for row in acquisition_rows.get(member, ())]
        chunks = self.repository.chunks_for_entity(entity_id, limit=100)
        evidence = [
            self._project_evidence(str(chunk["evidence_id"]), entity_id=entity_id)
            for chunk in chunks
            if chunk.get("evidence_id")
        ]
        relations = list(self.repository.relations_for_entity(entity_id))
        if bool(getattr(self.repository, "public_only", False)):
            aliases = [self._public_detail_row(value) for value in aliases]
            manifest = self.repository.manifest
            if (
                manifest.get("public_only") is True
            ):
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
                # Structured rows do not carry a per-row public-release bit.
                # Only an audited public release manifest may expose them.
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
        )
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
    ) -> ResultView:
        candidate = group.representative
        id_parts = str((entity or {}).get("identity_id") or "").split(":")
        npc_display = (
            len(id_parts) >= 6
            and id_parts[:3] == ["er", "identity", "entry"]
            and id_parts[3] != "eldenring"
            and id_parts[4] == "npc"
        )
        def evidence_owner(evidence_id: str) -> str:
            if npc_display:
                row = (evidence_map or {}).get(evidence_id, {})
                for variant in group.variants:
                    if _evidence_supports_entity(row, variant.entity_id):
                        return variant.entity_id
            return candidate.entity_id

        evidence = [
            self._project_evidence(
                evidence_id,
                entity_id=evidence_owner(evidence_id),
                row=(evidence_map or {}).get(evidence_id),
            )
            for evidence_id in group.evidence_ids
        ]
        projected_evidence = [item for item in evidence if item is not None]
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
            variants=[variant.as_dict() for variant in group.variants],
            evidence=projected_evidence,
            canonical_key=group.group_id,
            hit_channels=hit_channels,
            source_refs=source_refs,
            preview=preview,
            same_name_hint=same_name_hint,
        )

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
        """Attach P2.2 admission facts without changing channel scores."""

        if not candidates:
            return ()
        admission_enabled = self.hybrid_engine is not None and self.hybrid_engine.config.admission_mode in {
            "protected_incremental",
            "hard_anchor_competitive",
            "hard_anchor_rrf",
        }
        if not admission_enabled:
            return candidates
        protected_incremental = (
            self.hybrid_engine is not None
            and self.hybrid_engine.config.admission_mode == "protected_incremental"
        )
        p25_repair = bool(
            self.hybrid_engine is not None
            and (
                self.hybrid_engine.config.config_version.startswith("p2_5-")
                or self.hybrid_engine.config.location_entity_type_post_filter
                or self.hybrid_engine.config.relation_endpoint_supplement
            )
        )
        explicit_fields = set(
            str(value)
            for value in (getattr(plan, "diagnostics", {}).get("explicit_filter_fields", ()) or ())
        )
        # Request-level filters are not the only explicit structured facts.
        # A dedicated natural-language theme route (for example, “带有火焰
        # 属性”) is itself an explicit constraint.  Treat its structured
        # rows as hard anchors while keeping incidental theme words on an
        # entity-detail route competitive.
        intent = str(
            getattr(
                getattr(plan, "intent", None),
                "value",
                getattr(plan, "intent", ""),
            )
        )
        filters = getattr(plan, "filters", None)
        if intent == "theme" and filters is not None:
            explicit_fields.update(
                field
                for field in ("theme", "subtype", "relation")
                if getattr(filters, field, None)
            )
        values: list[Candidate] = []
        for candidate in candidates:
            diagnostics = dict(candidate.diagnostics)
            admission = "competitive"
            reason = "rank-fusion competitive candidate"
            if channel == "exact" and diagnostics.get("hit_channel") != "fuzzy":
                admission = "hard_anchor"
                reason = "explicit exact/entity/form anchor"
            elif channel == "structured":
                direct = str(diagnostics.get("relation_layer") or "").casefold() in {
                    "direct",
                    "confirmed",
                    "formal",
                }
                if diagnostics.get("acquisition_keyword_match"):
                    admission = "hard_anchor"
                    reason = "single acquisition row covers region and every keyword"
                elif direct:
                    admission = "hard_anchor"
                    reason = "confirmed structured relationship"
                elif explicit_fields:
                    admission = "hard_anchor"
                    reason = "explicit structured filter"
                elif (
                    p25_repair
                    and intent == "multi_keyword"
                    and {"acquisition.region", "acquisition.location"}
                    <= {str(value) for value in candidate.matched_fields}
                ):
                    # A multilingual acquisition association is a
                    # deterministic structured anchor even when the item's
                    # description contains none of the query's location
                    # words.  Keep it ahead of semantic/lexical competition;
                    # vector remains an incremental source only.
                    admission = "hard_anchor"
                    reason = "protected P2.5 structured acquisition association"
                elif (protected_incremental or p25_repair) and intent in {
                    "acquisition",
                    "theme",
                    "structured_filter",
                    "location",
                }:
                    # These deterministic P1 routes are hard anchors in both
                    # the protected-incremental mode and the P2.5 repair
                    # mode.  P2.5 still lets non-anchor BM25/vector results
                    # compete for the remaining output slots.
                    admission = "hard_anchor"
                    reason = "protected P1 structured route"
            elif channel == "bm25" and (protected_incremental or p25_repair):
                matched_fields = {str(value) for value in candidate.matched_fields}
                all_terms = bool(diagnostics.get("all_terms")) or "all_terms" in matched_fields
                # The lexical channel stores CJK bigrams for matching, while
                # the planner exposes surface query phrases.  Prefer the
                # producer's surface-term projection so a valid 2/3
                # multi-keyword hit is not mistaken for one-third coverage.
                matched_terms_raw = diagnostics.get(
                    "surface_matched_terms",
                    diagnostics.get("matched_terms", ()),
                )
                if isinstance(matched_terms_raw, str):
                    matched_terms = {matched_terms_raw}
                elif isinstance(matched_terms_raw, (tuple, list, set, frozenset)):
                    matched_terms = {str(value) for value in matched_terms_raw if str(value)}
                else:
                    matched_terms = set()
                query_terms = {
                    str(value)
                    for value in (getattr(plan, "keywords", ()) or ())
                    if str(value)
                }
                required_terms = max(2, (2 * len(query_terms) + 2) // 3) if query_terms else 2
                reliable_multi_keyword = (
                    p25_repair
                    and intent == "multi_keyword"
                    and len(query_terms) >= 2
                    and (
                        (
                            float(diagnostics.get("surface_term_coverage"))
                            if diagnostics.get("surface_term_coverage") is not None
                            else len(matched_terms & query_terms) / len(query_terms)
                        )
                        >= (required_terms / len(query_terms))
                    )
                )
                if all_terms or reliable_multi_keyword:
                    admission = "hard_anchor"
                    reason = (
                        "protected P1 full-term lexical anchor"
                        if all_terms
                        else "protected P1 multi-keyword lexical anchor"
                    )
            diagnostics["admission_class"] = admission
            diagnostics["admission_reason"] = reason
            values.append(replace(candidate, diagnostics=diagnostics))
        return tuple(values)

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

    @staticmethod
    def _request_dict(request: SearchRequest) -> dict[str, Any]:
        return {
            "query": request.query,
            "entity_types": list(request.entity_types),
            "content_scope": request.content_scope,
            "stat_context": request.stat_context,
            "limit": request.limit,
            "limit_per_group": request.limit_per_group,
            "require_all_terms": request.require_all_terms,
            "filters": dict(request.filters.values()),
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

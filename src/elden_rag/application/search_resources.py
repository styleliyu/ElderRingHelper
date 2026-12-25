"""Open one immutable search build and its optional detail and vector readers."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from functools import partial
import json
import logging
import os
from pathlib import Path
from typing import Any, TypeVar

from elden_rag.config import Profile, RuntimeConfig, load_config, resolve_data_access
from elden_rag.domain.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.domain.vector import VectorQueryStore
from elden_rag.retrieval.embedding import (
    EmbeddingAdapter,
    OnnxEmbeddingAdapter,
    SentenceTransformerEmbeddingAdapter,
)
from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import DetailReadOnlyRepository, NumpyVectorStore, ReadOnlyRepository, RepositoryVersionError
from elden_rag.storage.vector_store import OverlayNumpyVectorStore, open_vector_store


_LOG = logging.getLogger(__name__)
_VECTOR_ERRORS = (ValueError, OSError, RuntimeError, KeyError, TypeError, OverflowError)
_T = TypeVar("_T")


@dataclass(frozen=True, slots=True)
class SearchResources:
    repository: ReadOnlyRepository
    profile: Profile
    player_results_enabled: bool
    quest_enabled: bool
    quest_search_enabled: bool | None
    quest_projection_repository: DetailReadOnlyRepository | None
    hybrid_engine: HybridEngine | None
    vector_retriever: VectorRetriever | None


@dataclass(frozen=True, slots=True)
class _VectorPlan:
    manifest_path: Path | str
    open_adapter: Callable[[], EmbeddingAdapter] | None
    open_store: Callable[[], VectorQueryStore] | None


def _configured_access(
    config_path: Path | str | None, project_root: Path | str, data_root: Path | str | None,
) -> RuntimeConfig | None:
    if config_path is None:
        return None
    config = load_config(config_path)
    environ = {**os.environ, config.root_env: str(Path(data_root).resolve())} if data_root is not None else None
    resolve_data_access(config, project_root=project_root, environ=environ)
    return config


def _peek_vector_path(output_root: Path | str) -> Path | None:
    """An unverified pointer may schedule work, but cannot select a SQLite build."""
    try:
        root = Path(output_root).resolve()
        manifest = json.loads((root / "current-manifest.json").read_text(encoding="utf-8"))
        database = manifest.get("database_path") if isinstance(manifest, dict) else None
        if isinstance(database, str) and database:
            path = (root / database).resolve()
            if path.is_relative_to(root):
                return path.parent / "hybrid/vector-manifest.json"
    except (OSError, ValueError, TypeError, RuntimeError):
        pass
    return None


def _prepare_vector(
    path: Path | str, *, embedding_adapter: Any | None, runtime_manifest_path: Path | str | None,
    model_cache_dir: Path | str | None, mount_context: Any | None,
) -> _VectorPlan | None:
    try:
        resolved = Path(path).resolve()
        manifest = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or not isinstance(manifest.get("selection", {}), dict):
            raise ValueError("invalid vector manifest metadata")
        adapter = None
        if embedding_adapter is None:
            runtime = runtime_manifest_path or manifest.get("selection", {}).get("runtime_manifest_path")
            candidate = EmbeddingCandidate.from_mapping(manifest["candidate"])
            protocol = EmbeddingProtocol.from_mapping(manifest["protocol"])
            if runtime is not None:
                adapter = partial(OnnxEmbeddingAdapter, candidate, protocol, runtime_manifest_path=runtime)
            else:
                adapter = partial(
                    SentenceTransformerEmbeddingAdapter, candidate, protocol, model_cache_dir=model_cache_dir,
                )
        store = None
        if manifest.get("backend") == "numpy_overlay_mmap_sidecar":
            store = partial(OverlayNumpyVectorStore.open, resolved, mount_context=mount_context)
        elif manifest.get("backend") == "numpy_mmap_sidecar":
            store = partial(NumpyVectorStore.open, resolved)
        return _VectorPlan(path, adapter, store)
    except _VECTOR_ERRORS as exc:
        _LOG.warning("Hybrid unavailable; using lexical/structured retrieval: %s", exc)
        return None


class _Rollback:
    """Track successful opens even if another future fails before its result is collected."""

    def __init__(self) -> None:
        self._closed: set[int] = set()

    def close(self, resource: object) -> None:
        close = getattr(resource, "close", None)
        if not callable(close) or id(resource) in self._closed:
            return
        self._closed.add(id(resource))
        try:
            close()
        except Exception:
            _LOG.warning("Search resource cleanup failed", exc_info=True)

    def _close_completed(self, task: Future[Any]) -> None:
        if not task.cancelled() and task.exception() is None:
            self.close(task.result())

    def submit(
        self, stack: ExitStack, pool: ThreadPoolExecutor, opener: Callable[[], _T],
    ) -> Future[_T]:
        task = pool.submit(opener)
        stack.callback(self._close_completed, task)
        return task


def _optional_detail(task: Future[DetailReadOnlyRepository] | None) -> DetailReadOnlyRepository | None:
    try:
        return task.result() if task is not None else None
    except (RepositoryVersionError, OSError, ValueError):
        return None


def _bind_vector(
    repository: ReadOnlyRepository, plan: _VectorPlan, *, adapter: Any | None, mount_context: Any | None,
    adapter_task: Future[EmbeddingAdapter] | None, store_task: Future[VectorQueryStore] | None,
    stack: ExitStack, rollback: _Rollback,
) -> VectorRetriever | None:
    try:
        if adapter_task is not None:
            adapter = adapter_task.result()
        elif plan.open_adapter is not None:
            adapter = plan.open_adapter()
            stack.callback(rollback.close, adapter)
        if store_task is not None:
            store = store_task.result()
            return VectorRetriever(
                repository, store=store, adapter=adapter, enabled=True,
                instruction_mode=str(store.manifest.get("query_instruction_mode") or "plain"),
            )
        # VectorRetriever.open owns its store until construction succeeds.
        retriever = VectorRetriever.open(
            repository, store_opener=open_vector_store, manifest_path=str(plan.manifest_path),
            adapter=adapter, mount_context=mount_context,
        )
        stack.callback(rollback.close, retriever.store)
        return retriever
    except _VECTOR_ERRORS as exc:
        _LOG.warning("Hybrid unavailable; using lexical/structured retrieval: %s", exc)
        return None


def _open_readers(
    *, output_root: Path | str, detail_root: Path | None, mount_context: Any | None,
    vector_plan: _VectorPlan | None, deferred_vector: Callable[[Path], _VectorPlan | None] | None,
    embedding_adapter: Any | None, owner: ExitStack,
) -> tuple[ReadOnlyRepository, DetailReadOnlyRepository | None, VectorRetriever | None]:
    open_main = partial(ReadOnlyRepository.open_current, output_root, mount_context=mount_context)
    open_adapter = vector_plan.open_adapter if vector_plan else None
    open_store = vector_plan.open_store if vector_plan else None
    count = 1 + sum(item is not None for item in (detail_root, open_adapter, open_store))
    rollback = _Rollback()
    detail_task = adapter_task = store_task = None
    with ExitStack() as optional:
        workers = ThreadPoolExecutor(max_workers=count) if count > 1 else nullcontext()
        with workers as pool:
            if pool is None:
                repository = open_main()
                owner.callback(rollback.close, repository)
            else:
                primary = rollback.submit(owner, pool, open_main)
                if detail_root is not None:
                    open_detail = partial(
                        DetailReadOnlyRepository.open_current, detail_root, mount_context=mount_context,
                    )
                    detail_task = rollback.submit(owner, pool, open_detail)
                if open_adapter is not None:
                    adapter_task = rollback.submit(optional, pool, open_adapter)
                if open_store is not None:
                    store_task = rollback.submit(optional, pool, open_store)
                repository = primary.result()
            detail = _optional_detail(detail_task)
        if deferred_vector is not None:
            vector_plan = deferred_vector(repository.database_path.parent / "hybrid/vector-manifest.json")
        retriever = None
        if vector_plan is not None:
            retriever = _bind_vector(
                repository, vector_plan, adapter=embedding_adapter, mount_context=mount_context,
                adapter_task=adapter_task, store_task=store_task, stack=optional, rollback=rollback,
            )
        if retriever is not None:
            owner.enter_context(optional.pop_all())
        return repository, detail, retriever


def attach_configured_scaling(detail: DetailReadOnlyRepository | None) -> None:
    """Optional acceleration follows the selected mechanical detail reader."""
    if detail is None or getattr(detail, "is_mod_guide", False):
        return
    manifest = os.environ.get("ELDEN_RAG_SCALING_MANIFEST")
    pin = os.environ.get("ELDEN_RAG_SCALING_SHA256")
    if not (manifest or pin):
        return
    try:
        if not manifest or not pin:
            raise ValueError("missing scaling manifest or digest")
        detail.attach_scaling_bundle(Path(manifest), pin)
    except (OSError, ValueError, RepositoryVersionError):
        _LOG.warning("Scaling index unavailable for this build. Using verified source rows.")


@contextmanager
def open_search_resources(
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
    quest_enabled: bool | None = None,
    quest_search_enabled: bool | None = None,
    player_results_enabled: bool | None = None,
    data_root: Path | str | None = None,
    detail_output_root: Path | str | None = None,
    mount_context: Any | None = None,
) -> Iterator[SearchResources]:
    """Transfer ownership only when the caller finishes constructing the service."""
    config = _configured_access(config_path, project_root, data_root)
    profile = config.profile if config is not None else Profile.LOCAL_FULL
    detail_root = None
    if config is not None:
        if player_results_enabled is None:
            player_results_enabled = config.search.player_results_enabled
        if quest_enabled is None:
            quest_enabled = config.search.quest_enabled
        if quest_search_enabled is None:
            quest_search_enabled = config.search.quest_search_enabled
        if config.detail.enabled:
            root = (
                Path(detail_output_root) if detail_output_root is not None
                else Path(project_root) / config.detail.output_root
            )
            detail_root = root.resolve()

    automatic = (
        config is not None and profile is Profile.LOCAL_FULL and config.search.hybrid_enabled
        and hybrid_config_path is None and hybrid_enabled is not False
    )
    if automatic:
        hybrid_config_path = Path(project_root) / "config/rag/hybrid-serving.toml"
        vector_manifest_path = vector_manifest_path or os.environ.get("ELDEN_RAG_VECTOR_MANIFEST")
        runtime_manifest_path = runtime_manifest_path or os.environ.get("ELDEN_RAG_ONNX_MANIFEST")
        if vector_manifest_path is None:
            vector_manifest_path = _peek_vector_path(output_root)

    engine = plan = deferred = None
    if hybrid_config_path is not None:
        engine = HybridEngine(HybridConfig.from_toml(hybrid_config_path), enabled=hybrid_enabled)
        if engine.enabled:
            prepare = partial(
                _prepare_vector, embedding_adapter=embedding_adapter, runtime_manifest_path=runtime_manifest_path,
                model_cache_dir=model_cache_dir, mount_context=mount_context,
            )
            if vector_manifest_path is not None:
                plan = prepare(vector_manifest_path)
            elif automatic:
                deferred = prepare

    with ExitStack() as owner:
        repository, detail, vector = _open_readers(
            output_root=output_root, detail_root=detail_root, mount_context=mount_context,
            vector_plan=plan, deferred_vector=deferred, embedding_adapter=embedding_adapter, owner=owner,
        )
        attach_configured_scaling(detail)
        yield SearchResources(
            repository=repository, profile=profile, player_results_enabled=player_results_enabled is not False,
            quest_enabled=bool(quest_enabled), quest_search_enabled=quest_search_enabled,
            quest_projection_repository=detail, hybrid_engine=engine, vector_retriever=vector,
        )
        owner.pop_all()

"""Optional semantic retrieval over the manifest-bound local vector index."""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import replace
import json
from pathlib import Path
import time
from typing import Any, Protocol

from elden_rag.retrieval.base import (
    Candidate,
    SearchRequest,
    allowed_stat_contexts,
    coerce_request,
    content_scope_allows,
)
from elden_rag.retrieval.embedding import EmbeddingAdapter
from elden_rag.storage.vector_store import (
    FlatQdrantVectorStore,
    NumpyVectorStore,
    OverlayNumpyVectorStore,
    VectorHit,
    VectorStore,
)


class VectorQueryStore(Protocol):
    build_id: str
    manifest: Mapping[str, Any]

    def search(
        self,
        query_vector: Any,
        *,
        limit: int,
        entity_types: tuple[str, ...],
        content_scope: str,
        stat_context: str,
        public_only: bool,
    ) -> tuple[VectorHit, ...]:
        """Return deterministic vector hits after payload filtering."""


def _record_matches(record: Mapping[str, Any], request: SearchRequest) -> bool:
    if request.allowed_entity_ids is not None and record.get("entity_id") not in request.allowed_entity_ids:
        return False
    entity_type = str(record.get("entity_type") or "")
    if request.entity_types and entity_type not in request.entity_types:
        return False
    if not content_scope_allows(record.get("is_dlc"), request.content_scope):
        return False
    if request.stat_context != "any":
        contexts = {str(value) for value in record.get("stat_contexts") or ()}
        if not contexts & allowed_stat_contexts(request.stat_context):
            return False
    return bool(record.get("entity_id"))


def _validate_adapter_binding(
    store: VectorQueryStore,
    adapter: EmbeddingAdapter,
    instruction_mode: str,
) -> None:
    manifest_candidate = store.manifest.get("candidate")
    manifest_protocol = store.manifest.get("protocol")
    candidate = getattr(adapter, "candidate", None)
    protocol = getattr(adapter, "protocol", None)
    if not isinstance(manifest_candidate, Mapping) or not isinstance(manifest_protocol, Mapping):
        raise ValueError("vector manifest has no model/protocol binding")
    if candidate is None or protocol is None:
        raise ValueError("embedding adapter does not expose its model/protocol binding")
    candidate_value = candidate.as_dict()
    protocol_value = protocol.as_dict()
    candidate_fields = (
        "candidate_id",
        "model_id",
        "revision",
        "embedding_dimension",
        "max_sequence_length",
    )
    if any(candidate_value.get(key) != manifest_candidate.get(key) for key in candidate_fields):
        raise ValueError("embedding adapter model differs from the vector manifest")
    if protocol_value != dict(manifest_protocol):
        raise ValueError("embedding adapter protocol differs from the vector manifest")
    manifest_mode = str(store.manifest.get("query_instruction_mode") or "")
    if instruction_mode != manifest_mode:
        raise ValueError("query instruction mode differs from the vector manifest")
    if instruction_mode not in tuple(protocol.query_instruction_modes):
        raise ValueError("query instruction mode is not supported by the embedding protocol")


class VectorRetriever:
    """Retrieve linked entities from Qdrant without changing P1 orchestration.

    ``enabled=False`` is intentionally a zero-dependency no-op.  It does not
    open a Qdrant path, construct an embedding adapter, or import the optional
    client, which preserves the P1 fallback boundary.
    """

    channel = "vector"

    def __init__(
        self,
        repository: Any,
        *,
        store: VectorQueryStore | None = None,
        adapter: EmbeddingAdapter | None = None,
        enabled: bool = True,
        instruction_mode: str = "plain",
        search_k: int | None = None,
        evidence_limit: int = 1,
    ) -> None:
        if evidence_limit < 1 or evidence_limit > 10000:
            raise ValueError("evidence_limit must be between 1 and 10000")
        if search_k is not None and (search_k < 1 or search_k > 10000):
            raise ValueError("search_k must be between 1 and 10000")
        self.repository = repository
        self.enabled = bool(enabled)
        self.instruction_mode = instruction_mode
        self.evidence_limit = evidence_limit
        self.store = store if self.enabled else None
        self.adapter = adapter if self.enabled else None
        if self.enabled and (self.store is None or self.adapter is None):
            raise ValueError("enabled VectorRetriever requires both store and adapter")
        if search_k is None and self.store is not None:
            search_k = int(self.store.manifest.get("vector_top_k") or 0)
        self.search_k = search_k
        if self.enabled and (self.search_k is None or self.search_k < 1):
            raise ValueError("enabled VectorRetriever requires a positive search_k")
        if self.enabled and self.store is not None:
            store_build_id = str(self.store.build_id)
            repository_build_id = str(getattr(repository, "build_id", ""))
            if store_build_id != repository_build_id:
                raise ValueError("vector store and SQLite repository use different builds")
            assert self.adapter is not None
            _validate_adapter_binding(self.store, self.adapter, self.instruction_mode)

    @classmethod
    def disabled(cls, repository: Any) -> "VectorRetriever":
        """Construct the explicit P1-preserving disabled fallback."""

        return cls(repository, enabled=False)

    @classmethod
    def open(
        cls,
        repository: Any,
        *,
        manifest_path: str,
        adapter: EmbeddingAdapter,
        instruction_mode: str | None = None,
        search_k: int | None = None,
        evidence_limit: int = 1,
        mount_context: Any | None = None,
    ) -> "VectorRetriever":
        """Open a vector index only after its manifest has been validated."""

        manifest_file = Path(manifest_path).resolve()
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid vector manifest {manifest_file}: {exc}") from exc
        backend = str(manifest.get("backend") or "")
        if backend == "numpy_overlay_mmap_sidecar":
            store = OverlayNumpyVectorStore.open(manifest_file, mount_context=mount_context)
        elif backend == "numpy_mmap_sidecar":
            store = NumpyVectorStore.open(manifest_file)
        elif backend == "qdrant_flat_payload":
            store = FlatQdrantVectorStore.open(manifest_file)
        else:
            store = VectorStore.open(manifest_file)
        selected_mode = instruction_mode or str(
            store.manifest.get("query_instruction_mode") or "plain"
        )
        try:
            return cls(
                repository,
                store=store,
                adapter=adapter,
                enabled=True,
                instruction_mode=selected_mode,
                search_k=search_k,
                evidence_limit=evidence_limit,
            )
        except Exception:
            store.close()
            raise

    def retrieve(self, request: SearchRequest | str, **kwargs: Any) -> tuple[Candidate, ...]:
        post_filter_entity_types = self._pop_post_filter_flag(kwargs)
        request = coerce_request(request, **kwargs)
        return self._retrieve(
            request,
            post_filter_entity_types=post_filter_entity_types,
        )

    def retrieve_with_timings(
        self,
        request: SearchRequest | str,
        *,
        timing_sink: MutableMapping[str, float],
        **kwargs: Any,
    ) -> tuple[Candidate, ...]:
        """Retrieve while exposing the two internal vector stages.

        The sink is deliberately caller-owned and contains only elapsed
        milliseconds.  It is used by the P2.4 diagnostic path; ordinary
        retrieval keeps the historical call shape and pays no timing cost.
        """

        post_filter_entity_types = self._pop_post_filter_flag(kwargs)
        request = coerce_request(request, **kwargs)
        return self._retrieve(
            request,
            timing_sink=timing_sink,
            post_filter_entity_types=post_filter_entity_types,
        )

    @staticmethod
    def _pop_post_filter_flag(kwargs: MutableMapping[str, Any]) -> bool:
        value = kwargs.pop("post_filter_entity_types", False)
        if type(value) is not bool:
            raise TypeError("post_filter_entity_types must be boolean")
        return value

    def _retrieve(
        self,
        request: SearchRequest,
        *,
        timing_sink: MutableMapping[str, float] | None = None,
        post_filter_entity_types: bool = False,
    ) -> tuple[Candidate, ...]:
        if not self.enabled:
            return ()
        assert self.store is not None
        assert self.adapter is not None
        assert self.search_k is not None
        started = time.perf_counter() if timing_sink is not None else 0.0
        encoded = self.adapter.encode_with_fallback(
            [request.normalized_query, *request.semantic_queries],
            is_query=True,
            instruction_mode=self.instruction_mode,
        )
        if timing_sink is not None:
            timing_sink["embedding"] = max(0.0, (time.perf_counter() - started) * 1000.0)
            started = time.perf_counter()
        batches = []
        for vector in encoded.vectors:
            batches.append(self.store.search(
                vector,
                limit=self.search_k,
                # Location repair alone retains its historical type deferral;
                # all explicit scope/condition IDs are applied before Top-K.
                entity_types=() if post_filter_entity_types else request.entity_types,
                content_scope=request.content_scope,
                stat_context=request.stat_context,
                public_only=bool(getattr(self.repository, "public_only", False)),
                **({"allowed_entity_ids": request.allowed_entity_ids} if request.allowed_entity_ids is not None else {}),
            ))
        if timing_sink is not None:
            timing_sink["store_search"] = max(0.0, (time.perf_counter() - started) * 1000.0)
        if len(batches) == 1:
            return self._candidates(request, batches[0], post_filter_entity_types=post_filter_entity_types)
        ranked: dict[str, tuple[float, Candidate]] = {}
        for query_index, hits in enumerate(batches):
            for rank, candidate in enumerate(self._candidates(request, hits, post_filter_entity_types=post_filter_entity_types), 1):
                score = (1 if query_index == 0 else 0.75) / (10 + rank)
                previous = ranked.get(candidate.entity_id)
                if previous is None or score > previous[0]:
                    ranked[candidate.entity_id] = (score, candidate)
        ordered = sorted(ranked.values(), key=lambda pair: (-pair[0], pair[1].entity_id))[:request.limit]
        return tuple(
            replace(candidate, diagnostics={**candidate.diagnostics, 'vector_rank': rank})
            for rank, (_, candidate) in enumerate(ordered, 1)
        )

    def _candidates(
        self,
        request: SearchRequest,
        hits: tuple[VectorHit, ...],
        *,
        post_filter_entity_types: bool = False,
    ) -> tuple[Candidate, ...]:
        best: dict[str, tuple[float, str, str, Mapping[str, Any], int]] = {}
        record_request = (
            replace(request, entity_types=())
            if post_filter_entity_types
            else request
        )
        for hit_rank, hit in enumerate(hits, 1):
            raw_records = hit.payload.get("entity_records")
            if raw_records is None:
                # P2.1's flat payload backend stores one entity record per
                # point.  Normalize it to the legacy nested shape here so the
                # entity-level retriever remains backend-neutral.
                records = (hit.payload,)
            else:
                records = raw_records
            if not isinstance(records, (list, tuple)):
                continue
            for raw_record in records:
                if not isinstance(raw_record, Mapping) or not _record_matches(
                    raw_record,
                    record_request,
                ):
                    continue
                if (
                    post_filter_entity_types
                    and request.entity_types
                    and str(raw_record.get("entity_type") or "")
                    not in request.entity_types
                ):
                    continue
                entity_id = str(raw_record["entity_id"])
                evidence_id = hit.evidence_id or hit.chunk_id
                candidate = (
                    hit.score,
                    hit.chunk_id,
                    evidence_id,
                    raw_record,
                    hit_rank,
                )
                previous = best.get(entity_id)
                if previous is None or (-hit.score, hit.chunk_id, entity_id) < (
                    -previous[0],
                    previous[1],
                    entity_id,
                ):
                    best[entity_id] = candidate

        # ``search_k`` is the semantic candidate budget.  The request limit
        # is the display/per-channel budget used by the ordinary P1 caller,
        # but a Hybrid repair must be able to inspect the complete semantic
        # Top-K before RRF/admission narrows it to the final Top20.  The
        # service therefore raises the vector request limit to ``search_k``
        # for that path; direct VectorRetriever callers retain their normal
        # request-limit behavior.
        ranked = tuple(
            sorted(
                best,
                key=lambda entity_id: (-best[entity_id][0], entity_id),
            )[: request.limit]
        )
        candidates: list[Candidate] = []
        for entity_id in ranked:
            score, chunk_id, evidence_id, record, vector_rank = best[entity_id]
            evidence_ids = (evidence_id,) if evidence_id else ()
            evidence_ids = evidence_ids[: self.evidence_limit]
            candidates.append(
                Candidate(
                    entity_id=entity_id,
                    channel=self.channel,
                    matched_fields=("semantic",),
                    raw_score=score,
                    evidence_ids=evidence_ids,
                    build_id=str(self.store.build_id),  # type: ignore[union-attr]
                    reasons=(f"语义向量命中 chunk={chunk_id}; cosine={score:.6f}",),
                    diagnostics={
                        "query": request.normalized_query,
                        "query_instruction_mode": self.instruction_mode,
                        "entity_type": str(record.get("entity_type") or "unknown"),
                        "is_dlc": record.get("is_dlc"),
                        "vector_score": score,
                        "vector_rank": vector_rank,
                        "vector_chunk_rank": vector_rank,
                        "vector_top_k": self.search_k,
                        "vector_hits_returned": len(hits),
                        "vector_entity_type_filter": (
                            "post_filter" if post_filter_entity_types else "pre_filter"
                        ),
                        "vector_requested_entity_types": request.entity_types,
                        "vector_collection": self.store.collection_name,  # type: ignore[union-attr]
                        "vector_manifest_path": str(self.store.manifest_path),  # type: ignore[union-attr]
                        "evidence_count": len(evidence_ids),
                    },
                )
            )
        return tuple(candidates)


__all__ = ["VectorRetriever"]

"""Optional local Qdrant storage for the P2 vector retrieval channel.

The vector index is a rebuildable projection of the validated SQLite build and
the frozen P2 embedding cache.  This module deliberately imports
``qdrant-client`` only when a vector index is opened or built, so the P1
runtime remains usable when vector retrieval is disabled or its optional
dependency is not installed.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import threading
from types import MappingProxyType
import uuid
from typing import Any

from elden_rag.domain.embedding import (
    EmbeddingCacheBinding,
    EmbeddingCandidate,
    EmbeddingProtocol,
    normalize_rows,
)
from elden_rag.domain.search_scope import allowed_stat_contexts, content_scope_allows
from elden_rag.domain.vector import VectorHit, VectorQueryStore
from elden_rag.storage.repository import ReadOnlyRepository


_ROOT = Path(__file__).resolve().parents[3]
_VECTOR_MANIFEST_VERSION = "p2-vector-index-v2"
_PAYLOAD_FIELDS = (
    "chunk_id",
    "evidence_id",
    "entity_records",
    "has_entity_links",
    "publicly_releasable",
)


class VectorStoreError(RuntimeError):
    """Base error for optional vector index operations."""


class VectorDependencyError(VectorStoreError):
    """Raised when the optional Qdrant client is not installed."""


class VectorStoreIntegrityError(VectorStoreError):
    """Raised when an index does not match its immutable manifest."""


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_sequence(values: Sequence[str]) -> str:
    return _sha256_text(_canonical(list(values)))


def _sha256_json_sequence(values: Sequence[Mapping[str, Any]]) -> str:
    # Preserve the exact canonical array bytes without materializing a second
    # full copy of the sidecar as a JSON string and then UTF-8 bytes.
    digest = hashlib.sha256(b"[")
    for index, value in enumerate(values):
        if index:
            digest.update(b",")
        digest.update(_canonical(value).encode("utf-8"))
    digest.update(b"]")
    return digest.hexdigest()


def _sha256_vectors(vectors: Any) -> str:
    digest = hashlib.sha256()
    # Keep integrity validation without copying the complete mmap into bytes.
    # C-contiguous slices feed hashlib directly via memoryview without extra copies.
    for start in range(0, len(vectors), 1024):
        block = vectors[start : start + 1024]
        digest.update(memoryview(block) if block.flags.c_contiguous else block.tobytes(order="C"))
    return digest.hexdigest()


def _verify_canonical_sidecar(
    sidecar_bytes: bytes,
    *,
    build_id: str,
    chunk_ids_sha256: str,
    point_ids_sha256: str,
    payload_sha256: str,
) -> bool:
    """Fast-path SHA-256 verification for canonically written sidecar.json files.

    Because SHA-256 is collision-resistant, matching all three raw UTF-8 array
    slices together with exact canonical envelope bytes cryptographically proves
    every byte of the file without re-serializing tens of thousands of dicts.
    Returns False for any non-canonical formatting or mismatch so callers fall
    back to canonical re-serialization and standard error reporting.
    """

    raw = sidecar_bytes.rstrip(b"\r\n")
    prefix = b'{"build_id":' + _canonical(build_id).encode("utf-8") + b',"chunk_ids":'
    suffix = b',"schema_version":1}'
    if not raw.startswith(prefix) or not raw.endswith(suffix):
        return False
    body = raw[len(prefix) : len(raw) - len(suffix)]
    payload_marker = b',"payloads":'
    point_marker = b',"point_ids":'
    payload_idx = body.find(payload_marker)
    if payload_idx <= 0:
        return False
    point_idx = body.find(point_marker, payload_idx + len(payload_marker))
    if point_idx <= payload_idx:
        return False
    chunk_slice = body[:payload_idx]
    payload_slice = body[payload_idx + len(payload_marker) : point_idx]
    point_slice = body[point_idx + len(point_marker) :]
    if not (
        chunk_slice.startswith(b"[")
        and chunk_slice.endswith(b"]")
        and payload_slice.startswith(b"[")
        and payload_slice.endswith(b"]")
        and point_slice.startswith(b"[")
        and point_slice.endswith(b"]")
    ):
        return False
    return (
        hashlib.sha256(chunk_slice).hexdigest() == chunk_ids_sha256
        and hashlib.sha256(point_slice).hexdigest() == point_ids_sha256
        and hashlib.sha256(payload_slice).hexdigest() == payload_sha256
    )


def _write_json_atomic(path: Path, value: Any) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(_canonical(value) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, path)


def _load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise VectorStoreIntegrityError(f"invalid vector manifest {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise VectorStoreIntegrityError(f"vector manifest must be an object: {path}")
    return value


def _require_qdrant() -> tuple[Any, Any]:
    try:
        from qdrant_client import QdrantClient, models
    except ImportError as exc:  # pragma: no cover - depends on optional environment
        raise VectorDependencyError(
            "P2 vector retrieval requires qdrant-client; install the optional vector dependency group"
        ) from exc
    return QdrantClient, models


def _slug(value: str) -> str:
    return "".join(character if character.isalnum() else "_" for character in value)


def collection_name(
    *,
    build_id: str,
    chunk_schema_sha256: str,
    candidate: EmbeddingCandidate,
) -> str:
    """Return a deterministic collection identity containing every data version."""

    return (
        "elden_rag__build_"
        f"{_slug(build_id)}__chunk_{chunk_schema_sha256[:16]}__model_"
        f"{_slug(candidate.candidate_id)}__rev_{candidate.revision[:16]}__metric_dot"
    )


def point_id(*, build_id: str, chunk_id: str) -> str:
    """Map a stable chunk identity to the UUID format accepted by Qdrant."""

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"elden-rag:{build_id}:{chunk_id}"))


@dataclass(frozen=True, slots=True)
class VectorBuildResult:
    """Published paths and manifest for one local vector index."""

    build_id: str
    qdrant_path: Path
    manifest_path: Path
    collection_name: str
    point_count: int
    dimension: int
    manifest: Mapping[str, Any]


def _content_scopes(is_dlc: Any) -> list[str]:
    if is_dlc is True or is_dlc == 1:
        return ["dlc"]
    if is_dlc is False or is_dlc == 0:
        return ["base"]
    return []


def _entity_record(
    entity_id: str,
    entity: Mapping[str, Any],
    stats_by_entity: Mapping[str, Iterable[str]],
) -> dict[str, Any]:
    entity_type = str(entity.get("entity_type") or "")
    if not entity_type:
        raise VectorStoreIntegrityError(f"entity has no entity_type: {entity_id}")
    contexts = sorted(
        {
            str(context)
            for context in stats_by_entity.get(entity_id, ())
            if str(context)
        }
    )
    record: dict[str, Any] = {
        "entity_id": entity_id,
        "entity_type": entity_type,
        "content_scopes": _content_scopes(entity.get("is_dlc")),
        "stat_contexts": contexts,
    }
    if entity.get("is_dlc") is not None:
        record["is_dlc"] = bool(entity["is_dlc"])
    return record


def _payload_for_chunk(
    chunk: Mapping[str, Any],
    *,
    entities: Mapping[str, Mapping[str, Any]],
    stats_by_entity: Mapping[str, Iterable[str]],
) -> dict[str, Any]:
    chunk_id = str(chunk.get("chunk_id") or "")
    evidence_id = str(chunk.get("evidence_id") or "")
    if not chunk_id or not evidence_id:
        raise VectorStoreIntegrityError("every vector point needs chunk_id and evidence_id")
    entity_ids = tuple(sorted({str(value) for value in chunk.get("entity_ids") or () if str(value)}))
    records: list[dict[str, Any]] = []
    for entity_id in entity_ids:
        entity = entities.get(entity_id)
        if entity is None:
            raise VectorStoreIntegrityError(
                f"chunk {chunk_id} references an entity absent from SQLite: {entity_id}"
            )
        records.append(_entity_record(entity_id, entity, stats_by_entity))
    return {
        "chunk_id": chunk_id,
        "evidence_id": evidence_id,
        "entity_records": records,
        "has_entity_links": bool(records),
        "publicly_releasable": bool(chunk.get("publicly_releasable", False)),
    }


def _collection_dimension(info: Any) -> int | None:
    try:
        vectors = info.config.params.vectors
    except AttributeError:
        return None
    if isinstance(vectors, Mapping):
        if len(vectors) != 1:
            return None
        vectors = next(iter(vectors.values()))
    value = getattr(vectors, "size", None)
    return int(value) if value is not None else None


def _collection_distance(info: Any) -> str | None:
    try:
        vectors = info.config.params.vectors
    except AttributeError:
        return None
    if isinstance(vectors, Mapping):
        if len(vectors) != 1:
            return None
        vectors = next(iter(vectors.values()))
    value = getattr(vectors, "distance", None)
    return str(getattr(value, "value", value)).casefold() if value is not None else None


def _collection_fingerprints(client: Any, collection: str) -> dict[str, str]:
    """Recompute manifest hashes from every stored point in chunk order."""

    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - the vector test/runtime profile includes numpy
        raise VectorDependencyError("vector integrity verification requires numpy") from exc

    points: list[Any] = []
    offset: Any = None
    while True:
        batch, next_offset = client.scroll(
            collection_name=collection,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        points.extend(batch)
        if next_offset is None:
            break
        if next_offset == offset:
            raise VectorStoreIntegrityError("vector collection scroll did not advance")
        offset = next_offset

    def stored_chunk_id(point: Any) -> str:
        payload = point.payload if isinstance(point.payload, Mapping) else {}
        return str(payload.get("chunk_id") or "")

    points.sort(key=stored_chunk_id)
    chunk_ids = tuple(stored_chunk_id(point) for point in points)
    if any(not value for value in chunk_ids) or len(set(chunk_ids)) != len(chunk_ids):
        raise VectorStoreIntegrityError("vector collection has missing or duplicate chunk IDs")
    point_ids = tuple(str(point.id) for point in points)
    payloads = tuple(dict(point.payload or {}) for point in points)
    vectors: list[Any] = []
    for point in points:
        vector = point.vector
        if isinstance(vector, Mapping):
            if len(vector) != 1:
                raise VectorStoreIntegrityError("vector collection has unexpected named vectors")
            vector = next(iter(vector.values()))
        if vector is None:
            raise VectorStoreIntegrityError("vector collection point has no vector")
        vectors.append(vector)
    matrix = np.asarray(vectors, dtype=np.float32)
    return {
        "chunk_ids_sha256": _sha256_sequence(chunk_ids),
        "point_ids_sha256": _sha256_sequence(point_ids),
        "payload_sha256": _sha256_json_sequence(payloads),
        "vectors_sha256": _sha256_vectors(matrix),
    }


class VectorIndexBuilder:
    """Build a deterministic local Qdrant collection from cached vectors."""

    def __init__(
        self,
        *,
        qdrant_path: Path | str,
        manifest_path: Path | str,
        plan_id: str,
        build_id: str,
        chunk_schema_sha256: str,
        candidate: EmbeddingCandidate,
        protocol: EmbeddingProtocol,
        query_instruction_mode: str,
        vector_top_k: int,
        database_sha256: str | None = None,
        plan_sha256: str | None = None,
        selection: Mapping[str, Any] | None = None,
        embedding_cache_manifest_sha256: str | None = None,
        batch_size: int = 256,
    ) -> None:
        if not plan_id or not build_id:
            raise ValueError("plan_id and build_id must not be empty")
        if len(chunk_schema_sha256) != 64:
            raise ValueError("chunk_schema_sha256 must be a SHA-256 hex digest")
        if query_instruction_mode not in protocol.query_instruction_modes:
            raise ValueError("query instruction mode is not registered in the protocol")
        if vector_top_k < 1 or vector_top_k > 10000:
            raise ValueError("vector_top_k must be between 1 and 10000")
        if batch_size < 1 or batch_size > 10000:
            raise ValueError("batch_size must be between 1 and 10000")
        self.qdrant_path = Path(qdrant_path).resolve()
        self.manifest_path = Path(manifest_path).resolve()
        if not self.qdrant_path.is_relative_to(self.manifest_path.parent.resolve()):
            raise ValueError("qdrant_path must stay within the vector manifest directory")
        self.plan_id = plan_id
        self.build_id = build_id
        self.chunk_schema_sha256 = chunk_schema_sha256
        self.candidate = candidate
        self.protocol = protocol
        self.query_instruction_mode = query_instruction_mode
        self.vector_top_k = vector_top_k
        self.database_sha256 = database_sha256
        self.plan_sha256 = plan_sha256
        self.selection = dict(selection or {})
        self.embedding_cache_manifest_sha256 = embedding_cache_manifest_sha256
        self.batch_size = batch_size
        self.collection_name = collection_name(
            build_id=build_id,
            chunk_schema_sha256=chunk_schema_sha256,
            candidate=candidate,
        )

    def build(
        self,
        chunks: Sequence[Mapping[str, Any]],
        vectors: Any,
        *,
        entities: Mapping[str, Mapping[str, Any]],
        stats_by_entity: Mapping[str, Iterable[str]] | None = None,
    ) -> VectorBuildResult:
        """Write all chunks in chunk-id order and publish the manifest last."""

        if not chunks:
            raise VectorStoreIntegrityError("cannot build a vector index from no chunks")
        ordered_chunks = tuple(chunks)
        chunk_ids = tuple(str(chunk.get("chunk_id") or "") for chunk in ordered_chunks)
        if any(not value for value in chunk_ids):
            raise VectorStoreIntegrityError("every chunk must have a chunk_id")
        if chunk_ids != tuple(sorted(chunk_ids)) or len(set(chunk_ids)) != len(chunk_ids):
            raise VectorStoreIntegrityError("chunks must be unique and sorted by chunk_id")

        values = normalize_vectors(
            vectors,
            expected_dimension=self.candidate.embedding_dimension,
        )
        if values.shape != (len(ordered_chunks), self.candidate.embedding_dimension):
            raise VectorStoreIntegrityError("vector count does not match chunk count")

        stats = stats_by_entity or {}
        payloads = tuple(
            _payload_for_chunk(chunk, entities=entities, stats_by_entity=stats)
            for chunk in ordered_chunks
        )
        point_ids = tuple(
            point_id(build_id=self.build_id, chunk_id=chunk_id) for chunk_id in chunk_ids
        )
        manifest = self._manifest(
            chunk_ids=chunk_ids,
            point_ids=point_ids,
            payloads=payloads,
            vectors=values,
        )

        QdrantClient, models = _require_qdrant()
        self.qdrant_path.mkdir(parents=True, exist_ok=True)
        client = QdrantClient(path=str(self.qdrant_path))
        try:
            existing_names = {
                str(item.name) for item in client.get_collections().collections
            }
            if self.collection_name not in existing_names:
                client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=models.VectorParams(
                        size=self.candidate.embedding_dimension,
                        # All vectors are L2-normalized by the fixed P2
                        # protocol.  Dot product is therefore cosine while
                        # avoiding Qdrant Local's second normalization pass.
                        distance=models.Distance.DOT,
                    ),
                )
            else:
                info = client.get_collection(self.collection_name)
                if _collection_dimension(info) != self.candidate.embedding_dimension:
                    raise VectorStoreIntegrityError(
                        f"collection dimension mismatch: {self.collection_name}"
                    )
                if _collection_distance(info) not in {"dot", "distance.dot"}:
                    raise VectorStoreIntegrityError(
                        f"collection distance mismatch: {self.collection_name}"
                    )

            client.upload_collection(
                collection_name=self.collection_name,
                vectors=values,
                payload=payloads,
                ids=point_ids,
                batch_size=self.batch_size,
                parallel=1,
                wait=True,
            )
            count = int(client.count(collection_name=self.collection_name, exact=True).count)
            if count != len(ordered_chunks):
                raise VectorStoreIntegrityError(
                    f"collection point count mismatch: {count} != {len(ordered_chunks)}"
                )
        finally:
            client.close()

        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(self.manifest_path, manifest)
        return VectorBuildResult(
            build_id=self.build_id,
            qdrant_path=self.qdrant_path,
            manifest_path=self.manifest_path,
            collection_name=self.collection_name,
            point_count=len(chunk_ids),
            dimension=self.candidate.embedding_dimension,
            manifest=manifest,
        )

    def _manifest(
        self,
        *,
        chunk_ids: Sequence[str],
        point_ids: Sequence[str],
        payloads: Sequence[Mapping[str, Any]],
        vectors: Any,
    ) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "manifest_version": _VECTOR_MANIFEST_VERSION,
            "task": "P2-T3",
            "plan_id": self.plan_id,
            "build_id": self.build_id,
            "database_sha256": self.database_sha256,
            "chunk_schema_sha256": self.chunk_schema_sha256,
            "candidate": self.candidate.as_dict(),
            "protocol": self.protocol.as_dict(),
            "query_instruction_mode": self.query_instruction_mode,
            "vector_top_k": self.vector_top_k,
            "distance": "Dot",
            "similarity": "cosine_via_l2_normalized_dot",
            "vectors_normalized": True,
            "dimension": self.candidate.embedding_dimension,
            "collection_name": self.collection_name,
            "paths": {
                "qdrant": self.qdrant_path.relative_to(
                    self.manifest_path.parent.resolve()
                ).as_posix()
            },
            "point_count": len(chunk_ids),
            "chunk_ids_sha256": _sha256_sequence(tuple(chunk_ids)),
            "point_ids_sha256": _sha256_sequence(tuple(point_ids)),
            "payload_sha256": _sha256_json_sequence(payloads),
            "vectors_sha256": _sha256_vectors(vectors),
            "payload_fields": list(_PAYLOAD_FIELDS),
            "batch_size": self.batch_size,
            "plan_sha256": self.plan_sha256,
            "selection": self.selection,
            "embedding_cache_manifest_sha256": self.embedding_cache_manifest_sha256,
        }


class VectorStore:
    """Read-only query facade over one manifest-bound local collection."""

    def __init__(
        self,
        *,
        qdrant_path: Path,
        manifest_path: Path,
        manifest: Mapping[str, Any],
        client: Any,
    ) -> None:
        self.qdrant_path = qdrant_path
        self.manifest_path = manifest_path
        self.manifest = dict(manifest)
        self.client = client
        self.collection_name = str(manifest["collection_name"])
        self.dimension = int(manifest["dimension"])

    @classmethod
    def open(
        cls,
        manifest_path: Path | str,
    ) -> "VectorStore":
        manifest_path = Path(manifest_path).resolve()
        manifest = _load_json(manifest_path)
        required = (
            "manifest_version",
            "build_id",
            "collection_name",
            "dimension",
            "point_count",
            "paths",
            "candidate",
            "protocol",
            "query_instruction_mode",
            "chunk_ids_sha256",
            "point_ids_sha256",
            "payload_sha256",
            "vectors_sha256",
        )
        if any(key not in manifest for key in required):
            raise VectorStoreIntegrityError("vector manifest is missing required fields")
        if manifest.get("schema_version") != 1 or manifest.get("manifest_version") != _VECTOR_MANIFEST_VERSION:
            raise VectorStoreIntegrityError("unsupported vector manifest version")
        paths = manifest["paths"]
        if not isinstance(paths, Mapping) or not isinstance(paths.get("qdrant"), str):
            raise VectorStoreIntegrityError("vector manifest has no qdrant path")
        build_root = manifest_path.parent.resolve()
        qdrant_path = (build_root / str(paths["qdrant"])).resolve()
        if not qdrant_path.is_relative_to(build_root):
            raise VectorStoreIntegrityError("vector qdrant path escapes the build directory")
        QdrantClient, _ = _require_qdrant()
        if not qdrant_path.is_dir():
            raise VectorStoreIntegrityError(f"vector qdrant path does not exist: {qdrant_path}")
        client = QdrantClient(path=str(qdrant_path))
        try:
            names = {str(item.name) for item in client.get_collections().collections}
            collection = str(manifest["collection_name"])
            if collection not in names:
                raise VectorStoreIntegrityError(f"vector collection does not exist: {collection}")
            info = client.get_collection(collection)
            if _collection_dimension(info) != int(manifest["dimension"]):
                raise VectorStoreIntegrityError("vector manifest and collection dimensions differ")
            if _collection_distance(info) not in {"dot", "distance.dot"}:
                raise VectorStoreIntegrityError("vector collection is not dot distance")
            count = int(client.count(collection_name=collection, exact=True).count)
            if count != int(manifest["point_count"]):
                raise VectorStoreIntegrityError(
                    f"vector manifest point count differs from collection: {count} != {manifest['point_count']}"
                )
            actual_hashes = _collection_fingerprints(client, collection)
            mismatches = [
                name
                for name, actual in actual_hashes.items()
                if actual != str(manifest.get(name) or "")
            ]
            if mismatches:
                raise VectorStoreIntegrityError(
                    "vector collection content differs from manifest: "
                    + ", ".join(mismatches)
                )
        except Exception:
            client.close()
            raise
        return cls(
            qdrant_path=qdrant_path,
            manifest_path=manifest_path,
            manifest=manifest,
            client=client,
        )

    @property
    def build_id(self) -> str:
        return str(self.manifest["build_id"])

    def close(self) -> None:
        client = getattr(self, "client", None)
        if client is not None:
            client.close()
            self.client = None

    def __enter__(self) -> "VectorStore":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def search(
        self,
        query_vector: Any,
        *,
        limit: int,
        entity_types: Sequence[str] = (),
        allowed_entity_ids: frozenset[str] | None = None,
        content_scope: str = "all",
        stat_context: str = "any",
        public_only: bool = False,
    ) -> tuple[VectorHit, ...]:
        if limit < 1 or limit > 10000:
            raise ValueError("limit must be between 1 and 10000")
        if allowed_entity_ids is not None and not allowed_entity_ids:
            return ()
        values = normalize_vectors(query_vector, expected_dimension=self.dimension)
        if values.shape != (1, self.dimension):
            raise ValueError("query vector must contain exactly one vector")
        _, models = _require_qdrant()
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=values[0].tolist(),
            query_filter=self._query_filter(
                models,
                entity_types=entity_types,
                content_scope=content_scope,
                stat_context=stat_context,
                public_only=public_only,
                allowed_entity_ids=allowed_entity_ids,
            ),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        points = getattr(response, "points", response)
        hits: list[VectorHit] = []
        for point in points:
            payload = getattr(point, "payload", None) or {}
            hits.append(
                VectorHit(
                    point_id=str(getattr(point, "id", "")),
                    score=float(getattr(point, "score", 0.0)),
                    payload=payload,
                )
            )
        return tuple(
            sorted(
                hits,
                key=lambda hit: (-hit.score, hit.chunk_id, hit.point_id),
            )
        )

    @staticmethod
    def _match_condition(models: Any, key: str, values: Sequence[str]) -> Any:
        ordered = tuple(sorted({str(value) for value in values if str(value)}))
        if not ordered:
            raise ValueError("match condition needs at least one value")
        match = (
            models.MatchValue(value=ordered[0])
            if len(ordered) == 1
            else models.MatchAny(any=list(ordered))
        )
        return models.FieldCondition(key=key, match=match)

    @classmethod
    def _query_filter(
        cls,
        models: Any,
        *,
        entity_types: Sequence[str],
        content_scope: str,
        stat_context: str,
        public_only: bool,
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> Any:
        must = [
            models.FieldCondition(
                key="has_entity_links",
                match=models.MatchValue(value=True),
            )
        ]
        if public_only:
            must.append(
                models.FieldCondition(
                    key="publicly_releasable",
                    match=models.MatchValue(value=True),
                )
            )
        entity_must: list[Any] = []
        if allowed_entity_ids is not None:
            entity_must.append(cls._match_condition(models, "entity_id", sorted(allowed_entity_ids)))
        if entity_types:
            entity_must.append(
                cls._match_condition(models, "entity_type", tuple(entity_types))
            )
        if content_scope not in {"all", "base", "dlc"}:
            raise ValueError("content_scope must be all, base, or dlc")
        if content_scope != "all":
            entity_must.append(
                cls._match_condition(models, "content_scopes", (content_scope,))
            )
        if stat_context not in {"any", "default_pve", "shared", "pve", "pvp"}:
            raise ValueError("unsupported stat_context")
        if stat_context != "any":
            entity_must.append(
                cls._match_condition(
                    models,
                    "stat_contexts",
                    tuple(sorted(allowed_stat_contexts(stat_context))),
                )
            )
        if entity_must:
            must.append(
                models.NestedCondition(
                    nested=models.Nested(
                        key="entity_records",
                        filter=models.Filter(must=entity_must),
                    )
                )
            )
        return models.Filter(must=must)


_NUMPY_MANIFEST_VERSION = "p2_1-numpy-mmap-v1"
_NUMPY_P22_MANIFEST_VERSION = "p2_2-numpy-mmap-index-v1"
_NUMPY_P22_FILTER_INDEX_VERSION = "p2_2-filter-index-v1"


def _require_numpy() -> Any:
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - the dev/vector profile includes numpy
        raise VectorDependencyError("NumPy vector retrieval requires numpy") from exc
    return np


def normalize_vectors(vectors: Any, *, expected_dimension: int | None = None) -> Any:
    return normalize_rows(_require_numpy(), vectors, expected_dimension=expected_dimension)


def _write_matrix_atomic(path: Path, values: Any) -> None:
    np = _require_numpy()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    with temporary.open("wb") as handle:
        np.save(handle, values, allow_pickle=False)
    os.replace(temporary, path)


def _numpy_point_id(*, build_id: str, chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"elden-rag:numpy:{build_id}:{chunk_id}"))


def _numpy_record_matches(
    record: Mapping[str, Any],
    *,
    entity_types: Sequence[str],
    content_scope: str,
    stat_context: str,
) -> bool:
    entity_type = str(record.get("entity_type") or "")
    if entity_types and entity_type not in {str(value) for value in entity_types}:
        return False
    if not content_scope_allows(record.get("is_dlc"), content_scope):
        return False
    if stat_context != "any":
        contexts = {str(value) for value in record.get("stat_contexts") or ()}
        if not contexts & allowed_stat_contexts(stat_context):
            return False
    return bool(record.get("entity_id"))


@dataclass(frozen=True, slots=True)
class NumpyVectorBuildResult:
    """Published NumPy mmap paths and manifest."""

    build_id: str
    vectors_path: Path
    sidecar_path: Path
    manifest_path: Path
    point_count: int
    dimension: int
    manifest: Mapping[str, Any]

    @property
    def numpy_path(self) -> Path:
        return self.vectors_path


class NumpyVectorIndexBuilder:
    """Build the P2.1 NumPy mmap backend from the same chunk/vector universe."""

    def __init__(
        self,
        *,
        vectors_path: Path | str,
        sidecar_path: Path | str,
        manifest_path: Path | str,
        plan_id: str,
        build_id: str,
        chunk_schema_sha256: str,
        candidate: EmbeddingCandidate,
        protocol: EmbeddingProtocol,
        query_instruction_mode: str,
        vector_top_k: int,
        database_sha256: str | None = None,
        plan_sha256: str | None = None,
        selection: Mapping[str, Any] | None = None,
        embedding_cache_manifest_sha256: str | None = None,
        manifest_version: str = _NUMPY_MANIFEST_VERSION,
        task: str = "P2.1-T3",
        filter_index_version: str | None = None,
    ) -> None:
        if not plan_id or not build_id:
            raise ValueError("plan_id and build_id must not be empty")
        if len(chunk_schema_sha256) != 64:
            raise ValueError("chunk_schema_sha256 must be a SHA-256 hex digest")
        if query_instruction_mode not in protocol.query_instruction_modes:
            raise ValueError("query instruction mode is not registered in the protocol")
        if vector_top_k < 1 or vector_top_k > 10000:
            raise ValueError("vector_top_k must be between 1 and 10000")
        self.vectors_path = Path(vectors_path).resolve()
        self.sidecar_path = Path(sidecar_path).resolve()
        self.manifest_path = Path(manifest_path).resolve()
        root = self.manifest_path.parent.resolve()
        for path in (self.vectors_path, self.sidecar_path):
            if not path.is_relative_to(root):
                raise ValueError("NumPy vector files must stay within the manifest directory")
        self.plan_id = plan_id
        self.build_id = build_id
        self.chunk_schema_sha256 = chunk_schema_sha256
        self.candidate = candidate
        self.protocol = protocol
        self.query_instruction_mode = query_instruction_mode
        self.vector_top_k = vector_top_k
        self.database_sha256 = database_sha256
        self.plan_sha256 = plan_sha256
        self.selection = dict(selection or {})
        self.embedding_cache_manifest_sha256 = embedding_cache_manifest_sha256
        if manifest_version not in {_NUMPY_MANIFEST_VERSION, _NUMPY_P22_MANIFEST_VERSION}:
            raise ValueError("unsupported NumPy manifest version")
        self.manifest_version = manifest_version
        self.task = str(task)
        self.filter_index_version = filter_index_version

    def build(
        self,
        chunks: Sequence[Mapping[str, Any]],
        vectors: Any,
        *,
        entities: Mapping[str, Mapping[str, Any]],
        stats_by_entity: Mapping[str, Iterable[str]] | None = None,
    ) -> NumpyVectorBuildResult:
        if not chunks:
            raise VectorStoreIntegrityError("cannot build a vector index from no chunks")
        ordered_chunks = tuple(chunks)
        chunk_ids = tuple(str(chunk.get("chunk_id") or "") for chunk in ordered_chunks)
        if any(not value for value in chunk_ids):
            raise VectorStoreIntegrityError("every chunk must have a chunk_id")
        if chunk_ids != tuple(sorted(chunk_ids)) or len(set(chunk_ids)) != len(chunk_ids):
            raise VectorStoreIntegrityError("chunks must be unique and sorted by chunk_id")
        values = normalize_vectors(vectors, expected_dimension=self.candidate.embedding_dimension)
        if values.shape != (len(ordered_chunks), self.candidate.embedding_dimension):
            raise VectorStoreIntegrityError("vector count does not match chunk count")
        payloads = tuple(
            _payload_for_chunk(
                chunk,
                entities=entities,
                stats_by_entity=stats_by_entity or {},
            )
            for chunk in ordered_chunks
        )
        for payload in payloads:
            if "text" in payload or "source_refs" in payload:
                raise VectorStoreIntegrityError("NumPy sidecar must not contain text or source references")
        point_ids = tuple(
            _numpy_point_id(build_id=self.build_id, chunk_id=chunk_id)
            for chunk_id in chunk_ids
        )
        manifest = {
            "schema_version": 1,
            "manifest_version": self.manifest_version,
            "task": self.task,
            "backend": "numpy_mmap_sidecar",
            "plan_id": self.plan_id,
            "build_id": self.build_id,
            "database_sha256": self.database_sha256,
            "chunk_schema_sha256": self.chunk_schema_sha256,
            "candidate": self.candidate.as_dict(),
            "protocol": self.protocol.as_dict(),
            "query_instruction_mode": self.query_instruction_mode,
            "vector_top_k": self.vector_top_k,
            "distance": "Dot",
            "similarity": "cosine_via_l2_normalized_dot",
            "vectors_normalized": True,
            "dimension": self.candidate.embedding_dimension,
            "point_count": len(chunk_ids),
            "paths": {
                "vectors": self.vectors_path.relative_to(self.manifest_path.parent).as_posix(),
                "sidecar": self.sidecar_path.relative_to(self.manifest_path.parent).as_posix(),
            },
            "chunk_ids_sha256": _sha256_sequence(chunk_ids),
            "point_ids_sha256": _sha256_sequence(point_ids),
            "payload_sha256": _sha256_json_sequence(payloads),
            "vectors_sha256": _sha256_vectors(values),
            "payload_fields": list(_PAYLOAD_FIELDS),
            "sidecar_policy": "metadata_only_no_text_no_source_refs",
            "plan_sha256": self.plan_sha256,
            "selection": self.selection,
            "embedding_cache_manifest_sha256": self.embedding_cache_manifest_sha256,
        }
        if self.manifest_version == _NUMPY_P22_MANIFEST_VERSION:
            manifest["filter_index"] = {
                "version": self.filter_index_version or _NUMPY_P22_FILTER_INDEX_VERSION,
                "row_count": len(chunk_ids),
                "source_payload_sha256": manifest["payload_sha256"],
            }
        _write_matrix_atomic(self.vectors_path, values)
        _write_json_atomic(
            self.sidecar_path,
            {
                "schema_version": 1,
                "build_id": self.build_id,
                "chunk_ids": list(chunk_ids),
                "point_ids": list(point_ids),
                "payloads": list(payloads),
            },
        )
        _write_json_atomic(self.manifest_path, manifest)
        return NumpyVectorBuildResult(
            build_id=self.build_id,
            vectors_path=self.vectors_path,
            sidecar_path=self.sidecar_path,
            manifest_path=self.manifest_path,
            point_count=len(chunk_ids),
            dimension=self.candidate.embedding_dimension,
            manifest=manifest,
        )


class P22NumpyVectorIndexBuilder(NumpyVectorIndexBuilder):
    """Build the versioned P2.2 NumPy sidecar without rewriting P2.1 files."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            **kwargs,
            manifest_version=_NUMPY_P22_MANIFEST_VERSION,
            task="P2.2-T3",
            filter_index_version=_NUMPY_P22_FILTER_INDEX_VERSION,
        )


# Both spellings are kept for small offline scripts that use the component's
# protocol version as the class prefix.
NumpyP22VectorIndexBuilder = P22NumpyVectorIndexBuilder


class _NumpyFilterIndex:
    """Immutable row indexes for the P2.2 NumPy metadata filters."""

    def __init__(self, payloads: Sequence[Mapping[str, Any]]) -> None:
        np = _require_numpy()
        all_rows = np.arange(len(payloads), dtype=np.int64)
        self._all = all_rows
        self._public = self._build_payload_index(
            payloads,
            lambda payload: bool(payload.get("publicly_releasable", False)),
        )
        # Dimension indexes must preserve the fact that type/scope/context
        # filters belong to the same entity record.  Independent unions would
        # incorrectly combine a DLC weapon record with a base-game PvP record
        # from one multi-entity chunk.
        self._record_index = self._build_record_composite_index(payloads)
        # Keep unscoped queries on the compact type/scope/context index.
        unrestricted: dict[tuple[str, str, str], set[int]] = defaultdict(set)
        for (_, entity_type, scope, context), rows in self._record_index.items():
            unrestricted[(entity_type, scope, context)].update(rows.tolist())
        self._unrestricted_record_index = MappingProxyType({
            key: np.asarray(sorted(rows), dtype=np.int64)
            for key, rows in unrestricted.items()
        })

    @staticmethod
    def _build_payload_index(
        payloads: Sequence[Mapping[str, Any]],
        value_for_payload: Any,
    ) -> Any:
        np = _require_numpy()
        values: dict[str, list[int]] = {"true": [], "false": []}
        for index, payload in enumerate(payloads):
            values["true" if value_for_payload(payload) else "false"].append(index)
        return {
            key: np.asarray(value, dtype=np.int64)
            for key, value in values.items()
        }

    @staticmethod
    def _build_record_composite_index(
        payloads: Sequence[Mapping[str, Any]],
    ) -> Mapping[tuple[str, str, str, str], Any]:
        np = _require_numpy()
        values: dict[tuple[str, str, str, str], set[int]] = defaultdict(set)
        for index, payload in enumerate(payloads):
            records = payload.get("entity_records") or ()
            if not isinstance(records, (list, tuple)):
                continue
            for record in records:
                if not isinstance(record, Mapping) or not record.get("entity_id"):
                    continue
                entity_type = str(record.get("entity_type") or "")
                is_dlc = record.get("is_dlc")
                scope = (
                    "dlc"
                    if bool(is_dlc)
                    else ("base" if is_dlc is not None else "unknown")
                )
                contexts = tuple(str(value) for value in record.get("stat_contexts") or ())
                # ``any`` is a structural query context and accepts a record
                # regardless of whether a numeric stat context was attached.
                effective_contexts = contexts or ("__any__",)
                for context in effective_contexts:
                    values[(str(record["entity_id"]), entity_type, scope, context)].add(index)
        return MappingProxyType({
            key: np.asarray(sorted(indexes), dtype=np.int64)
            for key, indexes in values.items()
        })

    def select(
        self,
        *,
        entity_types: Sequence[str],
        content_scope: str,
        stat_context: str,
        public_only: bool,
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> Any:
        np = _require_numpy()
        eligible = self._all
        if public_only:
            eligible = np.intersect1d(eligible, self._public["true"], assume_unique=True)
        requested_types = {str(value) for value in entity_types}
        requested_scopes = (
            {"base"}
            if content_scope == "base"
            else ({"dlc"} if content_scope == "dlc" else {"base", "dlc", "unknown"})
        )
        requested_contexts = (
            None
            if stat_context == "any"
            else {str(value) for value in allowed_stat_contexts(stat_context)}
        )
        matching: list[Any] = []
        records = self._unrestricted_record_index if allowed_entity_ids is None else self._record_index
        for key, rows in records.items():
            entity_type, scope, context = key[-3:]
            if allowed_entity_ids is not None and key[0] not in allowed_entity_ids:
                continue
            if requested_types and entity_type not in requested_types:
                continue
            if scope not in requested_scopes:
                continue
            if requested_contexts is not None and context not in requested_contexts:
                continue
            matching.append(rows)
        if not matching:
            return np.empty(0, dtype=np.int64)
        record_eligible = np.unique(np.concatenate(matching))
        return np.intersect1d(eligible, record_eligible, assume_unique=True)


def _numpy_filtered_scores(vectors: Any, query: Any, eligible: Any) -> Any:
    """Score only the sorted, unique rows selected by _NumpyFilterIndex."""
    count = len(eligible)
    if count == len(vectors):
        return vectors @ query

    def row_index(rows: Any) -> Any:
        start, stop = int(rows[0]), int(rows[-1]) + 1
        return slice(start, stop) if stop - start == len(rows) else rows

    # Fold the remainder into the last block to avoid a separate single-row
    # dot product. At 512 float32 dimensions even that gather is under 512 KiB.
    block_rows = 128
    blocks = count // block_rows
    index = row_index(eligible)
    if isinstance(index, slice) or blocks < 2:
        return vectors[index] @ query
    scores = _require_numpy().empty(count, dtype=query.dtype)
    for block in range(blocks):
        start = block * block_rows
        stop = count if block == blocks - 1 else start + block_rows
        scores[start:stop] = vectors[row_index(eligible[start:stop])] @ query
    return scores


class _SharedVectorBuffer:
    """Thread-safe reference-counted holder for an immutable read-only vector array.

    Allows OverlayNumpyVectorStore to share an already-verified read-only base vector
    mmap with NumpyVectorStore without mutating or closing the base store, supporting
    arbitrary close orders cleanly.
    """

    def __init__(self, vectors: Any) -> None:
        self._lock = threading.Lock()
        self._vectors = vectors
        self._refcount = 1

    def acquire(self) -> Any:
        with self._lock:
            if self._vectors is None or self._refcount <= 0:
                raise VectorStoreIntegrityError("shared vector buffer is already closed")
            self._refcount += 1
            return self._vectors

    def release(self) -> None:
        with self._lock:
            if self._refcount > 0:
                self._refcount -= 1
                if self._refcount == 0:
                    self._vectors = None


def _verify_npy_vectors_stream_sha256(
    vectors_path: Path,
    *,
    expected_shape: tuple[int, int],
    expected_sha256: str,
) -> None:
    """Verify .npy float32 C-contiguous shape, finiteness and payload SHA-256 using a 1 MiB buffer (0 mmap growth)."""
    np = _require_numpy()
    from numpy.lib import format as npy_format

    with vectors_path.open("rb") as fh:
        version = npy_format.read_magic(fh)
        if version == (1, 0):
            shape, fortran_order, dtype = npy_format.read_array_header_1_0(fh)
        elif version == (2, 0):
            shape, fortran_order, dtype = npy_format.read_array_header_2_0(fh)
        else:
            shape, fortran_order, dtype = npy_format._read_array_header(fh, version)
        if dtype != np.dtype(np.float32) or fortran_order or tuple(shape) != expected_shape:
            raise VectorStoreIntegrityError("NumPy vectors do not match manifest shape, order or dtype")
        expected_bytes = int(expected_shape[0]) * int(expected_shape[1]) * 4
        digest = hashlib.sha256()
        total = 0
        # 1 MiB is divisible by 4 bytes so every block aligns to float32 elements
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            total += len(chunk)
            if len(chunk) % 4 == 0:
                if not np.isfinite(np.frombuffer(chunk, dtype=dtype)).all():
                    raise VectorStoreIntegrityError("NumPy vectors contain non-finite values")
            digest.update(chunk)
        if total != expected_bytes:
            raise VectorStoreIntegrityError("NumPy vectors byte length differs from manifest")
        if digest.hexdigest() != expected_sha256:
            raise VectorStoreIntegrityError("NumPy vectors differ from manifest")


class NumpyVectorStore:
    """Read-only mmap query facade with manifest-bound metadata sidecar."""

    def __init__(
        self,
        *,
        vectors_path: Path,
        sidecar_path: Path,
        manifest_path: Path,
        manifest: Mapping[str, Any],
        vectors: Any,
        chunk_ids: Sequence[str],
        point_ids: Sequence[str],
        payloads: Sequence[Mapping[str, Any]],
        _copy_payloads: bool = True,
    ) -> None:
        self.vectors_path = vectors_path
        self.sidecar_path = sidecar_path
        self.manifest_path = manifest_path
        self.manifest = dict(manifest)
        self.vectors = vectors
        self._vector_buffer: _SharedVectorBuffer | None = _SharedVectorBuffer(vectors)
        self.chunk_ids = tuple(str(value) for value in chunk_ids)
        self.point_ids = tuple(str(value) for value in point_ids)
        self.payloads = tuple(dict(value) for value in payloads) if _copy_payloads else tuple(payloads)
        self.dimension = int(manifest["dimension"])
        self.collection_name = "numpy_mmap_sidecar"
        self._filter_index_lock = threading.Lock()
        self._filter_index_cache: _NumpyFilterIndex | None = None

    def acquire_shared_vectors(self) -> tuple[_SharedVectorBuffer, Any]:
        """Acquire a ref-counted read-only handle to this store's immutable vector matrix."""
        buf = self._vector_buffer
        if buf is None or self.vectors is None:
            raise VectorStoreIntegrityError("NumpyVectorStore is closed")
        return buf, buf.acquire()

    @property
    def _filter_index(self) -> _NumpyFilterIndex:
        index = self._filter_index_cache
        if index is None:
            with self._filter_index_lock:
                index = self._filter_index_cache
                if index is None:
                    index = _NumpyFilterIndex(self.payloads)
                    self._filter_index_cache = index
        return index

    @classmethod
    def open(cls, manifest_path: Path | str) -> "NumpyVectorStore":
        from elden_rag.storage.overlay import file_identity

        np = _require_numpy()
        path = Path(manifest_path).resolve()
        manifest_identity = file_identity(path) if path.is_file() else None
        manifest = _load_json(path)
        required = (
            "manifest_version", "backend", "build_id", "dimension", "point_count",
            "paths", "candidate", "protocol", "query_instruction_mode",
            "chunk_ids_sha256", "point_ids_sha256", "payload_sha256", "vectors_sha256",
        )
        if any(key not in manifest for key in required):
            raise VectorStoreIntegrityError("NumPy vector manifest is missing required fields")
        if manifest.get("schema_version") != 1 or manifest.get("manifest_version") not in {
            _NUMPY_MANIFEST_VERSION,
            _NUMPY_P22_MANIFEST_VERSION,
        }:
            raise VectorStoreIntegrityError("unsupported NumPy vector manifest version")
        if manifest.get("manifest_version") == _NUMPY_P22_MANIFEST_VERSION:
            filter_index = manifest.get("filter_index")
            if not isinstance(filter_index, Mapping):
                raise VectorStoreIntegrityError("P2.2 NumPy manifest has no filter index binding")
            if (
                filter_index.get("row_count") != manifest.get("point_count")
                or filter_index.get("source_payload_sha256") != manifest.get("payload_sha256")
                or not str(filter_index.get("version") or "").startswith("p2_2-")
            ):
                raise VectorStoreIntegrityError("P2.2 NumPy filter index binding is invalid")
        if manifest.get("backend") != "numpy_mmap_sidecar":
            raise VectorStoreIntegrityError("NumPy vector manifest backend mismatch")
        paths = manifest["paths"]
        if not isinstance(paths, Mapping) or not all(isinstance(paths.get(key), str) for key in ("vectors", "sidecar")):
            raise VectorStoreIntegrityError("NumPy vector manifest has invalid paths")
        root = path.parent.resolve()
        vectors_path = (root / str(paths["vectors"])).resolve()
        sidecar_path = (root / str(paths["sidecar"])).resolve()
        if not vectors_path.is_relative_to(root) or not sidecar_path.is_relative_to(root):
            raise VectorStoreIntegrityError("NumPy vector path escapes the build directory")
        if not vectors_path.is_file() or not sidecar_path.is_file():
            raise VectorStoreIntegrityError("NumPy vector files do not exist")
        vector_identity = file_identity(vectors_path)
        try:
            vectors = np.load(vectors_path, mmap_mode="r", allow_pickle=False)
            sidecar_bytes = sidecar_path.read_bytes()
            sidecar = json.loads(sidecar_bytes.decode("utf-8"))
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            raise VectorStoreIntegrityError(f"invalid NumPy vector files: {exc}") from exc
        if vectors.dtype != np.float32 or vectors.shape != (int(manifest["point_count"]), int(manifest["dimension"])):
            raise VectorStoreIntegrityError("NumPy vectors do not match manifest shape or dtype")
        # Bound the temporary boolean array and fuse the SHA-256 pass into one
        # sequential scan of the mmap before enabling retrieval.
        vectors_digest = hashlib.sha256()
        for start in range(0, len(vectors), 1024):
            block = vectors[start : start + 1024]
            if not np.isfinite(block).all():
                raise VectorStoreIntegrityError("NumPy vectors contain non-finite values")
            vectors_digest.update(
                memoryview(block) if block.flags.c_contiguous else block.tobytes(order="C")
            )
        if not isinstance(sidecar, Mapping) or sidecar.get("build_id") != manifest.get("build_id"):
            raise VectorStoreIntegrityError("NumPy sidecar build ID mismatch")
        chunk_ids = tuple(str(value) for value in sidecar.get("chunk_ids") or ())
        point_ids = tuple(str(value) for value in sidecar.get("point_ids") or ())
        payloads_raw = sidecar.get("payloads")
        if not isinstance(payloads_raw, list):
            raise VectorStoreIntegrityError("NumPy sidecar payloads are missing")
        payloads = tuple(value for value in payloads_raw if isinstance(value, Mapping))
        if len(chunk_ids) != len(payloads) or len(point_ids) != len(payloads) or len(payloads) != vectors.shape[0]:
            raise VectorStoreIntegrityError("NumPy sidecar length does not match vectors")
        if chunk_ids != tuple(sorted(chunk_ids)) or len(set(chunk_ids)) != len(chunk_ids):
            raise VectorStoreIntegrityError("NumPy sidecar chunk IDs are not unique and sorted")
        if not _verify_canonical_sidecar(
            sidecar_bytes,
            build_id=str(manifest["build_id"]),
            chunk_ids_sha256=str(manifest["chunk_ids_sha256"]),
            point_ids_sha256=str(manifest["point_ids_sha256"]),
            payload_sha256=str(manifest["payload_sha256"]),
        ):
            if _sha256_sequence(chunk_ids) != str(manifest["chunk_ids_sha256"]):
                raise VectorStoreIntegrityError("NumPy chunk IDs differ from manifest")
            if _sha256_sequence(point_ids) != str(manifest["point_ids_sha256"]):
                raise VectorStoreIntegrityError("NumPy point IDs differ from manifest")
            if _sha256_json_sequence(payloads) != str(manifest["payload_sha256"]):
                raise VectorStoreIntegrityError("NumPy payload sidecar differs from manifest")
        if vectors_digest.hexdigest() != str(manifest["vectors_sha256"]):
            raise VectorStoreIntegrityError("NumPy vectors differ from manifest")
        if file_identity(path) != manifest_identity or file_identity(vectors_path) != vector_identity:
            raise VectorStoreIntegrityError("NumPy files changed during verification")
        store = cls(
            vectors_path=vectors_path,
            sidecar_path=sidecar_path,
            manifest_path=path,
            manifest=manifest,
            vectors=vectors,
            chunk_ids=chunk_ids,
            point_ids=point_ids,
            payloads=payloads,
            _copy_payloads=False,
        )
        store.verified_file_identities = (manifest_identity, vector_identity)
        store.verified_sidecar_sha256 = hashlib.sha256(sidecar_bytes).hexdigest()
        return store

    @property
    def build_id(self) -> str:
        return str(self.manifest["build_id"])

    def close(self) -> None:
        self.vectors = None
        buf = getattr(self, "_vector_buffer", None)
        if buf is not None:
            buf.release()
            self._vector_buffer = None

    def __enter__(self) -> "NumpyVectorStore":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def search(
        self,
        query_vector: Any,
        *,
        limit: int,
        entity_types: Sequence[str] = (),
        allowed_entity_ids: frozenset[str] | None = None,
        content_scope: str = "all",
        stat_context: str = "any",
        public_only: bool = False,
    ) -> tuple[VectorHit, ...]:
        if limit < 1 or limit > 10000:
            raise ValueError("limit must be between 1 and 10000")
        if content_scope not in {"all", "base", "dlc"}:
            raise ValueError("content_scope must be all, base, or dlc")
        if stat_context not in {"any", "default_pve", "shared", "pve", "pvp"}:
            raise ValueError("unsupported stat_context")
        if allowed_entity_ids is not None and not allowed_entity_ids:
            return ()
        values = normalize_vectors(query_vector, expected_dimension=self.dimension)
        if values.shape != (1, self.dimension):
            raise ValueError("query vector must contain exactly one vector")
        if self.vectors is None:
            raise ValueError("NumPy vector store is closed")
        eligible = self._filter_index.select(
            entity_types=entity_types,
            content_scope=content_scope,
            stat_context=stat_context,
            public_only=public_only,
            allowed_entity_ids=allowed_entity_ids,
        )
        if not len(eligible):
            return ()
        np = _require_numpy()
        scores = _numpy_filtered_scores(self.vectors, values[0], eligible)
        if len(scores) > limit:
            cutoff = np.partition(scores, -limit)[-limit]
            # Include every boundary tie before the stable ID tie-breaker.
            positions = np.flatnonzero(scores >= cutoff)
        else:
            positions = range(len(scores))
        ranked = sorted(
            ((int(eligible[index]), scores[index]) for index in positions),
            key=lambda item: (-float(item[1]), self.chunk_ids[item[0]], self.point_ids[item[0]]),
        )[:limit]
        return tuple(
            VectorHit(
                point_id=self.point_ids[index],
                score=float(score),
                payload=self.payloads[index],
            )
            for index, score in ranked
        )


_FLAT_MANIFEST_VERSION = "p2_1-qdrant-flat-v1"
_FLAT_PAYLOAD_FIELDS = (
    "chunk_id",
    "evidence_id",
    "entity_id",
    "entity_type",
    "content_scopes",
    "stat_contexts",
    "is_dlc",
    "has_entity_links",
    "publicly_releasable",
)


def flat_point_id(*, build_id: str, chunk_id: str, entity_id: str) -> str:
    """Map a chunk/entity pair to a stable point ID without touching old P2."""

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"elden-rag:flat:{build_id}:{chunk_id}:{entity_id}"))


def _flat_collection_name(
    *,
    build_id: str,
    chunk_schema_sha256: str,
    candidate: EmbeddingCandidate,
) -> str:
    return (
        "elden_rag_flat__build_"
        f"{_slug(build_id)}__chunk_{chunk_schema_sha256[:16]}__model_"
        f"{_slug(candidate.candidate_id)}__rev_{candidate.revision[:16]}__metric_dot"
    )


def _flat_payloads(
    chunks: Sequence[Mapping[str, Any]],
    *,
    entities: Mapping[str, Mapping[str, Any]],
    stats_by_entity: Mapping[str, Iterable[str]],
) -> tuple[tuple[str, str, dict[str, Any]], ...]:
    values: list[tuple[str, str, dict[str, Any]]] = []
    for chunk in chunks:
        base = _payload_for_chunk(
            chunk,
            entities=entities,
            stats_by_entity=stats_by_entity,
        )
        for record in base["entity_records"]:
            if not isinstance(record, Mapping):
                raise VectorStoreIntegrityError("invalid entity record in flat vector payload")
            entity_id = str(record.get("entity_id") or "")
            if not entity_id:
                continue
            payload = {
                "chunk_id": base["chunk_id"],
                "evidence_id": base["evidence_id"],
                "entity_id": entity_id,
                "entity_type": str(record.get("entity_type") or ""),
                "content_scopes": list(record.get("content_scopes") or ()),
                "stat_contexts": list(record.get("stat_contexts") or ()),
                "has_entity_links": True,
                "publicly_releasable": bool(base["publicly_releasable"]),
            }
            if record.get("is_dlc") is not None:
                payload["is_dlc"] = bool(record["is_dlc"])
            values.append((str(base["chunk_id"]), entity_id, payload))
    values.sort(key=lambda item: (item[0], item[1]))
    return tuple(values)


@dataclass(frozen=True, slots=True)
class FlatQdrantBuildResult:
    """Published flat-payload Qdrant paths and manifest."""

    build_id: str
    qdrant_path: Path
    manifest_path: Path
    collection_name: str
    point_count: int
    dimension: int
    manifest: Mapping[str, Any]


class FlatQdrantIndexBuilder:
    """Build a new flat-payload collection; the nested P2 collection is untouched."""

    def __init__(
        self,
        *,
        qdrant_path: Path | str,
        manifest_path: Path | str,
        plan_id: str,
        build_id: str,
        chunk_schema_sha256: str,
        candidate: EmbeddingCandidate,
        protocol: EmbeddingProtocol,
        query_instruction_mode: str,
        vector_top_k: int,
        database_sha256: str | None = None,
        plan_sha256: str | None = None,
        selection: Mapping[str, Any] | None = None,
        embedding_cache_manifest_sha256: str | None = None,
        batch_size: int = 256,
    ) -> None:
        if not plan_id or not build_id:
            raise ValueError("plan_id and build_id must not be empty")
        if len(chunk_schema_sha256) != 64:
            raise ValueError("chunk_schema_sha256 must be a SHA-256 hex digest")
        if query_instruction_mode not in protocol.query_instruction_modes:
            raise ValueError("query instruction mode is not registered in the protocol")
        if vector_top_k < 1 or vector_top_k > 10000:
            raise ValueError("vector_top_k must be between 1 and 10000")
        if batch_size < 1 or batch_size > 10000:
            raise ValueError("batch_size must be between 1 and 10000")
        self.qdrant_path = Path(qdrant_path).resolve()
        self.manifest_path = Path(manifest_path).resolve()
        if not self.qdrant_path.is_relative_to(self.manifest_path.parent.resolve()):
            raise ValueError("qdrant_path must stay within the vector manifest directory")
        self.plan_id = plan_id
        self.build_id = build_id
        self.chunk_schema_sha256 = chunk_schema_sha256
        self.candidate = candidate
        self.protocol = protocol
        self.query_instruction_mode = query_instruction_mode
        self.vector_top_k = vector_top_k
        self.database_sha256 = database_sha256
        self.plan_sha256 = plan_sha256
        self.selection = dict(selection or {})
        self.embedding_cache_manifest_sha256 = embedding_cache_manifest_sha256
        self.batch_size = batch_size
        self.collection_name = _flat_collection_name(
            build_id=build_id,
            chunk_schema_sha256=chunk_schema_sha256,
            candidate=candidate,
        )

    def build(
        self,
        chunks: Sequence[Mapping[str, Any]],
        vectors: Any,
        *,
        entities: Mapping[str, Mapping[str, Any]],
        stats_by_entity: Mapping[str, Iterable[str]] | None = None,
    ) -> FlatQdrantBuildResult:
        if not chunks:
            raise VectorStoreIntegrityError("cannot build a vector index from no chunks")
        ordered_chunks = tuple(chunks)
        chunk_ids = tuple(str(chunk.get("chunk_id") or "") for chunk in ordered_chunks)
        if any(not value for value in chunk_ids):
            raise VectorStoreIntegrityError("every chunk must have a chunk_id")
        if chunk_ids != tuple(sorted(chunk_ids)) or len(set(chunk_ids)) != len(chunk_ids):
            raise VectorStoreIntegrityError("chunks must be unique and sorted by chunk_id")
        values = normalize_vectors(vectors, expected_dimension=self.candidate.embedding_dimension)
        if values.shape != (len(ordered_chunks), self.candidate.embedding_dimension):
            raise VectorStoreIntegrityError("vector count does not match chunk count")
        by_chunk = {chunk_id: index for index, chunk_id in enumerate(chunk_ids)}
        flat = _flat_payloads(
            ordered_chunks,
            entities=entities,
            stats_by_entity=stats_by_entity or {},
        )
        point_ids = tuple(
            flat_point_id(build_id=self.build_id, chunk_id=chunk_id, entity_id=entity_id)
            for chunk_id, entity_id, _ in flat
        )
        flat_vectors = values[[by_chunk[chunk_id] for chunk_id, _, _ in flat]]
        flat_chunk_ids = tuple(chunk_id for chunk_id, _, _ in flat)
        payloads = tuple(payload for _, _, payload in flat)
        manifest = {
            "schema_version": 1,
            "manifest_version": _FLAT_MANIFEST_VERSION,
            "task": "P2.1-T3",
            "backend": "qdrant_flat_payload",
            "plan_id": self.plan_id,
            "build_id": self.build_id,
            "database_sha256": self.database_sha256,
            "chunk_schema_sha256": self.chunk_schema_sha256,
            "candidate": self.candidate.as_dict(),
            "protocol": self.protocol.as_dict(),
            "query_instruction_mode": self.query_instruction_mode,
            "vector_top_k": self.vector_top_k,
            "distance": "Dot",
            "similarity": "cosine_via_l2_normalized_dot",
            "vectors_normalized": True,
            "dimension": self.candidate.embedding_dimension,
            "chunk_count": len(chunk_ids),
            "point_count": len(point_ids),
            "collection_name": self.collection_name,
            "paths": {
                "qdrant": self.qdrant_path.relative_to(self.manifest_path.parent).as_posix(),
            },
            "chunk_ids_sha256": _sha256_sequence(flat_chunk_ids),
            "point_ids_sha256": _sha256_sequence(point_ids),
            "payload_sha256": _sha256_json_sequence(payloads),
            "vectors_sha256": _sha256_vectors(flat_vectors),
            "payload_fields": list(_FLAT_PAYLOAD_FIELDS),
            "payload_policy": "flat_metadata_only_no_text_no_source_refs",
            "plan_sha256": self.plan_sha256,
            "selection": self.selection,
            "embedding_cache_manifest_sha256": self.embedding_cache_manifest_sha256,
        }
        QdrantClient, models = _require_qdrant()
        self.qdrant_path.mkdir(parents=True, exist_ok=True)
        client = QdrantClient(path=str(self.qdrant_path))
        try:
            existing_names = {str(item.name) for item in client.get_collections().collections}
            if self.collection_name not in existing_names:
                client.create_collection(
                    collection_name=self.collection_name,
                    vectors_config=models.VectorParams(
                        size=self.candidate.embedding_dimension,
                        distance=models.Distance.DOT,
                    ),
                )
            else:
                info = client.get_collection(self.collection_name)
                if _collection_dimension(info) != self.candidate.embedding_dimension:
                    raise VectorStoreIntegrityError("flat collection dimension mismatch")
                if _collection_distance(info) not in {"dot", "distance.dot"}:
                    raise VectorStoreIntegrityError("flat collection distance mismatch")
            if point_ids:
                client.upload_collection(
                    collection_name=self.collection_name,
                    vectors=flat_vectors,
                    payload=list(payloads),
                    ids=list(point_ids),
                    batch_size=self.batch_size,
                    parallel=1,
                    wait=True,
                )
            count = int(client.count(collection_name=self.collection_name, exact=True).count)
            if count != len(point_ids):
                raise VectorStoreIntegrityError(
                    f"flat collection point count mismatch: {count} != {len(point_ids)}"
                )
        finally:
            client.close()
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(self.manifest_path, manifest)
        return FlatQdrantBuildResult(
            build_id=self.build_id,
            qdrant_path=self.qdrant_path,
            manifest_path=self.manifest_path,
            collection_name=self.collection_name,
            point_count=len(point_ids),
            dimension=self.candidate.embedding_dimension,
            manifest=manifest,
        )


def _flat_collection_fingerprints(client: Any, collection: str) -> dict[str, str]:
    np = _require_numpy()
    points: list[Any] = []
    offset: Any = None
    while True:
        batch, next_offset = client.scroll(
            collection_name=collection,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        points.extend(batch)
        if next_offset is None:
            break
        if next_offset == offset:
            raise VectorStoreIntegrityError("flat collection scroll did not advance")
        offset = next_offset
    points.sort(
        key=lambda point: (
            str((point.payload or {}).get("chunk_id") or ""),
            str((point.payload or {}).get("entity_id") or ""),
            str(point.id),
        )
    )
    chunk_ids = tuple(str((point.payload or {}).get("chunk_id") or "") for point in points)
    if any(not value for value in chunk_ids):
        raise VectorStoreIntegrityError("flat collection has a missing chunk ID")
    point_ids = tuple(str(point.id) for point in points)
    payloads = tuple(dict(point.payload or {}) for point in points)
    vectors: list[Any] = []
    for point in points:
        vector = point.vector
        if isinstance(vector, Mapping):
            if len(vector) != 1:
                raise VectorStoreIntegrityError("flat collection has unexpected named vectors")
            vector = next(iter(vector.values()))
        if vector is None:
            raise VectorStoreIntegrityError("flat collection point has no vector")
        vectors.append(vector)
    matrix = np.asarray(vectors, dtype=np.float32)
    return {
        "chunk_ids_sha256": _sha256_sequence(chunk_ids),
        "point_ids_sha256": _sha256_sequence(point_ids),
        "payload_sha256": _sha256_json_sequence(payloads),
        "vectors_sha256": _sha256_vectors(matrix),
    }


class FlatQdrantVectorStore:
    """Read-only facade for one flat-payload Qdrant collection."""

    def __init__(
        self,
        *,
        qdrant_path: Path,
        manifest_path: Path,
        manifest: Mapping[str, Any],
        client: Any,
    ) -> None:
        self.qdrant_path = qdrant_path
        self.manifest_path = manifest_path
        self.manifest = dict(manifest)
        self.client = client
        self.collection_name = str(manifest["collection_name"])
        self.dimension = int(manifest["dimension"])

    @classmethod
    def open(cls, manifest_path: Path | str) -> "FlatQdrantVectorStore":
        path = Path(manifest_path).resolve()
        manifest = _load_json(path)
        required = (
            "manifest_version", "backend", "build_id", "collection_name", "dimension",
            "point_count", "paths", "candidate", "protocol", "query_instruction_mode",
            "chunk_ids_sha256", "point_ids_sha256", "payload_sha256", "vectors_sha256",
        )
        if any(key not in manifest for key in required):
            raise VectorStoreIntegrityError("flat vector manifest is missing required fields")
        if manifest.get("schema_version") != 1 or manifest.get("manifest_version") != _FLAT_MANIFEST_VERSION:
            raise VectorStoreIntegrityError("unsupported flat vector manifest version")
        if manifest.get("backend") != "qdrant_flat_payload":
            raise VectorStoreIntegrityError("flat vector manifest backend mismatch")
        paths = manifest["paths"]
        if not isinstance(paths, Mapping) or not isinstance(paths.get("qdrant"), str):
            raise VectorStoreIntegrityError("flat vector manifest has no qdrant path")
        root = path.parent.resolve()
        qdrant_path = (root / str(paths["qdrant"])).resolve()
        if not qdrant_path.is_relative_to(root) or not qdrant_path.is_dir():
            raise VectorStoreIntegrityError("flat qdrant path escapes or does not exist")
        QdrantClient, _ = _require_qdrant()
        client = QdrantClient(path=str(qdrant_path))
        try:
            collection_name = str(manifest["collection_name"])
            names = {str(item.name) for item in client.get_collections().collections}
            if collection_name not in names:
                raise VectorStoreIntegrityError(f"flat vector collection does not exist: {collection_name}")
            info = client.get_collection(collection_name)
            if _collection_dimension(info) != int(manifest["dimension"]):
                raise VectorStoreIntegrityError("flat vector manifest and collection dimensions differ")
            if _collection_distance(info) not in {"dot", "distance.dot"}:
                raise VectorStoreIntegrityError("flat vector collection is not dot distance")
            count = int(client.count(collection_name=collection_name, exact=True).count)
            if count != int(manifest["point_count"]):
                raise VectorStoreIntegrityError("flat vector manifest point count differs from collection")
            actual = _flat_collection_fingerprints(client, collection_name)
            mismatches = [
                name for name, value in actual.items()
                if value != str(manifest.get(name) or "")
            ]
            if mismatches:
                raise VectorStoreIntegrityError(
                    "flat vector collection content differs from manifest: " + ", ".join(mismatches)
                )
        except Exception:
            client.close()
            raise
        return cls(
            qdrant_path=qdrant_path,
            manifest_path=path,
            manifest=manifest,
            client=client,
        )

    @property
    def build_id(self) -> str:
        return str(self.manifest["build_id"])

    def close(self) -> None:
        client = getattr(self, "client", None)
        if client is not None:
            client.close()
            self.client = None

    def __enter__(self) -> "FlatQdrantVectorStore":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    @staticmethod
    def _match_condition(models: Any, key: str, values: Sequence[str]) -> Any:
        ordered = tuple(sorted({str(value) for value in values if str(value)}))
        if not ordered:
            raise ValueError("match condition needs at least one value")
        match = models.MatchValue(value=ordered[0]) if len(ordered) == 1 else models.MatchAny(any=list(ordered))
        return models.FieldCondition(key=key, match=match)

    @classmethod
    def _query_filter(
        cls,
        models: Any,
        *,
        entity_types: Sequence[str],
        content_scope: str,
        stat_context: str,
        public_only: bool,
        allowed_entity_ids: frozenset[str] | None = None,
    ) -> Any:
        must: list[Any] = [
            models.FieldCondition(key="has_entity_links", match=models.MatchValue(value=True))
        ]
        if public_only:
            must.append(models.FieldCondition(key="publicly_releasable", match=models.MatchValue(value=True)))
        if allowed_entity_ids is not None:
            must.append(cls._match_condition(models, "entity_id", sorted(allowed_entity_ids)))
        if entity_types:
            must.append(cls._match_condition(models, "entity_type", entity_types))
        if content_scope not in {"all", "base", "dlc"}:
            raise ValueError("content_scope must be all, base, or dlc")
        if content_scope != "all":
            must.append(cls._match_condition(models, "content_scopes", (content_scope,)))
        if stat_context not in {"any", "default_pve", "shared", "pve", "pvp"}:
            raise ValueError("unsupported stat_context")
        if stat_context != "any":
            must.append(
                cls._match_condition(models, "stat_contexts", tuple(sorted(allowed_stat_contexts(stat_context))))
            )
        return models.Filter(must=must)

    def search(
        self,
        query_vector: Any,
        *,
        limit: int,
        entity_types: Sequence[str] = (),
        allowed_entity_ids: frozenset[str] | None = None,
        content_scope: str = "all",
        stat_context: str = "any",
        public_only: bool = False,
    ) -> tuple[VectorHit, ...]:
        if limit < 1 or limit > 10000:
            raise ValueError("limit must be between 1 and 10000")
        if allowed_entity_ids is not None and not allowed_entity_ids:
            return ()
        values = normalize_vectors(query_vector, expected_dimension=self.dimension)
        if values.shape != (1, self.dimension):
            raise ValueError("query vector must contain exactly one vector")
        _, models = _require_qdrant()
        response = self.client.query_points(
            collection_name=self.collection_name,
            query=values[0].tolist(),
            query_filter=self._query_filter(
                models,
                entity_types=entity_types,
                content_scope=content_scope,
                stat_context=stat_context,
                public_only=public_only,
                allowed_entity_ids=allowed_entity_ids,
            ),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
        points = getattr(response, "points", response)
        hits = tuple(
            VectorHit(
                point_id=str(getattr(point, "id", "")),
                score=float(getattr(point, "score", 0.0)),
                payload=getattr(point, "payload", None) or {},
            )
            for point in points
            if isinstance(getattr(point, "payload", None) or {}, Mapping)
        )
        return tuple(sorted(hits, key=lambda hit: (-hit.score, hit.chunk_id, hit.point_id)))


def _file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _publish_embedding_cache(
    root: Path, binding: EmbeddingCacheBinding, chunk_ids: Sequence[str], vectors: Any,
) -> None:
    records = binding.records(chunk_ids)
    values = binding.checked_vectors(_require_numpy(), vectors, len(chunk_ids), stored=False)
    _write_matrix_atomic(root / binding.vectors_filename, values)
    for filename, record in records.items():
        _write_json_atomic(root / filename, record)


def _read_embedding_cache(
    root: Path, binding: EmbeddingCacheBinding, chunk_ids: Sequence[str],
) -> Any:
    """An index build must fail if any frozen cache binding is missing or changed."""
    np = _require_numpy()
    try:
        for filename, expected in binding.records(chunk_ids).items():
            if json.loads((root / filename).read_text(encoding="utf-8")) != expected:
                raise ValueError(f"cache binding differs in {filename}")
        vectors = np.load(root / binding.vectors_filename, allow_pickle=False)
        return binding.checked_vectors(np, vectors, len(chunk_ids), stored=True)
    except (OSError, EOFError, ValueError, TypeError) as exc:
        raise VectorStoreIntegrityError(f"completed T2 embedding cache is missing or invalid: {root}") from exc


def build_p22_vector_index_from_repository(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    build_id: str,
    plan_path: Path | str = _ROOT / "evals" / "p2_2" / "experiment-plan.yaml",
    source_manifest_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
) -> NumpyVectorBuildResult:
    """Build the P2.2 NumPy sidecar from an integrity-checked prior projection.

    P2.2 keeps the P2.1 model, document projection, normalization and chunk
    universe unchanged.  Reusing those verified document vectors avoids a
    pointless re-encode while the new cache and index remain bound to the
    P2.2 plan/protocol and carry the P2.2 filter-index manifest.
    """

    output_root = Path(output_root).resolve()
    plan_path = Path(plan_path).resolve()
    plan = _load_json(plan_path)
    if plan.get("status") != "pre_registered_frozen":
        raise VectorStoreIntegrityError("P2.2 plan must remain pre_registered_frozen")
    baseline = plan.get("datasets", {}).get("p1_baseline", {})
    if build_id != str(baseline.get("build_id") or ""):
        raise VectorStoreIntegrityError("P2.2 index must use the frozen P1 build")

    candidates = tuple(
        value for value in plan.get("model_candidates", ()) if isinstance(value, Mapping)
    )
    if len(candidates) != 1:
        raise VectorStoreIntegrityError("P2.2 must register exactly one embedding candidate")
    candidate = EmbeddingCandidate.from_mapping(candidates[0])
    protocol = EmbeddingProtocol.from_mapping(plan["embedding_protocol"])
    chunk_schema = plan["datasets"]["chunk_schema"]
    chunk_schema_path = (_ROOT / str(chunk_schema["path"])).resolve()
    chunk_schema_sha256 = _file_sha256(chunk_schema_path)
    if chunk_schema_sha256 != str(chunk_schema["sha256"]):
        raise VectorStoreIntegrityError("chunk schema does not match the P2.2 plan")

    build_root = output_root / build_id
    source_path = Path(
        source_manifest_path
        or build_root / "p2_1" / "numpy_mmap_sidecar" / "vector-manifest.json"
    ).resolve()
    build_manifest_path = build_root / "build-manifest.json"
    if _file_sha256(build_manifest_path) != str(baseline.get("build_manifest_sha256")):
        raise VectorStoreIntegrityError("P1 build manifest differs from the P2.2 baseline")
    chunks_path = build_root / "chunks.jsonl"
    if _file_sha256(chunks_path) != str(baseline.get("chunks_sha256")):
        raise VectorStoreIntegrityError("P1 chunks differ from the P2.2 baseline")

    with ReadOnlyRepository.open_manifest(build_manifest_path) as repository:
        if repository.build_id != build_id:
            raise VectorStoreIntegrityError("repository build ID does not match P2.2")
        if str(repository.manifest.get("database_sha256") or "") != str(
            baseline.get("database_sha256") or ""
        ):
            raise VectorStoreIntegrityError("repository database differs from the P2.2 baseline")
        chunks = tuple(repository.iter_chunks())
        chunk_ids = tuple(str(chunk["chunk_id"]) for chunk in chunks)
        entities = {str(row["entity_id"]): row for row in repository.iter_entities()}
        stats_by_entity: dict[str, set[str]] = defaultdict(set)
        for row in repository.iter_stats():
            stats_by_entity[str(row["entity_id"])].add(str(row.get("context") or ""))

        with NumpyVectorStore.open(source_path) as source:
            if source.build_id != build_id or source.chunk_ids != chunk_ids:
                raise VectorStoreIntegrityError(
                    "source vector projection differs from the frozen P2.2 chunk universe"
                )
            source_candidate = EmbeddingCandidate.from_mapping(source.manifest["candidate"])
            if source_candidate != candidate:
                raise VectorStoreIntegrityError(
                    "source vector projection uses a different embedding candidate"
                )
            source_protocol = EmbeddingProtocol.from_mapping(source.manifest["protocol"])
            source_settings = source_protocol.as_dict()
            target_settings = protocol.as_dict()
            source_settings.pop("protocol_version", None)
            target_settings.pop("protocol_version", None)
            if source_settings != target_settings:
                raise VectorStoreIntegrityError(
                    "source vector projection uses different embedding settings"
                )
            instruction_mode = str(source.manifest.get("query_instruction_mode") or "")
            if instruction_mode not in protocol.query_instruction_modes:
                raise VectorStoreIntegrityError(
                    "source query instruction mode is not registered for P2.2"
                )

            cache_root = build_root / "p2_2" / "embedding-cache" / candidate.candidate_id
            binding = EmbeddingCacheBinding(
                plan_id=str(plan["plan_id"]),
                build_id=build_id,
                chunk_schema_sha256=chunk_schema_sha256,
                candidate=candidate,
                protocol=protocol,
            )
            _publish_embedding_cache(cache_root, binding, chunk_ids, source.vectors)
            target_manifest = Path(
                manifest_path
                or build_root / "p2_2" / "numpy_mmap_sidecar" / "vector-manifest.json"
            ).resolve()
            try:
                source_display = source_path.relative_to(_ROOT).as_posix()
            except ValueError:
                source_display = source_path.name
            result = P22NumpyVectorIndexBuilder(
                vectors_path=target_manifest.parent / "vectors.npy",
                sidecar_path=target_manifest.parent / "sidecar.json",
                manifest_path=target_manifest,
                plan_id=str(plan["plan_id"]),
                build_id=build_id,
                chunk_schema_sha256=chunk_schema_sha256,
                candidate=candidate,
                protocol=protocol,
                query_instruction_mode=instruction_mode,
                vector_top_k=int(plan["hybrid_protocol"]["vector_search_k"][0]),
                database_sha256=str(baseline["database_sha256"]),
                plan_sha256=_file_sha256(plan_path),
                selection={
                    "candidate_id": candidate.candidate_id,
                    "source": "verified_prior_numpy_projection",
                    "source_manifest": source_display,
                    "source_manifest_sha256": _file_sha256(source_path),
                    "source_vectors_sha256": str(source.manifest["vectors_sha256"]),
                },
                embedding_cache_manifest_sha256=_file_sha256(cache_root / binding.manifest_filename),
            ).build(
                chunks,
                source.vectors,
                entities=entities,
                stats_by_entity=stats_by_entity,
            )

    # Re-open the complete publication so every byte-level binding is checked
    # before the caller receives a usable manifest path.
    with NumpyVectorStore.open(result.manifest_path) as published:
        if published.build_id != build_id or len(published.chunk_ids) != result.point_count:
            raise VectorStoreIntegrityError("published P2.2 vector index failed verification")
    return result


def build_vector_index_from_repository(
    *,
    output_root: Path | str = Path("artifacts/rag"),
    build_id: str,
    plan_path: Path | str = _ROOT / "evals" / "p2" / "experiment-plan.yaml",
    benchmark_report_path: Path | str | None = None,
    qdrant_path: Path | str | None = None,
    manifest_path: Path | str | None = None,
    candidate_id: str | None = None,
) -> VectorBuildResult:
    """Build T3 from the already completed T2 report and document cache."""

    output_root = Path(output_root).resolve()
    plan_path = Path(plan_path).resolve()
    plan = _load_json(plan_path)
    if plan.get("status") != "pre_registered":
        raise VectorStoreIntegrityError("P2 plan must remain pre_registered")
    if build_id != str(plan.get("baseline", {}).get("build_id")):
        raise VectorStoreIntegrityError("T3 must use the frozen P1 build")
    benchmark_path = (
        Path(benchmark_report_path).resolve()
        if benchmark_report_path is not None
        else output_root / build_id / "reports" / "embedding-benchmark.json"
    )
    report = _load_json(benchmark_path)
    recommended = report.get("selection", {}).get("recommended_for_p2_t3")
    if not isinstance(recommended, Mapping):
        raise VectorStoreIntegrityError("T2 report has no recommended T3 candidate")
    selected_id = str(candidate_id or recommended.get("candidate_id") or "")
    if selected_id != str(recommended.get("candidate_id")):
        raise VectorStoreIntegrityError(
            "T3 candidate must match the T2 development-only recommendation"
        )
    candidates = {
        str(value.get("candidate_id")): value
        for value in plan.get("model_candidates", ())
        if isinstance(value, Mapping)
    }
    candidate_plan = candidates.get(selected_id)
    if candidate_plan is None:
        raise VectorStoreIntegrityError(f"unknown T3 candidate: {selected_id}")
    candidate = EmbeddingCandidate.from_mapping(candidate_plan)
    protocol = EmbeddingProtocol.from_mapping(plan["embedding_protocol"])
    instruction_mode = str(recommended.get("query_instruction_mode") or "plain")
    vector_top_k = int(recommended.get("vector_top_k") or 0)
    chunk_schema_path = (_ROOT / str(plan["datasets"]["chunk_schema"]["path"])).resolve()
    chunk_schema_sha256 = _file_sha256(chunk_schema_path)
    if chunk_schema_sha256 != str(plan["datasets"]["chunk_schema"]["sha256"]):
        raise VectorStoreIntegrityError("Chunk schema does not match the P2 plan")

    build_root = output_root / build_id
    build_manifest_path = build_root / "build-manifest.json"
    with ReadOnlyRepository.open_manifest(build_manifest_path) as repository:
        if repository.build_id != build_id:
            raise VectorStoreIntegrityError("SQLite repository build ID does not match T3")
        chunks = tuple(repository.iter_chunks())
        expected_count = int(plan["datasets"]["p1_chunks"]["records"])
        if len(chunks) != expected_count:
            raise VectorStoreIntegrityError("SQLite chunk count does not match the P2 plan")
        chunk_ids = tuple(str(chunk["chunk_id"]) for chunk in chunks)
        expected_chunks_sha256 = str(plan["datasets"]["p1_chunks"]["sha256"])
        chunks_path = build_root / "chunks.jsonl"
        if _file_sha256(chunks_path) != expected_chunks_sha256:
            raise VectorStoreIntegrityError("P1 chunks do not match the P2 plan")
        entities = {str(row["entity_id"]): row for row in repository.iter_entities()}
        stats_by_entity: dict[str, set[str]] = defaultdict(set)
        for row in repository.iter_stats():
            stats_by_entity[str(row["entity_id"])].add(str(row.get("context") or ""))

        cache_root = build_root / "embedding-cache" / selected_id
        binding = EmbeddingCacheBinding(
            plan_id=str(plan["plan_id"]),
            build_id=build_id,
            chunk_schema_sha256=chunk_schema_sha256,
            candidate=candidate,
            protocol=protocol,
        )
        vectors = _read_embedding_cache(cache_root, binding, chunk_ids)
        database_sha256 = str(repository.manifest.get("database_sha256") or "") or None
        builder = VectorIndexBuilder(
            qdrant_path=qdrant_path or build_root / "qdrant",
            manifest_path=manifest_path or build_root / "vector-manifest.json",
            plan_id=str(plan["plan_id"]),
            build_id=build_id,
            chunk_schema_sha256=chunk_schema_sha256,
            candidate=candidate,
            protocol=protocol,
            query_instruction_mode=instruction_mode,
            vector_top_k=vector_top_k,
            database_sha256=database_sha256,
            plan_sha256=_file_sha256(plan_path),
            selection=dict(recommended),
            embedding_cache_manifest_sha256=_file_sha256(cache_root / binding.manifest_filename),
        )
        return builder.build(
            chunks,
            vectors,
            entities=entities,
            stats_by_entity=stats_by_entity,
        )


_OVERLAY_NUMPY_MANIFEST_VERSION = "overlay-numpy-v1"


def build_overlay_numpy_vector_index(
    *,
    base_manifest_path: Path | str,
    output_dir: Path | str,
    plan_id: str,
    build_id: str,
    database_sha256: str,
    chunk_schema_sha256: str,
    candidate: EmbeddingCandidate,
    protocol: EmbeddingProtocol,
    query_instruction_mode: str,
    vector_top_k: int,
    reused_entries: Sequence[Mapping[str, Any]],
    delta_chunks: Sequence[Mapping[str, Any]],
    delta_vectors: Any,
    delta_entities: Mapping[str, Mapping[str, Any]],
    delta_stats_by_entity: Mapping[str, Iterable[str]] | None = None,
    selection: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a sparse overlay NumPy vector index reusing verified base vectors by text_sha256."""
    np = _require_numpy()
    base_manifest_file = Path(base_manifest_path).resolve()
    if not base_manifest_file.is_file():
        raise VectorStoreIntegrityError(f"base vector manifest does not exist: {base_manifest_file}")
    base_store = NumpyVectorStore.open(base_manifest_file)
    try:
        # Strict model/protocol/mode parity check
        if base_store.manifest.get("candidate") != candidate.as_dict():
            raise VectorStoreIntegrityError("overlay vector candidate differs from base vector manifest")
        if base_store.manifest.get("protocol") != protocol.as_dict():
            raise VectorStoreIntegrityError("overlay vector protocol differs from base vector manifest")
        if base_store.manifest.get("query_instruction_mode") != query_instruction_mode:
            raise VectorStoreIntegrityError("overlay query_instruction_mode differs from base vector manifest")

        base_manifest_sha = _file_sha256(base_manifest_file)
        base_chunk_count = len(base_store.chunk_ids)

        normalized_reused: list[dict[str, Any]] = []
        seen_reused_chunks: set[str] = set()
        for entry in reused_entries:
            idx = int(entry["base_index"])
            if not (0 <= idx < base_chunk_count):
                raise VectorStoreIntegrityError(f"reused base_index out of range: {idx}")
            b_cid = str(entry["base_chunk_id"])
            if base_store.chunk_ids[idx] != b_cid:
                raise VectorStoreIntegrityError(
                    f"reused base_chunk_id mismatch at {idx}: {b_cid} != {base_store.chunk_ids[idx]}"
                )
            cid = str(entry["chunk_id"])
            if cid in seen_reused_chunks:
                raise VectorStoreIntegrityError(f"duplicate reused chunk_id: {cid}")
            seen_reused_chunks.add(cid)
            t_sha = str(entry["text_sha256"])
            if len(t_sha) != 64:
                raise VectorStoreIntegrityError("reused vector entry requires 64-char text_sha256")
            payload = dict(entry["payload"])
            normalized_reused.append({
                "base_index": idx,
                "base_chunk_id": b_cid,
                "chunk_id": cid,
                "evidence_id": str(entry["evidence_id"]),
                "point_id": point_id(build_id=build_id, chunk_id=cid),
                "entity_id": str(entry["entity_id"]),
                "text_sha256": t_sha,
                "payload": payload,
            })
        normalized_reused.sort(key=lambda item: item["chunk_id"])

        ordered_delta = sorted(delta_chunks, key=lambda c: str(c["chunk_id"]))
        delta_chunk_ids = tuple(str(c["chunk_id"]) for c in ordered_delta)
        if set(delta_chunk_ids) & seen_reused_chunks:
            raise VectorStoreIntegrityError("chunk_id appears in both reused and delta vector sets")

        # Align delta vectors with sorted delta_chunks if caller passed unsorted
        if ordered_delta:
            orig_order = {str(c["chunk_id"]): i for i, c in enumerate(delta_chunks)}
            raw_vecs = normalize_vectors(delta_vectors, expected_dimension=candidate.embedding_dimension)
            if raw_vecs.shape != (len(ordered_delta), candidate.embedding_dimension):
                raise VectorStoreIntegrityError("delta vector count does not match delta_chunks count")
            aligned_delta_vecs = np.ascontiguousarray(
                raw_vecs[[orig_order[cid] for cid in delta_chunk_ids]],
                dtype=np.float32,
            )
        else:
            aligned_delta_vecs = np.empty((0, candidate.embedding_dimension), dtype=np.float32)

        delta_point_ids = tuple(point_id(build_id=build_id, chunk_id=cid) for cid in delta_chunk_ids)
        delta_payloads = tuple(
            _payload_for_chunk(c, entities=delta_entities, stats_by_entity=delta_stats_by_entity or {})
            for c in ordered_delta
        )

        out_dir = Path(output_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
        delta_vectors_path = out_dir / "delta-vectors.npy"
        sidecar_path = out_dir / "sidecar.json"
        manifest_path = out_dir / "vector-manifest.json"

        np.save(delta_vectors_path, aligned_delta_vecs, allow_pickle=False)

        sidecar = {
            "schema_version": 1,
            "build_id": build_id,
            "reused": normalized_reused,
            "delta_chunk_ids": list(delta_chunk_ids),
            "delta_point_ids": list(delta_point_ids),
            "delta_payloads": list(delta_payloads),
        }
        sidecar_bytes = json.dumps(
            sidecar, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
        sidecar_path.write_bytes(sidecar_bytes)

        from elden_rag.storage.overlay import relative_base_path

        rel_base_manifest = relative_base_path(base_manifest_file, out_dir)

        manifest = {
            "schema_version": 1,
            "manifest_version": _OVERLAY_NUMPY_MANIFEST_VERSION,
            "backend": "numpy_overlay_mmap_sidecar",
            "plan_id": plan_id,
            "build_id": build_id,
            "database_sha256": database_sha256,
            "chunk_schema_sha256": chunk_schema_sha256,
            "candidate": candidate.as_dict(),
            "protocol": protocol.as_dict(),
            "query_instruction_mode": query_instruction_mode,
            "vector_top_k": vector_top_k,
            "distance": "Dot",
            "similarity": "cosine_via_l2_normalized_dot",
            "vectors_normalized": True,
            "dimension": candidate.embedding_dimension,
            "reused_count": len(normalized_reused),
            "delta_count": len(delta_chunk_ids),
            "point_count": len(normalized_reused) + len(delta_chunk_ids),
            "chunk_count": len(normalized_reused) + len(delta_chunk_ids),
            "base_binding": {
                "manifest_path": rel_base_manifest,
                "manifest_sha256": base_manifest_sha,
                "build_id": base_store.build_id,
                "vectors_sha256": str(base_store.manifest["vectors_sha256"]),
                "point_count": base_chunk_count,
            },
            "paths": {
                "delta_vectors": delta_vectors_path.name,
                "sidecar": sidecar_path.name,
            },
            "delta_vectors_sha256": _sha256_vectors(aligned_delta_vecs),
            "sidecar_sha256": hashlib.sha256(sidecar_bytes).hexdigest(),
            "reused_text_hashes_sha256": _sha256_sequence([r["text_sha256"] for r in normalized_reused]),
            "selection": dict(selection or {}),
        }
        _write_json_atomic(manifest_path, manifest)
        return manifest
    finally:
        base_store.close()


class OverlayNumpyVectorStore:
    """Zero-copy read-only mmap overlay vector store combining verified base + delta vectors."""

    def __init__(
        self,
        *,
        manifest_path: Path,
        manifest: Mapping[str, Any],
        base_vectors: Any,
        base_vector_buffer: _SharedVectorBuffer,
        reused_base_shared: bool,
        delta_vectors: Any,
        reused_base_indices: Any,
        reused_chunk_ids: tuple[str, ...],
        reused_point_ids: tuple[str, ...],
        reused_payloads: tuple[Mapping[str, Any], ...],
        delta_chunk_ids: tuple[str, ...],
        delta_point_ids: tuple[str, ...],
        delta_payloads: tuple[Mapping[str, Any], ...],
    ) -> None:
        self.manifest_path = manifest_path
        self.manifest = dict(manifest)
        self.base_vectors = base_vectors
        self._base_vector_buffer: _SharedVectorBuffer | None = base_vector_buffer
        self.reused_base_shared = bool(reused_base_shared)
        self.delta_vectors = delta_vectors
        self.reused_base_indices = reused_base_indices
        self.reused_chunk_ids = reused_chunk_ids
        self.reused_point_ids = reused_point_ids
        self.reused_payloads = reused_payloads
        self.delta_chunk_ids = delta_chunk_ids
        self.delta_point_ids = delta_point_ids
        self.delta_payloads = delta_payloads
        self.dimension = int(manifest["dimension"])
        self.collection_name = "numpy_overlay_mmap_sidecar"
        self._lock = threading.Lock()
        self._reused_filter_cache: _NumpyFilterIndex | None = None
        self._delta_filter_cache: _NumpyFilterIndex | None = None

    @property
    def build_id(self) -> str:
        return str(self.manifest["build_id"])

    @property
    def _reused_filter(self) -> _NumpyFilterIndex:
        idx = self._reused_filter_cache
        if idx is None:
            with self._lock:
                idx = self._reused_filter_cache
                if idx is None:
                    idx = _NumpyFilterIndex(self.reused_payloads)
                    self._reused_filter_cache = idx
        return idx

    @property
    def _delta_filter(self) -> _NumpyFilterIndex:
        idx = self._delta_filter_cache
        if idx is None:
            with self._lock:
                idx = self._delta_filter_cache
                if idx is None:
                    idx = _NumpyFilterIndex(self.delta_payloads)
                    self._delta_filter_cache = idx
        return idx

    @classmethod
    def open(
        cls,
        manifest_path: Path | str,
        *,
        mount_context: Any | None = None,
    ) -> "OverlayNumpyVectorStore":
        from elden_rag.storage.overlay import OverlayBaselineError

        np = _require_numpy()
        path = Path(manifest_path).resolve()
        manifest = _load_json(path)
        if manifest.get("backend") != "numpy_overlay_mmap_sidecar" or manifest.get("manifest_version") != _OVERLAY_NUMPY_MANIFEST_VERSION:
            raise VectorStoreIntegrityError("unsupported overlay NumPy vector manifest")
        base_binding = manifest.get("base_binding")
        if not isinstance(base_binding, Mapping):
            raise OverlayBaselineError("overlay vector manifest missing base_binding")
        raw_base_m = base_binding.get("manifest_path")
        expected_base_m_sha = base_binding.get("manifest_sha256")
        if not isinstance(raw_base_m, str) or not isinstance(expected_base_m_sha, str):
            raise OverlayBaselineError("overlay vector base_binding incomplete")
        from elden_rag.storage.overlay import resolve_base_path

        base_m_path = resolve_base_path(raw_base_m, path.parent)
        if not base_m_path.is_file():
            raise OverlayBaselineError(f"overlay base vector manifest missing: {base_m_path}")
        actual_base_m_sha = (
            mount_context.verified_file_sha256(base_m_path)
            if mount_context is not None
            else _file_sha256(base_m_path)
        )
        if actual_base_m_sha != expected_base_m_sha:
            raise OverlayBaselineError("overlay base vector manifest SHA-256 mismatch")

        expected_base_build = str(base_binding.get("build_id") or "")
        expected_base_vec_sha = str(base_binding.get("vectors_sha256") or "")
        base_manifest = _load_json(base_m_path)
        if str(base_manifest.get("build_id") or "") != expected_base_build:
            raise OverlayBaselineError("overlay base vector build_id mismatch")
        if str(base_manifest.get("vectors_sha256") or "") != expected_base_vec_sha:
            raise OverlayBaselineError("overlay base vectors_sha256 mismatch")
        if base_manifest.get("candidate") != manifest.get("candidate"):
            raise OverlayBaselineError("overlay vector candidate mismatch with base")
        if base_manifest.get("protocol") != manifest.get("protocol"):
            raise OverlayBaselineError("overlay vector protocol mismatch with base")

        base_paths = base_manifest.get("paths") or {}
        base_root = base_m_path.parent.resolve()
        base_vectors_path = (base_root / str(base_paths.get("vectors") or "")).resolve()
        base_sidecar_path = (base_root / str(base_paths.get("sidecar") or "")).resolve()
        if not base_vectors_path.is_relative_to(base_root) or not base_sidecar_path.is_relative_to(base_root):
            raise OverlayBaselineError("overlay base vector path escapes build directory")
        if not base_vectors_path.is_file() or not base_sidecar_path.is_file():
            raise OverlayBaselineError("overlay base vector or sidecar file missing")

        base_vector_buffer: _SharedVectorBuffer | None = None
        base_vectors: Any = None
        base_chunk_ids: tuple[str, ...] = ()
        reused_base_shared = False

        # Prefer sharing the already-verified immutable base vector handle from THIS mount session.
        # NEVER mutate or close the shared base store!
        shared_match = (
            mount_context.find_shared_vector_store(
                base_manifest_path=base_m_path,
                base_manifest_sha256=expected_base_m_sha,
                base_vectors_path=base_vectors_path,
                expected_build_id=expected_base_build,
                expected_vectors_sha256=expected_base_vec_sha,
                expected_candidate=manifest["candidate"],
                expected_protocol=manifest["protocol"],
            )
            if mount_context is not None
            else None
        )

        if shared_match is not None:
            shared_store, same_physical_vectors = shared_match
            try:
                if not same_physical_vectors:
                    # Different physical copy path: still verify exact target file bytes with a
                    # 1 MiB streaming buffer (0 mmap / 0 sidecar-dict growth) before sharing!
                    _verify_npy_vectors_stream_sha256(
                        base_vectors_path,
                        expected_shape=(int(base_manifest["point_count"]), int(base_manifest["dimension"])),
                        expected_sha256=expected_base_vec_sha,
                    )
                # A shared vectors.npy does not establish the identity of its sidecar.
                if _file_sha256(base_sidecar_path) != shared_store.verified_sidecar_sha256:
                    base_sidecar_bytes = base_sidecar_path.read_bytes()
                    if not _verify_canonical_sidecar(
                        base_sidecar_bytes,
                        build_id=expected_base_build,
                        chunk_ids_sha256=str(base_manifest["chunk_ids_sha256"]),
                        point_ids_sha256=str(base_manifest["point_ids_sha256"]),
                        payload_sha256=str(base_manifest["payload_sha256"]),
                    ):
                        raise OverlayBaselineError("overlay base sidecar integrity mismatch")
                base_chunk_ids = shared_store.chunk_ids
                base_vector_buffer, base_vectors = shared_store.acquire_shared_vectors()
                reused_base_shared = True
            except VectorStoreIntegrityError as exc:
                raise OverlayBaselineError(f"overlay base vector integrity check failed: {exc}") from exc
        else:
            try:
                exclusive_base = NumpyVectorStore.open(base_m_path)
            except VectorStoreIntegrityError as exc:
                raise OverlayBaselineError(f"overlay base vector integrity check failed: {exc}") from exc
            try:
                base_chunk_ids = exclusive_base.chunk_ids
                base_vector_buffer, base_vectors = exclusive_base.acquire_shared_vectors()
            finally:
                # Closing our exclusive temporary facade releases its 20k sidecar Python objects
                # immediately while our acquired _SharedVectorBuffer lease keeps base_vectors alive!
                exclusive_base.close()

        try:
            paths = manifest.get("paths") or {}
            delta_vectors_path = (path.parent / str(paths["delta_vectors"])).resolve()
            sidecar_path = (path.parent / str(paths["sidecar"])).resolve()
            if not delta_vectors_path.is_relative_to(path.parent) or not sidecar_path.is_relative_to(path.parent):
                raise VectorStoreIntegrityError("overlay vector path escapes manifest directory")
            if not delta_vectors_path.is_file() or not sidecar_path.is_file():
                raise VectorStoreIntegrityError("overlay delta vector or sidecar file missing")

            sidecar_bytes = sidecar_path.read_bytes()
            if hashlib.sha256(sidecar_bytes).hexdigest() != str(manifest.get("sidecar_sha256") or ""):
                raise VectorStoreIntegrityError("overlay vector sidecar SHA-256 mismatch")
            sidecar = json.loads(sidecar_bytes.decode("utf-8"))
            if sidecar.get("build_id") != manifest.get("build_id"):
                raise VectorStoreIntegrityError("overlay sidecar build_id mismatch")

            reused_raw = sidecar.get("reused") or []
            reused_base_indices = np.asarray([int(r["base_index"]) for r in reused_raw], dtype=np.int64)
            base_len = len(base_chunk_ids)
            for item in reused_raw:
                idx = int(item["base_index"])
                if not (0 <= idx < base_len) or base_chunk_ids[idx] != str(item["base_chunk_id"]):
                    raise OverlayBaselineError("overlay reused vector base_index/chunk_id binding mismatch")

            if _sha256_sequence([str(r["text_sha256"]) for r in reused_raw]) != str(manifest.get("reused_text_hashes_sha256") or ""):
                raise VectorStoreIntegrityError("overlay reused_text_hashes_sha256 mismatch")

            delta_vecs = np.load(delta_vectors_path, mmap_mode="r", allow_pickle=False)
            if delta_vecs.dtype != np.float32 or delta_vecs.shape != (int(manifest["delta_count"]), int(manifest["dimension"])):
                raise VectorStoreIntegrityError("overlay delta vectors shape/dtype mismatch")
            if len(delta_vecs):
                dv_digest = hashlib.sha256()
                for start in range(0, len(delta_vecs), 1024):
                    block = delta_vecs[start : start + 1024]
                    if not np.isfinite(block).all():
                        raise VectorStoreIntegrityError("overlay delta vectors contain non-finite values")
                    dv_digest.update(memoryview(block) if block.flags.c_contiguous else block.tobytes(order="C"))
                actual_dv_sha = dv_digest.hexdigest()
            else:
                actual_dv_sha = hashlib.sha256(b"").hexdigest()
            if actual_dv_sha != str(manifest.get("delta_vectors_sha256") or ""):
                raise VectorStoreIntegrityError("overlay delta vectors SHA-256 mismatch")

            assert base_vector_buffer is not None
            return cls(
                manifest_path=path,
                manifest=manifest,
                base_vectors=base_vectors,
                base_vector_buffer=base_vector_buffer,
                reused_base_shared=reused_base_shared,
                delta_vectors=delta_vecs,
                reused_base_indices=reused_base_indices,
                reused_chunk_ids=tuple(str(r["chunk_id"]) for r in reused_raw),
                reused_point_ids=tuple(str(r["point_id"]) for r in reused_raw),
                reused_payloads=tuple(r["payload"] for r in reused_raw),
                delta_chunk_ids=tuple(str(v) for v in sidecar.get("delta_chunk_ids") or ()),
                delta_point_ids=tuple(str(v) for v in sidecar.get("delta_point_ids") or ()),
                delta_payloads=tuple(sidecar.get("delta_payloads") or ()),
            )
        except Exception:
            if base_vector_buffer is not None:
                base_vector_buffer.release()
            raise

    def close(self) -> None:
        self.delta_vectors = None
        self.base_vectors = None
        if self._base_vector_buffer is not None:
            self._base_vector_buffer.release()
            self._base_vector_buffer = None

    def __enter__(self) -> "OverlayNumpyVectorStore":
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def search(
        self,
        query_vector: Any,
        *,
        limit: int,
        entity_types: Sequence[str] = (),
        allowed_entity_ids: frozenset[str] | None = None,
        content_scope: str = "all",
        stat_context: str = "any",
        public_only: bool = False,
    ) -> tuple[VectorHit, ...]:
        if limit < 1 or limit > 10000:
            raise ValueError("limit must be between 1 and 10000")
        if content_scope not in {"all", "base", "dlc"}:
            raise ValueError("content_scope must be all, base, or dlc")
        if stat_context not in {"any", "default_pve", "shared", "pve", "pvp"}:
            raise ValueError("unsupported stat_context")
        if allowed_entity_ids is not None and not allowed_entity_ids:
            return ()
        if self.base_vectors is None or self.delta_vectors is None:
            raise ValueError("OverlayNumpyVectorStore is closed")

        values = normalize_vectors(query_vector, expected_dimension=self.dimension)
        if values.shape != (1, self.dimension):
            raise ValueError("query vector must contain exactly one vector")
        q = values[0]
        np = _require_numpy()

        candidates: list[tuple[float, str, str, Mapping[str, Any]]] = []

        # 1. Reused base vectors (ONLY effective reused rows; stale/removed excluded BEFORE Top-K!)
        if len(self.reused_chunk_ids):
            elig_r = self._reused_filter.select(
                entity_types=entity_types,
                content_scope=content_scope,
                stat_context=stat_context,
                public_only=public_only,
                allowed_entity_ids=allowed_entity_ids,
            )
            if len(elig_r):
                base_rows = self.reused_base_indices[elig_r]
                scores_r = self.base_vectors[base_rows] @ q
                pos_r = np.arange(len(elig_r))
                if len(scores_r) > limit:
                    cutoff = np.partition(scores_r, -limit)[-limit]
                    pos_r = np.flatnonzero(scores_r >= cutoff)
                for p in pos_r:
                    ri = int(elig_r[int(p)])
                    candidates.append((
                        float(scores_r[int(p)]),
                        self.reused_chunk_ids[ri],
                        self.reused_point_ids[ri],
                        self.reused_payloads[ri],
                    ))

        # 2. Local delta vectors (avoid large fancy-index matrix copies when selection is dense!)
        if len(self.delta_chunk_ids):
            elig_d = self._delta_filter.select(
                entity_types=entity_types,
                content_scope=content_scope,
                stat_context=stat_context,
                public_only=public_only,
                allowed_entity_ids=allowed_entity_ids,
            )
            n_elig = len(elig_d)
            if n_elig:
                n_delta = len(self.delta_chunk_ids)
                if n_elig == n_delta:
                    scores_d = self.delta_vectors @ q
                elif n_elig * 2 >= n_delta:
                    scores_d = (self.delta_vectors @ q)[elig_d]
                else:
                    scores_d = self.delta_vectors[elig_d] @ q
                pos_d = np.arange(n_elig)
                if len(scores_d) > limit:
                    cutoff = np.partition(scores_d, -limit)[-limit]
                    pos_d = np.flatnonzero(scores_d >= cutoff)
                for p in pos_d:
                    di = int(elig_d[int(p)])
                    candidates.append((
                        float(scores_d[int(p)]),
                        self.delta_chunk_ids[di],
                        self.delta_point_ids[di],
                        self.delta_payloads[di],
                    ))

        candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
        return tuple(
            VectorHit(point_id=pid, score=score, payload=payload)
            for score, _cid, pid, payload in candidates[:limit]
        )


def open_vector_store(
    manifest_path: str | Path, *, mount_context: Any | None = None,
) -> VectorQueryStore:
    """Open a sidecar using the backend and integrity checks bound to its manifest."""
    manifest_file = Path(manifest_path).resolve()
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid vector manifest {manifest_file}: {exc}") from exc
    if not isinstance(manifest, Mapping):
        raise ValueError("vector manifest must be an object")
    backend = manifest.get("backend")
    if backend == "numpy_overlay_mmap_sidecar":
        return OverlayNumpyVectorStore.open(manifest_file, mount_context=mount_context)
    if backend == "numpy_mmap_sidecar":
        return NumpyVectorStore.open(manifest_file)
    if backend == "qdrant_flat_payload":
        return FlatQdrantVectorStore.open(manifest_file)
    return VectorStore.open(manifest_file)


__all__ = [
    "VectorBuildResult",
    "VectorDependencyError",
    "VectorHit",
    "VectorIndexBuilder",
    "NumpyVectorBuildResult",
    "NumpyVectorIndexBuilder",
    "NumpyVectorStore",
    "OverlayNumpyVectorStore",
    "build_overlay_numpy_vector_index",
    "FlatQdrantBuildResult",
    "FlatQdrantIndexBuilder",
    "FlatQdrantVectorStore",
    "FlatPayloadQdrantStore",
    "FlatQdrantStore",
    "VectorStore",
    "VectorStoreError",
    "VectorStoreIntegrityError",
    "build_p22_vector_index_from_repository",
    "build_vector_index_from_repository",
    "collection_name",
    "open_vector_store",
    "point_id",
]


# Readable aliases used by benchmark/config callers.
FlatPayloadQdrantStore = FlatQdrantVectorStore
FlatQdrantStore = FlatQdrantVectorStore

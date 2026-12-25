"""Pure model bindings, embedding matrix invariants and document cache metadata."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import re
from typing import Any


_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")
_CANDIDATE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,95}$")
_CACHE_VERSION = "p2-embedding-cache-v1"
_CACHE_KEY_FIELDS = (
    "plan_id",
    "build_id",
    "chunk_schema_sha256",
    "chunk_id",
    "model_id",
    "revision",
    "protocol_version",
    "dtype",
    "max_input_tokens",
)


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_sequence(values: Sequence[str]) -> str:
    return _sha256_text(_canonical(list(values)))


@dataclass(frozen=True, slots=True)
class EmbeddingCandidate:
    """The model identity and shape fixed by the pre-registered plan."""

    candidate_id: str
    model_id: str
    revision: str
    embedding_dimension: int
    max_sequence_length: int

    def __post_init__(self) -> None:
        if not _CANDIDATE_ID_RE.fullmatch(self.candidate_id):
            raise ValueError("candidate_id must be a lowercase slug")
        if not self.model_id.strip():
            raise ValueError("model_id must not be empty")
        if not _REVISION_RE.fullmatch(self.revision):
            raise ValueError("revision must be a 40-character lowercase Git SHA")
        if self.embedding_dimension <= 0:
            raise ValueError("embedding_dimension must be positive")
        if self.max_sequence_length <= 0:
            raise ValueError("max_sequence_length must be positive")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "EmbeddingCandidate":
        return cls(
            candidate_id=str(value["candidate_id"]),
            model_id=str(value["model_id"]),
            revision=str(value["revision"]),
            embedding_dimension=int(value["embedding_dimension"]),
            max_sequence_length=int(value["max_sequence_length"]),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "model_id": self.model_id,
            "revision": self.revision,
            "embedding_dimension": self.embedding_dimension,
            "max_sequence_length": self.max_sequence_length,
        }


@dataclass(frozen=True, slots=True)
class EmbeddingProtocol:
    """The common encoding contract shared by every candidate."""

    protocol_version: str
    device: str
    dtype: str
    max_input_tokens: int
    primary_batch_size: int
    fallback_batch_sizes: tuple[int, ...]
    query_instruction_modes: tuple[str, ...]
    official_zh_retrieval_instruction: str

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "EmbeddingProtocol":
        fallback = tuple(int(item) for item in value["fallback_batch_sizes"])
        batches = (int(value["primary_batch_size"]), *fallback)
        if any(batch <= 0 for batch in batches):
            raise ValueError("embedding batch sizes must be positive")
        if batches != tuple(dict.fromkeys(batches)):
            raise ValueError("embedding batch sizes must be unique and ordered")
        if str(value["device"]) != "cpu":
            raise ValueError("P2-T2 is pre-registered for CPU execution")
        if str(value["dtype"]) != "float32":
            raise ValueError("P2-T2 is pre-registered for float32 embeddings")
        modes = tuple(str(item) for item in value["query_instruction_modes"])
        if "plain" not in modes:
            raise ValueError("plain query instruction mode is required")
        return cls(
            protocol_version=str(value.get("protocol_version") or "p2-embedding-v1"),
            device="cpu",
            dtype="float32",
            max_input_tokens=int(value["max_input_tokens"]),
            primary_batch_size=int(value["primary_batch_size"]),
            fallback_batch_sizes=fallback,
            query_instruction_modes=modes,
            official_zh_retrieval_instruction=str(
                value["official_zh_retrieval_instruction"]
            ),
        )

    @property
    def batch_sizes(self) -> tuple[int, ...]:
        return (self.primary_batch_size, *self.fallback_batch_sizes)

    def document_text(self, chunk: Mapping[str, Any]) -> str:
        title = str(chunk.get("title") or "").strip()
        text = str(chunk.get("text") or "").strip()
        if not title or not text:
            raise ValueError("every embedded chunk needs a non-empty title and text")
        return f"{title}\n{text}"

    def query_text(self, query: str, *, instruction_mode: str = "plain") -> str:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string")
        if instruction_mode not in self.query_instruction_modes:
            raise ValueError(f"unsupported query instruction mode: {instruction_mode}")
        query = query.strip()
        if instruction_mode == "plain":
            return query
        return f"{self.official_zh_retrieval_instruction}{query}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "protocol_version": self.protocol_version,
            "device": self.device,
            "dtype": self.dtype,
            "max_input_tokens": self.max_input_tokens,
            "primary_batch_size": self.primary_batch_size,
            "fallback_batch_sizes": list(self.fallback_batch_sizes),
            "query_instruction_modes": list(self.query_instruction_modes),
            "official_zh_retrieval_instruction": self.official_zh_retrieval_instruction,
        }


def normalize_rows(array_api: Any, vectors: Any, *, expected_dimension: int | None = None) -> Any:
    """Convert a model output to finite, row-wise L2-normalized float32."""

    values = array_api.asarray(vectors, dtype=array_api.float32)
    if values.ndim == 1:
        values = values.reshape(1, -1)
    if values.ndim != 2:
        raise ValueError("embedding output must be a one- or two-dimensional matrix")
    if expected_dimension is not None and values.shape[1] != expected_dimension:
        raise ValueError(
            f"embedding dimension {values.shape[1]} does not match expected {expected_dimension}"
        )
    if not array_api.isfinite(values).all():
        raise ValueError("embedding output contains a non-finite value")
    if values.shape[0] == 0:
        return values.astype(array_api.float32, copy=False)
    norms = array_api.linalg.norm(values, axis=1)
    if (norms <= 0).any() or not array_api.isfinite(norms).all():
        raise ValueError("embedding output contains a zero or non-finite vector")
    return (values / norms[:, None]).astype(array_api.float32, copy=False)


@dataclass(frozen=True, slots=True)
class EmbeddingCacheBinding:
    """Stable keys and metadata shared by document encoding and index publication."""

    plan_id: str
    build_id: str
    chunk_schema_sha256: str
    candidate: EmbeddingCandidate
    protocol: EmbeddingProtocol

    manifest_filename = "manifest.json"
    vectors_filename = "vectors.npy"
    chunk_ids_filename = "chunk-ids.json"
    cache_keys_filename = "cache-keys.json"

    def key_for(self, chunk_id: str) -> str:
        if not chunk_id:
            raise ValueError("chunk_id must not be empty")
        payload = {
            "plan_id": self.plan_id,
            "build_id": self.build_id,
            "chunk_schema_sha256": self.chunk_schema_sha256,
            "chunk_id": chunk_id,
            "model_id": self.candidate.model_id,
            "revision": self.candidate.revision,
            "protocol_version": self.protocol.protocol_version,
            "dtype": self.protocol.dtype,
            "max_input_tokens": self.protocol.max_input_tokens,
        }
        return _sha256_text(_canonical(payload))

    def _manifest(
        self, chunk_ids: Sequence[str], cache_keys: Sequence[str]
    ) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "cache_version": _CACHE_VERSION,
            "plan_id": self.plan_id,
            "build_id": self.build_id,
            "chunk_schema_sha256": self.chunk_schema_sha256,
            "candidate": self.candidate.as_dict(),
            "protocol": self.protocol.as_dict(),
            "dtype": self.protocol.dtype,
            "dimension": self.candidate.embedding_dimension,
            "chunk_count": len(chunk_ids),
            "chunk_ids_sha256": _sha256_sequence(tuple(chunk_ids)),
            "cache_keys_sha256": _sha256_sequence(tuple(cache_keys)),
            "cache_key_fields": list(_CACHE_KEY_FIELDS),
            "files": {
                "vectors": self.vectors_filename,
                "chunk_ids": self.chunk_ids_filename,
                "cache_keys": self.cache_keys_filename,
            },
        }

    def records(self, chunk_ids: Sequence[str]) -> dict[str, Any]:
        """Return ordered metadata for an atomic publication, with the manifest last."""
        ids = list(chunk_ids)
        keys = [self.key_for(chunk_id) for chunk_id in ids]
        return {
            self.chunk_ids_filename: ids,
            self.cache_keys_filename: keys,
            self.manifest_filename: self._manifest(ids, keys),
        }

    def checked_vectors(
        self, array_api: Any, vectors: Any, count: int, *, stored: bool,
    ) -> Any:
        shape = (count, self.candidate.embedding_dimension)
        if stored and (
            getattr(vectors, "dtype", None) != array_api.float32 or getattr(vectors, "shape", None) != shape
        ):
            raise ValueError("cache dtype or shape does not match the embedding binding")
        values = normalize_rows(array_api, vectors, expected_dimension=self.candidate.embedding_dimension)
        if values.shape != shape:
            raise ValueError("cache vector count does not match chunk IDs")
        return values

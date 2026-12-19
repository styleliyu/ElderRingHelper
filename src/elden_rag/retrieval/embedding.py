"""Optional, offline-only embedding primitives for the P2 experiments.

The P1 retrieval package deliberately does not import this module.  The
adapter loads ``sentence-transformers`` only when a P2 benchmark explicitly
constructs it, so the production lexical path remains usable without vector
dependencies or model weights.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import gc
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
from typing import Any, Protocol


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


class EmbeddingError(RuntimeError):
    """Base error for optional P2 embedding operations."""


class EmbeddingDependencyError(EmbeddingError):
    """Raised when the optional benchmark dependencies are not installed."""


class EmbeddingModelUnavailable(EmbeddingError):
    """Raised when a pinned model is not available in the local cache."""


def _require_numpy() -> Any:
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise EmbeddingDependencyError(
            "P2 embedding experiments require numpy; install the benchmark dependency group"
        ) from exc
    return np


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _sha256_sequence(values: Sequence[str]) -> str:
    return _sha256_text(_canonical(list(values)))


def _write_json_atomic(path: Path, value: Any) -> None:
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(_canonical(value) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, path)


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


def normalize_vectors(vectors: Any, *, expected_dimension: int | None = None) -> Any:
    """Convert a model output to finite, row-wise L2-normalized float32."""

    np = _require_numpy()
    values = np.asarray(vectors, dtype=np.float32)
    if values.ndim == 1:
        values = values.reshape(1, -1)
    if values.ndim != 2:
        raise ValueError("embedding output must be a one- or two-dimensional matrix")
    if expected_dimension is not None and values.shape[1] != expected_dimension:
        raise ValueError(
            f"embedding dimension {values.shape[1]} does not match expected {expected_dimension}"
        )
    if not np.isfinite(values).all():
        raise ValueError("embedding output contains a non-finite value")
    if values.shape[0] == 0:
        return values.astype(np.float32, copy=False)
    norms = np.linalg.norm(values, axis=1)
    if (norms <= 0).any() or not np.isfinite(norms).all():
        raise ValueError("embedding output contains a zero or non-finite vector")
    return (values / norms[:, None]).astype(np.float32, copy=False)


@dataclass(frozen=True, slots=True)
class EncodedBatch:
    vectors: Any
    batch_size: int
    attempted_batch_sizes: tuple[int, ...]


class EmbeddingAdapter(Protocol):
    candidate: EmbeddingCandidate
    protocol: EmbeddingProtocol

    def encode(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        instruction_mode: str = "plain",
        batch_size: int,
    ) -> Any:
        """Encode and normalize texts under the fixed protocol."""

    def encode_with_fallback(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        instruction_mode: str = "plain",
        batch_sizes: Sequence[int] | None = None,
    ) -> EncodedBatch:
        """Use only the pre-registered batch fallback sequence on OOM."""


class SentenceTransformerEmbeddingAdapter:
    """Lazy Sentence Transformers adapter pinned to one model revision."""

    def __init__(
        self,
        candidate: EmbeddingCandidate,
        protocol: EmbeddingProtocol,
        *,
        model_cache_dir: Path | str | None = None,
        model_factory: Callable[..., Any] | None = None,
        local_files_only: bool = True,
    ) -> None:
        self.candidate = candidate
        self.protocol = protocol
        self.model_cache_dir = (
            Path(model_cache_dir).expanduser().resolve()
            if model_cache_dir is not None
            else default_model_cache_dir()
        )
        self.local_files_only = bool(local_files_only)
        if model_factory is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - depends on environment
                raise EmbeddingDependencyError(
                    "P2 model execution requires sentence-transformers; "
                    "install the benchmark dependency group"
                ) from exc
            try:
                self._model = SentenceTransformer(
                    candidate.model_id,
                    device=protocol.device,
                    revision=candidate.revision,
                    cache_folder=str(self.model_cache_dir),
                    model_kwargs={"local_files_only": self.local_files_only},
                )
            except Exception as exc:
                if self.local_files_only:
                    raise EmbeddingModelUnavailable(
                        f"pinned embedding model is not available locally: {candidate.model_id}@{candidate.revision}"
                    ) from exc
                raise
        else:
            self._model = model_factory(
                model_id=candidate.model_id,
                revision=candidate.revision,
                device=protocol.device,
                cache_folder=str(self.model_cache_dir),
                local_files_only=self.local_files_only,
            )
        if hasattr(self._model, "max_seq_length"):
            self._model.max_seq_length = min(
                candidate.max_sequence_length, protocol.max_input_tokens
            )

    def encode(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        instruction_mode: str = "plain",
        batch_size: int,
    ) -> Any:
        np = _require_numpy()
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        values = tuple(str(text) for text in texts)
        if not values:
            return np.empty((0, self.candidate.embedding_dimension), dtype=np.float32)
        payload = (
            tuple(self.protocol.query_text(text, instruction_mode=instruction_mode) for text in values)
            if is_query
            else values
        )
        result = self._model.encode(
            list(payload),
            batch_size=batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return normalize_vectors(result, expected_dimension=self.candidate.embedding_dimension)

    def encode_with_fallback(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        instruction_mode: str = "plain",
        batch_sizes: Sequence[int] | None = None,
    ) -> EncodedBatch:
        sizes = tuple(batch_sizes or self.protocol.batch_sizes)
        if not sizes or any(size <= 0 for size in sizes):
            raise ValueError("batch_sizes must contain positive values")
        attempts: list[int] = []
        last_error: Exception | None = None
        for size in sizes:
            attempts.append(int(size))
            try:
                return EncodedBatch(
                    vectors=self.encode(
                        texts,
                        is_query=is_query,
                        instruction_mode=instruction_mode,
                        batch_size=int(size),
                    ),
                    batch_size=int(size),
                    attempted_batch_sizes=tuple(attempts),
                )
            except Exception as exc:
                if not is_oom_error(exc):
                    raise
                last_error = exc
                _release_backend_memory()
        assert last_error is not None
        raise EmbeddingError(
            f"all embedding batch sizes failed due to out-of-memory: {attempts}"
        ) from last_error

    def dependency_versions(self) -> dict[str, str | None]:
        return {
            name: _package_version(name)
            for name in ("sentence-transformers", "numpy", "torch")
        }


class OnnxEmbeddingAdapter:
    """Offline FP32 ONNX adapter with no PyTorch/Transformers import path."""

    _RUNTIME_VERSION = "p2_3-onnx-fp32-v1"

    def __init__(
        self,
        candidate: EmbeddingCandidate,
        protocol: EmbeddingProtocol,
        *,
        runtime_manifest_path: Path | str,
    ) -> None:
        self.candidate = candidate
        self.protocol = protocol
        self.runtime_manifest_path = Path(runtime_manifest_path).expanduser().resolve()
        try:
            manifest = json.loads(self.runtime_manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise EmbeddingModelUnavailable(
                "P2.3 ONNX runtime manifest is unavailable or malformed"
            ) from exc
        if not isinstance(manifest, Mapping):
            raise EmbeddingModelUnavailable("P2.3 ONNX runtime manifest must be an object")
        if manifest.get("runtime_version") != self._RUNTIME_VERSION:
            raise EmbeddingModelUnavailable("unsupported P2.3 ONNX runtime version")
        expected = {
            "model_id": candidate.model_id,
            "revision": candidate.revision,
            "precision": protocol.dtype,
            "pooling": "cls",
            "normalization": "l2",
        }
        if any(manifest.get(key) != value for key, value in expected.items()):
            raise EmbeddingModelUnavailable(
                "P2.3 ONNX runtime manifest differs from the embedding contract"
            )
        model_file = self.runtime_manifest_path.parent / str(manifest.get("model_file") or "")
        tokenizer_file = Path(str(manifest.get("tokenizer_file") or "")).expanduser()
        if not tokenizer_file.is_absolute():
            tokenizer_file = self.runtime_manifest_path.parent / tokenizer_file
        self.model_path = model_file.resolve()
        self.tokenizer_path = tokenizer_file.resolve()
        self._verified_file_stats: dict[Path, tuple[int, int, int, int, str]] = {}
        self.verify_cached_file(
            self.model_path,
            str(manifest.get("model_sha256") or ""),
            name="model",
        )
        self.verify_cached_file(
            self.tokenizer_path,
            str(manifest.get("tokenizer_sha256") or ""),
            name="tokenizer",
        )
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:  # pragma: no cover - optional runtime group
            raise EmbeddingDependencyError(
                "P2.3 ONNX execution requires the onnx runtime dependency group"
            ) from exc
        try:
            tokenizer = Tokenizer.from_file(str(self.tokenizer_path))
            tokenizer.enable_truncation(max_length=protocol.max_input_tokens)
            pad_id = tokenizer.token_to_id("[PAD]")
            if pad_id is None:
                raise ValueError("tokenizer has no [PAD] token")
            tokenizer.enable_padding(pad_id=pad_id, pad_token="[PAD]")
            options = ort.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            session = ort.InferenceSession(
                str(self.model_path),
                sess_options=options,
                providers=["CPUExecutionProvider"],
            )
        except Exception as exc:
            raise EmbeddingModelUnavailable(
                "P2.3 ONNX model or tokenizer could not be initialized"
            ) from exc
        self._tokenizer = tokenizer
        self._session = session
        self.runtime_binding = {
            "runtime_version": self._RUNTIME_VERSION,
            "runtime_manifest_sha256": _sha256_file(self.runtime_manifest_path),
            # Both files were read and checked above. Reuse those verified
            # digests rather than reading the model again after allocating ORT.
            "model_sha256": manifest["model_sha256"],
            "tokenizer_sha256": manifest["tokenizer_sha256"],
        }

    @staticmethod
    def _verify_file(path: Path, expected_sha256: str, *, name: str) -> None:
        if not path.is_file():
            raise EmbeddingModelUnavailable(f"P2.3 ONNX {name} file is unavailable")
        if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise EmbeddingModelUnavailable(f"P2.3 ONNX {name} hash is invalid")
        if _sha256_file(path) != expected_sha256:
            raise EmbeddingModelUnavailable(f"P2.3 ONNX {name} hash mismatch")

    def verify_cached_file(self, path: Path, expected_sha256: str, *, name: str) -> None:
        """Skip re-hashing an identical already-verified file on this adapter instance."""

        resolved = path.resolve()
        verified = getattr(self, "_verified_file_stats", None)
        if verified is not None:
            cached = verified.get(resolved)
            if cached is not None:
                try:
                    stat = resolved.stat()
                except OSError:
                    stat = None
                if (
                    stat is not None
                    and (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, expected_sha256)
                    == cached
                ):
                    return
        self._verify_file(resolved, expected_sha256, name=name)
        if verified is not None:
            try:
                stat = resolved.stat()
            except OSError:
                return
            verified[resolved] = (
                stat.st_dev,
                stat.st_ino,
                stat.st_size,
                stat.st_mtime_ns,
                expected_sha256,
            )

    def encode(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        instruction_mode: str = "plain",
        batch_size: int,
    ) -> Any:
        np = _require_numpy()
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        values = tuple(str(text) for text in texts)
        if not values:
            return np.empty((0, self.candidate.embedding_dimension), dtype=np.float32)
        payload = (
            tuple(
                self.protocol.query_text(text, instruction_mode=instruction_mode)
                for text in values
            )
            if is_query
            else values
        )
        batches: list[Any] = []
        for offset in range(0, len(payload), batch_size):
            encoded = self._tokenizer.encode_batch(list(payload[offset : offset + batch_size]))
            inputs = {
                "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
                "attention_mask": np.asarray(
                    [item.attention_mask for item in encoded], dtype=np.int64
                ),
                "token_type_ids": np.asarray(
                    [item.type_ids for item in encoded], dtype=np.int64
                ),
            }
            batches.append(self._session.run(["sentence_embedding"], inputs)[0])
        result = batches[0] if len(batches) == 1 else np.concatenate(batches, axis=0)
        return normalize_vectors(
            result,
            expected_dimension=self.candidate.embedding_dimension,
        )

    def encode_with_fallback(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        instruction_mode: str = "plain",
        batch_sizes: Sequence[int] | None = None,
    ) -> EncodedBatch:
        sizes = tuple(batch_sizes or self.protocol.batch_sizes)
        if not sizes or any(size <= 0 for size in sizes):
            raise ValueError("batch_sizes must contain positive values")
        attempts: list[int] = []
        last_error: Exception | None = None
        for size in sizes:
            attempts.append(int(size))
            try:
                return EncodedBatch(
                    vectors=self.encode(
                        texts,
                        is_query=is_query,
                        instruction_mode=instruction_mode,
                        batch_size=int(size),
                    ),
                    batch_size=int(size),
                    attempted_batch_sizes=tuple(attempts),
                )
            except Exception as exc:
                if not is_oom_error(exc):
                    raise
                last_error = exc
        assert last_error is not None
        raise EmbeddingError(
            f"all ONNX embedding batch sizes failed due to out-of-memory: {attempts}"
        ) from last_error

    def dependency_versions(self) -> dict[str, str | None]:
        return {
            name: _package_version(name)
            for name in ("onnxruntime", "tokenizers", "numpy")
        }


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def is_oom_error(error: BaseException) -> bool:
    if isinstance(error, (MemoryError,)):
        return True
    message = str(error).casefold()
    return (
        "out of memory" in message
        or "not enough memory" in message
        or "cannot allocate memory" in message
        or "can't allocate memory" in message
    )


def _release_backend_memory() -> None:
    gc.collect()
    try:
        import torch
    except ImportError:
        return
    if torch.cuda.is_available():  # pragma: no cover - P2 is CPU-only
        torch.cuda.empty_cache()


def default_model_cache_dir() -> Path:
    """Return an external model directory; never place weights under the repo."""

    configured = os.environ.get("ELDEN_RAG_MODEL_CACHE")
    if configured:
        return Path(configured).expanduser().resolve()
    if os.name == "nt":
        return Path(r"D:\Tools\elden-rag\models").resolve()
    return (Path.home() / ".cache" / "elden-rag" / "models").resolve()


class EmbeddingCache:
    """Atomic, deletable document-vector cache bound to one immutable identity."""

    def __init__(
        self,
        root: Path | str,
        *,
        plan_id: str,
        build_id: str,
        chunk_schema_sha256: str,
        candidate: EmbeddingCandidate,
        protocol: EmbeddingProtocol,
    ) -> None:
        self.root = Path(root).resolve()
        self.plan_id = plan_id
        self.build_id = build_id
        self.chunk_schema_sha256 = chunk_schema_sha256
        self.candidate = candidate
        self.protocol = protocol

    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    @property
    def vectors_path(self) -> Path:
        return self.root / "vectors.npy"

    @property
    def chunk_ids_path(self) -> Path:
        return self.root / "chunk-ids.json"

    @property
    def cache_keys_path(self) -> Path:
        return self.root / "cache-keys.json"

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

    def load(self, chunk_ids: Sequence[str]) -> Any | None:
        """Load only a complete matching cache; invalid caches are rebuilt."""

        np = _require_numpy()
        expected_ids = tuple(chunk_ids)
        expected_keys = tuple(self.key_for(chunk_id) for chunk_id in expected_ids)
        try:
            manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            stored_ids = tuple(json.loads(self.chunk_ids_path.read_text(encoding="utf-8")))
            stored_keys = tuple(json.loads(self.cache_keys_path.read_text(encoding="utf-8")))
            if stored_ids != expected_ids or stored_keys != expected_keys:
                return None
            if manifest != self._manifest(expected_ids, expected_keys):
                return None
            vectors = np.load(self.vectors_path, allow_pickle=False)
            if vectors.dtype != np.float32 or vectors.shape != (
                len(expected_ids),
                self.candidate.embedding_dimension,
            ):
                return None
            if not np.isfinite(vectors).all():
                return None
            return normalize_vectors(
                vectors, expected_dimension=self.candidate.embedding_dimension
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None

    def write(self, chunk_ids: Sequence[str], vectors: Any) -> None:
        np = _require_numpy()
        ids = tuple(chunk_ids)
        keys = tuple(self.key_for(chunk_id) for chunk_id in ids)
        values = normalize_vectors(
            vectors, expected_dimension=self.candidate.embedding_dimension
        )
        if values.shape != (len(ids), self.candidate.embedding_dimension):
            raise ValueError("cache vector count does not match chunk IDs")
        self.root.mkdir(parents=True, exist_ok=True)
        temporary_vectors = self.root / ".vectors.npy.tmp"
        with temporary_vectors.open("wb") as handle:
            np.save(handle, values, allow_pickle=False)
        os.replace(temporary_vectors, self.vectors_path)
        _write_json_atomic(self.chunk_ids_path, list(ids))
        _write_json_atomic(self.cache_keys_path, list(keys))
        _write_json_atomic(self.manifest_path, self._manifest(ids, keys))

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
                "vectors": self.vectors_path.name,
                "chunk_ids": self.chunk_ids_path.name,
                "cache_keys": self.cache_keys_path.name,
            },
        }

    def size_bytes(self) -> int:
        total = 0
        if not self.root.is_dir():
            return 0
        for path in self.root.rglob("*"):
            if path.is_file():
                total += path.stat().st_size
        return total


__all__ = [
    "EmbeddingAdapter",
    "EmbeddingCache",
    "EmbeddingCandidate",
    "EmbeddingDependencyError",
    "EmbeddingError",
    "EmbeddingModelUnavailable",
    "EmbeddingProtocol",
    "EncodedBatch",
    "OnnxEmbeddingAdapter",
    "SentenceTransformerEmbeddingAdapter",
    "default_model_cache_dir",
    "is_oom_error",
    "normalize_vectors",
]

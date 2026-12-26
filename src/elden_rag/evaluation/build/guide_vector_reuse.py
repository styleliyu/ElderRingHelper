"""Opt-in offline reuse of exact, complete CPU encoder batches for Mod guides.

The cache contains fingerprints and the original float32 encoder outputs. It
never consumes a serving index, user query, runtime path from an old cache, or
unverified base-game vector. The caller still builds a fresh serving index.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import file_digest, sha256
from importlib.metadata import version
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Any

from elden_rag.domain.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.domain.guide import guide_id
from elden_rag.retrieval.embedding import OnnxEmbeddingAdapter, validate_build_cpu_threads


_FORMAT = "guide-vector-batches-v1"
_BATCH_SIZE = 32  # Same stable length sort and partition as derived.encode_chunks.
_SHA = re.compile("[a-f0-9]{64}")


def _canonical(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(data: Any) -> str:
    return sha256(_canonical(data)).hexdigest()


def _metadata(raw: bytes) -> dict:
    def unique(pairs: list[tuple[str, Any]]) -> dict:
        row = dict(pairs)
        if len(row) != len(pairs):
            raise ValueError("duplicate guide vector metadata field")
        return row

    value = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("expected guide vector metadata")
    return value


def _local(path: Path, *, new: bool = False) -> Path:
    if path.drive.startswith("\\\\") or path.is_symlink():
        raise ValueError("guide vector inputs and outputs must be local")
    resolved = path.resolve(strict=not new)
    if resolved.drive.startswith("\\\\"):
        raise ValueError("guide vector inputs and outputs must be local")
    return resolved


def _identity(path: Path) -> tuple[int, ...]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _private_progress(path: Path) -> Path:
    from elden_rag.evaluation.build.package import require_ignored

    path = _local(path, new=True)
    project = next((parent for parent in path.parents if (parent / ".git").exists()), None)
    if not project or project / "artifacts" / "rag" not in path.parents:
        raise ValueError("use a dedicated private progress directory under artifacts/rag")
    require_ignored(path, project)
    if path.exists() and (not path.is_dir() or not (path / "contract.json").is_file()):
        raise ValueError("expected a new or existing guide progress directory")
    return path


@dataclass(slots=True)
class GuideVectorCache:
    """One explicit build request. Its paths and counters never enter package metadata."""

    source: Path | None = None
    output: Path | None = None
    progress: Path | None = None
    build_cpu_threads: int = 1
    stats: dict[str, int] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        validate_build_cpu_threads(self.build_cpu_threads)
        if self.source is None and self.output is None and self.progress is None and self.build_cpu_threads == 1:
            raise ValueError("specify a guide cache input, output or progress directory")
        if self.source is not None:
            self.source = _local(self.source)
            if not self.source.is_dir():
                raise ValueError("expected a guide vector cache directory")
        if self.output is not None:
            self.output = _local(self.output, new=True)
            if self.source is not None and self.output.is_relative_to(self.source):
                raise ValueError("keep the previous guide cache intact")
        if self.progress is not None:
            self.progress = _private_progress(self.progress)
            for other in (self.source, self.output):
                if other and (self.progress.is_relative_to(other) or other.is_relative_to(self.progress)):
                    raise ValueError("keep progress separate from cache inputs and outputs")

    def require_separate(self, *roots: Path | None) -> None:
        for root in roots:
            if root is not None:
                path = root.resolve()
                for cache in (self.source, self.output, self.progress):
                    if cache and (cache.is_relative_to(path) or path.is_relative_to(cache)):
                        raise ValueError("keep vector caches separate from package and review directories")


def _unchanged(files: dict[Path, tuple[int, ...]]) -> None:
    if any(_identity(path) != expected for path, expected in files.items()):
        raise ValueError("guide encoder changed during vector preparation")


def _encoder_binding(
    candidate: EmbeddingCandidate, protocol: EmbeddingProtocol, runtime: Path, schema: str,
) -> tuple[str, dict[Path, tuple[int, ...]]]:
    files = {runtime: _identity(runtime)}
    raw = runtime.read_bytes()
    manifest = _metadata(raw)
    expected = dict(schema_version=1, runtime_version=OnnxEmbeddingAdapter._RUNTIME_VERSION,
                    model_id=candidate.model_id, revision=candidate.revision, precision=protocol.dtype,
                    pooling="cls", normalization="l2")
    if (any(manifest.get(key) != value for key, value in expected.items())
            or not _SHA.fullmatch(schema)):
        raise ValueError("unsupported guide encoder or schema")
    for name in ("model", "tokenizer"):
        path = _local(runtime.parent / Path(manifest[name + "_file"]).expanduser())
        files[path] = _identity(path)
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != manifest[name + "_sha256"]:
                raise ValueError("guide encoder file digest mismatch")
    _unchanged(files)
    fingerprint = _digest(dict(
        candidate=candidate.as_dict(), protocol=protocol.as_dict(), chunk_schema_sha256=schema,
        runtime_manifest_sha256=sha256(raw).hexdigest(), model_sha256=manifest["model_sha256"],
        tokenizer_sha256=manifest["tokenizer_sha256"],
        dependencies={name: version(name) for name in ("numpy", "onnxruntime", "tokenizers")},
    ))
    return fingerprint, files


def _document_key(chunk: dict, dataset: str, document: str) -> str:
    ids, language = chunk.get("entity_ids"), chunk.get("language")
    if (not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str)
            or language not in ("zh-CN", "en") or chunk.get("rule_version") != "mod-guide-v1"):
        raise ValueError("expected a single-owner guide document")
    eid = ids[0]
    owner = re.fullmatch(rf"er:([a-z_]+):{dataset}-[a-z0-9]+(?:-[a-z0-9]+)*", eid)
    if not owner or owner[1] != chunk.get("subcategory"):
        raise ValueError("foreign guide document owner")
    doc_id = f"{dataset}:entry:{eid}:{language}"
    digest = sha256(f"{doc_id}|{chunk['text']}".encode()).hexdigest()
    expected = dict(chunk_id="chunk:" + digest[:32], evidence_id="evidence:" + digest[:32],
                    content_hash="sha256:" + digest, document_ids=[doc_id], content_type="item_description",
                    evidence_kind="original_text", evidence_strength="direct")
    if any(chunk.get(key) != value for key, value in expected.items()):
        raise ValueError("unbound guide document evidence")
    sources = chunk.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("guide document requires reviewed sources")
    for source in sources:
        if (not isinstance(source, dict) or source.get("dataset") != dataset
                or source.get("table") != "mod_guide" or source.get("record_ids") != ids):
            raise ValueError("foreign guide document source")
    # The release-scoped file key changes with every edition. All stable source
    # fields and the exact effective encoder input, including title, remain bound.
    refs = [{k: v for k, v in ref.items() if k != "file"} for ref in sources]
    return _digest([dataset, eid, language, chunk["rule_version"], expected, refs, document])


@dataclass(frozen=True, slots=True)
class _Batch:
    key: str
    rows: tuple[int, ...]


def _batches(chunks: list[dict], dataset: str, protocol: EmbeddingProtocol) -> list[_Batch]:
    documents = [protocol.document_text(chunk) for chunk in chunks]
    keys = [_document_key(chunk, dataset, doc) for chunk, doc in zip(chunks, documents, strict=True)]
    ids = [chunk["chunk_id"] for chunk in chunks]
    if not ids or ids != sorted(set(ids)):
        raise ValueError("guide chunks must be nonempty, unique and in index order")
    order = sorted(range(len(documents)), key=lambda i: len(documents[i]))
    result = []
    for start in range(0, len(order), _BATCH_SIZE):
        rows = tuple(order[start:start + _BATCH_SIZE])
        result.append(_Batch(_digest([keys[i] for i in rows]), rows))
    return result


def _checked(values: Any, count: int, dimension: int) -> None:
    import numpy as np

    if (not isinstance(values, np.ndarray) or values.dtype != np.float32 or values.shape != (count, dimension)
            or not np.isfinite(values).all()
            or not np.allclose(np.linalg.norm(values, axis=1), 1.0, rtol=1e-5, atol=1e-6)):
        raise ValueError("invalid guide encoder output")


def _restore(source: Path, header: dict, batches: list[_Batch], matrix: Any, *, single: bool = False) -> set[str]:
    import numpy as np

    manifest = _metadata(_local(source / "manifest.json").read_bytes())
    checksum = manifest.pop("manifest_sha256", None)
    if checksum != _digest(manifest):
        raise ValueError("invalid guide cache metadata digest")
    records = manifest.pop("batches", None)
    if _canonical(manifest) != _canonical(header):
        raise ValueError("guide cache has a different dataset, encoder or batch contract")
    if not isinstance(records, list) or not records:
        raise ValueError("missing guide cache batch records")
    if single and len(records) != 1:
        raise ValueError("expected a single guide progress batch")
    wanted = {batch.key: batch.rows for batch in batches}
    seen: set[str] = set()
    with _local(source / "vectors.f32").open("rb") as stream:
        for position, record in enumerate(records):
            if not isinstance(record, dict) or record.keys() != {"key", "count", "sha256"}:
                raise ValueError("invalid guide cache batch metadata")
            key, count = record["key"], record["count"]
            if (not isinstance(key, str) or not _SHA.fullmatch(key) or key in seen
                    or type(count) is not int or not 1 <= count <= _BATCH_SIZE
                    or (position != len(records) - 1 and count != _BATCH_SIZE)):
                raise ValueError("invalid guide cache batch layout")
            seen.add(key)
            size = count * header["dimension"] * 4
            raw = stream.read(size)
            if len(raw) != size or sha256(raw).hexdigest() != record["sha256"]:
                raise ValueError("invalid guide cache vector digest")
            values = np.frombuffer(raw, dtype="<f4").reshape(count, header["dimension"])
            _checked(values, count, header["dimension"])
            if key in wanted:
                if count != len(wanted[key]):
                    raise ValueError("cached guide batch length mismatch")
                matrix[list(wanted[key])] = values
        if stream.read(1):
            raise ValueError("unexpected trailing guide vectors")
    return seen.intersection(wanted)


def _resume(path: Path, header: dict, batches: list[_Batch], matrix: Any, hits: set[str]) -> set[str]:
    """Only fully published single-batch directories are eligible after interruption."""
    contract = _canonical(dict(format="guide-vector-progress-v1", cache=header)) + b"\n"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent, prefix=".guide-progress-") as tmp:
            stage = Path(tmp) / "progress"
            stage.mkdir()
            (stage / "contract.json").write_bytes(contract)
            stage.rename(path)
        return set()
    if _local(path / "contract.json").read_bytes() != contract:
        raise ValueError("guide progress has a different dataset, encoder or batch contract")
    restored = set()
    for batch in batches:
        directory = path / batch.key
        if batch.key in hits or not (directory.exists() or directory.is_symlink()):
            continue
        if _restore(_local(directory), header, [batch], matrix, single=True) != {batch.key}:
            raise ValueError("mismatched guide progress batch")
        restored.add(batch.key)
    return restored


def _publish(output: Path, header: dict, batches: list[_Batch], matrix: Any) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".guide-vectors-") as temp:
        stage = Path(temp) / "cache"
        stage.mkdir()
        records = []
        with (stage / "vectors.f32").open("xb") as stream:
            for batch in batches:
                raw = matrix[list(batch.rows)].astype("<f4", copy=False).tobytes()
                records.append(dict(key=batch.key, count=len(batch.rows), sha256=sha256(raw).hexdigest()))
                stream.write(raw)
        metadata = dict(header, batches=records)
        metadata["manifest_sha256"] = _digest(metadata)
        (stage / "manifest.json").write_bytes(_canonical(metadata) + b"\n")
        if output.exists():
            raise FileExistsError("guide vector cache already exists")
        stage.rename(output)


def encode_guide_chunks(
    chunks: list[dict[str, Any]], settings: dict[str, Any], *, dataset_id: str,
    source: Path | None = None, output: Path | None = None, max_workers: int = 1,
    progress: Path | None = None, build_cpu_threads: int = 1,
) -> tuple[Any, dict[str, int]]:
    """Return matrix in original chunk order, and counts. Reject invalid explicit inputs.

    An untouched cache is read only when source is supplied. A valid source
    with new or changed batches invokes the normal encoder on those batches.
    """
    from elden_rag.evaluation.build.derived import PROJECT_ROOT, encode_chunks

    validate_build_cpu_threads(build_cpu_threads)
    if source is None and output is None and progress is None and build_cpu_threads == 1:
        return encode_chunks(chunks, settings, max_workers=max_workers), {}

    import numpy as np

    dataset = guide_id(dataset_id)
    if progress is not None:
        progress = GuideVectorCache(source=source, output=output, progress=progress).progress
    if source is not None:
        source = _local(Path(source))
    if output is not None:
        from elden_rag.evaluation.build.package import require_private_output

        output = _local(Path(output), new=True)
        if source and output.is_relative_to(source):
            raise ValueError("output must be separate from the previous guide cache")
        require_private_output(output)

    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    batches = _batches(chunks, dataset, protocol)
    runtime = _local(PROJECT_ROOT / settings["selection"]["runtime_manifest_path"])
    encoder, files = _encoder_binding(candidate, protocol, runtime, settings["chunk_schema_sha256"])
    dimension = candidate.embedding_dimension
    header = dict(format=_FORMAT, dataset=dataset, encoder_sha256=encoder, dimension=dimension,
                  batch_size=_BATCH_SIZE, dtype="<f4")
    matrix = np.empty((len(chunks), dimension), dtype=np.float32)
    hits = _restore(source, header, batches, matrix) if source else set()
    resumed = _resume(progress, header, batches, matrix, hits) if progress else set()
    hits.update(resumed)

    # Dropping whole batches preserves stable ties, padding peers and the
    # potentially shorter final batch when encode_chunks partitions again.
    pending = {batch.rows: batch.key for batch in batches if batch.key not in hits}
    missing = sorted(row for rows in pending for row in rows)

    def checkpoint(indices: list[int], values: Any) -> None:
        assert progress is not None
        # encode_chunks indexes the missing subset, not the original sorted guide.
        key = pending.pop(tuple(missing[i] for i in indices), None)
        if key is None:
            raise ValueError("guide encoder changed the expected batch order")
        _checked(values, len(indices), dimension)
        _unchanged(files)
        _publish(progress / key, header, [_Batch(key, tuple(range(len(indices))))], values)

    if missing:
        options: dict[str, Any] = dict(batch_completed=checkpoint) if progress else {}
        if build_cpu_threads != 1:
            options["build_cpu_threads"] = build_cpu_threads
        fresh = encode_chunks([chunks[i] for i in missing], settings, max_workers=max_workers, **options)
        if progress and pending:
            raise ValueError("guide encoder omitted a progress batch")
        _checked(fresh, len(missing), dimension)
        matrix[missing] = fresh
    _unchanged(files)
    if output:
        _publish(output, header, batches, matrix)
    stats = dict(reused_rows=len(chunks) - len(missing), encoded_rows=len(missing),
                 reused_batches=len(hits), encoded_batches=len(batches) - len(hits))
    if progress:
        stats["resumed_batches"] = len(resumed)
        stats["resumed_rows"] = sum(len(batch.rows) for batch in batches if batch.key in resumed)
    if build_cpu_threads != 1:
        stats["build_cpu_threads"] = build_cpu_threads if missing else 0
    return matrix, stats

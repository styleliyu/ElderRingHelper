"""Generate optional vector and typo indexes from verified local inputs."""
from __future__ import annotations

import os
from pathlib import Path
import time
from typing import Any

from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol, OnnxEmbeddingAdapter
from elden_rag.retrieval.fuzzy import FuzzyAliasIndex, FuzzySearchConfig
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage.vector_store import P22NumpyVectorIndexBuilder

PROJECT_ROOT = Path(__file__).resolve().parents[4]
_WORKER_ENCODER: Any = None


def _init_vector_worker(candidate_map: dict[str, Any], protocol_map: dict[str, Any], runtime_path_str: str) -> None:
    global _WORKER_ENCODER

    _WORKER_ENCODER = OnnxEmbeddingAdapter(
        EmbeddingCandidate.from_mapping(candidate_map),
        EmbeddingProtocol.from_mapping(protocol_map),
        runtime_manifest_path=Path(runtime_path_str),
    )


def _encode_vector_batch(batch: tuple[list[int], list[str]]) -> tuple[list[int], Any]:
    indices, texts = batch
    assert _WORKER_ENCODER is not None
    vecs = _WORKER_ENCODER.encode(texts, batch_size=len(texts))
    return indices, vecs


def encode_chunks(chunks: list[dict[str, Any]], settings: dict[str, Any], *, max_workers: int = 8) -> Any:
    from concurrent.futures import ProcessPoolExecutor
    import numpy as np

    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = Path(settings["selection"]["runtime_manifest_path"])
    if not runtime.is_absolute():
        runtime = (PROJECT_ROOT / runtime).resolve()

    if not chunks:
        return np.empty((0, candidate.embedding_dimension), dtype=np.float32)

    texts = [protocol.document_text(c) for c in chunks]
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    batch_size = 32
    batches = [
        (order[i : i + batch_size], [texts[j] for j in order[i : i + batch_size]])
        for i in range(0, len(order), batch_size)
    ][::-1]
    matrix = np.empty((len(texts), candidate.embedding_dimension), dtype=np.float32)
    workers = min(max_workers, max(1, (os.cpu_count() or 2) // 2), len(batches))
    if workers <= 1 or len(texts) < 64:
        encoder = OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=runtime)
        for idxs, btexts in batches:
            matrix[idxs] = encoder.encode(btexts, batch_size=len(btexts))
    else:
        with ProcessPoolExecutor(
            max_workers=workers,
            initializer=_init_vector_worker,
            initargs=(settings["candidate"], settings["protocol"], str(runtime)),
        ) as pool:
            for idxs, vecs in pool.map(_encode_vector_batch, batches):
                matrix[idxs] = vecs
    return matrix


def build_vector_index(rag_root: Path, release_version: str, dataset_id: str, settings: dict[str, Any],
                       *, max_workers: int = 1) -> dict[str, Any]:
    candidate = EmbeddingCandidate.from_mapping(settings["candidate"])
    protocol = EmbeddingProtocol.from_mapping(settings["protocol"])
    runtime = (PROJECT_ROOT / settings["selection"]["runtime_manifest_path"]).resolve()
    with ReadOnlyRepository.open_current(rag_root) as repo:
        if repo.has_foreign_chunk_sources(dataset_id):
            raise ValueError("foreign chunk in derived vector index")
        chunks = sorted(repo.iter_chunks(), key=lambda c: c["chunk_id"])
        matrix = encode_chunks(chunks, settings, max_workers=max_workers)
        contexts: dict[str, list[str]] = {}
        for row in repo.iter_retrieval_stats():
            contexts.setdefault(row["entity_id"], []).append(row["context"])
        target = repo.database_path.parent / "hybrid"
        entities = {e["entity_id"]: e for e in repo.iter_entities()}
        manifest = P22NumpyVectorIndexBuilder(
            vectors_path=target / "vectors.npy",
            sidecar_path=target / "sidecar.json",
            manifest_path=target / "vector-manifest.json",
            plan_id=release_version,
            build_id=repo.build_id,
            chunk_schema_sha256=settings["chunk_schema_sha256"],
            candidate=candidate,
            protocol=protocol,
            query_instruction_mode="plain",
            vector_top_k=200,
            database_sha256=repo.manifest["database_sha256"],
            selection={"dataset_id": dataset_id, "runtime_manifest_path": str(runtime)},
        ).build(
            chunks,
            matrix,
            entities=entities,
            stats_by_entity=contexts,
        )
    return {
        "vector_manifest_path": (target / "vector-manifest.json").as_posix(),
        "chunk_count": len(chunks),
        "dimension": int(matrix.shape[1]) if len(chunks) else 0,
        "manifest_plan_id": manifest.get("plan_id") if isinstance(manifest, dict) else release_version,
    }


def prepare_fuzzy(root: Path, config: Path) -> None:
    started = time.perf_counter()
    with ReadOnlyRepository.open_current(root) as repository:
        index = FuzzyAliasIndex(repository, FuzzySearchConfig.from_toml(config))
        index.write_cache()
        verified = FuzzyAliasIndex(repository, index.config)
        if not verified.loaded_from_cache:
            raise ValueError(f"prepared index did not load: {repository.build_id}")
        print(f"{repository.build_id}: {len(index.records)} aliases, {len(index.deletions)} buckets, "
              f"{time.perf_counter() - started:.2f}s")

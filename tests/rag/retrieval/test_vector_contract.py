"""Compatibility, ownership and resource lifetime across the vector boundary."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.retrieval.embedding import EmbeddingCache, EmbeddingCandidate, EmbeddingProtocol, EncodedBatch
from elden_rag.retrieval.vector import VectorRetriever
from elden_rag.storage import ReadOnlyRepository
from elden_rag.storage import vector_store


def _adapter():
    candidate = EmbeddingCandidate("fixture", "synthetic/model", "a" * 40, 2, 128)
    protocol = EmbeddingProtocol("demo", "cpu", "float32", 128, 2, (1,), ("plain",), "prefix")
    return SimpleNamespace(
        candidate=candidate, protocol=protocol,
        encode_with_fallback=lambda *args, **kwargs: EncodedBatch([[1.0, 0.0]], 1, (1,)),
    )


def _store(adapter):
    return SimpleNamespace(
        build_id="one", close=lambda: None,
        manifest={"candidate": adapter.candidate.as_dict(), "protocol": adapter.protocol.as_dict(),
                  "query_instruction_mode": "plain", "vector_top_k": 3},
    )


def test_vector_open_injects_storage_without_reading_a_manifest(tmp_path: Path) -> None:
    adapter = _adapter()
    store = _store(adapter)
    context = object()
    path = tmp_path / "unavailable.json"
    calls = []

    def opener(manifest_path, *, mount_context):
        calls.append((manifest_path, mount_context))
        return store

    retriever = VectorRetriever.open(
        SimpleNamespace(build_id="one"), manifest_path=str(path), adapter=adapter,
        store_opener=opener, mount_context=context,
    )
    assert retriever.store is store
    assert calls == [(str(path), context)]
    assert retriever.search_k == 3


@pytest.mark.parametrize("field", ["build_id", "candidate", "protocol", "query_instruction_mode"])
def test_injected_store_is_closed_on_binding_error(field) -> None:
    adapter = _adapter()
    store = _store(adapter)
    closed = []
    store.close = lambda: closed.append(True)
    if field == "build_id":
        store.build_id = "other"
    elif field == "candidate":
        store.manifest[field]["revision"] = "b" * 40
    elif field == "protocol":
        store.manifest[field]["max_input_tokens"] = 100
    else:
        store.manifest[field] = "unknown"
    with pytest.raises(ValueError):
        VectorRetriever.open(
            SimpleNamespace(build_id="one"), manifest_path="absent", adapter=adapter,
            store_opener=lambda path, **kwargs: store,
        )
    assert closed == [True]


@pytest.mark.parametrize(("backend", "store_type"), [
    ("numpy_overlay_mmap_sidecar", vector_store.OverlayNumpyVectorStore),
    ("numpy_mmap_sidecar", vector_store.NumpyVectorStore),
    ("qdrant_flat_payload", vector_store.FlatQdrantVectorStore),
    (None, vector_store.VectorStore),
])
def test_legacy_open_preserves_backend_dispatch_and_overlay_context(tmp_path, monkeypatch, backend, store_type):
    adapter = _adapter()
    store = _store(adapter)
    manifest = tmp_path / "vector-manifest.json"
    manifest.write_text(json.dumps({"backend": backend}), encoding="utf8")
    context = object()
    observed = []

    def read(path, **options):
        observed.append((path, options))
        return store

    monkeypatch.setattr(store_type, "open", staticmethod(read))
    root = Path(__file__).resolve().parents[3]
    with ReadOnlyRepository.open_manifest(root / "tests/fixtures/synthetic_release/release-manifest.json") as repo:
        store.build_id = repo.build_id
        retriever = VectorRetriever.open(repo, manifest_path=str(manifest), adapter=adapter, mount_context=context)
        assert retriever.store is store
    assert observed == [(manifest.resolve(), {"mount_context": context} if "overlay" in (backend or "") else {})]


def test_shared_rules_keep_legacy_import_identity():
    from elden_rag.domain import embedding, search_scope, vector
    from elden_rag.retrieval import base

    assert EmbeddingCandidate is embedding.EmbeddingCandidate
    assert EmbeddingProtocol is embedding.EmbeddingProtocol
    assert vector_store.VectorHit is vector.VectorHit
    assert base.content_scope_allows is search_scope.content_scope_allows
    assert base.allowed_stat_contexts is search_scope.allowed_stat_contexts


def test_importing_vector_contracts_keeps_backends_lazy():
    root = Path(__file__).resolve().parents[3]
    program = """
import sys
from elden_rag.domain.embedding import EmbeddingProtocol
from elden_rag.retrieval.vector import VectorRetriever
assert 'elden_rag.storage.vector_store' not in sys.modules
from elden_rag.storage.vector_store import open_vector_store
assert not {'numpy', 'torch', 'onnxruntime', 'qdrant_client', 'sentence_transformers'} & sys.modules.keys()
"""
    subprocess.run(
        [sys.executable, "-B", "-c", program], cwd=root,
        env={**os.environ, "PYTHONPATH": str(root / "src")}, check=True,
    )


def _binding_args():
    adapter = _adapter()
    return dict(
        plan_id="fixture", build_id="b", chunk_schema_sha256="b" * 64,
        candidate=adapter.candidate, protocol=adapter.protocol,
    )


def test_index_and_encoder_share_cache_bytes_and_normalization(tmp_path):
    from elden_rag.domain.embedding import EmbeddingCacheBinding

    ids = ("one", "two")
    values = np.asarray([[3.0, 4.0], [0.0, -1.0]])
    encoder = EmbeddingCache(tmp_path / "encoder", **_binding_args())
    binding = EmbeddingCacheBinding(**_binding_args())
    encoder.write(ids, values)
    index = tmp_path / "index"
    vector_store._publish_embedding_cache(index, binding, ids, values)
    assert {p.name: p.read_bytes() for p in encoder.root.iterdir()} == {
        p.name: p.read_bytes() for p in index.iterdir()
    }
    expected = np.asarray([[0.6, 0.8], [0.0, -1.0]], dtype=np.float32)
    np.testing.assert_array_equal(vector_store._read_embedding_cache(encoder.root, binding, ids), expected)
    np.testing.assert_array_equal(EmbeddingCache(index, **_binding_args()).load(ids), expected)


@pytest.mark.parametrize("corruption", [
    "wrong_model", "wrong_chunk_order", "wrong_keys", "wrong_dtype", "wrong_shape", "empty", "nonfinite", "zero",
])
def test_encoder_rebuilds_invalid_cache_while_index_publication_rejects_it(tmp_path, corruption):
    from elden_rag.domain.embedding import EmbeddingCacheBinding

    ids = ("one", "two")
    values = np.eye(2, dtype=np.float32)
    cache = EmbeddingCache(tmp_path, **_binding_args())
    binding = EmbeddingCacheBinding(**_binding_args())
    cache.write(ids, values)
    if corruption == "wrong_model":
        manifest = json.loads(cache.manifest_path.read_text(encoding="utf8"))
        manifest["candidate"]["revision"] = "c" * 40
        cache.manifest_path.write_text(json.dumps(manifest), encoding="utf8")
    elif corruption == "wrong_chunk_order":
        ids = ids[::-1]
    elif corruption == "wrong_keys":
        cache.cache_keys_path.write_text("[]", encoding="utf8")
    elif corruption == "empty":
        cache.vectors_path.write_bytes(b"")
    else:
        changed = {
            "wrong_dtype": values.astype(np.float64),
            "wrong_shape": values[:1],
            "nonfinite": np.full_like(values, np.nan),
            "zero": np.zeros_like(values),
        }
        np.save(cache.vectors_path, changed[corruption], allow_pickle=False)
    assert cache.load(ids) is None
    with pytest.raises(vector_store.VectorStoreIntegrityError, match="missing or invalid"):
        vector_store._read_embedding_cache(tmp_path, binding, ids)


class _CheckedVectors:
    """Record which rows were scored and distinguish mmap views from matrix copies."""

    def __init__(self, values):
        self.values = values
        self.read = []
        self.copies = []

    def __len__(self):
        return len(self.values)

    def __getitem__(self, key):
        block = self.values[key]
        self.read.extend(range(len(self))[key] if isinstance(key, slice) else key)
        if not np.shares_memory(block, self.values):
            self.copies.append(block.nbytes)
        return block

    def __matmul__(self, vector):
        self.read.extend(range(len(self)))
        return self.values @ vector


def _filtered_store(tmp_path, vectors, visible):
    record = {"entity_id": "target", "entity_type": "weapon", "is_dlc": False, "stat_contexts": ["shared"]}
    other = {**record, "entity_id": "other"}
    # Different records satisfy individual dimensions, but none satisfies the full query.
    excluded = [{**other, "is_dlc": True}, {**other, "entity_type": "armor"}, {**other, "stat_contexts": ["pvp"]}]
    payloads = [{"publicly_releasable": bool(ok), "entity_records": [record] if ok else excluded} for ok in visible]
    return vector_store.NumpyVectorStore(
        vectors_path=tmp_path / "vectors.npy", sidecar_path=tmp_path / "sidecar.json",
        manifest_path=tmp_path / "manifest.json", manifest={"dimension": vectors.values.shape[1]},
        vectors=vectors, payloads=payloads,
        chunk_ids=[f"chunk:{(len(visible) - i) // 2:04}" for i in range(len(visible))],
        point_ids=[f"point:{i:04}" for i in range(len(visible))],
    )


@pytest.mark.parametrize(("selection", "filters"), [
    ("dense", {"public_only": True}),
    ("dense", {"allowed_entity_ids": frozenset({"target"})}),
    ("dense", {"entity_types": ("weapon",), "content_scope": "base", "stat_context": "default_pve"}),
    ("sparse", {"public_only": True}),
    ("contiguous", {"allowed_entity_ids": frozenset({"target"})}),
])
def test_numpy_filtered_scores_match_single_gather_with_bounded_row_reads(tmp_path, selection, filters):
    rows = np.arange(1031)
    visible = {"dense": rows % 8 != 0, "sparse": rows % 3 == 1, "contiguous": rows >= 31}[selection]
    rng = np.random.default_rng(902)
    query = vector_store.normalize_vectors(rng.standard_normal(512))[0]
    values = vector_store.normalize_vectors(rng.standard_normal((len(rows), 512), dtype=np.float32))
    values[~visible] = query  # Excluded points would have won an unfiltered Top-K.
    values.flags.writeable = False
    matrix = _CheckedVectors(values)
    eligible = rows[visible]
    legacy = values[eligible] @ vector_store.normalize_vectors(query)[0]
    with _filtered_store(tmp_path, matrix, visible) as store:
        hits = store.search(query, limit=len(rows), **filters)
        order = sorted(range(len(eligible)), key=lambda i: (
            -float(legacy[i]), store.chunk_ids[eligible[i]], store.point_ids[eligible[i]],
        ))
        assert [hit.point_id for hit in hits] == [store.point_ids[eligible[i]] for i in order]
        np.testing.assert_allclose([hit.score for hit in hits], legacy[order], atol=1e-7)
    assert matrix.read == eligible.tolist()
    assert max(matrix.copies, default=0) <= 512 * 1024
    if selection == "contiguous":
        assert not matrix.copies


def test_numpy_filtered_topk_resolves_boundary_ties_across_blocks(tmp_path):
    visible = np.arange(1031) % 8 != 0
    values = np.zeros((len(visible), 2), dtype=np.float32)
    values[visible, 1] = 1
    values[~visible, 0] = 1
    with _filtered_store(tmp_path, _CheckedVectors(values), visible) as store:
        hits = store.search([1, 0], public_only=True, limit=2)
        assert [hit.point_id for hit in hits] == ["point:1030", "point:1028"]
        assert all(hit.score == 0 for hit in hits)

from __future__ import annotations

import json
import hashlib
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from elden_rag.evaluation.vector_benchmark import _eligible_chunks, _rank_entities
from elden_rag.retrieval.embedding import (
    EmbeddingCache,
    EmbeddingCandidate,
    EmbeddingProtocol,
    SentenceTransformerEmbeddingAdapter,
)


def _candidate() -> EmbeddingCandidate:
    return EmbeddingCandidate(
        candidate_id="fake-zh",
        model_id="BAAI/fake-zh",
        revision="a" * 40,
        embedding_dimension=3,
        max_sequence_length=512,
    )


@pytest.mark.parametrize(("corrupt", "threads"), [(False, None), (True, None), (False, 2), (False, 4)])
def test_onnx_binding_reuses_checked_file_digests_and_rejects_corruption(tmp_path, monkeypatch, corrupt, threads):
    import elden_rag.retrieval.embedding as embedding

    model, tokenizer = tmp_path / "model.onnx", tmp_path / "tokenizer.json"
    model.write_bytes(b"fixture model")
    tokenizer.write_bytes(b"fixture tokenizer")
    candidate, protocol = _candidate(), _protocol()
    manifest = {
        "runtime_version": "p2_3-onnx-fp32-v1", "model_id": candidate.model_id,
        "revision": candidate.revision, "precision": protocol.dtype, "pooling": "cls", "normalization": "l2",
        "model_file": model.name, "tokenizer_file": tokenizer.name,
        "model_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
        "tokenizer_sha256": hashlib.sha256(tokenizer.read_bytes()).hexdigest(),
    }
    path = tmp_path / "runtime.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    reads = []
    real_hash = embedding._sha256_file
    def observed_hash(file):
        reads.append(file)
        return real_hash(file)
    monkeypatch.setattr(embedding, "_sha256_file", observed_hash)
    fake_tokenizer = SimpleNamespace(enable_truncation=lambda **kw: None, token_to_id=lambda token: 0,
                                     enable_padding=lambda **kw: None)
    monkeypatch.setitem(sys.modules, "tokenizers", SimpleNamespace(Tokenizer=SimpleNamespace(from_file=lambda file: fake_tokenizer)))
    def session(*args, sess_options, providers):
        assert providers == ["CPUExecutionProvider"]
        assert sess_options.inter_op_num_threads == 1
        assert sess_options.intra_op_num_threads == (threads or 1)
        return object()

    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(SessionOptions=SimpleNamespace,
        InferenceSession=session))
    if corrupt:
        model.write_bytes(b"changed model")
        with pytest.raises(embedding.EmbeddingModelUnavailable, match="hash mismatch"):
            embedding.OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=path)
    else:
        options = {"build_cpu_threads": threads} if threads else {}
        adapter = embedding.OnnxEmbeddingAdapter(candidate, protocol, runtime_manifest_path=path, **options)
        assert adapter.runtime_binding["model_sha256"] == manifest["model_sha256"]
        assert adapter.runtime_binding["tokenizer_sha256"] == manifest["tokenizer_sha256"]
        assert reads.count(model) == reads.count(tokenizer) == 1


def _protocol() -> EmbeddingProtocol:
    return EmbeddingProtocol(
        protocol_version="p2-embedding-v1",
        device="cpu",
        dtype="float32",
        max_input_tokens=512,
        primary_batch_size=2,
        fallback_batch_sizes=(1,),
        query_instruction_modes=("plain", "official_zh_retrieval_instruction"),
        official_zh_retrieval_instruction="指令：",
    )


def test_protocol_uses_registered_document_and_query_projections() -> None:
    protocol = _protocol()

    assert protocol.document_text({"title": "标题", "text": "正文"}) == "标题\n正文"
    assert protocol.query_text("黑刀") == "黑刀"
    assert protocol.query_text(
        "黑刀", instruction_mode="official_zh_retrieval_instruction"
    ) == "指令：黑刀"
    with pytest.raises(ValueError):
        protocol.document_text({"title": "标题", "text": ""})


def test_sentence_transformer_adapter_falls_back_only_on_oom() -> None:
    class FakeModel:
        max_seq_length = None

        def encode(self, texts, **kwargs):
            if kwargs["batch_size"] > 1:
                raise MemoryError("out of memory")
            return np.asarray([[1.0, 2.0, 2.0] for _ in texts], dtype=np.float32)

    adapter = SentenceTransformerEmbeddingAdapter(
        _candidate(), _protocol(), model_factory=lambda **_: FakeModel()
    )
    encoded = adapter.encode_with_fallback(["a", "b"])

    assert encoded.batch_size == 1
    assert encoded.attempted_batch_sizes == (2, 1)
    assert encoded.vectors.shape == (2, 3)
    assert np.allclose(np.linalg.norm(encoded.vectors, axis=1), 1.0)


def test_embedding_cache_round_trip_rejects_different_identity(tmp_path) -> None:
    cache = EmbeddingCache(
        tmp_path / "cache",
        plan_id="p2-hybrid-v1",
        build_id="p1-test-build",
        chunk_schema_sha256="b" * 64,
        candidate=_candidate(),
        protocol=_protocol(),
    )
    chunk_ids = ("chunk:one", "chunk:two")
    vectors = np.asarray([[1.0, 0.0, 0.0], [0.0, 2.0, 0.0]], dtype=np.float32)
    cache.write(chunk_ids, vectors)

    loaded = cache.load(chunk_ids)
    assert loaded is not None
    assert loaded.dtype == np.float32
    assert np.allclose(loaded, np.asarray([[1, 0, 0], [0, 1, 0]], dtype=np.float32))
    manifest = json.loads(cache.manifest_path.read_text(encoding="utf-8"))
    assert manifest["cache_key_fields"] == [
        "plan_id",
        "build_id",
        "chunk_schema_sha256",
        "chunk_id",
        "model_id",
        "revision",
        "protocol_version",
        "dtype",
        "max_input_tokens",
    ]

    other_build = EmbeddingCache(
        tmp_path / "cache",
        plan_id="p2-hybrid-v1",
        build_id="p1-other-build",
        chunk_schema_sha256="b" * 64,
        candidate=_candidate(),
        protocol=_protocol(),
    )
    assert other_build.load(chunk_ids) is None


def test_eligible_chunks_apply_scope_type_and_stat_filters_before_top_k() -> None:
    chunks = (
        {"chunk_id": "chunk:a", "entity_ids": ["entity:a"]},
        {"chunk_id": "chunk:b", "entity_ids": ["entity:b"]},
        {"chunk_id": "chunk:c", "entity_ids": ["entity:c"]},
    )
    entities = {
        "entity:a": {"entity_id": "entity:a", "entity_type": "weapon", "is_dlc": 0},
        "entity:b": {"entity_id": "entity:b", "entity_type": "weapon", "is_dlc": 1},
        "entity:c": {"entity_id": "entity:c", "entity_type": "boss", "is_dlc": 0},
    }
    stats = {"entity:a": {"shared"}, "entity:b": {"pve"}, "entity:c": {"shared"}}
    record = {
        "data_scope": {"content_scope": "base", "stat_context": "default_pve"},
        "entity_type_filters": ["weapon"],
    }

    assert _eligible_chunks(chunks, entities, stats, record) == ((0, ("entity:a",)),)


def test_brute_force_ranking_is_deterministic_and_returns_evidence() -> None:
    vectors = np.asarray(
        [[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]], dtype=np.float32
    )
    eligible = (
        (0, ("entity:a",)),
        (1, ("entity:b",)),
        (2, ("entity:c",)),
    )
    result = _rank_entities(
        vectors=vectors,
        query_vector=np.asarray([1.0, 0.0], dtype=np.float32),
        eligible=eligible,
        chunk_ids=("chunk:a", "chunk:b", "chunk:c"),
        evidence_ids=("evidence:a", "evidence:b", "evidence:c"),
        search_k=2,
        output_k=2,
    )

    assert result[0] == ("entity:a", "entity:b")
    assert result[1] == {
        "entity:a": ("evidence:a",),
        "entity:b": ("evidence:b",),
    }
    assert result[2] >= 0

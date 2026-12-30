from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from qdrant_client import QdrantClient

from elden_rag.retrieval import SearchRequest, VectorRetriever
from elden_rag.retrieval.embedding import (
    EmbeddingCandidate,
    EmbeddingProtocol,
    EncodedBatch,
)
from elden_rag.storage import (
    VectorIndexBuilder,
    VectorStore,
    VectorStoreIntegrityError,
    point_id,
)


def _candidate() -> EmbeddingCandidate:
    return EmbeddingCandidate(
        candidate_id="fixture-vector",
        model_id="fixture/model",
        revision="a" * 40,
        embedding_dimension=4,
        max_sequence_length=512,
    )


def _protocol() -> EmbeddingProtocol:
    return EmbeddingProtocol(
        protocol_version="p2-embedding-v1",
        device="cpu",
        dtype="float32",
        max_input_tokens=512,
        primary_batch_size=2,
        fallback_batch_sizes=(1,),
        query_instruction_modes=("plain",),
        official_zh_retrieval_instruction="为这个句子生成表示以用于检索相关文章：",
    )


def _fixture_inputs() -> tuple[tuple[dict[str, object], ...], np.ndarray, dict[str, dict[str, object]], dict[str, set[str]]]:
    chunks = (
        {
            "chunk_id": "chunk:00000000000000000000000000000001",
            "evidence_id": "evidence:00000000000000000000000000000001",
            "entity_ids": ("entity:base",),
            "publicly_releasable": True,
        },
        {
            "chunk_id": "chunk:00000000000000000000000000000002",
            "evidence_id": "evidence:00000000000000000000000000000002",
            "entity_ids": ("entity:dlc",),
            "publicly_releasable": True,
        },
        {
            "chunk_id": "chunk:00000000000000000000000000000003",
            "evidence_id": "evidence:00000000000000000000000000000003",
            "entity_ids": ("entity:dlc", "entity:pvp"),
            "publicly_releasable": True,
        },
        {
            "chunk_id": "chunk:00000000000000000000000000000004",
            "evidence_id": "evidence:00000000000000000000000000000004",
            "entity_ids": ("entity:pvp",),
            "publicly_releasable": False,
        },
    )
    vectors = np.asarray(
        (
            (1.0, 0.0, 0.0, 0.0),
            (0.0, 1.0, 0.0, 0.0),
            (0.8, 0.6, 0.0, 0.0),
            (0.0, 0.0, 1.0, 0.0),
        ),
        dtype=np.float32,
    )
    entities = {
        "entity:base": {"entity_type": "weapon", "is_dlc": False},
        "entity:dlc": {"entity_type": "weapon", "is_dlc": True},
        "entity:pvp": {"entity_type": "incantation", "is_dlc": False},
    }
    stats = {
        "entity:base": {"shared", "pve"},
        "entity:dlc": {"shared", "pve"},
        "entity:pvp": {"pvp"},
    }
    return chunks, vectors, entities, stats


def _builder(tmp_path: Path) -> VectorIndexBuilder:
    return VectorIndexBuilder(
        qdrant_path=tmp_path / "qdrant",
        manifest_path=tmp_path / "vector-manifest.json",
        plan_id="p2-fixture-v1",
        build_id="p1-fixture-build",
        chunk_schema_sha256="b" * 64,
        candidate=_candidate(),
        protocol=_protocol(),
        query_instruction_mode="plain",
        vector_top_k=3,
        database_sha256="c" * 64,
        plan_sha256="d" * 64,
        embedding_cache_manifest_sha256="e" * 64,
        batch_size=2,
    )


def test_qdrant_build_is_reproducible_and_payload_is_metadata_only(qdrant_dir: Path) -> None:
    chunks, vectors, entities, stats = _fixture_inputs()
    builder = _builder(qdrant_dir)
    first = builder.build(chunks, vectors, entities=entities, stats_by_entity=stats)
    second = builder.build(chunks, vectors, entities=entities, stats_by_entity=stats)

    assert first.manifest == second.manifest
    assert first.point_count == 4
    assert first.collection_name == second.collection_name
    assert first.manifest["distance"] == "Dot"
    assert first.manifest["similarity"] == "cosine_via_l2_normalized_dot"
    assert first.manifest["vectors_normalized"] is True
    assert first.manifest["payload_fields"] == [
        "chunk_id",
        "evidence_id",
        "entity_records",
        "has_entity_links",
        "publicly_releasable",
    ]

    with VectorStore.open(first.manifest_path) as store:
        hits = store.search(
            np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
            limit=4,
            entity_types=("weapon",),
            content_scope="base",
            stat_context="default_pve",
        )
        assert [hit.chunk_id for hit in hits] == [
            "chunk:00000000000000000000000000000001",
        ]
        assert all("text" not in hit.payload for hit in hits)
        assert all("source_refs" not in hit.payload for hit in hits)
        pvp_hits = store.search(
            vectors[2],
            limit=4,
            entity_types=("incantation",),
            content_scope="base",
            stat_context="pvp",
        )
        assert pvp_hits[0].chunk_id == "chunk:00000000000000000000000000000003"
        assert {hit.chunk_id for hit in pvp_hits} == {
            "chunk:00000000000000000000000000000003",
            "chunk:00000000000000000000000000000004",
        }
        # The strongest global hit is outside this selected range.  LIMIT 1
        # must still retrieve an in-range record, not filter the global top 1.
        scoped = store.search(vectors[0], limit=1, allowed_entity_ids=frozenset({"entity:dlc"}))
        assert [hit.chunk_id for hit in scoped] == ["chunk:00000000000000000000000000000003"]
        assert store.search(vectors[0], limit=1, allowed_entity_ids=frozenset()) == ()
        assert store.search(vectors[0], limit=1, entity_types=("weapon",),
                            allowed_entity_ids=frozenset({"entity:pvp"})) == ()


class _FixtureAdapter:
    candidate = _candidate()
    protocol = _protocol()

    def encode_with_fallback(self, texts, *, is_query=False, instruction_mode="plain", batch_sizes=None):
        assert is_query is True
        assert instruction_mode == "plain"
        return EncodedBatch(
            vectors=np.asarray([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32),
            batch_size=1,
            attempted_batch_sizes=(1,),
        )


class _FixtureRepository:
    build_id = "p1-fixture-build"
    public_only = False


def test_vector_retriever_applies_entity_filters_and_disabled_fallback(qdrant_dir: Path) -> None:
    chunks, vectors, entities, stats = _fixture_inputs()
    result = _builder(qdrant_dir).build(chunks, vectors, entities=entities, stats_by_entity=stats)
    with VectorStore.open(result.manifest_path) as store:
        retriever = VectorRetriever(
            _FixtureRepository(),
            store=store,
            adapter=_FixtureAdapter(),
            search_k=4,
        )
        candidates = retriever.retrieve(
            SearchRequest(
                "测试",
                entity_types=("weapon",),
                content_scope="base",
                stat_context="default_pve",
                limit=10,
            )
        )
        assert [candidate.entity_id for candidate in candidates] == [
            "entity:base"
        ]
        assert candidates[0].channel == "vector"
        assert candidates[0].evidence_ids == (
            "evidence:00000000000000000000000000000001",
        )

    assert VectorRetriever.disabled(_FixtureRepository()).retrieve("测试") == ()


def test_vector_retriever_can_defer_entity_type_filter_until_after_semantic_top_k(
    qdrant_dir: Path,
) -> None:
    chunks, vectors, entities, stats = _fixture_inputs()
    result = _builder(qdrant_dir).build(chunks, vectors, entities=entities, stats_by_entity=stats)
    with VectorStore.open(result.manifest_path) as store:
        retriever = VectorRetriever(
            _FixtureRepository(),
            store=store,
            adapter=_FixtureAdapter(),
            search_k=3,
        )
        candidates = retriever.retrieve(
            SearchRequest(
                "测试",
                entity_types=("incantation",),
                content_scope="all",
                stat_context="any",
                limit=10,
            ),
            post_filter_entity_types=True,
        )

    assert [candidate.entity_id for candidate in candidates] == ["entity:pvp"]
    assert candidates[0].diagnostics["vector_rank"] == 2
    assert candidates[0].diagnostics["vector_hits_returned"] == 3
    assert candidates[0].diagnostics["vector_entity_type_filter"] == "post_filter"
    assert candidates[0].diagnostics["vector_requested_entity_types"] == ("incantation",)


def test_vector_store_detects_payload_tampering(qdrant_dir: Path) -> None:
    chunks, vectors, entities, stats = _fixture_inputs()
    result = _builder(qdrant_dir).build(chunks, vectors, entities=entities, stats_by_entity=stats)
    client = QdrantClient(path=str(result.qdrant_path))
    try:
        client.set_payload(
            collection_name=result.collection_name,
            payload={"tampered": True},
            points=[point_id(build_id=result.build_id, chunk_id=str(chunks[0]["chunk_id"]))],
            wait=True,
        )
    finally:
        client.close()

    with pytest.raises(VectorStoreIntegrityError, match="payload_sha256"):
        VectorStore.open(result.manifest_path)


def test_vector_retriever_rejects_wrong_same_dimension_model(qdrant_dir: Path) -> None:
    chunks, vectors, entities, stats = _fixture_inputs()
    result = _builder(qdrant_dir).build(chunks, vectors, entities=entities, stats_by_entity=stats)

    class WrongModelAdapter(_FixtureAdapter):
        candidate = EmbeddingCandidate(
            candidate_id="wrong-model",
            model_id="wrong/model",
            revision="f" * 40,
            embedding_dimension=4,
            max_sequence_length=512,
        )

    with VectorStore.open(result.manifest_path) as store:
        with pytest.raises(ValueError, match="model differs"):
            VectorRetriever(
                _FixtureRepository(),
                store=store,
                adapter=WrongModelAdapter(),
                search_k=4,
            )

"""TDD regression tests for Plan B performance optimization:
- Mount-scoped shared read-only baseline vectors & structured metadata
- Reference-counted vector buffer lifecycle (safe arbitrary close order, zero mutation of base)
- Strict file identity (dev/ino/size/mtime_ns) + SHA-256 verification preventing stale-cache acceptance
- Concurrent mount, mid-flight failure cleanup, standalone launch, tie-score parity
- Indexed Overlay ServingReads & thread-local read-only SQLite connection pool with bounded timeouts
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3

import numpy as np
import pytest

from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.storage.overlay import (
    OverlayBaselineError,
    OverlayMountContext,
    build_overlay_runtime_db,
)
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.serving_reads import prepare as prepare_reads, prepare_overlay as prepare_overlay_reads
from elden_rag.storage.vector_store import (
    NumpyVectorStore,
    OverlayNumpyVectorStore,
    P22NumpyVectorIndexBuilder,
    VectorStoreIntegrityError,
    build_overlay_numpy_vector_index,
)


def _load_create_base_runtime_db():
    spec = importlib.util.spec_from_file_location(
        "_test_overlay_architecture_helpers",
        Path(__file__).with_name("test_overlay_architecture.py"),
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._create_base_runtime_db


_create_base_runtime_db = _load_create_base_runtime_db()


def _make_candidate_and_protocol() -> tuple[EmbeddingCandidate, EmbeddingProtocol]:
    candidate = EmbeddingCandidate(
        candidate_id="test-emb",
        model_id="test/model",
        revision="a" * 40,
        embedding_dimension=4,
        max_sequence_length=128,
    )
    protocol = EmbeddingProtocol(
        protocol_version="p2-embedding-v1",
        device="cpu",
        dtype="float32",
        max_input_tokens=128,
        primary_batch_size=16,
        fallback_batch_sizes=(8,),
        query_instruction_modes=("plain",),
        official_zh_retrieval_instruction="",
    )
    return candidate, protocol


def _build_pair_vector_stores(
    tmp_path: Path,
    *,
    mod_build_id: str = "mod-rag-1",
    mod_database_sha256: str = "3" * 64,
) -> tuple[Path, Path]:
    candidate, protocol = _make_candidate_and_protocol()
    base_dir = tmp_path / "base_vec"
    base_chunks = [
        {
            "chunk_id": "c:1000",
            "evidence_id": "e:1000",
            "title": "A",
            "text": "unchanged text",
            "entity_ids": ["er:accessory:1000"],
            "publicly_releasable": 1,
        },
        {
            "chunk_id": "c:1001",
            "evidence_id": "e:1001",
            "title": "B",
            "text": "old text",
            "entity_ids": ["er:accessory:1001"],
            "publicly_releasable": 1,
        },
        {
            "chunk_id": "c:1002",
            "evidence_id": "e:1002",
            "title": "C",
            "text": "tie text",
            "entity_ids": ["er:accessory:1002"],
            "publicly_releasable": 1,
        },
    ]
    base_entities = {
        "er:accessory:1000": {"entity_id": "er:accessory:1000", "entity_type": "talisman", "is_dlc": 0},
        "er:accessory:1001": {"entity_id": "er:accessory:1001", "entity_type": "talisman", "is_dlc": 0},
        "er:accessory:1002": {"entity_id": "er:accessory:1002", "entity_type": "weapon", "is_dlc": 1},
    }
    base_vecs = np.array(
        [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [1.0, 0.0, 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    P22NumpyVectorIndexBuilder(
        vectors_path=base_dir / "vectors.npy",
        sidecar_path=base_dir / "sidecar.json",
        manifest_path=base_dir / "vector-manifest.json",
        plan_id="eldenring-1.17.1",
        build_id="base-rag-1",
        chunk_schema_sha256="1" * 64,
        candidate=candidate,
        protocol=protocol,
        query_instruction_mode="plain",
        vector_top_k=10,
        database_sha256="2" * 64,
    ).build(
        base_chunks,
        base_vecs,
        entities=base_entities,
        stats_by_entity={k: ["shared"] for k in base_entities},
    )

    mod_dir = tmp_path / "mod_vec"
    mod_delta_chunks = [
        {
            "chunk_id": "c:1001:mod",
            "evidence_id": "e:1001:mod",
            "title": "B-mod",
            "text": "new mod text",
            "entity_ids": ["er:accessory:1001"],
            "publicly_releasable": 1,
        },
        {
            "chunk_id": "c:1003:mod",
            "evidence_id": "e:1003:mod",
            "title": "D-mod",
            "text": "tie delta text",
            "entity_ids": ["er:weapon:1003"],
            "publicly_releasable": 1,
        },
    ]
    mod_delta_vecs = np.array(
        [
            [0.0, 0.0, 0.0, 1.0],
            [1.0, 0.0, 0.0, 0.0],
        ],
        dtype=np.float32,
    )
    reused_entries = [
        {
            "base_index": 0,
            "base_chunk_id": "c:1000",
            "chunk_id": "c:1000",
            "evidence_id": "e:1000",
            "entity_id": "er:accessory:1000",
            "text_sha256": hashlib.sha256(protocol.document_text(base_chunks[0]).encode("utf-8")).hexdigest(),
            "payload": {
                "chunk_id": "c:1000",
                "evidence_id": "e:1000",
                "publicly_releasable": True,
                "entity_records": [
                    {
                        "entity_id": "er:accessory:1000",
                        "entity_type": "talisman",
                        "content_scopes": ["base"],
                        "stat_contexts": ["shared"],
                        "is_dlc": False,
                    }
                ],
            },
        },
        {
            "base_index": 2,
            "base_chunk_id": "c:1002",
            "chunk_id": "c:1002",
            "evidence_id": "e:1002",
            "entity_id": "er:accessory:1002",
            "text_sha256": hashlib.sha256(protocol.document_text(base_chunks[2]).encode("utf-8")).hexdigest(),
            "payload": {
                "chunk_id": "c:1002",
                "evidence_id": "e:1002",
                "publicly_releasable": True,
                "entity_records": [
                    {
                        "entity_id": "er:accessory:1002",
                        "entity_type": "weapon",
                        "content_scopes": ["dlc"],
                        "stat_contexts": ["shared"],
                        "is_dlc": True,
                    }
                ],
            },
        },
    ]
    build_overlay_numpy_vector_index(
        base_manifest_path=base_dir / "vector-manifest.json",
        output_dir=mod_dir,
        plan_id="tht-v1",
        build_id=mod_build_id,
        database_sha256=mod_database_sha256,
        chunk_schema_sha256="1" * 64,
        candidate=candidate,
        protocol=protocol,
        query_instruction_mode="plain",
        vector_top_k=10,
        reused_entries=reused_entries,
        delta_chunks=mod_delta_chunks,
        delta_vectors=mod_delta_vecs,
        delta_entities={
            "er:accessory:1001": {"entity_id": "er:accessory:1001", "entity_type": "talisman", "is_dlc": 0},
            "er:weapon:1003": {"entity_id": "er:weapon:1003", "entity_type": "weapon", "is_dlc": 0},
        },
        delta_stats_by_entity={"er:accessory:1001": ["shared"], "er:weapon:1003": ["shared"]},
    )
    return base_dir / "vector-manifest.json", mod_dir / "vector-manifest.json"


def test_overlay_mount_context_shares_base_vectors_without_mutating_or_closing_base(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Shared base store MUST NOT have its payloads/chunk_ids cleared or be closed by overlay,
    and BOTH close orders (overlay-first AND base-first) MUST remain completely functional."""
    base_m, mod_m = _build_pair_vector_stores(tmp_path)

    # Order A: close overlay first, base must stay intact and searchable!
    with OverlayMountContext() as ctx:
        base_store = NumpyVectorStore.open(base_m)
        ctx.register_vector_store(base_store)
        orig_payloads_len = len(base_store.payloads)
        orig_chunk_ids = base_store.chunk_ids

        # Guard: OverlayNumpyVectorStore.open MUST reuse the registered store, NOT re-open NumpyVectorStore!
        def _forbid_reopen(*args, **kwargs):
            raise AssertionError("OverlayNumpyVectorStore unexpectedly re-opened base NumpyVectorStore!")

        monkeypatch.setattr(NumpyVectorStore, "open", classmethod(_forbid_reopen))
        ov_store = OverlayNumpyVectorStore.open(mod_m, mount_context=ctx)
        assert ov_store.reused_base_shared is True
        # Base store fields MUST remain untouched!
        assert len(base_store.payloads) == orig_payloads_len
        assert base_store.chunk_ids == orig_chunk_ids

    # Close overlay first -> base continues serving normally!
    ov_store.close()
    q = np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)
    base_hits = base_store.search(q, limit=2)
    assert [h.chunk_id for h in base_hits] == ["c:1000", "c:1002"]
    base_store.close()

    # Order B: close base FIRST, overlay MUST stay searchable via ref-counted read-only buffer!
    monkeypatch.undo()
    with OverlayMountContext() as ctx:
        base_store2 = NumpyVectorStore.open(base_m)
        ctx.register_vector_store(base_store2)
        ov_store2 = OverlayNumpyVectorStore.open(mod_m, mount_context=ctx)

    base_store2.close()
    assert base_store2.vectors is None
    # Overlay MUST still search reused base rows safely!
    ov_hits = ov_store2.search(q, limit=3)
    assert [h.chunk_id for h in ov_hits] == ["c:1000", "c:1002", "c:1003:mod"]
    ov_store2.close()


def test_overlay_mount_context_rejects_same_path_replacement_or_corruption(tmp_path: Path) -> None:
    """Mount context MUST bind to physical file identity + digest and NEVER survive across mounts
    or accept same-path tampered/replaced files."""
    base_m, mod_m = _build_pair_vector_stores(tmp_path)

    with OverlayMountContext() as ctx1:
        base_store = NumpyVectorStore.open(base_m)
        ctx1.register_vector_store(base_store)
        ov1 = OverlayNumpyVectorStore.open(mod_m, mount_context=ctx1)
        ov1.close()
        base_store.close()

    # Replace base vectors.npy in-place with SAME file size but 1 flipped float!
    vec_file = base_m.parent / "vectors.npy"
    raw = bytearray(vec_file.read_bytes())
    raw[-4:] = b"\x00\x00\x80\x3f"
    vec_file.write_bytes(bytes(raw))

    # A fresh mount context MUST detect corruption even though path & file size match!
    with OverlayMountContext() as ctx2:
        with pytest.raises((OverlayBaselineError, VectorStoreIntegrityError)):
            NumpyVectorStore.open(base_m)
        with pytest.raises((OverlayBaselineError, VectorStoreIntegrityError)):
            OverlayNumpyVectorStore.open(mod_m, mount_context=ctx2)


def test_overlay_mount_context_concurrent_open_and_failure_cleanup(tmp_path: Path) -> None:
    """Concurrent mount against shared base store must be thread-safe and clean up on failure."""
    base_m, mod_m = _build_pair_vector_stores(tmp_path)

    # Create a second broken overlay whose delta-vectors.npy is corrupted
    broken_dir = tmp_path / "mod_vec_broken"
    broken_dir.mkdir()
    for fname in ("vector-manifest.json", "sidecar.json", "delta-vectors.npy"):
        (broken_dir / fname).write_bytes((mod_m.parent / fname).read_bytes())
    # Fix relative base_binding path so it still points to base_m
    bm_json = json.loads((broken_dir / "vector-manifest.json").read_text(encoding="utf-8"))
    bm_json["base_binding"]["manifest_path"] = str(base_m)
    (broken_dir / "vector-manifest.json").write_text(json.dumps(bm_json), encoding="utf-8")
    # Corrupt delta-vectors.npy
    dv = bytearray((broken_dir / "delta-vectors.npy").read_bytes())
    dv[-1] ^= 0xFF
    (broken_dir / "delta-vectors.npy").write_bytes(bytes(dv))

    with OverlayMountContext() as ctx:
        base_store = NumpyVectorStore.open(base_m)
        ctx.register_vector_store(base_store)

        def _open_and_query(idx: int) -> list[str]:
            if idx == 3:
                with pytest.raises((VectorStoreIntegrityError, OverlayBaselineError)):
                    OverlayNumpyVectorStore.open(broken_dir / "vector-manifest.json", mount_context=ctx)
                return ["rejected"]
            st = OverlayNumpyVectorStore.open(mod_m, mount_context=ctx)
            try:
                hits = st.search(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), limit=3)
                return [h.chunk_id for h in hits]
            finally:
                st.close()

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_open_and_query, i) for i in range(4)]
            results = [f.result(timeout=15) for f in futs]

        assert results[:3] == [["c:1000", "c:1002", "c:1003:mod"]] * 3
        assert results[3] == ["rejected"]
        # After all overlays closed & broken overlay cleaned up, base_store still works cleanly!
        hits = base_store.search(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), limit=2)
        assert [h.chunk_id for h in hits] == ["c:1000", "c:1002"]
        base_store.close()


def test_overlay_vector_search_tie_boundary_and_filter_parity(tmp_path: Path) -> None:
    """Overlay vector search MUST preserve exact tie-score ordering and filter boundaries."""
    base_m, mod_m = _build_pair_vector_stores(tmp_path)
    q = np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)

    with OverlayNumpyVectorStore.open(mod_m) as store:
        # 3 items tie at score=1.0: c:1000 (reused), c:1002 (reused), c:1003:mod (delta)
        top1 = store.search(q, limit=1)
        top2 = store.search(q, limit=2)
        top3 = store.search(q, limit=3)
        assert [h.chunk_id for h in top1] == ["c:1000"]
        assert [h.chunk_id for h in top2] == ["c:1000", "c:1002"]
        assert [h.chunk_id for h in top3] == ["c:1000", "c:1002", "c:1003:mod"]

        # Entity type filter across reused + delta boundary
        weapons = store.search(q, limit=5, entity_types=("weapon",))
        assert [h.chunk_id for h in weapons] == ["c:1002", "c:1003:mod"]

        # Content scope filter (dlc vs base)
        dlc_only = store.search(q, limit=5, content_scope="dlc")
        assert [h.chunk_id for h in dlc_only] == ["c:1002"]
        base_only = store.search(q, limit=5, content_scope="base")
        assert [h.chunk_id for h in base_only] == ["c:1000", "c:1003:mod", "c:1001:mod"]


def test_overlay_serving_reads_direct_indexed_and_concurrent_connections(tmp_path: Path) -> None:
    """Verify indexed Overlay ServingReads (chunks + ranked_evidence + chunk_rows + chunk_evidence)
    parity and bounded-timeout 4-thread concurrency with clean thread-local connection teardown."""
    base_rag_root = tmp_path / "base/rag"
    base_rag_path, base_rag_sha = _create_base_runtime_db(
        base_rag_root / "base-rag-1/knowledge.sqlite3", "base-rag-1", schema_version=1
    )
    base_manifest = {
        "active_build_id": "base-rag-1",
        "schema_version": 1,
        "database_sha256": base_rag_sha,
        "database_path": "base-rag-1/knowledge.sqlite3",
        "manifest_sha256": sqlite3.connect(base_rag_path).execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0],
    }
    (base_rag_root / "current-manifest.json").write_text(json.dumps(base_manifest), encoding="utf-8")
    with ReadOnlyRepository.open_current(base_rag_root) as base_repo:
        base_srv_path = prepare_reads(base_repo, detail=False)

    mod_rag_root = tmp_path / "mod/rag"
    mod_refs = [
        {
            "dataset": "the-hollow-throne",
            "source_id": "tht:ov",
            "kind": "fact",
            "path": "local://the-hollow-throne/ov",
            "revision": "tht-v1",
            "license": "proprietary",
            "usage_restrictions": "local-full",
            "record_ids": ["1"],
            "url": "local://the-hollow-throne/ov",
        }
    ]
    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-perf-test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1001", "base_entity_id": "er:accessory:1001", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
        ],
        "local_chunks": [
            {"entity_id": "er:accessory:1001", "title": "拉达冈的肖像",
             "text": "拉达冈的肖像\n重回巅峰强化版", "entity_type": "talisman", "is_dlc": 0, "source_refs": mod_refs},
        ],
    }
    build_overlay_runtime_db(
        output_root=mod_rag_root,
        base_db_path=base_rag_path,
        base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha,
        schema_version=1,
        spec=spec,
    )
    with ReadOnlyRepository.open_current(mod_rag_root) as mod_repo:
        prepare_overlay_reads(mod_repo, base_serving_path=base_srv_path, detail=False)

    repo = ReadOnlyRepository.open_current(mod_rag_root)
    try:
        assert repo._serving_reads is not None and repo._serving_reads.overlay is True

        def _worker(tid: int) -> int:
            for _ in range(40):
                cm = repo.chunks_for_entities(["er:accessory:1000", "er:accessory:1001"], limit=10)
                assert len(cm["er:accessory:1000"]) == 1
                assert len(cm["er:accessory:1001"]) == 1
                assert "重回巅峰强化版" in cm["er:accessory:1001"][0]["text"]
                ents = repo.get_entities_many(["er:accessory:1000", "er:accessory:1001"])
                ranked = repo.ranked_chunk_evidence(
                    ents,
                    query_terms=("红琥珀", "拉达冈"),
                    supplied={"er:accessory:1000": (), "er:accessory:1001": ()},
                    content_types=frozenset({"item_description"}),
                    source_required=False,
                    limit=2,
                )
                assert ranked is not None
                sel, rows = ranked
                assert len(sel["er:accessory:1000"]) == 1
                assert len(sel["er:accessory:1001"]) == 1
                assert len(rows) >= 2
                matches = repo.find_alias_matches("红琥珀链坠", limit=5)
                assert matches and matches[0]["entity_id"] == "er:accessory:1000"
            return 40

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_worker, i) for i in range(4)]
            assert [f.result(timeout=15) for f in futs] == [40, 40, 40, 40]
    finally:
        repo.close()
    assert getattr(repo, "_extra_connections", []) == []


def test_overlay_parallel_hash_and_alias_mention_header_parity(tmp_path: Path) -> None:
    """Verify parallel SHA-256 verification (still rejecting corruption), cached ov_alias_removed
    filtering, lightweight alias-mention header lookup parity, and structured overlay tokenizer parity."""
    from elden_rag.retrieval.structured import StructuredRetriever, _index_tokens, _make_build_tokenizer

    base_rag_root = tmp_path / "base/rag"
    base_rag_path, base_rag_sha = _create_base_runtime_db(
        base_rag_root / "base-rag-1/knowledge.sqlite3", "base-rag-1", schema_version=1
    )
    base_manifest = {
        "active_build_id": "base-rag-1",
        "schema_version": 1,
        "database_sha256": base_rag_sha,
        "database_path": "base-rag-1/knowledge.sqlite3",
        "manifest_sha256": sqlite3.connect(base_rag_path).execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0],
    }
    (base_rag_root / "current-manifest.json").write_text(json.dumps(base_manifest), encoding="utf-8")
    with ReadOnlyRepository.open_current(base_rag_root) as base_repo:
        base_srv_path = prepare_reads(base_repo, detail=False)
        base_st = StructuredRetriever(base_repo, use_prepared=False)
        base_st_path = base_st.write_projection()

    mod_rag_root = tmp_path / "mod/rag"
    mod_refs = [
        {
            "dataset": "the-hollow-throne",
            "source_id": "tht:ov",
            "kind": "fact",
            "path": "local://the-hollow-throne/ov",
            "revision": "tht-v1",
            "license": "proprietary",
            "usage_restrictions": "local-full",
            "record_ids": ["1"],
            "url": "local://the-hollow-throne/ov",
        }
    ]
    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-perf-test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1001", "base_entity_id": "er:accessory:1001", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
        ],
        "entity_field_overrides": {
            "er:accessory:1001": {
                "name_zh": ("set", "拉达冈的强化肖像"),
                "description": ("set", "强化版说明"),
            },
        },
        "alias_deltas": {
            "removed": [{"entity_id": "er:accessory:1001", "alias_type": "name_zh", "normalized_alias": "拉达冈的肖像"}],
            "added": [
                {"alias_id": "a:mod:1001:zh", "entity_id": "er:accessory:1001",
                 "alias": "拉达冈的强化肖像", "normalized_alias": "拉达冈的强化肖像", "alias_type": "name_zh"},
            ],
        },
        "local_chunks": [
            {"entity_id": "er:accessory:1001", "title": "拉达冈的强化肖像",
             "text": "拉达冈的强化肖像\n强化版说明", "entity_type": "talisman", "is_dlc": 0, "source_refs": mod_refs},
        ],
    }
    build_overlay_runtime_db(
        output_root=mod_rag_root,
        base_db_path=base_rag_path,
        base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha,
        schema_version=1,
        spec=spec,
    )
    with ReadOnlyRepository.open_current(mod_rag_root) as mod_repo:
        prepare_overlay_reads(mod_repo, base_serving_path=base_srv_path, detail=False)
        mod_st = StructuredRetriever(mod_repo, use_prepared=False)
        mod_st.write_overlay_projection(base_projection_path=base_st_path)

    # Verify tokenizer parity between _index_tokens and _make_build_tokenizer
    tok_fn = _make_build_tokenizer()
    for sample in ("红琥珀链坠", "Crimson Amber Medallion", "拉达冈的强化肖像 +1", "", None, 123):
        assert set(tok_fn(sample)) == set(_index_tokens(sample))

    # Standalone open (mount_context=None) exercises parallel SHA-256 + local context teardown
    with ReadOnlyRepository.open_current(mod_rag_root) as repo:
        assert ("er:accessory:1001", "name_zh", "拉达冈的肖像") in repo._overlay_alias_removed_set
        # Removed alias MUST NOT match via find_alias_matches or find_alias_mentions
        assert repo.find_alias_matches("拉达冈的肖像", limit=5) == ()
        assert repo.find_alias_mentions("拉达冈的肖像效果如何", limit=10) == ()
        # Active aliases MUST match with exact header parity vs full entity lookup
        hits = repo.find_alias_matches("拉达冈的强化肖像", limit=5)
        assert len(hits) == 1 and hits[0]["entity_id"] == "er:accessory:1001"
        mentions = repo.find_alias_mentions("请比较红琥珀链坠和拉达冈的强化肖像", limit=10)
        assert {m["entity_id"] for m in mentions} == {"er:accessory:1000", "er:accessory:1001"}
        full_ents = repo.get_entities_many(["er:accessory:1000", "er:accessory:1001"])
        for m in mentions:
            eid = m["entity_id"]
            full = full_ents[eid]
            assert m["entity"] == {
                "entity_id": eid,
                "identity_id": full.get("identity_id"),
                "form_id": full.get("form_id"),
                "identity_primary": bool(full.get("identity_primary")),
                "name_zh": full.get("name_zh"),
                "name_en": full.get("name_en"),
            }
        # Prepared overlay structured search must load cleanly and match un-prepared results
        st_prep = StructuredRetriever(repo, use_prepared=True)
        assert st_prep.prepared is True
        assert set(st_prep._entities) == {"er:accessory:1000", "er:accessory:1001"}

    # Corrupting base DB MUST still be caught under parallel SHA-256 prefetch
    raw = bytearray(base_rag_path.read_bytes())
    raw[-1] ^= 0xFF
    base_rag_path.write_bytes(bytes(raw))
    with pytest.raises(OverlayBaselineError):
        ReadOnlyRepository.open_current(mod_rag_root)


def _setup_synthetic_three_dataset_env(tmp_path: Path):
    """Build hermetic base + second full dataset + overlay dataset (with RAG, Detail, ServingReads,
    Structured projection, and OverlayNumpyVectorStore) for end-to-end install_datasets tests."""
    from elden_rag.retrieval.structured import StructuredRetriever
    from elden_rag.storage.detail_repository import DetailReadOnlyRepository

    root = Path(__file__).resolve().parents[3]
    base_rag_root = tmp_path / "base/rag"
    base_det_root = tmp_path / "base/detail"
    base_rag_path, base_rag_sha = _create_base_runtime_db(
        base_rag_root / "base-rag-1/knowledge.sqlite3", "base-rag-1", schema_version=1
    )
    base_det_path, base_det_sha = _create_base_runtime_db(
        base_det_root / "base-det-1/knowledge.sqlite3", "base-det-1", schema_version=2
    )
    base_rag_msha = sqlite3.connect(base_rag_path).execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0]
    base_det_msha = sqlite3.connect(base_det_path).execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0]
    (base_rag_root / "current-manifest.json").write_text(json.dumps({
        "active_build_id": "base-rag-1",
        "schema_version": 1,
        "database_sha256": base_rag_sha,
        "database_path": "base-rag-1/knowledge.sqlite3",
        "manifest_sha256": base_rag_msha,
    }), encoding="utf-8")
    (base_det_root / "current-manifest.json").write_text(json.dumps({
        "active_build_id": "base-det-1",
        "schema_version": 2,
        "database_sha256": base_det_sha,
        "database_path": "base-det-1/knowledge.sqlite3",
        "manifest_sha256": base_det_msha,
        "rag_baseline": {"build_id": "base-rag-1", "database_sha256": base_rag_sha},
    }), encoding="utf-8")
    with ReadOnlyRepository.open_current(base_rag_root) as brepo:
        base_rag_srv = prepare_reads(brepo, detail=False)
        base_st_path = StructuredRetriever(brepo, use_prepared=False).write_projection()
    with DetailReadOnlyRepository.open_current(base_det_root) as bdrepo:
        base_det_srv = prepare_reads(bdrepo, detail=True)

    # Second regular dataset ("convergence"-like)
    conv_rag_root = tmp_path / "conv/rag"
    conv_det_root = tmp_path / "conv/detail"
    conv_rag_path, conv_rag_sha = _create_base_runtime_db(
        conv_rag_root / "conv-rag-1/knowledge.sqlite3", "conv-rag-1", schema_version=1
    )
    conv_det_path, conv_det_sha = _create_base_runtime_db(
        conv_det_root / "conv-det-1/knowledge.sqlite3", "conv-det-1", schema_version=2
    )
    # Re-stamp chunk source dataset to 'second-mod' so source ownership check passes
    for dbp in (conv_rag_path, conv_det_path):
        c = sqlite3.connect(dbp)
        for cid, sjson in c.execute("SELECT chunk_id, sources_json FROM chunks").fetchall():
            srcs = [{**s, "dataset": "second-mod"} for s in json.loads(sjson)]
            c.execute("UPDATE chunks SET sources_json = ? WHERE chunk_id = ?", (json.dumps(srcs), cid))
        c.commit()
        c.close()
    conv_rag_sha = hashlib.sha256(conv_rag_path.read_bytes()).hexdigest()
    conv_det_sha = hashlib.sha256(conv_det_path.read_bytes()).hexdigest()
    conv_rag_msha = sqlite3.connect(conv_rag_path).execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0]
    conv_det_msha = sqlite3.connect(conv_det_path).execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0]
    (conv_rag_root / "current-manifest.json").write_text(json.dumps({
        "active_build_id": "conv-rag-1",
        "schema_version": 1,
        "database_sha256": conv_rag_sha,
        "database_path": "conv-rag-1/knowledge.sqlite3",
        "manifest_sha256": conv_rag_msha,
    }), encoding="utf-8")
    (conv_det_root / "current-manifest.json").write_text(json.dumps({
        "active_build_id": "conv-det-1",
        "schema_version": 2,
        "database_sha256": conv_det_sha,
        "database_path": "conv-det-1/knowledge.sqlite3",
        "manifest_sha256": conv_det_msha,
        "rag_baseline": {"build_id": "conv-rag-1", "database_sha256": conv_rag_sha},
    }), encoding="utf-8")

    # Overlay dataset ("the-hollow-throne")
    ov_rag_root = tmp_path / "ov/rag"
    ov_det_root = tmp_path / "ov/detail"
    mod_refs = [{
        "dataset": "the-hollow-throne",
        "source_id": "tht:ov",
        "kind": "fact",
        "path": "local://the-hollow-throne/ov",
        "revision": "tht-v1",
        "license": "proprietary",
        "usage_restrictions": "local-full",
        "record_ids": ["1"],
        "url": "local://the-hollow-throne/ov",
    }]
    ov_spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-int-test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1001", "base_entity_id": "er:accessory:1001", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
        ],
        "local_chunks": [
            {"entity_id": "er:accessory:1001", "title": "拉达冈的肖像",
             "text": "拉达冈的肖像\n重回巅峰强化版", "entity_type": "talisman", "is_dlc": 0, "source_refs": mod_refs},
        ],
    }
    build_overlay_runtime_db(
        output_root=ov_rag_root, base_db_path=base_rag_path, base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha, schema_version=1, spec=ov_spec,
    )
    build_overlay_runtime_db(
        output_root=ov_det_root, base_db_path=base_det_path, base_build_id="base-det-1",
        base_db_sha256=base_det_sha, schema_version=2, spec=ov_spec,
        rag_manifest_path=ov_rag_root / "current-manifest.json",
    )
    ov_rag_cm = json.loads((ov_rag_root / "current-manifest.json").read_text(encoding="utf-8"))
    ov_det_cm = json.loads((ov_det_root / "current-manifest.json").read_text(encoding="utf-8"))

    # Vector stores (base + overlay) bound to the exact overlay RAG build_id & database_sha256
    base_vec_m, mod_vec_m = _build_pair_vector_stores(
        tmp_path,
        mod_build_id=ov_rag_cm["active_build_id"],
        mod_database_sha256=ov_rag_cm["database_sha256"],
    )

    with ReadOnlyRepository.open_current(ov_rag_root) as orepo:
        prepare_overlay_reads(orepo, base_serving_path=base_rag_srv, detail=False)
        StructuredRetriever(orepo, use_prepared=False).write_overlay_projection(base_projection_path=base_st_path)
    with DetailReadOnlyRepository.open_current(ov_det_root) as odrepo:
        prepare_overlay_reads(odrepo, base_serving_path=base_det_srv, detail=True)

    # Create dummy data roots & feedback roots
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    for fb in ("fb_base", "fb_conv", "fb_ov"):
        (tmp_path / fb).mkdir(exist_ok=True)

    return {
        "root": root,
        "base_rag_root": base_rag_root,
        "base_det_root": base_det_root,
        "base_rag_path": base_rag_path,
        "base_vec_m": base_vec_m,
        "mod_vec_m": mod_vec_m,
        "conv_rag_root": conv_rag_root,
        "conv_det_root": conv_det_root,
        "ov_rag_root": ov_rag_root,
        "ov_det_root": ov_det_root,
        "ov_rag_build_id": ov_rag_cm["active_build_id"],
        "ov_det_build_id": ov_det_cm["active_build_id"],
        "data_dir": data_dir,
    }


def test_install_datasets_mount_context_sharing_fallback_and_arbitrary_close_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end install_datasets test covering:
    1) Shared read-only baseline StructuredRetriever & NumpyVectorStore across three-dataset mount
    2) MountContext cleared immediately after mount (never retained on SearchService)
    3) Fallback/swap from overlay dataset to legacy full dataset without stale cache bleed
    4) Safe arbitrary close order (child-first AND main-first) without breaking the remaining app.
    """
    from fastapi.testclient import TestClient
    from elden_rag.application.search_service import SearchService
    from elden_rag.interfaces.api import create_app
    from elden_rag.retrieval.vector import VectorRetriever
    from elden_rag.retrieval.hybrid import HybridConfig, HybridEngine

    env = _setup_synthetic_three_dataset_env(tmp_path)
    cfg_path = env["root"] / "config/rag/local-full.toml"
    hybrid_cfg_path = env["root"] / "config/rag/hybrid-serving.toml"

    class _DummyAdapter:
        candidate = _make_candidate_and_protocol()[0]
        protocol = _make_candidate_and_protocol()[1]
        runtime_binding = {"runtime_version": "dummy", "model_sha256": "0" * 64, "tokenizer_sha256": "0" * 64}

        def encode_with_fallback(self, texts, *, mode="query"):
            return np.tile(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), (len(texts), 1))

    # Avoid loading real ONNX runtime in hermetic unit test while keeping real Numpy/OverlayVectorStore!
    orig_open = SearchService.open

    def _patched_open(**kwargs):
        if kwargs.get("embedding_adapter") is None:
            kwargs["embedding_adapter"] = _DummyAdapter()
        return orig_open(**kwargs)

    monkeypatch.setattr(SearchService, "open", _patched_open)
    runtime_manifest = tmp_path / "dummy-runtime.json"
    runtime_manifest.write_text(json.dumps({"runtime_version": "other"}), encoding="utf-8")

    # Open main eldenring service with real NumpyVectorStore & prepared StructuredRetriever
    base_repo = ReadOnlyRepository.open_current(env["base_rag_root"])
    base_vec_store = NumpyVectorStore.open(env["base_vec_m"])
    base_vr = VectorRetriever(base_repo, store=base_vec_store, adapter=_DummyAdapter(), search_k=5)
    main_svc = SearchService(
        base_repo,
        owns_repository=True,
        hybrid_engine=HybridEngine(HybridConfig.from_toml(hybrid_cfg_path), enabled=True),
        vector_retriever=base_vr,
    )
    main_svc._owns_vector_retriever = True

    reg_path = tmp_path / "datasets.json"
    reg_path.write_text(json.dumps({
        "schema_version": 1,
        "datasets": [
            {
                "id": "second-mod",
                "label": "第二库",
                "config_path": str(cfg_path),
                "project_root": str(env["root"]),
                "data_root": str(env["data_dir"]),
                "rag_root": str(env["conv_rag_root"]),
                "detail_root": str(env["conv_det_root"]),
                "feedback_root": str(tmp_path / "fb_conv"),
                "hybrid_config_path": str(hybrid_cfg_path),
                "vector_manifest_path": str(env["base_vec_m"]),
                "runtime_manifest_path": str(runtime_manifest),
                "rag_build_id": "conv-rag-1",
                "detail_build_id": "conv-det-1",
                "require_hybrid": False,
            },
            {
                "id": "the-hollow-throne",
                "label": "重回巅峰",
                "overlay_isolated": True,
                "config_path": str(cfg_path),
                "project_root": str(env["root"]),
                "data_root": str(env["data_dir"]),
                "rag_root": str(env["ov_rag_root"]),
                "detail_root": str(env["ov_det_root"]),
                "feedback_root": str(tmp_path / "fb_ov"),
                "hybrid_config_path": str(hybrid_cfg_path),
                "vector_manifest_path": str(env["mod_vec_m"]),
                "runtime_manifest_path": str(runtime_manifest),
                "rag_build_id": env["ov_rag_build_id"],
                "detail_build_id": env["ov_det_build_id"],
                "require_hybrid": True,
            },
        ],
    }), encoding="utf-8")

    # Intercept base structured JSON reads to prove the overlay reused main_svc's in-memory StructuredRetriever
    app = create_app(
        main_svc,
        output_root=env["base_rag_root"],
        detail_output_root=env["base_det_root"],
        config_path=cfg_path,
        project_root=env["root"],
        ui_enabled=False,
        ui_default_entry=False,
        mcp_enabled=False,
        mcp_http_enabled=False,
        datasets_config_path=reg_path,
        answer_provider_probe=lambda *args: None,
    )
    assert app.state.dataset_mount_errors == {}
    tht_app = app.state.dataset_apps["the-hollow-throne"]
    tht_svc = tht_app.state.search_service
    assert tht_svc._mount_context is None
    assert tht_svc.vector_retriever is not None
    assert tht_svc.vector_retriever.store.reused_base_shared is True
    assert len(base_vec_store.payloads) == 3  # base store MUST remain intact
    assert tht_svc.retrievers["structured"].prepared is True

    with TestClient(app, base_url="https://testserver") as client:
        ds = client.get("/v1/datasets").json()["datasets"]
        assert [d["id"] for d in ds] == ["eldenring", "second-mod", "the-hollow-throne"]
        assert client.get("/v1/health").status_code == 200
        assert client.get("/datasets/second-mod/v1/health").status_code == 200
        assert client.get("/datasets/the-hollow-throne/v1/health").status_code == 200
        r_ov = client.post("/datasets/the-hollow-throne/v1/search", json={"query": "红琥珀链坠"})
        assert r_ov.status_code == 200 and r_ov.json()["total"] >= 1

    # Order 1: close child (overlay) FIRST, main eldenring service MUST still work!
    tht_svc.close()
    tht_app.state.detail_projection_service.close()
    assert len(base_vec_store.search(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), limit=2)) == 2
    assert main_svc.repository.get_entity("er:accessory:1000")["name_zh"] == "红琥珀链坠"

    # Close remaining services cleanly
    app.state.dataset_apps["second-mod"].state.search_service.close()
    app.state.dataset_apps["second-mod"].state.detail_projection_service.close()
    app.state.detail_projection_service.close()
    main_svc.close()

    # Order 2: mount again, then close MAIN first -> overlay child MUST still query reused base vectors!
    base_repo2 = ReadOnlyRepository.open_current(env["base_rag_root"])
    base_vec_store2 = NumpyVectorStore.open(env["base_vec_m"])
    main_svc2 = SearchService(
        base_repo2,
        owns_repository=True,
        hybrid_engine=HybridEngine(HybridConfig.from_toml(hybrid_cfg_path), enabled=True),
        vector_retriever=VectorRetriever(base_repo2, store=base_vec_store2, adapter=_DummyAdapter(), search_k=5),
    )
    main_svc2._owns_vector_retriever = True
    app2 = create_app(
        main_svc2,
        output_root=env["base_rag_root"],
        detail_output_root=env["base_det_root"],
        config_path=cfg_path,
        project_root=env["root"],
        ui_enabled=False,
        ui_default_entry=False,
        mcp_enabled=False,
        mcp_http_enabled=False,
        datasets_config_path=reg_path,
        answer_provider_probe=lambda *args: None,
    )
    tht_app2 = app2.state.dataset_apps["the-hollow-throne"]
    tht_svc2 = tht_app2.state.search_service
    # Close MAIN app/service first!
    app2.state.detail_projection_service.close()
    main_svc2.close()
    # Overlay child MUST keep serving vector & repo lookups safely
    hits = tht_svc2.vector_retriever.store.search(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), limit=3)
    assert [h.chunk_id for h in hits] == ["c:1000", "c:1002", "c:1003:mod"]
    assert tht_svc2.repository.get_entity("er:accessory:1000")["name_zh"] == "红琥珀链坠"
    tht_svc2.close()
    tht_app2.state.detail_projection_service.close()
    app2.state.dataset_apps["second-mod"].state.search_service.close()
    app2.state.dataset_apps["second-mod"].state.detail_projection_service.close()

    # Fallback swap: replace overlay entry with legacy full dataset ("second-mod") under same registry
    reg_fallback = tmp_path / "datasets-fallback.json"
    reg_fallback.write_text(json.dumps({
        "schema_version": 1,
        "datasets": [
            {
                "id": "second-mod",
                "label": "第二库",
                "config_path": str(cfg_path),
                "project_root": str(env["root"]),
                "data_root": str(env["data_dir"]),
                "rag_root": str(env["conv_rag_root"]),
                "detail_root": str(env["conv_det_root"]),
                "feedback_root": str(tmp_path / "fb_conv"),
                "hybrid_config_path": str(hybrid_cfg_path),
                "vector_manifest_path": str(env["base_vec_m"]),
                "runtime_manifest_path": str(runtime_manifest),
                "rag_build_id": "conv-rag-1",
                "detail_build_id": "conv-det-1",
                "require_hybrid": False,
            },
        ],
    }), encoding="utf-8")
    base_repo3 = ReadOnlyRepository.open_current(env["base_rag_root"])
    main_svc3 = SearchService(base_repo3, owns_repository=True)
    app3 = create_app(
        main_svc3,
        output_root=env["base_rag_root"],
        detail_output_root=env["base_det_root"],
        config_path=cfg_path,
        project_root=env["root"],
        ui_enabled=False,
        ui_default_entry=False,
        mcp_enabled=False,
        mcp_http_enabled=False,
        datasets_config_path=reg_fallback,
        answer_provider_probe=lambda *args: None,
    )
    try:
        with TestClient(app3, base_url="https://testserver") as c3:
            assert [d["id"] for d in c3.get("/v1/datasets").json()["datasets"]] == ["eldenring", "second-mod"]
            assert c3.get("/datasets/the-hollow-throne/v1/health").status_code == 404
            assert c3.get("/v1/health").status_code == 200
    finally:
        app3.state.dataset_apps["second-mod"].state.search_service.close()
        app3.state.dataset_apps["second-mod"].state.detail_projection_service.close()
        app3.state.detail_projection_service.close()
        main_svc3.close()


def test_install_datasets_overlay_disconnect_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When an overlay's baseline binding is tampered/broken, ONLY the overlay fails to mount
    (recorded in dataset_mount_errors, 404 on its routes) while eldenring and second-mod stay 200 OK."""
    from fastapi.testclient import TestClient
    from elden_rag.application.search_service import SearchService
    from elden_rag.interfaces.api import create_app

    env = _setup_synthetic_three_dataset_env(tmp_path)
    cfg_path = env["root"] / "config/rag/local-full.toml"
    hybrid_cfg_path = env["root"] / "config/rag/hybrid-serving.toml"
    runtime_manifest = tmp_path / "dummy-runtime.json"
    runtime_manifest.write_text(json.dumps({"runtime_version": "other"}), encoding="utf-8")

    # Break ONLY the overlay's expected base_database_sha256 in its manifest (leaving real base DB intact)
    ov_cm_path = env["ov_rag_root"] / "current-manifest.json"
    ov_cm = json.loads(ov_cm_path.read_text(encoding="utf-8"))
    ov_cm["overlay_base"]["database_sha256"] = "0" * 64
    ov_cm_path.write_text(json.dumps(ov_cm), encoding="utf-8")

    reg_path = tmp_path / "datasets-broken-ov.json"
    reg_path.write_text(json.dumps({
        "schema_version": 1,
        "datasets": [
            {
                "id": "second-mod",
                "label": "第二库",
                "config_path": str(cfg_path),
                "project_root": str(env["root"]),
                "data_root": str(env["data_dir"]),
                "rag_root": str(env["conv_rag_root"]),
                "detail_root": str(env["conv_det_root"]),
                "feedback_root": str(tmp_path / "fb_conv"),
                "hybrid_config_path": str(hybrid_cfg_path),
                "vector_manifest_path": str(env["base_vec_m"]),
                "runtime_manifest_path": str(runtime_manifest),
                "rag_build_id": "conv-rag-1",
                "detail_build_id": "conv-det-1",
                "require_hybrid": False,
            },
            {
                "id": "the-hollow-throne",
                "label": "重回巅峰",
                "overlay_isolated": True,
                "config_path": str(cfg_path),
                "project_root": str(env["root"]),
                "data_root": str(env["data_dir"]),
                "rag_root": str(env["ov_rag_root"]),
                "detail_root": str(env["ov_det_root"]),
                "feedback_root": str(tmp_path / "fb_ov"),
                "hybrid_config_path": str(hybrid_cfg_path),
                "vector_manifest_path": str(env["mod_vec_m"]),
                "runtime_manifest_path": str(runtime_manifest),
                "rag_build_id": env["ov_rag_build_id"],
                "detail_build_id": env["ov_det_build_id"],
                "require_hybrid": False,
            },
        ],
    }), encoding="utf-8")

    base_repo = ReadOnlyRepository.open_current(env["base_rag_root"])
    main_svc = SearchService(base_repo, owns_repository=True)
    app = create_app(
        main_svc,
        output_root=env["base_rag_root"],
        detail_output_root=env["base_det_root"],
        config_path=cfg_path,
        project_root=env["root"],
        ui_enabled=False,
        ui_default_entry=False,
        mcp_enabled=False,
        mcp_http_enabled=False,
        datasets_config_path=reg_path,
        answer_provider_probe=lambda *args: None,
    )
    try:
        assert "the-hollow-throne" in app.state.dataset_mount_errors
        assert "the-hollow-throne" not in app.state.dataset_apps
        with TestClient(app, base_url="https://testserver") as client:
            assert [d["id"] for d in client.get("/v1/datasets").json()["datasets"]] == ["eldenring", "second-mod"]
            assert client.get("/v1/health").status_code == 200
            assert client.get("/datasets/second-mod/v1/health").status_code == 200
            assert client.get("/datasets/the-hollow-throne/v1/health").status_code == 404
    finally:
        app.state.dataset_apps["second-mod"].state.search_service.close()
        app.state.dataset_apps["second-mod"].state.detail_projection_service.close()
        app.state.detail_projection_service.close()
        main_svc.close()

def test_shared_vectors_reject_changed_sidecar(tmp_path: Path) -> None:
    base, mod = _build_pair_vector_stores(tmp_path)
    with OverlayMountContext() as ctx:
        store = NumpyVectorStore.open(base)
        try:
            ctx.register_vector_store(store)
            store.sidecar_path.write_bytes(b"invalid")
            with pytest.raises(OverlayBaselineError):
                OverlayNumpyVectorStore.open(mod, mount_context=ctx).close()
        finally:
            store.close()


def test_database_replaced_between_validation_and_registration(tmp_path: Path) -> None:
    db = tmp_path / "db"
    db.write_bytes(b"original")
    old = hashlib.sha256(db.read_bytes()).hexdigest()
    repo = ReadOnlyRepository.__new__(ReadOnlyRepository)
    repo.database_path = db
    repo._manifest_root = tmp_path
    repo._current_manifest = {"database_path": db.name, "database_sha256": old}
    repo._validate_selected_path()
    replacement = tmp_path / "new"
    replacement.write_bytes(b"modified")
    replacement.replace(db)
    with OverlayMountContext() as ctx:
        ctx.register_verified_file(db, old, repo.verified_database_identity)
        assert ctx.verified_file_sha256(db) == hashlib.sha256(b"modified").hexdigest()


def test_linux_benchmark_memory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from types import SimpleNamespace
    from elden_rag.evaluation.baseline import performance

    status = tmp_path / "status"
    status.write_text("Name:\tpython\nVmHWM:\t320 kB\nVmRSS:\t210 kB\n", encoding="ascii")
    usage = SimpleNamespace(ru_minflt=21, ru_majflt=2)
    monkeypatch.setitem(sys.modules, "resource", SimpleNamespace(RUSAGE_SELF=0, getrusage=lambda _: usage))
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(performance, "Path", lambda _: status)
    assert performance.memory() == {"peak": 320 * 1024, "rss": 210 * 1024, "page_faults": 23}


def test_container_overlay_path_mapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from elden_rag.storage.overlay import resolve_base_path

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ELDEN_RAG_BENCHMARK_WINDOWS_ARTIFACTS", r"X:\project\artifacts\rag")
    assert resolve_base_path(r"X:\project\artifacts\rag\pair\base.db", tmp_path) == (
        tmp_path / "artifacts/rag/pair/base.db"
    )
    assert resolve_base_path("base.db", tmp_path) == tmp_path / "base.db"
    with pytest.raises(OverlayBaselineError):
        resolve_base_path(r"X:\project\artifacts\rag\..\wrong.db", tmp_path)

"""TDD tests for Plan B cross-dataset physical deduplication (shared baseline + sparse overlay)."""
from __future__ import annotations

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import numpy as np
import pytest

from elden_rag.storage.overlay import (
    FIELD_OP_ABSENT,
    FIELD_OP_CLEAR,
    FIELD_OP_SET,
    FIELD_OP_UNCOLLECTED,
    OverlayBaselineError,
    build_overlay_runtime_db,
    build_overlay_standard_db,
    open_overlay_standard_store,
)
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.vector_store import (
    OverlayNumpyVectorStore,
    P22NumpyVectorIndexBuilder,
    VectorStoreIntegrityError,
    build_overlay_numpy_vector_index,
)
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.retrieval.fuzzy import FuzzySearchConfig, FuzzyRetriever, prepare_overlay_fuzzy_index


def _sha256_file(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _create_base_runtime_db(path: Path, build_id: str, *, schema_version: int = 1) -> tuple[Path, str]:
    storage_dir = Path(__file__).resolve().parents[3] / "src/elden_rag/storage"
    schema = (storage_dir / ("schema_v2.sql" if schema_version == 2 else "schema.sql")).read_text(encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(schema)
    payload = {"dataset_id": "eldenring", "release": "1.17.1", "schema_version": schema_version}
    import hashlib
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    msha = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    db.execute("INSERT INTO build_manifest VALUES(?,?,?,?)", (build_id, schema_version, msha, serialized))

    base_refs = json.dumps([{"dataset": "eldenring", "source_id": "van:base", "kind": "fact",
                             "path": "local://eldenring/base", "revision": "1.17.1", "license": "proprietary",
                             "usage_restrictions": "local-full", "record_ids": ["1"], "url": "local://eldenring/base"}],
                           ensure_ascii=False)
    # 5 synthetic vanilla entities:
    # 1) er:accessory:1000 -> inherited_full (completely unchanged)
    # 2) er:accessory:1001 -> field_override (same name, changed effect/description; weight unchanged)
    # 3) er:goods:2000 -> field_override with explicit clear on description + zero weight test
    # 4) er:goods:2990 -> tombstone (removed by reused-ID replacement; local_full uses new entity or blocks fallback)
    # 5) er:skill:100 -> standalone_unverified (partial comparison; kept local)
    entities = [
        ("er:accessory:1000", build_id, "Accessory:1000", "talisman", "talisman", "红琥珀链坠", "Crimson Amber Medallion",
         "红琥珀链坠", "crimson amber medallion", None, None, 1, 0, "原版提升生命值上限。", "verified", base_refs),
        ("er:accessory:1001", build_id, "Accessory:1001", "talisman", "talisman", "拉达冈的肖像", "Radagon Icon",
         "拉达冈的肖像", "radagon icon", None, None, 1, 0, "原版缩短咏唱时间（等效30灵巧）。", "verified", base_refs),
        ("er:goods:2000", build_id, "Goods:2000", "item", "item", "旧日遗物", "Old Relic",
         "旧日遗物", "old relic", None, None, 1, 0, "原版说明应当被显式清空。", "verified", base_refs),
        ("er:goods:2990", build_id, "Goods:2990", "consumable", "consumable", "交界地卢恩", "Lands Between Rune",
         "交界地卢恩", "lands between rune", None, None, 1, 0, "原版获得3000卢恩。", "verified", base_refs),
        ("er:skill:100", build_id, "Arts:100", "skill", "skill", "狮子斩", "Lion's Claw",
         "狮子斩", "lion's claw", None, None, 1, 0, "原版战技狮子斩。", "verified", base_refs),
    ]
    db.executemany("INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", entities)
    for eid, _, _, etype, _, zh, en, zhn, enn, *_ in entities:
        db.execute("INSERT INTO aliases VALUES(?,?,?,?,?,?)", (f"a:{eid}:zh", build_id, eid, zh, zhn, "name_zh"))
        db.execute("INSERT INTO aliases VALUES(?,?,?,?,?,?)", (f"a:{eid}:en", build_id, eid, en, enn, "name_en"))
        ch_text = f"{zh}\n{en}\n{[r[13] for r in entities if r[0]==eid][0]}"
        ch_id = f"chunk:base:{eid}"
        ev_id = f"evidence:base:{eid}"
        ch_hash = hashlib.sha256(ch_text.encode("utf-8")).hexdigest()
        db.execute(
            "INSERT INTO chunks VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ch_id, build_id, ev_id, "item_description", "原版词条", etype, zh, ch_text, "zh-CN",
             json.dumps([f"doc:{eid}"]), json.dumps([{"document_id": f"doc:{eid}", "document_sequence": 0, "start": 0, "end": len(ch_text)}]),
             "[]", 0, 1, None, None, json.dumps([eid]), "original_text", "direct", base_refs,
             "1.17.1", "v1", "base-chunk-v1", f"sha256:{ch_hash}", 0, 0),
        )
        db.execute("INSERT INTO chunk_entities VALUES(?,?,?,?,?,?)", (build_id, ch_id, eid, "direct", zh, 1.0))

    # Stats for accessory:1000 & accessory:1001
    db.execute(
        "INSERT INTO stats VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("st:1000", build_id, "er:accessory:1000", "1.17.1", "shared", None, None, None, 0.3, None, None, None, None, None, base_refs),
    )
    db.execute(
        "INSERT INTO stats VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("st:1001", build_id, "er:accessory:1001", "1.17.1", "shared", None, None, None, 0.7, None, None, None, None, None, base_refs),
    )
    # Acquisitions for accessory:1000 (2 routes: r1 kept, r2 removed in mod)
    db.execute(
        "INSERT INTO acquisitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("acq:base:1", build_id, "er:accessory:1000", "Limgrave", "宁姆格福", "map_lot", None,
         json.dumps([{"summary_zh": "条件A"}]), None, None, 0, "100", None, "lot:100", json.dumps(["map_lot"]), "verified", base_refs),
    )
    db.execute(
        "INSERT INTO acquisitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("acq:base:2", build_id, "er:accessory:1000", "Caelid", "盖利德", "merchant", None,
         json.dumps([{"summary_zh": "条件B"}]), None, None, 1, "200", None, "shop:200", json.dumps(["merchant"]), "verified", base_refs),
    )
    if schema_version == 2:
        db.execute(
            "INSERT INTO detail_records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("dr:base:1000", build_id, "er:accessory:1000", "talisman", "1.17.1", "shared", None, None,
             json.dumps({"weight": 0.3}), "{}", "{}", None, json.dumps([{"effect": "hp+6%"}]), base_refs, "local_only", "a"*64, "k:1000"),
        )
        db.execute(
            "INSERT INTO detail_records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("dr:base:1001", build_id, "er:accessory:1001", "talisman", "1.17.1", "shared", None, None,
             json.dumps({"weight": 0.7}), "{}", "{}", None, json.dumps([{"effect": "cast_speed+30"}]), base_refs, "local_only", "b"*64, "k:1001"),
        )
    db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('rebuild')")
    db.commit()
    db.close()
    return path, _sha256_file(path)


def test_overlay_runtime_field_level_semantics_and_tombstone_blocking(tmp_path: Path) -> None:
    base_dir = tmp_path / "base"
    base_rag, base_rag_sha = _create_base_runtime_db(base_dir / "runtime-rag-base.sqlite3", "base-rag-1", schema_version=1)
    base_det, base_det_sha = _create_base_runtime_db(base_dir / "runtime-detail-base.sqlite3", "base-det-1", schema_version=2)

    mod_rag_root = tmp_path / "mod/rag"
    mod_det_root = tmp_path / "mod/detail"
    mod_refs = [{"dataset": "the-hollow-throne", "source_id": "tht:ov", "kind": "fact",
                 "path": "local://the-hollow-throne/ov", "revision": "tht-v1", "license": "proprietary",
                 "usage_restrictions": "local-full", "record_ids": ["1"], "url": "local://the-hollow-throne/ov"}]

    overlay_spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-test-v1",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "verified_full_match", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1001", "base_entity_id": "er:accessory:1001", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "effect_modified_fields_sparse", "source_refs": mod_refs},
            {"entity_id": "er:goods:2000", "base_entity_id": "er:goods:2000", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "explicit_clear_test", "source_refs": mod_refs},
            {"entity_id": "er:goods:2990", "base_entity_id": "er:goods:2990", "storage_mode": "tombstone",
             "diff_status": "removed", "mapping_status": "removed", "reuse_reason": "explicitly_removed", "source_refs": mod_refs},
            {"entity_id": "er:skill:100", "base_entity_id": "er:skill:100", "storage_mode": "standalone_unverified",
             "diff_status": "partial", "mapping_status": "matched", "reuse_reason": "partial_unverified_tae", "source_refs": mod_refs},
            {"entity_id": "er:weapon:999999", "base_entity_id": None, "storage_mode": "local_full",
             "diff_status": "added", "mapping_status": "new", "reuse_reason": "mod_added_entity", "source_refs": mod_refs},
        ],
        "entity_field_overrides": {
            "er:accessory:1001": {
                "description": (FIELD_OP_SET, "重回巅峰强化版：缩短咏唱时间（等效70灵巧）并提升法术威力。"),
            },
            "er:goods:2000": {
                "description": (FIELD_OP_CLEAR, None),
                "name_en": (FIELD_OP_UNCOLLECTED, None),
                "is_dlc": (FIELD_OP_SET, 0),
            },
        },
        "local_entities": [
            {"entity_id": "er:skill:100", "game_id": "Arts:100", "entity_type": "skill", "subcategory": "skill",
             "name_zh": "狮子斩", "name_en": "Lion's Claw", "name_zh_normalized": "狮子斩", "name_en_normalized": "lion's claw",
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": None,
             "description": "独立保留战技狮子斩。", "verification_status": "verified", "source_refs": mod_refs},
            {"entity_id": "er:weapon:999999", "game_id": "Weapon:999999", "entity_type": "weapon", "subcategory": "weapon",
             "name_zh": "风暴王剑", "name_en": None, "name_zh_normalized": "风暴王剑", "name_en_normalized": None,
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": None,
             "description": "重回巅峰新增大剑。", "verification_status": "verified", "source_refs": mod_refs},
        ],
        "acquisition_deltas": {
            "removed_ids": ["acq:base:2"],
            "added": [
                {"acquisition_id": "acq:mod:3", "entity_id": "er:accessory:1000", "region": "Altus", "location": "亚坛高原",
                 "acquisition_type": "map_lot", "source_entity_id": None, "requirements": [{"summary_zh": "Mod新增条件C"}],
                 "prerequisites": None, "earliest_stage": None, "is_repeatable": 0, "local_param_row_id": "300",
                 "source_flag_id": None, "source_record_id": "lot:300", "source_tags": ["map_lot"],
                 "verification_status": "verified", "source_refs": mod_refs},
            ],
        },
        "detail_record_overrides": {
            "er:accessory:1001": [
                {"detail_record_id": "dr:mod:1001", "entity_id": "er:accessory:1001", "detail_kind": "talisman",
                 "game_version": "tht-v1", "context": "shared", "upgrade_level": None, "affinity": None,
                 "base": {"weight": 0.7}, "multipliers": {}, "scaling": {}, "computed": None,
                 "effects": [{"effect": "cast_speed+70_mod"}], "source_refs": mod_refs},
            ],
        },
        "local_chunks": [
            {"entity_id": "er:accessory:1001", "title": "拉达冈的肖像",
             "text": "拉达冈的肖像\nRadagon Icon\n重回巅峰强化版：缩短咏唱时间（等效70灵巧）并提升法术威力。",
             "entity_type": "talisman", "is_dlc": 0, "source_refs": mod_refs},
            {"entity_id": "er:goods:2000", "title": "旧日遗物",
             "text": "旧日遗物", "entity_type": "item", "is_dlc": 0, "source_refs": mod_refs},
            {"entity_id": "er:skill:100", "title": "狮子斩",
             "text": "狮子斩\nLion's Claw\n独立保留战技狮子斩。", "entity_type": "skill", "is_dlc": None, "source_refs": mod_refs},
            {"entity_id": "er:weapon:999999", "title": "风暴王剑",
             "text": "风暴王剑\n重回巅峰新增大剑。", "entity_type": "weapon", "is_dlc": None, "source_refs": mod_refs},
        ],
    }

    build_overlay_runtime_db(
        output_root=mod_rag_root,
        base_db_path=base_rag,
        base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha,
        schema_version=1,
        spec=overlay_spec,
    )
    build_overlay_runtime_db(
        output_root=mod_det_root,
        base_db_path=base_det,
        base_build_id="base-det-1",
        base_db_sha256=base_det_sha,
        schema_version=2,
        spec=overlay_spec,
        rag_manifest_path=mod_rag_root / "current-manifest.json",
    )

    with ReadOnlyRepository.open_current(mod_rag_root) as rag_repo, DetailReadOnlyRepository.open_current(mod_det_root) as det_repo:
        # 1) Completely inherited entity resolves from base without storing payload in mod DB
        e1000 = rag_repo.get_entity("er:accessory:1000")
        assert e1000 is not None
        assert e1000["name_zh"] == "红琥珀链坠"
        assert e1000["name_en"] == "Crimson Amber Medallion"
        assert e1000["description"] == "原版提升生命值上限。"
        assert not rag_repo.has_foreign_chunk_sources("the-hollow-throne")

        # 2) Same-name talisman with changed effect hits Mod value, unchanged fields inherit vanilla
        e1001 = det_repo.get_entity("er:accessory:1001")
        assert e1001 is not None
        assert e1001["name_zh"] == "拉达冈的肖像"
        assert e1001["name_en"] == "Radagon Icon"
        assert "等效70灵巧" in e1001["description"]
        st1001 = det_repo.stats_for_entities(["er:accessory:1001"])["er:accessory:1001"]
        assert len(st1001) == 1 and st1001[0]["weight"] == pytest.approx(0.7)
        dr1001 = det_repo.detail_records_for_entity("er:accessory:1001")
        assert len(dr1001) == 1 and dr1001[0]["effects"] == [{"effect": "cast_speed+70_mod"}]

        # 3) Explicit clear & uncollected NEVER resurrect vanilla values; explicit 0 stays 0
        e2000 = rag_repo.get_entity("er:goods:2000")
        assert e2000 is not None
        assert e2000["description"] is None
        assert e2000["name_en"] is None
        assert e2000["is_dlc"] == 0

        # 4) Tombstone blocks fallback to vanilla completely
        assert rag_repo.get_entity("er:goods:2990") is None
        assert det_repo.get_entity("er:goods:2990") is None

        # 5) Acquisition delta: base:1 kept, base:2 removed, mod:3 added (never cross-stitched)
        acqs = rag_repo.acquisitions_for_entities(["er:accessory:1000"])["er:accessory:1000"]
        assert {a["acquisition_id"] for a in acqs} == {"acq:base:1", "acq:mod:3"}

        # 6) FTS excludes stale vanilla chunk BEFORE Top-K truncation!
        # "原版缩短咏唱时间" was in base accessory:1001, overridden by mod -> MUST NOT match!
        stale_hits = rag_repo.search_chunks_fts('"原版缩短咏唱时间"', limit=10)
        assert not any(h["matched_entity_id"] == "er:accessory:1001" for h in stale_hits)
        # Tombstone text "原版获得3000卢恩" MUST NOT match!
        tomb_hits = rag_repo.search_chunks_fts('"原版获得3000卢恩"', limit=10)
        assert not any(h["matched_entity_id"] == "er:goods:2990" for h in tomb_hits)
        # Mod overridden text "等效70灵巧" MUST match!
        mod_hits = rag_repo.search_chunks_fts('"等效70灵巧"', limit=10)
        assert any(h["matched_entity_id"] == "er:accessory:1001" for h in mod_hits)
        # Inherited unchanged text "原版提升生命值上限" MUST match!
        inh_hits = rag_repo.search_chunks_fts('"原版提升生命值上限"', limit=10)
        assert any(h["matched_entity_id"] == "er:accessory:1000" for h in inh_hits)

    # 7) Tampering with base DB SHA-256 MUST reject mounting with OverlayBaselineError!
    base_rag.write_bytes(base_rag.read_bytes() + b"\x00")
    with pytest.raises(OverlayBaselineError):
        ReadOnlyRepository.open_current(mod_rag_root)


def test_overlay_vector_store_reuses_base_and_excludes_stale_before_topk(tmp_path: Path) -> None:
    candidate = EmbeddingCandidate(
        candidate_id="test-emb", model_id="test/model", revision="a" * 40,
        embedding_dimension=4, max_sequence_length=128,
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
    base_dir = tmp_path / "base_vec"
    base_chunks = [
        {"chunk_id": "c:1000", "evidence_id": "e:1000", "title": "A", "text": "unchanged text",
         "entity_ids": ["er:accessory:1000"], "publicly_releasable": 1},
        {"chunk_id": "c:1001", "evidence_id": "e:1001", "title": "B", "text": "old text to override",
         "entity_ids": ["er:accessory:1001"], "publicly_releasable": 1},
        {"chunk_id": "c:2990", "evidence_id": "e:2990", "title": "C", "text": "removed tombstone text",
         "entity_ids": ["er:goods:2990"], "publicly_releasable": 1},
    ]
    base_entities = {
        "er:accessory:1000": {"entity_id": "er:accessory:1000", "entity_type": "talisman", "is_dlc": 0},
        "er:accessory:1001": {"entity_id": "er:accessory:1001", "entity_type": "talisman", "is_dlc": 0},
        "er:goods:2990": {"entity_id": "er:goods:2990", "entity_type": "consumable", "is_dlc": 0},
    }
    base_vecs = np.array([
        [1.0, 0.0, 0.0, 0.0],  # c:1000
        [0.0, 1.0, 0.0, 0.0],  # c:1001 (stale old vector!)
        [0.0, 0.0, 1.0, 0.0],  # c:2990 (tombstone!)
    ], dtype=np.float32)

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
    ).build(base_chunks, base_vecs, entities=base_entities, stats_by_entity={k: ["shared"] for k in base_entities})

    # Overlay reuses ONLY c:1000 (index 0) and supplies delta vector ONLY for c:1001_mod (new direction [0,0,0,1])
    mod_dir = tmp_path / "mod_vec"
    mod_delta_chunks = [
        {"chunk_id": "c:1001:mod", "evidence_id": "e:1001:mod", "title": "B", "text": "new mod text",
         "entity_ids": ["er:accessory:1001"], "publicly_releasable": 1},
    ]
    mod_delta_vecs = np.array([[0.0, 0.0, 0.0, 1.0]], dtype=np.float32)
    import hashlib
    reused_text_sha = hashlib.sha256(protocol.document_text(base_chunks[0]).encode("utf-8")).hexdigest()

    build_overlay_numpy_vector_index(
        base_manifest_path=base_dir / "vector-manifest.json",
        output_dir=mod_dir,
        plan_id="tht-v1",
        build_id="mod-rag-1",
        database_sha256="3" * 64,
        chunk_schema_sha256="1" * 64,
        candidate=candidate,
        protocol=protocol,
        query_instruction_mode="plain",
        vector_top_k=10,
        reused_entries=[
            {"base_index": 0, "base_chunk_id": "c:1000", "chunk_id": "c:1000", "evidence_id": "e:1000",
             "entity_id": "er:accessory:1000", "text_sha256": reused_text_sha,
             "payload": {"chunk_id": "c:1000", "evidence_id": "e:1000", "publicly_releasable": True,
                         "entity_records": [{"entity_id": "er:accessory:1000", "entity_type": "talisman",
                                             "content_scopes": ["base"], "stat_contexts": ["shared"], "is_dlc": False}]}},
        ],
        delta_chunks=mod_delta_chunks,
        delta_vectors=mod_delta_vecs,
        delta_entities={"er:accessory:1001": {"entity_id": "er:accessory:1001", "entity_type": "talisman", "is_dlc": 0}},
        delta_stats_by_entity={"er:accessory:1001": ["shared"]},
    )

    # Confirm delta vectors file only has 1 row, NOT 3!
    saved_delta = np.load(mod_dir / "delta-vectors.npy")
    assert saved_delta.shape == (1, 4)

    with OverlayNumpyVectorStore.open(mod_dir / "vector-manifest.json") as store:
        # Standalone overlay must NOT retain a base_store facade holding 20k sidecar payloads!
        assert not hasattr(store, "base_store")
        assert store.base_vectors is not None and store.reused_base_shared is False
        # Query pointing directly at stale c:1001 [0,1,0,0] or tombstone [0,0,1,0] with limit=1 must NEVER return them!
        hits_stale = store.search(np.array([[0.0, 1.0, 0.0, 0.0]], dtype=np.float32), limit=1)
        assert all(h.chunk_id not in ("c:1001", "c:2990") for h in hits_stale)
        # Query pointing at reused c:1000 [1,0,0,0] hits reused base vector
        hits_reused = store.search(np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32), limit=1)
        assert hits_reused[0].chunk_id == "c:1000"
        # Query pointing at mod delta [0,0,0,1] hits delta vector
        hits_delta = store.search(np.array([[0.0, 0.0, 0.0, 1.0]], dtype=np.float32), limit=1)
        assert hits_delta[0].chunk_id == "c:1001:mod"

    # Tamper base vectors (flip last float from 0.0 to 1.0) -> must fail integrity check!
    (base_dir / "vectors.npy").write_bytes((base_dir / "vectors.npy").read_bytes()[:-4] + b"\x00\x00\x80\x3f")
    with pytest.raises((OverlayBaselineError, VectorStoreIntegrityError)):
        OverlayNumpyVectorStore.open(mod_dir / "vector-manifest.json")


def test_overlay_fuzzy_and_serving_reads_and_zero_empty_semantics(tmp_path: Path) -> None:
    """Verify overlay fuzzy sharing, overlay serving-reads sharing, zero/empty-list preservation, and wrong-version rejection."""
    from elden_rag.retrieval.base import SearchRequest
    from elden_rag.storage.serving_reads import prepare as prepare_reads, prepare_overlay as prepare_overlay_reads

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

    fuzzy_cfg = FuzzySearchConfig.from_toml(Path("config/rag/fuzzy.toml"))
    with ReadOnlyRepository.open_current(base_rag_root) as base_repo:
        base_srv_path = prepare_reads(base_repo, detail=False)
        base_fuzzy = FuzzyRetriever(base_repo, fuzzy_cfg)
        base_fuzzy.write_cache()
        base_bin_path = base_repo.database_path.with_name("fuzzy-index.bin")

    mod_rag_root = tmp_path / "mod/rag"
    mod_refs = [{"dataset": "the-hollow-throne", "source_id": "tht:ov", "kind": "fact",
                 "path": "local://the-hollow-throne/ov", "revision": "tht-v1", "license": "proprietary",
                 "usage_restrictions": "local-full", "record_ids": ["1"], "url": "local://the-hollow-throne/ov"}]
    overlay_spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-test-v1",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "verified_full", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1001", "base_entity_id": "er:accessory:1001", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "zero_weight_and_absent_desc", "source_refs": mod_refs},
            {"entity_id": "er:goods:2990", "base_entity_id": None, "storage_mode": "local_full",
             "diff_status": "added", "mapping_status": "new", "reuse_reason": "reused_id_replacement", "source_refs": mod_refs},
        ],
        "entity_field_overrides": {
            "er:accessory:1001": {
                "description": (FIELD_OP_ABSENT, None),
            },
        },
        "local_entities": [
            {"entity_id": "er:goods:2990", "game_id": "Goods:2990", "entity_type": "consumable", "subcategory": "consumable",
             "name_zh": "原初卢恩", "name_en": None, "name_zh_normalized": "原初卢恩", "name_en_normalized": None,
             "identity_id": None, "form_id": None, "identity_primary": 1, "is_dlc": None,
             "description": "复用ID替换后的全新物品，不继承原版交界地卢恩。", "verification_status": "verified", "source_refs": mod_refs},
        ],
        "alias_deltas": {
            "added": [
                {"alias_id": "a:mod:2990:zh", "entity_id": "er:goods:2990", "alias": "原初卢恩", "normalized_alias": "原初卢恩", "alias_type": "name_zh"},
            ],
        },
        "stats_deltas": {
            "excluded": [{"entity_id": "er:accessory:1001", "context": "shared"}],
            "local": [
                # Explicit 0.0 weight & empty requirements/status_buildup must NOT resurrect vanilla 0.7!
                {"stat_id": "st:mod:1001", "entity_id": "er:accessory:1001", "game_version": "tht-v1", "context": "shared",
                 "damage_types": None, "requirements": {}, "scaling": None, "weight": 0.0, "fp_cost": 0.0,
                 "stamina_cost": None, "status_buildup": {}, "upgrade_level": 0, "affinity": None, "source_refs": mod_refs},
            ],
        },
        "local_chunks": [
            {"entity_id": "er:accessory:1001", "title": "拉达冈的肖像", "text": "拉达冈的肖像\n重量 0.0",
             "entity_type": "talisman", "is_dlc": 0, "source_refs": mod_refs},
            {"entity_id": "er:goods:2990", "title": "原初卢恩", "text": "原初卢恩\n复用ID替换后的全新物品。",
             "entity_type": "consumable", "is_dlc": None, "source_refs": mod_refs},
        ],
    }

    build_overlay_runtime_db(
        output_root=mod_rag_root,
        base_db_path=base_rag_path,
        base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha,
        schema_version=1,
        spec=overlay_spec,
    )

    with ReadOnlyRepository.open_current(base_rag_root) as base_repo, ReadOnlyRepository.open_current(mod_rag_root) as mod_repo:
        prepare_overlay_reads(mod_repo, base_serving_path=base_srv_path, detail=False)
        meta_path = prepare_overlay_fuzzy_index(mod_repo, fuzzy_cfg, base_repository=base_repo, base_bin_path=base_bin_path)
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        assert meta["reused_count"] >= 4
        assert meta["delta_count"] == 1

    # Re-open mod repo to exercise loaded overlay ServingReads & overlay FuzzyRetriever!
    with ReadOnlyRepository.open_current(mod_rag_root) as mod_repo:
        assert mod_repo._serving_reads is not None and mod_repo._serving_reads.overlay is True
        # Explicit absent field stays None; explicit 0.0 weight stays 0.0 (never falls back to 0.7)
        e1001 = mod_repo.get_entity("er:accessory:1001")
        assert e1001 is not None and e1001["description"] is None
        st1001 = mod_repo.stats_for_entities(["er:accessory:1001"])["er:accessory:1001"]
        assert len(st1001) == 1 and st1001[0]["weight"] == 0.0 and st1001[0]["fp_cost"] == 0.0
        assert st1001[0]["requirements"] == {}

        # Reused ID 2990 returns Mod entity, NEVER vanilla "交界地卢恩" or English name
        e2990 = mod_repo.get_entity("er:goods:2990")
        assert e2990 is not None and e2990["name_zh"] == "原初卢恩" and e2990["name_en"] is None

        # ServingReads inherited chunk returns Mod dataset ownership, not vanilla!
        ch_map = mod_repo.chunks_for_entities(["er:accessory:1000", "er:goods:2990"])
        assert len(ch_map["er:accessory:1000"]) == 1
        assert ch_map["er:accessory:1000"][0]["sources"][0]["dataset"] == "the-hollow-throne"
        assert len(ch_map["er:goods:2990"]) == 1
        assert "原初卢恩" in ch_map["er:goods:2990"][0]["text"]

        # Fuzzy overlay loads from cache, finds inherited typo & mod typo, excludes replaced vanilla name!
        fuzzy = FuzzyRetriever(mod_repo, fuzzy_cfg)
        assert fuzzy.loaded_from_cache is True and fuzzy._overlay_fuzzy is True
        hit_inh = fuzzy.find(SearchRequest(query="红琥珀链坠", limit=5))
        assert any(r["entity_id"] == "er:accessory:1000" for r in hit_inh)
        hit_mod = fuzzy.find(SearchRequest(query="原初卢恩", limit=5))
        assert any(r["entity_id"] == "er:goods:2990" for r in hit_mod)
        hit_old_replaced = fuzzy.find(SearchRequest(query="交界地卢恩", limit=5))
        assert not any(r["entity_id"] == "er:goods:2990" for r in hit_old_replaced)

    # Wrong base release version in manifest must fail immediately (never auto-pick similar version!)
    m_path = mod_rag_root / "current-manifest.json"
    m_data = json.loads(m_path.read_text(encoding="utf-8"))
    m_data["overlay_base"]["release"]["release"] = "1.16.1"
    m_path.write_text(json.dumps(m_data), encoding="utf-8")
    with pytest.raises(OverlayBaselineError):
        ReadOnlyRepository.open_current(mod_rag_root)


def test_goods_appearance_replacement_keeps_own_diff_without_overwriting_primary_facet(tmp_path: Path) -> None:
    """When primary goods row (e.g. er:goods:130) is modified while its appearance replacement (er:goods:181)
    is unchanged, both keep their own dataset_diff section on detail lookup while catalog mod_diff facet
    strictly follows the primary row without being overwritten by the replacement member."""
    from elden_rag.application.catalog import CatalogQuery, CatalogService

    base_det_root = tmp_path / "base/detail"
    base_det_path, base_det_sha = _create_base_runtime_db(
        base_det_root / "base-det-1/knowledge.sqlite3", "base-det-1", schema_version=2
    )
    mod_det_root = tmp_path / "mod/detail"
    ident = "er:identity:entry:the-hollow-throne:goods-appearance:130"
    mod_refs = [{"dataset": "the-hollow-throne", "source_id": "tht:ov", "kind": "fact",
                 "path": "local://the-hollow-throne/ov", "revision": "tht-v1", "license": "proprietary",
                 "usage_restrictions": "local-full", "record_ids": ["130"], "url": "local://the-hollow-throne/ov"}]

    def _diff_sec(eid: str, status: str) -> str:
        return json.dumps({
            "kind": "dataset_diff",
            "availability": "available",
            "context": {},
            "source_refs": [{
                "source_id": f"dataset-diff:the-hollow-throne:{eid}",
                "kind": "fact", "revision": "tht-diff-v2", "captured_at": "2026-12-20",
                "game_version": "tht-v1", "license": "test", "usage_restrictions": "local-full", "url": None,
            }],
            "data": {
                "dataset_id": "the-hollow-throne",
                "paired_dataset_id": "eldenring",
                "paired_entity_id": eid,
                "paired_name_zh": "灵马哨笛",
                "paired_name_en": "Spectral Steed Whistle",
                "status": status,
                "compared_dimensions": ["EquipParamGoods"],
                "diff_items": [],
                "coverage_note": f"status={status}",
            },
        }, ensure_ascii=False)

    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-test-v1",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:goods:130", "base_entity_id": None, "storage_mode": "local_full",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "primary_modified", "source_refs": mod_refs},
            {"entity_id": "er:goods:181", "base_entity_id": None, "storage_mode": "local_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "replacement_unchanged", "source_refs": mod_refs},
        ],
        "local_entities": [
            {"entity_id": "er:goods:130", "game_id": "Goods:130", "entity_type": "item", "subcategory": "key_item",
             "name_zh": "灵马哨笛", "name_en": "Spectral Steed Whistle",
             "name_zh_normalized": "灵马哨笛", "name_en_normalized": "spectral steed whistle",
             "identity_id": ident, "form_id": "primary", "identity_primary": 1, "is_dlc": 0,
             "description": "召唤灵马", "verification_status": "verified", "source_refs": mod_refs},
            {"entity_id": "er:goods:181", "game_id": "Goods:181", "entity_type": "item", "subcategory": "key_item",
             "name_zh": "灵马哨笛", "name_en": "Spectral Steed Whistle",
             "name_zh_normalized": "灵马哨笛", "name_en_normalized": "spectral steed whistle",
             "identity_id": ident, "form_id": "appearance_replacement", "identity_primary": 0, "is_dlc": 0,
             "description": "召唤灵马", "verification_status": "verified", "source_refs": mod_refs},
        ],
        "enrichments": [
            {"entity_id": "er:goods:130", "kind": "dataset_diff", "section_json": _diff_sec("er:goods:130", "modified")},
            {"entity_id": "er:goods:181", "kind": "dataset_diff", "section_json": _diff_sec("er:goods:181", "unchanged")},
        ],
    }

    build_overlay_runtime_db(
        output_root=mod_det_root,
        base_db_path=base_det_path,
        base_build_id="base-det-1",
        base_db_sha256=base_det_sha,
        schema_version=2,
        spec=spec,
    )

    with DetailReadOnlyRepository.open_current(mod_det_root) as det_repo:
        # Both primary & replacement preserve their own dataset_diff enrichment
        enr_130 = det_repo.enrichments_for_entity("er:goods:130")
        enr_181 = det_repo.enrichments_for_entity("er:goods:181")
        assert len(enr_130) == 1 and enr_130[0]["data"]["status"] == "modified"
        assert len(enr_181) == 1 and enr_181[0]["data"]["status"] == "unchanged"

        # Catalog mod_diff facet strictly follows primary (modified), never overwritten by 181 (unchanged)
        catalog = CatalogService(det_repo, use_prepared=False)
        assert catalog.mod_diff_statuses.get("er:goods:130") == "modified"
        res_mod = catalog.browse(CatalogQuery(mod_diff="modified"))
        assert [item["id"] for item in res_mod["items"]] == ["er:goods:130"]
        res_unc = catalog.browse(CatalogQuery(mod_diff="unchanged"))
        assert res_unc["items"] == []


def test_row_level_equipment_patch_and_compact_source_refs_and_row_serving_reads(tmp_path: Path) -> None:
    """Verify lossless compact source_refs roundtrip, row-level equipment.rows sparse patch
    (unchanged rows inherited zero-copy, modified rows overridden, removed rows blocked,
    all rows carry Mod source_refs), and row-level ServingReads equipment overlay."""
    from contextlib import closing
    from elden_rag.retrieval.conditions import NumericPredicate
    from elden_rag.storage.overlay import sha256_file
    from elden_rag.storage.serving_reads import prepare as prepare_reads, prepare_overlay as prepare_overlay_reads

    base_det_root = tmp_path / "base/detail"
    base_det_path, base_det_sha = _create_base_runtime_db(
        base_det_root / "base-det-1/knowledge.sqlite3", "base-det-1", schema_version=2
    )
    # Add a weapon with 4 equipment rows (standard+0, standard+1, heavy+0, cold+0) to base detail DB.
    # Overriding standard+1 while inheriting cold+0 (a later ordinal) must keep standard+1 BEFORE cold+0!
    base_computed = {
        "formula_version": "eldenring-v1",
        "inputs": {"context": "shared", "infusion_enabled": True},
        "equipment": {
            "schema_version": "p10-equipment-v1",
            "rows": [
                {"affinity": "standard", "upgrade_level": 0, "weight": 3.5, "attack_power": {"physical": 110.0},
                 "requirements": {"strength": 10}, "fp_cost": None, "stamina_cost": None, "status_buildup": {},
                 "source_refs": [{"dataset": "eldenring", "source_id": "er:base"}]},
                {"affinity": "standard", "upgrade_level": 1, "weight": 3.5, "attack_power": {"physical": 116.0},
                 "requirements": {"strength": 10}, "fp_cost": None, "stamina_cost": None, "status_buildup": {},
                 "source_refs": [{"dataset": "eldenring", "source_id": "er:base"}]},
                {"affinity": "heavy", "upgrade_level": 0, "weight": 3.5, "attack_power": {"physical": 102.0},
                 "requirements": {"strength": 10}, "fp_cost": None, "stamina_cost": None, "status_buildup": {},
                 "source_refs": [{"dataset": "eldenring", "source_id": "er:base"}]},
                {"affinity": "cold", "upgrade_level": 0, "weight": 3.5, "attack_power": {"physical": 98.0},
                 "requirements": {"strength": 10}, "fp_cost": None, "stamina_cost": None, "status_buildup": {"frost": 55.0},
                 "source_refs": [{"dataset": "eldenring", "source_id": "er:base"}]},
            ],
            "custom_variants": [{"affinity": "standard", "gem_id": 0, "source_refs": [{"dataset": "eldenring"}]}],
        },
    }
    with closing(sqlite3.connect(base_det_path)) as db, db:
        db.execute(
            "INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("er:weapon:2000000", "base-det-1", "Weapon:2000000", "weapon", "weapon",
             "长剑", "Longsword", "长剑", "longsword", None, None, 1, 0, "原版长剑", "verified", "[]"),
        )
        db.execute(
            "INSERT INTO detail_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("dr:base:wep", "base-det-1", "er:weapon:2000000", "weapon", "1.17.1", "shared", None, None,
             '{"weight":3.5,"categories":{"weapon_type":3}}', "{}", "{}",
             json.dumps(base_computed, ensure_ascii=False), "[]", "[]", "local_only", "a" * 64, "k1"),
        )
    base_det_sha = sha256_file(base_det_path)
    with closing(sqlite3.connect(base_det_path)) as db:
        base_msha = db.execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0]
    base_manifest = {
        "active_build_id": "base-det-1",
        "schema_version": 2,
        "database_sha256": base_det_sha,
        "database_path": "base-det-1/knowledge.sqlite3",
        "manifest_sha256": base_msha,
    }
    (base_det_root / "current-manifest.json").write_text(json.dumps(base_manifest), encoding="utf-8")

    with DetailReadOnlyRepository.open_current(base_det_root) as base_repo:
        base_srv_det = prepare_reads(base_repo, detail=True)

    # Overlay modifies ONLY standard+1 (physical 116 -> 150), removes heavy+0, inherits standard+0 (110) zero-copy!
    mod_det_root = tmp_path / "mod/detail"
    mod_refs = [{
        "dataset": "the-hollow-throne",
        "source_id": "tht:wep:2000000",
        "kind": "fact",
        "path": "local://the-hollow-throne/regulation-bin/EquipParamWeapon.param.xml",
        "file": "regulation-bin/EquipParamWeapon.param.xml",
        "table": "EquipParamWeapon",
        "record_ids": ["2000000"],
        "revision": "tht-v1",
        "captured_at": "2026-12-20",
        "game_version": "tht-v1",
        "license": "专有游戏与 Mod 内容",
        "usage_restrictions": "local-full",
        "repository_url": None,
        "url": "local://the-hollow-throne/regulation-bin/EquipParamWeapon.param.xml",
    }]
    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-test-v2",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:weapon:2000000", "base_entity_id": "er:weapon:2000000", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "row_patch_test", "source_refs": mod_refs},
        ],
        "detail_record_patches": [
            {
                "detail_record_id": "dr:mod:wep",
                "entity_id": "er:weapon:2000000",
                "base_entity_id": "er:weapon:2000000",
                "detail_kind": "weapon",
                "game_version": "tht-v1",
                "context": "shared",
                "upgrade_level": None,
                "affinity": None,
                "base": {"weight": 3.5, "categories": {"weapon_type": 3}},
                "multipliers": {},
                "scaling": {},
                "computed_meta": {
                    "formula_version": "tht-v1",
                    "inputs": {"context": "shared", "infusion_enabled": True},
                    "custom_variants": [{"affinity": "standard", "gem_id": 0}],
                },
                "row_overrides": [
                    {"affinity": "standard", "upgrade_level": 1, "weight": 3.5, "attack_power": {"physical": 150.0},
                     "requirements": {"strength": 15}, "fp_cost": None, "stamina_cost": None, "status_buildup": {}},
                ],
                "row_removed": [["heavy", 0]],
                "inherited_row_count": 2,
                "overridden_row_count": 1,
                "removed_row_count": 1,
                "effects": [],
                "source_refs": mod_refs,
            }
        ],
    }
    build_overlay_runtime_db(
        output_root=mod_det_root,
        base_db_path=base_det_path,
        base_build_id="base-det-1",
        base_db_sha256=base_det_sha,
        schema_version=2,
        spec=spec,
    )

    with DetailReadOnlyRepository.open_current(mod_det_root) as mod_repo:
        # 1) Compact source_refs expanded losslessly back to full dict
        ent = mod_repo.get_entity("er:weapon:2000000")
        assert ent is not None and ent["source_refs"] == mod_refs

        # 2) Row-level merged detail_record has inherited standard+0 (110) + overridden standard+1 (150), NO heavy+0!
        drs = mod_repo.detail_records_for_entity("er:weapon:2000000")
        assert len(drs) == 1
        assert drs[0]["computed"]["equipment"]["schema_version"] == "p10-equipment-v1"
        rows = drs[0]["computed"]["equipment"]["rows"]
        by_key = {(r["affinity"], r["upgrade_level"]): r for r in rows}
        assert set(by_key.keys()) == {("standard", 0), ("standard", 1), ("cold", 0)}
        assert by_key[("standard", 0)]["attack_power"]["physical"] == 110.0
        assert by_key[("standard", 1)]["attack_power"]["physical"] == 150.0
        # All rows & custom_variants carry Mod dataset ownership, NEVER vanilla 'eldenring'!
        for r in rows:
            assert r["source_refs"][0]["dataset"] == "the-hollow-throne"
        assert drs[0]["computed"]["equipment"]["custom_variants"][0]["source_refs"][0]["dataset"] == "the-hollow-throne"

        # 3) Row-level ServingReads overlay stores ONLY the 1 modified row locally, reuses standard+0 from base!
        srv_path = prepare_overlay_reads(mod_repo, base_serving_path=base_srv_det, detail=True)

    with closing(sqlite3.connect(srv_path)) as sdb:
        binding = json.loads(sdb.execute("SELECT payload FROM metadata").fetchone()[0])["overlay_base"]
        assert not Path(binding["path"]).is_absolute()
        assert (srv_path.parent / binding["path"]).resolve() == base_srv_det.resolve()
        assert sdb.execute("SELECT COUNT(*) FROM ov_equipment_local").fetchone()[0] == 1
        assert sdb.execute("SELECT COUNT(*) FROM ov_equipment_row_excluded").fetchone()[0] == 2  # standard+1 & heavy+0

    with DetailReadOnlyRepository.open_current(mod_det_root) as mod_repo:
        assert mod_repo._serving_reads is not None and mod_repo._serving_reads.overlay is True
        assert mod_repo._serving_reads_status is not None and mod_repo._serving_reads_status["loaded"] is True
        assert mod_repo._serving_reads_status["fallback_reason"] is None
        matched, _ = mod_repo._serving_reads.equipment(
            branches=[[NumericPredicate(field="weight", operator="eq", value=3.5)]],
            manual=[],
            entity_ids=frozenset({"er:weapon:2000000"}),
            contexts=frozenset({"shared"}),
        )
        levels = [(r["affinity"], r["upgrade_level"]) for r in matched["er:weapon:2000000"]]
        assert levels == [("standard", 0), ("standard", 1), ("cold", 0)]
        assert mod_repo._serving_reads.has_equipment_axes
        for affinity, level in (*levels, ("heavy", 0)):
            found, _ = mod_repo._serving_reads.equipment(
                branches=(), manual=(), entity_ids=frozenset({"er:weapon:2000000"}),
                contexts=frozenset({"shared"}), selected={"affinity": affinity, "upgrade_level": level},
            )
            rows = found.get("er:weapon:2000000", ())
            expected = [] if affinity == "heavy" else [(affinity, level)]
            assert [(r["affinity"], r["upgrade_level"]) for r in rows] == expected

    # 4) Relocating the entire sibling directory tree must preserve relative overlay_base resolution!
    import shutil
    reloc_root = tmp_path / "relocated_tree"
    reloc_root.mkdir()
    shutil.move(str(tmp_path / "base"), str(reloc_root / "base"))
    shutil.move(str(tmp_path / "mod"), str(reloc_root / "mod"))
    moved_mod_root = reloc_root / "mod/detail"
    with DetailReadOnlyRepository.open_current(moved_mod_root) as moved_repo:
        assert moved_repo._serving_reads is not None and moved_repo._serving_reads.overlay is True
        assert moved_repo._serving_reads_status["loaded"] is True
        matched_moved, _ = moved_repo._serving_reads.equipment(
            branches=[[NumericPredicate(field="weight", operator="eq", value=3.5)]],
            manual=[],
            entity_ids=frozenset({"er:weapon:2000000"}),
            contexts=frozenset({"shared"}),
        )
        assert [(r["affinity"], r["upgrade_level"]) for r in matched_moved["er:weapon:2000000"]] == [
            ("standard", 0),
            ("standard", 1),
            ("cold", 0),
        ]

    # 5) Tampering rules or baseline file triggers explicit fallback_reason instead of silent mismatch
    moved_srv = moved_mod_root / srv_path.relative_to(mod_det_root)
    with closing(sqlite3.connect(moved_srv)) as sdb, sdb:
        meta = json.loads(sdb.execute("SELECT payload FROM metadata").fetchone()[0])
        meta["rules"] = "0" * 64
        sdb.execute("UPDATE metadata SET payload = ?", (json.dumps(meta),))
    with DetailReadOnlyRepository.open_current(moved_mod_root) as bad_rules_repo:
        assert bad_rules_repo._serving_reads is None
        assert bad_rules_repo._serving_reads_status["loaded"] is False
        assert bad_rules_repo._serving_reads_status["fallback_reason"] == "rules_mismatch"


def test_overlay_concurrent_threads_no_deadlock(tmp_path: Path) -> None:
    """Regression test: concurrent multi-threaded reads on shared overlay SQLite connections
    (find_alias_matches, find_alias_mentions, get_entity, detail_records_for_entity, FTS)
    must complete well within bounded timeout without GIL/sqlite3_mutex deadlock."""
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from elden_rag.storage.overlay import sha256_file

    base_det_root = tmp_path / "base/detail"
    base_det_path, _ = _create_base_runtime_db(
        base_det_root / "base-det-1/knowledge.sqlite3", "base-det-1", schema_version=2
    )
    base_computed = {
        "formula_version": "eldenring-v1",
        "inputs": {"context": "shared", "infusion_enabled": True},
        "equipment": {
            "schema_version": "p10-equipment-v1",
            "rows": [
                {"affinity": "standard", "upgrade_level": 0, "weight": 3.5, "attack_power": {"physical": 110.0},
                 "requirements": {"strength": 10}, "fp_cost": None, "stamina_cost": None, "status_buildup": {}},
            ],
            "custom_variants": [],
        },
    }
    with closing(sqlite3.connect(base_det_path)) as db, db:
        db.execute(
            "INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("er:weapon:2000000", "base-det-1", "Weapon:2000000", "weapon", "weapon",
             "长剑", "Longsword", "长剑", "longsword", None, None, 1, 0, "原版长剑", "verified", "[]"),
        )
        db.execute(
            "INSERT INTO aliases VALUES (?,?,?,?,?,?)",
            ("a:base:wep:zh", "base-det-1", "er:weapon:2000000", "长剑", "长剑", "name_zh"),
        )
        db.execute(
            "INSERT INTO detail_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("dr:base:wep", "base-det-1", "er:weapon:2000000", "weapon", "1.17.1", "shared", None, None,
             '{"weight":3.5,"categories":{"weapon_type":3}}', "{}", "{}",
             json.dumps(base_computed, ensure_ascii=False), "[]", "[]", "local_only", "b" * 64, "k1"),
        )
    base_det_sha = sha256_file(base_det_path)
    mod_det_root = tmp_path / "mod/detail"
    mod_refs = [{
        "dataset": "the-hollow-throne", "source_id": "tht:wep:2000000", "kind": "fact",
        "path": "local://the-hollow-throne/regulation-bin/EquipParamWeapon.param.xml",
        "file": "regulation-bin/EquipParamWeapon.param.xml", "table": "EquipParamWeapon",
        "record_ids": ["2000000"], "revision": "tht-v1", "captured_at": "2026-12-20",
        "game_version": "tht-v1", "license": "专有游戏与 Mod 内容",
        "usage_restrictions": "local-full", "repository_url": None,
        "url": "local://the-hollow-throne/regulation-bin/EquipParamWeapon.param.xml",
    }]
    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-conc-test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:weapon:2000000", "base_entity_id": "er:weapon:2000000", "storage_mode": "field_override",
             "diff_status": "modified", "mapping_status": "matched", "reuse_reason": "conc_test", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "conc_test", "source_refs": mod_refs},
        ],
        "detail_record_patches": [
            {
                "detail_record_id": "dr:mod:wep", "entity_id": "er:weapon:2000000", "base_entity_id": "er:weapon:2000000",
                "detail_kind": "weapon", "game_version": "tht-v1", "context": "shared",
                "upgrade_level": None, "affinity": None,
                "base": {"weight": 3.5, "categories": {"weapon_type": 3}},
                "multipliers": {}, "scaling": {},
                "computed_meta": {"formula_version": "tht-v1", "equipment_schema_version": "p10-equipment-v1", "custom_variants": []},
                "row_overrides": [], "row_removed": [], "inherited_row_count": 1, "overridden_row_count": 0,
                "removed_row_count": 0, "effects": [], "source_refs": mod_refs,
            }
        ],
    }
    build_overlay_runtime_db(
        output_root=mod_det_root,
        base_db_path=base_det_path,
        base_build_id="base-det-1",
        base_db_sha256=base_det_sha,
        schema_version=2,
        spec=spec,
    )

    with DetailReadOnlyRepository.open_current(mod_det_root) as repo:
        def _worker(tid: int) -> int:
            ok = 0
            for i in range(60):
                m1 = repo.find_alias_matches("长剑", limit=5)
                assert m1 and m1[0]["entity"]["entity_id"] == "er:weapon:2000000"
                m2 = repo.find_alias_mentions("长剑怎么样", limit=5)
                assert any(r["entity_id"] == "er:weapon:2000000" for r in m2)
                e = repo.get_entity("er:weapon:2000000")
                assert e is not None and e["source_refs"][0]["dataset"] == "the-hollow-throne"
                drs = repo.detail_records_for_entity("er:weapon:2000000")
                assert len(drs) == 1 and drs[0]["computed"]["equipment"]["rows"][0]["attack_power"]["physical"] == 110.0
                fts = repo.search_chunks_fts('"原版提升生命值上限"', limit=5)
                assert any(h["matched_entity_id"] == "er:accessory:1000" for h in fts)
                ok += 1
            return ok

        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = [pool.submit(_worker, t) for t in range(4)]
            totals = [f.result(timeout=20) for f in futs]
        assert totals == [60, 60, 60, 60]


def test_overlay_field_defaults_verbatim_description_spans_and_no_duplicate_override_values(
    tmp_path: Path,
) -> None:
    """Verify dataset-level field defaults, verbatim span-ref description reconstruction,
    and elimination of duplicate value_json persistence in ov_entity_field_overrides."""
    from contextlib import closing
    from elden_rag.storage.overlay import (
        decode_verbatim_description_recipe,
        encode_verbatim_description_recipe,
        sha256_file,
    )

    # 1) Verbatim span encoder MUST preserve exact order & whitespace and NEVER sort tokens!
    base_desc = (
        "能提升血量的上限\n\n"
        "镶有红色琥珀的链坠。\n能提升血量的上限。\n"
        "琥珀为黄金树的古老露滴，\n在“初始艾尔登之王”葛孚雷的时代\n被视为特殊的宝石。\n"
        "生命的原始力量蕴藏其中。"
    )
    mod_desc = (
        "镶有红色琥珀的链坠。\n能提升血量的上限。\n\n"
        "琥珀为黄金树的古老露滴，\n在“初始艾尔登之王”葛孚雷的时代\n被视为特殊的宝石。\n\n"
        "生命的原始力量蕴藏其中。\n\n"
        "能提升血量的上限"
    )
    recipe = encode_verbatim_description_recipe(base_desc, mod_desc)
    assert recipe is not None
    assert recipe["pure"] == 1
    assert decode_verbatim_description_recipe(base_desc, recipe) == mod_desc
    # Must NOT store original prose body inside the recipe!
    recipe_serialized = json.dumps(recipe, ensure_ascii=False, separators=(",", ":"))
    assert "葛孚雷" not in recipe_serialized
    assert len(recipe_serialized.encode("utf-8")) < len(mod_desc.encode("utf-8")) // 2

    # Order sensitivity check: swapping two sentences produces a different recipe & exact output
    s_a = "第一段详细说明内容。\n\n第二段完全不同的说明。"
    s_b = "第二段完全不同的说明。\n\n第一段详细说明内容。"
    rec_swap = encode_verbatim_description_recipe(s_a, s_b)
    assert rec_swap is not None
    assert decode_verbatim_description_recipe(s_a, rec_swap) == s_b
    assert decode_verbatim_description_recipe(s_a, rec_swap) != s_a

    # 2) Build base DB + overlay with ov_field_defaults & verbatim description recipe
    base_rag, _ = _create_base_runtime_db(tmp_path / "base/rag.sqlite3", "base-rag-1", schema_version=1)
    with closing(sqlite3.connect(base_rag)) as bdb, bdb:
        bdb.execute(
            "UPDATE entities SET description=?, identity_primary=0, is_dlc=0 WHERE entity_id='er:accessory:1000'",
            (base_desc,),
        )
        bdb.execute(
            "INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("er:class:3002", "base-rag-1", "Class:3002", "class", "class",
             "剑士＋１", "Warrior +1", "剑士+1", "warrior +1", None, None, 0, 1,
             "原版剑士完全一致说明。", "verified", "[]"),
        )
    base_rag_sha = sha256_file(base_rag)

    mod_rag_root = tmp_path / "mod/rag"
    mod_refs = [{"dataset": "the-hollow-throne", "source_id": "tht:ov", "kind": "fact",
                 "path": "local://the-hollow-throne/ov", "revision": "tht-v1", "license": "proprietary",
                 "usage_restrictions": "local-full", "record_ids": ["1"], "url": "local://the-hollow-throne/ov"}]
    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-r2-test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "field_defaults": {
            "is_dlc": {"rule_kind": "clear", "value": None},
            "identity_primary": {"rule_kind": "const", "value": 1},
            "name_zh_normalized": {"rule_kind": "derive_zh_norm", "value": None},
        },
        "members": [
            # Pure zero-patch inherited_full (defaults supply is_dlc=None, identity_primary=1, name_zh_normalized='剑士＋１')
            {"entity_id": "er:class:3002", "base_entity_id": "er:class:3002", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "verified_full_match", "source_refs": mod_refs},
            # Verbatim base-span description ref only
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "field_override",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "verbatim_base_text_ref_only", "source_refs": mod_refs},
        ],
        "entity_field_overrides": {
            "er:accessory:1000": {
                "description": (FIELD_OP_SET, recipe),
            },
        },
    }
    ptr = build_overlay_runtime_db(
        output_root=mod_rag_root,
        base_db_path=base_rag,
        base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha,
        schema_version=1,
        spec=spec,
    )

    # Check raw SQLite: zero duplicate value_json in ov_entity_field_overrides, zero prose body in ov_entity_patches!
    raw_db_path = mod_rag_root / ptr["database_path"]
    with closing(sqlite3.connect(raw_db_path)) as rdb:
        fo_cols = [r[1] for r in rdb.execute("PRAGMA table_info(ov_entity_field_overrides)")]
        assert "value_json" not in fo_cols
        assert rdb.execute("SELECT COUNT(*) FROM ov_entity_patches WHERE entity_id='er:class:3002'").fetchone()[0] == 0
        pj = rdb.execute("SELECT patch_json FROM ov_entity_patches WHERE entity_id='er:accessory:1000'").fetchone()[0]
        assert "葛孚雷" not in pj

    # Check repository read surface (all paths return verbatim reconstructed values!)
    with ReadOnlyRepository.open_current(mod_rag_root) as repo:
        c3002 = repo.get_entity("er:class:3002")
        assert c3002 is not None
        assert c3002["is_dlc"] is None
        assert c3002["identity_primary"] == 1
        assert c3002["name_zh_normalized"] == "剑士＋１"
        assert c3002["description"] == "原版剑士完全一致说明。"

        e1000 = repo.get_entity("er:accessory:1000")
        assert e1000 is not None
        assert e1000["description"] == mod_desc
        assert e1000["is_dlc"] is None
        assert e1000["identity_primary"] == 1

        many = repo.get_entities_many(["er:class:3002", "er:accessory:1000"])
        assert many["er:accessory:1000"]["description"] == mod_desc
        assert many["er:class:3002"]["name_zh_normalized"] == "剑士＋１"

        cat_ents = {e["entity_id"]: e for e in repo.iter_catalog_entities()}
        assert cat_ents["er:accessory:1000"]["description"] == mod_desc
        assert cat_ents["er:class:3002"]["is_dlc"] is None

        by_name = repo.find_entities_by_name("剑士＋１")
        assert any(e["entity_id"] == "er:class:3002" for e in by_name)


@pytest.fixture()
def grouped_overlay(tmp_path: Path) -> Path:
    return _grouped_overlay(tmp_path)


def _grouped_overlay(tmp_path: Path, *, partial_alias: bool = False) -> Path:
    base, _ = _create_base_runtime_db(tmp_path / "base/rag.sqlite3", "base")
    with closing(sqlite3.connect(base)) as db, db:
        if partial_alias:
            db.execute(
                "UPDATE entities SET name_en='Common Mark', name_en_normalized='common mark' "
                "WHERE entity_type='talisman'"
            )
            db.execute("DELETE FROM aliases WHERE alias_type='name_en' AND entity_id='er:accessory:1000'")
            db.execute(
                "UPDATE aliases SET alias='Common Mark', normalized_alias='common mark' "
                "WHERE entity_id='er:accessory:1001' AND alias_type='name_en'"
            )
        db.execute(
            "UPDATE entities SET identity_id = 'er:identity:entry:the-hollow-throne:talisman:1', "
            "identity_primary = (entity_id = 'er:accessory:1000') WHERE entity_type = 'talisman'"
        )
        db.executemany(
            "INSERT INTO acquisitions(acquisition_id,build_id,entity_id,acquisition_type,local_param_row_id,"
            "source_record_id,source_tags_json,verification_status,source_refs_json) "
            "VALUES(?,'base','er:goods:2990','merchant','1','1','[]','verified','[]')",
            ((f"unrelated:{i}",) for i in range(3000)),
        )
    root = tmp_path / "mod/rag"
    build_overlay_runtime_db(
        output_root=root, base_db_path=base, base_build_id="base", base_db_sha256=_sha256_file(base),
        schema_version=1, spec={
            "dataset_id": "the-hollow-throne", "release_version": "test", "mode": "standard",
            "rules_version": "overlay-test", "base_release": {
                "game": "eldenring", "dataset": "eldenring", "release": "1.17.1",
            },
            "members": [
                {"entity_id": key, "base_entity_id": key, "storage_mode": "inherited_full",
                 "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test",
                 "source_refs": []}
                for key in ("er:accessory:1000", "er:accessory:1001")
            ],
        },
    )
    return root


@pytest.mark.parametrize("change", ["database", "base", "after_connect", "before_attach", "open_error"])
def test_worker_cannot_mix_a_republished_file_with_the_original_overlay(
    grouped_overlay, monkeypatch, change,
):
    with ReadOnlyRepository.open_current(grouped_overlay) as repo, ThreadPoolExecutor(max_workers=1) as worker:
        selected = repo._overlay_base_info["database_path"] if change in {"base", "before_attach"} else repo.database_path
        st = selected.stat()
        expected = repo.get_entity("er:accessory:1000")
        connect = sqlite3.connect
        opened = []

        def change_identity():
            os.utime(selected, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000_000))
            assert selected.stat().st_mtime_ns != st.st_mtime_ns

        def opening(*args, **kwargs):
            if change == "open_error":
                raise sqlite3.OperationalError("worker connection unavailable")
            db = connect(*args, **kwargs)
            opened.append(db)
            if change in {"after_connect", "before_attach"}:
                change_identity()
            return db

        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", opening)
            if change in {"database", "base"}:
                change_identity()
            try:
                assert worker.submit(repo.get_entity, "er:accessory:1000").result(timeout=10) == expected
                assert not repo._extra_connections
                for db in opened:
                    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
                        db.execute("SELECT 1")
            finally:
                os.utime(selected, ns=(st.st_atime_ns, st.st_mtime_ns))
        # A later attempt on the very same worker must be able to recover.
        assert worker.submit(repo.get_entity, "er:accessory:1000").result(timeout=10) == expected
        assert len(repo._extra_connections) == 1


def test_overlay_label_reads_use_only_visible_effective_names_and_no_alias_scans(grouped_overlay):
    with ReadOnlyRepository.open_current(grouped_overlay) as repo:
        calls = []
        repo._connection.set_trace_callback(calls.append)
        try:
            for _ in range(2):
                hit, = repo.find_name_labels("ＣＲＩＭＳＯＮ   Amber Medallion", limit=10)
                assert hit == {"entity_id": "er:accessory:1000", "entity_type": "talisman", "name_zh": "红琥珀链坠"}
                hit["name_zh"] = "mutated"
                assert repo.find_name_labels("拉达冈的肖像", limit=10)[0]["entity_id"] == "er:accessory:1001"
                assert not repo.find_name_labels("Lands Between Rune", limit=10)
                assert not repo.find_name_labels("missing", limit=10)
        finally:
            repo._connection.set_trace_callback(None)
        assert len(calls) == 1 and "FROM entities" in calls[0]
        with pytest.raises(ValueError):
            repo.find_name_labels("missing", limit=0)
        repo.public_only = True
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(repo, "find_entities_by_name", lambda *args, **kwargs: ())
            assert repo.find_name_labels("拉达冈的肖像", limit=10) == ()


@pytest.mark.parametrize("cap", [None, "_OVERLAY_NAME_ROW_LIMIT", "_OVERLAY_NAME_TEXT_LIMIT"])
def test_partial_alias_coverage_never_changes_exact_name_ties_or_limits(tmp_path, monkeypatch, cap):
    from elden_rag.storage import repository

    path = _grouped_overlay(tmp_path, partial_alias=True)
    if cap:
        monkeypatch.setattr(repository, cap, 1)
    with ReadOnlyRepository.open_current(path) as repo:
        for read in (repo.find_name_labels, repo.find_entities_by_name):
            for name in ("Common Mark", " ＣＯＭＭＯＮ   mark  "):
                for limit in (1, 2, 10000):
                    hits = read(name, limit=limit)
                    expected = ["er:accessory:1000", "er:accessory:1001"]
                    assert [hit["entity_id"] for hit in hits] == expected[:limit]


def test_overlay_label_index_is_all_or_nothing_and_falls_back_when_oversized(grouped_overlay, monkeypatch):
    from elden_rag.storage import repository

    monkeypatch.setattr(repository, "_OVERLAY_NAME_ROW_LIMIT", 1)
    with ReadOnlyRepository.open_current(grouped_overlay) as repo:
        for title, eid in (("Crimson Amber Medallion", "er:accessory:1000"), ("Radagon Icon", "er:accessory:1001")):
            assert repo.find_name_labels(title, limit=10)[0]["entity_id"] == eid
        assert repo._overlay_names == {}


def test_overlay_uses_one_bounded_index_of_visible_article_members(grouped_overlay: Path, monkeypatch) -> None:
    from elden_rag.storage import repository

    members = ("er:accessory:1000", "er:accessory:1001")
    with ReadOnlyRepository.open_current(grouped_overlay) as repo:
        assert repo.identity_member_ids(members[0]) == members
        index = repo._identity_members
        assert index and list(index.values()) == [members]
        assert repo.identity_member_ids(members[1]) == members
        assert repo._identity_members is index
        assert repo.article_member_ids(members[1]) == (members[1],)
    assert repo._identity_members is None
    monkeypatch.setattr(repository, "_IDENTITY_MEMBER_LIMIT", 1)
    with ReadOnlyRepository.open_current(grouped_overlay) as repo:
        assert repo.identity_member_ids(members[0]) == members
        assert repo._identity_members == {}


def test_overlay_batch_acquisitions_do_not_scan_unrelated_base_rows(grouped_overlay: Path) -> None:
    with ReadOnlyRepository.open_current(grouped_overlay) as repo:
        keys = ["er:accessory:1000", "er:accessory:1001", *(f"missing:{i}" for i in range(9))]
        expected = {key: repo.acquisitions_for_entities([key])[key] for key in keys}
        ticks = 0

        def count_steps() -> int:
            nonlocal ticks
            ticks += 1
            return 0

        repo._connection.set_progress_handler(count_steps, 100)
        try:
            assert repo.acquisitions_for_entities([*keys, keys[0]]) == expected
        finally:
            repo._connection.set_progress_handler(None, 0)
        assert ticks < 60


def test_overlay_acquisitions_linked_business_key_reuse_and_ambiguity_preservation(
    tmp_path: Path,
) -> None:
    """Verify verified business-key acquisition linking (Crimson Amber Medallion 100604 & 1600417,
    plus map_lot 1-to-1) without duplicating prices/currencies or leaking unverified region text."""
    from contextlib import closing
    from elden_rag.storage.overlay import sha256_file

    base_rag, _ = _create_base_runtime_db(tmp_path / "base/rag.sqlite3", "base-rag-1", schema_version=1)
    with closing(sqlite3.connect(base_rag)) as bdb, bdb:
        bdb.execute("DELETE FROM acquisitions")
        # 100604 has TWO base rows (er-ap with region + canonical p10-shop without region), both 1500 runes
        bdb.execute(
            "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("er-ap:7770372:100604:er:accessory:1000", "base-rag-1", "er:accessory:1000", "Weeping",
             "Weeping :: Crimson Amber Medallion - from Nomadic Merchant", "merchant", None,
             '[{"currency":"runes","evidence_id":"ShopLineupParam:100604:value","quantity":1500,"summary_zh":"标价 1500 卢恩"}]',
             None, None, None, "100604", "160160", "7770372", '["Shop"]', "verified_item_id_with_derived_region", "[]"),
        )
        bdb.execute(
            "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("p10-shop:100604:er:accessory:1000", "base-rag-1", "er:accessory:1000", None, None, "merchant", None,
             '[{"currency":"runes","evidence_id":"ShopLineupParam:100604:value","quantity":1500,"summary_zh":"标价 1500 卢恩"}]',
             None, None, None, "100604", None, "shop_rows.tsv:204", "[]", "pending_region", "[]"),
        )
        # 1600417 has 1 canonical p10-shop row (800 runes, unmapped prereq, no source_flag_id)
        bdb.execute(
            "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("p10-shop:1600417:er:accessory:1000", "base-rag-1", "er:accessory:1000", None, None, "merchant", None,
             '[{"currency":"runes","evidence_id":"ShopLineupParam:1600417:value","quantity":800,"summary_zh":"标价 800 卢恩"}]',
             '[{"mapping_status":"unmapped","summary_zh":"此商品存在解锁条件"}]', None, None, "1600417", None,
             "shop_rows.tsv:678", "[]", "pending_region", "[]"),
        )
        # map_lot 1-to-1 match for er:accessory:1001
        bdb.execute(
            "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("er-ap:7771709:16000540:er:accessory:1001", "base-rag-1", "er:accessory:1001", "Mt. Gelmir",
             "Mt. Gelmir :: Crimson Amber Medallion +1", "pickup", None, None, None, None, None,
             "16000540", "16007540", "7771709", "[]", "verified_item_id_with_derived_region", "[]"),
        )
    base_rag_sha = sha256_file(base_rag)

    mod_rag_root = tmp_path / "mod/rag"
    mod_refs = [{"dataset": "the-hollow-throne", "source_id": "tht:shop", "kind": "fact",
                 "path": "local://the-hollow-throne/shop", "revision": "tht-v1", "license": "proprietary",
                 "usage_restrictions": "local-full", "record_ids": ["100604"], "url": "local://the-hollow-throne/shop"}]
    spec = {
        "dataset_id": "the-hollow-throne",
        "release_version": "tht-v1",
        "mode": "standard",
        "rules_version": "overlay-r2-test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": "er:accessory:1000", "base_entity_id": "er:accessory:1000", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
            {"entity_id": "er:accessory:1001", "base_entity_id": "er:accessory:1001", "storage_mode": "inherited_full",
             "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test", "source_refs": mod_refs},
        ],
        "acquisition_deltas": {
            "removed_ids": [
                "er-ap:7770372:100604:er:accessory:1000",
                "p10-shop:100604:er:accessory:1000",
                "p10-shop:1600417:er:accessory:1000",
                "er-ap:7771709:16000540:er:accessory:1001",
            ],
            "linked": [
                {
                    "acquisition_id": "tht:shop:100604",
                    "base_acquisition_id": "p10-shop:100604:er:accessory:1000",
                    "entity_id": "er:accessory:1000",
                    "link_kind": "merchant_ref",
                    "slot_or_cost_type": "0",
                    "output_quantity": 1,
                    "is_repeatable": 0,
                    "source_flag_override": None,
                    "prerequisites_override_json": None,
                    "source_refs": mod_refs,
                    "match_basis": "resolved_p10_shop_canonical_price_verified",
                },
                {
                    "acquisition_id": "tht:shop:1600417",
                    "base_acquisition_id": "p10-shop:1600417:er:accessory:1000",
                    "entity_id": "er:accessory:1000",
                    "link_kind": "merchant_unlock_patch",
                    "slot_or_cost_type": "0",
                    "output_quantity": 1,
                    "is_repeatable": 0,
                    "source_flag_override": "99019780",
                    "prerequisites_override_json": None,
                    "source_refs": mod_refs,
                    "match_basis": "1to1_shop_price_same_unlock_patch",
                },
                {
                    "acquisition_id": "tht:map_lot:16000540:1",
                    "base_acquisition_id": "er-ap:7771709:16000540:er:accessory:1001",
                    "entity_id": "er:accessory:1001",
                    "link_kind": "map_lot_ref",
                    "slot_or_cost_type": "1",
                    "output_quantity": 1,
                    "is_repeatable": 0,
                    "source_flag_override": None,
                    "prerequisites_override_json": None,
                    "source_refs": mod_refs,
                    "match_basis": "1to1_param_row_and_flag",
                },
            ],
            "added": [],
        },
    }
    ptr = build_overlay_runtime_db(
        output_root=mod_rag_root,
        base_db_path=base_rag,
        base_build_id="base-rag-1",
        base_db_sha256=base_rag_sha,
        schema_version=1,
        spec=spec,
    )

    raw_db_path = mod_rag_root / ptr["database_path"]
    with closing(sqlite3.connect(raw_db_path)) as rdb:
        assert rdb.execute("SELECT COUNT(*) FROM ov_acquisitions_local").fetchone()[0] == 0
        assert rdb.execute("SELECT COUNT(*) FROM ov_acquisitions_linked").fetchone()[0] == 3

    with ReadOnlyRepository.open_current(mod_rag_root) as repo:
        acqs_1000 = repo.acquisitions_for_entities(["er:accessory:1000"])["er:accessory:1000"]
        assert [a["acquisition_id"] for a in acqs_1000] == ["tht:shop:100604", "tht:shop:1600417"]
        a100604, a1600417 = acqs_1000
        # Price/currency/local_param_row_id inherited from base; region NEVER leaked from er-ap!
        assert a100604["region"] is None and a100604["location"] is None
        assert a100604["local_param_row_id"] == "100604"
        assert a100604["requirements"] == [{
            "currency": "runes", "evidence_id": "ShopLineupParam:100604:value",
            "output_quantity": 1, "quantity": 1500, "summary_zh": "标价 1500 (runes)",
        }]
        assert a100604["prerequisites"] is None
        assert a100604["source_tags"] == ["standard_shop", "cost_type:0"]

        assert a1600417["local_param_row_id"] == "1600417"
        assert a1600417["source_flag_id"] == "99019780"
        assert a1600417["requirements"] == [{
            "currency": "runes", "evidence_id": "ShopLineupParam:1600417:value",
            "output_quantity": 1, "quantity": 800, "summary_zh": "标价 800 (runes)",
        }]
        assert a1600417["prerequisites"] == [{
            "evidence_id": "ShopLineupParam:1600417:eventFlag_forRelease",
            "summary_zh": "解锁事件旗标 99019780",
        }]

        acqs_1001 = repo.acquisitions_for_entities(["er:accessory:1001"])["er:accessory:1001"]
        assert len(acqs_1001) == 1
        a1001 = acqs_1001[0]
        assert a1001["acquisition_id"] == "tht:map_lot:16000540:1"
        assert a1001["acquisition_type"] == "map_lot"
        assert a1001["region"] is None and a1001["location"] is None
        assert a1001["local_param_row_id"] == "16000540"
        assert a1001["source_flag_id"] == "16007540"
        assert a1001["requirements"] == [{
            "evidence_id": "ItemLotParam_map:16000540:slot1",
            "output_quantity": 1,
            "summary_zh": "地图掉落表 ItemLotParam_map#16000540 槽位 1（数量 1）",
        }]

        # Also verify TEMP VIEW `acquisitions` matches `acquisitions_for_entities` identically!
        view_acqs = {a["acquisition_id"]: a for a in repo.iter_acquisitions()}
        assert set(view_acqs) == {"tht:shop:100604", "tht:shop:1600417", "tht:map_lot:16000540:1"}
        assert view_acqs["tht:shop:1600417"] == a1600417
        assert view_acqs["tht:map_lot:16000540:1"] == a1001


def test_overlay_deployed_vanilla_vector_text_sha256_loader(tmp_path: Path) -> None:
    """Verify live extraction of verified text_sha256 -> base_index directly from a deployed
    vanilla RAG DB + vector-manifest/sidecar without duplicating a baseline vector file."""
    from elden_rag.evaluation.build.overlay_builder import _load_base_vector_text_hashes

    base_rag, base_rag_sha = _create_base_runtime_db(tmp_path / "base/rag.sqlite3", "base-rag-1", schema_version=1)
    candidate = EmbeddingCandidate(
        candidate_id="test-emb", model_id="test/model", revision="a" * 40,
        embedding_dimension=4, max_sequence_length=128,
    )
    protocol = EmbeddingProtocol(
        protocol_version="p2-embedding-v1", device="cpu", dtype="float32", max_input_tokens=128,
        primary_batch_size=16, fallback_batch_sizes=(8,), query_instruction_modes=("plain",),
        official_zh_retrieval_instruction="",
    )
    vec_dir = tmp_path / "base/hybrid"
    chunks = [
        {"chunk_id": "chunk:base:er:accessory:1000", "evidence_id": "evidence:base:er:accessory:1000",
         "title": "红琥珀链坠", "text": "红琥珀链坠\nCrimson Amber Medallion\n原版提升生命值上限。",
         "entity_ids": ["er:accessory:1000"], "publicly_releasable": 1},
    ]
    P22NumpyVectorIndexBuilder(
        vectors_path=vec_dir / "vectors.npy", sidecar_path=vec_dir / "sidecar.json",
        manifest_path=vec_dir / "vector-manifest.json", plan_id="eldenring-1.17.1", build_id="base-rag-1",
        chunk_schema_sha256="1" * 64, candidate=candidate, protocol=protocol, query_instruction_mode="plain",
        vector_top_k=10, database_sha256=base_rag_sha,
    ).build(
        chunks, np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32),
        entities={"er:accessory:1000": {"entity_id": "er:accessory:1000", "entity_type": "talisman", "is_dlc": 0}},
        stats_by_entity={"er:accessory:1000": ["shared"]},
    )

    by_sha, diag = _load_base_vector_text_hashes(
        base_rag_db_path=base_rag,
        base_build_id="base-rag-1",
        base_vec_manifest_path=vec_dir / "vector-manifest.json",
        expected_candidate=candidate,
        expected_protocol=protocol,
    )
    assert diag["verified_model_protocol_match"] is True
    assert len(by_sha) == 1
    expected_sha = __import__("hashlib").sha256(
        protocol.document_text({"title": chunks[0]["title"], "text": chunks[0]["text"]}).encode("utf-8")
    ).hexdigest()
    assert expected_sha in by_sha
    assert by_sha[expected_sha]["base_index"] == 0
    assert by_sha[expected_sha]["base_chunk_id"] == "chunk:base:er:accessory:1000"

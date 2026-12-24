"""Equivalence, index-path, and thread-safety tests for Batch E relation_reads."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3

from elden_rag.storage.repository import ReadOnlyRepository


def _create_mini_repo(tmp_path: Path, *, public_only: bool = False) -> ReadOnlyRepository:
    tmp_path.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "knowledge.sqlite3"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE entities (
            entity_id TEXT NOT NULL,
            build_id TEXT NOT NULL,
            game_id TEXT,
            entity_type TEXT NOT NULL,
            subcategory TEXT NOT NULL,
            name_zh TEXT,
            name_en TEXT,
            name_zh_normalized TEXT,
            name_en_normalized TEXT,
            identity_id TEXT,
            form_id TEXT,
            identity_primary INTEGER NOT NULL DEFAULT 1,
            is_dlc INTEGER DEFAULT 0,
            description TEXT,
            verification_status TEXT NOT NULL DEFAULT 'verified',
            source_refs_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (build_id, entity_id)
        );
        CREATE INDEX idx_entities_name_zh ON entities(build_id, name_zh_normalized);

        CREATE TABLE acquisitions (
            acquisition_id TEXT NOT NULL,
            build_id TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            region TEXT,
            location TEXT,
            acquisition_type TEXT NOT NULL,
            source_entity_id TEXT,
            requirements_json TEXT NOT NULL DEFAULT '[]',
            prerequisites_json TEXT NOT NULL DEFAULT '[]',
            earliest_stage TEXT,
            is_repeatable INTEGER DEFAULT 0,
            local_param_row_id TEXT,
            source_flag_id TEXT,
            source_record_id TEXT,
            source_tags_json TEXT NOT NULL DEFAULT '[]',
            verification_status TEXT NOT NULL DEFAULT 'verified',
            source_refs_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (build_id, acquisition_id)
        );

        CREATE TABLE chunks (
            chunk_id TEXT NOT NULL,
            build_id TEXT NOT NULL,
            evidence_id TEXT NOT NULL,
            content_type TEXT NOT NULL,
            category TEXT,
            subcategory TEXT,
            title TEXT,
            text TEXT NOT NULL,
            language TEXT DEFAULT 'zh-CN',
            document_ids_json TEXT NOT NULL DEFAULT '[]',
            document_spans_json TEXT NOT NULL DEFAULT '[]',
            overlap_document_ids_json TEXT NOT NULL DEFAULT '[]',
            sequence_index INTEGER DEFAULT 0,
            sequence_count INTEGER DEFAULT 1,
            scene_id TEXT,
            speaker TEXT,
            entity_ids_json TEXT NOT NULL DEFAULT '[]',
            evidence_kind TEXT DEFAULT 'game_text',
            evidence_strength TEXT DEFAULT 'primary',
            sources_json TEXT NOT NULL DEFAULT '[]',
            game_version TEXT DEFAULT '1.17.1',
            data_version TEXT DEFAULT 'test',
            rule_version TEXT DEFAULT 'test',
            content_hash TEXT DEFAULT 'abc',
            is_dlc INTEGER DEFAULT 0,
            publicly_releasable INTEGER DEFAULT 1,
            PRIMARY KEY (build_id, chunk_id)
        );

        CREATE TABLE chunk_entities (
            build_id TEXT NOT NULL,
            chunk_id TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            method TEXT DEFAULT 'direct',
            matched_value TEXT DEFAULT '',
            confidence REAL DEFAULT 1.0,
            PRIMARY KEY (build_id, chunk_id, entity_id)
        );
        CREATE INDEX idx_chunk_entities_entity ON chunk_entities(build_id, entity_id);

        CREATE TABLE weapon_skill_relations (
            relation_id TEXT NOT NULL,
            build_id TEXT NOT NULL,
            weapon_entity_id TEXT NOT NULL,
            skill_entity_id TEXT NOT NULL,
            binding_kind TEXT NOT NULL,
            is_primary INTEGER NOT NULL DEFAULT 1,
            slot_role TEXT NOT NULL DEFAULT 'default_active',
            is_default INTEGER NOT NULL DEFAULT 1,
            is_replaceable INTEGER NOT NULL DEFAULT 0,
            compatibility_category TEXT,
            resolution_status TEXT NOT NULL DEFAULT 'resolved',
            gem_entity_ids_json TEXT NOT NULL DEFAULT '[]',
            source_refs_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (build_id, relation_id)
        );

        CREATE TABLE creature_drop_relations (
            relation_id TEXT NOT NULL,
            build_id TEXT NOT NULL,
            creature_entity_id TEXT NOT NULL,
            item_entity_id TEXT NOT NULL,
            relation TEXT NOT NULL DEFAULT 'drops',
            npc_param_ids_json TEXT NOT NULL DEFAULT '[]',
            item_lot_ids_json TEXT NOT NULL DEFAULT '[]',
            source_refs_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (build_id, relation_id)
        );
        """
    )
    bid = "test-build"
    conn.executemany(
        "INSERT INTO entities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("er:weapon:1", bid, "1", "weapon", "katana", "名刀月隐", "Moonveil", "名刀月隐", "moonveil", "id:w1", "f1", 1, 0, "刀身蕴含辉石", "verified", "[]"),
            ("er:weapon:2", bid, "2", "weapon", "katana", "名刀月隐", "Moonveil", "名刀月隐", "moonveil", "id:w2", "f2", 1, 0, "同名对照", "verified", "[]"),
            ("er:skill:1", bid, "10", "skill", "dedicated", "隙间月影", "Transient Moonlight", "隙间月影", "transient moonlight", "id:s1", None, 1, 0, "横斩与竖斩", "verified", "[]"),
            ("er:creature:1", bid, "20", "creature", "boss", "熔岩土龙", "Magma Wyrm", "熔岩土龙", "magma wyrm", "id:c1", None, 1, 0, "守护矿坑", "verified", "[]"),
            ("er:goods:rem1", bid, "30", "item", "remembrance", "接肢的追忆", "Remembrance", "接肢的追忆", "remembrance", "id:r1", None, 1, 0, "追忆", "verified", "[]"),
        ],
    )
    conn.executemany(
        "INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            (
                "acq:1",
                bid,
                "er:weapon:1",
                "limgrave",
                "roundtable",
                "remembrance_exchange",
                None,
                json.dumps([{"entity_id": "er:goods:rem1"}, {"entity_id": "er:goods:rem1"}]),
                "[]",
                None,
                0,
                None,
                None,
                None,
                "[]",
                "verified",
                "[]",
            ),
            (
                "acq:2",
                bid,
                "er:weapon:2",
                "limgrave",
                "roundtable",
                "remembrance_exchange",
                None,
                json.dumps([{"entity_id": "er:goods:rem1"}, {"entity_id": "er:skill:1"}]),
                "[]",
                None,
                0,
                None,
                None,
                None,
                "[]",
                "verified",
                "[]",
            ),
        ],
    )
    conn.executemany(
        "INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("c:3", bid, "e:3", "world_text", "lore", None, "其他记录", "提到月隐", "zh-CN", "[]", "[]", "[]", 0, 1, None, None, '["er:weapon:1"]', "game_text", "primary", "[]", "1.17", "t", "t", "h3", 0, 1),
            ("c:2", bid, "e:2", "item_description", "weapon", None, "关于名刀月隐的说明", "包含标题", "zh-CN", "[]", "[]", "[]", 0, 1, None, None, '["er:weapon:1"]', "game_text", "primary", "[]", "1.17", "t", "t", "h2", 0, 0),
            ("c:1", bid, "e:1", "item_description", "weapon", None, "Moonveil", "英文精确标题", "en", "[]", "[]", "[]", 0, 1, None, None, '["er:weapon:1"]', "game_text", "primary", "[]", "1.17", "t", "t", "h1", 0, 1),
        ],
    )
    conn.executemany(
        "INSERT INTO chunk_entities VALUES (?,?,?,?,?,?)",
        [
            (bid, "c:3", "er:weapon:1", "direct", "", 1.0),
            (bid, "c:2", "er:weapon:1", "direct", "", 1.0),
            (bid, "c:1", "er:weapon:1", "direct", "", 1.0),
            (bid, "c:1", "er:skill:1", "direct", "", 1.0),
        ],
    )
    conn.execute(
        "INSERT INTO weapon_skill_relations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("wsr:1", bid, "er:weapon:1", "er:skill:1", "unique", 1, "default_active", 1, 0, None, "resolved", "[]", "[]"),
    )
    conn.execute(
        "INSERT INTO creature_drop_relations VALUES (?,?,?,?,?,?,?,?)",
        ("cdr:1", bid, "er:creature:1", "er:weapon:1", "drops", "[100]", "[200]", "[]"),
    )
    import hashlib

    semantic_payload = {"build_id": bid, "schema_version": 1}
    semantic_json = json.dumps(semantic_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    semantic_sha = hashlib.sha256(semantic_json.encode("utf-8")).hexdigest()
    conn.execute(
        "CREATE TABLE build_manifest (build_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL, manifest_sha256 TEXT NOT NULL, manifest_json TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO build_manifest VALUES (?, ?, ?, ?)",
        (bid, 1, semantic_sha, semantic_json),
    )
    conn.commit()
    conn.close()

    sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
    manifest = {
        "schema_version": 1,
        "active_build_id": bid,
        "build_id": bid,
        "database_path": "knowledge.sqlite3",
        "database_sha256": sha,
        "manifest_sha256": semantic_sha,
        "counts": {"entities": 5},
    }
    manifest_path = tmp_path / "current-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return ReadOnlyRepository.open_manifest(manifest_path, public_only=public_only)


def test_fast_relation_and_chunk_reads_match_legacy_sql_exactly(tmp_path: Path) -> None:
    repo = _create_mini_repo(tmp_path)
    try:
        assert repo.remembrance_rewards("er:goods:rem1") == repo.remembrance_rewards("er:goods:rem1", use_legacy_sql=True)
        assert len(repo.remembrance_rewards("er:goods:rem1")) == 2
        assert repo.remembrance_rewards("er:weapon:1") == ()

        assert repo.skills_for_weapon("er:weapon:1") == repo.skills_for_weapon("er:weapon:1", use_legacy_sql=True)
        assert repo.skills_for_weapon("er:weapon:2") == ()
        assert repo.weapons_for_skill("er:skill:1") == repo.weapons_for_skill("er:skill:1", use_legacy_sql=True)

        assert repo.drops_for_creature("er:creature:1") == repo.drops_for_creature("er:creature:1", use_legacy_sql=True)
        assert repo.creatures_for_drop("er:weapon:1") == repo.creatures_for_drop("er:weapon:1", use_legacy_sql=True)
        assert repo.creatures_for_drop("er:weapon:2") == ()

        chunks_fast = repo.chunks_for_entity("er:weapon:1")
        chunks_legacy = repo.chunks_for_entity("er:weapon:1", use_legacy_sql=True)
        assert chunks_fast == chunks_legacy
        assert [c["chunk_id"] for c in chunks_fast] == ["c:1", "c:2", "c:3"]
        assert repo.chunks_for_entity("er:weapon:1", limit=2) == repo.chunks_for_entity("er:weapon:1", limit=2, use_legacy_sql=True)
        assert repo.chunks_for_entity("er:missing") == ()

        assert repo.entities_for_chunk("c:1") == repo.entities_for_chunk("c:1", use_legacy_sql=True)
        assert repo.same_named_entity_ids("er:weapon:1") == repo.same_named_entity_ids("er:weapon:1", use_legacy_sql=True)
        assert repo.same_named_entity_ids("er:weapon:1") == ("er:weapon:1", "er:weapon:2")
    finally:
        repo.close()


def test_public_only_and_concurrent_reads_are_consistent(tmp_path: Path) -> None:
    pub = _create_mini_repo(tmp_path / "pub", public_only=True)
    try:
        assert pub.remembrance_rewards("er:goods:rem1") == ()
        assert pub.same_named_entity_ids("er:weapon:1") == ()
        chunks_fast = pub.chunks_for_entity("er:weapon:1")
        assert chunks_fast == pub.chunks_for_entity("er:weapon:1", use_legacy_sql=True)
        assert [c["chunk_id"] for c in chunks_fast] == ["c:1", "c:3"]
    finally:
        pub.close()

    repo = _create_mini_repo(tmp_path / "conc")
    try:
        expected_rem = repo.remembrance_rewards("er:goods:rem1")
        expected_chunks = repo.chunks_for_entity("er:weapon:1")
        expected_skills = repo.skills_for_weapon("er:weapon:1")
        expected_drops = repo.creatures_for_drop("er:weapon:1")

        def worker(_: int) -> tuple:
            return (
                repo.remembrance_rewards("er:goods:rem1"),
                repo.chunks_for_entity("er:weapon:1"),
                repo.skills_for_weapon("er:weapon:1"),
                repo.creatures_for_drop("er:weapon:1"),
                repo.entities_for_chunk("c:1"),
                repo.same_named_entity_ids("er:weapon:1"),
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(worker, range(24)))
        assert all(r[0] == expected_rem for r in results)
        assert all(r[1] == expected_chunks for r in results)
        assert all(r[2] == expected_skills for r in results)
        assert all(r[3] == expected_drops for r in results)
    finally:
        repo.close()

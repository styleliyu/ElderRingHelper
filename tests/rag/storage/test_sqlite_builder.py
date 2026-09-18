from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from elden_rag.storage import BuildInputError, ReadOnlyRepository, SQLiteBuilder


REPO_ROOT = Path(__file__).resolve().parents[3]
P0_ROOT = REPO_ROOT / "data" / "p0"
DOCUMENTS = REPO_ROOT / "data" / "normalized" / "documents.jsonl"
P0_SCHEMA = REPO_ROOT / "schemas" / "p0.schema.json"
RAG_BUILD = REPO_ROOT / "artifacts" / "rag" / "p1-4529453fc01e697b"


def _builder(output_root: Path, *, rag_build_dir: Path = RAG_BUILD) -> SQLiteBuilder:
    return SQLiteBuilder(
        p0_root=P0_ROOT,
        documents_path=DOCUMENTS,
        schema_path=P0_SCHEMA,
        rag_build_dir=rag_build_dir,
        output_root=output_root,
    )


def test_full_build_has_expected_tables_counts_and_read_only_runtime(tmp_path: Path) -> None:
    result = _builder(tmp_path).build()

    assert result.manifest.build_id.startswith("p1-")
    assert result.manifest.build_id != "p1-4529453fc01e697b"
    assert result.manifest.options["base_build_id"] == "p1-4529453fc01e697b"
    assert result.manifest.counts["entities"] == 4514
    assert result.manifest.counts["weapon_skill_relations"] == 9547
    assert result.manifest.counts["skill_reference_values"] == 0
    assert result.manifest.counts["creature_drop_relations"] == 15
    assert result.manifest.counts["chunks"] == 13988
    assert result.manifest.counts["relations"] == 22
    assert result.manifest.counts["candidate_relations"] == 383
    assert json.loads(result.current_manifest_path.read_text(encoding="utf-8"))["active_build_id"] == result.build_id

    with ReadOnlyRepository.open_current(tmp_path) as repository:
        assert repository.counts()["chunk_entities"] == 16645
        assert repository.find_entities_by_alias("菈妮")[0]["entity_id"] == "er:npc:110600"
        assert repository.find_entities_by_alias("黑刀")[0]["entity_id"] == "er:weapon:1010000"
        assert repository.get_entity("er:npc:110600")["name_zh"] == "魔女菈妮"
        drops = repository.drops_for_creature("er:npc:904660310")
        assert {row["item_entity_id"] for row in drops} == {
            "er:weapon:23120000",
            "er:weapon:42010000",
        }
        sources = repository.creatures_for_drop("er:weapon:23120000")
        assert [row["creature_entity_id"] for row in sources] == [
            "er:npc:904660310"
        ]
        assert all("drop_rate" not in row for row in (*drops, *sources))
        dagger_skills = repository.skills_for_weapon("er:weapon:1000000")
        assert sum(row["slot_role"] == "default_active" for row in dagger_skills) == 1
        assert any(row["slot_role"] == "compatible_candidate" for row in dagger_skills)
        assert dagger_skills[0]["is_replaceable"] is True
        fixed_skills = repository.skills_for_weapon("er:weapon:3550000")
        assert [row["slot_role"] for row in fixed_skills] == ["default_active"]
        assert fixed_skills[0]["is_replaceable"] is False
        assert repository.get_chunk("chunk:782b87f4f2149499be1ca9307aa988a6")["chunk_id"]
        with pytest.raises(sqlite3.OperationalError):
            repository._connection.execute("DELETE FROM entities")

    connection = sqlite3.connect(result.database_path)
    try:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'virtual table')"
            )
        }
        assert {
            "build_manifest",
            "entities",
            "aliases",
            "facts",
            "acquisitions",
            "stats",
            "relations",
            "chunks",
            "chunk_entities",
            "weapon_skill_relations",
            "skill_reference_values",
            "creature_drop_relations",
            "sources",
            "chunks_fts",
        } <= table_names
        assert connection.execute("SELECT COUNT(*) FROM chunks_fts").fetchone()[0] == 13988
        assert connection.execute("SELECT COUNT(*) FROM weapon_skill_relations").fetchone()[0] == 9547
        assert connection.execute("SELECT COUNT(*) FROM creature_drop_relations").fetchone()[0] == 15
    finally:
        connection.close()


def test_failed_input_does_not_replace_current_manifest(tmp_path: Path) -> None:
    result = _builder(tmp_path).build()
    before = result.current_manifest_path.read_bytes()

    with pytest.raises(BuildInputError):
        _builder(tmp_path, rag_build_dir=tmp_path / "missing-p1-build").build()

    assert result.current_manifest_path.read_bytes() == before
    assert json.loads(result.current_manifest_path.read_text(encoding="utf-8"))["active_build_id"] == result.build_id


def test_repository_rejects_a_mixed_database_and_manifest(tmp_path: Path) -> None:
    result = _builder(tmp_path).build()
    current = json.loads(result.current_manifest_path.read_text(encoding="utf-8"))
    current["database_sha256"] = "0" * 64
    result.current_manifest_path.write_text(
        json.dumps(current, ensure_ascii=False), encoding="utf-8"
    )

    with pytest.raises(Exception, match="database hash"):
        ReadOnlyRepository.open_current(tmp_path)

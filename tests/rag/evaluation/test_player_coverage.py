from contextlib import closing
import json
import sqlite3

import pytest

from elden_rag.evaluation.player_coverage import freeze_coverage, sha256


def test_freeze_keeps_zero_missing_isolated_characters_and_fixed_denominator(tmp_path, monkeypatch):
    import elden_rag.evaluation.player_coverage as module

    monkeypatch.setattr(module, "require_ignored", lambda *args: None)
    data = tmp_path / "data"
    (data / "p0").mkdir(parents=True)
    (data / "sources/detail-structured").mkdir(parents=True)
    (data / "sources/detail-structured/source_manifest.json").write_text("{}")
    entities = [dict(entity_id="er:weapon:1", entity_type="weapon", name_en="A", is_dlc=False),
                dict(entity_id="er:character:1", entity_type="character", name_en="B", is_dlc=True),
                dict(entity_id="er:boss:1", entity_type="boss", name_en="C", is_dlc=True)]
    (data / "p0/entities.jsonl").write_text("\n".join(json.dumps(row) for row in entities))
    root = tmp_path / "detail"
    root.mkdir()
    database = root / "db.sqlite3"
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript("""
            CREATE TABLE entities (entity_id TEXT);
            CREATE TABLE detail_records (detail_record_id TEXT, entity_id TEXT,
                base_json TEXT, scaling_json TEXT, source_refs_json TEXT,
                game_version TEXT, context TEXT, upgrade_level INTEGER, affinity TEXT);
            CREATE TABLE acquisitions (entity_id TEXT, acquisition_id TEXT);
            CREATE TABLE relations (relationship_id TEXT);
            CREATE TABLE sources (source_key TEXT);
        """)
        db.execute("INSERT INTO detail_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   ("detail:1", "er:weapon:1", '{"weight":0}', '{}', '[]', 'v1', 'shared', 0, 'standard'))
    pointer = dict(active_build_id="b1", database_path="db.sqlite3", database_sha256=sha256(database))
    (root / "current-manifest.json").write_text(json.dumps(pointer))
    kwargs = dict(project=tmp_path, data_root=data, detail_root=root)
    handles = []
    connect = sqlite3.connect

    def tracked(*args, **options):
        handle = connect(*args, **options)
        handles.append(handle)
        return handle

    monkeypatch.setattr(sqlite3, "connect", tracked)
    first = freeze_coverage(**kwargs, destination=tmp_path / "freeze1")
    second = freeze_coverage(**kwargs, destination=tmp_path / "freeze2")
    assert len(handles) == 2
    for handle in handles:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            handle.execute("SELECT 1")
    assert first == second
    assert first["characters"] == first["characters_without_edges"] == 1
    assert first["relation_directory_candidates"] == 2
    assert first["p10_reviewed_relations"] == 0
    fields = [json.loads(line) for line in (tmp_path / "freeze1/fields.jsonl").read_text(encoding="utf-8").splitlines()]
    assert next(row for row in fields if row["field"] == "weight")["status"] == "known"
    assert next(row for row in fields if row["field"] == "attack.physical")["status"] == "missing"
    assert next(row for row in fields if row["field"] == "hp")["context"]["cycle"] is None
    for name, digest in first["outputs"].items():
        assert sha256(tmp_path / "freeze1" / name) == digest
    with pytest.raises(ValueError, match="already exists"):
        freeze_coverage(**kwargs, destination=tmp_path / "freeze1")
    database.write_bytes(b"changed")
    with pytest.raises(ValueError, match="match pointer"):
        freeze_coverage(**kwargs, destination=tmp_path / "freeze3")
    pointer["database_sha256"] = sha256(database)
    (root / "current-manifest.json").write_text(json.dumps(pointer))
    with pytest.raises(sqlite3.DatabaseError):
        freeze_coverage(**kwargs, destination=tmp_path / "freeze3")
    assert len(handles) == 3
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        handles[-1].execute("SELECT 1")
    database.replace(tmp_path / "damaged.sqlite3")

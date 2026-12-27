"""Map-only bulk decoding must preserve the selected repository's row semantics."""
from __future__ import annotations

from contextlib import closing
import json
import sqlite3

import pytest

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_grace_snapshot import _SourceDigests, _digest
from elden_rag.storage.map_routes import route_acquisitions


pytestmark = pytest.mark.synthetic_contract


def test_bulk_decode_reuses_only_identical_inputs_and_keeps_repository_order(monkeypatch):
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE acquisitions(
            build_id, acquisition_id, entity_id, location, source_refs_json, prerequisites_json,
            requirements_json, source_tags_json, region, source_entity_id, earliest_stage, acquisition_type
        )""")
        ref = json.dumps([{"source_id": "local_regulation", "revision": "a"}])
        for i in range(120):
            db.execute("INSERT INTO acquisitions VALUES (?,?,?,?,?,?,?,?,NULL,NULL,NULL,'pickup')", (
                "other" if i == 57 else "active", str(120 - i), f"er:weapon:{i % 3}", f"location {i}",
                ref, None, json.dumps([{"count": i % 2}]), '["verified"]',
            ))
        repo = object.__new__(DetailReadOnlyRepository)
        repo._current_manifest = {"active_build_id": "active"}
        repo._connection, repo._overlay_mode = db, False
        expected = list(repo.iter_acquisitions())
        calls = []
        original = repo._decode_row

        def decode(table, record):
            calls.append(table)
            return original(table, record)

        monkeypatch.setattr(repo, "_decode_row", decode)
        assert list(route_acquisitions(repo)) == expected
        assert calls == ["acquisitions", "acquisitions"]
        db.execute("UPDATE acquisitions SET source_refs_json=? WHERE acquisition_id='120'",
                   (json.dumps([{"source_id": "local_regulation", "withdrawn": True}]),))
        fresh = list(route_acquisitions(repo))
        assert fresh[0]["source_refs"][0]["withdrawn"] and fresh[1:] == expected[1:]
        db.execute("UPDATE acquisitions SET location=NULL, requirements_json=NULL")
        assert list(route_acquisitions(repo)) == []
        for i, field in enumerate(("region", "earliest_stage", "source_entity_id", "prerequisites_json"), 1):
            db.execute(f"UPDATE acquisitions SET {field}=? WHERE acquisition_id=?", (json.dumps("cue"), str(i)))
        db.execute("UPDATE acquisitions SET acquisition_type='crafting' WHERE acquisition_id='5'")
        db.execute("UPDATE acquisitions SET acquisition_type='starting_equipment' WHERE acquisition_id='6'")
        assert [row["acquisition_id"] for row in route_acquisitions(repo)] == ["6", "5", "4", "3", "2", "1"]
        monkeypatch.setattr(repo, "iter_acquisitions", lambda: iter([fresh[1]]))
        assert list(route_acquisitions(repo)) == [fresh[1]]


def test_digest_cache_matches_full_source_including_mutations_and_non_string_metadata():
    digest = _SourceDigests()
    refs = [{"source_id": "local_regulation", "revision": "a", "game_version": None}]
    original = digest(refs)
    assert original == {_digest(refs[0])} and digest([dict(refs[0])]) == original
    for key, value in (
        ("revision", "b"), ("uses", ["local"]), ("withdrawn", True), ("withdrawn", 1), ("withdrawn", "1"),
    ):
        refs[0][key] = value
        assert digest(refs) == {_digest(refs[0])} and digest(refs) != original
    refs[0]["uses"].append("other")
    assert digest(refs) == {_digest(refs[0])}

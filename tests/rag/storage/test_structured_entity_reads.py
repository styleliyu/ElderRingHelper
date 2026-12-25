"""Regression checks for structured detail lookups on a frozen SQLite schema."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing, contextmanager
import sqlite3

import pytest

from elden_rag.storage import ReadOnlyRepository


_TABLES = {
    "acquisitions": ("acquisition_id", "idx_acquisitions_entity"),
    "facts": ("fact_id", "idx_facts_entity_type"),
    "stats": ("stat_id", "idx_stats_entity_context"),
}


@contextmanager
def _repository(table: str, *, indexed: bool = True, overlay: bool = False) -> Iterator[ReadOnlyRepository]:
    column, index = _TABLES[table]
    source = "inherited" if overlay else table
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        fields = ", ".join(f"{name} TEXT DEFAULT '[]'" for name in sorted(ReadOnlyRepository._JSON_COLUMNS[table]))
        unique = "entity_id, game_version, context" if table == "stats" else column
        suffix = {"facts": ", fact_type", "stats": ", context"}.get(table, "")
        db.execute(
            f"CREATE TABLE {source} ({column} TEXT PRIMARY KEY, build_id TEXT, entity_id TEXT, "
            f"game_version TEXT, context TEXT, fact_type TEXT, {fields}, UNIQUE(build_id, {unique}))"
        )
        if indexed:
            db.execute(f"CREATE INDEX {index} ON {source}(build_id, entity_id{suffix})")
        db.executemany(
            f"INSERT INTO {source}({column},build_id,entity_id) VALUES(?,?,?)",
            [("z", "active", "one"), ("a", "active", "one"), ("other", "old", "one"),
             ("c", "active", "two"), ("b", "active", "three")],
        )
        if overlay:
            db.execute(f"CREATE TABLE local AS SELECT * FROM inherited WHERE 0")
            db.execute(f"INSERT INTO local({column},build_id,entity_id) VALUES('m','active','one')")
            db.execute(f"CREATE TEMP VIEW {table} AS SELECT * FROM inherited UNION ALL SELECT * FROM local")
        repo = object.__new__(ReadOnlyRepository)
        repo._connection = db
        repo._current_manifest = {"active_build_id": "active"}
        repo._overlay_mode = overlay
        yield repo


@pytest.mark.parametrize("table", _TABLES)
def test_single_entity_lookup_seeks_by_build_and_entity(table: str) -> None:
    column, _ = _TABLES[table]
    with _repository(table) as repo:
        statements: list[str] = []
        repo._connection.set_trace_callback(statements.append)
        rows = getattr(repo, f"{table}_for_entities")(["one", "one"])
        repo._connection.set_trace_callback(None)
        assert [row[column] for row in rows["one"]] == ["a", "z"]
        assert rows["one"][0]["source_refs"] == []
        query, = statements
        plan = [row[3] for row in repo._connection.execute("EXPLAIN QUERY PLAN " + query)]
        assert any("build_id=? AND entity_id=?" in step for step in plan), plan


@pytest.mark.parametrize("table", _TABLES)
def test_missing_entity_index_keeps_sorting_across_batch_boundary(table: str) -> None:
    column, _ = _TABLES[table]
    with _repository(table, indexed=False) as repo:
        read = getattr(repo, f"{table}_for_entities")
        assert read([]) == {}
        keys = ["three", *(f"missing:{n}" for n in range(398)), "two", "one"]
        rows = read(iter([*keys, "", "one"]))
        assert list(rows) == keys
        assert [row[column] for group in rows.values() for row in group] == ["b", "c", "a", "z"]
        assert all(rows[entity] == () for entity in keys[1:-2])


@pytest.mark.parametrize("table", ["facts", "stats"])
def test_structured_overlay_keeps_inherited_and_local_rows_in_id_order(table: str) -> None:
    column, _ = _TABLES[table]
    with _repository(table, overlay=True) as repo:
        read = getattr(repo, f"{table}_for_entities")
        statements: list[str] = []
        repo._connection.set_trace_callback(statements.append)
        rows = read(["one"])
        repo._connection.set_trace_callback(None)
        query, = statements
        plan = [row[3] for row in repo._connection.execute("EXPLAIN QUERY PLAN " + query)]
        assert not any("LIST SUBQUERY" in step for step in plan), plan
        assert [row[column] for row in rows["one"]] == ["a", "m", "z"]
        assert rows["one"] == read(["two", "one"])["one"]

import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest


SPEC = importlib.util.spec_from_file_location(
    "compatibility_audit", Path(__file__).resolve().parents[1] / "scripts/audit_detail_compatibility.py"
)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def database(build_id):
    db = sqlite3.connect(":memory:")
    db.execute("create table entities(entity_id text primary key, build_id text, description text)")
    db.execute("insert into entities values ('entity:1', ?, 'private fixture text')", (build_id,))
    return db


def test_build_identity_does_not_mask_content_compatibility():
    a, b = database("old"), database("new")
    try:
        result = audit.compare_tables(a, b)
        assert result["entities"]["status"] == "equal"
        assert "private fixture text" not in json.dumps(result)
    finally:
        a.close()
        b.close()


def test_detects_modified_removed_and_added_entities_without_exporting_values():
    a, b = database("old"), database("new")
    try:
        a.execute("insert into entities values ('removed', 'old', 'hidden')")
        b.execute("insert into entities values ('added', 'new', 'hidden')")
        b.execute("update entities set description='changed private text' where entity_id='entity:1'")
        result = audit.compare_tables(a, b)["entities"]
        assert (result["added"], result["removed"], result["modified"]) == (1, 1, 1)
        assert result["changed_columns"] == {"description": 1}
        assert "private" not in json.dumps(result)
    finally:
        a.close()
        b.close()


def test_schema_drift_is_reported_even_with_same_row_count():
    a, b = database("old"), database("new")
    try:
        b.execute("alter table entities add column new_field text")
        assert audit.compare_tables(a, b)["entities"]["status"] == "schema_changed"
    finally:
        a.close()
        b.close()


def test_duplicate_rows_are_counted_for_tables_without_primary_keys():
    a, b = sqlite3.connect(":memory:"), sqlite3.connect(":memory:")
    try:
        for db in (a, b):
            db.execute("create table links(value text)")
            db.execute("insert into links values ('same')")
        b.execute("insert into links values ('same')")
        result = audit.compare_tables(a, b)["links"]
        assert (result["added"], result["removed"]) == (1, 0)
    finally:
        a.close()
        b.close()


def test_rejects_database_that_does_not_match_manifest(tmp_path):
    (tmp_path / "knowledge.sqlite3").write_bytes(b"modified")
    (tmp_path / "build-manifest.json").write_text(json.dumps({"build_id": "fixture", "database_sha256": "invalid"}))
    with pytest.raises(ValueError, match="hash mismatch"):
        audit.open_build(tmp_path)

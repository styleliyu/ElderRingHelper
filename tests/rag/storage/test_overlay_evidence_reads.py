"""Point reads must remain inside the verified overlay views, including aliases."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from test_overlay_architecture import _create_base_runtime_db

from elden_rag.storage.overlay import build_overlay_runtime_db
from elden_rag.storage.repository import ReadOnlyRepository


@pytest.fixture
def overlay(tmp_path: Path) -> Path:
    base, digest = _create_base_runtime_db(tmp_path / "base/rag.sqlite3", "base-rag-1")
    root = tmp_path / "mod"
    kept, changed, removed = "er:accessory:1000", "er:accessory:1001", "er:goods:2990"
    refs = [{"dataset": "the-hollow-throne", "source_id": "example", "kind": "fact",
             "path": "local://fixture", "revision": "mod-1", "record_ids": ["1"]}]
    spec = {
        "dataset_id": "the-hollow-throne", "release_version": "mod-1", "rules_version": "test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [
            {"entity_id": eid, "base_entity_id": eid, "storage_mode": mode, "diff_status": diff,
             "mapping_status": mapping, "reuse_reason": "test", "source_refs": refs}
            for eid, mode, diff, mapping in (
                (kept, "inherited_full", "unchanged", "matched"),
                (changed, "field_override", "modified", "matched"),
                (removed, "tombstone", "removed", "removed"),
            )
        ],
        "inherited_chunks": [
            {"entity_id": kept, "base_chunk_id": f"chunk:base:{kept}",
             "chunk_id": "c:kept", "evidence_id": "e:kept", "source_refs": refs},
        ],
        "local_chunks": [
            {"entity_id": changed, "entity_type": "talisman", "title": "fixture", "text": text,
             "chunk_id": chunk, "evidence_id": evidence, "publicly_releasable": public, "source_refs": refs}
            for chunk, evidence, text, public in (
                ("c:new", "e:new", "replacement", 1),
                ("c:private", "acq:local", "private chunk shadows a structured ID", 0),
            )
        ],
        "stats_deltas": {
            "excluded": [{"entity_id": changed, "context": "shared"}],
            "local": [{"entity_id": changed, "stat_id": "st:local", "game_version": "mod-1",
                       "context": "shared", "weight": 0, "source_refs": refs}],
        },
        "acquisition_deltas": {
            "removed_ids": ["acq:base:2"],
            "linked": [{"entity_id": kept, "base_acquisition_id": "acq:base:2",
                        "acquisition_id": "acq:linked", "link_kind": "route_partial_v2",
                        "location_mode": "set", "location_val": "new place", "match_basis": "test",
                        "source_refs": refs}],
            "added": [{"entity_id": changed, "acquisition_id": "acq:local", "acquisition_type": "map_lot",
                       "local_param_row_id": "123", "source_record_id": "lot:123", "source_refs": refs}],
        },
    }
    build_overlay_runtime_db(
        output_root=root, base_db_path=base, base_build_id="base-rag-1", base_db_sha256=digest,
        schema_version=1, spec=spec,
    )
    return root


@pytest.mark.parametrize("public_only", [False, True])
def test_batch_matches_point_reads_without_leaking_base_rows(overlay: Path, public_only: bool) -> None:
    unavailable = (
        "chunk:base:er:accessory:1000", "evidence:base:er:accessory:1001",
        "chunk:base:er:goods:2990", "chunk:base:er:skill:100", "st:1001", "acq:base:2",
        "unknown", "", "a' OR 1=1 --",
    )
    ids = (
        "acq:linked", "st:1000", "e:kept", "e:new", *unavailable, "acq:local", "c:private",
        "st:local", "c:kept", "c:new", "acq:base:1", "st:1000", "e:new",
    )
    with ReadOnlyRepository.open_current(overlay, public_only=public_only) as repo:
        rows = repo.get_evidence_many(iter(ids))
        expected = {key: row for key in dict.fromkeys(ids) if (row := repo.get_evidence(key))}
        assert list(rows.items()) == list(expected.items())
        assert not set(unavailable).intersection(rows)
        assert all(row["build_id"] == repo.build_id for row in rows.values())
        assert rows["acq:linked"]["location"] == "new place"
        assert rows["acq:base:1"]["region"] == "Limgrave"
        assert rows["st:1000"]["weight"] == 0.3
        assert rows["st:local"]["weight"] == 0
        assert rows["e:new"] == rows["c:new"]
        assert rows["c:new"]["text"] == "replacement"
        if public_only:
            assert not {"e:kept", "c:kept", "c:private"}.intersection(rows)
            assert rows["acq:local"]["evidence_type"] == "acquisition"
        else:
            assert rows["e:kept"] == rows["c:kept"]
            assert rows["c:private"] == rows["acq:local"]
            assert rows["acq:local"]["evidence_type"] == "chunk"


def test_overlay_id_batches_bound_statements_without_materializing_views(overlay: Path) -> None:
    ids = [f"missing-{i}" for i in range(405)]
    hits = {0: "e:new", 15: "st:1000", 16: "st:local", 399: "acq:base:1", 400: "acq:linked", 404: "c:new"}
    for pos, key in hits.items():
        ids[pos] = key
    with ReadOnlyRepository.open_current(overlay) as repo:
        assert repo.get_evidence_many([]) == {}
        with pytest.raises(ValueError, match="10000"):
            repo.get_evidence_many(map(str, range(10_001)))
        statements: list[str] = []
        connection = repo._connection
        connection.set_trace_callback(statements.append)
        try:
            rows = repo.get_evidence_many(ids)
        finally:
            connection.set_trace_callback(None)
        assert list(rows) == list(hits.values())
        assert rows == {key: repo.get_evidence(key) for key in hits.values()}
        assert 0 < len(statements) < len(ids) // 3
        for table in ("chunks", "stats", "acquisitions"):
            query = next(sql for sql in statements if f"FROM {table} " in sql or f"JOIN {table} " in sql)
            plan = [row[3] for row in connection.execute("EXPLAIN QUERY PLAN " + query)]
            assert not any(step.startswith(f"MATERIALIZE {table}") for step in plan)


@pytest.mark.parametrize("public_only", [False, True])
def test_regular_build_keeps_one_query_per_table(tmp_path: Path, public_only: bool) -> None:
    base, digest = _create_base_runtime_db(tmp_path / "base-rag-1/knowledge.sqlite3", "base-rag-1")
    with closing(sqlite3.connect(base)) as db:
        manifest_sha = db.execute("SELECT manifest_sha256 FROM build_manifest").fetchone()[0]
    manifest = {
        "active_build_id": "base-rag-1", "schema_version": 1, "database_sha256": digest,
        "database_path": base.relative_to(tmp_path).as_posix(), "manifest_sha256": manifest_sha,
    }
    (tmp_path / "current-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    ids = ["acq:base:2", "evidence:base:er:accessory:1000", "chunk:base:er:accessory:1000", "st:1000"]
    with ReadOnlyRepository.open_current(tmp_path, public_only=public_only) as repo:
        expected = {key: row for key in ids if (row := repo.get_evidence(key))}
        statements: list[str] = []
        repo._connection.set_trace_callback(statements.append)
        try:
            rows = repo.get_evidence_many(ids + [f"missing-{i}" for i in range(396)])
        finally:
            repo._connection.set_trace_callback(None)
        assert list(rows.items()) == list(expected.items())
        assert len(statements) == 5

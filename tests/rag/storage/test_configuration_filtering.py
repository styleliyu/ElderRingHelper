from __future__ import annotations

import json
import math
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import threading
from types import SimpleNamespace
import zlib

import pytest

from elden_rag.retrieval.conditions import NumericPredicate
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.equipment_filtering import read_equipment
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.serving_contract import _RULES
from elden_rag.storage.serving_reads import ServingReads, prepare, prepare_overlay


_PLAYER_V4_RULES = "7eb3967b2c1bb4de78d3f711f3e24fb4cbb6620c0b63079e92b6e0b1a88b5e4a"
_ORIGINAL_PLAYER_V5_RULES = "f0f3d367d698aa21b003b3cdd14015492f88f9c6075cde19438ec7d7a9a30983"


def test_weapon_types_read_once_per_mount_and_never_cross_versions() -> None:
    for version, expected in (("one", {"a", "b"}), ("two", {"c"})):
        with closing(sqlite3.connect(":memory:", check_same_thread=False)) as db:
            db.execute("CREATE TABLE detail_records(build_id,entity_id,detail_kind,base_json)")
            for build, name, kind, value in (
                ("one", "a", "weapon", 1), ("one", "a", "weapon", 2),
                ("one", "b", "shield", 2), ("one", "d", "armor", 1),
                ("one", "e", "ammo", None), ("one", "f", "weapon", "1"),
                ("two", "c", "ammo", 2),
            ):
                db.execute("INSERT INTO detail_records VALUES(?,?,?,?)", (
                    build, name, kind, json.dumps({"categories": {"weapon_type": value}}),
                ))
            queries: list[str] = []
            db.set_trace_callback(queries.append)
            repo = object.__new__(DetailReadOnlyRepository)
            repo._connection = db
            repo._current_manifest = {"active_build_id": version}
            repo._conn_lock = threading.Lock()
            repo._conn_tls = threading.local()
            repo._serving_reads = None
            repo._extra_connections = []
            repo._closed = False
            repo.public_only = True
            assert not repo.eligible_weapon_types([1])
            repo.public_only = False
            assert not repo.eligible_weapon_types([])
            assert not queries
            with ThreadPoolExecutor(max_workers=4) as pool:
                assert all(ids == expected for ids in pool.map(repo.eligible_weapon_types, [[1, 2]] * 12))
            assert repo.eligible_weapon_types([1, 1]) == expected.intersection({"a"})
            assert not repo.eligible_weapon_types([99])
            assert len(queries) == 1
            repo.public_only = True
            assert not repo.eligible_weapon_types([1, 2])
            repo.public_only = False
            repo.close()
            with pytest.raises(RepositoryVersionError):
                repo.eligible_weapon_types([1])


@contextmanager
def _repository(root, *, prepared):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE detail_records(build_id,entity_id,context,detail_kind,computed_json)")
        for name, context, bleed in (("match", "shared", 45), ("other", "shared", 5),
                                     ("other", "pvp", 45), ("hidden", "shared", 45)):
            rows = [{"affinity": "standard", "upgrade_level": level, "weight": 4,
                     "status_buildup": {"bleed": 45}} for level in range(15)]
            rows.extend([
                {"affinity": "cold", "upgrade_level": 11, "weight": 7, "status_buildup": {"bleed": 70}},
                {"affinity": "cold", "upgrade_level": 12, "weight": 3, "status_buildup": {"bleed": bleed}},
            ])
            db.execute("INSERT INTO detail_records VALUES('demo',?,?,'weapon',?)",
                       (name, context, json.dumps({"equipment": {"rows": rows}})))
        repo = SimpleNamespace(database_path=root / "demo.sqlite3", build_id="demo", public_only=False,
                               manifest={"database_sha256": "1" * 64}, _connection=db, _serving_reads=None)
        if prepared:
            path = prepare(repo, detail=True)
            rules = {"current": _RULES, "original": _ORIGINAL_PLAYER_V5_RULES}.get(prepared, _PLAYER_V4_RULES)
            if rules != _RULES:
                with closing(sqlite3.connect(path)) as projection, projection:
                    projection.execute("UPDATE metadata SET payload=json_set(payload,'$.rules',?)", (rules,))
                    projection.execute("ALTER TABLE equipment DROP COLUMN upgrade_level")
                    projection.execute("ALTER TABLE equipment DROP COLUMN affinity")
            repo._serving_reads, status = ServingReads.open_with_status(repo)
            assert status["loaded"] and status["actual_rules"] == rules
            assert repo._serving_reads.has_equipment_axes is (rules == _RULES)
        try:
            yield repo
        finally:
            if repo._serving_reads is not None:
                repo._serving_reads.close()


@pytest.mark.parametrize("prepared", [False, True, "original", "current"])
def test_selector_and_bounds_apply_before_limit_in_context_and_entity_scope(tmp_path, prepared):
    with _repository(tmp_path, prepared=prepared) as repo:
        def matching(*, include=True, context="shared", selected=None):
            return DetailReadOnlyRepository.matching_equipment_configurations(
                repo, branches=((NumericPredicate("status_buildup.bleed", "gt", 40),),
                                (NumericPredicate("weight", "gt", 4),)),
                manual=(NumericPredicate("weight", "lt", 6),),
                contexts=frozenset({context}), entity_ids=frozenset({"match", "other"}),
                include_configurations=include, selected=selected,
            )

        selected = {"affinity": "cold", "upgrade_level": 12}
        all_rows, _ = matching()
        assert [r["upgrade_level"] for r in all_rows["match"]] == list(range(8))
        found, ids = matching(selected=selected)
        assert ids == {"match", "other", "hidden"}
        assert list(found) == ["match"]
        row, = found["match"]
        assert row["affinity"] == "cold" and row["upgrade_level"] == 12
        assert row["branches"] == [0]
        assert matching(selected=selected, include=False)[0] == {"match": ()}
        assert set(matching(selected=selected, context="pvp")[0]) == {"other"}
        assert set(matching(selected={"upgrade_level": 12})[0]) == {"match", "other"}
        assert not matching(selected={"affinity": "cold", "upgrade_level": 11})[0]
        repo.public_only = True
        assert matching(selected=selected) == ({}, frozenset())


@pytest.mark.parametrize(("field", "value", "reason"), [
    ("rules", "f" * 64, "rules_mismatch"),
    ("version", 2, "binding_mismatch"),
    ("database_sha256", "0" * 64, "binding_mismatch"),
    ("public_only", 1, "binding_mismatch"),
    ("build_id", "wrong", "binding_mismatch"),
])
def test_compatible_player_v4_digest_preserves_all_binding_checks(tmp_path, field, value, reason):
    with _repository(tmp_path, prepared=True) as repo:
        repo._serving_reads.close()
        with closing(sqlite3.connect(tmp_path / "serving-reads.sqlite3")) as db, db:
            db.execute("UPDATE metadata SET payload=json_set(payload,?,?)", ("$." + field, value))
        opened, status = ServingReads.open_with_status(repo)
        assert opened is None
        assert status["fallback_reason"] == reason


@pytest.mark.parametrize("overlay", [False, True])
@pytest.mark.parametrize("limit,batch", [(999, 16), (30, 5)])
def test_display_batches_cap_each_owner_after_all_numeric_filters(overlay, limit, batch):
    owners = [f"owner-{n:02}" for n in range(35)]
    requested = frozenset([*owners, "empty", "unknown"])
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE equipment_entities(entity_id TEXT PRIMARY KEY)")
        db.executemany("INSERT INTO equipment_entities VALUES(?)",
                       [(eid,) for eid in (*owners, "empty", "hidden")])
        schema = ("(entity_id TEXT,context TEXT,ordinal INTEGER,payload BLOB,n0 REAL,"
                  "PRIMARY KEY(entity_id,context,ordinal)) WITHOUT ROWID")
        if overlay:
            db.execute("CREATE TABLE base_items" + schema)
            db.execute("CREATE TABLE overrides" + schema)
            db.execute("CREATE VIEW equipment AS SELECT * FROM base_items UNION ALL SELECT * FROM overrides")
        else:
            db.execute("CREATE TABLE equipment" + schema)
        for n in reversed(range(15)):
            table = ("base_items" if n % 2 else "overrides") if overlay else "equipment"
            payload = zlib.compress(json.dumps({
                "weight": n, "affinity": "cold" if n == 13 else "standard", "upgrade_level": n,
            }).encode())
            db.executemany(f"INSERT INTO {table} VALUES(?,?,?,?,?)", [
                (eid, context, n, payload, n) for eid in (*owners, "hidden")
                for context in ("shared", "pve", "pvp") if context != "pve" or n < 9
            ])

        def matching(*, include=True, selected=None):
            return read_equipment(
                db, entity_ids=requested, contexts=frozenset({"shared", "pve"}),
                manual=(NumericPredicate("weight", "between", 4, 13),),
                branches=((NumericPredicate("weight", "lt", 8),), (NumericPredicate("weight", "gt", 9),)),
                include_configurations=include, selected=selected,
            )

        db.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, limit)
        statements: list[str] = []
        db.set_trace_callback(statements.append)
        found, all_ids = matching()
        assert len(statements) == 1 + math.ceil((len(owners) + 1) / batch)
        assert all_ids == {*owners, "empty", "hidden"}
        assert list(found) == owners
        for rows in found.values():
            assert [(row["context"], row["upgrade_level"], row["branches"]) for row in rows] == [
                (context, level, [0]) for context in ("pve", "shared") for level in range(4, 8)
            ]
        statements.clear()
        assert matching(include=False) == (dict.fromkeys(owners, ()), all_ids)
        assert len(statements) == 2
        late, _ = matching(selected={"affinity": "cold", "upgrade_level": 13})
        assert list(late) == owners
        for row, in late.values():
            assert (row["context"], row["upgrade_level"], row["branches"]) == ("shared", 13, [1])
        db.execute("UPDATE " + ("overrides" if overlay else "equipment") + " SET payload=x'00'")
        assert matching(include=False) == (dict.fromkeys(owners, ()), all_ids)


def test_current_projection_filters_typed_axes_before_deserializing_or_capping(tmp_path):
    with _repository(tmp_path, prepared=False) as repo:
        raw = [
            {"upgrade_level": level, "affinity": affinity, "weight": i} for i, (level, affinity) in enumerate([
                (True, "cold"), (1.0, "cold"), ("1", "cold"), (1, 1), (1, None), (1 << 70, "cold"),
                *((1, "cold") for _ in range(16)),
            ])
        ]
        repo._connection.execute("INSERT INTO detail_records VALUES('demo',?,'shared','weapon',?)",
                                 ("typed", json.dumps({"equipment": {"rows": raw}})))
        path = prepare(repo, detail=True)
        with closing(sqlite3.connect(path)) as db, db:
            # A late match must not require decoding any non-matching row.
            db.execute("UPDATE equipment SET payload=x'00' WHERE affinity='standard'")
        with closing(ServingReads.open(repo)) as projection:
            assert projection.has_equipment_axes

            def rows(selected, include=True):
                return projection.equipment(
                    branches=(), manual=(), contexts=frozenset({"shared"}), selected=selected,
                    entity_ids=frozenset({"typed", "match"}), include_configurations=include,
                )[0]

            assert rows({"affinity": "cold", "upgrade_level": 12}, include=False) == {"match": ()}
            assert rows({"affinity": "cold", "upgrade_level": 12})["match"][0]["values"]["weight"] == 3
            assert not rows({"affinity": "1", "upgrade_level": 1})
            cold = rows({"affinity": "cold", "upgrade_level": 1})["typed"]
            assert [r["values"]["weight"] for r in cold] == list(range(6, 14))
            assert not rows({"affinity": "cold' OR 1=1 --"})
            assert all(r["affinity"] != "standard" for r in rows({"affinity": "cold"})["match"])


def test_missing_axis_rejects_current_projection_and_mixed_generation_overlay(tmp_path):
    with _repository(tmp_path, prepared=False) as repo:
        path = prepare(repo, detail=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("ALTER TABLE equipment DROP COLUMN affinity")
        projection, status = ServingReads.open_with_status(repo)
        assert projection is None and not status["loaded"]
        repo.database_path = tmp_path / "mod" / "items.sqlite3"
        repo.database_path.parent.mkdir()
        with pytest.raises(ValueError, match="rebuild the base"):
            prepare_overlay(repo, base_serving_path=path, detail=True)
        assert not (repo.database_path.parent / "serving-reads.sqlite3").exists()

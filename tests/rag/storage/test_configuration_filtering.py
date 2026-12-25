from __future__ import annotations

import json
import sqlite3
from contextlib import closing, contextmanager
from types import SimpleNamespace

import pytest

from elden_rag.retrieval.conditions import NumericPredicate
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.serving_reads import ServingReads, prepare


_PLAYER_V4_RULES = "7eb3967b2c1bb4de78d3f711f3e24fb4cbb6620c0b63079e92b6e0b1a88b5e4a"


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
            with closing(sqlite3.connect(path)) as projection, projection:
                projection.execute("UPDATE metadata SET payload=json_set(payload,'$.rules',?)", (_PLAYER_V4_RULES,))
            repo._serving_reads, status = ServingReads.open_with_status(repo)
            assert status["loaded"] and status["actual_rules"] == _PLAYER_V4_RULES
        try:
            yield repo
        finally:
            if repo._serving_reads is not None:
                repo._serving_reads.close()


@pytest.mark.parametrize("prepared", [False, True])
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

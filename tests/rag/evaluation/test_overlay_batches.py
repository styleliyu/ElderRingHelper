"""Small synthetic stores cover order, evidence and batch boundaries without an encoder."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.build import overlay_batches as batches
from elden_rag.evaluation.build.overlay_builder import (
    _compute_standard_deltas,
    _load_base_vector_text_hashes,
    _standard_member_plan,
)
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_snapshot import load_standard_snapshot
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol
from elden_rag.storage import overlay
from elden_rag.storage.overlay import build_overlay_standard_db, open_overlay_standard_store


def _store(path: Path, *, mod: bool, count: int = 67) -> str:
    dataset = "the-hollow-throne" if mod else "eldenring"
    owner = Release(game="eldenring", dataset=dataset, release="fixture")
    with create_store(path) as db:
        writer = Writer(db, ReleaseSpec(identity=owner, scope="snapshot", languages=("en",), label_en="Test"))
        proof = writer.evidence([{"source_id": dataset, "record_id": "test"}])
        for i in reversed(range(count)):
            number = i if mod else 999 - i
            entity = f"weapon:{number:03}"
            db.execute(
                "INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, entity, "weapon", "sword", str(number), None, None, 1, 0, "", "verified", proof),
            )
            db.execute(
                "INSERT INTO names VALUES(?,?,?,?,?,?)",
                (writer.key, entity, "display", "en", f"Weapon {i}", f"weapon {i}"),
            )
            for slot, affinity, level in ((0, None, 0), (1, "standard", 0), (2, "heavy", 1)):
                if mod and i == 32 and slot == 2:
                    continue
                cid = f"{entity}/{slot}"
                db.execute(
                    "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (writer.key, entity, "v", "shared", None, affinity, level, cid, slot + 1, None, None, proof),
                )
                unit = "other" if mod and i == 31 and slot == 1 else "points"
                for attr in ("z", "a"):
                    db.execute(
                        "INSERT INTO measurements VALUES(?,?,?,?,?,?)",
                        (writer.key, cid, "requirements", attr, i + slot, unit),
                    )
            rows = [
                {"affinity": "heavy", "upgrade_level": 0, "attack": i, "source_refs": [dataset]},
                {"affinity": "heavy", "upgrade_level": 1, "attack": i + (3 if mod and i == 33 else 1)},
            ]
            if mod and i == 34:
                rows.pop()
            computed = {"formula_version": dataset, "equipment": {"rows": rows}}
            db.execute(
                "INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (writer.key, entity, "v", "shared", None, None, "weapon", f"{entity}/m",
                 '{"gem_mount_type":1,"disable_gem_attr":0}', "{}", "{}", json.dumps(computed), "[]", proof),
            )
        writer.bind("a" * 64, "b" * 64)
        return writer.key


def _plans(count: int = 67) -> dict[str, dict]:
    modes = {0: "local_full", 1: "standalone_unverified", 31: "field_override", 65: "tombstone"}
    return {
        f"weapon:{i:03}": {
            "storage_mode": modes.get(i, "inherited_full"),
            "base_entity_id": f"weapon:{999-i:03}",
        }
        for i in reversed(range(count))
    }


def test_standard_deltas_keep_row_order_across_entity_and_measurement_batches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    baseline, current = tmp_path / "base.db", tmp_path / "mod.db"
    base_key, mod_key = _store(baseline, mod=False), _store(current, mod=True)
    with closing(sqlite3.connect(current.as_uri() + "?mode=ro", uri=True)) as db:
        def compare() -> dict:
            return _compute_standard_deltas(
                staging_db=db, base_std_path=baseline, mod_rel_key=mod_key, base_rel_key=base_key,
                member_plans=_plans(),
            )

        statements: list[str] = []
        db.set_trace_callback(statements.append)
        result = compare()
        db.set_trace_callback(None)
        for table in ("configurations", "measurements", "mechanics"):
            assert sum(f"FROM {table} " in sql for sql in statements) == 3
        monkeypatch.setattr(batches, "_ENTITY_BATCH", 7)
        monkeypatch.setattr(batches, "_ID_BATCH", 4)
        assert compare() == result
    expected = [f"weapon:{i:03}/{slot}" for i in (0, 1) for slot in (0, 2, 1)] + ["weapon:031/1"]
    assert [row["id"] for row in result["configurations_local"]] == expected
    assert result["configurations_excluded_ids"] == ["weapon:968/1", "weapon:967/2"]
    assert [(r["configuration"], r["attribute"]) for r in result["measurements_local"]] == [
        (cid, attr) for cid in expected for attr in ("a", "z")
    ]
    assert result["measurements_local"][-1]["unit"] == "other"
    assert [r["entity"] for r in result["mechanics_local"]] == ["weapon:000", "weapon:001"]
    assert result["mechanics_excluded"] == ["weapon:033", "weapon:034"]
    changed, removed = result["mechanics_patches"]
    assert changed["base_entity"] == "weapon:966"
    assert json.loads(changed["row_overrides"]) == [{"affinity": "heavy", "upgrade_level": 1, "attack": 36}]
    assert json.loads(removed["row_removed"]) == [["heavy", 1]]
    assert changed["inherited_row_count"] == removed["inherited_row_count"] == 1


def _write_standard(tmp_path: Path, plans: dict, *, omit: str | None = None) -> Path:
    baseline, current = tmp_path / "base.db", tmp_path / "mod.db"
    output = tmp_path / "standard.sqlite3"
    base_key = _store(baseline, mod=False, count=36)
    mod_key = _store(current, mod=True, count=36)
    if "tombstone:999" in plans:
        with closing(sqlite3.connect(current)) as db, db:
            proof = db.execute("SELECT proof FROM entities LIMIT 1").fetchone()[0]
            for eid, kind in (("weapon:999", "weapon"), ("tombstone:999", "tombstone")):
                db.execute(
                    "INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (mod_key, eid, kind, "reused", None, None, None, 0, 0, "", "verified", proof),
                )
                db.execute(
                    "INSERT INTO names VALUES(?,?,?,?,?,?)",
                    (mod_key, eid, "display", "zh", eid, eid),
                )
    with closing(sqlite3.connect(current.as_uri() + "?mode=ro", uri=True)) as db:
        delta = _compute_standard_deltas(
            staging_db=db, base_std_path=baseline, mod_rel_key=mod_key, base_rel_key=base_key,
            member_plans=plans,
        )
        if omit:
            delta[omit].pop()
        build_overlay_standard_db(
            output_path=output, base_standard_path=baseline, base_release_id=base_key,
            base_release={"game": "eldenring", "dataset": "eldenring", "release": "fixture"},
            mod_release_id=mod_key,
            mod_release={"game": "eldenring", "dataset": "the-hollow-throne", "release": "fixture"},
            rag_hash="a" * 64, detail_hash="b" * 64, mode="standard", rules_version="fixture",
            baseline_manifest_sha256=None, staging_db=db, member_plans=plans, entity_field_overrides={},
            delta_tables=delta,
        )
    return output


@pytest.mark.parametrize("reused", [False, True])
def test_standard_remapping_preserves_the_whole_target_and_excludes_tombstones(tmp_path: Path, reused: bool) -> None:
    plans = {}
    for i, (eid, original) in enumerate(sorted(_plans(36).items())):
        diff = "modified" if i % 2 else "unchanged"
        runtime = dict(original, diff_status=diff, mapping_status="matched", reuse_reason="runtime")
        # The same base record can also have another reviewed target.
        original_id = "weapon:999" if reused and i == 1 else original["base_entity_id"]
        plan, patches = _standard_member_plan(
            {"entity_id": eid}, runtime, original_id, {"id": original_id}, has_aliases=bool(i % 3),
        )
        assert plan["storage_mode"] == "local_full" and not patches
        assert plan["base_entity_id"] is None and plan["reuse_reason"] == "standard_reassigned_entity_id"
        assert plan["mapping_status"] == "matched" and plan["diff_status"] == diff
        assert runtime["reuse_reason"] == "runtime"
        plans[eid] = plan
    if reused:
        plans["weapon:999"] = dict(storage_mode="local_full", diff_status="added", mapping_status="new")
        plans["tombstone:999"] = dict(
            storage_mode="tombstone", base_entity_id="weapon:999", diff_status="removed", mapping_status="removed",
        )
    output = _write_standard(tmp_path, plans)
    with (
        closing(open_overlay_standard_store(output)) as db,
        closing(sqlite3.connect((tmp_path / "mod.db").as_uri() + "?mode=ro", uri=True)) as staged,
    ):
        for table, columns, count in (
            ("entities", "id,kind", 36 + reused),
            ("names", "entity,role,language,value,normalized", 36 + reused),
            ("configurations", "entity,context,affinity,level,id,weight", 107),
            ("measurements", "configuration,category,attribute,magnitude,unit", 214),
            ("mechanics", "entity,context,kind,id,computed", 36),
        ):
            sql = f"SELECT {columns} FROM {table} ORDER BY {columns}"
            expected = [row for row in staged.execute(sql) if row[0] != "tombstone:999"]
            assert len(expected) == count
            assert [tuple(row) for row in db.execute(sql)] == expected


@pytest.mark.parametrize(
    ("mapping", "diff", "base", "mode"),
    [
        ("new", "added", None, "local_full"),
        ("matched", "partial", {"id": "old"}, "standalone_unverified"),
        ("matched", "unknown", {"id": "old"}, "standalone_unverified"),
        ("matched", "modified", None, "standalone_unverified"),
        ("replaced", "replaced", {"id": "old"}, "standalone_unverified"),
    ],
)
def test_different_ids_do_not_promote_unverified_mappings(mapping, diff, base, mode):
    runtime = dict(diff_status=diff, mapping_status=mapping, reuse_reason="original decision")
    plan, patches = _standard_member_plan({"entity_id": "new"}, runtime, "old", base, has_aliases=False)
    assert plan["storage_mode"] == mode and plan["reuse_reason"] == runtime["reuse_reason"]
    assert not patches and plan["base_entity_id"] is None


def test_standard_store_rejects_inheritance_across_entity_ids(tmp_path: Path) -> None:
    plans = _plans(36)
    for plan in plans.values():
        plan.update(diff_status="modified", mapping_status="matched")
    with pytest.raises(ValueError, match="different entity"):
        _write_standard(tmp_path, plans)
    assert not (tmp_path / "standard.sqlite3").exists()


def _local_plans():
    plans = _plans(36)
    for plan in plans.values():
        plan.update(storage_mode="local_full", base_entity_id=None, diff_status="modified", mapping_status="matched")
    return plans


@pytest.mark.parametrize("table", ["names", "configurations", "measurements", "mechanics"])
def test_standard_store_verifies_effective_child_tables_before_publishing(tmp_path: Path, table: str) -> None:
    with pytest.raises(ValueError, match=table):
        _write_standard(tmp_path, _local_plans(), omit=table + "_local")
    assert not (tmp_path / "standard.sqlite3").exists()
    assert not list(tmp_path.glob(".standard-*"))


@pytest.mark.parametrize("field", ["weight", "base", "effects", "scaling", "multipliers", "computed"])
def test_standard_store_rejects_first_changed_value_and_releases_readback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str,
) -> None:
    def change(**kwargs):
        delta = kwargs["delta_tables"]
        if field == "weight":
            delta["configurations_local"][0]["weight"] += 1
        else:
            row = delta["mechanics_local"][0]
            if field == "computed":
                value = json.loads(row[field])
                value["equipment"]["rows"][0]["attack"] += 1
                row[field] = json.dumps(value)
            else:
                row[field] = json.dumps([{"value": 7}] if field == "effects" else {"value": 7})
        overlay.build_overlay_standard_db(**kwargs)

    monkeypatch.setitem(globals(), "build_overlay_standard_db", change)
    with pytest.raises(ValueError, match="overlay standard readback mismatch"):
        _write_standard(tmp_path, _local_plans())
    assert not (tmp_path / "standard.sqlite3").exists()
    assert not list(tmp_path.glob(".standard-*"))


def test_standard_store_closes_candidate_when_open_is_interrupted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def interrupt(*args):
        raise KeyboardInterrupt("opening candidate")

    monkeypatch.setattr(overlay, "_verify_file_digest", interrupt)
    with pytest.raises(KeyboardInterrupt, match="opening candidate"):
        _write_standard(tmp_path, _local_plans())
    assert not (tmp_path / "standard.sqlite3").exists()
    assert not list(tmp_path.glob(".standard-*"))


def test_snapshot_defaults_to_a_list_and_streams_only_with_an_open_database(tmp_path: Path) -> None:
    path = tmp_path / "source.db"
    _store(path, mod=True)
    eager = load_standard_snapshot(path, {}, "fixture")
    assert isinstance(eager["detail_records"], list)
    assert len(eager["stats_rows"]) == 67
    for i, stat in enumerate(eager["stats_rows"]):
        assert stat["affinity"] == "standard" and stat["upgrade_level"] == 0
        assert stat["requirements"] == {"a": i + 1, "z": i + 1}
        assert stat["source_refs"][0]["record_ids"] == ["test"]
    with pytest.raises(ValueError, match="open standard_db"):
        load_standard_snapshot(path, {}, "fixture", stream_detail_records=True)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        streamed = load_standard_snapshot(None, {}, "fixture", standard_db=db, stream_detail_records=True)
        assert iter(streamed["detail_records"]) is streamed["detail_records"]
        streamed["detail_records"] = list(streamed["detail_records"])
        assert streamed == eager
        assert streamed["detail_records"][0]["computed"]["inputs"]["infusion_enabled"] is True


def test_runtime_details_follow_review_remapping_without_losing_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(batches, "_ENTITY_BATCH", 2)
    monkeypatch.setattr(batches, "_ID_BATCH", 1)
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.execute(
            "CREATE TABLE detail_records(build_id, detail_record_id, entity_id, context, detail_kind, "
            "upgrade_level, affinity, base_json, multipliers_json, scaling_json, computed_json, effects_json)"
        )
        db.executemany(
            "INSERT INTO detail_records VALUES(?,?,?,'shared','weapon',NULL,NULL,'{}','{}','{}',?,'[]')",
            [("b", "z", "old", None), ("b", "a", "old", '{"value":7}'), ("foreign", "a", "old", "invalid")],
        )
        review = {eid: {"original_entity_id": "old"} for eid in ("x", "y", "z")}
        entities = [{"entity_id": eid} for eid in ("x", "y", "z", "manual")]
        records = [
            {"entity_id": eid, "context": "shared", "detail_kind": "weapon", "value": i}
            for i, eid in enumerate(("y", "y", "z"))
        ]
        groups = list(batches.runtime_detail_groups(db, "b", entities, review, iter(records)))
        key = ("shared", "weapon")
        assert [g[0] for g in groups] == entities
        assert [g[1].get(key) for g in groups] == [None, records[1], records[2], None]
        assert [g[2][key]["computed"] for g in groups[:-1]] == [{"value": 7}] * 3
        assert not groups[-1][2]
        with pytest.raises(ValueError, match="entity order"):
            list(batches.runtime_detail_groups(db, "b", entities, review, reversed(records)))
        db.execute(
            "INSERT INTO detail_records VALUES('b','broken','removed','shared','weapon',NULL,NULL,"
            "'{}','{}','{}','invalid','[]')"
        )
        with pytest.raises(json.JSONDecodeError):
            list(batches.runtime_detail_groups(db, "b", entities, review, records))


def test_vector_hashes_keep_first_exact_sidecar_match_across_batches(tmp_path: Path) -> None:
    candidate = EmbeddingCandidate(
        candidate_id="test", model_id="test/model", revision="a" * 40, embedding_dimension=4, max_sequence_length=128,
    )
    protocol = EmbeddingProtocol(
        protocol_version="p2-embedding-v1", device="cpu", dtype="float32", max_input_tokens=128,
        primary_batch_size=16, fallback_batch_sizes=(8,), query_instruction_modes=("plain",),
        official_zh_retrieval_instruction="",
    )
    database = tmp_path / "vectors.db"
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("CREATE TABLE chunks(build_id,chunk_id,title,text)")
        db.executemany(
            "INSERT INTO chunks VALUES(?,?,?,?)",
            [("b", "last", "T", "same"), ("b", "first", "T", "same"), ("other", "first", "T", "wrong")],
        )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({
        "candidate": candidate.as_dict(), "protocol": protocol.as_dict(),
        "vectors_normalized": True, "dimension": 4, "query_instruction_mode": "plain",
    }), encoding="utf8")
    ids = ["missing"] * 511 + ["first", "last"]
    (tmp_path / "sidecar.json").write_text(json.dumps({"chunk_ids": ids}), encoding="utf8")
    by_sha, diag = _load_base_vector_text_hashes(
        base_rag_db_path=database, base_build_id="b", base_vec_manifest_path=manifest,
        expected_candidate=candidate, expected_protocol=protocol,
    )
    assert diag["base_vector_rows"] == 513
    assert len(by_sha) == len(diag["ws_norm_text_sha256_set"]) == 1
    assert next(iter(by_sha.values()))["base_index"] == 511

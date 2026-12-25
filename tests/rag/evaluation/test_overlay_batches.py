"""Small synthetic stores cover order, evidence and batch boundaries without an encoder."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.build import overlay_batches as batches
from elden_rag.evaluation.build.overlay_builder import _compute_standard_deltas, _load_base_vector_text_hashes
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.ingest.tht_snapshot import load_standard_snapshot
from elden_rag.retrieval.embedding import EmbeddingCandidate, EmbeddingProtocol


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

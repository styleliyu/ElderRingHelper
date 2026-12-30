from contextlib import closing
import json
from pathlib import Path
import sqlite3

import pytest

from elden_rag.storage.snapshot_writer import write_snapshot_pair


def _snapshot(title="Harbor staff"):
    ref = dict(dataset="demo", source_id="labels", path="local://demo/labels", file="labels",
               revision="r1", table=None, url="local://demo/labels", record_ids=["demo:1"],
               license="fixture", captured_at=None, usage_restrictions="test")
    ent = dict(entity_id="demo:1", game_id="1", entity_type="weapon", subcategory="staff",
               name_zh=None, name_en=title, name_zh_normalized=None, name_en_normalized=title.casefold(),
               identity_id="demo:1", form_id="base", identity_primary=1, is_dlc=0,
               description=None, verification_status="verified", source_refs=[ref])
    stats = dict(stat_id="one", entity_id="demo:1", game_version="r1", context="shared",
                 damage_types=None, requirements=None, scaling=None, weight=0.0, fp_cost=None,
                 stamina_cost=None, status_buildup=None, upgrade_level=0, affinity="plain",
                 source_refs=[dict(ref, source_id="attributes", path="local://demo/attributes")])
    return dict(entities=[ent], aliases_by_entity={}, default_skill_name_by_weapon={},
                stats_rows=[stats], acquisitions=[], detail_records=[], wsr_rows=[], recipes=[],
                recipe_ingredients=[], drops=[], enrichments=[])


def _write(path, snapshot):
    return write_snapshot_pair(path, snapshot=snapshot, dataset_id="demo", release_version="r1",
                               data_version="fixture-1", chunk_version="demo-v1",
                               category_label="Test", bindings={"test": "1"})


def test_pair_hashes_normalized_input_and_preserves_chunk_proofs(tmp_path):
    rag, detail = _write(tmp_path / "a", _snapshot())
    same = _write(tmp_path / "b", _snapshot())
    changed = _write(tmp_path / "c", _snapshot("Lantern staff"))
    assert (rag, detail) == same
    assert changed[0]["active_build_id"] != rag["active_build_id"]
    assert changed[1]["active_build_id"] != detail["active_build_id"]
    assert detail["rag_baseline"] == dict(build_id=rag["active_build_id"], database_sha256=rag["database_sha256"])
    with closing(sqlite3.connect(tmp_path / "a/rag" / rag["database_path"])) as db:
        language, refs = db.execute("SELECT language,sources_json FROM chunks").fetchone()
        assert language == "en"
        assert {r["source_id"] for r in json.loads(refs)} == {"labels", "attributes"}
        assert db.execute("SELECT count(*) FROM sources").fetchone()[0] == 2
    with pytest.raises(FileExistsError):
        _write(tmp_path / "a", _snapshot("Changed"))


@pytest.mark.parametrize("table", ["entities", "stats_rows"])
@pytest.mark.parametrize("refs", [[], [{"dataset": "another"}]])
def test_pair_rejects_missing_or_foreign_proofs(tmp_path, table, refs):
    snapshot = _snapshot()
    snapshot[table][0]["source_refs"] = refs
    with pytest.raises(ValueError, match="source ownership"):
        _write(tmp_path, snapshot)
    assert not (tmp_path / "rag/current-manifest.json").exists()


@pytest.mark.parametrize("empty", [True, False])
def test_distinguishes_known_empty_collections_from_missing_values_in_both_stores(tmp_path, empty):
    snapshot = _snapshot()
    mapping, sequence = ({}, []) if empty else (None, None)
    snapshot["stats_rows"][0].update(damage_types=mapping, requirements=mapping, scaling=mapping,
                                     status_buildup=mapping)
    snapshot["acquisitions"].append(dict(
        acquisition_id="a", entity_id="demo:1", region=None, location=None, acquisition_type="pickup",
        source_entity_id=None, requirements=mapping, prerequisites=sequence, earliest_stage=None,
        is_repeatable=0, local_param_row_id="1", source_flag_id=None, source_record_id="1",
        source_tags=[], verification_status="verified", source_refs=snapshot["entities"][0]["source_refs"],
    ))
    pointers = _write(tmp_path, snapshot)
    encoded = "{}" if empty else None
    for layer, pointer in zip(("rag", "detail"), pointers, strict=True):
        with closing(sqlite3.connect(tmp_path / layer / pointer["database_path"])) as db:
            assert db.execute(
                "SELECT damage_types_json, requirements_json, scaling_json, status_buildup_json, weight FROM stats"
            ).fetchone() == (encoded, encoded, encoded, encoded, 0.0)
            assert db.execute(
                "SELECT requirements_json, prerequisites_json, is_repeatable FROM acquisitions"
            ).fetchone() == (encoded, "[]" if empty else None, 0)


def test_second_directory_failure_rolls_back_the_first_and_allows_retry(tmp_path, monkeypatch):
    output = tmp_path / "pair"
    rename = Path.rename

    def interrupt(path, target):
        if target == output / "detail":
            raise OSError("detail interrupted")
        return rename(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", interrupt)
        with pytest.raises(OSError, match="detail interrupted"):
            _write(output, _snapshot())
    assert not (output / "rag").exists()
    assert not (output / "detail").exists()
    rag, detail = _write(output, _snapshot())
    assert detail["rag_baseline"]["database_sha256"] == rag["database_sha256"]


@pytest.mark.parametrize("layer", ["rag", "detail"])
def test_interrupt_after_directory_move_leaves_no_half_pair(tmp_path, monkeypatch, layer):
    output = tmp_path / "pair"
    rename = Path.rename

    def interrupt(path, target):
        moved = rename(path, target)
        if target == output / layer:
            raise KeyboardInterrupt("move completed")
        return moved

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rename", interrupt)
        with pytest.raises(KeyboardInterrupt, match="move completed"):
            _write(output, _snapshot())
    assert not list(output.iterdir())
    rag, detail = _write(output, _snapshot())
    assert detail["rag_baseline"]["database_sha256"] == rag["database_sha256"]


def test_failed_move_does_not_undo_another_builders_directory(tmp_path, monkeypatch):
    output = tmp_path / "pair"
    rename = Path.rename

    def interrupt(path, target):
        if target == output / "detail":
            rename(output / "rag", tmp_path / "displaced")
            (output / "rag").mkdir()
            (output / "rag" / "other").write_bytes(b"keep")
            raise SystemExit("competing writer")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", interrupt)
    with pytest.raises(SystemExit, match="competing writer"):
        _write(output, _snapshot())
    assert (output / "rag" / "other").read_bytes() == b"keep"
    assert not (output / "detail").exists()


def test_snapshot_fts_indexes_middle_of_chinese_prose_and_binds_lexical_settings(tmp_path):
    sample = _snapshot()
    body = "退潮之后走到废塔背面会看见月光照亮的狭窄小径"
    sample["entities"][0]["description"] = body
    outputs = _write(tmp_path / "build", sample)
    for subdir, manifest in zip(("rag", "detail"), outputs, strict=True):
        database = tmp_path / "build" / subdir / manifest["database_path"]
        with closing(sqlite3.connect(database)) as db:
            assert db.execute(
                "SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH ?", ('"废塔" AND "月光"',)
            ).fetchone() == (1,)
            assert body in db.execute("SELECT text FROM chunks").fetchone()[0]
            payload = json.loads(db.execute("SELECT manifest_json FROM build_manifest").fetchone()[0])
            assert payload["fts_candidate"] == "cjk-bigram-v1"
            assert len(payload["lexical_sha256"]) == 64

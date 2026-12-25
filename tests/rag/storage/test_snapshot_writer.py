from contextlib import closing
import json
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

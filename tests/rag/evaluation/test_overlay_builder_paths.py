"""An escaped SQLite URI must still address the literal offline input files."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.evaluation.build.overlay_builder import _compute_standard_deltas, _load_base_runtime_maps
from elden_rag.evaluation.build.tht_projection import project_tht_from_standard
from elden_rag.ingest.knowledge import Writer, create_store
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.detail_builder import _DEFAULT_SCHEMA_PATH
from elden_rag.storage.overlay import (
    build_overlay_standard_db,
    open_overlay_standard_store,
    open_standard_store_ro,
)


def test_runtime_map_rebuild_uses_literal_detail_database(tmp_path: Path) -> None:
    source = tmp_path / "资料%20库 # %23" / "detail.db"
    alias = tmp_path / "资料 库 # #" / "detail.db"
    for path, owner in ((source, "weapon:1"), (alias, "weapon:2")):
        path.parent.mkdir()
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(_DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8"))
            db.execute("INSERT INTO build_manifest VALUES(?,?,?,?)", ("base", 2, "a" * 64, "{}"))
            db.execute(
                "INSERT INTO entities(entity_id,build_id,entity_type,subcategory,identity_primary,"
                "verification_status,source_refs_json) VALUES(?,?,?,?,?,?,?)",
                (owner, "base", "weapon", "sword", 1, "verified", "[]"),
            )
    assert set(_load_base_runtime_maps(source, "base")["entities"]) == {"weapon:1"}


def _standard(path: Path, release: Release, weight: float) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with create_store(path) as db:
        writer = Writer(db, ReleaseSpec(identity=release, scope="snapshot", languages=("en",), label_en="Test"))
        proof = writer.evidence([{"source_id": release.dataset, "record_id": "item"}])
        db.execute(
            "INSERT INTO entities VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (writer.key, "weapon:1", "weapon", "sword", "1", None, None, 1, 0, "", "verified", proof),
        )
        db.execute(
            "INSERT INTO names VALUES(?,?,?,?,?,?)",
            (writer.key, "weapon:1", "display", "en", "Test Sword", "test sword"),
        )
        db.execute(
            "INSERT INTO configurations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (writer.key, "weapon:1", "v", "shared", None, "standard", 12, "weapon:1/12", weight, None, None, proof),
        )
        computed = {"equipment": {"rows": [{"affinity": "standard", "upgrade_level": 12, "weight": weight}]}}
        db.execute(
            "INSERT INTO mechanics VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (writer.key, "weapon:1", "v", "shared", None, None, "weapon", "weapon:1/m",
             "{}", "{}", "{}", json.dumps(computed), "[]", proof),
        )
        writer.bind("a" * 64, "b" * 64)
        return writer.key


def test_standard_overlay_uses_literal_base_for_both_delta_and_readback(tmp_path: Path) -> None:
    root = tmp_path / "资料%20库 # %23"
    base, stage, output = root / "base.db", root / "stage.db", root / "standard.sqlite3"
    vanilla = Release(game="eldenring", dataset="eldenring", release="fixture")
    mod = Release(game="eldenring", dataset="the-hollow-throne", release="fixture")
    base_key = _standard(base, vanilla, 0.25)
    mod_key = _standard(stage, mod, 0.25)
    # A second decoding pass opens a valid release with a different weight.
    assert _standard(tmp_path / "资料 库 # #" / base.name, vanilla, 9.5) == base_key
    members = {"weapon:1": {
        "storage_mode": "inherited_full", "base_entity_id": "weapon:1",
        "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test",
    }}
    with closing(open_standard_store_ro(stage)) as staging:
        delta = _compute_standard_deltas(
            staging_db=staging, base_std_path=base, mod_rel_key=mod_key, base_rel_key=base_key,
            member_plans=members,
        )
        assert not delta["configurations_local"]
        assert not delta["configurations_excluded_ids"]
        build_overlay_standard_db(
            output_path=output, base_standard_path=base, base_release_id=base_key,
            base_release=vanilla.model_dump(), mod_release_id=mod_key, mod_release=mod.model_dump(),
            rag_hash="a" * 64, detail_hash="b" * 64, mode="standard", rules_version="fixture",
            baseline_manifest_sha256=None, staging_db=staging, member_plans=members,
            entity_field_overrides={}, delta_tables=delta,
        )
    for open_store in (open_overlay_standard_store, open_standard_store_ro):
        with closing(open_store(output)) as db:
            assert db.execute("PRAGMA query_only").fetchone()[0] == 1
            assert {n: Path(p).resolve() for _, n, p in db.execute("PRAGMA database_list") if p} == {
                "main": output, "base": base,
            }
            rows = db.execute("SELECT entity,level,weight FROM configurations WHERE release=?", (mod_key,))
            assert [tuple(row) for row in rows] == [("weapon:1", 12, 0.25)]

    review = root / "review.json"
    review.write_text('{"entities": {}}', encoding="utf-8")
    release = root / "rebuilt"
    with closing(open_standard_store_ro(output)) as mounted:
        project_tht_from_standard(
            standard_db=mounted, review_manifest_path=review, output_dir=release,
            release_version=mod.release, prepare_serving=True, build_vectors=False,
        )
    with ReadOnlyRepository.open_current(release / "rag") as rag:
        expected = {row["chunk_id"]: row for row in rag.iter_chunks()}
        assert len(expected) == 1
        assert rag._serving_reads is not None and rag._serving_reads.chunk_rows(expected) == expected
    with DetailReadOnlyRepository.open_current(release / "detail") as detail:
        assert detail._serving_reads is not None
        hits, _ = detail.matching_equipment_configurations(
            branches=(), manual=(), entity_ids=frozenset({"weapon:1"}),
            contexts=frozenset({"shared"}), selected={"upgrade_level": 12},
        )
        assert hits["weapon:1"][0]["values"]["weight"] == 0.25

"""Serving accelerators must implement the selected repository's actual read view."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import zlib

import pytest
from test_overlay_architecture import _create_base_runtime_db

from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.overlay import build_overlay_runtime_db, sha256_file
from elden_rag.storage.serving_contract import _PREVIOUS_AXES_RULES, _RULES, _compatible_rules
from elden_rag.storage.serving_reads import ServingReads, prepare, prepare_overlay


def _base(root: Path, *, detail: bool = False, equipment: bool = False) -> Path:
    version = 2 if detail else 1
    path, _ = _create_base_runtime_db(root / "base/knowledge.sqlite3", "base", schema_version=version)
    with closing(sqlite3.connect(path)) as db, db:
        manifest_digest, = db.execute("SELECT manifest_sha256 FROM build_manifest").fetchone()
        if detail:
            db.execute("UPDATE detail_records SET detail_kind='weapon'")
            db.execute("UPDATE detail_records SET visibility='public_only' WHERE entity_id='er:accessory:1001'")
            if equipment:
                computed = {"equipment": {"rows": [{"affinity": "standard", "upgrade_level": 12, "weight": 0.3}]}}
                db.execute("UPDATE detail_records SET computed_json=? WHERE entity_id='er:accessory:1000'",
                           (json.dumps(computed),))
        else:
            db.execute("UPDATE chunks SET publicly_releasable=1 WHERE chunk_id LIKE '%:1001'")
    manifest = dict(active_build_id="base", schema_version=version, database_path="base/knowledge.sqlite3",
                    database_sha256=sha256_file(path), manifest_sha256=manifest_digest)
    (root / "current-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return path


def _edit_metadata(path: Path, **updates: object) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        meta = json.loads(db.execute("SELECT payload FROM metadata").fetchone()[0])
        db.execute("UPDATE metadata SET payload=?", (json.dumps({**meta, **updates}),))


def _overlay(
    tmp_path: Path, *, detail: bool = False, private_local: bool = False, equipment: bool = False,
) -> tuple[Path, Path, Path]:
    base = _base(tmp_path / "baseline", detail=detail, equipment=equipment)
    root = tmp_path / "mod"
    key = "er:accessory:1000"
    refs = [{"dataset": "the-hollow-throne", "source_id": "test", "kind": "fact",
             "path": "local://test", "revision": "v1", "record_ids": ["1"]}]
    spec = {
        "dataset_id": "the-hollow-throne", "release_version": "v1", "rules_version": "test",
        "base_release": {"game": "eldenring", "dataset": "eldenring", "release": "1.17.1"},
        "members": [{"entity_id": key, "base_entity_id": key, "storage_mode": "inherited_full",
                     "diff_status": "unchanged", "mapping_status": "matched", "reuse_reason": "test",
                     "source_refs": refs}],
        "inherited_chunks": [{
            "entity_id": key, "base_chunk_id": f"chunk:base:{key}", "chunk_id": "c:mod",
            "evidence_id": "e:mod", "category_override": "changed", "is_dlc_override": None,
            "document_ids": ["mod:doc"], "document_spans": [], "entity_ids": [key, "secondary"],
            "source_refs": refs,
        }],
        "local_chunks": [{"entity_id": key, "entity_type": "talisman", "title": "mod",
                          "text": "proof", "publicly_releasable": int(not private_local), "source_refs": refs}],
    }
    build_overlay_runtime_db(output_root=root, base_db_path=base, base_build_id="base",
                             base_db_sha256=sha256_file(base), schema_version=2 if detail else 1, spec=spec)
    cls = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with cls.open_current(tmp_path / "baseline") as repository:
        base_projection = prepare(repository, detail=detail)
    with cls.open_current(root) as repository:
        projection = prepare_overlay(repository, base_serving_path=base_projection, detail=detail)
    return root, projection, base_projection


def test_reader_does_not_load_offline_builders() -> None:
    probe = """
import sys
from elden_rag.storage.serving_reads import ServingReads
assert 'elden_rag.storage.serving_builder' not in sys.modules
assert 'elden_rag.ingest' not in sys.modules
from elden_rag.storage.serving_reads import prepare, prepare_overlay
from elden_rag.storage import serving_builder
assert prepare is serving_builder.prepare
assert prepare_overlay is serving_builder.prepare_overlay
"""
    subprocess.run([sys.executable, "-B", "-c", probe], cwd=Path(__file__).resolve().parents[3] / "src",
                   check=True)


def test_rebuilding_identical_sources_in_two_processes_is_byte_reproducible(tmp_path: Path) -> None:
    files = []
    for layer in ("rag", "detail"):
        detail = layer == "detail"
        _, overlay, base = _overlay(tmp_path / layer, detail=detail, equipment=detail)
        files.extend((base, overlay))
    rebuild = """
from pathlib import Path
import sys
from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.serving_builder import prepare, prepare_overlay

for layer, cls in (("rag", ReadOnlyRepository), ("detail", DetailReadOnlyRepository)):
    root = Path(sys.argv[1]) / layer
    with cls.open_current(root / "baseline") as repo:
        base = prepare(repo, detail=layer == "detail")
    with cls.open_current(root / "mod") as repo:
        prepare_overlay(repo, base_serving_path=base, detail=layer == "detail")
"""

    def rebuild_with_seed(seed: str) -> dict[str, str]:
        subprocess.run(
            [sys.executable, "-B", "-c", rebuild, str(tmp_path.resolve())],
            cwd=Path(__file__).resolve().parents[3] / "src",
            env={**os.environ, "PYTHONHASHSEED": seed}, check=True,
        )
        return {path.relative_to(tmp_path).as_posix(): sha256_file(path) for path in files}

    assert rebuild_with_seed("1") == rebuild_with_seed("42")


def test_packing_preserves_nested_source_order_and_equipment_display_order() -> None:
    from elden_rag.storage.serving_builder import _equipment, _pack

    sources = [{"revision": "v", "dataset": "d", "record_ids": ["b", "a"]}]
    chunk = {"chunk_id": "c", "sources": sources, "entity_ids": ["b", "a"], "document_ids": ["d"]}
    before = json.dumps(chunk)
    decoded = json.loads(zlib.decompress(_pack(chunk)))
    assert decoded == chunk and json.dumps(chunk) == before
    assert list(decoded["sources"][0]) == list(sources[0])
    payload, _ = _equipment({"upgrade_level": 12, "requirements": {"strength": 10, "dexterity": 8}})
    assert zlib.decompress(_pack(payload)) == json.dumps(payload, separators=(",", ":")).encode()


def test_inherited_chunk_evidence_uses_effective_overrides(tmp_path: Path) -> None:
    root, _, _ = _overlay(tmp_path)
    with ReadOnlyRepository.open_current(root) as repo:
        expected = {row["chunk_id"]: row for row in repo.iter_chunks()}
        assert set(expected["c:mod"]["entity_ids"]) == {"er:accessory:1000", "secondary"}
        assert expected["c:mod"]["document_ids"] == ["mod:doc"]
        assert repo._serving_reads is not None
        assert repo._serving_reads.chunk_rows(expected) == expected
        assert repo.get_evidence_many(["e:mod"])["e:mod"] == repo.get_evidence("e:mod")
        assert repo.chunks_for_entities(["er:accessory:1000"])["er:accessory:1000"] == tuple(expected.values())


@pytest.mark.parametrize("detail", [False, True])
def test_rejects_base_from_another_database_even_with_its_own_correct_file_digest(
    tmp_path: Path, detail: bool,
) -> None:
    root, projection, base = _overlay(tmp_path, detail=detail)
    _edit_metadata(base, database_sha256="b" * 64)
    _edit_metadata(projection, overlay_base={"path": str(base), "sha256": sha256_file(base)})
    before = projection.read_bytes()
    cls = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with cls.open_current(root) as repo:
        assert repo._serving_reads is None
        assert repo._serving_reads_status["fallback_reason"] == "overlay_base_binding_mismatch"
        assert repo.get_entity("er:accessory:1000")
        with pytest.raises(ValueError, match="base"):
            prepare_overlay(repo, base_serving_path=base, detail=detail)
        assert projection.read_bytes() == before


@pytest.mark.parametrize(("detail", "statement"), [
    (False, "DROP TABLE ov_chunk_payloads_local"),
    (False, "ALTER TABLE ov_inherited_chunks DROP COLUMN sources_json"),
    (True, "DROP TABLE ov_equipment_row_excluded"),
    (True, "DROP TABLE ov_base_equipment_entities"),
])
def test_incomplete_overlay_falls_back_before_first_query(tmp_path: Path, detail: bool, statement: str) -> None:
    root, projection, _ = _overlay(tmp_path, detail=detail)
    with closing(sqlite3.connect(projection)) as db, db:
        db.execute(statement)
    cls = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with cls.open_current(root) as repo:
        assert repo._serving_reads is None
        assert repo._serving_reads_status["fallback_reason"] == "incomplete_tables"
        if not detail:
            assert repo.get_evidence_many(["e:mod"])["e:mod"] == repo.get_evidence("e:mod")


@pytest.mark.parametrize("malformed", [["bad"], "bad", 7])
def test_detail_prefetch_ignores_non_mapping_projection_base_and_uses_source(
    tmp_path: Path, malformed: object,
) -> None:
    root, projection, _ = _overlay(tmp_path, detail=True, equipment=True)
    owner = "er:accessory:1000"
    query = dict(branches=(), manual=(), contexts=frozenset({"shared"}), entity_ids=frozenset({owner}),
                 selected={"affinity": "standard", "upgrade_level": 12})
    with DetailReadOnlyRepository.open_current(root) as repo:
        assert repo.prepared_equipment_filtering
        expected = repo.matching_equipment_configurations(**query)
        assert expected[0][owner][0]["values"]["weight"] == 0.3
        original = repo.get_detail_record(owner)
        assert original is not None and original["build_id"] == repo.build_id
    _edit_metadata(projection, overlay_base=malformed)
    with DetailReadOnlyRepository.open_current(root) as repo:
        assert not repo.prepared_equipment_filtering
        assert repo._serving_reads is None
        assert repo._serving_reads_status["fallback_reason"] == "overlay_base_incomplete"
        assert repo._connection.execute("PRAGMA query_only").fetchone()[0] == 1
        assert repo.get_detail_record(owner) == original
        assert repo.matching_equipment_configurations(**query) == expected
        assert repo.get_detail_record("er:accessory:1001") is None


@pytest.mark.parametrize("statement", [
    "DROP INDEX chunks_scope",
    "ALTER TABLE evidence_selection DROP COLUMN owners",
    "ALTER TABLE fts_links DROP COLUMN matched_value",
])
def test_required_rag_query_inputs_are_validated_before_mount(tmp_path: Path, statement: str) -> None:
    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        path = prepare(repo)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(statement)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        assert repo._serving_reads is None
        assert repo._serving_reads_status["fallback_reason"] == "incomplete_tables"
        assert repo.chunks_for_entities(["er:accessory:1001"])["er:accessory:1001"]


def test_partial_index_with_expected_name_is_not_a_complete_lookup(tmp_path: Path) -> None:
    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        path = prepare(repo)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("DROP INDEX chunks_scope")
            db.execute("CREATE INDEX chunks_scope ON chunks(entity_id) WHERE public=1")
        projection, status = ServingReads.open_with_status(repo)
        assert projection is None and status["fallback_reason"] == "incomplete_tables"


def test_legacy_rules_do_not_bypass_a_subsequent_writer_change_or_public_scope() -> None:
    assert _compatible_rules(_PREVIOUS_AXES_RULES, _RULES, public_only=False)
    assert not _compatible_rules(_PREVIOUS_AXES_RULES, "unreviewed", public_only=False)
    assert not _compatible_rules(_PREVIOUS_AXES_RULES, _RULES, public_only=True)


@pytest.mark.parametrize("detail", [False, True])
def test_private_transition_is_not_readable_and_legacy_base_cannot_be_republished(
    tmp_path: Path, detail: bool,
) -> None:
    root, projection, base = _overlay(tmp_path, detail=detail, equipment=detail)
    cls = DetailReadOnlyRepository if detail else ReadOnlyRepository
    before = projection.read_bytes()
    transition = "b208cb93a0e54ec666e79bccd50cc9052bd78f7b1096630f122e78bd5e05b8a4"
    for rules in (transition, _PREVIOUS_AXES_RULES):
        _edit_metadata(base, rules=rules)
        with cls.open_current(tmp_path / "baseline") as baseline:
            if rules == transition:
                assert baseline._serving_reads is None
                assert baseline._serving_reads_status["fallback_reason"] == "rules_mismatch"
            else:
                assert baseline._serving_reads is not None
        with cls.open_current(root) as repo:
            with pytest.raises(ValueError, match="base binding"):
                prepare_overlay(repo, base_serving_path=base, detail=detail)
        assert projection.read_bytes() == before


def test_legacy_inherited_rows_fall_back_without_losing_overrides(tmp_path: Path) -> None:
    root, projection, base = _overlay(tmp_path)
    _edit_metadata(base, rules=_PREVIOUS_AXES_RULES)
    _edit_metadata(projection, rules=_PREVIOUS_AXES_RULES,
                   overlay_base={"path": str(base), "sha256": sha256_file(base)})
    with closing(sqlite3.connect(projection)) as db, db:
        for column in ("category", "document_ids", "document_spans", "owners"):
            db.execute(f"ALTER TABLE ov_inherited_chunks DROP COLUMN {column}")
    with ReadOnlyRepository.open_current(root) as repo:
        assert repo._serving_reads is None
        assert repo._serving_reads_status["fallback_reason"] == "rules_mismatch"
        assert repo.get_evidence_many(["e:mod"])["e:mod"]["category"] == "changed"


def test_wrong_kind_or_manifest_schema_cannot_publish_another_projection(tmp_path: Path) -> None:
    _base(tmp_path, detail=True)
    with DetailReadOnlyRepository.open_current(tmp_path) as repo:
        path = prepare(repo, detail=True)
        old = path.read_bytes()
        with pytest.raises(ValueError, match="binding"):
            prepare(repo)
        repo._current_manifest["schema_version"] = 1
        with pytest.raises(ValueError, match="binding"):
            prepare(repo, detail=True)
        assert ServingReads.open(repo) is None
        assert path.read_bytes() == old


@pytest.mark.parametrize("detail", [False, True])
def test_public_writer_does_not_project_local_only_records(tmp_path: Path, detail: bool) -> None:
    _base(tmp_path, detail=detail)
    cls = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with cls.open_current(tmp_path, public_only=True) as repo:
        path = prepare(repo, detail=detail)
        with closing(sqlite3.connect(path)) as db:
            if detail:
                assert db.execute("SELECT * FROM equipment_entities").fetchall() == [("er:accessory:1001",)]
            else:
                for table in ("chunks", "fts_links", "chunk_payloads", "evidence_selection"):
                    assert db.execute(f"SELECT chunk_id FROM {table}").fetchall() == [("chunk:base:er:accessory:1001",)]


@pytest.mark.parametrize("private_local", [False, True])
def test_public_overlay_filters_both_inherited_and_local_payloads(tmp_path: Path, private_local: bool) -> None:
    root, _, _ = _overlay(tmp_path, private_local=private_local)
    with ReadOnlyRepository.open_current(tmp_path / "baseline", public_only=True) as base:
        base_path = prepare(base)
    with ReadOnlyRepository.open_current(root, public_only=True) as repo:
        prepare_overlay(repo, base_serving_path=base_path)
        expected = {item["chunk_id"]: item for item in repo.iter_chunks()}
        assert len(expected) == int(not private_local) and "c:mod" not in expected
        with closing(ServingReads.open(repo)) as view:
            assert view.chunk_rows([*expected, "c:mod"]) == expected
            assert view.db.execute("SELECT count(*) FROM ov_inherited_chunks").fetchone()[0] == 0
            for table in ("ov_chunks_local", "ov_evidence_selection_local", "ov_chunk_payloads_local"):
                assert view.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == len(expected)


def test_ordinary_prepare_cannot_flatten_an_overlay(tmp_path: Path) -> None:
    root, path, _ = _overlay(tmp_path)
    before = path.read_bytes()
    with ReadOnlyRepository.open_current(root) as repo:
        with pytest.raises(ValueError, match="overlay"):
            prepare(repo)
        assert repo._serving_reads is not None
    assert path.read_bytes() == before


@pytest.mark.parametrize("detail", [False, True])
def test_companion_cannot_be_overwritten_before_overlay_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, detail: bool,
) -> None:
    from elden_rag.application import serving_projection

    root, path, _ = _overlay(tmp_path, detail=detail)
    old = path.read_bytes()
    companion = serving_projection.CatalogService if detail else serving_projection.StructuredRetriever
    monkeypatch.setattr(companion, "write_projection", lambda self: pytest.fail("premature companion write"))
    with pytest.raises(ValueError, match="overlay"):
        if detail:
            serving_projection.prepare_catalog(root, detail=True)
        else:
            serving_projection.prepare_search(root)
    assert path.read_bytes() == old


def test_companion_failure_discards_staged_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from elden_rag.application import serving_projection
    from elden_rag.storage.overlay import file_identity

    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        path = prepare(repo)
    old = file_identity(path)

    def fail(self):
        assert len(list(path.parent.glob(".serving-reads-*"))) == 1
        raise RuntimeError("companion interrupted")

    monkeypatch.setattr(serving_projection.StructuredRetriever, "write_projection", fail)
    with pytest.raises(RuntimeError, match="companion interrupted"):
        serving_projection.prepare_search(tmp_path)
    assert file_identity(path) == old
    assert not list(path.parent.glob(".serving-reads-*"))


def test_writer_failure_keeps_previous_mount_and_its_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        prepare(repo)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        mounted = repo._serving_reads
        assert mounted is not None

        def fail():
            raise RuntimeError("interrupted")

        monkeypatch.setattr(repo, "iter_chunks", fail)
        with pytest.raises(RuntimeError, match="interrupted"):
            prepare(repo)
        assert repo._serving_reads is mounted
        assert repo._serving_reads_status["loaded"]
        assert mounted.chunk_rows(["chunk:base:er:accessory:1000"])


@pytest.mark.parametrize("point", ["temp_close", "old_close", "replace"])
def test_interruption_before_replacement_keeps_source_and_prior_projection_usable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, point: str,
) -> None:
    from elden_rag.storage import serving_builder

    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        projection = prepare(repo)
    original = projection.read_bytes()
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        previous = repo._serving_reads
        assert previous is not None
        ids = ["er:accessory:1000"]
        expected = repo.chunks_for_entities(ids)
        assert expected[ids[0]]
        close_fd, close_reads = os.close, previous.close

        def interrupt(*args):
            if point == "temp_close":
                close_fd(*args)
            elif point == "old_close":
                close_reads()
            raise KeyboardInterrupt(point)

        with monkeypatch.context() as patch:
            if point == "old_close":
                patch.setattr(previous, "close", interrupt)
            else:
                patch.setattr(serving_builder.os, "close" if point == "temp_close" else "replace", interrupt)
            with pytest.raises(KeyboardInterrupt, match=point):
                prepare(repo)
        assert projection.read_bytes() == original
        assert not list(projection.parent.glob(".serving-reads-*"))
        assert repo._serving_reads is None or not repo._serving_reads._closed
        assert repo.chunks_for_entities(ids) == expected
        assert prepare(repo) == projection
    with ReadOnlyRepository.open_current(tmp_path) as rebuilt:
        assert rebuilt._serving_reads is not None
        assert rebuilt.chunks_for_entities(ids) == expected


@pytest.mark.parametrize("phase", ["generation", "close"])
@pytest.mark.parametrize("changed", ["schema", "scope", "build", "overlay"])
def test_stage_revalidates_source_before_installing_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str, changed: str,
) -> None:
    from elden_rag.storage.serving_builder import stage

    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        projection = prepare(repo)
    original = projection.stat().st_ino, projection.read_bytes()
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        previous = repo._serving_reads
        assert previous is not None
        close = previous.close

        def drift():
            if changed == "schema":
                repo._current_manifest["schema_version"] = 2
            elif changed == "scope":
                repo.public_only = True
            elif changed == "build":
                repo._current_manifest["active_build_id"] = "retired"
            else:
                repo._current_manifest["overlay_base"] = {}

        def close_with_drift():
            close()
            drift()

        if phase == "close":
            monkeypatch.setattr(previous, "close", close_with_drift)
        with pytest.raises(ValueError, match="source binding"):
            with stage(repo):
                if phase == "generation":
                    drift()
        assert previous._closed == (phase == "close")
    assert (projection.stat().st_ino, projection.read_bytes()) == original
    assert not list(projection.parent.glob(".serving-reads-*"))


@pytest.mark.parametrize("changed", ["main", "base", "scope", "preexisting"])
def test_source_binding_drift_cannot_replace_a_serving_projection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, changed: str,
) -> None:
    from elden_rag.storage import serving_builder

    root, projection, base = _overlay(tmp_path)
    original = projection.read_bytes()
    build = serving_builder._overlay_rag
    with ReadOnlyRepository.open_current(root) as repo:
        previous = repo._serving_reads
        assert previous is not None

        def drift(*args):
            build(*args)
            if changed == "scope":
                repo.public_only = True
            elif changed == "base":
                with closing(sqlite3.connect(base.with_name("knowledge.sqlite3"), timeout=0.5)) as db, db:
                    db.execute("UPDATE chunks SET category='moved'")
            elif changed == "main":
                with closing(sqlite3.connect(repo.database_path, timeout=0.5)) as db, db:
                    db.execute("UPDATE ov_chunks_local SET category='moved'")

        if changed == "preexisting":
            with closing(sqlite3.connect(repo.database_path)) as db, db:
                db.execute("UPDATE ov_chunks_local SET category='moved'")
        monkeypatch.setattr(serving_builder, "_overlay_rag", drift)
        with pytest.raises(ValueError, match="source binding"):
            prepare_overlay(repo, base_serving_path=base)
        assert repo._serving_reads is previous and not previous._closed
    assert projection.read_bytes() == original
    assert not list(projection.parent.glob(".serving-reads-*"))


def test_unbound_source_cannot_publish_or_mount(tmp_path: Path) -> None:
    _base(tmp_path)
    with ReadOnlyRepository.open_current(tmp_path) as repo:
        path = prepare(repo)
        _edit_metadata(path, database_sha256=None)
        repo._current_manifest.pop("database_sha256")
        projection, status = ServingReads.open_with_status(repo)
        if projection is not None:
            projection.close()
        assert projection is None and status["fallback_reason"] == "binding_mismatch"
        with pytest.raises(ValueError, match="binding"):
            prepare(repo)


def test_worker_reopen_does_not_switch_to_a_replaced_overlay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _, _ = _overlay(tmp_path)
    with ReadOnlyRepository.open_current(root) as repo, ThreadPoolExecutor(max_workers=1) as worker:
        mounted = repo._serving_reads
        original = mounted.chunk_rows(["c:mod"])
        assert original
        from elden_rag.storage import overlay
        identity = overlay.file_identity
        monkeypatch.setattr(overlay, "file_identity", lambda path: (*identity(path)[:-1], -1))
        assert worker.submit(mounted.chunk_rows, ["c:mod"]).result(timeout=5) == original
        assert not mounted._extra_dbs


def test_worker_losing_the_file_between_identity_check_and_open_uses_the_pinned_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, _, _ = _overlay(tmp_path)
    with ReadOnlyRepository.open_current(root) as repo, ThreadPoolExecutor(max_workers=1) as worker:
        view = repo._serving_reads
        expected = view.chunk_rows(["c:mod"])
        assert expected

        def lost_file(*args, **kwargs):
            raise sqlite3.OperationalError("unable to open database file")

        monkeypatch.setattr(sqlite3, "connect", lost_file)
        assert worker.submit(view.chunk_rows, ["c:mod"]).result(timeout=5) == expected
        assert not view._extra_dbs


def _mounted_files(db: sqlite3.Connection) -> dict[str, Path]:
    assert db.execute("PRAGMA query_only").fetchone()[0] == 1
    return {name: Path(path).resolve() for _, name, path in db.execute("PRAGMA database_list") if path}


@pytest.fixture(scope="module")
def interrupted_overlay(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _overlay(tmp_path_factory.mktemp("interrupt"))[0]


@pytest.mark.parametrize("fault", [KeyboardInterrupt, RuntimeError, ValueError])
def test_projection_handle_is_not_adopted_until_construction_succeeds(interrupted_overlay, fault):
    pending = []

    class Interrupted(ServingReads):
        def __init__(self, db, *args, **kwargs):
            pending.append(db)
            raise fault("interrupted constructor")

    with ReadOnlyRepository.open_current(interrupted_overlay) as repo:
        if fault is ValueError:
            view, status = Interrupted.open_with_status(repo)
            assert view is None and not status["loaded"] and status["fallback_reason"] == "open_error"
        else:
            with pytest.raises(fault, match="interrupted constructor"):
                Interrupted.open_with_status(repo)
        assert len(pending) == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            pending[0].execute("SELECT 1")
        assert repo._serving_reads.chunk_rows(["c:mod"])


@pytest.mark.parametrize("at_attach", [True, False])
def test_interrupted_worker_drops_partial_registration_and_retries(
    interrupted_overlay, monkeypatch: pytest.MonkeyPatch, at_attach: bool,
) -> None:
    pending = []

    class InterruptedConnection(sqlite3.Connection):
        def execute(self, statement, *args):
            if at_attach and "ATTACH DATABASE" in statement:
                pending.append(self)
                raise KeyboardInterrupt("during attach")
            return super().execute(statement, *args)

    class InterruptedList(list):
        def append(self, conn):
            super().append(conn)
            pending.append(conn)
            raise KeyboardInterrupt("during registration")

    with ReadOnlyRepository.open_current(interrupted_overlay) as repo, ThreadPoolExecutor(max_workers=1) as worker:
        view = repo._serving_reads
        connect = sqlite3.connect
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, **kw, factory=InterruptedConnection))
            patch.setattr(view, "_extra_dbs", InterruptedList())
            with pytest.raises(KeyboardInterrupt, match="during"):
                worker.submit(view._conn).result(timeout=5)
            assert not view._extra_dbs
        assert len(pending) == 1
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            pending[0].execute("SELECT 1")
        active = worker.submit(view._conn).result(timeout=5)
        assert active is not view.db and _mounted_files(active) == _mounted_files(view.db)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        active.execute("SELECT 1")


def test_shutdown_releases_other_handles_outside_lock_and_propagates_interrupt() -> None:
    attempts = []

    class InterruptedConnection(sqlite3.Connection):
        def close(self):
            attempts.append(view._conn_lock.locked())
            super().close()
            raise KeyboardInterrupt("during close")

    owner = sqlite3.connect(":memory:")
    first = sqlite3.connect(":memory:", factory=InterruptedConnection)
    last = sqlite3.connect(":memory:")
    view = ServingReads(owner, "detail")
    view._extra_dbs.extend((first, last))
    with pytest.raises(KeyboardInterrupt, match="during close"):
        view.close()
    view.close()
    assert attempts == [False] and view._closed and not view._extra_dbs
    for connection in (first, last, owner):
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")


@pytest.mark.parametrize("detail", [False, True])
def test_literal_uri_segments_survive_overlay_rebuild_and_worker_mount(tmp_path: Path, detail: bool) -> None:
    literal = tmp_path / "资料%20库 # %23"
    decoded = tmp_path / "资料 库 # #"
    root, projection, base_projection = _overlay(literal, detail=detail, equipment=detail)
    base_source = base_projection.with_name("knowledge.sqlite3")
    cls = DetailReadOnlyRepository if detail else ReadOnlyRepository
    with cls.open_current(root) as repo:
        source = repo.database_path
    # A double-decoded URI could successfully open a different SQLite file.
    for intended in (source, base_source, projection, base_projection):
        other = decoded / intended.relative_to(literal)
        other.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(other)) as db:
            db.execute("CREATE TABLE wrong_database(id INTEGER)")
    with cls.open_current(literal / "baseline") as base:
        assert prepare(base, detail=detail) == base_projection
    with cls.open_current(root) as repo:
        assert prepare_overlay(repo, base_serving_path=base_projection, detail=detail) == projection
    with cls.open_current(root) as repo, ThreadPoolExecutor(max_workers=1) as worker:
        view = repo._serving_reads
        assert view is not None

        def check() -> None:
            assert _mounted_files(repo._ro_conn()) == {"main": source, "base": base_source}
            assert _mounted_files(view._conn()) == {"main": projection, "base": base_projection}
            if detail:
                hits, _ = view.equipment(branches=(), manual=(), entity_ids=frozenset({"er:accessory:1000"}),
                                         contexts=frozenset({"shared"}), selected={"upgrade_level": 12})
                assert hits["er:accessory:1000"][0]["values"]["weight"] == 0.3
            else:
                assert view.chunk_rows(["c:mod"])["c:mod"]["category"] == "changed"

        check()
        worker.submit(check).result(timeout=10)
        assert len(view._extra_dbs) == 1

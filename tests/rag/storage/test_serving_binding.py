from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.serving_contract import _generation_rules, _RULES
from elden_rag.storage.serving_reads import ServingReads, prepare, prepare_overlay


RELEASE = Path(__file__).resolve().parents[2] / "fixtures/synthetic_release/release-manifest.json"


def _isolated_source(root: Path) -> ReadOnlyRepository:
    # Mount the copy so the source file and its verified identity stay paired.
    shutil.copytree(RELEASE.parent, root, dirs_exist_ok=True)
    return ReadOnlyRepository.open_manifest(root / RELEASE.name)


def test_source_redirect_after_verification_cannot_publish_a_projection(tmp_path: Path) -> None:
    with _isolated_source(tmp_path) as repo:
        alternate = tmp_path / "index.sqlite3"
        shutil.copyfile(repo.database_path, alternate)
        repo.database_path = alternate
        with pytest.raises(ValueError, match="source binding"):
            prepare(repo)
        assert not (tmp_path / "serving-reads.sqlite3").exists()


def test_generation_identity_tracks_materialization_and_excludes_query_code(monkeypatch) -> None:
    monkeypatch.setattr(ReadOnlyRepository, "get_entity", lambda *_: {})
    monkeypatch.setattr(DetailReadOnlyRepository, "iter_detail_records", lambda *_: ())
    monkeypatch.setattr(ServingReads, "ranked_evidence", lambda *_: ({}, {}))
    assert _generation_rules() == _RULES
    monkeypatch.setattr(ReadOnlyRepository, "iter_chunks", lambda *_: ())
    assert _generation_rules() != _RULES


def test_overlay_cannot_publish_over_the_file_it_inherits(tmp_path: Path) -> None:
    with _isolated_source(tmp_path) as repo:
        path = prepare(repo)
        saved = path.read_bytes()
        with pytest.raises(ValueError, match="own base"):
            prepare_overlay(repo, base_serving_path=path)
        assert path.read_bytes() == saved


@pytest.mark.parametrize(("field", "value"), [
    ("version", True), ("version", 1.0), ("public_only", 0), ("overlay", 0),
    ("kind", "unknown"), ("rules", []),
])
def test_invalid_metadata_cannot_alias_a_valid_binding(tmp_path: Path, field: str, value: object) -> None:
    with _isolated_source(tmp_path) as repo:
        path = prepare(repo)
        with closing(sqlite3.connect(path)) as db, db:
            meta = json.loads(db.execute("SELECT payload FROM metadata").fetchone()[0])
            db.execute("UPDATE metadata SET payload=?", (json.dumps({**meta, field: value}),))
        projection, status = ServingReads.open_with_status(repo)
        if projection is not None:
            projection.close()
        assert projection is None
        assert not status["loaded"] and status["fallback_reason"]


def test_replacement_closes_the_entire_mounted_projection_before_publication(tmp_path: Path) -> None:
    with _isolated_source(tmp_path) as repo:
        path = prepare(repo)
        first = path.read_bytes()
        closed = []
        repo._serving_reads = SimpleNamespace(
            db=SimpleNamespace(close=lambda: closed.append("primary")),
            close=lambda: closed.append("all"),
        )
        prepare(repo)
        assert closed == ["all"]
        assert first == path.read_bytes()


@pytest.mark.parametrize("statement", ["DELETE FROM metadata", "INSERT INTO metadata SELECT * FROM metadata"])
def test_metadata_must_identify_exactly_one_build(tmp_path: Path, statement: str) -> None:
    with _isolated_source(tmp_path) as repo:
        path = prepare(repo)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(statement)
        projection, status = ServingReads.open_with_status(repo)
        assert projection is None and status["fallback_reason"] == "invalid_metadata"


def test_writer_failure_preserves_the_previous_complete_projection(tmp_path: Path, monkeypatch) -> None:
    with _isolated_source(tmp_path) as repo:
        path = prepare(repo)
        before = path.read_bytes()
        original = repo.iter_chunks

        def fail():
            yield next(original())
            raise RuntimeError("simulated source interruption")

        monkeypatch.setattr(repo, "iter_chunks", fail)
        with pytest.raises(RuntimeError, match="interruption"):
            prepare(repo)
        assert before == path.read_bytes()
        assert not list(tmp_path.glob(".serving-reads-*"))
        projection, status = ServingReads.open_with_status(repo)
        assert projection is not None and status["loaded"]
        projection.close()

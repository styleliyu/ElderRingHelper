"""Reader lifecycle failures with real SQLite handles kept alive by the test."""

from contextlib import closing
from hashlib import sha256
import json
import sqlite3
from types import SimpleNamespace

import pytest

from elden_rag.storage import DetailReadOnlyRepository, ReadOnlyRepository
from elden_rag.storage.repository import RepositoryVersionError
from elden_rag.storage.serving_reads import ServingReads
from tests.rag.evaluation.test_synthetic_current_contracts import _create_synthetic_store
from tests.rag.release.test_wiki_recovery import _assert_closed, opened_databases


@pytest.mark.parametrize("version, reader", [(1, ReadOnlyRepository), (2, DetailReadOnlyRepository)])
@pytest.mark.parametrize("stage", ["invalid_utf8", "interrupted"])
def test_rejected_readers_close_before_propagating_errors(
    tmp_path, monkeypatch, opened_databases, version, reader, stage,
):
    class Interrupted(BaseException):
        pass

    root = _create_synthetic_store(tmp_path / "data", build_id="p1-synthetic", schema_version=version)
    if stage == "invalid_utf8":
        pointer = root / "current-manifest.json"
        manifest = json.loads(pointer.read_bytes())
        database = root / manifest["database_path"]
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("UPDATE build_manifest SET manifest_json=?", (b"\xff",))
        manifest["database_sha256"] = sha256(database.read_bytes()).hexdigest()
        pointer.write_text(json.dumps(manifest), encoding="utf-8")
        expected = RepositoryVersionError
    else:
        def interrupt(*args, **kwargs):
            raise Interrupted("projection cancelled")

        monkeypatch.setattr(ServingReads, "open_with_status", interrupt)
        expected = Interrupted
    start = len(opened_databases)
    with pytest.raises(expected):
        reader.open_current(root)
    _assert_closed(opened_databases[start:])


def test_projection_shutdown_failure_does_not_strand_scaling_or_database(tmp_path, opened_databases):
    root = _create_synthetic_store(tmp_path / "data", build_id="p5-synthetic", schema_version=2)
    start = len(opened_databases)
    repo = DetailReadOnlyRepository.open_current(root)
    calls = []

    def fail():
        calls.append("projection")
        raise OSError("projection close failed")

    repo._serving_reads = SimpleNamespace(close=fail)
    repo._scaling_index = SimpleNamespace(close=lambda: calls.append("scaling"))
    with pytest.raises(OSError, match="projection close failed"):
        repo.close()
    repo.close()
    assert calls == ["projection", "scaling"]
    _assert_closed(opened_databases[start:])

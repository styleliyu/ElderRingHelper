"""Only the failing writer's own unpublished SQLite file may be discarded."""
from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.dataset import Release, ReleaseSpec
from elden_rag.ingest.knowledge import Writer, create_store


@pytest.mark.parametrize("reason", ["open", "draft", "signal", "after_commit"])
def test_failed_store_creation_allows_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str) -> None:
    path = tmp_path / "库 # %20.sqlite3"

    def fail_open(*args, **kwargs):
        raise OSError("open failed")

    spec = ReleaseSpec(identity=Release(game="eldenring", dataset="demo", release="r1"),
                       scope="excerpt", languages=("en",), label_en="Demo")
    with monkeypatch.context() as patch:
        if reason == "open":
            patch.setattr(sqlite3, "connect", fail_open)
        expected = {"open": OSError, "draft": ValueError, "signal": KeyboardInterrupt, "after_commit": SystemExit}
        with pytest.raises(expected[reason]):
            with create_store(path) as db:
                writer = Writer(db, spec)
                if reason == "signal":
                    raise KeyboardInterrupt
                if reason == "after_commit":
                    writer.bind("a" * 64, "b" * 64)
                    db.commit()
                    assert path.stat().st_size > 0
                    raise SystemExit
    assert not list(tmp_path.iterdir())
    with create_store(path) as db:
        Writer(db, spec).bind("a" * 64, "b" * 64)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT rag_hash FROM releases").fetchone() == ("a" * 64,)


def test_failed_store_creation_preserves_preexisting_and_replaced_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "standard.sqlite3"

    def replace_before_open(*args, **kwargs):
        path.rename(tmp_path / "displaced")
        path.write_bytes(b"keep")
        raise KeyboardInterrupt

    monkeypatch.setattr(sqlite3, "connect", replace_before_open)
    with pytest.raises(KeyboardInterrupt):
        with create_store(path):
            pytest.fail("open should have failed")
    with pytest.raises(FileExistsError):
        with create_store(path):
            pytest.fail("existing file was opened")
    assert path.read_bytes() == b"keep"

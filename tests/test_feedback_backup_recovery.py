"""Private, synthetic snapshots only. Never write an active inbox during recovery."""
from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.entry_feedback import EntryFeedback
from elden_rag.storage.feedback_repository import FeedbackRepository

with pytest.MonkeyPatch.context() as imports:
    imports.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from scripts import backup_feedback as snapshots


@pytest.fixture
def inbox(tmp_path):
    repository = FeedbackRepository(tmp_path / "inbox #1")
    report = EntryFeedback(entity_id="entity", build_id="build", content="合成反馈", reference_urls=[])
    receipt, created = repository.submit(report, "synthetic-key-12345", "client", "local-full")
    assert created
    archive = tmp_path / "archive #1"
    archive.mkdir(mode=0o700)
    return repository, archive / "snapshot.sqlite3", receipt, report


@pytest.mark.parametrize("fault", ["wrong_version", "unrelated", "same_names", "truncated"])
def test_invalid_source_does_not_install_an_unusable_snapshot(tmp_path, fault):
    source = tmp_path / "input.sqlite3"
    output = tmp_path / "snapshot.sqlite3"
    with closing(sqlite3.connect(source)) as db:
        db.execute("PRAGMA user_version=1")
        for name in ("feedback", "quota", "daily", "salts") if fault == "same_names" else ("other",):
            db.execute(f"CREATE TABLE {name}(value TEXT)")
        if fault == "wrong_version":
            db.execute("PRAGMA user_version=2")
    if fault == "truncated":
        source.write_bytes(source.read_bytes()[:200])
    original = source.read_bytes()
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        snapshots.backup(source, output)
    assert list(tmp_path.iterdir()) == [source]
    assert source.read_bytes() == original


@pytest.mark.parametrize("fault", ["full", "interrupt", "bad_version", "winner"])
def test_copy_fault_preserves_prior_snapshot_and_retry(inbox, monkeypatch, fault):
    repository, output, _, _ = inbox
    original = repository.path.read_bytes()
    previous = output.with_name("previous.sqlite3")
    snapshots.backup(repository.path, previous)
    previous_bytes = previous.read_bytes()
    connect = sqlite3.connect

    class Source(sqlite3.Connection):
        def backup(self, target, **kwargs):
            super().backup(target, **kwargs)
            if fault == "full":
                raise OSError(28, "simulated disk full")
            if fault == "interrupt":
                raise KeyboardInterrupt()
            if fault == "bad_version":
                target.execute("PRAGMA user_version=8")
            if fault == "winner":
                with output.open("xb") as stream:
                    stream.write(b"concurrently published")

    def open_copy(path, **kwargs):
        if path == repository.path.as_uri() + "?mode=ro":
            kwargs["factory"] = Source
        return connect(path, **kwargs)

    expected = dict(full=OSError, interrupt=KeyboardInterrupt, bad_version=ValueError, winner=FileExistsError)
    with monkeypatch.context() as inject:
        inject.setattr(sqlite3, "connect", open_copy)
        with pytest.raises(expected[fault]):
            snapshots.backup(repository.path, output)
    if fault == "winner":
        assert output.read_bytes() == b"concurrently published"
        output = output.with_name("next.sqlite3")
    else:
        assert list(output.parent.iterdir()) == [previous]
    assert snapshots.backup(repository.path, output)["status"] == "passed"
    assert repository.path.read_bytes() == original and previous.read_bytes() == previous_bytes


def test_snapshot_restore_keeps_older_receipt_and_replays_after_restart(inbox, tmp_path):
    repository, output, receipt, report = inbox
    snapshots.backup(repository.path, output)
    original = output.read_bytes()
    repository.review(receipt["receipt_id"], "accepted")
    newer = output.with_name("accepted.sqlite3")
    snapshots.backup(repository.path, newer)
    with pytest.raises(FileExistsError):
        snapshots.backup(repository.path, output)
    assert output.read_bytes() == original
    for snapshot, state in [(output, "submitted"), (newer, "accepted")]:
        destination = tmp_path / ("restart-" + state)
        FeedbackRepository(destination).restore(snapshot)
        restored = FeedbackRepository(destination)
        assert restored.replay(report, "synthetic-key-12345", "local-full") == receipt
        assert [row["status"] for row in restored.rows()] == [state]
        with pytest.raises(ValueError, match="empty destination"):
            restored.restore(newer)
    assert output.read_bytes() == original
    assert [row["status"] for row in repository.rows()] == ["accepted"]


def test_exclusive_writer_during_backup_aborts_and_retries_without_a_stale_output(inbox, monkeypatch):
    repository, output, _, _ = inbox
    connect = sqlite3.connect
    attempts = []

    class BusySource(sqlite3.Connection):
        def backup(self, target, *, progress=None, **kwargs):
            def bounded(status, remaining, total):
                attempts.append(status)
                if progress:
                    progress(status, remaining, total)
                if len(attempts) >= 3:
                    pytest.fail("sqlite3.backup kept retrying a locked database")

            # The pinned source now already holds a read transaction. Lock the other
            # endpoint to exercise the actual SQLite backup progress callback.
            candidate = target.execute("PRAGMA database_list").fetchone()[2]
            with closing(connect(candidate)) as writer:
                writer.execute("BEGIN EXCLUSIVE")
                super().backup(target, progress=bounded, sleep=0.001)

    def open_copy(path, **kwargs):
        kwargs["timeout"] = 0
        if path == repository.path.as_uri() + "?mode=ro":
            kwargs["factory"] = BusySource
        return connect(path, **kwargs)

    with monkeypatch.context() as inject:
        inject.setattr(sqlite3, "connect", open_copy)
        with pytest.raises(sqlite3.OperationalError):
            snapshots.backup(repository.path, output)
    assert attempts and set(attempts) <= {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
    assert not list(output.parent.iterdir())
    assert snapshots.backup(repository.path, output)["status"] == "passed"


@pytest.mark.parametrize("table", ["feedback", "daily", "salts"])
def test_columns_without_receipt_or_quota_keys_are_not_a_restorable_schema(inbox, table):
    repository, output, _, _ = inbox
    broken = output.with_name("without-keys.sqlite3")
    snapshots.backup(repository.path, broken)
    with closing(sqlite3.connect(broken)) as db:
        db.executescript(f"""
            ALTER TABLE {table} RENAME TO original;
            CREATE TABLE {table} AS SELECT * FROM original;
            DROP TABLE original;
        """)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with pytest.raises(ValueError, match="not the feedback"):
        snapshots.backup(broken, output)
    assert list(output.parent.iterdir()) == [broken]


def test_partial_unique_index_cannot_guarantee_idempotency_after_restore(inbox):
    repository, output, _, _ = inbox
    broken = output.with_name("partial-index.sqlite3")
    snapshots.backup(repository.path, broken)
    with closing(sqlite3.connect(broken)) as db:
        db.executescript("""
            ALTER TABLE feedback RENAME TO original;
            CREATE TABLE feedback (
                receipt_id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL,
                payload_hash TEXT NOT NULL, payload TEXT NOT NULL, profile TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'submitted', created_at REAL NOT NULL, reviewed_at REAL
            );
            INSERT INTO feedback SELECT * FROM original;
            CREATE UNIQUE INDEX incomplete ON feedback(idempotency_key) WHERE reviewed_at IS NULL;
            DROP TABLE original;
        """)
    with pytest.raises(ValueError, match="not the feedback"):
        snapshots.backup(broken, output)
    assert list(output.parent.iterdir()) == [broken]


def test_script_never_publishes_beside_a_retained_wal(inbox):
    repository, output, _, _ = inbox
    wal = output.with_name(output.name + "-wal")
    wal.write_bytes(b"another generation")
    with pytest.raises(ValueError, match="recovery files"):
        snapshots.backup(repository.path, output)
    assert list(output.parent.iterdir()) == [wal] and wal.read_bytes() == b"another generation"


def test_busy_source_before_snapshot_fails_cleanly_then_retries(inbox, monkeypatch):
    repository, output, _, _ = inbox
    connect = sqlite3.connect

    def without_waiting(*args, **kwargs):
        return connect(*args, **{**kwargs, "timeout": 0})

    with closing(connect(repository.path)) as writer, monkeypatch.context() as inject:
        writer.execute("BEGIN EXCLUSIVE")
        inject.setattr(sqlite3, "connect", without_waiting)
        with pytest.raises(sqlite3.OperationalError):
            snapshots.backup(repository.path, output)
    assert not list(output.parent.iterdir())
    assert snapshots.backup(repository.path, output)["status"] == "passed"


def test_script_backup_requires_private_output_before_copy(inbox, monkeypatch):
    import os
    import subprocess

    repository, output, _, _ = inbox
    original = repository.path.read_bytes()

    if os.name == "nt":
        def failed_acl(*args, **kwargs):
            return subprocess.CompletedProcess(args, 1)

        with monkeypatch.context() as fail:
            fail.setattr(subprocess, "run", failed_acl)
            with pytest.raises(OSError, match="private output permissions"):
                snapshots.backup(repository.path, output)
        assert not list(output.parent.iterdir())
    snapshots.backup(repository.path, output)
    if os.name != "nt":
        assert output.stat().st_mode & 0o077 == 0
    assert repository.path.read_bytes() == original


@pytest.mark.parametrize("failure, hint", [
    (FileExistsError, "already exists"),
    (ValueError, "schema"),
    (sqlite3.OperationalError, "SQLite"),
    (OSError, "permissions"),
])
def test_backup_cli_reports_actionable_errors_without_private_paths(tmp_path, monkeypatch, capsys, failure, hint):
    import sys

    source = tmp_path / "sensitive-source"
    output = tmp_path / "sensitive-destination"

    def fail_read(original, destination):
        assert original == source and destination == output
        raise failure(f"{original} {destination} synthetic-never-log")

    monkeypatch.setattr(snapshots, "backup", fail_read)
    monkeypatch.setattr(sys, "argv", ["backup_feedback", "--source", str(source), "--output", str(output)])
    with pytest.raises(SystemExit) as stopped:
        snapshots.main()
    assert stopped.value.code == 1
    streams = capsys.readouterr()
    assert not streams.out and hint in streams.err
    assert all(marker not in streams.err for marker in (str(tmp_path), "sensitive-", "synthetic-never-log", "Traceback"))


@pytest.mark.parametrize("operation", ["script", "backup", "restore"])
@pytest.mark.parametrize("cleanup_fault", [False, True])
def test_snapshot_interrupt_remains_primary_if_both_connections_fail_to_close(
    inbox, monkeypatch, operation, cleanup_fault,
):
    from functools import partial
    from tempfile import TemporaryDirectory

    store, output, _, _ = inbox
    target = FeedbackRepository(output.parent / "restore")
    if operation == "restore":
        copy, argument = target.restore, store.path
    elif operation == "backup":
        copy, argument = store.backup, output
    else:
        copy, argument = partial(snapshots.backup, store.path), output
    original = store.path.read_bytes()
    first = KeyboardInterrupt("copy interrupted")
    connect = sqlite3.connect
    closed = []
    unlink, cleanup = Path.unlink, TemporaryDirectory.cleanup

    def remove_output(path, *args, **kwargs):
        unlink(path, *args, **kwargs)
        if path in (target.path, output):
            raise OSError("rollback")

    def remove_staging(folder):
        cleanup(folder)
        if Path(folder.name).parent == output.parent:
            raise OSError("rollback")

    def failures(error):
        if isinstance(error, BaseExceptionGroup):
            for nested in error.exceptions:
                yield from failures(nested)
        else:
            yield str(error)

    class Broken(sqlite3.Connection):
        def backup(self, other, **kwargs):
            super().backup(other, **kwargs)
            raise first

        def close(self):
            super().close()
            closed.append(self)
            raise OSError(f"close {len(closed)}")

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(*a, **kw, factory=Broken))
        if cleanup_fault:
            patch.setattr(Path, "unlink", remove_output)
            patch.setattr(TemporaryDirectory, "cleanup", remove_staging)
        with pytest.raises(KeyboardInterrupt) as caught:
            copy(argument)
    assert caught.value is first and len(closed) == 2
    assert isinstance(first.__cause__, BaseExceptionGroup)
    expected = ["close 1", "close 2"] + (["rollback"] if cleanup_fault else [])
    assert list(failures(first.__cause__)) == expected
    for handle in closed:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            handle.execute("SELECT 1")
    assert store.path.read_bytes() == original and not output.exists() and not target.path.exists()
    assert not list(output.parent.glob(".review-*"))
    copy(argument)
    assert (target.path if operation == "restore" else output).exists()

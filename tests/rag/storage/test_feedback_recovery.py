"""Recovery from private synthetic snapshots only, without a server or live inbox."""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import os
from pathlib import Path
import shutil
import sqlite3
import stat

import pytest

from elden_rag.domain.entry_feedback import EntryFeedback, SiteFeedback
from elden_rag.storage import feedback_repository as storage
from elden_rag.storage.feedback_repository import FeedbackError, FeedbackRepository


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("feedback-recovery")
    inbox = FeedbackRepository(root / "source")
    article = EntryFeedback(entity_id="item", build_id="fixture", content="合成修正")
    receipt, _ = inbox.submit(article, "a" * 24, "one", "local-full", now=86398)
    inbox.review(receipt["receipt_id"], "needs_info")
    note = SiteFeedback(content="合成建议", category="suggestion")
    for n in range(4):
        inbox.submit(note, str(n) * 24, "one", "local-full", now=86399)
    output = root / "v1 #1.sqlite3"
    inbox.backup(output)
    return output


@pytest.mark.parametrize("change", [
    "PRAGMA user_version=2",
    "DROP TABLE feedback",
    "DROP TABLE salts; CREATE TABLE salts(day INTEGER PRIMARY KEY, other TEXT NOT NULL)",
    "ALTER TABLE daily RENAME TO old; CREATE TABLE daily AS SELECT * FROM old; DROP TABLE old",
    "CREATE TABLE extra(id INTEGER)",
    "UPDATE feedback SET payload='{}'",
    "UPDATE salts SET secret='invalid'",
    "UPDATE feedback SET receipt_id=NULL",
    "UPDATE feedback SET status='outdated'",
    "UPDATE feedback SET profile='other'",
    f"UPDATE feedback SET payload='[', payload_hash='{sha256(b'[').hexdigest()}'",
    "UPDATE daily SET count='unknown'",
    "UPDATE quota SET client_hash='incomplete'",
    "UPDATE salts SET secret=CAST(secret AS BLOB)",
    "UPDATE feedback SET created_at='not a timestamp'",
    "UPDATE feedback SET reviewed_at='not a timestamp'",
    "UPDATE quota SET created_at='not a timestamp'",
    "UPDATE daily SET count=-1",
])
def test_wrong_snapshot_rejected_before_inbox_creation(snapshot, tmp_path, change):
    bad = tmp_path / "broken.sqlite3"
    shutil.copyfile(snapshot, bad)
    with closing(sqlite3.connect(bad)) as db:
        db.executescript(change)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    original = bad.read_bytes()
    target = FeedbackRepository(tmp_path / "restore")
    with pytest.raises(ValueError):
        target.restore(bad)
    assert not target.directory.exists() and bad.read_bytes() == original


def test_valid_user_version_on_unrelated_database_is_not_a_feedback_backup(tmp_path):
    other = tmp_path / "wrong.sqlite3"
    with closing(sqlite3.connect(other)) as db:
        db.executescript("CREATE TABLE facts(value TEXT); PRAGMA user_version=1")
    restored = FeedbackRepository(tmp_path / "destination")
    with pytest.raises(ValueError):
        restored.restore(other)
    assert not restored.path.exists()


def test_restore_preserves_review_replay_and_rolling_window_across_restart(snapshot, tmp_path):
    original = snapshot.read_bytes()
    directory = tmp_path / "恢复 #1 %20"
    FeedbackRepository(directory).restore(snapshot)
    restarted = FeedbackRepository(directory)
    article = EntryFeedback(entity_id="item", build_id="fixture", content="合成修正")
    receipt = restarted.replay(article, "a" * 24, "local-full")
    assert receipt and restarted.rows()[0]["receipt_id"] == receipt["receipt_id"]
    assert [r["status"] for r in restarted.rows()] == ["needs_info"] + ["submitted"] * 4
    assert restarted.submit(article, "a" * 24, "one", "local-full", now=86401) == (receipt, False)
    with pytest.raises(FeedbackError) as limit:
        restarted.submit(article, "b" * 24, "one", "local-full", now=86401)
    assert limit.value.status == 429
    assert restarted.submit(article, "b" * 24, "one", "local-full", now=87000)[1]
    assert len(restarted.rows()) == 6 and snapshot.read_bytes() == original


@pytest.mark.parametrize("operation", ["backup", "restore"])
@pytest.mark.parametrize("fault", ["missing_table", "missing_receipt", "quota", "late_close", "interrupt"])
def test_failed_copy_rolls_back_even_after_copy_completes(snapshot, tmp_path, monkeypatch, operation, fault):
    output = tmp_path / "archive.sqlite3"
    repository = FeedbackRepository(tmp_path / "isolated")
    if operation == "backup":
        repository.restore(snapshot)
        source, target, copy, argument = repository.path, output, repository.backup, output
    else:
        source, target, copy, argument = snapshot, repository.path, repository.restore, snapshot
    original = source.read_bytes()
    connect = sqlite3.connect
    handles = []

    class Source(sqlite3.Connection):
        def backup(self, destination, **options):
            super().backup(destination, **options)
            if fault == "interrupt":
                raise KeyboardInterrupt()
            changes = {
                "missing_table": "DROP TABLE quota",
                "missing_receipt": "DELETE FROM feedback WHERE status='needs_info'",
                "quota": "UPDATE daily SET count=count+1",
            }
            if fault in changes:
                destination.execute(changes[fault])
                destination.commit()

        def close(self):
            super().close()
            if fault == "late_close":
                raise OSError("source close failed")

    def tracked(path, *args, **kwargs):
        if str(path).startswith(source.as_uri() + "?"):
            kwargs["factory"] = Source
        db = connect(path, *args, **kwargs)
        handles.append(db)
        return db

    with monkeypatch.context() as injection:
        injection.setattr(sqlite3, "connect", tracked)
        expected = KeyboardInterrupt if fault == "interrupt" else (ValueError, FeedbackError, OSError)
        with pytest.raises(expected):
            copy(argument)
    assert len(handles) == 2
    for db in handles:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    assert source.read_bytes() == original and not target.exists()
    assert not list(target.parent.glob(target.name + "-*"))
    copy(argument)
    assert len(repository.rows()) == 5
    assert source.read_bytes() == original


def test_backup_checks_the_live_inbox_before_creating_an_output(snapshot, tmp_path):
    store = FeedbackRepository(tmp_path / "isolated")
    store.restore(snapshot)
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("DROP TABLE salts")
    original = store.path.read_bytes()
    target = tmp_path / "backup.sqlite3"
    with pytest.raises((FeedbackError, ValueError)):
        store.backup(target)
    assert not target.exists() and store.path.read_bytes() == original


def test_restore_rejects_existing_nonprivate_directory_without_changing_permissions(snapshot, tmp_path):
    destination = tmp_path / "existing"
    destination.mkdir(mode=0o755)
    if os.name != "nt":
        destination.chmod(0o755)
    store = FeedbackRepository(destination)
    with pytest.raises(FeedbackError) as caught:
        store.restore(snapshot)
    assert caught.value.code == "feedback_permissions" and not store.path.exists()
    with pytest.raises(FeedbackError) as unchanged:
        FeedbackRepository(destination).rows()
    assert unchanged.value.code == "feedback_permissions"


@pytest.mark.parametrize("operation", ["backup", "restore"])
def test_unowned_sqlite_sidecars_survive_and_prevent_installation(snapshot, tmp_path, operation):
    store = FeedbackRepository(tmp_path / "isolated")
    store.restore(snapshot)
    if operation == "backup":
        target = tmp_path / "snapshot.sqlite3"
        copy, argument = store.backup, target
    else:
        # Reuse a verified private directory after taking its old file offline.
        store.path.rename(tmp_path / "retained.sqlite3")
        target = store.path
        copy, argument = store.restore, snapshot
    for suffix in ("-journal", "-wal", "-shm"):
        companion = target.with_name(target.name + suffix)
        companion.write_bytes(b"retained earlier generation")
        with pytest.raises((ValueError, FeedbackError)):
            copy(argument)
        assert not target.exists() and companion.read_bytes() == b"retained earlier generation"
        companion.rename(tmp_path / ("retained" + suffix))
    copy(argument)
    assert target.is_file()


def test_restore_limits_size_before_installing_and_keeps_readonly_old_copy(snapshot, tmp_path):
    readonly = tmp_path / "retained.sqlite3"
    shutil.copyfile(snapshot, readonly)
    readonly.chmod(stat.S_IREAD)
    try:
        target = tmp_path / "private"
        small = FeedbackRepository(target, capacity_bytes=readonly.stat().st_size - 1)
        with pytest.raises(FeedbackError) as caught:
            small.restore(readonly)
        assert caught.value.code == "feedback_capacity" and not small.path.exists()
        fresh = FeedbackRepository(target)
        fresh.restore(readonly)
        assert len(fresh.rows()) == 5 and readonly.read_bytes() == snapshot.read_bytes()
    finally:
        readonly.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_private_output_closes_descriptor_and_rolls_back_interrupted_permission_check(tmp_path, monkeypatch):
    output = tmp_path / "private.sqlite3"
    if os.name == "nt":
        def stop(*args, **kwargs):
            raise KeyboardInterrupt()

        monkeypatch.setattr(storage.subprocess, "run", stop)
        with pytest.raises(KeyboardInterrupt):
            storage.create_private_file(output)
        assert not output.exists()
    else:
        os.close(storage.create_private_file(output))
        assert output.stat().st_mode & 0o077 == 0


def test_repository_backup_only_opens_source_readonly_and_releases_the_transaction(snapshot, tmp_path, monkeypatch):
    inbox = FeedbackRepository(tmp_path / "source")
    inbox.restore(snapshot)
    original = inbox.path.read_bytes()
    output = tmp_path / "readonly.sqlite3"
    connect = sqlite3.connect
    reads = []

    def tracked(database, *args, **kwargs):
        if str(database).startswith(inbox.path.as_uri()):
            reads.append(database)
        return connect(database, *args, **kwargs)

    inbox.path.chmod(stat.S_IREAD)
    try:
        with monkeypatch.context() as capture:
            capture.setattr(sqlite3, "connect", tracked)
            inbox.backup(output)
        assert reads == [inbox.path.as_uri() + "?mode=ro"]
        assert inbox.path.read_bytes() == original
    finally:
        inbox.path.chmod(stat.S_IREAD | stat.S_IWRITE)
    with closing(connect(inbox.path, timeout=0)) as writer:
        writer.execute("BEGIN EXCLUSIVE")
    assert output.is_file()


def test_restore_never_discards_another_owner_on_late_failure(snapshot, tmp_path, monkeypatch):
    inbox = FeedbackRepository(tmp_path / "restore")
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"another owner's copy")
    connect = sqlite3.connect

    class Source(sqlite3.Connection):
        def close(self):
            super().close()
            replacement.replace(inbox.path)
            raise OSError("final close")

    def swap(database, *args, **kwargs):
        if database == snapshot.as_uri() + "?mode=ro":
            kwargs["factory"] = Source
        return connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", swap)
    with pytest.raises(OSError, match="final close"):
        inbox.restore(snapshot)
    assert inbox.path.read_bytes() == b"another owner's copy"


@pytest.mark.parametrize("operation", ["backup", "restore"])
@pytest.mark.parametrize("fault", ["reserve_close", "late_replacement"])
def test_copy_commits_only_its_own_verified_file(snapshot, tmp_path, monkeypatch, operation, fault):
    store = FeedbackRepository(tmp_path / "isolated")
    if operation == "backup":
        store.restore(snapshot)
        target = tmp_path / "archive.sqlite3"
        source, copy, argument = store.path, store.backup, target
    else:
        source, target, copy, argument = snapshot, store.path, store.restore, snapshot
    original = source.read_bytes()
    replacement = tmp_path / "replacement"
    replacement.write_bytes(b"concurrent file")
    connect, reserve, release = sqlite3.connect, os.open, os.close
    occupied = set()
    injected = []

    class Source(sqlite3.Connection):
        def close(self):
            super().close()
            replacement.replace(target)
            injected.append(fault)

    def tracked_connect(database, *args, **kwargs):
        if database == source.as_uri() + "?mode=ro":
            kwargs["factory"] = Source
        return connect(database, *args, **kwargs)

    def tracked_open(path, flags, *args, **kwargs):
        fd = reserve(path, flags, *args, **kwargs)
        if path == target:
            occupied.add(fd)
        return fd

    def interrupted_close(fd):
        release(fd)
        if fd in occupied:
            occupied.remove(fd)
            injected.append(fault)
            raise OSError("cannot finish reservation")

    with monkeypatch.context() as patch:
        if fault == "reserve_close":
            patch.setattr(os, "open", tracked_open)
            patch.setattr(os, "close", interrupted_close)
        else:
            patch.setattr(sqlite3, "connect", tracked_connect)
        with pytest.raises((OSError, FeedbackError)):
            copy(argument)
    assert injected == [fault] and source.read_bytes() == original
    if fault == "reserve_close":
        assert not target.exists()
        copy(argument)
        assert target.is_file()
    else:
        assert target.read_bytes() == b"concurrent file"

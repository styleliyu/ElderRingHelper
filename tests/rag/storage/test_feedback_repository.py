from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import pytest

from elden_rag.domain.entry_feedback import EntryFeedback
from elden_rag.storage.feedback_repository import FeedbackError, FeedbackRepository


def payload(content="修改获取地点；<script>alert(1)</script>'; DROP TABLE feedback;--"):
    return EntryFeedback(entity_id="er:goods:150", build_id="p5-test", content=content,
                         reference_urls=["https://example.invalid/source"])


def test_receipt_survives_restart_and_untrusted_content_is_exact(tmp_path):
    inbox = FeedbackRepository(tmp_path / "private")
    receipt, created = inbox.submit(payload(), "a" * 24, "203.0.113.1", "local-full", now=1000)
    assert created
    restarted = FeedbackRepository(inbox.directory)
    assert restarted.submit(payload(), "a" * 24, "203.0.113.1", "local-full", now=1001) == (receipt, False)
    row = restarted.rows()[0]
    assert json.loads(row["payload"])["content"] == payload().content
    assert "203.0.113.1" not in inbox.path.read_bytes().decode("utf-8", errors="ignore")
    with pytest.raises(FeedbackError) as caught:
        restarted.submit(payload("other"), "a" * 24, "x", "local-full")
    assert caught.value.status == 409


def test_concurrent_idempotency_consumes_one_quota(tmp_path):
    inbox = FeedbackRepository(tmp_path / "inbox")
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: inbox.submit(payload(), "same" * 6, "client", "local-full", now=1001), range(6)))
    assert sum(created for _, created in results) == 1
    assert len({receipt["receipt_id"] for receipt, _ in results}) == 1
    assert len(inbox.rows()) == 1


def test_client_window_and_midnight_cannot_reset_limit(tmp_path):
    inbox = FeedbackRepository(tmp_path / "inbox")
    for number in range(5):
        inbox.submit(payload(), str(number) * 24, "client", "local-full", now=86399)
    with pytest.raises(FeedbackError) as caught:
        FeedbackRepository(inbox.directory).submit(payload(), "x" * 24, "client", "local-full", now=86401)
    assert caught.value.status == 429
    assert inbox.submit(payload(), "x" * 24, "client", "local-full", now=87000)[1]


def test_daily_limit_survives_restart_and_only_resets_next_utc_day(tmp_path):
    inbox = FeedbackRepository(tmp_path / "inbox")
    for number in range(500):
        inbox.submit(payload(), f"{number:024}", f"client-{number}", "local-full", now=1000)
    assert len(inbox.rows(limit=1000)) == 500
    with pytest.raises(FeedbackError) as caught:
        FeedbackRepository(inbox.directory).submit(payload(), "x" * 24, "new-client", "local-full", now=1001)
    assert caught.value.status == 429
    assert inbox.submit(payload(), "x" * 24, "new-client", "local-full", now=86401)[1]


def test_capacity_includes_logs_and_journal_and_retains_original(tmp_path):
    inbox = FeedbackRepository(tmp_path / "inbox", capacity_bytes=256 * 1024)
    receipt, _ = inbox.submit(payload(), "a" * 24, "client", "local-full")
    (inbox.directory / "operator.log").write_bytes(b"x" * (240 * 1024))
    with pytest.raises(FeedbackError) as caught:
        inbox.submit(payload(), "b" * 24, "client", "local-full")
    assert caught.value.status == 503
    assert inbox.rows()[0]["receipt_id"] == receipt["receipt_id"]


def test_disk_failure_rolls_back_receipt_and_quota(tmp_path, monkeypatch):
    inbox = FeedbackRepository(tmp_path / "inbox")
    inbox.submit(payload(), "a" * 24, "client", "local-full", now=1000)
    real_connect = sqlite3.connect

    class FullConnection(sqlite3.Connection):
        def commit(self):
            if self.total_changes:
                raise sqlite3.OperationalError("database or disk is full")
            super().commit()

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: real_connect(*a, **kw, factory=FullConnection))
    with pytest.raises(FeedbackError) as caught:
        inbox.submit(payload(), "b" * 24, "client", "local-full", now=1001)
    assert caught.value.status == 503
    monkeypatch.setattr(sqlite3, "connect", real_connect)
    assert len(inbox.rows()) == 1
    with closing(real_connect(inbox.path)) as db:
        assert db.execute("SELECT count FROM daily").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM quota").fetchone()[0] == 1
    assert inbox.submit(payload(), "b" * 24, "client", "local-full", now=1002)[1]


def test_unwritable_storage_returns_503_without_replacing_records(tmp_path, monkeypatch):
    inbox = FeedbackRepository(tmp_path / "inbox")
    inbox.submit(payload(), "a" * 24, "client", "local-full")
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("readonly")))
    with pytest.raises(FeedbackError) as caught:
        inbox.submit(payload(), "b" * 24, "client", "local-full")
    assert caught.value.status == 503


def test_offline_review_prune_backup_restore(tmp_path, monkeypatch):
    inbox = FeedbackRepository(tmp_path / "inbox")
    old, _ = inbox.submit(payload(), "a" * 24, "client", "local-full", now=1000)
    now = 1000 + 91 * 86400
    current, _ = inbox.submit(payload(), "b" * 24, "client", "local-full", now=now)
    inbox.review(old["receipt_id"], "accepted")
    assert inbox.rows()[0]["status"] == "accepted"
    assert inbox.rows()[0]["payload"] == inbox.rows()[1]["payload"]
    handles = []
    connect = sqlite3.connect

    def tracked(*args, **options):
        db = connect(*args, **options)
        handles.append(db)
        return db

    monkeypatch.setattr(sqlite3, "connect", tracked)
    backup = tmp_path / "backup #1.sqlite3"
    inbox.backup(backup)
    backup = backup.replace(tmp_path / "backup #2.sqlite3")
    restored = FeedbackRepository(tmp_path / "restored")
    restored.restore(backup)
    assert len(handles) == 4
    for handle in handles:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            handle.execute("SELECT 1")
    backup = backup.replace(tmp_path / "verified.sqlite3")
    assert restored.rows() == inbox.rows()
    with pytest.raises(ValueError):
        restored.restore(backup)
    assert inbox.prune(now=now) == 1
    assert inbox.rows()[0]["receipt_id"] == current["receipt_id"]
    assert len(restored.rows()) == 2


def test_invalid_feedback_backup_is_closed_without_publishing_an_inbox(tmp_path, monkeypatch):
    backup = tmp_path / "invalid.sqlite3"
    backup.write_bytes(b"not a database")
    handle = sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)
    monkeypatch.setattr(sqlite3, "connect", lambda *args, **kwargs: handle)
    restored = FeedbackRepository(tmp_path / "inbox")
    with pytest.raises(sqlite3.DatabaseError):
        restored.restore(backup)
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        handle.execute("SELECT 1")
    assert not restored.path.exists()
    backup.replace(tmp_path / "rejected.sqlite3")


@pytest.mark.parametrize("operation", ["backup", "restore"])
@pytest.mark.parametrize("swapped", [False, True])
def test_failed_copy_rolls_back_only_its_own_file(tmp_path, monkeypatch, operation, swapped):
    inbox = FeedbackRepository(tmp_path / "inbox")
    inbox.submit(payload(), "a" * 24, "client", "local-full")
    snapshot = tmp_path / "snapshot.sqlite3"
    restored = FeedbackRepository(tmp_path / "restored")
    if operation == "restore":
        inbox.backup(snapshot)
        target = restored.path
        copy = restored.restore
        copy_error = OSError if swapped else sqlite3.OperationalError
        exists_error = ValueError
    else:
        target = snapshot
        copy = inbox.backup
        copy_error = exists_error = FeedbackError

    replacement = tmp_path / "other.sqlite3"
    replacement.write_bytes(b"another owner's file")
    connect = sqlite3.connect
    handles = []

    class InterruptedCopy(sqlite3.Connection):
        def backup(self, destination, *args, **kwargs):
            assert not swapped, "must reject a replaced destination before copying"
            destination.execute("BEGIN")
            destination.execute("CREATE TABLE incomplete (id INTEGER)")
            raise sqlite3.OperationalError("interrupted backup")

    def interrupted(database, *args, **kwargs):
        if swapped and database == target.as_uri() + "?mode=rw":
            replacement.replace(target)
        db = connect(database, *args, **kwargs, factory=InterruptedCopy)
        handles.append(db)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", interrupted)
        with pytest.raises(copy_error):
            copy(snapshot)
    for db in handles:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    assert len(inbox.rows()) == 1
    if swapped:
        assert target.read_bytes() == b"another owner's file"
        with pytest.raises(exists_error):
            copy(snapshot)
        assert target.read_bytes() == b"another owner's file"
    else:
        assert not target.exists()
        copy(snapshot)
        if operation == "backup":
            restored.restore(snapshot)
        assert restored.rows() == inbox.rows()


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode check; Windows uses private directory ACL")
def test_public_permissions_rejected(tmp_path):
    directory = tmp_path / "inbox"
    directory.mkdir(mode=0o755)
    with pytest.raises(FeedbackError) as caught:
        FeedbackRepository(directory).submit(payload(), "a" * 24, "client", "local-full")
    assert caught.value.code == "feedback_permissions"


@pytest.mark.skipif(os.name != "nt", reason="Windows private ACL")
def test_windows_inherited_permissions_rejected_without_silent_change(tmp_path):
    directory = tmp_path / "existing"
    directory.mkdir()
    with pytest.raises(FeedbackError) as caught:
        FeedbackRepository(directory).submit(payload(), "a" * 24, "client", "local-full")
    assert caught.value.code == "feedback_permissions"
    assert not (directory / "feedback.sqlite3").exists()


def test_replay_survives_build_change_and_preserves_profile_isolation(tmp_path):
    inbox = FeedbackRepository(tmp_path / "inbox")
    receipt, _ = inbox.submit(payload(), "a" * 24, "client", "local-full")
    assert inbox.replay(payload(), "a" * 24, "local-full") == receipt
    with pytest.raises(FeedbackError) as caught:
        inbox.replay(payload(), "a" * 24, "archived-profile")
    assert caught.value.status == 409

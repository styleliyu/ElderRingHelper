from concurrent.futures import ThreadPoolExecutor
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
            raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: real_connect(*a, **kw, factory=FullConnection))
    with pytest.raises(FeedbackError) as caught:
        inbox.submit(payload(), "b" * 24, "client", "local-full", now=1001)
    assert caught.value.status == 503
    monkeypatch.setattr(sqlite3, "connect", real_connect)
    assert len(inbox.rows()) == 1
    with real_connect(inbox.path) as db:
        assert db.execute("SELECT count FROM daily").fetchone()[0] == 1
    assert inbox.submit(payload(), "b" * 24, "client", "local-full", now=1002)[1]


def test_unwritable_storage_returns_503_without_replacing_records(tmp_path, monkeypatch):
    inbox = FeedbackRepository(tmp_path / "inbox")
    inbox.submit(payload(), "a" * 24, "client", "local-full")
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("readonly")))
    with pytest.raises(FeedbackError) as caught:
        inbox.submit(payload(), "b" * 24, "client", "local-full")
    assert caught.value.status == 503


def test_offline_review_prune_backup_restore(tmp_path):
    inbox = FeedbackRepository(tmp_path / "inbox")
    old, _ = inbox.submit(payload(), "a" * 24, "client", "local-full", now=1000)
    now = 1000 + 91 * 86400
    current, _ = inbox.submit(payload(), "b" * 24, "client", "local-full", now=now)
    inbox.review(old["receipt_id"], "accepted")
    assert inbox.rows()[0]["status"] == "accepted"
    assert inbox.rows()[0]["payload"] == inbox.rows()[1]["payload"]
    backup = tmp_path / "backup.sqlite3"
    inbox.backup(backup)
    restored = FeedbackRepository(tmp_path / "restored")
    restored.restore(backup)
    assert restored.rows() == inbox.rows()
    with pytest.raises(ValueError):
        restored.restore(backup)
    assert inbox.prune(now=now) == 1
    assert inbox.rows()[0]["receipt_id"] == current["receipt_id"]
    assert len(restored.rows()) == 2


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

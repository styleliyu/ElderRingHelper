from pathlib import Path
import shutil
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from backup_feedback import backup
from elden_rag.domain.entry_feedback import EntryFeedback
from elden_rag.storage.feedback_repository import FeedbackRepository


def test_backup_restores_receipt_and_idempotency_without_touching_knowledge(tmp_path):
    repository = FeedbackRepository(tmp_path / 'private')
    payload = EntryFeedback(entity_id='entity', build_id='build', content='修正地点说明', reference_urls=[])
    first, created = repository.submit(payload, 'original-key-12345678', 'client', 'local-full')
    assert created
    snapshot = repository.directory / 'snapshot.sqlite3'
    assert backup(repository.path, snapshot)['status'] == 'passed'
    with pytest.raises(FileExistsError):
        backup(repository.path, snapshot)
    repository.submit(payload, 'another-key-12345678', 'client', 'local-full')
    assert len(repository.rows()) == 2
    shutil.copyfile(snapshot, repository.path)
    restored = FeedbackRepository(repository.directory)
    receipt, created = restored.submit(payload, 'original-key-12345678', 'client', 'local-full')
    assert receipt == first and not created and len(restored.rows()) == 1


def test_other_database_is_rejected(tmp_path):
    path = tmp_path / 'other.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('create table entities(id text)')
    with pytest.raises(ValueError, match='not the feedback'):
        backup(path, tmp_path / 'out.sqlite3')

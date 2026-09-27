import hashlib
import json

import pytest

from elden_rag.evaluation.player_records import validate_observations
from elden_rag.evaluation.trial_records import TrialValidationError


@pytest.fixture
def archive(tmp_path):
    image = tmp_path / "image.png"
    image.write_bytes(b"fixture")
    raw = {"schema_version": 1, "observations": [{
        "schema_version": 1, "feedback_id": "FB-001", "session_id": "s1",
        "source_kind": "self_trial", "prompt_mode": "task_guided",
        "source_reference": "FEEDBACK.md#FB-001", "statement_kind": "document_summary",
        "statement": "页面信息重复", "task_goal": "查支线", "kind": "observed_issue",
        "query": None, "entry_id": None, "runtime_version": None,
        "observed_outcome": None, "occurred_on": None, "received_on": "2026-09-26",
        "time_basis": "记录日期", "attachment_ids": ["a1"], "split": "dev",
        "expectation_review": "pending", "local_use": "authorized",
        "remote_use": "not_authorized", "publication": "not_authorized",
    }], "attachments": [{
        "attachment_id": "a1", "status": "archived", "feedback_ids": ["FB-001"],
        "path": "image.png", "sha256": hashlib.sha256(b"fixture").hexdigest(),
        "provenance": "local fixture",
    }]}
    return tmp_path, raw


def check(archive):
    root, raw = archive
    path = root / "session.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    before = path.read_bytes()
    result = validate_observations(path, root=root)
    assert path.read_bytes() == before
    return result


def test_draft_preserves_unknown_and_missing_attachment(archive):
    archive[1]["attachments"][0].update(status="attachment_only", path=None, sha256=None)
    rows, assets = check(archive)
    assert rows[0].query is None and rows[0].observed_outcome is None
    assert assets[0].sha256 is None


def test_archived_bytes_verified(archive):
    assert len(check(archive)[0]) == 1
    (archive[0] / "image.png").write_bytes(b"changed")
    with pytest.raises(TrialValidationError):
        check(archive)


@pytest.mark.parametrize("path", ["../outside.png", "C:\\private.png", "\\\\host\\share\\x.png", "absent.png"])
def test_reject_attachment_escape_and_missing(archive, path):
    archive[1]["attachments"][0]["path"] = path
    with pytest.raises(TrialValidationError):
        check(archive)


@pytest.mark.parametrize("field,value", [
    ("statement", "api_key=sk-abcdefghijk"), ("split", "holdout"),
    ("received_on", "2026-02-30"), ("attachment_ids", ["unknown"]),
])
def test_reject_invalid_or_sensitive_draft(archive, field, value):
    archive[1]["observations"][0][field] = value
    with pytest.raises(TrialValidationError):
        check(archive)


def test_feature_request_cannot_claim_trial_outcome(archive):
    archive[1]["observations"][0].update(kind="feature_request", observed_outcome="not_solved")
    with pytest.raises(TrialValidationError):
        check(archive)


def test_missing_field_rejected(archive):
    del archive[1]["observations"][0]["query"]
    with pytest.raises(TrialValidationError):
        check(archive)


def test_unreadable_archive_and_duplicate_ids(archive):
    with pytest.raises(TrialValidationError):
        validate_observations(archive[0] / "absent.json", root=archive[0])
    archive[1]["observations"] *= 2
    with pytest.raises(TrialValidationError):
        check(archive)

"""Synthetic boundary fixtures, never evidence of real player trials."""

import json
from pathlib import Path

import pytest

from elden_rag.evaluation.trial_records import TrialValidationError, validate_trial_records


@pytest.fixture
def trial(tmp_path: Path) -> tuple[Path, dict]:
    (tmp_path / "result.json").write_text('{"status": "no_results"}', encoding="utf-8")
    record = {
        "schema_version": 1,
        "record_id": "fixture-r1",
        "session_id": "fixture-s1",
        "problem_group": "fixture-g1",
        "source_kind": "self_trial",
        "prompt_mode": "task_guided",
        "occurred_on": "2026-09-26",
        "query": "合成边界夹具，不是真实提问",
        "task_goal": "验证格式",
        "observed_outcome": "not_solved",
        "outcome_notes": "合成无结果",
        "attempt_order": 1,
        "code_revision": "a" * 40,
        "build_id": "fixture-build",
        "profile": "public-demo",
        "config_sha256": {"runtime": "b" * 64},
        "result_refs": ["result.json"],
    }
    return tmp_path, record


def write_records(root: Path, records: list[dict]) -> Path:
    path = root / "trials.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8")
    return path


def test_valid_record_preserves_raw_input(trial):
    root, record = trial
    path = write_records(root, [record])
    original = path.read_bytes()
    assert validate_trial_records(path, report_root=root)[0].query == record["query"]
    assert path.read_bytes() == original


@pytest.mark.parametrize("field", [
    "query", "task_goal", "build_id", "config_sha256", "result_refs", "source_kind",
    "session_id", "problem_group", "observed_outcome", "prompt_mode",
])
def test_missing_fields_rejected(trial, field):
    root, record = trial
    del record[field]
    with pytest.raises(TrialValidationError):
        validate_trial_records(write_records(root, [record]), report_root=root)


@pytest.mark.parametrize("field,value", [
    ("query", "  "), ("attempt_order", True), ("attempt_order", 0),
    ("source_kind", "agent_generated"), ("occurred_on", "2026-02-30"),
    ("config_sha256", {}), ("config_sha256", {"runtime": "unknown"}),
    ("result_refs", []), ("participant_name", "fixture"),
])
def test_bad_fields_rejected(trial, field, value):
    root, record = trial
    record[field] = value
    with pytest.raises(TrialValidationError):
        validate_trial_records(write_records(root, [record]), report_root=root)


@pytest.mark.parametrize("reference", [
    "../outside.txt", "C:/private.txt", "C:private.txt", "/private.txt",
    "\\\\server\\share\\private.txt", "result.json:stream", "missing.txt", ".",
])
def test_reference_boundary(trial, reference):
    root, record = trial
    record["result_refs"] = [reference]
    with pytest.raises(TrialValidationError):
        validate_trial_records(write_records(root, [record]), report_root=root)


def test_existing_outside_file_rejected(trial):
    root, record = trial
    outside = root / "outside.txt"
    outside.write_text("fixture", encoding="utf-8")
    inner = root / "inner"
    inner.mkdir()
    record["result_refs"] = ["../outside.txt"]
    with pytest.raises(TrialValidationError, match="outside report root"):
        validate_trial_records(write_records(inner, [record]), report_root=inner)


def test_symlink_escape_rejected(trial):
    root, record = trial
    inner = root / "inner"
    inner.mkdir()
    try:
        (inner / "link.json").symlink_to(root / "result.json")
    except OSError:
        pytest.skip("symlink creation unavailable on this host")
    record["result_refs"] = ["link.json"]
    with pytest.raises(TrialValidationError, match="outside report root"):
        validate_trial_records(write_records(inner, [record]), report_root=inner)


@pytest.mark.parametrize("secret", [
    "sk-test0123456789", "Authorization: Bearer fixture012345",
    "api_key=fixture", "Cookie: session=fixture", "密码：fixture",
    "-----BEGIN PRIVATE KEY-----",
])
def test_credentials_rejected_without_echoing(trial, secret):
    root, record = trial
    record["outcome_notes"] = secret
    with pytest.raises(TrialValidationError) as error:
        validate_trial_records(write_records(root, [record]), report_root=root)
    assert secret not in str(error.value)


def test_result_credentials_and_unicode_escapes_rejected(trial):
    root, record = trial
    (root / "result.json").write_text('{"note": "\\u0073k-test0123456789"}', encoding="utf-8")
    with pytest.raises(TrialValidationError, match="credential"):
        validate_trial_records(write_records(root, [record]), report_root=root)


@pytest.mark.parametrize("change_id", [True, False])
def test_duplicate_attempt_or_id_rejected(trial, change_id):
    root, record = trial
    other = dict(record)
    other["record_id" if change_id else "attempt_order"] = "fixture-r2" if change_id else 2
    with pytest.raises(TrialValidationError, match="duplicate"):
        validate_trial_records(write_records(root, [record, other]), report_root=root)


def test_empty_and_malformed_input_rejected(tmp_path):
    path = write_records(tmp_path, [])
    with pytest.raises(TrialValidationError, match="incomplete"):
        validate_trial_records(path, report_root=tmp_path)
    path.write_text('{"query": "private-query", broken}', encoding="utf-8")
    with pytest.raises(TrialValidationError) as error:
        validate_trial_records(path, report_root=tmp_path)
    assert "private-query" not in str(error.value)


def test_cli_rejects_unignored_input(trial, monkeypatch, capsys):
    from types import SimpleNamespace
    from elden_rag.evaluation.trial_records import main

    root, record = trial
    path = write_records(root, [record])
    monkeypatch.setattr("sys.argv", ["trial_records", str(path), "--report-root", str(root)])
    monkeypatch.setattr("subprocess.run", lambda *a, **k: SimpleNamespace(returncode=1))
    assert main() == 1
    assert "Git-ignored" in capsys.readouterr().out


@pytest.mark.parametrize("result_ignored", [True, False])
def test_cli_checks_result_ignored_and_prints_only_summary(trial, monkeypatch, capsys, result_ignored):
    from types import SimpleNamespace
    from elden_rag.evaluation.trial_records import main

    root, record = trial
    path = write_records(root, [record])
    monkeypatch.setattr("sys.argv", ["trial_records", str(path), "--report-root", str(root)])
    calls = []

    def check_ignore(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0 if len(calls) < 3 or result_ignored else 1)

    monkeypatch.setattr("subprocess.run", check_ignore)
    assert main() == (0 if result_ignored else 1)
    output = capsys.readouterr().out
    assert record["query"] not in output
    assert str(root) not in output
    assert ("VALID: 1 records" if result_ignored else "result files must be Git-ignored") in output

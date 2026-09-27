"""Read-only validation of manually recorded P10 trials; never collect queries."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}$")]
SHA256 = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
_CREDENTIAL = re.compile(
    r"sk-[a-zA-Z0-9_-]{8,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
    r"|(?:authorization|proxy-authorization|cookie|set-cookie)\s*[\"']?\s*[:=]"
    r"|\b(?:bearer|basic)\s+[a-zA-Z0-9+/=_-]{8,}"
    r"|(?:api[_-]?key|access[_-]?token|refresh[_-]?token|password|secret)\s*[\"']?\s*[:=]"
    r"|(?:密钥|密码|令牌)\s*[:：=]",
    re.IGNORECASE,
)


class TrialRecord(BaseModel):
    """IF-001 v1, with explicit local version provenance and human outcome."""

    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    record_id: Identifier
    session_id: Identifier
    problem_group: Identifier
    source_kind: Literal["self_trial", "participant_trial"]
    prompt_mode: Literal["spontaneous", "task_guided"]
    occurred_on: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    query: Text
    task_goal: Text
    observed_outcome: Literal["solved", "partly_solved", "not_solved", "uncertain"]
    outcome_notes: Text
    attempt_order: Annotated[int, Field(ge=1)]
    code_revision: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{40}$")]
    build_id: Text
    profile: Literal["local-full", "public-demo"]
    config_sha256: dict[Text, SHA256]
    result_refs: Annotated[list[Text], Field(min_length=1)]


class TrialValidationError(ValueError):
    """A safe diagnostic which deliberately excludes user content and paths."""


def _check_sensitive(value: object) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _check_sensitive(f"{key}:")
            _check_sensitive(item)
    elif isinstance(value, list):
        for item in value:
            _check_sensitive(item)
    elif isinstance(value, str) and _CREDENTIAL.search(value):
        raise TrialValidationError("possible credential; remove it before validation")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        raise TrialValidationError("input must be a readable UTF-8 file") from None


def _result_file(root: Path, reference: str) -> Path:
    windows = PureWindowsPath(reference)
    relative = Path(reference.replace("\\", "/"))
    if windows.drive or windows.root or relative.is_absolute() or ":" in reference:
        raise TrialValidationError("result reference must be relative to report root")
    try:
        target = (root / relative).resolve(strict=True)
    except (OSError, RuntimeError):
        raise TrialValidationError("result reference does not resolve") from None
    if not target.is_relative_to(root) or not target.is_file():
        raise TrialValidationError("result reference is outside report root or not a file")
    if target.suffix.lower() not in {".json", ".txt", ".md"}:
        raise TrialValidationError("result must be UTF-8 JSON, TXT or Markdown")
    return target


def validate_trial_records(path: Path, *, report_root: Path) -> list[TrialRecord]:
    """Validate without altering raw records or claiming that a trial is authentic."""
    root = report_root.resolve()
    if not path.resolve().is_relative_to(root):
        raise TrialValidationError("records must be inside report root")
    records: list[TrialRecord] = []
    ids: set[str] = set()
    attempts: set[tuple[str, str, int]] = set()
    for line_number, line in enumerate(_read_text(path).splitlines(), start=1):
        if not line.strip():
            continue
        try:
            _check_sensitive(line)
            raw = json.loads(line)
            _check_sensitive(raw)
            record = TrialRecord.model_validate(raw)
            date.fromisoformat(record.occurred_on)
            if not record.config_sha256:
                raise TrialValidationError("config fingerprints must not be empty")
            attempt = (record.session_id, record.problem_group, record.attempt_order)
            if record.record_id in ids or attempt in attempts:
                raise TrialValidationError("duplicate record or attempt")
            for reference in record.result_refs:
                content = _read_text(_result_file(root, reference))
                _check_sensitive(content)
                # Scan decoded strings too, including JSON Unicode escapes.
                if reference.lower().endswith(".json"):
                    _check_sensitive(json.loads(content))
            ids.add(record.record_id)
            attempts.add(attempt)
            records.append(record)
        except TrialValidationError as exc:
            raise TrialValidationError(f"line {line_number}: {exc}") from None
        except ValueError:
            raise TrialValidationError(f"line {line_number}: invalid JSON, fields or date") from None
    if not records:
        raise TrialValidationError("no actual records; trial input is incomplete")
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("--report-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        root = args.report_root.resolve()
        # This entry point is local-only; reject tracked or non-ignored assets.
        for path in (root / ".trial-ignore-probe", args.records.resolve()):
            check = subprocess.run(
                ["git", "check-ignore", "--quiet", "--", str(path)],
                capture_output=True, check=False,
            )
            if check.returncode != 0:
                raise TrialValidationError("report root and records must be Git-ignored")
        records = validate_trial_records(args.records, report_root=root)
        for record in records:
            for reference in record.result_refs:
                target = _result_file(root, reference)
                check = subprocess.run(
                    ["git", "check-ignore", "--quiet", "--", str(target)],
                    capture_output=True, check=False,
                )
                if check.returncode != 0:
                    raise TrialValidationError("result files must be Git-ignored")
    except (TrialValidationError, OSError) as exc:
        message = str(exc) if isinstance(exc, TrialValidationError) else "local validation unavailable"
        print(f"INVALID: {message}")
        return 1
    print(f"VALID: {len(records)} records; authenticity, permissions and expectations need human review")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ALLOWED_KINDS = {"condition_read", "state_write", "dialogue_ref", "unknown"}


@dataclass(frozen=True)
class ScriptEvidenceIssue:
    code: str
    operation_id: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "operation_id": self.operation_id,
            "message": self.message,
        }


@dataclass(frozen=True)
class ScriptEvidenceRecord:
    evidence_id: str
    operation_id: str
    operation_kind: str
    script_path: str
    script_sha256: str
    script_location: str
    internal_ref: str | None = None
    operator: str | None = None
    value: str | int | bool | None = None
    document_id: str | None = None
    user_fact: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "operation_id": self.operation_id,
            "operation_kind": self.operation_kind,
            "script_path": self.script_path,
            "script_sha256": self.script_sha256,
            "script_location": self.script_location,
            "internal_ref": self.internal_ref,
            "operator": self.operator,
            "value": self.value,
            "document_id": self.document_id,
            "user_fact": self.user_fact,
        }


@dataclass(frozen=True)
class ScriptEvidenceBuild:
    records: tuple[ScriptEvidenceRecord, ...]
    issues: tuple[ScriptEvidenceIssue, ...]
    document_count: int

    def as_dict(self) -> dict[str, Any]:
        counts = {kind: 0 for kind in sorted(_ALLOWED_KINDS)}
        for record in self.records:
            counts[record.operation_kind] = counts.get(record.operation_kind, 0) + 1
        return {
            "schema_version": 1,
            "records": [record.as_dict() for record in self.records],
            "record_counts": counts,
            "document_count": self.document_count,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def _digest(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _safe_script_path(value: object) -> str | None:
    if not isinstance(value, str) or not value or "\\" in value:
        return None
    path = Path(value)
    if path.is_absolute() or path.drive or ".." in path.parts:
        return None
    return path.as_posix()


def _load_dialogue_documents(path: Path) -> tuple[dict[str, str], tuple[ScriptEvidenceIssue, ...]]:
    by_record: dict[str, str] = {}
    ambiguous: set[str] = set()
    issues: list[ScriptEvidenceIssue] = []
    if not path.is_file():
        return by_record, (ScriptEvidenceIssue("dialogue_index_missing", "", "TalkMsg document index is unavailable"),)
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                issues.append(ScriptEvidenceIssue("dialogue_index_invalid", "", f"invalid JSON at line {line_number}"))
                continue
            source = record.get("source") if isinstance(record, dict) else None
            if not isinstance(source, dict) or source.get("table") != "TalkMsg.fmg":
                continue
            record_ids = source.get("record_ids")
            if not isinstance(record_ids, list) or len(record_ids) != 1:
                continue
            game_text_id = str(record_ids[0])
            document_id = record.get("id")
            if not isinstance(document_id, str) or not document_id:
                continue
            if game_text_id in ambiguous:
                continue
            previous = by_record.get(game_text_id)
            if previous is not None and previous != document_id:
                issues.append(ScriptEvidenceIssue("dialogue_id_ambiguous", "", f"TalkMsg ID {game_text_id} maps to multiple documents"))
                by_record.pop(game_text_id, None)
                ambiguous.add(game_text_id)
            elif game_text_id not in by_record:
                by_record[game_text_id] = document_id
    return by_record, tuple(issues)


def extract_script_evidence(
    operations: Iterable[Mapping[str, Any]],
    *,
    dialogue_documents: Mapping[str, str],
) -> ScriptEvidenceBuild:
    """Validate parser-neutral operations without assigning quest ownership.

    `script_path` is a logical relative path supplied by the local adapter. It
    is never resolved against or replaced with an absolute path here.
    """

    records: list[ScriptEvidenceRecord] = []
    issues: list[ScriptEvidenceIssue] = []
    state_values: dict[tuple[str, str, str], set[str]] = {}
    pending_states: list[tuple[Mapping[str, Any], str, str, str, str]] = []

    for index, operation in enumerate(operations):
        operation_id = str(operation.get("operation_id", f"operation-{index + 1}"))
        kind = operation.get("operation_kind")
        script_path = _safe_script_path(operation.get("script_path"))
        script_sha256 = operation.get("script_sha256")
        location = operation.get("script_location")
        if kind not in _ALLOWED_KINDS:
            issues.append(ScriptEvidenceIssue("unsupported_operation", operation_id, "operation kind is not supported"))
            continue
        if script_path is None:
            issues.append(ScriptEvidenceIssue("unsafe_script_path", operation_id, "script path must be relative"))
            continue
        if not isinstance(script_sha256, str) or not _SHA256_RE.fullmatch(script_sha256):
            issues.append(ScriptEvidenceIssue("invalid_script_hash", operation_id, "script SHA-256 is required"))
            continue
        if not isinstance(location, str) or not location:
            issues.append(ScriptEvidenceIssue("missing_script_location", operation_id, "script location is required"))
            continue

        internal_ref = operation.get("internal_ref")
        if internal_ref is not None and not isinstance(internal_ref, str):
            issues.append(ScriptEvidenceIssue("invalid_internal_ref", operation_id, "internal reference must be text"))
            continue
        operator = operation.get("operator")
        value = operation.get("value")
        document_id: str | None = None
        user_fact = kind != "unknown"

        if kind == "condition_read" and not internal_ref:
            issues.append(ScriptEvidenceIssue("condition_ref_missing", operation_id, "condition reads require an internal reference"))
            continue
        if kind == "state_write":
            if not internal_ref:
                issues.append(ScriptEvidenceIssue("state_ref_missing", operation_id, "state writes require an internal reference"))
                continue
            state_key = (script_path, location, internal_ref)
            value_key = json.dumps(value, ensure_ascii=False, sort_keys=True)
            state_values.setdefault(state_key, set()).add(value_key)
            pending_states.append((operation, operation_id, script_path, script_sha256, location))
            continue
        if kind == "dialogue_ref":
            message_id = operation.get("talk_msg_id")
            if not isinstance(message_id, str) or not message_id:
                issues.append(ScriptEvidenceIssue("dialogue_id_missing", operation_id, "dialogue references require an exact TalkMsg ID"))
                continue
            document_id = dialogue_documents.get(message_id)
            if document_id is None:
                issues.append(ScriptEvidenceIssue("dialogue_document_missing", operation_id, "exact TalkMsg ID is not in the document index"))
                continue

        payload = {
            "operation_id": operation_id,
            "operation_kind": kind,
            "script_path": script_path,
            "script_sha256": script_sha256,
            "script_location": location,
            "internal_ref": internal_ref,
            "operator": operator,
            "value": value,
            "document_id": document_id,
        }
        records.append(
            ScriptEvidenceRecord(
                evidence_id=f"er:script-evidence:{_digest(payload)[:24]}",
                operation_id=operation_id,
                operation_kind=kind,
                script_path=script_path,
                script_sha256=script_sha256,
                script_location=location,
                internal_ref=internal_ref,
                operator=operator if isinstance(operator, str) else None,
                value=value if isinstance(value, (str, int, bool)) or value is None else str(value),
                document_id=document_id,
                user_fact=user_fact,
            )
        )

    conflicting_keys = {key for key, values in state_values.items() if len(values) > 1}
    if conflicting_keys:
        for operation, operation_id, script_path, _script_sha256, location in pending_states:
            key = (script_path, location, str(operation.get("internal_ref")))
            if key in conflicting_keys:
                issues.append(
                    ScriptEvidenceIssue(
                        "conflicting_state_write",
                        operation_id,
                        "conflicting writes are isolated",
                    )
                )

    for operation, operation_id, script_path, script_sha256, location in pending_states:
        key = (script_path, location, str(operation.get("internal_ref")))
        if key in conflicting_keys:
            continue
        payload = {
            "operation_id": operation_id,
            "operation_kind": "state_write",
            "script_path": script_path,
            "script_sha256": script_sha256,
            "script_location": location,
            "internal_ref": operation.get("internal_ref"),
            "operator": operation.get("operator"),
            "value": operation.get("value"),
            "document_id": None,
        }
        records.append(
            ScriptEvidenceRecord(
                evidence_id=f"er:script-evidence:{_digest(payload)[:24]}",
                operation_id=operation_id,
                operation_kind="state_write",
                script_path=script_path,
                script_sha256=script_sha256,
                script_location=location,
                internal_ref=str(operation.get("internal_ref")),
                operator=operation.get("operator") if isinstance(operation.get("operator"), str) else None,
                value=operation.get("value") if isinstance(operation.get("value"), (str, int, bool)) or operation.get("value") is None else str(operation.get("value")),
                user_fact=True,
            )
        )

    records.sort(key=lambda item: (item.operation_id, item.evidence_id))
    issues.sort(key=lambda item: (item.code, item.operation_id, item.message))
    return ScriptEvidenceBuild(records=tuple(records), issues=tuple(issues), document_count=len(dialogue_documents))


def load_and_extract_script_evidence(
    operations_path: Path,
    *,
    dialogue_documents_path: Path,
) -> ScriptEvidenceBuild:
    operations: list[Mapping[str, Any]] = []
    with operations_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError("script operation JSONL entries must be objects")
                operations.append(value)
    dialogue_documents, index_issues = _load_dialogue_documents(dialogue_documents_path)
    build = extract_script_evidence(operations, dialogue_documents=dialogue_documents)
    return ScriptEvidenceBuild(
        records=build.records,
        issues=tuple(sorted((*index_issues, *build.issues), key=lambda item: (item.code, item.operation_id, item.message))),
        document_count=build.document_count,
    )

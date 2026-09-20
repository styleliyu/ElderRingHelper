from __future__ import annotations

from elden_rag.ingest.quest_script_evidence import extract_script_evidence


HASH = "a" * 64


def _operation(kind: str, operation_id: str, **extra: object) -> dict[str, object]:
    return {
        "operation_id": operation_id,
        "operation_kind": kind,
        "script_path": "map/m10/event.esd.xml",
        "script_sha256": HASH,
        "script_location": "event:100:instruction:3",
        **extra,
    }


def test_condition_and_state_write_keep_direction_and_trace() -> None:
    build = extract_script_evidence(
        [
            _operation("condition_read", "read-1", internal_ref="flag:100", operator="is_true"),
            _operation("state_write", "write-1", internal_ref="flag:101", operator="set", value=True),
        ],
        dialogue_documents={},
    )

    assert not build.issues
    assert [item.operation_kind for item in build.records] == ["condition_read", "state_write"]
    assert build.records[0].internal_ref == "flag:100"
    assert build.records[1].value is True
    assert all(item.script_sha256 == HASH for item in build.records)


def test_dialogue_requires_exact_indexed_talkmsg_id() -> None:
    build = extract_script_evidence(
        [
            _operation("dialogue_ref", "dialogue-ok", talk_msg_id="1000400000"),
            _operation("dialogue_ref", "dialogue-prefix-guess", talk_msg_id="1000400001"),
        ],
        dialogue_documents={"1000400000": "zhocn-dlc:DLC NPC对话:1000400000"},
    )

    assert [item.document_id for item in build.records] == ["zhocn-dlc:DLC NPC对话:1000400000"]
    assert any(item.code == "dialogue_document_missing" for item in build.issues)


def test_unknown_operation_is_retained_for_audit_but_not_user_fact() -> None:
    build = extract_script_evidence(
        [_operation("unknown", "unknown-1", internal_ref="opaque:7")],
        dialogue_documents={},
    )

    assert len(build.records) == 1
    assert build.records[0].user_fact is False


def test_conflicting_state_writes_are_isolated() -> None:
    first = _operation("state_write", "write-true", internal_ref="flag:9", value=True)
    second = _operation("state_write", "write-false", internal_ref="flag:9", value=False)
    build = extract_script_evidence([first, second], dialogue_documents={})

    assert not [record for record in build.records if record.operation_kind == "state_write"]
    assert sum(issue.code == "conflicting_state_write" for issue in build.issues) == 2


def test_unsafe_or_incomplete_operations_are_rejected() -> None:
    build = extract_script_evidence(
        [
            _operation("condition_read", "absolute", script_path="C:/secret/event.esd", internal_ref="flag:1"),
            _operation("condition_read", "no-hash", script_sha256="bad", internal_ref="flag:2"),
        ],
        dialogue_documents={},
    )

    assert not build.records
    assert {issue.code for issue in build.issues} == {"unsafe_script_path", "invalid_script_hash"}

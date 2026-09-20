from __future__ import annotations

from elden_rag.ingest.quest_script_attribution import (
    DialogueAttributionOverride,
    ScriptSpeakerBinding,
    attribute_dialogue_evidence,
)
from elden_rag.ingest.quest_script_evidence import extract_script_evidence


HASH = "b" * 64
STAGE_A = "er:quest:sample:stage:1"
STAGE_B = "er:quest:sample:stage:2"


def _dialogue(operation_id: str, message_id: str = "100") -> object:
    return {
        "operation_id": operation_id,
        "operation_kind": "dialogue_ref",
        "script_path": "map/m10/event.esd.xml",
        "script_sha256": HASH,
        "script_location": "event:1:instruction:2",
        "talk_msg_id": message_id,
    }


def _records(*operations: object):
    return extract_script_evidence(operations, dialogue_documents={"100": "doc:talk:100"}).records


def test_same_dialogue_can_be_explicitly_linked_to_two_stages() -> None:
    records = _records(_dialogue("d1"), _dialogue("d2"))
    build = attribute_dialogue_evidence(
        records,
        stage_by_evidence_id={records[0].evidence_id: STAGE_A, records[1].evidence_id: STAGE_B},
    )

    assert len(build.links) == 2
    assert {link.stage_id for link in build.links} == {STAGE_A, STAGE_B}
    assert all(link.speaker_attribution == "unknown" for link in build.links)


def test_script_speaker_requires_stable_evidence_binding() -> None:
    records = _records(_dialogue("d1"))
    build = attribute_dialogue_evidence(
        records,
        stage_by_evidence_id={records[0].evidence_id: STAGE_A},
        speaker_bindings=[ScriptSpeakerBinding(records[0].evidence_id, "er:npc:123", "game_script", "event:1")],
    )

    assert build.links[0].speaker_entity_id == "er:npc:123"
    assert build.links[0].speaker_attribution == "script"


def test_manual_review_override_is_bounded_and_reviewed() -> None:
    records = _records(_dialogue("d1"))
    build = attribute_dialogue_evidence(
        records,
        stage_by_evidence_id={},
        overrides=[DialogueAttributionOverride(records[0].evidence_id, STAGE_A, "er:npc:321", "reviewed_derivation", "review:sample", "人工核对脚本调用链")],
    )

    assert build.links[0].speaker_entity_id == "er:npc:321"
    assert build.links[0].speaker_attribution == "manual_review"


def test_guide_override_and_conflicting_speakers_are_rejected() -> None:
    records = _records(_dialogue("d1"), _dialogue("d2"))
    guide = attribute_dialogue_evidence(
        records[:1],
        stage_by_evidence_id={},
        overrides=[DialogueAttributionOverride(records[0].evidence_id, STAGE_A, "er:npc:321", "guide", "guide:1", "not a review")],
    )
    assert not guide.links
    assert any(issue.code == "manual_review_evidence_required" for issue in guide.issues)

    conflict = attribute_dialogue_evidence(
        records,
        stage_by_evidence_id={records[0].evidence_id: STAGE_A, records[1].evidence_id: STAGE_A},
        speaker_bindings=[
            ScriptSpeakerBinding(records[0].evidence_id, "er:npc:1", "game_script", "event:1"),
            ScriptSpeakerBinding(records[1].evidence_id, "er:npc:2", "game_script", "event:2"),
        ],
    )
    assert not conflict.links
    assert sum(issue.code == "conflicting_speaker" for issue in conflict.issues) == 2


def test_unmapped_dialogue_is_reported_without_guessing_stage() -> None:
    records = _records(_dialogue("d1"))
    build = attribute_dialogue_evidence(records, stage_by_evidence_id={})

    assert not build.links
    assert any(issue.code == "stage_unmapped" for issue in build.issues)

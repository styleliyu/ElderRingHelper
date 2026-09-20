from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .quest_script_evidence import ScriptEvidenceRecord


_STAGE_RE = re.compile(r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$")
_ENTITY_RE = re.compile(r"^er:[^:]+:.+$")


@dataclass(frozen=True)
class ScriptSpeakerBinding:
    evidence_id: str
    speaker_entity_id: str
    evidence_level: str
    source_ref: str


@dataclass(frozen=True)
class DialogueAttributionOverride:
    evidence_id: str
    stage_id: str
    speaker_entity_id: str | None
    evidence_level: str
    source_ref: str
    review_note: str


@dataclass(frozen=True)
class QuestDialogueAttribution:
    evidence_id: str
    stage_id: str
    document_id: str
    speaker_entity_id: str | None
    speaker_attribution: str
    evidence_level: str
    source_ref: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "stage_id": self.stage_id,
            "document_id": self.document_id,
            "speaker_entity_id": self.speaker_entity_id,
            "speaker_attribution": self.speaker_attribution,
            "evidence_level": self.evidence_level,
            "source_ref": self.source_ref,
        }


@dataclass(frozen=True)
class DialogueAttributionIssue:
    code: str
    evidence_id: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "evidence_id": self.evidence_id,
            "message": self.message,
        }


@dataclass(frozen=True)
class DialogueAttributionBuild:
    links: tuple[QuestDialogueAttribution, ...]
    issues: tuple[DialogueAttributionIssue, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "links": [link.as_dict() for link in self.links],
            "issues": [issue.as_dict() for issue in self.issues],
        }


def attribute_dialogue_evidence(
    records: Iterable[ScriptEvidenceRecord],
    *,
    stage_by_evidence_id: Mapping[str, str],
    speaker_bindings: Iterable[ScriptSpeakerBinding] = (),
    overrides: Iterable[DialogueAttributionOverride] = (),
) -> DialogueAttributionBuild:
    """Attach exact dialogue records to explicit stages without editing chunks."""

    issues: list[DialogueAttributionIssue] = []
    links: list[QuestDialogueAttribution] = []
    bindings = {item.evidence_id: item for item in speaker_bindings}
    manual = {item.evidence_id: item for item in overrides}
    invalid_overrides: set[str] = set()

    for evidence_id, binding in bindings.items():
        if not _ENTITY_RE.fullmatch(binding.speaker_entity_id):
            issues.append(DialogueAttributionIssue("invalid_speaker_entity", evidence_id, "speaker entity ID is invalid"))
        if binding.evidence_level != "game_script":
            issues.append(DialogueAttributionIssue("speaker_script_evidence_required", evidence_id, "automatic speaker bindings require game-script evidence"))
        if not binding.source_ref:
            issues.append(DialogueAttributionIssue("speaker_source_missing", evidence_id, "speaker binding requires a source reference"))

    for evidence_id, override in manual.items():
        if not _STAGE_RE.fullmatch(override.stage_id):
            issues.append(DialogueAttributionIssue("invalid_stage_id", evidence_id, "manual stage ID is invalid"))
            invalid_overrides.add(evidence_id)
        if override.speaker_entity_id is not None and not _ENTITY_RE.fullmatch(override.speaker_entity_id):
            issues.append(DialogueAttributionIssue("invalid_speaker_entity", evidence_id, "manual speaker entity ID is invalid"))
            invalid_overrides.add(evidence_id)
        if override.evidence_level != "reviewed_derivation":
            issues.append(DialogueAttributionIssue("manual_review_evidence_required", evidence_id, "manual speaker overrides require reviewed evidence"))
            invalid_overrides.add(evidence_id)
        if not override.source_ref or not override.review_note.strip():
            issues.append(DialogueAttributionIssue("manual_review_metadata_missing", evidence_id, "manual overrides require source and review note"))
            invalid_overrides.add(evidence_id)

    conflict_documents: dict[tuple[str, str], set[str | None]] = {}
    candidates: list[tuple[ScriptEvidenceRecord, str, str | None, str, str, str]] = []
    for record in records:
        if record.operation_kind != "dialogue_ref" or not record.document_id:
            continue
        override = manual.get(record.evidence_id)
        if record.evidence_id in invalid_overrides:
            continue
        stage_id = override.stage_id if override is not None else stage_by_evidence_id.get(record.evidence_id)
        if stage_id is None:
            issues.append(DialogueAttributionIssue("stage_unmapped", record.evidence_id, "dialogue has no explicit stage mapping"))
            continue
        if not _STAGE_RE.fullmatch(stage_id):
            issues.append(DialogueAttributionIssue("invalid_stage_id", record.evidence_id, "stage ID is invalid"))
            continue

        binding = bindings.get(record.evidence_id)
        if override is not None:
            speaker = override.speaker_entity_id
            attribution = "manual_review" if speaker is not None else "unknown"
            level = override.evidence_level
            source_ref = override.source_ref
        elif binding is not None and binding.evidence_level == "game_script" and _ENTITY_RE.fullmatch(binding.speaker_entity_id):
            speaker = binding.speaker_entity_id
            attribution = "script"
            level = binding.evidence_level
            source_ref = binding.source_ref
        else:
            speaker = None
            attribution = "unknown"
            level = "game_script"
            source_ref = record.script_path

        key = (stage_id, record.document_id)
        conflict_documents.setdefault(key, set()).add(speaker)
        candidates.append((record, stage_id, speaker, attribution, level, source_ref))

    conflicting_keys = {key for key, speakers in conflict_documents.items() if len(speakers) > 1}
    for record, stage_id, speaker, attribution, level, source_ref in candidates:
        if (stage_id, record.document_id) in conflicting_keys:
            issues.append(DialogueAttributionIssue("conflicting_speaker", record.evidence_id, "conflicting speakers are isolated"))
            continue
        links.append(
            QuestDialogueAttribution(
                evidence_id=record.evidence_id,
                stage_id=stage_id,
                document_id=str(record.document_id),
                speaker_entity_id=speaker,
                speaker_attribution=attribution,
                evidence_level=level,
                source_ref=source_ref,
            )
        )

    links.sort(key=lambda item: (item.stage_id, item.document_id, item.evidence_id))
    issues.sort(key=lambda item: (item.code, item.evidence_id, item.message))
    return DialogueAttributionBuild(links=tuple(links), issues=tuple(issues))

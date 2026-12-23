"""Validate optional local geography/biography sections before immutable builds."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from elden_rag.domain.entry_detail import (
    BiographySection,
    DatasetDiffSection,
    DialogueArchiveSection,
    GeographySection,
    MechanicSection,
    ReviewedDialogueSection,
    StartingClassSection,
)


def load_enrichments(path: Path, entities: set[str], *, stages: set[str] | None = None,
                     documents: dict[str, str] | None = None,
                     stage_owners: dict[str, set[str]] | None = None) -> tuple[list[tuple], dict]:
    raw = path.read_bytes()
    records = json.loads(raw)
    if not isinstance(records, list):
        raise ValueError("enrichment input must be a list")
    rows, seen = [], set()
    for record in records:
        if set(record) != {"entity_id", "section"}:
            raise ValueError("unexpected enrichment fields")
        entity_id = record["entity_id"]
        kind = record["section"].get("kind")
        model = {
            "geography": GeographySection,
            "biography": BiographySection,
            "reviewed_dialogue": ReviewedDialogueSection,
            "dialogue_archive": DialogueArchiveSection,
            "dataset_diff": DatasetDiffSection,
            "starting_class": StartingClassSection,
            "mechanic": MechanicSection,
        }.get(kind)
        if entity_id not in entities or model is None or (entity_id, kind) in seen:
            raise ValueError("unknown entity, invalid kind or duplicate enrichment")
        section = model.model_validate(record["section"])
        if isinstance(section, ReviewedDialogueSection):
            dialogue_ids = set()
            for entry in section.stages:
                dialogue = entry.dialogue
                if entry.stage_id not in (stages or set()) or not dialogue.speaker or dialogue.speaker.entity_id not in entities:
                    raise ValueError("unbound dialogue stage or speaker")
                if stage_owners is not None and entity_id not in stage_owners.get(entry.stage_id, set()):
                    raise ValueError("dialogue stage does not belong to this character")
                if dialogue.dialogue_link_id in dialogue_ids:
                    raise ValueError("duplicate reviewed dialogue ID")
                dialogue_ids.add(dialogue.dialogue_link_id)
                if not dialogue.lines or dialogue.document_id != dialogue.lines[0].document_id:
                    raise ValueError("dialogue anchor must be the first original line")
                if dialogue.speaker_attribution != "manual_review" or not dialogue.field_evidence:
                    raise ValueError("dialogue attribution needs explicit review evidence")
                for evidence in dialogue.field_evidence:
                    for source in evidence.source_refs:
                        if source.url and not source.url.startswith("https://"):
                            raise ValueError("source links must use HTTPS")
                for line in (*dialogue.lines, *(line for choice in dialogue.choices for line in choice.response)):
                    if (documents or {}).get(line.document_id) != line.text:
                        raise ValueError("reviewed dialogue text differs from bound original document")
            seen.add((entity_id, kind))
            rows.append((entity_id, kind, section.model_dump_json()))
            continue
        if section.data is None:
            raise ValueError("enrichment must contain data")
        for source in section.source_refs:
            if source.url and not source.url.startswith("https://"):
                raise ValueError("source links must use HTTPS")
        if isinstance(section, GeographySection):
            for link in section.data.links:
                if link.entity_id not in entities:
                    raise ValueError("geography contains an unknown entity link")
        if isinstance(section, BiographySection):
            for excerpt in section.data.excerpts:
                original = (documents or {}).get(excerpt.document_id)
                if original is None or excerpt.text not in original:
                    raise ValueError("biography excerpt is not part of the bound original document")
        if isinstance(section, DialogueArchiveSection):
            for choice in section.data.menu_options:
                if not choice.label_document_id or (documents or {}).get(choice.label_document_id) != choice.label:
                    raise ValueError("dialogue choice label differs from original menu text")
                if choice.guide_stage_id and choice.guide_stage_id not in (stages or set()):
                    raise ValueError("choice guide stage is not bound")
                if choice.evidence_status == "guide" and (not choice.guide_stage_id or not choice.field_evidence):
                    raise ValueError("choice effect requires bound guide evidence")
                for line in choice.response:
                    if (documents or {}).get(line.document_id) != line.text:
                        raise ValueError("choice response differs from bound original document")
            for dialogue in section.data.conversations:
                if dialogue.guide_stage_id:
                    if dialogue.guide_stage_id not in (stages or set()):
                        raise ValueError("dialogue scene stage is not bound")
                    if stage_owners is not None and entity_id not in stage_owners.get(dialogue.guide_stage_id, set()):
                        raise ValueError("dialogue scene belongs to another character's stage")
                if not dialogue.speaker or dialogue.speaker.entity_id != entity_id or not dialogue.field_evidence:
                    raise ValueError("dialogue archive needs bound speaker and evidence")
                if dialogue.speaker_attribution not in {"script", "manual_review"}:
                    raise ValueError("unreviewed speaker attribution")
                if not dialogue.lines or dialogue.document_id != dialogue.lines[0].document_id:
                    raise ValueError("dialogue anchor must be the first original line")
                for line in (*dialogue.lines, *(line for choice in dialogue.choices for line in choice.response)):
                    if (documents or {}).get(line.document_id) != line.text:
                        raise ValueError("dialogue archive differs from bound original document")
        seen.add((entity_id, kind))
        rows.append((entity_id, kind, section.model_dump_json()))
    return sorted(rows), {"sha256": hashlib.sha256(raw).hexdigest(), "records": len(rows),
                          "visibility": "local_only", "version": "entry-enrichment-v1"}

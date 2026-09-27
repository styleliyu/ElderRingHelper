"""Read-only validation and import boundary for the P3 quest projection.

The P3 JSONL files are deliberately consumed as an independent input to the
schema-v2 detail build.  They are not copied into ``data/p0`` and they never
become a source of raw dialogue or script identifiers at runtime.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from elden_rag.domain.p0 import (
    Entity,
    QuestDialogueLink,
    QuestStage,
    QuestTransition,
    Questline,
)
from elden_rag.domain.quest_text import mention_text, stage_evidence
from elden_rag.ingest.quest_mentions import QuestMentionRecord, entity_names, name_key


RecordT = TypeVar("RecordT", bound=BaseModel)

_JSONL_FILES: tuple[tuple[str, str, type[BaseModel]], ...] = (
    ("questlines", "questlines.jsonl", Questline),
    ("quest_stages", "quest_stages.jsonl", QuestStage),
    ("quest_transitions", "quest_transitions.jsonl", QuestTransition),
    ("quest_dialogue_links", "quest_dialogue_links.jsonl", QuestDialogueLink),
)
_OPTIONAL_AUDIT_FILES = (
    "quality_report.json",
    "quest_reward_acquisitions.jsonl",
    "quest_script_evidence.jsonl",
    "quest_evidence_issues.jsonl",
    "run-report.json",
)
_PUBLIC_RESTRICTION_MARKERS = (
    "不得重新分发",
    "仅限用户个人",
    "游戏专有",
    "proprietary",
    "private",
    "local-only",
    "local only",
)


class QuestDetailImportError(ValueError):
    """Raised when a P3 quest projection cannot be safely imported."""


@dataclass(frozen=True, slots=True)
class QuestDetailImport:
    """Validated quest records and a path-free input manifest."""

    enabled: bool
    questlines: tuple[Questline, ...] = ()
    quest_stages: tuple[QuestStage, ...] = ()
    quest_transitions: tuple[QuestTransition, ...] = ()
    quest_dialogue_links: tuple[QuestDialogueLink, ...] = ()
    quest_mentions: tuple[QuestMentionRecord, ...] = ()
    input_manifest: dict[str, Any] = field(default_factory=dict)
    source_artifacts: tuple[dict[str, Any], ...] = ()
    quality_report: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not self.input_manifest:
            object.__setattr__(self, "input_manifest", {"enabled": self.enabled})

    @property
    def counts(self) -> dict[str, int]:
        return {
            "questlines": len(self.questlines),
            "quest_stages": len(self.quest_stages),
            "quest_transitions": len(self.quest_transitions),
            "quest_dialogue_links": len(self.quest_dialogue_links),
            "quest_mentions": len(self.quest_mentions),
        }

    @property
    def all_records(self) -> tuple[BaseModel, ...]:
        return (
            *self.questlines,
            *self.quest_stages,
            *self.quest_transitions,
            *self.quest_dialogue_links,
        )


class QuestDetailImporter:
    """Load one fixed P3 output directory without reading local game assets."""

    def __init__(self, root: Path | str | None, *, required: bool = True) -> None:
        self.root = Path(root).resolve() if root is not None else None
        self.required = required

    def load(
        self,
        *,
        entities: Iterable[Entity],
        document_ids: Iterable[str],
    ) -> QuestDetailImport:
        if self.root is None:
            return QuestDetailImport(
                enabled=False,
                input_manifest={"enabled": False, "counts": {key: 0 for key in self._count_keys}},
            )
        if not self.root.is_dir():
            if not self.required:
                return QuestDetailImport(
                    enabled=False,
                    input_manifest={"enabled": False, "counts": {key: 0 for key in self._count_keys}},
                )
            raise QuestDetailImportError(f"quest projection directory does not exist: {self.root}")

        loaded: dict[str, tuple[BaseModel, ...]] = {}
        entities = tuple(entities)
        file_descriptors: dict[str, dict[str, Any]] = {}
        for role, filename, model in _JSONL_FILES:
            path = self.root / filename
            if not path.is_file():
                raise QuestDetailImportError(f"quest projection is missing {filename}")
            records = self._read_jsonl(path, model)
            loaded[role] = records
            file_descriptors[filename] = self._file_descriptor(path, len(records))

        mentions_path = self.root / "quest_mentions.jsonl"
        mentions = self._read_jsonl(mentions_path, QuestMentionRecord) if mentions_path.is_file() else ()
        if mentions_path.is_file():
            file_descriptors[mentions_path.name] = self._file_descriptor(mentions_path, len(mentions))

        quality_report = self._read_quality_report(file_descriptors)
        for filename in _OPTIONAL_AUDIT_FILES:
            if filename == "quality_report.json" or filename in file_descriptors:
                continue
            path = self.root / filename
            if path.is_file():
                file_descriptors[filename] = self._file_descriptor(
                    path,
                    self._line_count(path) if path.suffix == ".jsonl" else None,
                )

        for descriptor in file_descriptors.values():
            descriptor.pop("_path", None)

        questlines = tuple(sorted(loaded["questlines"], key=lambda value: value.quest_id))
        stages = tuple(
            sorted(
                loaded["quest_stages"],
                key=lambda value: (value.quest_id, value.display_order, value.stage_id),
            )
        )
        transitions = tuple(
            sorted(loaded["quest_transitions"], key=lambda value: value.transition_id)
        )
        dialogue_links = tuple(
            sorted(loaded["quest_dialogue_links"], key=lambda value: value.dialogue_link_id)
        )
        self._validate(
            questlines=questlines,
            stages=stages,
            transitions=transitions,
            dialogue_links=dialogue_links,
            entities=tuple(entities),
            document_ids=frozenset(str(value) for value in document_ids),
        )
        self._validate_mentions(mentions, stages, entities)

        counts = {
            "questlines": len(questlines),
            "quest_stages": len(stages),
            "quest_transitions": len(transitions),
            "quest_dialogue_links": len(dialogue_links),
            "quest_mentions": len(mentions),
        }
        manifest: dict[str, Any] = {
            "enabled": True,
            "schema_version": 1,
            "files": dict(sorted(file_descriptors.items())),
            "counts": counts,
        }
        if quality_report is not None:
            fingerprint = quality_report.get("build_fingerprint")
            if isinstance(fingerprint, str) and fingerprint:
                manifest["build_fingerprint"] = fingerprint
            manifest["quality_report_schema_version"] = quality_report.get("schema_version")

        return QuestDetailImport(
            enabled=True,
            questlines=questlines,  # type: ignore[arg-type]
            quest_stages=stages,  # type: ignore[arg-type]
            quest_transitions=transitions,  # type: ignore[arg-type]
            quest_dialogue_links=dialogue_links,  # type: ignore[arg-type]
            quest_mentions=tuple(sorted(mentions, key=lambda item: (item.stage_id, item.field_path, item.start))),
            input_manifest=manifest,
            source_artifacts=tuple(
                {"path": f"quest/{filename}", **descriptor}
                for filename, descriptor in sorted(file_descriptors.items())
            ),
            quality_report=quality_report,
        )

    _count_keys = (
        "questlines",
        "quest_stages",
        "quest_transitions",
        "quest_dialogue_links",
        "quest_mentions",
    )

    @staticmethod
    def _read_jsonl(path: Path, model: type[RecordT]) -> tuple[RecordT, ...]:
        records: list[RecordT] = []
        try:
            with path.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if not line.strip():
                        continue
                    try:
                        records.append(model.model_validate_json(line))
                    except ValueError as exc:
                        raise QuestDetailImportError(
                            f"invalid {path.name}:{line_number}: {exc}"
                        ) from exc
        except (OSError, UnicodeError) as exc:
            raise QuestDetailImportError(f"cannot read quest projection {path.name}: {exc}") from exc
        return tuple(records)

    def _read_quality_report(
        self,
        file_descriptors: dict[str, dict[str, Any]],
    ) -> dict[str, Any] | None:
        if self.root is None:
            return None
        path = self.root / "quality_report.json"
        if not path.is_file():
            return None
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise QuestDetailImportError(f"invalid quality_report.json: {exc}") from exc
        if not isinstance(value, dict) or value.get("schema_version") != 1:
            raise QuestDetailImportError("quest quality_report.json must use schema_version=1")
        file_descriptors["quality_report.json"] = self._file_descriptor(path, None)
        return value

    @staticmethod
    def _file_descriptor(path: Path, records: int | None) -> dict[str, Any]:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        value: dict[str, Any] = {
            "sha256": digest,
            "size_bytes": path.stat().st_size,
        }
        if records is not None:
            value["records"] = records
        # The private path is used only while loading quality_report.json and
        # is removed before the descriptor becomes part of a build manifest.
        value["_path"] = str(path)
        return value

    @staticmethod
    def _line_count(path: Path) -> int:
        try:
            with path.open("r", encoding="utf-8") as handle:
                return sum(1 for line in handle if line.strip())
        except (OSError, UnicodeError) as exc:
            raise QuestDetailImportError(f"cannot count {path.name}: {exc}") from exc

    @staticmethod
    def _require_unique(role: str, values: Iterable[str]) -> None:
        seen: set[str] = set()
        duplicates: set[str] = set()
        for value in values:
            if value in seen:
                duplicates.add(value)
            seen.add(value)
        if duplicates:
            raise QuestDetailImportError(
                f"duplicate {role} IDs: {', '.join(sorted(duplicates)[:5])}"
            )

    @staticmethod
    def _validate_mentions(
        mentions: tuple[QuestMentionRecord, ...],
        stages: tuple[QuestStage, ...],
        entities: tuple[Entity, ...],
    ) -> None:
        if not mentions:
            return
        stage_by_id = {stage.stage_id: stage.model_dump(mode="json") for stage in stages}
        entity_by_id = {entity.entity_id: entity for entity in entities}
        names: dict[str, set[str]] = {}
        for entity in entities:
            for name in entity_names(entity.model_dump(mode="json")):
                names.setdefault(name_key(name), set()).add(entity.entity_id)
        ends: dict[tuple[str, str], int] = {}
        for mention in sorted(mentions, key=lambda item: (item.stage_id, item.field_path, item.start)):
            stage = stage_by_id.get(mention.stage_id)
            text = mention_text(stage or {}, mention.field_path)
            if text is None or text[mention.start:mention.end] != mention.label:
                raise QuestDetailImportError("mention span does not match original field")
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != mention.text_sha256:
                raise QuestDetailImportError("mention text fingerprint changed")
            key = (mention.stage_id, mention.field_path)
            if mention.start < ends.get(key, 0):
                raise QuestDetailImportError("overlapping or duplicate quest mentions")
            ends[key] = mention.end
            evidence = stage_evidence(stage)
            if not mention.evidence_ids or any(value not in evidence for value in mention.evidence_ids):
                raise QuestDetailImportError("mention requires known, sourced stage evidence")
            parts = mention.field_path.split(".")
            owner = stage if len(parts) == 1 else stage[parts[0]][int(parts[1])]
            text_evidence = {item["evidence_id"] for item in owner["field_evidence"] if item["field_path"] == parts[-1]}
            if not text_evidence.intersection(mention.evidence_ids):
                raise QuestDetailImportError("mention must cite its original text field")
            if mention.mapping_status == "mapped":
                entity = entity_by_id.get(mention.entity_id)
                if entity is None or entity.entity_type not in {"character", "boss", "creature", "location", "weapon", "armor", "item", "consumable", "material", "talisman", "spirit_ash", "sorcery", "incantation", "ash_of_war", "ammo", "shield"}:
                    raise QuestDetailImportError("mention target is not an accessible quest entity")
                if names.get(name_key(mention.label)) != {mention.entity_id}:
                    raise QuestDetailImportError("mention target name is not unique in the entity catalog")

    @classmethod
    def _validate(
        cls,
        *,
        questlines: tuple[Questline, ...],
        stages: tuple[QuestStage, ...],
        transitions: tuple[QuestTransition, ...],
        dialogue_links: tuple[QuestDialogueLink, ...],
        entities: tuple[Entity, ...],
        document_ids: frozenset[str],
    ) -> None:
        cls._require_unique("questline", (item.quest_id for item in questlines))
        cls._require_unique("stage", (item.stage_id for item in stages))
        cls._require_unique("transition", (item.transition_id for item in transitions))
        cls._require_unique("dialogue link", (item.dialogue_link_id for item in dialogue_links))
        entity_by_id = {item.entity_id: item for item in entities}
        quest_ids = {item.quest_id for item in questlines}
        stage_by_id = {item.stage_id: item for item in stages}
        stage_conditions = {
            item.stage_id: {condition.condition_id for condition in item.conditions}
            for item in stages
        }
        for quest in questlines:
            for entity_id in quest.character_entity_ids:
                entity = entity_by_id.get(entity_id)
                if entity is None:
                    raise QuestDetailImportError(f"questline {quest.quest_id} references missing character {entity_id}")
                if entity.entity_type not in {"character", "boss"}:
                    raise QuestDetailImportError(f"questline {quest.quest_id} references non-character {entity_id}")
        seen_orders: set[tuple[str, int]] = set()
        for stage in stages:
            if stage.quest_id not in quest_ids:
                raise QuestDetailImportError(f"stage {stage.stage_id} references missing quest {stage.quest_id}")
            order_key = (stage.quest_id, stage.display_order)
            if order_key in seen_orders:
                raise QuestDetailImportError(f"duplicate stage display order: {stage.quest_id}:{stage.display_order}")
            seen_orders.add(order_key)
            for entity_id in stage.location_entity_ids:
                entity = entity_by_id.get(entity_id)
                if entity is None or entity.entity_type != "location":
                    raise QuestDetailImportError(f"stage {stage.stage_id} references invalid location {entity_id}")
            for reward in stage.rewards:
                if reward.entity_id is not None and reward.entity_id not in entity_by_id:
                    raise QuestDetailImportError(f"stage {stage.stage_id} references missing reward {reward.entity_id}")
        for transition in transitions:
            if transition.quest_id not in quest_ids:
                raise QuestDetailImportError(f"transition {transition.transition_id} references missing quest")
            for stage_id in (transition.from_stage_id, transition.to_stage_id):
                if stage_id is None:
                    continue
                stage = stage_by_id.get(stage_id)
                if stage is None or stage.quest_id != transition.quest_id:
                    raise QuestDetailImportError(f"transition {transition.transition_id} has invalid endpoint {stage_id}")
            if any(condition_id not in stage_conditions.get(transition.from_stage_id, set()) for condition_id in transition.condition_ids):
                raise QuestDetailImportError(f"transition {transition.transition_id} has a dangling condition")
        for link in dialogue_links:
            stage = stage_by_id.get(link.stage_id)
            if stage is None:
                raise QuestDetailImportError(f"dialogue link {link.dialogue_link_id} references missing stage")
            if link.document_id not in document_ids:
                raise QuestDetailImportError(f"dialogue link {link.dialogue_link_id} references missing document")
            if link.speaker_entity_id is not None:
                speaker = entity_by_id.get(link.speaker_entity_id)
                if speaker is None or speaker.entity_type not in {"character", "boss"}:
                    raise QuestDetailImportError(f"dialogue link {link.dialogue_link_id} has invalid speaker")
        for record in (*questlines, *stages, *transitions, *dialogue_links):
            evidence = list(record.field_evidence)
            if isinstance(record, QuestStage):
                evidence.extend(
                    item
                    for nested in (*record.conditions, *record.state_changes, *record.rewards)
                    for item in nested.field_evidence
                )
            if any(source.kind != "fact" for item in evidence for source in item.source_refs):
                raise QuestDetailImportError("quest detail projection cannot import opinion sources")


def quest_record_visibility(record: BaseModel) -> str:
    """Return the release boundary for one validated quest record."""

    sources: list[Any] = []
    top_sources = getattr(record, "source_refs", ())
    sources.extend(top_sources)
    if isinstance(record, QuestStage):
        sources.extend(
            source
            for nested in (*record.conditions, *record.state_changes, *record.rewards)
            for evidence in nested.field_evidence
            for source in evidence.source_refs
        )
    for source in sources:
        text = " ".join(
            str(value or "").casefold()
            for value in (source.license, source.usage_restrictions, source.source_id)
        )
        if any(marker.casefold() in text for marker in _PUBLIC_RESTRICTION_MARKERS):
            return "local_only"
    return "public_only"


__all__ = [
    "QuestDetailImport",
    "QuestDetailImportError",
    "QuestDetailImporter",
    "quest_record_visibility",
]

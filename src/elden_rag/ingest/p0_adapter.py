"""Strict, streaming and read-only adapter for the P0 JSONL snapshot."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar, cast

from pydantic import BaseModel, ValidationError

from elden_rag.domain.p0 import (
    Acquisition,
    CharacterRelationship,
    CreatureDropRelation,
    Entity,
    NumericStat,
    TextDocument,
    ThemeTag,
    SkillReferenceValue,
    WeaponSkillBinding,
)
from elden_rag.ingest.manifest import (
    ImportReport,
    InputManifest,
    RejectedRecord,
    build_manifest,
)


RecordT = TypeVar("RecordT", bound=BaseModel)


@dataclass(frozen=True, slots=True)
class P0Snapshot:
    entities: tuple[Entity, ...]
    numeric_stats: tuple[NumericStat, ...]
    acquisitions: tuple[Acquisition, ...]
    theme_tags: tuple[ThemeTag, ...]
    relationships: tuple[CharacterRelationship, ...]
    weapon_skill_bindings: tuple[WeaponSkillBinding, ...]
    skill_reference_values: tuple[SkillReferenceValue, ...]
    creature_drop_relations: tuple[CreatureDropRelation, ...]
    documents: tuple[TextDocument, ...]
    report: ImportReport


class ImportValidationError(ValueError):
    def __init__(self, report: ImportReport) -> None:
        self.report = report
        first = report.rejected[0] if report.rejected else None
        detail = f"{first.role}:{first.line} {first.code}: {first.message}" if first else "unknown"
        super().__init__(f"P0 import rejected: {detail}")


class P0Adapter:
    _OPTIONAL_ROLES = frozenset(
        {"weapon_skill_bindings", "skill_reference_values", "creature_drop_relations"}
    )
    _JSONL_MODELS: tuple[tuple[str, str, type[BaseModel]], ...] = (
        ("entities", "entities.jsonl", Entity),
        ("numeric_stats", "pve_stats.jsonl", NumericStat),
        ("acquisitions", "acquisitions.jsonl", Acquisition),
        ("theme_tags", "theme_tags.jsonl", ThemeTag),
        ("relationships", "character_relationships.jsonl", CharacterRelationship),
        ("weapon_skill_bindings", "weapon_skill_relations.jsonl", WeaponSkillBinding),
        ("skill_reference_values", "skill_reference_values.jsonl", SkillReferenceValue),
        ("creature_drop_relations", "creature_drop_relations.jsonl", CreatureDropRelation),
    )

    def __init__(
        self,
        *,
        p0_root: Path,
        documents_path: Path,
        schema_path: Path,
        include_pvp: bool = False,
    ) -> None:
        self.p0_root = p0_root.resolve()
        self.documents_path = documents_path.resolve()
        self.schema_path = schema_path.resolve()
        self.include_pvp = include_pvp

    def load(self) -> P0Snapshot:
        paths = self._input_paths()
        self._require_inputs(paths)
        before = build_manifest(paths, base=self.p0_root.parent.parent)
        rejected: list[RejectedRecord] = []
        loaded: dict[str, tuple[BaseModel, ...]] = {}

        self._validate_schema_document(rejected)
        for role, filename, model in self._JSONL_MODELS:
            path = self.p0_root / filename
            loaded[role] = (
                tuple(self._read_jsonl(role, path, model, rejected))
                if path.is_file()
                else ()
            )
        loaded["documents"] = tuple(
            self._read_jsonl("documents", self.documents_path, TextDocument, rejected)
        )
        self._reject_opinions(rejected)

        entities = cast(tuple[Entity, ...], loaded["entities"])
        numeric_stats = cast(tuple[NumericStat, ...], loaded["numeric_stats"])
        acquisitions = cast(tuple[Acquisition, ...], loaded["acquisitions"])
        theme_tags = cast(tuple[ThemeTag, ...], loaded["theme_tags"])
        relationships = cast(tuple[CharacterRelationship, ...], loaded["relationships"])
        weapon_skill_bindings = cast(
            tuple[WeaponSkillBinding, ...], loaded["weapon_skill_bindings"]
        )
        skill_reference_values = cast(
            tuple[SkillReferenceValue, ...], loaded["skill_reference_values"]
        )
        creature_drop_relations = cast(
            tuple[CreatureDropRelation, ...], loaded["creature_drop_relations"]
        )
        documents = cast(tuple[TextDocument, ...], loaded["documents"])
        counts = {
            role: len(records)
            for role, records in loaded.items()
            if role not in self._OPTIONAL_ROLES or role in paths
        }
        counts["reviews"] = 0
        if not rejected:
            self._validate_links(
                entities,
                numeric_stats,
                acquisitions,
                theme_tags,
                relationships,
                weapon_skill_bindings,
                skill_reference_values,
                creature_drop_relations,
                documents,
                rejected,
            )
        self._validate_declared_counts(counts, rejected)

        gaps = self._load_declared_gaps(rejected)
        after = build_manifest(paths, base=self.p0_root.parent.parent)
        if before != after:
            rejected.append(
                RejectedRecord(
                    role="inputs",
                    line=0,
                    code="input_mutated",
                    message="an input hash, size, or mtime changed during import",
                )
            )
        report = ImportReport(
            status="rejected" if rejected else "accepted",
            counts=counts,
            gaps=gaps,
            rejected=tuple(rejected),
            input_manifest=before,
        )
        if rejected:
            raise ImportValidationError(report)
        return P0Snapshot(
            entities=entities,
            numeric_stats=numeric_stats,
            acquisitions=acquisitions,
            theme_tags=theme_tags,
            relationships=relationships,
            weapon_skill_bindings=weapon_skill_bindings,
            skill_reference_values=skill_reference_values,
            creature_drop_relations=creature_drop_relations,
            documents=documents,
            report=report,
        )

    def _input_paths(self) -> dict[str, Path]:
        paths = {role: self.p0_root / filename for role, filename, _ in self._JSONL_MODELS}
        paths.update(
            {
                "reviews": self.p0_root / "reviews.jsonl",
                "quality_report": self.p0_root / "quality_report.json",
                "documents": self.documents_path,
                "p0_schema": self.schema_path,
            }
        )
        return {
            role: path
            for role, path in paths.items()
            if role not in self._OPTIONAL_ROLES or path.is_file()
        }

    @staticmethod
    def _require_inputs(paths: dict[str, Path]) -> None:
        missing = [
            f"{role}={path}"
            for role, path in paths.items()
            if role not in P0Adapter._OPTIONAL_ROLES and not path.is_file()
        ]
        if missing:
            raise FileNotFoundError("missing P0 inputs: " + ", ".join(missing))

    def _validate_schema_document(self, rejected: list[RejectedRecord]) -> None:
        try:
            schema = json.loads(self.schema_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            rejected.append(RejectedRecord(role="p0_schema", line=0, code="invalid_schema", message=str(exc)))
            return
        relationship_version = schema.get("$defs", {}).get("character_relationship", {}).get("properties", {}).get("schema_version", {}).get("const")
        if relationship_version != 1:
            rejected.append(RejectedRecord(role="p0_schema", line=0, code="unsupported_schema", message="expected P0 schema version 1"))

    @staticmethod
    def _read_jsonl(
        role: str,
        path: Path,
        model: type[RecordT],
        rejected: list[RejectedRecord],
    ) -> Iterator[RecordT]:
        try:
            with path.open("r", encoding="utf-8") as handle:
                for line_number, line in enumerate(handle, 1):
                    if not line.strip():
                        continue
                    try:
                        yield model.model_validate_json(line)
                    except (ValidationError, ValueError) as exc:
                        rejected.append(RejectedRecord(role=role, line=line_number, code="invalid_record", message=str(exc)))
                        return
        except UnicodeError as exc:
            rejected.append(RejectedRecord(role=role, line=0, code="invalid_utf8", message=str(exc)))

    def _reject_opinions(self, rejected: list[RejectedRecord]) -> None:
        with (self.p0_root / "reviews.jsonl").open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if line.strip():
                    rejected.append(RejectedRecord(role="reviews", line=line_number, code="opinion_not_imported", message="P1 fact import requires reviews.jsonl to be empty"))
                    return

    def _validate_links(
        self,
        entities: tuple[BaseModel, ...],
        numeric_stats: tuple[BaseModel, ...],
        acquisitions: tuple[BaseModel, ...],
        theme_tags: tuple[BaseModel, ...],
        relationships: tuple[BaseModel, ...],
        weapon_skill_bindings: tuple[BaseModel, ...],
        skill_reference_values: tuple[BaseModel, ...],
        creature_drop_relations: tuple[BaseModel, ...],
        documents: tuple[BaseModel, ...],
        rejected: list[RejectedRecord],
    ) -> None:
        typed_entities = {entity.entity_id: entity for entity in entities}
        self._require_unique("entities", [entity.entity_id for entity in entities], rejected)
        self._require_unique("documents", [document.id for document in documents], rejected)
        self._require_unique("acquisitions", [record.acquisition_id for record in acquisitions], rejected)
        self._require_unique("theme_tags", [record.tag_id for record in theme_tags], rejected)
        self._require_unique("relationships", [record.relationship_id for record in relationships], rejected)
        self._require_unique(
            "weapon_skill_bindings",
            [record.relation_id for record in weapon_skill_bindings],
            rejected,
        )
        self._require_unique(
            "skill_reference_values",
            [record.reference_id for record in skill_reference_values],
            rejected,
        )
        self._require_unique(
            "creature_drop_relations",
            [record.relation_id for record in creature_drop_relations],
            rejected,
        )
        documents_by_id = {document.id: document for document in documents}
        document_ids = set(documents_by_id)

        for role, records in (("numeric_stats", numeric_stats), ("acquisitions", acquisitions), ("theme_tags", theme_tags)):
            for index, record in enumerate(records, 1):
                if record.entity_id not in typed_entities:
                    rejected.append(RejectedRecord(role=role, line=index, code="dangling_entity", message=record.entity_id))
                if any(ref.kind != "fact" for ref in record.source_refs):
                    rejected.append(RejectedRecord(role=role, line=index, code="opinion_in_fact_layer", message=record.entity_id))
        for index, entity in enumerate(entities, 1):
            if any(ref.kind != "fact" for ref in entity.source_refs):
                rejected.append(RejectedRecord(role="entities", line=index, code="opinion_in_fact_layer", message=entity.entity_id))
            for document_id in entity.evidence_document_ids:
                if document_id not in document_ids:
                    rejected.append(RejectedRecord(role="entities", line=index, code="dangling_source", message=document_id))
        if not self.include_pvp:
            for index, stat in enumerate(numeric_stats, 1):
                if stat.context == "pvp":
                    rejected.append(RejectedRecord(role="numeric_stats", line=index, code="pvp_requires_opt_in", message=stat.entity_id))
        for index, relationship in enumerate(relationships, 1):
            endpoint_ids = (relationship.source_entity_id, relationship.target_entity_id)
            for entity_id in endpoint_ids:
                entity = typed_entities.get(entity_id)
                if entity is None:
                    rejected.append(RejectedRecord(role="relationships", line=index, code="dangling_entity", message=entity_id))
                elif entity.entity_type not in {"character", "boss"}:
                    rejected.append(RejectedRecord(role="relationships", line=index, code="invalid_relationship_endpoint", message=entity_id))
            top_sources = {ref.source_id for ref in relationship.source_refs}
            if any(ref.kind != "fact" for ref in relationship.source_refs):
                rejected.append(RejectedRecord(role="relationships", line=index, code="opinion_in_fact_layer", message=relationship.relationship_id))
            for evidence in relationship.evidence:
                if evidence.document_id not in document_ids:
                    rejected.append(RejectedRecord(role="relationships", line=index, code="dangling_source", message=evidence.document_id))
                elif evidence.quote not in documents_by_id[evidence.document_id].text:
                    rejected.append(RejectedRecord(role="relationships", line=index, code="quote_not_in_source", message=evidence.document_id))
                if evidence.source_ref.kind != "fact" or evidence.source_ref.source_id not in top_sources:
                    rejected.append(RejectedRecord(role="relationships", line=index, code="unbound_relationship_source", message=evidence.source_ref.source_id))
        for role, records, endpoint_fields in (
            (
                "weapon_skill_bindings",
                weapon_skill_bindings,
                ("weapon_entity_id", "skill_entity_id"),
            ),
            (
                "skill_reference_values",
                skill_reference_values,
                ("skill_entity_id", "weapon_entity_id"),
            ),
            (
                "creature_drop_relations",
                creature_drop_relations,
                ("creature_entity_id", "item_entity_id"),
            ),
        ):
            for index, record in enumerate(records, 1):
                for field in endpoint_fields:
                    entity_id = getattr(record, field)
                    if entity_id is not None and entity_id not in typed_entities:
                        rejected.append(
                            RejectedRecord(
                                role=role,
                                line=index,
                                code="dangling_entity",
                                message=entity_id,
                            )
                        )
                if role == "creature_drop_relations" and any(
                    ref.kind != "fact" for ref in record.source_refs
                ):
                    rejected.append(
                        RejectedRecord(
                            role=role,
                            line=index,
                            code="opinion_in_fact_layer",
                            message=record.relation_id,
                        )
                    )

    @staticmethod
    def _require_unique(role: str, values: list[str], rejected: list[RejectedRecord]) -> None:
        seen: set[str] = set()
        for line, value in enumerate(values, 1):
            if value in seen:
                rejected.append(RejectedRecord(role=role, line=line, code="duplicate_id", message=value))
            seen.add(value)

    def _load_declared_gaps(self, rejected: list[RejectedRecord]) -> tuple[str, ...]:
        path = self.p0_root / "quality_report.json"
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            rejected.append(RejectedRecord(role="quality_report", line=0, code="invalid_report", message=str(exc)))
            return ()
        if report.get("schema_version") != 1:
            rejected.append(RejectedRecord(role="quality_report", line=0, code="unsupported_schema", message="expected quality report schema version 1"))
            return ()
        gaps = report.get("confirmed_gaps")
        if not isinstance(gaps, list) or not all(isinstance(item, str) for item in gaps):
            rejected.append(RejectedRecord(role="quality_report", line=0, code="invalid_gaps", message="confirmed_gaps must be a string array"))
            return ()
        return tuple(gaps)

    def _validate_declared_counts(
        self, counts: dict[str, int], rejected: list[RejectedRecord]
    ) -> None:
        try:
            report = json.loads((self.p0_root / "quality_report.json").read_text(encoding="utf-8"))
            declared = report["counts"]
            expected = {
                "entities": declared["entities.jsonl"],
                "numeric_stats": declared["pve_stats.jsonl"],
                "acquisitions": declared["acquisitions.jsonl"],
                "theme_tags": declared["theme_tags.jsonl"],
                "relationships": declared["character_relationships.jsonl"],
                "weapon_skill_bindings": declared.get("weapon_skill_relations.jsonl", 0),
                "skill_reference_values": declared.get("skill_reference_values.jsonl", 0),
                "creature_drop_relations": declared.get("creature_drop_relations.jsonl", 0),
                "reviews": declared["reviews.jsonl"],
                "documents": report["legacy_source_audit"]["legacy_documents"]["documents_total"],
            }
            if "weapon_skill_bindings" not in counts:
                expected.pop("weapon_skill_bindings", None)
            if "skill_reference_values" not in counts:
                expected.pop("skill_reference_values", None)
            if "creature_drop_relations" not in counts:
                expected.pop("creature_drop_relations", None)
        except (KeyError, TypeError, OSError, UnicodeError, json.JSONDecodeError) as exc:
            rejected.append(RejectedRecord(role="quality_report", line=0, code="invalid_counts", message=str(exc)))
            return
        for role, expected_count in expected.items():
            if not isinstance(expected_count, int) or counts.get(role) != expected_count:
                rejected.append(RejectedRecord(role="quality_report", line=0, code="count_mismatch", message=f"{role}: declared={expected_count!r}, imported={counts.get(role)!r}"))

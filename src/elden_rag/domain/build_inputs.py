"""Validated records shared by offline readers and the SQLite projections."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import Field

from elden_rag.domain.detail_mechanics import DetailImportResult
from elden_rag.domain.p0 import (
    Acquisition,
    CharacterRelationship,
    CreatureDropRelation,
    Entity,
    NumericStat,
    QuestDialogueLink,
    QuestStage,
    QuestTransition,
    Questline,
    SkillReferenceValue,
    SourceRef,
    StrictModel,
    TextDocument,
    ThemeTag,
    WeaponSkillBinding,
)
from elden_rag.domain.quest_projection import QuestDetailImport
from elden_rag.domain.recipes import RecipeImportResult
from elden_rag.domain.structured_data import StructuredDataImportResult


class BuildInputError(ValueError):
    """Raised when declared source assets cannot form one coherent build."""


class InputFile(StrictModel):
    role: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    mtime_ns: int = Field(ge=0)


class InputManifest(StrictModel):
    schema_version: Literal[1] = 1
    files: tuple[InputFile, ...] = Field(min_length=1)


class RejectedRecord(StrictModel):
    role: str
    line: int = Field(ge=0)
    code: str
    message: str


class ImportReport(StrictModel):
    schema_version: Literal[1] = 1
    status: Literal["accepted", "rejected"]
    counts: dict[str, int]
    gaps: tuple[str, ...]
    rejected: tuple[RejectedRecord, ...]
    input_manifest: InputManifest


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
    questlines: tuple[Questline, ...]
    quest_stages: tuple[QuestStage, ...]
    quest_transitions: tuple[QuestTransition, ...]
    quest_dialogue_links: tuple[QuestDialogueLink, ...]
    documents: tuple[TextDocument, ...]
    report: ImportReport


@dataclass(frozen=True, slots=True)
class CharacterReviews:
    classifications: tuple[dict[str, Any], ...]
    relations: tuple[dict[str, Any], ...]
    input_manifest: dict[str, Any]
    directory_decisions: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True, slots=True)
class DetailProjection:
    """Validated inputs for one detail build, independent of file readers."""

    entities: tuple[Entity, ...]
    detail: DetailImportResult
    structured: StructuredDataImportResult
    quests: QuestDetailImport
    contexts: tuple[str, ...]
    recipes: RecipeImportResult | None = None
    recipe_sources: tuple[SourceRef, ...] = ()
    enemy_manifest: dict[str, Any] | None = None
    character_reviews: CharacterReviews | None = None
    enrichment_rows: tuple[tuple[str, str, str], ...] = ()
    enrichment_manifest: dict[str, Any] | None = None

"""Explicit browser projection. Retrieval evidence stays in the full search contract."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from elden_rag.domain.entry_detail import PlaceVariant
from elden_rag.domain.entry_images import EntryImage
from elden_rag.domain.mod_items import ModItemPreview
from elden_rag.domain.p0 import StrictModel


class PlayerQuestStage(StrictModel):
    stage_id: str = Field(pattern=r"^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$")
    display_order: int = Field(gt=0, le=1000)


class PlayerRelation(StrictModel):
    relationship_id: str = Field(pattern=r"^rel:[A-Za-z0-9._:-]{1,188}$")
    build_id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,96}$")


class PlayerSearchResult(StrictModel):
    place_variants: tuple[PlaceVariant, ...] | None = Field(default=None, exclude_if=lambda value: value is None)
    intent_quest_stage: PlayerQuestStage | None = Field(default=None, exclude_if=lambda value: value is None)
    intent_relation: PlayerRelation | None = Field(default=None, exclude_if=lambda value: value is None)
    intent_section: Literal["acquisition", "questline", "relationship_summary", "geography"] | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )
    group_id: str
    entity_id: str
    entity_type: str
    display_name: str
    name_en: str | None
    hit_channels: list[str]
    image: EntryImage | None
    mod_item: ModItemPreview | None = Field(default=None, exclude_if=lambda value: value is None)
    equipment_hint: dict[str, int | float | dict[str, float] | None] | None
    article_entity_id: str | None
    article_name: str | None
    matching_configurations: list[dict[str, Any]]
    same_name_hint: str | None
    disambiguation_hint: str | None
    disambiguation_hint_en: str | None
    mod_diff: str | None


class PlayerSearchGroup(StrictModel):
    name: str
    total: int
    results: list[PlayerSearchResult]


class PlayerSearchResponse(StrictModel):
    schema_version: str
    build_id: str
    status: Literal["ok", "no_results", "ambiguous"]
    total: int
    groups: list[PlayerSearchGroup]
    weak_results: list[PlayerSearchResult]
    next_cursor: str | None
    degraded_reason: str | None
    ordered_result_ids: list[str] | None
    query_conditions: dict[str, Any]
    facets: dict[str, list[dict[str, Any]]] | None
    facet_scope: Literal["strong_matches", "unavailable"] | None
    requested_scope: Literal["all", "base", "dlc"]
    effective_scope: Literal["all", "base", "dlc"]
    scope_adjusted: bool
    scope_capability: dict[str, Any]

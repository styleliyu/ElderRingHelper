"""Typed search results and evidence shared by retrieval clients and answer validation."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from elden_rag.domain.entry_images import EntryImage
from elden_rag.domain.mod_items import ModItemFact, ModItemPreview


API_SCHEMA_VERSION = "p1-search-v1"


def public_source_ref(value: Any) -> dict[str, Any]:
    """Use identical path-free source fields for projections and live evidence checks."""
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    if not isinstance(value, Mapping):
        return {}
    allowed = ("source_id", "url", "revision", "record_ids")
    return {key: value[key] for key in allowed if key in value and value[key] is not None}


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceView(_Model):
    evidence_id: str
    chunk_id: str | None = None
    entity_id: str | None = None
    evidence_type: str
    evidence_kind: str | None = None
    text: str | None = None
    structured_fact: dict[str, Any] | None = None
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    game_version: str | None = None
    strength: str | None = None
    publicly_releasable: bool | None = None


class ResultPreview(_Model):
    text: str
    evidence_ids: list[str]
    kind: Literal["description", "effect", "context"]


class ResultView(_Model):
    group_id: str
    entity_id: str
    entity_type: str
    display_name: str
    name_en: str | None = None
    score: float
    channels: list[str]
    matched_fields: list[str]
    reasons: list[str]
    variants: list[dict[str, Any]]
    evidence: list[EvidenceView]
    canonical_key: str | None = None
    hit_channels: list[str] = Field(default_factory=list)
    source_refs: list[dict[str, Any]] = Field(default_factory=list)
    preview: ResultPreview | None = None
    image: EntryImage | None = None
    mod_item: ModItemPreview | None = Field(default=None, exclude_if=lambda value: value is None)
    equipment_hint: dict[str, int | float | dict[str, float] | None] | None = None
    article_entity_id: str | None = None
    article_name: str | None = None
    matching_configurations: list[dict[str, Any]] = Field(default_factory=list)
    same_name_hint: str | None = None
    disambiguation_hint: str | None = None
    disambiguation_hint_en: str | None = None
    mod_diff: str | None = None


class ResultGroup(_Model):
    name: str
    total: int
    results: list[ResultView]


class SearchResponse(_Model):
    schema_version: str = API_SCHEMA_VERSION
    build_id: str
    status: Literal["ok", "no_results", "ambiguous"]
    request: dict[str, Any]
    query_plan: dict[str, Any]
    total: int
    group_totals: dict[str, int]
    groups: list[ResultGroup]
    weak_total: int
    weak_results: list[ResultView]
    next_cursor: str | None = None
    retrieval_profile: str | None = None
    backend: str | None = None
    channel_latency_ms: dict[str, float] = Field(default_factory=dict)
    degraded_reason: str | None = None
    ordered_result_ids: list[str] | None = None
    query_conditions: dict[str, Any] = Field(default_factory=dict)
    result_scope: str = "搜索结果"
    facets: dict[str, list[dict[str, Any]]] | None = None
    facet_scope: Literal["strong_matches", "unavailable"] | None = None
    requested_scope: Literal["all", "base", "dlc"] | None = None
    effective_scope: Literal["all", "base", "dlc"] | None = None
    scope_adjusted: bool = False
    scope_adjusted_reason: str | None = None
    scope_capability: dict[str, Any] | None = None
    _strong_entity_ids: frozenset[str] = PrivateAttr(default_factory=frozenset)
    _reviewed_fact: tuple[str, ModItemFact] | None = PrivateAttr(default=None)


class EntityResponse(_Model):
    schema_version: str = API_SCHEMA_VERSION
    build_id: str
    status: Literal["found", "unknown_entity"]
    entity: dict[str, Any] | None
    aliases: list[dict[str, Any]] = Field(default_factory=list)
    facts: list[dict[str, Any]] = Field(default_factory=list)
    stats: list[dict[str, Any]] = Field(default_factory=list)
    acquisitions: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[EvidenceView] = Field(default_factory=list)
    relations: list[dict[str, Any]] = Field(default_factory=list)
    related_entities: list[dict[str, Any]] = Field(default_factory=list)

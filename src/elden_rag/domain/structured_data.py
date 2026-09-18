"""Canonical, auditable facts derived from selected local Param tables."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from elden_rag.domain.detail_mechanics import ParamSourceRef
from elden_rag.domain.p0 import StrictModel


STRUCTURED_DATA_SCHEMA_VERSION = "p8-structured-data-v1"
STRUCTURED_RULES_VERSION = "p8-p1-authoritative-id-v1"

StructuredEntityKind = Literal["grace", "map_point", "region", "summon"]
StructuredFactType = Literal["located_in_region", "spirit_ash_summons"]
StructuredIssueKind = Literal[
    "missing_name",
    "orphan_reference",
    "sentinel_reference",
    "entity_conflict",
    "fact_conflict",
]


class StructuredEntity(StrictModel):
    schema_version: Literal[STRUCTURED_DATA_SCHEMA_VERSION] = STRUCTURED_DATA_SCHEMA_VERSION
    entity_key: str = Field(pattern=r"^er:(?:grace|map_point|region|buddy):.+$")
    entity_kind: StructuredEntityKind
    authoritative_id: str = Field(min_length=1)
    name_en: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    source_refs: tuple[ParamSourceRef, ...] = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class StructuredFact(StrictModel):
    schema_version: Literal[STRUCTURED_DATA_SCHEMA_VERSION] = STRUCTURED_DATA_SCHEMA_VERSION
    fact_key: str = Field(pattern=r"^fact:[0-9a-f]{32}$")
    fact_type: StructuredFactType
    source_entity_key: str = Field(pattern=r"^er:[^:]+:.+$")
    target_entity_key: str = Field(pattern=r"^er:[^:]+:.+$")
    payload: dict[str, Any] = Field(default_factory=dict)
    source_refs: tuple[ParamSourceRef, ...] = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class StructuredIssue(StrictModel):
    issue_key: str = Field(pattern=r"^issue:[0-9a-f]{32}$")
    issue_kind: StructuredIssueKind
    table: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    field: str = Field(min_length=1)
    referenced_value: str | None = None
    detail: str = Field(min_length=1)


class StructuredDataManifest(StrictModel):
    schema_version: Literal[STRUCTURED_DATA_SCHEMA_VERSION] = STRUCTURED_DATA_SCHEMA_VERSION
    rules_version: Literal[STRUCTURED_RULES_VERSION] = STRUCTURED_RULES_VERSION
    game_version: str = Field(min_length=1)
    source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    table_hashes: dict[str, str] = Field(min_length=1)
    table_rows: dict[str, int] = Field(min_length=1)


class StructuredDataImportResult(StrictModel):
    entities: tuple[StructuredEntity, ...] = ()
    facts: tuple[StructuredFact, ...] = ()
    issues: tuple[StructuredIssue, ...] = ()
    manifest: StructuredDataManifest
    counts: dict[str, int] = Field(default_factory=dict)


__all__ = [
    "STRUCTURED_DATA_SCHEMA_VERSION",
    "STRUCTURED_RULES_VERSION",
    "StructuredDataImportResult",
    "StructuredDataManifest",
    "StructuredEntity",
    "StructuredEntityKind",
    "StructuredFact",
    "StructuredFactType",
    "StructuredIssue",
    "StructuredIssueKind",
]

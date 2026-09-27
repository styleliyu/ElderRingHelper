"""Strict contracts for the local, non-RAG mechanical detail projection.

The game Param XML is an input format, not an application response.  The
models in this module intentionally describe only the normalized layers that
P5 exposes: base values, reinforcement/infusion multipliers, scaling inputs,
bounded computed projections, and a small interpreted effect allow-list.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import Field, model_validator

from elden_rag.domain.p0 import StrictModel


MECHANICS_SCHEMA_VERSION = "detail-mechanics-v1"
DETAIL_DATABASE_SCHEMA_VERSION = 2
DETAIL_GAME_VERSION = "1.17.1"
DETAIL_FORMULA_VERSION = "p5-t2-base-projection-v1"
DETAIL_WHITELIST_VERSION = "p10-t2-param-whitelist-v2"
EQUIPMENT_PROJECTION_VERSION = "p10-equipment-v1"
ENEMY_PROJECTION_VERSION = "p10-enemy-v1"

MechanicalKind = Literal[
    "weapon",
    "ammo",
    "shield",
    "armor",
    "talisman",
    "sorcery",
    "incantation",
    "boss",
    "creature",
]
MechanicalContext = Literal["shared", "pve", "pvp"]
MechanicalVisibility = Literal["local_only", "public_only"]
ComputedStatus = Literal["partial", "verified", "unavailable"]
EffectStatus = Literal["interpreted", "uninterpreted", "unresolved"]


class ParamSourceRef(StrictModel):
    """Safe provenance for one selected local Param row.

    There is deliberately no filesystem path on this model.  A local detail
    build may retain the table/row marker for audit, while a public build can
    reject or omit the whole local-only record before publication.
    """

    source_id: str = Field(min_length=1)
    table: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    revision: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    captured_at: str = Field(min_length=1)
    game_version: str = Field(min_length=1)
    extractor_version: str = Field(min_length=1)
    visibility: MechanicalVisibility = "local_only"


class MechanicalEffect(StrictModel):
    """A bounded projection of one selected ``SpEffectParam`` row."""

    effect_id: int = Field(ge=0)
    status: EffectStatus
    fields: dict[str, int | float | bool | str] = Field(default_factory=dict)
    source_row_id: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def reject_raw_fields(self) -> "MechanicalEffect":
        forbidden = {"raw", "raw_param", "raw_fields", "all_fields", "param_row", "path", "file"}
        if any(str(key).casefold() in forbidden for key in self.fields):
            raise ValueError("mechanical effect contains a forbidden raw field")
        return self


class MechanicalRecord(StrictModel):
    """One deterministic, version/context-bound mechanical detail record."""

    schema_version: Literal[MECHANICS_SCHEMA_VERSION] = MECHANICS_SCHEMA_VERSION
    record_id: str = Field(pattern=r"^detail:[0-9a-f]{32}$")
    entity_id: str = Field(pattern=r"^er:[^:]+:.+$")
    detail_kind: MechanicalKind
    game_version: str = Field(min_length=1)
    context: MechanicalContext
    upgrade_level: int | None = Field(default=None, ge=0)
    affinity: str | None = Field(default=None, min_length=1)
    base: dict[str, Any] = Field(default_factory=dict)
    multipliers: dict[str, Any] = Field(default_factory=dict)
    scaling: dict[str, Any] = Field(default_factory=dict)
    computed: dict[str, Any] | None = None
    effects: tuple[MechanicalEffect, ...] = ()
    source_refs: tuple[ParamSourceRef, ...] = Field(min_length=1)
    visibility: MechanicalVisibility = "local_only"

    @model_validator(mode="after")
    def reject_raw_projection_keys(self) -> "MechanicalRecord":
        """Prevent an accidental full Param row from crossing the boundary."""

        forbidden = {
            "raw",
            "raw_param",
            "raw_fields",
            "all_fields",
            "param_row",
            "path",
            "file",
        }

        def visit(value: Any) -> bool:
            if isinstance(value, Mapping):
                return any(
                    str(key).casefold() in forbidden or visit(item)
                    for key, item in value.items()
                )
            if isinstance(value, (tuple, list)):
                return any(visit(item) for item in value)
            return False

        if any(
            visit(value)
            for value in (self.base, self.multipliers, self.scaling, self.computed)
        ):
            raise ValueError("mechanical projection contains a forbidden raw field")
        return self

    @model_validator(mode="after")
    def require_computed_contract(self) -> "MechanicalRecord":
        if self.computed is None:
            return self
        if not self.computed.get("formula_version"):
            raise ValueError("computed mechanical data must declare formula_version")
        if not isinstance(self.computed.get("inputs"), Mapping):
            raise ValueError("computed mechanical data must declare inputs")
        return self


class DetailParamImportManifest(StrictModel):
    """Deterministic fingerprint of the allow-listed Param inputs."""

    schema_version: Literal[1] = 1
    whitelist_version: str = Field(min_length=1)
    game_version: str = Field(min_length=1)
    extractor_version: str = Field(min_length=1)
    source_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    table_hashes: dict[str, str] = Field(min_length=1)
    table_rows: dict[str, int] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_table_hashes(self) -> "DetailParamImportManifest":
        if set(self.table_hashes) != set(self.table_rows):
            raise ValueError("table hashes and row counts must cover the same tables")
        for table, digest in self.table_hashes.items():
            if (
                not table.strip()
                or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)
            ):
                raise ValueError("invalid detail Param table fingerprint")
            if self.table_rows[table] < 0:
                raise ValueError("detail Param row counts must be non-negative")
        return self


class DetailImportRejection(StrictModel):
    """A bounded, auditable record-level import rejection."""

    entity_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class DetailImportResult(StrictModel):
    """Normalized records and diagnostics returned by the Param importer."""

    schema_version: Literal[1] = 1
    records: tuple[MechanicalRecord, ...] = ()
    manifest: DetailParamImportManifest
    counts: dict[str, int] = Field(default_factory=dict)
    rejected: tuple[DetailImportRejection, ...] = ()


__all__ = [
    "ComputedStatus",
    "DETAIL_DATABASE_SCHEMA_VERSION",
    "DETAIL_FORMULA_VERSION",
    "DETAIL_GAME_VERSION",
    "DETAIL_WHITELIST_VERSION",
    "DetailImportRejection",
    "DetailImportResult",
    "DetailParamImportManifest",
    "EffectStatus",
    "EQUIPMENT_PROJECTION_VERSION",
    "ENEMY_PROJECTION_VERSION",
    "MechanicalContext",
    "MechanicalEffect",
    "MechanicalKind",
    "MechanicalRecord",
    "MechanicalVisibility",
    "MECHANICS_SCHEMA_VERSION",
    "ParamSourceRef",
]

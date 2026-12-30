"""Recorded weapon and shield configurations. Parameters do not certify equipability."""
from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import math
from typing import Literal

from pydantic import Field

from elden_rag.application.catalog import CatalogService
from elden_rag.domain.p0 import StrictModel
from elden_rag.domain.weapon_scaling import ScalingTable
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.weapon_matrix import MatrixPoint, MatrixSources, read_matrix_sources, vanilla_matrix_version

_ATTRIBUTES = ("strength", "dexterity", "intelligence", "faith", "arcane")
_COLUMNS = {
    "attack_power": ("physical", "magic", "fire", "lightning", "holy"),
    "requirements": _ATTRIBUTES,
    "status_buildup": ("bleed", "death_blight", "frost", "madness", "poison", "scarlet_rot", "sleep"),
    "scaling_coefficients": _ATTRIBUTES,
}
_FIELDS = set(_COLUMNS) | {f"{group}.{field}" for group, fields in _COLUMNS.items() for field in fields}
_SHIELD_COLUMNS = {**_COLUMNS, "guard_absorption": _COLUMNS["attack_power"]}
_SHIELD_FIELDS = _FIELDS | {"guard_boost", "guard_absorption"} | {
    f"guard_absorption.{field}" for field in _SHIELD_COLUMNS["guard_absorption"]
}


class UnknownMatrixEntry(LookupError):
    pass


class WeaponMatrixRow(StrictModel):
    member_id: str
    affinity: str
    upgrade_level: int
    fact_id: str | None
    applicability: Literal["recorded", "ambiguous", "unavailable"] = Field(
        description="Recorded parameters alone do not establish in-game equipability."
    )
    attack_power: dict[str, float | None] = Field(description="Intrinsic attack points, before character bonuses.")
    requirements: dict[str, float | None]
    status_buildup: dict[str, float | None]
    scaling_coefficients: dict[str, float | None] = Field(description="Unrounded ratios. Null means no usable value.")
    scaling_grades: dict[str, str | None] = Field(description="Menu bands for this game version, independent of rounding.")
    not_applicable_fields: tuple[str, ...]


class ShieldMatrixRow(WeaponMatrixRow):
    guard_absorption: dict[str, float | None] = Field(description="Recorded guard percentages, without clamping.")
    guard_boost: float | None = Field(description="Recorded guard boost points, without rounding.")


class WeaponMatrix(StrictModel):
    dataset_id: str
    build_id: str
    entity_id: str
    equipment_type: Literal["weapon", "shield"] | None = None
    game_version: str | None = None
    context: Literal["shared"] = "shared"
    availability: Literal["available", "partial", "no_data", "not_applicable"]
    affinities: tuple[str, ...] = ()
    upgrade_levels: tuple[int, ...] = Field(default=(), description="Union of recorded levels across all affinities.")
    rows: tuple[ShieldMatrixRow | WeaponMatrixRow, ...] = ()


def _number(value: object) -> float | None:
    if type(value) not in (float, int) or value < 0:
        return None
    try:
        return float(value) if math.isfinite(value) else None
    except OverflowError:
        return None


def _project_point(
    point: MatrixPoint, version: str, build: str, table: ScalingTable | None, *, shield: bool = False,
) -> tuple[WeaponMatrixRow, bool]:
    raw = point.values
    skipped = raw.get("not_applicable_fields", ())
    fields = _SHIELD_FIELDS if shield else _FIELDS
    omitted = set()
    if isinstance(skipped, (tuple, list)):
        omitted.update(k for k in skipped if isinstance(k, str) and k in fields)
    effects = any(ref[0] == "SpEffectParam" for ref in point.sources)
    measures: dict[str, dict[str, float | None]] = {}
    partial = False
    for group, names in (_SHIELD_COLUMNS if shield else _COLUMNS).items():
        source = raw.get(group)
        values = measures[group] = {}
        for field in names:
            if group in omitted or f"{group}.{field}" in omitted:
                values[field] = None
                continue
            value = _number(source.get(field)) if isinstance(source, Mapping) else None
            if group == "status_buildup" and value and not effects:
                value = None
            if value is None:
                partial = True
            values[field] = value

    coefficients = measures["scaling_coefficients"]
    graded = tuple(key for key, value in coefficients.items() if value is not None)
    projection = table.project(coefficients, graded) if table and graded else None
    grades = dict.fromkeys(_ATTRIBUTES)
    if projection:
        grades.update(projection["scaling_grades"])
    elif graded:
        partial = True

    state: Literal["recorded", "ambiguous", "unavailable"] = point.state
    payload: dict[str, dict[str, float | None] | float | None] = dict(measures)
    if shield:
        boost = payload["guard_boost"] = None if "guard_boost" in omitted else _number(raw.get("guard_boost"))
        partial |= boost is None and "guard_boost" not in omitted
        known = boost is not None or any(v is not None for v in measures["guard_absorption"].values())
    else:
        known = any(v is not None for values in measures.values() for v in values.values())
    if state == "recorded" and not known:
        state = "unavailable"
    fact_id = None
    if state == "recorded":
        # Bind the opaque locator to this member, the original parameter
        # rows and the exact versioned grade table, without returning raw refs.
        identity = (
            "eldenring", build, version, "shared", point.member_id, point.affinity, point.level,
            point.sources, payload, sorted(omitted), table.revision if projection else None,
        )
        encoded = json.dumps(identity, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
        fact_id = "matrix:" + hashlib.sha256(encoded).hexdigest()
    row_type = ShieldMatrixRow if shield else WeaponMatrixRow
    return row_type(
        member_id=point.member_id, affinity=point.affinity, upgrade_level=point.level,
        fact_id=fact_id, applicability=state, **payload, scaling_grades=grades,
        not_applicable_fields=tuple(sorted(omitted)),
    ), partial or state != "recorded"


def read_weapon_matrix(
    catalog: CatalogService, repository: DetailReadOnlyRepository, *,
    dataset_id: str, entity_id: str, permitted: bool,
) -> WeaponMatrix:
    article = catalog.article_for_member(entity_id)
    if not article:
        raise UnknownMatrixEntry("unknown entry")
    result = WeaponMatrix(
        dataset_id=dataset_id, build_id=repository.build_id, entity_id=entity_id, availability="no_data",
    )
    if (permitted is not True or dataset_id != "eldenring" or catalog.repository is not repository
            or catalog.build_id != repository.build_id or getattr(catalog, "_closed", False)):
        return result
    types = catalog.article_types.get(article)
    if types not in (["weapon"], ["shield"]):
        return result.model_copy(update={"availability": "not_applicable"})

    shield = types == ["shield"]
    result = result.model_copy(update={"equipment_type": "shield" if shield else "weapon"})
    group = catalog.member_ids.get(article, ())
    if (entity_id not in group or article not in group or len(set(group)) != len(group)
            or any(catalog.article_for_member(member) != article for member in group)):
        return result
    members = group if article == entity_id else (entity_id,)
    # This version only binds independently addressable shield members.
    if shield and (entity_id != article or members != (entity_id,)):
        return result
    sources = read_matrix_sources(repository, members, shield=shield, display_only=True)
    if sources is None:
        return result
    projected = _project_matrix(result, sources)
    if (getattr(catalog, "_closed", False)
            or vanilla_matrix_version(repository) != sources.game_version
            or catalog.repository is not repository or catalog.build_id != result.build_id
            or repository.build_id != result.build_id or catalog.member_ids.get(article) != group
            or catalog.article_types.get(article) != (["shield"] if shield else ["weapon"])
            or any(catalog.article_for_member(member) != article for member in group)):
        return result
    return projected


def _project_matrix(result: WeaponMatrix, sources: MatrixSources) -> WeaponMatrix:
    shield = result.equipment_type == "shield"
    rows = []
    partial = sources.partial
    for point in sources.points:
        row, incomplete = _project_point(point, sources.game_version, result.build_id, sources.table, shield=shield)
        rows.append(row)
        partial |= incomplete
    return result.model_copy(update={
        "game_version": sources.game_version, "availability": "partial" if partial else "available",
        "affinities": tuple(dict.fromkeys(row.affinity for row in rows)),
        "upgrade_levels": tuple(sorted({row.upgrade_level for row in rows})), "rows": tuple(rows),
    })

"""Bind projected equipment hits to their unique original row, on demand."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import json
import math
import sqlite3
from typing import Any

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION, ParamSourceRef
from elden_rag.domain.equipment_evidence import has_measurements, valid_axes
from elden_rag.domain.weapon_scaling import ATTRIBUTES
from elden_rag.storage.equipment_filtering import display_configuration
from elden_rag.storage.equipment_inheritance import inherited_rows, mounted_baseline
from elden_rag.storage.repository import ReadOnlyRepository


_Key = tuple[str, str, str | None, int | None]
_Refs = tuple[dict[str, Any], ...]


def _key(
    entity_id: str, context: str | None, row: Mapping[str, Any], version: str, build_id: str,
) -> _Key | None:
    if (not entity_id or context not in ("shared", "pve", "pvp") or row.get("unknown")
            or row.get("build_id", build_id) != build_id or row.get("visibility", "local_only") != "local_only"
            or row.get("stat_id") is not None or row.get("entity_id", entity_id) != entity_id
            or row.get("context", context) != context or row.get("game_version", version) != version):
        return None
    if not valid_axes(row):
        return None
    return entity_id, context, row["affinity"], row["upgrade_level"]


def _original_rows(raw: str | None, required_schema: str | None = None) -> list[dict[str, Any]]:
    if not isinstance(raw, str) or not raw:
        return []
    try:
        computed = json.loads(raw)
    except ValueError:
        return []
    # Overlay patch decoding can promote record-level references to every
    # variant. Only the original complete row has the required provenance.
    if not isinstance(computed, dict) or "_ov_patch" in computed:
        return []
    equipment = computed.get("equipment")
    if not isinstance(equipment, dict):
        return []
    if required_schema is not None and equipment.get("schema_version") != required_schema:
        return []
    rows = equipment.get("rows")
    return rows if isinstance(rows, list) else []


def _references(row: dict[str, Any], version: str) -> _Refs:
    refs = row.get("source_refs")
    if not isinstance(refs, list) or not refs:
        return ()
    for ref in refs:
        try:
            source = ParamSourceRef.model_validate(ref)
        except ValueError:
            return ()
        if source.game_version != version or source.visibility != "local_only":
            return ()
    return tuple(refs)


def iter_equipment_source_rows(
    repository: ReadOnlyRepository, entity_ids: Sequence[str], contexts: Sequence[str], *,
    row_filter: Callable[[Mapping[str, Any]], bool] | None = None, required_schema: str | None = None,
    requested: Mapping[_Key, Any] | None = None, weapon_only: bool = False,
) -> Iterator[tuple[_Key, dict[str, Any], _Refs]]:
    """Yield complete rows. Empty refs still participate in the caller's key ambiguity check."""
    options = repository.manifest.get("options")
    version = options.get("detail_game_version") if isinstance(options, Mapping) else None
    if repository.public_only or not isinstance(version, str) or not version:
        return
    ids = repository._normalise_id_batch(entity_ids)
    scopes = tuple(dict.fromkeys(ctx for ctx in contexts if ctx in ("shared", "pve", "pvp")))
    if not ids or not scopes:
        return
    context_params = ",".join("?" for _ in scopes)
    build_id = repository.build_id
    if weapon_only and repository._overlay_mode:
        return
    base = mounted_baseline(repository)
    if repository._overlay_mode and repository.manifest.get("overlay_base") and base is None:
        return
    if base:
        # Avoid materialising the TEMP view's JSON patch wrappers. These local
        # records are the only overlay branch that can own native row refs.
        source = "main.ov_detail_records_local"
        binding = "EXISTS (SELECT 1 FROM main.build_manifest WHERE build_id=?)"
    else:
        source = "temp.detail_records" if repository._overlay_mode else "main.detail_records"
        binding = "build_id=?"
    kinds = "detail_kind='weapon'" if weapon_only else "detail_kind IN ('weapon','shield','ammo')"
    for batch in repository._batches(ids):
        placeholders = ",".join("?" for _ in batch)
        sql = f"""SELECT entity_id, context, affinity, upgrade_level, computed_json
                  FROM {source} AS d WHERE {binding} AND entity_id IN ({placeholders})
                  AND game_version=? AND context IN ({context_params}) AND visibility='local_only'
                  AND {kinds}"""
        # When both a sparse patch and a complete replacement claim an
        # owner/context, neither record establishes a unique source.
        guard = """ AND NOT EXISTS (SELECT 1 FROM main.ov_detail_record_patches p
                                    WHERE p.entity_id=d.entity_id AND p.context=d.context)""" if base else ""
        args = (build_id, *batch, version, *scopes)
        connection = repository._ro_conn()
        try:
            records = connection.execute(sql + guard, args)
        except sqlite3.OperationalError as exc:
            if not guard or "no such table: main.ov_detail_record_patches" not in str(exc):
                raise
            records = connection.execute(sql, args)
        for eid, context, affinity, level, raw in records:
            for row in _original_rows(raw, required_schema):
                if not isinstance(row, dict):
                    continue
                key = _key(eid, context, row, version, build_id)
                if key is None or (requested is not None and key not in requested):
                    continue
                valid = ((affinity is None or key[2] == affinity) and (level is None or key[3] == level)
                         and (row_filter is None or row_filter(row)))
                yield key, row, _references(row, version) if valid else ()
        if base is None:
            continue
        for origin, row in inherited_rows(repository, base, batch, scopes, version, required_schema):
            key = (origin.owner, origin.context, origin.affinity, origin.level)
            if requested is not None and key not in requested:
                continue
            valid = _key(origin.base_entity, origin.context, row, origin.base_version, origin.base_build)
            refs = _references(row, origin.base_version) if valid and (row_filter is None or row_filter(row)) else ()
            yield key, row, tuple({**ref, "_inheritance": origin} for ref in refs)


def _matches_coefficients(display: Mapping[str, Any], original: Mapping[str, Any]) -> bool:
    """The requested attributes may be a subset of the full equipment record."""
    if "scaling_coefficients" not in display:
        return True
    selected = display["scaling_coefficients"]
    raw = original.get("scaling_coefficients")
    if not isinstance(selected, Mapping) or not selected or not isinstance(raw, Mapping):
        return False
    for name, value in selected.items():
        actual = raw.get(name)
        if (
            name not in ATTRIBUTES or type(value) not in (int, float) or type(actual) not in (int, float)
            or value < 0 or value != actual or (isinstance(value, float) and not math.isfinite(value))
        ):
            return False
    return True


def read_configuration_sources(
    repository: ReadOnlyRepository,
    rows_by_entity: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, tuple[_Refs, ...]]:
    options = repository.manifest.get("options")
    version = options.get("detail_game_version") if isinstance(options, Mapping) else None
    if repository.public_only or not isinstance(version, str) or not version:
        return {eid: ((),) * len(rows) for eid, rows in rows_by_entity.items()}

    result: dict[str, list[_Refs]] = {eid: [()] * len(rows) for eid, rows in rows_by_entity.items()}
    requested: dict[_Key, list[int]] = {}
    build_id = repository.build_id
    required_schema = None
    for eid, rows in rows_by_entity.items():
        for index, row in enumerate(rows):
            key = _key(eid, row.get("context"), row, version, build_id)
            values = row.get("values")
            if key and isinstance(values, Mapping) and has_measurements(values):
                requested.setdefault(key, []).append(index)
                if "scaling_grades" in row or "scaling_coefficients" in row or "is_max_upgrade" in row:
                    required_schema = EQUIPMENT_PROJECTION_VERSION

    seen: set[_Key] = set()
    for key, row, refs in iter_equipment_source_rows(
        repository, tuple(key[0] for key in requested), tuple(key[1] for key in requested), requested=requested,
        required_schema=required_schema,
    ):
        # A second row on the same axes invalidates the first, even if its
        # visible numbers happen to differ or it lacks usable source refs.
        eid = key[0]
        values = display_configuration(key[1], row, [])["values"]
        if not has_measurements(values):
            refs = ()
        for index in requested[key]:
            display = rows_by_entity[eid][index]
            unique = key not in seen and display["values"] == values and _matches_coefficients(display, row)
            result[eid][index] = refs if unique else ()
        seen.add(key)
    return {eid: tuple(group) for eid, group in result.items()}

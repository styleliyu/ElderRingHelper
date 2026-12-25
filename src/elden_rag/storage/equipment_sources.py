"""Bind projected equipment hits to their unique original row, on demand."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from elden_rag.domain.detail_mechanics import ParamSourceRef
from elden_rag.domain.equipment_evidence import has_measurements, valid_axes
from elden_rag.storage.equipment_filtering import display_configuration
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


def _original_rows(raw: str | None) -> list[dict[str, Any]]:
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
    rows = equipment.get("rows") if isinstance(equipment, dict) else None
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


def _candidates(
    repository: ReadOnlyRepository, version: str, requested: Mapping[_Key, list[int]],
) -> Iterator[tuple[_Key, dict[str, Any], _Refs]]:
    ids = repository._normalise_id_batch(key[0] for key in requested)
    contexts = tuple(dict.fromkeys(key[1] for key in requested))
    context_params = ",".join("?" for _ in contexts)
    build_id = repository.build_id
    for batch in repository._batches(ids):
        # Literal IN placeholders let SQLite push the entity constraint into
        # every branch of the mounted overlay's UNION ALL view.
        placeholders = ",".join("?" for _ in batch)
        records = repository._ro_conn().execute(
            f"""SELECT entity_id, context, affinity, upgrade_level, computed_json
                FROM detail_records WHERE build_id=? AND entity_id IN ({placeholders})
                AND game_version=? AND context IN ({context_params}) AND visibility='local_only'
                AND detail_kind IN ('weapon','shield','ammo')""",
            (build_id, *batch, version, *contexts),
        )
        for eid, context, affinity, level, raw in records:
            for row in _original_rows(raw):
                if not isinstance(row, dict):
                    continue
                key = _key(eid, context, row, version, build_id)
                if key is None or key not in requested:
                    continue
                values = display_configuration(context, row, [])["values"]
                valid = ((affinity is None or key[2] == affinity) and (level is None or key[3] == level)
                         and has_measurements(values))
                yield key, values, _references(row, version) if valid else ()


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
    for eid, rows in rows_by_entity.items():
        for index, row in enumerate(rows):
            key = _key(eid, row.get("context"), row, version, build_id)
            values = row.get("values")
            if key and isinstance(values, Mapping) and has_measurements(values):
                requested.setdefault(key, []).append(index)

    seen: set[_Key] = set()
    for key, values, refs in _candidates(repository, version, requested):
        # A second row on the same axes invalidates the first, even if its
        # visible numbers happen to differ or it lacks usable source refs.
        eid = key[0]
        for index in requested[key]:
            unique = key not in seen and rows_by_entity[eid][index]["values"] == values
            result[eid][index] = refs if unique else ()
        seen.add(key)
    return {eid: tuple(group) for eid, group in result.items()}

"""Recover unchanged equipment rows only from the verified overlay baseline."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import json
import sqlite3
from typing import Any

from elden_rag.domain.equipment_evidence import valid_axes
from elden_rag.storage.repository import ReadOnlyRepository


_INHERITANCE_BATCH = 64


@dataclass(frozen=True, slots=True)
class InheritedConfiguration:
    """Internal binding created after resolving the mounted record and its exact axes."""

    owner: str
    dataset: str
    build_id: str
    version: str
    context: str
    affinity: str | None
    level: int | None
    base_entity: str
    base_dataset: str
    base_build: str
    base_version: str
    complete_series: bool = False

    def origin(self) -> dict[str, str]:
        return {
            "dataset": self.base_dataset, "entity_id": self.base_entity,
            "build_id": self.base_build, "game_version": self.base_version,
        }


def mounted_baseline(repository: ReadOnlyRepository) -> Mapping[str, Any] | None:
    # Overlay mounting already verified the file digests and the attached build.
    # Never look up the current vanilla release or open a path from a request.
    info = getattr(repository, "_overlay_base_info", None)
    base = repository.manifest.get("overlay_base")
    if not repository._overlay_mode or not isinstance(info, Mapping) or not isinstance(base, Mapping):
        return None
    release = base.get("release")
    fields = ("release", "build_id", "database_sha256", "baseline_manifest_sha256", "format_version")
    if (
        info.get("format_version") != 2 or not isinstance(release, Mapping)
        or not all(isinstance(release.get(k), str) and release[k] for k in ("dataset", "release", "game"))
        or any(not base.get(k) or info.get(k) != base[k] for k in fields)
    ):
        return None
    return base


def _unchanged(
    rows: list[Any], schema: str | None, patch: tuple[Any, ...],
) -> list[tuple[dict[str, Any], bool]]:
    """A patch strips per-row sources. Reject ambiguous or incomplete subtractions."""
    if not all(isinstance(row, dict) and valid_axes(row) for row in rows):
        return []
    axes = {(row["affinity"], row["upgrade_level"]) for row in rows}
    if len(axes) != len(rows):
        return []
    patch_id, meta, overrides, removed, inherited_count, override_count, removed_count = patch
    if patch_id is None:
        return [(row, True) for row in rows]
    try:
        meta, overrides, removed = json.loads(meta), json.loads(overrides), json.loads(removed)
    except (TypeError, ValueError):
        return []
    if (
        not isinstance(meta, dict) or meta.get("equipment_schema_version", schema) != schema
        or not isinstance(overrides, list) or not isinstance(removed, list)
        or not all(isinstance(row, dict) and valid_axes(row) for row in overrides)
        or not all(isinstance(pair, list) and len(pair) == 2
                   and valid_axes({"affinity": pair[0], "upgrade_level": pair[1]}) for pair in removed)
    ):
        return []
    replaced = {(row["affinity"], row["upgrade_level"]) for row in overrides}
    deleted = {tuple(pair) for pair in removed}
    if (
        len(replaced) != len(overrides) or len(replaced) != override_count
        or len(deleted) != len(removed) or len(deleted) != removed_count
        or not deleted.issubset(axes) or replaced.intersection(deleted)
    ):
        return []
    remaining = axes - replaced - deleted
    if len(remaining) != inherited_count:
        return []
    # A missing or overridden upper level must never turn the last inherited
    # level of that affinity into an apparent maximum.
    changed = {key[0] for key in replaced | deleted}
    return [(row, row["affinity"] not in changed)
            for row in rows if (row["affinity"], row["upgrade_level"]) in remaining]


def inherited_rows(
    repository: ReadOnlyRepository, base: Mapping[str, Any], batch: tuple[str, ...],
    contexts: tuple[str, ...], version: str, required_schema: str | None,
) -> Iterator[tuple[InheritedConfiguration, dict[str, Any]]]:
    """Read the original rows, bypassing the overlay's record-level source substitution."""
    for owners in repository._batches(tuple(dict.fromkeys(batch)), size=_INHERITANCE_BATCH):
        yield from _inherited_batch(repository, base, owners, contexts, version, required_schema)


def _inherited_batch(
    repository: ReadOnlyRepository, base: Mapping[str, Any], batch: tuple[str, ...],
    contexts: tuple[str, ...], version: str, required_schema: str | None,
) -> Iterator[tuple[InheritedConfiguration, dict[str, Any]]]:
    # SQLite 3.45 scans all three branches of the live view for a large IN.
    # Paired lookups use their primary keys. Pad to a power of two to bound
    # both the compiled UNION size and the number of cached query shapes.
    width = 1 << max(1, (len(batch) - 1).bit_length())
    owners = batch + (None,) * (width - len(batch))
    keys = ",".join("(?)" for _ in owners)
    live = " UNION ALL ".join(
        "SELECT entity_id,entity_type,build_id FROM temp.entities WHERE entity_id IN (?,?)"
        for _ in range(width // 2)
    )
    scopes = ",".join("?" for _ in contexts)
    release = base["release"]
    # Keep the requested owners outside the baseline lookup. Reordering these
    # joins can visit every baseline detail record for each small page.
    sql = f"""
        WITH requested(entity_id) AS (VALUES {keys})
        SELECT m.entity_id, m.base_entity_id, link.dataset_id, b.context, b.computed_json,
               b.affinity, b.upgrade_level, p.affinity, p.upgrade_level,
               p.detail_record_id, p.computed_meta_json, p.row_overrides_json, p.row_removed_json,
               p.inherited_row_count, p.overridden_row_count, p.removed_row_count
        FROM requested
        CROSS JOIN main.ov_members m ON m.entity_id=requested.entity_id
        CROSS JOIN main.ov_binding link ON link.base_build_id=? AND link.release_version=?
             AND link.base_database_sha256=? AND link.baseline_manifest_sha256=?
        CROSS JOIN base.detail_records b ON b.entity_id=m.base_entity_id AND b.build_id=link.base_build_id
        CROSS JOIN base.entities e ON e.entity_id=b.entity_id AND e.build_id=b.build_id AND e.entity_type=b.detail_kind
        LEFT JOIN main.ov_detail_record_patches p ON p.entity_id=m.entity_id
             AND p.context=b.context AND p.detail_kind=b.detail_kind
        LEFT JOIN main.ov_detail_records_excluded x ON x.entity_id=m.entity_id
             AND x.context=b.context AND x.detail_kind=b.detail_kind
        WHERE b.context IN ({scopes})
          AND b.game_version=? AND b.visibility='local_only' AND b.detail_kind IN ('weapon','shield','ammo')
          AND m.storage_mode IN ('inherited_full','field_override') AND m.mapping_status='matched'
          AND m.diff_status IN ('modified','unchanged')
          AND NOT EXISTS (SELECT 1 FROM main.ov_members other
                          WHERE other.base_entity_id=m.base_entity_id AND other.entity_id<>m.entity_id)
          AND (SELECT count(*) FROM base.detail_records other
               WHERE other.build_id=b.build_id AND other.entity_id=b.entity_id
                 AND other.context=b.context AND other.detail_kind=b.detail_kind)=1
          AND NOT EXISTS (SELECT 1 FROM main.ov_detail_record_patches other
                          WHERE other.entity_id=m.entity_id AND other.context=b.context
                            AND other.detail_record_id<>p.detail_record_id)
          AND (m.entity_id,b.detail_kind,?) IN ({live})
          AND NOT EXISTS (SELECT 1 FROM main.ov_detail_records_local l
                          WHERE l.entity_id=m.entity_id AND l.context=b.context)
          AND ((p.detail_record_id IS NULL AND x.entity_id IS NULL)
               OR (p.base_entity_id=b.entity_id AND x.entity_id IS NOT NULL
                   AND p.game_version=link.release_version AND p.visibility='local_only'))
    """
    try:
        records = repository._ro_conn().execute(sql, (
            *owners, base["build_id"], version, base["database_sha256"], base["baseline_manifest_sha256"],
            *contexts, release["release"], repository.build_id, *owners,
        ))
    except sqlite3.OperationalError as exc:
        # Earlier overlays can lack the sparse-patch tables.
        if "no such table" in str(exc) or "no such column" in str(exc):
            return
        raise
    for owner, original, dataset, ctx, raw, affinity, level, p_affinity, p_level, *patch in records:
        if not dataset or dataset == release["dataset"]:
            continue
        try:
            computed = json.loads(raw)
        except (TypeError, ValueError):
            continue
        equipment = computed.get("equipment") if isinstance(computed, dict) and "_ov_patch" not in computed else None
        if not isinstance(equipment, dict) or not isinstance(equipment.get("rows"), list):
            continue
        schema = equipment.get("schema_version")
        if required_schema is not None and schema != required_schema:
            continue
        for row, complete_series in _unchanged(equipment["rows"], schema, tuple(patch)):
            if any(a is not None and a != row["affinity"] for a in (affinity, p_affinity)):
                continue
            if any(n is not None and n != row["upgrade_level"] for n in (level, p_level)):
                continue
            yield InheritedConfiguration(
                owner, dataset, repository.build_id, version, ctx, row["affinity"], row["upgrade_level"],
                original, release["dataset"], base["build_id"], release["release"], complete_series,
            ), row

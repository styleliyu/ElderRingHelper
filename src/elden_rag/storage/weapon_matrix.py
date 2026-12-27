"""Verified vanilla weapon and shield coordinates in the mounted detail build."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any, Literal

from elden_rag.domain.detail_mechanics import EQUIPMENT_PROJECTION_VERSION
from elden_rag.domain.weapon_scaling import ScalingTable, ScalingUnavailable, scaling_layout
from elden_rag.storage.equipment_sources import iter_equipment_source_rows
from elden_rag.storage.map_routes import _local_record
from elden_rag.storage.repository import ReadOnlyRepository
from elden_rag.storage.scaling_rows import UpgradeSeries, read_scaling_table, weapon_parameters


# These are the vanilla EquipParamWeapon offsets. They verify existing row
# pointers only. They never generate a variant or confer infusion eligibility.
AFFINITIES = (
    "standard", "heavy", "keen", "quality", "fire", "flame_art", "lightning",
    "sacred", "magic", "cold", "poison", "blood", "occult",
)
_OFFSETS = {name: index * 100 for index, name in enumerate(AFFINITIES)}
_Refs = tuple[dict[str, Any], ...]
_Coordinate = tuple[str, str, int]


@dataclass(frozen=True, slots=True)
class MatrixPoint:
    member_id: str
    affinity: str
    level: int
    state: Literal["recorded", "ambiguous"]
    values: Mapping[str, Any]
    sources: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True, slots=True)
class MatrixSources:
    game_version: str
    table: ScalingTable | None
    points: tuple[MatrixPoint, ...]
    partial: bool


def vanilla_matrix_version(repository: ReadOnlyRepository) -> str | None:
    if (repository.public_only or getattr(repository, "is_mod_guide", False)
            or getattr(repository, "_overlay_mode", False)):
        return None
    options = repository.manifest.get("options")
    version = options.get("detail_game_version") if isinstance(options, Mapping) else None
    try:
        if isinstance(version, str) and scaling_layout(version).dataset == "eldenring":
            return version
    except ScalingUnavailable:
        return None
    return None


def _parameters(member: str, affinity: str, refs: _Refs) -> tuple[str, int, str, str] | None:
    owner = re.fullmatch(r"er:weapon:([0-9]{1,20})", member)
    if owner is None or not 2 <= len(refs) <= 5:
        return None
    if any(ref["source_id"] != "local_regulation" or ref.get("visibility") != "local_only"
           or ref["table"] not in ("EquipParamWeapon", "ReinforceParamWeapon", "SpEffectParam")
           or not re.fullmatch("[0-9]{1,20}", ref["record_id"]) for ref in refs):
        return None
    ids = weapon_parameters(refs)
    if ids is None or ids[0] != str(int(owner[1]) + _OFFSETS[affinity]):
        return None
    return ids


def _known_shape(tracks: dict[tuple[str, str], UpgradeSeries]) -> bool:
    if len({member for member, _ in tracks}) != 1:
        return False
    maxima = {affinity: track.maximum for (_, affinity), track in tracks.items()}
    if maxima.keys() == {"standard"}:
        return maxima["standard"] in (10, 25)
    return maxima.keys() == _OFFSETS.keys() and all(level == 25 for level in maxima.values())


def _only_shields(repository: ReadOnlyRepository, members: tuple[str, ...], version: str) -> bool:
    # The shared equipment iterator omits detail_kind. Check its exact visible
    # record scope before allowing its broader weapon/shield/ammo query.
    if repository.manifest.get("overlay_base") is not None or repository._normalise_id_batch(members) != members:
        return False
    db = repository._ro_conn()
    for batch in repository._batches(members):
        placeholders = ",".join("?" for _ in batch)
        kinds = db.execute(
            f"""SELECT DISTINCT entity_id, detail_kind FROM main.detail_records
                WHERE build_id=? AND game_version=? AND context='shared' AND visibility='local_only'
                  AND detail_kind IN ('weapon','shield','ammo') AND entity_id IN ({placeholders})""",
            (repository.build_id, version, *batch),
        )
        if {(member, kind) for member, kind in kinds} != {(member, "shield") for member in batch}:
            return False
    return True


def read_matrix_sources(
    repository: ReadOnlyRepository, members: tuple[str, ...], *, shield: bool = False,
) -> MatrixSources | None:
    version = vanilla_matrix_version(repository)
    if not version or not members or (shield and not _only_shields(repository, members, version)):
        return None
    points: dict[_Coordinate, MatrixPoint] = {}
    tracks: dict[tuple[str, str], UpgradeSeries] = {}
    seen: set[tuple[str, int]] = set()
    conflicts: set[tuple[str, int]] = set()
    partial = False
    for (member, _, affinity, level), row, refs in iter_equipment_source_rows(
        repository, members, ("shared",), required_schema=EQUIPMENT_PROJECTION_VERSION, weapon_only=not shield,
    ):
        if affinity not in _OFFSETS or level is None or level > 25:
            partial = True
            continue
        coordinate = (affinity, level)
        if coordinate in seen:
            conflicts.add(coordinate)
        seen.add(coordinate)
        if shield and (not _local_record(row) or row.get("member_id", member) != member
                       or row.get("detail_kind", "shield") != "shield"
                       or row.get("equipment_type", "shield") != "shield"):
            partial = True
            continue
        parameters = _parameters(member, affinity, refs)
        if parameters is None:
            partial = True
            continue
        key = (member, affinity, level)
        if key in points:
            continue
        track = tracks.setdefault((member, affinity), UpgradeSeries())
        track.add(level, refs, parameters)
        sources = tuple(sorted((ref["table"], ref["record_id"], ref["revision"]) for ref in refs))
        points[key] = MatrixPoint(*key, "recorded", row, sources)

    if not points:
        return None
    try:
        table = read_scaling_table(repository)
    except ScalingUnavailable:
        table = None

    # Non-contiguous levels remain visible individually. A conflicting
    # parameter series cannot establish which values belong to this track.
    order = sorted(points, key=lambda k: (_OFFSETS[k[1]], k[2], k[0]))
    for key in order:
        if key[1:] in conflicts or not tracks[key[:2]].valid:
            points[key] = MatrixPoint(*key, "ambiguous", {}, ())
            partial = True
    partial = partial or table is None or not _known_shape(tracks)
    return MatrixSources(version, table, tuple(points[key] for key in order), partial)

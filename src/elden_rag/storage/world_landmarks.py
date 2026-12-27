"""Local vanilla references in the original L0 atlas. No pickup or entrance is inferred."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
import sqlite3
from threading import Lock
from typing import Literal
from weakref import WeakKeyDictionary

from pydantic import ValidationError

from elden_rag.domain.entry_detail import MapPosition
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_routes import _VERSION, _local_record, _local_source, vanilla_routes_available
from elden_rag.storage.overlay import file_identity
from elden_rag.storage.repository import RepositoryVersionError


@dataclass(frozen=True, slots=True)
class WorldReference:
    member_id: str
    layer: Literal["M00", "M01", "M10"]
    x: float
    y: float


_MEMBER = re.compile(r"er:(?:place|goods|weapon|protector|accessory|gem):[0-9]{1,20}")
_GRID = re.compile(r"m(60|61)_([0-9]{2})_([0-9]{2})_00")
_LAYERS: dict[tuple[int, str], Literal["M00", "M01", "M10"]] = {
    (60, "lands_between"): "M00", (60, "underground"): "M01", (61, "realm_of_shadow"): "M10",
}
_CACHE: WeakKeyDictionary[DetailReadOnlyRepository, tuple[tuple, tuple[WorldReference, ...]]] = WeakKeyDictionary()
_LOCK = Lock()


def _scope(repo: DetailReadOnlyRepository) -> tuple | None:
    if (getattr(repo, "_closed", False) or not vanilla_routes_available(repo)
            or getattr(repo, "dataset_id", None) not in (None, "eldenring")
            or repo.verified_database_identity is None):
        return None
    manifest = repo.manifest
    options = manifest["options"]
    content = options["entry_content"]
    baseline = manifest["rag_baseline"]
    if (not all(_local_record(row) for row in (manifest, options, content, baseline))
            or manifest.get("public_only") or manifest.get("active_build_id", repo.build_id) != repo.build_id
            or not baseline.get("build_id") or not re.fullmatch("[0-9a-f]{64}", baseline["database_sha256"])
            or any(not re.fullmatch("[0-9a-f]{64}", content[key])
                   for key in ("maps", "markers", "projection") if key in content)
            or not re.fullmatch("[0-9a-f]{64}", manifest["database_sha256"])):
        return None
    path = getattr(repo, "database_path", None)
    if path is not None and file_identity(path) != repo.verified_database_identity:
        return None
    return (repo.build_id, manifest["database_sha256"], repo.verified_database_identity,
            baseline.get("build_id"), baseline.get("database_sha256"), content["enrichments"],
            content.get("maps"), content.get("markers"), content.get("projection"))


def _local(value: object, build: str) -> bool:
    return (isinstance(value, dict) and _local_record(value) and value.get("build_id", build) == build
            and value.get("visibility", "local_only") == "local_only"
            and value.get("game_version") in (None, _VERSION))


def _sources(refs: object, build: str, member: str) -> bool:
    if not isinstance(refs, list) or not refs:
        return False
    for ref in refs:
        if (not _local(ref, build) or not _local_source(ref)
                or ref["license"] not in ("local-only", "游戏专有内容")
                or ref["usage_restrictions"] not in ("local", "仅限本地使用")):
            return False
        if ref["source_id"] == "local_original_game_geography":
            if ref.get("game_version") != _VERSION:
                return False
        elif ref["source_id"] != "vanilla_verified_marker" or member.startswith("er:place:"):
            return False
    return True


def _reference(member: str, raw: dict) -> WorldReference | None:
    try:
        point = MapPosition.model_validate(raw, strict=True)
    except ValidationError:
        return None
    match = _GRID.fullmatch(point.map_id)
    if not match or point.role != "reference":
        return None
    area, gx, gz = map(int, match.groups())
    layer = _LAYERS.get((area, point.map_layer or ""))
    # Same centre-local L0 frame as scripts/prepare_location_maps.py, before crop rounding.
    x = (gx - 28) * 256 + 128 + point.x
    y = (64 - gz) * 256 + 128 - point.z
    if layer is None or not (0 <= x < 10496 and 0 <= y < 10496):
        return None
    return WorldReference(member, layer, x, y)


def _read(repo: DetailReadOnlyRepository) -> tuple[WorldReference, ...]:
    # Keep all map image payloads in SQLite. Only references have corresponding crops.
    build = repo.build_id
    rows = repo._ro_conn().execute("""
        SELECT entity_id, json_remove(section_json, '$.data.map_images', '$.data.map_image', '$.data.links'),
               json_array_length(section_json, '$.data.map_images')
        FROM entry_enrichments
        WHERE build_id=? AND kind='geography' AND visibility='local_only'
          AND json_valid(section_json) AND json_array_length(section_json, '$.data.map_images') > 0
          AND NOT EXISTS (
              SELECT 1 FROM json_each(section_json, '$.data.map_images') AS crop
              WHERE CASE WHEN crop.type <> 'object' THEN 1 ELSE (
                  SELECT count(*) <> 3 OR count(DISTINCT CASE
                      WHEN field.type = 'text' AND field.key IN ('alt', 'caption') AND length(field.value) > 0
                          THEN field.key
                      WHEN field.type = 'text' AND field.key = 'data_uri'
                          AND length(CAST(field.value AS BLOB)) <= 2000000
                          AND (field.value GLOB 'data:image/webp;base64,?*'
                            OR field.value GLOB 'data:image/png;base64,?*') THEN field.key
                  END) <> 3 FROM json_each(crop.value) AS field
              ) END
          )
        ORDER BY entity_id
    """, (build,))
    found: dict[WorldReference, None] = {}
    for member, compact, image_count in rows:
        if not isinstance(member, str) or not _MEMBER.fullmatch(member):
            continue
        section = json.loads(compact)
        data = section.get("data")
        if (not _local(section, build) or section.get("kind") != "geography"
                or section.get("availability") not in ("partial", "available")
                or not _local(section.get("context", {}), build) or not _local(data, build)
                or not _sources(section.get("source_refs"), build, member)):
            continue
        positions = data.get("positions")
        if not isinstance(positions, list):
            continue
        references = [p for p in positions if isinstance(p, dict) and p.get("role") == "reference"]
        if len(references) != image_count:
            continue
        for raw in references:
            if _local(raw, build) and (point := _reference(member, raw)):
                found[point] = None
    return tuple(found)


def world_landmarks(repo: DetailReadOnlyRepository) -> tuple[WorldReference, ...]:
    """Read the current local geography only. The catalog owns visibility and alias resolution."""
    try:
        with _LOCK:
            owner = _scope(repo)
            if owner is None:
                return ()
            cacheable = isinstance(repo, DetailReadOnlyRepository)
            cached = _CACHE.get(repo) if cacheable else None
            if cached is not None and cached[0] == owner:
                return cached[1]
            points = _read(repo)
            if _scope(repo) != owner:
                return ()
            if cacheable:
                _CACHE[repo] = owner, points
            return points
    except (AttributeError, KeyError, OSError, OverflowError, RepositoryVersionError, TypeError, ValueError,
            sqlite3.Error):
        return ()

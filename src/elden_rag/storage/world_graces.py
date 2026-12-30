"""Local L0 warp references for verified vanilla grace members, never item positions."""
from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path
import stat
from threading import Lock
from typing import Literal
from weakref import WeakKeyDictionary
from xml.etree import ElementTree as ET

from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.map_grace_snapshot import (
    _INVALID, _ROOT, _WARP, _digest, _registered, _table, snapshot_identity,
)
from elden_rag.storage.map_graces import _warps
from elden_rag.storage.map_points import _file
from elden_rag.storage.world_landmarks import WorldReference, _scope


_SOURCE = _ROOT / "config/p0_sources.json"
_REGULATION = "e7e0d68617815f07953121f2f23aea6f8166e9d454bc0c1bad62156a688580a7"
_PARAMS = _ROOT / "data/sources/eldenring-local-params/regulation-bin"
_WARP_XML = _PARAMS / "BonfireWarpParam.param.xml"
# The M02 audit matched this optional vanilla export against the registered 1.17.1 table.
_CONVERSION = _PARAMS / "WorldMapLegacyConvParam.param"
_CONVERSION_SHA = "7abca4f47db9c69e7f3b3d7bfa182fa051f10636be11f74398ee3d3ac4bbbfa4"
_CONVERSION_XML = (_ROOT / "artifacts/rag/v031-tht/audit/decoded/vanilla-baseline/regulation-bin"
                   / "WorldMapLegacyConvParam.param.xml")
_CONVERSION_XML_SHA = "e363c5ead5d06d5d01304fe7cf53401bcd984f6b783229cb707d31f8bec71bee"
_ERRORS = (*_INVALID, ET.ParseError)
_CACHE: WeakKeyDictionary[DetailReadOnlyRepository, tuple[tuple, tuple[WorldReference, ...]]] = WeakKeyDictionary()
_LOCK = Lock()
_Grid = tuple[int, int, int]
_XYZ = tuple[float, float, float]


def _stamp(path: Path, checked_dirs: set[Path] | None = None) -> tuple:
    if not path.is_absolute() or path.drive.startswith("\\\\"):
        raise ValueError("missing local source")
    # Only share parent resolution within one scan of the fixed source filenames.
    if checked_dirs is None or any(c in path.name for c in "~:") or path.name.endswith((" ", ".")):
        if path.resolve(strict=True) != path:
            raise ValueError("indirect local source")
    elif path.parent not in checked_dirs:
        if path.parent.resolve(strict=True) != path.parent:
            raise ValueError("indirect source directory")
        checked_dirs.add(path.parent)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("expected regular local source")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def world_grace_snapshot(repo: DetailReadOnlyRepository) -> tuple | None:
    """Bind warm hits to the mounted edition, authorization and exact local files."""
    try:
        if not (owner := _scope(repo)) or not (snapshot := snapshot_identity(repo)):
            return None
        try:
            conversions = _stamp(_CONVERSION), _stamp(_CONVERSION_XML)
        except _ERRORS:
            conversions = None
        return "world-grace-v1", owner, snapshot, _stamp(_SOURCE), _stamp(_WARP_XML), conversions
    except _ERRORS:
        return None


def _rows(path: Path, digest: str, name: str) -> dict[str, dict]:
    raw = _file(path, digest)
    if b"<!" in raw:
        raise ValueError("unexpected XML declaration")
    root = ET.fromstring(raw)
    if root.tag != "param" or root.findtext("game") != "ER" or root.findtext("filename") != name + ".param":
        raise ValueError("wrong grace table")
    fields = root.findall("./fields/field")
    defaults = {f.attrib["name"]: f.get("defaultValue") for f in fields}
    records = root.findall("./rows/row")
    rows = {r.attrib["id"]: defaults | r.attrib for r in records}
    if not rows or len(rows) != len(records) or len(defaults) != len(fields):
        raise ValueError("empty or ambiguous grace table")
    return rows


def _grid(row: dict, side: str) -> _Grid:
    return int(row[side + "AreaNo"]), int(row[side + "GridXNo"]), int(row[side + "GridZNo"])


def _anchors() -> dict[_Grid, list[dict]]:
    try:
        _file(_CONVERSION, _CONVERSION_SHA)
        rows = _rows(_CONVERSION_XML, _CONVERSION_XML_SHA, "WorldMapLegacyConvParam")
        anchors = defaultdict(list)
        for row in rows.values():
            if row["isBasePoint"] == "1" and int(row["dstAreaNo"]) in (60, 61):
                anchors[_grid(row, "src")].append(row)
        return anchors
    except _ERRORS:
        return {}


def _pixel(grid: _Grid, xyz: _XYZ) -> tuple[int, float, float, float]:
    area, gx, gz = grid
    x, height, z = xyz
    return area, (gx - 28) * 256 + 128 + x, (64 - gz) * 256 + 128 - z, height


def _project(member: str, grid: _Grid, xyz: _XYZ, anchors: list[dict],
             mask: tuple[str, ...], dlc: int) -> WorldReference | None:
    # Match the original one-hop projection. Inconsistent anchors or height changes invalidate the pin.
    candidates = []
    if grid[0] in (60, 61):
        candidates.append(_pixel(grid, xyz))
    else:
        for row in anchors:
            moved = tuple(coord - float(row["srcPos" + axis]) + float(row["dstPos" + axis])
                          for coord, axis in zip(xyz, "XYZ"))
            candidates.append(_pixel(_grid(row, "dst"), moved))
    if not candidates:
        return None
    area, x, y, _ = candidates[0]
    for dest, px, py, level in candidates:
        if dest != area or not (0 <= px < 10496 and 0 <= py < 10496 and math.isfinite(level)):
            return None
    # A central first point can hide a disagreement between the two extremes.
    if len(candidates) > 1:
        for axis in (1, 2, 3):
            values = [point[axis] for point in candidates]
            if max(values) - min(values) > 0.1:
                return None
    layer: Literal["M00", "M01", "M10"]
    if area == 61 and dlc == 1 and mask == ("0", "0", "1"):
        layer = "M10"
    elif area == 60 and dlc == 0 and grid[0] == 12 and grid[1] in (1, 2, 3, 4, 5, 7) and mask == ("0", "1", "0"):
        layer = "M01"
    elif area == 60 and dlc == 0 and grid[0] != 12 and mask == ("1", "0", "0"):
        layer = "M00"
    else:
        return None
    return WorldReference(member, layer, x, y)


def _read(repo: DetailReadOnlyRepository, allow_conversions: bool) -> tuple[WorldReference, ...]:
    db, build = repo._ro_conn(), repo.build_id
    if (_SOURCE.stat().st_size > 1024 * 1024 or not _registered(db, build)
            or _digest(json.loads(_SOURCE.read_bytes())["sources"]["local_regulation"]) != _REGULATION):
        return ()
    xml = _rows(_WARP_XML, _WARP.removeprefix("sha256:"), "BonfireWarpParam")
    anchors = _anchors() if allow_conversions else {}
    places = {eid: (name, dlc) for eid, name, dlc in db.execute("""
        SELECT entity_id,name_zh,is_dlc FROM entities WHERE build_id=? AND entity_type='location'
    """, (build,))}
    # Reuse the route verifier's source, bilingual member and unique warp identity checks.
    verified, _ = _warps(db, build, lambda member: places[member][0])
    coordinates = defaultdict(list)
    for record in _table("item_grace_coords.tsv"):
        if record["kind"] == "grace":
            coordinates[record["key"]].append(record)
    result = []
    for rid, raw in db.execute("""
        SELECT authoritative_id,payload_json FROM structured_entities
        WHERE build_id=? AND entity_kind='grace' ORDER BY authoritative_id
    """, (build,)):
        payload = json.loads(raw)
        member = f"er:place:{payload.get('text_id')}"
        warp = xml.get(rid)
        place = verified.get(member)
        matches = coordinates[str(payload.get("event_flag_id"))]
        # Icon 48 (Table of Lost Grace) is a special travel destination.
        if not place or not warp or warp["iconId"] != "1" or len(matches) != 1:
            continue
        reference = matches[0]
        grid = payload.get("area_no"), payload.get("grid_x"), payload.get("grid_z")
        position = payload.get("position")
        if not isinstance(position, dict):
            continue
        xyz = position.get("x"), position.get("y"), position.get("z")
        if (any(type(i) is not int or not 0 <= i <= 99 for i in grid)
                or any(type(v) not in (float, int) or not math.isfinite(v) for v in xyz)
                or warp["textId1"] != str(payload["text_id"])
                or warp["eventflagId"] != str(payload["event_flag_id"])
                or warp["bonfireEntityId"] != str(payload["bonfire_entity_id"])
                or tuple(int(warp[k]) for k in ("areaNo", "gridXNo", "gridZNo")) != grid
                or tuple(float(warp["pos" + k]) for k in "XYZ") != xyz
                or reference["name"] != place.name_en or reference["map_id"] != "m%02d_%02d_%02d_00" % grid
                or tuple(float(reference[k]) for k in "xyz") != xyz):
            continue
        mask = tuple(warp["dispMask0" + str(i)] for i in range(3))
        if point := _project(member, grid, xyz, anchors.get(grid, []), mask, places[member][1]):
            result.append(point)
    return tuple(result)


def world_graces(repo: DetailReadOnlyRepository) -> tuple[WorldReference, ...]:
    """Join these pins only to visible entity-identified grace groups by *exact* member ID."""
    try:
        with _LOCK:
            owner = world_grace_snapshot(repo)
            if owner is None:
                return ()
            cached = _CACHE.get(repo)
            if cached is not None and cached[0] == owner:
                return cached[1]
            result = _read(repo, owner[-1] is not None)
            if world_grace_snapshot(repo) != owner:
                return ()
            _CACHE[repo] = owner, result
            return result
    except _ERRORS:
        return ()

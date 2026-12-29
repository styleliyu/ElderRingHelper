"""Bind a vanilla map reference to an exact acquisition without borrowing article-level clues."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import json
import math
import re
from threading import Lock
from weakref import WeakKeyDictionary

from pydantic import ValidationError

from elden_rag.domain.entry_detail import MapPosition
from elden_rag.storage.detail_repository import DetailReadOnlyRepository
from elden_rag.storage.local_repairs import active_repairs, repair_revision
from elden_rag.storage.map_grace_snapshot import (
    _LOT_SOURCE, _ROOT, _SourceDigests, _digest, _registered, _table, snapshot_identity,
)
from elden_rag.storage.map_points import _file
from elden_rag.storage.map_routes import acquisition_evidence
from elden_rag.storage.world_graces import (
    _CONVERSION, _CONVERSION_XML, _ERRORS, _PARAMS, _REGULATION, _SOURCE, _anchors, _grid, _pixel, _rows, _stamp,
)
from elden_rag.storage.world_landmarks import WorldReference, _local, _reference, _scope, world_landmarks


_LOCAL = _ROOT / "data/sources/p10-acquisition/local-game-v13"
_MANIFEST = _LOCAL / "manifest.json"
_TREASURES = _LOCAL / "treasures.jsonl"
_LOTS = _PARAMS / "ItemLotParam_map.param.xml"
_MANIFEST_SHA = "dec2e8a32b4ed3c9b5342bcf58d5c3943101a2aa08f94984557df0d6d3543edc"
_LOTS_SHA = "65b51392ec892ba10980aa7c78f1d9a28120b89e56973626a093a2405870904b"
_LOCAL_SOURCE = "c715c5e3370b7e4d632f3d47733d59bdc6f017f95cd6c547b9c32c4f19cba452"
_AP_SOURCE = "3fd38b9e995a9dfe453dfb8717fb2103cf83075f259dd3afec0ca6342b629772"
_GATED_SOURCE = "1ae9c449856c11bcf72d32fbcc506915a2a2883f52a4d6684acee1d8aee21121"
# Supplemental cave note bound to the same registered v13 manifest. Never a primary source.
_CAVE_NOTE = "a5ac15e06eb377e9d9287e74b51469ee211d639c6f3e9c5070649c8f0644fbc0"
_KINDS = {"1": "goods", "2": "weapon", "3": "protector", "4": "accessory", "5": "gem"}
_Bindings = dict[WorldReference, tuple[str, str]]
_CACHE: WeakKeyDictionary[DetailReadOnlyRepository, tuple[tuple, _Bindings]] = WeakKeyDictionary()
_LOCK = Lock()


def _snapshot(repo: DetailReadOnlyRepository) -> tuple | None:
    if not (owner := _scope(repo)) or not (evidence := snapshot_identity(repo)):
        return None
    try:
        conversions = _stamp(_CONVERSION), _stamp(_CONVERSION_XML)
    except _ERRORS:
        conversions = None
    return (owner, evidence, repair_revision(repo), frozenset(getattr(repo, "excluded_acquisition_ids", ())),
            _stamp(_SOURCE), _stamp(_MANIFEST), _stamp(_TREASURES), _stamp(_LOTS), conversions)


@dataclass(frozen=True, slots=True)
class _Treasure:
    map_id: str
    part: str | None
    xyz: tuple[float, float, float] | None
    chest: int
    disabled: int


@dataclass(frozen=True, slots=True)
class _Slot:
    member: str
    lot: str
    flag: str
    slot: str
    treasure: _Treasure
    lines: frozenset[int]


def _treasures() -> dict[str, dict[_Treasure, set[int]]]:
    manifest = json.loads(_file(_MANIFEST, _MANIFEST_SHA))
    if (manifest["status"] != "collected" or manifest["scope"] != "local-full"
            or manifest["source_kind"] != "local_original_game"):
        return {}
    record, = [row for row in manifest["files"] if row["path"] == _TREASURES.name]
    raw = _file(_TREASURES, record["sha256"])
    result = defaultdict(lambda: defaultdict(set))
    for n, line in enumerate(raw.splitlines(), 1):
        row = json.loads(line)
        point = row["position"]
        xyz = (point["x"], point["y"], point["z"]) if point else None
        item = _Treasure(row["map_id"], row["part"], xyz, row["in_chest"], row["start_disabled"])
        result[str(row["lot"])][item].add(n)
    return result


def _slots() -> dict[str, _Slot]:
    return _verified_slots(_treasures())


def _verified_slots(treasures: dict[str, dict[_Treasure, set[int]]]) -> dict[str, _Slot]:
    """Verify the whole identity. Numeric item IDs, flag IDs and English names are not unique."""
    xml = _rows(_LOTS, _LOTS_SHA, "ItemLotParam_map")
    table = defaultdict(list)
    for record in _table("flag_lots.tsv"):
        if record["table"] == "map":
            table[record["lot"], record["slot"]].append(record)
    result = {}
    for lot, objects in treasures.items():
        row = xml.get(lot)
        if not row or len(objects) != 1 or int(row["getItemFlagId"]) <= 0:
            continue
        (treasure, lines), = objects.items()
        if (not treasure.part or not treasure.xyz or treasure.chest not in (0, 1, 2)
                or not all(type(n) in (float, int) and math.isfinite(n) for n in treasure.xyz)):
            continue
        valid = [i for i in range(1, 9) if int(row[f"lotItemId{i:02}"]) > 0
                 and int(row[f"lotItemBasePoint{i:02}"]) > 0 and int(row[f"lotItemNum{i:02}"]) > 0]
        if len(valid) != 1:
            continue
        slot = str(valid[0])
        category, item, num = (row[f"lotItem{key}0{slot}"] for key in ("Category", "Id", "Num"))
        flag = row["getItemFlagId"]
        matches = table[lot, slot]
        if category not in _KINDS or len(matches) != 1:
            continue
        ap = matches[0]
        if (ap["category"], ap["item_id"], ap["num"], ap["flag"]) == (category, item, num, flag):
            result[lot] = _Slot(f"er:{_KINDS[category]}:{item}", lot, flag, slot, treasure, frozenset(lines))
    return result


def _bound(row: dict, slot: _Slot, registered: set[str], digests: _SourceDigests) -> bool:
    member, lot, flag = slot.member, slot.lot, slot.flag
    method = "chest" if slot.treasure.chest else "pickup"
    if ((row["entity_id"], row["source_flag_id"], row["acquisition_type"]) != (member, flag, method)
            or row["verification_status"] not in ("pending_region", "verified_item_id_with_derived_region")
            or not acquisition_evidence(row)):
        return False
    keys = digests(row["source_refs"])
    if _LOT_SOURCE not in keys or not (keys - {_CAVE_NOTE}) <= registered:
        return False
    key, source = row["acquisition_id"], row["source_record_id"]
    if key == f"er-ap:{source}:{lot}:{member}":
        return _AP_SOURCE in keys and bool(re.fullmatch("[0-9]+", source))
    if key == f"p10-local:{method}:{lot}:{lot}:{slot.slot}:{member}":
        return _LOCAL_SOURCE in keys and source in {f"treasures.jsonl:{line}" for line in slot.lines}
    return (key == f"p10-event:{method}:{lot}:{lot}:{slot.slot}:{member}"
            and _GATED_SOURCE in keys and source == f"msb_gated_treasures.tsv:{lot}"
            and slot.treasure.disabled == 1)


def _acquisitions(repo: DetailReadOnlyRepository, registered: set[str]) -> dict[_Slot, str]:
    slots = _slots()
    excluded = set(getattr(repo, "excluded_acquisition_ids", ()))
    if plan := active_repairs(repo):
        excluded.update(plan.by_id)
        excluded.update(plan.excluded)
    result = defaultdict(list)
    digests = _SourceDigests()
    for record in repo._ro_conn().execute("""
        SELECT acquisition_id,entity_id,local_param_row_id,source_flag_id,acquisition_type,source_record_id,
               verification_status,source_refs_json FROM acquisitions
        WHERE build_id=? AND acquisition_type IN ('pickup','chest')
    """, (repo.build_id,)):
        row = dict(record)
        slot = slots.get(row["local_param_row_id"])
        if not slot or row["acquisition_id"] in excluded:
            continue
        row["source_refs"] = json.loads(row.pop("source_refs_json"))
        if _bound(row, slot, registered, digests):
            result[slot].append(row["acquisition_id"])
    return {slot: values[0] for slot, values in result.items() if len(values) == 1}


def _pixel_key(point: MapPosition, anchors: dict) -> tuple | None:
    area, gx, gz, variant = map(int, point.map_id[1:].split("_"))
    if variant:
        return None
    grid, xyz = (area, gx, gz), (point.x, point.y, point.z)
    if area in (60, 61):
        candidates = [_pixel(grid, xyz)]
    else:
        candidates = []
        for row in anchors.get(grid, ()):
            moved = tuple(v - float(row["srcPos" + axis]) + float(row["dstPos" + axis])
                          for v, axis in zip(xyz, "XYZ"))
            candidates.append(_pixel(_grid(row, "dst"), moved))
    if not candidates:
        return None
    dest, x, y, height = candidates[0]
    if any(target != dest or max(abs(px - x), abs(py - y), abs(h - height)) > 0.1
           for target, px, py, h in candidates):
        return None
    layer = "M01" if area == 12 else "M10" if dest == 61 else "M00"
    return layer, round(x, 6), round(y, 6), round(height, 6)


def _owners(repo: DetailReadOnlyRepository) -> dict[str, str]:
    rows = repo._ro_conn().execute("""
        SELECT entity_id,identity_id,identity_primary FROM entities WHERE build_id=? AND is_dlc=0
    """, (repo.build_id,)).fetchall()
    primary = defaultdict(list)
    for member, group, head in rows:
        if group and head:
            primary[group].append(member)
    return {member: primary[group][0] if group else member
            for member, group, _ in rows if not group or len(primary[group]) == 1}


def _read(repo: DetailReadOnlyRepository, convert: bool) -> _Bindings:
    db, build = repo._ro_conn(), repo.build_id
    registered = _registered(db, build)
    if (_LOCAL_SOURCE not in registered or _SOURCE.stat().st_size > 1024 * 1024
            or _digest(json.loads(_SOURCE.read_bytes())["sources"]["local_regulation"]) != _REGULATION):
        return {}
    owners = _owners(repo)
    targets = {ref for ref in world_landmarks(repo) if not ref.member_id.startswith("er:place:")
               and owners.get(ref.member_id) == ref.member_id}
    if not targets:
        return {}
    acquired = defaultdict(list)
    for slot, key in _acquisitions(repo, registered).items():
        obj = slot.treasure
        acquired[owners.get(slot.member), obj.map_id, obj.xyz].append((slot.member, key))
    anchors = _anchors() if convert else {}
    result = {}
    ids = sorted({ref.member_id for ref in targets})
    for member, raw in db.execute("""
        SELECT entity_id,json_extract(section_json,'$.data.positions') FROM entry_enrichments
        WHERE build_id=? AND kind='geography' AND visibility='local_only'
          AND entity_id IN (SELECT value FROM json_each(?))
    """, (build, json.dumps(ids))):
        pickups = defaultdict(set)
        refs = defaultdict(set)
        for p in json.loads(raw):
            if not _local(p, build):
                continue
            if p.get("role") == "reference":
                ref = _reference(member, p)
                if ref and ref in targets:
                    refs[ref].add((ref.layer, round(ref.x, 6), round(ref.y, 6), round(p["y"], 6)))
            elif p.get("role") == "pickup":
                try:
                    point = MapPosition.model_validate(p, strict=True)
                except ValidationError:
                    continue
                if pixel := _pixel_key(point, anchors):
                    pickups[pixel].add((member, point.map_id, (point.x, point.y, point.z)))
        for ref, pixels in refs.items():
            if len(pixels) != 1:
                continue
            pixel, = pixels
            if len(pickups[pixel]) == 1:
                matches = acquired[next(iter(pickups[pixel]))]
                if len(matches) == 1:
                    result[ref] = matches[0]
    return result


def landmark_acquisitions(repo: DetailReadOnlyRepository) -> _Bindings:
    """Return article references with a single proven (actual member, acquisition ID) pair."""
    try:
        with _LOCK:
            owner = _snapshot(repo)
            if owner is None:
                return {}
            cached = _CACHE.get(repo)
            if cached is not None and cached[0] == owner:
                return cached[1].copy()
            result = _read(repo, owner[-1] is not None)
            if _snapshot(repo) != owner:
                return {}
            _CACHE[repo] = owner, result
            return result.copy()
    except _ERRORS:
        return {}

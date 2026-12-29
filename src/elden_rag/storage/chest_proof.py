"""Check vanilla chest methods against the two registered treasure exports."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from dataclasses import replace
from pathlib import Path
import re

from elden_rag.storage import landmark_acquisitions as landmarks
from elden_rag.storage import map_grace_snapshot as snapshot
from elden_rag.storage.map_grace_snapshot import _DIR, _ROOT, _table
from elden_rag.storage.map_points import _file
from elden_rag.storage.world_graces import _ERRORS, _rows


_GATED = _ROOT / _DIR / "msb_gated_treasures.tsv"
_GATED_SHA = "66506d37543c59dd3f42f184c55cd4bd143e6bb0dd8732faeddad597fdc519ec"
_Identities = dict[str, tuple[str, str, str]]


def chest_inputs() -> tuple[Path, ...]:
    return (_GATED, snapshot._ROOT / snapshot._DIR / "flag_lots.tsv",
            landmarks._LOTS, landmarks._MANIFEST, landmarks._TREASURES)


def _exclusive_assignments() -> set[tuple[str, str]]:
    # An unplaced sibling can share a flag with the only visible slot.
    lots = _rows(landmarks._LOTS, landmarks._LOTS_SHA, "ItemLotParam_map")
    map_flags = Counter(row["getItemFlagId"] for row in lots.values())
    assignments = _table("flag_lots.tsv")
    flags = Counter(row["flag"] for row in assignments)
    map_lots = Counter(row["lot"] for row in assignments if row["table"] == "map")
    return {
        (row["lot"], row["flag"]) for row in assignments
        if row["table"] == "map" and map_flags[row["flag"]] == flags[row["flag"]] == map_lots[row["lot"]] == 1
    }


def _same_chest(
    rows: list[dict[str, str]], objects: dict[landmarks._Treasure, set[int]],
    gated_parts: Counter, local_parts: Counter,
) -> bool:
    if len(rows) not in (1, 2) or len(objects) != len(rows):
        return False
    rows = sorted(rows, key=lambda row: row["map_id"])
    scenes = sorted(objects, key=lambda obj: obj.map_id)
    if len(rows) == 2:
        base = rows[0]["map_id"]
        if not re.fullmatch(r"m6[01]_[0-9]{2}_[0-9]{2}_00", base):
            return False
        variant = base[:-2] + "10"
        if (rows[1] != dict(rows[0], map_id=variant) or scenes[1] != replace(scenes[0], map_id=variant)
                or objects[scenes[0]] == objects[scenes[1]]):
            return False
    for row, obj in zip(rows, scenes, strict=True):
        part = row["map_id"], row["treasure_part"]
        if (gated_parts[part] != 1 or local_parts[part] != 1 or (obj.map_id, obj.part) != part
                or len(objects[obj]) != 1 or obj.chest != 1 or obj.disabled != 1
                or row["in_chest"] != "1" or row["is_live_check"] != "1" or row["is_corpse"] != "0"):
            return False
    return True


def verified_chest_groups() -> tuple[_Identities, _Identities]:
    """Return single-scene and mirrored chest identities, never a position or prerequisite."""
    try:
        raw = _file(_GATED, _GATED_SHA)
        lines = (line for line in raw.decode("utf-8").splitlines() if line and not line.startswith("#"))
        gated = list(csv.DictReader(lines, delimiter="\t", strict=True))
        groups = defaultdict(list)
        for row in gated:
            groups[row["item_lot_id"]].append(row)
        gated_flags = Counter(row["flag"] for row in gated)
        gated_parts = Counter((row["map_id"], row["treasure_part"]) for row in gated)

        assignments = _exclusive_assignments()
        treasures = landmarks._treasures()
        local_parts = Counter((obj.map_id, obj.part) for objects in treasures.values() for obj in objects)
        candidates = {}
        for lot, rows in groups.items():
            flag = rows[0]["flag"]
            objects = treasures.get(lot, {})
            if (gated_flags[flag] != len(rows) or (lot, flag) not in assignments
                    or not _same_chest(rows, objects, gated_parts, local_parts)):
                continue
            # Collapse identical copies only for slot verification. Landmark binding keeps both scenes.
            obj = min(objects, key=lambda item: item.map_id)
            candidates[lot] = {obj: objects[obj]}
        single, mirrored = {}, {}
        for lot, slot in landmarks._verified_slots(candidates).items():
            if slot.flag == groups[lot][0]["flag"]:
                group = single if len(groups[lot]) == 1 else mirrored
                group[lot] = slot.member, slot.flag, slot.slot
        return single, mirrored
    except _ERRORS:
        return {}, {}

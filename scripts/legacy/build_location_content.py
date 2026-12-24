"""Build local-only geography content from original game placements.

Goblin markers are decoded and compared, never silently treated as vanilla.
No current pointer or input data is modified.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

from elden_rag.ingest.goblin_map import read_dll
from elden_rag.ingest.map_projection import project_landmark
from elden_rag.ingest.player_acquisition import ITEM_LOT_TYPES, read_param

ROOT = Path(__file__).resolve().parents[1]


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def generate(p0: Path, snapshot: Path, params: Path, dll: Path, conversions_path: Path) -> tuple[list[dict], dict]:
    entities = {row["entity_id"]: row for row in rows(p0 / "entities.jsonl")}
    places = defaultdict(list)
    for entity in entities.values():
        if entity["entity_type"] == "location" and entity.get("name_en"):
            places[entity["name_en"].casefold()].append(entity["entity_id"])
    def name(eid):
        entity = entities[eid]
        return entity.get("name_zh") or entity.get("name_en") or eid
    def canonical(english):
        candidates = places.get(english.casefold(), [])
        # Prefer the named place over the grace or map-label duplicate.
        if not candidates:
            return None
        shortest = min(len(value.rsplit(":", 1)[-1]) for value in candidates)
        preferred = [value for value in candidates if len(value.rsplit(":", 1)[-1]) == shortest]
        return preferred[0] if len(preferred) == 1 else None
    links, positions = defaultdict(dict), defaultdict(list)
    def link(left, right, relation, note=None):
        if left and right and left != right:
            links[left][(relation, right, note)] = {"entity_id": right, "name": name(right), "relation": relation, "note": note}
    def position(eid, label, map_id, xyz, role, note, map_layer=None):
        if not eid or not xyz or not all(axis in xyz for axis in ("x", "y", "z")):
            return
        value = {"label": label, "map_id": map_id, **{k: float(xyz[k]) for k in ("x", "y", "z")}, "role": role, "note": note}
        if map_layer:
            value["map_layer"] = map_layer
        if value not in positions[eid]:
            positions[eid].append(value)
    native_graces = defaultdict(list)
    for row in rows(snapshot / "grace-instances.jsonl"):
        if row["map_id"].endswith("_00"):
            native_graces[str(row["entity_id"])].append(row)
    warps = read_param(params / "BonfireWarpParam.param.xml")
    map_places = defaultdict(set)
    for warp in warps.values():
        match = re.fullmatch(r"\[([^\]]+)\]\s*(.+)", warp.get("paramdexName", ""))
        entity_id = "er:place:" + warp["textId1"]
        if entity_id not in entities:
            continue
        english = entities[entity_id].get("name_en") or ""
        place_id = canonical(english) or entity_id
        region_id = canonical(match[1]) if match else None
        link(place_id, region_id, "region", "参数表分区标签")
        link(region_id, place_id, "contains", "地点/赐福；不代表完整区域清单")
        for grace in native_graces[warp["bonfireEntityId"]]:
            # World tiles span multiple named locations. Never assign every item
            # on a tile to one nearby grace. Independent dungeon maps only.
            if int(grace["map_id"][1:3]) not in (60, 61):
                if not any(word in english.casefold() for word in ("entrance", "depths", "boss")):
                    map_places[grace["map_id"]].add(place_id)
            position(place_id, name(entity_id), grace["map_id"], grace.get("position"), "grace", "原版场景内赐福坐标，不等于洞口")
    # Map landmark labels have explicit positions. They are references, not an
    # inferred accessible entrance or a path through multiple vertical layers.
    conversions = rows(conversions_path)
    for point in read_param(params / "WorldMapPointParam.param.xml").values():
        entity_id = "er:place:" + point.get("textId1", "")
        if entity_id not in entities:
            continue
        place_id = canonical(entities[entity_id].get("name_en") or "") or entity_id
        area, gx, gz = (int(point.get(k, 0)) for k in ("areaNo", "gridXNo", "gridZNo"))
        projected = project_landmark(area, gx, gz, {k: float(point.get("pos" + k.upper(), 0)) for k in ("x", "y", "z")}, conversions)
        if projected is None:
            continue
        position(place_id, name(place_id), f"m{projected['area']:02}_{projected['grid_x']:02}_{projected['grid_z']:02}_00",
                 projected,
                 "reference", "原版大地图地标位置；具体入口路线需结合地形",
                 "underground" if area == 12 and gx in (1, 2, 3, 4, 5, 7) else "realm_of_shadow" if projected["area"] == 61 else "lands_between")
    lots = read_param(params / "ItemLotParam_map.param.xml")
    treasures = rows(snapshot / "treasures.jsonl")
    linked_lots, ambiguous_maps = set(), set()
    for treasure in treasures:
        candidates = map_places.get(treasure["map_id"], set())
        if len(candidates) != 1:
            if candidates:
                ambiguous_maps.add(treasure["map_id"])
            continue
        place_id = next(iter(candidates))
        lot = lots.get(str(treasure["lot"]))
        if not lot:
            continue
        for slot in range(1, 9):
            category = ITEM_LOT_TYPES.get(int(lot[f"lotItemCategory{slot:02}"]))
            item_id = f"er:{category}:{lot[f'lotItemId{slot:02}']}"
            if item_id not in entities or int(lot[f"lotItemBasePoint{slot:02}"]) <= 0:
                continue
            method = "宝箱" if treasure.get("in_chest") else "场景宝物"
            note = f"{method}；具体触发条件见获取方式"
            link(place_id, item_id, "item", note)
            link(item_id, place_id, "location", note)
            position(item_id, name(place_id), treasure["map_id"], treasure.get("position"), "pickup", "原版宝物对象坐标；场景内位置")
            linked_lots.add(treasure["lot"])
    # Same-name aliases/graces must land on the same place content, not dead ends.
    for candidates in places.values():
        primary = canonical(entities[candidates[0]]["name_en"])
        if primary is None:
            continue
        for eid in candidates:
            if eid != primary and (primary in links or primary in positions):
                links[eid] = links[primary].copy()
                positions[eid] = positions[primary].copy()
    source = {"source_id": "local_original_game_geography", "kind": "fact", "game_version": "1.17.1",
              "license": "游戏专有内容", "usage_restrictions": "仅限本地使用"}
    output = []
    for eid in sorted(set(links) | set(positions)):
        output.append({"entity_id": eid, "section": {"kind": "geography", "availability": "partial",
            "context": {}, "source_refs": [source], "data": {
                "links": sorted(links[eid].values(), key=lambda row: (row["relation"], row["entity_id"], row["note"] or "")),
                "positions": positions[eid],
                "coverage_note": "已收录有依据的地点和场景宝物。多层归属有歧义、首领奖励和任务条件仍可能缺失，不是全收集清单。"}}})
    markers = read_dll(dll)
    original_lots = {row["lot"] for row in treasures}
    report = {"entries": len(output), "linked_original_lots": len(linked_lots), "ambiguous_maps": sorted(ambiguous_maps),
              "mod_markers": len(markers), "mod_original_lot_intersection": sum(row["lot_type"] == 1 and row["lot_id"] in original_lots for row in markers),
              "mod_positions_imported": 0, "mod_reason": "profile unverified; convergence/convergence3 strings and observed location mismatch",
              "input_sha256": {str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                               for path in (dll, conversions_path, p0 / "entities.jsonl", snapshot / "treasures.jsonl", snapshot / "grace-instances.jsonl", params / "ItemLotParam_map.param.xml", params / "BonfireWarpParam.param.xml", params / "WorldMapPointParam.param.xml")}}
    return output, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--conversions", type=Path, required=True, help="Original WorldMapLegacyConvParam JSONL")
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("output exists; choose a new candidate directory")
    content, report = generate(ROOT / "artifacts/rag/p10/p3/priority-expansion-v1/package-v6/p0",
        ROOT / "data/sources/p10-acquisition/local-game-v13", ROOT / "data/sources/eldenring-local-params/regulation-bin", args.dll, args.conversions)
    args.output.mkdir(parents=True)
    (args.output / "sections.json").write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "input_sha256"}, ensure_ascii=False))


if __name__ == "__main__":
    main()

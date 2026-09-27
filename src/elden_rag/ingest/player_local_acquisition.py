"""Scoped acquisition evidence from the user's original, read-only game archives."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
from pathlib import Path

from elden_rag.domain.p0 import Acquisition
from elden_rag.ingest.player_acquisition import (
    ITEM_LOT_TYPES, _record, award_lot_groups, file_hash, lot_groups,
    placement_grace_reference, read_param, read_tsv,
)


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def verify_local_snapshot(root: Path, project: Path) -> dict:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (manifest.get("source_kind") != "local_original_game" or manifest.get("scope") != "local-full"
            or manifest.get("license") != "游戏专有内容" or manifest.get("status") != "collected"):
        raise ValueError("unapproved or incomplete local game snapshot")
    bound = set()
    for row in manifest["files"]:
        path = (root / row["path"]).resolve()
        if not path.is_relative_to(root.resolve()) or row["path"] in bound:
            raise ValueError("unsafe or duplicate local snapshot file")
        bound.add(row["path"])
        if file_hash(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
            raise ValueError("local snapshot file changed")
    if not {"npc-instances.jsonl", "treasures.jsonl", "event-awards.jsonl", "asset-manifest.jsonl", "parse-errors.jsonl", "dialogue-commands.jsonl"} <= bound:
        raise ValueError("local snapshot required file is not bound")
    if read_rows(root / "parse-errors.jsonl"):
        raise ValueError("local snapshot has unreviewed parsing errors")
    if manifest["archive_headers"]["regulation.bin"] != file_hash(project / "data/sources/eldenring-local-params/regulation.bin"):
        raise ValueError("local game snapshot differs from parameter version")
    for inputs in (manifest["tools"], manifest["generators"]):
        for name, digest in inputs.items():
            path = (project / name).resolve()
            if not path.is_relative_to(project.resolve()) or file_hash(path) != digest:
                raise ValueError("local extraction tool changed")
    assets = {row["path"]: row["sha256"] for row in read_rows(root / "asset-manifest.jsonl")}
    optional_assets = ("grace-instances.jsonl", "direct-items.jsonl", "dialogue-calls.jsonl", "event-links.jsonl", "event-initializers.jsonl")
    for name in ("npc-instances.jsonl", "treasures.jsonl", "event-awards.jsonl", "dialogue-commands.jsonl", *(name for name in optional_assets if name in bound)):
        for row in read_rows(root / name):
            if assets.get(row["asset_path"]) != row["asset_sha256"]:
                raise ValueError("local evidence differs from archive asset manifest")
            if row.get("target_asset_path") and assets.get(row["target_asset_path"]) != row["target_asset_sha256"]:
                raise ValueError("local event target differs from archive asset manifest")
            for call in row.get("argument_call_chain", ()):
                if assets.get(call["asset_path"]) != call["asset_sha256"]:
                    raise ValueError("local event caller differs from archive asset manifest")
    return manifest


def collect_local_acquisitions(*, existing: list[dict], entities: list[dict], param_root: Path,
                               snapshot: Path, local_snapshot: Path, project: Path, regulation_ref: dict,
                               path_targets: set[str], location_targets: set[str]) -> tuple[list[dict], dict]:
    manifest = verify_local_snapshot(local_snapshot, project)
    catalog = {row["entity_id"]: row for row in entities}
    map_lots = read_param(param_root / "ItemLotParam_map.param.xml")
    enemy_lots = read_param(param_root / "ItemLotParam_enemy.param.xml")
    npc = read_param(param_root / "NpcParam.param.xml")
    warps = read_param(param_root / "BonfireWarpParam.param.xml")
    coordinates = read_tsv(snapshot / "greenfield/item_grace_coords.tsv")
    native_graces = local_snapshot / "grace-instances.jsonl"
    if native_graces.is_file():
        by_entity = defaultdict(list)
        for row in read_rows(native_graces):
            by_entity[str(row["entity_id"])].append(row)
        for warp in warps.values():
            placements = by_entity[warp["bonfireEntityId"]]
            detailed = [row for row in placements if row["map_id"].endswith("_00")]
            place = catalog.get("er:place:" + warp["textId1"])
            if len(detailed) != 1 or not place:
                continue
            coordinates = [row for row in coordinates if not (row["kind"] == "grace" and row["key"] == warp["eventflagId"])]
            coordinates.append({"kind": "grace", "key": warp["eventflagId"], "map_id": detailed[0]["map_id"],
                                "name": place.get("name_en"), **{axis: warp["pos" + axis.upper()] for axis in ("x", "y", "z")}})
    source = {"source_id": "p10_local_original_game", "kind": "fact",
              "path": local_snapshot.relative_to(project).as_posix(),
              "revision": "sha256:" + file_hash(local_snapshot / "manifest.json"),
              "captured_at": manifest["captured_at"], "game_version": manifest["game_version"],
              "license": manifest["license"], "usage_restrictions": manifest["usage_restrictions"]}
    coordinate_ref = {"source_id": "p10_archipelago_vanilla_tables", "kind": "fact",
                      "path": (snapshot / "greenfield/item_grace_coords.tsv").relative_to(project).as_posix(),
                      "revision": "b8173e6a6e3e58137ee11ffd8d6b3a91148917cb", "captured_at": "2026-09-27",
                      "game_version": None, "license": "MIT", "usage_restrictions": "Local position reference only"}
    text_refs = []
    for entity in entities:
        if entity["entity_type"] == "location":
            for ref in entity["source_refs"]:
                if ref["source_id"] in {"local_game_zh_text", "local_game_en_text"} and ref not in text_refs:
                    text_refs.append(ref)
    instances = defaultdict(list)
    for row in read_rows(local_snapshot / "npc-instances.jsonl"):
        if str(row["npc_param_id"]) in npc:
            instances[str(row["npc_param_id"])].append(row)
    anchors, root_positions = {}, defaultdict(list)
    for index, row in enumerate(read_rows(local_snapshot / "treasures.jsonl"), start=1):
        base = int(row["lot"])
        if str(base) not in map_lots:
            continue
        kind = "chest" if row["in_chest"] else "pickup"
        anchors[(base, kind)] = f"treasures.jsonl:{index}"
        if row["position"]:
            root_positions[base].append(row)
    for index, row in enumerate(read_rows(local_snapshot / "event-awards.jsonl"), start=1):
        if str(row["lot"]) in map_lots:
            anchors[(int(row["lot"]), "unknown")] = f"event-awards.jsonl:{index}"
    for owner_id, positions in instances.items():
        base = int(npc[owner_id]["itemLotId_map"])
        if str(base) in map_lots and base > 0:
            anchors[(base, "enemy_drop")] = "NpcParam:" + owner_id
            root_positions[base].extend(positions)
    groups = award_lot_groups(map_lots, {base for base, _ in anchors})
    output = {row["acquisition_id"]: dict(row) for row in existing}
    if len(output) != len(existing):
        raise ValueError("duplicate existing acquisition IDs")
    present = {(r["acquisition_type"], r["local_param_row_id"], r["entity_id"]) for r in existing}
    counts = Counter()
    direct_path = local_snapshot / "direct-items.jsonl"
    if direct_path.is_file():
        bound = {row["path"] for row in manifest["files"]}
        if not {"direct-items.jsonl", "gesture-params.jsonl"} <= bound:
            raise ValueError("direct award inputs are not bound")
        gestures = {row["id"]: row for row in read_rows(local_snapshot / "gesture-params.jsonl")}
        direct_types = {0: "weapon", 1: "protector", 2: "accessory", 3: "goods"}
        for index, evidence in enumerate(read_rows(direct_path), start=1):
            if evidence["bank"] != 2003 or evidence["instruction_id"] not in {43, 71}:
                continue
            if evidence["instruction_id"] == 43:
                prefix, item = direct_types.get(evidence["item_type"]), evidence["value"]
            else:
                prefix, item = "goods", gestures.get(evidence["value"], {}).get("itemId")
            entity_id = f"er:{prefix}:{item}"
            if entity_id not in path_targets or entity_id not in catalog:
                continue
            # The item parameter ID is retained; it is not an ItemLot row/flag.
            row = _record(key=f"p10-local-direct:{index}:{entity_id}", entity_id=entity_id,
                          kind="unknown", param_id=str(item), source_row=f"direct-items.jsonl:{index}",
                          refs=[regulation_ref, source], prerequisites=[{
                              "summary_zh": "原版事件直接给予物品或动作；触发条件、发放数量与完整前置条件尚未核验",
                              "mapping_status": "unmapped"}])
            row["source_tags"] = [f"event_command:{evidence['bank']}:{evidence['instruction_id']}",
                                  f"event_map:{evidence['map_id']}"]
            output[row["acquisition_id"]] = row
            counts["added_direct_award"] += 1
    if "er:goods:251" in path_targets:
        goods_path = project / "data/sources/eldenring-local-params/extracted/EquipParamGoods.param.xml"
        goods = read_param(goods_path)
        full, empty = goods.get("250", {}), goods.get("251", {})
        known_full = any(row["entity_id"] == "er:goods:250" for row in existing)
        if (known_full and full.get("replaceItemId") == "251" and empty.get("replaceItemId") == "250"
                and full.get("isConsume") == "1" and empty.get("isConsume") == "0"
                and full.get("replaceCategory") == empty.get("replaceCategory") == "0"):
            goods_ref = {**regulation_ref, "path": goods_path.relative_to(project).as_posix(),
                         "revision": "sha256:" + file_hash(goods_path)}
            row = _record(key="p10-local-replacement:250:251", entity_id="er:goods:251", kind="unknown",
                          param_id="250", source_row="EquipParamGoods:250:replaceItemId",
                          refs=[goods_ref], source_entity="er:goods:250", prerequisites=[{
                              "summary_zh": "由可使用的灵药圣杯瓶（道具250）消耗后替换为道具251；回复与其他使用条件尚未完整核验",
                              "mapping_status": "unmapped"}])
            row["source_tags"] = ["goods_replacement:250:251", "inventory_state:empty"]
            output[row["acquisition_id"]] = row
            counts["added_inventory_replacement"] += 1
    for (base, kind), evidence in sorted(anchors.items()):
        for lot_id in groups[base]:
            lot = map_lots[lot_id]
            for slot in range(1, 9):
                suffix = f"{slot:02}"
                if int(lot["lotItemNum" + suffix]) <= 0 or int(lot["lotItemBasePoint" + suffix]) <= 0:
                    continue
                entity_id = f"er:{ITEM_LOT_TYPES.get(int(lot['lotItemCategory' + suffix]))}:{lot['lotItemId' + suffix]}"
                if entity_id not in path_targets or entity_id not in catalog or (kind, lot_id, entity_id) in present:
                    continue
                row = _record(key=f"p10-local:{kind}:{base}:{lot_id}:{slot}:{entity_id}", entity_id=entity_id,
                              kind=kind, param_id=lot_id, source_row=evidence, refs=[regulation_ref, source],
                              prerequisites=[{"summary_zh": "原版宝物、NPC或事件发放记录；出现条件与完整前置条件尚未核验",
                                              "mapping_status": "unmapped"}])
                row["source_flag_id"] = lot["getItemFlagId"] if int(lot["getItemFlagId"]) > 0 else None
                row["source_tags"] = [f"map_award_root:{base}"]
                output[row["acquisition_id"]] = row
                present.add((kind, lot_id, entity_id))
                counts["added_" + kind] += 1
    cache = {}

    def reference(position: dict) -> str | None:
        xyz = position["position"]
        key = (position["map_id"], xyz["x"], xyz["y"], xyz["z"])
        if key not in cache:
            cache[key] = placement_grace_reference(
                placement={"map_id": position["map_id"], **{"pos_" + axis: str(xyz[axis]) for axis in ("x", "y", "z")}},
                coordinates=coordinates, warps=warps, catalog=catalog, allow_world_tiles=True)
        return cache[key]

    owner_locations = {owner: {value for row in rows if (value := reference(row))} for owner, rows in instances.items()}
    root_locations = {root: {value for row in rows if (value := reference(row))} for root, rows in root_positions.items()}
    enemy_groups = lot_groups(npc, enemy_lots)
    parents = defaultdict(set)
    for base, members in groups.items():
        for member in members:
            parents[member].add(base)
    for row in output.values():
        if row["entity_id"] not in location_targets or row["location"] is not None:
            continue
        locations = set()
        if row["acquisition_type"] == "enemy_drop":
            for tag in row["source_tags"]:
                if not tag.startswith("npc_param:"):
                    continue
                owner_id = tag.split(":", 1)[1]
                owner = npc.get(owner_id)
                if not owner:
                    continue
                linked = row["local_param_row_id"] in (
                    enemy_groups.get(owner["itemLotId_enemy"], set()) if row["acquisition_id"].startswith("p10-enemy:")
                    else groups.get(int(owner["itemLotId_map"]), ()))
                if linked:
                    locations.update(owner_locations.get(owner_id, set()))
        if not row["acquisition_id"].startswith(("p10-enemy:", "p10-local-direct:", "p10-local-replacement:")) and row["acquisition_type"] in {"enemy_drop", "pickup", "chest", "unknown"}:
            for parent in parents[row["local_param_row_id"]]:
                locations.update(root_locations.get(parent, set()))
        if locations:
            row["location"] = "；".join(sorted(locations))
            row["source_refs"] = [*row["source_refs"], *[ref for ref in (source, coordinate_ref, *text_refs) if ref not in row["source_refs"]]]
            counts["drop_locations_added" if row["acquisition_type"] == "enemy_drop" else "other_locations_added"] += 1
    records = [Acquisition.model_validate(row).model_dump(mode="json") for row in sorted(output.values(), key=lambda r: r["acquisition_id"])]
    return records, {"added_records": len(records) - len(existing), "counts": dict(counts),
                     "npc_instances": sum(len(v) for v in instances.values()), "position_candidates": len(cache),
                     "semantic_coverage_complete": False}

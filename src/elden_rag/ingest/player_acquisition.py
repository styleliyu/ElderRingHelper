"""Offline P10 acquisition mappings with explicit source and coverage gaps."""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Mapping
import xml.etree.ElementTree as ET

from elden_rag.domain.p0 import Acquisition
from elden_rag.domain.recipes import Recipe


ITEM_LOT_TYPES = {1: "goods", 2: "weapon", 3: "protector", 4: "accessory", 5: "gem"}
SHOP_TYPES = {0: "weapon", 1: "protector", 2: "accessory", 3: "goods", 4: "gem"}
MATERIAL_TYPES = {0: "weapon", 1: "protector", 2: "accessory", 4: "goods", 8: "gem"}
REVISION = "b8173e6a6e3e58137ee11ffd8d6b3a91148917cb"


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_param(path: Path) -> dict[str, dict[str, str]]:
    root = ET.parse(path).getroot()
    defaults = {field.attrib["name"]: field.get("defaultValue", "") for field in root.findall("./fields/field")}
    return {row.attrib["id"]: defaults | row.attrib for row in root.findall("./rows/row")}


def read_tsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as stream:
        return list(csv.DictReader((line for line in stream if line.strip() and not line.startswith("#")), delimiter="\t"))


def verify_snapshot(root: Path, *, required: tuple[str, ...] = ()) -> dict:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("revision") != REVISION or manifest.get("license") != "MIT" or manifest.get("scope") != "local-full":
        raise ValueError("unapproved snapshot revision, license or scope")
    paths = set()
    for record in manifest["files"]:
        path = (root / record["path"]).resolve()
        if not path.is_relative_to(root.resolve()) or record["path"] in paths:
            raise ValueError("unsafe or duplicate snapshot file")
        paths.add(record["path"])
        if file_hash(path) != record["sha256"] or path.stat().st_size != record["bytes"]:
            raise ValueError(f"snapshot file changed: {record['path']}")
    if not (root / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"):
        raise ValueError("snapshot license text is absent")
    if "LICENSE" not in paths or any(name not in paths for name in required):
        raise ValueError("required source file is not bound by the snapshot manifest")
    return manifest


def _source(snapshot: Path, filename: str, project: Path) -> dict:
    return {
        "source_id": "p10_archipelago_vanilla_tables", "kind": "fact",
        "path": (snapshot / "greenfield" / filename).relative_to(project).as_posix(),
        "revision": REVISION, "captured_at": "2026-09-27", "game_version": None, "license": "MIT",
        "usage_restrictions": "仅限本地原版事实核验；不采用随机化规则，不分发游戏资产；映射缺口不得当作无条件。",
    }


def _record(*, key: str, entity_id: str, kind: str, param_id: str, source_row: str,
            refs: list[dict], location: str | None = None, source_entity: str | None = None,
            requirements: list | None = None, prerequisites: list | None = None,
            repeatable: bool | None = None) -> dict:
    return {
        "schema_version": 1, "acquisition_id": key, "entity_id": entity_id,
        "acquisition_type": kind, "local_param_row_id": param_id, "source_record_id": source_row,
        "source_flag_id": None, "region": None, "location": location, "source_entity": source_entity,
        "requirements": requirements, "prerequisites": prerequisites, "earliest_stage": None,
        "is_repeatable": repeatable, "source_tags": [], "verification_status": "pending_region",
        "source_refs": refs,
    }


def shop_requirements(row: Mapping[str, str]) -> list[dict] | None:
    # A Param value is a rune price only for the explicit rune cost type.
    if int(row["costType"]) != 0 or int(row["value"]) < 0:
        return None
    price = int(row["value"])
    summary = f"标价 {price} 卢恩"
    if price == 0:
        summary += "；交换或归还条件尚未核验"
    return [{"summary_zh": summary, "quantity": price,
             "currency": "runes", "evidence_id": f"ShopLineupParam:{row['id']}:value"}]


def shop_trade_requirements(row: Mapping[str, str], materials: Mapping[str, Mapping[str, str]],
                            catalog: Mapping[str, Mapping[str, Any]]) -> list[dict] | None:
    material = materials.get(row.get("mtrlId", "-1"))
    if material is None:
        return None
    requirements = []
    for slot in range(1, 7):
        suffix = f"{slot:02}"
        item_id = int(material["materialId" + suffix])
        if item_id < 0:
            continue
        prefix = MATERIAL_TYPES.get(int(material["materialCate" + suffix]))
        entity_id = f"er:{prefix}:{item_id}"
        quantity = int(material["itemNum" + suffix])
        entity = catalog.get(entity_id)
        if entity is None or quantity <= 0 or not (entity.get("name_zh") or entity.get("name_en")):
            return None
        requirements.append({"summary_zh": f"交换需要 {entity.get('name_zh') or entity['name_en']} × {quantity}",
                             "entity_id": entity_id, "quantity": quantity,
                             "evidence_id": f"EquipMtrlSetParam:{row['mtrlId']}:{slot}"})
    return requirements or None


def lot_groups(npc: Mapping[str, Mapping[str, str]], lots: Mapping[str, Any]) -> dict[str, set[str]]:
    """Revalidate the vanilla group boundaries documented by enemy_drops.tsv.

    A group ends at the first absent row or another NPC's explicitly referenced
    base. Numeric proximity by itself is not an ownership mapping.
    """
    roots = {int(row["itemLotId_enemy"]) for row in npc.values() if int(row["itemLotId_enemy"]) >= 0}
    groups = {}
    for base in roots:
        members = set()
        current = base
        while str(current) in lots and (current == base or current not in roots):
            members.add(str(current))
            current += 1
        groups[str(base)] = members
    return groups


def collect_acquisitions(*, existing: list[dict], entities: list[dict], param_root: Path,
                         snapshot: Path, project: Path, regulation_ref: dict,
                         reviewed_drops: list[dict]) -> tuple[list[dict], dict, list[dict]]:
    verify_snapshot(snapshot, required=("greenfield/shop_rows.tsv", "greenfield/enemy_drops.tsv"))
    catalog = {row["entity_id"]: row for row in entities}
    shops = read_param(param_root / "ShopLineupParam.param.xml")
    materials = read_param(param_root / "EquipMtrlSetParam.param.xml")
    lots = read_param(param_root / "ItemLotParam_enemy.param.xml")
    npc = read_param(param_root / "NpcParam.param.xml")
    groups = lot_groups(npc, lots)
    output = {row["acquisition_id"]: dict(row) for row in existing}
    if len(output) != len(existing):
        raise ValueError("duplicate original acquisition IDs")
    issues: list[dict] = []
    counts: Counter = Counter()
    accepted_shop_ids: set[str] = set()
    shop_ref = _source(snapshot, "shop_rows.tsv", project)
    for index, source in enumerate(read_tsv(snapshot / "greenfield/shop_rows.tsv"), start=1):
        row = shops.get(source["row_id"])
        fields = (("equipId", "equip_id"), ("equipType", "equip_type"), ("value", "value"),
                  ("sellQuantity", "sell_qty"), ("eventFlag_forRelease", "release_flag"))
        if row is None or any(row[local] != source[remote] for local, remote in fields):
            issues.append({"source": "shop_rows.tsv", "row": index, "status": "conflict", "reason": "local_parameter_mismatch"})
            continue
        prefix = SHOP_TYPES.get(int(row["equipType"]))
        entity_id = f"er:{prefix}:{row['equipId']}"
        if entity_id not in catalog:
            issues.append({"source": "shop_rows.tsv", "row": index, "status": "unmapped", "entity_id": entity_id})
            continue
        accepted_shop_ids.add(source["row_id"])
        trade_requirements = shop_trade_requirements(row, materials, catalog)
        if int(row["value"]) == 0 and trade_requirements is None:
            # The source explicitly includes returns/trades in its detect table.
            # A zero price cannot mint a new purchase acquisition.
            counts["zero_price_trade_pending"] += 1
            issues.append({"source": "shop_rows.tsv", "row": index, "status": "unreviewed",
                           "entity_id": entity_id, "reason": "zero_price_trade_identity"})
            continue
        release = int(row["eventFlag_forRelease"])
        # Zero release flags do not rule out access/menu/quest gates.
        prerequisites = ([{"summary_zh": "此商品存在解锁条件，具体任务条件尚未核验", "mapping_status": "unmapped"}]
                         if release > 0 else None)
        kind = "merchant"
        if trade_requirements and all("Remembrance" in str(catalog[item["entity_id"]].get("name_en"))
                                      for item in trade_requirements):
            kind = "remembrance_exchange"
        requirements = trade_requirements
        price = shop_requirements(row)
        if price and int(row["value"]) > 0:
            requirements = [*(requirements or []), *price]
        entry = _record(key=f"p10-shop:{source['row_id']}:{entity_id}", entity_id=entity_id,
                        kind=kind, param_id=source["row_id"], source_row=f"shop_rows.tsv:{index}",
                        refs=[regulation_ref, shop_ref],
                        requirements=requirements, prerequisites=prerequisites,
                        repeatable=True if int(row["sellQuantity"]) == -1 else None)
        output[entry["acquisition_id"]] = entry
        counts["shop_mapped"] += 1
        if trade_requirements:
            counts["shop_material_exchange_mapped"] += 1
        counts["shop_location_withheld"] += 1
    for entry in output.values():
        if entry["acquisition_id"].startswith("p10-") or entry["acquisition_type"] != "merchant":
            continue
        row = shops.get(entry["local_param_row_id"])
        if row is None or entry["local_param_row_id"] not in accepted_shop_ids:
            continue
        expected_id = f"er:{SHOP_TYPES.get(int(row['equipType']))}:{row['equipId']}"
        if entry["entity_id"] != expected_id:
            raise ValueError("original merchant record conflicts with local item identity")
        if entry["requirements"] is None:
            material_requirements = shop_trade_requirements(row, materials, catalog)
            price = shop_requirements(row)
            entry["requirements"] = material_requirements
            if price and (int(row["value"]) > 0 or not material_requirements):
                entry["requirements"] = [*(material_requirements or []), *price]
        if entry["is_repeatable"] is None and int(row["sellQuantity"]) == -1:
            entry["is_repeatable"] = True
        if shop_ref not in entry["source_refs"]:
            entry["source_refs"] = [*entry["source_refs"], shop_ref]
        counts["original_merchants_enriched"] += 1

    reviewed_owners: dict[str, set[str]] = defaultdict(set)
    for relation in reviewed_drops:
        for param_id in relation["npc_param_ids"]:
            reviewed_owners[param_id].add(relation["creature_entity_id"])
    enemy_ref = _source(snapshot, "enemy_drops.tsv", project)
    for index, source in enumerate(read_tsv(snapshot / "greenfield/enemy_drops.tsv"), start=1):
        row = lots.get(source["lot"])
        owner = npc.get(source["npc_id"])
        slot = int(source["slot"])
        if row is None or owner is None or not 1 <= slot <= 8:
            reason = "missing_local_parameter_or_invalid_slot"
        else:
            suffix = f"{slot:02}"
            valid = (int(row["lotItemCategory" + suffix]) == int(source["category"])
                     and int(row["lotItemId" + suffix]) == int(source["item_id"])
                     and int(row["lotItemNum" + suffix]) == int(source["num"])
                     and int(row["lotItemNum" + suffix]) > 0 and int(row["lotItemBasePoint" + suffix]) > 0)
            reason = "slot_mismatch" if not valid else (
                "group_ownership_conflict" if source["lot"] not in groups.get(owner["itemLotId_enemy"], set()) else ""
            )
        if reason:
            counts[reason] += 1
            issues.append({"source": "enemy_drops.tsv", "row": index, "status": "unreviewed", "reason": reason})
            continue
        prefix = ITEM_LOT_TYPES.get(int(source["category"]))
        entity_id = f"er:{prefix}:{source['item_id']}"
        if entity_id not in catalog:
            counts["enemy_entity_unmapped"] += 1
            issues.append({"source": "enemy_drops.tsv", "row": index, "status": "unmapped", "entity_id": entity_id})
            continue
        owners = reviewed_owners[source["npc_id"]]
        source_entity = next(iter(owners)) if len(owners) == 1 else None
        # Neither NpcParam.nameId nor an unflagged lot proves a unique named
        # character, physical placement, respawn behavior, or no prerequisites.
        key = f"p10-enemy:{source_entity or 'unmapped'}:{source['lot']}:{slot}:{entity_id}"
        entry = _record(key=key, entity_id=entity_id, kind="enemy_drop", param_id=source["lot"],
                        source_row=f"enemy_drops.tsv:{index}", refs=[regulation_ref, enemy_ref],
                        source_entity=source_entity)
        previous = output.get(key)
        if previous is not None:
            # Placement rows may repeat the same validated parameter linkage.
            tag = f"npc_param:{source['npc_id']}"
            if tag not in previous["source_tags"]:
                previous["source_tags"].append(tag)
            counts["duplicate_enemy_parameter_link"] += 1
            continue
        entry["source_tags"] = [f"npc_param:{source['npc_id']}"]
        output[key] = entry
        counts["enemy_mapped"] += 1

    validated = []
    for record in sorted(output.values(), key=lambda item: item["acquisition_id"]):
        validated.append(Acquisition.model_validate(record).model_dump(mode="json"))
    old_entities = {row["entity_id"] for row in existing}
    summary = {"original_records": len(existing), "records": len(validated),
               "added_records": len(validated) - len(existing), "mapped_entities": len({r["entity_id"] for r in validated}),
               "additional_entities": sorted({r["entity_id"] for r in validated} - old_entities),
               "counts": dict(counts), "issues": len(issues), "semantic_coverage_complete": False,
               "limitations": ["grouped lot boundaries revalidated against local NPC roots; conflicts excluded",
                               "shop block region inheritance is contradicted by merchant_shops.tsv; new locations withheld",
                               "zero-price rows without a validated material cost do not mint new acquisitions",
                               "shop access and enemy placement/respawn gates remain unknown",
                               "parameter presence is not proof of in-game obtainability"]}
    return validated, summary, issues


def recipe_acquisitions(recipes: tuple[Recipe, ...], *, entity_ids: set[str],
                        source_refs: list[dict]) -> list[dict]:
    """Project reviewed material quantities; keep access and unlock gaps explicit."""
    records = []
    for recipe in recipes:
        if recipe.output_entity_id not in entity_ids:
            # Supplemental ammunition is already projected by DetailSQLiteBuilder.
            # P0 cannot reference it before that builder adds the reviewed entities.
            continue
        requirements = [{"summary_zh": f"{item.name_zh or item.name_en} × {item.quantity}",
                         "entity_id": item.entity_id, "quantity": item.quantity,
                         "output_quantity": recipe.output_quantity,
                         "evidence_id": recipe.recipe_id} for item in recipe.ingredients]
        if recipe.unlock_status == "mapped":
            summary = "需要解锁物品；其他制作条件尚未核验"
        elif recipe.unlock_status == "unmapped":
            summary = "此配方存在解锁条件，具体解锁物品尚未核验"
        else:
            summary = "此配方未记录额外解锁旗标；其他制作条件尚未核验"
        prerequisite = {"summary_zh": summary, "mapping_status": recipe.unlock_status,
                        "recipe_id": recipe.recipe_id}
        if recipe.unlock_entity_id:
            prerequisite["entity_id"] = recipe.unlock_entity_id
        row = _record(key=f"p10-crafting:{recipe.recipe_id}", entity_id=recipe.output_entity_id,
                      kind="crafting", param_id=recipe.recipe_id.rsplit(":", 1)[-1],
                      source_row=recipe.recipe_id, refs=source_refs, requirements=requirements,
                      prerequisites=[prerequisite])
        records.append(Acquisition.model_validate(row).model_dump(mode="json"))
    return records


def boss_reward_acquisitions(*, snapshot: Path, project: Path, param_root: Path,
                             entity_ids: set[str], regulation_ref: dict) -> tuple[list[dict], list[dict]]:
    """Read literal boss award mappings; reject changed reward flags and empty slots."""
    relative = "greenfield/eldenring/tables/boss_reward_lots.py"
    verify_snapshot(snapshot, required=(relative,))
    path = snapshot / relative
    mappings = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and
                                               target.id == "BOSS_REWARD_LOT" for target in node.targets):
            mappings = ast.literal_eval(node.value)
    if not isinstance(mappings, dict) or not mappings:
        raise ValueError("boss reward literal mapping is absent")
    lots = read_param(param_root / "ItemLotParam_map.param.xml")
    ref = _source(snapshot, "eldenring/tables/boss_reward_lots.py", project)
    records, issues = [], []
    for flag, lot_id in sorted(mappings.items()):
        lot = lots.get(str(lot_id))
        if lot is None or lot["getItemFlagId"] != str(flag):
            issues.append({"source": relative, "reward_flag": flag, "lot_id": lot_id,
                           "status": "conflict", "reason": "local_reward_flag_mismatch"})
            continue
        for slot in range(1, 9):
            suffix = f"{slot:02}"
            item_id = int(lot["lotItemId" + suffix])
            if item_id <= 0 or int(lot["lotItemNum" + suffix]) <= 0 or int(lot["lotItemBasePoint" + suffix]) <= 0:
                continue
            prefix = ITEM_LOT_TYPES.get(int(lot["lotItemCategory" + suffix]))
            entity_id = f"er:{prefix}:{item_id}"
            if entity_id not in entity_ids:
                issues.append({"source": relative, "lot_id": lot_id, "slot": slot,
                               "entity_id": entity_id, "status": "unmapped"})
                continue
            row = _record(key=f"p10-boss-reward:{lot_id}:{slot}:{entity_id}", entity_id=entity_id,
                          kind="boss_reward", param_id=str(lot_id), source_row=f"BOSS_REWARD_LOT:{flag}",
                          refs=[regulation_ref, ref], prerequisites=[{
                              "summary_zh": "需触发首领奖励；具体首领身份、地点与完整前置条件尚未核验",
                              "mapping_status": "unmapped",
                          }])
            records.append(Acquisition.model_validate(row).model_dump(mode="json"))
    return records, issues


def event_lot_groups(lots: Mapping[str, Mapping[str, str]], roots: set[int]) -> dict[int, tuple[str, ...]]:
    """Only extend an explicit root through contiguous rows with the same positive flag."""
    groups = {}
    for base in sorted(roots):
        first = lots.get(str(base))
        if first is None:
            continue
        flag = first["getItemFlagId"]
        members = [str(base)]
        current = base + 1
        while int(flag) > 0 and str(current) in lots and current not in roots:
            if lots[str(current)]["getItemFlagId"] != flag:
                break
            members.append(str(current))
            current += 1
        groups[base] = tuple(members)
    return groups


def award_lot_groups(lots: Mapping[str, Mapping[str, str]], roots: set[int]) -> dict[int, tuple[str, ...]]:
    """Follow an explicit award through consecutive rows, retaining each row's own flag.

    ItemLot rolls continue at ID+1 regardless of the acquisition flag. Another
    explicit root is a conservative boundary here; a gap always ends the batch.
    This differs from the older same-flag candidate grouping above.
    """
    groups = {}
    for base in sorted(roots):
        members = []
        current = base
        while str(current) in lots and (current == base or current not in roots):
            members.append(str(current))
            current += 1
        groups[base] = tuple(members)
    return groups


def measured_grace_locations(*, nearest: list[dict], coordinates: list[dict],
                             warps: Mapping[str, Mapping[str, str]],
                             catalog: Mapping[str, Mapping[str, Any]]) -> tuple[dict[str, str], dict]:
    """Match one physical position to one named local warp; never resolve by name alone.

    The distance is a map-local straight-line reference, not a traversable route.
    In particular, a boss-arena fallback or a shared flag cannot locate a reward.
    """
    items, graces, warp_flags = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in coordinates:
        if row["kind"] == "item":
            items[row["key"]].append(row)
        elif row["kind"] == "grace":
            graces[row["key"]].append(row)
    for row in warps.values():
        warp_flags[row["eventflagId"]].append(row)
    nearest_flags = Counter(row["flag"] for row in nearest)
    locations, counts = {}, Counter()
    for row in nearest:
        flag, grace_key = row["flag"], row["grace_key"]
        if row["via"]:
            counts["derived_position_withheld"] += 1
            continue
        if nearest_flags[flag] != 1 or any(len(values) != 1 for values in (
            items[flag], graces[grace_key], warp_flags[grace_key],
        )):
            counts["ambiguous_or_missing_position"] += 1
            continue
        item, grace, warp = items[flag][0], graces[grace_key][0], warp_flags[grace_key][0]
        place = catalog.get("er:place:" + warp["textId1"])
        if item["map_id"] != grace["map_id"]:
            counts["different_coordinate_maps"] += 1
            continue
        if (place is None or place.get("entity_type") != "location" or not place.get("name_zh")
                or place.get("name_en") != row["grace_name"] or grace["name"] != row["grace_name"]):
            counts["warp_identity_conflict"] += 1
            continue
        item_xyz = tuple(float(item[name]) for name in ("x", "y", "z"))
        grace_xyz = tuple(float(grace[name]) for name in ("x", "y", "z"))
        warp_xyz = tuple(float(warp[name]) for name in ("posX", "posY", "posZ"))
        if not all(math.isfinite(value) for value in (*item_xyz, *grace_xyz, *warp_xyz)):
            counts["nonfinite_coordinates"] += 1
            continue
        if math.dist(grace_xyz, warp_xyz) > 0.01:
            counts["local_warp_position_conflict"] += 1
            continue
        distance = math.dist(item_xyz, grace_xyz)
        locations[flag] = (f"距赐福“{place['name_zh']}”约 {distance:.0f} 米"
                           "（直线位置参考；通行路线与前置条件尚未核验）")
        counts["measured_reference"] += 1
    return locations, dict(counts)


def collect_event_acquisitions(*, existing: list[dict], entities: list[dict], param_root: Path,
                               snapshot: Path, project: Path, regulation_ref: dict) -> tuple[list[dict], dict, list[dict]]:
    """Recover event reward slots without joining unrelated lots by a shared flag."""
    required = tuple("greenfield/" + name for name in (
        "flag_lots.tsv", "esd_gifts.tsv", "msb_gated_treasures.tsv",
        "nearest_grace.tsv", "item_grace_coords.tsv",
    ))
    verify_snapshot(snapshot, required=required)
    lots = read_param(param_root / "ItemLotParam_map.param.xml")
    npc = read_param(param_root / "NpcParam.param.xml")
    catalog = {row["entity_id"]: row for row in entities}
    gifts = read_tsv(snapshot / "greenfield/esd_gifts.tsv")
    treasures = read_tsv(snapshot / "greenfield/msb_gated_treasures.tsv")
    refs = {name: _source(snapshot, name, project) for name in (
        "flag_lots.tsv", "esd_gifts.tsv", "msb_gated_treasures.tsv",
        "nearest_grace.tsv", "item_grace_coords.tsv",
    )}
    anchors: dict[tuple[int, str], dict] = {}
    # Keep existing source IDs/methods; they are identity anchors, not a new
    # blanket assertion that all map lots are pickups or all flags are gates.
    for record in existing:
        if record["acquisition_type"] not in {"pickup", "chest", "boss_reward", "enemy_drop"}:
            continue
        if record["acquisition_id"].startswith("p10-enemy:"):
            continue
        base = record["local_param_row_id"]
        lot = lots.get(base)
        if lot is None or int(lot["getItemFlagId"]) <= 0:
            continue
        if (record["source_flag_id"] != lot["getItemFlagId"]
                and not record["acquisition_id"].startswith("p10-boss-reward:")):
            continue
        identities = {f"er:{ITEM_LOT_TYPES.get(int(lot[f'lotItemCategory{slot:02}']))}:{lot[f'lotItemId{slot:02}']}"
                      for slot in range(1, 9) if int(lot[f"lotItemNum{slot:02}"]) > 0
                      and int(lot[f"lotItemBasePoint{slot:02}"]) > 0}
        if record["entity_id"] not in identities:
            continue
        anchors.setdefault((int(base), record["acquisition_type"]), {
            "source": record["acquisition_id"], "refs": record["source_refs"],
        })
    issues, counts = [], Counter()
    for index, source in enumerate(gifts, start=1):
        base = int(source["item_lot"])
        if str(base) not in lots:
            issues.append({"source": "esd_gifts.tsv", "row": index, "status": "unmapped",
                           "reason": "missing_local_lot", "lot_id": base})
            continue
        anchor = anchors.setdefault((base, "quest_reward"), {
            "source": f"esd_gifts.tsv:{index}", "refs": [regulation_ref, refs["esd_gifts.tsv"]], "tags": [],
        })
        # These are separate observed paths, not a conjunction of gate flags.
        anchor["tags"].append(f"dialogue_path:{source['talk_id']}:{source['gate_flag']}:{source['gate_sense']}")
    for source in treasures:
        base = source["item_lot_id"]
        if base not in lots or lots[base]["getItemFlagId"] != source["flag"]:
            issues.append({"source": "msb_gated_treasures.tsv", "lot_id": base, "status": "conflict",
                           "reason": "local_treasure_flag_mismatch"})
            continue
        kind = "chest" if source["in_chest"] == "1" else "pickup"
        anchors.setdefault((int(base), kind), {"source": "msb_gated_treasures.tsv:" + base,
                                              "refs": [regulation_ref, refs["msb_gated_treasures.tsv"]]})
    for owner in npc.values():
        base = int(owner["itemLotId_map"])
        if base <= 0 or str(base) not in lots:
            continue
        anchor = anchors.setdefault((base, "enemy_drop"), {
            "source": "NpcParam:" + owner["id"], "refs": [regulation_ref], "tags": [],
        })
        anchor.setdefault("tags", []).append("npc_param:" + owner["id"])
    roots = {base for base, _ in anchors}
    roots.update(int(source["item_lot"]) for source in gifts)
    roots.update(int(source["item_lot_id"]) for source in treasures)
    groups = event_lot_groups(lots, roots)
    proven_slots = {}
    for index, source in enumerate(read_tsv(snapshot / "greenfield/flag_lots.tsv"), start=1):
        if source["table"] != "map":
            continue
        row, slot = lots.get(source["lot"]), int(source["slot"])
        suffix = f"{slot:02}"
        if row is None or not 1 <= slot <= 8 or any((
            row["getItemFlagId"] != source["flag"], row.get("lotItemId" + suffix) != source["item_id"],
            row.get("lotItemCategory" + suffix) != source["category"], row.get("lotItemNum" + suffix) != source["num"],
        )):
            issues.append({"source": "flag_lots.tsv", "row": index, "status": "conflict",
                           "reason": "local_event_slot_mismatch"})
            continue
        if int(row["lotItemNum" + suffix]) <= 0 or int(row["lotItemBasePoint" + suffix]) <= 0:
            counts["zero_quantity_or_weight_withheld"] += 1
            continue
        proven_slots[(source["lot"], slot)] = source
    output = {row["acquisition_id"]: dict(row) for row in existing}
    if len(output) != len(existing):
        raise ValueError("duplicate existing acquisition IDs")
    present = {(r["acquisition_type"], r["local_param_row_id"], r["entity_id"]) for r in existing}
    for (base, kind), anchor in sorted(anchors.items()):
        for lot_id in groups.get(base, ()):
            for slot in range(1, 9):
                source = proven_slots.get((lot_id, slot))
                # An explicit dialogue/NPC call can hand over an unflagged
                # root. It does not establish any neighbouring row or gate.
                if source is None and lot_id == str(base) and kind in {"quest_reward", "enemy_drop"}:
                    lot = lots[lot_id]
                    suffix = f"{slot:02}"
                    if (int(lot["getItemFlagId"]) == 0 and int(lot["lotItemId" + suffix]) > 0
                            and int(lot["lotItemNum" + suffix]) > 0 and int(lot["lotItemBasePoint" + suffix]) > 0):
                        source = {"flag": "0", "category": lot["lotItemCategory" + suffix],
                                  "item_id": lot["lotItemId" + suffix]}
                if source is None:
                    continue
                entity_id = f"er:{ITEM_LOT_TYPES.get(int(source['category']))}:{source['item_id']}"
                if entity_id not in catalog:
                    issues.append({"source": "flag_lots.tsv", "lot_id": lot_id, "slot": slot,
                                   "entity_id": entity_id, "status": "unmapped"})
                    continue
                if (kind, lot_id, entity_id) in present:
                    continue
                row = _record(key=f"p10-event:{kind}:{base}:{lot_id}:{slot}:{entity_id}", entity_id=entity_id,
                              kind=kind, param_id=lot_id, source_row=anchor["source"],
                              refs=[*anchor["refs"], *([refs["flag_lots.tsv"]] if source["flag"] != "0" else [])], prerequisites=[{
                                  "summary_zh": ("对话赠送记录；各触发分支、完整任务条件与可重复性尚未核验" if kind == "quest_reward"
                                                 else "同组奖励记录；具体发放、通行路线与完整前置条件尚未核验"),
                                  "mapping_status": "unmapped",
                              }])
                row["source_flag_id"] = source["flag"] if source["flag"] != "0" else None
                row["source_tags"] = anchor.get("tags", [])
                output[row["acquisition_id"]] = row
                present.add((kind, lot_id, entity_id))
                counts[kind] += 1
    locations, location_counts = measured_grace_locations(
        nearest=read_tsv(snapshot / "greenfield/nearest_grace.tsv"),
        coordinates=read_tsv(snapshot / "greenfield/item_grace_coords.tsv"),
        warps=read_param(param_root / "BonfireWarpParam.param.xml"), catalog=catalog,
    )
    # A single measured position cannot identify which of several unrelated
    # reward roots sharing a flag it represents. Keep those associations private.
    flag_roots: dict[str, set[int]] = defaultdict(set)
    for base, members in groups.items():
        for lot_id in members:
            flag_roots[lots[lot_id]["getItemFlagId"]].add(base)
    text_refs = []
    for entity in entities:
        if entity["entity_type"] != "location":
            continue
        for ref in entity["source_refs"]:
            if ref["source_id"] in {"local_game_zh_text", "local_game_en_text"} and ref not in text_refs:
                text_refs.append(ref)
    for row in output.values():
        if row["acquisition_id"].startswith("p10-boss-reward:"):
            row["source_flag_id"] = lots[row["local_param_row_id"]]["getItemFlagId"]
        location = locations.get(row["source_flag_id"] or "")
        if row["location"] is not None or location is None:
            continue
        if len(flag_roots[row["source_flag_id"]]) != 1:
            counts["shared_reward_flag_location_withheld"] += 1
            continue
        row["location"] = location
        row["source_refs"] = [*row["source_refs"], refs["nearest_grace.tsv"], refs["item_grace_coords.tsv"]]
        for ref in text_refs:
            if ref not in row["source_refs"]:
                row["source_refs"].append(ref)
        counts["location_references_added"] += 1
    validated = [Acquisition.model_validate(row).model_dump(mode="json") for row in sorted(output.values(), key=lambda r: r["acquisition_id"])]
    return validated, {"added_records": len(validated) - len(existing), "counts": dict(counts),
                       "location_audit": location_counts, "issues": len(issues),
                       "semantic_coverage_complete": False}, issues


def placement_grace_reference(*, placement: Mapping[str, str], coordinates: list[dict],
                              warps: Mapping[str, Mapping[str, str]], catalog: Mapping[str, dict],
                              allow_world_tiles: bool = False) -> str | None:
    """Locate an MSB instance against a locally verified grace in the same map frame."""
    def canonical_map(value: str) -> str | None:
        if not re.fullmatch(r"m\d{2}_\d{2}(?:_\d{2}){0,2}", value):
            return None
        return value + "_00" * (4 - len(value.split("_")))

    map_id = canonical_map(placement["map_id"])
    xyz = tuple(float(placement[name]) for name in ("pos_x", "pos_y", "pos_z"))
    if map_id is None or not all(math.isfinite(value) for value in xyz):
        return None
    grace_positions, warp_flags = defaultdict(list), defaultdict(list)
    for row in coordinates:
        if row["kind"] == "grace":
            grace_positions[row["key"]].append(row)
    for row in warps.values():
        warp_flags[row["eventflagId"]].append(row)
    candidates = []
    for flag, positions in grace_positions.items():
        if len(positions) != 1 or len(warp_flags[flag]) != 1:
            continue
        position, warp = positions[0], warp_flags[flag][0]
        grace_map = canonical_map(position["map_id"])
        same_frame = grace_map == map_id
        world_frame = (allow_world_tiles and grace_map is not None and map_id[:3] in {"m60", "m61"}
                       and grace_map[:3] == map_id[:3] and map_id.endswith("_00") and grace_map.endswith("_00"))
        if not same_frame and not world_frame:
            continue
        place = catalog.get("er:place:" + warp["textId1"])
        if (not place or place.get("entity_type") != "location" or not place.get("name_zh")
                or position["name"] != place.get("name_en")):
            continue
        grace_xyz = tuple(float(position[name]) for name in ("x", "y", "z"))
        warp_xyz = tuple(float(warp[name]) for name in ("posX", "posY", "posZ"))
        if not all(math.isfinite(value) for value in (*grace_xyz, *warp_xyz)) or math.dist(grace_xyz, warp_xyz) > 0.01:
            continue
        item_position = xyz
        if world_frame:
            def folded(value: tuple[float, ...], frame: str) -> tuple[float, ...]:
                parts = frame.split("_")
                return (int(parts[1]) * 256 + value[0], value[1], int(parts[2]) * 256 + value[2])
            item_position, grace_xyz = folded(xyz, map_id), folded(grace_xyz, grace_map)
        candidates.append((math.dist(item_position, grace_xyz), flag, place["name_zh"]))
    if not candidates:
        return None
    distance, _, name = min(candidates)
    return f"距赐福“{name}”约 {distance:.0f} 米（掉落实例的直线位置参考；出现条件与通行路线尚未核验）"


def collect_placed_acquisitions(*, existing: list[dict], entities: list[dict], param_root: Path,
                               snapshot: Path, placement_snapshot: Path, project: Path,
                               regulation_ref: dict, path_targets: set[str],
                               location_targets: set[str]) -> tuple[list[dict], dict, list[dict]]:
    """Recover independently anchored batches and bind only documented physical instances."""
    verify_snapshot(placement_snapshot, required=("greenfield/msb_flag_region.tsv",))
    verify_snapshot(snapshot, required=tuple("greenfield/" + name for name in (
        "flag_lots.tsv", "esd_gifts.tsv", "merchant_shops.tsv", "item_grace_coords.tsv", "nearest_grace.tsv",
        "msb_gated_treasures.tsv")))
    map_lots = read_param(param_root / "ItemLotParam_map.param.xml")
    enemy_lots = read_param(param_root / "ItemLotParam_enemy.param.xml")
    npc = read_param(param_root / "NpcParam.param.xml")
    warps = read_param(param_root / "BonfireWarpParam.param.xml")
    catalog = {row["entity_id"]: row for row in entities}
    refs = {name: _source(snapshot, name, project) for name in (
        "flag_lots.tsv", "esd_gifts.tsv", "merchant_shops.tsv", "item_grace_coords.tsv", "nearest_grace.tsv")}
    msb_ref = _source(placement_snapshot, "msb_flag_region.tsv", project)
    chest_states = {(r["flag"], r["item_lot_id"]): r["in_chest"]
                    for r in read_tsv(snapshot / "greenfield/msb_gated_treasures.tsv")}
    placements = read_tsv(placement_snapshot / "greenfield/msb_flag_region.tsv")
    anchors, issues, counts = {}, [], Counter()
    physical = defaultdict(set)
    for index, source in enumerate(placements, start=1):
        lot_id, flag = source["item_lot_id"], source["flag"]
        tables = [name for name, lots in (("map", map_lots), ("enemy", enemy_lots))
                  if lot_id in lots and lots[lot_id]["getItemFlagId"] == flag and int(flag) > 0]
        if source["source"] in {"treasure", "event"}:
            tables = [table for table in tables if table == "map"]
        if len(tables) != 1 or source["source"] not in {"treasure", "event", "enemy"}:
            issues.append({"source": "msb_flag_region.tsv", "row": index, "reason": "lot_table_or_flag_unresolved"})
            continue
        table = tables[0]
        if source["source"] != "event":
            physical[(table, lot_id)].add((source["map_id"], source["treasure_name"]))
        if table != "map":
            continue
        treasure_kind = {"1": "chest", "0": "pickup", "2": "pickup"}.get(chest_states.get((flag, lot_id)), "unknown")
        kind = treasure_kind if source["source"] == "treasure" else (
            "enemy_drop" if source["source"] == "enemy" else "unknown")
        anchors.setdefault((int(lot_id), kind), {"refs": [regulation_ref, msb_ref],
                            "source": f"msb_flag_region.tsv:{index}", "tags": []})
    for index, source in enumerate(read_tsv(snapshot / "greenfield/esd_gifts.tsv"), start=1):
        base = source["item_lot"]
        if base not in map_lots:
            continue
        anchor = anchors.setdefault((int(base), "quest_reward"), {"refs": [regulation_ref, refs["esd_gifts.tsv"]],
                                    "source": f"esd_gifts.tsv:{index}", "tags": []})
        anchor["tags"].append(f"dialogue_path:{source['talk_id']}:{source['gate_flag']}:{source['gate_sense']}")
    for owner in npc.values():
        base = owner["itemLotId_map"]
        if int(base) <= 0 or base not in map_lots:
            continue
        anchor = anchors.setdefault((int(base), "enemy_drop"), {"refs": [regulation_ref],
                                    "source": "NpcParam:" + owner["id"], "tags": []})
        anchor["tags"].append("npc_param:" + owner["id"])
    groups = award_lot_groups(map_lots, {base for base, _ in anchors})
    proven = {}
    for index, source in enumerate(read_tsv(snapshot / "greenfield/flag_lots.tsv"), start=1):
        lot, slot = map_lots.get(source["lot"]), int(source["slot"])
        if source["table"] != "map" or not lot or not 1 <= slot <= 8:
            continue
        suffix = f"{slot:02}"
        if (lot["getItemFlagId"] == source["flag"] and lot["lotItemId" + suffix] == source["item_id"]
                and lot["lotItemCategory" + suffix] == source["category"] and lot["lotItemNum" + suffix] == source["num"]):
            proven[(source["lot"], slot)] = index
    output = {row["acquisition_id"]: dict(row) for row in existing}
    if len(output) != len(existing):
        raise ValueError("duplicate existing acquisition IDs")
    present = {(r["acquisition_type"], r["local_param_row_id"], r["entity_id"]) for r in existing}
    for (base, kind), anchor in sorted(anchors.items()):
        for lot_id in groups[base]:
            lot = map_lots[lot_id]
            for slot in range(1, 9):
                suffix = f"{slot:02}"
                if int(lot["lotItemNum" + suffix]) <= 0 or int(lot["lotItemBasePoint" + suffix]) <= 0:
                    continue
                if int(lot["getItemFlagId"]) > 0 and (lot_id, slot) not in proven:
                    counts["unbound_slot_withheld"] += 1
                    continue
                entity_id = f"er:{ITEM_LOT_TYPES.get(int(lot['lotItemCategory' + suffix]))}:{lot['lotItemId' + suffix]}"
                if entity_id not in catalog:
                    counts["entity_unmapped"] += 1
                    continue
                if entity_id not in path_targets:
                    continue
                if (kind, lot_id, entity_id) in present:
                    continue
                row = _record(key=f"p10-placement:{kind}:{base}:{lot_id}:{slot}:{entity_id}", entity_id=entity_id,
                              kind=kind, param_id=lot_id, source_row=anchor["source"],
                              refs=[*anchor["refs"], *([refs["flag_lots.tsv"]] if (lot_id, slot) in proven else [])],
                              prerequisites=[{"summary_zh": "已核对发放根与连续奖励行；完整触发条件、通行路线与可重复性尚未核验",
                                              "mapping_status": "unmapped"}])
                row["source_flag_id"] = lot["getItemFlagId"] if int(lot["getItemFlagId"]) > 0 else None
                row["source_tags"] = [*anchor["tags"], f"map_award_root:{base}"]
                output[row["acquisition_id"]] = row
                present.add((kind, lot_id, entity_id))
                counts["added_" + kind] += 1
    coordinates = read_tsv(snapshot / "greenfield/item_grace_coords.tsv")
    locations, _ = measured_grace_locations(nearest=read_tsv(snapshot / "greenfield/nearest_grace.tsv"),
                                            coordinates=coordinates, warps=warps, catalog=catalog)
    flag_sites = defaultdict(set)
    for source in placements:
        flag_sites[source["flag"]].add((source["map_id"], source["item_lot_id"], source["source"], source["treasure_name"]))
    root_locations = {}
    for (table, base), sites in physical.items():
        flag = (map_lots if table == "map" else enemy_lots)[base]["getItemFlagId"]
        if len(sites) == 1 and len(flag_sites[flag]) == 1 and flag in locations:
            root_locations[(table, base)] = locations[flag]
    npc_locations = defaultdict(set)
    for source in read_tsv(snapshot / "greenfield/merchant_shops.tsv"):
        owner = npc.get(source["npc_param_id"])
        if (not owner or source["map_source"] not in {"msb", "msb+binder"}
                or source["npc_name_id"] != owner["nameId"] or not all(source[key] for key in ("pos_x", "pos_y", "pos_z"))):
            continue
        reference = placement_grace_reference(placement=source, coordinates=coordinates, warps=warps, catalog=catalog)
        if reference:
            npc_locations[source["npc_param_id"]].add(reference)
    enemy_groups = lot_groups(npc, enemy_lots)
    enemy_parents = defaultdict(set)
    for base, members in enemy_groups.items():
        for member in members:
            enemy_parents[member].add(base)
    map_parents = defaultdict(set)
    for base, members in groups.items():
        for member in members:
            map_parents[member].add(str(base))
    for row in output.values():
        if row["location"] is not None or row["entity_id"] not in location_targets:
            continue
        if row["acquisition_type"] in {"merchant", "crafting", "remembrance_exchange", "starting_equipment"}:
            continue
        references, location_refs = set(), []
        is_enemy_table = row["acquisition_id"].startswith("p10-enemy:")
        table = "enemy" if is_enemy_table else "map"
        parents = enemy_parents[row["local_param_row_id"]] if is_enemy_table else map_parents[row["local_param_row_id"]]
        for parent in parents:
            if (table, parent) in root_locations:
                references.add(root_locations[(table, parent)])
                location_refs = [msb_ref, refs["nearest_grace.tsv"], refs["item_grace_coords.tsv"]]
        if row["acquisition_type"] == "enemy_drop":
            for tag in row["source_tags"]:
                if not tag.startswith("npc_param:"):
                    continue
                owner_id = tag.split(":", 1)[1]
                owner = npc.get(owner_id)
                if not owner:
                    continue
                linked = (row["local_param_row_id"] in enemy_groups.get(owner["itemLotId_enemy"], set()) if is_enemy_table
                          else row["local_param_row_id"] in groups.get(int(owner["itemLotId_map"]), ()))
                if linked and npc_locations[owner_id]:
                    references.update(npc_locations[owner_id])
                    for ref in (refs["merchant_shops.tsv"], refs["item_grace_coords.tsv"]):
                        if ref not in location_refs:
                            location_refs.append(ref)
        if references:
            row["location"] = "；".join(sorted(references))
            for entity in entities:
                if entity["entity_type"] == "location":
                    for ref in entity["source_refs"]:
                        if ref["source_id"] in {"local_game_zh_text", "local_game_en_text"} and ref not in location_refs:
                            location_refs.append(ref)
            row["source_refs"] = [*row["source_refs"], *[ref for ref in location_refs if ref not in row["source_refs"]]]
            counts["locations_added"] += 1
            counts["drop_locations_added" if row["acquisition_type"] == "enemy_drop" else "other_locations_added"] += 1
    validated = [Acquisition.model_validate(row).model_dump(mode="json") for row in sorted(output.values(), key=lambda r: r["acquisition_id"])]
    return validated, {"added_records": len(validated) - len(existing), "counts": dict(counts),
                       "issues": len(issues), "semantic_coverage_complete": False}, issues

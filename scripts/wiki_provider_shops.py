"""Cross-check sale and trade slots without attributing an ESD menu to a seller."""
from __future__ import annotations

from collections import Counter, defaultdict
import re

from elden_rag.ingest.player_acquisition import MATERIAL_TYPES, SHOP_TYPES
from elden_rag.storage.provider_audit import ReviewData


def shop_index(shops: dict, tables: dict) -> tuple[dict, dict]:
    fields = {
        "equip_type": "equipType", "equip_id": "equipId", "stock_flag": "eventFlag_forStock",
        "release_flag": "eventFlag_forRelease", "value": "value", "sell_qty": "sellQuantity",
    }
    indices, ranges = {}, defaultdict(list)
    for i, row in enumerate(tables["shop_rows"], 1):
        key = row["row_id"]
        if key in indices or any(row[a] != shops[key][b] for a, b in fields.items()):
            raise ValueError("sale table and local slot disagree")
        indices[key] = i
    for i, row in enumerate(tables["shop_open_ranges"], 1):
        talks = row["talk_ids"].split(";")
        begin, end = int(row["begin"]), int(row["end"])
        covered = [key for key in indices if begin <= int(key) <= end]
        if (begin > end or len(covered) != int(row["check_rows"])
                or not all(re.fullmatch(r"t[0-9]{9}", t) for t in talks)
                or not re.fullmatch(r"Open[A-Za-z]+Shop", row["opener"])):
            raise ValueError("ambiguous shop interval")
        for key in covered:
            ranges[key].append({"line": i, "opener": row["opener"], "begin": begin, "end": end,
                                "talk_ids": sorted({int(t[1:]) for t in talks})})
    return indices, ranges


def check_cost(row: dict, shop: dict, materials: dict, articles: dict) -> list[dict]:
    exchange = row["acquisition_type"] == "remembrance_exchange"
    if exchange != (int(shop["mtrlId"]) >= 0):
        raise ValueError("wrong sale method")
    expected, items = [], []
    if exchange:
        material = materials[shop["mtrlId"]]
        for slot in range(1, 7):
            suffix = f"{slot:02}"
            item = int(material["materialId" + suffix])
            if item < 0:
                continue
            member = f"er:{MATERIAL_TYPES[int(material['materialCate' + suffix])]}:{item}"
            quantity = int(material["itemNum" + suffix])
            if quantity <= 0 or member not in articles:
                raise ValueError("unresolved trade material")
            key = f"EquipMtrlSetParam:{shop['mtrlId']}:{slot}"
            items.append({"member_id": member, "article_id": articles[member], "quantity": quantity,
                          "evidence_id": key})
            expected.append((member, None, quantity, key))
        if not items:
            raise ValueError("empty trade")
    price = int(shop["value"])
    if int(shop["costType"]) == 0 and (price > 0 or (price == 0 and not exchange)):
        expected.append((None, "runes", int(shop["value"]), f"ShopLineupParam:{shop['id']}:value"))
    if expected != [(r.get("entity_id"), r.get("currency"), r["quantity"], r["evidence_id"])
                    for r in row["requirements"] or []]:
        raise ValueError("cost evidence mismatch")
    return items


def sale_candidates(records: list, ranges: list, instances: dict, npc: dict, data: ReviewData) -> dict:
    pairs = defaultdict(list)
    for line, record in records:
        pair = (int(record["talk_id"]), record["npc_param_id"])
        pairs[pair].append(line)
    proof = {"pairs": [{"talk_id": talk, "npc_param_id": rid or None, "lines": lines}
                       for (talk, rid), lines in sorted(pairs.items())]}
    if not pairs:
        return proof | {"stage": "missing_instance"}
    if len(pairs) != 1:
        return proof | {"stage": "multiple_pairs"}
    (talk, rid), = pairs
    matches = instances.get((talk, rid), [])
    applicable = [r for r in ranges if talk in r["talk_ids"]]
    if (not rid or rid not in npc or not matches or len(applicable) != 1
            or {r["npc_name_id"] for _, r in records} != {npc[rid]["nameId"]}):
        return proof | {"stage": "incomplete_pair"}
    member = "er:npc:" + str(int(npc[rid]["nameId"]))
    if member not in data.articles or member not in data.actors:
        return proof | {"stage": "invisible_actor"}
    kind, role = data.actors[member]
    return proof | {
        "stage": (role or "unreviewed") if role != "story_actor" or kind == "character" else "wrong_actor_type",
        "candidate_member_id": member, "candidate_article_id": data.articles[member],
        "actor_type": kind, "instance_lines": matches, "range_line": applicable[0]["line"],
    }


def review_shops(data: ReviewData, shops: dict, materials: dict, npc: dict,
                 instances: list, tables: dict) -> tuple[list, list, dict]:
    indices, ranges = shop_index(shops, tables)
    sellers, native, stock, material_groups = (defaultdict(list) for _ in range(4))
    for line, record in enumerate(tables["merchant_shops"], 1):
        sellers[record["row_id"]].append((line, record))
    for line, record in enumerate(instances, 1):
        native[(record["talk_id"], str(record["npc_param_id"]))].append(line)
    for slot, shop in shops.items():
        if int(shop["eventFlag_forStock"]) > 0:
            stock[shop["eventFlag_forStock"]].append(slot)
        if int(shop["mtrlId"]) >= 0:
            material_groups[shop["mtrlId"]].append(slot)

    sales, trades, slots = [], [], {}
    for row in data.acquisitions.values():
        method = row["acquisition_type"]
        if method not in ("merchant", "remembrance_exchange"):
            continue
        slot, key, source = row["local_param_row_id"], row["acquisition_id"], row["source_record_id"]
        shop = shops[slot]
        item = f"er:{SHOP_TYPES[int(shop['equipType'])]}:{shop['equipId']}"
        flag = shop["eventFlag_forStock"]
        if key.startswith("er-ap:"):
            exact = (method == "merchant" and key == f"er-ap:{source}:{slot}:{item}"
                     and row["source_flag_id"] == flag)
        else:
            exact = (key == f"p10-shop:{slot}:{item}" and source == f"shop_rows.tsv:{indices[slot]}"
                     and row["source_flag_id"] is None)
        if not exact or item != row["entity_id"]:
            raise ValueError("sale slot mismatch")
        costs = check_cost(row, shop, materials, data.articles)
        proof = data.entry(row, "native_open_shop_instruction", "menu_conditions", "seller_binding") | {
            "shop_row_line": indices[slot], "stock_flag": flag, "release_flag": shop["eventFlag_forRelease"],
            "other_stock_slots": sorted(k for k in stock[flag] if k != slot), "ranges": ranges[slot],
            "candidate": sale_candidates(sellers[slot], ranges[slot], native, npc, data),
        }
        if method == "merchant":
            sales.append(proof)
            slots[slot] = proof
        else:
            trades.append(proof | {
                "materials": costs,
                "other_material_slots": sorted(k for k in material_groups[shop["mtrlId"]] if k != slot),
                "bell_lines": [i for i, r in enumerate(tables["bell_handins"], 1)
                               if int(r["shop_begin"]) <= int(slot) <= int(r["shop_end"])],
                "transposition_range": any(r["opener"] == "OpenTranspositionShop" for r in ranges[slot]),
            })

    flags = Counter(r["stock_flag"] for r in slots.values() if int(r["stock_flag"]) > 0)
    consumed = {m["member_id"] for t in trades for m in t["materials"]}
    income = [r for r in data.acquisitions.values()
              if r["acquisition_type"] == "boss_reward" and r["entity_id"] in consumed]
    return sales, trades, {
        "table_rows": len(indices), "ranges": len(tables["shop_open_ranges"]),
        "slots": len(slots), "slots_by_stage": Counter(r["candidate"]["stage"] for r in slots.values()),
        "rows_by_stage": Counter(r["candidate"]["stage"] for r in sales),
        "stock_flags": len(flags), "shared_flags": sum(count > 1 for count in flags.values()),
        "shared_slots": sum(count for count in flags.values() if count > 1),
        "shared_rows": sum(flags[r["stock_flag"]] > 1 for r in sales),
        "trade_materials": len(consumed), "materials_in_rewards": len({r["entity_id"] for r in income}),
        "reward_rows_for_materials": len(income),
        "trades_in_transposition_range": sum(t["transposition_range"] for t in trades),
        "trades_without_range": sum(not t["ranges"] for t in trades),
    }

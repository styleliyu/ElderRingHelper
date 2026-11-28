"""Low-cost, explicit Convergence references; unresolved conditions stay unknown."""
from __future__ import annotations

import base64
from collections import defaultdict
import json
import html
from pathlib import Path
import re
import struct
from typing import Callable, Any

from elden_rag.domain.p0 import Acquisition, SourceRef
from elden_rag.domain.item_categories import item_category

LOT_TYPES = {1: "goods", 2: "weapon", 3: "protector", 4: "accessory", 5: "gem"}
SHOP_TYPES = {0: "weapon", 1: "protector", 2: "accessory", 3: "goods", 4: "gem"}
MATERIAL_TYPES = {0: "weapon", 1: "protector", 2: "accessory", 4: "goods", 8: "gem"}


def guide_acquisitions(entities: list, documents: list) -> tuple[list[Acquisition], list[dict]]:
    """Bind explicit item/location lines in the Mod's own class guides.

    The source is an in-game guide, not verification of script execution.
    Ambiguous item names, unresolved set names and unspecified merchants remain unresolved.
    """
    from elden_rag.ingest.starting_classes import (
        _VERIFIED_NAME_TYPOS,
        _armor_set_en_stem,
        _armor_set_stem,
        _is_whole_armor_set_name,
        _split_compound_weapon_parts,
    )

    by_name, by_en = defaultdict(list), defaultdict(list)
    armor_groups: dict[int, list] = defaultdict(list)
    locations = set()
    for entity in entities:
        if entity.entity_type == "location":
            locations.add(entity.name_zh)
        elif entity.entity_type not in {"npc", "boss", "creature", "character", "skill", "class"} and entity.name_zh:
            if entity.identity_id and not entity.identity_primary:
                continue
            by_name[entity.name_zh].append(entity)
            if entity.name_en:
                by_en[entity.name_en.casefold()].append(entity)
            if entity.entity_type == "armor" and (not entity.identity_id or entity.identity_primary):
                zh_s = entity.name_zh or ""
                en_s = entity.name_en or ""
                if "（轻装）" not in zh_s and "(Altered)" not in en_s:
                    tail = entity.entity_id.rsplit(":", 1)[-1]
                    if tail.isdigit():
                        armor_groups[int(tail) // 10000].append(entity)
    for gid in armor_groups:
        armor_groups[gid].sort(key=lambda row: int(row.entity_id.rsplit(":", 1)[-1]))

    def unique(candidates):
        if len(candidates) == 1:
            return candidates[0]
        primary = [row for row in candidates if row.identity_primary and row.identity_id]
        if len(primary) == 1 and all(row.identity_id == primary[0].identity_id for row in candidates):
            return primary[0]
        return None

    def resolve_multi_targets(name_zh: str, en_name: str | None) -> list:
        lookup_zh = _VERIFIED_NAME_TYPOS.get(name_zh.strip(), name_zh)
        cands = by_name.get(lookup_zh, ())
        single = unique(cands)
        if single is not None:
            return [single]
        # Whole armor set -> base pieces in same EquipParamProtector group
        if _is_whole_armor_set_name(name_zh):
            stem_zh = _armor_set_stem(name_zh)
            scored = []
            for gid, pieces in armor_groups.items():
                hits = sum(1 for row in pieces if (row.name_zh or "").startswith(stem_zh))
                if hits > 0:
                    scored.append((hits, -len(pieces), -gid, pieces))
            if scored:
                scored.sort(reverse=True)
                return list(scored[0][3])
            stem_en = _armor_set_en_stem(en_name)
            if stem_en:
                stem_en_cf = stem_en.casefold()
                en_scored = []
                for gid, pieces in armor_groups.items():
                    hits = sum(1 for row in pieces if (row.name_en or "").casefold().startswith(stem_en_cf))
                    if hits > 0:
                        en_scored.append((hits, -len(pieces), -gid, pieces))
                if en_scored:
                    en_scored.sort(reverse=True)
                    return list(en_scored[0][3])
            return []
        # Multi-form same-name weapons (same non-empty en name & same id // 10000 weapon family, e.g. 王室分刃 x2, 托莉夏香炉 x4)
        primary_cands = [row for row in cands if (not row.identity_id or row.identity_primary)]
        if len(primary_cands) > 1 and all(row.entity_type in {"weapon", "shield"} for row in primary_cands):
            en_names = {(row.name_en or "").strip().casefold() for row in primary_cands}
            tails = [row.entity_id.rsplit(":", 1)[-1] for row in primary_cands]
            families = {int(t) // 10000 for t in tails if t.isdigit()}
            if len(en_names) == 1 and next(iter(en_names)) and len(families) == 1 and len(tails) == len(primary_cands) and all(t.isdigit() for t in tails):
                return sorted(primary_cands, key=lambda row: row.entity_id)
        # Compound multi-weapon lines ("石像鬼大剑/戟", "死王子杖与家族头连枷")
        parts = _split_compound_weapon_parts(name_zh)
        if len(parts) >= 2:
            resolved = []
            for part in parts:
                part_entity = unique(by_name.get(_VERIFIED_NAME_TYPOS.get(part, part), ()))
                if part_entity is None or part_entity.entity_type not in {"weapon", "shield", "ammo"}:
                    return []
                resolved.append(part_entity)
            return resolved
        return []

    def guide_lines(doc):
        lines = {}
        for index, line in enumerate(doc.text.splitlines()):
            match = re.search(r'<font\b[^>]*>([^<>]+)</font>\s*[-－—]\s*(.+)', line, re.IGNORECASE)
            if match:
                lines[index] = tuple(html.unescape(re.sub(r"<[^>]+>", "", value)).strip() for value in match.groups())
        return lines

    english = {doc.id.removesuffix(":en"): doc for doc in documents
               if doc.language == "en" and doc.id.endswith(":GoodsCaption:en")}
    result, issues = [], []
    for doc in documents:
        if not (doc.id.endswith(":GoodsCaption") and doc.title.startswith("说明：")
                and doc.title.endswith(("之路", "的武器"))):
            continue
        lines = guide_lines(doc)
        en_doc = english.get(doc.id)
        en_lines = guide_lines(en_doc) if en_doc else {}
        en_name_by_idx: dict[int, str] = {}
        paired = {}
        if len(lines) == len(en_lines):
            en_name_by_idx = {idx: en_name for idx, (_, (en_name, _)) in zip(lines.keys(), en_lines.items())}
            comparison = [(idx, en_idx, unique(by_name.get(name, ())), unique(by_en.get(en_name.casefold(), ())))
                          for (idx, (name, _)), (en_idx, (en_name, _)) in zip(lines.items(), en_lines.items())]
            anchors = [zh.entity_id == en.entity_id for _, _, zh, en in comparison if zh and en]
            # Localizations can omit or reorder entries. Require independent
            # agreement on nearby resolved entries before using matching rows.
            if len(anchors) >= 2 and all(anchors):
                paired = {idx: (en_idx, en) for idx, en_idx, _, en in comparison if en}
        for index, (name, instruction) in lines.items():
            raw_candidates = by_name.get(name, ())
            if doc.title.endswith("的武器"):
                weapon_cands = [c for c in raw_candidates if c.entity_type in {"weapon", "shield", "ammo"}]
                candidates = weapon_cands if weapon_cands else raw_candidates
            else:
                candidates = raw_candidates
            entity = unique(candidates)
            english_ref = None
            if entity is None and index in paired:
                en_index, en_entity = paired[index]
                if en_entity.game_id and (not candidates or en_entity in candidates):
                    entity = en_entity
                    en_source = en_doc.source
                    english_ref = SourceRef(source_id=f"{en_doc.id}:line:{en_index}", kind="fact",
                        path=en_source.url or f"local://convergence/{en_source.file}", revision=en_source.revision,
                        captured_at="2026-10-26", game_version="convergence-3.0.2.0",
                        license=en_source.license or "专有游戏与 Mod 原文", usage_restrictions="local-full")
            targets = [entity] if entity is not None else resolve_multi_targets(name, en_name_by_idx.get(index))
            if not targets:
                issues.append({"kind": "guide_item_unresolved", "document_id": doc.id, "line": index,
                               "name": name, "candidate_count": len(candidates)})
                continue
            source = doc.source
            ref = SourceRef(source_id=f"{doc.id}:line:{index}", kind="fact",
                path=source.url or f"local://convergence/{source.file}", revision=source.revision,
                captured_at="2026-10-26", game_version="convergence-3.0.2.0",
                license=source.license or "专有游戏与 Mod 原文", usage_restrictions="local-full")
            location = instruction if instruction in locations else None
            # Bind only an explicitly named location, never a substring guessed
            # from a boss/merchant name. The rest stays as the original condition.
            place = re.match(r"于(.+?)击败", instruction)
            if place and place[1] in locations:
                location = place[1]
            kind = "merchant" if "购买" in instruction else "enemy_drop" if "掉落" in instruction else (
                "chest" if instruction.endswith("宝箱") else "unknown"
            )
            for target in targets:
                key = f"{doc.id}:line:{index}" if len(targets) == 1 else f"{doc.id}:line:{index}:{target.entity_id}"
                result.append(Acquisition(schema_version=1, acquisition_id=key, entity_id=target.entity_id,
                    region=None, location=location, acquisition_type=kind, source_entity=None,
                    requirements=None, prerequisites=({"summary_zh": instruction,
                        "mapping_status": "in_game_guide", "document_id": doc.id},),
                    earliest_stage=None, is_repeatable=None, local_param_row_id=str(source.record_ids[0]),
                    source_flag_id=None, source_record_id=key, source_tags=("convergence_in_game_guide",),
                    verification_status="pending_region", source_refs=(ref, english_ref) if english_ref else (ref,)))
    return result, issues


def local_boss_healthbars(events: list[dict], enemy_ids: set[int]):
    """Resolve a healthbar only through a literal map-local initializer."""
    by_id = {event['ID']: event for event in events}
    entry = by_id.get(0, {})
    overwritten = {parameter['InstructionIndex'] for parameter in entry.get('Parameters', ()) if parameter['ByteCount'] > 0}
    for call_index, call in enumerate(entry.get('Instructions', ())):
        if call_index in overwritten or (call['Bank'], call['ID']) != (2000, 0):
            continue
        call_bytes = base64.b64decode(call['ArgData']['data'], validate=True)
        if len(call_bytes) < 8:
            continue
        target = struct.unpack_from('<i', call_bytes, 4)[0]
        if not target or target not in by_id:
            continue
        arguments = call_bytes[8:]
        event = by_id[target]
        for index, instruction in enumerate(event['Instructions']):
            if (instruction['Bank'], instruction['ID']) != (2003, 11):
                continue
            raw = bytearray(base64.b64decode(instruction['ArgData']['data'], validate=True))
            params = [(p['TargetStartByte'], p['SourceStartByte'], p['ByteCount']) for p in event.get('Parameters', ())
                      if p['InstructionIndex'] == index and p['ByteCount'] > 0 and p['TargetStartByte'] < 16]
            if len(raw) < 16 or not params or any(t < 0 or s < 0 or t+n > len(raw) or s+n > len(arguments) for t,s,n in params):
                continue
            written = set()
            for start, source, count in params:
                span = set(range(start, start+count))
                if written & span:
                    break
                written.update(span)
                raw[start:start+count] = arguments[source:source+count]
            else:
                enabled, entity_id, _, name_id = struct.unpack_from('<4i', raw)
                if enabled == 1 and entity_id in enemy_ids and name_id > 0:
                    yield str(name_id), call_index, target, index, entity_id


def collect_assets(root: Path, asset_ref: Callable[[Path, str], SourceRef]) -> tuple[list[dict], dict, dict]:
    treasures, placements, bosses = [], defaultdict(list), defaultdict(list)
    map_enemies = {}
    for path in sorted((root / "decoded-assets/map/MapStudio").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))["data"]
        enemies = data['Parts'].get('Enemies', ())
        map_enemies[path.name] = (path, {e['EntityID']: i for i,e in enumerate(enemies) if type(e.get('EntityID')) is int and e['EntityID'] > 0})
        for index, enemy in enumerate(enemies):
            placements[str(enemy["NPCParamID"])].append({
                "talk_id": enemy.get("TalkID"),
                "humanoid":enemy.get("ModelName")=="c0000" and isinstance(enemy.get("CharaInitID"),int) and enemy["CharaInitID"]>=0,
                "ref": asset_ref(path, f"enemy:{index}")})
        for index, treasure in enumerate(data["Events"].get("Treasures", ())):
            if treasure.get("ItemLotID", -1) <= 0:
                continue
            treasures.append({"lot": str(treasure["ItemLotID"]), "ref": asset_ref(path, f"treasure:{index}")})
    for path in sorted((root / "decoded-assets/event").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))["data"]
        map_info = map_enemies.get(path.name.replace('.emevd.dcx.json', '.msb.dcx.json'))
        if map_info:
            map_path, indices = map_info
            for name, call_index, target, index, entity_id in local_boss_healthbars(data['Events'], set(indices)):
                refs = bosses[name]
                refs.extend((asset_ref(path, f'event:0:instruction:{call_index}'),
                             asset_ref(path, f'event:{target}:instruction:{index}'),
                             asset_ref(map_path, f'enemy:{indices[entity_id]}')))
        for event in data["Events"]:
            for index, command in enumerate(event["Instructions"]):
                if command["Bank"] != 2003 or command["ID"] != 11:
                    continue
                raw = base64.b64decode(command["ArgData"]["data"], validate=True)
                # Parameterised bytes cannot establish a literal healthbar name.
                if len(raw) < 16 or raw[0] != 1 or any(
                    p["InstructionIndex"] == index and p["ByteCount"] > 0
                    and p["TargetStartByte"] < 16 and p["TargetStartByte"] + p["ByteCount"] > 0
                    for p in event.get("Parameters", ())
                ):
                    continue
                name_id = struct.unpack_from("<i", raw, 12)[0]
                if name_id > 0:
                    bosses[str(name_id)].append(asset_ref(path, f"event:{event['ID']}:instruction:{index}"))
    return treasures, dict(placements), dict(bosses)


def npc_bindings(table: Any, placements: dict, bosses: dict) -> dict[str, dict]:
    by_name = defaultdict(list)
    for key, row in table.rows.items():
        if row.values.get("nameId", -1) > 0:
            by_name[str(row.values["nameId"])].append(row)
    result = {}
    for name_id in by_name.keys() | bosses.keys():
        rows = by_name[name_id]
        kind, reason = None, "名称引用已绑定；人物/敌人分类证据不足。"
        refs = list(bosses.get(name_id, ()))
        if refs:
            kind, reason = "boss", "游戏事件为该名称配置首领血条；触发条件与战斗阶段尚未核验。"
        elif rows and all(row.values.get("npcType") == 1 for row in rows):
            kind, reason = "boss", "同一名称的已绑定 NPC 参数均标记为首领类型。"
        elif rows and all(row.values.get("npcType") == 0 and row.values.get("teamType") in {6, 7} for row in rows):
            kind, reason = "creature", "同一名称的已绑定参数均为普通类型，且使用敌对队伍配置。"
        elif rows and all(row.values.get("npcType") == 0 and row.values.get("teamType") in {0, 8, 9} for row in rows):
            active = [place for row in rows for place in placements.get(row.record_id, ())]
            if active and all(place.get("humanoid") and isinstance(place["talk_id"], int) and place["talk_id"] > 0 for place in active):
                kind, reason = "character", "对应地图实例均有对话、人形模型及角色初始化引用；剧情和阵营尚未核验。"
                refs.extend(place["ref"] for place in active)
        result[name_id] = {"kind": kind, "reason": reason, "rows": rows, "asset_refs": refs}
    return result


def acquisition_records(entities: list, tables: dict, treasures: list, param_ref: Callable) -> tuple[list[Acquisition], list[dict]]:
    catalog = {e.entity_id: e for e in entities}
    result, issues = [], []
    def record(key, target, kind, row_id, refs, summary, requirements=None, source=None):
        result.append(Acquisition(schema_version=1, acquisition_id=key, entity_id=target,
            region=None, location=None, acquisition_type=kind, source_entity=source,
            requirements=tuple(requirements) if requirements else None,
            prerequisites=({"summary_zh": summary, "mapping_status": "unmapped"},),
            earliest_stage=None, is_repeatable=None, local_param_row_id=row_id,
            source_flag_id=None, source_record_id=key, source_tags=("convergence_parameter_configuration",),
            verification_status="pending_region", source_refs=tuple(refs)))
    def lot(lot_id, table_name, key, refs, summary, source=None):
        row = tables[table_name].rows.get(lot_id)
        if row is None:
            issues.append({"kind":"acquisition_lot_unresolved", "table":table_name,"id":lot_id,"source":key})
            return
        for slot in range(1, 9):
            suffix = f"{slot:02}"
            prefix = LOT_TYPES.get(row.values.get("lotItemCategory" + suffix))
            target = f"er:{prefix}:{row.values.get('lotItemId' + suffix)}"
            count, weight = row.values.get("lotItemNum" + suffix), row.values.get("lotItemBasePoint" + suffix)
            if prefix is None or not isinstance(count, int) or count <= 0 or not isinstance(weight, int) or weight <= 0:
                continue
            if target not in catalog:
                issues.append({"kind":"acquisition_item_unresolved", "entity_id":target,"source":key})
                continue
            record(f"{key}:{slot}",target,"enemy_drop" if source else "unknown",lot_id,
                [*refs,param_ref(table_name,lot_id)],summary,
                [{"summary_zh":f"该掉落槽位配置数量 {count}；实际概率、条件和连续掉落行尚未核验。"}],source)
    # A treasure event establishes a pickup configuration, but the raw InChest
    # values and event conditions do not establish an unconditional chest path.
    for entry in treasures:
        ref=entry["ref"]
        lot(entry["lot"],"ItemLotParam_map",f"{ref.source_id}:lot:{entry['lot']}",[ref],
            "地图中配置了物品拾取记录；具体位置、宝箱类型、开放条件与路线尚未核验。")
    for key, row in tables["NpcParam"].rows.items():
        source = f"er:npc:{row.values.get('nameId')}"
        if source not in catalog:
            continue
        for field, table_name in (("itemLotId_map","ItemLotParam_map"),("itemLotId_enemy","ItemLotParam_enemy")):
            lot_id = row.values.get(field, -1)
            if not isinstance(lot_id,int) or lot_id <= 0:
                continue
            lot(str(lot_id),table_name,f"convergence:drop:{key}:{field}",[param_ref("NpcParam",key)],
                f"来源：{catalog[source].name_zh or catalog[source].name_en}。NPC 参数配置了掉落引用；实际实例、触发条件和概率尚未核验。",source)
    for key, row in tables["ShopLineupParam"].rows.items():
        prefix=SHOP_TYPES.get(row.values.get("equipType"))
        target=f"er:{prefix}:{row.values.get('equipId')}"
        if target not in catalog or row.values.get("setNum",0) <= 0 or row.values.get("sellQuantity",0) == 0:
            continue
        requirements=[]
        refs = [param_ref('ShopLineupParam', key)]
        material_id = str(row.values.get('mtrlId', -1))
        material_table = tables.get('EquipMtrlSetParam')
        material = material_table.rows.get(material_id) if material_table else None
        exchange = []
        valid_material = material is not None
        if material is not None:
            for slot in range(1, 7):
                suffix = f'{slot:02}'
                item_id = material.values.get('materialId' + suffix, -1)
                if item_id == -1:
                    continue
                prefix = MATERIAL_TYPES.get(material.values.get('materialCate' + suffix))
                eid = f'er:{prefix}:{item_id}'
                quantity = material.values.get('itemNum' + suffix)
                if eid not in catalog or type(quantity) is not int or quantity <= 0:
                    valid_material = False
                    break
                item = catalog[eid]
                exchange.append({'entity_id': eid, 'quantity': quantity,
                    'summary_zh': f'交换材料：{item.name_zh or item.name_en} × {quantity}',
                    'evidence_id': f'EquipMtrlSetParam:{material_id}:{slot}'})
        if valid_material and exchange:
            requirements.extend(exchange)
            refs.append(param_ref('EquipMtrlSetParam', material_id))
        elif material is not None:
            issues.append({'kind': 'shop_material_unresolved', 'shop_id': key, 'material_id': material_id})
        if row.values.get("costType")==0 and isinstance(row.values.get("value"),int) and row.values["value"]>=0:
            requirements.append({"summary_zh":f"配置基础标价 {row.values['value']} 卢恩；价格修正和交换材料尚未核验。"})
        remembrance = bool(valid_material and exchange and all(
            item_category(catalog[item['entity_id']].model_dump()) == 'items.remembrances' for item in exchange))
        record(f"convergence:shop:{key}", target, 'remembrance_exchange' if remembrance else 'merchant', key, refs,
            '参数记录了这些物品的交换材料；实际开放的商店、地点和触发条件尚未核验。' if remembrance else
            "商店条目配置；尚未确认实际开放的商店、人物、地点和交易条件。", requirements)
    return result, issues

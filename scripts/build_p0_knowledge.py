from __future__ import annotations

import ast
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUTPUT = DATA / "p0"
CONFIG_PATH = ROOT / "config" / "p0_sources.json"
ENTITY_OVERRIDES_PATH = ROOT / "config" / "p0_entity_overrides.json"
CHARACTER_RELATIONSHIPS_PATH = ROOT / "config" / "p0_character_relationships.json"
PHASE1_DOCUMENTS = DATA / "normalized" / "documents.jsonl"
ZH_FMG = DATA / "sources" / "eldenring-local-game" / "zhocn" / "item_dlc02-msgbnd-dcx"
EN_FMG = DATA / "sources" / "eldenring-local-game-en" / "engus" / "item_dlc02-msgbnd-dcx"
PARAMS = DATA / "sources" / "eldenring-local-params" / "extracted"
LOCAL_REGULATION_BND = DATA / "sources" / "eldenring-local-params" / "regulation-bin"
LEGACY_API = DATA / "sources" / "eldenring-api" / "api" / "public" / "data"
ER_ARCHIPELAGO = DATA / "sources" / "github-p0" / "er_archipelago"
ER_ARCHIPELAGO_TABLES = ER_ARCHIPELAGO / "greenfield" / "eldenring" / "tables"
ER_ARCHIPELAGO_LOTS = (
    ER_ARCHIPELAGO / "greenfield" / "eldenring" / "check_lots_table.json"
)

ENTITY_TYPES = {
    "character", "creature", "boss", "weapon", "armor", "shield", "talisman",
    "sorcery", "incantation", "ash_of_war", "spirit_ash", "consumable",
    "material", "location", "item", "skill",
}
CONTEXTS = {"shared", "pve", "pvp"}
SHIELD_WEAPON_TYPES = {65, 67, 69, 90}
WEAPON_SKILL_COMPATIBILITY = {
    1: ("dagger", "canMountWep_Dagger"),
    3: ("straight_sword", "canMountWep_SwordNormal"),
    5: ("greatsword", "canMountWep_SwordLarge"),
    7: ("colossal_sword", "canMountWep_SwordGigantic"),
    9: ("curved_sword", "canMountWep_SaberNormal"),
    11: ("curved_greatsword", "canMountWep_SaberLarge"),
    13: ("katana", "canMountWep_katana"),
    14: ("twinblade", "canMountWep_SwordDoubleEdge"),
    15: ("thrusting_sword", "canMountWep_SwordPierce"),
    16: ("heavy_thrusting_sword", "canMountWep_RapierHeavy"),
    17: ("axe", "canMountWep_AxeNormal"),
    19: ("greataxe", "canMountWep_AxeLarge"),
    21: ("hammer", "canMountWep_HammerNormal"),
    23: ("great_hammer", "canMountWep_HammerLarge"),
    24: ("flail", "canMountWep_Flail"),
    25: ("spear", "canMountWep_SpearNormal"),
    28: ("great_spear", "canMountWep_SpearHeavy"),
    29: ("halberd", "canMountWep_SpearAxe"),
    31: ("reaper", "canMountWep_Sickle"),
    35: ("fist", "canMountWep_Knuckle"),
    37: ("claw", "canMountWep_Claw"),
    39: ("whip", "canMountWep_Whip"),
    41: ("colossal_weapon", "canMountWep_AxhammerLarge"),
    50: ("light_bow", "canMountWep_BowSmall"),
    51: ("bow", "canMountWep_BowNormal"),
    53: ("greatbow", "canMountWep_BowLarge"),
    55: ("crossbow", "canMountWep_ClossBow"),
    56: ("ballista", "canMountWep_Ballista"),
    57: ("glintstone_staff", "canMountWep_Staff"),
    59: ("dual_catalyst", "canMountWep_Sorcery"),
    61: ("sacred_seal", "canMountWep_Talisman"),
    65: ("small_shield", "canMountWep_ShieldSmall"),
    67: ("medium_shield", "canMountWep_ShieldNormal"),
    69: ("greatshield", "canMountWep_ShieldLarge"),
    87: ("torch", "canMountWep_Torch"),
    88: ("hand_to_hand", "canMountWep_HandToHand"),
    89: ("perfume_bottle", "canMountWep_PerfumeBottle"),
    90: ("thrusting_shield", "canMountWep_ThrustingShield"),
    91: ("throwing_blade", "canMountWep_ThrowingWeapon"),
    92: ("backhand_blade", "canMountWep_ReverseHandSword"),
    93: ("light_greatsword", "canMountWep_LightGreatsword"),
    94: ("great_katana", "canMountWep_GreatKatana"),
    95: ("beast_claw", "canMountWep_BeastClaw"),
}
STATUS_BUILDUP_FIELDS = {
    "poizonAttackPower": "poison",
    "diseaseAttackPower": "scarlet_rot",
    "bloodAttackPower": "bleed",
    "freezeAttackPower": "frost",
    "sleepAttackPower": "sleep",
    "madnessAttackPower": "madness",
    "curseAttackPower": "death_blight",
}
UPGRADE_SUFFIX_RE = re.compile(r"[+＋][0-9０-９]+$")
FIRE_TERM_RE = re.compile(r"火属性|火焰|黑焰|癫火|熔岩")
FIRE_DAMAGE_RE = re.compile(r"(?:给予|造成|能造成|附加)[^。\n]{0,20}(?:火属性|火焰)(?:攻击力|伤害)|火属性伤害")
FIRE_BUFF_RE = re.compile(r"提升[^。\n]{0,24}火属性攻击力|强化[^。\n]{0,24}(?:火焰|火属性)|附加火属性攻击力|火焰附魔")
FIRE_DEFENSE_RE = re.compile(r"(?:提升|减少|降低)[^。\n]{0,20}火属性(?:减伤率|抗性|伤害)|火属性减伤率")
FIRE_ABILITY_RE = re.compile(r"(?:释放|喷出|形成|唤出|燃起)[^。\n]{0,12}(?:火焰|黑焰|癫火|熔岩)")
SWEEP_NOTE_RE = re.compile(r", may be sweep-granted by .+?(?= \[f\d+\]$)")
SOURCE_FLAG_RE = re.compile(r" \[f\d+\]$")
PLACEHOLDER_NAME_RE = re.compile(
    r"^\s*(?:\[ERROR\].*|%null%|(?:DLC\s+)?dummy)\s*$",
    re.IGNORECASE,
)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(
        records,
        key=lambda record: tuple(
            str(record.get(key, ""))
            for key in (
                "entity_id",
                "tag_id",
                "relationship_id",
                "relation_id",
                "reference_id",
            )
        ),
    )
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in ordered:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    return len(ordered)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    lines = [re.sub(r"[ \t\u3000]+", " ", line).strip() for line in str(value).replace("\r", "").split("\n")]
    return "\n".join(line for line in lines if line).strip()


def is_placeholder_name(value: Any) -> bool:
    """Reject internal/error labels that are not user-facing game entities."""
    return bool(PLACEHOLDER_NAME_RE.fullmatch(clean_text(value)))


def load_fmg_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    result: dict[str, str] = {}
    for element in ET.parse(path).getroot().findall("./entries/text"):
        record_id = element.get("id")
        text = clean_text(element.text)
        if record_id is not None and text and text not in {"%null%", "dummy", "DLC dummy"}:
            result[record_id] = text
    return result


def load_layered_fmg(directory: Path) -> tuple[dict[str, dict[str, str]], dict[str, set[str]]]:
    from elden_rag.ingest.convergence import read_text_directory

    tables: dict[str, dict[str, str]] = {}
    dlc_ids: dict[str, set[str]] = {}
    resolved, issues = read_text_directory(directory, directory)
    if issues:
        raise ValueError(f'conflicting FMG records: {issues[:3]}')
    for (family, record_id), row in resolved.items():
        value = clean_text(row.text)
        if value and value.casefold() not in {'dummy', 'dlc dummy'}:
            tables.setdefault(family + '.fmg', {})[record_id] = value
    for table in tables:
        base = load_fmg_file(directory / (table + '.xml'))
        dlc_ids[table] = {key for key in tables[table] if key not in base}
    return tables, dlc_ids


def load_param(path: Path) -> dict[str, dict[str, str]]:
    root = ET.parse(path).getroot()
    defaults = {field.get("name", ""): field.get("defaultValue", "") for field in root.findall("./fields/field")}
    result: dict[str, dict[str, str]] = {}
    for row in root.findall("./rows/row"):
        values = defaults.copy()
        values.update(row.attrib)
        result[values["id"]] = values
    return result


def number(value: str | None) -> int | float | None:
    if value in {None, ""}:
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return int(parsed) if parsed.is_integer() else parsed


def positive_fields(row: dict[str, str], mapping: dict[str, str]) -> dict[str, int | float]:
    result: dict[str, int | float] = {}
    for source, target in mapping.items():
        value = number(row.get(source))
        if value is not None and value > 0:
            result[target] = value
    return result


def weapon_status_buildup(
    weapon_row: dict[str, str],
    sp_effects: dict[str, dict[str, str]],
) -> dict[str, int | float]:
    """Resolve intrinsic weapon buildup from its three behavior SpEffects."""

    result: dict[str, int | float] = {}
    for field in ("spEffectBehaviorId0", "spEffectBehaviorId1", "spEffectBehaviorId2"):
        effect_id = weapon_row.get(field)
        if effect_id in {None, "", "-1", "0"}:
            continue
        effect = sp_effects.get(effect_id)
        if effect is None:
            continue
        for source, target in STATUS_BUILDUP_FIELDS.items():
            value = number(effect.get(source))
            if value is not None and value > 0:
                result[target] = result.get(target, 0) + value
    return result


def source_ref(config: dict[str, Any], source_id: str) -> dict[str, Any]:
    source = config["sources"][source_id]
    return {
        "source_id": source_id,
        "kind": source["kind"],
        "path": source["path"],
        "revision": source["revision"],
        "captured_at": source.get("captured_at", config["captured_at"]),
        "game_version": source.get("game_version", config["game_version"]),
        "license": source["license"],
        "usage_restrictions": source["usage_restrictions"],
    }


def load_python_literal(path: Path, variable: str) -> Any:
    """Read one generated constant without importing or executing third-party code."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            value = node.value
        else:
            continue
        if any(
            isinstance(target, ast.Name) and target.id == variable
            for target in targets
        ):
            return ast.literal_eval(value)
    raise KeyError(f"{variable} not found in {path}")


ITEM_ID_PREFIXES = {
    0: "weapon",
    1: "protector",
    2: "accessory",
    4: "goods",
    8: "gem",
}
ITEM_LOT_PREFIXES = {1: "goods", 2: "weapon", 3: "protector", 4: "accessory", 5: "gem"}
SHOP_PREFIXES = {0: "weapon", 1: "protector", 2: "accessory", 3: "goods", 4: "gem"}


def decode_full_item_id(full_id: int) -> str | None:
    """Decode ER's category nibble plus 28-bit Param ID into an entity ID."""
    prefix = ITEM_ID_PREFIXES.get((full_id >> 28) & 0xF)
    if prefix is None:
        return None
    return f"er:{prefix}:{full_id & 0x0FFFFFFF}"


def acquisition_type(
    tags: Iterable[str], lot_kind: str | None
) -> str:
    tag_set = set(tags)
    if "Shop" in tag_set:
        return "merchant"
    if "Boss" in tag_set:
        return "boss_reward"
    if lot_kind == "enemy":
        return "enemy_drop"
    if lot_kind == "map":
        return "pickup"
    return "unknown"


def clean_location_description(description: str) -> str:
    """Remove randomizer-only sweep notes while retaining the derived place text."""
    return SOURCE_FLAG_RE.sub("", SWEEP_NOTE_RE.sub("", description)).strip()


def build_acquisitions(
    entities: list[dict[str, Any]], config: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    locations = load_python_literal(ER_ARCHIPELAGO_TABLES / "data.py", "LOCATIONS")
    location_tags = load_python_literal(
        ER_ARCHIPELAGO_TABLES / "location_tags.py", "LOCATION_TAGS"
    )
    shop_row_ids = load_python_literal(
        ER_ARCHIPELAGO_TABLES / "shop_data.py", "SHOP_ROW_IDS"
    )
    check_lots = load_json(ER_ARCHIPELAGO_LOTS)
    lot_rows = {
        "map": load_param(LOCAL_REGULATION_BND / "ItemLotParam_map.param.xml"),
        "enemy": load_param(LOCAL_REGULATION_BND / "ItemLotParam_enemy.param.xml"),
    }
    lot_rows_by_flag = {
        kind: {
            row["getItemFlagId"]: row_id
            for row_id, row in rows.items()
            if row.get("getItemFlagId") not in {None, "", "0"}
        }
        for kind, rows in lot_rows.items()
    }
    shop_rows = load_param(LOCAL_REGULATION_BND / "ShopLineupParam.param.xml")
    entity_ids = {entity["entity_id"] for entity in entities}
    records: list[dict[str, Any]] = []
    audit = Counter()
    method_counts = Counter()

    for region, rows in locations.items():
        for description, external_location_id, flag_id in rows:
            audit["source_locations"] += 1
            tags = location_tags.get(external_location_id, [])
            flag_key = str(flag_id)
            lot_kind = next(
                (
                    kind
                    for kind in ("enemy", "map")
                    if flag_key in check_lots.get(kind, {})
                    or flag_key in lot_rows_by_flag[kind]
                ),
                None,
            )
            method = acquisition_type(tags, lot_kind)
            candidates: set[tuple[str, str]] = set()
            if method == "merchant":
                for row_id in shop_row_ids.get(str(external_location_id), []):
                    row = shop_rows.get(str(row_id), {})
                    prefix = SHOP_PREFIXES.get(int(row.get("equipType", "-1")))
                    if prefix and row.get("equipId"):
                        candidates.add((f"er:{prefix}:{int(row['equipId'])}", str(row_id)))
            elif method in {"pickup", "enemy_drop", "boss_reward"}:
                if lot_kind is None:
                    audit["no_local_param_join"] += 1
                    continue
                lot_ref = check_lots.get(lot_kind, {}).get(flag_key)
                local_row_id = (
                    str(lot_ref["lot"])
                    if lot_ref
                    else lot_rows_by_flag[lot_kind].get(flag_key)
                )
                row = lot_rows[lot_kind].get(str(local_row_id), {})
                slots = lot_ref["slots"] if lot_ref else range(1, 9)
                for slot in slots:
                    suffix = f"{slot:02}"
                    prefix = ITEM_LOT_PREFIXES.get(
                        int(row.get(f"lotItemCategory{suffix}", "-1"))
                    )
                    item_id = row.get(f"lotItemId{suffix}")
                    if prefix and item_id:
                        candidates.add(
                            (f"er:{prefix}:{int(item_id)}", str(local_row_id))
                        )
            else:
                audit["no_local_param_join"] += 1

            if not candidates:
                audit["no_local_item_candidate"] += 1
            for entity_id, local_row_id in sorted(candidates):
                if entity_id not in entity_ids:
                    audit["entity_not_in_local_corpus"] += 1
                    continue
                method_counts[method] += 1
                records.append(
                    {
                        "schema_version": 1,
                        "acquisition_id": (
                            f"er-ap:{external_location_id}:{local_row_id}:{entity_id}"
                        ),
                        "entity_id": entity_id,
                        "region": region,
                        "location": clean_location_description(description),
                        "acquisition_type": method,
                        "source_entity": None,
                        "requirements": None,
                        "prerequisites": None,
                        "earliest_stage": None,
                        "is_repeatable": None,
                        "source_record_id": str(external_location_id),
                        "source_flag_id": str(flag_id),
                        "local_param_row_id": local_row_id,
                        "source_tags": tags,
                        "verification_status": (
                            "pending_region"
                            if "region unconfirmed" in description
                            else "verified_item_id_with_derived_region"
                        ),
                        "source_refs": [
                            source_ref(config, "local_regulation"),
                            source_ref(config, "er_archipelago_locations"),
                        ],
                    }
                )
    audit["linked"] = len(records)
    return records, {
        **dict(sorted(audit.items())),
        "by_acquisition_type": dict(sorted(method_counts.items())),
    }


NPC_VARIANT_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")


def normalize_npc_param_name(value: Any) -> str:
    """Normalize only Paramdex's trailing variant note for an exact FMG-name join."""

    return NPC_VARIANT_SUFFIX_RE.sub("", clean_text(value)).strip().casefold()


def build_creature_drop_relations(
    entities: list[dict[str, Any]], config: dict[str, Any]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build deduplicated creature/item edges without importing drop probabilities."""

    npc_rows = load_param(LOCAL_REGULATION_BND / "NpcParam.param.xml")
    lot_rows = load_param(LOCAL_REGULATION_BND / "ItemLotParam_enemy.param.xml")
    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    npc_entity_by_name_id = {
        str(entity["game_id"]).split(":", 1)[1]: entity["entity_id"]
        for entity in entities
        if entity.get("entity_type") in {"creature", "boss"}
        and str(entity.get("game_id") or "").startswith("Npc:")
    }
    npc_entities_by_english_name: dict[str, list[str]] = {}
    for entity in entities:
        if entity.get("entity_type") not in {"creature", "boss"}:
            continue
        normalized = normalize_npc_param_name(entity.get("name_en"))
        if normalized:
            npc_entities_by_english_name.setdefault(normalized, []).append(
                entity["entity_id"]
            )

    audit: Counter[str] = Counter()
    edges: dict[tuple[str, str], dict[str, set[str]]] = {}
    for npc_param_id, npc_row in npc_rows.items():
        lot_id = str(npc_row.get("itemLotId_enemy") or "")
        if lot_id in {"", "-1", "0"}:
            continue
        audit["npc_rows_with_enemy_lot"] += 1
        lot_row = lot_rows.get(lot_id)
        if lot_row is None:
            audit["missing_item_lot"] += 1
            continue

        creature_entity_id = npc_entity_by_name_id.get(
            str(npc_row.get("nameId") or "")
        )
        resolution = "stable_name_id"
        if creature_entity_id is None:
            normalized = normalize_npc_param_name(npc_row.get("paramdexName"))
            candidates = npc_entities_by_english_name.get(normalized, [])
            if len(candidates) != 1:
                audit[
                    "ambiguous_or_unresolved_npc_name"
                    if candidates
                    else "unresolved_npc_name"
                ] += 1
                continue
            creature_entity_id = candidates[0]
            resolution = "unique_exact_english_name"
        audit[f"resolved_by_{resolution}"] += 1

        for slot in range(1, 9):
            suffix = f"{slot:02}"
            prefix = ITEM_LOT_PREFIXES.get(
                int(lot_row.get(f"lotItemCategory{suffix}", "-1"))
            )
            item_id = number(lot_row.get(f"lotItemId{suffix}"))
            base_point = number(lot_row.get(f"lotItemBasePoint{suffix}"))
            if prefix is None or item_id is None or item_id <= 0 or not base_point:
                continue
            item_entity_id = f"er:{prefix}:{int(item_id)}"
            if item_entity_id not in entity_by_id:
                audit["item_not_in_local_corpus"] += 1
                continue
            edge = edges.setdefault(
                (creature_entity_id, item_entity_id),
                {"npc_param_ids": set(), "item_lot_ids": set()},
            )
            edge["npc_param_ids"].add(str(npc_param_id))
            edge["item_lot_ids"].add(lot_id)

    records: list[dict[str, Any]] = []
    for (creature_entity_id, item_entity_id), provenance in sorted(edges.items()):
        raw_id = f"{creature_entity_id}|may_drop|{item_entity_id}"
        records.append(
            {
                "schema_version": 1,
                "relation_id": "er-drop:"
                + hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:20],
                "creature_entity_id": creature_entity_id,
                "item_entity_id": item_entity_id,
                "relation": "may_drop",
                "npc_param_ids": sorted(provenance["npc_param_ids"]),
                "item_lot_ids": sorted(provenance["item_lot_ids"]),
                "source_refs": [source_ref(config, "local_regulation")],
            }
        )
    audit["relations"] = len(records)
    audit["creatures"] = len({record["creature_entity_id"] for record in records})
    audit["items"] = len({record["item_entity_id"] for record in records})
    return records, dict(sorted(audit.items()))


def text_for(tables: dict[str, dict[str, str]], prefix: str, record_id: str) -> tuple[str, str | None]:
    name = tables.get(f"{prefix}Name.fmg", {}).get(record_id, "")
    parts = []
    for suffix in ("Info", "Caption", "Effect", "Info2"):
        value = tables.get(f"{prefix}{suffix}.fmg", {}).get(record_id, "")
        if value and not is_placeholder_name(value) and value not in parts:
            parts.append(value)
    return name, "\n\n".join(parts) or None


def override_source_ref(
    path: Path, metadata: dict[str, Any], source_id: str = "p0_entity_overrides"
) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "kind": "fact",
        "path": str(path.relative_to(ROOT)).replace("\\", "/"),
        "revision": f"sha256:{sha256(path)}",
        "captured_at": metadata["captured_at"],
        "game_version": None,
        "license": metadata["license"],
        "usage_restrictions": metadata["usage_restrictions"],
    }


def relationship_document_source_ref(
    document: dict[str, Any], captured_at: str
) -> dict[str, Any]:
    source = document.get("source", {})
    return {
        "source_id": source.get("dataset") or "phase1_document",
        "kind": "fact",
        "path": source.get("file") or "data/normalized/documents.jsonl",
        "revision": source.get("revision") or "unknown",
        "captured_at": captured_at,
        "game_version": source.get("game_version"),
        "license": source.get("license") or "未声明",
        "usage_restrictions": "游戏原文仅用于本地个人知识库；保留来源，不重新授权原文。",
    }


def build_character_relationships(
    entities: list[dict[str, Any]],
    path: Path = CHARACTER_RELATIONSHIPS_PATH,
    documents_path: Path = PHASE1_DOCUMENTS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build reviewed character edges only when every quote exists in its source document."""
    metadata = load_json(path)
    relationship_types = metadata["relationship_types"]
    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    documents = {
        document["id"]: document
        for document in (
            json.loads(line)
            for line in documents_path.read_text(encoding="utf-8").splitlines()
            if line
        )
    }
    records: list[dict[str, Any]] = []
    ids: set[str] = set()
    category_counts: Counter[str] = Counter()
    assertion_counts: Counter[str] = Counter()
    for raw in metadata["records"]:
        relationship_id = raw["relationship_id"]
        if relationship_id in ids:
            raise ValueError(f"人物关系 ID 重复：{relationship_id}")
        ids.add(relationship_id)
        source_id = raw["source_entity_id"]
        target_id = raw["target_entity_id"]
        if source_id not in entity_by_id or target_id not in entity_by_id:
            raise ValueError(f"人物关系端点不存在：{relationship_id}")
        for endpoint_id in (source_id, target_id):
            if entity_by_id[endpoint_id]["entity_type"] not in {"character", "boss"}:
                raise ValueError(f"人物关系端点不是人物/Boss：{relationship_id} -> {endpoint_id}")
        relation_type = raw["relationship_type"]
        if relation_type not in relationship_types:
            raise ValueError(f"未知人物关系类型：{relation_type}")
        relation_contract = relationship_types[relation_type]
        directionality = raw.get("directionality", relation_contract["directionality"])
        if directionality not in {"directed", "symmetric"}:
            raise ValueError(f"人物关系方向性非法：{relationship_id}")
        assertion_type = raw["assertion_type"]
        if assertion_type not in {"direct_fact", "plot_inference"}:
            raise ValueError(f"人物关系断言类型非法：{relationship_id}")
        confidence = float(raw["confidence"])
        if not 0 <= confidence <= 1:
            raise ValueError(f"人物关系确定程度非法：{relationship_id}")
        evidence = []
        sources = []
        for item in raw["evidence"]:
            document = documents.get(item["document_id"])
            if document is None:
                raise ValueError(f"人物关系引用文档不存在：{relationship_id} -> {item['document_id']}")
            quote = item["quote"]
            if quote not in (document.get("text") or ""):
                raise ValueError(f"人物关系引文不在原文中：{relationship_id} -> {item['document_id']}")
            ref = relationship_document_source_ref(document, metadata["captured_at"])
            evidence.append({
                "document_id": item["document_id"],
                "quote": quote,
                "source_url": document.get("source", {}).get("url")
                or document.get("source", {}).get("repository_url"),
                "source_table": document.get("source", {}).get("table"),
                "source_record_ids": document.get("source", {}).get("record_ids", []),
                "source_ref": ref,
            })
            sources.append(ref)
        category = relation_contract["category"]
        category_counts[category] += 1
        assertion_counts[assertion_type] += 1
        source_entity = entity_by_id[source_id]
        target_entity = entity_by_id[target_id]
        records.append({
            "schema_version": 1,
            "relationship_id": relationship_id,
            "source_entity_id": source_id,
            "source_entity_name": source_entity.get("name_zh") or source_entity.get("name_en"),
            "relationship_type": relation_type,
            "relationship_category": category,
            "target_entity_id": target_id,
            "target_entity_name": target_entity.get("name_zh") or target_entity.get("name_en"),
            "directionality": directionality,
            "confidence": confidence,
            "certainty": "confirmed" if confidence >= 0.95 else "high",
            "assertion_type": assertion_type,
            "inference_note": raw.get("inference_note"),
            "event_name": raw.get("event_name"),
            "evidence": evidence,
            "source_refs": deduplicate_sources(sources),
        })
    return records, {
        "records": len(records),
        "by_category": dict(sorted(category_counts.items())),
        "by_assertion_type": dict(sorted(assertion_counts.items())),
        "source_quotes_verified": sum(len(record["evidence"]) for record in records),
        "external_data_imported": False,
    }


def deduplicate_sources(sources: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    seen = set()
    for source in sources:
        key = json.dumps(source, ensure_ascii=False, sort_keys=True)
        if key not in seen:
            seen.add(key)
            result.append(source)
    return result


RELATIONSHIP_LABELS_ZH = {
    "same_identity": "同一身份",
    "child_of": "子女",
    "sibling_of": "手足",
    "spouse_of": "配偶",
    "consort_of": "伴侣",
    "friend_of": "朋友",
    "companion_of": "同伴",
    "associated_with": "相关",
    "allied_with": "结盟",
    "family_of": "亲属",
    "serves": "效忠",
    "mentor_of": "师徒",
    "hostile_to": "敌对",
    "quest_associated_with": "任务关联",
    "key_event_co_participant": "共同参与事件",
}


def write_relationship_mermaid(path: Path, relationships: list[dict[str, Any]]) -> None:
    endpoint_ids = sorted({
        endpoint_id
        for record in relationships
        for endpoint_id in (record["source_entity_id"], record["target_entity_id"])
    })
    node_ids = {entity_id: f"n{index}" for index, entity_id in enumerate(endpoint_ids)}
    names = {}
    for record in relationships:
        names[record["source_entity_id"]] = record["source_entity_name"]
        names[record["target_entity_id"]] = record["target_entity_name"]
    lines = ["flowchart LR"]
    for entity_id in endpoint_ids:
        label = str(names[entity_id]).replace('"', "'")
        lines.append(f'  {node_ids[entity_id]}["{label}"]')
    for record in relationships:
        label = RELATIONSHIP_LABELS_ZH[record["relationship_type"]]
        if record["event_name"]:
            label += f"：{record['event_name']}"
        if record["assertion_type"] == "plot_inference":
            label += "（推断）"
        arrow = "<-->" if record["directionality"] == "symmetric" else "-->"
        lines.append(
            f"  {node_ids[record['source_entity_id']]} {arrow}|{label}| "
            f"{node_ids[record['target_entity_id']]}"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def apply_entity_overrides(
    entities: list[dict[str, Any]], path: Path = ENTITY_OVERRIDES_PATH
) -> dict[str, Any]:
    """Apply reviewed classifications and aliases only by exact stable entity ID."""
    metadata = load_json(path)
    entries = metadata.get("entries", {})
    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    missing_ids = sorted(set(entries) - set(entity_by_id))
    if missing_ids:
        raise ValueError(f"实体人工映射包含不存在的稳定 ID：{missing_ids[:5]}")
    ref = override_source_ref(path, metadata)
    type_counts: Counter[str] = Counter()
    alias_count = 0
    identity_ids: set[str] = set()
    for entity_id, override in entries.items():
        entity = entity_by_id[entity_id]
        entity_type = override.get("entity_type")
        if entity_type:
            if entity_type not in ENTITY_TYPES:
                raise ValueError(f"实体人工映射类型非法：{entity_id} -> {entity_type}")
            entity["entity_type"] = entity_type
            entity["subcategory"] = entity_type
            type_counts[entity_type] += 1
        shared_aliases = sorted({
            clean_text(alias) for alias in override.get("shared_aliases", [])
            if clean_text(alias)
        })
        form_aliases = sorted({
            clean_text(alias) for alias in override.get("form_aliases", [])
            if clean_text(alias)
        })
        aliases = sorted({
            clean_text(alias)
            for alias in (*override.get("aliases", []), *shared_aliases, *form_aliases)
            if clean_text(alias)
        })
        entity["aliases"] = aliases
        identity_id = clean_text(override.get("identity_id")) or None
        entity["identity_id"] = identity_id
        entity["form_id"] = clean_text(override.get("form_id")) or None
        entity["identity_primary"] = bool(override.get("identity_primary", False))
        entity["shared_aliases"] = shared_aliases
        entity["form_aliases"] = form_aliases
        if identity_id:
            identity_ids.add(identity_id)
        explicit_evidence_aliases = override.get("evidence_aliases")
        if explicit_evidence_aliases is None:
            evidence_aliases = [*form_aliases]
            if entity["identity_primary"]:
                evidence_aliases.extend(shared_aliases)
            if not shared_aliases and not form_aliases:
                evidence_aliases.extend(aliases)
        else:
            evidence_aliases = explicit_evidence_aliases
        entity["evidence_aliases"] = sorted({
            clean_text(alias) for alias in evidence_aliases if clean_text(alias)
        })
        alias_count += len(aliases)
        entity["source_refs"].append(ref)
        entity["verification_status"] = "verified_by_game_id_and_manual_mapping"
    for identity in metadata.get("identity_entities", []):
        entity_id = identity["entity_id"]
        if entity_id in entity_by_id:
            raise ValueError(f"人工身份记录与已有实体 ID 冲突：{entity_id}")
        aliases = sorted({clean_text(alias) for alias in identity.get("aliases", []) if clean_text(alias)})
        entity = {
            "schema_version": 1,
            "entity_id": entity_id,
            "game_id": None,
            "entity_type": "character",
            "subcategory": "lore_identity",
            "name_zh": clean_text(identity.get("name_zh")) or None,
            "name_en": clean_text(identity.get("name_en")) or None,
            "aliases": aliases,
            "is_dlc": bool(identity.get("is_dlc", False)),
            "description": None,
            "identity_id": identity["identity_id"],
            "form_id": None,
            "identity_primary": True,
            "shared_aliases": aliases,
            "form_aliases": [],
            "evidence_aliases": aliases,
            "evidence_document_ids": sorted(identity.get("evidence_document_ids", [])),
            "source_refs": [ref],
            "verification_status": "verified_game_text_identity_without_standalone_npc_id",
        }
        entities.append(entity)
        entity_by_id[entity_id] = entity
        identity_ids.add(identity["identity_id"])
        type_counts["character"] += 1
        alias_count += len(aliases)
    grouped_identities: dict[str, list[dict[str, Any]]] = {}
    for entity in entities:
        if entity.get("identity_id"):
            grouped_identities.setdefault(entity["identity_id"], []).append(entity)
    for identity_id, members in grouped_identities.items():
        primaries = [member["entity_id"] for member in members if member.get("identity_primary")]
        if len(primaries) > 1:
            raise ValueError(f"身份组存在多个主记录：{identity_id} -> {primaries}")
        form_ids = [member["form_id"] for member in members if member.get("form_id")]
        if len(form_ids) != len(set(form_ids)):
            raise ValueError(f"身份组存在重复 form_id：{identity_id}")
        for member in members:
            if member.get("identity_primary"):
                continue
            leaked_aliases = set(member.get("shared_aliases", [])) & set(member.get("evidence_aliases", []))
            if leaked_aliases:
                raise ValueError(
                    f"非主形态把共享别名用于证据关联：{member['entity_id']} -> {sorted(leaked_aliases)}"
                )
    return {
        "mapped_entities": len(entries) + len(metadata.get("identity_entities", [])),
        "mapped_by_entity_type": dict(sorted(type_counts.items())),
        "identity_groups": len(identity_ids),
        "game_text_identities_without_npc_id": len(metadata.get("identity_entities", [])),
        "aliases": alias_count,
        "source_revision": ref["revision"],
        "classification_basis": metadata["classification_basis"],
    }


def make_entity(
    *, config: dict[str, Any], prefix: str, record_id: str, entity_type: str,
    subcategory: str, zh_tables: dict[str, dict[str, str]], en_tables: dict[str, dict[str, str]],
    zh_dlc: dict[str, set[str]], include_param: bool = True,
) -> dict[str, Any]:
    name_zh, description = text_for(zh_tables, prefix, record_id)
    name_en, _ = text_for(en_tables, prefix, record_id)
    refs = [source_ref(config, "local_game_zh_text")]
    if name_en:
        refs.append(source_ref(config, "local_game_en_text"))
    if include_param:
        refs.append(source_ref(config, "local_regulation"))
    entity_id = f"er:{prefix.lower()}:{record_id}"
    return {
        "schema_version": 1,
        "entity_id": entity_id,
        "game_id": f"{prefix}:{record_id}",
        "entity_type": entity_type,
        "subcategory": subcategory,
        "name_zh": name_zh or None,
        "name_en": name_en or None,
        "aliases": [],
        "identity_id": None,
        "form_id": None,
        "identity_primary": False,
        "shared_aliases": [],
        "form_aliases": [],
        "evidence_aliases": [],
        "is_dlc": record_id in zh_dlc.get(f"{prefix}Name.fmg", set()),
        "description": description,
        "source_refs": refs,
        "verification_status": "verified_by_game_id",
    }


def build_entities(config: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]], dict[str, Any]]:
    zh, zh_dlc = load_layered_fmg(ZH_FMG)
    en, _ = load_layered_fmg(EN_FMG)
    params = {
        name: load_param(PARAMS / f"{name}.param.xml")
        for name in ("Magic", "EquipParamWeapon", "EquipParamGoods", "EquipParamProtector", "EquipParamAccessory", "EquipParamGem", "SwordArtsParam")
    }
    params["SpEffectParam"] = load_param(LOCAL_REGULATION_BND / "SpEffectParam.param.xml")
    entities: list[dict[str, Any]] = []
    magic_ids = {
        key for key, row in params["Magic"].items()
        if int(row.get("ezStateBehaviorType", "-1")) in {0, 1}
        and int(params["EquipParamGoods"].get(key, {}).get("goodsType", "-1")) in {5, 16, 17, 18}
    }

    for record_id, row in params["Magic"].items():
        if record_id not in magic_ids or record_id not in zh.get("GoodsName.fmg", {}):
            continue
        behavior_type = int(row.get("ezStateBehaviorType", "-1"))
        entity_type = "sorcery" if behavior_type == 0 else "incantation" if behavior_type == 1 else "item"
        entities.append(make_entity(config=config, prefix="Goods", record_id=record_id, entity_type=entity_type,
                                    subcategory=entity_type, zh_tables=zh, en_tables=en, zh_dlc=zh_dlc))

    for record_id, row in params["EquipParamWeapon"].items():
        if record_id not in zh.get("WeaponName.fmg", {}) or row.get("originEquipWep") != record_id:
            continue
        entity_type = "shield" if int(row.get("wepType", "-1")) in SHIELD_WEAPON_TYPES else "weapon"
        entities.append(make_entity(config=config, prefix="Weapon", record_id=record_id, entity_type=entity_type,
                                    subcategory=entity_type, zh_tables=zh, en_tables=en, zh_dlc=zh_dlc))

    fixed = [
        ("Protector", "EquipParamProtector", "armor"),
        ("Accessory", "EquipParamAccessory", "talisman"),
        ("Gem", "EquipParamGem", "ash_of_war"),
    ]
    for prefix, param_name, entity_type in fixed:
        for record_id in params[param_name]:
            if record_id in zh.get(f"{prefix}Name.fmg", {}):
                entities.append(make_entity(config=config, prefix=prefix, record_id=record_id, entity_type=entity_type,
                                            subcategory=entity_type, zh_tables=zh, en_tables=en, zh_dlc=zh_dlc))

    for record_id, row in params["EquipParamGoods"].items():
        name = zh.get("GoodsName.fmg", {}).get(record_id, "")
        if not name or record_id in magic_ids or UPGRADE_SUFFIX_RE.search(name):
            continue
        goods_type = int(row.get("goodsType", "-1"))
        if goods_type in {7, 8}:
            entity_type = "spirit_ash"
        elif goods_type in {2, 14}:
            entity_type = "material"
        elif row.get("isConsume") == "1":
            entity_type = "consumable"
        else:
            entity_type = "item"
        entities.append(make_entity(config=config, prefix="Goods", record_id=record_id, entity_type=entity_type,
                                    subcategory=entity_type, zh_tables=zh, en_tables=en, zh_dlc=zh_dlc))

    for prefix, entity_type, subcategory in (("Npc", "creature", "unresolved_actor_name"), ("Place", "location", "place_name")):
        for record_id in zh.get(f"{prefix}Name.fmg", {}):
            entities.append(make_entity(config=config, prefix=prefix, record_id=record_id, entity_type=entity_type,
                                        subcategory=subcategory, zh_tables=zh, en_tables=en, zh_dlc=zh_dlc,
                                        include_param=False))

    generated_count = len(entities)
    entities = [
        entity for entity in entities
        if not is_placeholder_name(entity.get("name_zh"))
        and not is_placeholder_name(entity.get("name_en"))
    ]
    placeholder_entities_excluded = generated_count - len(entities)
    override_audit = apply_entity_overrides(entities)
    unique = {entity["entity_id"]: entity for entity in entities}
    audit = {
        "bilingual_entities": sum(bool(entity["name_zh"] and entity["name_en"]) for entity in unique.values()),
        "entities_with_description": sum(bool(entity["description"]) for entity in unique.values()),
        "placeholder_entities_excluded": placeholder_entities_excluded,
        "manual_entity_overrides": override_audit,
        "classification_basis": "Magic.ezStateBehaviorType、武器 wepType、Goods goodsType/isConsume、来源 FMG 表及按稳定 NpcName ID 校对的核心人物/Boss 映射；不使用名称模糊合并。",
    }
    return sorted(unique.values(), key=lambda entity: entity["entity_id"]), params, audit


def build_stats(entities: list[dict[str, Any]], params: dict[str, dict[str, dict[str, str]]], config: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for entity in entities:
        if not entity.get("game_id"):
            continue
        prefix, record_id = entity["game_id"].split(":", 1)
        row: dict[str, str] | None = None
        damage_types: dict[str, int | float] | None = None
        requirements: dict[str, int | float] | None = None
        weight: int | float | None = None
        fp_cost: int | float | None = None
        stamina_cost: int | float | None = None
        status_buildup: dict[str, int | float] | None = None
        upgrade_level: int | None = None
        if prefix == "Weapon":
            row = params["EquipParamWeapon"].get(record_id)
            if row:
                damage_types = positive_fields(row, {
                    "attackBasePhysics": "physical", "attackBaseMagic": "magic", "attackBaseFire": "fire",
                    "attackBaseThunder": "lightning", "attackBaseDark": "holy",
                }) or None
                requirements = positive_fields(row, {
                    "properStrength": "strength", "properAgility": "dexterity", "properMagic": "intelligence",
                    "properFaith": "faith", "properLuck": "arcane",
                }) or None
                weight = number(row.get("weight"))
                status_buildup = weapon_status_buildup(row, params["SpEffectParam"]) or None
                upgrade_level = 0
        elif entity["entity_type"] in {"sorcery", "incantation"}:
            row = params["Magic"].get(record_id)
            if row:
                requirements = positive_fields(row, {
                    "requirementIntellect": "intelligence", "requirementFaith": "faith", "requirementLuck": "arcane",
                }) or None
                fp_cost = number(row.get("mp"))
                stamina_cost = number(row.get("stamina"))
        elif prefix in {"Protector", "Accessory"}:
            table = "EquipParamProtector" if prefix == "Protector" else "EquipParamAccessory"
            row = params[table].get(record_id)
            if row:
                weight = number(row.get("weight"))
        if row is None:
            continue
        records.append({
            "schema_version": 1,
            "entity_id": entity["entity_id"],
            "game_version": config["game_version"],
            "context": "shared",
            "damage_types": damage_types,
            "requirements": requirements,
            "scaling": None,
            "weight": weight,
            "fp_cost": fp_cost,
            "stamina_cost": stamina_cost,
            "status_buildup": status_buildup,
            "upgrade_level": upgrade_level,
            "affinity": None,
            "source_refs": [source_ref(config, "local_regulation")],
        })
    return records


def build_skills_and_bindings(
    entities: list[dict[str, Any]],
    params: dict[str, dict[str, dict[str, str]]],
    config: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Build canonical skill entities and built-in weapon bindings."""

    zh, zh_dlc = load_layered_fmg(ZH_FMG)
    en, _ = load_layered_fmg(EN_FMG)
    weapons = {
        entity["game_id"].split(":", 1)[1]: entity
        for entity in entities
        if entity.get("entity_type") in {"weapon", "shield"}
        and str(entity.get("game_id") or "").startswith("Weapon:")
    }
    ash_entities = {
        entity["game_id"].split(":", 1)[1]: entity
        for entity in entities
        if entity.get("entity_type") == "ash_of_war"
        and str(entity.get("game_id") or "").startswith("Gem:")
    }
    gem_rows_by_skill: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for gem_id, entity in ash_entities.items():
        row = params["EquipParamGem"].get(gem_id)
        skill_value = number(None if row is None else row.get("swordArtsParamId"))
        if row is None or skill_value is None or int(skill_value) <= 0:
            continue
        gem_rows_by_skill.setdefault(str(int(skill_value)), []).append(
            (entity["entity_id"], row)
        )
    gem_skill_ids = set(gem_rows_by_skill)
    bound_weapons: dict[str, list[str]] = {}
    for weapon_id, entity in weapons.items():
        row = params["EquipParamWeapon"].get(weapon_id)
        skill_id = str(row.get("swordArtsParamId")) if row else ""
        if skill_id in params["SwordArtsParam"]:
            bound_weapons.setdefault(skill_id, []).append(entity["entity_id"])

    skills: list[dict[str, Any]] = []
    bindings: list[dict[str, Any]] = []
    classifications: Counter[str] = Counter()
    known_skill_ids = set(bound_weapons) | gem_skill_ids
    skill_payloads: dict[str, dict[str, Any]] = {}
    for skill_id in sorted(known_skill_ids, key=int):
        weapon_entity_ids = bound_weapons.get(skill_id, [])
        arts_row = params["SwordArtsParam"][skill_id]
        text_id = str(arts_row.get("textId") or skill_id)
        name_zh = clean_text(zh.get("ArtsName.fmg", {}).get(text_id))
        name_en = clean_text(en.get("ArtsName.fmg", {}).get(text_id))
        description_zh = clean_text(zh.get("ArtsCaption.fmg", {}).get(text_id))
        description_en = clean_text(en.get("ArtsCaption.fmg", {}).get(text_id))
        if not name_zh and not name_en:
            continue
        unique_text = description_zh.startswith("专用战技") or description_en.casefold().startswith("unique skill")
        if skill_id in gem_skill_ids or len(weapon_entity_ids) > 1:
            classification = "shared"
        elif unique_text:
            classification = "dedicated"
        else:
            classification = "unresolved"
        classifications[classification] += 1
        refs = [source_ref(config, "local_game_zh_text")]
        if name_en or description_en:
            refs.append(source_ref(config, "local_game_en_text"))
        refs.append(source_ref(config, "local_regulation"))
        skill_entity_id = f"er:skill:{skill_id}"
        payload = {
            "schema_version": 1,
            "entity_id": skill_entity_id,
            "game_id": f"SwordArts:{skill_id}",
            "entity_type": "skill",
            "subcategory": classification,
            "name_zh": name_zh or None,
            "name_en": name_en or None,
            "aliases": [],
            "identity_id": None,
            "form_id": None,
            "identity_primary": False,
            "shared_aliases": [],
            "form_aliases": [],
            "evidence_aliases": [],
            "is_dlc": text_id in zh_dlc.get("ArtsName.fmg", set()),
            "description": description_zh or description_en or None,
            "source_refs": refs,
            "verification_status": "verified_by_game_id",
        }
        skills.append(payload)
        skill_payloads[skill_id] = payload

    compatibility_audit: Counter[str] = Counter()
    for weapon_id, entity in sorted(weapons.items(), key=lambda item: int(item[0])):
        row = params["EquipParamWeapon"].get(weapon_id)
        if row is None:
            continue
        skill_value = number(row.get("swordArtsParamId"))
        skill_id = "" if skill_value is None else str(int(skill_value))
        category_rule = WEAPON_SKILL_COMPATIBILITY.get(int(number(row.get("wepType")) or -1))
        category = category_rule[0] if category_rule else None
        resolved = category is not None
        replaceable = (
            int(number(row.get("gemMountType")) or 0) == 2
            and int(number(row.get("disableGemAttr")) or 0) == 0
            and resolved
        )
        compatibility_audit["replaceable" if replaceable else "fixed"] += 1
        if not resolved:
            compatibility_audit["unresolved_category"] += 1
        if skill_id in skill_payloads:
            bindings.append({
                "schema_version": 1,
                "relation_id": f"er-ws:{weapon_id}:{skill_id}:default",
                "weapon_entity_id": entity["entity_id"],
                "skill_entity_id": f"er:skill:{skill_id}",
                "binding_kind": "built_in" if resolved else "unresolved",
                "is_primary": True,
                "slot_role": "default_active",
                "is_default": True,
                "is_replaceable": replaceable,
                "compatibility_category": category,
                "resolution_status": "resolved" if resolved else "unresolved",
                "gem_entity_ids": [],
                "source_refs": [source_ref(config, "local_regulation")],
            })
        if not replaceable or category_rule is None:
            continue
        _, flag = category_rule
        for candidate_skill_id, gem_rows in sorted(gem_rows_by_skill.items(), key=lambda item: int(item[0])):
            if candidate_skill_id == skill_id or candidate_skill_id not in skill_payloads:
                continue
            matching_gems = sorted(
                gem_entity_id
                for gem_entity_id, gem_row in gem_rows
                if int(number(gem_row.get(flag)) or 0) == 1
            )
            if not matching_gems:
                continue
            bindings.append({
                "schema_version": 1,
                "relation_id": f"er-ws:{weapon_id}:{candidate_skill_id}:candidate",
                "weapon_entity_id": entity["entity_id"],
                "skill_entity_id": f"er:skill:{candidate_skill_id}",
                "binding_kind": "ash_compatible",
                "is_primary": False,
                "slot_role": "compatible_candidate",
                "is_default": False,
                "is_replaceable": True,
                "compatibility_category": category,
                "resolution_status": "resolved",
                "gem_entity_ids": matching_gems,
                "source_refs": [source_ref(config, "local_regulation")],
            })
            compatibility_audit["candidate_relations"] += 1
    return skills, bindings, {
        **dict(sorted(classifications.items())),
        **dict(sorted(compatibility_audit.items())),
    }


def fire_subtype(text: str) -> str:
    if "黑焰" in text:
        return "black_flame"
    if "癫火" in text:
        return "frenzied_flame"
    if "熔岩" in text:
        return "magma"
    return "fire"


def build_theme_tags(entities: list[dict[str, Any]], stats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats_by_id = {record["entity_id"]: record for record in stats}
    tags: list[dict[str, Any]] = []
    for entity in entities:
        text = "\n".join(filter(None, (entity["name_zh"], entity["description"])))
        stat = stats_by_id.get(entity["entity_id"], {})
        candidates: list[tuple[str, str, str, str, bool]] = []
        fire_value = (stat.get("damage_types") or {}).get("fire")
        if fire_value:
            candidates.append(("actual_fire_damage", fire_subtype(text), "structured_mechanism", f"attackBaseFire={fire_value}", True))
        elif FIRE_DAMAGE_RE.search(text):
            candidates.append(("actual_fire_damage", fire_subtype(text), "game_text", FIRE_DAMAGE_RE.search(text).group(0), True))
        if FIRE_BUFF_RE.search(text):
            relation = "fire_boosting_equipment" if entity["entity_type"] in {"armor", "talisman", "weapon", "shield"} else "fire_buff"
            candidates.append((relation, fire_subtype(text), "game_text", FIRE_BUFF_RE.search(text).group(0), True))
        if entity["entity_type"] == "ash_of_war" and FIRE_TERM_RE.search(text):
            candidates.append(("flame_skill", fire_subtype(text), "game_text", FIRE_TERM_RE.search(text).group(0), True))
        if entity["entity_type"] in {"incantation", "sorcery"} and FIRE_TERM_RE.search(text):
            candidates.append(("fire_spell", fire_subtype(text), "game_text", FIRE_TERM_RE.search(text).group(0), True))
        subtype = fire_subtype(text)
        if entity["entity_type"] == "consumable" and re.search(r"(?:丢|投掷|壶)", text) and (
            FIRE_DAMAGE_RE.search(text) or subtype in {"black_flame", "frenzied_flame", "magma"}
        ):
            evidence_match = FIRE_DAMAGE_RE.search(text) or FIRE_TERM_RE.search(text)
            candidates.append(("fire_throwable", subtype, "game_text", evidence_match.group(0), True))
        if FIRE_DEFENSE_RE.search(text):
            candidates.append(("fire_defense", subtype, "game_text", FIRE_DEFENSE_RE.search(text).group(0), False))
        if FIRE_ABILITY_RE.search(text) and entity["entity_type"] not in {"incantation", "sorcery", "ash_of_war"}:
            candidates.append(("fire_ability", subtype, "game_text", FIRE_ABILITY_RE.search(text).group(0), True))
        if FIRE_TERM_RE.search(text) and not candidates:
            candidates.append(("lore_or_appearance_only", fire_subtype(text), "game_text", FIRE_TERM_RE.search(text).group(0), False))
        seen: set[tuple[str, str]] = set()
        for relation, subtype, basis, evidence, include in candidates:
            if (relation, subtype) in seen:
                continue
            seen.add((relation, subtype))
            raw_id = f"{entity['entity_id']}|fire|{subtype}|{relation}"
            tags.append({
                "schema_version": 1,
                "tag_id": "tag:" + hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:20],
                "entity_id": entity["entity_id"],
                "theme": "fire",
                "subtype": subtype,
                "relation": relation,
                "include_in_build": include,
                "basis": basis,
                "evidence": evidence,
                "source_refs": entity["source_refs"] if basis == "game_text" else stat["source_refs"],
            })
    return tags


def pve_visible(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [record for record in records if record.get("context") in {"shared", "pve"}]


def find_sample(entities: list[dict[str, Any]], tags: list[dict[str, Any]], name: str) -> dict[str, Any]:
    matches = [entity for entity in entities if entity.get("name_zh") == name]
    if not matches:
        return {"found": False}
    entity = matches[0]
    return {
        "found": True,
        "entity_id": entity["entity_id"],
        "entity_type": entity["entity_type"],
        "tags": sorted({tag["relation"] + ":" + tag["subtype"] for tag in tags if tag["entity_id"] == entity["entity_id"]}),
    }


def find_lore_only_sample(entities: list[dict[str, Any]], tags: list[dict[str, Any]]) -> dict[str, Any]:
    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    for tag in tags:
        if tag["relation"] == "lore_or_appearance_only":
            entity = entity_by_id[tag["entity_id"]]
            return {
                "entity_id": entity["entity_id"],
                "name_zh": entity["name_zh"],
                "entity_type": entity["entity_type"],
                "include_in_build": False,
                "evidence": tag["evidence"],
            }
    return {"found": False}


def audit_legacy_sources(entities: list[dict[str, Any]]) -> dict[str, Any]:
    legacy_report_path = DATA / "reports" / "quality_report.json"
    legacy_counts = load_json(legacy_report_path).get("counts", {}) if legacy_report_path.exists() else {}
    local_names: dict[str, int] = Counter(
        entity["name_en"] for entity in entities if entity.get("name_en")
    )
    api_total = 0
    name_only_overlap = 0
    item_location_records = 0
    numeric_coverage: dict[str, dict[str, int]] = {}
    item_stems = {"ammos", "armors", "ashes", "incantations", "items", "shields", "sorceries", "spirits", "talismans", "weapons"}
    for path in sorted(LEGACY_API.glob("*.json")):
        records = load_json(path)
        api_total += len(records)
        name_only_overlap += sum(local_names.get(clean_text(record.get("name")), 0) == 1 for record in records)
        if path.stem in item_stems:
            item_location_records += sum(bool(clean_text(record.get("location"))) for record in records)
        if path.stem == "weapons":
            numeric_coverage["weapons"] = {
                "records": len(records),
                "damage": sum(bool(record.get("attack")) for record in records),
                "requirements": sum(bool(record.get("requiredAttributes")) for record in records),
                "weight": sum(record.get("weight") is not None for record in records),
            }
        if path.stem in {"incantations", "sorceries"}:
            numeric_coverage[path.stem] = {
                "records": len(records),
                "fp_cost": sum(record.get("cost") is not None for record in records),
                "requirements": sum(bool(record.get("requires")) for record in records),
            }
    return {
        "legacy_documents": legacy_counts,
        "legacy_api_records": api_total,
        "legacy_api_unique_name_overlap_with_local_entities": name_only_overlap,
        "legacy_api_item_records_with_location": item_location_records,
        "legacy_api_numeric_field_coverage": numeric_coverage,
        "alignment_decision": "旧英文 API 使用来源自定义 ID；名称重合仅用于审计，未用于中英实体合并。P0 改用本地中英文 FMG 的相同游戏 ID。",
        "stable_ids_now_available": ["Goods", "Weapon", "Protector", "Accessory", "Gem", "NpcName", "PlaceName"],
        "local_regulation_status": "已从游戏安装只读复制 regulation.bin，并提取本轮所需 Param；未写入游戏目录。",
    }


def main() -> int:
    config = load_json(CONFIG_PATH)
    entities, params, audit = build_entities(config)
    skills, weapon_skill_bindings, skill_classifications = build_skills_and_bindings(
        entities, params, config
    )
    entities.extend(skills)
    entities.sort(key=lambda entity: entity["entity_id"])
    audit["bilingual_entities"] = sum(
        bool(entity.get("name_zh") and entity.get("name_en")) for entity in entities
    )
    audit["entities_with_description"] = sum(
        bool(entity.get("description")) for entity in entities
    )
    stats = build_stats(entities, params, config)
    acquisitions, acquisition_audit = build_acquisitions(entities, config)
    creature_drop_relations, creature_drop_audit = build_creature_drop_relations(
        entities, config
    )
    reviews: list[dict[str, Any]] = []
    tags = build_theme_tags(entities, stats)
    relationships, relationship_audit = build_character_relationships(entities)
    skill_reference_values: list[dict[str, Any]] = []

    outputs = {
        "entities.jsonl": entities,
        "pve_stats.jsonl": stats,
        "acquisitions.jsonl": acquisitions,
        "reviews.jsonl": reviews,
        "theme_tags.jsonl": tags,
        "character_relationships.jsonl": relationships,
        "weapon_skill_relations.jsonl": weapon_skill_bindings,
        "skill_reference_values.jsonl": skill_reference_values,
        "creature_drop_relations.jsonl": creature_drop_relations,
    }
    counts = {name: write_jsonl(OUTPUT / name, records) for name, records in outputs.items()}
    relationship_graph_path = OUTPUT / "character_relationships.mmd"
    write_relationship_mermaid(relationship_graph_path, relationships)
    type_counts = Counter(entity["entity_type"] for entity in entities)
    tag_counts = Counter(tag["relation"] for tag in tags)
    report = {
        "schema_version": 1,
        "generated_from_capture_date": config["captured_at"],
        "game_version": config["game_version"],
        "counts": {**counts, "by_entity_type": dict(sorted(type_counts.items())), "by_theme_relation": dict(sorted(tag_counts.items()))},
        "linkage": {
            "bilingual_entities": audit["bilingual_entities"],
            "bilingual_rate": round(audit["bilingual_entities"] / len(entities), 6) if entities else 0,
            "stats_linked": len(stats),
            "stats_unlinked": 0,
            "acquisitions_unlinked": 0,
            "acquisition_candidates_unlinked": acquisition_audit.get(
                "entity_not_in_local_corpus", 0
            ),
            "reviews_unlinked": 0,
            "theme_tags_unlinked": 0,
            "relationships_unlinked": 0,
            "weapon_skill_bindings_unlinked": 0,
            "skill_reference_values_unlinked": 0,
            "creature_drop_relations_unlinked": 0,
        },
        "classification": audit,
        "acquisitions": acquisition_audit,
        "character_relationships": relationship_audit,
        "skills": {
            "entities": len(skills),
            "bindings": len(weapon_skill_bindings),
            "by_classification": skill_classifications,
        },
        "creature_drops": creature_drop_audit,
        "legacy_source_audit": audit_legacy_sources(entities),
        "acceptance_samples": {
            name: find_sample(entities, tags, name)
            for name in ("火焰啊，赐予我力量！", "火焰壶", "夜与火之剑", "黑焰", "癫火", "熔岩球")
        },
        "lore_only_sample": find_lore_only_sample(entities, tags),
        "confirmed_gaps": [
            "已按稳定 NpcName ID 扩充核心人物与 Boss，并为无独立 NpcName 行的少量核心人物建立明确标注的游戏原文身份记录；其余未列入映射的 NpcName 仍为 creature/unresolved_actor_name。",
            "获取位置已接入许可明确的派生数据；来源未给出精确原版游戏补丁号，按稳定事实使用并保留提交与输入哈希。",
            "部分来源位置缺少本地 ItemLot/ShopLineup 数字连接，未导入，不通过描述文字或同名匹配猜测。",
            "尚未导入攻略、Wiki、视频或社区评价；reviews.jsonl 当前为空，事实层与观点层保持分离。",
            "武器 scaling 与战技/法术真实伤害链仍需解析更多 Param 关联；未知值保持 null。",
            "当前参数只生成基础（upgrade_level=0）武器数值，不生成升级/质变组合，也不做 DPS 推导。",
            "生物掉落关系只导入 NpcParam 到官方 NpcName 的稳定 ID 或唯一英文精确匹配；歧义、无实体端点与无法验证的记录保持未导入。",
            "人物关系层是面向高频核心人物的 22 条人工校对小样本，并非完整剧情关系网；剧情推断已与直接事实分栏，不能在展示层省略。",
        ],
    }
    write_json(OUTPUT / "quality_report.json", report)

    output_manifest = {
        "schema_version": 1,
        "generated_from_capture_date": config["captured_at"],
        "game_version": config["game_version"],
        "sources": {
            **config["sources"],
            "p0_entity_overrides": {
                key: value
                for key, value in override_source_ref(
                    ENTITY_OVERRIDES_PATH, load_json(ENTITY_OVERRIDES_PATH)
                ).items()
                if key != "source_id"
            },
            "p0_character_relationships": {
                key: value
                for key, value in override_source_ref(
                    CHARACTER_RELATIONSHIPS_PATH,
                    load_json(CHARACTER_RELATIONSHIPS_PATH),
                    "p0_character_relationships",
                ).items()
                if key != "source_id"
            },
        },
        "outputs": [
            {"path": path.name, "records": counts[path.name], "bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in sorted(OUTPUT.glob("*.jsonl"))
        ],
        "artifacts": [
            {
                "path": relationship_graph_path.name,
                "bytes": relationship_graph_path.stat().st_size,
                "sha256": sha256(relationship_graph_path),
            }
        ],
        "quality_report": "quality_report.json",
    }
    write_json(OUTPUT / "manifest.json", output_manifest)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

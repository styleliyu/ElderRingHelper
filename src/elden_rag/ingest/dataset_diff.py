"""Offline cross-dataset identity mapping and Vanilla <-> Convergence field diff."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
from typing import Any

from elden_rag.domain.entry_detail import (
    DatasetDiffData,
    DatasetDiffItem,
    DatasetDiffSection,
    DetailSourceRef,
    ModDiffStatus,
)
from elden_rag.ingest.convergence import read_param
from elden_rag.ingest.equipment import ARMOR_CUT_FIELDS, STATUS_FIELDS


_FONT_TAG_RE = re.compile(r"</?font\b[^>]*>", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")

_COMPATIBLE_TYPE_GROUPS: tuple[frozenset[str], ...] = (
    frozenset({"weapon", "shield", "ammo"}),
    frozenset({"npc", "character", "creature", "boss"}),
    frozenset({"item", "consumable", "material", "spirit_ash", "sorcery", "incantation"}),
)

_PARAM_BACKED_TYPES: frozenset[str] = frozenset({
    "weapon",
    "shield",
    "ammo",
    "armor",
    "talisman",
    "sorcery",
    "incantation",
    "item",
    "consumable",
    "material",
    "spirit_ash",
    "skill",
    "ash_of_war",
})

_TEXT_ONLY_FULL_TYPES: frozenset[str] = frozenset({"location"})

_WEAPON_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("properStrength", "力气需求", "requirement", None),
    ("properAgility", "灵巧需求", "requirement", None),
    ("properMagic", "智力需求", "requirement", None),
    ("properFaith", "信仰需求", "requirement", None),
    ("properLuck", "感应需求", "requirement", None),
    ("attackBasePhysics", "基础物理攻击", "attack", None),
    ("attackBaseMagic", "基础魔力攻击", "attack", None),
    ("attackBaseFire", "基础火攻击", "attack", None),
    ("attackBaseThunder", "基础雷攻击", "attack", None),
    ("attackBaseDark", "基础圣攻击", "attack", None),
    ("attackBaseStamina", "基础精力削减", "attack", None),
    ("physGuardCutRate", "物理减伤率", "defense", "%"),
    ("magGuardCutRate", "魔力减伤率", "defense", "%"),
    ("fireGuardCutRate", "火减伤率", "defense", "%"),
    ("thunGuardCutRate", "雷减伤率", "defense", "%"),
    ("darkGuardCutRate", "圣减伤率", "defense", "%"),
    ("staminaGuardDef", "防御强度", "defense", None),
    ("weight", "重量", "weight", None),
    ("correctStrength", "力气补正系数", "other", None),
    ("correctAgility", "灵巧补正系数", "other", None),
    ("correctMagic", "智力补正系数", "other", None),
    ("correctFaith", "信仰补正系数", "other", None),
    ("correctLuck", "感应补正系数", "other", None),
    ("swordArtsParamId", "战技编号", "other", None),
)

_MAGIC_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("mp", "消耗专注值", "cost", None),
    ("stamina", "消耗精力", "cost", None),
    ("slotLength", "记忆格数", "cost", None),
    ("requirementIntellect", "智力需求", "requirement", None),
    ("requirementFaith", "信仰需求", "requirement", None),
    ("requirementLuck", "感应需求", "requirement", None),
)

_GOODS_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("consumeMP", "消耗专注值", "cost", None),
    ("consumeHP", "消耗生命值", "cost", None),
    ("maxNum", "持有上限", "other", None),
    ("maxRepositoryNum", "木箱上限", "other", None),
)

_ACCESSORY_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("weight", "重量", "weight", None),
    ("refId", "效果参数编号", "other", None),
)

_ARMOR_CUT_LABELS: dict[str, str] = {
    "physical": "物理减伤率",
    "slash": "斩击减伤率",
    "strike": "打击减伤率",
    "pierce": "突刺减伤率",
    "magic": "魔力减伤率",
    "fire": "火减伤率",
    "lightning": "雷减伤率",
    "holy": "圣减伤率",
}

_STATUS_LABELS: dict[str, str] = {
    "poison": "中毒累积",
    "scarlet_rot": "猩红腐败累积",
    "bleed": "出血累积",
    "frost": "冻伤累积",
    "sleep": "睡眠累积",
    "madness": "发狂累积",
    "death_blight": "骤死累积",
}

_SWORD_ARTS_FIELDS: tuple[tuple[str, str, str, str | None, bool], ...] = (
    ("useMagicPoint_L1", "轻战技专注消耗", "cost", None, True),
    ("useMagicPoint_L2", "主战技专注消耗", "cost", None, True),
    ("useMagicPoint_R1", "衍生轻击专注消耗", "cost", None, True),
    ("useMagicPoint_R2", "衍生重击专注消耗", "cost", None, True),
    ("usePoint_L1", "轻战技点数消耗", "cost", None, True),
    ("usePoint_L2", "主战技点数消耗", "cost", None, True),
    ("usePoint_R1", "衍生轻击点数消耗", "cost", None, True),
    ("usePoint_R2", "衍生重击点数消耗", "cost", None, True),
    ("artsSpeedType", "发动速度类型", "other", None, False),
    ("isRefRightArts", "引用右手战技", "other", None, False),
    ("isGrayoutLeftHand", "左手禁用限制", "other", None, False),
    ("isGrayoutRightHand", "右手禁用限制", "other", None, False),
    ("isGrayoutBothHand", "双持禁用限制", "other", None, False),
)

_GEM_FIELDS: tuple[tuple[str, str, str, str | None, bool], ...] = (
    ("swordArtsParamId", "绑定战技编号", "other", None, True),
    ("defaultWepAttr", "默认赋予质变", "other", None, True),
    ("isSpecialSwordArt", "专用战技标记", "other", None, False),
    ("spEffectId0", "附加效果 1", "other", None, True),
    ("spEffectId1", "附加效果 2", "other", None, True),
    ("spEffectId2", "附加效果 3", "other", None, True),
    ("spEffectId_forAtk0", "攻击附加效果 1", "other", None, True),
    ("spEffectId_forAtk1", "攻击附加效果 2", "other", None, True),
    ("spEffectId_forAtk2", "攻击附加效果 3", "other", None, True),
)

_GEM_ATTR_FIELDS: tuple[str, ...] = tuple(f"configurableWepAttr{i:02d}" for i in range(24))

PARAM_TABLES_FOR_DIFF: tuple[str, ...] = (
    "EquipParamWeapon",
    "EquipParamProtector",
    "EquipParamAccessory",
    "EquipParamGoods",
    "Magic",
    "SpEffectParam",
    "SwordArtsParam",
    "EquipParamGem",
)


@dataclass(frozen=True)
class EntityRecord:
    entity_id: str
    entity_type: str
    name_zh: str | None
    name_en: str | None
    description: str | None
    identity_id: str | None = None
    identity_primary: bool = False
    game_id: str | None = None


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = _FONT_TAG_RE.sub("", value)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned or None


def _description_lines(value: str | None) -> Counter[str]:
    if value is None:
        return Counter()
    cleaned = _FONT_TAG_RE.sub("", value)
    lines = [_WS_RE.sub(" ", line).strip() for line in cleaned.splitlines()]
    return Counter(line for line in lines if line)


def _descriptions_equal(left: str | None, right: str | None) -> bool:
    return _description_lines(left) == _description_lines(right)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _format_number(value: int | float) -> int | float:
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return round(value, 2)
    return value


def _numeric_delta(vanilla: int | float | None, mod: int | float | None, unit: str | None = None) -> str | None:
    if vanilla is None or mod is None:
        return "变更"
    diff = mod - vanilla
    if isinstance(diff, float):
        diff = round(diff, 2)
        if diff.is_integer():
            diff = int(diff)
    sign = "+" if diff > 0 else ""
    suffix = unit or ""
    return f"{sign}{diff}{suffix}"


def _numbers_equal(left: int | float | None, right: int | float | None) -> bool:
    if left is None and right is None:
        return True
    if left is None or right is None:
        return False
    return abs(float(left) - float(right)) < 1e-6


def _compatible_types(left: str, right: str) -> bool:
    if left == right:
        return True
    return any(left in group and right in group for group in _COMPATIBLE_TYPE_GROUPS)


def _compare_numeric_field(
    items: list[DatasetDiffItem],
    *,
    field: str,
    label: str,
    category: str,
    vanilla: Any,
    mod: Any,
    unit: str | None = None,
    ignore_negative: bool = False,
) -> None:
    v_val: int | float | None = _format_number(vanilla) if _is_number(vanilla) else None
    m_val: int | float | None = _format_number(mod) if _is_number(mod) else None
    if ignore_negative:
        if v_val is not None and v_val < 0:
            v_val = None
        if m_val is not None and m_val < 0:
            m_val = None
    if _numbers_equal(v_val, m_val):
        return
    items.append(
        DatasetDiffItem(
            field=field,
            label=label,
            vanilla_value=v_val,
            mod_value=m_val,
            delta=_numeric_delta(v_val, m_val, unit),
            unit=unit,
            category=category,  # type: ignore[arg-type]
        )
    )


def _weapon_status_buildup(row: Mapping[str, Any], sp_effects: Mapping[str, Any]) -> dict[str, int | float | None] | None:
    if not sp_effects:
        return None
    totals: dict[str, float] = {key: 0.0 for key in STATUS_FIELDS}
    for slot in range(3):
        effect_id = row.get(f"spEffectBehaviorId{slot}")
        if not isinstance(effect_id, int) or effect_id <= 0:
            continue
        effect = sp_effects.get(str(effect_id))
        if effect is None:
            return None
        effect_values = effect if isinstance(effect, Mapping) else effect.values
        for key, field in STATUS_FIELDS.items():
            val = effect_values.get(field)
            if _is_number(val) and float(val) > 0:
                totals[key] += float(val)
    return {key: _format_number(value) for key, value in totals.items()}


def _extract_param_rows(
    tables: Mapping[str, Any],
    table_name: str,
    record_id: str,
) -> Mapping[str, Any] | None:
    table = tables.get(table_name)
    if table is None:
        return None
    rows = table.rows if hasattr(table, "rows") else table
    row = rows.get(record_id)
    if row is None:
        return None
    return row if isinstance(row, Mapping) else row.values


def _compare_params(
    entity: EntityRecord,
    vanilla_tables: Mapping[str, Any],
    mod_tables: Mapping[str, Any],
    items: list[DatasetDiffItem],
) -> tuple[bool, tuple[str, ...]]:
    """Compare raw param rows; return (fully_compared, table_names_used)."""
    parts = entity.entity_id.split(":")
    if len(parts) != 3:
        return False, ()
    prefix, record_id = parts[1], parts[2]
    etype = entity.entity_type

    if prefix == "weapon" and etype in {"weapon", "shield", "ammo"}:
        v_row = _extract_param_rows(vanilla_tables, "EquipParamWeapon", record_id)
        m_row = _extract_param_rows(mod_tables, "EquipParamWeapon", record_id)
        if v_row is None or m_row is None:
            return False, ()
        for field, label, category, unit in _WEAPON_FIELDS:
            _compare_numeric_field(
                items,
                field=field,
                label=label,
                category=category,
                vanilla=v_row.get(field),
                mod=m_row.get(field),
                unit=unit,
            )
        v_sp = vanilla_tables.get("SpEffectParam")
        m_sp = mod_tables.get("SpEffectParam")
        v_sp_rows = v_sp.rows if hasattr(v_sp, "rows") else (v_sp or {})
        m_sp_rows = m_sp.rows if hasattr(m_sp, "rows") else (m_sp or {})
        v_status = _weapon_status_buildup(v_row, v_sp_rows)
        m_status = _weapon_status_buildup(m_row, m_sp_rows)
        used = ["EquipParamWeapon"]
        if v_status is not None and m_status is not None:
            used.append("SpEffectParam")
            for key, label in _STATUS_LABELS.items():
                _compare_numeric_field(
                    items,
                    field=f"status.{key}",
                    label=label,
                    category="status",
                    vanilla=v_status.get(key),
                    mod=m_status.get(key),
                )
        return True, tuple(used)

    if prefix == "protector" and etype == "armor":
        v_row = _extract_param_rows(vanilla_tables, "EquipParamProtector", record_id)
        m_row = _extract_param_rows(mod_tables, "EquipParamProtector", record_id)
        if v_row is None or m_row is None:
            return False, ()
        _compare_numeric_field(
            items,
            field="weight",
            label="重量",
            category="weight",
            vanilla=v_row.get("weight"),
            mod=m_row.get("weight"),
        )
        for key, raw_prefix in ARMOR_CUT_FIELDS.items():
            raw_field = raw_prefix + "DamageCutRate"
            v_rate = v_row.get(raw_field)
            m_rate = m_row.get(raw_field)
            v_cut = round((1.0 - float(v_rate)) * 100.0, 1) if _is_number(v_rate) else None
            m_cut = round((1.0 - float(m_rate)) * 100.0, 1) if _is_number(m_rate) else None
            _compare_numeric_field(
                items,
                field=f"negation.{key}",
                label=_ARMOR_CUT_LABELS[key],
                category="defense",
                vanilla=v_cut,
                mod=m_cut,
                unit="%",
            )
        v_poise_raw = v_row.get("toughnessCorrectRate")
        m_poise_raw = m_row.get("toughnessCorrectRate")
        v_poise = round(float(v_poise_raw) * 1000) if _is_number(v_poise_raw) else None
        m_poise = round(float(m_poise_raw) * 1000) if _is_number(m_poise_raw) else None
        _compare_numeric_field(
            items,
            field="poise",
            label="强韧度",
            category="defense",
            vanilla=v_poise,
            mod=m_poise,
        )
        return True, ("EquipParamProtector",)

    if prefix == "goods" and etype in {"sorcery", "incantation"}:
        v_row = _extract_param_rows(vanilla_tables, "Magic", record_id)
        m_row = _extract_param_rows(mod_tables, "Magic", record_id)
        if v_row is None or m_row is None:
            return False, ()
        for field, label, category, unit in _MAGIC_FIELDS:
            _compare_numeric_field(
                items,
                field=field,
                label=label,
                category=category,
                vanilla=v_row.get(field),
                mod=m_row.get(field),
                unit=unit,
                ignore_negative=field in {"requirementIntellect", "requirementFaith", "requirementLuck"},
            )
        return True, ("Magic",)

    if prefix == "goods" and etype in {"item", "consumable", "material", "spirit_ash"}:
        v_row = _extract_param_rows(vanilla_tables, "EquipParamGoods", record_id)
        m_row = _extract_param_rows(mod_tables, "EquipParamGoods", record_id)
        if v_row is None or m_row is None:
            return False, ()
        for field, label, category, unit in _GOODS_FIELDS:
            _compare_numeric_field(
                items,
                field=field,
                label=label,
                category=category,
                vanilla=v_row.get(field),
                mod=m_row.get(field),
                unit=unit,
                ignore_negative=field in {"consumeMP", "consumeHP"},
            )
        return True, ("EquipParamGoods",)

    if prefix == "accessory" and etype == "talisman":
        v_row = _extract_param_rows(vanilla_tables, "EquipParamAccessory", record_id)
        m_row = _extract_param_rows(mod_tables, "EquipParamAccessory", record_id)
        if v_row is None or m_row is None:
            return False, ()
        for field, label, category, unit in _ACCESSORY_FIELDS:
            _compare_numeric_field(
                items,
                field=field,
                label=label,
                category=category,
                vanilla=v_row.get(field),
                mod=m_row.get(field),
                unit=unit,
            )
        return True, ("EquipParamAccessory",)

    if prefix == "skill" and etype == "skill":
        v_row = _extract_param_rows(vanilla_tables, "SwordArtsParam", record_id)
        m_row = _extract_param_rows(mod_tables, "SwordArtsParam", record_id)
        if v_row is None or m_row is None:
            return False, ()
        for field, label, category, unit, ignore_neg in _SWORD_ARTS_FIELDS:
            _compare_numeric_field(
                items,
                field=field,
                label=label,
                category=category,
                vanilla=v_row.get(field),
                mod=m_row.get(field),
                unit=unit,
                ignore_negative=ignore_neg,
            )
        return True, ("SwordArtsParam",)

    if prefix == "gem" and etype == "ash_of_war":
        v_row = _extract_param_rows(vanilla_tables, "EquipParamGem", record_id)
        m_row = _extract_param_rows(mod_tables, "EquipParamGem", record_id)
        if v_row is None or m_row is None:
            return False, ()
        for field, label, category, unit, ignore_neg in _GEM_FIELDS:
            _compare_numeric_field(
                items,
                field=field,
                label=label,
                category=category,
                vanilla=v_row.get(field),
                mod=m_row.get(field),
                unit=unit,
                ignore_negative=ignore_neg,
            )
        v_attrs = {f for f in _GEM_ATTR_FIELDS if v_row.get(f) == 1}
        m_attrs = {f for f in _GEM_ATTR_FIELDS if m_row.get(f) == 1}
        if v_attrs != m_attrs:
            items.append(
                DatasetDiffItem(
                    field="configurableWepAttrs",
                    label="可赋予质变组合",
                    vanilla_value=f"{len(v_attrs)} 种",
                    mod_value=f"{len(m_attrs)} 种",
                    delta=_numeric_delta(len(v_attrs), len(m_attrs), " 种") if len(v_attrs) != len(m_attrs) else "组合调整",
                    category="other",
                )
            )
        v_mounts = {
            k for k, v in v_row.items()
            if k.startswith("canMountWep_") and "reserved" not in k.lower() and v == 1
        }
        m_mounts = {
            k for k, v in m_row.items()
            if k.startswith("canMountWep_") and "reserved" not in k.lower() and v == 1
        }
        if v_mounts != m_mounts:
            items.append(
                DatasetDiffItem(
                    field="canMountWepTypes",
                    label="可装备武器类别",
                    vanilla_value=f"{len(v_mounts)} 类",
                    mod_value=f"{len(m_mounts)} 类",
                    delta=_numeric_delta(len(v_mounts), len(m_mounts), " 类") if len(v_mounts) != len(m_mounts) else "类别调整",
                    category="other",
                )
            )
        return True, ("EquipParamGem",)

    return False, ()


def _canonical_map(entities: Sequence[EntityRecord]) -> tuple[dict[str, EntityRecord], dict[str, str]]:
    by_id = {e.entity_id: e for e in entities}
    groups: dict[str, list[EntityRecord]] = defaultdict(list)
    for entity in entities:
        groups[entity.identity_id or entity.entity_id].append(entity)
    canonical_of: dict[str, str] = {}
    primaries: dict[str, EntityRecord] = {}
    for members in groups.values():
        primary = min(members, key=lambda row: (not row.identity_primary, row.entity_id))
        primaries[primary.entity_id] = primary
        for member in members:
            canonical_of[member.entity_id] = primary.entity_id
    return primaries, canonical_of


def load_entities_from_sqlite(database_path: Path) -> list[EntityRecord]:
    uri = Path(database_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.execute("PRAGMA query_only=ON")
        rows = connection.execute(
            "SELECT entity_id, entity_type, name_zh, name_en, description, identity_id, identity_primary, game_id "
            "FROM entities ORDER BY entity_id"
        ).fetchall()
    return [
        EntityRecord(
            entity_id=str(row[0]),
            entity_type=str(row[1]),
            name_zh=row[2],
            name_en=row[3],
            description=row[4],
            identity_id=row[5],
            identity_primary=bool(row[6]),
            game_id=row[7],
        )
        for row in rows
    ]


def load_param_tables(*param_roots: Path) -> dict[str, Any]:
    tables: dict[str, Any] = {}
    for name in PARAM_TABLES_FOR_DIFF:
        for param_root in param_roots:
            if (param_root / f"{name}.param.xml").is_file():
                tables[name] = read_param(param_root, name)
                break
    return tables


def compare_datasets(
    vanilla_entities: Sequence[EntityRecord],
    mod_entities: Sequence[EntityRecord],
    *,
    vanilla_tables: Mapping[str, Any] | None = None,
    mod_tables: Mapping[str, Any] | None = None,
    vanilla_version: str = "eldenring-local",
    mod_version: str = "convergence-3.0.2.0",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Build deterministic DatasetDiffSection enrichments for Convergence and Vanilla."""
    v_tables = vanilla_tables or {}
    m_tables = mod_tables or {}
    v_by_id = {e.entity_id: e for e in vanilla_entities}
    v_primaries, v_canonical = _canonical_map(vanilla_entities)
    m_primaries, _ = _canonical_map(mod_entities)

    convergence_enrichments: list[dict[str, Any]] = []
    vanilla_pairs: dict[str, tuple[EntityRecord, ModDiffStatus, tuple[str, ...], tuple[DatasetDiffItem, ...], str, tuple[DetailSourceRef, ...]]] = {}
    status_counts: Counter[str] = Counter()
    by_type_status: dict[str, Counter[str]] = defaultdict(Counter)

    for entity_id, mod_entity in sorted(m_primaries.items()):
        v_direct = None if mod_entity.entity_type == "class" else v_by_id.get(entity_id)
        v_target: EntityRecord | None = None
        if v_direct is not None and _compatible_types(v_direct.entity_type, mod_entity.entity_type):
            v_target = v_primaries.get(v_canonical[v_direct.entity_id], v_direct)

        source_refs = [
            DetailSourceRef(
                source_id=f"dataset-diff:convergence:{entity_id}",
                kind="fact",
                game_version=mod_version,
                license="离线跨数据集对照",
                usage_restrictions="local-full",
            )
        ]

        if v_target is None:
            status: ModDiffStatus = "added"
            compared = ("identity",)
            diff_items: list[DatasetDiffItem] = []
            coverage_note = "法魂 Mod 独有词条（原版同表族中未找到对应 ID）。"
        else:
            source_refs.append(
                DetailSourceRef(
                    source_id=f"dataset-diff:eldenring:{v_target.entity_id}",
                    kind="fact",
                    game_version=vanilla_version,
                    license="离线跨数据集对照",
                    usage_restrictions="local-full",
                )
            )
            diff_items = []
            compared_list = ["text"]
            v_zh, m_zh = _clean_text(v_target.name_zh), _clean_text(mod_entity.name_zh)
            if v_zh != m_zh:
                diff_items.append(
                    DatasetDiffItem(
                        field="name_zh",
                        label="中文名称",
                        vanilla_value=v_zh,
                        mod_value=m_zh,
                        delta="更名",
                        category="text",
                    )
                )
            v_en, m_en = _clean_text(v_target.name_en), _clean_text(mod_entity.name_en)
            if v_en != m_en:
                diff_items.append(
                    DatasetDiffItem(
                        field="name_en",
                        label="英文名称",
                        vanilla_value=v_en,
                        mod_value=m_en,
                        delta="更名",
                        category="text",
                    )
                )
            v_desc, m_desc = _clean_text(v_target.description), _clean_text(mod_entity.description)
            if not _descriptions_equal(v_target.description, mod_entity.description):
                diff_items.append(
                    DatasetDiffItem(
                        field="description",
                        label="文本说明",
                        vanilla_value="有说明" if v_desc else None,
                        mod_value="有说明（已改动）" if m_desc else None,
                        delta="说明变更",
                        category="text",
                    )
                )
            params_compared, tables_used = _compare_params(mod_entity, v_tables, m_tables, diff_items)
            if params_compared:
                compared_list.append("params")
                for table_name in tables_used:
                    source_refs.append(
                        DetailSourceRef(
                            source_id=f"dataset-diff:param:{table_name}",
                            kind="fact",
                            game_version=f"{vanilla_version} vs {mod_version}",
                            license="离线参数表对照",
                            usage_restrictions="local-full",
                        )
                    )
            compared = tuple(compared_list)
            if diff_items:
                status = "modified"
                if params_compared:
                    coverage_note = (
                        f"已对照原版文本与基础参数（{'、'.join(tables_used)}），共发现 {len(diff_items)} 项差异；"
                        "地图触发、掉落概率与动作倍率未纳入自动对比。"
                    )
                else:
                    coverage_note = (
                        f"已对照原版文本，共发现 {len(diff_items)} 项差异；底层战斗／行为参数未纳入自动对比。"
                    )
            elif params_compared or mod_entity.entity_type in _TEXT_ONLY_FULL_TYPES:
                status = "unchanged"
                if params_compared:
                    coverage_note = (
                        f"已对照原版文本与基础参数（{'、'.join(tables_used)}），未发现改动；"
                        "地图拾取位置、事件触发与动作倍率未纳入自动对比。"
                    )
                else:
                    coverage_note = "已对照原版名称与文本，未发现改动。"
            else:
                status = "partial"
                if mod_entity.entity_type in _PARAM_BACKED_TYPES:
                    coverage_note = "文本与原版一致，但缺少一方的底层参数行，数值差异未确认。"
                else:
                    coverage_note = "文本与原版一致；该类型的底层战斗／战技行为参数未纳入自动对比。"

            # Keep first deterministic pairing per canonical Vanilla entity.
            vanilla_pairs.setdefault(
                v_target.entity_id,
                (mod_entity, status, compared, tuple(diff_items), coverage_note, tuple(source_refs)),
            )

        status_counts[status] += 1
        by_type_status[mod_entity.entity_type][status] += 1

        mod_section = DatasetDiffSection(
            availability="available" if status != "partial" else "partial",
            context={},
            source_refs=tuple(source_refs),
            data=DatasetDiffData(
                dataset_id="convergence",
                paired_dataset_id="eldenring",
                paired_entity_id=v_target.entity_id if v_target else None,
                paired_name_zh=v_target.name_zh if v_target else None,
                paired_name_en=v_target.name_en if v_target else None,
                status=status,
                compared_dimensions=compared,
                diff_items=tuple(diff_items),
                coverage_note=coverage_note,
            ),
        )
        convergence_enrichments.append(
            {"entity_id": entity_id, "section": mod_section.model_dump(mode="json")}
        )

    vanilla_enrichments: list[dict[str, Any]] = []
    for v_entity_id, (mod_entity, status, compared, diff_items, coverage_note, source_refs) in sorted(vanilla_pairs.items()):
        v_section = DatasetDiffSection(
            availability="available" if status != "partial" else "partial",
            context={},
            source_refs=source_refs,
            data=DatasetDiffData(
                dataset_id="eldenring",
                paired_dataset_id="convergence",
                paired_entity_id=mod_entity.entity_id,
                paired_name_zh=mod_entity.name_zh,
                paired_name_en=mod_entity.name_en,
                status=status,
                compared_dimensions=compared,
                diff_items=diff_items,
                coverage_note=coverage_note,
            ),
        )
        vanilla_enrichments.append(
            {"entity_id": v_entity_id, "section": v_section.model_dump(mode="json")}
        )

    report = {
        "convergence_entries": len(convergence_enrichments),
        "vanilla_paired_entries": len(vanilla_enrichments),
        "counts_by_status": dict(status_counts),
        "counts_by_type_and_status": {
            etype: dict(counts) for etype, counts in sorted(by_type_status.items())
        },
    }
    return convergence_enrichments, vanilla_enrichments, report

"""Unified player-facing projection for cross-dataset (Mod vs Base Game) diffs.

Design constraints:
- Raw internal diffs remain stored for diagnostics and `mod_diff` status computation.
- Public presentation (Detail API, SSR HTML, summaries) exposes ONLY typed,
  whitelisted gameplay fields with localized zh/en labels, explicit units,
  semantic deduplication, and proper sentinel handling (while preserving real
  zero and negative numeric values).
- Raw table/row references (AtkParam_Pc#, Bullet#, SpEffectParam#, BehaviorParam_PC#,
  NpcParam#, BuddyParam#, SwordArtsParam#, Gem#, residentSpEffectId, spEffectId,
  hitStopTime, internal diff counts, rule versions) are NEVER passed to players.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
import re
from typing import Any, Literal

from pydantic import ValidationError

from elden_rag.application.comparison_coverage import coverage_kind, coverage_text
from elden_rag.domain.entry_detail import DatasetDiffData, DatasetDiffItem, DatasetDiffSection

EntityNameLookup = Callable[[str], Mapping[str, Any] | None]

DiffCategory = Literal[
    "requirement",
    "attack",
    "defense",
    "cost",
    "weight",
    "status",
    "text",
    "acquisition",
    "other",
]

ValueKind = Literal[
    "number",
    "scaling_percent",
    "scaling_coeff",
    "percent",
    "bool",
    "bool_inverted",
    "gem_mount",
    "passive_text",
    "effects_value",
    "skill_id",
    "affinity_id",
    "text",
    "acquisition_summary",
    "passthrough_str",
]


_SCALING_CANONICAL_FIELDS: dict[str, str] = {
    "correctStrength": "scaling.strength",
    "correctAgility": "scaling.dexterity",
    "correctMagic": "scaling.intelligence",
    "correctFaith": "scaling.faith",
    "correctLuck": "scaling.arcane",
}

_PLACEHOLDER_DESCRIPTION_VALUES: frozenset[str] = frozenset({
    "有说明",
    "无说明",
    "有说明（已改动）",
    "有说明(已改动)",
    "有文本",
    "无文本",
    "有文本（已改动）",
    "有文本(已改动)",
    "说明已改动",
    "已改动",
    "有描述",
    "无描述",
})


@dataclass(frozen=True)
class DiffFieldSpec:
    canonical_field: str
    label_zh: str
    label_en: str
    category: DiffCategory
    priority: int
    value_kind: ValueKind = "number"
    unit: str | None = None
    sentinel_minus_one: bool = False


_AFFINITY_ID_LABELS: dict[int, tuple[str, str]] = {
    0: ("普通", "Standard"),
    1: ("厚重", "Heavy"),
    2: ("锋利", "Keen"),
    3: ("优质", "Quality"),
    4: ("火焰", "Fire"),
    5: ("焰术", "Flame Art"),
    6: ("雷电", "Lightning"),
    7: ("神圣", "Sacred"),
    8: ("魔力", "Magic"),
    9: ("寒冷", "Cold"),
    10: ("毒", "Poison"),
    11: ("血", "Blood"),
    12: ("神秘", "Occult"),
}

_GEM_MOUNT_LABELS: dict[int, tuple[str, str]] = {
    0: ("不可替换战灰", "Fixed Skill"),
    1: ("不可替换战灰", "Fixed Skill"),
    2: ("可替换战灰", "Ash Compatible"),
}

# Strict typed whitelist of player-meaningful fields (priority orders top-of-card display:
# requirements, attack, scaling, weight, costs, resolved skill, resolved passive, defense, status, then secondary).
_SPEC_LIST: tuple[DiffFieldSpec, ...] = (
    # 1. Requirements (10..19)
    DiffFieldSpec("properStrength", "力气需求", "Strength Req", "requirement", 10),
    DiffFieldSpec("properAgility", "灵巧需求", "Dexterity Req", "requirement", 11),
    DiffFieldSpec("properMagic", "智力需求", "Intelligence Req", "requirement", 12),
    DiffFieldSpec("requirementIntellect", "智力需求", "Intelligence Req", "requirement", 12),
    DiffFieldSpec("properFaith", "信仰需求", "Faith Req", "requirement", 13),
    DiffFieldSpec("requirementFaith", "信仰需求", "Faith Req", "requirement", 13),
    DiffFieldSpec("properLuck", "感应需求", "Arcane Req", "requirement", 14),
    DiffFieldSpec("requirementLuck", "感应需求", "Arcane Req", "requirement", 14),
    # 2. Attack & Stance (20..29)
    DiffFieldSpec("attackBasePhysics", "基础物理攻击", "Base Physical Attack", "attack", 20),
    DiffFieldSpec("attackBaseMagic", "基础魔力攻击", "Base Magic Attack", "attack", 21),
    DiffFieldSpec("attackBaseFire", "基础火攻击", "Base Fire Attack", "attack", 22),
    DiffFieldSpec("attackBaseThunder", "基础雷攻击", "Base Lightning Attack", "attack", 23),
    DiffFieldSpec("attackBaseDark", "基础圣攻击", "Base Holy Attack", "attack", 24),
    DiffFieldSpec("attackBaseStamina", "基础精力削减", "Stamina Damage", "attack", 25),
    DiffFieldSpec("saWeaponDamage", "武器削韧", "Weapon Poise Damage", "attack", 26),
    # 3. Scaling Coefficients (30..39)
    # Raw EquipParamWeapon.correct* uses 0..250 percentage units; public display normalizes
    # them to decimal coefficients (scaling.*) matching the weapon stats card (scaling_coefficients).
    DiffFieldSpec("correctStrength", "力气补正系数", "Strength Scaling", "other", 30, value_kind="scaling_percent"),
    DiffFieldSpec("correctAgility", "灵巧补正系数", "Dexterity Scaling", "other", 31, value_kind="scaling_percent"),
    DiffFieldSpec("correctMagic", "智力补正系数", "Intelligence Scaling", "other", 32, value_kind="scaling_percent"),
    DiffFieldSpec("correctFaith", "信仰补正系数", "Faith Scaling", "other", 33, value_kind="scaling_percent"),
    DiffFieldSpec("correctLuck", "感应补正系数", "Arcane Scaling", "other", 34, value_kind="scaling_percent"),
    DiffFieldSpec("scaling.strength", "力气补正系数", "Strength Scaling", "other", 30, value_kind="scaling_coeff"),
    DiffFieldSpec("scaling.dexterity", "灵巧补正系数", "Dexterity Scaling", "other", 31, value_kind="scaling_coeff"),
    DiffFieldSpec("scaling.intelligence", "智力补正系数", "Intelligence Scaling", "other", 32, value_kind="scaling_coeff"),
    DiffFieldSpec("scaling.faith", "信仰补正系数", "Faith Scaling", "other", 33, value_kind="scaling_coeff"),
    DiffFieldSpec("scaling.arcane", "感应补正系数", "Arcane Scaling", "other", 34, value_kind="scaling_coeff"),
    # 4. Weight & Costs (40..54)
    DiffFieldSpec("weight", "重量", "Weight", "weight", 40),
    DiffFieldSpec("mp", "专注值消耗", "FP Cost", "cost", 41, sentinel_minus_one=True),
    DiffFieldSpec("consumeMP", "专注值消耗", "FP Cost", "cost", 41, sentinel_minus_one=True),
    DiffFieldSpec("stamina", "精力消耗", "Stamina Cost", "cost", 42, sentinel_minus_one=True),
    DiffFieldSpec("consumeHP", "生命值消耗", "HP Cost", "cost", 43, sentinel_minus_one=True),
    DiffFieldSpec("slotLength", "记忆格数", "Memory Slots", "cost", 44, sentinel_minus_one=True),
    DiffFieldSpec("useMagicPoint_L2", "主战技专注消耗", "Skill FP Cost (L2)", "cost", 45, sentinel_minus_one=True),
    DiffFieldSpec("useMagicPoint_L1", "轻战技专注消耗", "Skill FP Cost (L1)", "cost", 46, sentinel_minus_one=True),
    DiffFieldSpec("useMagicPoint_R1", "衍生轻击专注消耗", "Skill Follow-up FP (R1)", "cost", 47, sentinel_minus_one=True),
    DiffFieldSpec("useMagicPoint_R2", "衍生重击专注消耗", "Skill Follow-up FP (R2)", "cost", 48, sentinel_minus_one=True),
    # 5. Resolved Skill & Passive Effects (55..64)
    DiffFieldSpec("default_skill", "默认战技", "Default Skill", "other", 55, value_kind="skill_id"),
    DiffFieldSpec("passive_effect", "被动特效", "Passive Effect", "text", 56, value_kind="passive_text"),
    DiffFieldSpec("effects", "附带效果", "Effects", "status", 57, value_kind="effects_value"),
    # 6. Status Buildup (65..74)
    DiffFieldSpec("status.bleed", "出血累积", "Blood Loss Buildup", "status", 65),
    DiffFieldSpec("status.frost", "冻伤累积", "Frostbite Buildup", "status", 66),
    DiffFieldSpec("status.poison", "中毒累积", "Poison Buildup", "status", 67),
    DiffFieldSpec("status.scarlet_rot", "猩红腐败累积", "Scarlet Rot Buildup", "status", 68),
    DiffFieldSpec("status.sleep", "催眠累积", "Sleep Buildup", "status", 69),
    DiffFieldSpec("status.madness", "发狂累积", "Madness Buildup", "status", 70),
    DiffFieldSpec("status.death_blight", "骤死累积", "Death Blight Buildup", "status", 71),
    # 7. Defense, Negation & Guard (75..94)
    DiffFieldSpec("poise", "强韧度", "Poise", "defense", 75),
    DiffFieldSpec("staminaGuardDef", "防御强度", "Guard Boost", "defense", 76),
    DiffFieldSpec("physGuardCutRate", "物理防御减伤率", "Physical Guard Negation", "defense", 77, value_kind="percent", unit="%"),
    DiffFieldSpec("magGuardCutRate", "魔力防御减伤率", "Magic Guard Negation", "defense", 78, value_kind="percent", unit="%"),
    DiffFieldSpec("fireGuardCutRate", "火防御减伤率", "Fire Guard Negation", "defense", 79, value_kind="percent", unit="%"),
    DiffFieldSpec("thunGuardCutRate", "雷防御减伤率", "Lightning Guard Negation", "defense", 80, value_kind="percent", unit="%"),
    DiffFieldSpec("darkGuardCutRate", "圣防御减伤率", "Holy Guard Negation", "defense", 81, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.physical", "物理减伤率", "Physical Negation", "defense", 82, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.strike", "打击减伤率", "Strike Negation", "defense", 83, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.slash", "斩击减伤率", "Slash Negation", "defense", 84, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.pierce", "突刺减伤率", "Pierce Negation", "defense", 85, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.magic", "魔力减伤率", "Magic Negation", "defense", 86, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.fire", "火减伤率", "Fire Negation", "defense", 87, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.lightning", "雷减伤率", "Lightning Negation", "defense", 88, value_kind="percent", unit="%"),
    DiffFieldSpec("negation.holy", "圣减伤率", "Holy Negation", "defense", 89, value_kind="percent", unit="%"),
    DiffFieldSpec("defensePhysics", "基础物理防御", "Base Physical Defense", "defense", 90),
    DiffFieldSpec("defenseMagic", "基础魔力防御", "Base Magic Defense", "defense", 91),
    DiffFieldSpec("defenseFire", "基础火防御", "Base Fire Defense", "defense", 92),
    DiffFieldSpec("defenseThunder", "基础雷防御", "Base Lightning Defense", "defense", 93),
    DiffFieldSpec("defenseDark", "基础圣防御", "Base Holy Defense", "defense", 94),
    DiffFieldSpec("guardBaseRepel", "防御弹刀等级", "Guard Repel", "defense", 95),
    # 8. Secondary Gameplay Properties (100..140)
    DiffFieldSpec("isEnhance", "可附魔", "Buffable / Enchantable", "other", 100, value_kind="bool"),
    DiffFieldSpec("gemMountType", "战灰装配", "Ash of War Compatibility", "other", 101, value_kind="gem_mount"),
    DiffFieldSpec("disableGemAttr", "可赋予质变", "Infusion Allowed", "other", 102, value_kind="bool_inverted"),
    DiffFieldSpec("defaultWepAttr", "默认赋予质变", "Default Affinity", "other", 103, value_kind="affinity_id"),
    DiffFieldSpec("configurableWepAttrs", "可赋予质变组合", "Configurable Affinities", "other", 104, value_kind="passthrough_str"),
    DiffFieldSpec("canMountWepTypes", "可装备武器类别", "Compatible Weapon Classes", "other", 105, value_kind="passthrough_str"),
    DiffFieldSpec("guardCutCancelRate", "破防穿透率", "Shield Pierce Rate", "attack", 106, value_kind="percent", unit="%"),
    DiffFieldSpec("wepRegainHp", "攻击回复生命", "HP Restored on Hit", "other", 107),
    DiffFieldSpec("stealthAtkRate", "潜行处决倍率", "Critical / Stealth Rate", "attack", 108),
    DiffFieldSpec("isNormalAttackType", "普通物理属性", "Standard Physical Type", "attack", 110, value_kind="bool"),
    DiffFieldSpec("isSlashAttackType", "斩击物理属性", "Slash Physical Type", "attack", 111, value_kind="bool"),
    DiffFieldSpec("isBlowAttackType", "打击物理属性", "Strike Physical Type", "attack", 112, value_kind="bool"),
    DiffFieldSpec("isThrustAttackType", "突刺物理属性", "Pierce Physical Type", "attack", 113, value_kind="bool"),
    DiffFieldSpec("maxNum", "持有上限", "Max Held", "other", 115),
    DiffFieldSpec("maxRepositoryNum", "木箱上限", "Max Stored", "other", 116),
    DiffFieldSpec("isRemoveItem_forGameClear", "进入新周目移除", "Removed on NG+", "other", 117, value_kind="bool"),
    DiffFieldSpec("isSpecialSwordArt", "专用战技", "Unique Skill", "other", 118, value_kind="bool"),
    DiffFieldSpec("isGrayoutLeftHand", "左手禁用限制", "Disabled in Left Hand", "other", 119, value_kind="bool"),
    DiffFieldSpec("isGrayoutRightHand", "右手禁用限制", "Disabled in Right Hand", "other", 120, value_kind="bool"),
    DiffFieldSpec("isGrayoutBothHand", "双持禁用限制", "Disabled Two-Handed", "other", 121, value_kind="bool"),
    # Starting class fields
    DiffFieldSpec("soulLv", "初始等级", "Starting Level", "other", 122),
    DiffFieldSpec("baseVit", "初始生命力", "Base Vigor", "requirement", 123),
    DiffFieldSpec("baseWil", "初始集中力", "Base Mind", "requirement", 124),
    DiffFieldSpec("baseEnd", "初始耐力", "Base Endurance", "requirement", 125),
    DiffFieldSpec("baseStr", "初始力气", "Base Strength", "requirement", 126),
    DiffFieldSpec("baseDex", "初始灵巧", "Base Dexterity", "requirement", 127),
    DiffFieldSpec("baseMag", "初始智力", "Base Intelligence", "requirement", 128),
    DiffFieldSpec("baseFai", "初始信仰", "Base Faith", "requirement", 129),
    DiffFieldSpec("baseLuc", "初始感应", "Base Arcane", "requirement", 130),
    DiffFieldSpec("arrowNum", "初始箭矢数量", "Starting Arrows", "other", 131),
    DiffFieldSpec("subArrowNum", "初始副箭矢数量", "Starting Secondary Arrows", "other", 132),
    # Text & acquisition summaries
    DiffFieldSpec("name_zh", "中文名称", "Chinese Name", "text", 135, value_kind="text"),
    DiffFieldSpec("name_en", "英文名称", "English Name", "text", 136, value_kind="text"),
    DiffFieldSpec("description", "说明文本", "Description", "text", 137, value_kind="text"),
    DiffFieldSpec("acquisitions", "获取途径", "Acquisition", "acquisition", 138, value_kind="acquisition_summary"),
)

SPECS_BY_CANONICAL: dict[str, DiffFieldSpec] = {spec.canonical_field: spec for spec in _SPEC_LIST}

# Alias map from raw prefixed / multi-slot field keys to canonical semantic field keys
_RAW_FIELD_ALIASES: dict[str, str] = {
    "EquipParamWeapon.swordArtsParamId": "default_skill",
    "swordArtsParamId": "default_skill",
    "EquipParamWeapon.spEffectMsgId0": "passive_effect",
    "EquipParamWeapon.spEffectMsgId1": "passive_effect",
    "EquipParamWeapon.spEffectMsgId2": "passive_effect",
    "Magic.mp": "mp",
    "EquipParamGoods.consumeMP": "consumeMP",
    "Magic.stamina": "stamina",
    "EquipParamGoods.consumeHP": "consumeHP",
    "Magic.slotLength": "slotLength",
    "Magic.requirementIntellect": "requirementIntellect",
    "Magic.requirementFaith": "requirementFaith",
    "Magic.requirementLuck": "requirementLuck",
    "SwordArtsParam.useMagicPoint_L1": "useMagicPoint_L1",
    "SwordArtsParam.useMagicPoint_L2": "useMagicPoint_L2",
    "SwordArtsParam.useMagicPoint_R1": "useMagicPoint_R1",
    "SwordArtsParam.useMagicPoint_R2": "useMagicPoint_R2",
    "EquipParamWeapon.weight": "weight",
    "EquipParamProtector.weight": "weight",
    "EquipParamAccessory.weight": "weight",
}

_FONT_TAG_RE = re.compile(r"</?font\b[^>]*>", re.IGNORECASE)
_TEMPLATE_START = re.compile(r"(?:<|&(?:lt|#0*60|#x0*3c);)\?", re.IGNORECASE)
_STATUS_VALUE = r"<\?(?:bleed|freeze|disease|madness|sleep|poison|curse)ATKpwr\?>"
_PASSIVE_AMOUNT = re.compile(rf"[（(]\s*{_STATUS_VALUE}\s*[）)]|{_STATUS_VALUE}")
_INTERNAL_TOKEN_RE = re.compile(
    r"(?:AtkParam_Pc#|Bullet#|SpEffectParam#|BehaviorParam_PC#|NpcParam#|BuddyParam#"
    r"|SwordArtsParam#|WeaponEffect#|Gem#|map_lot#|enemy_drop#|shop#"
    r"|\bresidentSpEffectId\d*\b|\bspEffect(?:Behavior|Msg)?Id\d*\b|\bhitStopTime\b)",
    re.IGNORECASE,
)


def resolve_diff_spec(raw_field: str) -> DiffFieldSpec | None:
    """Resolve a raw diff item field key into a whitelisted DiffFieldSpec, or None."""
    if not raw_field or "#" in raw_field:
        return None
    if raw_field in _RAW_FIELD_ALIASES:
        return SPECS_BY_CANONICAL.get(_RAW_FIELD_ALIASES[raw_field])
    if raw_field in SPECS_BY_CANONICAL:
        return SPECS_BY_CANONICAL[raw_field]
    # Strip known table prefixes (e.g. EquipParamWeapon.correctFaith -> correctFaith)
    if "." in raw_field:
        prefix, col = raw_field.split(".", 1)
        if col == "guardBaseRepel" and prefix != "EquipParamWeapon":
            return None
        if prefix in {
            "EquipParamWeapon",
            "EquipParamProtector",
            "EquipParamAccessory",
            "EquipParamGoods",
            "EquipParamGem",
            "Magic",
            "SwordArtsParam",
            "CharaInitParam",
        }:
            mapped = _RAW_FIELD_ALIASES.get(col, col)
            return SPECS_BY_CANONICAL.get(mapped)
    return None


def localized_diff_field_label(field_key: str, *, is_en: bool) -> str | None:
    """Return a clean localized label for any whitelisted canonical field key."""
    base_key = field_key.split(":", 1)[0]
    spec = resolve_diff_spec(base_key)
    if spec is None:
        return None
    return spec.label_en if is_en else spec.label_zh


def _format_effects_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = _FONT_TAG_RE.sub("", value).strip()
        return None if (not cleaned or _INTERNAL_TOKEN_RE.search(cleaned)) else cleaned
    if isinstance(value, (list, tuple)):
        parts = [p for p in (_format_effects_value(item) for item in value) if p]
        return " / ".join(parts) if parts else None
    if isinstance(value, Mapping):
        parts = []
        for k, v in value.items():
            ks = str(k)
            if not ks or ks.startswith("_") or _INTERNAL_TOKEN_RE.search(ks) or v is None:
                continue
            if isinstance(v, (int, float, bool)):
                parts.append(f"{ks}: {v}")
            elif isinstance(v, str) and v.strip() and not _INTERNAL_TOKEN_RE.search(v):
                parts.append(f"{ks}: {v.strip()}")
        return ", ".join(parts) if parts else None
    return None


def _has_template(value: Any) -> bool:
    return isinstance(value, str) and _TEMPLATE_START.search(value) is not None


def _clean_passive_text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        # Numeric sentinel (-1 or unresolved raw message ID) is never player-readable text
        return None
    text = _FONT_TAG_RE.sub("", str(value)).strip()
    if _has_template(text):
        text = re.sub(r"[ \t]{2,}", " ", _PASSIVE_AMOUNT.sub("", text)).strip()
        if _has_template(text):
            return None
    if not text or text in {"-1", "0"} or text.isdigit() or _INTERNAL_TOKEN_RE.search(text):
        return None
    # Normalize ASCII colon + space after affix heading ("神谕: 能提升..." -> "神谕：能提升...")
    text = re.sub(r"^([\u4e00-\u9fffA-Za-z0-9·]{1,12})\s*:\s*", r"\1：", text)
    return text


def _format_number(value: Any) -> int | float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return round(value, 3) if isinstance(value, float) else value
    if isinstance(value, str):
        try:
            num = float(value.strip())
            return int(num) if num.is_integer() else round(num, 3)
        except ValueError:
            return None
    return None


def _numeric_delta(v_val: int | float | None, m_val: int | float | None, unit: str | None) -> str | None:
    if v_val is None or m_val is None:
        return "变更"
    diff = round(float(m_val) - float(v_val), 3)
    if diff == 0:
        return None
    if isinstance(diff, float) and diff.is_integer():
        diff = int(diff)
    sign = "+" if diff > 0 else ""
    return f"{sign}{diff}{unit or ''}"


def _format_bool(value: Any, *, invert: bool = False) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        flag = not value if invert else value
        return "是" if flag else "否"
    num = _format_number(value)
    if num in (0, 1):
        flag = (num == 0) if invert else (num == 1)
        return "是" if flag else "否"
    return None


def _resolve_skill_name(value: Any, entity_lookup: EntityNameLookup | None) -> str | None:
    if isinstance(value, str) and not value.strip().isdigit():
        name = value
    else:
        num = _format_number(value)
        if entity_lookup is None or not isinstance(num, int) or num <= 0:
            return None
        key = f"er:skill:{num}"
        row = entity_lookup(key)
        if (not isinstance(row, Mapping) or row.get("entity_id", key) != key
                or row.get("entity_type", "skill") != "skill"):
            return None
        name = row.get("name_zh") or row.get("name_en")
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or name.startswith("er:") or _format_number(name) is not None or _INTERNAL_TOKEN_RE.search(name):
        return None
    return name


def _clean_acquisition_summary(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    # Strip raw route ID parentheticals such as "（如 map_lot#101740）"
    text = re.sub(r"[（(]如\s*[^）)]*#\d+[^）)]*[）)]", "", text)
    if _INTERNAL_TOKEN_RE.search(text):
        return None
    return text.strip() or None


def _project_item(
    raw: Mapping[str, Any],
    *,
    base_skill_lookup: EntityNameLookup | None = None,
    entity_lookup: EntityNameLookup | None = None,
) -> tuple[int, str, DatasetDiffItem] | None:
    raw_field = str(raw.get("field") or "")
    spec = resolve_diff_spec(raw_field)
    if spec is None:
        return None

    # Recomputing a label or numeric difference must not hide an unresolved source delta.
    source_delta = raw.get("delta")
    if source_delta is not None and (not isinstance(source_delta, str) or _has_template(source_delta)):
        return None
    v_raw = raw.get("vanilla_value")
    m_raw = raw.get("mod_value")
    kind = spec.value_kind
    if kind != "passive_text" and (_has_template(v_raw) or _has_template(m_raw)):
        return None

    if kind in ("number", "percent", "scaling_percent", "scaling_coeff"):
        if spec.canonical_field == "guardBaseRepel" and not all(
            type(n) is int and 0 <= n < 2**53 for n in (v_raw, m_raw)
        ):
            return None
        v_num = _format_number(v_raw)
        m_num = _format_number(m_raw)
        if spec.sentinel_minus_one:
            if v_num == -1:
                v_num = None
            if m_num == -1:
                m_num = None
        if kind == "scaling_percent":
            if v_num is not None:
                v_num = _format_number(round(float(v_num) / 100.0, 4))
            if m_num is not None:
                m_num = _format_number(round(float(m_num) / 100.0, 4))
        if v_num is None and m_num is None:
            return None
        if v_num == m_num:
            return None
        if v_num is None and m_num is not None:
            delta = "新增"
        elif m_num is None and v_num is not None:
            delta = "移除"
        else:
            delta = _numeric_delta(v_num, m_num, spec.unit)
            if delta is None:
                return None
        out_field = _SCALING_CANONICAL_FIELDS.get(spec.canonical_field, spec.canonical_field)
        return (
            spec.priority,
            out_field,
            DatasetDiffItem(
                field=out_field,
                label=spec.label_zh,
                vanilla_value=v_num,
                mod_value=m_num,
                delta=delta,
                unit=spec.unit,
                category=spec.category,
            ),
        )

    if kind in ("bool", "bool_inverted"):
        # Projected labels already include any inversion of the raw flag.
        if raw_field == spec.canonical_field and v_raw in ("是", "否") and m_raw in ("是", "否"):
            v_b, m_b = v_raw, m_raw
        else:
            inv = kind == "bool_inverted"
            v_b = _format_bool(v_raw, invert=inv)
            m_b = _format_bool(m_raw, invert=inv)
        if v_b is None or m_b is None or v_b == m_b:
            return None
        delta = "启用" if m_b == "是" else "关闭"
        return (
            spec.priority,
            spec.canonical_field,
            DatasetDiffItem(
                field=spec.canonical_field,
                label=spec.label_zh,
                vanilla_value=v_b,
                mod_value=m_b,
                delta=delta,
                unit=None,
                category=spec.category,
            ),
        )

    if kind in ("gem_mount", "affinity_id"):
        labels = _GEM_MOUNT_LABELS if kind == "gem_mount" else _AFFINITY_ID_LABELS
        v_num = _format_number(v_raw)
        m_num = _format_number(m_raw)
        if isinstance(v_num, int) and isinstance(m_num, int) and v_num in labels and m_num in labels:
            v_lbl, m_lbl = labels[v_num][0], labels[m_num][0]
        elif raw_field == spec.canonical_field and isinstance(v_raw, str) and isinstance(m_raw, str):
            allowed = {zh for zh, _ in labels.values()}
            if v_raw not in allowed or m_raw not in allowed:
                return None
            v_lbl, m_lbl = v_raw, m_raw
        else:
            return None
        if v_lbl == m_lbl:
            return None
        return (
            spec.priority,
            spec.canonical_field,
            DatasetDiffItem(
                field=spec.canonical_field,
                label=spec.label_zh,
                vanilla_value=v_lbl,
                mod_value=m_lbl,
                delta="变更",
                unit=None,
                category=spec.category,
            ),
        )

    if kind == "effects_value":
        v_txt = _format_effects_value(v_raw)
        m_txt = _format_effects_value(m_raw)
        if not v_txt and not m_txt:
            return None
        if v_txt == m_txt:
            return None
        delta = "新增" if (v_txt is None and m_txt is not None) else ("移除" if m_txt is None else "变更")
        return (
            spec.priority,
            f"effects:{v_txt or ''}|{m_txt or ''}",
            DatasetDiffItem(
                field="effects",
                label=spec.label_zh,
                vanilla_value=v_txt,
                mod_value=m_txt,
                delta=delta,
                unit=None,
                category="status",
            ),
        )

    if kind == "passive_text":
        v_txt = _clean_passive_text(v_raw)
        m_txt = _clean_passive_text(m_raw)
        # Only an empty message slot proves absence. Unresolved IDs or templates do not.
        if ((v_txt is None and v_raw not in (None, -1, "-1"))
                or (m_txt is None and m_raw not in (None, -1, "-1"))):
            return None
        if v_txt == m_txt:
            return None
        delta = "新增说明" if v_txt is None else ("移除说明" if m_txt is None else "变更")
        dedup_key = f"passive_effect:{v_txt or ''}|{m_txt or ''}"
        return (
            spec.priority,
            dedup_key,
            DatasetDiffItem(
                field="passive_effect",
                label=spec.label_zh,
                vanilla_value=v_txt,
                mod_value=m_txt,
                delta=delta,
                unit=None,
                category="text",
            ),
        )

    if kind == "skill_id":
        if raw_field not in {"swordArtsParamId", "EquipParamWeapon.swordArtsParamId",
                             "EquipParamGem.swordArtsParamId", "default_skill"}:
            return None
        # Only a previously projected pair can already contain two display names.
        named = raw_field == "default_skill" and all(
            isinstance(value, str) and _format_number(value) is None for value in (v_raw, m_raw)
        )
        if not named and not all(isinstance(_format_number(value), int) for value in (v_raw, m_raw)):
            return None
        v_name = _resolve_skill_name(v_raw, base_skill_lookup)
        if not v_name:
            return None
        m_name = _resolve_skill_name(m_raw, entity_lookup)
        if not m_name or v_name == m_name:
            return None
        return (
            spec.priority,
            spec.canonical_field,
            DatasetDiffItem(
                field="default_skill",
                label=spec.label_zh,
                vanilla_value=v_name,
                mod_value=m_name,
                delta="变更",
                unit=None,
                category="other",
            ),
        )

    if kind == "acquisition_summary":
        v_txt = _clean_acquisition_summary(v_raw)
        m_txt = _clean_acquisition_summary(m_raw)
        if not v_txt and not m_txt:
            return None
        raw_delta = source_delta or "变更"
        if _INTERNAL_TOKEN_RE.search(raw_delta):
            raw_delta = "变更"
        return (
            spec.priority,
            spec.canonical_field,
            DatasetDiffItem(
                field=spec.canonical_field,
                label=spec.label_zh,
                vanilla_value=v_txt,
                mod_value=m_txt,
                delta=raw_delta,
                unit=None,
                category="acquisition",
            ),
        )

    if kind in ("text", "passthrough_str"):
        v_txt = _FONT_TAG_RE.sub("", str(v_raw)).strip() if v_raw not in (None, "") else None
        m_txt = _FONT_TAG_RE.sub("", str(m_raw)).strip() if m_raw not in (None, "") else None
        if v_txt and _INTERNAL_TOKEN_RE.search(v_txt):
            return None
        if m_txt and _INTERNAL_TOKEN_RE.search(m_txt):
            return None
        if spec.canonical_field == "description":
            v_is_placeholder = v_txt is None or v_txt in _PLACEHOLDER_DESCRIPTION_VALUES
            m_is_placeholder = m_txt is None or m_txt in _PLACEHOLDER_DESCRIPTION_VALUES
            if v_is_placeholder and m_is_placeholder:
                return None
        if v_txt == m_txt:
            return None
        delta = (source_delta or "变更").strip()
        if spec.canonical_field in ("name_zh", "name_en"):
            delta = "名称不同"
        elif _INTERNAL_TOKEN_RE.search(delta):
            delta = "变更"
        return (
            spec.priority,
            spec.canonical_field,
            DatasetDiffItem(
                field=spec.canonical_field,
                label=spec.label_zh,
                vanilla_value=v_txt,
                mod_value=m_txt,
                delta=delta,
                unit=None,
                category=spec.category,
            ),
        )

    return None


def project_public_diff_items(
    raw_items: Any,
    *,
    base_skill_lookup: EntityNameLookup | None = None,
    entity_lookup: EntityNameLookup | None = None,
) -> tuple[DatasetDiffItem, ...]:
    """Project raw diff_items into deduplicated, prioritized, player-safe DatasetDiffItems."""
    if not isinstance(raw_items, (list, tuple)):
        return ()
    projected: list[tuple[int, int, DatasetDiffItem]] = []
    seen_keys: set[str] = set()
    for idx, raw in enumerate(raw_items):
        if isinstance(raw, DatasetDiffItem):
            raw_map: Mapping[str, Any] = raw.model_dump(mode="python")
        elif isinstance(raw, Mapping):
            raw_map = raw
        else:
            continue
        result = _project_item(raw_map, entity_lookup=entity_lookup, base_skill_lookup=base_skill_lookup)
        if result is None:
            continue
        priority, dedup_key, item = result
        if any(_has_template(v) for v in (item.vanilla_value, item.mod_value, item.delta)):
            continue
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        projected.append((priority, idx, item))

    projected.sort(key=lambda triple: (triple[0], triple[1]))
    return tuple(item for _, _, item in projected)


def public_coverage_note(status: str, public_item_count: int) -> str:
    if public_item_count > 0:
        return "仅列出已核实的玩家可见参数差异。"
    if status == "added":
        return "此词条为该 Mod 新增内容。"
    if status == "modified":
        return "已确认该词条有改动，尚无可逐项对照的差异。"
    if status == "unchanged":
        return "已核对核心基础参数，未发现与原版的直接数值差异。"
    return "仅完成部分基础参数核对。"


def project_public_dataset_diff_dict(
    data: Mapping[str, Any],
    *,
    entity_lookup: EntityNameLookup | None = None,
) -> dict[str, Any]:
    """Project a raw DatasetDiffData mapping into a player-safe dict (for SSR & legacy data)."""
    status = str(data.get("status") or "partial")
    items = project_public_diff_items(data.get("diff_items"), entity_lookup=entity_lookup)
    kind = coverage_kind(status, data.get("compared_dimensions", ()), data.get("diff_items", ()),
                         data.get("coverage_kind"), visible=bool(items))
    return {
        "dataset_id": data.get("dataset_id"),
        "paired_dataset_id": data.get("paired_dataset_id"),
        "paired_entity_id": data.get("paired_entity_id"),
        "paired_name_zh": data.get("paired_name_zh"),
        "paired_name_en": data.get("paired_name_en"),
        "status": status,
        "compared_dimensions": (),
        "diff_items": [item.model_dump(mode="json") for item in items],
        "coverage_kind": kind,
        "coverage_note": coverage_text(kind) or public_coverage_note(status, len(items)),
    }


def _diff_versions(section: DatasetDiffSection) -> set[tuple[str | None, str | None]]:
    return {(ref.game_version, ref.revision) for ref in section.source_refs if ref.kind != "opinion"}


def project_public_dataset_diff_section(
    section: DatasetDiffSection,
    *,
    entity_lookup: EntityNameLookup | None = None,
    enrichments: Callable[[str], Iterable[Mapping[str, Any]]] | None = None,
) -> DatasetDiffSection:
    """Project a DatasetDiffSection into its player-safe public form."""
    if section.data is None:
        return section
    data = section.data

    def cited_skill(key: str) -> Mapping[str, Any] | None:
        # An identical skill number can mean something else in the Mod.
        if (enrichments is None or data.dataset_id == "eldenring" or data.paired_dataset_id != "eldenring"
                or data.status not in {"modified", "partial"}
                or not re.fullmatch(r"er:(?:weapon|gem):[0-9]+", data.paired_entity_id or "")):
            return None
        records = [s for s in enrichments(key) if isinstance(s, Mapping) and s.get("kind") == "dataset_diff"]
        if len(records) != 1:
            return None
        try:
            citation = DatasetDiffSection.model_validate(records[0])
        except ValidationError:
            return None
        ref = citation.data
        versions = _diff_versions(citation)
        if (not ref or citation.context.game_version != section.context.game_version
                or not versions or versions != _diff_versions(section)
                or ref.dataset_id != data.dataset_id or ref.paired_dataset_id != "eldenring"
                or ref.paired_entity_id != key or ref.status not in ("modified", "unchanged", "partial")):
            return None
        return {"name_zh": ref.paired_name_zh}

    public_items = project_public_diff_items(
        data.diff_items, entity_lookup=entity_lookup, base_skill_lookup=cited_skill,
    )
    kind = coverage_kind(data.status, data.compared_dimensions, data.diff_items, data.coverage_kind,
                         visible=bool(public_items))
    new_data = DatasetDiffData(
        dataset_id=data.dataset_id,
        paired_dataset_id=data.paired_dataset_id,
        paired_entity_id=data.paired_entity_id,
        paired_name_zh=data.paired_name_zh,
        paired_name_en=data.paired_name_en,
        status=data.status,
        compared_dimensions=(),
        diff_items=public_items,
        coverage_kind=kind,
        coverage_note=coverage_text(kind) or public_coverage_note(data.status, len(public_items)),
    )
    return section.model_copy(update={"data": new_data})

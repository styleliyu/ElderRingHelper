"""Release-scoped identity mapping, indirect dependency diff & reviewed inheritance for THT.

Enforces DATASET-CONTRACT rules:
- Never infer 'new' from an unmatched ID; verify absence in exact vanilla 1.17.1 raw data or
  explicitly reviewed reused-ID replacement.
- Never infer 'unchanged' from matching text alone; inspect main and indirect parameter tables
  (ReinforceParamWeapon, SpEffectParam, AttackElementCorrectParam, CalcCorrectGraph, Bullet,
  BehaviorParam_PC, SwordArtsParam, BuddyParam, NpcParam).
- Never infer 'removed' from missing/uncollected records; emit tombstones only with explicit
  reviewed replacement evidence.
- Inherit vanilla English names ONLY via explicit reviewed ME3 VFS fallback rules on confirmed
  matched, non-renamed entities.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from elden_rag.domain.dataset import Address, Evidence, Fact, Inherit, Mapping, Release, Slot
from elden_rag.ingest.convergence import display_text
from elden_rag.ingest.convergence_sources import LOT_TYPES, SHOP_TYPES
from elden_rag.ingest.detail_mechanics import _parse_scalar
from elden_rag.ingest.knowledge import Writer, encode, release_id
from elden_rag.ingest.tht_adapter import (
    OMNIPOTENT_SHOP_MIN_ID,
    THT_LICENSE,
    THT_RELEASE_VERSION,
    WEAPON_SKILL_COMPATIBILITY,
    _is_placeholder,
    _norm_name,
    _read_tht_texts,
    read_tht_scaling_thresholds,
    read_tht_weapon_effects,
)
from elden_rag.ingest.tht_audit import DATASET_ID
from elden_rag.ingest.tht_reviewed_names import reviewed_catalog_names


DIFF_RULES_VERSION = "tht-diff-v6-reviewed-names-2026-12-25"

_AUDIT_ONLY_COLS_BY_TABLE: dict[str, frozenset[str]] = {
    "SpEffectParam": frozenset({
        "iconId", "vfxId", "vfxId1", "vfxId2", "vfxId3",
        "vfxId4", "vfxId5", "vfxId6", "vfxId7",
    }),
    "NpcParam": frozenset({
        "thinkId", "defaultLodParamId", "drawType",
        "soundAddBankId", "soundBankId", "npcType",
    }),
    "EquipParamWeapon": frozenset({
        "iconId", "traceDmyIdTail0", "enchantSfxSize", "traceSfxId0",
    }),
    "EquipParamProtector": frozenset({"iconIdM", "iconIdF"}),
    "EquipParamAccessory": frozenset({"iconId"}),
    "EquipParamGoods": frozenset({"iconId", "aiUseJudgeId"}),
    "EquipParamGem": frozenset({"iconId"}),
}

_AUDIT_ONLY_TABLES: frozenset[str] = frozenset({"NpcThinkParam"})
_SP_EFFECT_CHAIN_COLS: tuple[str, ...] = (
    "cycleOccurrenceSpEffectId",
    "replaceSpEffectId",
    "applySpEffectId",
)
_MAX_INDIRECT_DEPTH = 3
_SYSTEM_UNARMED_WEAPON_ID = "110000"

# Explicitly reviewed reused-ID replacements verified against 教程与说明.pdf & decoded zhocn FMGs.
# Each entry maps Mod entity_id -> concise Chinese review reason.
_REPLACED_SPIRIT_ASH_BASES: dict[int, tuple[str, str]] = {
    210000: ("带翼混种的骨灰", "“熔炉首席”奥陶琵斯 志留亚"),
    219000: ("双贤魔法师的骨灰", "等身菈妮"),
    220000: ("随从的骨灰", "“半狼”布莱泽的骨灰"),
    229000: ("蛇人的骨灰", "神皮双人组"),
    232000: ("离群野狼的骨灰", "梅琳娜"),
    241000: ("权贵魔法师的骨灰", "恶兆测试员"),
    245000: ("小米兰达的骨灰", "米莉森的骨灰"),
    246000: ("特攻先锋群的骨灰", "“铁拳”亚历山大的骨灰"),
    250000: ("葛瑞克士兵的骨灰", "索尔三骑士"),
}

REVIEWED_REUSED_ID_REPLACEMENTS: dict[str, str] = {
    "er:goods:2990": "复用原版交界地卢恩 ID 2990 彻底替换为“原初卢恩”（50万卢恩并激活当前大卢恩）",
    "er:gem:10700": "复用原版战灰箭步（回旋斩）ID 10700 彻底替换为大剑准备架式“战灰：准备攻击”",
    "er:skill:107": "复用原版战技箭步（回旋斩）ID 107 彻底替换为“准备攻击”",
    "er:gem:21900": "复用原版战灰卡利亚大剑 ID 21900 彻底替换为环印骑士直剑动作“战灰：威乎卡利亚”",
    "er:skill:219": "复用原版战技卡利亚大剑 ID 219 彻底替换为“威乎卡利亚”",
    "er:skill:1181": "复用原版战技米凯拉的奥秘剑 ID 1181 彻底替换为米凯拉骑士剑专属战技“魅惑氤氲”",
}
for _base_id, (_old_name, _new_name) in _REPLACED_SPIRIT_ASH_BASES.items():
    for _lvl in range(11):
        REVIEWED_REUSED_ID_REPLACEMENTS[f"er:goods:{_base_id + _lvl}"] = (
            f"复用原版骨灰「{_old_name}」(+{_lvl}) ID {_base_id + _lvl} 彻底替换为「{_new_name}」"
        )

# Explicitly reviewed placeholder slots repurposed/restored as active items in THT
REVIEWED_PLACEHOLDER_TO_NEW: dict[str, str] = {
    "er:goods:98": "原版 Goods#98 为 [ERROR] 占位行，重回巅峰启用为新增物品“无上卢恩”（无上神威连战奖励）",
    "er:goods:8156": "原版 Goods#8156 为 [ERROR] 废案占位行，重回巅峰修复咖列废案支线时补写说明、修改参数并新增地图拾取（鸟爪上的暗语信）",
    "er:goods:8181": "原版 Goods#8181 为 [ERROR] 废案占位行，重回巅峰修复咖列废案支线时补写说明、修改参数并新增地图拾取（王城地底来信）",
}

# Explicitly reviewed split relationships (target mod entity -> original vanilla entity)
REVIEWED_SPLITS: dict[str, tuple[str, str]] = {
    "er:skill:1165": (
        "er:skill:118",
        "原版战技“罗蕾塔的斩击”(118) 在 Mod 中拆分为战灰版“盛兮卡利亚”(118) 与武器专属“罗蕾塔的斩击”(1165)",
    ),
}

# Explicitly reviewed same-entity renames (matched identity, but English name must NOT be blindly inherited)
REVIEWED_SAME_ENTITY_RENAMES: dict[str, str] = {
    "er:goods:7050": "普拉顿桑克斯的凋亡 -> 普拉顿桑克斯的吐息",
    "er:gem:10600": "战灰：箭步（上砍） -> 战灰：箭步",
    "er:skill:106": "箭步（上砍） -> 箭步",
    "er:gem:11800": "战灰：罗蕾塔的斩击 -> 战灰：盛兮卡利亚",
    "er:skill:118": "罗蕾塔的斩击 -> 盛兮卡利亚",
    "er:skill:1040": "白王引力波 -> 白王引斥波",
    "er:skill:1041": "黑王推力波 -> 黑王斥引波",
    "er:npc:122000": "“战士壶”亚历山大 -> “铁拳”亚历山大",
    "er:npc:902500300": "“熔炉骑士”奥陶琵斯 -> “熔炉首席”奥陶琵斯",
    "er:npc:902500600": "“熔炉骑士”志留亚 -> “熔炉首席”志留亚",
}
for _lvl in range(11):
    REVIEWED_SAME_ENTITY_RENAMES[f"er:goods:{200000 + _lvl}"] = (
        f"“黑刀”狄希(+{_lvl}) -> 扩展添加“黑刀之首”亚勒托"
    )

_WEAPON_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("weight", "重量", "weight", None),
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
    ("correctStrength", "力气补正系数", "other", None),
    ("correctAgility", "灵巧补正系数", "other", None),
    ("correctMagic", "智力补正系数", "other", None),
    ("correctFaith", "信仰补正系数", "other", None),
    ("correctLuck", "感应补正系数", "other", None),
    ("physGuardCutRate", "物理防御减伤率", "defense", "%"),
    ("magGuardCutRate", "魔力防御减伤率", "defense", "%"),
    ("fireGuardCutRate", "火防御减伤率", "defense", "%"),
    ("thunGuardCutRate", "雷防御减伤率", "defense", "%"),
    ("darkGuardCutRate", "圣防御减伤率", "defense", "%"),
    ("staminaGuardDef", "防御强度", "defense", None),
    ("swordArtsParamId", "默认战技编号", "other", None),
    ("gemMountType", "战灰装配类型", "other", None),
    ("disableGemAttr", "禁用质变标记", "other", None),
    ("isEnhance", "可附魔标记", "other", None),
    ("reinforceTypeId", "强化模板编号", "other", None),
    ("attackElementCorrectId", "属性补正表编号", "other", None),
    ("saWeaponDamage", "武器削韧值", "attack", None),
    ("guardBaseRepel", "防御弹刀等级", "defense", None),
    ("guardmotionCategory", "防御动作类别", "defense", None),
    ("guardCutCancelRate", "破防穿透率", "attack", "%"),
    ("correctType_Blood", "出血补正曲线", "status", None),
    ("correctType_Madness", "发狂补正曲线", "status", None),
    ("correctType_Poison", "中毒补正曲线", "status", None),
    ("correctType_Sleep", "睡眠补正曲线", "status", None),
    ("wepRegainHp", "攻击回复生命量", "other", None),
    ("isNormalAttackType", "普通物理属性", "attack", None),
    ("isSlashAttackType", "斩击物理属性", "attack", None),
    ("isBlowAttackType", "打击物理属性", "attack", None),
    ("isThrustAttackType", "突刺物理属性", "attack", None),
    ("stealthAtkRate", "潜行处决倍率", "attack", None),
    ("weakA_DamageRate", "特攻倍率 A", "attack", None),
    ("weakB_DamageRate", "特攻倍率 B", "attack", None),
    ("weakC_DamageRate", "特攻倍率 C", "attack", None),
    ("weakD_DamageRate", "特攻倍率 D", "attack", None),
    ("weakE_DamageRate", "特攻倍率 E", "attack", None),
    ("weakF_DamageRate", "特攻倍率 F", "attack", None),
    ("spAttributeVariationValue", "特殊属性变化值", "other", None),
)

_WEAPON_UNVERIFIED_VISUAL_COLS: frozenset[str] = frozenset({
    "traceDmyIdTail0",
    "enchantSfxSize",
    "traceSfxId0",
})

_WEAPON_UI_ANNOTATION_COLS: frozenset[str] = frozenset({
    "spEffectMsgId0",
    "spEffectMsgId1",
    "spEffectMsgId2",
})

_PROTECTOR_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("weight", "重量", "weight", None),
    ("defensePhysics", "物理防御", "defense", None),
    ("defenseMagic", "魔力防御", "defense", None),
    ("defenseFire", "火防御", "defense", None),
    ("defenseThunder", "雷防御", "defense", None),
    ("defenseDark", "圣防御", "defense", None),
    ("neutralDamageCutRate", "物理减伤系数", "defense", None),
    ("slashDamageCutRate", "斩击减伤系数", "defense", None),
    ("blowDamageCutRate", "打击减伤系数", "defense", None),
    ("thrustDamageCutRate", "突刺减伤系数", "defense", None),
    ("magicDamageCutRate", "魔力减伤系数", "defense", None),
    ("fireDamageCutRate", "火减伤系数", "defense", None),
    ("thunderDamageCutRate", "雷减伤系数", "defense", None),
    ("darkDamageCutRate", "圣减伤系数", "defense", None),
    ("toughnessCorrectRate", "强韧度系数", "defense", None),
    ("resistPoison", "中毒抗性", "status", None),
    ("resistDisease", "腐败抗性", "status", None),
    ("resistBlood", "出血抗性", "status", None),
    ("resistFreeze", "冻伤抗性", "status", None),
    ("resistSleep", "睡眠抗性", "status", None),
    ("resistMadness", "发狂抗性", "status", None),
    ("resistCurse", "骤死抗性", "status", None),
)

_ACCESSORY_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("weight", "重量", "weight", None),
    ("rarity", "稀有度", "other", None),
    ("refId", "主效果编号", "other", None),
    ("residentSpEffectId1", "常驻效果 1", "other", None),
    ("residentSpEffectId2", "常驻效果 2", "other", None),
    ("residentSpEffectId3", "常驻效果 3", "other", None),
    ("residentSpEffectId4", "常驻效果 4", "other", None),
)

_MAGIC_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("mp", "专注值消耗", "cost", None),
    ("stamina", "精力消耗", "cost", None),
    ("slotLength", "记忆格数", "cost", None),
    ("requirementIntellect", "智力需求", "requirement", None),
    ("requirementFaith", "信仰需求", "requirement", None),
    ("requirementLuck", "感应需求", "requirement", None),
    ("behaviorId", "行为编号", "other", None),
    ("subCategory1", "法术流派子分类 1", "other", None),
    ("subCategory2", "法术流派子分类 2", "other", None),
    ("analogDexterityMax", "施法速度灵巧上限", "other", None),
)

_GOODS_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("consumeMP", "专注值消耗", "cost", None),
    ("consumeHP", "生命值消耗", "cost", None),
    ("maxNum", "持有上限", "other", None),
    ("maxRepositoryNum", "木箱上限", "other", None),
    ("refId_default", "默认效果编号", "other", None),
    ("reinforceGoodsId", "下一强化编号", "other", None),
    ("isRemoveItem_forGameClear", "进入新周目时移除", "other", None),
    ("aiUseJudgeId", "AI 使用判定编号", "other", None),
    ("opmeMenuType", "菜单使用行为类型", "other", None),
)

_SWORD_ARTS_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("useMagicPoint_L1", "轻战技蓝耗", "cost", None),
    ("useMagicPoint_L2", "主战技蓝耗", "cost", None),
    ("useMagicPoint_R1", "衍生轻击蓝耗", "cost", None),
    ("useMagicPoint_R2", "衍生重击蓝耗", "cost", None),
    ("usePoint_L1", "轻战技消耗点", "cost", None),
    ("usePoint_L2", "主战技消耗点", "cost", None),
    ("usePoint_R1", "衍生轻击消耗点", "cost", None),
    ("usePoint_R2", "衍生重击消耗点", "cost", None),
    ("artsSpeedType", "发动速度类型", "other", None),
)

_CHARA_COMPARE_FIELDS: tuple[tuple[str, str, str, str | None], ...] = (
    ("soulLv", "初始等级", "other", None),
    ("baseVit", "生命力", "requirement", None),
    ("baseWil", "集中力", "requirement", None),
    ("baseEnd", "耐力", "requirement", None),
    ("baseStr", "力气", "requirement", None),
    ("baseDex", "灵巧", "requirement", None),
    ("baseMag", "智力", "requirement", None),
    ("baseFai", "信仰", "requirement", None),
    ("baseLuc", "感应", "requirement", None),
    ("equip_Wep_Right", "右手武器", "other", None),
    ("equip_Subwep_Right", "右手副武器", "other", None),
    ("equip_Wep_Left", "左手武器", "other", None),
    ("equip_Subwep_Left", "左手副武器", "other", None),
    ("equip_Helm", "头盔", "other", None),
    ("equip_Armer", "铠甲", "other", None),
    ("equip_Gaunt", "臂甲", "other", None),
    ("equip_Leg", "腿甲", "other", None),
    ("equip_Arrow", "箭矢槽 1", "other", None),
    ("arrowNum", "箭矢数量 1", "other", None),
    ("equip_SubArrow", "箭矢槽 2", "other", None),
    ("subArrowNum", "箭矢数量 2", "other", None),
    ("equip_Bolt", "弩箭槽 1", "other", None),
    ("boltNum", "弩箭数量 1", "other", None),
    ("equip_Spell_01", "初始法术 1", "other", None),
    ("equip_Spell_02", "初始法术 2", "other", None),
)


def _norm_val(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return round(value, 4)
    if isinstance(value, (int, str)):
        return value
    return str(value)


def _vals_equal(left: Any, right: Any) -> bool:
    lv, rv = _norm_val(left), _norm_val(right)
    if isinstance(lv, (int, float)) and isinstance(rv, (int, float)):
        return abs(float(lv) - float(rv)) < 1e-5
    return lv == rv


def _delta_str(left: Any, right: Any, unit: str | None = None) -> str | None:
    if isinstance(left, (int, float)) and isinstance(right, (int, float)) and not isinstance(left, bool) and not isinstance(right, bool):
        diff = round(float(right) - float(left), 4)
        if diff.is_integer():
            diff = int(diff)
        sign = "+" if diff > 0 else ""
        return f"{sign}{diff}{unit or ''}"
    return "变更"


@dataclass(frozen=True, slots=True)
class _SparseRow:
    record_id: str
    explicit: dict[str, Any]
    defaults: dict[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        if key in self.explicit:
            return self.explicit[key]
        return self.defaults.get(key, default)

    @property
    def values(self) -> dict[str, Any]:
        return {**self.defaults, **self.explicit}


@dataclass(frozen=True)
class _SparseParamTable:
    name: str
    rows: dict[str, _SparseRow]
    defaults: dict[str, Any]


def _row_diff_fields(v_row: _SparseRow, m_row: _SparseRow, ignore: set[str] | None = None) -> list[str]:
    ign = ignore or set()
    # Only keys explicitly set on either row or with differing table defaults can differ.
    candidate_keys = v_row.explicit.keys() | m_row.explicit.keys()
    if v_row.defaults != m_row.defaults:
        candidate_keys = candidate_keys | {
            k for k in (v_row.defaults.keys() | m_row.defaults.keys())
            if not _vals_equal(v_row.defaults.get(k), m_row.defaults.get(k))
        }
    changed = []
    for key in sorted(candidate_keys - ign):
        if not _vals_equal(v_row.get(key), m_row.get(key)):
            changed.append(key)
    return changed


def _evidence(owner: Release, *, source: str, revision: str, locator: str, license_str: str) -> Evidence:
    return Evidence(
        owner=owner,
        source=source,
        revision=revision,
        locator=locator,
        license=license_str,
        uses=("local",),
        reviewed=True,
    )


def _load_param_optional(root: Path, table_name: str) -> _SparseParamTable | None:
    path = root / f"{table_name}.param.xml"
    if not path.is_file():
        return None
    types: dict[str, str | None] = {}
    defaults: dict[str, Any] = {}
    # Definitions may follow the rows. Retain only attribute dictionaries until all types are known.
    pending: deque[dict[str, str]] = deque()
    parents: list[ET.Element] = []
    with path.open("rb") as stream:
        for event, node in ET.iterparse(stream, events=("start", "end")):
            if event == "start":
                parents.append(node)
                continue
            parents.pop()
            if len(parents) == 2:
                if parents[-1].tag == "fields" and node.tag == "field":
                    fname = node.attrib["name"]
                    ftype = node.attrib.get("type")
                    types[fname] = ftype
                    defaults[fname] = _parse_scalar(node.attrib.get("defaultValue"), ftype)
                elif parents[-1].tag == "rows" and node.tag == "row":
                    pending.append(node.attrib)
            if parents:
                parents[-1].remove(node)

    rows: dict[str, _SparseRow] = {}
    duplicates: set[str] = set()
    while pending:
        attrs = pending.popleft()
        key = attrs["id"]
        if key in rows or key in duplicates:
            duplicates.add(key)
            rows.pop(key, None)
            continue
        explicit = {
            k: _parse_scalar(v, types.get(k))
            for k, v in attrs.items()
            if k not in {"id", "name"}
        }
        rows[key] = _SparseRow(key, explicit, defaults)
    return _SparseParamTable(table_name, rows, defaults)


def _entity_family_and_id(entity_id: str) -> tuple[str, str]:
    parts = entity_id.split(":", 2)
    if len(parts) != 3:
        return ("", "")
    prefix_to_family = {
        "weapon": "Weapon",
        "protector": "Protector",
        "accessory": "Accessory",
        "goods": "Goods",
        "gem": "Gem",
        "skill": "Arts",
        "npc": "Npc",
        "place": "Place",
        "class": "Class",
    }
    return prefix_to_family.get(parts[1], ""), parts[2]


def _text_body(texts: dict[tuple[str, str], Any], family: str, rid: str) -> str | None:
    parts = []
    for suffix in ("Caption", "Info", "Info2", "Effect", "Dialog"):
        row = texts.get((f"{family}{suffix}", rid))
        if row and row.text:
            cleaned = display_text(row.text)
            if cleaned and not _is_placeholder(cleaned):
                parts.append(cleaned)
    return "\n\n".join(parts) if parts else None


def _same_skill_title_ids(base: _SparseParamTable | None, mod: _SparseParamTable | None) -> set[str]:
    if base is None or mod is None:
        return set()
    return {
        f"er:skill:{rid}" for rid in base.rows.keys() & mod.rows.keys()
        if rid.isdecimal() and base.rows[rid].get("textId") == mod.rows[rid].get("textId") == int(rid)
    }


def _compare_indirect_row(
    diff_items: list[dict[str, Any]],
    *,
    table_name: str,
    row_id: int | str,
    v_table: _SparseParamTable | None,
    m_table: _SparseParamTable | None,
    role_label: str,
    cache: dict[tuple[str, str], tuple[bool, dict[str, Any] | None, dict[str, Any] | None]] | None = None,
    audit_only_diffs: list[dict[str, Any]] | None = None,
) -> bool:
    """Compare one indirect row while strictly separating audit-only columns from gameplay diffs.

    Audit-only columns (e.g. ``SpEffectParam.iconId``, ``NpcParam.thinkId``, ``NpcThinkParam``)
    are appended to ``audit_only_diffs`` and NEVER enter ``diff_items`` or trigger ``modified``.
    """
    key = str(row_id)
    cache_key = (table_name, key)
    if cache is not None and cache_key in cache:
        ok, cached_item, cached_audit = cache[cache_key]
        if cached_item is not None:
            diff_items.append({**cached_item, "label": f"{role_label} ({table_name}#{key})"})
        if cached_audit is not None and audit_only_diffs is not None:
            audit_only_diffs.append({**cached_audit, "label": f"{role_label} ({table_name}#{key})"})
        return ok
    if v_table is None or m_table is None:
        return False
    v_row = v_table.rows.get(key)
    m_row = m_table.rows.get(key)
    if v_row is None and m_row is None:
        if cache is not None:
            cache[cache_key] = (False, None, None)
        return False
    if (v_row is None) != (m_row is None):
        item = {
            "field": f"{table_name}#{key}",
            "label": f"{role_label} ({table_name}#{key})",
            "vanilla_value": "存在" if v_row else "缺失",
            "mod_value": "存在" if m_row else "缺失",
            "delta": "变更",
            "unit": None,
            "category": "other",
        }
        if table_name in _AUDIT_ONLY_TABLES:
            if audit_only_diffs is not None:
                audit_only_diffs.append(item)
            if cache is not None:
                cache[cache_key] = (True, None, item)
            return True
        diff_items.append(item)
        if cache is not None:
            cache[cache_key] = (True, item, None)
        return True
    changed_cols = _row_diff_fields(v_row, m_row)
    audit_col_set = _AUDIT_ONLY_COLS_BY_TABLE.get(table_name, frozenset())
    if table_name in _AUDIT_ONLY_TABLES:
        gameplay_cols: list[str] = []
        audit_cols = changed_cols
    else:
        gameplay_cols = [c for c in changed_cols if c not in audit_col_set]
        audit_cols = [c for c in changed_cols if c in audit_col_set]

    item = None
    if gameplay_cols:
        sample = ", ".join(
            f"{c}: {_norm_val(v_row.get(c))}→{_norm_val(m_row.get(c))}"
            for c in gameplay_cols[:6]
        )
        if len(gameplay_cols) > 6:
            sample += f" 等 {len(gameplay_cols)} 项"
        item = {
            "field": f"{table_name}#{key}",
            "label": f"{role_label} ({table_name}#{key})",
            "vanilla_value": f"原版 ({len(gameplay_cols)}项不同)",
            "mod_value": sample,
            "delta": f"{len(gameplay_cols)} 字段改动",
            "unit": None,
            "category": "other",
        }
        diff_items.append(item)

    audit_item = None
    if audit_cols:
        audit_sample = ", ".join(
            f"{c}: {_norm_val(v_row.get(c))}→{_norm_val(m_row.get(c))}"
            for c in audit_cols[:6]
        )
        if len(audit_cols) > 6:
            audit_sample += f" 等 {len(audit_cols)} 项"
        audit_item = {
            "field": f"{table_name}#{key}",
            "label": f"{role_label} ({table_name}#{key})",
            "vanilla_value": f"原版 ({len(audit_cols)}项审计列不同)",
            "mod_value": audit_sample,
            "delta": f"{len(audit_cols)} 审计字段",
            "unit": None,
            "category": "audit_only",
            "columns": audit_cols,
        }
        if audit_only_diffs is not None:
            audit_only_diffs.append(audit_item)

    if cache is not None:
        cache[cache_key] = (True, item, audit_item)
    return True


def _trace_sp_effect_chain(
    diff_items: list[dict[str, Any]],
    audit_only_diffs: list[dict[str, Any]],
    *,
    root_sp_id: int,
    role_label: str,
    v_sp: _SparseParamTable | None,
    m_sp: _SparseParamTable | None,
    cache: dict[tuple[str, str], tuple[bool, dict[str, Any] | None, dict[str, Any] | None]],
    visited: set[tuple[str, str]],
    include_sibling_family: bool = False,
    excluded_root_ids: set[int] | None = None,
    max_depth: int = _MAX_INDIRECT_DEPTH,
) -> bool:
    """Bounded cycle-safe multi-hop SpEffectParam traversal."""
    complete = True
    queue: list[tuple[int, int, str]] = [(root_sp_id, 0, role_label)]
    if include_sibling_family and root_sp_id % 10 == 0 and (v_sp is not None or m_sp is not None):
        excl = excluded_root_ids or set()
        for offset in range(1, 5):
            cand = root_sp_id + offset
            if cand in excl:
                continue
            cand_s = str(cand)
            if (v_sp is not None and cand_s in v_sp.rows) or (m_sp is not None and cand_s in m_sp.rows):
                queue.append((cand, 1, f"{role_label}·连带状态+{offset}"))

    while queue:
        sp_id, depth, label = queue.pop(0)
        node_key = ("SpEffectParam", str(sp_id))
        if node_key in visited or depth > max_depth:
            continue
        visited.add(node_key)
        ok = _compare_indirect_row(
            diff_items,
            table_name="SpEffectParam",
            row_id=sp_id,
            v_table=v_sp,
            m_table=m_sp,
            role_label=label,
            cache=cache,
            audit_only_diffs=audit_only_diffs,
        )
        if not ok and depth == 0:
            complete = False
        if depth >= max_depth:
            continue
        next_ids: set[int] = set()
        for tbl in (v_sp, m_sp):
            if tbl is None:
                continue
            row = tbl.rows.get(str(sp_id))
            if row is None:
                continue
            for col in _SP_EFFECT_CHAIN_COLS:
                nxt = row.get(col)
                if isinstance(nxt, int) and nxt > 0:
                    next_ids.add(nxt)
        for nxt in sorted(next_ids):
            if ("SpEffectParam", str(nxt)) not in visited:
                queue.append((nxt, depth + 1, f"{role_label}→链式效果"))
    return complete


def compare_tht_against_vanilla(
    *,
    base_writer: Writer,
    mod_writer: Writer,
    vanilla_param_dir: Path,
    vanilla_zh_dir: Path,
    vanilla_en_dir: Path,
    mod_decoded_root: Path,
) -> dict[str, Any]:
    """Build release-scoped mappings, resolved fields, inherited English names, and diff review."""
    base_owner = base_writer.pub.identity
    mod_owner = mod_writer.pub.identity
    base_key = release_id(base_owner)
    mod_key = release_id(mod_owner)
    db = mod_writer.db

    mod_param_dir = mod_decoded_root / "regulation-bin"
    table_names = (
        "EquipParamWeapon",
        "EquipParamProtector",
        "EquipParamAccessory",
        "EquipParamGoods",
        "EquipParamGem",
        "Magic",
        "SwordArtsParam",
        "ReinforceParamWeapon",
        "SpEffectParam",
        "AttackElementCorrectParam",
        "CalcCorrectGraph",
        "Bullet",
        "BehaviorParam_PC",
        "AtkParam_Pc",
        "CharaInitParam",
        "BuddyParam",
        "NpcParam",
        "NpcThinkParam",
        "MenuValueTableParam",
        "BonfireWarpParam",
        "ShopLineupParam",
        "ItemLotParam_map",
    )
    v_tables = {name: _load_param_optional(vanilla_param_dir, name) for name in table_names}
    m_tables = {name: _load_param_optional(mod_param_dir, name) for name in table_names}

    v_zh, _ = _read_tht_texts(vanilla_zh_dir, vanilla_zh_dir)
    v_en, _ = _read_tht_texts(vanilla_en_dir, vanilla_en_dir)
    m_zh, _ = _read_tht_texts(mod_decoded_root / "msg/zhocn", mod_decoded_root)
    v_weapon_effects = read_tht_weapon_effects(vanilla_zh_dir)
    m_weapon_effects = read_tht_weapon_effects(mod_decoded_root / "msg/zhocn")

    # Identify global / category-level impacts so shared behavior categories or scaling tables
    # are separated into global_impacts instead of inflating individual weapons as modified.
    global_impacts: list[dict[str, Any]] = []
    v_scaling_tiers = read_tht_scaling_thresholds(vanilla_param_dir, vanilla_zh_dir)
    m_scaling_tiers = read_tht_scaling_thresholds(mod_param_dir, mod_decoded_root / "msg/zhocn")
    if v_scaling_tiers and m_scaling_tiers:
        v_sig = [(r["row_id"], r["min_value"], r["text_id"]) for r in v_scaling_tiers]
        m_sig = [(r["row_id"], r["min_value"], r["text_id"]) for r in m_scaling_tiers]
        if v_sig != m_sig:
            global_impacts.append({
                "impact_id": "global:scaling_grade_table",
                "impact_type": "scaling_grade_table",
                "table": "MenuValueTableParam",
                "rows": "100..119",
                "vanilla_tier_count": len(v_scaling_tiers),
                "mod_tier_count": len(m_scaling_tiers),
                "summary": f"武器补正展示分界由原版 {len(v_scaling_tiers)} 档扩展为 {len(m_scaling_tiers)} 档精细分级（MenuValueTableParam#100..119）。",
            })

    # Pre-index weapon behaviorVariationId sharing & BehaviorParam_PC rows by variationId
    bvid_weapon_owners: dict[int, set[str]] = defaultdict(set)
    for wtbl in (v_tables.get("EquipParamWeapon"), m_tables.get("EquipParamWeapon")):
        if wtbl is None:
            continue
        for wrid, wrow in wtbl.rows.items():
            if not wrid.isdigit() or int(wrid) % 10000 != 0:
                continue
            bvid = wrow.get("behaviorVariationId")
            if isinstance(bvid, int) and bvid > 0:
                bvid_weapon_owners[bvid].add(wrid)

    def _index_behavior_by_variation(btbl: _SparseParamTable | None) -> dict[int, dict[str, _SparseRow]]:
        by_v: dict[int, dict[str, _SparseRow]] = defaultdict(dict)
        if btbl is None:
            return by_v
        for brid, brow in btbl.rows.items():
            vid = brow.get("variationId")
            if isinstance(vid, int) and vid > 0:
                by_v[vid][brid] = brow
        return by_v

    v_beh_by_vid = _index_behavior_by_variation(v_tables.get("BehaviorParam_PC"))
    m_beh_by_vid = _index_behavior_by_variation(m_tables.get("BehaviorParam_PC"))
    shared_changed_bvids: dict[int, dict[str, Any]] = {}
    if v_tables.get("BehaviorParam_PC") is not None and m_tables.get("BehaviorParam_PC") is not None:
        for bvid, owners in sorted(bvid_weapon_owners.items()):
            if len(owners) <= 1:
                continue
            vb_rows = v_beh_by_vid.get(bvid, {})
            mb_rows = m_beh_by_vid.get(bvid, {})
            added_b = sorted(set(mb_rows) - set(vb_rows))
            removed_b = sorted(set(vb_rows) - set(mb_rows))
            changed_b = [
                k for k in sorted(set(vb_rows) & set(mb_rows))
                if _row_diff_fields(vb_rows[k], mb_rows[k])
            ]
            if added_b or removed_b or changed_b:
                impact = {
                    "impact_id": f"global:weapon_behavior:{bvid}",
                    "impact_type": "weapon_category_behavior",
                    "table": "BehaviorParam_PC",
                    "variation_id": bvid,
                    "affected_weapon_count": len(owners),
                    "added_rows": added_b[:20],
                    "removed_rows": removed_b[:20],
                    "changed_rows": changed_b[:20],
                    "added_count": len(added_b),
                    "removed_count": len(removed_b),
                    "changed_count": len(changed_b),
                    "summary": (
                        f"共享武器大类 behaviorVariationId={bvid}（覆盖 {len(owners)} 件主武器）在 BehaviorParam_PC 中"
                        f"新增 {len(added_b)} 行、移除 {len(removed_b)} 行、修改 {len(changed_b)} 行，归为全局/大类影响而不归入单件武器个体改动。"
                    ),
                }
                shared_changed_bvids[bvid] = impact
                global_impacts.append(impact)

    # All accessory primary refIds so sibling family scanning never crosses into another talisman
    all_accessory_ref_ids: set[int] = set()
    for atbl in (v_tables.get("EquipParamAccessory"), m_tables.get("EquipParamAccessory")):
        if atbl is None:
            continue
        for arow in atbl.rows.values():
            rf = arow.get("refId")
            if isinstance(rf, int) and rf > 0:
                all_accessory_ref_ids.add(rf)

    # Special system-row audit: Unarmed (EquipParamWeapon#110000) has no WeaponName FMG but carries real gameplay edits
    system_row_audits: list[dict[str, Any]] = []
    v_wep_tbl = v_tables.get("EquipParamWeapon")
    m_wep_tbl = m_tables.get("EquipParamWeapon")
    if (
        v_wep_tbl is not None
        and m_wep_tbl is not None
        and _SYSTEM_UNARMED_WEAPON_ID in v_wep_tbl.rows
        and _SYSTEM_UNARMED_WEAPON_ID in m_wep_tbl.rows
    ):
        vu = v_wep_tbl.rows[_SYSTEM_UNARMED_WEAPON_ID]
        mu = m_wep_tbl.rows[_SYSTEM_UNARMED_WEAPON_ID]
        u_audit_cols = _AUDIT_ONLY_COLS_BY_TABLE["EquipParamWeapon"]
        u_changed = _row_diff_fields(vu, mu)
        u_gameplay = [c for c in u_changed if c not in u_audit_cols]
        u_audit = [c for c in u_changed if c in u_audit_cols]
        u_items: list[dict[str, Any]] = []
        for col in u_gameplay:
            lv, rv = vu.get(col), mu.get(col)
            extra_text = None
            if col in _WEAPON_UI_ANNOTATION_COLS and isinstance(rv, int) and rv > 0:
                extra_text = m_weapon_effects.get(str(rv))
            u_items.append({
                "field": f"EquipParamWeapon.{col}",
                "vanilla_value": _norm_val(lv),
                "mod_value": _norm_val(rv),
                **({"weapon_effect_text": extra_text} if extra_text else {}),
            })
        system_row_audits.append({
            "system_id": f"EquipParamWeapon#{_SYSTEM_UNARMED_WEAPON_ID}",
            "label": "徒手（系统默认空手行）",
            "status": "modified" if u_gameplay else "unchanged",
            "gameplay_diff_count": len(u_gameplay),
            "audit_only_diff_count": len(u_audit),
            "diff_items": u_items,
            "audit_only_columns": u_audit,
        })

    # Pre-compute regular acquisition signatures only for tables present on BOTH sides
    # (missing table on either side must NEVER be treated as added/removed!)
    has_both_shop = v_tables.get("ShopLineupParam") is not None and m_tables.get("ShopLineupParam") is not None
    has_both_lot = v_tables.get("ItemLotParam_map") is not None and m_tables.get("ItemLotParam_map") is not None

    def _route_signatures(tbls: dict[str, _SparseParamTable | None]) -> dict[str, set[tuple[Any, ...]]]:
        sigs: dict[str, set[tuple[Any, ...]]] = defaultdict(set)
        shop_tbl = tbls.get("ShopLineupParam") if has_both_shop else None
        if shop_tbl is not None:
            for r_id, row in shop_tbl.rows.items():
                if int(r_id) >= OMNIPOTENT_SHOP_MIN_ID:
                    continue
                eq_id = row.get("equipId")
                eq_t = row.get("equipType")
                if not isinstance(eq_id, int) or eq_id <= 0:
                    continue
                pref = SHOP_TYPES.get(eq_t) if isinstance(eq_t, int) else None
                if not pref:
                    continue
                sigs[f"er:{pref}:{eq_id}"].add((
                    "shop", r_id, eq_t, _norm_val(row.get("value")), _norm_val(row.get("mtrlId")),
                    _norm_val(row.get("eventFlag_forRelease")), _norm_val(row.get("sellQuantity")),
                    _norm_val(row.get("costType")), _norm_val(row.get("setNum")),
                ))
        lot_tbl = tbls.get("ItemLotParam_map") if has_both_lot else None
        if lot_tbl is not None:
            for r_id, row in lot_tbl.rows.items():
                flag = _norm_val(row.get("getItemFlagId"))
                for s_idx in range(1, 9):
                    iid = row.get(f"lotItemId{s_idx:02d}")
                    cat = row.get(f"lotItemCategory{s_idx:02d}")
                    num = _norm_val(row.get(f"lotItemNum{s_idx:02d}"))
                    if not isinstance(iid, int) or iid <= 0:
                        continue
                    pref = LOT_TYPES.get(cat) if isinstance(cat, int) else None
                    if not pref:
                        continue
                    sigs[f"er:{pref}:{iid}"].add(("map_lot", r_id, s_idx, flag, num))
        return sigs

    v_route_sigs = _route_signatures(v_tables)
    m_route_sigs = _route_signatures(m_tables)
    has_both_gems = (
        v_tables.get("EquipParamGem") is not None
        and m_tables.get("EquipParamGem") is not None
        and any(fam == "GemName" for fam, _ in v_zh)
        and any(fam == "GemName" for fam, _ in m_zh)
    )

    # Pre-compute named compatible ash-of-war identity sets per weapon_type code.
    # Reused-ID replacement gems (e.g. er:gem:10700) carry distinct identity tag ("mod_replaced")
    # so they are NEVER falsely treated as identical to the replaced vanilla ash of war!
    def _compat_gem_sets(
        gem_tbl: _SparseParamTable | None,
        texts_zh: dict[tuple[str, str], Any],
        *,
        is_mod: bool,
    ) -> dict[int, set[tuple[str, int, str]]]:
        by_wt: dict[int, set[tuple[str, int, str]]] = defaultdict(set)
        if gem_tbl is None:
            return by_wt
        named_gems = {
            r_id for (fam, r_id), row in texts_zh.items()
            if fam == "GemName" and row.text and not _is_placeholder(display_text(row.text))
        }
        for g_id, row in gem_tbl.rows.items():
            if g_id == "0" or g_id not in named_gems:
                continue
            sa_id = row.get("swordArtsParamId")
            if not isinstance(sa_id, int) or sa_id <= 0:
                continue
            eid_gem = f"er:gem:{g_id}"
            ident_tag = "mod_reused_replaced" if (is_mod and eid_gem in REVIEWED_REUSED_ID_REPLACEMENTS) else "canonical"
            for wt_code, (_cat, col) in WEAPON_SKILL_COMPATIBILITY.items():
                if row.get(col) == 1:
                    by_wt[wt_code].add((g_id, sa_id, ident_tag))
        return by_wt

    v_compat_gems = _compat_gem_sets(v_tables.get("EquipParamGem"), v_zh, is_mod=False)
    m_compat_gems = _compat_gem_sets(m_tables.get("EquipParamGem"), m_zh, is_mod=True)

    # Read persisted entities from both releases
    base_entities = {
        r["id"]: dict(r)
        for r in db.execute("SELECT * FROM entities WHERE release=?", (base_key,))
    }
    base_names_zh = {
        r["entity"]: r["value"]
        for r in db.execute("SELECT entity, value FROM names WHERE release=? AND role='display' AND language='zh'", (base_key,))
    }
    base_names_en = {
        r["entity"]: r["value"]
        for r in db.execute("SELECT entity, value FROM names WHERE release=? AND role='display' AND language='en'", (base_key,))
    }
    mod_entities = {
        r["id"]: dict(r)
        for r in db.execute("SELECT * FROM entities WHERE release=?", (mod_key,))
    }
    mod_names_zh = {
        r["entity"]: r["value"]
        for r in db.execute("SELECT entity, value FROM names WHERE release=? AND role='display' AND language='zh'", (mod_key,))
    }
    place_annotations, recovered_titles = reviewed_catalog_names(
        base_writer, mod_writer, root=mod_decoded_root, zh_dir=vanilla_zh_dir, en_dir=vanilla_en_dir,
        zh=v_zh, en=v_en, translated=m_zh,
        direct_skills=_same_skill_title_ids(v_tables["SwordArtsParam"], m_tables["SwordArtsParam"]),
        excluded={*REVIEWED_SAME_ENTITY_RENAMES, *REVIEWED_REUSED_ID_REPLACEMENTS,
                  *REVIEWED_SPLITS, *REVIEWED_PLACEHOLDER_TO_NEW},
    )

    # Pre-seed vanilla resolved_fields only for vanilla entities referenced during mapping
    seeded_base_facts: dict[str, dict[Slot, Fact]] = {}

    def _slot(field_name: str, unit: str = "text") -> Slot:
        return Slot(field=field_name, form="base", affinity="plain", level=0, context="shared", unit=unit)

    def _ensure_base_seeded(base_eid: str) -> dict[Slot, Fact]:
        if base_eid in seeded_base_facts:
            return seeded_base_facts[base_eid]
        addr = Address(owner=base_owner, entity=base_eid)
        b_ev = _evidence(
            base_owner,
            source="vanilla-1.17.1-baseline",
            revision="1.17.1",
            locator=base_eid,
            license_str="游戏专有内容（仅限本地只读基线）",
        )
        facts: list[Fact] = []
        zh_val = base_names_zh.get(base_eid)
        if zh_val:
            facts.append(Fact(address=addr, slot=_slot("name_zh", "text"), state="known", value=zh_val, evidence=b_ev))
        en_val = base_names_en.get(base_eid)
        if recovered := recovered_titles.get(base_eid):
            raw_proof = _evidence(
                base_owner, source="vanilla-arts-name-layer-review", revision=DIFF_RULES_VERSION,
                locator=recovered.locator, license_str=b_ev.license,
            )
            facts.append(Fact(address=addr, slot=_slot("name_en"), state="known", value=recovered.name, evidence=raw_proof))
        elif en_val and not _is_placeholder(en_val):
            facts.append(Fact(address=addr, slot=_slot("name_en", "text"), state="known", value=en_val, evidence=b_ev))
        fam, rid = _entity_family_and_id(base_eid)
        if fam == "Weapon" and v_tables["EquipParamWeapon"] and rid in v_tables["EquipParamWeapon"].rows:
            wt = v_tables["EquipParamWeapon"].rows[rid].get("weight")
            if isinstance(wt, (int, float)):
                facts.append(Fact(address=addr, slot=_slot("weight", "weight"), state="known", value=float(wt), evidence=b_ev))
        elif fam == "Protector" and v_tables["EquipParamProtector"] and rid in v_tables["EquipParamProtector"].rows:
            wt = v_tables["EquipParamProtector"].rows[rid].get("weight")
            if isinstance(wt, (int, float)):
                facts.append(Fact(address=addr, slot=_slot("weight", "weight"), state="known", value=float(wt), evidence=b_ev))
        elif fam == "Accessory" and v_tables["EquipParamAccessory"] and rid in v_tables["EquipParamAccessory"].rows:
            wt = v_tables["EquipParamAccessory"].rows[rid].get("weight")
            if isinstance(wt, (int, float)):
                facts.append(Fact(address=addr, slot=_slot("weight", "weight"), state="known", value=float(wt), evidence=b_ev))
            ref_id = v_tables["EquipParamAccessory"].rows[rid].get("refId")
            if isinstance(ref_id, int) and ref_id > 0 and v_tables["SpEffectParam"] and str(ref_id) in v_tables["SpEffectParam"].rows:
                sp_hash = sha256(encode(v_tables["SpEffectParam"].rows[str(ref_id)].explicit).encode()).hexdigest()[:16]
                facts.append(Fact(address=addr, slot=_slot("indirect_sp_effect", "digest"), state="known", value=sp_hash, evidence=b_ev))
        elif fam == "Goods" and v_tables["Magic"] and rid in v_tables["Magic"].rows and base_entities[base_eid]["kind"] in ("sorcery", "incantation"):
            mp = v_tables["Magic"].rows[rid].get("mp")
            if isinstance(mp, (int, float)) and mp >= 0:
                facts.append(Fact(address=addr, slot=_slot("fp_cost", "fp"), state="known", value=float(mp), evidence=b_ev))

        if not db.execute("SELECT 1 FROM standalone_decisions WHERE release=? AND entity=?", (base_key, base_eid)).fetchone():
            base_writer.resolve(Mapping(target=addr, status="unknown"), facts, [], [])
        seeded = {f.slot: f for f in facts}
        seeded_base_facts[base_eid] = seeded
        return seeded

    def _has_vanilla_raw_display_name(family: str, rid: str) -> bool:
        if family == "Class":
            return bool(v_tables["CharaInitParam"] and rid in v_tables["CharaInitParam"].rows)
        name_row = v_zh.get((f"{family}Name", rid))
        return bool(name_row and name_row.text and not _is_placeholder(display_text(name_row.text)))

    def _exists_in_vanilla_raw(family: str, rid: str) -> bool:
        if family == "Class":
            return bool(v_tables["CharaInitParam"] and rid in v_tables["CharaInitParam"].rows)
        table_map = {
            "Weapon": "EquipParamWeapon",
            "Protector": "EquipParamProtector",
            "Accessory": "EquipParamAccessory",
            "Goods": "EquipParamGoods",
            "Gem": "EquipParamGem",
            "Arts": "SwordArtsParam",
        }
        tname = table_map.get(family)
        if tname and v_tables.get(tname) and rid in v_tables[tname].rows:
            return True
        return _has_vanilla_raw_display_name(family, rid)

    indirect_cache: dict[tuple[str, str], tuple[bool, dict[str, Any] | None, dict[str, Any] | None]] = {}

    def _compare_entity_fields(
        entity_id: str,
        original_id: str,
        family: str,
        rid: str,
        orig_rid: str,
        kind: str,
    ) -> tuple[str, list[str], list[dict[str, Any]], str, list[dict[str, Any]], list[str]]:
        """Return (diff_status, compared_dimensions, diff_items, coverage_note, audit_only_diffs, entity_global_impacts)."""
        diff_items: list[dict[str, Any]] = []
        audit_only_diffs: list[dict[str, Any]] = []
        entity_global_impacts: list[str] = []
        dims: list[str] = []
        complete = True
        visited: set[tuple[str, str]] = set()

        # Text comparison
        m_name = mod_names_zh.get(entity_id)
        v_name = base_names_zh.get(original_id)
        if entity_id == original_id and entity_id in place_annotations:
            audit_only_diffs.append({
                "field": "catalog_place_annotation", "label": "原版目录地点消歧标注",
                "vanilla_value": v_name, "mod_value": m_name, "delta": "原始地名一致",
                "unit": None, "category": "audit_only", "locator": place_annotations[entity_id],
            })
        elif m_name != v_name:
            diff_items.append({
                "field": "name_zh", "label": "中文名称",
                "vanilla_value": v_name, "mod_value": m_name,
                "delta": "改名", "unit": None, "category": "text",
            })
        if family in {"Weapon", "Protector", "Accessory", "Goods", "Gem", "Arts", "Npc", "Place"}:
            dims.append("text")
            v_desc = _text_body(v_zh, family, orig_rid)
            m_desc = _text_body(m_zh, family, rid)
            if (v_desc or "") != (m_desc or ""):
                diff_items.append({
                    "field": "description", "label": "词条文本描述",
                    "vanilla_value": (v_desc or "")[:120] or None,
                    "mod_value": (m_desc or "")[:120] or None,
                    "delta": "文本改动", "unit": None, "category": "text",
                })

        def _check_fields(v_tbl_name: str, field_specs: tuple[tuple[str, str, str, str | None], ...]) -> bool:
            vt, mt = v_tables.get(v_tbl_name), m_tables.get(v_tbl_name)
            if vt is None or mt is None or orig_rid not in vt.rows or rid not in mt.rows:
                return False
            vr, mr = vt.rows[orig_rid], mt.rows[rid]
            for col, label, cat, unit in field_specs:
                lv, rv = vr.get(col), mr.get(col)
                if not _vals_equal(lv, rv):
                    diff_items.append({
                        "field": f"{v_tbl_name}.{col}",
                        "label": label,
                        "vanilla_value": _norm_val(lv),
                        "mod_value": _norm_val(rv),
                        "delta": _delta_str(lv, rv, unit),
                        "unit": unit,
                        "category": cat,
                    })
            return True

        if family == "Weapon":
            dims.extend(["EquipParamWeapon", "ReinforceParamWeapon", "SpEffectParam", "AttackElementCorrectParam", "SwordArtsParam"])
            if not _check_fields("EquipParamWeapon", _WEAPON_COMPARE_FIELDS):
                complete = False
            else:
                vr = v_tables["EquipParamWeapon"].rows[orig_rid]
                mr = m_tables["EquipParamWeapon"].rows[rid]
                v_reinf = vr.get("reinforceTypeId")
                m_reinf = mr.get("reinforceTypeId")
                if isinstance(v_reinf, int) and isinstance(m_reinf, int) and v_reinf == m_reinf:
                    for offset in (0, 1, 5, 10, 12, 25):
                        key = str(m_reinf + offset)
                        if m_tables["ReinforceParamWeapon"] and key in m_tables["ReinforceParamWeapon"].rows:
                            if not _compare_indirect_row(
                                diff_items, table_name="ReinforceParamWeapon", row_id=key,
                                v_table=v_tables["ReinforceParamWeapon"], m_table=m_tables["ReinforceParamWeapon"],
                                role_label=f"武器强化倍率(+{offset})", cache=indirect_cache,
                            ):
                                complete = False
                for sp_col in ("spEffectBehaviorId0", "spEffectBehaviorId1", "spEffectBehaviorId2",
                               "residentSpEffectId", "residentSpEffectId1", "residentSpEffectId2"):
                    v_sp, m_sp = vr.get(sp_col), mr.get(sp_col)
                    if not _vals_equal(v_sp, m_sp):
                        diff_items.append({
                            "field": f"EquipParamWeapon.{sp_col}", "label": f"附加效果引用({sp_col})",
                            "vanilla_value": _norm_val(v_sp), "mod_value": _norm_val(m_sp),
                            "delta": "变更", "unit": None, "category": "status",
                        })
                    elif isinstance(m_sp, int) and m_sp > 0:
                        if not _trace_sp_effect_chain(
                            diff_items,
                            audit_only_diffs,
                            root_sp_id=m_sp,
                            role_label=f"武器间接效果({sp_col})",
                            v_sp=v_tables["SpEffectParam"],
                            m_sp=m_tables["SpEffectParam"],
                            cache=indirect_cache,
                            visited=visited,
                        ):
                            complete = False
                # Compare weapon passive effect messages (spEffectMsgId0/1/2 + WeaponEffect.fmg text):
                # - If the bound msg ID itself changed (e.g. -1 -> 2027 on Multi-shot Crossbow), record as gameplay diff.
                # - If the msg ID is identical (e.g. 1110 == 1110 on Staff of Loss) and only the WeaponEffect UI hint text
                #   was reworded/recolored, isolate it into audit_only_diffs so UI text polish alone never triggers modified.
                for msg_col in ("spEffectMsgId0", "spEffectMsgId1", "spEffectMsgId2"):
                    v_msg = vr.get(msg_col)
                    m_msg = mr.get(msg_col)
                    v_msg_txt = v_weapon_effects.get(str(v_msg)) if isinstance(v_msg, int) and v_msg > 0 else None
                    m_msg_txt = m_weapon_effects.get(str(m_msg)) if isinstance(m_msg, int) and m_msg > 0 else None
                    if not _vals_equal(v_msg, m_msg):
                        diff_items.append({
                            "field": f"EquipParamWeapon.{msg_col}",
                            "label": f"武器被动特效说明({msg_col})",
                            "vanilla_value": v_msg_txt or _norm_val(v_msg),
                            "mod_value": m_msg_txt or _norm_val(m_msg),
                            "delta": "变更",
                            "unit": None,
                            "category": "text",
                        })
                    elif (v_msg_txt or "") != (m_msg_txt or ""):
                        audit_only_diffs.append({
                            "field": f"WeaponEffect#{m_msg}",
                            "label": f"武器特效提示文案润色({msg_col})",
                            "vanilla_value": v_msg_txt,
                            "mod_value": m_msg_txt,
                            "delta": "提示文案润色",
                            "unit": None,
                            "category": "audit_only",
                        })
                # Behavior variation: shared category -> global_impacts (NOT individual modified);
                # unique weapon-exclusive variation -> bounded multi-hop trace into BehaviorParam_PC / AtkParam_Pc / Bullet / SpEffectParam
                v_bvid = vr.get("behaviorVariationId")
                m_bvid = mr.get("behaviorVariationId")
                if not _vals_equal(v_bvid, m_bvid):
                    diff_items.append({
                        "field": "EquipParamWeapon.behaviorVariationId",
                        "label": "武器动作变体编号",
                        "vanilla_value": _norm_val(v_bvid),
                        "mod_value": _norm_val(m_bvid),
                        "delta": "变更",
                        "unit": None,
                        "category": "attack",
                    })
                elif isinstance(m_bvid, int) and m_bvid > 0:
                    if m_bvid in shared_changed_bvids:
                        entity_global_impacts.append(shared_changed_bvids[m_bvid]["impact_id"])
                        complete = False
                    elif len(bvid_weapon_owners.get(m_bvid, set())) == 1:
                        vb_rows = v_beh_by_vid.get(m_bvid, {})
                        mb_rows = m_beh_by_vid.get(m_bvid, {})
                        for beh_key in sorted(set(vb_rows) | set(mb_rows)):
                            _compare_indirect_row(
                                diff_items,
                                table_name="BehaviorParam_PC",
                                row_id=beh_key,
                                v_table=v_tables.get("BehaviorParam_PC"),
                                m_table=m_tables.get("BehaviorParam_PC"),
                                role_label="专属武器行为参数",
                                cache=indirect_cache,
                                audit_only_diffs=audit_only_diffs,
                            )
                            m_brow = mb_rows.get(beh_key)
                            if m_brow is not None:
                                rtype = m_brow.get("refType")
                                rtarget = m_brow.get("refId")
                                if isinstance(rtarget, int) and rtarget > 0:
                                    if rtype == 0:
                                        _compare_indirect_row(
                                            diff_items,
                                            table_name="AtkParam_Pc",
                                            row_id=rtarget,
                                            v_table=v_tables.get("AtkParam_Pc"),
                                            m_table=m_tables.get("AtkParam_Pc"),
                                            role_label="专属武器攻击判定",
                                            cache=indirect_cache,
                                            audit_only_diffs=audit_only_diffs,
                                        )
                                    elif rtype == 1:
                                        _compare_indirect_row(
                                            diff_items,
                                            table_name="Bullet",
                                            row_id=rtarget,
                                            v_table=v_tables.get("Bullet"),
                                            m_table=m_tables.get("Bullet"),
                                            role_label="专属武器弹体参数",
                                            cache=indirect_cache,
                                            audit_only_diffs=audit_only_diffs,
                                        )
                                    elif rtype == 2:
                                        _trace_sp_effect_chain(
                                            diff_items,
                                            audit_only_diffs,
                                            root_sp_id=rtarget,
                                            role_label="专属武器行为效果",
                                            v_sp=v_tables.get("SpEffectParam"),
                                            m_sp=m_tables.get("SpEffectParam"),
                                            cache=indirect_cache,
                                            visited=visited,
                                        )
                # Audit-only columns on weapon row (iconId / VFX hooks) -> audit_only_diffs only
                for acol in sorted(_AUDIT_ONLY_COLS_BY_TABLE["EquipParamWeapon"]):
                    if not _vals_equal(vr.get(acol), mr.get(acol)):
                        audit_only_diffs.append({
                            "field": f"EquipParamWeapon.{acol}",
                            "label": f"武器审计列({acol})",
                            "vanilla_value": _norm_val(vr.get(acol)),
                            "mod_value": _norm_val(mr.get(acol)),
                            "delta": "审计字段",
                            "unit": None,
                            "category": "audit_only",
                        })
                # TAE/animation events are not parsed; weapons without individual param diffs remain partial
                complete = False
                m_aec = mr.get("attackElementCorrectId")
                if isinstance(m_aec, int) and m_aec > 0 and _vals_equal(vr.get("attackElementCorrectId"), m_aec):
                    if not _compare_indirect_row(
                        diff_items, table_name="AttackElementCorrectParam", row_id=m_aec,
                        v_table=v_tables["AttackElementCorrectParam"], m_table=m_tables["AttackElementCorrectParam"],
                        role_label="属性补正映射表", cache=indirect_cache,
                    ):
                        complete = False
                m_sa = mr.get("swordArtsParamId")
                if isinstance(m_sa, int) and m_sa > 0 and _vals_equal(vr.get("swordArtsParamId"), m_sa):
                    if not _compare_indirect_row(
                        diff_items, table_name="SwordArtsParam", row_id=m_sa,
                        v_table=v_tables["SwordArtsParam"], m_table=m_tables["SwordArtsParam"],
                        role_label="默认战技参数", cache=indirect_cache,
                    ):
                        complete = False
                # Compare replaceable compatible ash-of-war list (respecting true identity of reused-ID gems)
                m_gm = mr.get("gemMountType")
                m_wt = mr.get("wepType")
                if has_both_gems and m_gm == 2 and isinstance(m_wt, int) and m_wt in WEAPON_SKILL_COMPATIBILITY:
                    dims.append("compatible_ashes")
                    v_set = v_compat_gems.get(m_wt, set())
                    m_set = m_compat_gems.get(m_wt, set())
                    if v_set != m_set:
                        added_gems = sorted(m_set - v_set)
                        removed_gems = sorted(v_set - m_set)
                        parts = []
                        if added_gems:
                            parts.append("新增 " + ", ".join(f"Gem#{g}" for g, _, _ in added_gems[:5]))
                        if removed_gems:
                            parts.append("移除 " + ", ".join(f"Gem#{g}" for g, _, _ in removed_gems[:5]))
                        diff_items.append({
                            "field": "compatible_ashes",
                            "label": "可装配战灰兼容列表",
                            "vanilla_value": f"{len(v_set)} 项",
                            "mod_value": f"{len(m_set)} 项（{'；'.join(parts)}）",
                            "delta": f"+{len(added_gems)} / -{len(removed_gems)}",
                            "unit": None,
                            "category": "other",
                        })
                # Compare affinity variant sub-rows (100-step offsets) and their ReinforceParamWeapon tables
                # so standard-unchanged weapons whose Fire/Heavy/Magic/etc. affinity scaling changed are caught!
                if rid.isdigit() and int(rid) % 10000 == 0 and v_tables["EquipParamWeapon"] and m_tables["EquipParamWeapon"]:
                    w_vt = v_tables["EquipParamWeapon"]
                    w_mt = m_tables["EquipParamWeapon"]
                    base_int = int(rid)
                    changed_aff_offsets: list[int] = []
                    for step in range(1, 13):
                        sub_key = str(base_int + step * 100)
                        v_sub = w_vt.rows.get(sub_key)
                        m_sub = w_mt.rows.get(sub_key)
                        if v_sub is None and m_sub is None:
                            continue
                        if (v_sub is None) != (m_sub is None):
                            changed_aff_offsets.append(step)
                            continue
                        assert v_sub is not None and m_sub is not None
                        sub_changed = any(
                            not _vals_equal(v_sub.get(col), m_sub.get(col))
                            for col, _, _, _ in _WEAPON_COMPARE_FIELDS
                        )
                        if not sub_changed:
                            sub_reinf = m_sub.get("reinforceTypeId")
                            if isinstance(sub_reinf, int) and _vals_equal(v_sub.get("reinforceTypeId"), sub_reinf):
                                r_vt = v_tables.get("ReinforceParamWeapon")
                                r_mt = m_tables.get("ReinforceParamWeapon")
                                if r_vt and r_mt:
                                    for off in (0, 1, 5, 10, 12, 25):
                                        rk = str(sub_reinf + off)
                                        vr_r = r_vt.rows.get(rk)
                                        mr_r = r_mt.rows.get(rk)
                                        if vr_r is not None and mr_r is not None and _row_diff_fields(vr_r, mr_r):
                                            sub_changed = True
                                            break
                        if sub_changed:
                            changed_aff_offsets.append(step)
                    if changed_aff_offsets:
                        dims.append("affinity_variants")
                        diff_items.append({
                            "field": "EquipParamWeapon.affinity_variants",
                            "label": "武器质变子行与强化倍率",
                            "vanilla_value": "原版质变强化模板",
                            "mod_value": f"{len(changed_aff_offsets)} 种质变（偏移 {', '.join(f'+{s*100}' for s in changed_aff_offsets[:6])}）数值或强化倍率变更",
                            "delta": f"{len(changed_aff_offsets)} 种质变变更",
                            "unit": None,
                            "category": "attack",
                        })

                # Unverified visual-only VFX hooks: do NOT blindly mark modified or unchanged; keep partial if no other diff
                if not diff_items:
                    vis_changed = [
                        col for col in sorted(_WEAPON_UNVERIFIED_VISUAL_COLS)
                        if not _vals_equal(vr.get(col), mr.get(col))
                    ]
                    if vis_changed:
                        complete = False

        elif family == "Protector":
            dims.extend(["EquipParamProtector", "SpEffectParam"])
            if not _check_fields("EquipParamProtector", _PROTECTOR_COMPARE_FIELDS):
                complete = False
            else:
                vr = v_tables["EquipParamProtector"].rows[orig_rid]
                mr = m_tables["EquipParamProtector"].rows[rid]
                for sp_col in ("residentSpEffectId", "residentSpEffectId2", "residentSpEffectId3"):
                    v_sp, m_sp = vr.get(sp_col), mr.get(sp_col)
                    if not _vals_equal(v_sp, m_sp):
                        diff_items.append({
                            "field": f"EquipParamProtector.{sp_col}", "label": f"防具效果引用({sp_col})",
                            "vanilla_value": _norm_val(v_sp), "mod_value": _norm_val(m_sp),
                            "delta": "变更", "unit": None, "category": "other",
                        })
                    elif isinstance(m_sp, int) and m_sp > 0:
                        if not _compare_indirect_row(
                            diff_items, table_name="SpEffectParam", row_id=m_sp,
                            v_table=v_tables["SpEffectParam"], m_table=m_tables["SpEffectParam"],
                            role_label=f"防具常驻效果({sp_col})", cache=indirect_cache,
                            audit_only_diffs=audit_only_diffs,
                        ):
                            complete = False

        elif family == "Accessory":
            dims.extend(["EquipParamAccessory", "SpEffectParam"])
            if not _check_fields("EquipParamAccessory", _ACCESSORY_COMPARE_FIELDS):
                complete = False
            else:
                mr = m_tables["EquipParamAccessory"].rows[rid]
                for sp_col in ("refId", "residentSpEffectId1", "residentSpEffectId2", "residentSpEffectId3", "residentSpEffectId4"):
                    m_sp = mr.get(sp_col)
                    if isinstance(m_sp, int) and m_sp > 0:
                        if not _trace_sp_effect_chain(
                            diff_items,
                            audit_only_diffs,
                            root_sp_id=m_sp,
                            role_label=f"护符间接效果({sp_col})",
                            v_sp=v_tables["SpEffectParam"],
                            m_sp=m_tables["SpEffectParam"],
                            cache=indirect_cache,
                            visited=visited,
                            include_sibling_family=(sp_col == "refId"),
                            excluded_root_ids=all_accessory_ref_ids - {m_sp},
                        ):
                            complete = False

        elif family == "Goods" and kind in {"sorcery", "incantation"}:
            dims.extend(["Magic", "EquipParamGoods", "SpEffectParam", "Bullet", "BehaviorParam_PC"])
            if not _check_fields("Magic", _MAGIC_COMPARE_FIELDS):
                complete = False
            else:
                mr = m_tables["Magic"].rows[rid]
                beh_id = mr.get("behaviorId")
                if isinstance(beh_id, int) and beh_id > 0:
                    _compare_indirect_row(
                        diff_items, table_name="BehaviorParam_PC", row_id=beh_id,
                        v_table=v_tables["BehaviorParam_PC"], m_table=m_tables["BehaviorParam_PC"],
                        role_label="法术行为参数", cache=indirect_cache,
                    )
                for idx in range(1, 11):
                    rcat = mr.get(f"refCategory{idx}")
                    rid_ref = mr.get(f"refId{idx}")
                    if not isinstance(rid_ref, int) or rid_ref <= 0:
                        continue
                    if rcat == 1:
                        _compare_indirect_row(
                            diff_items, table_name="Bullet", row_id=rid_ref,
                            v_table=v_tables["Bullet"], m_table=m_tables["Bullet"],
                            role_label=f"法术弹道参数(ref{idx})", cache=indirect_cache,
                        )
                    elif rcat == 2:
                        _trace_sp_effect_chain(
                            diff_items,
                            audit_only_diffs,
                            root_sp_id=rid_ref,
                            role_label=f"法术间接效果(ref{idx})",
                            v_sp=v_tables["SpEffectParam"],
                            m_sp=m_tables["SpEffectParam"],
                            cache=indirect_cache,
                            visited=visited,
                        )

        elif family == "Goods":
            dims.extend(["EquipParamGoods", "SpEffectParam"])
            if not _check_fields("EquipParamGoods", _GOODS_COMPARE_FIELDS):
                complete = False
            else:
                mr = m_tables["EquipParamGoods"].rows[rid]
                ref_def = mr.get("refId_default")
                if isinstance(ref_def, int) and ref_def > 0:
                    if kind == "spirit_ash":
                        dims.extend(["BuddyParam", "NpcParam"])
                        if v_tables["BuddyParam"] and m_tables["BuddyParam"]:
                            cand_buddy = ref_def * 100
                            buddy_key = str(cand_buddy) if str(cand_buddy) in m_tables["BuddyParam"].rows else (
                                str(ref_def) if str(ref_def) in m_tables["BuddyParam"].rows else None
                            )
                            if buddy_key is not None:
                                _compare_indirect_row(
                                    diff_items, table_name="BuddyParam", row_id=buddy_key,
                                    v_table=v_tables["BuddyParam"], m_table=m_tables["BuddyParam"],
                                    role_label="骨灰召唤参数", cache=indirect_cache,
                                    audit_only_diffs=audit_only_diffs,
                                )
                                m_brow = m_tables["BuddyParam"].rows.get(buddy_key)
                                v_brow = v_tables["BuddyParam"].rows.get(buddy_key)
                                npc_ids: set[int] = set()
                                think_ids: set[int] = set()
                                for brow in (v_brow, m_brow):
                                    if brow is None:
                                        continue
                                    nid = brow.get("npcParamId")
                                    tid = brow.get("npcThinkParamId")
                                    if isinstance(nid, int) and nid > 0:
                                        npc_ids.add(nid)
                                    if isinstance(tid, int) and tid > 0:
                                        think_ids.add(tid)
                                for nid in sorted(npc_ids):
                                    _compare_indirect_row(
                                        diff_items,
                                        table_name="NpcParam",
                                        row_id=nid,
                                        v_table=v_tables.get("NpcParam"),
                                        m_table=m_tables.get("NpcParam"),
                                        role_label="骨灰召唤单位参数",
                                        cache=indirect_cache,
                                        audit_only_diffs=audit_only_diffs,
                                    )
                                for tid in sorted(think_ids):
                                    _compare_indirect_row(
                                        diff_items,
                                        table_name="NpcThinkParam",
                                        row_id=tid,
                                        v_table=v_tables.get("NpcThinkParam"),
                                        m_table=m_tables.get("NpcThinkParam"),
                                        role_label="骨灰召唤 AI 参数",
                                        cache=indirect_cache,
                                        audit_only_diffs=audit_only_diffs,
                                    )
                    elif v_tables["SpEffectParam"] and m_tables["SpEffectParam"] and str(ref_def) in m_tables["SpEffectParam"].rows:
                        _trace_sp_effect_chain(
                            diff_items,
                            audit_only_diffs,
                            root_sp_id=ref_def,
                            role_label="物品默认效果",
                            v_sp=v_tables["SpEffectParam"],
                            m_sp=m_tables["SpEffectParam"],
                            cache=indirect_cache,
                            visited=visited,
                        )

        elif family == "Gem":
            dims.extend(["EquipParamGem", "SwordArtsParam", "SpEffectParam"])
            vt, mt = v_tables.get("EquipParamGem"), m_tables.get("EquipParamGem")
            if vt is None or mt is None or orig_rid not in vt.rows or rid not in mt.rows:
                complete = False
            else:
                changed_cols = _row_diff_fields(vt.rows[orig_rid], mt.rows[rid], ignore=_AUDIT_ONLY_COLS_BY_TABLE["EquipParamGem"])
                if changed_cols:
                    for col in changed_cols[:12]:
                        diff_items.append({
                            "field": f"EquipParamGem.{col}", "label": f"战灰参数({col})",
                            "vanilla_value": _norm_val(vt.rows[orig_rid].get(col)),
                            "mod_value": _norm_val(mt.rows[rid].get(col)),
                            "delta": _delta_str(vt.rows[orig_rid].get(col), mt.rows[rid].get(col)),
                            "unit": None, "category": "other",
                        })
                sa_id = mt.rows[rid].get("swordArtsParamId")
                if isinstance(sa_id, int) and sa_id > 0:
                    _compare_indirect_row(
                        diff_items, table_name="SwordArtsParam", row_id=sa_id,
                        v_table=v_tables["SwordArtsParam"], m_table=m_tables["SwordArtsParam"],
                        role_label="赋予战技参数", cache=indirect_cache,
                    )

        elif family == "Arts":
            dims.append("SwordArtsParam")
            if not _check_fields("SwordArtsParam", _SWORD_ARTS_COMPARE_FIELDS):
                complete = False
            # Skills often change in TAE/animation/AtkParam_Pc not solely in SwordArtsParam;
            # keep partial when SwordArtsParam & text show no change.
            complete = False

        elif family == "Class":
            dims.append("CharaInitParam")
            if not _check_fields("CharaInitParam", _CHARA_COMPARE_FIELDS):
                complete = False

        elif family in {"Npc", "Place"}:
            # NPC combat AI/multi-instance parameters and Place EMEVD/map geometry are not fully compared
            complete = False
            if family == "Place" and v_tables["BonfireWarpParam"] and m_tables["BonfireWarpParam"]:
                dims.append("BonfireWarpParam")

        # Regular acquisition route comparison (excludes omnipotent grace merchant >= 9080000)
        if family in {"Weapon", "Protector", "Accessory", "Goods", "Gem"} and (has_both_lot or has_both_shop):
            dims.append("acquisitions")
            v_rs = v_route_sigs.get(original_id, set())
            m_rs = m_route_sigs.get(entity_id, set())
            if v_rs != m_rs:
                added_r = sorted(m_rs - v_rs)
                removed_r = sorted(v_rs - m_rs)
                summary_parts = []
                if added_r:
                    summary_parts.append(f"新增 {len(added_r)} 条（如 {added_r[0][0]}#{added_r[0][1]}）")
                if removed_r:
                    summary_parts.append(f"移除 {len(removed_r)} 条（如 {removed_r[0][0]}#{removed_r[0][1]}）")
                diff_items.append({
                    "field": "acquisitions",
                    "label": "常规获取途径",
                    "vanilla_value": f"{len(v_rs)} 条",
                    "mod_value": f"{len(m_rs)} 条（{'；'.join(summary_parts)}）",
                    "delta": f"+{len(added_r)} / -{len(removed_r)}",
                    "unit": None,
                    "category": "acquisition",
                })

        if diff_items:
            status = "modified"
            note = f"已核验 {len(dims)} 项维度，检出 {len(diff_items)} 处直接/间接或文本差异（规则 {DIFF_RULES_VERSION}）。"
        elif complete:
            status = "unchanged"
            note = f"已完成主表、间接依赖表（{', '.join(dims)}）及中文文本全量比对，确认沿用原版 1.17.1。"
        else:
            status = "partial"
            note = f"已比较 {', '.join(dims) or '文本'} 未见个体玩法差异，但存在动作/TAE/AI/共享大类行为或未覆盖依赖，仅作部分比较不认定整件沿用。"
        return status, dims, diff_items, note, audit_only_diffs, entity_global_impacts

    # 1. Emit tombstones for reviewed reused-ID replacements (status='removed')
    removed_records: list[dict[str, Any]] = []
    for replaced_eid, reason in sorted(REVIEWED_REUSED_ID_REPLACEMENTS.items()):
        if replaced_eid not in base_entities:
            continue
        tombstone_id = f"er:tombstone:{replaced_eid.removeprefix('er:')}"
        t_proof = _evidence(
            mod_owner,
            source="tht-reused-id-review",
            revision=DIFF_RULES_VERSION,
            locator=replaced_eid,
            license_str=THT_LICENSE,
        )
        t_ref = t_proof.model_dump()
        mod_writer.entity({
            "entity_id": tombstone_id,
            "entity_type": "tombstone",
            "subcategory": "removed_by_replacement",
            "game_id": None,
            "identity_id": None,
            "form_id": None,
            "identity_primary": 0,
            "is_dlc": None,
            "description": reason,
            "verification_status": "reviewed_removed_tombstone",
            "name_zh": f"[已替换] {base_names_zh.get(replaced_eid, replaced_eid)}",
            "name_en": None,
            "name_zh_normalized": f"removed:{replaced_eid}",
            "name_en_normalized": None,
            "source_refs_json": json.dumps([t_ref], ensure_ascii=False),
        })
        mod_writer.map(Mapping(
            target=Address(owner=mod_owner, entity=tombstone_id),
            original=Address(owner=base_owner, entity=replaced_eid),
            status="removed",
            proof=t_proof,
        ))
        removed_records.append({
            "tombstone_id": tombstone_id,
            "original_entity_id": replaced_eid,
            "original_name_zh": base_names_zh.get(replaced_eid),
            "reason": reason,
        })

    # 2. Evaluate every real Mod entity
    entity_reviews: dict[str, dict[str, Any]] = {}
    mapping_counts: Counter[str] = Counter()
    diff_counts: Counter[str] = Counter()
    inherited_en_count = 0
    reused_id_conflicts: list[dict[str, Any]] = []
    splits_recorded: list[dict[str, Any]] = []

    for eid, meta in sorted(mod_entities.items()):
        if meta["kind"] == "tombstone":
            continue
        fam, rid = _entity_family_and_id(eid)
        mod_addr = Address(owner=mod_owner, entity=eid)
        mod_zh_name = mod_names_zh.get(eid)

        # Build local facts for mod entity
        local_ev = _evidence(
            mod_owner,
            source="tht-standard-extraction",
            revision=THT_RELEASE_VERSION,
            locator=eid,
            license_str=THT_LICENSE,
        )
        local_facts: list[Fact] = []
        if mod_zh_name:
            local_facts.append(Fact(address=mod_addr, slot=_slot("name_zh", "text"), state="known", value=mod_zh_name, evidence=local_ev))
        if fam == "Weapon" and m_tables["EquipParamWeapon"] and rid in m_tables["EquipParamWeapon"].rows:
            wt = m_tables["EquipParamWeapon"].rows[rid].get("weight")
            if isinstance(wt, (int, float)):
                local_facts.append(Fact(address=mod_addr, slot=_slot("weight", "weight"), state="known", value=float(wt), evidence=local_ev))
        elif fam == "Protector" and m_tables["EquipParamProtector"] and rid in m_tables["EquipParamProtector"].rows:
            wt = m_tables["EquipParamProtector"].rows[rid].get("weight")
            if isinstance(wt, (int, float)):
                local_facts.append(Fact(address=mod_addr, slot=_slot("weight", "weight"), state="known", value=float(wt), evidence=local_ev))
        elif fam == "Accessory" and m_tables["EquipParamAccessory"] and rid in m_tables["EquipParamAccessory"].rows:
            wt = m_tables["EquipParamAccessory"].rows[rid].get("weight")
            if isinstance(wt, (int, float)):
                local_facts.append(Fact(address=mod_addr, slot=_slot("weight", "weight"), state="known", value=float(wt), evidence=local_ev))
            ref_id = m_tables["EquipParamAccessory"].rows[rid].get("refId")
            if isinstance(ref_id, int) and ref_id > 0 and m_tables["SpEffectParam"] and str(ref_id) in m_tables["SpEffectParam"].rows:
                sp_hash = sha256(encode(m_tables["SpEffectParam"].rows[str(ref_id)].explicit).encode()).hexdigest()[:16]
                local_facts.append(Fact(address=mod_addr, slot=_slot("indirect_sp_effect", "digest"), state="known", value=sp_hash, evidence=local_ev))
        elif fam == "Goods" and meta["kind"] in ("sorcery", "incantation") and m_tables["Magic"] and rid in m_tables["Magic"].rows:
            mp = m_tables["Magic"].rows[rid].get("mp")
            if isinstance(mp, (int, float)) and mp >= 0:
                local_facts.append(Fact(address=mod_addr, slot=_slot("fp_cost", "fp"), state="known", value=float(mp), evidence=local_ev))

        # Decision tree
        if eid in REVIEWED_REUSED_ID_REPLACEMENTS:
            reason = REVIEWED_REUSED_ID_REPLACEMENTS[eid]
            proof = _evidence(mod_owner, source="tht-reused-id-review", revision=DIFF_RULES_VERSION, locator=eid, license_str=THT_LICENSE)
            local_facts.append(Fact(address=mod_addr, slot=_slot("name_en", "text"), state="uncollected", value=None, evidence=local_ev))
            mod_writer.resolve(Mapping(target=mod_addr, status="new", proof=proof), local_facts, [], [])
            mapping_counts["new"] += 1
            diff_counts["added"] += 1
            reused_id_conflicts.append({
                "entity_id": eid, "mod_name_zh": mod_zh_name,
                "replaced_vanilla_name_zh": base_names_zh.get(eid), "reason": reason,
            })
            entity_reviews[eid] = {
                "mapping_status": "new", "diff_status": "added", "original_entity_id": None,
                "inherited_name_en": None, "compared_dimensions": ["reused_id_review"],
                "diff_items": [], "coverage_note": reason,
            }
            continue

        if eid in REVIEWED_PLACEHOLDER_TO_NEW:
            reason = REVIEWED_PLACEHOLDER_TO_NEW[eid]
            proof = _evidence(mod_owner, source="tht-placeholder-new-review", revision=DIFF_RULES_VERSION, locator=eid, license_str=THT_LICENSE)
            local_facts.append(Fact(address=mod_addr, slot=_slot("name_en", "text"), state="uncollected", value=None, evidence=local_ev))
            mod_writer.resolve(Mapping(target=mod_addr, status="new", proof=proof), local_facts, [], [])
            mapping_counts["new"] += 1
            diff_counts["added"] += 1
            entity_reviews[eid] = {
                "mapping_status": "new", "diff_status": "added", "original_entity_id": None,
                "inherited_name_en": None, "compared_dimensions": ["vanilla_placeholder_audit"],
                "diff_items": [], "coverage_note": reason,
            }
            continue

        if eid in REVIEWED_SPLITS and REVIEWED_SPLITS[eid][0] in base_entities:
            orig_eid, split_reason = REVIEWED_SPLITS[eid]
            _, orig_rid = _entity_family_and_id(orig_eid)
            base_seeded = _ensure_base_seeded(orig_eid)
            proof = _evidence(mod_owner, source="tht-split-review", revision=DIFF_RULES_VERSION, locator=f"{eid}<-{orig_eid}", license_str=THT_LICENSE)
            d_status, dims, d_items, c_note, audit_diffs, g_impacts = _compare_entity_fields(eid, orig_eid, fam, rid, orig_rid, meta["kind"])
            if d_status == "unchanged":
                d_status = "modified"
            local_facts.append(Fact(address=mod_addr, slot=_slot("name_en", "text"), state="uncollected", value=None, evidence=local_ev))
            mod_writer.resolve(
                Mapping(target=mod_addr, original=Address(owner=base_owner, entity=orig_eid), status="matched", proof=proof),
                local_facts, list(base_seeded.values()), [],
            )
            mapping_counts["matched"] += 1
            diff_counts[d_status] += 1
            splits_recorded.append({"target": eid, "original": orig_eid, "reason": split_reason})
            entity_reviews[eid] = {
                "mapping_status": "matched", "diff_status": d_status, "original_entity_id": orig_eid,
                "inherited_name_en": None, "compared_dimensions": dims, "diff_items": d_items,
                "audit_only_diffs": audit_diffs, "global_impacts": g_impacts,
                "completeness": "complete" if d_status == "unchanged" else ("partial" if d_status == "partial" else "evidenced_change"),
                "coverage_note": f"{split_reason}。{c_note}",
            }
            continue

        if eid in base_entities:
            base_seeded = _ensure_base_seeded(eid)
            v_name_zh = base_names_zh.get(eid)
            annotation = place_annotations.get(eid)
            is_renamed = eid in REVIEWED_SAME_ENTITY_RENAMES or (mod_zh_name != v_name_zh and not annotation)
            proof = _evidence(
                mod_owner,
                source="tht-exact-baseline-key-match",
                revision=DIFF_RULES_VERSION,
                locator=f"{eid}=={eid}",
                license_str=THT_LICENSE,
            )
            d_status, dims, d_items, c_note, audit_diffs, g_impacts = _compare_entity_fields(eid, eid, fam, rid, rid, meta["kind"])
            inherit_rules: list[Inherit] = []
            inherited_en: str | None = None
            en_slot = _slot("name_en", "text")
            if not is_renamed and en_slot in base_seeded and base_seeded[en_slot].state == "known":
                locator = annotation
                if recovered := recovered_titles.get(eid):
                    locator = recovered.locator
                    audit_diffs.append({
                        "field": "catalog_english_placeholder", "label": "英文名称分层复核",
                        "vanilla_value": base_names_en[eid], "mod_value": recovered.name,
                        "unit": None, "delta": "核实基础层名称", "category": "audit_only", "locator": locator,
                    })
                inh_proof = _evidence(
                    mod_owner,
                    source="me3-vfs-engus-fallback-review",
                    revision=DIFF_RULES_VERSION,
                    locator=f"{eid}:name_en|{locator}" if locator else f"{eid}:name_en",
                    license_str=THT_LICENSE,
                )
                inherit_rules.append(Inherit(slot=en_slot, proof=inh_proof))
                inherited_en = str(base_seeded[en_slot].value)
                inherited_en_count += 1
            else:
                local_facts.append(Fact(address=mod_addr, slot=en_slot, state="uncollected", value=None, evidence=local_ev))

            mod_writer.resolve(
                Mapping(target=mod_addr, original=Address(owner=base_owner, entity=eid), status="matched", proof=proof),
                local_facts, list(base_seeded.values()), inherit_rules,
            )
            mapping_counts["matched"] += 1
            diff_counts[d_status] += 1
            entity_reviews[eid] = {
                "mapping_status": "matched", "diff_status": d_status, "original_entity_id": eid,
                "inherited_name_en": inherited_en, "compared_dimensions": dims, "diff_items": d_items,
                "audit_only_diffs": audit_diffs, "global_impacts": g_impacts,
                "completeness": "complete" if d_status == "unchanged" else ("partial" if d_status == "partial" else "evidenced_change"),
                "coverage_note": c_note,
            }
            continue

        # Not in vanilla entity store: check vanilla 1.17.1 raw params/texts BEFORE claiming 'new'!
        if not _exists_in_vanilla_raw(fam, rid):
            proof = _evidence(
                mod_owner,
                source="tht-absent-in-vanilla-1.17.1-raw",
                revision=DIFF_RULES_VERSION,
                locator=eid,
                license_str=THT_LICENSE,
            )
            local_facts.append(Fact(address=mod_addr, slot=_slot("name_en", "text"), state="uncollected", value=None, evidence=local_ev))
            mod_writer.resolve(Mapping(target=mod_addr, status="new", proof=proof), local_facts, [], [])
            mapping_counts["new"] += 1
            diff_counts["added"] += 1
            entity_reviews[eid] = {
                "mapping_status": "new", "diff_status": "added", "original_entity_id": None,
                "inherited_name_en": None, "compared_dimensions": ["vanilla_1.17.1_raw_check"],
                "diff_items": [], "coverage_note": "经核对原版 1.17.1 参数与中文消息包均无该行，确认为重回巅峰新增内容。",
            }
        else:
            # Exists in vanilla 1.17.1 raw data, absent from base entity store.
            # If vanilla had NO display name (unnamed/unused vanilla param slot activated by Mod, e.g. Arts#407),
            # compare raw vanilla vs Mod param rows so genuine gameplay parameter edits (like FP 8->10) are caught!
            local_facts.append(Fact(address=mod_addr, slot=_slot("name_en", "text"), state="uncollected", value=None, evidence=local_ev))
            mod_writer.resolve(Mapping(target=mod_addr, status="unknown"), local_facts, [], [])
            mapping_counts["unknown"] += 1
            if not _has_vanilla_raw_display_name(fam, rid):
                d_status, dims, d_items, c_note, audit_diffs, g_impacts = _compare_entity_fields(
                    eid, eid, fam, rid, rid, meta["kind"]
                )
                # Exclude pure name/description diffs caused by vanilla slot being unnamed (%null%)
                param_diffs = [d for d in d_items if d.get("field") not in {"name_zh", "description"}]
                if param_diffs:
                    diff_counts["modified"] += 1
                    entity_reviews[eid] = {
                        "mapping_status": "unknown",
                        "diff_status": "modified",
                        "original_entity_id": None,
                        "inherited_name_en": None,
                        "compared_dimensions": dims,
                        "diff_items": param_diffs,
                        "audit_only_diffs": audit_diffs,
                        "global_impacts": g_impacts,
                        "completeness": "evidenced_change",
                        "coverage_note": (
                            f"原版 1.17.1 参数表存在该未命名槽位（FMG 无显示名），重回巅峰启用命名并修改了 "
                            f"{len(param_diffs)} 项底层参数。{c_note}"
                        ),
                    }
                    continue
            diff_counts["unknown"] += 1
            entity_reviews[eid] = {
                "mapping_status": "unknown", "diff_status": "unknown", "original_entity_id": None,
                "inherited_name_en": None, "compared_dimensions": ["vanilla_1.17.1_raw_presence_check"],
                "diff_items": [], "audit_only_diffs": [], "global_impacts": [],
                "completeness": "unknown",
                "coverage_note": "该行在原版 1.17.1 原始资料中已存在，但原版历史详情库未收录对应词条，按契约保留为未确认(unknown)，不误判为 Mod 新增。",
            }

    # 3. Detect homonyms (same normalized Chinese name, different entity ID or kind across Mod <-> Vanilla or within Mod)
    vanilla_by_zh: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for veid, vname in base_names_zh.items():
        if vname:
            vanilla_by_zh[_norm_name(vname)].append((veid, base_entities[veid]["kind"]))

    homonyms: list[dict[str, Any]] = []
    for meid, mname in sorted(mod_names_zh.items()):
        if not mname or mod_entities[meid]["kind"] == "tombstone" or mod_entities[meid]["primary_flag"] != 1:
            continue
        norm = _norm_name(mname)
        rev = entity_reviews.get(meid, {})
        orig = rev.get("original_entity_id")
        peers = [
            {"entity_id": veid, "kind": vkind}
            for veid, vkind in vanilla_by_zh.get(norm, [])
            if veid != orig and veid != meid
        ]
        if peers:
            homonyms.append({
                "name_zh": mname,
                "mod_entity_id": meid,
                "mod_kind": mod_entities[meid]["kind"],
                "mapped_original": orig,
                "other_vanilla_same_name": peers,
            })

    fc_counts = dict(
        db.execute(
            "SELECT comparison, count(*) FROM field_comparisons WHERE target_release=? GROUP BY comparison",
            (mod_key,),
        ).fetchall()
    )

    return {
        "schema_version": 1,
        "rules_version": DIFF_RULES_VERSION,
        "target_release": mod_owner.model_dump(),
        "base_release": base_owner.model_dump(),
        "summary": {
            "total_evaluated": len(entity_reviews),
            "mapping_counts": dict(sorted(mapping_counts.items())),
            "diff_counts": dict(sorted(diff_counts.items())),
            "removed_tombstones": len(removed_records),
            "inherited_name_en_count": inherited_en_count,
            "reused_id_conflicts": len(reused_id_conflicts),
            "splits_recorded": len(splits_recorded),
            "homonyms_detected": len(homonyms),
            "global_impacts_count": len(global_impacts),
            "system_row_audits_count": len(system_row_audits),
            "entities_with_audit_only_diffs": sum(
                1 for r in entity_reviews.values() if r.get("audit_only_diffs")
            ),
            "field_comparison_counts": fc_counts,
        },
        "global_impacts": global_impacts,
        "system_row_audits": system_row_audits,
        "removed_tombstones": removed_records,
        "reused_id_conflicts": reused_id_conflicts,
        "splits": splits_recorded,
        "homonyms": homonyms,
        "entities": entity_reviews,
    }

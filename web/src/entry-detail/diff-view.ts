import type { DetailSection } from "../api/types";
import { datasetDisplayLabel, isEn, t } from "../i18n";

interface DiffFieldMeta {
  canonical: string;
  zh: string;
  en: string;
  priority: number;
  kind:
    | "number"
    | "scaling_percent"
    | "scaling_coeff"
    | "percent"
    | "bool"
    | "bool_inverted"
    | "gem_mount"
    | "affinity_id"
    | "passive_text"
    | "effects_value"
    | "skill_name"
    | "text"
    | "acquisition_summary";
  unit?: string;
  sentinelMinusOne?: boolean;
}

const SCALING_CANONICAL_FIELDS: Record<string, string> = {
  correctStrength: "scaling.strength",
  correctAgility: "scaling.dexterity",
  correctMagic: "scaling.intelligence",
  correctFaith: "scaling.faith",
  correctLuck: "scaling.arcane",
};

const PLACEHOLDER_DESCRIPTION_VALUES = new Set([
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
]);

const AFFINITY_LABELS: Record<number, readonly [string, string]> = {
  0: ["普通", "Standard"],
  1: ["厚重", "Heavy"],
  2: ["锋利", "Keen"],
  3: ["优质", "Quality"],
  4: ["火焰", "Fire"],
  5: ["焰术", "Flame Art"],
  6: ["雷电", "Lightning"],
  7: ["神圣", "Sacred"],
  8: ["魔力", "Magic"],
  9: ["寒冷", "Cold"],
  10: ["毒", "Poison"],
  11: ["血", "Blood"],
  12: ["神秘", "Occult"],
};

const GEM_MOUNT_LABELS: Record<number, readonly [string, string]> = {
  0: ["不可替换战灰", "Fixed Skill"],
  1: ["不可替换战灰", "Fixed Skill"],
  2: ["可替换战灰", "Ash Compatible"],
};

const INTERNAL_TOKEN_RE = /(?:AtkParam_Pc#|Bullet#|SpEffectParam#|BehaviorParam_PC#|NpcParam#|BuddyParam#|SwordArtsParam#|WeaponEffect#|Gem#|map_lot#|enemy_drop#|shop#|\bresidentSpEffectId\d*\b|\bspEffect(?:Behavior|Msg)?Id\d*\b|\bhitStopTime\b)/i;
const FONT_TAG_RE = /<\/?font\b[^>]*>/gi;
const TEMPLATE_START = /(?:<|&(?:lt|#0*60|#x0*3c);)\?/i;
const STATUS_VALUE = /<\?(?:bleed|freeze|disease|madness|sleep|poison|curse)ATKpwr\?>/.source;
const PASSIVE_AMOUNT = new RegExp("[（(]\\s*" + STATUS_VALUE + "\\s*[）)]|" + STATUS_VALUE, "g");

const FIELD_SPECS: readonly DiffFieldMeta[] = [
  // Requirements
  { canonical: "properStrength", zh: "力气需求", en: "Strength Req", priority: 10, kind: "number" },
  { canonical: "properAgility", zh: "灵巧需求", en: "Dexterity Req", priority: 11, kind: "number" },
  { canonical: "properMagic", zh: "智力需求", en: "Intelligence Req", priority: 12, kind: "number" },
  { canonical: "requirementIntellect", zh: "智力需求", en: "Intelligence Req", priority: 12, kind: "number" },
  { canonical: "properFaith", zh: "信仰需求", en: "Faith Req", priority: 13, kind: "number" },
  { canonical: "requirementFaith", zh: "信仰需求", en: "Faith Req", priority: 13, kind: "number" },
  { canonical: "properLuck", zh: "感应需求", en: "Arcane Req", priority: 14, kind: "number" },
  { canonical: "requirementLuck", zh: "感应需求", en: "Arcane Req", priority: 14, kind: "number" },
  // Attack
  { canonical: "attackBasePhysics", zh: "基础物理攻击", en: "Base Physical Attack", priority: 20, kind: "number" },
  { canonical: "attackBaseMagic", zh: "基础魔力攻击", en: "Base Magic Attack", priority: 21, kind: "number" },
  { canonical: "attackBaseFire", zh: "基础火攻击", en: "Base Fire Attack", priority: 22, kind: "number" },
  { canonical: "attackBaseThunder", zh: "基础雷攻击", en: "Base Lightning Attack", priority: 23, kind: "number" },
  { canonical: "attackBaseDark", zh: "基础圣攻击", en: "Base Holy Attack", priority: 24, kind: "number" },
  { canonical: "attackBaseStamina", zh: "基础精力削减", en: "Stamina Damage", priority: 25, kind: "number" },
  { canonical: "saWeaponDamage", zh: "武器削韧", en: "Weapon Poise Damage", priority: 26, kind: "number" },
  // Scaling (raw correct* is 0..250 percentage; normalized scaling.* is decimal coefficient)
  { canonical: "correctStrength", zh: "力气补正系数", en: "Strength Scaling", priority: 30, kind: "scaling_percent" },
  { canonical: "correctAgility", zh: "灵巧补正系数", en: "Dexterity Scaling", priority: 31, kind: "scaling_percent" },
  { canonical: "correctMagic", zh: "智力补正系数", en: "Intelligence Scaling", priority: 32, kind: "scaling_percent" },
  { canonical: "correctFaith", zh: "信仰补正系数", en: "Faith Scaling", priority: 33, kind: "scaling_percent" },
  { canonical: "correctLuck", zh: "感应补正系数", en: "Arcane Scaling", priority: 34, kind: "scaling_percent" },
  { canonical: "scaling.strength", zh: "力气补正系数", en: "Strength Scaling", priority: 30, kind: "scaling_coeff" },
  { canonical: "scaling.dexterity", zh: "灵巧补正系数", en: "Dexterity Scaling", priority: 31, kind: "scaling_coeff" },
  { canonical: "scaling.intelligence", zh: "智力补正系数", en: "Intelligence Scaling", priority: 32, kind: "scaling_coeff" },
  { canonical: "scaling.faith", zh: "信仰补正系数", en: "Faith Scaling", priority: 33, kind: "scaling_coeff" },
  { canonical: "scaling.arcane", zh: "感应补正系数", en: "Arcane Scaling", priority: 34, kind: "scaling_coeff" },
  // Weight & Costs
  { canonical: "weight", zh: "重量", en: "Weight", priority: 40, kind: "number" },
  { canonical: "mp", zh: "专注值消耗", en: "FP Cost", priority: 41, kind: "number", sentinelMinusOne: true },
  { canonical: "consumeMP", zh: "专注值消耗", en: "FP Cost", priority: 41, kind: "number", sentinelMinusOne: true },
  { canonical: "stamina", zh: "精力消耗", en: "Stamina Cost", priority: 42, kind: "number", sentinelMinusOne: true },
  { canonical: "consumeHP", zh: "生命值消耗", en: "HP Cost", priority: 43, kind: "number", sentinelMinusOne: true },
  { canonical: "slotLength", zh: "记忆格数", en: "Memory Slots", priority: 44, kind: "number", sentinelMinusOne: true },
  { canonical: "useMagicPoint_L2", zh: "主战技专注消耗", en: "Skill FP Cost (L2)", priority: 45, kind: "number", sentinelMinusOne: true },
  { canonical: "useMagicPoint_L1", zh: "轻战技专注消耗", en: "Skill FP Cost (L1)", priority: 46, kind: "number", sentinelMinusOne: true },
  { canonical: "useMagicPoint_R1", zh: "衍生轻击专注消耗", en: "Skill Follow-up FP (R1)", priority: 47, kind: "number", sentinelMinusOne: true },
  { canonical: "useMagicPoint_R2", zh: "衍生重击专注消耗", en: "Skill Follow-up FP (R2)", priority: 48, kind: "number", sentinelMinusOne: true },
  // Resolved Skill & Passive
  { canonical: "default_skill", zh: "默认战技", en: "Default Skill", priority: 55, kind: "skill_name" },
  { canonical: "passive_effect", zh: "被动特效", en: "Passive Effect", priority: 56, kind: "passive_text" },
  { canonical: "effects", zh: "附带效果", en: "Effects", priority: 57, kind: "effects_value" },
  // Status Buildup
  { canonical: "status.bleed", zh: "出血累积", en: "Blood Loss Buildup", priority: 65, kind: "number" },
  { canonical: "status.frost", zh: "冻伤累积", en: "Frostbite Buildup", priority: 66, kind: "number" },
  { canonical: "status.poison", zh: "中毒累积", en: "Poison Buildup", priority: 67, kind: "number" },
  { canonical: "status.scarlet_rot", zh: "猩红腐败累积", en: "Scarlet Rot Buildup", priority: 68, kind: "number" },
  { canonical: "status.sleep", zh: "催眠累积", en: "Sleep Buildup", priority: 69, kind: "number" },
  { canonical: "status.madness", zh: "发狂累积", en: "Madness Buildup", priority: 70, kind: "number" },
  { canonical: "status.death_blight", zh: "骤死累积", en: "Death Blight Buildup", priority: 71, kind: "number" },
  // Defense & Guard
  { canonical: "poise", zh: "强韧度", en: "Poise", priority: 75, kind: "number" },
  { canonical: "staminaGuardDef", zh: "防御强度", en: "Guard Boost", priority: 76, kind: "number" },
  { canonical: "physGuardCutRate", zh: "物理防御减伤率", en: "Physical Guard Negation", priority: 77, kind: "percent", unit: "%" },
  { canonical: "magGuardCutRate", zh: "魔力防御减伤率", en: "Magic Guard Negation", priority: 78, kind: "percent", unit: "%" },
  { canonical: "fireGuardCutRate", zh: "火防御减伤率", en: "Fire Guard Negation", priority: 79, kind: "percent", unit: "%" },
  { canonical: "thunGuardCutRate", zh: "雷防御减伤率", en: "Lightning Guard Negation", priority: 80, kind: "percent", unit: "%" },
  { canonical: "darkGuardCutRate", zh: "圣防御减伤率", en: "Holy Guard Negation", priority: 81, kind: "percent", unit: "%" },
  { canonical: "negation.physical", zh: "物理减伤率", en: "Physical Negation", priority: 82, kind: "percent", unit: "%" },
  { canonical: "negation.strike", zh: "打击减伤率", en: "Strike Negation", priority: 83, kind: "percent", unit: "%" },
  { canonical: "negation.slash", zh: "斩击减伤率", en: "Slash Negation", priority: 84, kind: "percent", unit: "%" },
  { canonical: "negation.pierce", zh: "突刺减伤率", en: "Pierce Negation", priority: 85, kind: "percent", unit: "%" },
  { canonical: "negation.magic", zh: "魔力减伤率", en: "Magic Negation", priority: 86, kind: "percent", unit: "%" },
  { canonical: "negation.fire", zh: "火减伤率", en: "Fire Negation", priority: 87, kind: "percent", unit: "%" },
  { canonical: "negation.lightning", zh: "雷减伤率", en: "Lightning Negation", priority: 88, kind: "percent", unit: "%" },
  { canonical: "negation.holy", zh: "圣减伤率", en: "Holy Negation", priority: 89, kind: "percent", unit: "%" },
  { canonical: "defensePhysics", zh: "基础物理防御", en: "Base Physical Defense", priority: 90, kind: "number" },
  { canonical: "defenseMagic", zh: "基础魔力防御", en: "Base Magic Defense", priority: 91, kind: "number" },
  { canonical: "defenseFire", zh: "基础火防御", en: "Base Fire Defense", priority: 92, kind: "number" },
  { canonical: "defenseThunder", zh: "基础雷防御", en: "Base Lightning Defense", priority: 93, kind: "number" },
  { canonical: "defenseDark", zh: "基础圣防御", en: "Base Holy Defense", priority: 94, kind: "number" },
  // Secondary Properties
  { canonical: "isEnhance", zh: "可附魔", en: "Buffable / Enchantable", priority: 100, kind: "bool" },
  { canonical: "gemMountType", zh: "战灰装配", en: "Ash of War Compatibility", priority: 101, kind: "gem_mount" },
  { canonical: "disableGemAttr", zh: "可赋予质变", en: "Infusion Allowed", priority: 102, kind: "bool_inverted" },
  { canonical: "defaultWepAttr", zh: "默认赋予质变", en: "Default Affinity", priority: 103, kind: "affinity_id" },
  { canonical: "configurableWepAttrs", zh: "可赋予质变组合", en: "Configurable Affinities", priority: 104, kind: "text" },
  { canonical: "canMountWepTypes", zh: "可装备武器类别", en: "Compatible Weapon Classes", priority: 105, kind: "text" },
  { canonical: "guardCutCancelRate", zh: "破防穿透率", en: "Shield Pierce Rate", priority: 106, kind: "percent", unit: "%" },
  { canonical: "wepRegainHp", zh: "攻击回复生命", en: "HP Restored on Hit", priority: 107, kind: "number" },
  { canonical: "stealthAtkRate", zh: "潜行处决倍率", en: "Critical / Stealth Rate", priority: 108, kind: "number" },
  { canonical: "isNormalAttackType", zh: "普通物理属性", en: "Standard Physical Type", priority: 110, kind: "bool" },
  { canonical: "isSlashAttackType", zh: "斩击物理属性", en: "Slash Physical Type", priority: 111, kind: "bool" },
  { canonical: "isBlowAttackType", zh: "打击物理属性", en: "Strike Physical Type", priority: 112, kind: "bool" },
  { canonical: "isThrustAttackType", zh: "突刺物理属性", en: "Pierce Physical Type", priority: 113, kind: "bool" },
  { canonical: "maxNum", zh: "持有上限", en: "Max Held", priority: 115, kind: "number" },
  { canonical: "maxRepositoryNum", zh: "木箱上限", en: "Max Stored", priority: 116, kind: "number" },
  { canonical: "isRemoveItem_forGameClear", zh: "进入新周目移除", en: "Removed on NG+", priority: 117, kind: "bool" },
  { canonical: "isSpecialSwordArt", zh: "专用战技", en: "Unique Skill", priority: 118, kind: "bool" },
  { canonical: "isGrayoutLeftHand", zh: "左手禁用限制", en: "Disabled in Left Hand", priority: 119, kind: "bool" },
  { canonical: "isGrayoutRightHand", zh: "右手禁用限制", en: "Disabled in Right Hand", priority: 120, kind: "bool" },
  { canonical: "isGrayoutBothHand", zh: "双持禁用限制", en: "Disabled Two-Handed", priority: 121, kind: "bool" },
  // Class stats
  { canonical: "soulLv", zh: "初始等级", en: "Starting Level", priority: 122, kind: "number" },
  { canonical: "baseVit", zh: "初始生命力", en: "Base Vigor", priority: 123, kind: "number" },
  { canonical: "baseWil", zh: "初始集中力", en: "Base Mind", priority: 124, kind: "number" },
  { canonical: "baseEnd", zh: "初始耐力", en: "Base Endurance", priority: 125, kind: "number" },
  { canonical: "baseStr", zh: "初始力气", en: "Base Strength", priority: 126, kind: "number" },
  { canonical: "baseDex", zh: "初始灵巧", en: "Base Dexterity", priority: 127, kind: "number" },
  { canonical: "baseMag", zh: "初始智力", en: "Base Intelligence", priority: 128, kind: "number" },
  { canonical: "baseFai", zh: "初始信仰", en: "Base Faith", priority: 129, kind: "number" },
  { canonical: "baseLuc", zh: "初始感应", en: "Base Arcane", priority: 130, kind: "number" },
  { canonical: "arrowNum", zh: "初始箭矢数量", en: "Starting Arrows", priority: 131, kind: "number" },
  { canonical: "subArrowNum", zh: "初始副箭矢数量", en: "Starting Secondary Arrows", priority: 132, kind: "number" },
  // Text & acquisition
  { canonical: "name_zh", zh: "中文名称", en: "Chinese Name", priority: 135, kind: "text" },
  { canonical: "name_en", zh: "英文名称", en: "English Name", priority: 136, kind: "text" },
  { canonical: "description", zh: "说明文本", en: "Description", priority: 137, kind: "text" },
  { canonical: "acquisitions", zh: "获取途径", en: "Acquisition", priority: 138, kind: "acquisition_summary" },
];

const SPEC_MAP = new Map<string, DiffFieldMeta>(FIELD_SPECS.map((s) => [s.canonical, s]));
const KNOWN_TABLE_PREFIXES = new Set([
  "EquipParamWeapon",
  "EquipParamProtector",
  "EquipParamAccessory",
  "EquipParamGoods",
  "EquipParamGem",
  "Magic",
  "SwordArtsParam",
  "CharaInitParam",
]);

const FIELD_ALIASES: Record<string, string> = {
  "EquipParamWeapon.spEffectMsgId0": "passive_effect",
  "EquipParamWeapon.spEffectMsgId1": "passive_effect",
  "EquipParamWeapon.spEffectMsgId2": "passive_effect",
  "EquipParamWeapon.swordArtsParamId": "default_skill",
  swordArtsParamId: "default_skill",
};

const TOP_VISIBLE_ROWS = 6;

export interface PublicDiffRow {
  canonical: string;
  label: string;
  vanillaDisplay: string;
  modDisplay: string;
  deltaDisplay: string;
  priority: number;
}

function resolveSpec(rawField: string): DiffFieldMeta | null {
  if (!rawField || rawField.includes("#")) return null;
  const alias = FIELD_ALIASES[rawField];
  if (alias) return SPEC_MAP.get(alias) ?? null;
  if (SPEC_MAP.has(rawField)) return SPEC_MAP.get(rawField)!;
  const dot = rawField.indexOf(".");
  if (dot > 0) {
    const prefix = rawField.slice(0, dot);
    const col = rawField.slice(dot + 1);
    if (KNOWN_TABLE_PREFIXES.has(prefix)) {
      const mapped = FIELD_ALIASES[col] ?? col;
      return SPEC_MAP.get(mapped) ?? null;
    }
  }
  return null;
}

function asNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() && /^-?\d+(?:\.\d+)?$/.test(value.trim())) {
    const num = Number(value.trim());
    return Number.isFinite(num) ? num : null;
  }
  return null;
}

function formatEffectsValue(value: unknown): string | null {
  if (value == null) return null;
  if (typeof value === "string") {
    const cleaned = value.replace(FONT_TAG_RE, "").trim();
    if (!cleaned || INTERNAL_TOKEN_RE.test(cleaned)) return null;
    return cleaned;
  }
  if (Array.isArray(value)) {
    const parts = value
      .map((item) => formatEffectsValue(item))
      .filter((item): item is string => Boolean(item));
    return parts.length ? parts.join(" / ") : null;
  }
  if (typeof value === "object") {
    const parts: string[] = [];
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
      if (!k || k.startsWith("_") || INTERNAL_TOKEN_RE.test(k)) continue;
      if (v == null) continue;
      if (typeof v === "number" || typeof v === "boolean") {
        parts.push(`${k}: ${String(v)}`);
      } else if (typeof v === "string" && v.trim() && !INTERNAL_TOKEN_RE.test(v)) {
        parts.push(`${k}: ${v.trim()}`);
      }
    }
    return parts.length ? parts.join(", ") : null;
  }
  return null;
}

function hasTemplate(value: unknown): boolean {
  return typeof value === "string" && TEMPLATE_START.test(value);
}

function cleanPassiveText(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const stripped = value.replace(FONT_TAG_RE, "").replace(PASSIVE_AMOUNT, "").replace(/[ \t]{2,}/g, " ").trim();
  if (hasTemplate(stripped)) return null;
  if (!stripped || stripped === "-1" || stripped === "0" || /^\d+$/.test(stripped)) return null;
  if (INTERNAL_TOKEN_RE.test(stripped)) return null;
  return stripped.replace(/^([\u4e00-\u9fffA-Za-z0-9·]{1,12})\s*:\s*/, "$1：");
}

function formatBoolDisplay(value: unknown, inverted = false): string | null {
  if (typeof value === "string") {
    if (value === "是" || value === "否") {
      if (isEn()) return value === "是" ? "Yes" : "No";
      return value;
    }
  }
  let flag: boolean | null = null;
  if (typeof value === "boolean") flag = value;
  else {
    const num = asNumber(value);
    if (num === 0) flag = false;
    else if (num === 1) flag = true;
  }
  if (flag === null) return null;
  const effective = inverted ? !flag : flag;
  return effective ? t("是", "Yes") : t("否", "No");
}

function localizeDelta(rawDelta: unknown): string {
  if (typeof rawDelta !== "string" || !rawDelta.trim()) return "—";
  const d = rawDelta.trim();
  if (INTERNAL_TOKEN_RE.test(d)) return t("变更", "Changed");
  if (!isEn()) return d;
  const enMap: Record<string, string> = {
    新增: "Added",
    移除: "Removed",
    变更: "Changed",
    启用: "Enabled",
    关闭: "Disabled",
    改名: "Renamed",
    文本改动: "Text Changed",
    说明变更: "Description Changed",
  };
  return enMap[d] ?? d;
}

export function extractPublicDiffRows(section: DetailSection): PublicDiffRow[] {
  const data = section.data;
  if (!data || !Array.isArray(data.diff_items)) return [];
  const rows: (PublicDiffRow & { dedupKey: string; order: number })[] = [];
  const seen = new Set<string>();

  for (let idx = 0; idx < data.diff_items.length; idx++) {
    const raw = data.diff_items[idx];
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
    const item = raw as Record<string, unknown>;
    const rawField = typeof item.field === "string" ? item.field : "";
    const spec = resolveSpec(rawField);
    if (!spec) continue;

    const label = isEn() ? spec.en : spec.zh;
    const vRaw = item.vanilla_value;
    const mRaw = item.mod_value;
    if (spec.kind !== "passive_text" && (hasTemplate(vRaw) || hasTemplate(mRaw))) continue;

    let vanillaDisplay = "—";
    let modDisplay = "—";
    let deltaDisplay = localizeDelta(item.delta);
    const outCanonical = SCALING_CANONICAL_FIELDS[spec.canonical] ?? spec.canonical;
    let dedupKey = outCanonical;

    if (spec.kind === "number" || spec.kind === "percent" || spec.kind === "scaling_percent" || spec.kind === "scaling_coeff") {
      let vNum = asNumber(vRaw);
      let mNum = asNumber(mRaw);
      if (spec.sentinelMinusOne) {
        if (vNum === -1) vNum = null;
        if (mNum === -1) mNum = null;
      }
      if (spec.kind === "scaling_percent") {
        if (vNum !== null) vNum = Number((vNum / 100).toFixed(4));
        if (mNum !== null) mNum = Number((mNum / 100).toFixed(4));
      }
      if (vNum === null && mNum === null) continue;
      if (vNum === mNum) continue;
      const unit = spec.unit ?? "";
      vanillaDisplay = vNum === null ? "—" : `${vNum}${unit}`;
      modDisplay = mNum === null ? "—" : `${mNum}${unit}`;
      if (vNum === null && mNum !== null) {
        deltaDisplay = t("新增", "Added");
      } else if (mNum === null && vNum !== null) {
        deltaDisplay = t("移除", "Removed");
      } else if (vNum !== null && mNum !== null) {
        const diff = Number((mNum - vNum).toFixed(4));
        deltaDisplay = `${diff > 0 ? "+" : ""}${diff}${unit}`;
      }
    } else if (spec.kind === "bool" || spec.kind === "bool_inverted") {
      const inv = spec.kind === "bool_inverted";
      const vb = formatBoolDisplay(vRaw, inv);
      const mb = formatBoolDisplay(mRaw, inv);
      if (!vb || !mb || vb === mb) continue;
      vanillaDisplay = vb;
      modDisplay = mb;
      deltaDisplay = mb === t("是", "Yes") ? t("启用", "Enabled") : t("关闭", "Disabled");
    } else if (spec.kind === "gem_mount") {
      if (typeof vRaw === "string" && typeof mRaw === "string" && !/^\d+$/.test(vRaw) && !/^\d+$/.test(mRaw)) {
        vanillaDisplay = vRaw;
        modDisplay = mRaw;
      } else {
        const vn = asNumber(vRaw);
        const mn = asNumber(mRaw);
        const vl = vn !== null ? GEM_MOUNT_LABELS[vn] : undefined;
        const ml = mn !== null ? GEM_MOUNT_LABELS[mn] : undefined;
        if (!vl || !ml || vl[0] === ml[0]) continue;
        vanillaDisplay = isEn() ? vl[1] : vl[0];
        modDisplay = isEn() ? ml[1] : ml[0];
      }
      deltaDisplay = t("变更", "Changed");
    } else if (spec.kind === "affinity_id") {
      if (typeof vRaw === "string" && typeof mRaw === "string" && !/^\d+$/.test(vRaw) && !/^\d+$/.test(mRaw)) {
        vanillaDisplay = vRaw;
        modDisplay = mRaw;
      } else {
        const vn = asNumber(vRaw);
        const mn = asNumber(mRaw);
        const vl = vn !== null ? AFFINITY_LABELS[vn] : undefined;
        const ml = mn !== null ? AFFINITY_LABELS[mn] : undefined;
        if (!vl || !ml || vl[0] === ml[0]) continue;
        vanillaDisplay = isEn() ? vl[1] : vl[0];
        modDisplay = isEn() ? ml[1] : ml[0];
      }
      deltaDisplay = t("变更", "Changed");
    } else if (spec.kind === "effects_value") {
      const vt = formatEffectsValue(vRaw);
      const mt = formatEffectsValue(mRaw);
      if (!vt && !mt) continue;
      if (vt === mt) continue;
      vanillaDisplay = vt ?? "—";
      modDisplay = mt ?? "—";
      deltaDisplay = !vt ? t("新增", "Added") : !mt ? t("移除", "Removed") : t("变更", "Changed");
      dedupKey = `effects:${vt ?? ""}|${mt ?? ""}`;
    } else if (spec.kind === "passive_text") {
      const vt = cleanPassiveText(vRaw);
      const mt = cleanPassiveText(mRaw);
      if ((!vt && hasTemplate(vRaw)) || (!mt && hasTemplate(mRaw))) continue;
      if (!vt && !mt) continue;
      if (vt === mt) continue;
      vanillaDisplay = vt ?? "—";
      modDisplay = mt ?? "—";
      deltaDisplay = !vt ? t("新增", "Added") : !mt ? t("移除", "Removed") : t("变更", "Changed");
      dedupKey = `passive_effect:${vt ?? ""}|${mt ?? ""}`;
    } else if (spec.kind === "skill_name") {
      const vt = typeof vRaw === "string" && vRaw.trim() && !/^-?\d+$/.test(vRaw.trim()) ? vRaw.trim() : null;
      const mt = typeof mRaw === "string" && mRaw.trim() && !/^-?\d+$/.test(mRaw.trim()) ? mRaw.trim() : null;
      if (!vt || !mt || vt === mt || INTERNAL_TOKEN_RE.test(vt) || INTERNAL_TOKEN_RE.test(mt)) continue;
      vanillaDisplay = vt;
      modDisplay = mt;
      deltaDisplay = t("变更", "Changed");
    } else if (spec.kind === "acquisition_summary") {
      const cleanAcq = (v: unknown): string | null => {
        if (typeof v !== "string" || !v.trim()) return null;
        const cleaned = v.replace(/[（(]如\s*[^）)]*#\d+[^）)]*[）)]/g, "").trim();
        return cleaned && !INTERNAL_TOKEN_RE.test(cleaned) ? cleaned : null;
      };
      const vt = cleanAcq(vRaw);
      const mt = cleanAcq(mRaw);
      if (!vt && !mt) continue;
      vanillaDisplay = vt ?? "—";
      modDisplay = mt ?? "—";
    } else {
      const cleanStr = (v: unknown): string | null => {
        if (typeof v !== "string" || !v.trim()) return null;
        const cleaned = v.replace(FONT_TAG_RE, "").trim();
        return cleaned && !INTERNAL_TOKEN_RE.test(cleaned) ? cleaned : null;
      };
      const vt = cleanStr(vRaw);
      const mt = cleanStr(mRaw);
      if (spec.canonical === "description") {
        const vPlaceholder = vt === null || PLACEHOLDER_DESCRIPTION_VALUES.has(vt);
        const mPlaceholder = mt === null || PLACEHOLDER_DESCRIPTION_VALUES.has(mt);
        if (vPlaceholder && mPlaceholder) continue;
      }
      if (vt === mt) continue;
      vanillaDisplay = vt ?? "—";
      modDisplay = mt ?? "—";
    }

    if ([vanillaDisplay, modDisplay, deltaDisplay].some(hasTemplate)) continue;
    if (seen.has(dedupKey)) continue;
    seen.add(dedupKey);
    rows.push({
      canonical: outCanonical,
      label,
      vanillaDisplay,
      modDisplay,
      deltaDisplay,
      priority: spec.priority,
      dedupKey,
      order: idx,
    });
  }

  rows.sort((a, b) => a.priority - b.priority || a.order - b.order);
  return rows.map(({ canonical, label, vanillaDisplay, modDisplay, deltaDisplay, priority }) => ({
    canonical,
    label,
    vanillaDisplay,
    modDisplay,
    deltaDisplay,
    priority,
  }));
}

function isModDiff(section: DetailSection, datasetId?: string): boolean {
  if (section.kind !== "dataset_diff") return false;
  if (datasetId === "eldenring") return false;
  if (section.data?.dataset_id === "eldenring") return false;
  return section.availability === "available" || section.availability === "partial";
}

export function hasPublicDiffContent(section: DetailSection, datasetId?: string): boolean {
  return isModDiff(section, datasetId) && extractPublicDiffRows(section).length > 0;
}

export function publicDiffCoverage(section: DetailSection, datasetId: string): string | null {
  const data = section.data;
  if (!isModDiff(section, datasetId) || !Array.isArray(data?.diff_items) || data.diff_items.length) return null;
  if (data.status === "partial" && data.coverage_kind === "text_checked") {
    return t("目前只对照了文本，数值和机制是否有变化尚未核实。", "Only the text has been compared. Changes to stats and mechanics are unconfirmed.");
  }
  if (data.status !== "modified") return null;
  switch (data.coverage_kind) {
    case "description":
      return t("词条说明与原版不同，尚无可对照的数值。", "The description differs from the base game. No stat comparison is available.");
    case "description_and_parameters":
      return t("说明和参数均有改动，尚无逐项数值对照。", "The description and parameters changed. Individual stat changes are unavailable.");
    case "mechanic":
      return t("机制规则与原版不同，尚无可对照的数值。", "The mechanic differs from the base game. No stat comparison is available.");
    case "parameters":
      return t("参数与原版不同，尚无逐项数值对照。", "The parameters changed. Individual stat changes are unavailable.");
    default:
      return null;
  }
}

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function createRowNode(row: PublicDiffRow): HTMLTableRowElement {
  const tr = el("tr");
  tr.dataset.diffField = row.canonical;
  tr.append(
    el("td", "diff-col-field", row.label),
    el("td", "diff-col-val", row.vanillaDisplay),
    el("td", "diff-col-val", row.modDisplay),
    el("td", "diff-col-delta", row.deltaDisplay),
  );
  return tr;
}

function isLongTextDiffRow(row: PublicDiffRow): boolean {
  if (row.canonical === "description") return true;
  const maxLen = Math.max(row.vanillaDisplay.length, row.modDisplay.length);
  return maxLen >= 60 || row.vanillaDisplay.includes("\n") || row.modDisplay.includes("\n");
}

function createLongTextDiffBlock(row: PublicDiffRow, modLabel: string, openByDefault: boolean): HTMLDetailsElement {
  const details = el("details", "diff-long-text");
  details.dataset.diffField = row.canonical;
  details.open = openByDefault;
  const summary = el("summary", "diff-long-text__summary");
  summary.append(
    el("span", "diff-long-text__title", row.label),
    el("span", "detail-tag", row.deltaDisplay),
  );
  details.append(summary);

  const grid = el("div", "diff-long-text__grid");
  const vanillaCol = el("div", "diff-long-text__col");
  vanillaCol.append(
    el("h4", "diff-long-text__heading", t("游戏原版", "Base Game")),
    el("p", "diff-long-text__body", row.vanillaDisplay),
  );
  const modCol = el("div", "diff-long-text__col diff-long-text__col--mod");
  modCol.append(
    el("h4", "diff-long-text__heading", modLabel),
    el("p", "diff-long-text__body", row.modDisplay),
  );
  grid.append(vanillaCol, modCol);
  details.append(grid);
  return details;
}

function pluralizeChangesEn(count: number): string {
  return count === 1 ? "1 change" : `${count} changes`;
}

function moreChangesLabel(count: number): string {
  if (isEn()) return count === 1 ? "Show 1 more change" : `Show ${count} more changes`;
  return `展开其余 ${count} 项属性`;
}

export function renderPublicDatasetDiffSection(section: DetailSection): HTMLElement {
  const data = section.data;
  const rows = extractPublicDiffRows(section);
  const isVanillaSide = typeof data?.dataset_id === "string" && data.dataset_id === "eldenring";
  const modDatasetId = isVanillaSide
    ? (typeof data?.paired_dataset_id === "string" && data.paired_dataset_id ? data.paired_dataset_id : "convergence")
    : (typeof data?.dataset_id === "string" && data.dataset_id ? data.dataset_id : "convergence");
  const modLabel = datasetDisplayLabel(modDatasetId);
  const title = isVanillaSide
    ? (isEn() ? `Diff vs. ${modLabel} · ${pluralizeChangesEn(rows.length)}` : `与 ${modLabel} 差异对照 · ${rows.length} 项改动`)
    : (isEn() ? `Diff vs. Base Game · ${pluralizeChangesEn(rows.length)}` : `与原版差异对照 · ${rows.length} 项改动`);

  const shell = el("section", "detail-section");
  shell.dataset.sectionKind = "dataset_diff";
  shell.append(el("h2", undefined, title));
  if (!rows.length) return shell;

  const tableRows = rows.filter((row) => !isLongTextDiffRow(row));
  const longTextRows = rows.filter((row) => isLongTextDiffRow(row));

  if (tableRows.length > 0) {
    const tableWrap = el("div", "dataset-diff-table-wrap");
    const table = el("table", "dataset-diff-table");
    const thead = el("thead");
    const headRow = el("tr");
    for (const heading of isEn() ? ["Field", "Base Game", modLabel, "Delta"] : ["字段", "游戏原版", modLabel, "变化"]) {
      headRow.append(el("th", undefined, heading));
    }
    thead.append(headRow);
    const tbody = el("tbody");
    const initialRows = tableRows.slice(0, TOP_VISIBLE_ROWS);
    const extraRows = tableRows.slice(TOP_VISIBLE_ROWS);
    for (const row of initialRows) tbody.append(createRowNode(row));
    table.append(thead, tbody);
    tableWrap.append(table);
    shell.append(tableWrap);

    if (extraRows.length > 0) {
      let expanded = false;
      const toggle = el("button", "button button--quiet dataset-diff-more", moreChangesLabel(extraRows.length));
      toggle.type = "button";
      toggle.setAttribute("aria-expanded", "false");
      const extraNodes: HTMLTableRowElement[] = [];
      toggle.onclick = () => {
        expanded = !expanded;
        toggle.setAttribute("aria-expanded", String(expanded));
        if (expanded) {
          if (!extraNodes.length) {
            for (const row of extraRows) extraNodes.push(createRowNode(row));
          }
          for (const tr of extraNodes) tbody.append(tr);
          toggle.textContent = isEn() ? "Show fewer changes" : "收起更多属性";
        } else {
          for (const tr of extraNodes) tr.remove();
          toggle.textContent = moreChangesLabel(extraRows.length);
        }
      };
      shell.append(toggle);
    }
  }

  if (longTextRows.length > 0) {
    const longWrap = el("div", "diff-long-text-list");
    for (const row of longTextRows) {
      longWrap.append(createLongTextDiffBlock(row, modLabel, tableRows.length === 0));
    }
    shell.append(longWrap);
  }

  return shell;
}

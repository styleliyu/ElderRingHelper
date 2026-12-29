import type { DetailSection } from "../api/types";
import { element as el } from "../dom";
import { matrixFields } from "../api/weapon-matrix";
import { DAMAGE_TYPES } from "./entry-summary";
import { playerName, playerText } from "../search/player-display";
import { AFFINITIES, datasetDisplayLabel, isEn, MECHANIC_LABELS_EN, MECHANIC_LABELS_ZH, t } from "../i18n";
import "./diff-view.css";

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
  sentinelMinusOne?: boolean;
}

// The raw parameter suffixes differ from the normalized stat names.
const ATTRIBUTE_PARAMS = [
  ["Strength", "strength"], ["Agility", "dexterity"], ["Magic", "intelligence"],
  ["Faith", "faith"], ["Luck", "arcane"],
] as const;
// Attack/defense suffix, guard prefix and shared display key, in field priority order.
const DAMAGE_PARAMS = [
  ["Physics", "phys", "physical"], ["Magic", "mag", "magic"], ["Fire", "fire", "fire"],
  ["Thunder", "thun", "lightning"], ["Dark", "dark", "holy"],
] as const;
const SCALING_CANONICAL_FIELDS: Record<string, string> = Object.fromEntries(
  ATTRIBUTE_PARAMS.map(([suffix, key]) => ["correct" + suffix, "scaling." + key]),
);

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

const AFFINITY_LABELS = AFFINITIES.map(([, zh, en]) => [zh, en] as const);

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

function field(
  canonical: string, zh: string, en: string, priority: number, kind: DiffFieldMeta["kind"] = "number",
): DiffFieldMeta {
  return { canonical, zh, en, priority, kind };
}

function costField(canonical: string, zh: string, en: string, priority: number): DiffFieldMeta {
  return { ...field(canonical, zh, en, priority), sentinelMinusOne: true };
}

const FIELD_SPECS: readonly DiffFieldMeta[] = [
  // Requirements
  ...ATTRIBUTE_PARAMS.map(([suffix, key], i) => field("proper" + suffix,
    MECHANIC_LABELS_ZH[key] + "需求", MECHANIC_LABELS_EN[key] + " Req", 10 + i)),
  field("requirementIntellect", "智力需求", "Intelligence Req", 12),
  field("requirementFaith", "信仰需求", "Faith Req", 13),
  field("requirementLuck", "感应需求", "Arcane Req", 14),
  // Attack
  ...DAMAGE_PARAMS.map(([suffix, , key], i) => field("attackBase" + suffix,
    "基础" + MECHANIC_LABELS_ZH[key] + "攻击", "Base " + MECHANIC_LABELS_EN[key] + " Attack", 20 + i)),
  field("attackBaseStamina", "基础精力削减", "Stamina Damage", 25),
  field("saWeaponDamage", "武器削韧", "Weapon Poise Damage", 26),
  // Scaling (raw correct* is 0..250 percentage; normalized scaling.* is decimal coefficient)
  ...ATTRIBUTE_PARAMS.flatMap(([suffix, key], i) => {
    const zh = MECHANIC_LABELS_ZH[key] + "补正系数", en = MECHANIC_LABELS_EN[key] + " Scaling";
    return [
      field("correct" + suffix, zh, en, 30 + i, "scaling_percent"),
      field("scaling." + key, zh, en, 30 + i, "scaling_coeff"),
    ];
  }),
  // Weight & Costs
  field("weight", "重量", "Weight", 40),
  costField("mp", "专注值消耗", "FP Cost", 41),
  costField("consumeMP", "专注值消耗", "FP Cost", 41),
  costField("stamina", "精力消耗", "Stamina Cost", 42),
  costField("consumeHP", "生命值消耗", "HP Cost", 43),
  costField("slotLength", "记忆格数", "Memory Slots", 44),
  costField("useMagicPoint_L2", "主战技专注消耗", "Skill FP Cost (L2)", 45),
  costField("useMagicPoint_L1", "轻战技专注消耗", "Skill FP Cost (L1)", 46),
  costField("useMagicPoint_R1", "衍生轻击专注消耗", "Skill Follow-up FP (R1)", 47),
  costField("useMagicPoint_R2", "衍生重击专注消耗", "Skill Follow-up FP (R2)", 48),
  // Resolved Skill & Passive
  field("default_skill", "默认战技", "Default Skill", 55, "skill_name"),
  field("passive_effect", "被动特效", "Passive Effect", 56, "passive_text"),
  field("effects", "附带效果", "Effects", 57, "effects_value"),
  // Status Buildup
  ...matrixFields.status_buildup.map((key, i) => {
    const zh = key === "death_blight" ? "骤死" : MECHANIC_LABELS_ZH[key];
    const en = key === "bleed" ? "Blood Loss" : MECHANIC_LABELS_EN[key];
    return field("status." + key, zh + "累积", en + " Buildup", 65 + i);
  }),
  // Defense & Guard
  field("poise", "强韧度", "Poise", 75),
  field("staminaGuardDef", "防御强度", "Guard Boost", 76),
  ...DAMAGE_PARAMS.map(([, prefix, key], i) => field(prefix + "GuardCutRate",
    MECHANIC_LABELS_ZH[key] + "防御减伤率", MECHANIC_LABELS_EN[key] + " Guard Negation", 77 + i, "percent")),
  ...DAMAGE_TYPES.map((key, i) => field("negation." + key,
    MECHANIC_LABELS_ZH[key] + "减伤率", MECHANIC_LABELS_EN[key] + " Negation", 82 + i, "percent")),
  ...DAMAGE_PARAMS.map(([suffix, , key], i) => field("defense" + suffix,
    "基础" + MECHANIC_LABELS_ZH[key] + "防御", "Base " + MECHANIC_LABELS_EN[key] + " Defense", 90 + i)),
  field("guardBaseRepel", "防御弹刀等级", "Guard Repel", 95),
  // Secondary Properties
  field("isEnhance", "可附魔", "Buffable / Enchantable", 100, "bool"),
  field("gemMountType", "战灰装配", "Ash of War Compatibility", 101, "gem_mount"),
  field("disableGemAttr", "可赋予质变", "Infusion Allowed", 102, "bool_inverted"),
  field("defaultWepAttr", "默认赋予质变", "Default Affinity", 103, "affinity_id"),
  field("configurableWepAttrs", "可赋予质变组合", "Configurable Affinities", 104, "text"),
  field("canMountWepTypes", "可装备武器类别", "Compatible Weapon Classes", 105, "text"),
  field("guardCutCancelRate", "破防穿透率", "Shield Pierce Rate", 106, "percent"),
  field("wepRegainHp", "攻击回复生命", "HP Restored on Hit", 107),
  field("stealthAtkRate", "潜行处决倍率", "Critical / Stealth Rate", 108),
  field("isNormalAttackType", "普通物理属性", "Standard Physical Type", 110, "bool"),
  field("isSlashAttackType", "斩击物理属性", "Slash Physical Type", 111, "bool"),
  field("isBlowAttackType", "打击物理属性", "Strike Physical Type", 112, "bool"),
  field("isThrustAttackType", "突刺物理属性", "Pierce Physical Type", 113, "bool"),
  field("maxNum", "持有上限", "Max Held", 115),
  field("maxRepositoryNum", "木箱上限", "Max Stored", 116),
  field("isRemoveItem_forGameClear", "进入新周目移除", "Removed on NG+", 117, "bool"),
  field("isSpecialSwordArt", "专用战技", "Unique Skill", 118, "bool"),
  field("isGrayoutLeftHand", "左手禁用限制", "Disabled in Left Hand", 119, "bool"),
  field("isGrayoutRightHand", "右手禁用限制", "Disabled in Right Hand", 120, "bool"),
  field("isGrayoutBothHand", "双持禁用限制", "Disabled Two-Handed", 121, "bool"),
  // Class stats
  field("soulLv", "初始等级", "Starting Level", 122),
  field("baseVit", "初始生命力", "Base Vigor", 123),
  field("baseWil", "初始集中力", "Base Mind", 124),
  field("baseEnd", "初始耐力", "Base Endurance", 125),
  field("baseStr", "初始力气", "Base Strength", 126),
  field("baseDex", "初始灵巧", "Base Dexterity", 127),
  field("baseMag", "初始智力", "Base Intelligence", 128),
  field("baseFai", "初始信仰", "Base Faith", 129),
  field("baseLuc", "初始感应", "Base Arcane", 130),
  field("arrowNum", "初始箭矢数量", "Starting Arrows", 131),
  field("subArrowNum", "初始副箭矢数量", "Starting Secondary Arrows", 132),
  // Text & acquisition
  field("name_zh", "中文名称", "Chinese Name", 135, "text"),
  field("name_en", "英文名称", "English Name", 136, "text"),
  field("description", "说明文本", "Description", 137, "text"),
  field("acquisitions", "获取途径", "Acquisition", 138, "acquisition_summary"),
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
    if (col === "guardBaseRepel" && prefix !== "EquipParamWeapon") return null;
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

function rawFlag(value: unknown, inverted: boolean): boolean | null {
  const num = typeof value === "boolean" ? Number(value) : asNumber(value);
  if (num !== 0 && num !== 1) return null;
  return inverted ? num === 0 : num === 1;
}

function skillName(value: unknown): string | null {
  const name = typeof value === "string" ? playerName(value) : "";
  return name && asNumber(name) === null ? name : null;
}

export function extractPublicDiffRows(section: DetailSection): PublicDiffRow[] {
  const data = section.data;
  if (section.kind !== "dataset_diff" || !["available", "partial"].includes(section.availability)
    || !data || !Array.isArray(data.diff_items) || data.status === "added" || data.status === "removed"
    || (data.dataset_id !== "eldenring" && data.paired_dataset_id != null && data.paired_dataset_id !== "eldenring")) return [];
  const rows: (PublicDiffRow & { dedupKey: string; order: number })[] = [];
  const seen = new Map<string, string>();
  const conflicts = new Set<string>();

  for (let idx = 0; idx < data.diff_items.length; idx++) {
    const raw = data.diff_items[idx];
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
    const item = raw as Record<string, unknown>;
    const rawField = typeof item.field === "string" ? item.field : "";
    const spec = resolveSpec(rawField);
    if (!spec || hasTemplate(item.delta)) continue;

    const label = isEn() ? spec.en : spec.zh;
    const vRaw = item.vanilla_value;
    const mRaw = item.mod_value;
    if (spec.kind !== "passive_text" && (hasTemplate(vRaw) || hasTemplate(mRaw))) continue;

    let vanillaDisplay = "—";
    let modDisplay = "—";
    let deltaDisplay = t("变更", "Changed");
    const outCanonical = SCALING_CANONICAL_FIELDS[spec.canonical] ?? spec.canonical;
    let dedupKey = outCanonical;

    if (spec.kind === "number" || spec.kind === "percent" || spec.kind === "scaling_percent" || spec.kind === "scaling_coeff") {
      if (item.unit != null && item.unit !== "" &&
        !(item.unit === "%" && (spec.kind === "percent" || spec.kind === "scaling_percent"))) continue;
      if (spec.canonical === "guardBaseRepel" &&
        ![vRaw, mRaw].every(n => typeof n === "number" && Number.isSafeInteger(n) && n >= 0)) continue;
      let vNum = asNumber(vRaw);
      let mNum = asNumber(mRaw);
      if ((vRaw != null && vNum === null) || (mRaw != null && mNum === null)) continue;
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
      const unit = spec.kind === "percent" ? "%" : "";
      vanillaDisplay = vNum === null ? "—" : `${vNum}${unit}`;
      modDisplay = mNum === null ? "—" : `${mNum}${unit}`;
      if (vNum === null || mNum === null) {
        deltaDisplay = "—";
      } else {
        const diff = Number((mNum - vNum).toFixed(4));
        if (!Number.isFinite(diff) || !diff) continue;
        deltaDisplay = `${diff > 0 ? "+" : ""}${diff}${unit ? t(" 个百分点", " pp") : ""}`;
      }
    } else if (spec.kind === "bool" || spec.kind === "bool_inverted") {
      const inv = spec.kind === "bool_inverted";
      const projected = rawField === spec.canonical && [vRaw, mRaw].every(v => v === "是" || v === "否");
      const vb = projected ? vRaw === "是" : rawFlag(vRaw, inv);
      const mb = projected ? mRaw === "是" : rawFlag(mRaw, inv);
      if (vb === null || mb === null || vb === mb) continue;
      vanillaDisplay = vb ? t("是", "Yes") : t("否", "No");
      modDisplay = mb ? t("是", "Yes") : t("否", "No");
      deltaDisplay = mb ? t("启用", "Enabled") : t("关闭", "Disabled");
    } else if (spec.kind === "gem_mount" || spec.kind === "affinity_id") {
      const labels = spec.kind === "gem_mount" ? GEM_MOUNT_LABELS : AFFINITY_LABELS;
      const vn = asNumber(vRaw);
      const mn = asNumber(mRaw);
      if (vn !== null && mn !== null) {
        const vl = labels[vn];
        const ml = labels[mn];
        if (!vl || !ml || vl[0] === ml[0]) continue;
        vanillaDisplay = isEn() ? vl[1] : vl[0];
        modDisplay = isEn() ? ml[1] : ml[0];
      } else if (rawField === spec.canonical && typeof vRaw === "string" && typeof mRaw === "string") {
        const allowed = Object.values(labels).map(([zh]) => zh);
        if (vRaw === mRaw || !allowed.includes(vRaw) || !allowed.includes(mRaw)) continue;
        vanillaDisplay = vRaw;
        modDisplay = mRaw;
      } else continue;
      deltaDisplay = t("变更", "Changed");
    } else if (spec.kind === "effects_value") {
      const vt = formatEffectsValue(vRaw);
      const mt = formatEffectsValue(mRaw);
      if ((!vt && vRaw != null) || (!mt && mRaw != null)) continue;
      if (vt === mt) continue;
      vanillaDisplay = vt ?? "—";
      modDisplay = mt ?? "—";
      deltaDisplay = !vt ? t("新增", "Added") : !mt ? t("移除", "Removed") : t("变更", "Changed");
      dedupKey = `effects:${vt ?? ""}|${mt ?? ""}`;
    } else if (spec.kind === "passive_text") {
      const vt = cleanPassiveText(vRaw);
      const mt = cleanPassiveText(mRaw);
      const empty = (v: unknown) => v == null || v === -1 || v === "-1";
      if ((!vt && !empty(vRaw)) || (!mt && !empty(mRaw))) continue;
      if (vt === mt) continue;
      vanillaDisplay = vt ?? "—";
      modDisplay = mt ?? "—";
      deltaDisplay = !vt ? t("新增说明", "Added") : !mt ? t("移除说明", "Removed") : t("变更", "Changed");
      dedupKey = `passive_effect:${vt ?? ""}|${mt ?? ""}`;
    } else if (spec.kind === "skill_name") {
      const vt = skillName(vRaw);
      const mt = skillName(mRaw);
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
      if (vt === mt || (!vt && vRaw != null) || (!mt && mRaw != null)) continue;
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
      if ((!vt && vRaw != null) || (!mt && mRaw != null)) continue;
      if (spec.canonical === "name_zh" || spec.canonical === "name_en") {
        if ((vt && !playerName(vt)) || (mt && !playerName(mt))) continue;
        deltaDisplay = vt && mt ? t("名称不同", "Different names") : "—";
      }
      if (vt === mt) continue;
      const description = spec.canonical === "description";
      vanillaDisplay = vt && !(description && PLACEHOLDER_DESCRIPTION_VALUES.has(vt)) ? vt : "—";
      modDisplay = mt && !(description && PLACEHOLDER_DESCRIPTION_VALUES.has(mt)) ? mt : "—";
      if (vanillaDisplay === modDisplay) continue;
    }

    if ([vanillaDisplay, modDisplay, deltaDisplay].some(value => hasTemplate(value) || !playerText(value))) continue;
    // Raw and normalized aliases can refer to the same stat. Neither wins a conflict.
    const values = JSON.stringify([vanillaDisplay, modDisplay]);
    if (seen.has(dedupKey)) {
      if (seen.get(dedupKey) !== values) conflicts.add(dedupKey);
      continue;
    }
    seen.set(dedupKey, values);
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
  return rows.filter(row => !conflicts.has(row.dedupKey)).map(({ canonical, label, vanillaDisplay, modDisplay, deltaDisplay, priority }) => ({
    canonical,
    label,
    vanillaDisplay,
    modDisplay,
    deltaDisplay,
    priority,
  }));
}

export function isModDiff(section: DetailSection, datasetId?: string): boolean {
  if (section.kind !== "dataset_diff") return false;
  if (datasetId === "eldenring") return false;
  if (section.data?.dataset_id === "eldenring") return false;
  if (datasetId && section.data?.dataset_id !== datasetId) return false;
  return section.availability === "available" || section.availability === "partial";
}

/** A citation in the current Mod article does not establish an automatic pairing. */
export function citedBaseEntry(section: DetailSection | undefined, datasetId: string): string | undefined {
  if (!section || !isModDiff(section, datasetId)) return;
  const data = section.data;
  if (data?.paired_dataset_id !== "eldenring" ||
    (data.status !== "modified" && data.status !== "unchanged" && data.status !== "partial")) return;
  const id = data.paired_entity_id;
  return typeof id === "string" && /^er:[a-z_]+:\d+$/.test(id) ? id : undefined;
}

export function hasPublicDiffContent(section: DetailSection, datasetId?: string): boolean {
  return isModDiff(section, datasetId) && extractPublicDiffRows(section).length > 0;
}

export function publicDiffCoverage(section: DetailSection, datasetId: string): string | null {
  const data = section.data;
  if (!isModDiff(section, datasetId) || !Array.isArray(data?.diff_items)) return null;
  if (data.diff_items.length && (data.coverage_kind !== "parameters" || extractPublicDiffRows(section).length)) return null;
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

const KINDS = {
  skill: ["战技", "Skill"], requirement: ["能力需求", "Requirements"],
  attack: ["攻击", "Attack"], scaling: ["能力补正", "Scaling"],
  defense: ["防御", "Defense"], cost: ["消耗", "Costs"],
  passive: ["被动与异常", "Effects"], equipment: ["战灰与附魔", "Ashes & enchantment"],
  description: ["说明", "Description"], name: ["名称", "Name"], other: ["其他", "Other"],
} as const;
type Kind = keyof typeof KINDS;

function changeKind({ canonical: key }: PublicDiffRow): Kind {
  if (key === "default_skill" || key === "isSpecialSwordArt") return "skill";
  if (key.startsWith("proper") || key.startsWith("requirement") || key.startsWith("base")) return "requirement";
  if (key.startsWith("scaling.")) return "scaling";
  if (key.startsWith("attackBase") || key.endsWith("AttackType") ||
    ["saWeaponDamage", "stealthAtkRate", "guardCutCancelRate"].includes(key)) return "attack";
  if (key.startsWith("negation.") || key.startsWith("defense") || key.endsWith("GuardCutRate") ||
    ["poise", "staminaGuardDef", "guardBaseRepel"].includes(key)) return "defense";
  if (SPEC_MAP.get(key)?.sentinelMinusOne) return "cost";
  if (key.startsWith("status.") || ["passive_effect", "effects", "wepRegainHp"].includes(key)) return "passive";
  if (["isEnhance", "gemMountType", "disableGemAttr", "defaultWepAttr", "configurableWepAttrs",
    "canMountWepTypes"].includes(key)) return "equipment";
  if (key.startsWith("name_")) return "name";
  if (key === "description") return "description";
  return "other";
}

function createRowNode(row: PublicDiffRow): HTMLTableRowElement {
  const tr = el("tr");
  tr.dataset.diffField = row.canonical;
  if (row.canonical === "passive_effect" || row.canonical === "effects") {
    if (row.vanillaDisplay === "—") tr.classList.add("diff-view__mod-only");
    if (row.modDisplay === "—") tr.classList.add("diff-view__base-only");
  }
  tr.append(
    el("td", "diff-col-field", row.label),
    el("td", "diff-col-val diff-col-base", row.vanillaDisplay),
    el("td", "diff-col-val diff-col-mod", row.modDisplay),
    el("td", "diff-col-delta", row.deltaDisplay),
  );
  return tr;
}

function isLongTextDiffRow(row: PublicDiffRow): boolean {
  if (row.canonical === "description") return true;
  const maxLen = Math.max(row.vanillaDisplay.length, row.modDisplay.length);
  return maxLen >= 60 || row.vanillaDisplay.includes("\n") || row.modDisplay.includes("\n");
}

function changedText(value: string, opposite: string): HTMLElement {
  const text = el("p", "diff-long-text__body");
  const lines = value.split("\n");
  const other = new Set(opposite.split("\n"));
  const hasSharedText = lines.some(line => line.trim() && other.has(line));
  lines.forEach((line, i) => {
    if (i) text.append("\n");
    text.append(hasSharedText && line.trim() && !other.has(line) ? el("mark", undefined, line) : line);
  });
  return text;
}

function createLongTextDiffBlock(row: PublicDiffRow, modLabel: string, openByDefault: boolean): HTMLDetailsElement {
  const details = el("details", "diff-long-text");
  details.dataset.diffField = row.canonical;
  details.open = openByDefault;
  const summary = el("summary", "diff-long-text__summary");
  summary.append(el("span", "diff-long-text__title", row.label));
  if (row.deltaDisplay !== t("变更", "Changed")) summary.append(el("span", "detail-tag", row.deltaDisplay));
  if (row.canonical === "description" && row.vanillaDisplay !== "—"
    && row.modDisplay.startsWith(row.vanillaDisplay + "\n")) {
    const extra = row.modDisplay.slice(row.vanillaDisplay.length).trim();
    if (extra && !extra.includes("\n") && extra.length <= 50) {
      summary.append(el("span", "diff-view__addition", t("新增说明 · ", "Added line · ") + extra));
    }
  }
  details.append(summary);

  const grid = el("div", "diff-long-text__grid");
  const vanillaCol = el("div", "diff-long-text__col");
  vanillaCol.append(
    el("h4", "diff-long-text__heading", t("游戏原版", "Base Game")),
    changedText(row.vanillaDisplay, row.modDisplay),
  );
  const modCol = el("div", "diff-long-text__col diff-long-text__col--mod");
  modCol.append(
    el("h4", "diff-long-text__heading", modLabel),
    changedText(row.modDisplay, row.vanillaDisplay),
  );
  if (row.vanillaDisplay !== "—") grid.append(vanillaCol);
  if (row.modDisplay !== "—") grid.append(modCol);
  details.append(grid);
  return details;
}

const scopes = new WeakMap<HTMLElement, (kind: string) => void>();

export function selectDiffKind(root: ParentNode, kind: string | null | undefined): void {
  if (!kind) return;
  const views = root.querySelectorAll<HTMLElement>(".diff-view");
  if (views.length === 1) scopes.get(views.item(0))?.(kind);
}

function comparisonTable(rows: PublicDiffRow[], modLabel: string, collapse: boolean) {
  const wrap = el("div", "dataset-diff-table-wrap");
  const table = el("table", "dataset-diff-table");
  const thead = el("thead");
  const header = el("tr");
  for (const heading of isEn() ? ["Field", "Base Game", modLabel, "Delta"] : ["项目", "游戏原版", modLabel, "变化"]) {
    const th = el("th", undefined, heading);
    th.scope = "col";
    header.append(th);
  }
  thead.append(header);
  const tbody = el("tbody");
  const limit = collapse ? TOP_VISIBLE_ROWS : rows.length;
  for (const row of rows.slice(0, limit)) tbody.append(createRowNode(row));
  table.append(thead, tbody);
  const order = el("small", "diff-view__order muted", t("原版", "Base Game") + " → " + modLabel);
  order.setAttribute("aria-hidden", "true");
  wrap.append(order, table);

  if (rows.length > limit) {
    const extra = rows.slice(limit).map(createRowNode);
    const more = t(`另有 ${extra.length} 项改动`, "Show more changes");
    const toggle = el("button", "text-link dataset-diff-more", more);
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", "false");
    toggle.onclick = () => {
      const open = toggle.getAttribute("aria-expanded") !== "true";
      toggle.setAttribute("aria-expanded", String(open));
      if (open) tbody.append(...extra);
      else for (const node of extra) node.remove();
      toggle.textContent = open ? t("收起", "Show fewer changes") : more;
    };
    wrap.append(toggle);
  }
  return wrap;
}

export function renderPublicDatasetDiffSection(section: DetailSection): HTMLElement {
  const data = section.data;
  const rows = extractPublicDiffRows(section);
  const isVanillaSide = typeof data?.dataset_id === "string" && data.dataset_id === "eldenring";
  const modDatasetId = isVanillaSide ? data?.paired_dataset_id : data?.dataset_id;
  const modLabel = modDatasetId === "convergence" || modDatasetId === "the-hollow-throne"
    ? datasetDisplayLabel(modDatasetId) : "Mod";
  const title = isVanillaSide
    ? t(`与 ${modLabel} 差异对照`, `Diff vs. ${modLabel}`)
    : t("与原版差异对照", "Diff vs. Base Game");

  const shell = el("section", "detail-section");
  shell.dataset.sectionKind = "dataset_diff";
  shell.append(el("h2", undefined, title));
  if (!rows.length) return shell;

  const view = el("div", "diff-view");
  const toolbar = el("div", "diff-view__tools");
  const results = el("div", "diff-view__results");
  const groups = new Map<Kind, PublicDiffRow[]>();
  const priority = (row: PublicDiffRow) => {
    if (row.canonical === "default_skill" || row.canonical === "isSpecialSwordArt") return 0;
    if (row.canonical === "passive_effect" || row.canonical === "effects") return 1;
    return row.priority;
  };
  rows.sort((a, b) => priority(a) - priority(b));
  for (const row of rows) {
    const kind = changeKind(row);
    const group = groups.get(kind) ?? [];
    group.push(row);
    groups.set(kind, group);
  }
  const filter = el("select", "diff-view__filter");
  filter.setAttribute("aria-label", t("筛选改动", "Filter changes"));
  filter.hidden = groups.size < 2 || rows.length <= TOP_VISIBLE_ROWS;
  filter.append(new Option(`${t("全部改动", "All changes")} · ${rows.length}`, "all"));
  for (const [kind, group] of groups) {
    const [zh, en] = KINDS[kind];
    const label = kind === "requirement" && group.every(row => row.canonical.startsWith("base"))
      ? t("初始属性", "Starting stats") : t(zh, en);
    filter.append(new Option(`${label} · ${group.length}`, kind));
  }
  const note = el("small", "muted", t("按词条记录对照，不随强化或质变调整。", "Recorded values, independent of upgrades and affinity."));
  function show(kind: string) {
    const selected = groups.get(kind as Kind);
    filter.value = selected ? kind : "all";
    if (selected && groups.size > 1) filter.hidden = false;
    const visible = selected ?? rows;
    note.hidden = !visible.some(row => row.canonical.startsWith("scaling.") || row.canonical.startsWith("attackBase"));
    const short = visible.filter(row => !isLongTextDiffRow(row));
    const long = visible.filter(isLongTextDiffRow);
    results.replaceChildren();
    if (short.length) results.append(comparisonTable(short, modLabel, !selected));
    if (long.length) {
      const descriptions = el("div", "diff-long-text-list");
      for (const row of long) descriptions.append(createLongTextDiffBlock(row, modLabel, !short.length));
      results.append(descriptions);
    }
  }
  filter.onchange = () => show(filter.value);
  scopes.set(view, show);
  toolbar.append(filter, note);
  view.append(toolbar, results);
  shell.append(view);
  show("all");
  return shell;
}

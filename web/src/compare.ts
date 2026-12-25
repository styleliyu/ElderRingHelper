import type { ApiClient } from "./api/client";
import type {
  DetailSection,
  DetailStat,
  EnemyStat,
  EntryDetailResponse,
  SkillData,
  WeaponDetailData,
} from "./api/types";
import type { CatalogResponse } from "./search/catalog";
import { entryThumbnail } from "./components/entry-image";
import { createStatePanel } from "./components/state-panel";
import { MECHANIC_LABELS, statContext } from "./entry-detail/registry";
import {
  datasetDisplayLabel,
  displayEntryNames,
  ENEMY_PHASE_LABELS_EN,
  ENTITY_TYPE_LABELS_EN,
  getLocale,
  isEn,
  localizeAffinity,
  MECHANIC_LABELS_EN,
  SKILL_CLASSIFICATION_LABELS_EN,
  t,
} from "./i18n";
import { entryHash } from "./router";

export type CompareGroup = "weapon" | "armor" | "talisman" | "spell" | "skill" | "enemy";

export interface CompareSlot {
  dataset: string;
  id: string;
  label?: string;
  type?: string;
}

export interface ComparisonEntry {
  id: string;
  label: string;
  dataset?: string;
  type?: string;
}

export interface CompareDatasetChoice {
  id: string;
  label: string;
  label_en?: string;
  available: boolean;
}

export interface MountComparisonOptions {
  slots: [CompareSlot | null, CompareSlot | null];
  defaultDataset: string;
  datasets?: CompareDatasetChoice[];
  onSlotsChange?: (slots: [CompareSlot | null, CompareSlot | null]) => void;
}

type MetricPolarity = "higher" | "lower" | "neutral";

const DEFAULT_DATASETS: CompareDatasetChoice[] = [
  { id: "eldenring", label: "游戏原版", label_en: "Base Game", available: true },
  { id: "convergence", label: "法魂 Mod", label_en: "Convergence Mod", available: true },
  { id: "the-hollow-throne", label: "重回巅峰 Mod", label_en: "The Hollow Throne Mod", available: true },
];

const GROUP_TYPES: Record<CompareGroup, readonly string[]> = {
  weapon: ["weapon", "shield", "ammo"],
  armor: ["armor"],
  talisman: ["talisman"],
  spell: ["sorcery", "incantation", "spell"],
  skill: ["skill", "ash_of_war"],
  enemy: ["boss", "creature"],
};

const GROUP_LABELS: Record<CompareGroup, readonly [string, string]> = {
  weapon: ["武器与盾牌", "Weapons & Shields"],
  armor: ["防具", "Armor"],
  talisman: ["护符", "Talismans"],
  spell: ["法术（魔法／祷告）", "Spells (Sorceries & Incantations)"],
  skill: ["战技与战灰", "Skills & Ashes of War"],
  enemy: ["生物与首领", "Creatures & Bosses"],
};

const TYPE_LABELS_ZH: Record<string, string> = {
  weapon: "武器",
  shield: "盾牌",
  ammo: "弹药",
  armor: "防具",
  talisman: "护符",
  sorcery: "魔法",
  incantation: "祷告",
  spell: "法术",
  skill: "战技",
  ash_of_war: "战灰",
  boss: "首领",
  creature: "生物",
};

const AFFINITY_CANONICAL_EN: Record<string, string> = {
  standard: "standard",
  普通: "standard",
  heavy: "heavy",
  厚重: "heavy",
  keen: "keen",
  锋利: "keen",
  quality: "quality",
  优质: "quality",
  fire: "fire",
  火焰: "fire",
  flame_art: "flame_art",
  焰术: "flame_art",
  lightning: "lightning",
  雷电: "lightning",
  sacred: "sacred",
  神圣: "sacred",
  magic: "magic",
  魔力: "magic",
  cold: "cold",
  寒冷: "cold",
  poison: "poison",
  毒: "poison",
  blood: "blood",
  血: "blood",
  occult: "occult",
  神秘: "occult",
};

const ENEMY_PHASE_ZH: Record<string, string> = {
  boss_phase_1: "一阶段",
  boss_phase_2: "二阶段",
  beast_clergyman: "野兽祭司",
  black_blade: "黑剑玛利喀斯",
  blade_of_miquella: "一阶段 · 米凯拉的锋刃",
  goddess_of_rot: "二阶段 · 腐败女神",
  first_elden_lord_phase_1: "一阶段 · 葛孚雷",
  hoarah_loux: "二阶段 · 荷莱·露",
  first_elden_lord_phase_2: "黄金幻影 · 葛孚雷",
};

export function compareGroupForType(type: string | null | undefined): CompareGroup | null {
  if (!type) return null;
  const norm = type.trim().toLowerCase();
  for (const [group, types] of Object.entries(GROUP_TYPES) as [CompareGroup, readonly string[]][]) {
    if (types.includes(norm)) return group;
  }
  return null;
}

export function isComparableType(type: string | null | undefined): boolean {
  return compareGroupForType(type) !== null;
}

export function compareGroupLabel(group: CompareGroup): string {
  const pair = GROUP_LABELS[group];
  return isEn() ? pair[1] : pair[0];
}

export function normalizeDatasetParam(value: string | null | undefined, fallback = "eldenring"): string {
  const raw = (value ?? "").trim().toLowerCase();
  if (!raw || raw === "vanilla" || raw === "base") return "eldenring";
  if (/^[a-z][a-z0-9-]{0,47}$/.test(raw)) return raw;
  return fallback;
}

export function compareHash(entries: (ComparisonEntry | CompareSlot | null)[], defaultDataset = "eldenring"): string {
  const clean = entries.filter((item): item is ComparisonEntry | CompareSlot => Boolean(item && item.id?.trim()));
  if (!clean.length) return "#/compare";
  const params = new URLSearchParams();
  const [left, right] = clean;
  if (left) {
    params.set("l_ds", left.dataset || defaultDataset);
    params.set("l", left.id);
  }
  if (right) {
    params.set("r_ds", right.dataset || defaultDataset);
    params.set("r", right.id);
  }
  return `#/compare?${params.toString()}`;
}

export function compareSlotsHash(slots: [CompareSlot | null, CompareSlot | null]): string {
  const params = new URLSearchParams();
  if (slots[0]) {
    params.set("l_ds", slots[0].dataset);
    params.set("l", slots[0].id);
  }
  if (slots[1]) {
    params.set("r_ds", slots[1].dataset);
    params.set("r", slots[1].id);
  }
  const suffix = params.toString();
  return suffix ? `#/compare?${suffix}` : "#/compare";
}

export function parseCompareSlots(
  query: URLSearchParams,
  defaultDataset: string,
): [CompareSlot | null, CompareSlot | null] {
  const lId = query.get("l")?.trim() || "";
  const rId = query.get("r")?.trim() || "";
  if (lId || rId) {
    const lDs = normalizeDatasetParam(query.get("l_ds"), defaultDataset);
    const rDs = normalizeDatasetParam(query.get("r_ds"), defaultDataset);
    return [
      lId ? { dataset: lDs, id: lId } : null,
      rId ? { dataset: rDs, id: rId } : null,
    ];
  }
  // Backward-compatible legacy ?id=A&id=B protocol
  const ids = query.getAll("id").map((v) => v.trim()).filter(Boolean);
  return [
    ids[0] ? { dataset: defaultDataset, id: ids[0] } : null,
    ids[1] ? { dataset: defaultDataset, id: ids[1] } : null,
  ];
}

function canonicalAffinity(value: string | null | undefined): string {
  if (!value) return "standard";
  const key = value.replace(/^affinity:/, "").trim();
  return AFFINITY_CANONICAL_EN[key] ?? key;
}

export function matchedContext(left: DetailStat, right: DetailStat, context: string): boolean {
  const within = (stat: DetailStat): boolean =>
    !stat.context || stat.context === "shared" || stat.context === context;
  const sameLevel = (left.upgrade_level ?? 0) === (right.upgrade_level ?? 0);
  const sameAff = canonicalAffinity(left.affinity) === canonicalAffinity(right.affinity);
  return Boolean(sameLevel && sameAff && within(left) && within(right));
}

function node<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function statValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function mechLabel(key: string): string {
  const k = key.toLowerCase();
  if (isEn()) return MECHANIC_LABELS_EN[k] ?? MECHANIC_LABELS[k] ?? key;
  return MECHANIC_LABELS[k] ?? key;
}

function typeDisplayLabel(type: string | null | undefined): string {
  if (!type) return "";
  if (isEn()) return ENTITY_TYPE_LABELS_EN[type] ?? type;
  return TYPE_LABELS_ZH[type] ?? type;
}

function datasetEntryHref(datasetId: string, entityId: string): string {
  const basePath = typeof window !== "undefined" ? window.location.pathname : "";
  const params = new URLSearchParams();
  if (datasetId !== "eldenring") params.set("dataset", datasetId);
  if (getLocale() === "en") params.set("lang", "en");
  const search = params.size ? `?${params.toString()}` : "";
  return `${basePath}${search}${entryHash(entityId)}`;
}

function clientForDataset(api: ApiClient, datasetId: string): ApiClient {
  if (api.datasetId === datasetId || typeof api.forDataset !== "function") return api;
  return api.forDataset(datasetId);
}

function sectionByKind(response: EntryDetailResponse, kind: string): DetailSection | undefined {
  return response.sections.find((sec) => sec.kind === kind);
}

function weaponData(response: EntryDetailResponse): WeaponDetailData | null {
  const value = sectionByKind(response, "weapon")?.data as WeaponDetailData | undefined;
  return value && Array.isArray(value.stats) ? value : null;
}

function firstStat(response: EntryDetailResponse, kind: string): DetailStat | undefined {
  const stats = sectionByKind(response, kind)?.data?.stats;
  return Array.isArray(stats) && stats.length > 0 ? (stats[0] as DetailStat) : undefined;
}

function enemyStats(response: EntryDetailResponse): EnemyStat[] {
  const stats = sectionByKind(response, "enemy")?.data?.stats;
  return Array.isArray(stats) ? (stats as EnemyStat[]) : [];
}

function enemyPhaseLabel(stat: EnemyStat, idx: number): string {
  if (stat.phase) {
    if (isEn()) return ENEMY_PHASE_LABELS_EN[stat.phase] ?? stat.phase;
    return ENEMY_PHASE_ZH[stat.phase] ?? stat.phase;
  }
  const region = stat.regions?.[0];
  return region
    ? (isEn() ? `Variant ${idx + 1} (${region})` : `形态 ${idx + 1}（${region}）`)
    : (isEn() ? `Variant ${idx + 1}` : `形态 ${idx + 1}`);
}

interface NumericRowSpec {
  label: string;
  left: unknown;
  right: unknown;
  polarity: MetricPolarity;
  unit?: string;
  floor?: boolean;
}

interface TextRowSpec {
  label: string;
  left: string;
  right: string;
}

function formatNum(value: number | null, unit = ""): string {
  if (value === null) return t("暂无数据", "N/A");
  return `${Number(value.toFixed(3))}${unit}`;
}

function formatDiff(diff: number | null, unit = ""): string {
  if (diff === null) return t("暂无数据", "N/A");
  const rounded = Number(diff.toFixed(3));
  if (rounded === 0) return `0${unit}`;
  return `${rounded > 0 ? "+" : ""}${rounded}${unit}`;
}

function diffCssClass(diff: number | null, polarity: MetricPolarity): string {
  if (diff === null) return "cell-missing";
  const rounded = Number(diff.toFixed(3));
  if (rounded === 0 || polarity === "neutral") return "diff-neutral";
  if (polarity === "lower") {
    return rounded < 0 ? "diff-positive" : "diff-negative";
  }
  return rounded > 0 ? "diff-positive" : "diff-negative";
}

function createComparisonTable(
  captionText: string,
  columnHeaders: [string, string],
  rows: NumericRowSpec[],
  showDiff: boolean,
  textRows: TextRowSpec[] = [],
): HTMLTableElement {
  const table = node("table", "comparison-table");
  table.append(node("caption", undefined, captionText));
  const thead = table.createTHead();
  const header = node("tr");
  for (const label of [t("指标", "Stat"), ...columnHeaders, ...(showDiff ? [t("右 − 左", "Right − Left")] : [])]) {
    const th = node("th", undefined, label);
    th.scope = "col";
    header.append(th);
  }
  thead.append(header);
  const body = table.createTBody();

  for (const spec of rows) {
    const numeric = (val: unknown): number | null => {
      const amount = statValue(val);
      return spec.floor && amount !== null ? Math.floor(amount) : amount;
    };
    const a = numeric(spec.left);
    const b = numeric(spec.right);
    const unit = spec.unit ?? "";
    const tr = body.insertRow();
    const th = node("th", undefined, spec.label);
    th.scope = "row";
    tr.append(th);

    for (const val of [a, b]) {
      const td = node("td", undefined, formatNum(val, unit));
      if (val === null) td.className = "cell-missing";
      else if (val === 0) td.className = "cell-zero";
      tr.append(td);
    }

    if (showDiff) {
      const diff = a === null || b === null ? null : b - a;
      const td = node("td", diffCssClass(diff, spec.polarity), formatDiff(diff, unit));
      tr.append(td);
    }
  }

  for (const trow of textRows) {
    const tr = body.insertRow();
    const th = node("th", undefined, trow.label);
    th.scope = "row";
    tr.append(th);
    const tdL = node("td", trow.left ? "cell-text" : "cell-missing", trow.left || t("暂无数据", "N/A"));
    const tdR = node("td", trow.right ? "cell-text" : "cell-missing", trow.right || t("暂无数据", "N/A"));
    tr.append(tdL, tdR);
    if (showDiff) {
      const same = trow.left && trow.right && trow.left === trow.right;
      const tdD = node("td", "diff-neutral", !trow.left || !trow.right ? "—" : same ? t("一致", "Same") : t("不同", "Differs"));
      tr.append(tdD);
    }
  }

  return table;
}

function collectMapRows(
  stats: [DetailStat, DetailStat],
  field: keyof DetailStat,
  suffix: string,
  polarity: MetricPolarity,
  options: { unit?: string; floor?: boolean; skipAllZero?: boolean } = {},
): NumericRowSpec[] {
  const left = (stats[0][field] ?? null) as Record<string, unknown> | null;
  const right = (stats[1][field] ?? null) as Record<string, unknown> | null;
  const order = [
    "physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy",
    "strength", "dexterity", "intelligence", "faith", "arcane",
    "bleed", "frost", "poison", "scarlet_rot", "sleep", "madness", "death_blight",
  ];
  const keySet = new Set([...Object.keys(left ?? {}), ...Object.keys(right ?? {})]);
  const keys = [...keySet].sort((a, b) => {
    const ia = order.indexOf(a.toLowerCase());
    const ib = order.indexOf(b.toLowerCase());
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  });

  const rows: NumericRowSpec[] = [];
  for (const key of keys) {
    if (!MECHANIC_LABELS[key.toLowerCase()]) continue;
    const a = stats[0].not_applicable_fields?.includes(`${String(field)}.${key}`) ? undefined : left?.[key];
    const b = stats[1].not_applicable_fields?.includes(`${String(field)}.${key}`) ? undefined : right?.[key];
    const av = statValue(a);
    const bv = statValue(b);
    if (av === null && bv === null) continue;
    rows.push({
      label: `${mechLabel(key)}${suffix}`,
      left: a,
      right: b,
      polarity,
      unit: options.unit,
      floor: options.floor,
    });
  }
  if (options.skipAllZero && rows.every((r) => (statValue(r.left) ?? 0) === 0 && (statValue(r.right) ?? 0) === 0)) {
    return [];
  }
  return rows;
}

function renderDescriptionCompare(
  host: HTMLElement,
  names: [string, string],
  descs: [string, string],
): void {
  if (!descs[0] && !descs[1]) return;
  const wrap = node("section", "compare-text-panel");
  wrap.append(node("h3", undefined, t("效果与说明对照", "Description & Effect Comparison")));
  const grid = node("div", "compare-text-grid");
  for (let i = 0; i < 2; i++) {
    const col = node("article", "compare-text-col");
    col.append(
      node("h4", undefined, names[i]!),
      node("p", descs[i] ? "detail-description" : "muted", descs[i] || t("暂无说明文本。", "No description text.")),
    );
    grid.append(col);
  }
  wrap.append(grid);
  host.append(wrap);
}

function defaultSkillText(response: EntryDetailResponse): string {
  const sec = sectionByKind(response, "skill");
  const data = sec?.data as SkillData | undefined;
  const slot = data?.active_slot;
  const active = slot?.active_skill ?? data?.records?.[0];
  if (!active) return "";
  const name = displayEntryNames(active.name_zh, active.name_en).primary;
  if (!slot) return name;
  const repTag = slot.is_replaceable ? t("可替换战灰", "Ash Compatible") : t("不可替换", "Fixed");
  return `${name}（${repTag}）`;
}

function renderWeaponComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
  stats: [DetailStat | undefined, DetailStat | undefined],
  aligned: boolean,
  crossDataset: boolean,
): void {
  const a = stats[0] ?? {};
  const b = stats[1] ?? {};
  const showDiff = Boolean(stats[0] && stats[1] && (aligned || crossDataset));
  if (!aligned && stats[0] && stats[1]) {
    const notice = node(
      "p",
      "search-notice comparison-notice",
      crossDataset
        ? t("当前左右强化等级或质变不同，差值列按当前所选配置计算。", "Left and right upgrade levels or affinities differ; delta reflects the currently selected configs.")
        : t("当前数值的适用条件未对齐，仅展示各自数据。", "Selected stat conditions are not aligned; showing each weapon separately."),
    );
    host.append(notice);
  }
  const rows: NumericRowSpec[] = [
    { label: t("重量", "Weight"), left: a.weight, right: b.weight, polarity: "lower" },
    ...collectMapRows([a, b], "requirements", t("需求", " Req"), "lower"),
    ...collectMapRows([a, b], "attack_power", t("基础攻击", " Attack"), "higher", { floor: true }),
    ...collectMapRows([a, b], "scaling_coefficients", t("补正系数", " Scaling"), "higher"),
    ...collectMapRows([a, b], "guard_absorption", t("防御减伤", " Guard"), "higher", { unit: "%" }),
    ...(statValue(a.guard_boost) !== null || statValue(b.guard_boost) !== null
      ? [{ label: t("防御强度", "Guard Boost"), left: a.guard_boost, right: b.guard_boost, polarity: "higher" as const, floor: true }]
      : []),
    ...collectMapRows([a, b], "status_buildup", t("异常累积", " Buildup"), "higher"),
  ];
  const textRows: TextRowSpec[] = [];
  const skL = defaultSkillText(responses[0]);
  const skR = defaultSkillText(responses[1]);
  if (skL || skR) {
    textRows.push({ label: t("默认战技", "Default Skill"), left: skL, right: skR });
  }
  host.append(createComparisonTable(t("武器与盾牌数值对比", "Weapon & Shield Stats"), names, rows, showDiff, textRows));
}

function renderArmorComparison(
  host: HTMLElement,
  names: [string, string],
  stats: [DetailStat | undefined, DetailStat | undefined],
): void {
  const a = stats[0] ?? {};
  const b = stats[1] ?? {};
  const showDiff = Boolean(stats[0] && stats[1]);
  const rows: NumericRowSpec[] = [
    { label: t("重量", "Weight"), left: a.weight, right: b.weight, polarity: "lower" },
    { label: t("强韧度", "Poise"), left: a.poise, right: b.poise, polarity: "higher" },
    ...collectMapRows([a, b], "damage_negation", t("减伤率", " Negation"), "higher", { unit: "%" }),
    ...collectMapRows([a, b], "resistances", t("抗性", " Resistance"), "higher"),
    ...collectMapRows([a, b], "defense", t("防御力", " Defense"), "higher", { skipAllZero: true }),
  ];
  host.append(createComparisonTable(t("防具数值对比", "Armor Stats"), names, rows, showDiff));
}

function renderTalismanComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
): void {
  const a = firstStat(responses[0], "equipment") ?? {};
  const b = firstStat(responses[1], "equipment") ?? {};
  const rows: NumericRowSpec[] = [
    { label: t("重量", "Weight"), left: a.weight, right: b.weight, polarity: "lower" },
  ];
  host.append(createComparisonTable(t("护符基础属性", "Talisman Stats"), names, rows, Boolean(a.weight != null && b.weight != null)));
  renderDescriptionCompare(host, names, [
    responses[0].entry.description ?? "",
    responses[1].entry.description ?? "",
  ]);
}

function renderSpellComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
): void {
  const a = firstStat(responses[0], "spell") ?? {};
  const b = firstStat(responses[1], "spell") ?? {};
  const showDiff = Boolean(firstStat(responses[0], "spell") && firstStat(responses[1], "spell"));
  const rows: NumericRowSpec[] = [
    { label: t("专注消耗", "FP Cost"), left: a.fp_cost, right: b.fp_cost, polarity: "lower" },
    ...(statValue(a.stamina_cost) !== null || statValue(b.stamina_cost) !== null
      ? [{ label: t("精力消耗", "Stamina Cost"), left: a.stamina_cost, right: b.stamina_cost, polarity: "lower" as const }]
      : []),
    ...collectMapRows([a, b], "requirements", t("需求", " Req"), "lower"),
  ];
  const textRows: TextRowSpec[] = [
    {
      label: t("法术类别", "Spell Type"),
      left: typeDisplayLabel(responses[0].entry.detail_kind),
      right: typeDisplayLabel(responses[1].entry.detail_kind),
    },
  ];
  host.append(createComparisonTable(t("法术消耗与需求", "Spell Costs & Requirements"), names, rows, showDiff, textRows));
  renderDescriptionCompare(host, names, [
    responses[0].entry.description ?? "",
    responses[1].entry.description ?? "",
  ]);
}

function renderSkillComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
): void {
  const skillRecord = (resp: EntryDetailResponse) => {
    const data = sectionByKind(resp, "skill")?.data as SkillData | undefined;
    return data?.records?.[0] ?? data?.active_slot?.active_skill ?? null;
  };
  const sL = skillRecord(responses[0]);
  const sR = skillRecord(responses[1]);
  const clsLabel = (cls: string | undefined): string => {
    if (!cls) return "";
    const zh: Record<string, string> = { dedicated: "专属战技", shared: "通用战技", unresolved: "待确认" };
    return isEn() ? (SKILL_CLASSIFICATION_LABELS_EN[cls] ?? cls) : (zh[cls] ?? cls);
  };
  const refSummary = (rec: ReturnType<typeof skillRecord>): string => {
    const refs = rec?.reference_values ?? [];
    if (!refs.length) return "";
    return refs.slice(0, 3).map((r) => [
      r.action_label,
      r.fp_cost_display ? `FP ${r.fp_cost_display}` : "",
      r.stance_damage_display ? `${t("削韧", "Stance")} ${r.stance_damage_display}` : "",
      r.attack_display ? `${t("倍率", "MV")} ${r.attack_display}` : "",
    ].filter(Boolean).join(" · ")).join("\n");
  };
  const textRows: TextRowSpec[] = [
    { label: t("类型", "Type"), left: typeDisplayLabel(responses[0].entry.detail_kind), right: typeDisplayLabel(responses[1].entry.detail_kind) },
    ...(sL?.classification || sR?.classification
      ? [{ label: t("战技分类", "Classification"), left: clsLabel(sL?.classification), right: clsLabel(sR?.classification) }]
      : []),
    ...(refSummary(sL) || refSummary(sR)
      ? [{ label: t("参考战斗数值", "Reference Combat Values"), left: refSummary(sL), right: refSummary(sR) }]
      : []),
  ];
  host.append(createComparisonTable(t("战技与战灰对比", "Skill & Ash of War Comparison"), names, [], false, textRows));
  renderDescriptionCompare(host, names, [
    sL?.description || responses[0].entry.description || "",
    sR?.description || responses[1].entry.description || "",
  ]);
}

function renderEnemyComparison(
  host: HTMLElement,
  names: [string, string],
  selected: [EnemyStat | undefined, EnemyStat | undefined],
): void {
  const a = selected[0];
  const b = selected[1];
  const showDiff = Boolean(a && b);
  const rows: NumericRowSpec[] = [
    { label: t("基础血量", "Base HP"), left: a?.hp, right: b?.hp, polarity: "neutral", floor: true },
    { label: t("基础架势", "Base Stance"), left: a?.stance, right: b?.stance, polarity: "neutral" },
  ];
  const dmgKeys = ["physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy"];
  for (const key of dmgKeys) {
    const av = a?.damage_negation?.[key];
    const bv = b?.damage_negation?.[key];
    if (statValue(av) !== null || statValue(bv) !== null) {
      rows.push({
        label: `${mechLabel(key)}${t("减伤率", " Negation")}`,
        left: av,
        right: bv,
        polarity: "neutral",
        unit: "%",
      });
    }
  }
  const resKeys = ["poison", "scarlet_rot", "bleed", "frost", "sleep", "madness", "death_blight"];
  const textRows: TextRowSpec[] = [];
  for (const key of resKeys) {
    const ra = a?.resistances?.[key];
    const rb = b?.resistances?.[key];
    if (!ra && !rb) continue;
    if (ra?.state === "known" && rb?.state === "known") {
      rows.push({
        label: `${mechLabel(key)}${t("抗性阈值", " Resistance")}`,
        left: ra.threshold,
        right: rb.threshold,
        polarity: "neutral",
      });
    } else {
      const fmtRes = (r: EnemyStat["resistances"][string] | undefined): string => {
        if (!r) return "";
        if (r.state === "immune") return t("免疫", "Immune");
        if (r.state === "known" && r.threshold != null) return String(Number(r.threshold.toFixed(1)));
        return t("待确认", "Unknown");
      };
      textRows.push({
        label: `${mechLabel(key)}${t("抗性", " Resistance")}`,
        left: fmtRes(ra),
        right: fmtRes(rb),
      });
    }
  }
  host.append(createComparisonTable(t("生物与首领基础数值", "Creature & Boss Base Stats"), names, rows, showDiff, textRows));
}

export function mountComparison(
  host: HTMLElement,
  api: ApiClient,
  input: string[] | MountComparisonOptions,
): () => void {
  const isLegacyCall = Array.isArray(input);
  const defaultDataset = isLegacyCall ? (api.datasetId ?? "eldenring") : input.defaultDataset;
  const datasetChoices = (!isLegacyCall && input.datasets?.length ? input.datasets : DEFAULT_DATASETS)
    .filter((d) => d.available);

  let slots: [CompareSlot | null, CompareSlot | null] = isLegacyCall
    ? [
      input[0]?.trim() ? { dataset: defaultDataset, id: input[0].trim() } : null,
      input[1]?.trim() ? { dataset: defaultDataset, id: input[1].trim() } : null,
    ]
    : [input.slots[0] ? { ...input.slots[0] } : null, input.slots[1] ? { ...input.slots[1] } : null];

  const onSlotsChange = isLegacyCall ? undefined : input.onSlotsChange;

  let disposed = false;
  let loadController: AbortController | null = null;
  const searchControllers: [AbortController | null, AbortController | null] = [null, null];
  const searchTimers: [ReturnType<typeof setTimeout> | null, ReturnType<typeof setTimeout> | null] = [null, null];
  const cancelDebounce = (side: 0 | 1): void => {
    const timer = searchTimers[side];
    if (timer !== null) clearTimeout(timer);
    searchTimers[side] = null;
  };
  const cancelPicker = (side: 0 | 1): void => {
    cancelDebounce(side);
    searchControllers[side]?.abort();
    searchControllers[side] = null;
  };

  // Weapon & enemy per-session control states
  let selectedContext: "pve" | "pvp" = "pve";
  let leftUpgrade = "";
  let rightUpgrade = "";
  let leftAffinity = "";
  let rightAffinity = "";
  let leftEnemyPhase = 0;
  let rightEnemyPhase = 0;
  let loadedResponses: [EntryDetailResponse | null, EntryDetailResponse | null] = [null, null];
  let activeCompareGroup: CompareGroup | null = null;

  host.replaceChildren();
  const workbench = node("div", "compare-workbench");
  const slotBar = node("div", "compare-workbench-slots");
  const quickBar = node("div", "compare-quick-actions");
  const controls = node("div", "comparison-controls");
  const results = node("section", "compare-results");
  results.setAttribute("aria-live", "polite");

  if (!isLegacyCall) {
    workbench.append(slotBar, quickBar);
  }
  workbench.append(controls, results);
  host.append(workbench);

  const notifySlotsChanged = (): void => {
    onSlotsChange?.([slots[0] ? { ...slots[0] } : null, slots[1] ? { ...slots[1] } : null]);
  };

  const resetSideConfig = (side: 0 | 1): void => {
    loadedResponses[side] = null;
    if (side === 0) {
      leftUpgrade = "";
      leftAffinity = "";
      leftEnemyPhase = 0;
    } else {
      rightUpgrade = "";
      rightAffinity = "";
      rightEnemyPhase = 0;
    }
  };

  const otherSideGroup = (side: 0 | 1): CompareGroup | null => {
    const other = side === 0 ? 1 : 0;
    const otherResp = loadedResponses[other];
    if (otherResp) return compareGroupForType(otherResp.entry.detail_kind || otherResp.entry.entity_type);
    if (slots[other]?.type) return compareGroupForType(slots[other]?.type);
    return null;
  };

  const renderSlotPickers = (): void => {
    if (isLegacyCall) return;
    cancelPicker(0);
    cancelPicker(1);
    slotBar.replaceChildren();
    quickBar.replaceChildren();

    const sideDatasets: [string, string] = [
      slots[0]?.dataset ?? defaultDataset,
      slots[1]?.dataset ?? (slots[0]?.dataset === "eldenring" ? "convergence" : "eldenring"),
    ];

    for (const side of [0, 1] as const) {
      const slot = slots[side];
      const card = node("section", "compare-slot-card");
      card.dataset.compareSide = side === 0 ? "left" : "right";
      const header = node("div", "compare-slot-card__header");
      header.append(node("span", "compare-slot-card__badge", side === 0 ? t("左侧词条", "Left Entry") : t("右侧词条", "Right Entry")));

      const dsSelect = node("select", "compare-slot-card__dataset");
      dsSelect.setAttribute("aria-label", side === 0 ? t("左侧资料库", "Left dataset") : t("右侧资料库", "Right dataset"));
      let currentDs = sideDatasets[side];
      if (!datasetChoices.some((c) => c.id === currentDs)) currentDs = datasetChoices[0]?.id ?? "eldenring";
      for (const choice of datasetChoices) {
        const opt = node("option", undefined, datasetDisplayLabel(choice.id, choice.label, choice.label_en));
        opt.value = choice.id;
        opt.selected = choice.id === currentDs;
        dsSelect.append(opt);
      }
      header.append(dsSelect);
      card.append(header);

      const selectedBox = node("div", "compare-slot-card__selected");
      const loaded = loadedResponses[side];
      if (slot) {
        const nameText = loaded
          ? displayEntryNames(loaded.entry.name_zh, loaded.entry.name_en).primary
          : (slot.label || slot.id);
        const typeText = loaded
          ? typeDisplayLabel(loaded.entry.detail_kind || loaded.entry.entity_type)
          : typeDisplayLabel(slot.type);
        const thumb = loaded ? entryThumbnail(loaded.image, nameText, "compact") : null;
        if (thumb) selectedBox.append(thumb);
        const meta = node("div", "compare-slot-card__meta");
        const link = node("a", "compare-slot-card__title", nameText);
        link.href = datasetEntryHref(slot.dataset, slot.id);
        meta.append(link);
        const subParts = [datasetDisplayLabel(slot.dataset), typeText].filter(Boolean);
        if (subParts.length) meta.append(node("span", "muted", subParts.join(" · ")));
        selectedBox.append(meta);
        const clearBtn = node("button", "button button--quiet compare-slot-clear", t("清空", "Clear"));
        clearBtn.type = "button";
        clearBtn.onclick = () => {
          slots[side] = null;
          loadedResponses[side] = null;
          resetSideConfig(side);
          notifySlotsChanged();
          renderSlotPickers();
          void loadComparison();
        };
        selectedBox.append(clearBtn);
      } else {
        selectedBox.append(node("p", "muted", t("尚未选择词条，请在下方搜索添加。", "No entry selected; search below to pick one.")));
      }
      card.append(selectedBox);

      // Inline live search picker
      const picker = node("div", "compare-picker");
      const constrained = otherSideGroup(side);
      const inputEl = node("input", "compare-picker__input");
      inputEl.type = "search";
      inputEl.placeholder = constrained
        ? (isEn() ? `Search ${compareGroupLabel(constrained)}…` : `搜索${compareGroupLabel(constrained)}以选择…`)
        : t("输入名称搜索武器、防具、护符、法术、战技或首领…", "Search weapon, armor, talisman, spell, skill, or boss…");
      inputEl.setAttribute("aria-label", side === 0 ? t("搜索左侧词条", "Search left entry") : t("搜索右侧词条", "Search right entry"));
      const dropdown = node("ul", "compare-picker__results");
      dropdown.hidden = true;
      picker.append(inputEl, dropdown);
      card.append(picker);

      const runSearch = async (): Promise<void> => {
        cancelPicker(side);
        if (disposed || !slotBar.contains(inputEl) || !dsSelect.value) return;
        const ctrl = new AbortController();
        searchControllers[side] = ctrl;
        const targetDs = dsSelect.value;
        const queryStr = inputEl.value.trim();
        const groupFilter = otherSideGroup(side);
        const allowedTypes = groupFilter
          ? [...GROUP_TYPES[groupFilter]]
          : ["weapon", "shield", "ammo", "armor", "talisman", "sorcery", "incantation", "skill", "ash_of_war", "boss", "creature"];

        dropdown.hidden = false;
        dropdown.replaceChildren(node("li", "compare-picker__status muted", t("搜索中…", "Searching…")));

        try {
          const targetApi = clientForDataset(api, targetDs);
          let candidates: { id: string; name: string; name_en?: string | null; type: string; disambig?: string | null }[] = [];
          if (queryStr && typeof targetApi.search === "function") {
            const resp = await targetApi.search(
              { query: queryStr, entity_types: allowedTypes, limit: 12, include_facets: false },
              ctrl.signal,
            );
            const seen = new Set<string>();
            for (const g of resp.groups ?? []) {
              for (const r of g.results ?? []) {
                const eid = r.article_entity_id || r.entity_id;
                if (seen.has(eid) || !isComparableType(r.entity_type)) continue;
                seen.add(eid);
                candidates.push({
                  id: eid,
                  name: r.article_name || r.display_name,
                  name_en: r.name_en,
                  type: r.entity_type,
                  disambig: isEn() ? (r.disambiguation_hint_en ?? r.disambiguation_hint) : r.disambiguation_hint,
                });
              }
            }
          } else if (typeof targetApi.catalog === "function") {
            const resp = await targetApi.catalog<CatalogResponse>(
              { query: queryStr, types: allowedTypes, scope: "all", offset: 0, limit: 12 },
              ctrl.signal,
            );
            candidates = (resp.items ?? [])
              .filter((item) => isComparableType(item.type))
              .map((item) => ({
                id: item.id,
                name: item.name,
                name_en: item.name_en,
                type: item.type,
                disambig: isEn() ? (item.disambiguation_hint_en ?? item.disambiguation_hint) : item.disambiguation_hint,
              }));
          }
          if (disposed || ctrl.signal.aborted) return;
          dropdown.replaceChildren();
          if (!candidates.length) {
            dropdown.append(node("li", "compare-picker__status muted", t("未找到可对比的同类型词条。", "No comparable entries found.")));
            return;
          }
          for (const cand of candidates.slice(0, 10)) {
            const li = node("li");
            const btn = node("button", "compare-picker__option");
            btn.type = "button";
            const names = displayEntryNames(cand.name, cand.name_en);
            btn.append(node("span", "compare-picker__name", names.primary));
            const metaText = [typeDisplayLabel(cand.type), cand.disambig].filter(Boolean).join(" · ");
            if (metaText) btn.append(node("span", "compare-picker__meta muted", metaText));
            btn.onclick = () => {
              slots[side] = { dataset: targetDs, id: cand.id, label: names.primary, type: cand.type };
              resetSideConfig(side);
              inputEl.value = "";
              dropdown.hidden = true;
              notifySlotsChanged();
              renderSlotPickers();
              void loadComparison();
            };
            li.append(btn);
            dropdown.append(li);
          }
        } catch {
          if (disposed || ctrl.signal.aborted) return;
          dropdown.replaceChildren(node("li", "compare-picker__status muted", t("候选检索失败，请重试。", "Search failed; try again.")));
        }
      };

      inputEl.addEventListener("input", () => {
        cancelPicker(side);
        dropdown.hidden = true;
        dropdown.replaceChildren();
        searchTimers[side] = setTimeout(() => { void runSearch(); }, 220);
      });
      inputEl.addEventListener("focus", () => {
        if (dropdown.childElementCount) dropdown.hidden = false;
        else if (searchTimers[side] === null) void runSearch();
      });
      inputEl.addEventListener("keydown", event => {
        if (event.key === "Escape" && !event.isComposing && (!dropdown.hidden || searchTimers[side] !== null)) {
          event.preventDefault();
        }
      });
      dsSelect.addEventListener("change", () => {
        const wasOpen = !dropdown.hidden;
        cancelPicker(side);
        dropdown.hidden = true;
        dropdown.replaceChildren();
        sideDatasets[side] = dsSelect.value;
        if (slot && slot.dataset !== dsSelect.value) {
          slots[side] = { id: slot.id, dataset: dsSelect.value };
          resetSideConfig(side);
          notifySlotsChanged();
          renderSlotPickers();
          void loadComparison();
        } else if (wasOpen) {
          void runSearch();
        }
      });

      slotBar.append(card);
    }

    // Quick actions row: swap sides + one-click cross-dataset same-entry comparison
    if (slots[0] || slots[1]) {
      if (slots[0] && slots[1]) {
        const swapBtn = node("button", "button button--quiet", t("⇄ 左右互换", "⇄ Swap Sides"));
        swapBtn.type = "button";
        swapBtn.onclick = () => {
          slots = [slots[1], slots[0]];
          loadedResponses = [loadedResponses[1], loadedResponses[0]];
          [leftUpgrade, rightUpgrade] = [rightUpgrade, leftUpgrade];
          [leftAffinity, rightAffinity] = [rightAffinity, leftAffinity];
          [leftEnemyPhase, rightEnemyPhase] = [rightEnemyPhase, leftEnemyPhase];
          notifySlotsChanged();
          renderSlotPickers();
          void loadComparison();
        };
        quickBar.append(swapBtn);
      }
      const anchorSlot = slots[0] ?? slots[1];
      const emptySide: 0 | 1 = slots[0] ? 1 : 0;
      if (anchorSlot) {
        for (const ds of datasetChoices) {
          if (ds.id === anchorSlot.dataset) continue;
          if (slots[emptySide]?.dataset === ds.id && slots[emptySide]?.id === anchorSlot.id) continue;
          const dsName = datasetDisplayLabel(ds.id, ds.label, ds.label_en);
          const quickBtn = node(
            "button",
            "button button--quiet",
            isEn() ? `Compare vs. ${dsName}` : `与 ${dsName} 同名词条对比`,
          );
          quickBtn.type = "button";
          quickBtn.onclick = () => {
            slots[emptySide] = { dataset: ds.id, id: anchorSlot.id };
            resetSideConfig(emptySide);
            notifySlotsChanged();
            renderSlotPickers();
            void loadComparison();
          };
          quickBar.append(quickBtn);
        }
      }
    }
  };

  const renderControls = (
    group: CompareGroup | null,
    leftResp: EntryDetailResponse | null,
    rightResp: EntryDetailResponse | null,
  ): void => {
    controls.replaceChildren();
    controls.hidden = true;
    if (!group || !leftResp || !rightResp) return;

    if (group === "weapon") {
      controls.hidden = false;
      const makeField = (label: string, controlName: string): HTMLSelectElement => {
        const field = node("label", "field", label);
        const sel = node("select");
        sel.dataset.compareControl = controlName;
        field.append(sel);
        controls.append(field);
        return sel;
      };

      const ctxSelect = makeField(t("适用场景", "Context"), "context");
      for (const [id, text] of [["pve", "PvE"], ["pvp", "PvP"]] as const) {
        const opt = node("option", undefined, text);
        opt.value = id;
        opt.selected = id === selectedContext;
        ctxSelect.append(opt);
      }
      ctxSelect.addEventListener("change", () => {
        selectedContext = ctxSelect.value === "pvp" ? "pvp" : "pve";
        void loadComparison();
      });

      const lw = weaponData(leftResp);
      const rw = weaponData(rightResp);
      const lLevels = lw?.available_upgrade_levels ?? [];
      const rLevels = rw?.available_upgrade_levels ?? [];
      const sharedLevels = lLevels.filter((v) => rLevels.includes(v));
      const sameMaxLevel = lLevels.length > 0 && lLevels.at(-1) === rLevels.at(-1);

      if (sameMaxLevel && sharedLevels.length > 1) {
        const lvlSelect = makeField(t("强化等级", "Upgrade"), "upgrade");
        lvlSelect.append(new Option(t("基础等级 (+0)", "Base (+0)"), ""));
        for (const v of sharedLevels) {
          const opt = new Option(`+${v}`, String(v));
          opt.selected = String(v) === leftUpgrade;
          lvlSelect.append(opt);
        }
        lvlSelect.addEventListener("change", () => {
          leftUpgrade = rightUpgrade = lvlSelect.value;
          void loadComparison();
        });
      } else {
        if (lLevels.length > 1) {
          const lLvl = makeField(t("左侧强化", "Left Upgrade"), "left-upgrade");
          lLvl.append(new Option(t("基础 (+0)", "Base (+0)"), ""));
          for (const v of lLevels) {
            const opt = new Option(`+${v}`, String(v));
            opt.selected = String(v) === leftUpgrade;
            lLvl.append(opt);
          }
          lLvl.addEventListener("change", () => { leftUpgrade = lLvl.value; void loadComparison(); });
        }
        if (rLevels.length > 1) {
          const rLvl = makeField(t("右侧强化", "Right Upgrade"), "right-upgrade");
          rLvl.append(new Option(t("基础 (+0)", "Base (+0)"), ""));
          for (const v of rLevels) {
            const opt = new Option(`+${v}`, String(v));
            opt.selected = String(v) === rightUpgrade;
            rLvl.append(opt);
          }
          rLvl.addEventListener("change", () => { rightUpgrade = rLvl.value; void loadComparison(); });
        }
      }

      const lAffs = lw?.available_affinities ?? [];
      const rAffs = rw?.available_affinities ?? [];
      if (lAffs.length > 1 || rAffs.length > 1) {
        const sameAffs = lAffs.length > 1 && rAffs.length > 1
          && lAffs.length === rAffs.length
          && lAffs.every((v, i) => canonicalAffinity(v) === canonicalAffinity(rAffs[i]));
        if (sameAffs) {
          const affSel = makeField(t("质变", "Affinity"), "affinity");
          affSel.append(new Option(t("默认质变", "Default"), ""));
          for (const v of lAffs) {
            const opt = new Option(localizeAffinity(v), v);
            opt.selected = v === leftAffinity;
            affSel.append(opt);
          }
          affSel.addEventListener("change", () => {
            leftAffinity = rightAffinity = affSel.value;
            void loadComparison();
          });
        } else {
          if (lAffs.length > 1) {
            const lAff = makeField(t("左侧质变", "Left Affinity"), "left-affinity");
            lAff.append(new Option(t("默认", "Default"), ""));
            for (const v of lAffs) {
              const opt = new Option(localizeAffinity(v), v);
              opt.selected = v === leftAffinity;
              lAff.append(opt);
            }
            lAff.addEventListener("change", () => { leftAffinity = lAff.value; void loadComparison(); });
          }
          if (rAffs.length > 1) {
            const rAff = makeField(t("右侧质变", "Right Affinity"), "right-affinity");
            rAff.append(new Option(t("默认", "Default"), ""));
            for (const v of rAffs) {
              const opt = new Option(localizeAffinity(v), v);
              opt.selected = v === rightAffinity;
              rAff.append(opt);
            }
            rAff.addEventListener("change", () => { rightAffinity = rAff.value; void loadComparison(); });
          }
        }
      }
    } else if (group === "enemy") {
      const lStats = enemyStats(leftResp);
      const rStats = enemyStats(rightResp);
      if (lStats.length > 1 || rStats.length > 1) {
        controls.hidden = false;
        if (lStats.length > 1) {
          const field = node("label", "field", t("左侧阶段／形态", "Left Phase / Variant"));
          const sel = node("select");
          lStats.forEach((st, idx) => {
            const opt = new Option(enemyPhaseLabel(st, idx), String(idx));
            opt.selected = idx === leftEnemyPhase;
            sel.append(opt);
          });
          sel.addEventListener("change", () => { leftEnemyPhase = Number(sel.value) || 0; renderLoadedComparison(); });
          field.append(sel);
          controls.append(field);
        }
        if (rStats.length > 1) {
          const field = node("label", "field", t("右侧阶段／形态", "Right Phase / Variant"));
          const sel = node("select");
          rStats.forEach((st, idx) => {
            const opt = new Option(enemyPhaseLabel(st, idx), String(idx));
            opt.selected = idx === rightEnemyPhase;
            sel.append(opt);
          });
          sel.addEventListener("change", () => { rightEnemyPhase = Number(sel.value) || 0; renderLoadedComparison(); });
          field.append(sel);
          controls.append(field);
        }
      }
    }
  };

  const renderLoadedComparison = (): void => {
    const leftResp = loadedResponses[0];
    const rightResp = loadedResponses[1];
    const leftSlot = slots[0];
    const rightSlot = slots[1];
    results.replaceChildren();

    if (!leftSlot && !rightSlot) {
      renderControls(null, null, null);
      results.append(createStatePanel({
        kind: "empty",
        title: t("选择两件同类型词条开始对比", "Select Two Comparable Entries"),
        message: t(
          "支持武器/盾牌、防具、护符、法术、战技/战灰与生物/首领；可同库对比，也可跨原版、法魂与重回巅峰直接比对。",
          "Compare weapons, shields, armor, talismans, spells, skills, or bosses across Base Game, Convergence, and The Hollow Throne.",
        ),
        action: { label: t("浏览词条库", "Browse Catalog"), href: "#/search" },
      }));
      return;
    }

    if (!leftSlot || !rightSlot) {
      renderControls(null, null, null);
      results.append(createStatePanel({
        kind: "empty",
        title: t("请再选择另一侧词条", "Select a Second Entry to Compare"),
        message: t(
          "在上方另一侧搜索挑选同类型词条，或点击上方快捷按钮一键对比其他资料库的同名词条。",
          "Search for a matching-category entry in the empty column above, or use a quick cross-dataset button.",
        ),
      }));
      return;
    }

    if (!leftResp || !rightResp) return;

    const leftGroup = compareGroupForType(leftResp.entry.detail_kind || leftResp.entry.entity_type);
    const rightGroup = compareGroupForType(rightResp.entry.detail_kind || rightResp.entry.entity_type);
    if (!leftGroup || !rightGroup || leftGroup !== rightGroup) {
      renderControls(null, null, null);
      const lType = leftGroup ? compareGroupLabel(leftGroup) : typeDisplayLabel(leftResp.entry.detail_kind);
      const rType = rightGroup ? compareGroupLabel(rightGroup) : typeDisplayLabel(rightResp.entry.detail_kind);
      results.append(createStatePanel({
        kind: "error",
        title: t("两项不属于同一可比类型", "Incompatible Entry Types"),
        message: isEn()
          ? `Cannot compare ${lType} with ${rType}. Replace one side above with a matching type.`
          : `当前选择了「${lType}」与「${rType}」，不属于同一可比类型。请更换其中一侧词条。`,
      }));
      return;
    }

    activeCompareGroup = leftGroup;
    renderControls(activeCompareGroup, leftResp, rightResp);

    const crossDataset = leftSlot.dataset !== rightSlot.dataset;
    const formatColumnName = (resp: EntryDetailResponse, ds: string): string => {
      const baseName = displayEntryNames(resp.entry.name_zh, resp.entry.name_en).primary || resp.entry.entity_id;
      return crossDataset ? `${baseName}（${datasetDisplayLabel(ds)}）` : baseName;
    };
    const names: [string, string] = [
      formatColumnName(leftResp, leftSlot.dataset),
      formatColumnName(rightResp, rightSlot.dataset),
    ];

    const cards = node("div", "comparison-headings");
    const addHeading = (resp: EntryDetailResponse, slot: CompareSlot, name: string, subtitle?: string): void => {
      const card = node("div");
      const headerRow = node("div", "comparison-heading-row");
      const thumb = entryThumbnail(resp.image, name, "compact");
      if (thumb) headerRow.append(thumb);
      const link = node("a", undefined, name);
      link.href = datasetEntryHref(slot.dataset, resp.entry.entity_id);
      headerRow.append(link);
      card.append(headerRow);
      if (subtitle) card.append(node("p", undefined, subtitle));
      cards.append(card);
    };

    if (leftGroup === "weapon") {
      const lw = weaponData(leftResp);
      const rw = weaponData(rightResp);
      const a = lw?.stats.length === 1 ? lw.stats[0] : lw?.stats[0];
      const b = rw?.stats.length === 1 ? rw.stats[0] : rw?.stats[0];
      const showVer = a?.game_version !== b?.game_version;
      addHeading(leftResp, leftSlot, names[0], a ? statContext(a, showVer) : t("暂无此配置的数值", "No stats for this config"));
      addHeading(rightResp, rightSlot, names[1], b ? statContext(b, showVer) : t("暂无此配置的数值", "No stats for this config"));
      results.append(cards);
      const aligned = Boolean(a && b && matchedContext(a, b, selectedContext));
      renderWeaponComparison(results, [leftResp, rightResp], names, [a, b], aligned, crossDataset);
    } else if (leftGroup === "armor") {
      const a = firstStat(leftResp, "armor");
      const b = firstStat(rightResp, "armor");
      addHeading(leftResp, leftSlot, names[0], datasetDisplayLabel(leftSlot.dataset));
      addHeading(rightResp, rightSlot, names[1], datasetDisplayLabel(rightSlot.dataset));
      results.append(cards);
      renderArmorComparison(results, names, [a, b]);
    } else if (leftGroup === "talisman") {
      addHeading(leftResp, leftSlot, names[0], datasetDisplayLabel(leftSlot.dataset));
      addHeading(rightResp, rightSlot, names[1], datasetDisplayLabel(rightSlot.dataset));
      results.append(cards);
      renderTalismanComparison(results, [leftResp, rightResp], names);
    } else if (leftGroup === "spell") {
      addHeading(leftResp, leftSlot, names[0], `${datasetDisplayLabel(leftSlot.dataset)} · ${typeDisplayLabel(leftResp.entry.detail_kind)}`);
      addHeading(rightResp, rightSlot, names[1], `${datasetDisplayLabel(rightSlot.dataset)} · ${typeDisplayLabel(rightResp.entry.detail_kind)}`);
      results.append(cards);
      renderSpellComparison(results, [leftResp, rightResp], names);
    } else if (leftGroup === "skill") {
      addHeading(leftResp, leftSlot, names[0], `${datasetDisplayLabel(leftSlot.dataset)} · ${typeDisplayLabel(leftResp.entry.detail_kind)}`);
      addHeading(rightResp, rightSlot, names[1], `${datasetDisplayLabel(rightSlot.dataset)} · ${typeDisplayLabel(rightResp.entry.detail_kind)}`);
      results.append(cards);
      renderSkillComparison(results, [leftResp, rightResp], names);
    } else if (leftGroup === "enemy") {
      const lStats = enemyStats(leftResp);
      const rStats = enemyStats(rightResp);
      const a = lStats[Math.min(leftEnemyPhase, Math.max(0, lStats.length - 1))];
      const b = rStats[Math.min(rightEnemyPhase, Math.max(0, rStats.length - 1))];
      addHeading(leftResp, leftSlot, names[0], a ? enemyPhaseLabel(a, leftEnemyPhase) : datasetDisplayLabel(leftSlot.dataset));
      addHeading(rightResp, rightSlot, names[1], b ? enemyPhaseLabel(b, rightEnemyPhase) : datasetDisplayLabel(rightSlot.dataset));
      results.append(cards);
      renderEnemyComparison(results, names, [a, b]);
    }
  };

  async function loadComparison(): Promise<void> {
    loadController?.abort();
    const request = new AbortController();
    loadController = request;

    if (!slots[0] && !slots[1]) {
      loadedResponses = [null, null];
      renderLoadedComparison();
      return;
    }

    if (slots[0] && slots[1] && slots[0].dataset === slots[1].dataset && slots[0].id === slots[1].id && isLegacyCall) {
      results.replaceChildren(createStatePanel({
        kind: "empty",
        title: t("请选择两件不同的词条", "Select Two Different Entries"),
        message: t("可从搜索结果或词条详情加入对比。", "Add entries from search results or detail pages to compare."),
        action: { label: t("返回搜索", "Back to Search"), href: "#/search" },
      }));
      return;
    }

    results.setAttribute("aria-busy", "true");
    results.replaceChildren(node("p", "muted", t("正在读取对比词条资料…", "Loading entries for comparison…")));

    const buildQuery = (side: 0 | 1): URLSearchParams => {
      const q = new URLSearchParams({ context: selectedContext });
      const upg = side === 0 ? leftUpgrade : rightUpgrade;
      const aff = side === 0 ? leftAffinity : rightAffinity;
      if (upg) q.set("upgrade_level", upg);
      if (aff) q.set("affinity", aff);
      return q;
    };

    try {
      const fetchSide = async (side: 0 | 1): Promise<EntryDetailResponse | null> => {
        const slot = slots[side];
        if (!slot) return null;
        const client = clientForDataset(api, slot.dataset);
        return client.entryDetail<EntryDetailResponse>(slot.id, buildQuery(side), request.signal);
      };
      const [leftRes, rightRes] = await Promise.all([fetchSide(0), fetchSide(1)]);
      if (disposed || request.signal.aborted) return;
      loadedResponses = [leftRes, rightRes];
      if (leftRes && slots[0]) {
        slots[0].label = displayEntryNames(leftRes.entry.name_zh, leftRes.entry.name_en).primary;
        slots[0].type = leftRes.entry.detail_kind || leftRes.entry.entity_type;
      }
      if (rightRes && slots[1]) {
        slots[1].label = displayEntryNames(rightRes.entry.name_zh, rightRes.entry.name_en).primary;
        slots[1].type = rightRes.entry.detail_kind || rightRes.entry.entity_type;
      }
      renderSlotPickers();
      renderLoadedComparison();
    } catch {
      if (disposed || request.signal.aborted) return;
      const panel = createStatePanel({
        kind: "error",
        title: t("无法读取对应词条", "Could Not Load Comparison Entry"),
        message: t(
          "该词条在所选资料库中可能不存在，或网络连接异常。请更换一侧词条或资料库后重试。",
          "One of the selected entries may not exist in that dataset, or the request failed. Change one side or retry.",
        ),
      });
      const retry = node("button", "button button--quiet", t("重试", "Retry"));
      retry.type = "button";
      retry.onclick = () => { void loadComparison(); };
      panel.querySelector("div")?.append(retry);
      results.replaceChildren(panel);
    } finally {
      if (!request.signal.aborted) results.setAttribute("aria-busy", "false");
    }
  }

  const closeAllDropdowns = (): void => {
    cancelDebounce(0);
    cancelDebounce(1);
    for (const ul of workbench.querySelectorAll<HTMLElement>(".compare-picker__results")) {
      ul.hidden = true;
    }
  };
  const onDocumentClick = (event: MouseEvent): void => {
    const target = event.target instanceof Node ? event.target : null;
    if (target && target instanceof Element && target.closest(".compare-picker")) return;
    closeAllDropdowns();
  };
  const onDocumentKeydown = (event: KeyboardEvent): void => {
    if (event.key === "Escape" && !event.isComposing) closeAllDropdowns();
  };
  if (typeof document !== "undefined") {
    document.addEventListener("click", onDocumentClick);
    document.addEventListener("keydown", onDocumentKeydown);
  }

  renderSlotPickers();
  void loadComparison();

  return () => {
    disposed = true;
    loadController?.abort();
    if (typeof document !== "undefined") {
      document.removeEventListener("click", onDocumentClick);
      document.removeEventListener("keydown", onDocumentKeydown);
    }
    cancelPicker(0);
    cancelPicker(1);
  };
}

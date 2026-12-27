import type { DatasetChoice, DetailSection, DetailStat, EnemyStat, EntryDetailResponse, WeaponDetailData } from "./api/types";
import { datasetFullName, datasetTitle } from "./dataset-selection";
import { ENEMY_PHASE_LABELS_EN, ENTITY_TYPE_LABELS_EN, isEn, localizeAffinity, t } from "./i18n";

export type CompareDatasetChoice = Pick<DatasetChoice,
  "id" | "label" | "label_en" | "scope" | "available" | "version" | "release" | "mod_collection" | "capabilities">;

export type CompareGroup = "weapon" | "armor" | "talisman" | "spell" | "skill" | "enemy" | "spirit" | "item" | "class";

export const GROUP_TYPES: Record<CompareGroup, readonly string[]> = {
  weapon: ["weapon", "shield", "ammo"],
  armor: ["armor"],
  talisman: ["talisman"],
  spell: ["sorcery", "incantation", "spell"],
  skill: ["skill", "ash_of_war"],
  enemy: ["boss", "creature"],
  spirit: ["spirit_ash"],
  item: ["item", "material", "consumable"],
  class: ["class"],
};

const GROUP_LABELS: Record<CompareGroup, readonly [string, string]> = {
  weapon: ["武器与盾牌", "Weapons & Shields"],
  armor: ["防具", "Armor"],
  talisman: ["护符", "Talismans"],
  spell: ["法术（魔法／祷告）", "Spells (Sorceries & Incantations)"],
  skill: ["战技与战灰", "Skills & Ashes of War"],
  enemy: ["生物与首领", "Creatures & Bosses"],
  spirit: ["骨灰", "Spirit Ashes"],
  item: ["物品", "Items"],
  class: ["职业", "Classes"],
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
  spirit_ash: "骨灰",
  material: "材料",
  consumable: "消耗品",
  item: "物品",
  class: "职业",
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

export function canonicalAffinity(value: string | null | undefined): string {
  if (!value) return "standard";
  const key = value.replace(/^affinity:/, "").trim();
  return AFFINITY_CANONICAL_EN[key] ?? key;
}

export function affinityName(value: string): string {
  const name = localizeAffinity(value);
  return /[_:]/u.test(name) ? t("其他质变", "Other affinity") : name;
}

export function matchedContext(left: DetailStat, right: DetailStat, context: string): boolean {
  const within = (stat: DetailStat): boolean =>
    !stat.context || stat.context === "shared" || stat.context === context;
  const sameLevel = (left.upgrade_level ?? 0) === (right.upgrade_level ?? 0);
  const sameAff = canonicalAffinity(left.affinity) === canonicalAffinity(right.affinity);
  return Boolean(sameLevel && sameAff && within(left) && within(right));
}

export function node<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

export function typeDisplayLabel(type: string | null | undefined): string {
  if (!type) return "";
  const labels = isEn() ? ENTITY_TYPE_LABELS_EN : TYPE_LABELS_ZH;
  return Object.hasOwn(labels, type) ? labels[type]! : t("其他类别", "Other type");
}

export function sectionByKind(response: EntryDetailResponse, kind: string): DetailSection | undefined {
  return response.sections.find((sec) => sec.kind === kind);
}

export function weaponData(response: EntryDetailResponse): WeaponDetailData | null {
  const value = sectionByKind(response, "weapon")?.data as WeaponDetailData | undefined;
  return value && Array.isArray(value.stats) ? value : null;
}

export function weaponStat(response: EntryDetailResponse): DetailStat | undefined {
  const rows = weaponData(response)?.stats;
  return rows?.length === 1 ? rows[0] : undefined;
}

export function firstStat(response: EntryDetailResponse, kind: string): DetailStat | undefined {
  const stats = sectionByKind(response, kind)?.data?.stats;
  return Array.isArray(stats) && stats.length > 0 ? (stats[0] as DetailStat) : undefined;
}

export function enemyStats(response: EntryDetailResponse): EnemyStat[] {
  const stats = sectionByKind(response, "enemy")?.data?.stats;
  return Array.isArray(stats) ? (stats as EnemyStat[]) : [];
}

export function enemyPhaseLabel(stat: EnemyStat, idx: number): string {
  if (stat.phase) {
    const labels = isEn() ? ENEMY_PHASE_LABELS_EN : ENEMY_PHASE_ZH;
    if (Object.hasOwn(labels, stat.phase)) return labels[stat.phase]!;
    if (!/[_:]|^[a-z\d-]+$/u.test(stat.phase)) return stat.phase;
  }
  const region = stat.regions?.[0];
  return region
    ? (isEn() ? `Variant ${idx + 1} (${region})` : `形态 ${idx + 1}（${region}）`)
    : (isEn() ? `Variant ${idx + 1}` : `形态 ${idx + 1}`);
}

export function entryType(response: EntryDetailResponse): string {
  const { detail_kind, entity_type } = response.entry;
  return isComparableType(detail_kind) ? detail_kind : entity_type;
}

export function comparisonDatasetName(choice: CompareDatasetChoice): string {
  return choice.mod_collection ? datasetTitle(choice) : datasetFullName(choice);
}

export function isTextGroup(group: CompareGroup): boolean {
  return group === "spirit" || group === "item" || group === "class";
}

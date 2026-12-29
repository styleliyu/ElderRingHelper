import type { DatasetChoice, DetailSection, DetailStat, EnemyStat, EntryDetailResponse, WeaponDetailData } from "./api/types";
import { datasetFullName, datasetTitle } from "./dataset-selection";
import { checkedEnemyRow, enemyPhase } from "./entry-detail/enemy-phase";
import {
  AFFINITIES, ENTRY_TYPE_LABELS_ZH, ENEMY_PHASE_LABELS_EN, ENEMY_PHASE_LABELS_ZH as ENEMY_PHASE_ZH, ENTITY_TYPE_LABELS_EN,
  isEn, localizeAffinity, t,
} from "./i18n";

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

const TYPE_LABELS_ZH: Record<string, string> = Object.fromEntries(
  Object.values(GROUP_TYPES).flat().map(type => [type, ENTRY_TYPE_LABELS_ZH[type]!]),
);

const AFFINITY_CANONICAL_EN: Record<string, string> = Object.fromEntries(
  AFFINITIES.map(([key, zh]) => [zh, key]),
);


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

export { element as node } from "./dom";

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
  const section = sectionByKind(response, "enemy");
  const stats = section?.data?.stats;
  if (!Array.isArray(stats)) return [];
  const localBoss = response.profile === "local-full" && response.entry.entity_type === "boss"
    && (section?.availability === "available" || section?.availability === "partial")
    && section.data?.projection_version === "p10-enemy-v1";
  return stats.map((stat: EnemyStat) => {
    if (stat?.encounter?.member_type !== "boss") return stat;
    return localBoss && section.context && stat.value_scope === "npc_base" && Array.isArray(stat.source_refs)
      ? checkedEnemyRow(stat, section) : { ...stat, encounter: undefined };
  });
}

export function enemyPhaseLabel(stat: EnemyStat, idx: number): string {
  if (stat.phase) {
    const labels = isEn() ? ENEMY_PHASE_LABELS_EN : ENEMY_PHASE_ZH;
    if (Object.hasOwn(labels, stat.phase)) return labels[stat.phase]!;
    if (!isEn() && stat.encounter?.member_type === "boss") {
      const title = enemyPhase(stat);
      const name = stat.encounter.name_zh;
      if (title && typeof name === "string" && title === name.replace(/[“”]/g, "")) return title;
    }
    if (!/[_:]|^[a-z\d-]+$/u.test(stat.phase)) return stat.phase;
  }
  const region = stat.regions?.[0];
  return region && (isEn() || !/^m\d+_/.test(region))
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

import type { ApiClient } from "../api/client";
import type { DatasetChoice } from "../api/types";
import { originalGameSource } from "../api/local-crafting";
import { elementalRequirement, manualRequirement, type ElementalRequirement } from "../elemental-requirements";
import { AFFINITIES, WEAPON_TYPE_LABELS_ZH } from "../i18n";
import { MAX_NUMERIC_CONDITIONS } from "./numeric-editor";
import { CATALOG_FILTER_KEYS, type SearchState } from "./state";

export type WorkshopSource = () => Promise<{
  api: Pick<ApiClient, "datasetId" | "elementalWeapons">;
  book: DatasetChoice;
  build: string;
} | undefined>;

const channels: Record<string, string> = {
  魔力: "magic", 火: "fire", 火焰: "fire", 雷: "lightning", 雷电: "lightning", 圣: "holy", 神圣: "holy",
};

// The catalog's weapon picker also contains shields and ammunition, which have no rows here.
const otherEquipment = new Set(["小盾", "中盾", "大盾", "突刺盾", "箭", "大箭", "弩箭", "弩炮箭"]);
const weaponNouns = Object.entries(WEAPON_TYPE_LABELS_ZH)
  .filter(([, label]) => !otherEquipment.has(label))
  .sort((a, b) => b[1].length - a[1].length);

const reinforcement = /^(?:满强化|强化满级|未强化|(?:强化(?:到|至)?\+?|\+)([0-9]|1[0-9]|2[0-5])(?![0-9.])级?)(?:后|时)?/;
const attack = /^(自带|天生(?:自?带有?)?|带有?|含有?|有)?(?:基础)?(魔力|火焰?|雷电?|神圣|圣)(?:属性(?:攻击力?|伤害)?|攻击力?|伤害)/;

function requestedField(state: SearchState) {
  const { catalogFilters: filters, entityTypes } = state;
  if (!/属性|攻击|伤害/.test(state.query) || state.visual || state.nameOnly || state.cursor
    || state.requireAllTerms || state.automaticConditions === false || state.ignoredConditions?.length
    || state.contentScope !== "all" || !["any", "shared"].includes(state.statContext) || Object.keys(state.filters).length
    || (state.category && !["all", "weapons"].includes(state.category))
    || (entityTypes.length && !entityTypes.includes("weapon"))
    || entityTypes.some(type => !["weapon", "shield", "ammo"].includes(type))
    || filters?.illustrated || (filters?.mod_diff && filters.mod_diff !== "all")
    || CATALOG_FILTER_KEYS.some(key => key !== "weapon_types" && filters?.[key]?.length)
    || (filters?.numeric_conditions?.length ?? 0) > MAX_NUMERIC_CONDITIONS) return;
  const selectedTypes = filters?.weapon_types ?? [];
  if (selectedTypes.length > 50 || selectedTypes.some(value => !weaponNouns.some(([id]) => id === value))) return;
  const manualTypes = selectedTypes.map(Number);
  const rules: ElementalRequirement[] = [];
  for (const condition of filters?.numeric_conditions ?? []) {
    const rule = manualRequirement(condition);
    if (!rule) return;
    rules.push(rule);
  }

  const normalized = state.query.normalize("NFKC");
  if (/\d\s+\d/.test(normalized)) return;
  let words = normalized.replace(/\s+/gu, "").replace(/[?。!]$/, "")
    .replace(/^(?:请问,?)?(?:有?哪些|查找|查|找)?/, "").replace(/有(?:哪些|哪几把)$/, "");
  let field: string | undefined;
  let affinity: string | undefined;
  let level: number | "max" | undefined;
  let weapon = false;
  let weaponType: number | undefined;
  let standardOnly = false;
  // Consume whole clauses. Never strip out one recognised condition to guess at the remainder.
  while (words) {
    const tier = reinforcement.exec(words);
    const explicit = AFFINITIES.find(([, zh]) => words.startsWith(zh + "质变"));
    const element = attack.exec(words);
    const noun = weaponNouns.find(([, label]) => words.startsWith(label));
    if (tier) {
      if (level !== undefined) return;
      level = tier[1] ? Number(tier[1]) : tier[0].startsWith("未强化") ? 0 : "max";
      words = words.slice(tier[0].length);
    } else if (explicit) {
      if (affinity) return;
      affinity = explicit[0];
      words = words.slice(explicit[1].length + 2).replace(/^后/, "");
    } else if (element) {
      if (field) return;
      field = channels[element[2]!];
      standardOnly = /^(自带|天生)/.test(element[0]);
      words = words.slice(element[0].length);
      if (words.startsWith("+") && !element[0].endsWith("属性")) return;
    } else if (noun || words.startsWith("武器")) {
      if (weapon) return;
      weapon = true;
      if (noun) {
        weaponType = Number(noun[0]);
        words = words.slice(noun[1].length).replace(/^类?(?:武器)?/, "");
      } else words = words.slice(2);
    } else {
      const constraint = elementalRequirement(words);
      if (!constraint) return;
      rules.push(...constraint.rules);
      words = constraint.rest;
    }
    if (!words) break;
    words = words.replace(/^(?:的|[,、;]?(?:并且|同时|以及|且|和|与|及)?)/, "");
    if (!words) return;
  }
  if (!weapon || !field || (standardOnly && affinity && affinity !== "standard")) return;
  return { field, standardOnly, affinity, level, rules, weaponType, manualTypes };
}

export async function showElementalQuery(
  results: HTMLElement, state: SearchState, source: WorkshopSource, signal: AbortSignal, focus?: string | null,
): Promise<boolean> {
  const requested = requestedField(state);
  if (!requested || signal.aborted) return false;
  const local = await source().catch(() => undefined);
  if (!local || signal.aborted) return false;
  const { api, book, build } = local;
  if (api.datasetId !== "eldenring" || !originalGameSource(book)
    || book.capabilities?.entry_links !== true || book.capabilities.weapon_matrix !== true) return false;
  const { elementalWeaponsPanel } = await import("../elemental-weapons");
  const { rules, weaponType, manualTypes, ...options } = requested;
  const panel = elementalWeaponsPanel({
    api, build, version: book.release?.release ?? book.version, signal, ...options,
    search: { rules, weaponType, manualTypes, fixedLevel: options.level !== undefined },
  });
  if (!panel || signal.aborted) return false;
  const focused = results.contains(document.activeElement);
  results.replaceChildren(panel);
  signal.addEventListener("abort", () => panel.remove(), { once: true });
  if (focused) panel.querySelector("h2")?.focus({ preventScroll: true });
  await panel.load(focus);
  return true;
}

import type { ApiClient } from "./api/client";
import { enchantmentGroup } from "./api/enchantment-medium";
import { originalGameSource } from "./api/local-crafting";
import type { EntryDetailResponse, SkillData } from "./api/types";
import { hasWeaponEvidence, matchesSettings } from "./compare-basis";
import type { CompareDatasetChoice } from "./compare-fields";
import { compareSlotsHash, validSetup, type CompareSlot } from "./compare-state";
import { button, element, textLink } from "./dom";
import type { EffectLink } from "./entry-detail/weapon-coating";
import { restorePicker } from "./entry-detail/workshop-picker";
import { loadShieldTools, loadWeaponTools, planQuery } from "./entry-detail/workshop-plans";
import { displayEntryNames, t } from "./i18n";
import { equipmentAvailable } from "./loadout-source";
import { selectionHref } from "./router";
import { confirmedHand } from "./saved-loadout-requirements";

// Both sides can share one detail response while using different workshop selections.
type SetupLabels = { ash: string; coating: string; hasAshSummary: boolean };
const labels = new WeakMap<EntryDetailResponse, Map<string, () => SetupLabels>>();

export function comparisonSetup(slot: CompareSlot, detail: EntryDetailResponse) {
  return validSetup(slot) && slot.setup.build === detail.build_id
    ? labels.get(detail)?.get(compareSlotsHash([slot, null]))?.() : undefined;
}

export function handConfig(slot: CompareSlot, detail: EntryDetailResponse, book?: CompareDatasetChoice) {
  if (slot.dataset !== "eldenring" || !equipmentAvailable(book)
    || slot.phase != null || (slot.type && slot.type !== detail.entry.entity_type)
    || detail.entry.entity_id !== slot.id) return;
  const hand = confirmedHand(detail);
  if (hand?.stat && hasWeaponEvidence(detail, false) && matchesSettings(slot, hand.stat)) return hand.config;
}

interface WeaponOptions {
  ashes: ReturnType<typeof import("./entry-detail/weapon-effects").ashChoices>;
  fixed?: string;
  canEnchant: boolean;
  coatings: EffectLink[];
}

export async function comparisonWeaponOptions(
  slot: CompareSlot, detail: EntryDetailResponse, book: CompareDatasetChoice | undefined,
  api: ApiClient, signal: AbortSignal, reuse = true,
): Promise<WeaponOptions | undefined> {
  const hand = handConfig(slot, detail, book);
  if (!hand || detail.entry.entity_type !== "weapon" || (slot.context && slot.context !== "shared")
    || signal.aborted || api.datasetId !== "eldenring" || !api.weaponEffects) return;
  const active = () => !signal.aborted && api.datasetId === "eldenring" && !!handConfig(slot, detail, book);
  const { readWorkshopConditions, ashChoices, fixedWeaponSkill } = await loadWeaponTools();
  if (!active()) return;
  const result = await readWorkshopConditions(api, detail, signal, reuse);
  if (!active() || !result || result.stat.affinity !== hand.affinity || result.stat.upgrade_level !== hand.level) return;
  const { row } = result;
  return {
    ashes: ashChoices(detail, row), canEnchant: row.can_enchant,
    fixed: row.ashes === null || (Array.isArray(row.ashes) && !row.ashes.length) ? fixedWeaponSkill(detail, row.skill_id) : undefined,
    coatings: row.can_enchant ? row.links.filter(link => enchantmentGroup(link.id)) : [],
  };
}

export function comparisonHandTrial(
  slot: CompareSlot, detail: EntryDetailResponse, choice: CompareDatasetChoice | undefined,
  selected: string[], name: string,
) {
  const names = comparisonSetup(slot, detail);
  if (!choice || !originalGameSource(choice) || !selected.includes(slot.dataset)
    || (slot.setup && (!names || (slot.setup.ash && !names.hasAshSummary)))) return;
  const config = handConfig(slot, detail, choice);
  if (!config) return;
  const plan = { ...config, ash: slot.setup?.ash ?? "", coating: slot.setup?.coating ?? "" };
  const key = config.id + "?" + planQuery(plan, detail.build_id);
  const params = new URLSearchParams({ try: key, edition: detail.build_id });
  if (slot.context === "pvp") params.set("mode", slot.context);
  const label = t("试装", "Try on");
  const link = textLink(selectionHref(slot.dataset, selected, "#/saved?" + params), label, "text-link comparison-trial");
  link.setAttribute("aria-label", [label, name, names?.ash, names?.coating].filter(Boolean).join(" · "));
  return link;
}

export function shieldAshField(
  side: 0 | 1, slot: CompareSlot, detail: EntryDetailResponse, book: CompareDatasetChoice | undefined,
  api: ApiClient, signal: AbortSignal, update: (key: string) => void, focus?: string,
) {
  const config = handConfig(slot, detail, book);
  const skill = detail.sections.find(item => item.kind === "skill")?.data as SkillData | undefined;
  if (!config || !skill?.active_slot?.is_replaceable || slot.type !== "shield"
    || (slot.context && slot.context !== "shared") || signal.aborted) return;
  const key = compareSlotsHash([slot, null]);
  const field = element("label", "field compare-shield", side ? "右侧战灰" : "左侧战灰");
  const input = element("select");
  const control = side ? "right-ash" : "left-ash";
  const active = () => !signal.aborted && field.isConnected && api.datasetId === "eldenring"
    && key === compareSlotsHash([slot, null]) && !!handConfig(slot, detail, book);
  const restore = (target: HTMLElement) => {
    if (focus === control) restorePicker(target);
  };
  input.disabled = true;
  input.append(new Option("读取中…"));
  field.append(input);
  const load = async () => {
    let choices;
    try {
      const { shieldAshChoices } = await loadShieldTools();
      if (!active()) return;
      choices = await shieldAshChoices(api, detail, detail, signal);
    } catch {
      if (!active()) return;
      const retry = button("读取失败，重试", () => {
        if (!active() || !retry.isConnected) return;
        retry.replaceWith(input);
        focus = control;
        void load();
      }, "button button--quiet");
      input.replaceWith(retry);
      return restore(retry);
    }
    if (!active()) return;
    if (!choices?.list.length) return field.remove();
    const current = slot.setup?.ash ?? "";
    input.replaceChildren(new Option("自带 · " + choices.name, "", false, !current));
    for (const choice of choices.list) {
      if (choice.title) input.append(new Option(choice.title, choice.id, false, choice.id === current));
    }
    if (input.options.length < 2 || input.value !== current) return field.remove();
    input.onchange = () => {
      if (!active() || input.value === current) return;
      if (input.value) {
        const ash = choices.list.find(option => option.id === input.value);
        if (!ash) return;
        slot.upgrade = config.level;
        slot.affinity = config.affinity;
        slot.context = "shared";
        slot.setup = { build: detail.build_id, ash: ash.id, coating: "" };
      } else delete slot.setup;
      update(control);
    };
    input.dataset.compareControl = control;
    input.disabled = false;
    restore(input);
  };
  void load();
  return field;
}

export async function confirmComparisonSetup(
  slot: CompareSlot, detail: EntryDetailResponse, choice: CompareDatasetChoice | undefined,
  api: ApiClient, signal: AbortSignal, keepValid = false,
): Promise<boolean> {
  if (!validSetup(slot) || detail.build_id !== slot.setup.build || signal.aborted || api.datasetId !== "eldenring") return false;
  const local = api.localReader?.();
  const hand = handConfig(slot, detail, choice);
  if (!local || local.datasetId !== "eldenring" || !hand || hand.level !== slot.upgrade
    || hand.affinity !== slot.affinity) return false;
  const { setup } = slot;
  const key = compareSlotsHash([slot, null]);
  const active = () => !signal.aborted && api.datasetId === "eldenring" && local.datasetId === "eldenring"
    && key === compareSlotsHash([slot, null]) && !!handConfig(slot, detail, choice);
  const remember = async (skill: string, medium?: EffectLink) => {
    // A compatible skill title is not necessarily the ash's catalog name.
    const summary = skill && local.entrySummaries
      ? (await local.entrySummaries([setup.ash], signal, setup.build).catch(() => undefined))?.get(setup.ash)
      : undefined;
    if (!active()) return false;
    const ash = summary?.entity_id === setup.ash && summary.entity_type === "ash_of_war" && !summary.mod_item
      && (summary.name_zh?.trim() || summary.name_en?.trim()) ? summary : undefined;
    const names = labels.get(detail) ?? new Map<string, () => SetupLabels>();
    slot.setup = { build: setup.build, ash: skill ? setup.ash : "", coating: medium?.id ?? "" };
    names.set(compareSlotsHash([slot, null]), () => ({
      hasAshSummary: !!ash,
      ash: ash ? displayEntryNames(ash.name_zh, ash.name_en).primary : skill && t("赋予战技 · ", "Grants skill · ") + skill,
      coating: medium ? displayEntryNames(medium.name, medium.name_en).primary : "",
    }));
    labels.set(detail, names);
    return true;
  };

  if (detail.entry.entity_type === "shield") {
    if (setup.coating || !setup.ash) return false;
    const { confirmShieldAsh } = await loadShieldTools();
    if (!active()) return false;
    let title = "";
    const confirmed = await confirmShieldAsh(local, detail, { ...hand, ash: setup.ash, coating: "" }, signal,
      name => { title = name; });
    if (!confirmed || !title.trim() || !active()) return false;
    return remember(title);
  }
  const options = await comparisonWeaponOptions(slot, detail, choice, local, signal, false);
  if (!options || !active()) return false;
  const coating = options.coatings.find(item => item.id === setup.coating);
  const title = options.ashes?.choices.find(item => item.id === setup.ash)?.title;
  if (!title && !coating) return false;
  if (!keepValid && ((setup.coating && !coating) || (setup.ash && !title))) return false;
  return remember(title ?? "", coating);
}

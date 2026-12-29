import type { ApiClient } from "./api/client";
import { enchantmentGroup } from "./api/enchantment-medium";
import { originalGameSource } from "./api/local-crafting";
import type { EntryDetailResponse, SkillData } from "./api/types";
import { hasWeaponEvidence, matchesSettings } from "./compare-basis";
import type { CompareDatasetChoice } from "./compare-fields";
import { compareSlotsHash, validSetup, type CompareSlot } from "./compare-state";
import { element, textLink } from "./dom";
import type { EffectLink } from "./entry-detail/weapon-coating";
import { planQuery } from "./entry-detail/workshop-plans";
import { displayEntryNames, t } from "./i18n";
import { selectionHref } from "./router";
import { handRequirements } from "./saved-loadout-requirements";

// Both sides can share one detail response while using different workshop selections.
type SetupLabels = { ash: string; coating: string; hasAshSummary: boolean };
const labels = new WeakMap<EntryDetailResponse, Map<string, () => SetupLabels>>();

export function comparisonSetup(slot: CompareSlot, detail: EntryDetailResponse) {
  return validSetup(slot) && slot.setup.build === detail.build_id
    ? labels.get(detail)?.get(compareSlotsHash([slot, null]))?.() : undefined;
}

export function comparisonSetupLabel(slot: CompareSlot, detail: EntryDetailResponse) {
  const names = comparisonSetup(slot, detail);
  if (!names) return;
  return [names.ash, names.coating].filter(Boolean).join(" · ") + t("（基础表不含附加效果）", " (base stats only)");
}

export function handConfig(slot: CompareSlot, detail: EntryDetailResponse, book?: CompareDatasetChoice) {
  if (slot.dataset !== "eldenring" || !book?.available || book.id !== slot.dataset || book.mod_collection
    || book.scope === "overlay" || book.capabilities?.entry_links !== true || book.capabilities.weapon_matrix !== true
    || book.capabilities.detail !== true || book.capabilities.catalog_names_only
    || (book.release && (book.release.dataset !== slot.dataset || book.release.game !== "eldenring"))
    || (book.release?.release ?? book.version) !== "1.17.1" || (book.version && book.version !== "1.17.1")
    || slot.phase != null || (slot.type && slot.type !== detail.entry.entity_type)
    || detail.entry.entity_id !== slot.id || detail.profile !== "local-full" || detail.status !== "found"
    || detail.schema_version !== "entry-detail-v1" || !detail.build_id?.trim() || !detail.data_version?.trim()
    || !["available", "partial"].includes(detail.entry.availability)
    || ("dataset_id" in detail && detail.dataset_id !== slot.dataset) || !hasWeaponEvidence(detail, false)) return;
  const [section, other] = detail.sections.filter(row => row.kind === "weapon");
  if (!section || other || !["available", "partial"].includes(section.availability)) return;
  const hand = handRequirements(detail, section);
  if (hand?.stat && matchesSettings(slot, hand.stat)) return hand.config;
}

interface WeaponOptions {
  ashes: ReturnType<typeof import("./entry-detail/weapon-effects").ashChoices>;
  fixed: boolean;
  canEnchant: boolean;
  coatings: EffectLink[];
}

// A freshly checked slot can populate its picker without requesting the same
// effects again. Applying a change always rechecks the resulting setup.
const verifiedOptions = new WeakMap<EntryDetailResponse, WeaponOptions>();

export async function comparisonWeaponOptions(
  slot: CompareSlot, detail: EntryDetailResponse, book: CompareDatasetChoice | undefined,
  api: ApiClient, signal: AbortSignal, reuse = true,
): Promise<WeaponOptions | undefined> {
  const hand = handConfig(slot, detail, book);
  if (!hand || detail.entry.entity_type !== "weapon" || (slot.context && slot.context !== "shared")
    || signal.aborted || api.datasetId !== "eldenring" || !api.weaponEffects) return;
  const active = () => !signal.aborted && api.datasetId === "eldenring" && !!handConfig(slot, detail, book);
  const cached = verifiedOptions.get(detail);
  if (reuse && cached) return cached;
  const { readWorkshopConditions, ashChoices } = await import("./entry-detail/weapon-effects");
  if (!active()) return;
  const result = await readWorkshopConditions(api, detail, signal);
  if (!active() || !result || result.stat.affinity !== hand.affinity || result.stat.upgrade_level !== hand.level) return;
  const { row } = result;
  const options = {
    ashes: ashChoices(detail, row), fixed: Array.isArray(row.ashes) && !row.ashes.length, canEnchant: row.can_enchant,
    coatings: row.can_enchant ? row.links.filter(link => enchantmentGroup(link.id)) : [],
  };
  verifiedOptions.set(detail, options);
  return options;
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

export async function shieldAshField(
  side: 0 | 1, slot: CompareSlot, detail: EntryDetailResponse, book: CompareDatasetChoice | undefined,
  api: ApiClient, signal: AbortSignal, update: (key: string) => void,
) {
  const config = handConfig(slot, detail, book);
  const skill = detail.sections.find(item => item.kind === "skill")?.data as SkillData | undefined;
  if (!config || !skill?.active_slot?.is_replaceable || slot.type !== "shield"
    || (slot.context && slot.context !== "shared") || signal.aborted) return;
  const { shieldAshChoices } = await import("./entry-detail/shield-ashes");
  const key = compareSlotsHash([slot, null]);
  const active = () => !signal.aborted && api.datasetId === "eldenring" && key === compareSlotsHash([slot, null])
    && !!handConfig(slot, detail, book);
  if (!active()) return;
  const choices = await shieldAshChoices(api, detail, detail, signal);
  const current = slot.setup?.ash ?? "";
  if (!active() || !choices?.list.length || (current && !choices.list.some(option => option.id === current))) return;
  const field = element("label", "field", side ? "右侧战灰" : "左侧战灰");
  const input = element("select");
  const control = side ? "right-ash" : "left-ash";
  input.dataset.compareControl = control;
  input.append(new Option("自带 · " + choices.name, "", false, !current));
  for (const choice of choices.list) {
    if (choice.title) input.append(new Option(choice.title, choice.id, false, choice.id === current));
  }
  if (input.options.length < 2 || input.value !== current) return;
  input.onchange = () => {
    if (!active() || !input.isConnected || input.value === current) return;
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
  field.append(input);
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
    const { confirmShieldAsh } = await import("./entry-detail/shield-ashes");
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

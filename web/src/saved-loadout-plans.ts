import type { ApiClient } from "./api/client";
import type { EntryDetailResponse, EntrySummaryItem } from "./api/types";
import { enchantmentGroup } from "./api/enchantment-medium";
import { configLabel } from "./entry-detail/mechanic-configuration";
import {
  loadShieldTools, loadWeaponTools, planQuery, requestedPlan, savedPlans, validWorkshopPlan, workshopPrefix,
  type SavedPlan, type WorkshopPlan,
} from "./entry-detail/workshop-plans";
import { displayEntryNames } from "./i18n";
import { confirmedHand } from "./saved-loadout-requirements";

export interface HandPlan extends WorkshopPlan {
  build: string;
  transient?: true;
}

export async function confirmHandPlan(
  api: ApiClient, plan: HandPlan, detail: EntryDetailResponse, signal: AbortSignal,
): Promise<boolean> {
  const { id, build, affinity, level, ash, coating } = plan;
  const current = () => !signal.aborted && api.datasetId === "eldenring"
    && detail.build_id === build && detail.entry?.entity_id === id
    && (!("dataset_id" in detail) || detail.dataset_id === "eldenring");
  if (!current() || !validWorkshopPlan(plan)) return false;
  try {
    const hand = confirmedHand(detail);
    if (!hand || hand.config.affinity !== affinity || hand.config.level !== level) return false;
    if (!ash && !coating) return true;
    if (detail.entry.entity_type === "shield") {
      const { confirmShieldAsh } = await loadShieldTools();
      return current() && await confirmShieldAsh(api, detail, plan, signal) && current();
    }

    const { readWorkshopConditions, ashChoices } = await loadWeaponTools();
    if (!current()) return false;
    const result = await readWorkshopConditions(api, detail, signal);
    if (!current() || !result || result.stat !== hand.stat) return false;
    const { row } = result;
    if (coating && (!row.can_enchant || !row.links.some(item => item.id === coating))) return false;
    return !ash || ashChoices(detail, row)?.choices.some(item => item.id === ash) === true;
  } catch {
    return false;
  }
}

export interface LoadoutItem {
  id: string;
  label: string;
  filterType: string;
  available: boolean;
  plan?: HandPlan;
  option?: string;
}

// Equipment identity is used for duplicate detection only. Never use it to recover a configured slot.
export function equipmentId(key: string) {
  return key.split("?", 1)[0]!;
}

const weaponId = /^er:weapon:[1-9]\d{0,9}$/;

// Only the workshop's canonical coordinates may travel with a hand slot. The
// detail and effects still have to confirm them before the item can be worn.
export function readHandPlanKey(key: string, build: string | undefined): HandPlan | undefined {
  if (!build || build.trim() !== build || typeof key !== "string" || key.length > 256) return;
  const id = equipmentId(key);
  if (key === id || !weaponId.test(id)) return;
  const query = new URLSearchParams(key.slice(id.length + 1));
  const plan = requestedPlan(query, build, {
    id, affinity: query.get("affinity") ?? "", level: Number(query.get("upgrade")),
  });
  if (plan && key === id + "?" + planQuery(plan, build)) return { ...plan, build };
}

export function syncHandPlanKeys(
  plans: Map<string, HandPlan>, build: string, keys: Iterable<string | undefined>,
): boolean {
  const keep = new Set(keys);
  let changed = false;
  for (const [key, plan] of plans) {
    if (plan.build !== build || (plan.transient && !keep.has(key))) {
      plans.delete(key);
      changed = true;
    }
  }
  for (const key of keep) {
    if (!key || plans.has(key)) continue;
    const plan = readHandPlanKey(key, build);
    if (!plan) continue;
    plans.set(key, { ...plan, transient: true });
    changed = true;
  }
  return changed;
}

export function workshopGroups(build: string) {
  const groups = new Map<string, SavedPlan[]>();
  const prefix = workshopPrefix(build);
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(prefix)) continue;
      const id = key.slice(prefix.length);
      if (!weaponId.test(id)) continue;
      try {
        const records = savedPlans(build, id);
        if (records.length) groups.set(id, records);
      } catch { continue; }
    }
  } catch { groups.clear(); }
  return groups;
}

export function handPlans(build: string) {
  const plans = new Map<string, HandPlan>();
  for (const [id, entries] of workshopGroups(build)) {
    // Identical equipment saved with different character stats is one loadout choice.
    for (const { affinity, level, ash, coating } of entries) {
      const plan = { id, affinity, level, ash, coating, build };
      plans.set(id + "?" + planQuery(plan, build), plan);
    }
  }
  return plans;
}

export function planLabels(plan: WorkshopPlan, names: ReadonlyMap<string, EntrySummaryItem>) {
  const title = (id: string, kinds: string[]) => {
    const item = names.get(id);
    if (!item || item.entity_id !== id || item.mod_item || !kinds.includes(item.entity_type)
        || !(item.name_zh?.trim() || item.name_en?.trim())) return;
    return displayEntryNames(item.name_zh, item.name_en).primary;
  };
  const label = title(plan.id, ["weapon", "shield"]);
  const ash = plan.ash && title(plan.ash, ["ash_of_war"]);
  const kind = enchantmentGroup(plan.coating);
  const coating = plan.coating && title(plan.coating, [kind === "sorcery" || kind === "incantation" ? kind : "consumable"]);
  if (!label || (plan.ash && !ash) || (plan.coating && !coating)) return;
  return { label, setup: [configLabel(plan), ash, coating].filter(Boolean).join(" · ") };
}

export async function planChoices(
  api: Partial<Pick<ApiClient, "datasetId" | "entrySummaries">>, plans: ReadonlyMap<string, HandPlan>,
  build: string, signal: AbortSignal,
) {
  const choices = new Map<string, LoadoutItem>();
  const ids = new Set<string>();
  const entries = [...plans];
  for (const [key, plan] of entries) {
    if (plan.build !== build || key !== plan.id + "?" + planQuery(plan, build)) return choices;
    for (const id of [plan.id, plan.ash, plan.coating]) if (id) ids.add(id);
  }
  if (!ids.size || signal.aborted || api.datasetId !== "eldenring" || !api.entrySummaries) return choices;
  const names = await api.entrySummaries([...ids], signal, build);
  if (signal.aborted || api.datasetId !== "eldenring") return choices;
  for (const [key, plan] of entries) {
    if (plans.get(key) !== plan) continue;
    const title = planLabels(plan, names);
    if (!title) continue;
    const { label, setup } = title;
    const option = label + " · " + setup;
    choices.set(key, { id: plan.id, label, option, plan, available: true, filterType: names.get(plan.id)!.entity_type });
  }
  return choices;
}

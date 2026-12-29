import type { ApiClient } from "./api/client";
import type { EntryDetailResponse } from "./api/types";
import { enchantmentGroup } from "./api/enchantment-medium";
import { configLabel } from "./entry-detail/mechanic-configuration";
import { planQuery, requestedPlan, savedPlans, workshopPrefix, type WorkshopPlan } from "./entry-detail/workshop-plans";
import { displayEntryNames } from "./i18n";
import { handRequirements } from "./saved-loadout-requirements";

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
  if (!current() || typeof build !== "string" || !build.trim() || detail.schema_version !== "entry-detail-v1"
      || detail.profile !== "local-full" || detail.status !== "found"
      || !["available", "partial"].includes(detail.entry.availability) || !Array.isArray(detail.sections)
      || typeof ash !== "string" || (ash && !/^er:gem:[1-9]\d{0,9}$/.test(ash))
      || typeof coating !== "string" || (coating && !enchantmentGroup(coating))) return false;
  try {
    const [section, duplicate] = detail.sections.filter(item => item.kind === "weapon");
    if (!section || duplicate || !["available", "partial"].includes(section.availability)) return false;
    const hand = handRequirements(detail, section);
    if (!hand || hand.config.affinity !== affinity || hand.config.level !== level) return false;
    if (!ash && !coating) return true;
    if (detail.entry.entity_type === "shield") {
      const { confirmShieldAsh } = await import("./entry-detail/shield-ashes");
      return current() && await confirmShieldAsh(api, detail, plan, signal) && current();
    }

    const { selectedWeapon, weaponConditions, ashChoices } = await import("./entry-detail/weapon-effects");
    const selected = selectedWeapon(detail, detail);
    if (!current() || !selected || selected.stat !== hand.stat || !api.weaponEffects
        || selected.config.affinity !== affinity || selected.config.level !== level) return false;
    const raw = await api.weaponEffects(id, affinity, level, signal);
    if (!current()) return false;
    const row = weaponConditions(raw, build, selected.config, selected.stat);
    if (!row || (coating && (!row.can_enchant || !row.links.some(item => item.id === coating)))) return false;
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

export function handPlans(build: string) {
  const plans = new Map<string, HandPlan>();
  const prefix = workshopPrefix(build);
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(prefix)) continue;
      const id = key.slice(prefix.length);
      if (!weaponId.test(id)) continue;
      try {
        // Identical equipment saved with different character stats is one loadout choice.
        for (const { affinity, level, ash, coating } of savedPlans(build, id)) {
          const plan = { id, affinity, level, ash, coating, build };
          plans.set(id + "?" + planQuery(plan, build), plan);
        }
      } catch { continue; }
    }
  } catch { plans.clear(); }
  return plans;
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
  const title = (id: string, kinds: string[]) => {
    const item = names.get(id);
    if (!item || item.entity_id !== id || item.mod_item || !kinds.includes(item.entity_type)
        || !(item.name_zh?.trim() || item.name_en?.trim())) return;
    return displayEntryNames(item.name_zh, item.name_en).primary;
  };
  for (const [key, plan] of entries) {
    if (plans.get(key) !== plan) continue;
    const label = title(plan.id, ["weapon", "shield"]);
    if (!label) continue;
    const ash = plan.ash && title(plan.ash, ["ash_of_war"]);
    const kind = enchantmentGroup(plan.coating);
    const coating = plan.coating && title(plan.coating, [kind === "sorcery" || kind === "incantation" ? kind : "consumable"]);
    if ((plan.ash && !ash) || (plan.coating && !coating)) continue;
    const option = [label, configLabel(plan), ash, coating].filter(Boolean).join(" · ");
    choices.set(key, { id: plan.id, label, option, plan, available: true, filterType: names.get(plan.id)!.entity_type });
  }
  return choices;
}

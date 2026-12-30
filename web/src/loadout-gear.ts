import type { ApiClient } from "./api/client";
import type { DetailStat } from "./api/types";
import { wearableId, type WearableItem } from "./api/wearable-effects";
import { displayEntryNames } from "./i18n";
import type { LoadoutItem } from "./saved-loadout-plans";
import type { EffectEntry } from "./loadout-effects";
import type { DefenseSet } from "./loadout-defense";
import { excludedLoadoutArmor as excluded } from "./loadout-catalog";
import { GAME_BUILD } from "./loadout-source";

const regulation = "sha256:766521f9508de3a3532df61c45a1c2d93340f1ff7ed8306ab20df761712ca2ab";

export function validWearable(item: WearableItem, stat?: DetailStat, slot?: string) {
  if (!stat || stat.context !== "shared" || !Array.isArray(stat.source_refs) || excluded(item.entity_id)) return false;
  const armor = item.entity_type === "armor";
  if (armor && (!slot || item.armor_slot !== slot || stat.projection_version !== "p10-equipment-v1")) return false;
  // Talisman weights in this edition are projected from the regulation archive.
  const version = armor ? "1.17.1" : GAME_BUILD;
  return stat.game_version === version && stat.source_refs.some(ref => ref?.source_id === "local_regulation"
    && (!ref.kind || ref.kind === "fact") && ref.game_version === version
    && ref.revision === (armor ? item.source_revision : regulation));
}

export function loadoutGear(client: ApiClient, build: string, signal: AbortSignal, changed: () => void) {
  const extra = new Map<string, LoadoutItem>();
  const resolving = new Set<string>();
  const missing = new Set<string>();
  const effects = new Map<string, WearableItem | null>();
  const waiting = new Set<string>();
  let curve: number[] | undefined;
  let requested = false;
  const failed = new Set<string>();
  const active = () => !signal.aborted && client.datasetId === "eldenring";

  async function restore(keys: Iterable<string>) {
    const ids = [...new Set(keys)].filter(id => !extra.has(id) && !missing.has(id) && !resolving.has(id)
      && (/^er:weapon:[1-9]\d{0,9}$/.test(id) || wearableId(id)) && !excluded(id));
    if (!ids.length || !active()) return;
    ids.forEach(id => resolving.add(id));
    try {
      const listed = await client.entrySummaries(ids, signal, build);
      if (!active()) return;
      for (const id of ids) {
        const row = listed.get(id);
        if (!row || row.entity_id !== id || row.mod_item || !["armor", "talisman", "shield", "weapon"].includes(row.entity_type)) continue;
        const label = displayEntryNames(row.name_zh, row.name_en).primary;
        if (label) extra.set(id, {id, label, available: true, filterType: row.entity_type});
      }
    } catch { for (const id of ids) failed.add(id); }
    if (!active()) return;
    for (const id of ids) {
      resolving.delete(id);
      if (!extra.has(id)) missing.add(id);
    }
    changed();
  }

  async function inspect(keys: Iterable<string>) {
    const ids = [...new Set(keys)].filter(id => wearableId(id) && !excluded(id) && !waiting.has(id) && !effects.has(id));
    if (!active() || (!ids.length && requested)) return;
    requested = true;
    ids.forEach(id => waiting.add(id));
    try {
      const batch = await client.wearableBatch(ids, build, signal);
      if (!active()) return;
      curve = batch.curve;
      failed.delete("");
      for (const id of ids) effects.set(id, batch.items.get(id) ?? null);
    } catch {
      if (!ids.length && !curve) failed.add("");
      for (const id of ids) {
        failed.add(id);
        effects.set(id, null);
      }
    }
    if (!active()) return;
    ids.forEach(id => waiting.delete(id));
    changed();
  }

  return { extra, restore, inspect, resolving, waiting, effects, failed, get curve() { return curve; },
    retry() {
      missing.clear();
      for (const [id, value] of effects) if (!value) effects.delete(id);
      requested = false;
      failed.clear();
    },
  };
}

export function bonuses(entries: readonly EffectEntry[], pvp: boolean) {
  const attributes: WearableItem["modifiers"]["attributes"] = {};
  const negation: Record<string, number> = {}, resistances: Record<string, number> = {};
  let partial = false, pending = false, rate = 1;
  const excludedEffects: string[] = [];
  const resources = { hp_rate: 1, fp_rate: 1, stamina_rate: 1 };
  const groups = new Set<number>();
  let conflict = false;
  for (const {item} of entries) {
    if (item?.conflict_group && groups.has(item.conflict_group)) conflict = true;
    if (item?.conflict_group) groups.add(item.conflict_group);
  }
  for (const entry of entries) {
    pending ||= !!entry.pending;
    const mod = entry.item?.modifiers;
    if (!mod || conflict) {
      partial = true;
      continue;
    }
    if (mod.scope === "unverified") {
      excludedEffects.push(entry.name);
      if (!mod.stats_confirmed) partial = true;
      continue;
    }
    if (mod.scope !== "passive" && mod.scope !== "partial") continue;
    for (const key of Object.keys(mod.attributes) as (keyof typeof attributes)[]) {
      attributes[key] = (attributes[key] ?? 0) + mod.attributes[key]!;
    }
    rate *= mod.equip_load_rate ?? 1;
    for (const key of Object.keys(resources) as (keyof typeof resources)[]) resources[key] *= mod[key] ?? 1;
    for (const [key, value] of Object.entries(mod.resistances)) resistances[key] = (resistances[key] ?? 0) + value!;
    for (const [key, value] of Object.entries(pvp ? mod.damage_rates_pvp : mod.damage_rates_pve)) {
      negation[key] = (negation[key] ?? 1) * value!;
    }
  }
  const defense: DefenseSet["bonus"] = {negation, resistances, pending, partial, excludedEffects};
  return {attributes, negation, defense, partial, pending, rate, resources, conflict};
}

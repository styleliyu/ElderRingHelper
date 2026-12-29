const attributes = ["strength", "dexterity", "intelligence", "faith", "arcane", "vigor", "mind", "endurance"] as const;
const damage = ["physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy"];
const resistance = ["poison", "scarlet_rot", "bleed", "frost", "sleep", "madness", "death_blight"];

export interface WearableModifiers {
  traits: {
    label: string; condition: string | null; value: number | null; pvp: number | null;
    unit: "percent" | "points" | "slots" | "text"; cost: boolean;
  }[];
  attributes: Partial<Record<typeof attributes[number], number>>;
  equip_load_rate: number | null;
  damage_rates_pve: Partial<Record<string, number>>;
  damage_rates_pvp: Partial<Record<string, number>>;
  resistances: Partial<Record<string, number>>;
  poise_damage_rate: number | null;
  hp_rate: number | null;
  fp_rate: number | null;
  stamina_rate: number | null;
  scope: "passive" | "partial" | "conditional" | "unverified" | "none";
  stats_confirmed?: boolean;
}

export interface WearableItem {
  entity_id: string;
  entity_type: "armor" | "talisman";
  source_revision: string;
  armor_slot: "head" | "body" | "arms" | "legs" | null;
  conflict_group: number | null;
  conflicts: {entity_id: string; name: string; name_en: string | null}[];
  description: string | null;
  modifiers: WearableModifiers;
}

export function wearableId(id: string) {
  return typeof id === "string" && /^er:(protector|accessory):[1-9]\d{0,9}$/.test(id);
}

function positive(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) && value > 0;
}

function validFields(values: unknown, keys: readonly string[], factor = false) {
  return !!values && typeof values === "object" && !Array.isArray(values) &&
    Object.entries(values).every(([key, v]) => keys.includes(key) && (factor ? positive(v) : Number.isSafeInteger(v)));
}

function validItem(item: WearableItem) {
  const mod = item.modifiers;
  const armor = item.entity_id.startsWith("er:protector:");
  if (item.entity_type !== (armor ? "armor" : "talisman")
    || (armor ? !["head", "body", "arms", "legs"].includes(item.armor_slot ?? "") : item.armor_slot !== null)
    || typeof item.source_revision !== "string" || !/^sha256:[a-f0-9]{64}$/.test(item.source_revision)
    || (item.conflict_group !== null && (armor || !Number.isSafeInteger(item.conflict_group) || item.conflict_group <= 0))
    || (item.description !== null && typeof item.description !== "string")
    || !Array.isArray(item.conflicts) || (item.conflicts.length && !item.conflict_group)) return false;
  const seen = new Set([item.entity_id]);
  for (const other of item.conflicts) {
    if (!wearableId(other?.entity_id) || !other.entity_id.startsWith("er:accessory:") || seen.has(other.entity_id)
      || typeof other.name !== "string" || !other.name.trim() || (other.name_en !== null && typeof other.name_en !== "string")) return false;
    seen.add(other.entity_id);
  }
  return validWearableModifiers(mod);
}

export function validWearableModifiers(mod: WearableModifiers): boolean {
  return !!mod && ["passive", "partial", "conditional", "unverified", "none"].includes(mod.scope)
    && (mod.stats_confirmed == null || typeof mod.stats_confirmed === "boolean")
    && Array.isArray(mod.traits) && mod.traits.every(trait =>
      typeof trait?.label === "string" && trait.label.trim()
      && (trait.condition === null || typeof trait.condition === "string")
      && (trait.value === null || Number.isFinite(trait.value))
      && (trait.pvp === null || Number.isFinite(trait.pvp))
      && ["percent", "points", "slots", "text"].includes(trait.unit) && typeof trait.cost === "boolean")
    && validFields(mod.attributes, attributes) && validFields(mod.resistances, resistance)
    && validFields(mod.damage_rates_pve, damage, true) && validFields(mod.damage_rates_pvp, damage, true)
    && [mod.equip_load_rate, mod.poise_damage_rate, mod.hp_rate, mod.fp_rate, mod.stamina_rate]
      .every(value => value === null || positive(value))
    && (!mod.stats_confirmed || (mod.scope === "unverified" && !Object.keys(mod.attributes).length
      && [mod.equip_load_rate, mod.hp_rate, mod.fp_rate, mod.stamina_rate].every(value => value === null)));
}

export function wearableBatch(raw: unknown, build: string, ids: readonly string[]) {
  const data = raw as { dataset_id: string; build_id: string; game_version: string; context: string;
    items: WearableItem[]; equip_load_curve?: number[] | null };
  if (!data || data.dataset_id !== "eldenring" || data.build_id !== build || data.game_version !== "1.17.1"
    || data.context !== "shared" || !Array.isArray(data.items)) return;
  const items = new Map<string, WearableItem>();
  for (const item of data.items) {
    if (!ids.includes(item?.entity_id) || items.has(item.entity_id) || !validItem(item)) return;
    items.set(item.entity_id, item);
  }
  const values = data.equip_load_curve;
  const curve = Array.isArray(values) && values.length === 99
    && values.every((v, i) => positive(v) && (!i || v >= values[i - 1]!)) ? values : undefined;
  return { items, curve };
}

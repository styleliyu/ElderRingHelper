import { enchantmentGroup } from "./api/enchantment-medium";
import { AFFINITY_LABELS_ZH } from "./i18n";

export interface CompareSlot {
  dataset: string;
  id: string;
  label?: string;
  type?: string;
  upgrade?: number;
  affinity?: string;
  phase?: number;
  context?: "shared" | "pve" | "pvp";
  setup?: { build: string; ash: string; coating: string };
}

export interface ComparisonEntry extends Omit<CompareSlot, "dataset" | "label"> {
  dataset?: string;
  label: string;
}

export type Slots = [CompareSlot | null, CompareSlot | null];

// The URL carries a member ID, not its type. Shields and weapons share the
// same ID namespace; confirmComparisonSetup checks the loaded entry as well.
export function validSetup(slot: CompareSlot): slot is CompareSlot & {
  setup: NonNullable<CompareSlot["setup"]>; upgrade: number; affinity: string;
} {
  const setup = slot.setup;
  return !!setup && slot.dataset === "eldenring" && /^er:weapon:[1-9]\d{0,9}$/.test(slot.id)
    && (slot.type === undefined || slot.type === "weapon" || (slot.type === "shield" && !setup.coating))
    && slot.phase === undefined && slot.context === "shared"
    && slot.upgrade != null && Number.isSafeInteger(slot.upgrade) && slot.upgrade >= 0 && slot.upgrade <= 25
    && typeof slot.affinity === "string" && Object.hasOwn(AFFINITY_LABELS_ZH, slot.affinity)
    && Object.keys(setup).every(key => ["build", "ash", "coating"].includes(key))
    && typeof setup.build === "string" && /^[A-Za-z0-9._-]{1,96}$/.test(setup.build)
    && typeof setup.ash === "string" && (!setup.ash || /^er:gem:[1-9]\d{0,9}$/.test(setup.ash))
    && typeof setup.coating === "string" && (!setup.coating || !!enchantmentGroup(setup.coating))
    && Boolean(setup.ash || setup.coating);
}

export function setupParams(slot: CompareSlot): URLSearchParams {
  const params = new URLSearchParams();
  if (slot.setup && validSetup(slot)) {
    params.set("setup", slot.setup.build);
    if (slot.setup.ash) params.set("ash", slot.setup.ash);
    if (slot.setup.coating) params.set("coating", slot.setup.coating);
  }
  return params;
}

export function normalizeDatasetParam(value: string | null | undefined, fallback = "eldenring"): string {
  const raw = value?.trim().toLowerCase();
  if (raw === "vanilla" || raw === "base") return "eldenring";
  return raw && /^[a-z][a-z0-9-]{0,47}$/.test(raw) ? raw : fallback;
}

export function compareHash(entries: (ComparisonEntry | CompareSlot | null)[], defaultDataset = "eldenring"): string {
  const slot = (item?: ComparisonEntry | CompareSlot | null) => item?.id.trim()
    ? { ...item, dataset: item.dataset || defaultDataset } : null;
  return compareSlotsHash([slot(entries[0]), slot(entries[1])]);
}

export function compareSlotsHash(slots: Slots): string {
  const params = new URLSearchParams();
  for (const index of [0, 1] as const) {
    const slot = slots[index];
    if (!slot) continue;
    const key = index ? "r" : "l";
    params.set(key + "_ds", slot.dataset);
    params.set(key, slot.id);
    if (slot.upgrade != null) params.set(key + "_upgrade", String(slot.upgrade));
    if (slot.affinity) params.set(key + "_affinity", slot.affinity);
    if (slot.phase) params.set(key + "_phase", String(slot.phase));
    if (slot.context) params.set(key + "_context", slot.context);
    if (slot.setup) for (const [name, value] of setupParams(slot)) params.set(key + "_" + name, value);
  }
  return params.size ? "#/compare?" + params : "#/compare";
}

function boundedIndex(raw: string | null, max: number): number | undefined {
  if (!raw || !/^\d+$/.test(raw)) return;
  const value = Number(raw);
  return value <= max ? value : undefined;
}

export function parseCompareSlots(query: URLSearchParams, defaultDataset: string): Slots {
  const legacy = !query.get("l")?.trim() && !query.get("r")?.trim();
  const ids = query.getAll("id").map(value => value.trim()).filter(Boolean);
  const parse = (key: "l" | "r"): CompareSlot | null => {
    const id = legacy ? ids[key === "l" ? 0 : 1] : query.get(key)?.trim();
    if (!id) return null;
    const source = !legacy && query.get(key + "_ds")?.trim();
    // Never reinterpret an explicit foreign identity inside the active dataset.
    const dataset = source ? normalizeDatasetParam(source, "") : defaultDataset;
    if (!dataset) return null;
    const upgrade = boundedIndex(query.get(key + "_upgrade"), 25);
    const phase = boundedIndex(query.get(key + "_phase"), 999);
    const affinity = query.get(key + "_affinity")?.trim();
    const context = query.get(key + "_context") ?? query.get("context");
    const slot: CompareSlot = {
      dataset, id,
      ...(upgrade !== undefined ? { upgrade } : {}),
      ...(affinity && affinity.length <= 40 ? { affinity } : {}),
      ...(phase ? { phase } : {}),
      ...(context === "shared" || context === "pve" || context === "pvp" ? { context } : {}),
    };
    const build = query.get(key + "_setup");
    if (build && !legacy && query.get(key + "_ds") === "eldenring" && query.get(key) === id
        && query.get(key + "_context") === "shared" && !query.has(key + "_phase")
        && query.get(key + "_upgrade") === String(upgrade) && query.get(key + "_affinity") === affinity
        && ["", "_ds", "_context", "_upgrade", "_affinity", "_setup", "_ash", "_coating"]
          .every(suffix => query.getAll(key + suffix).length <= 1)) {
      slot.setup = { build, ash: query.get(key + "_ash") ?? "", coating: query.get(key + "_coating") ?? "" };
      if (!validSetup(slot)) delete slot.setup;
    }
    return slot;
  };
  return [parse("l"), parse("r")];
}

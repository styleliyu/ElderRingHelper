export interface CompareSlot {
  dataset: string;
  id: string;
  label?: string;
  type?: string;
  upgrade?: number;
  affinity?: string;
  phase?: number;
  context?: "shared" | "pve" | "pvp";
}

export interface ComparisonEntry extends Omit<CompareSlot, "dataset" | "label"> {
  dataset?: string;
  label: string;
}

export type Slots = [CompareSlot | null, CompareSlot | null];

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
    return {
      dataset, id,
      ...(upgrade !== undefined ? { upgrade } : {}),
      ...(affinity && affinity.length <= 40 ? { affinity } : {}),
      ...(phase ? { phase } : {}),
      ...(context === "shared" || context === "pve" || context === "pvp" ? { context } : {}),
    };
  };
  return [parse("l"), parse("r")];
}

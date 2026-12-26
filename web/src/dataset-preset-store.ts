import { datasetIds } from "./dataset-selection";

const KEY = "elden-rag:dataset-presets:v1";
export const NAME_LIMIT = 24;
export type Preset = { name: string; ids: string[] };
type PresetState = { rows: Preset[]; persistent: boolean; raw?: string | null; invalid?: number };

export function nameKey(name: string): string {
  return name.trim().normalize("NFKC").toLowerCase();
}

export function validPreset(value: unknown): value is Preset {
  if (!value || typeof value !== "object") return false;
  const { name, ids } = value as Partial<Preset>;
  if (typeof name !== "string" || !name.trim() || name.length > NAME_LIMIT || !Array.isArray(ids) || ids.length < 2) return false;
  // Reject a damaged combination as a whole. Dropping an ID would change its meaning.
  const clean = datasetIds(ids);
  return clean.length === ids.length && clean.every((id, index) => ids[index] === id);
}

let temporary: Preset[] | undefined;

export function loadPresets(): PresetState {
  if (temporary) return { rows: temporary, persistent: false };
  try {
    const raw = window.localStorage.getItem(KEY);
    const data: unknown = JSON.parse(raw ?? "[]");
    if (Array.isArray(data)) {
      const rows = data.filter(validPreset);
      return { rows, persistent: rows.length === data.length, raw, invalid: data.length - rows.length };
    }
  } catch { /* Storage can be disabled or unreadable. */ }
  return { rows: [], persistent: false };
}

export function savePresets(rows: Preset[], persistent: boolean): boolean {
  if (persistent) {
    try {
      window.localStorage.setItem(KEY, JSON.stringify(rows));
      return true;
    } catch { /* Keep the edits when switching routes or languages on this page. */ }
  }
  temporary = rows;
  return false;
}

function replaceStored(current: PresetState, value: string | null): boolean {
  if (!current.persistent || temporary) return false;
  try {
    const storage = window.localStorage;
    if (storage.getItem(KEY) !== current.raw) return false;
    if (value === null) storage.removeItem(KEY);
    else storage.setItem(KEY, value);
    return true;
  } catch { return false; }
}

export function mergePresets(presets: readonly Preset[]) {
  const previous = loadPresets();
  const names = new Set(previous.rows.map(row => nameKey(row.name)));
  const additions = presets.filter(row => {
    if (!validPreset(row) || names.has(nameKey(row.name))) return false;
    names.add(nameKey(row.name));
    return true;
  });
  const after = JSON.stringify([...previous.rows, ...additions]);
  const failed = additions.length > 0 && !replaceStored(previous, after);
  let pending = new Set(failed ? [] : additions.map(row => JSON.stringify(row)));
  const undo = () => {
    const latest = loadPresets();
    if (!latest.persistent) return { removed: 0, changed: 0, remaining: pending.size };
    const matches = new Set<string>();
    const kept = latest.rows.filter(row => {
      const key = JSON.stringify(row);
      if (!pending.has(key) || matches.has(key)) return true;
      matches.add(key);
      return false;
    });
    const changed = pending.size - matches.size;
    // Restore exact prior bytes if possible. Keep unrelated or edited presets from newer tabs.
    const prior = latest.raw === after ? previous.raw ?? null : JSON.stringify(kept);
    if (matches.size && !replaceStored(latest, prior)) {
      pending = matches;
      return { removed: 0, changed, remaining: pending.size };
    }
    pending.clear();
    return { removed: matches.size, changed, remaining: 0 };
  };
  return { added: pending.size, failed, undo };
}

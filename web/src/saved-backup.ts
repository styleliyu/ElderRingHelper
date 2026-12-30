import { datasetIds, linkedDatasets } from "./dataset-selection";
import { loadPresets, mergePresets, nameKey, NAME_LIMIT, validPreset, type Preset } from "./dataset-preset-store";
import type { SavedLibrary, SavedRecord } from "./saved";
import { NOTE_LIMIT } from "./saved-progress";
import { savedSearch } from "./saved-query";
import { CATEGORIES } from "./search/categories";
import { GROUP_SIZE, groupSize } from "./search/multi-state";
import { CATALOG_FILTER_KEYS, CATALOG_SORTS, ENTITY_TYPES, parseSearchState, validateSearchState } from "./search/state";

export const BACKUP_LIMIT = 2 * 1024 * 1024;
export const RECORD_LIMIT = 5000;
const FORMAT = "elden-rag:saved";
const VERSION = 3;
const entryTypes = new Set<string>([...ENTITY_TYPES.map(([type]) => type), "spell"]);
const repeatable = new Set<string>([...CATALOG_FILTER_KEYS, "type", "types", "numeric", "ignore"]);
const textFilters = new Set(["q", "theme", "subtype", "relation", "region", "location", "acquisition_type", "stat_field"]);
const allowedValues = new Map<string, readonly string[]>([
  ["type", [...entryTypes]], ["types", [...entryTypes]], ["category", CATEGORIES.map(([id]) => id)],
  ["scope", ["all", "base", "dlc"]], ["context", ["any", "default_pve", "shared", "pve", "pvp"]],
  ["mod_diff", ["all", "added", "modified", "changed", "unchanged", "partial"]],
  ["mode", ["visual", "name"]], ["effect_match", ["all", "any"]], ["sort", CATALOG_SORTS],
  ["all", ["1"]], ["illustrated", ["1"]], ["auto", ["0"]],
]);
const reserved = new Set(["__proto__", "prototype", "constructor"]);

type PresetPlan = { additions: Preset[]; duplicates: number; conflicts: number; skipped: number; blocked: boolean };
export type SavedPlan = { additions: SavedRecord[]; duplicates: number; skipped: number; presets?: PresetPlan };

export class BackupError extends Error {
  constructor(readonly code: "size" | "count" | "format" | "version") { super(code); }
}

function fieldsOnly(value: unknown, keys: readonly string[]): value is Record<string, unknown> {
  return !!value && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype
    && Object.keys(value).every(key => keys.includes(key));
}

function validDataset(id: unknown): id is string {
  return typeof id === "string" && !reserved.has(id) && datasetIds([id])[0] === id;
}

function plainText(value: unknown, limit: number): value is string {
  return typeof value === "string" && !!value.trim() && value.length <= limit && !reserved.has(value)
    && !/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\ud800-\udfff\ufffd\\]/u.test(value)
    && !/(?:javascript|data|file|blob|https?):|\/\/|[a-z]:\/|(?:^|\s)\.{0,2}\/\S|%[0-9a-f]{2}/i.test(value)
    && !/\b(?:authorization|api[_-]?key|password|token|cookie)\s*[:=]|\b(?:bearer\s+|sk-)[\w.-]{10,}/i.test(value);
}

function validNumeric(encoded: string): boolean {
  if (encoded.length > 320) return false;
  const row: unknown = JSON.parse(encoded);
  if (!fieldsOnly(row, ["field", "operator", "value", "upper"])) return false;
  if (typeof row.field !== "string" || !/^[a-z][\w.-]{0,95}$/i.test(row.field) || row.field.split(".").some(x => reserved.has(x))) return false;
  if (typeof row.value !== "number" || !Number.isFinite(row.value)) return false;
  if (row.operator === "between") {
    return typeof row.upper === "number" && Number.isFinite(row.upper) && row.value <= row.upper;
  }
  return !("upper" in row) && (row.operator === "lt" || row.operator === "eq" || row.operator === "gt");
}

function isPositionKey(key: string): boolean {
  return key === "offset" || key === "show" || key === "per" || key.startsWith("page.");
}

function validFilters(params: URLSearchParams, ids: string[]): boolean {
  if (params.size > 160) return false;
  const per = groupSize(params);
  const seen = new Set<string>();
  for (const [key, value] of params) {
    if (seen.has(key) && !repeatable.has(key)) return false;
    seen.add(key);
    if (isPositionKey(key)) {
      if (key === "per") {
        if (ids.length < 2 || per === GROUP_SIZE) return false;
      } else if (key === "show") {
        if (ids.length < 2 || !ids.includes(value)) return false;
      } else if (key === "offset") {
        if (!/^\d{1,7}$/.test(value) || Number(value) > 1_000_000) return false;
      } else if (!ids.includes(key.slice(5)) || ids.length < 2 || !/^\d{1,6}$/.test(value)
          || Number(value) < 1 || (Number(value) - 1) * per > 1_000_000) return false;
    } else if (key === "numeric") {
      if (!validNumeric(value)) return false;
    } else if (key === "datasets") {
      if (ids.length < 2 || ids.join(",") !== value) return false;
    } else if (key === "cursor") {
      // Older records may contain a session token. Never copy it to the portable record.
      continue;
    } else if (key === "stat_min" || key === "stat_max") {
      if (!value.trim() || !Number.isFinite(Number(value))) return false;
    } else if (allowedValues.has(key)) {
      if (!allowedValues.get(key)?.includes(value)) return false;
    } else if (!(textFilters.has(key) || repeatable.has(key)) || !plainText(value, 512)) return false;
  }
  return !validateSearchState(parseSearchState(params));
}

function validNote(value: unknown): value is string {
  return typeof value === "string" && plainText(value.replace(/\n/g, " "), NOTE_LIMIT);
}

function parseRecord(raw: unknown, version = VERSION): SavedRecord | undefined {
  if (!fieldsOnly(raw, ["dataset", "kind", "id", "label", "entryType", "position", "completed", "note"])) return;
  const { dataset, id, kind, label, entryType, position, completed, note } = raw;
  if ((kind !== "entry" || version < 2) && (completed !== undefined || note !== undefined)) return;
  if (!validDataset(dataset) || !plainText(label, 768) || typeof id !== "string") return;
  if (kind === "entry") {
    if (id.length > 256 || !/^[a-z][a-z0-9_-]*(?::[a-z0-9_@+.-]+)+$/i.test(id) || id.includes("..")) return;
    const [scope, ...parts] = id.split(":");
    if (scope === "er" ? parts.length < 2 : !entryTypes.has(scope!)) return;
    if (parts.some(key => reserved.has(key)) || position !== undefined) return;
    if (entryType !== undefined && (typeof entryType !== "string" || !entryTypes.has(entryType))) return;
    if (completed !== undefined && typeof completed !== "boolean") return;
    if (note !== undefined && !validNote(note)) return;
    return { dataset, item: { kind, id, label, ...(entryType ? { entryType } : {}),
      ...(completed ? { completed } : {}), ...(note ? { note } : {}) } };
  }
  if (kind !== "search" || entryType !== undefined || id.length > 8192 || !/^#\/search(?:\?[^#\s]*)?$/.test(id)) return;
  if (position !== undefined && (typeof position !== "string" || !position || position.length > 1200)) return;
  const query = id.slice("#/search".length);
  decodeURIComponent(query);
  const params = new URLSearchParams(query);
  if (position) {
    decodeURIComponent(position);
    for (const [key, value] of new URLSearchParams(position)) {
      if (!isPositionKey(key)) return;
      params.append(key, value);
    }
  }
  const ids = params.has("datasets") ? linkedDatasets(params) : [dataset];
  if (ids[0] !== dataset || ids.length > 24 || !ids.every(validDataset) || !validFilters(params, ids)) return;
  const item = savedSearch(params, ids);
  return { dataset, item: { ...item, label } };
}

function identity({ dataset, item }: SavedRecord): string {
  return JSON.stringify([dataset, item.kind, item.id]);
}

function portable({ dataset, item }: SavedRecord) {
  const { kind, id, label, entryType, position, completed, note } = item;
  return { dataset, kind, id, label, entryType, position, completed, note };
}

function plan(records: unknown[], existing: SavedRecord[] = [], version = VERSION): SavedPlan {
  if (records.length > RECORD_LIMIT) throw new BackupError("count");
  const seen = new Set(existing.map(identity));
  for (const record of existing) {
    if (record.item.kind !== "search") continue;
    try {
      const normalized = parseRecord(portable(record));
      if (normalized) seen.add(identity(normalized));
    } catch { /* An unreadable legacy route keeps its original storage key. */ }
  }
  const result: SavedPlan = { additions: [], duplicates: 0, skipped: 0 };
  for (const raw of records) {
    let record: SavedRecord | undefined;
    try { record = parseRecord(raw, version); } catch { /* Malformed numeric JSON or percent escapes. */ }
    if (!record) { result.skipped++; continue; }
    const key = identity(record);
    if (seen.has(key)) { result.duplicates++; continue; }
    seen.add(key);
    result.additions.push(record);
  }
  return result;
}

function planPresets(rows: unknown[], existing: Preset[] = []): PresetPlan {
  const seen = new Map(existing.map(row => [nameKey(row.name), row.ids.join(",")]));
  const result: PresetPlan = { additions: [], duplicates: 0, conflicts: 0, skipped: 0, blocked: false };
  for (const raw of rows) {
    if (!fieldsOnly(raw, ["name", "ids"]) || !validPreset(raw)
        || !plainText(raw.name, NAME_LIMIT) || !plainText(raw.name.normalize("NFKC"), NAME_LIMIT)
        || !raw.ids.every(id => validDataset(id) && plainText(id, 48))) {
      result.skipped++;
      continue;
    }
    const key = nameKey(raw.name);
    const members = raw.ids.join(",");
    if (seen.has(key)) {
      if (seen.get(key) === members) result.duplicates++;
      else result.conflicts++;
      continue;
    }
    seen.set(key, members);
    result.additions.push({ name: raw.name, ids: [...raw.ids] });
  }
  return result;
}

function checkSize(text: string): void {
  if (text.length > BACKUP_LIMIT || new TextEncoder().encode(text).byteLength > BACKUP_LIMIT) throw new BackupError("size");
}

export function exportBackup(library: SavedLibrary, includeNotes = false, includePresets = false) {
  let omittedNotes = 0, limited = false;
  const records = library.records(() => { limited = true; }).map(portable);
  for (const record of records) {
    if (!record.note) continue;
    if (includeNotes && validNote(record.note)) continue;
    if (includeNotes) omittedNotes++;
    record.note = undefined;
  }
  const source = includePresets ? loadPresets() : undefined;
  if (records.length + (source?.rows.length ?? 0) > RECORD_LIMIT) throw new BackupError("count");
  const { additions, skipped, duplicates } = plan(records);
  const combinations = planPresets(source?.rows ?? []);
  const presets = combinations.additions;
  const version = presets.length ? VERSION : additions.some(({ item }) => item.completed || item.note) ? 2 : 1;
  const text = JSON.stringify({ format: FORMAT, version, records: additions.map(portable),
    ...(presets.length ? { presets } : {}) }, null, 2);
  checkSize(text);
  return { text, count: additions.length, skipped: skipped + duplicates, omittedNotes, limited,
    presetCount: presets.length, presetsLimited: source?.persistent === false,
    omittedPresets: combinations.skipped + combinations.conflicts + combinations.duplicates + (source?.invalid ?? 0) };
}

export function previewBackup(text: string, library: SavedLibrary): SavedPlan {
  checkSize(text);
  let archive: unknown;
  try { archive = JSON.parse(text); } catch { throw new BackupError("format"); }
  if (!fieldsOnly(archive, ["format", "version", "records", "presets"]) || archive.format !== FORMAT
      || !Array.isArray(archive.records)) throw new BackupError("format");
  if (archive.version === 1 || archive.version === 2) {
    if ("presets" in archive) throw new BackupError("format");
    return plan(archive.records, library.records(), archive.version);
  }
  if (archive.version !== VERSION) throw new BackupError("version");
  if (!Array.isArray(archive.presets)) throw new BackupError("format");
  if (archive.records.length + archive.presets.length > RECORD_LIMIT) throw new BackupError("count");
  const current = loadPresets();
  const presets = planPresets(archive.presets, current.rows);
  if (!current.persistent) {
    presets.blocked = true;
    presets.skipped += presets.additions.length;
    presets.additions = [];
  }
  return { ...plan(archive.records, library.records(), archive.version), presets };
}

export function confirmBackup(preview: SavedPlan, library: SavedLibrary) {
  const current = plan(preview.additions.map(portable), library.records());
  const requested = preview.presets?.additions ?? [];
  if (current.additions.length + requested.length > RECORD_LIMIT) throw new BackupError("count");
  const entries = library.mergeNew(current.additions);
  if (entries.failed || !requested.length) return { ...entries, addedPresets: 0, changedPresets: 0 };
  const presets = mergePresets(planPresets(requested).additions);
  if (presets.failed) {
    const { remaining } = entries.undo();
    return { ...entries, failed: true, added: remaining, addedPresets: 0, changedPresets: 0 };
  }
  const undo = () => {
    const a = entries.undo(), b = presets.undo();
    return { removed: a.removed + b.removed, changed: a.changed + b.changed, remaining: a.remaining + b.remaining };
  };
  return { added: entries.added + presets.added, addedPresets: presets.added,
    changedPresets: requested.length - presets.added, failed: false, undo };
}

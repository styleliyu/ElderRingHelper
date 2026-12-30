import { statusElement } from "./dom";
import { isEn, t } from "./i18n";
import { NOTE_LIMIT, sessionWarning } from "./saved-progress";
import { entryLabel } from "./saved-label";

export { renderSavedPage } from "./saved-page";
export type { SavedPageOptions } from "./saved-context";
export { savedSearch } from "./saved-query";

export type SavedItem = {
  kind: "entry" | "search"; id: string; label: string; entryType?: string; position?: string;
  completed?: boolean; note?: string;
};
export type SavedRecord = { dataset: string; item: SavedItem };

const PREFIX = "elden-rag:saved:v1:";
const POSITION_MARKER = "\n#saved-position:";
const PROGRESS_MARKER = "\u001eprogress:";

function keyFor(dataset: string, item: SavedItem): string {
  return `${PREFIX}${encodeURIComponent(dataset)}:${item.kind}:${item.id}`;
}

function encodeItem(item: SavedItem): string {
  if (item.kind === "entry") {
    const label = item.entryType ? `${item.entryType}\n${item.label}` : item.label;
    if (!item.completed && !item.note) return label;
    return label + PROGRESS_MARKER + JSON.stringify({ completed: item.completed, note: item.note });
  }
  if (item.kind === "search" && item.position) return `${item.label}${POSITION_MARKER}${item.position}`;
  return item.label;
}

function recordFromKey(key: string, value: SavedItem | string | null): SavedRecord | undefined {
  if (!key.startsWith(PREFIX) || !value) return;
  const first = key.indexOf(":", PREFIX.length);
  const second = key.indexOf(":", first + 1);
  if (first <= PREFIX.length || second <= first + 1) return;
  let dataset: string;
  try { dataset = decodeURIComponent(key.slice(PREFIX.length, first)); } catch { return; }
  if (typeof value !== "string") return { dataset, item: value };
  const kind = key.slice(first + 1, second);
  const id = key.slice(second + 1);
  if (!id || (kind !== "entry" && kind !== "search")) return;
  if (kind === "search") {
    if (id !== "#/search" && !id.startsWith("#/search?")) return;
    const marker = value.lastIndexOf(POSITION_MARKER);
    const label = marker < 0 ? value : value.slice(0, marker);
    const position = marker < 0 ? "" : value.slice(marker + POSITION_MARKER.length);
    if (label) return { dataset, item: { kind, id, label, ...(position ? { position } : {}) } };
    return;
  }
  const [stored, progress] = value.split(PROGRESS_MARKER, 2);
  if (!stored) return;
  const separator = stored.indexOf("\n");
  const entryType = separator < 0 ? "" : stored.slice(0, separator);
  const label = stored.slice(separator + 1);
  if (!label) return;
  const item: SavedItem = { kind, id, label, ...(entryType ? { entryType } : {}) };
  if (progress) {
    try {
      const metadata = JSON.parse(progress);
      if (metadata?.completed === true) item.completed = true;
      if (typeof metadata?.note === "string" && metadata.note && metadata.note.length <= NOTE_LIMIT) item.note = metadata.note;
    } catch { /* Keep the original bookmark if its optional metadata is damaged. */ }
  }
  return { dataset, item };
}

function stored(key: string) {
  try { return window.localStorage.getItem(key); } catch { return; }
}

export class SavedLibrary {
  private readonly temporary = new Map<string, { item: SavedItem | null; before: string | null }>();
  private readonly writers = new Map<string, symbol>();

  records(unavailable?: () => void): SavedRecord[] {
    const records: SavedRecord[] = [];
    const add = (key: string) => {
      const value = this.read(key);
      if (value === undefined) return unavailable?.();
      const record = recordFromKey(key, value);
      if (record) records.push(record);
    };
    try {
      const storage = window.localStorage;
      for (let i = 0; i < storage.length; i++) {
        const key = storage.key(i);
        if (!key?.startsWith(PREFIX) || this.temporary.has(key)) continue;
        add(key);
      }
    } catch { unavailable?.(); }
    for (const key of this.temporary.keys()) add(key);
    return records;
  }

  list(dataset: string): SavedItem[] {
    return this.records().filter(record => record.dataset === dataset).map(record => record.item);
  }

  countsByDataset(): Map<string, number> {
    const counts = new Map<string, number>();
    for (const { dataset } of this.records()) counts.set(dataset, (counts.get(dataset) ?? 0) + 1);
    return counts;
  }

  private read(key: string) {
    const current = stored(key);
    const pending = this.temporary.get(key);
    if (pending) {
      if (current === undefined || current === pending.before) return pending.item;
      this.temporary.delete(key);
    }
    return current;
  }

  has(dataset: string, item: SavedItem): boolean {
    return this.read(keyFor(dataset, item)) != null;
  }

  // Only null confirms the bookmark is absent. A read error must not authorize an overwrite.
  get(dataset: string, item: SavedItem) {
    const key = keyFor(dataset, item);
    const value = this.read(key);
    return value == null ? value : recordFromKey(key, value)?.item;
  }

  set(dataset: string, item: SavedItem, saved: boolean, persist = true): boolean {
    const key = keyFor(dataset, item);
    this.writers.delete(key);
    if (persist) {
      try {
        if (saved) window.localStorage.setItem(key, encodeItem(item));
        else window.localStorage.removeItem(key);
        this.temporary.delete(key);
        return true;
      } catch { /* Retain the change until storage recovers or a newer version arrives. */ }
    }
    this.temporary.set(key, { item: saved ? item : null, before: persist ? stored(key) ?? null : null });
    return false;
  }

  private trackedWrites() {
    const batch = Symbol();
    const pending = new Map<string, { before: string | null; after: string }>();
    const write = (key: string, before: string | null, after: string) => {
      window.localStorage.setItem(key, after);
      this.writers.set(key, batch);
      pending.set(key, { before, after });
    };
    const undo = () => {
      let restored = 0;
      let changed = 0;
      for (const [key, { before, after }] of pending) {
        try {
          if (this.writers.get(key) === batch && window.localStorage.getItem(key) === after) {
            if (before === null) window.localStorage.removeItem(key);
            else window.localStorage.setItem(key, before);
            restored++;
          } else changed++;
          if (this.writers.get(key) === batch) this.writers.delete(key);
          pending.delete(key);
        } catch { /* Keep failed writes available for another undo attempt. */ }
      }
      return { restored, changed, remaining: pending.size };
    };
    return { write, undo, get count() { return pending.size; } };
  }

  markProgress(records: readonly SavedRecord[], completed: boolean) {
    const writes = this.trackedWrites();
    const seen = new Set<string>();
    let changed = 0, failed = 0;
    for (const { dataset, item } of records) {
      if (item.kind !== "entry" || !!item.completed === completed) continue;
      const key = keyFor(dataset, item);
      if (seen.has(key)) continue;
      seen.add(key);
      if (this.temporary.has(key)) { failed++; continue; }
      try {
        const before = encodeItem(item);
        // Never resurrect a deleted bookmark or overwrite a newer note from another tab.
        if (window.localStorage.getItem(key) !== before) { changed++; continue; }
        const after = encodeItem({ ...item, completed: completed || undefined });
        writes.write(key, before, after);
      } catch { failed++; }
    }
    return { updated: writes.count, changed, failed, undo: writes.undo };
  }

  mergeNew(records: readonly SavedRecord[]) {
    const writes = this.trackedWrites();
    const undo = () => {
      const { restored, changed, remaining } = writes.undo();
      return { removed: restored, changed, remaining };
    };
    try {
      const storage = window.localStorage;
      for (const { dataset, item } of records) {
        const key = keyFor(dataset, item);
        if (this.temporary.has(key) || storage.getItem(key) !== null) continue;
        writes.write(key, null, encodeItem(item));
      }
      return { added: writes.count, failed: false, undo };
    } catch {
      undo();
      return { added: writes.count, failed: true, undo };
    }
  }
}

export function savedToggle(library: SavedLibrary, dataset: string, getItem: () => SavedItem): HTMLElement {
  const control = document.createElement("span");
  control.className = "save-control";
  control.dataset.dataset = dataset;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--quiet save-toggle";
  const status = statusElement("small");
  const update = (): void => {
    const item = getItem();
    const selected = library.has(dataset, item);
    const label = item.kind === "search" ? t("保存筛选", "Save filter") : t("收藏", "Save");
    button.textContent = selected ? (item.kind === "search" ? t("已保存", "Saved") : t("已收藏", "Saved")) : label;
    const title = item.kind === "entry" ? entryLabel(item.id, item.label) : item.label;
    button.setAttribute("aria-label", `${label}${isEn() ? ": " : "："}${title}`);
    button.setAttribute("aria-pressed", String(selected));
  };
  button.onclick = () => {
    const item = getItem();
    const saved = button.getAttribute("aria-pressed") !== "true";
    const current = library.get(dataset, item);
    if (!!current === saved) {
      status.textContent = t("请核对收藏状态后重试", "Check the saved state and retry.");
      return update();
    }
    const persisted = library.set(dataset, item, saved, current !== undefined);
    status.textContent = sessionWarning(persisted);
    control.dispatchEvent(new CustomEvent("savedchange", { bubbles: true, detail: { kind: item.kind, id: item.id } }));
    update();
  };
  control.addEventListener("refreshsaved", update);
  control.append(button, status);
  update();
  return control;
}

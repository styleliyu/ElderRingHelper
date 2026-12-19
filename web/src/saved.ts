import { entryHash } from "./router";
import { ENTITY_TYPE_LABELS_EN, isEn, t } from "./i18n";
import { ENTITY_TYPES, parseSearchState, searchHash } from "./search/state";

export type SavedItem = { kind: "entry" | "search"; id: string; label: string; entryType?: string };

const PREFIX = "elden-rag:saved:v1:";

export class SavedLibrary {
  private temporary = new Map<string, SavedItem | null>();

  private prefix(dataset: string): string {
    return `${PREFIX}${encodeURIComponent(dataset)}:`;
  }

  private key(dataset: string, item: SavedItem): string {
    return `${this.prefix(dataset)}${item.kind}:${item.id}`;
  }

  list(dataset: string): SavedItem[] {
    const prefix = this.prefix(dataset);
    const entries = new Map<string, SavedItem>();
    try {
      const storage = window.localStorage;
      for (let i = 0; i < storage.length; i++) {
        const key = storage.key(i);
        if (!key?.startsWith(prefix)) continue;
        const kind = key.slice(prefix.length, key.indexOf(":", prefix.length));
        if (kind !== "entry" && kind !== "search") continue;
        const id = key.slice(prefix.length + kind.length + 1);
        const stored = storage.getItem(key);
        const separator = kind === "entry" ? stored?.indexOf("\n") ?? -1 : -1;
        const entryType = separator >= 0 ? stored?.slice(0, separator) : undefined;
        const label = separator >= 0 ? stored?.slice(separator + 1) : stored;
        if (id && label && (kind !== "search" || id === "#/search" || id.startsWith("#/search?"))) {
          entries.set(key, { kind, id, label, ...(entryType ? { entryType } : {}) });
        }
      }
    } catch { /* Session-only changes remain available when storage is blocked. */ }
    for (const [key, item] of this.temporary) {
      if (!key.startsWith(prefix)) continue;
      if (item) entries.set(key, item); else entries.delete(key);
    }
    return [...entries.values()];
  }

  has(dataset: string, item: SavedItem): boolean {
    const key = this.key(dataset, item);
    if (this.temporary.has(key)) return this.temporary.get(key) !== null;
    try { return window.localStorage.getItem(key) !== null; } catch { return false; }
  }

  set(dataset: string, item: SavedItem, saved: boolean): boolean {
    const key = this.key(dataset, item);
    try {
      if (saved) window.localStorage.setItem(key, item.entryType ? `${item.entryType}\n${item.label}` : item.label);
      else window.localStorage.removeItem(key);
      this.temporary.delete(key);
      return true;
    } catch {
      this.temporary.set(key, saved ? item : null);
      return false;
    }
  }
}

export function savedSearch(query: URLSearchParams): SavedItem {
  const state = parseSearchState(query);
  const id = searchHash({ ...state, offset: 0, cursor: undefined });
  const types = ENTITY_TYPES
    .filter(([type]) => state.entityTypes.includes(type))
    .map(([type, label]) => (isEn() ? (ENTITY_TYPE_LABELS_EN[type] ?? label) : label));
  const scopeLabel = state.contentScope === "base"
    ? t("仅本体", "Base Game Only")
    : state.contentScope === "dlc"
      ? t("仅 DLC", "DLC Only")
      : "";
  const label = [state.query, ...types, scopeLabel].filter(Boolean).join(" · ");
  return { kind: "search", id, label: label || (id === "#/search" ? t("全部词条", "All Entries") : t("筛选浏览", "Filtered Browse")) };
}

export function savedToggle(library: SavedLibrary, dataset: string, getItem: () => SavedItem): HTMLElement {
  const control = document.createElement("span");
  control.className = "save-control";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--quiet save-toggle";
  const status = document.createElement("small");
  status.setAttribute("role", "status");
  const update = (): void => {
    const item = getItem();
    const selected = library.has(dataset, item);
    const label = item.kind === "search" ? t("保存筛选", "Save filter") : t("收藏", "Save");
    button.textContent = selected ? (item.kind === "search" ? t("已保存", "Saved") : t("已收藏", "Saved")) : label;
    button.setAttribute("aria-label", `${label}${isEn() ? ": " : "："}${item.label}`);
    button.setAttribute("aria-pressed", String(selected));
  };
  button.onclick = () => {
    const item = getItem();
    const saved = !library.has(dataset, item);
    const persisted = library.set(dataset, item, saved);
    status.textContent = persisted ? "" : t("更改仅在本次使用中生效", "Saved for this session only");
    control.dispatchEvent(new CustomEvent("savedchange", { bubbles: true, detail: item }));
    update();
  };
  control.addEventListener("refreshsaved", update);
  control.append(button, status);
  update();
  return control;
}

const ENTRY_TYPE_LABELS: Record<string, string> = {
  ...Object.fromEntries(ENTITY_TYPES),
  ammo: "箭与弩箭", skill: "战技", npc: "人物与生物", spell: "法术",
};

export function renderSavedPage(host: HTMLElement, library: SavedLibrary, dataset: string,
  compareEntry?: (id: string, label: string) => HTMLElement): void {
  host.replaceChildren();
  const grid = document.createElement("div");
  grid.className = "saved-grid";
  for (const [kind, heading, empty] of [
    ["entry", t("词条", "Entries"), t("还没有收藏的词条", "No saved entries yet")],
    ["search", t("已保存的筛选", "Saved Filters"), t("还没有保存的筛选", "No saved filters yet")],
  ] as const) {
    const section = document.createElement("section");
    section.className = "saved-section";
    const title = document.createElement("h2");
    title.textContent = heading;
    const list = document.createElement("ul");
    const status = document.createElement("p");
    status.className = "muted";
    status.setAttribute("role", "status");
    for (const item of library.list(dataset).filter(item => item.kind === kind)) {
      const row = document.createElement("li");
      const info = document.createElement("div");
      info.className = "saved-item__info";
      const link = document.createElement("a");
      link.className = "saved-item__link";
      link.href = kind === "entry" ? entryHash(item.id) : item.id;
      link.textContent = item.label;
      info.append(link);
      if (kind === "entry" && item.entryType) {
        const badge = document.createElement("span");
        badge.className = "detail-tag";
        badge.textContent = isEn()
          ? (ENTITY_TYPE_LABELS_EN[item.entryType] ?? ENTRY_TYPE_LABELS[item.entryType] ?? item.entryType)
          : (ENTRY_TYPE_LABELS[item.entryType] ?? item.entryType);
        info.append(badge);
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button button--quiet";
      remove.textContent = t("移除", "Remove");
      remove.setAttribute("aria-label", `${t("移除：", "Remove: ")}${item.label}`);
      remove.onclick = () => {
        const next = (row.nextElementSibling ?? row.previousElementSibling)?.querySelector("button");
        const persisted = library.set(dataset, item, false);
        row.remove();
        status.textContent = [list.childElementCount ? "" : empty, persisted ? "" : t("更改仅在本次使用中生效", "Saved for this session only")].filter(Boolean).join(isEn() ? ". " : "。 ");
        if (next) next.focus(); else { title.tabIndex = -1; title.focus(); }
      };
      const actions = document.createElement("div");
      actions.className = "record-actions";
      if (kind === "entry" && item.entryType === "weapon" && compareEntry) actions.append(compareEntry(item.id, item.label));
      actions.append(remove);
      row.append(info, actions);
      list.append(row);
    }
    if (!list.childElementCount) status.textContent = empty;
    section.append(title, list, status);
    grid.append(section);
  }
  host.append(grid);
}

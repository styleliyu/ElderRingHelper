import type { ApiClient } from "./api/client";
import { isComparableType } from "./compare";
import { entryThumbnail, hydrateEntryThumbnails } from "./components/entry-image";
import { entryHash } from "./router";
import { datasetDisplayLabel, ENTITY_TYPE_LABELS_EN, isEn, t } from "./i18n";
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

  countsByDataset(): Map<string, number> {
    const byDataset = new Map<string, Set<string>>();
    const register = (datasetId: string, fullKey: string): void => {
      let bucket = byDataset.get(datasetId);
      if (!bucket) {
        bucket = new Set<string>();
        byDataset.set(datasetId, bucket);
      }
      bucket.add(fullKey);
    };
    const parseDatasetAndKind = (key: string): { datasetId: string; kind: string; id: string } | null => {
      if (!key.startsWith(PREFIX)) return null;
      const rest = key.slice(PREFIX.length);
      const firstColon = rest.indexOf(":");
      if (firstColon <= 0) return null;
      const encodedDs = rest.slice(0, firstColon);
      const afterDs = rest.slice(firstColon + 1);
      const secondColon = afterDs.indexOf(":");
      if (secondColon <= 0) return null;
      const kind = afterDs.slice(0, secondColon);
      if (kind !== "entry" && kind !== "search") return null;
      const id = afterDs.slice(secondColon + 1);
      if (!id) return null;
      try {
        return { datasetId: decodeURIComponent(encodedDs), kind, id };
      } catch {
        return { datasetId: encodedDs, kind, id };
      }
    };
    try {
      const storage = window.localStorage;
      for (let i = 0; i < storage.length; i++) {
        const key = storage.key(i);
        if (!key) continue;
        const parsed = parseDatasetAndKind(key);
        if (!parsed) continue;
        const stored = storage.getItem(key);
        if (!stored) continue;
        if (parsed.kind === "search" && parsed.id !== "#/search" && !parsed.id.startsWith("#/search?")) continue;
        register(parsed.datasetId, key);
      }
    } catch { /* ignore blocked storage */ }
    for (const [key, item] of this.temporary) {
      const parsed = parseDatasetAndKind(key);
      if (!parsed) continue;
      if (item) register(parsed.datasetId, key);
      else byDataset.get(parsed.datasetId)?.delete(key);
    }
    const result = new Map<string, number>();
    for (const [ds, keys] of byDataset) {
      if (keys.size > 0) result.set(ds, keys.size);
    }
    return result;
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

export interface SavedPageOptions {
  onSwitchDataset?: (datasetId: string) => void;
  datasets?: { id: string; label?: string; label_en?: string }[];
}

export function renderSavedPage(
  host: HTMLElement,
  library: SavedLibrary,
  dataset: string,
  compareEntry?: (id: string, label: string, entryType?: string) => HTMLElement,
  api?: Partial<Pick<ApiClient, "entrySummaries" | "entrySummariesWithMissing">>,
  options?: SavedPageOptions,
): () => void {
  host.replaceChildren();
  const controller = new AbortController();
  const thumbTargets: { entityId: string; host: HTMLElement; label: string; row: HTMLLIElement }[] = [];

  const lookupLabel = (dsId: string): string => {
    const found = options?.datasets?.find((d) => d.id === dsId);
    return datasetDisplayLabel(dsId, found?.label, found?.label_en);
  };

  // Context banner: show active dataset and surface saved counts in other datasets.
  const banner = document.createElement("div");
  banner.className = "saved-context-banner";
  const currentNotice = document.createElement("p");
  currentNotice.className = "saved-context-banner__current";
  const currentLabel = lookupLabel(dataset);
  currentNotice.textContent = isEn()
    ? `Showing saved items for: ${currentLabel}`
    : `当前显示：${currentLabel} 的收藏`;
  banner.append(currentNotice);

  const counts = library.countsByDataset();
  const otherDatasets = [...counts.entries()].filter(([dsId, count]) => dsId !== dataset && count > 0);
  if (otherDatasets.length > 0) {
    const othersWrap = document.createElement("div");
    othersWrap.className = "saved-context-banner__others";
    for (const [otherId, count] of otherDatasets) {
      const otherLabel = lookupLabel(otherId);
      const itemWrap = document.createElement("span");
      itemWrap.className = "saved-other-dataset";
      const summaryText = isEn()
        ? `${count} saved in ${otherLabel}`
        : `${otherLabel}中还有 ${count} 条收藏`;
      itemWrap.append(document.createTextNode(`${summaryText} · `));
      if (options?.onSwitchDataset) {
        const switchBtn = document.createElement("button");
        switchBtn.type = "button";
        switchBtn.className = "text-link saved-switch-dataset";
        switchBtn.dataset.targetDataset = otherId;
        switchBtn.textContent = t("切换查看", "Switch");
        switchBtn.onclick = () => options.onSwitchDataset!(otherId);
        itemWrap.append(switchBtn);
      } else {
        const switchLink = document.createElement("a");
        switchLink.className = "text-link saved-switch-dataset";
        switchLink.dataset.targetDataset = otherId;
        const params = new URLSearchParams(typeof window !== "undefined" ? window.location.search : "");
        if (otherId === "eldenring") params.delete("dataset");
        else params.set("dataset", otherId);
        const search = params.size ? `?${params.toString()}` : "";
        switchLink.href = `${typeof window !== "undefined" ? window.location.pathname : ""}${search}#/saved`;
        switchLink.textContent = t("切换查看", "Switch");
        itemWrap.append(switchLink);
      }
      othersWrap.append(itemWrap);
    }
    banner.append(othersWrap);
  }
  host.append(banner);

  const grid = document.createElement("div");
  grid.className = "saved-grid";
  const allCurrentItems = library.list(dataset);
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
    const createEmptyCta = (): HTMLAnchorElement => {
      const link = document.createElement("a");
      link.className = "button button--secondary saved-empty-cta";
      link.href = "#/search";
      link.textContent = t("去浏览与检索词条", "Browse & Search Entries");
      return link;
    };

    for (const item of allCurrentItems.filter(item => item.kind === kind)) {
      const row = document.createElement("li");
      const info = document.createElement("div");
      info.className = "saved-item__info";
      const link = document.createElement("a");
      link.className = "saved-item__link";
      link.href = kind === "entry" ? entryHash(item.id) : item.id;
      link.textContent = item.label;
      info.append(link);
      if (kind === "entry") {
        thumbTargets.push({ entityId: item.id, host: info, label: item.label, row });
      }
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
        const isEmptyNow = list.childElementCount === 0;
        status.textContent = [isEmptyNow ? empty : "", persisted ? "" : t("更改仅在本次使用中生效", "Saved for this session only")].filter(Boolean).join(isEn() ? ". " : "。 ");
        if (isEmptyNow && !section.querySelector(".saved-empty-cta")) {
          section.append(createEmptyCta());
        }
        if (next) next.focus(); else { title.tabIndex = -1; title.focus(); }
      };
      const actions = document.createElement("div");
      actions.className = "record-actions";
      if (kind === "entry" && isComparableType(item.entryType) && compareEntry) actions.append(compareEntry(item.id, item.label, item.entryType));
      actions.append(remove);
      row.append(info, actions);
      list.append(row);
    }
    section.append(title, list, status);
    if (!list.childElementCount) {
      status.textContent = empty;
      section.append(createEmptyCta());
    }
    grid.append(section);
  }
  host.append(grid);
  if (api && typeof api.entrySummariesWithMissing === "function" && thumbTargets.length) {
    const ids = [...new Set(thumbTargets.map((item) => item.entityId))];
    void api.entrySummariesWithMissing(ids, controller.signal).then(({ items, missingIds }) => {
      if (controller.signal.aborted) return;
      const missingSet = new Set(missingIds);
      for (const target of thumbTargets) {
        if (!target.row.parentElement) continue;
        if (missingSet.has(target.entityId)) {
          target.row.classList.add("saved-item--unavailable");
          if (!target.host.querySelector(".saved-item__status")) {
            const badge = document.createElement("span");
            badge.className = "detail-tag saved-item__status";
            badge.textContent = t("当前版本未收录", "Unavailable in this version");
            target.host.append(badge);
          }
          if (!target.host.querySelector(".saved-item__note")) {
            const note = document.createElement("p");
            note.className = "muted saved-item__note";
            note.textContent = t(
              "该词条可能在数据整理或版本更新后已移除，你可以保留记录或点击移除。",
              "This entry may have been removed in a catalog update. You can remove it here.",
            );
            target.host.append(note);
          }
          const compareBtn = target.row.querySelector<HTMLButtonElement>("button.compare-toggle");
          if (compareBtn) {
            compareBtn.disabled = true;
            compareBtn.title = t("当前版本未收录此词条，无法对比", "Unavailable entries cannot be compared");
          }
          continue;
        }
        if (!target.host.querySelector(".entry-thumbnail")) {
          const summary = items.get(target.entityId);
          const thumb = entryThumbnail(summary?.image, target.label, "compact");
          if (thumb) target.host.prepend(thumb);
        }
      }
    }).catch(() => { /* Keep saved entries usable even when summary check fails. */ });
  } else if (api && typeof api.entrySummaries === "function") {
    hydrateEntryThumbnails(thumbTargets, api as Pick<ApiClient, "entrySummaries">, controller.signal);
  }
  return () => controller.abort();
}

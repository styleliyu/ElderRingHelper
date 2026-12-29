import type { ApiClient } from "./api/client";
import { itemTypes } from "./api/map-routes";
import { datasetIds } from "./dataset-selection";
import { button, textLink } from "./dom";
import { t } from "./i18n";
import type { SavedItem, SavedLibrary } from "./saved";
import { backupPanel } from "./saved-backup-panel";
import { mountBatch } from "./saved-batch";
import { mountSavedReading } from "./saved-reading";
import { mountChecklist } from "./saved-checklist";
import { mountLoadout } from "./saved-loadout";
import { mountQuestJournal } from "./quest-journal";
import { attachProgress } from "./saved-progress";
import { renderSavedContext, savedSource, type SavedCompare, type SavedDatasets, type SavedPageOptions } from "./saved-context";
import { savedTypeLabel } from "./saved-query";
import { mountRoutes } from "./saved-routes";
import { element, savedRow, savedText, type SavedRow } from "./saved-row";
import "./saved.css";

type SummaryApi = Partial<Pick<ApiClient, "entrySummaries" | "entrySummariesWithMissing" | "entryDetail" | "datasetId" | "localReader">>;
type SavedApi = SummaryApi & { forDataset?: (datasetId: string) => SummaryApi };

function savedSection(kind: "entry" | "search", title: string) {
  const section = element("section", "saved-section");
  section.dataset.kind = kind;
  const heading = element("header", "saved-section__heading");
  const label = element("h2", "", title);
  heading.append(label);
  const list = element("ul", "saved-items");
  section.append(heading, list);
  return { section, list, heading, label };
}

function reuseKey(owner: string, item: SavedItem): string {
  return JSON.stringify([owner, item.kind, item.id, item.label, item.entryType, item.position, item.note]);
}

function option(label: string, value: string): HTMLOptionElement {
  const item = new Option(label, value);
  item.dataset.label = label;
  return item;
}

function countOptions(select: HTMLSelectElement, counts: Map<string, number>): void {
  for (const item of select.options) {
    const label = item.selected ? item.dataset.label! : `${item.dataset.label} (${counts.get(item.value) ?? 0})`;
    if (item.text !== label) item.text = label;
  }
}

function increment(counts: Map<string, number>, key: string): void {
  counts.set(key, (counts.get(key) ?? 0) + 1);
}

interface SavedView {
  scope: string;
  key?: string;
  top: number;
  keyword: string;
  notesOnly: boolean;
  source: string;
  type: string;
  progress: string;
}

// A traversal can leave before the coalesced history write. Keep that edit with its entry.
const drafts = new WeakMap<object, SavedView>();
const historyEntry = () => window.navigation?.currentEntry ?? history.state;

function filters(onChange: () => void, onReset: () => void, initial?: SavedView) {
  const form = element("form", "saved-filters");
  form.setAttribute("role", "search");
  form.setAttribute("aria-label", t("筛选收藏", "Filter saved items"));
  const search = element("div", "saved-find-field");
  const keyword = element("input", "saved-find");
  keyword.type = "search";
  keyword.autocomplete = "off";
  keyword.spellcheck = false;
  const notesLabel = t("仅查笔记", "Notes only");
  const notes = button(notesLabel, () => {
    setNotesOnly(!notesOnly);
    onChange();
    keyword.focus();
  }, "button button--quiet saved-notes-only");
  notes.setAttribute("aria-label", notesLabel);
  notes.title = t("只搜笔记，也可按状态和资料库筛选", "Search note text only, within the selected progress and library");
  const annotated = element("span", "saved-notes-count");
  notes.append(annotated);
  search.append(keyword, notes);
  let notesOnly = false;
  function setNotesOnly(active: boolean): void {
    notesOnly = active;
    notes.setAttribute("aria-pressed", String(active));
    keyword.placeholder = active ? t("搜索笔记内容", "Search notes") : t("名称、笔记或筛选", "Find saved items");
    keyword.setAttribute("aria-label", active ? t("搜索笔记内容", "Search note text") : t("搜索收藏", "Search saved items"));
  }
  keyword.value = initial?.keyword ?? "";
  setNotesOnly(initial?.notesOnly === true);
  const source = element("select", "saved-source");
  source.setAttribute("aria-label", t("按资料库筛选", "Filter by library"));
  const type = element("select", "saved-type");
  type.setAttribute("aria-label", t("按类别筛选", "Filter by type"));
  const progress = element("select", "saved-status");
  progress.setAttribute("aria-label", t("按完成状态或笔记筛选", "Filter by progress or notes"));
  progress.title = t("「已获得」算作已完成，「想要」算作待完成", "Obtained items count as completed. Wanted items count as pending.");
  progress.append(option(t("所有状态", "All states"), ""), option(t("待完成", "Pending"), "pending"),
    option(t("已完成", "Completed"), "completed"), option(t("有笔记", "With notes"), "notes"),
    option(t("待完成且有笔记", "Pending with notes"), "pending-notes"),
    option(t("已完成且有笔记", "Completed with notes"), "completed-notes"));
  const clear = () => {
    keyword.value = type.value = source.value = progress.value = "";
    setNotesOnly(false);
    onReset();
    keyword.focus();
  };
  const reset = button(t("清除筛选", "Clear filters"), clear, "text-link saved-reset");
  form.onsubmit = event => event.preventDefault();
  keyword.oninput = event => {
    event.stopPropagation();
    if (!(event as InputEvent).isComposing) onChange();
  };
  keyword.addEventListener("compositionend", onChange);
  keyword.onkeydown = event => {
    if (event.key !== "Escape" || !keyword.value || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    event.stopPropagation();
    keyword.value = "";
    onChange();
  };
  source.onchange = type.onchange = progress.onchange = onChange;
  form.append(search, source, type, progress, reset);

  function refresh(rows: SavedRow[], selected: string[], choices?: SavedDatasets): void {
    const previousSource = initial?.source ?? source.value;
    const previousType = initial?.type ?? type.value;
    if (initial) {
      progress.value = initial.progress;
      initial = undefined;
    }
    source.replaceChildren(option(t("所有资料库", "All libraries"), ""));
    const owners = new Set(rows.flatMap(row => row.sources));
    for (const id of selected) {
      if (owners.has(id) || id === previousSource) source.append(option(savedSource(id, choices, selected.indexOf(id) + 1).short, id));
    }
    const types = new Set(rows.map(row => row.filterType));
    if (previousType) types.add(previousType);
    type.replaceChildren(option(t("所有类别", "All types"), ""));
    for (const key of types) {
      const label = key === "search" ? t("已保存的筛选", "Saved filters")
        : key === "other" ? t("未分类", "Unclassified") : savedTypeLabel(key);
      type.append(option(label, key));
    }
    source.value = previousSource;
    type.value = previousType;
    if (source.selectedIndex < 0) source.selectedIndex = 0;
    if (type.selectedIndex < 0) type.selectedIndex = 0;
    source.hidden = selected.length < 2;
    type.hidden = types.size < 2 && !type.value;
    progress.hidden = !progress.value && !rows.some(record => record.item.kind === "entry");
    form.hidden = !rows.length;
  }

  function apply(rows: SavedRow[]) {
    const terms = savedText(keyword.value).split(/\s+/u).filter(Boolean);
    reset.disabled = !terms.length && !notesOnly && !type.value && !source.value && !progress.value;
    const visible = { entry: 0, search: 0, completed: 0 };
    const sources = new Map<string, number>();
    const types = new Map<string, number>();
    const states = new Map<string, number>();
    let noteCount = 0;
    let hasNotes = false;
    for (const record of rows) {
      const item = record.item;
      const state = item.completed ? "completed" : "pending";
      const hasNote = item.kind === "entry" && !!item.note?.trim();
      const matchesSource = !source.value || record.sources.includes(source.value);
      const matchesType = !type.value || record.filterType === type.value;
      const matchesStatus = !progress.value || (item.kind === "entry"
        && (progress.value === state || (hasNote && (progress.value === "notes" || progress.value === `${state}-notes`))));
      const match = record.matches(terms);
      const matchesText = notesOnly ? match.notes : match.any;
      hasNotes ||= hasNote;
      if (match.notes && matchesType && matchesSource && matchesStatus) ++noteCount;
      // Each menu counts matches under the other active filters, including when this menu has no matches.
      if (matchesText && matchesType && matchesStatus) {
        increment(sources, "");
        for (const id of record.sources) increment(sources, id);
      }
      if (matchesText && matchesSource && matchesStatus) {
        increment(types, "");
        increment(types, record.filterType);
      }
      if (matchesText && matchesSource && matchesType) {
        increment(states, "");
        if (item.kind === "entry") increment(states, state);
        if (hasNote) {
          increment(states, "notes");
          increment(states, `${state}-notes`);
        }
      }
      const show = matchesText && matchesSource && matchesType && matchesStatus;
      record.row.toggleAttribute("hidden", !show);
      if (show) {
        visible[item.kind]++;
        if (item.kind === "entry" && item.completed) visible.completed++;
      }
    }
    countOptions(source, sources);
    countOptions(type, types);
    countOptions(progress, states);
    notes.hidden = !hasNotes && !notesOnly;
    annotated.hidden = notesOnly;
    annotated.textContent = notesOnly ? "" : String(noteCount);
    return visible;
  }
  const read = () => ({ keyword: keyword.value, notesOnly, source: source.value, type: type.value, progress: progress.value });
  return { form, refresh, apply, clear, read };
}

export function renderSavedPage(
  host: HTMLElement, library: SavedLibrary, dataset: string, compareEntry?: SavedCompare,
  api?: SavedApi, options: SavedPageOptions = {},
): () => void {
  const controller = new AbortController();
  const { signal } = controller;
  const selected = datasetIds(options.selected ?? []);
  if (!selected.length) selected.push(dataset);
  const page = element("div", "saved-library");
  const banner = element("div", "saved-context-banner");
  const grid = element("div", "saved-grid");
  const sections = {
    entry: savedSection("entry", t("收藏词条", "Saved entries")),
    search: savedSection("search", t("已保存的筛选", "Saved filters")),
  };
  grid.append(sections.entry.section, sections.search.section);
  const progress = element("span", "saved-section__count");
  progress.setAttribute("role", "status");
  sections.entry.label.append(progress);
  const maps = [
    textLink("#/map?saved=all", t("地图看收藏", "Saved on map")),
    textLink("#/map?saved=pending", t("地图看待收集", "Wanted on map")),
  ];
  for (const map of maps) {
    map.dataset.saved = map.hash;
    if (selected.length > 1) map.prepend(t("原版 · ", "Base · "));
    map.title = t("显示原版收藏，忽略列表筛选", "Uses base game saves without list filters");
  }
  const announcement = element("div", "saved-changes");
  announcement.setAttribute("role", "status");
  const failures = element("div", "saved-failures");
  const address = location.hash.split("?")[0] === "#/saved" && location.href;
  const p10Navigation = history.state?.p10Navigation;
  const current = () => !signal.aborted && address === location.href && history.state?.p10Navigation === p10Navigation;
  const saved = drafts.get(historyEntry()) ?? history.state?.savedView;
  const scope = [p10Navigation, dataset, ...selected].join();
  const view: SavedView | undefined = address && saved?.scope === scope && Number.isFinite(saved.top)
    && [saved.keyword, saved.source, saved.type, saved.progress].every(value => typeof value === "string") ? saved : undefined;
  let restore: (() => void) | undefined;
  let timer: number;
  function remember(link?: HTMLAnchorElement): void {
    restore = undefined;
    clearTimeout(timer);
    if (!current()) return;
    const entry = historyEntry();
    const savedView: SavedView = { scope, key: link?.dataset.saved, top: link?.getBoundingClientRect().top ?? 0, ...filtersBar.read() };
    const commit = () => {
      if (!current()) return;
      drafts.delete(entry);
      history.replaceState({ ...history.state, savedView }, "");
    };
    if (link || history.state?.savedView?.key || !entry || typeof entry !== "object") commit();
    else {
      drafts.set(entry, savedView);
      timer = window.setTimeout(commit, 200);
    }
  }
  const pending = new Set(view && api && view.type !== "search" && (view.type || (!view.notesOnly && view.keyword.trim()))
    ? selected.filter(owner => !view.source || owner === view.source) : []);
  const filtersBar = filters(
    () => { pending.clear(); applyFilters(); remember(); },
    () => { pending.clear(); refreshControls(); remember(); },
    view,
  );
  const empty = element("div", "saved-empty");
  empty.setAttribute("role", "status");
  const records: SavedRow[] = [];
  const syncProgress = new WeakMap<SavedRow, () => void>();
  let removed: SavedRow | undefined;
  let choices: SavedDatasets | undefined;
  let registryReady = false;
  let anyAvailable = true;

  function applyFilters(): void {
    const visible = filtersBar.apply(records);
    const base = choices?.find(choice => choice.id === dataset);
    const enabled = dataset === "eldenring" && base?.available === true && base.capabilities?.map_routes === true
      && (!base.release || base.release.dataset === dataset) && (!api?.datasetId || api.datasetId === dataset);
    for (const [index, map] of maps.entries()) {
      const available = enabled && records.some(record => record.owner === dataset && record.item.kind === "entry"
        && !record.row.hidden && !record.row.classList.contains("saved-item--unavailable")
        && (!index || !record.item.completed) && (record.filterType === "other" || !index && record.filterType === "location"
          || itemTypes.some(type => type === record.filterType)));
      if (!available) map.remove();
      else if (!map.parentElement) sections.entry.heading.append(map);
    }
    refreshBatch();
    refreshChecklist(visible.entry);
    refreshRoutes(visible.entry);
    sections.entry.section.hidden = !visible.entry;
    sections.search.section.hidden = !visible.search;
    progress.hidden = !visible.completed;
    progress.textContent = visible.completed ? t(`已完成 ${visible.completed}`, `${visible.completed} completed`) : "";
    grid.hidden = !visible.entry && !visible.search;
    empty.hidden = !grid.hidden;
    empty.classList.toggle("saved-empty--initial", !records.length);
    reading.refresh();
    if (empty.hidden) return;
    empty.replaceChildren();
    if (records.length && pending.size) {
      empty.textContent = t("正在查找收藏…", "Finding saved items…");
      return;
    }
    if (records.length) {
      const reset = button(t("显示全部收藏", "Show all saved items"), filtersBar.clear, "button button--secondary");
      empty.append(element("h2", "", t("没有匹配的收藏", "No matching saved items")), reset);
    } else {
      empty.append(element("h2", "", t("这里还没有收藏", "Nothing saved here yet")));
      if (!anyAvailable) return;
      const browse = element("a", "button button--primary saved-empty-cta", t("浏览图鉴", "Browse entries"));
      browse.href = "#/search";
      empty.append(element("p", "muted", t(
        "可收藏词条和常用筛选。进度与笔记只保存在本机。", "Save entries and filters in the catalog. Progress and notes stay on this device.",
      )), browse);
    }
  }

  function refreshControls(): void {
    filtersBar.refresh(records, selected, choices);
    if (registryReady) refreshLoadout();
    applyFilters();
  }

  function refreshContext(): void {
    anyAvailable = renderSavedContext(banner, dataset, library.countsByDataset(), choices, options.onSwitchDataset, selected);
    refreshControls();
  }

  function removeRecord(record: SavedRow): void {
    const index = records.indexOf(record);
    if (index < 0) return;
    const { owner, item, row, label } = record;
    const next = row.nextElementSibling;
    const persisted = library.set(owner, item, false);
    records.splice(index, 1);
    removed = record;
    row.remove();
    refreshContext();
    page.dispatchEvent(new CustomEvent("savedchange", { bubbles: true, detail: { kind: item.kind, id: item.id } }));
    const undo = button(t("撤销", "Undo"), undefined, "text-link saved-undo");
    const origin = selected.length > 1 ? ` · ${savedSource(owner, choices).short}` : "";
    announcement.replaceChildren(t(`已移除「${label}」`, `Removed “${label}”`) + origin, undo);
    const warning = t("更改仅在本次使用中生效", "Saved for this session only");
    if (!persisted) announcement.append(warning);
    undo.onclick = () => {
      if (removed !== record || signal.aborted) return;
      removed = undefined;
      const restored = library.set(owner, item, true);
      records.splice(index, 0, record);
      sections[item.kind].list.insertBefore(row, next);
      refreshContext();
      page.dispatchEvent(new CustomEvent("savedchange", { bubbles: true, detail: { kind: item.kind, id: item.id } }));
      announcement.textContent = restored ? t("已恢复收藏", "Restored") : warning;
      if (!row.hidden) record.remove.focus();
      else filtersBar.form.querySelector("input")?.focus();
    };
    undo.focus();
  }

  function readRecords(): void {
    const snapshot = library.records();
    const retained = new Map(records.map(row => [reuseKey(row.owner, row.item), row]));
    records.length = 0;
    sections.entry.list.replaceChildren();
    sections.search.list.replaceChildren();
    for (const owner of selected) {
      const added: SavedRow[] = [];
      for (const { dataset: source, item } of snapshot) {
        if (source !== owner) continue;
        let record = retained.get(reuseKey(owner, item));
        if (!record) {
          const row = savedRow(item, owner, selected, owner === dataset ? compareEntry : undefined, options);
          const sync = attachProgress(row, library, () => {
            const focused = row.row.contains(document.activeElement);
            applyFilters();
            if (focused && row.row.hidden) filtersBar.form.querySelector<HTMLSelectElement>(".saved-status")?.focus();
          });
          if (sync) syncProgress.set(row, sync);
          row.remove.onclick = () => removeRecord(row);
          if (choices) row.setSources(choices);
          if (item.kind === "entry") added.push(row);
          record = row;
        } else if (!!record.item.completed !== !!item.completed) {
          if (item.completed) record.item.completed = true;
          else delete record.item.completed;
          syncProgress.get(record)?.();
        }
        sections[item.kind].list.append(record.row);
        records.push(record);
      }
      if (registryReady && added.length) void load(owner, added);
    }
  }
  function reload(): void {
    removed = undefined;
    announcement.replaceChildren();
    readRecords();
    if (registryReady) refreshContext();
    else refreshControls();
    page.dispatchEvent(new CustomEvent("savedchange", { bubbles: true }));
  }
  const tools = element("div", "saved-tools");
  const backup = backupPanel(library, () => choices, reload, signal);
  const refreshBatch = mountBatch(sections.entry.heading, announcement, records, library, () => choices, reload, signal);
  const reading = mountSavedReading(sections.entry.heading, {
    api, library, selected, records, choices: () => choices, signal, current, remember,
  });
  const refreshChecklist = mountChecklist(backup, records, () => choices, signal);
  const refreshRoutes = mountRoutes(backup, records, () => choices, api, signal);
  tools.append(banner, backup);
  const refreshLoadout = mountLoadout(tools, records, dataset, () => choices, api, signal,
    options.workshopBuild, options.tryOn, options.openLoadout);
  options.localTools?.(tools, signal);
  readRecords();
  page.append(tools, element("div", "crafting-list-host"), filtersBar.form, failures, announcement, grid, empty);
  host.replaceChildren(page);
  const available = (link: HTMLAnchorElement) => link.isConnected && link.href && !link.target && !link.closest("[hidden],[download]");
  grid.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey) return;
    const link = event.target;
    if (link instanceof HTMLAnchorElement && link.dataset.saved && available(link)) remember(link);
  }, { signal });

  const link = view?.key && [...maps, ...grid.querySelectorAll<HTMLAnchorElement>("a")].find(a => a.dataset.saved === view.key);
  if (view && link) {
    let lastY = scrollY;
    const stop = (event?: Event) => {
      if ((event?.type === "focusin" && event.target === link) || (event?.type === "scroll" && scrollY === lastY)) return;
      restore = undefined;
    };
    for (const type of ["pointerdown", "touchstart", "wheel", "keydown", "input", "change", "focusin", "scroll"]) {
      addEventListener(type, stop, { capture: true, passive: true, signal });
    }
    // A saved type or translated name may match only after the summaries arrive.
    restore = () => {
      if (!current()) return;
      if (!available(link)) {
        if (maps.includes(link) && registryReady && document.activeElement === document.body) {
          (maps.find(available) ?? page.querySelector<HTMLElement>(records.length ? ".saved-find" : ".saved-empty-cta"))?.focus();
        }
        return;
      }
      const active = document.activeElement;
      if (active === document.body) link.focus({ preventScroll: true });
      else if (active !== link) return stop();
      const rect = link.getBoundingClientRect();
      const shift = rect.top - Math.min(view.top, innerHeight - rect.height);
      if (Math.abs(shift) > 1) scrollTo({ top: Math.max(0, scrollY + shift), behavior: "instant" });
      lastY = scrollY;
    };
  }

  async function load(owner: string, added?: SavedRow[]): Promise<void> {
    const targets = added ?? records.filter(record => record.owner === owner && record.item.kind === "entry");
    if (!added && removed?.owner === owner && removed.item.kind === "entry") targets.push(removed);
    if (!api || !targets.length || !savedSource(owner, choices).available) return;
    try {
      const client = api.forDataset ? api.forDataset(owner) : owner === dataset ? api : undefined;
      if (!client || (client.datasetId && client.datasetId !== owner)) return;
      const ids = targets.map(target => target.item.id);
      const { items, missingIds } = client.entrySummariesWithMissing
        ? await client.entrySummariesWithMissing(ids, signal)
        : { items: await client.entrySummaries?.(ids, signal), missingIds: [] };
      if (signal.aborted || !items) return;
      const missing = new Set(missingIds);
      for (const target of targets) {
        const summary = items.get(target.item.id);
        if (missing.has(target.item.id)) target.unavailable(t("当前版本未收录", "Unavailable in this version"));
        else if (summary) {
          target.applySummary(summary);
          reading.summary(target, summary);
        }
      }
      refreshControls();
    } catch {
      if (signal.aborted || !records.some(row => row.owner === owner && row.item.kind === "entry")) return;
      const name = savedSource(owner, choices).short;
      const notice = element("p", "saved-failure", t(
        `${name}的词条简介暂不可用，仍可查看本机收藏。`,
        `Could not load summaries for ${name}. Your saved items are still available.`,
      ));
      notice.setAttribute("role", "status");
      notice.dataset.dataset = owner;
      const retry = button(t("重试", "Retry"), () => { notice.remove(); void load(owner); }, "text-link");
      notice.append(retry);
      failures.append(notice);
    } finally {
      restore?.();
    }
  }

  function ready(registry?: SavedDatasets): void {
    if (signal.aborted) return;
    registryReady = true;
    choices = registry;
    if (registry) {
      const book = registry.find(item => item.id === dataset && item.available);
      const closeJournal = mountQuestJournal(tools, api, book);
      signal.addEventListener("abort", closeJournal, { once: true });
      for (const record of records) record.setSources(registry);
      removed?.setSources(registry);
    }
    refreshContext();
    for (const owner of selected) void load(owner).then(() => {
      if (pending.delete(owner) && !pending.size && !signal.aborted && grid.hidden) applyFilters();
    });
    if (restore) queueMicrotask(() => restore?.());
  }
  const registry = options.datasets;
  if (registry && "then" in registry) {
    refreshControls();
    void registry.then(ready, () => ready(null));
  } else ready(registry);
  return () => { clearTimeout(timer); controller.abort(); };
}

import type { ApiClient } from "./api/client";
import { datasetIds } from "./dataset-selection";
import { t } from "./i18n";
import type { SavedItem, SavedLibrary } from "./saved";
import { backupPanel } from "./saved-backup-panel";
import { mountBatch } from "./saved-batch";
import { mountChecklist } from "./saved-checklist";
import { attachProgress } from "./saved-progress";
import { renderSavedContext, savedSource, type SavedCompare, type SavedDatasets, type SavedPageOptions } from "./saved-context";
import { savedTypeLabel } from "./saved-query";
import { mountRoutes } from "./saved-routes";
import { element, savedRow, savedText, type SavedRow } from "./saved-row";
import "./saved.css";

type SummaryApi = Partial<Pick<ApiClient, "entrySummaries" | "entrySummariesWithMissing" | "entryDetail" | "datasetId">>;
type SavedApi = SummaryApi & { forDataset?: (datasetId: string) => SummaryApi };

function savedSection(kind: "entry" | "search", title: string) {
  const section = element("section", "saved-section");
  section.dataset.kind = kind;
  const heading = element("h2", "saved-section__heading", title);
  const count = element("span", "saved-section__count");
  const list = element("ul", "saved-items");
  heading.append(count);
  section.append(heading, list);
  return { section, count, list, heading, kind };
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
    const label = `${item.dataset.label} (${counts.get(item.value) ?? 0})`;
    if (item.text !== label) item.text = label;
  }
}

function increment(counts: Map<string, number>, key: string): void {
  counts.set(key, (counts.get(key) ?? 0) + 1);
}

function filters(onChange: () => void, onReset: () => void) {
  const form = element("form", "saved-filters");
  form.setAttribute("role", "search");
  form.setAttribute("aria-label", t("筛选收藏", "Filter saved items"));
  const search = element("div", "saved-find-field");
  const keyword = element("input", "saved-find");
  keyword.type = "search";
  keyword.autocomplete = "off";
  keyword.spellcheck = false;
  const notes = element("button", "saved-notes-only", t("仅查笔记", "Notes only"));
  notes.type = "button";
  notes.setAttribute("aria-label", t("仅查笔记", "Notes only"));
  notes.title = t("仅查笔记内容，可叠加完成状态和资料库", "Search note text only, within the selected progress and library");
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
  setNotesOnly(false);
  notes.onclick = () => {
    setNotesOnly(!notesOnly);
    onChange();
    keyword.focus();
  };
  const source = element("select", "saved-source");
  source.setAttribute("aria-label", t("按资料库筛选", "Filter by library"));
  const type = element("select", "saved-type");
  type.setAttribute("aria-label", t("按类别筛选", "Filter by type"));
  const progress = element("select", "saved-status");
  progress.setAttribute("aria-label", t("按完成状态或笔记筛选", "Filter by progress or notes"));
  progress.title = t("已获得的物品计入已完成，想要的物品计入待完成", "Obtained items count as completed. Wanted items count as pending.");
  progress.append(option(t("所有状态", "All states"), ""), option(t("待完成", "Pending"), "pending"),
    option(t("已完成", "Completed"), "completed"), option(t("有笔记", "With notes"), "notes"),
    option(t("待完成且有笔记", "Pending with notes"), "pending-notes"),
    option(t("已完成且有笔记", "Completed with notes"), "completed-notes"));
  const reset = element("button", "button button--quiet saved-reset", t("清除筛选", "Clear filters"));
  reset.type = "button";
  const clear = () => {
    keyword.value = type.value = source.value = progress.value = "";
    setNotesOnly(false);
    onReset();
    keyword.focus();
  };
  reset.onclick = clear;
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
    const previousSource = source.value;
    const previousType = type.value;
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
        if (item.completed) visible.completed++;
      }
    }
    countOptions(source, sources);
    countOptions(type, types);
    countOptions(progress, states);
    notes.hidden = !hasNotes && !notesOnly;
    annotated.textContent = String(noteCount);
    return visible;
  }
  return { form, refresh, apply, clear };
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
  const count = element("span", "saved-total");
  count.setAttribute("role", "status");
  const announcement = element("div", "saved-changes");
  announcement.setAttribute("role", "status");
  const failures = element("div", "saved-failures");
  const filtersBar = filters(applyFilters, refreshControls);
  const empty = element("div", "saved-empty");
  const records: SavedRow[] = [];
  const syncProgress = new WeakMap<SavedRow, () => void>();
  let removed: SavedRow | undefined;
  let choices: SavedDatasets | undefined;
  let registryReady = false;
  let anyAvailable = true;

  function applyFilters(): void {
    const visible = filtersBar.apply(records);
    refreshBatch();
    refreshChecklist(visible.entry);
    refreshRoutes(visible.entry);
    const n = visible.entry + visible.search;
    count.textContent = t(`${n} / ${records.length} 条`, `${n} of ${records.length} saved`);
    for (const { section, count, kind } of Object.values(sections)) {
      section.hidden = !visible[kind];
      count.textContent = String(visible[kind]);
      if (kind === "entry" && visible.completed) {
        count.append(t(` · 已完成 ${visible.completed}`, ` · ${visible.completed} completed`));
      }
    }
    grid.hidden = n === 0;
    empty.hidden = n > 0;
    if (n) return;
    empty.replaceChildren();
    if (records.length) {
      const reset = element("button", "button button--secondary", t("显示全部收藏", "Show all saved items"));
      reset.type = "button";
      reset.onclick = filtersBar.clear;
      empty.append(element("h2", "", t("没有匹配的收藏", "No matching saved items")), reset);
    } else {
      empty.append(element("h2", "", t("这里还没有收藏", "Nothing saved here yet")));
      if (!anyAvailable) return;
      const browse = element("a", "button button--secondary saved-empty-cta", t("浏览图鉴", "Browse entries"));
      browse.href = "#/search";
      empty.append(element("p", "muted", t(
        "在图鉴中收藏词条，或保存常用的搜索条件。", "Save entries in the catalog or keep a search you use often.",
      )), browse);
    }
  }

  function refreshControls(): void {
    filtersBar.refresh(records, selected, choices);
    applyFilters();
  }

  function refreshContext(): void {
    anyAvailable = renderSavedContext(banner, dataset, library.countsByDataset(), choices, options.onSwitchDataset, selected);
    banner.querySelector(".saved-context-banner__current")?.append(count);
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
    const undo = element("button", "text-link saved-undo", t("撤销", "Undo"));
    undo.type = "button";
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
  const refreshChecklist = mountChecklist(backup, records, () => choices, signal);
  const refreshRoutes = mountRoutes(backup, records, () => choices, api, signal);
  tools.append(banner, backup);
  readRecords();
  page.append(tools, element("div", "crafting-list-host"), filtersBar.form, failures, announcement, grid, empty);
  host.replaceChildren(page);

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
        else if (summary) target.applySummary(summary);
      }
      refreshControls();
    } catch {
      if (signal.aborted || !records.some(row => row.owner === owner && row.item.kind === "entry")) return;
      const name = savedSource(owner, choices).short;
      const notice = element("p", "saved-failure", t(
        `${name} 摘要加载失败，仍可查看本地收藏。`,
        `Could not load summaries for ${name}. Your saved items are still available.`,
      ));
      notice.setAttribute("role", "status");
      notice.dataset.dataset = owner;
      const retry = element("button", "text-link", t("重试", "Retry"));
      retry.type = "button";
      retry.onclick = () => { notice.remove(); void load(owner); };
      notice.append(retry);
      failures.append(notice);
    }
  }

  function ready(registry?: SavedDatasets): void {
    if (signal.aborted) return;
    registryReady = true;
    choices = registry;
    if (registry) {
      for (const record of records) record.setSources(registry);
      removed?.setSources(registry);
    }
    refreshContext();
    for (const owner of selected) void load(owner);
  }
  const registry = options.datasets;
  if (registry && "then" in registry) {
    refreshControls();
    void registry.then(ready, () => ready(null));
  } else ready(registry);
  return () => controller.abort();
}

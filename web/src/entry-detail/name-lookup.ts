import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryIdentity } from "../api/types";
import { compareGroupForType } from "../compare-fields";
import { compareHash } from "../compare-state";
import { entryThumbnail } from "../components/entry-image";
import { datasetShortName, datasetVersion, isGuideDataset } from "../dataset-selection";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash, selectionHref } from "../router";
import type { CatalogResponse } from "../search/catalog";
import { entryTypeLabel } from "./entry-controls";
import { createWorldReading, type ReadingSnapshot } from "./world-reading";
import { currentSlot } from "./world-reading-view";

const key = (text: string) => text.normalize("NFKC").trim().toLowerCase().replace(/\s+/gu, " ");

function node<K extends keyof HTMLElementTagNameMap>(tag: K, name: string, text?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag);
  result.className = name;
  if (text) result.textContent = text;
  return result;
}

function supported(choice: DatasetChoice) {
  return !isGuideDataset(choice) || Boolean(choice.mod_collection);
}

const PAGE_SIZE = 100;
const CONCURRENCY = 3;
const TIMEOUT_MS = 6500;
type CatalogPage = CatalogResponse & { build_id?: string; dataset_id?: string };
class ChangedPage extends Error {}
class LookupTimeout extends Error {}

interface Lookup {
  choice: DatasetChoice;
  state: "unavailable" | "queued" | "loading" | "ready" | "failed";
  section: HTMLElement;
  body: HTMLElement;
  footer: HTMLElement;
  jump: HTMLButtonElement;
  action: HTMLButtonElement;
  ids: Set<string>;
  total?: number;
  build?: string;
  offset: number;
}

async function readPage(source: ApiClient, terms: string[], offset: number, lifetime: AbortSignal): Promise<CatalogPage> {
  const request = new AbortController();
  const cancel = () => request.abort();
  const timeout = window.setTimeout(cancel, TIMEOUT_MS);
  lifetime.addEventListener("abort", cancel, { once: true });
  try {
    return await new Promise<CatalogPage>((resolve, reject) => {
      request.signal.addEventListener("abort", () => reject(new LookupTimeout()), { once: true });
      const body = { exact_names: terms, limit: PAGE_SIZE, ...(offset ? { offset } : {}) };
      source.catalog<CatalogPage>(body, request.signal).then(resolve, reject);
    });
  } finally {
    clearTimeout(timeout);
    lifetime.removeEventListener("abort", cancel);
  }
}

function validate(page: CatalogPage, lookup: Lookup, names: ReadonlySet<string>) {
  const { choice, offset } = lookup;
  if ((page.dataset_id !== undefined && page.dataset_id !== choice.id)
      || !Array.isArray(page.items) || !Number.isSafeInteger(page.total) || page.total < 0
      || page.items.length > PAGE_SIZE || offset + page.items.length > page.total
      || (!page.items.length && page.total > 0)
      || ((offset || page.offset != null) && page.offset !== offset)
      || (offset && (lookup.total !== page.total || !lookup.build || lookup.build !== page.build_id))) {
    throw new ChangedPage();
  }
  const ids = new Set<string>();
  for (const row of page.items) {
    if (!row || typeof row.id !== "string" || !row.id.trim() || typeof row.type !== "string" || !row.type.trim()
        || ![row.name, row.name_en].some(name => typeof name === "string" && names.has(key(name)))
        || ids.has(row.id) || (offset && lookup.ids.has(row.id))) throw new ChangedPage();
    ids.add(row.id);
  }
}

export function addNameLookup(
  host: HTMLElement, entry: EntryIdentity, api: ApiClient, choices: DatasetChoice[], selected: string[],
  lifetime: AbortSignal, snapshot?: ReadingSnapshot,
): HTMLButtonElement | undefined {
  const current = choices.find(choice => choice.id === api.datasetId);
  const multiple = selected.length > 1;
  const others = choices.filter(choice => choice.id !== api.datasetId && (!multiple || selected.includes(choice.id)));
  const terms = [...new Set([entry.name_zh, entry.name_en].flatMap(s => s?.trim() ? [s.trim()] : []))];
  if (!current || !others.length || !terms.length || !api.forDataset || lifetime.aborted) return;
  const title = snapshot ? t("跨库并读", "Read across libraries") : t("查找同名词条", "Find same-name entries");
  const trigger = node("button", "button button--quiet same-name-trigger", title);
  if (snapshot) trigger.title = t("查找同名词条、替换关系，或自选另一个词条", "Find namesakes, replacements or another entry");
  trigger.type = "button";
  trigger.setAttribute("aria-haspopup", "dialog");
  const names = new Set(terms.map(key));
  const currentName = displayEntryNames(entry.name_zh, entry.name_en).primary;
  let active: AbortController | null = null;
  const dialog = node("dialog", "same-name-lookup");
  dialog.setAttribute("aria-label", title);
  const panel = node("div", "same-name-lookup__panel");
  const heading = node("header", "same-name-lookup__heading");
  const close = node("button", "button button--quiet", "×");
  close.type = "button";
  close.setAttribute("aria-label", t("关闭", "Close"));
  heading.append(node("h2", "", currentName), close);
  const info = node("p", "muted", snapshot
    ? multiple
      ? t("在已选的其他库中查找。同名或手选只供并读，不代表同一对象。", "Search the other selected libraries. Names and manual picks do not establish identity.")
      : t("并读时留在本页。同名或手选不代表同一对象。", "Read here without switching libraries. Names and manual picks do not establish identity.")
    : multiple
    ? t("仅查已选的其他资料库。中英文主名任一相同就会列出，效果和获取方式可能不同。",
        "Searching the other selected datasets for the same Chinese or English name. Effects and locations may differ.")
    : t("查找其他资料库中同中文名或英文名的词条。打开或对比时会同时选中两个库。",
        "Find matching Chinese or English names in other datasets. Opening or comparing a match selects both datasets."));
  const list = node("div", "same-name-lookup__list");
  const summary = node("span", "same-name-lookup__status");
  summary.setAttribute("role", "status");
  dialog.append(panel);
  host.append(trigger);

  function dismiss(): void {
    active?.abort();
    active = null;
    if (dialog.open && typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
    dialog.remove();
    if (!lifetime.aborted && trigger.isConnected) trigger.focus({ preventScroll: true });
  }
  const owner = current.id;
  const group = supported(current) ? compareGroupForType(entry.entity_type) : null;
  function match(item: CatalogResponse["items"][number], choice: DatasetChoice, read?: HTMLButtonElement): HTMLElement {
    const ids = multiple ? selected : [owner, choice.id];
    const name = displayEntryNames(item.name, item.name_en);
    const line = node("div", "same-name-lookup__match");
    const link = node("a", "same-name-lookup__entry");
    link.href = selectionHref(choice.id, ids, entryHash(item.id));
    const thumb = entryThumbnail(item.image, name.primary, "compact", choice.id);
    if (thumb) link.append(thumb);
    const text = node("span", "");
    const context = isEn() ? item.disambiguation_hint_en : item.disambiguation_hint;
    text.append(node("strong", "", name.primary), node("small", "muted",
      [entryTypeLabel(item.type), name.secondary, context].filter(Boolean).join(" · ")));
    link.append(text);
    line.append(link);
    if (read) line.append(read);
    if (group && supported(choice) && group === compareGroupForType(item.type)) {
      const compare = node("a", "button button--secondary", t("并排对比", "Compare"));
      compare.href = selectionHref(owner, ids, compareHash([
        { dataset: owner, id: entry.entity_id, label: currentName, ...(snapshot && currentSlot(snapshot().query)) },
        { dataset: choice.id, id: item.id, label: name.primary },
      ]));
      line.append(compare);
    }
    return line;
  }

  function open(): void {
    if (active || lifetime.aborted || api.datasetId !== owner) return;
    active = new AbortController();
    const { signal } = active;
    const tools = node("div", "same-name-lookup__tools");
    const jumps = node("nav", "same-name-lookup__jumps");
    jumps.setAttribute("aria-label", t("定位同名词条", "Jump to matches"));
    const toggle = node("button", "button button--quiet same-name-lookup__toggle");
    toggle.type = "button";
    tools.append(jumps, toggle);
    const skipped = node("div", "same-name-lookup__skipped");
    const failures = node("div", "same-name-lookup__failures");
    const results = node("div", "same-name-lookup__results");
    list.replaceChildren(skipped, failures, results);
    panel.replaceChildren(heading, info, summary, tools, list);
    const reading = snapshot && createWorldReading({
      dialog, panel, heading, list, api, current: current!, choices, others, selected, signal, snapshot,
    });
    let showAll = false;
    let running = 0;
    const queue: Lookup[] = [];
    const groups = others.map((choice): Lookup => {
      const section = node("section", "same-name-lookup__group");
      section.dataset.datasetId = choice.id;
      const label = node("h3", "", datasetShortName(choice));
      label.append(node("small", "muted", datasetVersion(choice)));
      const body = node("div", "same-name-lookup__body");
      const footer = node("div", "same-name-lookup__footer");
      const action = node("button", "button button--quiet");
      const jump = node("button", "button button--quiet same-name-lookup__jump");
      action.type = jump.type = "button";
      jump.onclick = () => {
        const first = body.querySelector<HTMLAnchorElement>(".same-name-lookup__entry");
        first?.focus({ preventScroll: true });
        first?.scrollIntoView?.({ block: "center" });
      };
      section.append(label, body);
      body.append(footer);
      section.hidden = jump.hidden = true;
      jumps.append(jump);
      results.append(section);
      const ready = choice.available && choice.capabilities?.catalog !== false;
      const lookup: Lookup = { choice, section, body, footer, action, jump, ids: new Set(), offset: 0,
        state: ready ? "queued" : "unavailable" };
      if (ready) queue.push(lookup);
      return lookup;
    });

    function report() {
      const pending = queue.length + running;
      const checked = groups.filter(group => group.total !== undefined).length;
      const found = groups.reduce((sum, group) => sum + (group.total ?? 0), 0);
      const failed = groups.filter(group => group.state === "failed").length;
      const exact = t("同名 " + found + " 条", found === 1 ? "1 match" : found + " matches");
      summary.textContent = (pending
        ? t("还有 " + pending + " 个库正在查询…", "Still checking " + pending + "…")
        : t("已查 " + checked + " / " + groups.length + " 库", "Checked " + checked + " of " + groups.length + " datasets"))
        + " · " + exact + (failed ? t(" · " + failed + " 个库待重试", " · " + failed + " to retry") : "");
      const empty = groups.filter(group => group.state === "ready" && !group.total);
      const offline = groups.filter(group => group.state === "unavailable");
      const count = empty.length + offline.length;
      skipped.replaceChildren();
      for (const [rows, heading] of [[empty, t("无同名词条", "No exact match")],
        [offline, t("暂不可用", "Unavailable")]] as const) {
        if (rows.length) skipped.append(node("p", "", heading + " · " +
          rows.map(group => datasetShortName(group.choice)).join(t("、", ", "))));
      }
      skipped.hidden = !count || (found > 0 && !showAll);
      toggle.hidden = !found || !count;
      toggle.setAttribute("aria-expanded", String(showAll));
      toggle.textContent = showAll ? t("只看命中", "Matches only") : t("其他 " + count + " 库", "Other datasets · " + count);
      jumps.hidden = !found || groups.length < 2;
      tools.hidden = toggle.hidden && jumps.hidden;
    }

    function offer(item: Lookup, label: string, note: string, offset: number) {
      const { action, footer } = item;
      action.textContent = label;
      action.removeAttribute("aria-disabled");
      action.setAttribute("aria-label", label + " · " + datasetShortName(item.choice));
      action.onclick = () => {
        if (signal.aborted || item.state === "queued" || item.state === "loading") return;
        item.offset = offset;
        item.state = "queued";
        action.setAttribute("aria-disabled", "true");
        action.textContent = t("查询中…", "Checking…");
        queue.unshift(item);
        pump();
      };
      footer.replaceChildren(node("span", "muted", note), action);
    }

    async function run(item: Lookup) {
      const { choice, section, body, footer, action, jump, offset } = item;
      item.state = "loading";
      section.setAttribute("aria-busy", "true");
      try {
        const source = api.forDataset(choice.id);
        if (source.datasetId !== choice.id) throw new ChangedPage();
        const page = await readPage(source, terms, offset, signal);
        if (signal.aborted) return;
        if (source.datasetId !== choice.id || api.datasetId !== owner) throw new ChangedPage();
        validate(page, item, names);
        const rows = page.items.map(row => match(row, choice, reading?.sameName(choice, row, page.build_id)));
        const restoreFocus = document.activeElement === action;
        if (!offset) {
          item.ids.clear();
          body.replaceChildren(footer);
          item.build = typeof page.build_id === "string" && page.build_id.trim() ? page.build_id : undefined;
        }
        for (const row of page.items) item.ids.add(row.id);
        item.total = page.total;
        item.state = "ready";
        if (section.parentElement !== results) results.append(section);
        section.hidden = jump.hidden = page.total === 0;
        jump.textContent = datasetShortName(choice) + " · " + page.total;
        footer.before(...rows);
        footer.replaceChildren();
        if (item.ids.size < page.total) {
          if (!item.build) throw new ChangedPage();
          offer(item, t("加载更多", "Load more"), item.ids.size + " / " + page.total, item.ids.size);
        }
        if (restoreFocus) (rows[0]?.querySelector<HTMLAnchorElement>("a") ?? close).focus();
      } catch (error) {
        if (signal.aborted) return;
        const refresh = error instanceof ChangedPage && item.ids.size > 0;
        item.state = "failed";
        section.hidden = false;
        if (!item.ids.size) failures.append(section);
        const note = refresh ? t("版本或分页不一致，未追加。", "Version or page mismatch. No rows added.")
          : error instanceof LookupTimeout ? t("查询超时", "Timed out") : t("未能查询", "Could not check");
        const focused = document.activeElement === action;
        offer(item, refresh ? t("重新查询", "Refresh") : t("重试", "Retry"), note, refresh ? 0 : offset);
        if (focused) action.focus({ preventScroll: true });
      } finally {
        running--;
        if (!signal.aborted) {
          section.removeAttribute("aria-busy");
          pump();
        }
      }
    }

    function pump() {
      while (!signal.aborted && running < CONCURRENCY && queue.length) {
        running++;
        void run(queue.shift()!);
      }
      if (!signal.aborted) report();
    }

    toggle.onclick = () => {
      showAll = !showAll;
      report();
      list.scrollTop = 0;
    };
    host.append(dialog);
    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute("open", "");
    close.focus();
    list.scrollTop = 0;
    pump();
  }
  dialog.onclick = event => { if (event.target === dialog) dismiss(); };
  dialog.oncancel = event => { event.preventDefault(); dismiss(); };
  dialog.onclose = () => { if (!dialog.open && active) dismiss(); };
  trigger.onclick = open;
  close.onclick = dismiss;
  lifetime.addEventListener("abort", dismiss, { once: true });
  return trigger;
}

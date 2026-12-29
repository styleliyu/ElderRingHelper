import type { ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";
import { hydrateEntryThumbnails } from "./components/entry-image";
import { button, element, textLink } from "./dom";
import { readingIntent } from "./entry-reading";
import {
  originalDataset, replacementDataset, replacementKinds, replacementVersions,
  requestReplacementIntent, validReplacementPage, type ReplacementPage, type ReplacementSide,
} from "./mod-replacement-intent";
import { entryHash, selectionHref } from "./router";
import "./mod-changes.css";
import "./mod-replacement-index.css";

const pageSize = 20;
const maxPage = 1 + Math.floor(100_000 / pageSize);
const kinds = Object.entries(replacementKinds);
type Filters = { q: string; type: string; page: number };
type Thumbnail = { entityId: string; host: HTMLElement; label: string };

function filtersFrom(query: URLSearchParams): Filters {
  const read = (key: string) => query.getAll(key).length === 1 ? query.get(key)! : "";
  const q = read("q").trim();
  const type = read("entity_type");
  const page = Number(read("page"));
  return {
    q: q.length <= 100 && !/[\u0000-\u001f\u007f]/.test(q) ? q : "",
    type: Object.hasOwn(replacementKinds, type) ? type : "",
    page: Number.isSafeInteger(page) && page > 0 && page <= maxPage ? page : 1,
  };
}

function address(filters: Filters) {
  const params = new URLSearchParams();
  if (filters.q) params.set("q", filters.q);
  if (filters.type) params.set("entity_type", filters.type);
  if (filters.page > 1) params.set("page", String(filters.page));
  return params;
}

async function currentBuild(client: ApiClient, signal: AbortSignal) {
  const data = await client.diagnostics(signal);
  const build = data.detail?.build_id;
  if (data.status !== "ready" || data.profile !== "local-full" || data.detail?.status !== "ready"
    || typeof build !== "string" || !build.trim()) throw new Error();
  return build;
}

function renderRows(
  table: HTMLTableElement, api: ApiClient, ids: string[], page: ReplacementPage, active: () => boolean,
  restore: AbortSignal,
) {
  const body = table.createTBody();
  const base: Thumbnail[] = [], guide: Thumbnail[] = [];
  const pairIds = [...new Set([...ids, originalDataset, replacementDataset])];
  const key = JSON.stringify([location.href, page.base_build_id, page.build_id]);
  const position = history.state?.replacementPosition;
  const href = (dataset: string, id: string) => selectionHref(dataset, ids.includes(dataset) ? ids : pairIds, entryHash(id));
  const linkFor = (item: ReplacementSide, dataset: string, images: Thumbnail[]) => {
    const link = textLink(href(dataset, item.entity_id), "", "mod-replacements__entry");
    link.ariaLabel = (dataset === originalDataset ? "原版 · " : "鬼武者 · ") + item.name_zh;
    const icon = element("span", "mod-replacements__icon");
    icon.ariaHidden = "true";
    images.push({ entityId: item.entity_id, host: icon, label: item.name_zh });
    const label = element("span", "", item.name_zh);
    if (dataset === originalDataset) {
      label.append(element("small", "mod-replacements__compact-kind", replacementKinds[item.entity_type]));
    }
    link.append(icon, label);
    return link;
  };
  for (const { original, mod } of page.items) {
    const row = body.insertRow();
    row.insertCell().textContent = replacementKinds[mod.entity_type];
    const left = linkFor(original, originalDataset, base);
    const right = linkFor(mod, replacementDataset, guide);
    const read = textLink(selectionHref(originalDataset, pairIds, entryHash(original.entity_id)), "并读");
    read.ariaLabel = "并读 · " + original.name_zh + " 与 " + mod.name_zh;
    const pair = original.entity_id + "/" + mod.entity_id;
    for (const [index, link] of [left, right, read].entries()) {
      row.insertCell().append(link);
      const expected = link.href;
      link.onclick = event => {
        if (!active() || !link.isConnected || expected !== link.href) {
          event.preventDefault();
          return;
        }
        if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const top = link.getBoundingClientRect().top;
        history.replaceState({ ...history.state, replacementPosition: { key, pair, index, top } }, "", location.href);
        if (link === read) requestReplacementIntent(api, expected,
          { dataset: originalDataset, id: original.entity_id, build: page.base_build_id },
          { dataset: replacementDataset, id: mod.entity_id }, page.version);
      };
      if (position?.key !== key || position.pair !== pair || position.index !== index) continue;
      requestAnimationFrame(() => {
        if (restore.aborted || !active() || !link.isConnected) return;
        link.focus({ preventScroll: true });
        if (Number.isFinite(position.top) && position.top >= 0 && position.top < window.innerHeight) {
          window.scrollBy({ top: link.getBoundingClientRect().top - position.top, behavior: "instant" });
        } else link.scrollIntoView({ block: "center" });
      });
    }
  }
  return { base, guide };
}

function pagination(nav: HTMLElement, current: number, total: number, jump: (page: number) => void) {
  nav.replaceChildren();
  const pages = Math.min(maxPage, Math.ceil(total / pageSize));
  if (pages < 2) return;
  const previous = button("上一页", () => jump(current - 1), "text-link");
  const next = button("下一页", () => jump(current + 1), "text-link");
  previous.disabled = current <= 1;
  next.disabled = current >= pages;
  const number = element("select");
  number.ariaLabel = "跳到第几页";
  for (let i = 1; i <= pages; ++i) number.add(new Option(i + " / " + pages, String(i), false, i === current));
  number.onchange = () => jump(Number(number.value));
  nav.append(previous, number, next);
}

export function mountModReplacementIndex(
  host: HTMLElement, api: ApiClient, books: DatasetChoice[], ids: string[], query: URLSearchParams,
  replace: (params: URLSearchParams) => void,
) {
  const owner = api.datasetId;
  const local = api.localReader();
  const versions = replacementVersions(books);
  const selected = () => ids.includes(owner) && (ids.length === 1
    ? [originalDataset, replacementDataset].includes(owner)
    : ids.includes(originalDataset) && ids.includes(replacementDataset));
  const root = element("div", "mod-list mod-replacements");
  const heading = element("header");
  const status = element("span", "muted");
  const reading = element("div");
  reading.append(textLink("#/home", "返回首页"));
  heading.append(element("h1", "page-title", "鬼武者替换对照"), status, reading);
  status.setAttribute("role", "status");
  root.append(heading);
  host.replaceChildren(root);
  if (!local || !selected() || !versions) {
    status.textContent = "当前无法查看替换对照。";
    return () => {};
  }
  const base = local.forDataset(originalDataset), guide = local.forDataset(replacementDataset);
  const form = element("form");
  form.setAttribute("role", "search");
  const type = element("select");
  type.ariaLabel = "装备分类";
  const options = (value: string, counts?: Record<string, number>) => {
    type.replaceChildren(new Option("全部类型", ""));
    for (const [key, label] of kinds) {
      type.add(new Option(counts ? label + "（" + (counts[key] ?? 0) + "）" : label, key));
    }
    type.value = value;
  };
  const initial = filtersFrom(query);
  options(initial.type);
  const name = element("input");
  name.type = "search";
  name.placeholder = "搜原版或鬼武者名称";
  name.ariaLabel = name.placeholder;
  name.maxLength = 100;
  name.value = initial.q;
  const submit = button("查找", undefined, "button button--primary");
  submit.type = "submit";
  form.append(type, name, submit);
  const table = element("table");
  table.ariaLabel = "鬼武者对原版的替换";
  const head = table.createTHead().insertRow();
  for (const title of ["类型", "原版", "鬼武者", "阅读"]) {
    const th = element("th", "", title);
    th.scope = "col";
    head.append(th);
  }
  table.hidden = true;
  const nav = element("nav");
  nav.ariaLabel = "替换对照翻页";
  root.append(form, table, nav);
  let request: AbortController | undefined;
  let current = initial;
  const restore = readingIntent();
  const reset = button("清除筛选", () => {
    name.value = type.value = "";
    name.focus();
    search();
  }, "text-link");
  const load = async (filters: Filters, jump = false): Promise<void> => {
    request?.abort();
    request = new AbortController();
    const { signal } = request;
    const active = () => {
      const now = replacementVersions(books);
      return !signal.aborted && root.parentNode === host && api.datasetId === owner
        && selected() && !!now && now.base === versions.base && now.mod === versions.mod;
    };
    if (!active()) return;
    current = filters;
    if (filters.q || filters.type) reading.append(reset);
    else reset.remove();
    if (jump) name.value = filters.q;
    replace(address(filters));
    table.hidden = true;
    table.tBodies[0]?.remove();
    nav.replaceChildren();
    status.textContent = "正在查找替换…";
    const offset = (filters.page - 1) * pageSize;
    const params = new URLSearchParams({ dataset: replacementDataset, limit: String(pageSize), offset: String(offset) });
    if (filters.q) params.set("q", filters.q);
    if (filters.type) params.set("entity_type", filters.type);
    try {
      const [baseBuild, modBuild, page] = await Promise.all([
        currentBuild(base, signal), currentBuild(guide, signal), base.modReplacements<ReplacementPage>(params, signal),
      ]);
      if (!active()) return;
      if (!validReplacementPage(page, books, { baseBuild, modBuild, limit: pageSize, offset, type: filters.type })) throw new Error();
      if (offset && offset >= page.total) {
        void load({ ...filters, page: Math.max(1, Math.ceil(page.total / pageSize)) }, jump);
        return;
      }
      options(filters.type, page.counts);
      status.textContent = page.total ? "共 " + page.total + " 对" : "未找到相关替换。";
      if (!page.total) return;
      const images = renderRows(table, api, ids, page, active, restore.signal);
      table.hidden = false;
      hydrateEntryThumbnails(images.base, base, signal, baseBuild);
      hydrateEntryThumbnails(images.guide, guide, signal, modBuild);
      pagination(nav, filters.page, page.total, page => void load({ ...filters, page }, true));
      if (jump) {
        root.scrollIntoView({ block: "start" });
        table.querySelector("a")?.focus({ preventScroll: true });
      }
    } catch {
      if (!active()) return;
      status.replaceChildren("暂时无法查看替换对照。", button("重试", () => void load(filters), "text-link"));
    }
  };
  const search = () => void load({ q: name.value.trim(), type: type.value, page: 1 });
  form.onsubmit = event => { event.preventDefault(); search(); };
  type.onchange = search;
  name.oninput = () => { if (!name.value && current.q) search(); };
  void load(initial);
  return () => { request?.abort(); restore.abort(); };
}

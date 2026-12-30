import type { ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";
import { hydrateEntryThumbnails } from "./components/entry-image";
import { button, element, textLink } from "./dom";
import { modList, modOptions, modPageSelect } from "./mod-list";
import { onSearchInput } from "./search/interaction";
import {
  originalDataset, replacementDataset, replacementKinds, replacementVersions,
  requestReplacementIntent, validReplacementPage, type ReplacementPage, type ReplacementSide,
} from "./mod-replacement-intent";
import { entryHash, selectionHref } from "./router";
import "./mod-replacement-index.css";

const pageSize = 20;
const maxPage = 1 + Math.floor(100_000 / pageSize);
const kinds = { "": "全部类型", ...replacementKinds };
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
  table: HTMLTableElement, api: ApiClient, ids: string[], page: ReplacementPage,
  bind: (link: HTMLElement, id: string, open?: () => void) => void,
) {
  const body = table.createTBody();
  const base: Thumbnail[] = [], guide: Thumbnail[] = [];
  const pairIds = [...new Set([...ids, originalDataset, replacementDataset])];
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
      bind(link, pair + "/" + index, link === read ? () => requestReplacementIntent(api, read.href,
        { dataset: originalDataset, id: original.entity_id, build: page.base_build_id },
        { dataset: replacementDataset, id: mod.entity_id }, page.version) : undefined);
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
  nav.append(previous, modPageSelect(pages, current, jump), next);
}

export function mountModReplacementIndex(
  host: HTMLElement, api: ApiClient, books: DatasetChoice[], ids: string[], query: URLSearchParams,
  navigate: (params: URLSearchParams, record?: boolean) => void,
) {
  const owner = api.datasetId;
  const local = api.localReader();
  const versions = replacementVersions(books);
  const selected = () => ids.includes(owner) && (ids.length === 1
    ? [originalDataset, replacementDataset].includes(owner)
    : ids.includes(originalDataset) && ids.includes(replacementDataset));
  const directory = modList("mod-replacements", "鬼武者替换对照");
  const { root, reading, status } = directory;
  host.replaceChildren(root);
  if (!local || !selected() || !versions) {
    status.textContent = "当前无法查看替换对照。";
    return directory.dispose;
  }
  const base = local.forDataset(originalDataset), guide = local.forDataset(replacementDataset);
  const form = element("form");
  form.setAttribute("role", "search");
  const type = element("select");
  type.ariaLabel = "装备分类";
  const initial = filtersFrom(query);
  modOptions(type, Object.keys(kinds), kinds, initial.type);
  const name = element("input");
  name.type = "search";
  name.placeholder = "搜原名或替换名";
  name.ariaLabel = "搜原版或鬼武者名称";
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
  const nav = element("nav");
  nav.ariaLabel = "替换对照翻页";
  root.append(form, directory.results);
  let request: AbortController | undefined;
  let current = initial;
  const reset = button("清除筛选", () => {
    name.value = type.value = "";
    name.focus();
    search();
  }, "text-link");
  const load = async (filters: Filters, record = false, jump = false): Promise<void> => {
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
    const filtered = filters.q || filters.type;
    if (filtered) reading.append(reset);
    else reset.remove();
    navigate(address(filters), record);
    directory.loading(jump);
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
        void load({ ...filters, page: Math.max(1, Math.ceil(page.total / pageSize)) }, false, jump);
        return;
      }
      modOptions(type, Object.keys(kinds), kinds, filters.type, filtered ? page.counts : undefined);
      table.tBodies[0]?.remove();
      if (!page.total) return directory.show("未找到替换");
      pagination(nav, filters.page, page.total, page => void load({ ...filters, page }, true, true));
      const images = renderRows(table, api, ids, page, directory.position(nav, active, page.base_build_id, page.build_id));
      directory.show(filtered ? "共 " + page.total + " 对" : "", table, nav);
      hydrateEntryThumbnails(images.base, base, signal, baseBuild);
      hydrateEntryThumbnails(images.guide, guide, signal, modBuild);
    } catch {
      if (!active()) return;
      directory.failed(name, filters.q, () => void load(filters));
    }
  };
  const search = () => void load({ q: name.value.trim(), type: type.value, page: 1 }, true);
  form.onsubmit = event => { event.preventDefault(); search(); };
  type.onchange = search;
  onSearchInput(name, () => { if (!name.value && current.q) search(); });
  void load(initial);
  return () => { request?.abort(); directory.dispose(); };
}

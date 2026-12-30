import { statusElement } from "../dom";
import { ApiClientError } from "../api/client";
import type { DatasetChoice } from "../api/types";
import { datasetShortName, datasetVersion, isNameOnlyCatalog } from "../dataset-selection";
import { t } from "../i18n";
import { resolveRoute } from "../router";
import { toCatalogRequest } from "./catalog";
import type { ChooseObject } from "./icon-lookup";
import { noIconQueryMatches, type CropHit, type CropReview } from "./icon-query";
import type { MultiIconOptions } from "./multi-icon";
import { iconMethod, ownedIconPath, ownsEntry, type DisplayedIcon, type IconMethod } from "./multi-icon-source";
import { DatasetQueries, libraryKey } from "./multi-query";
import { button, node } from "./multi-results";
import { iconCount, selectedRegions, unsupportedFilter } from "./multi-state";
import { keepIconPosition } from "./screenshot-results";
import { parseSearchState, type SearchState } from "./state";
import { matchesVisualResponse, renderVisualResults, withoutSource, type VisualResponse } from "./visual";

type Target = { request?: Record<string, unknown>; note?: string };

function targetFor(
  options: MultiIconOptions, choice: DatasetChoice, state: SearchState, method?: IconMethod, source?: DisplayedIcon,
): Target {
  if (!choice.available) return { note: t("资料库不可用", "Offline") };
  if (!source && isNameOnlyCatalog(choice)) return { note: t("仅收录名称", "Names only") };
  if (!method) {
    if (!source) return { note: t("未启用以图搜图", "Image search unavailable") };
    const supported = choice.capabilities?.indexed_icon_sources;
    return { note: Array.isArray(supported) && supported.length
      ? t("暂时无法在本库查找这张图标", "This library cannot search with this icon yet")
      : t("暂不支持查找相似图标", "Similar icon search is unavailable") };
  }
  const catalog = new DatasetQueries(options.api, choice).inventory;
  if (iconCount(choice, catalog) === 0) return { note: t("暂无已核实图标", "No verified icons") };
  const unsupported = unsupportedFilter(choice, state, catalog);
  if (unsupported) return { note: unsupported };
  const request = { ...toCatalogRequest(state), strict_scope: state.contentScope !== "all", limit: 12 };
  const regions = state.catalogFilters?.regions;
  if (catalog && regions?.length) {
    const subset = selectedRegions(regions, catalog);
    if (subset.length < regions.length) {
      const names = subset.join(t("、", ", "));
      return { request: { ...request, regions: subset }, note: t(`仅收录 ${names}`, `Only ${names} available`) };
    }
  }
  return { request };
}

export function iconFilters(state: SearchState, apply: boolean): SearchState {
  const empty = parseSearchState(new URLSearchParams());
  return apply ? {
    ...empty, entityTypes: state.entityTypes, contentScope: state.contentScope, catalogFilters: state.catalogFilters,
  } : empty;
}

function validCards(data: VisualResponse, owner: string, source?: DisplayedIcon): boolean {
  if (!matchesVisualResponse(data, owner) || data.cards.length > 12
    || (source?.owner === owner && data.build_id !== source.reference.build_id)) return false;
  return data.cards.every(card => {
    if (!Array.isArray(card?.entries) || !card.entries.length || !["possible", "strong"].includes(card.match)) return false;
    if (typeof card.thumbnail !== "string" || !card.thumbnail.startsWith("/")) return false;
    if (source && !ownedIconPath(owner, card.thumbnail, "thumb")) return false;
    const url = new URL(card.thumbnail, location.href);
    if (url.origin !== location.origin) return false;
    const match = /^\/datasets\/([^/]+)\//.exec(url.pathname);
    return (!match || match[1] === owner) && card.entries.every(entry =>
      !!entry && typeof entry.id === "string" && !!entry.id && typeof entry.name === "string" && typeof entry.type === "string"
      && (!source || ownsEntry(owner, entry.id, entry.type)));
  });
}

function renderCards(body: HTMLElement, data: VisualResponse, options: MultiIconOptions, labelId: string, query: string,
  choose?: ChooseObject): number {
  const id = data.dataset_id;
  if (!data.cards.length) {
    body.replaceChildren(node("p", "muted", query ? noIconQueryMatches() : t("未找到足够相似的图标。", "No close matches.")));
    return 0;
  }
  const content = document.createElement("div");
  renderVisualResults(content, data, options.resultActions(id), true, choose);
  const grid = content.querySelector<HTMLElement>(".visual-grid");
  if (!grid?.childElementCount) throw new Error();
  grid.id = `multi-icon-grid-${id}`;
  for (const [index, link] of grid.querySelectorAll<HTMLAnchorElement>("a.result-link").entries()) {
    const route = resolveRoute(link.hash).route;
    if (route.kind !== "entry") throw new Error();
    link.href = options.entryHref(id, route.entityId);
    link.dataset.datasetId = id;
    link.dataset.entityId = route.entityId;
    link.id = `multi-icon-link-${id}-${index}`;
    link.setAttribute("aria-describedby", labelId);
  }
  body.replaceChildren(grid);
  const count = grid.childElementCount;
  if (count <= 4) return count;
  const more = t("查看更多相似图标", "Show more icons");
  const expand = button("button button--quiet multi-icon-more", more, () => {
    const open = grid.classList.toggle("multi-icon-expanded");
    expand.setAttribute("aria-expanded", String(open));
    expand.textContent = open ? t("收起", "Show fewer") : more;
    if (document.activeElement !== expand) return;
    if (open) grid.children[4]?.querySelector<HTMLElement>("summary, a.visual-entry")?.focus();
    else expand.scrollIntoView?.({ block: "nearest" });
  });
  expand.setAttribute("aria-controls", grid.id);
  expand.setAttribute("aria-expanded", "false");
  body.append(expand);
  return count;
}

export function createIconGroup(
  options: MultiIconOptions, choice: DatasetChoice, changed: () => void, settled: () => Promise<void> | undefined, source?: DisplayedIcon,
  choose?: ChooseObject, review?: CropReview,
) {
  const id = choice.id;
  const dataset = options.api.datasetId;
  const method = iconMethod(choice, source);
  const initial = libraryKey(choice);
  const selected = () => libraryKey(choice) === initial && method === iconMethod(choice, source);
  const mode = source && method ? {
    reference: t("找相似外观", "Similar icons"),
    entity: t("在本库找相似外观", "Similar icons in this library"),
    rgb: t("找同款图标", "Same icon"),
  }[method] : "";
  const name = datasetShortName(choice);
  const version = datasetVersion(choice);
  const selector = node("label", "multi-icon-choice");
  const check = node("input", "");
  check.type = "checkbox";
  check.value = id;
  check.checked = true;
  const note = node("small", "muted");
  selector.append(check, node("span", "", name), note);
  selector.title = [name, version].filter(Boolean).join(" · ");
  const section = node("section", "multi-icon-group");
  section.dataset.datasetId = id;
  if (source) section.dataset.method = method ?? "unavailable";
  const heading = node("header", "");
  const title = node("h3", "", name);
  title.id = `multi-icon-title-${id}`;
  section.setAttribute("aria-labelledby", title.id);
  const status = statusElement("span", "multi-icon-status");
  heading.append(title);
  if (version) heading.append(node("small", "muted", version));
  if (mode) heading.append(node("small", "muted multi-icon-method", mode));
  heading.append(status);
  const body = node("div", "multi-icon-cards");
  section.append(heading, body);
  section.hidden = true;
  let target: Target = {};
  let enabled = options.choices.some(item => item.id === id);
  let controller: AbortController | undefined;
  let original: VisualResponse | undefined;

  function clear(reset = true): void {
    controller?.abort();
    if (reset) original = undefined;
    controller = undefined;
    section.hidden = true;
    section.removeAttribute("aria-busy");
    delete section.dataset.status;
    status.textContent = "";
    body.replaceChildren();
  }

  function configure(state: SearchState): void {
    target = targetFor(options, choice, state, method, source);
    check.disabled = !target.request;
    check.checked = !check.disabled && enabled;
    note.textContent = [!check.disabled && mode, target.note].filter(Boolean).join(" · ");
    note.hidden = !note.textContent;
  }

  check.onchange = () => {
    enabled = check.checked;
    if (!enabled) { clear(); review?.clear(id); }
    changed();
  };

  async function search(readPixels: () => string, query: string, refining = false, cached?: CropHit): Promise<void> {
    if (!check.checked || !target.request || !method) return;
    if (refining && !query && !original) {
      clear();
      section.dataset.status = "waiting";
      return;
    }
    clear(false);
    if (cached) original = cached.original;
    section.hidden = false;
    section.dataset.status = "pending";
    section.setAttribute("aria-busy", "true");
    status.textContent = t("匹配中…", "Matching…");
    const active = controller = new AbortController();
    const current = () => !active.signal.aborted && section.isConnected;
    let restore: (() => void) | undefined;
    try {
      if (options.api.datasetId !== dataset || (source && !source.current())) throw new Error();
      const client = options.api.forDataset(id);
      if (client.datasetId !== id || !selected()) {
        original = undefined;
        review?.clear(id);
        throw new Error();
      }
      let data = cached?.data ?? (!query ? original : undefined);
      if (!data) {
        const input = method === "reference" && source ? { reference: source.reference }
          : method === "entity" && source ? { entity_id: source.id }
          : { rgb: readPixels() };
        data = await client.iconSearch<VisualResponse>({ ...target.request, ...input, query }, active.signal).finally(settled);
      }
      if (!current()) return;
      restore = keepIconPosition();
      if (options.api.datasetId !== dataset || client.datasetId !== id
        || !selected() || (source && !source.current())) {
        original = undefined;
        review?.clear(id);
        throw new Error();
      }
      if (!validCards(data, id, source)) throw new Error();
      const matches = source?.owner === id ? withoutSource(data, source.id) : data;
      const n = renderCards(body, matches, options, title.id, query, choose);
      if (!query) original = data;
      else if (original?.build_id !== data.build_id) original = undefined;
      review?.remember(body, data, query, original, name);
      section.dataset.status = "ready";
      status.textContent = t(`${n} 个图标`, n === 1 ? "1 icon" : `${n} icons`);
    } catch (error) {
      if (!current()) return;
      restore ??= keepIconPosition();
      section.dataset.status = "failed";
      status.textContent = error instanceof ApiClientError && error.kind === "timeout" ?
        t("请求超时", "Timed out") : t("未能完成匹配", "Search failed");
      if (source && !source.current()) {
        status.textContent = t("图标已更改，请返回词条重试。", "Icon changed. Return to the entry to try again.");
        return;
      }
      if (error instanceof ApiClientError && error.status === 422) {
        status.textContent = source ? t("该库无法匹配此图标", "This dataset cannot match this icon")
          : t("该库无法使用当前选区或筛选条件", "Check the crop or filters for this dataset");
      }
      const retry = button("button button--quiet", t("重试", "Retry"), () => {
        if (!current()) return;
        title.tabIndex = -1;
        title.focus({ preventScroll: true });
        void search(readPixels, query);
        changed();
      });
      retry.setAttribute("aria-label", t(`重试${name}`, `Retry ${name}`));
      body.replaceChildren(retry);
    } finally {
      if (current()) {
        section.setAttribute("aria-busy", "false");
        changed();
        restore?.();
      }
    }
  }

  function batchTarget() {
    if (source || !check.checked || check.disabled || !target.request || !enabled || !choice.available
      || method !== "rgb" || !selected() || options.api.datasetId !== dataset) return;
    return { id, api: options.api.forDataset(id), request: target.request };
  }
  return { selector, check, section, configure, clear, search, batchTarget, method, get enabled() { return enabled; } };
}

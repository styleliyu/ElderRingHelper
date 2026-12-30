import { ApiClientError, type ApiClient } from "../api/client";
import { MARKET_OWNER, merchantButton } from "../components/merchant-button";
import type { DatasetChoice } from "../api/types";
import { t } from "../i18n";
import { type SavedLibrary, savedSearch, savedToggle } from "../saved";
import type { SearchPosition } from "./cache";
import type { CatalogResponse, ResultActions } from "./catalog";
import { catalogSortSelect, catalogViewSwitch } from "./catalog-view";
import { multiIconButton } from "./multi-icon";
import { canLookupInLibrary, objectLookupButton } from "./icon-lookup";
import { mountFilterPanel } from "./filter-panel";
import { createSearchForm, stateFromForm } from "./filters";
import { multiFilters } from "./multi-filters";
import { createResultIndex } from "./multi-index";
import { DatasetQueries, isInventory, ScopeUnavailable } from "./multi-query";
import { DatasetRequestQueue } from "./multi-queue";
import { mountMultiReading } from "./multi-reading";
import { button, createGroup, enableGroupNavigation, groupStatus, node, renderFailure, renderGroupPage, type GroupElements } from "./multi-results";
import {
  GROUP_SIZE, GROUP_SIZES, iconCount, multiSearchHash, readMultiView, selectedRegions, unsupportedFilter,
  type FilterSource, type GroupSize, type MultiView,
} from "./multi-state";
import { compactSwitcher, groupOverview, renderCoverage } from "./multi-switcher";
import { mountTabRail } from "./multi-tab-rail";
import { focusResult } from "./page";
import { parseSearchState, validateSearchState, type SearchState } from "./state";
import "./multi.css";

export interface MultiSearchOptions {
  api: ApiClient;
  choices: DatasetChoice[];
  iconChoices?: () => DatasetChoice[];
  query: URLSearchParams;
  navigate: (hash: string) => void;
  replaceNavigate: (hash: string) => void;
  currentUrl: () => string;
  copyText?: (text: string) => Promise<void>;
  library: SavedLibrary;
  resultActions: (datasetId: string) => ResultActions;
  entryHref: (datasetId: string, entityId: string) => string;
  readPosition: () => SearchPosition | null;
  writePosition: (position: SearchPosition) => void;
}

interface Group extends GroupElements, FilterSource {
  queries: DatasetQueries;
  inventory?: CatalogResponse;
  controller?: AbortController;
  retry?: () => void;
  total?: number;
}

function temporaryFailure(error: unknown): boolean {
  if (!(error instanceof ApiClientError)) return false;
  return error.kind === "timeout" || error.kind === "network" ||
    (error.kind === "http" && (error.status === 408 || error.status === 429 || (error.status ?? 0) >= 500));
}

interface LoadOptions {
  refresh?: boolean;
  paging?: boolean;
  activate?: boolean;
  foreground?: boolean;
  arrive?: (group?: Group) => Promise<void> | void;
}

interface RunOptions {
  refresh?: boolean;
  replace?: boolean;
  initial?: boolean;
  per?: GroupSize;
}

function updateLinks(host: HTMLElement, href: MultiSearchOptions["entryHref"]): void {
  for (const link of host.querySelectorAll<HTMLAnchorElement>("a[data-dataset-id][data-entity-id]")) {
    const query = link.dataset.configuration;
    link.href = href(link.dataset.datasetId!, link.dataset.entityId!) + (query ? "?" + query : "");
  }
}

function skip(group: Group, reason: string): void {
  group.catalog = undefined;
  group.facets = undefined;
  groupStatus(group, "skipped", t("未查", "Skipped"), t("未检索", "Not searched"));
  group.notice.textContent = reason;
  group.body.replaceChildren();
}

function skipWithoutIcons(group: Group, state: SearchState): boolean {
  if (!state.catalogFilters?.illustrated || iconCount(group.choice, group.inventory) !== 0) return false;
  group.total = undefined;
  group.catalog = undefined;
  group.facets = undefined;
  group.body.replaceChildren();
  groupStatus(group, "missing-icons", t("无图标", "No icons"), t("暂无已核实图标", "No verified icons"));
  return true;
}

export function mountMultiSearchPage(container: HTMLElement, options: MultiSearchOptions): () => void {
  const choices = [...new Map(options.choices.map(choice => [choice.id, choice])).values()];
  const ids = choices.map(choice => choice.id);
  if (!ids.length) {
    container.replaceChildren(node("p", "muted", t("请选择要检索的资料库。", "Select datasets to search.")));
    return () => {};
  }
  let view = readMultiView(options.query, ids);
  const hash = () => multiSearchHash(view, ids);
  const original = options.query.size ? `#/search?${options.query}` : "#/search";
  let restored = options.readPosition();
  if (restored && restored.hash !== original && restored.hash !== hash()) restored = null;
  if (hash() !== original) options.replaceNavigate(hash());
  let address = options.currentUrl();
  let adjustPosition: (() => void) | undefined;
  let pendingFocus: AbortSignal | undefined;
  const pageController = new AbortController();
  // A route change updates the address before its transition unmounts this page.
  const selection = options.api.selectionSignal;
  const currentPage = () => !pageController.signal.aborted && !selection?.aborted && options.currentUrl() === address;
  let numericTimer: ReturnType<typeof setTimeout> | undefined;
  const workspace = node("div", "search-workspace multi-search");
  const form = createSearchForm(view.state, "multi", false, true);
  if (choices.some(choice => choice.available && choice.capabilities?.icon_search)) {
    form.querySelector(".search-bar")?.append(multiIconButton(options, () => stateFromForm(form), pageController.signal));
  }
  if (choices.some(canLookupInLibrary)) {
    const trigger = objectLookupButton(options.api, choices, pageController.signal);
    trigger.id = "search-lookup";
    form.querySelector(".search-actions")?.prepend(trigger);
  }
  const results = node("section", "search-results multi-results");
  results.setAttribute("aria-label", t("分库结果", "Results by dataset"));
  const heading = node("div", "results-header multi-heading");
  const title = node("h2", "");
  const progress = node("span", "multi-progress");
  progress.setAttribute("role", "status");
  progress.tabIndex = -1;
  progress.id = "multi-progress";
  const sort = catalogSortSelect(view.state, value => run({ ...view.state, sort: value }));
  const size = node("select", "multi-size");
  size.id = "multi-size";
  size.setAttribute("aria-label", t("每库每页条数", "Results per dataset per page"));
  size.title = t("更改条数后，各库从第一页开始。", "Changing the page size returns each dataset to its first page.");
  for (const n of GROUP_SIZES) size.append(new Option(t(`每库 ${n} 条`, `${n} per dataset`), String(n)));
  size.onchange = () => {
    const per = GROUP_SIZES.find(n => String(n) === size.value);
    if (per && view.per !== per) run(view.state, { per });
  };
  const layout = catalogViewSwitch(results);
  for (const toggle of layout.querySelectorAll("button")) {
    toggle.id = `multi-layout-${toggle.dataset.layout}`;
    toggle.title = toggle.textContent ?? "";
  }
  const status = node("div", "multi-counts");
  status.append(title, progress);
  heading.append(status, sort, size, layout);
  const tabs = node("div", "multi-tabs");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", t("查看各库结果", "View results by dataset"));
  const all = button("multi-tab", t("全部", "All"), () => show());
  all.id = "dataset-tab-all";
  tabs.append(all);
  const bar = node("div", "multi-bar");
  const notice = node("div", "multi-summary");
  const panels = node("div", "multi-groups");
  results.append(heading, bar, notice, panels);
  workspace.append(form, results);
  container.replaceChildren(workspace);
  const unmountFilters = mountFilterPanel(workspace, form, results);
  const filters = multiFilters(form, choices, view.state);
  const validation = form.querySelector<HTMLElement>(".form-error")!;
  const query = form.querySelector<HTMLInputElement>("[name=query]")!;
  const illustrated = form.querySelector<HTMLInputElement>("[name=illustrated]")!;
  const saved = savedToggle(options.library, ids[0]!, () =>
    savedSearch(new URLSearchParams(multiSearchHash(view, ids).slice("#/search".length)), ids));
  form.querySelector(".search-actions")!.append(saved);
  for (const control of form.querySelectorAll<HTMLButtonElement>(".search-actions button")) {
    control.title = control.textContent ?? "";
  }
  const copyStatus = form.querySelector<HTMLElement>(".copy-status")!;

  const queue = new DatasetRequestQueue();
  const groups: Group[] = choices.map(choice => {
    const queries = new DatasetQueries(options.api, choice, queue);
    const group: Group = {
      ...createGroup(choice, () => show(choice.id), () => void load(group, 1, { refresh: true, paging: true })),
      queries, inventory: queries.inventory, catalog: queries.inventory,
    };
    const shops = choice.catalog_summary?.facets?.guide_roles?.find(role => role.value === "shop_stock")?.count;
    if (choice.available && choice.id === MARKET_OWNER && shops) {
      const owner = options.api.forDataset(choice.id);
      group.reload.before(merchantButton({
        selected: ids, signal: pageController.signal, load: owner.merchantStock.bind(owner), count: shops,
      }));
    }
    tabs.append(group.tab);
    panels.append(group.section);
    return group;
  });
  let staleTouch = false;
  panels.addEventListener("touchstart", event => {
    staleTouch = groups.some(group => group.section === event.target && group.body.hasAttribute("inert"));
  }, { passive: true });
  panels.ontouchend = event => {
    if (staleTouch && event.cancelable) event.preventDefault();
  };
  const switcher = compactSwitcher(groups, show);
  const index = createResultIndex(groups, show, groupOverview(panels, groups, show));
  enableGroupNavigation(tabs, panels);
  const tabRail = mountTabRail(tabs, switcher.controls, pageController.signal);
  bar.append(tabRail.rail, index.jump);
  const retryFailed = button("button button--quiet multi-retry", "", () => {
    progress.focus({ preventScroll: true });
    for (const group of groups) group.retry?.();
  });
  retryFailed.id = "multi-retry";

  function readAnchor() {
    const active = document.activeElement;
    return {
      scrollY: window.scrollY,
      focus: active instanceof HTMLElement && workspace.contains(active) ? active.id || null : null,
    };
  }

  function savePosition(anchor = readAnchor()): void {
    if (!restored && currentPage()) options.writePosition({ hash: hash(), ...anchor });
  }

  const reading = mountMultiReading(options, groups, panels, pageController.signal,
    () => currentPage() && query.value.trim() === view.state.query,
    focus => savePosition({ scrollY: window.scrollY, focus }));
  query.addEventListener("input", reading.update);

  const loading = ({ section }: Group) => !section.hidden && section.dataset.status === "loading";

  function restorePosition(): void {
    if (!restored) return adjustPosition?.();
    const target = restored.focus ? document.getElementById(restored.focus) : null;
    const focus = target && workspace.contains(target) && !target.closest("[hidden]") ? target : null;
    const inPanel = panels.contains(focus);
    const pending = groups.filter(loading);
    const { scrollY } = restored;
    if (!inPanel && pending.length && (!focus || scrollY)) return;
    restored = null;
    window.scrollTo({ top: scrollY, behavior: "instant" });
    focusResult(workspace, focus, inPanel ? bar : undefined);
    if (!focus || !inPanel) return;
    let earlier = pending.filter(({ section }) => section.compareDocumentPosition(focus) & Node.DOCUMENT_POSITION_FOLLOWING);
    if (!earlier.length) return;
    const top = focus.getBoundingClientRect().top;
    adjustPosition = () => {
      if (earlier.every(loading)) return;
      earlier = earlier.filter(loading);
      if (!earlier.length) adjustPosition = undefined;
      if (document.activeElement !== focus) return;
      const delta = focus.getBoundingClientRect().top - top;
      if (delta) window.scrollBy({ top: delta, behavior: "instant" });
    };
  }

  function navigate(next: MultiView, replace = false, previous = readAnchor()): void {
    restored = null;
    adjustPosition = undefined;
    if (!replace) savePosition(previous);
    view = next;
    if (replace) options.replaceNavigate(hash());
    else options.navigate(hash());
    address = options.currentUrl();
    if (replace) savePosition(previous);
    copyStatus.textContent = "";
    saved.dispatchEvent(new Event("refreshsaved"));
    updateLinks(results, options.entryHref);
  }

  function visibility(): void {
    queue.focus(view.show);
    index.update(view.show);
    all.setAttribute("aria-pressed", String(!view.show));
    for (const group of groups) {
      group.tab.setAttribute("aria-pressed", String(view.show === group.choice.id));
    }
    tabRail.select(groups.find(group => group.choice.id === view.show)?.tab ?? all);
  }

  function show(id?: string): void {
    if (!currentPage() || view.show === id) return;
    pendingFocus = undefined;
    const fromNotice = notice.contains(document.activeElement);
    const fromMisses = document.activeElement?.closest(".multi-misses");
    const picker = switcher.controls.getBoundingClientRect();
    const moved = picker.height > 0 && panels.getBoundingClientRect().top < picker.bottom - 1;
    navigate({ ...view, show: id });
    visibility();
    update();
    if (!id && fromNotice) {
      const target = picker.height ? switcher.select : all;
      target.focus({ preventScroll: true });
    }
    if ((fromNotice || fromMisses) && results.getBoundingClientRect().top < parseFloat(getComputedStyle(results).scrollMarginTop)) {
      results.scrollIntoView?.({ block: "start", behavior: "instant" });
    } else if (moved) panels.scrollIntoView?.({ block: "start", behavior: "instant" });
    savePosition();
  }

  let scheduled = false;
  function update(): void {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(() => {
      scheduled = false;
      if (!currentPage()) return;
      const ready = groups.filter(group => group.total !== undefined);
      const focused = groups.find(group => group.choice.id === view.show);
      const empty = focused ? focused.total === 0 : ready.every(group => group.total === 0);
      const ratio = `${ready.length}/${groups.length}`;
      const complete = ready.length === groups.length;
      progress.classList.toggle("is-complete", complete);
      progress.textContent = complete ? t("检索完成", "Search complete") : t(`已查 ${ratio} 库`, `${ratio} searched`);
      index.update(view.show);
      reading.update();
      switcher.update(view.show);
      const active = document.activeElement;
      const noticeFocus = active instanceof HTMLElement && notice.contains(active) ? active : null;
      renderCoverage(notice, groups, view.show, clear, show, () => {
        if (illustrated.checked) illustrated.click();
      });
      if (view.state.nameOnly && view.state.query && ready.length && empty
          && !groups.some(group => group.section.getAttribute("aria-busy") === "true")) {
        notice.append(button("button button--quiet", t("用综合搜索查找", "Search all text"), () => {
          const mode = form.querySelector<HTMLSelectElement>("select[name=mode]");
          if (!mode) return;
          mode.value = "text";
          mode.dispatchEvent(new Event("change", { bubbles: true }));
        }));
      }
      const recoverable = groups.filter(group => group.retry);
      if (recoverable.length) {
        const n = recoverable.length;
        retryFailed.textContent = t(`重试 ${n} 库`, n === 1 ? "Retry 1 dataset" : `Retry ${n} datasets`);
        retryFailed.title = recoverable.map(group => group.name).join(t("、", ", "));
        notice.append(retryFailed);
      }
      if (noticeFocus) {
        const retained = noticeFocus.id ? document.getElementById(noticeFocus.id) : null;
        (retained ?? notice.querySelector("summary") ?? progress).focus({ preventScroll: true });
      }
      if (ready.length || !groups.some(group => group.body.hasAttribute("inert"))) filters(view.state, groups);
      restorePosition();
    });
  }

  async function load(group: Group, page: number, optionsForLoad: LoadOptions = {}): Promise<void> {
    if (!currentPage()) return;
    const { refresh = false, paging = false, activate = paging } = optionsForLoad;
    let { arrive } = optionsForLoad;
    // A focused pager can lose focus as soon as it becomes inert.
    const origin = paging && activate ? readAnchor() : undefined;
    group.retry = undefined;
    group.controller?.abort();
    const controller = new AbortController();
    group.controller = controller;
    const { signal } = controller;
    if (activate) pendingFocus = signal;
    if (optionsForLoad.foreground ?? paging) queue.prioritize(signal);
    const { choice, queries } = group;
    const current = () => !signal.aborted && currentPage();
    let { state } = view;
    group.notice.replaceChildren();
    if (!paging) {
      group.total = undefined;
      if (group.body.childElementCount) group.body.setAttribute("inert", "");
      group.catalog = group.inventory;
      group.facets = isInventory(state) ? group.inventory?.facets : undefined;
    }
    const pagination = group.body.querySelector<HTMLElement>(".catalog-pagination");
    if (pagination) pagination.inert = true;
    if (!group.count.parentNode) {
      group.tab.append(group.tabCount);
      group.title.after(group.count);
    }
    groupStatus(group, "loading", "…", t("查询中", "Loading"));
    update();
    try {
      if (!choice.available) {
        group.body.replaceChildren();
        groupStatus(group, "unavailable", t("不可用", "Offline"));
        return;
      }
      if (skipWithoutIcons(group, state)) return;
      const issue = unsupportedFilter(choice, state);
      if (issue) return skip(group, issue);
      if (state.catalogFilters && Object.keys(state.catalogFilters).some(key => key !== "illustrated")) {
        const inventory = await queries.loadInventory(signal, { refresh });
        if (!current()) return;
        group.catalog = group.inventory = inventory;
        if (skipWithoutIcons(group, state)) return;
        const unsupported = unsupportedFilter(choice, state, group.inventory);
        if (unsupported) return skip(group, unsupported);
        const regions = state.catalogFilters.regions;
        if (regions?.length) {
          const selected = selectedRegions(regions, group.inventory);
          if (selected.length < regions.length) {
            state = { ...state, catalogFilters: { ...state.catalogFilters, regions: selected } };
            const names = selected.join(t("、", ", "));
            group.notice.textContent = t(`所选地区中，本库仅收录 ${names}`, `Available selected areas · ${names}`);
          }
        }
      }
      const payload = await queries.request(state, page, signal, refresh, view.per);
      const wait = arrive?.(group);
      arrive = undefined;
      if (wait) await wait;
      if (!current()) return;
      const changingPage = paging && page !== (view.pages.get(choice.id) ?? 1);
      const previous = changingPage ? (pendingFocus === signal && origin ? origin : readAnchor()) : undefined;
      group.total = renderGroupPage(group, payload, {
        actions: options.resultActions(choice.id), page,
        go: n => void load(group, n, { paging: true }),
        findText: () => run({ ...view.state, automaticConditions: false, ignoredConditions: undefined }),
      });
      group.inventory = queries.inventory ?? group.inventory;
      group.catalog = payload.kind === "catalog" ? payload.data : group.inventory;
      group.facets = payload.kind === "search" ? payload.facets : group.catalog?.facets;
      if (group.total === undefined) groupStatus(group, "prompt", t("待确认", "Clarify"));
      else {
        groupStatus(group, "ready", "");
        group.tab.removeAttribute("aria-label");
        group.tabCount.remove();
        group.count.remove();
      }
      if (previous) {
        const pages = new Map(view.pages);
        if (page === 1) pages.delete(choice.id);
        else pages.set(choice.id, page);
        navigate({ ...view, pages }, !!group.section.hidden, previous);
      } else updateLinks(group.body, options.entryHref);
      if (pendingFocus === signal && !group.section.hidden) {
        group.title.focus({ preventScroll: true });
        group.section.scrollIntoView?.({ block: "start" });
      }
      if (payload.kind !== "catalog" && !group.inventory && choice.capabilities?.catalog !== false) {
        void queries.loadInventory(signal, { background: true }).then(data => {
          if (!current()) return;
          group.catalog = group.inventory = data;
          if (payload.kind === "visual") group.facets = data.facets;
          update();
        }).catch(() => {
          if (!current()) return;
          group.notice.append(node("span", "", t("分类统计暂不可用。", "Category counts unavailable.")));
        });
      }
    } catch (error) {
      if (!current()) return;
      group.total = undefined;
      group.facets = undefined;
      if (!paging) group.body.replaceChildren();
      if (error instanceof ScopeUnavailable) return skip(group, t("无法区分本体与 DLC", "Base game and DLC cannot be separated"));
      const retry = (individual: boolean) => void load(group, page, {
        refresh: true, paging, activate: individual && paging, foreground: individual,
      });
      if (temporaryFailure(error)) group.retry = () => retry(false);
      renderFailure(group, error, () => retry(true), () => void load(group, 1, { refresh: true, paging: true }));
    } finally {
      arrive?.();
      if (pendingFocus === signal) pendingFocus = undefined;
      if (current()) {
        group.body.removeAttribute("inert");
        if (pagination) pagination.inert = false;
        update();
      }
    }
  }

  function run(next: SearchState, { refresh, replace, initial, per = view.per }: RunOptions = {}): void {
    if (!currentPage()) return;
    const invalid = validateSearchState(next);
    validation.hidden = !invalid;
    if (invalid) {
      validation.textContent = invalid;
      query.focus();
      return;
    }
    const visual = next.visual && !!next.query;
    if (!initial) navigate({ state: next, pages: new Map(), show: view.show, per: visual ? GROUP_SIZE : per }, replace);
    size.value = String(view.per);
    size.hidden = !!visual;
    title.textContent = visual ? t("候选图标", "Suggested icons")
      : next.nameOnly && next.query ? t("名称匹配", "Name matches")
      : next.query ? t("搜索结果", "Search results") : t("浏览词条", "Browse entries");
    sort.hidden = !!next.query && !next.nameOnly;
    sort.value = next.sort ?? "default";
    layout.hidden = !!visual;
    reading.reset();
    index.reset();
    for (const group of groups) group.controller?.abort();
    if (initial) visibility();
    const selected = groups.find(group => group.choice.id === view.show)
      ?? groups.find(group => restored?.focus?.startsWith(`search-result-${group.choice.id}:`));
    // Release nearby responses together, without blocking first paint or waiting on a slow library.
    let remaining = groups.length;
    let first = initial;
    let timer: number | undefined;
    const waiting: (() => void)[] = [];
    function flush() {
      window.clearTimeout(timer);
      for (const resume of waiting.splice(0)) resume();
    }
    function arrive(group?: Group) {
      remaining--;
      if (!remaining) return flush();
      if (!group) return;
      if (first || group === selected || group.choice.id === view.show) {
        first = false;
        return;
      }
      if (!waiting.length) timer = window.setTimeout(flush, 75);
      return new Promise<void>(resume => waiting.push(resume));
    }
    const start = (group: Group) => void load(group, view.pages.get(group.choice.id) ?? 1, { refresh, arrive });
    if (selected) start(selected);
    for (const group of groups) if (group !== selected) start(group);
  }

  function submit(applyQuery: boolean, replace = false): void {
    if (!currentPage() || form.dataset.numericComplete === "false") return;
    const draft = stateFromForm(form);
    const submitted = applyQuery ? draft.query : view.state.query;
    const same = submitted === view.state.query;
    const sameMode = draft.nameOnly === view.state.nameOnly && draft.visual === view.state.visual;
    run({
      ...draft, query: submitted, sort: submitted && !draft.nameOnly ? undefined : view.state.sort,
      ...(same && sameMode ? {
        automaticConditions: view.state.automaticConditions, ignoredConditions: view.state.ignoredConditions,
      } : {}),
      ...(same ? { filters: view.state.filters, statContext: view.state.statContext } : {}),
    }, { refresh: applyQuery, replace });
  }

  function clear(): void {
    clearTimeout(numericTimer);
    form.dispatchEvent(new Event("clearfilters"));
    run(parseSearchState(new URLSearchParams()));
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    clearTimeout(numericTimer);
    submit(true);
  });
  form.addEventListener("filterschange", event => {
    clearTimeout(numericTimer);
    const { debounce, replace } = (event as CustomEvent<{ debounce: boolean; replace?: boolean }>).detail;
    if (debounce) numericTimer = setTimeout(() => submit(false, replace), 400);
    else submit(false, replace);
  });
  form.addEventListener("reset", event => { event.preventDefault(); clear(); });
  form.querySelector<HTMLButtonElement>("[data-action=copy-url]")!.onclick = async () => {
    const url = options.currentUrl();
    try {
      if (options.copyText) await options.copyText(url);
      else await navigator.clipboard.writeText(url);
      if (url === options.currentUrl()) copyStatus.textContent = t("链接已复制", "Link copied");
    } catch {
      copyStatus.textContent = t("复制失败，请从地址栏复制", "Copy failed. Copy the address from the address bar.");
    }
  };
  workspace.addEventListener("savedchange", () => {
    for (const control of workspace.querySelectorAll(".save-control")) control.dispatchEvent(new Event("refreshsaved"));
  });
  // A slow page can still update its own results after the reader moves elsewhere.
  for (const event of ["pointerdown", "touchstart", "keydown", "wheel", "input", "focusin"]) {
    document.addEventListener(event, () => {
      pendingFocus = undefined;
      restored = null;
      adjustPosition = undefined;
    }, { capture: true, passive: true, signal: pageController.signal });
  }
  const recordPosition = () => savePosition();
  workspace.addEventListener("focusin", recordPosition);
  workspace.addEventListener("click", event => {
    const trigger = event.target instanceof Element ? event.target.closest<HTMLElement>(".catalog-pagination button") : null;
    if (trigger && trigger !== document.activeElement) trigger.focus({ preventScroll: true });
    savePosition();
  }, { capture: true });
  window.addEventListener("scroll", recordPosition, { passive: true });
  run(view.state, { initial: true });
  return () => {
    pageController.abort();
    clearTimeout(numericTimer);
    for (const group of groups) group.controller?.abort();
    window.removeEventListener("scroll", recordPosition);
    unmountFilters();
  };
}

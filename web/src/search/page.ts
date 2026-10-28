import { createSearchForm, stateFromForm } from "./filters";
import { ApiClientError, type ApiClient } from "../api/client";
import type { SearchResponse, SearchResult } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { SearchCache, type SearchPosition } from "./cache";
import { renderCatalogItem, renderCatalogResults, toCatalogRequest, type CatalogResponse } from "./catalog";
import {
  parseSearchState,
  searchHash,
  type SearchState,
  toSearchRequest,
  validateSearchState,
} from "./state";

interface SearchPageOptions {
  api: Pick<ApiClient, "search"> & Partial<Pick<ApiClient, "diagnostics" | "catalog" | "datasetId">>;
  query: URLSearchParams;
  navigate: (hash: string) => void;
  currentUrl: () => string;
  copyText?: (value: string) => Promise<void>;
  cache?: SearchCache;
  readPosition?: () => SearchPosition | null;
  writePosition?: (position: SearchPosition) => void;
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function renderSearchResult(result: SearchResult): HTMLLIElement {
  const context = element("div");
  if (result.same_name_hint) context.append(element("p", "result-same-name-hint", `同名词条说明：${result.same_name_hint}`));
  if (result.article_name && result.article_name !== result.display_name) {
    context.append(element("p", "muted result-matched-configuration", `匹配配置：${result.display_name}`));
  }
  if (result.matching_configurations?.length) {
    const configurations = element("details", "result-matched-configuration");
    configurations.append(element("summary", undefined, "匹配配置"));
    for (const row of result.matching_configurations) {
      const affinity = ({ standard: "普通", heavy: "厚重", keen: "锋利", quality: "优质", fire: "火焰",
        flame_art: "焰术", lightning: "雷电", sacred: "神圣", magic: "魔力", cold: "寒冷", poison: "毒", blood: "血", occult: "神秘" } as Record<string, string>)[row.affinity ?? ""];
      const label = `${row.entity_name && row.entity_name !== result.display_name ? row.entity_name + " · " : ""}${affinity ?? (row.affinity ? "有据配置" : "原始配置")}${row.upgrade_level == null ? "" : ` +${row.upgrade_level}`} · ${row.context === "pvp" ? "PvP" : row.context === "pve" ? "PvE" : "通用数值"}`;
      const values = Object.entries(row.values ?? {}).flatMap(([key, value]) => {
        if (value == null) return [];
        const names: Record<string, string> = { weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗",
          strength: "力量", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
          bleed: "出血", frost: "冻伤", poison: "中毒", scarlet_rot: "猩红腐败", sleep: "催眠", madness: "发狂", death_blight: "死诞" };
        if (typeof value === "object") return Object.entries(value).filter(([, n]) => typeof n === "number")
          .map(([field, n]) => `${names[field] ?? field}${key === "requirements" ? "需求" : "积累"} ${n}`);
        return [`${names[key] ?? key} ${value}`];
      });
      const branch = row.branches?.length ? ` · 命中自动条件分支 ${row.branches.map(i => i + 1).join("、")}` : "";
      configurations.append(element("p", "muted", `${label}${branch}：${values.join(" · ")}`));
    }
    context.append(configurations);
  }
  const row = renderCatalogItem({
    id: result.article_entity_id || result.entity_id,
    name: result.article_name || result.display_name || "未命名词条",
    name_en: result.name_en,
    type: result.entity_type,
    dlc: null,
    image: result.image,
    equipment_hint: result.equipment_hint,
  }, context.childElementCount ? context : undefined);
  row.dataset.groupId = result.group_id;
  return row;
}

function statusNotice(kind: "ambiguous" | "degraded", title: string, message: string): HTMLElement {
  const notice = element("section", `search-notice search-notice--${kind}`);
  notice.setAttribute("role", "status");
  notice.append(element("strong", undefined, title), element("p", undefined, message));
  return notice;
}

function renderResponse(
  target: HTMLElement,
  response: SearchResponse,
  nextPage: (cursor: string) => void,
): void {
  target.replaceChildren();
  target.setAttribute("aria-busy", "false");
  const corrections = response.weak_results.length > 0 && response.weak_results.every((result) => result.hit_channels?.includes("fuzzy"));

  const meta = element("div", "result-meta");
  const summary = element("div");
  summary.append(
    element("p", "eyebrow", "相关词条"),
    element("h2", undefined, `本批 ${response.total} 条结果`),
    element("p", "muted", response.result_scope ?? "本批有限排序结果，不代表全库命中总数。"),
  );
  const stateTag = element("span", "result-status", response.status === "ok" ? "检索完成" : response.status === "ambiguous" ? "存在歧义" : "未找到");
  meta.append(summary, stateTag);
  target.append(meta);

  if (response.status === "ambiguous" && !response.query_conditions?.issues?.length) {
    target.append(statusNotice("ambiguous", "查询存在多个合理解释", "请选择要查找的词条，或增加类型和地点筛选。"));
  }
  if (response.degraded_reason) {
    target.append(statusNotice("degraded", "服务已降级但仍返回结果", "部分检索方式暂不可用，当前显示可用资料。"));
  }

  if (response.groups.length === 0) {
    target.append(createStatePanel({
      kind: "empty",
      title: response.status === "no_results" ? (corrections ? "没有找到完全匹配的名称" : "未找到匹配词条") : "没有可展示的主要结果",
      message: "尝试减少结构化筛选、切换本体/DLC 范围，或使用实体的中英文名称。",
    }));
  } else {
    const groups = element("div", "result-groups");
    const list = element("ul", "catalog-results");
    const byId = new Map(response.groups.flatMap(group => group.results).map(result => [result.entity_id, result]));
    const ordered = response.ordered_result_ids;
    if (ordered && ordered.length === byId.size && new Set(ordered).size === ordered.length && ordered.every(id => byId.has(id))) {
      for (const id of ordered) list.append(renderSearchResult(byId.get(id)!));
    } else {
      for (const result of byId.values()) list.append(renderSearchResult(result));
    }
    groups.append(list);
    target.append(groups);
  }

  if (response.weak_results.length || response.weak_total > 0) {
    const weak = element("section", "weak-results");
    const heading = element("div", "result-group__heading");
    heading.append(element("h2", undefined, corrections ? "你是否想找" : "可能相关"), element("span", "count-badge", String(response.weak_total)));
    weak.append(heading, element("p", "muted", corrections ? "名称可能输入有误，以下是接近的现有名称，请确认后查看。" : "这些候选依据较弱，可能并非你要找的词条，请结合原文确认。"));
    const grid = element("ul", "catalog-results");
    for (const result of response.weak_results) grid.append(renderSearchResult(result));
    weak.append(grid);
    target.append(weak);
  }

  if (response.next_cursor) {
    const pagination = element("nav", "pagination");
    pagination.setAttribute("aria-label", "搜索结果分页");
    const hint = element("p", "muted", "继续追加本次已排序的结果，前面顺序保持不变。" );
    const next = element("button", "button button--secondary", "查看更多");
    next.type = "button";
    next.addEventListener("click", () => nextPage(response.next_cursor as string));
    pagination.append(hint, next);
    target.append(pagination);
  } else if (response.total || response.weak_total) target.append(element("p", "muted result-end", response.query_conditions?.retention_unavailable
    ? "后续批次未保留，请缩小范围重新搜索。" : "本批结果已展示完；这不表示全库已经穷尽。"));
}

function mergeResponses(before: SearchResponse, after: SearchResponse): SearchResponse {
  if (before.build_id !== after.build_id) throw new ApiClientError("资料已变化，请重新搜索。", "http", 409, "cursor_mismatch");
  const seen = new Set(before.groups.flatMap(group => group.results).map(row => row.group_id));
  const groups = before.groups.map(group => ({ ...group, results: [...group.results] }));
  for (const group of after.groups) {
    let target = groups.find(row => row.name === group.name);
    if (!target) { target = { ...group, results: [] }; groups.push(target); }
    for (const result of group.results) if (!seen.has(result.group_id)) { seen.add(result.group_id); target.results.push(result); }
  }
  const weakSeen = new Set(before.weak_results.map(row => row.group_id));
  return { ...after, groups, ordered_result_ids: [...new Set([...(before.ordered_result_ids ?? []), ...(after.ordered_result_ids ?? [])])],
    weak_results: [...before.weak_results, ...after.weak_results.filter(row => !seen.has(row.group_id) && !weakSeen.has(row.group_id))] };
}

function errorState(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return { title: "检索超时", message: "请稍后重试，当前检索条件已保留。" };
    if (error.kind === "network") return { title: "无法连接资料库", message: "请检查网络后重试，当前检索条件已保留。" };
    if (error.code === "cursor_mismatch" || error.code === "invalid_cursor") {
      return { title: "更多结果暂不可用", message: "排序结果可能已过期，或资料、条件已变化。已保留现有内容，请重新搜索。" };
    }
    return { title: "检索请求失败", message: error.message };
  }
  return { title: "检索请求失败", message: "发生未知错误；当前 URL 状态已保留。" };
}

export function mountSearchPage(container: HTMLElement, options: SearchPageOptions): () => void {
  let state = parseSearchState(options.query);
  const scopeAdjusted = options.api.datasetId && options.api.datasetId !== "eldenring" && state.contentScope !== "all";
  if (options.api.datasetId && options.api.datasetId !== "eldenring") state = { ...state, contentScope: "all" };
  let requestController: AbortController | null = null;
  let requestSequence = 0;
  let disposed = false;
  let numericTimer: ReturnType<typeof setTimeout> | undefined;
  let displayed: SearchResponse | null = null;
  let firstCursor: string | null = null;

  const workspace = element("div", "search-workspace");
  const form = createSearchForm(state);
  if (scopeAdjusted) {
    const notice = form.querySelector<HTMLElement>(".filter-notice")!;
    notice.hidden = false; notice.textContent = "当前数据集没有可靠的本体／DLC范围资料，已改为全部内容。";
  }
  if (options.api.datasetId && options.api.datasetId !== "eldenring") {
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]");
    if (scope) {
      scope.value = "all";
      scope.closest("label")?.remove();
    }
  }
  let facetData: CatalogResponse | undefined;
  let facetSignature = "";
  let facetsPending = false;
  const facetController = new AbortController();
  const updateFacets = (data: CatalogResponse): void => {
    facetData = data;
    const signature = JSON.stringify([data.facets, data.numeric_fields, data.category_labels]);
    if (signature === facetSignature) return;
    facetSignature = signature;
    const before = JSON.stringify(toCatalogRequest(stateFromForm(form)));
    form.dispatchEvent(new CustomEvent("facetdata", { detail: data }));
    if (before !== JSON.stringify(toCatalogRequest(stateFromForm(form)))) {
      form.dispatchEvent(new CustomEvent("filterschange", { detail: { debounce: false } }));
    }
  };
  const results = element("section", "search-results");
  results.setAttribute("aria-label", "检索结果");
  results.setAttribute("aria-live", "polite");
  workspace.append(form, results);
  container.replaceChildren(workspace);
  const filterToggle = element("button", "filter-orb", "筛选");
  filterToggle.type = "button";
  filterToggle.setAttribute("aria-controls", "search-filter-panel");
  filterToggle.setAttribute("aria-expanded", "false");
  const filterPanel = form.querySelector<HTMLElement>(".search-filters")!;
  const backdrop = element("div", "filter-backdrop"); backdrop.hidden = true;
  let previousOverflow = "";
  const closeFilters = (): void => {
    if (!workspace.classList.contains("filters-open")) return;
    workspace.classList.remove("filters-open"); backdrop.hidden = true;
    filterToggle.setAttribute("aria-expanded", "false");
    filterPanel.removeAttribute("role"); filterPanel.removeAttribute("aria-modal");
    document.body.style.overflow = previousOverflow;
    filterToggle.focus({ preventScroll: true });
  };
  filterToggle.onclick = () => {
    previousOverflow = document.body.style.overflow; document.body.style.overflow = "hidden";
    workspace.classList.add("filters-open"); backdrop.hidden = false;
    filterToggle.setAttribute("aria-expanded", "true"); filterPanel.setAttribute("role", "dialog");
    filterPanel.setAttribute("aria-modal", "true"); filterPanel.querySelector<HTMLElement>("button")?.focus();
  };
  backdrop.onclick = closeFilters;
  form.querySelector<HTMLButtonElement>(".filter-close")!.onclick = closeFilters;
  const resizeFilters = (): void => {
    if (window.innerWidth >= 1200) closeFilters();
  };
  window.addEventListener("resize", resizeFilters);
  const modalKeydown = (event: KeyboardEvent): void => {
    if (!workspace.classList.contains("filters-open")) return;
    if (event.key === "Escape") { event.preventDefault(); closeFilters(); }
    if (event.key === "Tab") {
      const controls = [...filterPanel.querySelectorAll<HTMLElement>("button,input,select,summary")].filter(control => !control.closest("[hidden]") && !control.hasAttribute("disabled"));
      const first = controls[0], last = controls.at(-1);
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    }
  };
  document.addEventListener("keydown", modalKeydown);
  workspace.append(backdrop, filterToggle);

  const validation = form.querySelector<HTMLElement>("#search-form-error");
  const copyButton = form.querySelector<HTMLButtonElement>("[data-action=copy-url]");
  const copyStatus = form.querySelector<HTMLElement>(".copy-status");
  const restored = options.readPosition?.();
  const savePosition = (): void => {
    const active = document.activeElement;
    options.writePosition?.({
      hash: searchHash(state), scrollY: window.scrollY,
      focus: active instanceof HTMLElement && workspace.contains(active) ? active.id || null : null,
    });
  };
  // Stable focus identifiers cover filters, pagination and action buttons too.
  const assignFocusIds = (): void => {
    const assigned = new Set([...workspace.querySelectorAll<HTMLElement>("[id]")].map(node => node.id));
    workspace.querySelectorAll<HTMLElement>("a,button,input,select,summary").forEach((node, index) => {
      if (node.id) return;
      const base = node instanceof HTMLInputElement && node.name
        ? `search-input-${node.name}-${encodeURIComponent(node.type === "checkbox" ? node.value : "")}`
        : `search-control-${index}`;
      let id = base;
      for (let suffix = 1; assigned.has(id); suffix++) id = `${base}-${suffix}`;
      node.id = id;
      assigned.add(id);
    });
  };
  assignFocusIds();
  const loadFacets = (): void => {
    if (facetData || facetsPending || !options.api.catalog) return;
    facetsPending = true;
    void options.api.catalog<CatalogResponse>(toCatalogRequest({ ...state, offset: 0 }), facetController.signal)
      .then((data) => { if (!disposed) { updateFacets(data); assignFocusIds(); } })
      .catch(() => {
        if (disposed) return;
        form.querySelector(".catalog-facets")?.append(element("p", "muted", "详细筛选暂时无法加载，已选条件仍保留。"));
      }).finally(() => { facetsPending = false; });
  };
  window.addEventListener("scroll", savePosition, { passive: true });
  workspace.addEventListener("focusin", savePosition);
  workspace.addEventListener("click", savePosition, { capture: true });

  const navigate = (nextState: SearchState): void => {
    savePosition();
    state = nextState;
    options.navigate(searchHash(nextState));
  };

  const run = async (nextState: SearchState, refresh = false, restore = false, append = false): Promise<void> => {
    const focusMore = append && Boolean(document.activeElement?.closest('.pagination'));
    const invalid = validateSearchState(nextState);
    if (invalid) {
      if (validation) {
        validation.textContent = invalid;
        validation.hidden = false;
      }
      form.querySelector<HTMLInputElement>("[name=query]")?.focus();
      return;
    }
    if (validation) validation.hidden = true;
    requestController?.abort();
    const controller = new AbortController();
    requestController = controller;
    const sequence = ++requestSequence;
    results.setAttribute("aria-busy", "true");
    results.querySelector<HTMLButtonElement>(".pagination button")?.setAttribute("disabled", "");
    if (!results.childElementCount) results.replaceChildren(createStatePanel({ kind: "loading", title: "正在检索", message: "正在查询词条资料。" }));
    try {
      if (!nextState.query) {
        if (!options.api.catalog) {
          results.replaceChildren(createStatePanel({ kind: "empty", title: "浏览所选范围", message: "输入关键词搜索，或按分类浏览词条。" }));
          results.setAttribute("aria-busy", "false");
          return;
        }
        const response = await options.api.catalog<CatalogResponse>(toCatalogRequest(nextState), controller.signal);
        if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
        updateFacets(response);
        if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
        renderCatalogResults(results, response, (offset) => {
          const pageState = { ...nextState, offset };
          navigate(pageState);
          void run(pageState);
        });
        results.setAttribute("aria-busy", "false");
        assignFocusIds();
        if (restore && restored?.hash === searchHash(nextState)) {
          if (restored.focus) document.getElementById(restored.focus)?.focus({ preventScroll: true });
          window.scrollTo({ top: restored.scrollY, behavior: "instant" });
        }
        return;
      }
      loadFacets();
      let response = options.cache && options.api.diagnostics
        ? await options.cache.search(options.api as Pick<ApiClient, "search" | "diagnostics">, toSearchRequest(nextState), controller.signal, refresh)
        : await options.api.search<SearchResponse>(toSearchRequest(nextState), controller.signal);
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      const baseState = { ...nextState, cursor: undefined };
      const viewKey = `${options.api.datasetId ?? "eldenring"}|${searchHash(baseState)}`;
      const nextPage = (cursor: string): void => { void run({ ...baseState, cursor }, false, false, true); };
      if (append && displayed) {
        const merged = mergeResponses(displayed, response);
        const fragment = element("div"); renderResponse(fragment, response, nextPage);
        results.querySelector(".pagination")?.remove(); results.querySelector(".result-end")?.remove();
        results.querySelector(".search-append-error")?.remove();
        const existing = new Set([...results.querySelectorAll<HTMLElement>(".catalog-results > li")].map(card => card.dataset.groupId));
        for (const card of fragment.querySelectorAll<HTMLElement>(".result-groups .catalog-results > li")) {
          if (!existing.has(card.dataset.groupId)) results.querySelector(".result-groups .catalog-results")?.append(card);
        }
        const weak = fragment.querySelector<HTMLElement>(".weak-results");
        if (weak) {
          const grid = results.querySelector(".weak-results .catalog-results");
          if (grid) for (const card of weak.querySelectorAll<HTMLElement>(".catalog-results > li")) {
            if (!existing.has(card.dataset.groupId)) grid.append(card);
          } else results.append(weak);
        }
        const tail = fragment.querySelector(".pagination, .result-end"); if (tail) results.append(tail);
        if (focusMore && tail instanceof HTMLElement) {
          const focus = tail.querySelector<HTMLButtonElement>('button') ?? tail;
          if (focus === tail) focus.tabIndex = -1;
          focus.focus({ preventScroll: true });
        }
        displayed = merged;
        results.setAttribute("aria-busy", "false");
      } else {
        firstCursor = response.next_cursor ?? null;
        if (restore && !refresh) response = options.cache?.readView(viewKey, response) ?? response;
        displayed = response;
        renderResponse(results, response, nextPage);
        const automatic = element("section", "search-notice automatic-conditions");
        const conditions = response.query_conditions;
        if (conditions?.interpretation) automatic.append(element("p", undefined,
          `${conditions.issues?.length ? "已识别部分（尚未执行）" : "本次理解"}：${conditions.interpretation}`));
        if (conditions?.choices?.length) {
          const choices = element("div", "automatic-condition-chips");
          for (const choice of conditions.choices) {
            const selected = choice.id === ((baseState.ignoredConditions ?? []).includes("group:or_first") ? "group:or_first" : "group:and_first");
            const button = element("button", "filter-chip", choice.label); button.type = "button";
            button.setAttribute("aria-pressed", String(selected));
            button.onclick = () => {
              const next = { ...baseState, ignoredConditions: [...(baseState.ignoredConditions ?? []).filter(id => !id.startsWith("group:")), choice.id] };
              navigate(next); void run(next, true);
            };
            choices.append(button);
          }
          automatic.append(choices);
        }
        if (conditions?.applied?.length) {
          automatic.append(element("p", undefined, conditions.issues?.length ? "已识别的条件（尚未执行）" : conditions.disjunction ? "本次自动条件（或者，各分支仍受手动范围限制）" : "本次自动条件"));
          const chips = element("div", "automatic-condition-chips");
          for (const condition of conditions.applied) {
            const remove = element("button", "filter-chip", `${condition.label} ×`); remove.type = "button";
            remove.setAttribute("aria-label", `撤销自动条件：${condition.label}`);
            remove.onclick = () => { const next = { ...baseState, ignoredConditions: [...(baseState.ignoredConditions ?? []), condition.id] };
              navigate(next); void run(next, true); };
            chips.append(remove);
          }
          automatic.append(chips);
        }
        if (conditions?.issues?.length) {
          automatic.append(element("strong", undefined, "这些条件尚未执行"));
          for (const issue of conditions.issues) automatic.append(element("p", undefined, issue));
          const prose = element("button", "button button--secondary", "撤销自动条件，仅按描述搜索"); prose.type = "button";
          prose.onclick = () => { const next = { ...baseState, automaticConditions: false }; navigate(next); void run(next, true); };
          automatic.append(prose);
        }
        for (const notice of conditions?.notices ?? []) automatic.append(element("p", undefined, notice));
        if (automatic.childElementCount) results.prepend(automatic);
      }
      options.cache?.saveView(viewKey, displayed, firstCursor);
      results.querySelector("[data-action=refresh-search]")?.remove();
      const refreshButton = element("button", "button button--quiet", "重新搜索");
      refreshButton.dataset.action = "refresh-search";
      refreshButton.type = "button";
      refreshButton.addEventListener("click", () => void run(baseState, true));
      results.append(refreshButton);
      assignFocusIds();
      if (restore && restored?.hash === searchHash(nextState)) {
        if (restored.focus) document.getElementById(restored.focus)?.focus({ preventScroll: true });
        window.scrollTo({ top: restored.scrollY, behavior: "instant" });
      }
    } catch (error) {
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      results.setAttribute("aria-busy", "false");
      const details = errorState(error);
      const panel = createStatePanel({ kind: "error", title: details.title, message: details.message });
      const retry = element("button", "button button--secondary", "重试");
      retry.type = "button";
      retry.addEventListener("click", () => void run(append ? { ...nextState, cursor: undefined } : nextState, true));
      panel.querySelector("div")?.append(retry);
      if (append) { panel.classList.add("search-append-error"); results.append(panel);
        results.querySelector(".pagination button")?.removeAttribute("disabled"); }
      else results.replaceChildren(panel);
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(numericTimer);
    if (form.dataset.numericComplete === "false") return;
    const draft = stateFromForm(form);
    const nextState = { ...draft, ...(draft.query === state.query ? {
      automaticConditions: state.automaticConditions, ignoredConditions: state.ignoredConditions } : {}) };
    const invalid = validateSearchState(nextState);
    if (invalid) {
      if (validation) {
        validation.textContent = invalid;
        validation.hidden = false;
      }
      return;
    }
    navigate(nextState);
    void run(nextState, true);
  });

  form.addEventListener("filterschange", (event) => {
    clearTimeout(numericTimer);
    const apply = (): void => {
      if (disposed) return;
      const draft = stateFromForm(form);
      // Filtering applies to submitted words, preserving an unfinished draft.
      const next = { ...draft, query: state.query, automaticConditions: state.automaticConditions, ignoredConditions: state.ignoredConditions };
      navigate(next);
      void run(next);
    };
    if ((event as CustomEvent<{ debounce: boolean }>).detail.debounce) {
      requestController?.abort(); ++requestSequence;
      results.setAttribute("aria-busy", "false");
      if (form.dataset.numericComplete !== "false") numericTimer = setTimeout(apply, 400);
    } else apply();
  });

  form.addEventListener("reset", (event) => {
    event.preventDefault();
    clearTimeout(numericTimer);
    requestController?.abort();
    const emptyState = parseSearchState(new URLSearchParams());
    navigate(emptyState);
    form.dispatchEvent(new Event("clearfilters"));
    if (validation) validation.hidden = true;
    void run(emptyState);
  });

  copyButton?.addEventListener("click", async () => {
    if (!copyStatus) return;
    try {
      if (options.copyText) await options.copyText(options.currentUrl());
      else await navigator.clipboard.writeText(options.currentUrl());
      copyStatus.textContent = "链接已复制";
    } catch {
      copyStatus.textContent = "复制失败，请从地址栏复制";
    }
  });

  void run(state, false, true);

  return () => {
    disposed = true;
    clearTimeout(numericTimer);
    closeFilters();
    document.removeEventListener("keydown", modalKeydown);
    window.removeEventListener("resize", resizeFilters);
    requestController?.abort();
    facetController.abort();
    window.removeEventListener("scroll", savePosition);
  };
}

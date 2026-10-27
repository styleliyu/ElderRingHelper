import { createSearchForm, stateFromForm } from "./filters";
import { ApiClientError, type ApiClient } from "../api/client";
import type { SearchEvidence, SearchResponse, SearchResult } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { entryThumbnail } from "../components/entry-image";
import { entryHash } from "../router";
import { SearchCache, type SearchPosition } from "./cache";
import { renderCatalogResults, toCatalogRequest, equipmentHintLabel, type CatalogResponse } from "./catalog";
import {
  ENTITY_TYPES,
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
function entityTypeLabel(value: string): string {
  return ENTITY_TYPES.find(([entityType]) => entityType === value)?.[1] ?? value;
}

function sourceLabel(evidence: SearchEvidence): string {
  const source = evidence.source_refs.find((item) => typeof item.table === "string")
    ?? evidence.source_refs[0];
  if (source) {
    const table = typeof source.table === "string" ? source.table : "";
    const file = typeof source.file === "string" ? source.file : "";
    const language = /zhocn/i.test(file) ? "简体中文" : /engus|english/i.test(file) ? "英文" : "";
    let kind = "";
    if (/TalkMsg/i.test(table)) kind = `游戏内${language}对话 · 角色台词`;
    else if (/WeaponName/i.test(table)) kind = `游戏内${language}文本 · 武器名称与说明`;
    else if (/GoodsName/i.test(table)) kind = `游戏内${language}文本 · 道具名称与说明`;
    else if (/AccessoryName/i.test(table)) kind = `游戏内${language}文本 · 护符名称与说明`;
    else if (/ProtectorName/i.test(table)) kind = `游戏内${language}文本 · 防具名称与说明`;
    else if (/MagicName/i.test(table)) kind = `游戏内${language}文本 · 法术名称与说明`;
    const recordIds = Array.isArray(source.record_ids)
      ? source.record_ids.filter((value) => typeof value === "string" || typeof value === "number")
      : [];
    if (kind && recordIds.length === 1) return kind;
    if (kind && recordIds.length > 1) {
      return `${kind} · ${recordIds.length} ${/TalkMsg/i.test(table) ? "条连续记录" : "条记录"}`;
    }
    if (kind) return kind;
  }
  const releasable = evidence.publicly_releasable
    ?? evidence.source_refs.find((source) => typeof source.publicly_releasable === "boolean")?.publicly_releasable;
  if (releasable === true) return "公开来源";
  if (releasable === false) return "游戏资料";
  return evidence.source_refs.length ? "游戏资料" : "来源尚未确认";
}

function evidenceSummary(evidence: SearchEvidence): string {
  const text = evidence.text?.trim();
  if (text) return text.length > 260 ? `${text.slice(0, 257)}…` : text;
  if (evidence.structured_fact) {
    const labels: Record<string, string> = { weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗", region: "区域", location: "地点" };
    const entries = Object.entries(evidence.structured_fact)
      .filter(([key, value]) => key in labels && (typeof value === "string" || typeof value === "number"))
      .slice(0, 3)
      .map(([key, value]) => `${labels[key]}：${String(value)}`);
    if (entries.length) return entries.join(" · ");
  }
  return "查看词条了解详细数值与获取方式。";
}

function renderEvidence(evidence: SearchEvidence): HTMLElement {
  const item = element("li", "evidence-snippet");
  const meta = element("div", "evidence-meta");
  meta.append(
    element("span", "evidence-kind", ({ chunk: "原文", stat: "数值", acquisition: "获取方式", fact: "资料", relation: "关联资料" } as Record<string, string>)[evidence.evidence_type] ?? "资料"),
    element("span", "source-label", sourceLabel(evidence)),
  );
  item.append(meta, element("p", undefined, evidenceSummary(evidence)));
  return item;
}

function renderResultCard(result: SearchResult, weak = false): HTMLElement {
  const card = element("article", weak ? "result-card result-card--weak" : "result-card");
  const heading = element("div", "result-card__heading");
  const title = element("h3");
  const link = element("a", "result-link", result.article_name || result.display_name || "未命名词条");
  link.id = `search-result-${result.entity_id}`;
  link.href = entryHash(result.article_entity_id || result.entity_id);
  title.append(link);
  if (result.name_en?.trim() && result.name_en.trim() !== link.textContent) {
    const english = element("small", "result-name-en", result.name_en); english.lang = "en";
    title.append(english);
  }
  const thumbnail = entryThumbnail(result.image, result.display_name);
  const type = element("span", "entity-type", entityTypeLabel(result.entity_type || "unknown"));
  const hint = equipmentHintLabel(result.equipment_hint);
  if (hint) type.textContent += ` · ${hint}`;
  if (thumbnail) {
    heading.classList.add("result-card__heading--illustrated");
    const text = element("div", "result-card__title");
    text.append(title, type);
    heading.append(thumbnail, text);
  } else heading.append(title, type);
  card.append(heading);
  if (result.article_name && result.article_name !== result.display_name) {
    card.append(element("p", "muted result-matched-configuration", `匹配配置：${result.display_name}`));
  }
  const details = element("details", "result-evidence");
  details.append(element("summary", undefined, "依据与匹配详情"));

  if (result.reasons.length) {
    const reasons = element("ul", "reason-list");
    for (const reason of result.reasons.slice(0, 3)) reasons.append(element("li", undefined, reason));
    details.append(reasons);
  }

  const evidence = result.evidence.slice(0, 2);
  if (evidence.length) {
    const list = element("ul", "evidence-list");
    list.setAttribute("aria-label", "证据摘要");
    for (const item of evidence) list.append(renderEvidence(item));
    details.append(list);
  } else {
    details.append(element("p", "muted result-card__notice", "暂无可展示的依据。"));
  }
  card.append(details);
  return card;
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
  state: SearchState,
  nextPage: (cursor: string) => void,
): void {
  target.replaceChildren();
  target.setAttribute("aria-busy", "false");
  const corrections = response.weak_results.length > 0 && response.weak_results.every((result) => result.hit_channels?.includes("fuzzy"));

  const meta = element("div", "result-meta");
  const summary = element("div");
  summary.append(
    element("p", "eyebrow", "相关词条"),
    element("h2", undefined, `${response.total} 条结果`),
    element("p", "muted", state.cursor ? "后续结果 · 名称匹配优先" : "名称匹配优先"),
  );
  const stateTag = element("span", "result-status", response.status === "ok" ? "检索完成" : response.status === "ambiguous" ? "存在歧义" : "未找到");
  meta.append(summary, stateTag);
  target.append(meta);

  if (response.status === "ambiguous") {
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
    const byId = new Map(response.groups.flatMap((group) => group.results).map((result) => [result.entity_id, result]));
    const ordered = response.ordered_result_ids;
    if (ordered && ordered.length === byId.size && new Set(ordered).size === ordered.length && ordered.every((id) => byId.has(id))) {
      const grid = element("div", "result-grid result-grid--ordered");
      for (const id of ordered) grid.append(renderResultCard(byId.get(id)!));
      groups.append(grid);
    } else {
      const rendered = new Set<string>();
      for (const group of response.groups) {
        const section = element("section", "result-group");
        const heading = element("div", "result-group__heading");
        heading.append(element("h2", undefined, entityTypeLabel(group.name)), element("span", "count-badge", String(group.total)));
        const grid = element("div", "result-grid");
        for (const result of group.results) {
          if (rendered.has(result.entity_id)) continue;
          rendered.add(result.entity_id); grid.append(renderResultCard(result));
        }
        if (!grid.childElementCount) continue;
        section.append(heading, grid);
        groups.append(section);
      }
    }
    target.append(groups);
  }

  if (response.weak_results.length || response.weak_total > 0) {
    const weak = element("section", "weak-results");
    const heading = element("div", "result-group__heading");
    heading.append(element("h2", undefined, corrections ? "你是否想找" : "可能相关"), element("span", "count-badge", String(response.weak_total)));
    weak.append(heading, element("p", "muted", corrections ? "名称可能输入有误，以下是接近的现有名称，请确认后查看。" : "这些候选依据较弱，可能并非你要找的词条，请结合原文确认。"));
    const grid = element("div", "result-grid");
    for (const result of response.weak_results) grid.append(renderResultCard(result, true));
    weak.append(grid);
    target.append(weak);
  }

  if (response.next_cursor) {
    const pagination = element("nav", "pagination");
    pagination.setAttribute("aria-label", "搜索结果分页");
    const hint = element("p", "muted", state.cursor ? "当前为后续结果页；可使用浏览器返回上一页。" : "还有更多由服务排序的结果。" );
    const next = element("button", "button button--secondary", "加载下一页");
    next.type = "button";
    next.addEventListener("click", () => nextPage(response.next_cursor as string));
    pagination.append(hint, next);
    target.append(pagination);
  }
}

function errorState(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return { title: "检索超时", message: "请稍后重试，当前检索条件已保留。" };
    if (error.kind === "network") return { title: "无法连接资料库", message: "请检查网络后重试，当前检索条件已保留。" };
    if (error.code === "cursor_mismatch" || error.code === "invalid_cursor") {
      return { title: "下一页暂不可用", message: "资料或筛选条件可能已变化，请返回第一页重新检索。" };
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

  const run = async (nextState: SearchState, refresh = false, restore = false): Promise<void> => {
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
      const response = options.cache && options.api.diagnostics
        ? await options.cache.search(options.api as Pick<ApiClient, "search" | "diagnostics">, toSearchRequest(nextState), controller.signal, refresh)
        : await options.api.search<SearchResponse>(toSearchRequest(nextState), controller.signal);
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      renderResponse(results, response, nextState, (cursor) => {
        const pageState = { ...nextState, cursor };
        navigate(pageState);
        void run(pageState);
      });
      const refreshButton = element("button", "button button--quiet", "重新搜索");
      refreshButton.type = "button";
      refreshButton.addEventListener("click", () => void run(nextState, true));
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
      retry.addEventListener("click", () => void run(nextState, true));
      panel.querySelector("div")?.append(retry);
      results.replaceChildren(panel);
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(numericTimer);
    if (form.dataset.numericComplete === "false") return;
    const nextState = stateFromForm(form);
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
      const next = { ...draft, query: state.query };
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

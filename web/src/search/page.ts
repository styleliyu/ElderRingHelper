import { createSearchForm, stateFromForm } from "./filters";
import { renderVisualResults, type VisualResponse } from "./visual";
import { iconSearchButton } from "./icon-dialog";
import { ApiClientError, type ApiClient } from "../api/client";
import type { DiagnosticsResponse, ScopeCapability, PlayerSearchResponse, PlayerSearchResult } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { AFFINITY_LABELS_EN, isEn, MECHANIC_LABELS_EN, t } from "../i18n";
import { SearchCache, type SearchPosition } from "./cache";
import { bindingLabel, originalQueryButton, prepareSearchPresentation, renderQuestionNotice, type SearchPresentation } from "./question";
import { renderCatalogItem, renderCatalogResults, toCatalogRequest, type CatalogResponse, type ResultActions } from "./catalog";
import { type SavedLibrary, savedSearch, savedToggle } from "../saved";
import {
  parseSearchState,
  searchHash,
  type SearchState,
  toSearchRequest,
  validateSearchState,
} from "./state";

interface SearchPageOptions {
  api: Pick<ApiClient, "search"> & Partial<Pick<ApiClient, "diagnostics" | "catalog" | "datasetId" | "visualSearch" | "iconSearch">>;
  visualAvailable?: Promise<boolean>;
  guide?: boolean;
  iconAvailable?: Promise<boolean>;
  query: URLSearchParams;
  navigate: (hash: string) => void;
  replaceNavigate?: (hash: string) => void;
  currentUrl: () => string;
  copyText?: (value: string) => Promise<void>;
  cache?: SearchCache;
  initialDiagnostics?: Promise<DiagnosticsResponse>;
  library?: SavedLibrary;
  resultActions?: ResultActions;
  readPosition?: () => SearchPosition | null;
  writePosition?: (position: SearchPosition) => void;
  scopeCapability?: ScopeCapability | null;
}

function element<K extends keyof HTMLElementTagNameMap>(tag: K, className?: string, text?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function articleId(result: PlayerSearchResult): string {
  return result.article_entity_id || result.entity_id;
}

function renderSearchResult(
  result: PlayerSearchResult, actions?: ResultActions, datasetId?: string, binding?: string,
): HTMLLIElement {
  const context = element("div");
  if (binding) context.append(element("p", "muted result-skill-binding", binding));
  if (result.same_name_hint) context.append(element("p", "result-same-name-hint", `${t("同名词条说明：", "Same-name note: ")}${result.same_name_hint}`));
  if (result.article_name && result.article_name !== result.display_name) {
    context.append(element("p", "muted result-matched-configuration", `${t("匹配配置：", "Matched config: ")}${result.display_name}`));
  }
  if (result.matching_configurations?.length) {
    const configurations = element("details", "result-matched-configuration");
    configurations.append(element("summary", undefined, t("匹配配置", "Matching Configurations")));
    for (const row of result.matching_configurations) {
      const affinityZh: Record<string, string> = {
        standard: "普通", heavy: "厚重", keen: "锋利", quality: "优质", fire: "火焰",
        flame_art: "焰术", lightning: "雷电", sacred: "神圣", magic: "魔力", cold: "寒冷", poison: "毒", blood: "血", occult: "神秘",
      };
      const affinity = row.affinity
        ? (isEn() ? (AFFINITY_LABELS_EN[row.affinity] ?? affinityZh[row.affinity]) : affinityZh[row.affinity])
        : undefined;
      const contextLabel = row.context === "pvp" ? "PvP" : row.context === "pve" ? "PvE" : t("通用数值", "General Stats");
      const label = `${row.entity_name && row.entity_name !== result.display_name ? row.entity_name + " · " : ""}${affinity ?? (row.affinity ? t("匹配配置", "Matched Config") : t("原始配置", "Base Config"))}${row.upgrade_level == null ? "" : ` +${row.upgrade_level}`} · ${contextLabel}`;
      const namesZh: Record<string, string> = {
        weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗",
        strength: "力量", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
        bleed: "出血", frost: "冻伤", poison: "中毒", scarlet_rot: "猩红腐败", sleep: "催眠", madness: "发狂", death_blight: "死诞",
      };
      const namesEn: Record<string, string> = {
        weight: "Weight", fp_cost: "FP Cost", stamina_cost: "Stamina Cost",
        ...MECHANIC_LABELS_EN,
      };
      const fieldName = (k: string): string => (isEn() ? (namesEn[k] ?? k) : (namesZh[k] ?? k));
      const values = Object.entries(row.values ?? {}).flatMap(([key, value]) => {
        if (value == null) return [];
        if (typeof value === "object") {
          return Object.entries(value)
            .filter(([, n]) => typeof n === "number")
            .map(([field, n]) => isEn()
              ? `${fieldName(field)} ${key === "requirements" ? "Req" : "Buildup"} ${n}`
              : `${fieldName(field)}${key === "requirements" ? "需求" : "积累"} ${n}`);
        }
        return [`${fieldName(key)} ${value}`];
      });
      const branch = row.branches?.length
        ? (isEn()
          ? ` · Matched auto-filter branch ${row.branches.map(i => i + 1).join(", ")}`
          : ` · 命中自动条件分支 ${row.branches.map(i => i + 1).join("、")}`)
        : "";
      configurations.append(element("p", "muted", `${label}${branch}${isEn() ? ": " : "："}${values.join(" · ")}`));
    }
    context.append(configurations);
  }
  const row = renderCatalogItem({
    id: articleId(result),
    name: result.article_name || result.display_name || t("未命名词条", "Untitled Entry"),
    name_en: result.name_en,
    type: result.entity_type,
    dlc: null,
    image: result.image,
    equipment_hint: result.equipment_hint,
    disambiguation_hint: result.disambiguation_hint,
    disambiguation_hint_en: result.disambiguation_hint_en,
    mod_diff: result.mod_diff,
  }, context.childElementCount ? context : undefined, actions, datasetId);
  row.dataset.groupId = result.group_id;
  row.dataset.articleId = articleId(result);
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
  response: PlayerSearchResponse,
  nextPage: (cursor: string) => void,
  actions?: ResultActions,
  searchedQuery = "",
  datasetId?: string,
): SearchPresentation {
  target.replaceChildren();
  target.setAttribute("aria-busy", "false");
  const presentation = prepareSearchPresentation(response);
  const rows = response.groups.flatMap(group => group.results);
  const byId = new Map(rows.map(result => [result.entity_id, result]));
  const ordered = response.ordered_result_ids;
  const ranked = ordered && ordered.length === byId.size && new Set(ordered).size === ordered.length && ordered.every(id => byId.has(id))
    ? ordered.map(id => byId.get(id)!) : rows;
  const seen = new Set<string>();
  const unseen = (result: PlayerSearchResult): boolean => {
    const id = articleId(result);
    if (seen.has(id)) return false;
    seen.add(id);
    return true;
  };
  const main = ranked.filter(unseen);
  const references = response.weak_results.filter(unseen);
  const corrections = references.length > 0 && references.every((result) => result.hit_channels?.includes("fuzzy"));

  const headingBar = element("div", "results-header");
  const headingTitle = element("div", "results-header__title");
  headingTitle.append(element("h2", undefined, t("搜索结果", "Search Results")));
  if (main.length) {
    const displayedTotal = typeof response.total === "number" && response.total > 0 ? response.total : main.length;
    headingTitle.append(element("span", "count-badge", String(displayedTotal)));
  }
  headingBar.append(headingTitle);
  target.append(headingBar);

  if (response.status === "ambiguous" && !presentation.prompt && !response.query_conditions?.issues?.length) {
    target.append(statusNotice(
      "ambiguous",
      t("找到多个可能的词条", "Multiple possible entries found"),
      t("可以从结果中选择，或按类型和地点缩小范围。", "Pick from the matches below or narrow by category and filters."),
    ));
  }
  if (response.degraded_reason) {
    target.append(statusNotice(
      "degraded",
      t("部分资料暂时无法加载", "Some data is temporarily unavailable"),
      t("请稍后重新搜索。", "Please try searching again later."),
    ));
  }

  if (presentation.prompt) {
    target.append(createStatePanel(presentation.prompt));
  } else if (!main.length) {
    const emptyMsg = corrections
      ? t("可以试试下方的相近名称。", "Try one of the similar names below.")
      : searchedQuery
        ? (isEn()
          ? `No entries matched "${searchedQuery}" in the current scope. Try another keyword, clear filters, or switch datasets.`
          : `当前范围下没有与「${searchedQuery}」匹配的词条。可以换个关键词、减少筛选条件，或确认当前资料集。`)
        : t("试试换个关键词，或减少筛选条件。", "Try a different keyword or fewer filters.");
    target.append(createStatePanel({
      kind: "empty",
      title: corrections ? t("没有找到这个名称", "Entry name not found") : t("未找到匹配词条", "No matching entries"),
      message: emptyMsg,
    }));
  } else {
    const groups = element("div", "result-groups");
    const list = element("ul", "catalog-results");
    for (const result of main) {
      const binding = bindingLabel(presentation.conditions?.question, result.entity_id);
      list.append(renderSearchResult(result, actions, datasetId, binding));
    }
    groups.append(list);
    target.append(groups);
  }

  if (references.length) {
    const weak = element("section", "weak-results");
    const heading = element("div", "result-group__heading");
    heading.append(element("h2", undefined, corrections ? t("你是否想找", "Did you mean") : t("可能相关", "Related")));
    weak.append(heading);
    const grid = element("ul", "catalog-results");
    for (const result of references) grid.append(renderSearchResult(result, actions, datasetId));
    weak.append(grid);
    target.append(weak);
  }

  if (response.next_cursor) {
    const pagination = element("nav", "pagination");
    pagination.setAttribute("aria-label", t("搜索结果分页", "Search results pagination"));
    const next = element("button", "button button--secondary", t("查看更多", "Load more"));
    next.type = "button";
    next.addEventListener("click", () => nextPage(response.next_cursor as string));
    pagination.append(next);
    target.append(pagination);
  } else if (response.query_conditions?.retention_unavailable) {
    target.append(element("p", "muted result-end", t("请缩小范围重新搜索。", "Narrow your filters and search again.")));
  }
  return presentation;
}

function mergeResponses(before: PlayerSearchResponse, after: PlayerSearchResponse): PlayerSearchResponse {
  if (before.build_id !== after.build_id) throw new ApiClientError(t("资料已变化，请重新搜索。", "Dataset updated; please search again."), "http", 409, "cursor_mismatch");
  const seen = new Set(before.groups.flatMap(group => group.results).map(row => row.group_id));
  const groups = before.groups.map(group => ({ ...group, results: [...group.results] }));
  for (const group of after.groups) {
    let target = groups.find(row => row.name === group.name);
    if (!target) { target = { ...group, results: [] }; groups.push(target); }
    for (const result of group.results) if (!seen.has(result.group_id)) { seen.add(result.group_id); target.results.push(result); }
  }
  const articles = new Set(groups.flatMap(group => group.results).map(articleId));
  const weak: PlayerSearchResult[] = [];
  for (const result of [...before.weak_results, ...after.weak_results]) {
    const id = articleId(result);
    if (articles.has(id)) continue;
    articles.add(id);
    weak.push(result);
  }
  return {
    ...after,
    groups,
    ordered_result_ids: [...new Set([...(before.ordered_result_ids ?? []), ...(after.ordered_result_ids ?? [])])],
    weak_results: weak,
    facets: after.facets ?? before.facets,
    facet_scope: after.facet_scope ?? before.facet_scope,
  };
}

function errorState(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") {
      return {
        title: t("检索超时", "Search Timed Out"),
        message: t("请稍后重试，当前检索条件已保留。", "Please try again; your filters have been kept."),
      };
    }
    if (error.kind === "network") {
      return {
        title: t("无法连接资料库", "Connection Error"),
        message: t("请检查网络后重试，当前检索条件已保留。", "Check your network connection and retry; your filters have been kept."),
      };
    }
    if (error.code === "cursor_mismatch" || error.code === "invalid_cursor") {
      return {
        title: t("更多结果暂不可用", "Cannot Load More Results"),
        message: t("排序结果可能已过期，或资料、条件已变化。已保留现有内容，请重新搜索。", "The pagination state expired or filters changed. Existing results are kept; please search again."),
      };
    }
    return { title: t("检索请求失败", "Search Failed"), message: t("请重试。", "Please try again.") };
  }
  return { title: t("检索请求失败", "Search Failed"), message: t("请重试。", "Please try again.") };
}

export function mountSearchPage(container: HTMLElement, options: SearchPageOptions): () => void {
  let state = parseSearchState(options.query);
  const dataset = options.api.datasetId ?? "eldenring";
  let activeScopeCap: ScopeCapability | null = options.scopeCapability ?? null;
  const knownScopeSupported = (cap: ScopeCapability | null): boolean =>
    cap !== null ? cap.supported : dataset === "eldenring";
  let scopeSupported = knownScopeSupported(activeScopeCap);
  const initialRequestedNonAllScope = state.contentScope !== "all";
  let scopeAdjusted = activeScopeCap !== null && !activeScopeCap.supported && initialRequestedNonAllScope;
  if (scopeAdjusted) state = { ...state, contentScope: "all" };
  let requestController: AbortController | null = null;
  let requestSequence = 0;
  let disposed = false;
  let numericTimer: ReturnType<typeof setTimeout> | undefined;
  let displayed: PlayerSearchResponse | null = null;
  let firstCursor: string | null = null;

  const workspace = element("div", "search-workspace");
  const form = createSearchForm(state, dataset, options.guide);
  const lifetime = new AbortController();
  void options.iconAvailable?.then(available => {
    if (!available || disposed || !options.api.iconSearch) return;
    const button = iconSearchButton(options.api.iconSearch.bind(options.api), dataset,
      () => ({ ...toCatalogRequest(stateFromForm(form)), offset: 0 }), false, lifetime.signal);
    form.querySelector(".search-primary")?.append(button);
  });
  const visualReady = options.visualAvailable?.then(available => {
    if (!available || disposed || !options.api.visualSearch) return false;
    form.dispatchEvent(new Event("enablevisual"));
    return true;
  });
  const library = options.library;
  const actions = options.resultActions ?? (library ? (id: string, label: string) =>
    savedToggle(library, dataset, () => ({ kind: "entry", id, label })) : undefined);
  const savedFilter = library && savedToggle(library, dataset, () => savedSearch(new URLSearchParams(searchHash(state).split("?")[1])));
  if (savedFilter) form.querySelector(".search-actions")?.append(savedFilter);
  const replaceState = (next: SearchState): void => {
    state = next;
    savedFilter?.dispatchEvent(new Event("refreshsaved"));
    options.replaceNavigate?.(searchHash(state));
  };
  workspace.addEventListener("savedchange", () => {
    for (const control of workspace.querySelectorAll(".save-control")) control.dispatchEvent(new Event("refreshsaved"));
  });

  const filterPanel = form.querySelector<HTMLElement>(".search-filters")!;
  const filterHeading = filterPanel.querySelector<HTMLElement>(".filter-heading");
  const scopeSelect = form.querySelector<HTMLSelectElement>("[name=content_scope]");
  const scopeField = scopeSelect?.closest<HTMLLabelElement>("label") ?? null;
  let scopeBanner: HTMLElement | null = null;

  const scopeNoticeText = (cap: ScopeCapability | null): string =>
    isEn()
      ? (cap?.message_en || "Base/DLC scope is unavailable for this dataset; switched to all content.")
      : (cap?.message_zh || "当前数据集没有可靠的本体／DLC 范围资料，已改为显示全部内容。");

  const showScopeAdjustmentBanner = (cap: ScopeCapability | null): void => {
    if (!scopeBanner) {
      scopeBanner = element("div", "search-notice scope-adjustment-banner");
      scopeBanner.setAttribute("role", "status");
      results.before(scopeBanner);
    }
    scopeBanner.hidden = false;
    scopeBanner.replaceChildren(element("p", undefined, scopeNoticeText(cap)));
  };

  const applyScopeCapability = (
    requested: SearchState,
    cap: ScopeCapability | null | undefined,
    adjustedFromResponse?: boolean,
  ): SearchState => {
    if (cap) {
      activeScopeCap = cap;
      scopeSupported = cap.supported;
    }
    const adjusted = state.contentScope !== "all" && (adjustedFromResponse || cap?.supported === false);
    if (adjusted) replaceState({ ...state, contentScope: "all" });
    const hadScope = scopeField && filterPanel.contains(scopeField);
    if (!scopeSupported) {
      if (scopeSelect) scopeSelect.value = "all";
      scopeField?.remove();
      if (adjusted || adjustedFromResponse || scopeAdjusted) {
        scopeAdjusted = true;
        showScopeAdjustmentBanner(activeScopeCap);
      }
    } else {
      if (scopeField && !hadScope) {
        if (filterHeading) filterHeading.after(scopeField);
        else filterPanel.prepend(scopeField);
      }
      if (scopeSelect) scopeSelect.value = state.contentScope;
      if (scopeBanner) {
        scopeBanner.remove();
        scopeBanner = null;
      }
    }
    if (adjusted || hadScope !== scopeSupported) form.dispatchEvent(new Event("refreshselected"));
    return requested.contentScope === state.contentScope ? requested : { ...requested, contentScope: state.contentScope };
  };

  if (!scopeSupported) {
    if (scopeSelect) scopeSelect.value = "all";
    scopeField?.remove();
  }
  let catalogMeta: Pick<CatalogResponse, "numeric_fields" | "category_labels"> = {};
  let metaLoaded = false;
  let facetSignature = "";
  let lastDynamicFacets: CatalogResponse["facets"] | null = null;
  const updateFacets = (data: CatalogResponse): void => {
    if (data.numeric_fields) catalogMeta.numeric_fields = data.numeric_fields;
    if (data.category_labels) catalogMeta.category_labels = data.category_labels;
    if (data.numeric_fields || data.category_labels) metaLoaded = true;
    lastDynamicFacets = data.facets;
    const merged: CatalogResponse = {
      ...data,
      numeric_fields: data.numeric_fields ?? catalogMeta.numeric_fields,
      category_labels: data.category_labels ?? catalogMeta.category_labels,
    };
    const signature = JSON.stringify([merged.facets, merged.numeric_fields, merged.category_labels, merged.mod_diff_applicable]);
    if (signature === facetSignature && !form.dataset.modDiffAutoAdjusted) return;
    facetSignature = signature;
    const before = JSON.stringify(toCatalogRequest(stateFromForm(form)));
    form.dispatchEvent(new CustomEvent("facetdata", { detail: merged }));
    const autoAdjusted = Boolean(form.dataset.modDiffAutoAdjusted);
    if (before !== JSON.stringify(toCatalogRequest(stateFromForm(form))) || autoAdjusted) {
      form.dispatchEvent(new CustomEvent("filterschange", { detail: { debounce: false, replace: autoAdjusted } }));
    }
  };
  const results = element("section", "search-results");
  results.setAttribute("aria-label", t("检索结果", "Search results"));
  results.setAttribute("aria-live", "polite");
  workspace.append(form, results);
  if (scopeAdjusted) {
    showScopeAdjustmentBanner(activeScopeCap);
    options.replaceNavigate?.(searchHash(state));
  }
  container.replaceChildren(workspace);
  const filterToggle = element("button", "filter-orb", t("筛选", "Filters"));
  filterToggle.type = "button";
  filterToggle.setAttribute("aria-controls", "search-filter-panel");
  filterToggle.setAttribute("aria-expanded", "false");
  const primary = form.querySelector<HTMLElement>(".search-primary")!;
  const selectedFilters = form.querySelector(".selected-filters")!;
  const updateFilterCount = (): void => {
    const count = selectedFilters.childElementCount;
    filterToggle.textContent = count ? `${t("筛选", "Filters")} (${count})` : t("筛选", "Filters");
  };
  const filterObserver = new MutationObserver(updateFilterCount);
  filterObserver.observe(selectedFilters, { childList: true });
  updateFilterCount();
  primary.append(filterToggle);
  const backdrop = element("div", "filter-backdrop"); backdrop.hidden = true;
  let previousOverflow = "";
  const filterBackground = (): HTMLElement[] => [primary, results, ...container.closest(".app-shell")?.querySelectorAll<HTMLElement>(".site-header, .page-title") ?? []];
  const closeFilters = (): void => {
    if (!workspace.classList.contains("filters-open")) return;
    workspace.classList.remove("filters-open"); backdrop.hidden = true;
    filterToggle.setAttribute("aria-expanded", "false");
    filterPanel.removeAttribute("role"); filterPanel.removeAttribute("aria-modal");
    document.body.style.overflow = previousOverflow;
    filterBackground().forEach(node => { node.inert = false; });
    if (!disposed) filterToggle.focus({ preventScroll: true });
  };
  filterToggle.onclick = () => {
    previousOverflow = document.body.style.overflow; document.body.style.overflow = "hidden";
    workspace.classList.add("filters-open"); backdrop.hidden = false;
    filterToggle.setAttribute("aria-expanded", "true"); filterPanel.setAttribute("role", "dialog");
    filterBackground().forEach(node => { node.inert = true; });
    filterPanel.setAttribute("aria-modal", "true"); filterPanel.querySelector<HTMLElement>("button")?.focus();
  };
  backdrop.onclick = closeFilters;
  form.querySelector<HTMLButtonElement>(".filter-close")!.onclick = closeFilters;
  const resizeFilters = (): void => {
    if (window.matchMedia("(min-width: 58rem)").matches) closeFilters();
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
  workspace.append(backdrop);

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
  const isStaleResponse = (sequence: number, controller: AbortController): boolean =>
    disposed
    || controller.signal.aborted
    || sequence !== requestSequence
    || (options.api.datasetId ?? "eldenring") !== dataset;

  const loadFacets = (metaOnly = false): void => {
    const controller = requestController;
    const sequence = requestSequence;
    if (!controller || controller.signal.aborted || !options.api.catalog) return;
    if (metaOnly && metaLoaded) return;
    const request = toCatalogRequest({ ...state, offset: 0 });
    if (metaOnly) request.limit = 1;
    void options.api.catalog<CatalogResponse>(request, controller.signal)
      .then((data) => {
        if (isStaleResponse(sequence, controller)) return;
        updateFacets(metaOnly && lastDynamicFacets ? { ...data, facets: lastDynamicFacets } : data);
        assignFocusIds();
      })
      .catch(() => {
        if (isStaleResponse(sequence, controller) || metaOnly) return;
        form.querySelector(".catalog-facets")?.append(element(
          "p",
          "muted",
          t("详细筛选暂时无法加载，已选条件仍保留。", "Detailed filters could not be loaded; selected filters are preserved."),
        ));
      });
  };
  window.addEventListener("scroll", savePosition, { passive: true });
  workspace.addEventListener("focusin", savePosition);
  workspace.addEventListener("click", savePosition, { capture: true });

  const navigate = (nextState: SearchState, replace = false): void => {
    savePosition();
    state = nextState;
    savedFilter?.dispatchEvent(new Event("refreshsaved"));
    if (replace && options.replaceNavigate) options.replaceNavigate(searchHash(nextState));
    else options.navigate(searchHash(nextState));
  };

  const hasExtraActiveFilters = (s: SearchState): boolean => {
    if (s.contentScope !== "all") return true;
    const cf = s.catalogFilters;
    if (!cf) return false;
    return Boolean(
      (cf.mod_diff && cf.mod_diff !== "all")
      || cf.weapon_types?.length
      || cf.effects?.length
      || cf.regions?.length
      || cf.acquisition_types?.length
      || cf.factions?.length
      || cf.subcategories?.length
      || cf.armor_slots?.length
      || cf.place_regions?.length
      || cf.numeric_conditions?.length,
    );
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
    if (!results.childElementCount) results.replaceChildren(createStatePanel({ kind: "loading", title: t("正在检索", "Loading"), message: t("正在查询词条资料。", "Fetching entries…") }));
    try {
      if (nextState.visual) {
        const enabled = await visualReady;
        if (isStaleResponse(sequence, controller)) return;
        if (!enabled || !options.api.visualSearch) {
          nextState = { ...nextState, visual: undefined };
          replaceState(nextState);
          const notice = element("p", "muted search-query-hint", t("当前库未启用外观检索，已切回综合搜索。", "Appearance search is unavailable here. Using standard search."));
          notice.setAttribute("role", "status");
          form.querySelector(".search-primary")?.append(notice);
        } else if (nextState.query) {
          const response = await options.api.visualSearch<VisualResponse>({
            ...toCatalogRequest(nextState), query: nextState.query, offset: 0,
          }, controller.signal);
          if (isStaleResponse(sequence, controller)) return;
          if (response.dataset_id !== dataset) throw new Error("Unexpected visual dataset");
          displayed = null;
          firstCursor = null;
          renderVisualResults(results, response, actions);
          results.setAttribute("aria-busy", "false");
          assignFocusIds();
          loadFacets(false);
          if (restore && restored?.hash === searchHash(nextState)) {
            window.scrollTo({ top: restored.scrollY, behavior: "instant" });
          }
          return;
        }
      }
      if (!nextState.query) {
        if (!options.api.catalog) {
          results.replaceChildren(createStatePanel({
            kind: "empty",
            title: t("浏览所选范围", "Browse Catalog"),
            message: t("输入关键词搜索，或按分类浏览词条。", "Enter a keyword to search, or browse entries by category."),
          }));
          results.setAttribute("aria-busy", "false");
          return;
        }
        const response = await options.api.catalog<CatalogResponse>(toCatalogRequest(nextState), controller.signal);
        if (isStaleResponse(sequence, controller)) return;
        nextState = applyScopeCapability(nextState, response.scope_capability, response.scope_adjusted);
        updateFacets(response);
        if (isStaleResponse(sequence, controller)) return;
        renderCatalogResults(results, response, (offset) => {
          const pageState = { ...nextState, offset };
          navigate(pageState);
          void run(pageState);
        }, actions, dataset, {
          category: form.dataset.category,
          hasActiveFilters: hasExtraActiveFilters(nextState),
          onClearFilters: () => {
            form.dispatchEvent(new Event("reset", { cancelable: true }));
          },
        });
        results.setAttribute("aria-busy", "false");
        assignFocusIds();
        if (restore && restored?.hash === searchHash(nextState)) {
          if (restored.focus) document.getElementById(restored.focus)?.focus({ preventScroll: true });
          window.scrollTo({ top: restored.scrollY, behavior: "instant" });
        }
        return;
      }
      const includeFacets = !append && !nextState.cursor;
      const searchRequest = toSearchRequest(nextState, includeFacets);
      let response = options.cache && options.api.diagnostics
        ? await options.cache.search(
          options.api as Pick<ApiClient, "search" | "diagnostics">, searchRequest, controller.signal,
          refresh, restore ? options.initialDiagnostics : undefined,
        )
        : await options.api.search(searchRequest, controller.signal);
      if (isStaleResponse(sequence, controller)) return;
      nextState = applyScopeCapability(nextState, response.scope_capability, response.scope_adjusted);
      const baseState = { ...nextState, cursor: undefined };
      const viewKey = `${options.api.datasetId ?? "eldenring"}|${searchHash(baseState)}`;
      const nextPage = (cursor: string): void => { void run({ ...baseState, cursor }, false, false, true); };
      if (append && displayed) {
        const merged = mergeResponses(displayed, response);
        const fragment = element("div"); renderResponse(fragment, merged, nextPage, actions, nextState.query, dataset);
        results.querySelector(".pagination")?.remove(); results.querySelector(".result-end")?.remove();
        results.querySelector(".search-append-error")?.remove();
        const nextCount = fragment.querySelector(".results-header .count-badge");
        const curCount = results.querySelector(".results-header .count-badge");
        if (nextCount && curCount) curCount.textContent = nextCount.textContent;
        const grid = results.querySelector(".result-groups .catalog-results");
        const nextMain = fragment.querySelector(".result-groups");
        if (grid && nextMain) {
          const existing = new Set([...grid.querySelectorAll<HTMLElement>(":scope > li")].map(card => card.dataset.articleId));
          for (const card of nextMain.querySelectorAll<HTMLElement>(".catalog-results > li")) {
            if (!existing.has(card.dataset.articleId)) grid.append(card);
          }
        } else if (nextMain) results.querySelector(".state-panel")?.replaceWith(nextMain);
        const oldWeak = results.querySelector(".weak-results");
        const newWeak = fragment.querySelector(".weak-results");
        if (oldWeak && newWeak) oldWeak.replaceWith(newWeak);
        else if (newWeak) results.append(newWeak);
        else oldWeak?.remove();
        const tail = fragment.querySelector(".pagination, .result-end"); if (tail) results.append(tail);
        if (focusMore && tail instanceof HTMLElement) {
          const focus = tail.querySelector<HTMLButtonElement>('button') ?? tail;
          if (focus === tail) focus.tabIndex = -1;
          focus.focus({ preventScroll: true });
        }
        displayed = merged;
        options.cache?.saveView(viewKey, merged, firstCursor);
        results.setAttribute("aria-busy", "false");
      } else {
        firstCursor = response.next_cursor ?? null;
        if (restore && !refresh) response = options.cache?.readView(viewKey, response) ?? response;
        else options.cache?.clearView(viewKey);
        displayed = response;
        const { conditions, notice, prompt } = renderResponse(results, response, nextPage, actions, nextState.query, dataset);
        const retryOriginal = () => originalQueryButton(baseState, next => {
          navigate(next);
          void run(next, true);
        });
        if (prompt || !response.groups.length) {
          const next = element("div", "search-empty-actions");
          if (prompt) next.append(retryOriginal());
          const adjust = element("button", "button button--quiet", t("调整筛选", "Adjust filters")); adjust.type = "button";
          adjust.onclick = () => {
            if (filterToggle.getClientRects().length) filterToggle.click();
            else filterPanel.querySelector<HTMLElement>('select, input:checked')?.focus();
          };
          next.append(adjust);
          if (selectedFilters.childElementCount > 0) {
            const clearAll = element("button", "button button--secondary", t("清除筛选重试", "Clear filters & retry"));
            clearAll.type = "button";
            clearAll.onclick = () => {
              const relaxed = { ...parseSearchState(new URLSearchParams()), query: baseState.query };
              form.dispatchEvent(new Event("clearfilters"));
              form.querySelector<HTMLInputElement>("[name=query]")!.value = baseState.query;
              navigate(relaxed);
              void run(relaxed, true);
            };
            next.append(clearAll);
          }
          const report = element("a", "text-link", t("反馈这次搜索", "Report an issue with this search"));
          report.href = `#/feedback?${new URLSearchParams({ search: searchHash(baseState) })}`;
          next.append(report);
          results.querySelector(".state-panel--empty")?.after(next);
        }
        const automatic = element("section", "search-notice automatic-conditions");
        if (notice) automatic.append(renderQuestionNotice(notice, retryOriginal()));
        if (conditions?.interpretation) {
          automatic.append(element(
            "p",
            undefined,
            `${conditions.issues?.length ? t("已识别部分（尚未执行）", "Parsed (not applied)") : t("本次理解", "Interpreted as")}${isEn() ? ": " : "："}${conditions.interpretation}`,
          ));
        }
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
          automatic.append(element(
            "p",
            undefined,
            conditions.issues?.length
              ? t("已识别的条件（尚未执行）", "Detected conditions (not applied)")
              : conditions.disjunction
                ? t("本次自动条件（或者，各分支仍受手动范围限制）", "Auto conditions (OR; each branch respects manual filters)")
                : t("本次自动条件", "Auto conditions"),
          ));
          const chips = element("div", "automatic-condition-chips");
          for (const condition of conditions.applied) {
            const remove = element("button", "filter-chip", `${condition.label} ×`); remove.type = "button";
            remove.setAttribute("aria-label", isEn() ? `Remove auto condition: ${condition.label}` : `撤销自动条件：${condition.label}`);
            remove.onclick = () => { const next = { ...baseState, ignoredConditions: [...(baseState.ignoredConditions ?? []), condition.id] };
              navigate(next); void run(next, true); };
            chips.append(remove);
          }
          automatic.append(chips);
        }
        if (conditions?.issues?.length) {
          automatic.append(element("strong", undefined, t("这些条件尚未执行", "These conditions were not applied")));
          for (const issue of conditions.issues) automatic.append(element("p", undefined, issue));
          const prose = element("button", "button button--secondary", t("撤销自动条件，仅按描述搜索", "Disable auto conditions and search as text")); prose.type = "button";
          prose.onclick = () => { const next = { ...baseState, automaticConditions: false }; navigate(next); void run(next, true); };
          automatic.append(prose);
        }
        for (const notice of conditions?.notices ?? []) automatic.append(element("p", undefined, notice));
        if (automatic.childElementCount) results.prepend(automatic);
      }
      results.querySelector("[data-action=refresh-search]")?.remove();
      const refreshButton = element("button", "button button--quiet results-refresh", t("重新搜索", "Refresh"));
      refreshButton.dataset.action = "refresh-search";
      refreshButton.type = "button";
      refreshButton.addEventListener("click", () => void run(baseState, true));
      const headerHost = results.querySelector(".results-header");
      if (headerHost) headerHost.append(refreshButton);
      else results.append(refreshButton);
      assignFocusIds();
      if (restore && restored?.hash === searchHash(nextState)) {
        if (restored.focus) document.getElementById(restored.focus)?.focus({ preventScroll: true });
        window.scrollTo({ top: restored.scrollY, behavior: "instant" });
      }
      // Apply dynamic search facets when provided, or degrade explicitly when unavailable.
      if (displayed.facet_scope === "strong_matches" && displayed.facets) {
        updateFacets({
          total: displayed.total,
          offset: 0,
          limit: 30,
          items: [],
          facets: displayed.facets,
          numeric_fields: catalogMeta.numeric_fields,
          category_labels: catalogMeta.category_labels,
        });
        assignFocusIds();
        if (!metaLoaded) loadFacets(true);
      } else if (displayed.facet_scope === "unavailable") {
        const noticeEl = form.querySelector<HTMLElement>(".filter-notice");
        if (noticeEl) {
          noticeEl.hidden = false;
          noticeEl.textContent = t("当前搜索筛选计数暂不可用，已选条件仍生效。", "Facet counts are temporarily unavailable; active filters still apply.");
        }
      } else if (!append && !lastDynamicFacets) {
        loadFacets(false);
      }
    } catch (error) {
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      results.setAttribute("aria-busy", "false");
      const details = errorState(error);
      const panel = createStatePanel({ kind: "error", title: details.title, message: details.message });
      const retry = element("button", "button button--secondary", t("重试", "Retry"));
      retry.type = "button";
      retry.addEventListener("click", () => void run(append ? { ...nextState, cursor: undefined } : nextState, true));
      panel.querySelector("div")?.append(retry);
      if (append) { panel.classList.add("search-append-error"); results.append(panel);
        results.querySelector(".pagination button")?.removeAttribute("disabled"); }
      else {
        results.replaceChildren(panel);
        if (state.query) loadFacets();
      }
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
    const detail = (event as CustomEvent<{ debounce: boolean; replace?: boolean }>).detail;
    const apply = (): void => {
      if (disposed) return;
      const draft = stateFromForm(form);
      // Filtering applies to submitted words, preserving an unfinished draft.
      const next = { ...draft, query: state.query, automaticConditions: state.automaticConditions, ignoredConditions: state.ignoredConditions };
      navigate(next, Boolean(detail?.replace));
      void run(next);
    };
    if (detail?.debounce) {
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
      copyStatus.textContent = t("链接已复制", "Link copied");
    } catch {
      copyStatus.textContent = t("复制失败，请从地址栏复制", "Copy failed; copy from the address bar");
    }
  });

  void run(state, false, true);

  return () => {
    disposed = true;
    lifetime.abort();
    clearTimeout(numericTimer);
    closeFilters();
    filterObserver.disconnect();
    document.removeEventListener("keydown", modalKeydown);
    window.removeEventListener("resize", resizeFilters);
    requestController?.abort();
    window.removeEventListener("scroll", savePosition);
  };
}

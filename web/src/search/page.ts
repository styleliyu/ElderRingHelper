import { element, button as makeButton, statusElement } from "../dom";
import {
  bindSearchCopy, createSearchForm, hasExtraActiveFilters, resetSearchForm, stateFromForm, textSearchButton, validateSearchForm, withPlayerFilters,
} from "./filters";
import { matchesVisualResponse, renderVisualResults, type VisualResponse } from "./visual";
import { guardPendingRows } from "./interaction";
import { iconSearchButton } from "./icon-dialog";
import { multiIconButton, type MultiIconOptions } from "./multi-icon";
import { canLookupInLibrary, objectLookupButton } from "./icon-lookup";
import { ApiClientError, type ApiClient } from "../api/client";
import { MARKET_OWNER, merchantButton } from "../components/merchant-button";
import type { DatasetCapabilities, DatasetChoice, DiagnosticsResponse, ScopeCapability, PlayerSearchResponse, PlayerSearchResult } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { isEn, t } from "../i18n";
import { showTopicShortcut } from "./topic-shortcut";
import { showElementalQuery, type WorkshopSource } from "./elemental-query";
import { configurationHash, matchingConfigurations } from "./configurations";
import { placeLinks } from "../entry-detail/place-variants";
import { allowsResultIntent, intentLink } from "./intent-links";
import { playerName, playerText } from "./player-display";
import { SearchCache, type SearchPosition } from "./cache";
import { bindingLabel, originalQueryButton, prepareSearchPresentation, renderQuestionNotice, type SearchPresentation } from "./question";
import { deferFacetUpdate, filterLabel, renderCatalogItem, renderCatalogResults, toCatalogRequest, type CatalogResponse, type ResultActions } from "./catalog";
import { catalogSortSelect, catalogTextKey, catalogViewSwitch } from "./catalog-view";
import { mountFilterPanel } from "./filter-panel";
import { takeWorkshopStats } from "../player-stats";
import { catalogFacets, categoryCoverage } from "./categories";
import { type SavedLibrary, savedSearch, savedToggle } from "../saved";
import "./catalog.css";
import "./single-layout.css";
import {
  isInventory, parseSearchState,
  searchHash,
  type SearchState,
  toSearchRequest,
  validateSearchState,
} from "./state";

type SearchCatalogSummary = Pick<CatalogResponse,
  "total" | "facets" | "category_counts" | "type_counts" | "numeric_fields" | "category_labels" | "mod_diff_applicable"
>;

interface SearchPageOptions {
  api: Pick<ApiClient, "search"> & Partial<Pick<ApiClient,
    "diagnostics" | "catalog" | "datasetId" | "visualSearch" | "iconSearch" | "merchantStock"
    | "entryDetail" | "entryLinks" | "datasets" | "suggestions" | "entrySummaries" | "wikiTopics" | "readTopic" | "mapPage"
    | "enchantableWeapons" | "questPlaces" | "questRewards">>;
  topicsAvailable?: Promise<boolean>;
  lookup?: { api: ApiClient; book: Promise<DatasetChoice | undefined> };
  workshopSource?: WorkshopSource;
  mapAvailable?: Promise<boolean>;
  linksAvailable?: Promise<Pick<DatasetCapabilities, "weapon_matrix" | "quest_rewards" | "quest_places">>;
  visualAvailable?: Promise<boolean>;
  guide?: boolean;
  iconAvailable?: Promise<boolean>;
  iconLibraries?: () => MultiIconOptions;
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
  catalogSummary?: SearchCatalogSummary | PromiseLike<SearchCatalogSummary | null | undefined>;
}

function articleId(result: PlayerSearchResult): string {
  return result.article_entity_id || result.entity_id;
}

function usesCatalog(state: SearchState): boolean {
  return !state.query || Boolean(state.nameOnly && !state.visual);
}

// Manual filters can broaden facet counts to include other matches.
function relatedFilters(host: HTMLElement, response: PlayerSearchResponse, state: SearchState) {
  const hit = response.groups[0]?.results[0];
  if (state.entityTypes.length || state.catalogFilters || Object.keys(state.filters).length || state.contentScope !== "all" || state.cursor
    || response.status !== "ok" || response.degraded_reason || response.facet_scope !== "strong_matches" || response.total !== 1
    || response.groups.length !== 1 || response.groups[0]!.total !== 1 || response.groups[0]!.results.length !== 1 || response.next_cursor
    || !hit || hit.hit_channels?.length !== 1 || hit.hit_channels[0] !== "exact"
    || articleId(hit) !== hit.entity_id || hit.place_variants?.length || hit.matching_configurations?.length || !response.facets) return;
  const { facets } = response;
  if (facets.types?.length !== 1 || facets.types[0]?.count !== 1 || facets.types[0].value !== hit.entity_type) return;
  const nav = element("nav", "related-filters");
  const title = t("按相同条件浏览", "Browse by the same filters");
  nav.setAttribute("aria-label", title);
  nav.append(element("h3", "", title));
  for (const [key, title] of catalogFacets()) {
    const choices = facets[key];
    if (choices?.length !== 1 || choices[0]?.count !== 1 || nav.childElementCount > 4) continue;
    const option = choices[0];
    const text = filterLabel(key, option);
    if (!text || !option.value || (text === option.value && (!isEn() || key !== "regions"))) continue;
    const link = element("a", "text-link", text);
    link.prepend(element("span", "", title));
    link.href = "#/search?" + new URLSearchParams({ type: hit.entity_type, [key]: option.value });
    link.id = "browse-" + key;
    nav.append(link);
  }
  if (nav.childElementCount > 1) host.append(nav);
}

export function renderSearchResult(
  result: PlayerSearchResult, actions?: ResultActions, datasetId?: string, binding?: string,
  strong = false, conditions?: PlayerSearchResponse["query_conditions"],
): HTMLLIElement {
  const context = element("div");
  const section = strong && intentLink(result);
  if (section) context.append(element("p", "muted result-intent-section", section.label));
  if (binding) context.append(element("p", "muted result-skill-binding", binding));
  const sameName = playerText(result.same_name_hint);
  const article = playerName(result.article_name);
  const display = playerName(result.display_name);
  if (sameName) context.append(element("p", "result-same-name-hint", t("同名词条说明 · ", "Same-name note · ") + sameName));
  if (article && display && ![article, result.name_en].some(name =>
    name && catalogTextKey(name) === catalogTextKey(display))) {
    context.append(element("p", "muted result-matched-configuration", t("匹配名称 · ", "Matched name · ") + display));
  }
  if (result.matching_configurations?.length) {
    context.append(matchingConfigurations(result, strong ? conditions : undefined));
  }
  if (datasetId === "eldenring" && result.entity_type === "location" && result.article_entity_id
    && !result.intent_section && Array.isArray(result.hit_channels)
    && result.hit_channels.includes("exact") && !result.hit_channels.includes("fuzzy")) {
    const places = placeLinks(result.place_variants, result.article_entity_id, true);
    if (places) context.append(places.nav);
  }
  const row = renderCatalogItem({
    id: articleId(result),
    name: article || display,
    name_en: result.name_en,
    type: result.entity_type,
    dlc: null,
    image: result.image,
    mod_item: result.mod_item,
    equipment_hint: result.equipment_hint,
    disambiguation_hint: result.disambiguation_hint,
    disambiguation_hint_en: result.disambiguation_hint_en,
    mod_diff: result.mod_diff,
  }, context.childElementCount ? context : undefined, actions, datasetId);
  const first = result.matching_configurations?.[0];
  const primary = first ? configurationHash(result, first) : section && section.hash;
  if (primary) row.querySelector<HTMLAnchorElement>(".result-link")!.href = primary;
  row.dataset.groupId = result.group_id;
  row.dataset.articleId = articleId(result);
  return row;
}

export function searchAnchor(workspace: HTMLElement): Omit<SearchPosition, "hash"> {
  let active = workspace.contains(document.activeElement) && !document.activeElement?.closest("[inert]") ? document.activeElement : null;
  if (active?.closest("dialog,[aria-modal=true]")) {
    active = workspace.querySelector(".search-primary :is(.filter-orb,[aria-haspopup=dialog])[aria-expanded=true]");
  }
  const group = active?.closest(".visual-shared");
  return {
    scrollY: window.scrollY, focus: active?.id || null,
    ...(group && { shared: {
      name: group.querySelector("input")!.value,
      type: group.querySelector("select")?.value,
      top: group.querySelector("ul")!.scrollTop,
    } }),
  };
}

export function restoreSearchAnchor(workspace: HTMLElement, position: SearchPosition, target: HTMLElement | null, bar?: HTMLElement) {
  const group = target?.matches(".result-link") && workspace.contains(target) && target.closest("details");
  if (group) {
    group.open = true;
    if (position.shared && group.matches(".visual-shared")) {
      const { name, type, top } = position.shared;
      const input = group.querySelector("input")!;
      const select = group.querySelector("select");
      const apply = (value: string, kind = "") => {
        if (select) select.value = kind;
        input.value = value;
        input.dispatchEvent(new Event("input"));
      };
      apply(name, type);
      if (target?.closest("[hidden]")) apply("");
      group.querySelector("ul")!.scrollTop = top;
    }
  }
  window.scrollTo({ top: position.scrollY, behavior: "instant" });
  focusResult(workspace, target, bar);
}

function focusResult(workspace: HTMLElement, target: HTMLElement | null, bar?: HTMLElement): void {
  if (!target || !workspace.contains(target)) return;
  target.focus({ preventScroll: true });
  const link = target.matches(".result-link");
  if (!link && !bar) return;
  const title = target.getBoundingClientRect();
  if (!title.height) return;
  const header = Math.max(0, (bar ?? document.querySelector(".site-header"))?.getBoundingClientRect().bottom ?? 0);
  if (!link) {
    if (title.top < header || title.bottom > innerHeight) target.scrollIntoView?.({ block: "center", behavior: "instant" });
    return;
  }
  const hint = target.closest("li")?.querySelector(".catalog-result-hint")?.getBoundingClientRect() ?? title;
  const roomAbove = Math.min(title.top, hint.top) - header;
  const overflow = Math.max(title.bottom, hint.bottom) - innerHeight;
  const top = Math.min(roomAbove, Math.max(0, overflow));
  if (top) window.scrollBy({ top, behavior: "instant" });
}

function statusNotice(kind: "ambiguous" | "degraded", title: string, message: string): HTMLElement {
  const notice = statusElement("section", `search-notice search-notice--${kind}`);
  notice.append(element("strong", undefined, title), element("p", undefined, message));
  return notice;
}

function renderResponse(
  target: HTMLElement,
  response: PlayerSearchResponse,
  nextPage: (cursor: string, event: MouseEvent) => void,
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
  const blocked = !presentation.prompt && !!presentation.conditions?.issues?.length && !main.length && !references.length;
  if (blocked && !response.degraded_reason) return presentation;
  const corrections = references.length > 0 && references.every((result) => result.hit_channels?.includes("fuzzy"));
  const samePlaces = !main.length && presentation.conditions?.notices?.length && references.length
    && references.every(row => row.entity_type === "location" && row.hit_channels?.includes("exact"));

  const headingBar = element("div", "results-header");
  headingBar.append(element("h2", undefined, t("搜索结果", "Search Results")));
  target.append(headingBar);

  if (response.status === "ambiguous" && !presentation.prompt && !presentation.conditions?.issues?.length) {
    target.append(statusNotice(
      "ambiguous",
      t("找到多个可能的词条", "Multiple possible entries found"),
      t("可按类型或地点缩小范围。", "Narrow by type or location."),
    ));
  }
  if (response.degraded_reason) {
    target.append(statusNotice(
      "degraded",
      t("部分资料暂时无法加载", "Some data is unavailable"),
      t("请稍后重新搜索。", "Try again later."),
    ));
  }

  if (presentation.prompt) {
    target.append(createStatePanel(presentation.prompt));
  } else if (!main.length && !samePlaces && !blocked) {
    const emptyMsg = corrections
      ? ""
      : searchedQuery
        ? t("试试换个关键词、减少筛选条件或切换资料库。", "Try another keyword, fewer filters or another library.")
        : t("试试减少筛选条件。", "Try fewer filters.");
    target.append(createStatePanel({
      kind: "empty",
      title: corrections ? t("没有找到这个名称", "Entry name not found") : t("未找到匹配词条", "No matching entries"),
      message: emptyMsg,
    }));
  } else if (main.length) {
    const groups = element("div", "result-groups");
    const list = element("ul", "catalog-results");
    for (const result of main) {
      const binding = bindingLabel(presentation.conditions?.question, result.entity_id);
      list.append(renderSearchResult(result, actions, datasetId, binding,
        allowsResultIntent(response, result, datasetId), presentation.conditions));
    }
    groups.append(list);
    target.append(groups);
  }

  if (references.length) {
    const weak = element("section", "weak-results");
    const heading = element("div", "result-group__heading");
    heading.append(element("h2", undefined, samePlaces ? t("同名地点", "Places with this name")
      : corrections ? t("你是否想找", "Did you mean") : t("可能相关", "Related")));
    weak.append(heading);
    const grid = element("ul", "catalog-results");
    for (const result of references) grid.append(renderSearchResult(result, actions, datasetId));
    weak.append(grid);
    target.append(weak);
  }

  if (response.next_cursor) {
    const pagination = element("nav", "pagination");
    pagination.setAttribute("aria-label", t("搜索结果分页", "Search results pagination"));
    const next = makeButton(t("查看更多", "Load more"), undefined, "button button--secondary");
    next.addEventListener("click", event => nextPage(response.next_cursor as string, event));
    pagination.append(next);
    target.append(pagination);
  } else if (presentation.conditions?.retention_unavailable) {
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
    facets: after.facet_scope === "unavailable" ? null : after.facets ?? before.facets,
    facet_scope: after.facet_scope ?? before.facet_scope,
  };
}

function errorState(error: unknown): { title: string; message: string; restart?: boolean } {
  if (error instanceof ApiClientError) {
    if (error.kind === "network") {
      return {
        title: t("无法连接资料库", "Connection Error"),
        message: t("已保留筛选条件，请检查网络。", "Filters kept. Check your connection."),
      };
    }
    if (error.code === "cursor_mismatch" || error.code === "invalid_cursor") {
      return {
        restart: true,
        title: t("更多结果暂不可用", "Cannot Load More Results"),
        message: t("资料或筛选条件可能已变化。", "Entries or filters may have changed."),
      };
    }
  }
  return {
    title: error instanceof ApiClientError && error.kind === "timeout"
      ? t("检索超时", "Search timed out") : t("暂时无法搜索", "Search unavailable"),
    message: t("已保留筛选条件。", "Filters kept."),
  };
}

// A delayed capability check must not place a new action under an existing touch.
function pendingAction(kind: string, label: string) {
  const slot = element("span", "button button--secondary " + kind, label);
  slot.style.visibility = "hidden";
  return slot;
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
  const lifetime = new AbortController();
  const original = options.workshopSource?.().catch(() => undefined);
  const form = createSearchForm(state, dataset, options.guide, false, undefined, {
    access: original?.then(local => ({ weapon_matrix: local?.book.capabilities?.weapon_matrix === true })),
    signal: lifetime.signal,
    workshop: dataset === "eldenring" && !options.guide && state.category === "weapons"
      && state.entityTypes.length === 1 && state.entityTypes[0] === "weapon" ? takeWorkshopStats(options.api) : undefined,
    active: () => !disposed && options.api.datasetId === "eldenring" && !!options.api.catalog,
  });
  if (options.iconAvailable) {
    const slot = pendingAction("icon-trigger", t("以图搜图", "Search by image"));
    form.querySelector(".search-bar")?.append(slot);
    void options.iconAvailable.then(available => {
      if (!available || disposed || !options.api.iconSearch) return slot.remove();
      const libraries = options.iconLibraries?.();
      const button = libraries?.choices.length && (libraries.iconChoices?.().length ?? 0) > 1
        ? multiIconButton(libraries, () => stateFromForm(form), lifetime.signal)
        : iconSearchButton(options.api.iconSearch.bind(options.api), dataset,
          () => toCatalogRequest({ ...stateFromForm(form), nameOnly: false, offset: 0 }), false, lifetime.signal, { api: options.api, library: options.library });
      button.disabled = form.dataset.numericComplete === "false";
      slot.replaceWith(button);
    }, () => slot.remove());
  }
  const visualReady = options.visualAvailable?.then(available => {
    if (!available || disposed || !options.api.visualSearch || (options.api.datasetId ?? "eldenring") !== dataset) return false;
    form.dispatchEvent(new Event("enablevisual"));
    return true;
  });
  const library = options.library;
  const actions = options.resultActions ?? (library ? (id: string, label: string) =>
    savedToggle(library, dataset, () => ({ kind: "entry", id, label })) : undefined);
  const savedFilter = library && savedToggle(library, dataset, () => savedSearch(new URLSearchParams(searchHash(state).split("?")[1])));
  if (savedFilter) form.querySelector(".search-actions")?.append(savedFilter);
  const clearCopy = bindSearchCopy(form, options);
  const replaceState = (next: SearchState): void => {
    clearCopy();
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
      ? (playerText(cap?.message_en) || "This library cannot separate the base game and DLC. Showing all content.")
      : (playerText(cap?.message_zh) || "当前资料库无法区分本体和 DLC，已改为显示全部内容。");

  const showScopeAdjustmentBanner = (cap: ScopeCapability | null): void => {
    if (!scopeBanner) {
      scopeBanner = statusElement("div", "search-notice scope-adjustment-banner");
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
  const catalogMeta: Pick<CatalogResponse, "numeric_fields" | "category_labels" | "category_counts" | "type_counts"> = {};
  let metaLoaded = false;
  let facetSignature = "";
  let lastDynamicFacets: CatalogResponse["facets"] | null = null;
  let dynamicCounts = false;
  const unavailableCounts = t("筛选计数暂不可用，条件仍生效。", "Counts unavailable. Filters still apply.");
  const updateFacets = (data: CatalogResponse, metadataOnly = false): void => {
    if (data.numeric_fields) catalogMeta.numeric_fields = data.numeric_fields;
    if (data.category_labels) catalogMeta.category_labels = data.category_labels;
    if (data.category_counts) catalogMeta.category_counts = data.category_counts;
    if (data.type_counts) catalogMeta.type_counts = data.type_counts;
    if (data.numeric_fields || data.category_labels) metaLoaded = true;
    if (!metadataOnly || data.dynamicCounts) {
      lastDynamicFacets = data.facets;
      dynamicCounts = data.dynamicCounts === true;
    }
    const merged: CatalogResponse = {
      ...data,
      showCounts: !isInventory(state) && (!metadataOnly || dynamicCounts),
      dynamicCounts,
      numeric_fields: data.numeric_fields ?? catalogMeta.numeric_fields,
      category_labels: data.category_labels ?? catalogMeta.category_labels,
      category_counts: catalogMeta.category_counts,
      type_counts: catalogMeta.type_counts,
    };
    if (deferFacetUpdate(form, () => {
      if (disposed) return;
      updateFacets(merged, metadataOnly);
      assignFocusIds();
    })) return;
    const signature = JSON.stringify([merged.showCounts, merged.dynamicCounts, merged.facets, merged.numeric_fields, merged.category_labels,
      merged.category_counts, merged.type_counts, dataset !== "eldenring" && merged.mod_diff_applicable]);
    if (metadataOnly) {
      // On an unfiltered base-game visit the first response often repeats the summary.
      // Linked filters and mod differences still need validation against the response.
      if (dataset === "eldenring" && !state.catalogFilters && !lastDynamicFacets) facetSignature = signature;
      form.dispatchEvent(new CustomEvent("facetmeta", { detail: merged }));
      return;
    }
    if (signature === facetSignature && !form.dataset.modDiffAutoAdjusted) return;
    facetSignature = signature;
    const before = JSON.stringify(toCatalogRequest(stateFromForm(form)));
    form.dispatchEvent(new CustomEvent("facetdata", { detail: merged }));
    const autoAdjusted = Boolean(form.dataset.modDiffAutoAdjusted);
    const after = JSON.stringify(toCatalogRequest(stateFromForm(form)));
    const submitted = JSON.stringify(toCatalogRequest({ ...state, sort: undefined, offset: 0 }));
    if ((before !== after && after !== submitted) || autoAdjusted) {
      form.dispatchEvent(new CustomEvent("filterschange", { detail: { debounce: false, replace: autoAdjusted } }));
    }
  };
  const results = element("section", "search-results");
  guardPendingRows(results);
  const layout = catalogViewSwitch(results);
  const showLayout = (): void => {
    const header = results.querySelector(".results-header");
    if (!header || !results.querySelector(".catalog-results > li")) return;
    if (usesCatalog(state)) {
      const sortSelect = catalogSortSelect(state, sort => {
        const sortedState = { ...state, sort, offset: undefined, cursor: undefined };
        navigate(sortedState);
        void run(sortedState).then(() => {
          if (!disposed && state === sortedState && document.activeElement === document.body) {
            results.querySelector<HTMLSelectElement>(".catalog-sort")?.focus({ preventScroll: true });
          }
        });
      });
      header.append(sortSelect);
    }
    if (state.query && !header.querySelector("[data-action=clear-query]")) {
      const browse = makeButton(t("清除关键词", "Clear query"), undefined, "button button--quiet results-browse");
      browse.dataset.action = "clear-query";
      browse.title = t("保留筛选条件，返回浏览", "Browse with the current filters");
      browse.onclick = () => {
        const query = form.querySelector<HTMLInputElement>("[name=query]")!;
        query.value = "";
        query.focus({ preventScroll: true });
        form.requestSubmit();
      };
      header.insertBefore(browse, header.querySelector(".catalog-sort"));
    }
    header.append(layout);
  };
  results.setAttribute("aria-label", t("检索结果", "Search results"));
  results.setAttribute("aria-live", "polite");
  const loading = t("正在检索", "Loading");
  results.dataset.loading = loading;
  workspace.append(form, results);
  if (scopeAdjusted) {
    showScopeAdjustmentBanner(activeScopeCap);
    options.replaceNavigate?.(searchHash(state));
  }
  container.replaceChildren(workspace);
  const disposePanel = mountFilterPanel(workspace, form, results);
  const filterToggle = form.querySelector<HTMLButtonElement>(".filter-orb")!;
  const selectedFilters = form.querySelector<HTMLElement>(".selected-filters")!;

  const restored = options.readPosition?.();
  let lastScroll = window.scrollY;
  const savePosition = (event?: Event): void => {
    if (event?.type === "scroll") lastScroll = window.scrollY;
    options.writePosition?.({ hash: searchHash(state), ...searchAnchor(workspace) });
  };
  // Stable focus identifiers cover filters, pagination and action buttons too.
  const assignFocusIds = (): void => {
    const heading = results.querySelector("h2");
    if (heading) { heading.id ||= "search-heading"; heading.tabIndex = -1; }
    const assigned = new Set([...workspace.querySelectorAll<HTMLElement>("[id]")].map(node => node.id));
    workspace.querySelectorAll<HTMLElement>("a,button,input,select,summary").forEach((node, index) => {
      if (node.id) return;
      const base = node instanceof HTMLAnchorElement && node.matches(".visual-entry") ? `visual-result-${node.hash}`
        : node instanceof HTMLInputElement && node.name
        ? `search-input-${node.name}-${encodeURIComponent(node.type === "checkbox" ? node.value : "")}`
        : `search-control-${index}`;
      let id = base;
      for (let suffix = 1; assigned.has(id); suffix++) id = `${base}-${suffix}`;
      node.id = id;
      assigned.add(id);
    });
  };
  assignFocusIds();
  const lookup = options.lookup;
  if (lookup) {
    const slot = pendingAction("icon-lookup-trigger", t("以物查关联", "Find links"));
    form.querySelector(".search-actions")?.prepend(slot);
    void lookup.book.then(book => {
      if (disposed || !book || book.id !== dataset || lookup.api.datasetId !== dataset || !canLookupInLibrary(book)) return slot.remove();
      const trigger = objectLookupButton(lookup.api, [book], lifetime.signal);
      trigger.id = "search-lookup";
      slot.replaceWith(trigger);
    }, () => slot.remove());
  }
  const isStaleResponse = (sequence: number, controller: AbortController): boolean =>
    disposed
    || controller.signal.aborted
    || sequence !== requestSequence
    || (options.api.datasetId ?? "eldenring") !== dataset;

  const summaryReady = options.catalogSummary && Promise.resolve(options.catalogSummary).then(summary => {
    if (!summary || disposed || (options.api.datasetId ?? "eldenring") !== dataset) return;
    const shops = summary.facets?.guide_roles?.find(role => role.value === "shop_stock")?.count;
    if (dataset === MARKET_OWNER && shops && options.api.merchantStock) {
      form.querySelector(".search-actions")?.prepend(merchantButton({
        selected: [dataset], signal: lifetime.signal,
        load: options.api.merchantStock.bind(options.api), count: shops,
      }));
    }
    if (metaLoaded) return;
    updateFacets({ ...summary, facets: lastDynamicFacets ?? summary.facets, items: [], offset: 0, limit: 30 }, true);
    assignFocusIds();
  }, () => undefined);

  const loadFacets = async (metaOnly = false): Promise<void> => {
    const controller = requestController;
    const sequence = requestSequence;
    if (!controller || !options.api.catalog) return;
    if (metaOnly && summaryReady) await summaryReady;
    if (isStaleResponse(sequence, controller) || (metaOnly && metaLoaded)) return;
    const request = toCatalogRequest(withPlayerFilters(form, { ...state, offset: 0 }));
    if (metaOnly) request.limit = 1;
    void options.api.catalog<CatalogResponse>(request, controller.signal)
      .then((data) => {
        if (isStaleResponse(sequence, controller)) return;
        updateFacets(metaOnly && lastDynamicFacets ? { ...data, facets: lastDynamicFacets } : data, metaOnly);
        assignFocusIds();
      })
      .catch(() => {
        if (isStaleResponse(sequence, controller) || metaOnly) return;
        form.querySelector(".catalog-facets")?.append(element(
          "p",
          "muted",
          t("详细筛选未加载，已保留条件。", "Advanced filters unavailable. Filters kept."),
        ));
      });
  };
  window.addEventListener("scroll", savePosition, { passive: true });
  workspace.addEventListener("focusin", savePosition);
  workspace.addEventListener("click", savePosition, { capture: true });

  const navigate = (nextState: SearchState, replace = false): void => {
    if (validateSearchState(nextState)) return;
    clearCopy();
    savePosition();
    state = nextState;
    savedFilter?.dispatchEvent(new Event("refreshsaved"));
    if (replace && options.replaceNavigate) options.replaceNavigate(searchHash(nextState));
    else options.navigate(searchHash(nextState));
  };

  const clearFiltersAndRetry = (submitted: SearchState): void => {
    clearTimeout(numericTimer);
    const relaxed = resetSearchForm(form, submitted);
    navigate(relaxed);
    void run(relaxed, true);
  };

  const showNameIssue = (submitted: SearchState, unavailable = false): void => {
    const panel = createStatePanel(unavailable ? {
      kind: "error",
      title: t("按名称检索暂不可用", "Name search unavailable"),
      message: t("请稍后重试，或切换到综合搜索。", "Try again later or switch to text search."),
    } : {
      kind: "empty",
      title: t("未找到匹配的名称", "No matching names"),
      message: t(
        `试试缩短「${submitted.query}」，或用综合搜索查找描述。`,
        `No names match “${submitted.query}” in the current scope. Try a shorter name or switch to text search to include descriptions.`,
      ),
    });
    results.replaceChildren(panel);
    appendModeActions(submitted, unavailable);
  };

  const appendModeActions = (submitted: SearchState, unavailable = false): void => {
    const choices = element("div", "search-empty-actions");
    if (!unavailable && (submitted.entityTypes.length || hasExtraActiveFilters(submitted))) {
      const clear = makeButton(t("清除筛选重试", "Clear filters & retry"), undefined, "button button--secondary");
      clear.id = clear.dataset.action = "clear-empty-filters";
      clear.onclick = () => clearFiltersAndRetry(submitted);
      choices.append(clear);
    }
    choices.append(textSearchButton(form));
    results.append(choices);
  };

  const run = async (
    nextState: SearchState, refresh = false, position?: "restore" | "page" | "category", append?: MouseEvent,
  ): Promise<void> => {
    if (!validateSearchForm(form, nextState, position === "restore")) return;
    const filterNotice = form.querySelector<HTMLElement>(".filter-notice");
    if (!append && filterNotice?.textContent === unavailableCounts) filterNotice.hidden = true;
    requestController?.abort();
    const controller = new AbortController();
    requestController = controller;
    const sequence = ++requestSequence;
    const restore = position === "restore";
    const reveal = !!position && !restore;
    const recovery = !append && results.contains(document.activeElement)
      && !!document.activeElement?.closest(".state-panel,.search-empty-actions");
    let follow = append ? document.activeElement === append.currentTarget : reveal || recovery || (restore && !!restored);
    if (follow) {
      const stop = () => { follow = false; };
      for (const type of ["pointerdown", "touchstart", "wheel", "keydown", "focusin", "input"]) {
        window.addEventListener(type, stop, { capture: true, once: true, passive: true, signal: controller.signal });
      }
      if (reveal) {
        // Focusing an offscreen control can move the viewport before its scroll event arrives.
        const pending = lastScroll === window.scrollY ? null : window.scrollY;
        window.addEventListener("scroll", () => { if (window.scrollY !== pending) stop(); }, { signal: controller.signal });
      }
    }
    const restorePosition = () => {
      if (follow && recovery) results.querySelector("h2")?.focus();
      if (follow && restore && restored?.hash === searchHash(nextState)) {
        const target = restored.focus ? document.getElementById(restored.focus) : null;
        restoreSearchAnchor(workspace, restored, target?.closest(".visual-grid") && !target.matches(".visual-entry") ? null : target);
      }
    };
    if (!append) showTopicShortcut(
      form, nextState, options.api, options.topicsAvailable, controller.signal, options.mapAvailable, options.linksAvailable,
    );
    results.setAttribute("aria-busy", "true");
    results.querySelector<HTMLButtonElement>(".pagination button,.search-append-error button")?.setAttribute("disabled", "");
    // The filter sheet owns inert on the result container. Only retire the outgoing rows and controls.
    if (!append) for (const child of results.children) child.setAttribute("inert", "");
    if (!results.childElementCount) results.replaceChildren(createStatePanel({ kind: "loading", title: loading, message: t("", "Fetching entries…") }));
    try {
      if (nextState.visual) {
        const enabled = await visualReady;
        if (isStaleResponse(sequence, controller)) return;
        if (!enabled || !options.api.visualSearch) {
          nextState = { ...nextState, visual: undefined };
          replaceState(nextState);
          form.dispatchEvent(new Event("disablevisual"));
          const notice = statusElement("p", "muted search-query-hint", t("当前库未启用外观检索，已切回综合搜索。", "Appearance search is unavailable here. Using standard search."));
          form.querySelector(".search-primary")?.append(notice);
        } else if (nextState.query) {
          const response = await options.api.visualSearch<VisualResponse>({
            ...toCatalogRequest(nextState), query: nextState.query, offset: 0,
          }, controller.signal);
          if (isStaleResponse(sequence, controller)) return;
          if (!matchesVisualResponse(response, dataset)) throw new Error("Invalid visual response");
          displayed = null;
          firstCursor = null;
          renderVisualResults(results, response, actions);
          if (!response.cards.length) appendModeActions(nextState);
          results.setAttribute("aria-busy", "false");
          assignFocusIds();
          loadFacets(false);
          restorePosition();
          return;
        }
      }
      if (usesCatalog(nextState)) {
        displayed = null;
        firstCursor = null;
        if (!options.api.catalog) {
          if (nextState.nameOnly) showNameIssue(nextState, true);
          else results.replaceChildren(createStatePanel({
            kind: "empty",
            title: t("浏览所选范围", "Browse Catalog"),
            message: t("输入关键词，或按分类浏览。", "Search or browse by category."),
          }));
          results.setAttribute("aria-busy", "false");
          return;
        }
        const response = await options.api.catalog<CatalogResponse>(toCatalogRequest(withPlayerFilters(form, nextState)), controller.signal);
        if (isStaleResponse(sequence, controller)) return;
        nextState = applyScopeCapability(nextState, response.scope_capability, response.scope_adjusted);
        if (options.guide && !nextState.query && !response.category_counts && !nextState.entityTypes.length && !hasExtraActiveFilters(nextState)) {
          catalogMeta.category_counts = categoryCoverage(response);
        }
        updateFacets(response);
        if (isStaleResponse(sequence, controller)) return;
        const changePage = (offset: number) => {
          if (isStaleResponse(sequence, controller)) return;
          const pageState = { ...nextState, offset };
          navigate(pageState);
          void run(pageState, false, "page");
        };
        if (nextState.nameOnly && nextState.query && response.total === 0) {
          showNameIssue(nextState);
        } else {
          renderCatalogResults(results, response, changePage, actions, dataset, {
            category: form.dataset.category,
            hasActiveFilters: hasExtraActiveFilters(nextState),
            onClearFilters: () => {
              if (nextState.nameOnly) clearFiltersAndRetry(nextState);
              else form.dispatchEvent(new Event("reset", { cancelable: true }));
            },
          });
        }
        showLayout();
        results.setAttribute("aria-busy", "false");
        assignFocusIds();
        restorePosition();
        if (follow && reveal) {
          const title = position === "page" && results.querySelector("h2");
          if (title) title.focus({ preventScroll: true });
          results.scrollIntoView?.({ block: "start", behavior: "instant" });
        }
        return;
      }
      const includeFacets = !append && !nextState.cursor;
      const effective = withPlayerFilters(form, nextState);
      const viewCache = effective === nextState ? options.cache : undefined;
      if (!append && options.workshopSource) {
        const focus = restore && restored?.hash === searchHash(nextState) ? restored.focus : undefined;
        const shown = await showElementalQuery(results, effective, options.workshopSource, controller.signal, focus ?? undefined);
        if (isStaleResponse(sequence, controller)) return;
        if (shown) {
          displayed = null;
          firstCursor = null;
          results.setAttribute("aria-busy", "false");
          showLayout();
          assignFocusIds();
          restorePosition();
          void loadFacets(false);
          return;
        }
      }
      const searchRequest = toSearchRequest(effective, includeFacets);
      let response = viewCache && options.api.diagnostics
        ? await viewCache.search(
          options.api as Pick<ApiClient, "search" | "diagnostics">, searchRequest, controller.signal,
          refresh, restore ? options.initialDiagnostics : undefined,
        )
        : await options.api.search(searchRequest, controller.signal);
      if (isStaleResponse(sequence, controller)) return;
      nextState = applyScopeCapability(nextState, response.scope_capability, response.scope_adjusted);
      const baseState = { ...nextState, cursor: undefined };
      const viewKey = `${options.api.datasetId ?? "eldenring"}|${searchHash(baseState)}`;
      const nextPage = (cursor: string, event: MouseEvent): void => { void run({ ...baseState, cursor }, false, undefined, event); };
      if (append && displayed) {
        const merged = mergeResponses(displayed, response);
        const fragment = element("div"); renderResponse(fragment, merged, nextPage, actions, nextState.query, dataset);
        const firstNew = follow && append.detail === 0 && [...fragment.querySelectorAll<HTMLElement>(".result-link")]
          .find(link => !document.getElementById(link.id));
        results.querySelector(".pagination")?.remove(); results.querySelector(".result-end")?.remove();
        results.querySelector(".search-append-error")?.remove();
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
        if (firstNew) focusResult(workspace, firstNew);
        else if (follow && tail instanceof HTMLElement) {
          const focus = tail.querySelector<HTMLButtonElement>('button') ?? tail;
          if (focus === tail) focus.tabIndex = -1;
          focus.focus({ preventScroll: true });
        }
        displayed = merged;
        viewCache?.saveView(viewKey, merged, firstCursor);
        results.setAttribute("aria-busy", "false");
      } else {
        firstCursor = response.next_cursor ?? null;
        if (restore && !refresh) response = viewCache?.readView(viewKey, response) ?? response;
        else viewCache?.clearView(viewKey);
        displayed = response;
        const { conditions, notice, prompt } = renderResponse(results, response, nextPage, actions, nextState.query, dataset);
        const matches = results.querySelector<HTMLElement>(".result-groups");
        if (matches && dataset === "eldenring") void original?.then(local => {
          if (controller.signal.aborted || !local?.book.capabilities?.weapon_matrix || local.book.id !== dataset || local.api.datasetId !== dataset) return;
          relatedFilters(matches, response, effective);
          if (restored?.focus?.startsWith("browse-")) restorePosition();
        });
        const retryOriginal = () => originalQueryButton(baseState, next => {
          navigate(next);
          void run(next, true);
        });
        if (prompt || !response.groups.length) {
          const next = element("div", "search-empty-actions");
          if (prompt) next.append(retryOriginal());
          const adjust = makeButton(t("调整筛选", "Adjust filters"));
          adjust.onclick = () => {
            if (filterToggle.getClientRects().length) filterToggle.click();
            else filterPanel.querySelector<HTMLElement>('select, input:checked')?.focus();
          };
          next.append(adjust);
          if (selectedFilters.childElementCount > 0) {
            const clearAll = makeButton(t("清除筛选重试", "Clear filters & retry"), undefined, "button button--secondary");
            clearAll.onclick = () => clearFiltersAndRetry(baseState);
            next.append(clearAll);
          }
          const report = element("a", "text-link", t("反馈这次搜索", "Report an issue with this search"));
          report.href = `#/feedback?${new URLSearchParams({ search: searchHash(baseState) })}`;
          next.append(report);
          results.querySelector(".state-panel--empty, .weak-results")?.after(next);
        }
        const automatic = element("section", "search-notice automatic-conditions");
        if (notice) automatic.append(renderQuestionNotice(notice, retryOriginal()));
        if (conditions?.issues?.length) {
          automatic.append(element("strong", undefined, t("这些条件尚未执行", "These conditions were not applied")));
        } else if (conditions?.interpretation && (conditions.disjunction || conditions.choices?.length || !conditions.applied?.length)) {
          const reading = isEn() && conditions.interpretation_en ? conditions.interpretation_en : conditions.interpretation;
          automatic.append(element(
            "p",
            undefined,
            `${t("本次理解", "Interpreted as")}${isEn() ? ": " : "："}${reading}`,
          ));
        }
        if (conditions?.choices?.length) {
          const choices = element("div", "automatic-condition-chips");
          for (const choice of conditions.choices) {
            const selected = choice.id === ((baseState.ignoredConditions ?? []).includes("group:or_first") ? "group:or_first" : "group:and_first");
            const label = isEn() && choice.label_en ? choice.label_en : choice.label;
            const button = makeButton(label, undefined, "filter-chip");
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
          if (!conditions.issues?.length && !(conditions.interpretation && (conditions.disjunction || conditions.choices?.length))) {
            automatic.append(element("p", undefined, t("本次自动条件", "Auto conditions")));
          }
          const chips = element("div", "automatic-condition-chips");
          for (const condition of conditions.applied) {
            const label = isEn() && condition.label_en ? condition.label_en : condition.label;
            const remove = makeButton(`${label} ×`, undefined, "filter-chip");
            remove.setAttribute("aria-label", t(`撤销自动条件：${label}`, `Remove auto condition: ${label}`));
            remove.onclick = () => { const next = { ...baseState, ignoredConditions: [...(baseState.ignoredConditions ?? []), condition.id] };
              navigate(next); void run(next, true); };
            chips.append(remove);
          }
          automatic.append(chips);
        }
        if (conditions?.issues?.length) {
          const issues = isEn() && conditions.issues_en?.length === conditions.issues.length
            ? conditions.issues_en : conditions.issues;
          for (const issue of issues) automatic.append(element("p", undefined, issue));
          const prose = makeButton(t("撤销自动条件，仅按描述搜索", "Disable auto conditions and search as text"), undefined, "button button--secondary");
          prose.onclick = () => { const next = { ...baseState, automaticConditions: false }; navigate(next); void run(next, true); };
          automatic.append(prose);
        }
        const notices = isEn() && conditions?.notices_en?.length === conditions?.notices?.length
          ? conditions?.notices_en : conditions?.notices;
        for (const notice of notices ?? []) automatic.append(element("p", undefined, notice));
        if (automatic.childElementCount) results.prepend(automatic);
      }
      results.querySelector("[data-action=refresh-search]")?.remove();
      const refreshButton = element("button", "button button--quiet results-refresh", t("刷新", "Refresh"));
      refreshButton.title = t("刷新当前搜索结果", "Refresh search results");
      refreshButton.dataset.action = "refresh-search";
      refreshButton.type = "button";
      refreshButton.addEventListener("click", () => void run(baseState, true));
      const headerHost = results.querySelector(".results-header");
      if (headerHost) headerHost.append(refreshButton);
      else if (!displayed.query_conditions?.issues?.length) results.append(refreshButton);
      showLayout();
      assignFocusIds();
      restorePosition();
      // Apply dynamic search facets when provided, or degrade explicitly when unavailable.
      if (displayed.facet_scope === "strong_matches" && displayed.facets) {
        updateFacets({
          total: displayed.total,
          offset: 0,
          limit: 30,
          items: [],
          facets: displayed.facets,
          dynamicCounts: true,
          numeric_fields: catalogMeta.numeric_fields,
          category_labels: catalogMeta.category_labels,
        });
        assignFocusIds();
        if (!metaLoaded) loadFacets(true);
      } else if (displayed.facet_scope === "unavailable") {
        facetSignature = "";
        updateFacets({ total: displayed.total, offset: 0, limit: 30, items: [], facets: {}, dynamicCounts: true }, true);
        assignFocusIds();
        if (!metaLoaded) void loadFacets(true);
        if (filterNotice && !displayed.query_conditions?.issues?.length) {
          filterNotice.hidden = false;
          filterNotice.textContent = unavailableCounts;
        }
      } else if (!append && !lastDynamicFacets) {
        loadFacets(false);
      }
    } catch (error) {
      if (isStaleResponse(sequence, controller)
        || (error instanceof ApiClientError && error.kind === "timeout" && error.code === "dataset_changed")) return;
      results.setAttribute("aria-busy", "false");
      const details = errorState(error);
      const panel = createStatePanel({ kind: "error", title: details.title, message: details.message });
      const retry = makeButton(details.restart ? t("重新搜索", "Search again") : t("重试", "Retry"), undefined, "button button--secondary");
      retry.onclick = event => void run(details.restart ? { ...nextState, cursor: undefined } : nextState,
        true, undefined, append && !details.restart ? event : undefined);
      panel.querySelector("div")?.append(retry);
      if (append) {
        panel.classList.add("search-append-error");
        results.querySelector(".pagination,.search-append-error")?.replaceWith(panel);
      } else {
        results.replaceChildren(panel);
        if (!usesCatalog(nextState)) loadFacets();
      }
      if (follow) retry.focus();
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(numericTimer);
    if (form.dataset.numericComplete === "false") return;
    const draft = stateFromForm(form);
    const nextState = {
      ...draft,
      ...(usesCatalog(draft) && state.sort ? { sort: state.sort } : {}),
      ...(!draft.nameOnly && draft.query === state.query ? {
        automaticConditions: state.automaticConditions, ignoredConditions: state.ignoredConditions,
      } : {}),
    };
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
      const submitted = { ...draft, query: state.query };
      const next = { ...submitted, ...(usesCatalog(submitted) ? { sort: state.sort } : {}),
        ...(!draft.nameOnly ? { automaticConditions: state.automaticConditions, ignoredConditions: state.ignoredConditions } : {}) };
      const reveal = next.category !== state.category && !results.inert
        && document.activeElement?.matches("[name=category]:checked") && results.getBoundingClientRect().top < 0;
      navigate(next, Boolean(detail?.replace));
      void run(next, false, reveal ? "category" : undefined);
    };
    if (detail?.debounce) {
      if (form.dataset.numericComplete !== "false") numericTimer = setTimeout(apply, 400);
    } else apply();
  });

  form.addEventListener("reset", (event) => {
    event.preventDefault();
    clearTimeout(numericTimer);
    requestController?.abort();
    const emptyState = resetSearchForm(form);
    navigate(emptyState);
    void run(emptyState);
  });

  void run(state, false, "restore");

  return () => {
    disposed = true;
    lifetime.abort();
    clearTimeout(numericTimer);
    disposePanel();
    requestController?.abort();
    window.removeEventListener("scroll", savePosition);
  };
}

import { createApiClient, type ApiClient } from "./api/client";
import type { AnsweringSettingsResponse, DatasetCapabilities, DatasetChoice, DiagnosticsResponse, EntryDetailResponse, HealthResponse } from "./api/types";
import { createStatePanel, type ViewState } from "./components/state-panel";
import { button, deferWhilePressed, element, statusElement } from "./dom";
import { viewStateFixtures } from "./fixtures/view-states";
import type { EntryDetailPageOptions } from "./entry-detail/page";
import { configureEntryBack } from "./entry-detail/return-link";
import type { MountNameLookup } from "./entry-detail/name-lookup";
import { discardReadingReturn, prepareReadingReturn, readingDeparture, readingReturnHref } from "./entry-detail/reading-pairs";
import { discardTrial, observeTrial } from "./trial-return";
import { applyRouteRedirect, datasetHref, entryHash, resolveRoute, selectionHref, setEntryAnchor, type Route } from "./router";
import {
  captureLibrarySource, datasetContext, entryOwner, followAtlasLink, librarySource, originQuery,
  previousEntry, readAcquisitionOrigin, readingIndex, restoreAddress, type SearchOrigin,
} from "./atlas-navigation";
import { beginEntrySwitch } from "./entry-switch";
import { hasReadingPosition, panelHistory, readingIntent, rememberReading } from "./entry-reading";
import { originalGameSource } from "./api/local-crafting";
import { pageTransitions } from "./page-transition";
import { mapLoading } from "./map/loading";
import type { MapOptions } from "./map/page";
import { entryLoading, parseDetailState, toDetailRequestQuery } from "./entry-detail/state";
import { mountHome } from "./home/page";
import { rememberHome } from "./home/position";
import { topicTitle } from "./home/topics";
import { recordVisit, recordVisitSection } from "./home/reading";
import { hasReplacementDirectory, libraryDirectory, libraryTools, modCreator, renderSearchHeading, themeButton } from "./atlas-header";
import { attachSuggestions } from "./search/suggestions";
import { entrySigil } from "./components/sigil";
import { mountSearchPage } from "./search/page";
import { mountMultiSearchPage } from "./search/multi";
import { SearchCache, type SearchPosition } from "./search/cache";
import { parseSearchState, searchHash } from "./search/state";
import { activeSuspension, type SuspendedFilters } from "./search/suspended-filters";
import { mountScopeNotice, switchSearchScope } from "./search/scope-restore";
import type { QuestPosition } from "./entry-detail/quest-navigation";
import { mountRandomEntry } from "./components/random-entry";
import { BrowserPreferences } from "./settings/preferences";
import { mountFloatingSettings } from "./settings/floating";
import { mountFeedbackPage } from "./feedback/page";
import { renderSavedPage, SavedLibrary, savedToggle } from "./saved";
import { validGuideId } from "./crafting-list-store";
import { datasetShortName, guideQuery, guideScope, isGuideDataset, renderDatasetPicker, selectedDatasets } from "./datasets";
import { compareGroupForType, compareGroupLabel, isComparableType } from "./compare-fields";
import { compareSlotsHash, parseCompareSlots, validSetup, type CompareSlot, type Slots } from "./compare-state";
import type { ComparisonTranslation } from "./compare";
import { datasetFullName, datasetReferenceLabel, rememberDatasets } from "./dataset-selection";
import { detectInitialLocale, getLocale, isEn, setLocale, t, type Locale } from "./i18n";
import "./atlas.css";

interface AppDependencies {
  api?: ApiClient;
  location?: Location;
  history?: History;
}

function supportsWeaponConfig(type?: string): boolean {
  return type === "weapon" || type === "shield";
}

function routeTitle(route: Route): string {
  switch (route.kind) {
    case "home": return t("首页", "Home");
    case "topic": return topicTitle(route.topic);
    case "boss-resistances": return route.query.get("member_type") === "creature"
      ? t("敌人抗性", "Enemy resistances") : t("首领抗性", "Boss resistances");
    case "mod-changes": return t("浏览改动", "Browse changes");
    case "mod-replacements": return t("替换对照", "Replacements");
    case "map": return t("地点与获取", "Locations and acquisition");
    case "search":
      return t("浏览与检索", "Browse & Search");
    case "entry":
      return t("词条资料", "Entry Details");
    case "integrations":
      return t("资料问答", "Q&A");
    case "not-found":
      return t("页面未找到", "Page Not Found");
    case "feedback":
      return t("反馈与建议", "Feedback");
    case "saved": return t("我的收藏", "Saved");
    case "compare": return t("词条对比", "Entry Comparison");
    case "dataset-comparisons": return t("跨库对照", "Compare Versions");
  }
}

function notFoundState(_route: Extract<Route, { kind: "not-found" }>): ViewState {
  return {
    kind: "error",
    title: t("无法打开这个链接", "Could not open this link"),
    message: t("链接可能已过期，或页面尚未发布。", "This link may be outdated or unavailable."),
    action: { label: t("返回检索", "Back to Search"), href: "#/search" },
  };
}

function navLink(href: string, label: string, active: boolean): HTMLAnchorElement {
  const link = element("a", "nav-link", label);
  link.prepend(entrySigil(href === "#/map" ? "location" : href.slice(2)));
  link.href = href;
  if (active) link.setAttribute("aria-current", "page");
  return link;
}

function renderStateFixtures(container: HTMLElement): void {
  const heading = element("div", "section-heading");
  heading.append(
    element("p", "eyebrow", "STATE FIXTURES"),
    element("h2", undefined, t("基础状态矩阵", "State Matrix")),
    element("p", "muted", t("加载、空、错误和 profile 受限状态保持可区分。", "Loading, empty, error, and restricted states remain visually distinct.")),
  );
  const grid = element("div", "state-grid");
  for (const fixture of viewStateFixtures) grid.append(createStatePanel(fixture));
  container.append(heading, grid);
}

function serviceLabel(health: HealthResponse): string {
  return health.status === "ready" ? t("资料库已就绪", "Ready") : t("资料库未就绪", "Not Ready");
}

function isLoopbackHost(hostname: string): boolean {
  const host = hostname.trim().toLowerCase();
  return !host || host === "localhost" || host === "127.0.0.1" || host === "::1" || host === "[::1]";
}

function cachedRequest<T>(cache: Map<string, Promise<T>>, dataset: string, start: () => Promise<T>): Promise<T> {
  const existing = cache.get(dataset);
  if (existing) return existing;
  const pending = start();
  cache.set(dataset, pending);
  void pending.catch(() => {
    if (cache.get(dataset) === pending) cache.delete(dataset);
  });
  return pending;
}

export function createApp(root: HTMLElement, dependencies: AppDependencies = {}): () => void {
  const location = dependencies.location ?? window.location;
  const history = dependencies.history ?? window.history;
  const api = dependencies.api ?? createApiClient();
  setLocale(detectInitialLocale(location.search), false);
  const FOCUS_NAV_KEYS = new Set([
    "Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
    "Home", "End", "PageUp", "PageDown", "Enter", " ", "Escape",
  ]);
  const setFocusModality = (modality: "pointer" | "keyboard"): void => {
    if (document.documentElement.dataset.focusModality !== modality) {
      document.documentElement.dataset.focusModality = modality;
    }
  };
  setFocusModality("pointer");
  const onModalityKeyDown = (event: KeyboardEvent): void => {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (FOCUS_NAV_KEYS.has(event.key)) setFocusModality("keyboard");
  };
  const onModalityPointer = (): void => setFocusModality("pointer");
  document.addEventListener("keydown", onModalityKeyDown, true);
  document.addEventListener("pointerdown", onModalityPointer, true);
  document.addEventListener("mousedown", onModalityPointer, true);
  document.addEventListener("touchstart", onModalityPointer, { capture: true, passive: true });
  let disposed = false;
  let disposePage: (() => void) | null = null;
  let disposeRandom: (() => void) | null = null;
  let disposeHeaderMenu: (() => void) | null = null;
  let disposePicker: (() => void) | null = null;
  let disposeSuggestions: (() => void) | null = null;
  let disposeSwitch: (() => void) | undefined;
  let saveTopic: ((locale?: boolean) => void) | undefined;
  let reading: ReturnType<typeof rememberReading> | undefined;
  type PreparedEntry = { dataset: string; detail: EntryDetailResponse; config: string; height?: number };
  let currentDetail: PreparedEntry & { lookup: MountNameLookup } | undefined;
  let entryPage: typeof import("./entry-detail/page") | undefined;
  let comparisonReading: (() => ComparisonTranslation) | undefined;
  let comparePage: typeof import("./compare-registry") | undefined;
  const disposeRoute = (): void => {
    disposeSwitch?.();
    disposeSwitch = undefined;
    saveTopic = undefined;
    reading?.dispose();
    reading = undefined;
    currentDetail = undefined;
    comparisonReading = undefined;
    disposeSuggestions?.();
    disposeSuggestions = null;
    disposePage?.();
    disposeRandom?.();
    disposeHeaderMenu?.();
    disposePicker?.();
    disposePage = null;
    disposeRandom = null;
    disposeHeaderMenu = null;
    disposePicker = null;
  };
  const localHost = isLoopbackHost(location.hostname);
  let uiAnsweringEnabled = false;
  const preferences = new BrowserPreferences();
  const library = new SavedLibrary();
  let compareSelections: Slots = [null, null];
  const settingsListeners = new Set<(state: AnsweringSettingsResponse) => void>();
  const settingsHost = element("div", "settings-host");
  const lifecycle = new AbortController();
  const updateHeader = deferWhilePressed(root, lifecycle.signal).run;
  const diagnosticsCache = new Map<string, Promise<DiagnosticsResponse>>();
  const healthCache = new Map<string, Promise<HealthResponse>>();
  let localeChanged = false;
  const syncLocaleAddress = () => {
    const query = new URLSearchParams(location.search);
    const lang = isEn() ? "en" : null;
    if (query.get("lang") === lang) return;
    if (lang) query.set("lang", lang);
    else query.delete("lang");
    const suffix = query.size ? `?${query}` : "";
    history.replaceState(history.state, "", `${location.pathname}${suffix}${location.hash}`);
  };
  const switchLocale = (nextLocale: Locale, restore = document.activeElement?.matches(".lang-toggle")): void => {
    reading?.save();
    const shown = currentDetail?.detail.build_id && currentDetail.detail.build_id === history.state?.reading?.build
      && renderedKey === routeKey() ? currentDetail : undefined;
    const height = shown && window.scrollY > 0 ? window.scrollY + window.innerHeight : undefined;
    const translated = renderedKey === routeKey() ? comparisonReading?.() : undefined;
    saveTopic?.(true);
    rememberHome(root);
    const view = history.state?.compareView;
    if (view?.side != null && location.hash.startsWith("#/compare")) {
      history.replaceState({ ...history.state, compareView: { ...view, side: undefined, top: undefined } }, "");
    }
    setLocale(nextLocale, true);
    localeChanged = true;
    syncLocaleAddress();
    settings.dispose();
    settingsHost.replaceChildren();
    settings = makeSettings();
    renderedKey = "";
    const origin = shown && history.state?.reading?.acquisition?.targetTop;
    render(() => {
      if (restore && origin == null && document.activeElement === document.body) {
        root.querySelector<HTMLElement>(".lang-toggle")?.focus({ preventScroll: true });
      }
    }, shown && { ...shown, height }, translated);
  };
  const makeSettings = () => mountFloatingSettings(settingsHost, {
    api, preferences,
    background: () => root.querySelector<HTMLElement>(".app-shell"),
    onAnsweringChange: (state) => {
      diagnosticsCache.clear();
      for (const listener of settingsListeners) listener(state);
    },
    returnToChat: () => {
      if (!uiAnsweringEnabled || resolveRoute(location.hash).route.kind === "integrations") return;
      history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/integrations`);
      render();
    },
    get showApiTab() { return uiAnsweringEnabled; },
    onLocaleChange: locale => switchLocale(locale, true),
  });
  let settings = makeSettings();
  const searchCache = new SearchCache();
  let lastSearchHash = "#/search";
  let lastSearchPosition: SearchPosition | null = null;
  let searchSelection = "";
  let searchOwner = "eldenring";
  let draft: { source: string; text: string; start: number | null; end: number | null } | undefined;
  const searchSource = () => {
    const key = window.navigation?.currentEntry?.key;
    return key ? key + "|" + originQuery(location.search) + location.hash : "";
  };
  const datasetSearchPositions = new Map<string, SearchOrigin>();
  const searchOrigin = (): SearchOrigin => ({
    selection: searchSelection, owner: searchOwner, hash: lastSearchHash, position: lastSearchPosition,
  });
  const navigationState = () => ({ p10Navigation: ++navigationId, atlasOrigin: searchOrigin() });
  let renderedKey = "";
  const routeKey = () => `${getLocale()}|${location.search}|${location.hash}|${history.state?.p10Navigation ?? ""}`;
  let navigationId = typeof history.state?.p10Navigation === "number" ? history.state.p10Navigation : 0;
  const oldScrollRestoration = history.scrollRestoration;
  history.scrollRestoration = "manual";
  const resumedHistory = (hash: string, state: Record<string, unknown>) => {
    const { owner, ids } = datasetContext(new URLSearchParams(location.search), []);
    const suspended = activeSuspension(history.state?.atlasSuspended, owner, hash, ids);
    if (suspended) return { ...state, atlasSuspended: suspended };
    if (history.state?.atlasSuspended) {
      root.querySelector(".scope-paused")?.remove();
      const next = { ...state };
      delete next.atlasSuspended;
      return next;
    }
    return state;
  };
  const push = (hash: string, newPassage = false): void => {
    const pageState = hash.startsWith("#/entry/") ? history.state : undefined;
    const source = history.state?.librarySource;
    const state = { ...pageState, ...navigationState() };
    if (newPassage) delete state.reading;
    if (pageState?.homeSteps && readingIndex(pageState.indexFrom)?.route.kind === "home") {
      state.homeSteps = pageState.homeSteps + 1;
    }
    if (source && (pageState || hash.startsWith("#/search") && location.hash.startsWith("#/search"))) {
      state.librarySource = { ...source, steps: source.steps + 1 };
    }
    history.pushState(resumedHistory(hash, state), "", `${location.pathname}${location.search}${hash}`);
    renderedKey = routeKey();
    if (hash.startsWith("#/search")) {
      lastSearchHash = hash;
      lastSearchPosition = null;
    }
  };
  const replace = (hash: string): void => {
    history.replaceState(resumedHistory(hash, history.state), "", `${location.pathname}${location.search}${hash}`);
    renderedKey = routeKey();
    if (hash.startsWith("#/search")) lastSearchHash = hash;
  };

  function mountRoute<T>(
    host: HTMLElement, page: Promise<T>, mount: (module: T) => () => void, loading?: HTMLElement, entry?: EntryDetailPageOptions,
  ): () => void {
    const address = location.href;
    host.replaceChildren(loading ?? createStatePanel({
      kind: "loading", title: t("正在加载页面", "Loading page"),
    }));
    let cancelled = false;
    let unmount: (() => void) | undefined;
    void page.then(module => {
      if (cancelled || location.href !== address) return;
      const cleanup = mount(module);
      if (cancelled) cleanup();
      else unmount = cleanup;
    }).catch(() => {
      if (cancelled || location.href !== address) return;
      const origin = searchOrigin();
      const panel = createStatePanel({
        kind: "error", title: t("页面加载失败", "Could not load this page"),
        message: t("请检查网络连接，或刷新后重试。", "Check your connection or refresh to try again."),
        action: { label: t("返回搜索", "Back to search"), href: restoreAddress(origin.selection.split(","), origin) },
      });
      const reload = button(t("刷新页面", "Refresh page"), () => { if (!cancelled) location.reload(); });
      const back = panel.querySelector("a")!;
      if (entry) configureEntryBack(back, entry);
      back.before(reload);
      host.hidden = false;
      host.replaceChildren(panel);
    });
    return () => { cancelled = true; unmount?.(); };
  }

  const transitions = pageTransitions(root);
  let displayedPage = "";
  const pageKey = () => originQuery(location.search) + location.hash.split("?")[0];
  const top = () => window.scrollTo?.({ top: 0, behavior: "instant" });
  const startReading = () => {
    top();
    root.querySelector<HTMLElement>("#main-content")?.focus({ preventScroll: true });
  };
  const render = (after?: () => void, destination?: PreparedEntry, translated?: ComparisonTranslation): void => {
    const key = routeKey();
    if (disposed || key === renderedKey) return;
    observeTrial(api);
    // Claim navigation before the snapshot. Back can arrive before draw, after
    // the old page has already discarded a response for its former address.
    renderedKey = key;
    disposeSwitch?.();
    disposeSwitch = undefined;
    transitions.present(key, () => {
      if (disposed || key !== routeKey()) return;
      renderNow(destination, translated);
      displayedPage = pageKey();
      after?.();
    }, displayedPage !== pageKey());
  };
  const renderNow = (destination?: PreparedEntry, translated?: ComparisonTranslation): void => {
    const comparisonHeight = translated && window.scrollY > 0 ? window.scrollY + innerHeight : 0;
    const searchParams = new URLSearchParams(location.search);
    const urlLang = searchParams.get("lang");
    if ((urlLang === "en" || urlLang === "zh") && urlLang !== getLocale()) {
      setLocale(urlLang, false);
      settings.dispose(); settingsHost.replaceChildren();
      settings = makeSettings();
    }
    const rawDataset = searchParams.get("dataset");
    if (rawDataset === "vanilla" || rawDataset === "base") {
      if (searchParams.has("datasets")) searchParams.set("dataset", "eldenring");
      else searchParams.delete("dataset");
      const normalizedSuffix = searchParams.size ? `?${searchParams.toString()}` : "";
      history.replaceState(history.state, "", `${location.pathname}${normalizedSuffix}${location.hash}`);
    }
    const { owner: dataset, ids, selection, selected, multiple } = datasetContext(searchParams, datasetChoices);
    if (selection !== searchSelection) {
      draft = undefined;
      if (searchSelection) datasetSearchPositions.set(searchSelection, searchOrigin());
      searchSelection = selection;
      const saved = datasetSearchPositions.get(selection);
      lastSearchHash = saved?.hash ?? "#/search";
      lastSearchPosition = saved?.position ?? null;
      searchOwner = saved?.owner ?? dataset;
    }
    if (typeof api.setDataset === "function" && api.datasetId !== dataset) {
      disposeRoute();
      settings.dispose(); settingsHost.replaceChildren();
      try { api.setDataset(dataset); } catch {
        renderedKey = "";
        settings = makeSettings();
        root.replaceChildren(createStatePanel({
          kind: "error",
          title: t("资料库不可用", "Dataset Unavailable"),
          message: t("请选择其他资料库。", "Choose another library to open this link."),
          action: { label: t("返回原版资料", "Return to Base Game"), href: `${location.pathname}#/search` },
        }));
        return;
      }
      searchCache.clear();
      diagnosticsCache.clear();
      healthCache.clear();
      settings = makeSettings();
    }
    settings.close(false);
    disposeRoute();
    uiAnsweringEnabled = false;
    const resolution = resolveRoute(location.hash);
    applyRouteRedirect(resolution, location, history);
    const key = routeKey();
    renderedKey = key;
    const route = resolution.route;
    const fromReading = readingReturnHref(api);
    if (route.kind !== "search" && route.kind !== "entry") draft = undefined;
    const origin = history.state?.atlasOrigin as SearchOrigin | undefined;
    if (route.kind !== "search" && origin?.selection === selection && ids.includes(origin.owner)
        && /^#\/search(?:\?|$)/.test(origin.hash)) {
      lastSearchHash = origin.hash;
      lastSearchPosition = origin.position;
      searchOwner = origin.owner;
    }
    const directory = route.kind === "map" || route.kind === "topic" || route.kind === "boss-resistances"
      || route.kind === "mod-changes" || route.kind === "mod-replacements";
    const guideSelection = multiple || dataset.endsWith("-guide");
    awaitingGuide = !registryLoaded && (directory || guideSelection || route.kind === "integrations"
      || (route.kind === "search" && !!history.state?.atlasSuspended) || route.kind === "home");
    const mapStatus = route.kind === "map" && dataset === "eldenring"
      ? mapLoading(root.querySelector<HTMLElement>(".content-panel") ?? root) : undefined;
    const directoryError = registryFailed && (directory || (guideSelection && (route.kind === "search" || route.kind === "home")));
    const activeChoice = datasetChoices.find(choice => choice.id === dataset);
    const canMap = activeChoice?.available && activeChoice.capabilities?.map_routes && api.datasetId === dataset;
    const guideMap = route.kind === "map" && (canMap || awaitingGuide)
      && (dataset === "convergence" || dataset === "the-hollow-throne");
    const guide = isGuideDataset(activeChoice) ? activeChoice : undefined;
    const mayCompare = (choice?: DatasetChoice): boolean => !isGuideDataset(choice) || Boolean(choice?.mod_collection);
    const canCompare = multiple ? selected.some(choice => choice.available && mayCompare(choice)) : mayCompare(activeChoice);
    const skipLinkEl = document.querySelector<HTMLAnchorElement>(".skip-link");
    if (skipLinkEl) skipLinkEl.textContent = t("跳到主要内容", "Skip to main content");
    document.title = route.kind === "search"
      ? t(
        "交界地手记 · 艾尔登法环与 Mod 中文资料库",
        "Lands Between Compendium · Elden Ring & Mod Knowledge Base",
      )
      : t(
        `${routeTitle(route)} · 交界地手记`,
        `${routeTitle(route)} · Lands Between Compendium`,
      );
    const shell = element("div", "app-shell");
    shell.dataset.dataset = dataset;
    shell.dataset.page = route.kind;
    shell.dataset.selection = selection;
    if (multiple) shell.classList.add("app-shell--multiple");
    if (guide && (!multiple || route.kind === "entry")) shell.classList.add("app-shell--guide");
    if (route.kind === "search" || route.kind === "home") shell.classList.add("app-shell--search");
    const header = element("header", "site-header");
    const brand = element("a", "brand");
    brand.href = "#/home";
    if (route.kind === "home") brand.setAttribute("aria-current", "page");
    brand.setAttribute("aria-label", t("交界地手记首页", "Lands Between Compendium Home"));
    const wordmark = element("span", "brand-title", t("交界地手记", "Lands Between"));
    wordmark.append(element("small", undefined, t("Lands Between", "Compendium")));
    brand.append(element("span", "brand-mark"), wordmark);

    const nav = element("nav", "site-nav");
    nav.setAttribute("aria-label", t("主导航", "Main navigation"));
    nav.append(
      navLink("#/search", t("搜索", "Search"), route.kind === "search" || route.kind === "entry"),
      navLink("#/saved", t("收藏", "Saved"), route.kind === "saved"),
    );
    const comparison = navLink("#/compare", t("对比", "Compare"), route.kind === "compare");
    const refreshComparison = (): void => {
      const href = compareSlotsHash(compareSelections);
      const count = compareSelections.filter(Boolean).length;
      comparison.hidden = false;
      comparison.href = href;
      comparison.textContent = count
        ? `${t("对比", "Compare")} ${count}/2`
        : t("对比", "Compare");
      comparison.prepend(entrySigil("compare"));
    };
    refreshComparison();
    if (canCompare) nav.append(comparison);
    const comparisonConfig = (query: URLSearchParams) => {
      const { affinity, upgradeLevel, context } = parseDetailState(query);
      return {
        affinity: affinity || undefined, upgrade: upgradeLevel ?? undefined,
        context: context || undefined,
      };
    };
    let workshopSlot: CompareSlot | undefined;
    const originatingSide = history.state?.comparisonSide;
    const pairedSelection = route.kind === "entry" && compareSelections.every(item =>
      item?.id === route.entityId && item.dataset === dataset);
    function matchingSlot(item: CompareSlot | null, index: number, owner: string, id: string) {
      if (item?.id !== id || item.dataset !== owner) return false;
      if (route.kind !== "entry" || dataset !== owner || route.entityId !== id) return true;
      if (!pairedSelection) return true;
      return index === (originatingSide === "right" ? 1 : 0);
    }
    const compareFor = (owner: string) => (id: string, label: string, entryType?: string): HTMLElement => {
      const control = element("span", "save-control");
      const button = element("button", "button button--quiet compare-toggle", t("对比", "Compare"));
      button.type = "button";
      button.setAttribute("aria-label", `${t("对比：", "Compare: ")}${label}`);
      const status = statusElement("small");
      const matches = (item: CompareSlot | null, index: number) => matchingSlot(item, index, owner, id);
      const refresh = (): void => {
        const selected = compareSelections.some(matches);
        button.textContent = selected ? t("已选", "Selected") : t("对比", "Compare");
        button.setAttribute("aria-pressed", String(selected));
      };
      button.onclick = () => {
        if (compareSelections.some(matches)) {
          const remove = compareSelections.map(matches);
          remove.forEach((selected, i) => { if (selected) compareSelections[i] = null; });
        } else {
          const existing = compareSelections[0] ?? compareSelections[1];
          const existingGroup = existing?.type ? compareGroupForType(existing.type) : null;
          const nextGroup = entryType ? compareGroupForType(entryType) : null;
          if (existingGroup && nextGroup && existingGroup !== nextGroup) {
            status.textContent = isEn()
              ? `Incompatible with selected ${compareGroupLabel(existingGroup)}; clear first`
              : `与已选「${compareGroupLabel(existingGroup)}」类型不同，请先取消`;
            return;
          }
          const empty = compareSelections.indexOf(null);
          if (empty >= 0) {
            const active = resolveRoute(location.hash).route;
            const config = active.kind === "entry" && active.entityId === id && dataset === owner && supportsWeaponConfig(entryType)
              ? workshopSlot?.id === id && workshopSlot.dataset === owner ? workshopSlot : comparisonConfig(active.query)
              : {};
            compareSelections[empty] = { id, label, dataset: owner, type: entryType, ...config };
          } else {
            status.textContent = t("已选两项，请先取消一项", "2 entries selected; remove one first");
            return;
          }
        }
        status.textContent = "";
        refreshComparison();
        shell.querySelectorAll(".compare-toggle").forEach(item => item.dispatchEvent(new Event("comparechange")));
      };
      button.addEventListener("comparechange", refresh);
      refresh();
      control.append(button, status);
      return control;
    };
    const compareEntry = compareFor(dataset);
    const saveFor = (owner: string) => (id: string, label: string, entryType: string): HTMLElement =>
      savedToggle(library, owner, () => ({ kind: "entry", id, label, entryType }));
    const saveEntry = saveFor(dataset);
    const resultActions = (owner: string) => (id: string, label: string, type: string): HTMLElement => {
      const actions = element("div", "record-actions");
      actions.append(saveFor(owner)(id, label, type));
      if (mayCompare(datasetChoices.find(choice => choice.id === owner)) && isComparableType(type)) {
        actions.append(compareFor(owner)(id, label, type));
      }
      return actions;
    };
    const entryHref = (owner: string, id: string) => selectionHref(owner, ids, entryHash(id));

    const service = element("span", "service-chip", t("检查服务…", "Checking…"));
    service.dataset.status = "loading";
    const datasetHost = element("div", "dataset-selector-host");
    const langToggle = element("button", "lang-toggle");
    langToggle.type = "button";
    const zhTag = element("span", getLocale() === "zh" ? "lang-toggle__opt lang-toggle__opt--active" : "lang-toggle__opt", "中");
    const enTag = element("span", getLocale() === "en" ? "lang-toggle__opt lang-toggle__opt--active" : "lang-toggle__opt", "EN");
    langToggle.append(zhTag, enTag);
    langToggle.setAttribute("aria-label", getLocale() === "en" ? "Switch language to Chinese" : "切换语言为 English");
    langToggle.onclick = () => switchLocale(getLocale() === "en" ? "zh" : "en");
    const menu = element("details", "header-menu");
    const menuSummary = element("summary", "auxiliary-button");
    menuSummary.setAttribute("aria-label", t("更多工具", "More tools"));
    menuSummary.title = t("更多工具", "More tools");
    menuSummary.append(entrySigil("more"));
    const tools = element("nav", "auxiliary-tools");
    tools.setAttribute("aria-label", t("辅助功能", "Tools"));
    menu.append(menuSummary, tools);
    const exploration = element("div", "random-exploration");
    const feedback = element("a", "auxiliary-button", t("反馈", "Feedback"));
    feedback.href = "#/feedback";
    const aboutDisclosure = element("details", "auxiliary-about");
    aboutDisclosure.append(element("summary", "auxiliary-button auxiliary-about__summary", t("关于与数据说明", "About & Data Notes")));
    const aboutBody = element("div", "auxiliary-about__body");
    const ownerLabel = activeChoice ? datasetFullName(activeChoice) : datasetReferenceLabel(dataset);
    const currentDsLabel = multiple ? selected.map(datasetShortName).join(" · ") : ownerLabel;
    aboutBody.append(
      element("p", undefined, isEn() ? `Active dataset: ${currentDsLabel}` : `当前资料库：${currentDsLabel}`),
      element(
        "p",
        "muted",
        multiple ? t("各库独立检索，同名词条按来源分开显示。", "Each dataset has its own results. Same-name entries stay separate.")
        : guide ? guideScope(guide) : t(
          "资料包括物品说明、装备数值和获取路线。可切换资料库查看不同版本的内容。",
          "Explore item descriptions, equipment stats and routes. Switch libraries to see other versions.",
        ),
      ),
    );
    aboutDisclosure.append(aboutBody);
    tools.append(exploration, feedback, settingsHost, aboutDisclosure, service);

    const closeHeaderMenu = (restoreFocus = false): void => {
      if (!menu.open) return;
      menu.open = false;
      if (restoreFocus) menuSummary.focus({ preventScroll: true });
    };
    menu.addEventListener("focusout", event => {
      if (event.relatedTarget instanceof Node && !menu.contains(event.relatedTarget)) closeHeaderMenu();
    });
    const onMenuDocClick = (event: MouseEvent): void => {
      if (!menu.open) return;
      if (event.target instanceof Node && menu.contains(event.target)) return;
      closeHeaderMenu(false);
    };
    const onMenuDocKeydown = (event: KeyboardEvent): void => {
      if (event.key === "Escape" && menu.open) {
        event.preventDefault();
        closeHeaderMenu(true);
      }
    };
    const addLibraryTools = () => {
      feedback.before(...libraryTools(datasetChoices, ids, localHost && !!api.localReader?.()));
    };
    if (registryLoaded) addLibraryTools();
    else void datasetRegistry.then(() => { if (root.contains(tools)) addLibraryTools(); });
    tools.addEventListener("click", event => {
      if (event.target instanceof Element && event.target.closest("a")) closeHeaderMenu();
    });
    document.addEventListener("click", onMenuDocClick);
    document.addEventListener("keydown", onMenuDocKeydown);
    disposeHeaderMenu = () => {
      document.removeEventListener("click", onMenuDocClick);
      document.removeEventListener("keydown", onMenuDocKeydown);
    };

    const controls = element("div", "header-controls");
    const datasetControl = element("div", "dataset-control");
    datasetControl.append(datasetHost);
    const creator = !multiple && modCreator(dataset);
    controls.append(datasetControl, langToggle, themeButton(preferences), menu);
    header.append(brand, nav, controls);
    if (!directoryError) mountPicker(datasetHost, ids, route.kind === "entry" ? dataset : undefined);
    shell.addEventListener("click", event => {
      const keyboard = document.documentElement.dataset.focusModality === "keyboard";
      followAtlasLink(event, location, history, searchOrigin(), () => ++navigationId,
        after => render(keyboard ? startReading : after), readingDeparture);
    });
    const main = element("main", "main-content");
    main.id = "main-content";
    main.tabIndex = -1;
    const source = librarySource(history.state);
    const sourceBook = source && datasetChoices.find(choice => choice.id === source.owner);
    const sourceName = sourceBook ? datasetShortName(sourceBook) : source && datasetReferenceLabel(source.owner);
    const sourceTitle = source && (route.kind === "entry" && source.owner === dataset && source.entityId === route.entityId
      ? t("原阅读范围", "previous selection")
      : t(`${sourceName}词条`, `${sourceName} entry`));
    const returnToSource = () => (librarySource(history.state) ?? source)?.back();
    const returnLink = source && (route.kind === "search" || route.kind === "compare")
      ? element("a", "text-link library-source", t("← 返回", "← Back to ") + sourceTitle) : undefined;
    if (source && returnLink) {
      returnLink.href = source.href;
      returnLink.addEventListener("click", event => {
        if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.defaultPrevented) return;
        event.preventDefault();
        returnToSource();
      });
    }
    if (route.kind === "search") {
      if (returnLink) main.append(returnLink);
      const heading = element("div");
      renderSearchHeading(heading, selected, registryLoaded && !registryFailed);
      main.append(heading);
    } else if (!guideMap && route.kind !== "entry" && route.kind !== "home" && route.kind !== "topic"
      && route.kind !== "boss-resistances" && route.kind !== "mod-changes" && route.kind !== "mod-replacements") {
      main.append(element("h1", "page-title", routeTitle(route)));
    }
    disposeRandom = mountRandomEntry(exploration, api, route.kind === "entry" ? route.entityId : undefined, (id) => {
      history.pushState({ ...navigationState(), p10EntryDataset: dataset }, "", entryHref(dataset, id));
      render(startReading);
    });
    const content = element("section", "content-panel");
    content.setAttribute("aria-label", t("页面内容", "Page content"));
    const unavailable = (title: string) => content.append(createStatePanel({
      kind: "restricted", title, action: { label: t("返回首页", "Back home"), href: "#/home" },
    }));
    const retryPanel = (title: string, registry: boolean) => {
      const panel = createStatePanel({
        kind: "error", title,
        message: t("请检查服务连接后重试。", "Check your connection and try again."),
        action: registry && guideSelection
          ? { label: t("搜索原版", "Search base game"), href: selectionHref("eldenring", ["eldenring"], "#/search") }
          : { label: t("返回搜索", "Back to search"), href: "#/search" },
      });
      const retry = button(t("重试", "Retry"), () => {
        if (disposed || key !== routeKey() || !panel.isConnected) return;
        if (registry) refreshRegistry();
        renderedKey = "";
        render(startReading);
      });
      panel.querySelector("a")?.before(retry);
      content.replaceChildren(panel);
    };
    if (awaitingGuide) {
      content.append(mapStatus ?? createStatePanel({
        kind: "loading", title: t("正在读取资料库", "Loading dataset"),
      }));
      main.append(content);
      shell.append(header, main);
      root.replaceChildren(shell);
      return;
    }
    const freshDiagnostics = !diagnosticsCache.has(dataset);
    const diagnosticsRequest = cachedRequest(diagnosticsCache, dataset, () => api.diagnostics(lifecycle.signal));
    const localOriginal = async () => {
      if (!localHost || dataset !== "eldenring" || !api.healthUrl || !["http:", "https:"].includes(location.protocol)) return;
      const endpoint = new URL(api.healthUrl, document.baseURI);
      if (endpoint.origin !== location.origin || endpoint.pathname !== "/v1/health" || endpoint.username || endpoint.password) return;
      const [registry, status] = await Promise.all([datasetRegistry, diagnosticsRequest]);
      const originals = registry?.datasets.filter(choice => choice.id === "eldenring");
      const book = originals?.[0];
      const build = status.detail?.build_id;
      if (disposed || api.datasetId !== "eldenring" || registry?.default !== "eldenring" || originals?.length !== 1
        || !book || !originalGameSource(book)
        || status.status !== "ready" || status.profile !== "local-full" || status.detail?.status !== "ready"
        || typeof build !== "string" || !build.trim()) return;
      return { api, book, build, crafting: status.detail.crafting_ready === true };
    };
    const supports = (capability: keyof DatasetCapabilities) => datasetRegistry.then(registry =>
      registry?.datasets.some(choice => choice.id === dataset && choice.available
        && choice.capabilities?.[capability] === true
        && (!isGuideDataset(choice) || (capability !== "dataset_comparison"
          && Boolean(choice.mod_collection?.illustrated)))) ?? false);
    void supports("map_routes").then(enabled => updateHeader(() => {
      if (!enabled || disposed || root.firstElementChild !== shell) return;
      const original = dataset === "eldenring";
      const places = navLink("#/map", original ? t("地图", "Map") : t("获取", "Items"), route.kind === "map");
      places.classList.add("nav-places");
      nav.firstElementChild?.after(places);
    }));
    void diagnosticsRequest.then(diagnostics => {
      if (disposed || root.firstElementChild !== shell || (route.kind === "integrations" && key !== routeKey())) return;
      uiAnsweringEnabled = diagnostics.answering?.ui_enabled !== false
        && (localHost || diagnostics.answering?.status !== "disabled");
      if (uiAnsweringEnabled) {
        const chat = navLink("#/integrations", t("问答", "Q&A"), route.kind === "integrations");
        if (multiple) chat.title = t("仅限 ", "Only for ") + ownerLabel;
        updateHeader(() => {
          if (root.firstElementChild === shell) nav.insertBefore(chat, canCompare ? comparison : null);
        });
      }
      if (route.kind === "integrations") {
        if (!uiAnsweringEnabled) {
          history.replaceState(null, "", `${location.pathname}${location.search}#/search`);
          render();
          return;
        }
        const openSettings = route.query.get("settings") === "1";
        if (openSettings) {
          route.query.delete("settings");
          replace("#/integrations" + (route.query.size ? "?" + route.query : ""));
        }
        disposePage = mountRoute(content, import("./integrations/page"), page => {
          content.replaceChildren();
          return page.mountIntegrationsPage(content, {
            api, activeChoice, selected: ids, choices: datasetChoices,
            diagnostics: diagnosticsRequest,
            preferences,
            onSessionInvalidated: () => { diagnosticsCache.delete(dataset); },
            openSettings: () => settings.open("api"),
            subscribeSettings: (listener) => {
              settingsListeners.add(listener);
              return () => { settingsListeners.delete(listener); };
            },
          });
        });
        if (openSettings) settings.open("api");
      }
      if (!exploration.isConnected || diagnostics.capabilities.random_entry !== false) return;
      const button = exploration.querySelector("button"); if (button) button.disabled = true;
      const status = exploration.querySelector('[role="status"]'); if (status) status.textContent = t("随机探索暂未启用。", "Random entry is not enabled.");
      if (route.kind === "entry") exploration.hidden = true;
    }, () => {
      if (disposed || root.firstElementChild !== shell || route.kind !== "integrations") return;
      retryPanel(t("暂时无法确认问答是否可用", "Could not check Q&A availability"), false);
    });
    const navigateFromIndex: MapOptions["navigate"] = (hash, jump) => {
      const view = route.kind === "map" && hash.startsWith("#/map") ? history.state?.mapView : null;
      const carry = view ? { mapView: { key: "", cursors: [], ...(jump === "filters"
        ? { filtersOpen: view.filtersOpen, filterIndex: view.filterIndex }
        : { build: view.build, world: view.world, jump }) } } : {};
      history.pushState({ ...navigationState(), ...carry }, "", `${location.pathname}${location.search}${hash}`);
      render(top);
    };
    const openItem = (hash: string, acquisitionId: string, build: string) => {
      if (!content.isConnected || api.datasetId !== dataset || resolveRoute(hash).route.kind !== "entry") return;
      reading?.save();
      history.pushState({
        ...navigationState(), p10EntryDataset: dataset,
        acquisitionOrigin: { hash: location.hash, owner: dataset, acquisitionId, build },
      }, "", `${location.pathname}${location.search}${hash}`);
      render(top);
    };
    if (directoryError) {
      retryPanel(t("暂时无法读取资料库列表", "Could not load the library list"), true);
    } else if (route.kind === "home") {
      disposePage = mountHome(content, api, selected, ids, navigateFromIndex, { entryHref, resultActions, library, iconChoices: () => datasetChoices });
    } else if (route.kind === "boss-resistances" || route.kind === "mod-changes" || route.kind === "mod-replacements") {
      const available = route.kind === "mod-replacements"
        ? localHost && !!api.localReader?.() && hasReplacementDirectory(datasetChoices, ids) && ids.includes(dataset)
        : libraryDirectory(activeChoice) === route.kind;
      if (!available || api.datasetId !== dataset) {
        unavailable(t("当前资料库不提供此目录", "Unavailable in this library"));
      } else if (route.kind === "mod-replacements") {
        disposePage = mountRoute(content, import("./mod-replacement-index"), page =>
          page.mountModReplacementIndex(content, api, datasetChoices, ids, route.query, (params, record = false) => {
            if (!content.isConnected || resolveRoute(location.hash).route.kind !== route.kind) return;
            const next = "#/mod-replacements" + (params.size ? "?" + params : "");
            if (location.hash !== next) (record ? push : replace)(next);
          }));
      } else if (route.kind === "boss-resistances") {
        const memberType = route.query.getAll("member_type").length === 1 && route.query.get("member_type") === "creature"
          ? "creature" : "boss";
        disposePage = mountRoute(content, Promise.all([
          import("./boss-resistances"), api.bossResistances(lifecycle.signal, memberType), diagnosticsRequest,
        ]), ([page, data, diagnostics]) => {
          if (!data.build_id || data.dataset_id !== dataset || data.build_id !== diagnostics.detail?.build_id) throw new Error();
          content.replaceChildren();
          const session = new AbortController();
          page.mountBossResistances(content, data, route.query, params => {
            if (!content.isConnected || resolveRoute(location.hash).route.kind !== "boss-resistances") return;
            const next = "#/boss-resistances" + (params.size ? "?" + params : "");
            if (location.hash !== next) history.replaceState(history.state, "", next);
            renderedKey = routeKey();
          }, activeChoice, api, session.signal);
          return () => session.abort();
        });
      } else {
        disposePage = mountRoute(content, Promise.all([import("./mod-changes"), diagnosticsRequest]),
          ([page, info]) => page.mountChanges(content, api, info.detail?.build_id, route.query, ids, push));
      }
    } else if (route.kind === "topic") {
      const caps = activeChoice?.capabilities;
      const readingOnly = route.topic === "collections" && caps?.reading_collections === true && caps.wiki_topics !== true;
      if (dataset === "eldenring" && api.datasetId === dataset && activeChoice?.available && (caps?.wiki_topics === true || readingOnly)) {
        disposePage = mountRoute(content, import("./topics/page"), page => page.mountTopic(content, {
          api, topic: route.topic, query: route.query, openItem, readingOnly,
          questDirectory: caps?.quest_rewards === true && caps.detail === true && !caps.catalog_names_only,
          from: history.state?.topicFrom,
          homeHref: ids.includes(history.state?.homeOwner) ? selectionHref(history.state.homeOwner, ids, "#/home") : undefined,
          feedback: diagnosticsRequest.then(d => d.capabilities.entry_feedback === true, () => false),
          read: () => history.state?.topicView,
          onPosition: save => { saveTopic = save; },
          write(view, hash) {
            if (!content.isConnected || resolveRoute(location.hash).route.kind !== "topic") return;
            history.replaceState({ ...history.state, topicView: view }, "", `${location.pathname}${location.search}${hash}`);
            renderedKey = routeKey();
          },
        }));
      } else {
        unavailable(t("当前资料库没有这个专题", "This topic is unavailable in this library"));
      }
    } else if (route.kind === "map") {
      if (canMap) {
        disposePage = mountRoute(content, import("./map/page"), page => page.mountMap(content, {
          api, query: route.query, navigate: navigateFromIndex, openItem, library,
          markersAvailable: activeChoice.capabilities?.map_markers === true,
          read: () => history.state?.mapView,
          write(view) {
            if (content.isConnected && resolveRoute(location.hash).route.kind === "map") {
              history.replaceState({ ...history.state, mapView: view }, "", location.href);
            }
          },
        }), mapStatus);
      } else {
        unavailable(t("这个资料库暂未开放地点查询", "Location lookup is unavailable in this library"));
      }
    } else if (route.kind === "search") {
      const query = !multiple && guide ? guideQuery(route.query, activeChoice) : route.query;
      if (query !== route.query) replace(searchHash(parseSearchState(query)));
      lastSearchHash = location.hash;
      searchOwner = dataset;
      lastSearchPosition = history.state?.p10Search ?? null;
      const resultsRoot = element("div");
      content.append(resultsRoot);
      let source = searchSource();
      const common = {
        api, query,
        navigate(hash: string) { push(hash); source = searchSource(); },
        replaceNavigate(hash: string) { replace(hash); source = searchSource(); },
        currentUrl: () => location.href, library,
        readPosition: () => history.state?.p10Search ?? null,
        writePosition: (position: SearchPosition) => {
          const current = resolveRoute(location.hash).route;
          if (current.kind !== "search" || searchSelection !== selection) return;
          if ((multiple ? location.hash : searchHash(parseSearchState(current.query))) !== position.hash) return;
          lastSearchPosition = position;
          history.replaceState({ ...history.state, p10Search: position }, "", location.href);
        },
      };
      const close = multiple ? mountMultiSearchPage(resultsRoot, {
        ...common, choices: selected, resultActions, entryHref, iconChoices: () => datasetChoices,
      }) : mountSearchPage(resultsRoot, {
        ...common, guide: Boolean(guide), cache: searchCache,
        iconLibraries: () => ({ api, choices: datasetChoices.filter(book => book.id === dataset), entryHref, resultActions, library, iconChoices: () => datasetChoices }),
        lookup: { api, book: datasetRegistry.then(registry => registry?.datasets.find(choice => choice.id === dataset)) },
        catalogSummary: activeChoice?.catalog_summary ?? datasetRegistry.then(registry =>
          registry?.datasets.find(choice => choice.id === dataset)?.catalog_summary),
        initialDiagnostics: freshDiagnostics ? diagnosticsRequest : undefined,
        workshopSource: dataset === "eldenring" && localHost ? localOriginal : undefined,
        scopeCapability: activeChoice?.capabilities?.content_scope ?? null,
        topicsAvailable: supports("wiki_topics"),
        mapAvailable: supports("map_routes"),
        linksAvailable: Promise.all([supports("weapon_matrix"), supports("quest_rewards"), supports("quest_places")])
          .then(([weapon_matrix, quest_rewards, quest_places]) => ({ weapon_matrix, quest_rewards, quest_places })),
        visualAvailable: supports("visual_search"), iconAvailable: supports("icon_search"),
        resultActions: resultActions(dataset),
      });
      // The draft belongs only to the live form and its original history entry.
      const field = resultsRoot.querySelector<HTMLInputElement>(".search-bar [name=query]")!;
      if (draft?.source === source) {
        field.value = draft.text;
        field.setSelectionRange(draft.start, draft.end);
      }
      draft = undefined;
      disposePage = () => {
        if (!disposed && selection === searchSelection && (source || location.hash === lastSearchHash)) {
          draft = { source, text: field.value, start: field.selectionStart, end: field.selectionEnd };
        }
        close();
      };
      disposeSuggestions = attachSuggestions(resultsRoot, api, ids, () => datasetChoices);
      mountScopeNotice(resultsRoot, dataset, ids, datasetChoices, history, location, restored => {
        if (switchDatasets(restored) !== false) rememberDatasets(restored);
      });
      if (import.meta.env.DEV || import.meta.env.MODE === "test" || import.meta.env.VITE_API_MODE === "fixture") {
        if (route.query.get("fixture") === "states") renderStateFixtures(content);
      }
    } else if (route.kind === "entry" && entryOwner(route, history.state, dataset) !== dataset) {
      content.append(createStatePanel({
        kind: "empty",
        title: t("词条与资料库不匹配", "Entry and library do not match"),
        message: t("请在当前资料库中重新选择词条。", "Select an entry in this library."),
        action: { label: t("浏览当前资料库", "Browse this library"), href: "#/search" },
      }));
    } else if (route.kind === "entry") {
      const entrySearch = location.search;
      let entryUrl = location.hash;
      const request = toDetailRequestQuery(parseDetailState(route.query));
      const config = request.toString();
      const initialDetail = destination?.dataset === dataset && destination.detail.entry.entity_id === route.entityId
        && destination.config === config ? destination.detail : undefined;
      const origin = readAcquisitionOrigin(history.state?.acquisitionOrigin, dataset);
      const returnEntryHash = fromReading ? undefined : previousEntry(history.state?.entryFrom, dataset, route.entityId);
      const fromIndex = readingIndex(history.state?.indexFrom);
      const opening = new AbortController();
      let releaseHeight: (() => void) | undefined;
      if (initialDetail && destination?.height) {
        // Optional chapters arrive later. Keep the browser from clamping the old scroll position.
        shell.style.minHeight = destination.height + "px";
        shell.style.overflowAnchor = "none";
        // Removing the spacer can clamp scrollY. Keep the pressed target under the pointer until click.
        const holding = new Set<number>();
        const listeners = new AbortController();
        const watch = { capture: true, passive: true, signal: listeners.signal };
        const release = () => {
          if (holding.size) return;
          shell.style.minHeight = shell.style.overflowAnchor = "";
          window.clearTimeout(timer);
          listeners.abort();
        };
        const finish = (event: PointerEvent) => {
          if (holding.delete(event.pointerId)) requestAnimationFrame(release);
        };
        const cancel = () => { holding.clear(); release(); };
        const timer = window.setTimeout(release, 1200);
        window.addEventListener("pointerdown", event => holding.add(event.pointerId), watch);
        window.addEventListener("pointerup", finish, watch);
        window.addEventListener("pointercancel", finish, watch);
        window.addEventListener("blur", cancel, { signal: listeners.signal });
        opening.signal.addEventListener("abort", cancel, { signal: listeners.signal });
        releaseHeight = release;
      }
      const intent = readingIntent(true);
      if (releaseHeight) intent.signal.addEventListener("abort", releaseHeight, { once: true });
      const options: EntryDetailPageOptions = {
        api, initialDetail,
        retryEntry() {
          if (disposed || opening.signal.aborted || location.hash !== entryUrl
            || location.search !== entrySearch || api.datasetId !== dataset) return true;
          if (!registryFailed) return false;
          refreshRegistry();
          renderedKey = "";
          render();
          return true;
        },
        onReady(detail, lookup) {
          currentDetail = { dataset, detail, lookup, config };
          recordVisit(dataset, detail, route.query);
          reading?.dispose();
          reading = rememberReading(content, dataset, detail, history, location, intent, !!destination?.height);
        },
        shouldRestoreReading: detail => hasReadingPosition(history, dataset, detail),
        canReveal: restoring => !disposed && !intent.signal.aborted && (restoring || (reading?.canReveal() ?? true)),
        rememberOrigin: trigger => reading?.saveOrigin(trigger),
        onWorkshopPlan(id, build, plan) {
          if (disposed || opening.signal.aborted || dataset !== "eldenring" || dataset !== api.datasetId) return;
          const active = resolveRoute(location.hash).route;
          if (active.kind !== "entry" || active.entityId !== id) return;
          const context = parseDetailState(active.query).context;
          const setup = plan && (plan.ash || plan.coating) && (!context || context === "shared")
            ? { build, ash: plan.ash, coating: plan.coating } : undefined;
          workshopSlot = plan && { id, dataset, affinity: plan.affinity, upgrade: plan.level,
            context: context || "shared", setup };
          entryUrl = location.hash;
          renderedKey = routeKey();
          compareSelections.forEach((slot, index) => {
            if (!slot || !matchingSlot(slot, index, dataset, id)) return;
            // Loading a hand slot clears the workshop first. Keep the exact incoming
            // selection until the detail confirms it or the player changes the setup.
            if (!plan && validSetup(slot) && slot.setup.build === build && (!context || context === "shared")) {
              const matches = (key: string, value: string) =>
                value ? active.query.getAll(key).length === 1 && active.query.get(key) === value : !active.query.has(key);
              if (matches("setup", build) && matches("affinity", slot.affinity) && matches("upgrade", String(slot.upgrade))
                && matches("ash", slot.setup.ash) && matches("coating", slot.setup.coating)) return;
            }
            Object.assign(slot, workshopSlot ?? { setup: undefined });
          });
          refreshComparison();
        },
        onConfiguration(detail, query) {
          // The matrix replaces the current address in place. A same-address
          // popstate from a reading dialog must keep this mounted article.
          entryUrl = location.hash;
          renderedKey = routeKey();
          if (currentDetail) {
            currentDetail.detail = detail;
            currentDetail.config = toDetailRequestQuery(parseDetailState(query)).toString();
          }
          recordVisit(dataset, detail, query);
          if (!supportsWeaponConfig(detail.entry.entity_type)) return;
          workshopSlot = undefined;
          compareSelections.forEach((slot, index) => {
            if (slot && matchingSlot(slot, index, dataset, detail.entry.entity_id)) {
              Object.assign(slot, comparisonConfig(query), { setup: undefined });
            }
          });
          refreshComparison();
        },
        dataset: activeChoice,
        selectedDatasets: ids,
        savedLibrary: library,
        allDatasets: datasetRegistry.then(registry => registry?.datasets ?? []),
        guide,
        comparisonAvailable: supports("dataset_comparison"),
        linksAvailable: supports("entry_links"),
        questRewardsAvailable: supports("quest_rewards"),
        questPlacesAvailable: supports("quest_places"),
        topicsAvailable: Promise.all([supports("wiki_topics"), supports("reading_collections")])
          .then(([local, reading]) => local || (dataset === "eldenring" && reading && "reading" as const)),
        matrixAvailable: supports("weapon_matrix"),
        mapAvailable: supports("map_routes"),
        acquisitionOrigin: origin, openItem,
        providedItemsAvailable: supports("provided_items"),
        panelHistory: (build, id) => panelHistory(content, dataset, build, id, history, location),
        linkHistory(build, entity) {
          const key = [dataset, build, entity].join("/");
          const read = () => history.state?.skillLists?.key === key ? history.state.skillLists : {};
          return {
            read: kind => read()[kind],
            write(kind, view) {
              if (content.isConnected) history.replaceState({
                ...history.state, skillLists: { ...read(), key, [kind]: view },
              }, "", location.href);
            },
          };
        },
        similarAvailable: supports("similar_icons"),
        multiIcon: multiple ? { api, choices: selected, entryHref, resultActions } : undefined,
        entityId: route.entityId,
        query: route.query,
        navigate: (hash, navOptions) => {
          const next = resolveRoute(hash).route;
          if (navOptions?.replace) {
            history.replaceState(history.state, "", `${location.pathname}${location.search}${hash}`);
            renderedKey = "";
            render();
            return;
          }
          if (next.kind === "saved") {
            reading?.save();
            navigateFromIndex(hash);
          } else if (next.kind === "entry" && next.entityId !== route.entityId) {
            history.pushState({ ...navigationState(), p10EntryDataset: dataset, entryFrom: location.hash }, "", `${location.pathname}${location.search}${hash}`);
            render(top);
          } else { entryUrl = hash; push(hash); }
        },
        currentUrl: () => location.href,
        saveEntry,
        compareEntry: mayCompare(activeChoice) ? compareEntry : undefined,
        entryFeedbackEnabled: diagnosticsRequest.then(result => result.capabilities.entry_feedback === true, () => false),
        returnEntryHash, returnSection: returnEntryHash ? history.state?.entryFromSection : undefined,
        returnSearchHash: fromReading ?? source?.href ?? fromIndex?.address ?? lastSearchHash,
        returnIndexTitle: fromReading ? t("并读", "side-by-side reading")
          : sourceTitle ?? (fromIndex?.route.kind === "mod-changes" ? t("改动目录", "Changes")
            : fromIndex && fromIndex.route.kind !== "search" ? routeTitle(fromIndex.route) : undefined),
        readQuestPosition: () => history.state?.p10Quest ?? null,
        writeQuestPosition: (position: QuestPosition) => {
          if (location.hash === entryUrl && JSON.stringify(history.state?.p10Quest) !== JSON.stringify(position)) {
            history.replaceState({ ...history.state, p10Quest: position }, "", location.href);
          }
        },
        updateQuestAnchor: (anchor, enemy) => {
          const current = resolveRoute(location.hash).route;
          if (current.kind === "entry" && currentDetail?.dataset === dataset && api.datasetId === dataset
            && current.entityId === currentDetail.detail.entry.entity_id && renderedKey === routeKey()) {
            recordVisitSection(dataset, currentDetail.detail, anchor);
          }
          const query = new URLSearchParams(current.kind === "entry" ? current.query : route.query);
          setEntryAnchor(query, anchor);
          if (enemy) for (const [key, value] of Object.entries(enemy)) query.set(key, value);
          entryUrl = `#/entry/${encodeURIComponent(route.entityId)}?${query.toString()}`;
          if (anchor === "guide-excerpt" && location.hash !== entryUrl) return push(entryUrl, true);
          history.replaceState(history.state, "", `${location.pathname}${location.search}${entryUrl}`);
          renderedKey = routeKey();
        },
        openQuestEntry: (hash) => {
          history.pushState({ ...navigationState(), p10QuestOrigin: entryUrl }, "", `${location.pathname}${location.search}${hash}`);
          render(top);
        },
        returnToQuest: history.state?.p10QuestOrigin ? () => history.back() : undefined,
        returnToSearch: () => {
          if (fromReading) return history.back();
          if (origin) {
            if (history.state?.acquisitionOrigin?.hash === origin.hash) history.back();
            else navigateFromIndex(origin.hash);
            return;
          }
          if (source) return returnToSource();
          const steps = history.state?.homeSteps;
          if (!returnEntryHash && fromIndex?.route.kind === "home" && Number.isSafeInteger(steps) && steps > 1 && steps < history.length) {
            history.go(-steps);
            return;
          }
          if (returnEntryHash || fromIndex) {
            history.back();
            return;
          }
          history.pushState({ p10Navigation: ++navigationId, p10Search: lastSearchPosition }, "", restoreAddress(ids, searchOrigin()));
          render();
        },
      };
      // A same-turn switch can cancel the read before it reaches the old dataset.
      const read = Promise.resolve().then(async () => {
        if (initialDetail || opening.signal.aborted || api.datasetId !== dataset || location.hash !== entryUrl) return;
        try {
          options.initialDetail = await api.entryDetail<EntryDetailResponse>(route.entityId, request, opening.signal);
        } catch (error) {
          options.initialError = error;
        }
      });
      // A repeated dynamic import can yield a loading frame even when both translations are in hand.
      const close = mountRoute(content, Promise.all([entryPage ?? import("./entry-detail/page"), read]), ([page]) => {
        entryPage = page;
        return page.mountEntryDetailPage(content, options);
      }, createStatePanel(entryLoading()), options);
      disposePage = () => { opening.abort(); intent.abort(); close(); };
    } else if (guide && ((route.kind === "compare" && !canCompare) || route.kind === "dataset-comparisons")) {
      content.append(createStatePanel({
        kind: "restricted", title: t("玩法摘录不支持对比", "Comparisons unavailable for guide excerpts"),
        message: guideScope(),
        action: { label: t("浏览玩法摘录", "Browse guide excerpts"), href: "#/search" },
      }));
    } else if (route.kind === "dataset-comparisons") {
      disposePage = mountRoute(content, Promise.all([import("./dataset-comparison/page"), datasetRegistry]), ([page, registry]) => {
        const controller = new AbortController();
        page.mountDatasetComparison(content, {
          api, dataset, entityId: route.entityId, query: route.query, datasets: registry?.datasets,
          signal: controller.signal,
        });
        return () => controller.abort();
      }, createStatePanel({ kind: "loading", title: t("正在读取对照资料", "Loading comparison") }));
    } else if (route.kind === "feedback") {
      const search = route.query.get("search");
      const reference = search?.startsWith("#/search?") && search.length < 1400
        ? new URL(datasetHref(dataset, searchHash(parseSearchState(resolveRoute(search).route.query))), location.href).href
        : undefined;
      disposePage = mountFeedbackPage(content, api, reference, diagnosticsRequest);
    } else if (route.kind === "saved") {
      const original = localOriginal().catch(() => undefined);
      const disposeSaved = renderSavedPage(content, library, dataset, mayCompare(activeChoice) ? compareEntry : undefined, api, {
        replace,
        onSwitchDataset: id => switchDatasets([id]),
        selected: ids,
        workshopBuild: original.then(source => source?.build),
        openLoadout: route.query.get("loadout") === "1",
        tryOn: route.query.getAll("try").length === 1 && route.query.getAll("edition").length === 1
          ? { id: route.query.get("try")!, build: route.query.get("edition")!,
              mode: route.query.get("mode") === "pvp" ? "pvp" : "pve" } : undefined,
        localTools: dataset === "eldenring" && localHost ? (host, signal) => {
          void original.then(source => {
            if (signal.aborted || !source) return;
            const { book, build } = source;
            void import("./saved-workshops").then(page =>
              page.mountSavedWorkshops(host, api, book, build, signal)).catch(() => undefined);
            void import("./topics/collection-journal").then(page =>
              page.mountCollectionJournal(host, api, book, build, signal)).catch(() => undefined);
          }).catch(() => undefined);
        } : undefined,
        compareForDataset: owner => mayCompare(datasetChoices.find(choice => choice.id === owner)) ? compareFor(owner) : undefined,
        entryHref: multiple ? entryHref : undefined,
        datasets: datasetRegistry.then(registry => registry?.datasets ?? null),
      });
      const materials = content.querySelector<HTMLElement>(".crafting-list-host");
      const canCraft = ids.some(validGuideId) || localHost && dataset === "eldenring";
      if (materials) materials.hidden = !canCraft || route.query.get("section") !== "crafting";
      const closeList = materials && canCraft
        ? mountRoute(materials, Promise.all([import("./crafting-list"), original]),
          ([page, source]) => page.mountCraftingList(materials, api, ids, datasetChoices,
            source?.crafting && source.book.capabilities?.entry_links === true ? source.build : undefined))
        : undefined;
      disposePage = () => {
        closeList?.();
        disposeSaved();
      };
    } else if (route.kind === "compare") {
      if (comparisonHeight) {
        // The registry and both confirmed columns remount in microtasks before paint.
        shell.style.minHeight = comparisonHeight + "px";
        requestAnimationFrame(() => { shell.style.minHeight = ""; });
      }
      const explicit = [...route.query.keys()].some(key => /^(?:id$|[lr](?:_|$))/.test(key));
      const effectiveSlots = explicit ? parseCompareSlots(route.query, dataset) : compareSelections;
      const syncSlots = (slots: Slots): void => {
        compareSelections = slots;
        refreshComparison();
      };
      disposePage = mountRoute(content, comparePage ? Promise.resolve(comparePage) : import("./compare-registry"), page => {
        comparePage = page;
        return page.mountRegisteredComparison(content, api, registryRequest, {
          slots: effectiveSlots, translation: translated,
          onTranslate: capture => { comparisonReading = capture; },
          defaultDataset: dataset,
          selectedDatasets: ids,
          returnSearchHash: lastSearchHash, returnLink,
          onSlotsRead: syncSlots,
          onSlotsChange: (nextSlots, hash) => {
            syncSlots(nextSlots);
            replace(hash);
          },
        });
      });
    } else if (route.kind === "integrations") {
      content.append(createStatePanel({
        kind: "loading",
        title: t("正在检查问答服务", "Checking Q&A service"),
      }));
    } else {
      content.append(createStatePanel(notFoundState(route)));
    }
    main.append(content);

    const footer = element("footer", "site-footer");
    footer.setAttribute("aria-label", t("站点页脚", "Site footer"));
    if (creator) {
      const footerCredit = element("a", "mod-credit site-footer__credit", `${datasetReferenceLabel(dataset)} · ${t("作者 ", "By ")}${creator.name} ↗`);
      footerCredit.href = creator.url;
      footerCredit.target = "_blank";
      footerCredit.rel = "noopener noreferrer";
      footerCredit.title = t("Mod 原作者", "Mod creator") + " · " + creator.name;
      footer.append(footerCredit, element("span", "site-footer__sep", " · "));
    }
    const beianLink = element("a", "site-footer__beian", "皖ICP备2026039197号-2");
    beianLink.href = "https://beian.miit.gov.cn/";
    beianLink.target = "_blank";
    beianLink.rel = "noopener noreferrer";
    footer.append(beianLink);

    shell.append(header, main, footer);
    root.replaceChildren(shell);

    void cachedRequest(healthCache, dataset, () => api.health(lifecycle.signal)).then(
      (health) => {
        if (disposed || !service.isConnected) return;
        service.textContent = serviceLabel(health);
        service.dataset.status = health.status;
        if (health.status === "ready") aboutBody.append(service);
      },
      () => {
        if (disposed || !service.isConnected) return;
        service.textContent = t("资料库暂不可用", "Unavailable");
        service.dataset.status = "error";
      },
    );
  };

  function switchDatasets(ids: string[]): boolean | void {
    disposeSwitch?.();
    disposeSwitch = undefined;
    if (!ids.length) return;
    const route = resolveRoute(location.hash).route;
    const context = datasetContext(new URLSearchParams(location.search), datasetChoices);
    const origin = route.kind === "entry" ? context.owner : undefined;
    const next = origin && ids.includes(origin) ? origin : ids[0]!;
    const target = datasetChoices.find(choice => choice.id === next);
    if (context.owner === next && context.selection === ids.join(",")) return;
    if (route.kind === "entry" && origin && next !== origin) {
      const host = root.querySelector<HTMLElement>(".dataset-control");
      if (!host) return false;
      const source = routeKey();
      disposeSwitch = beginEntrySwitch({
        api, host, ids, choices: datasetChoices,
        ...(currentDetail?.dataset === origin && entryOwner(route, history.state, origin) === origin ? currentDetail : {}),
        reload: () => switchDatasets(ids),
        commit(target, detail) {
          if (source !== routeKey()) return;
          discardReadingReturn(api);
          reading?.save(undefined, host.querySelector<HTMLElement>(".dataset-picker__trigger") ?? undefined);
          rememberDatasets(ids);
          const hash = detail ? entryHash(detail.entry.entity_id) : "#/search";
          history.pushState({
            p10Navigation: ++navigationId, librarySource: captureLibrarySource(location, history),
            ...(detail ? { p10EntryDataset: target.id } : {}),
          }, "", selectionHref(target.id, ids, hash));
          render(startReading, detail ? { dataset: target.id, detail, config: "" } : undefined);
        },
      });
      return false;
    }
    discardReadingReturn(api);
    saveTopic?.();
    if (route.kind === "home") rememberHome(root);
    let hash = location.hash;
    let defaultDiff = false;
    let atlasSuspended: SuspendedFilters | undefined;
    if (route.kind === "dataset-comparisons" ||
        (route.kind === "compare" && ids.length === 1 && isGuideDataset(target) && !target?.mod_collection)) {
      hash = "#/search";
    } else if (route.kind === "entry") {
      reading?.save();
    } else if (route.kind === "boss-resistances" || route.kind === "mod-changes") {
      hash = libraryDirectory(target) === route.kind ? "#/" + route.kind : "#/home";
    } else if (route.kind === "mod-replacements") {
      if (!hasReplacementDirectory(datasetChoices, ids)) hash = "#/home";
    } else if (route.kind === "topic" && next !== context.owner) {
      hash = "#/home";
    } else if (route.kind === "map" && next !== context.owner) {
      hash = target?.available && target.capabilities?.map_routes ? "#/map" : "#/home";
    } else if (route.kind === "feedback") {
      hash = "#/feedback";
    } else if (route.kind === "search") {
      ({ hash, defaultDiff, atlasSuspended } = switchSearchScope(
        route.query, context, ids, datasetChoices, history.state, root,
      ));
    }
    const state = {
      p10Navigation: ++navigationId, atlasDefaultDiff: defaultDiff, ...(origin ? {
        librarySource: captureLibrarySource(location, history),
        p10EntryDataset: origin, reading: history.state?.reading, p10Quest: history.state?.p10Quest,
        skillLists: history.state?.skillLists, entryViews: history.state?.entryViews,
      } : {}),
      ...(atlasSuspended ? { atlasSuspended } : {}),
    };
    history.pushState(state, "", selectionHref(next, ids, hash));
    render(() => {
      if (route.kind === "search" || hash === "#/home" || route.kind === "home") top();
      root.querySelector<HTMLElement>(".dataset-picker__trigger")?.focus({ preventScroll: true });
    });
  }

  let datasetChoices: DatasetChoice[] = [];
  let registryLoaded = false;
  let awaitingGuide = false;
  let registryFailed = false;
  const readRegistry = () => Promise.resolve().then(() =>
    !disposed && typeof api.datasets === "function" ? api.datasets(lifecycle.signal) : null);
  let registryRequest = readRegistry();
  let datasetRegistry = observeRegistry(registryRequest);

  function refreshRegistry() {
    registryLoaded = registryFailed = false;
    registryRequest = registryRequest.catch(readRegistry);
    datasetRegistry = observeRegistry(registryRequest);
  }

  function mountPicker(host: HTMLElement, ids: string[], article?: string) {
    if (!registryFailed) {
      disposePicker = renderDatasetPicker(host, datasetChoices, ids, switchDatasets, article);
      return;
    }
    const reload = element("button", "dataset-label", t("重载库列表", "Retry libraries"));
    reload.type = "button";
    reload.title = t("暂时无法读取资料库列表", "Could not load the library list");
    reload.onclick = () => {
      if (!root.contains(host) || !registryFailed || renderedKey !== routeKey()) return;
      reading?.save();
      rememberHome(root);
      refreshRegistry();
      renderedKey = "";
      render();
    };
    host.replaceChildren(reload);
    disposePicker = () => reload.remove();
  }

  const restoreHistory = (event: Event) => {
    // A manual switch supersedes the language saved in earlier and later entries.
    if (localeChanged) syncLocaleAddress();
    if (event.type === "popstate") prepareReadingReturn(api);
    render();
  };
  window.addEventListener("hashchange", restoreHistory);
  window.addEventListener("popstate", restoreHistory);
  const skip = document.querySelector<HTMLAnchorElement>(".skip-link");
  const skipToContent = (event: Event): void => {
    event.preventDefault();
    const main = root.querySelector<HTMLElement>("#main-content");
    main?.focus();
    main?.scrollIntoView({ block: "start" });
  };
  skip?.addEventListener("click", skipToContent);
  const initial = new URLSearchParams(location.search);
  const bareHome = ["", "#", "#/"].includes(location.hash) && !initial.has("dataset") && !initial.has("datasets");
  const restoreHome = bareHome && selectedDatasets(initial, []).join(",") !== "eldenring";
  if (restoreHome) {
    root.replaceChildren(createStatePanel({
      kind: "loading", title: t("正在读取资料库", "Loading datasets"),
    }));
  } else render();
  function observeRegistry(request: ReturnType<typeof readRegistry>) {
    const registry = request.catch(() => {
      if (request === registryRequest) registryFailed = true;
      return null;
    });
    void registry.then(value => {
      if (!disposed && request === registryRequest) applyRegistry(value);
    }).catch(() => { /* Existing single-dataset servers remain usable. */ });
    return registry;
  }

  function applyRegistry(registry: Awaited<ReturnType<typeof readRegistry>>) {
    registryLoaded = true;
    datasetChoices = registry?.datasets ?? [];
    if (restoreHome && ["", "#", "#/"].includes(location.hash)) {
      const ids = datasetChoices.length || registryFailed ? selectedDatasets(initial, datasetChoices) : ["eldenring"];
      history.replaceState(history.state, "", selectionHref(ids[0]!, ids, "#/home"));
      render();
      return;
    }
    if (awaitingGuide) {
      updateHeader(() => {
        if (!awaitingGuide || disposed) return;
        renderedKey = "";
        render();
      });
      return;
    }
    const host = root.querySelector<HTMLElement>(".dataset-selector-host");
    updateHeader(() => {
      if (!host || !root.contains(host)) return;
      const context = datasetContext(new URLSearchParams(location.search), datasetChoices);
      disposePicker?.();
      const article = resolveRoute(location.hash).route.kind === "entry";
      mountPicker(host, context.ids, article ? context.owner : undefined);
      const heading = root.querySelector<HTMLElement>(".atlas-heading");
      if (heading) renderSearchHeading(heading, context.selected, !registryFailed);
    });
  }

  return () => {
    disposed = true;
    discardTrial(api);
    discardReadingReturn(api);
    draft = undefined;
    transitions.cancel();
    lifecycle.abort();
    settings.dispose();
    preferences.dispose();
    settingsListeners.clear();
    disposeRoute();
    window.removeEventListener("hashchange", restoreHistory);
    window.removeEventListener("popstate", restoreHistory);
    document.removeEventListener("keydown", onModalityKeyDown, true);
    document.removeEventListener("pointerdown", onModalityPointer, true);
    document.removeEventListener("mousedown", onModalityPointer, true);
    document.removeEventListener("touchstart", onModalityPointer, true);
    history.scrollRestoration = oldScrollRestoration;
    searchCache.clear();
    skip?.removeEventListener("click", skipToContent);
  };
}

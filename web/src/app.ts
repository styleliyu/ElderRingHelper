import { createApiClient, type ApiClient } from "./api/client";
import type { AnsweringSettingsResponse, DatasetCapabilities, DatasetChoice, DiagnosticsResponse, EntryDetailResponse, HealthResponse } from "./api/types";
import { createStatePanel, type ViewState } from "./components/state-panel";
import { viewStateFixtures } from "./fixtures/view-states";
import type { EntryDetailPageOptions } from "./entry-detail/page";
import { mountIntegrationsPage } from "./integrations/page";
import { applyRouteRedirect, datasetHref, entryHash, resolveRoute, selectionHref, type Route } from "./router";
import { changeSearchScope, datasetContext, entryOwner, followAtlasLink, readAcquisitionOrigin, restoreAddress, type SearchOrigin } from "./atlas-navigation";
import { beginEntrySwitch } from "./entry-switch";
import { panelHistory, rememberReading } from "./entry-reading";
import { parseDetailState } from "./entry-detail/state";
import { mountHome } from "./home/page";
import { topicTitle } from "./home/topics";
import { recordVisit } from "./home/reading";
import { modCreator, renderSearchHeading, themeButton } from "./atlas-header";
import { attachSuggestions } from "./search/suggestions";
import { entrySigil } from "./components/sigil";
import { mountSearchPage } from "./search/page";
import { mountMultiSearchPage } from "./search/multi";
import { SearchCache, type SearchPosition } from "./search/cache";
import { parseSearchState, searchHash } from "./search/state";
import { activeSuspension, restoreFilters, suspendFilters, suspensionNotice } from "./search/suspended-filters";
import type { QuestPosition } from "./entry-detail/quest-navigation";
import { mountRandomEntry } from "./components/random-entry";
import { BrowserPreferences } from "./settings/preferences";
import { mountFloatingSettings } from "./settings/floating";
import { mountFeedbackPage } from "./feedback/page";
import { renderSavedPage, SavedLibrary, savedToggle } from "./saved";
import { mountCraftingList } from "./crafting-list";
import { datasetShortName, guideQuery, guideScope, isGuideDataset, renderDatasetPicker, selectedDatasets } from "./datasets";
import { compareGroupForType, compareGroupLabel, isComparableType } from "./compare-fields";
import { compareHash, parseCompareSlots, type CompareSlot, type ComparisonEntry } from "./compare-state";
import { datasetFullName, datasetReferenceLabel, rememberDatasets } from "./dataset-selection";
import { detectInitialLocale, getLocale, isEn, setLocale, t, type Locale } from "./i18n";
import "./atlas.css";

interface AppDependencies {
  api?: ApiClient;
  location?: Location;
  history?: History;
}

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function routeTitle(route: Route): string {
  switch (route.kind) {
    case "home": return t("首页", "Home");
    case "topic": return topicTitle(route.topic);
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

function placeholderState(route: Route): ViewState {
  switch (route.kind) {
    case "home":
    case "topic":
    case "map":
      return { kind: "loading", title: t("正在读取目录", "Loading index"), message: "" };
    case "feedback":
      return { kind: "empty", title: t("反馈暂不可用", "Feedback Unavailable"), message: t("请稍后重试。", "Please try again later.") };
    case "search":
    case "integrations":
      return {
        kind: "empty",
        title: t("检索暂不可用", "Search Unavailable"),
        message: t("请稍后重试。", "Please try again later."),
      };
    case "entry":
      return {
        kind: "restricted",
        title: t("详情暂不可用", "Details Unavailable"),
        message: t("请返回检索，或稍后重试。", "Return to search or try again later."),
      };
    case "not-found":
      return {
        kind: "error",
        title: t("未知路由", "Unknown Route"),
        message: t("链接可能已过期，或页面尚未发布。", "This link may be outdated or unavailable."),
        action: { label: t("返回检索", "Back to Search"), href: "#/search" },
      };
    case "saved":
    case "compare":
    case "dataset-comparisons":
      return {
        kind: "empty",
        title: t("没有选中的词条", "No Entries Selected"),
        message: t("可从检索页选择词条。", "Select entries from the search page."),
        action: { label: t("返回检索", "Back to Search"), href: "#/search" },
      };
  }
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
  let reading: ReturnType<typeof rememberReading> | undefined;
  let currentDetail: EntryDetailResponse | undefined;
  let destination: { dataset: string; detail: EntryDetailResponse } | undefined;
  const disposeRoute = (): void => {
    disposeSwitch?.();
    disposeSwitch = undefined;
    reading?.dispose();
    reading = undefined;
    currentDetail = undefined;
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
  let compareSelections: ComparisonEntry[] = [];
  const settingsListeners = new Set<(state: AnsweringSettingsResponse) => void>();
  const settingsHost = element("div", "settings-host");
  const lifecycle = new AbortController();
  const diagnosticsCache = new Map<string, Promise<DiagnosticsResponse>>();
  const healthCache = new Map<string, Promise<HealthResponse>>();
  const switchLocale = (nextLocale: Locale): void => {
    reading?.save();
    setLocale(nextLocale, true);
    const query = new URLSearchParams(location.search);
    if (nextLocale === "en") query.set("lang", "en");
    else query.delete("lang");
    const suffix = query.size ? `?${query}` : "";
    history.replaceState(history.state, "", `${location.pathname}${suffix}${location.hash}`);
    settings.dispose();
    settingsHost.replaceChildren();
    settings = makeSettings();
    renderedKey = "";
    render();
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
    onLocaleChange: switchLocale,
  });
  let settings = makeSettings();
  const searchCache = new SearchCache();
  let lastSearchHash = "#/search";
  let lastSearchPosition: SearchPosition | null = null;
  let searchSelection = "";
  let searchOwner = "eldenring";
  const datasetSearchPositions = new Map<string, SearchOrigin>();
  const searchOrigin = (): SearchOrigin => ({
    selection: searchSelection, owner: searchOwner, hash: lastSearchHash, position: lastSearchPosition,
  });
  const navigationState = () => ({ p10Navigation: ++navigationId, atlasOrigin: searchOrigin() });
  let renderedKey = "";
  let navigationId = typeof history.state?.p10Navigation === "number" ? history.state.p10Navigation : 0;
  const oldScrollRestoration = history.scrollRestoration;
  history.scrollRestoration = "manual";
  const resumedHistory = (hash: string, state: Record<string, unknown>) => {
    const owner = new URLSearchParams(location.search).get("dataset") ?? "eldenring";
    const suspended = activeSuspension(history.state?.atlasSuspended, owner, hash);
    if (suspended) return { ...state, atlasSuspended: suspended };
    if (history.state?.atlasSuspended) {
      root.querySelector(".scope-paused")?.remove();
      const next = { ...state };
      delete next.atlasSuspended;
      return next;
    }
    return state;
  };
  const push = (hash: string): void => {
    const pageState = hash.startsWith("#/entry/") ? history.state : undefined;
    history.pushState(resumedHistory(hash, { ...pageState, ...navigationState() }), "", `${location.pathname}${location.search}${hash}`);
    renderedKey = `${getLocale()}|${location.search}|${hash}|${navigationId}`;
    if (hash.startsWith("#/search")) {
      lastSearchHash = hash;
      lastSearchPosition = null;
    }
  };
  const replace = (hash: string): void => {
    history.replaceState(resumedHistory(hash, history.state), "", `${location.pathname}${location.search}${hash}`);
    renderedKey = `${getLocale()}|${location.search}|${hash}|${history.state?.p10Navigation ?? ""}`;
    if (hash.startsWith("#/search")) lastSearchHash = hash;
  };

  function mountRoute<T>(host: HTMLElement, page: Promise<T>, mount: (module: T) => () => void): () => void {
    const address = location.href;
    host.replaceChildren(createStatePanel({
      kind: "loading", title: t("正在加载页面", "Loading page"),
      message: t("首次打开可能需要几秒钟。", "The first visit may take a few seconds."),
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
      const reload = element("button", "button button--quiet", t("刷新页面", "Refresh page"));
      reload.type = "button";
      reload.onclick = () => { if (!cancelled) location.reload(); };
      panel.querySelector("div")?.append(reload);
      host.replaceChildren(panel);
    });
    return () => { cancelled = true; unmount?.(); };
  }

  const render = (): void => {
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
          title: t("数据集不可用", "Dataset Unavailable"),
          message: t("链接里的资料库不可用，请重新选择。", "Choose another library to open this link."),
          action: { label: t("返回原版资料", "Return to Base Game"), href: `${location.pathname}#/search` },
        }));
        return;
      }
      searchCache.clear();
      diagnosticsCache.clear();
      healthCache.clear();
      settings = makeSettings();
    }
    const key = `${getLocale()}|${location.search}|${location.hash}|${history.state?.p10Navigation ?? ""}`;
    if (key === renderedKey) return;
    renderedKey = key;
    settings.close(false);
    disposeRoute();
    uiAnsweringEnabled = false;
    const resolution = resolveRoute(location.hash);
    applyRouteRedirect(resolution, location, history);
    const route = resolution.route;
    const origin = history.state?.atlasOrigin as SearchOrigin | undefined;
    if (route.kind !== "search" && origin?.selection === selection && ids.includes(origin.owner)
        && /^#\/search(?:\?|$)/.test(origin.hash)) {
      lastSearchHash = origin.hash;
      lastSearchPosition = origin.position;
      searchOwner = origin.owner;
    }
    awaitingGuide = (multiple || dataset.endsWith("-guide") || route.kind === "integrations"
      || route.kind === "home" || route.kind === "map" || route.kind === "topic") && !registryLoaded;
    if (awaitingGuide) {
      root.replaceChildren(createStatePanel({
        kind: "loading", title: t("正在读取资料库", "Loading dataset"),
        message: t("正在确认收录范围。", "Checking coverage."),
      }));
      return;
    }
    const activeChoice = datasetChoices.find(choice => choice.id === dataset);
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
    root.replaceChildren();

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
    let menuCompareLink: HTMLAnchorElement | null = null;
    const refreshComparison = (): void => {
      const href = compareHash(compareSelections, dataset);
      comparison.hidden = false;
      comparison.href = href;
      comparison.textContent = compareSelections.length
        ? `${t("对比", "Compare")} ${compareSelections.length}/2`
        : t("对比", "Compare");
      comparison.prepend(entrySigil("compare"));
      if (menuCompareLink) menuCompareLink.href = href;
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
    const compareFor = (owner: string) => (id: string, label: string, entryType?: string): HTMLElement => {
      const control = element("span", "save-control");
      const button = element("button", "button button--quiet compare-toggle", t("对比", "Compare"));
      button.type = "button";
      button.setAttribute("aria-label", `${t("对比：", "Compare: ")}${label}`);
      const status = element("small"); status.setAttribute("role", "status");
      const isSelected = (): boolean =>
        compareSelections.some((item) => item.id === id && (item.dataset ?? dataset) === owner);
      const refresh = (): void => {
        const selected = isSelected();
        button.textContent = selected ? t("已选", "Selected") : t("对比", "Compare");
        button.setAttribute("aria-pressed", String(selected));
      };
      button.onclick = () => {
        if (isSelected()) {
          compareSelections = compareSelections.filter((item) => !(item.id === id && (item.dataset ?? dataset) === owner));
        } else {
          const existingGroup = compareSelections[0]?.type ? compareGroupForType(compareSelections[0].type) : null;
          const nextGroup = entryType ? compareGroupForType(entryType) : null;
          if (existingGroup && nextGroup && existingGroup !== nextGroup) {
            status.textContent = isEn()
              ? `Incompatible with selected ${compareGroupLabel(existingGroup)}; clear first`
              : `与已选「${compareGroupLabel(existingGroup)}」类型不同，请先取消`;
            return;
          }
          if (compareSelections.length < 2) {
            const active = resolveRoute(location.hash).route;
            const config = active.kind === "entry" && active.entityId === id && dataset === owner && entryType === "weapon"
              ? comparisonConfig(active.query) : {};
            compareSelections = [...compareSelections, { id, label, dataset: owner, type: entryType, ...config }];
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
    const menuCompare = element("a", "auxiliary-button", t("词条对比", "Compare Entries"));
    menuCompare.href = compareHash(compareSelections, dataset);
    menuCompareLink = menuCompare;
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
    tools.append(exploration, ...(canCompare ? [menuCompare] : []), feedback, settingsHost, aboutDisclosure, service);

    const closeHeaderMenu = (restoreFocus = false): void => {
      if (!menu.open) return;
      menu.open = false;
      if (restoreFocus) menuSummary.focus({ preventScroll: true });
    };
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
    menuCompare.addEventListener("click", () => closeHeaderMenu(false));
    feedback.addEventListener("click", () => closeHeaderMenu(false));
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
    disposePicker = renderDatasetPicker(datasetHost, datasetChoices, ids, switchDatasets);
    shell.addEventListener("click", event => {
      followAtlasLink(event, location, history, searchOrigin(), () => ++navigationId, render);
    });
    const main = element("main", "main-content");
    main.id = "main-content";
    main.tabIndex = -1;
    if (route.kind === "search") {
      const heading = element("div");
      renderSearchHeading(heading, selected);
      main.append(heading);
    } else if (route.kind !== "entry" && route.kind !== "home" && route.kind !== "topic") {
      main.append(element("h1", "page-title", routeTitle(route)));
    }
    disposeRandom = mountRandomEntry(exploration, api, route.kind === "entry" ? route.entityId : undefined, (id) => {
      history.pushState({ ...navigationState(), p10EntryDataset: dataset }, "", entryHref(dataset, id));
      render(); root.querySelector<HTMLElement>("#main-content")?.focus();
    });
    const content = element("section", "content-panel");
    content.setAttribute("aria-label", t("页面内容", "Page content"));
    const freshDiagnostics = !diagnosticsCache.has(dataset);
    const diagnosticsRequest = cachedRequest(diagnosticsCache, dataset, () => api.diagnostics(lifecycle.signal));
    const supports = (capability: keyof DatasetCapabilities) => datasetRegistry.then(registry =>
      registry?.datasets.some(choice => choice.id === dataset && choice.available
        && choice.capabilities?.[capability] === true
        && (!isGuideDataset(choice) || (capability !== "dataset_comparison"
          && Boolean(choice.mod_collection?.illustrated)))) ?? false);
    void supports("map_routes").then(enabled => {
      if (!enabled || disposed || root.firstElementChild !== shell) return;
      const original = dataset === "eldenring";
      const places = navLink("#/map", original ? t("地图", "Map") : t("获取", "Items"), route.kind === "map");
      places.classList.add("nav-places");
      nav.firstElementChild?.after(places);
      const compact = element("a", "auxiliary-button auxiliary-places",
        original ? t("地点与获取", "Find by location") : t("获取指引", "Acquisition guide"));
      compact.href = "#/map";
      compact.onclick = () => closeHeaderMenu();
      feedback.before(compact);
    });
    void diagnosticsRequest.then(diagnostics => {
      if (disposed || root.firstElementChild !== shell) return;
      uiAnsweringEnabled = diagnostics.answering?.ui_enabled !== false
        && (localHost || diagnostics.answering?.status !== "disabled");
      if (uiAnsweringEnabled) {
        const chat = navLink("#/integrations", t("问答", "Q&A"), route.kind === "integrations");
        if (multiple) chat.title = t("仅限 ", "Only for ") + ownerLabel;
        nav.insertBefore(chat, canCompare ? comparison : null);
      }
      if (route.kind === "integrations") {
        if (!uiAnsweringEnabled) {
          history.replaceState(null, "", `${location.pathname}${location.search}#/search`);
          render();
          return;
        }
        content.replaceChildren();
        disposePage = mountIntegrationsPage(content, {
          api, activeChoice, selected: ids, choices: datasetChoices,
          diagnostics: diagnosticsRequest,
          preferences,
          openSettings: () => settings.open("api"),
          subscribeSettings: (listener) => {
            settingsListeners.add(listener);
            return () => { settingsListeners.delete(listener); };
          },
        });
        if (route.query.get("settings") === "1") settings.open("api");
      }
      if (!exploration.isConnected || diagnostics.capabilities.random_entry !== false) return;
      const button = exploration.querySelector("button"); if (button) button.disabled = true;
      const status = exploration.querySelector('[role="status"]'); if (status) status.textContent = t("随机探索暂未启用。", "Random entry is not enabled.");
      if (route.kind === "entry") exploration.hidden = true;
    }, () => {
      if (disposed || root.firstElementChild !== shell || route.kind !== "integrations") return;
      content.replaceChildren(createStatePanel({
        kind: "error",
        title: t("暂时无法确认问答是否可用", "Could not check Q&A availability"),
        message: t("请检查服务连接后重试。", "Check your connection and try again."),
        action: { label: t("返回搜索", "Back to search"), href: "#/search" },
      }));
    });
    const navigateFromIndex = (hash: string, jump?: "region" | "world") => {
      const view = route.kind === "map" && hash.startsWith("#/map") ? history.state?.mapView : null;
      const carry = view ? { mapView: { key: "", cursors: [], build: view.build, world: view.world, jump } } : {};
      history.pushState({ ...navigationState(), ...carry }, "", `${location.pathname}${location.search}${hash}`);
      render();
      window.scrollTo?.({ top: 0, behavior: "instant" });
    };
    const openItem = (hash: string, acquisitionId: string, build: string) => {
      if (!content.isConnected || api.datasetId !== dataset || resolveRoute(hash).route.kind !== "entry") return;
      reading?.save();
      history.pushState({
        ...navigationState(), p10EntryDataset: dataset,
        acquisitionOrigin: { hash: location.hash, owner: dataset, acquisitionId, build },
      }, "", `${location.pathname}${location.search}${hash}`);
      render();
      window.scrollTo?.({ top: 0, behavior: "instant" });
    };
    if (route.kind === "home") {
      disposePage = mountHome(content, api, selected, ids, navigateFromIndex, { entryHref, resultActions });
    } else if (route.kind === "topic") {
      const caps = activeChoice?.capabilities;
      const readingOnly = route.topic === "collections" && caps?.reading_collections === true && caps.wiki_topics !== true;
      if (dataset === "eldenring" && api.datasetId === dataset && activeChoice?.available && (caps?.wiki_topics === true || readingOnly)) {
        disposePage = mountRoute(content, import("./topics/page"), page => page.mountTopic(content, {
          api, topic: route.topic, query: route.query, openItem, readingOnly,
          from: history.state?.topicFrom,
          feedback: diagnosticsRequest.then(d => d.capabilities.entry_feedback === true, () => false),
          read: () => history.state?.topicView,
          write(view, hash) {
            if (!content.isConnected || resolveRoute(location.hash).route.kind !== "topic") return;
            history.replaceState({ ...history.state, topicView: view }, "", `${location.pathname}${location.search}${hash}`);
            renderedKey = `${getLocale()}|${location.search}|${hash}|${history.state?.p10Navigation ?? ""}`;
          },
        }));
      } else {
        content.append(createStatePanel({
          kind: "restricted", title: t("当前资料库没有这个专题", "This topic is unavailable in this library"),
          message: t("可从首页按分类浏览。", "Browse the categories on the home page."),
          action: { label: t("返回首页", "Back home"), href: "#/home" },
        }));
      }
    } else if (route.kind === "map") {
      if (activeChoice?.available && activeChoice.capabilities?.map_routes && api.datasetId === dataset) {
        disposePage = mountRoute(content, import("./map/page"), page => page.mountMap(content, {
          api, query: route.query, navigate: navigateFromIndex, openItem,
          markersAvailable: activeChoice.capabilities?.map_markers === true,
          read: () => history.state?.mapView,
          write(view) {
            if (content.isConnected && resolveRoute(location.hash).route.kind === "map") {
              history.replaceState({ ...history.state, mapView: view }, "", location.href);
            }
          },
        }));
      } else {
        content.append(createStatePanel({
          kind: "restricted", title: t("这个资料库暂未开放地点查询", "Location lookup is unavailable in this library"),
          message: t("可从首页按分类浏览词条。", "Browse entries by category from the home page."),
          action: { label: t("返回首页", "Back to home"), href: "#/home" },
        }));
      }
    } else if (route.kind === "search") {
      const query = !multiple && guide ? guideQuery(route.query, activeChoice) : route.query;
      if (query !== route.query) replace(searchHash(parseSearchState(query)));
      lastSearchHash = location.hash;
      searchOwner = dataset;
      lastSearchPosition = history.state?.p10Search ?? null;
      const resultsRoot = element("div");
      content.append(resultsRoot);
      const common = {
        api, query, navigate: push, replaceNavigate: replace,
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
      disposePage = multiple ? mountMultiSearchPage(resultsRoot, {
        ...common, choices: selected, resultActions, entryHref,
      }) : mountSearchPage(resultsRoot, {
        ...common, guide: Boolean(guide), cache: searchCache,
        catalogSummary: activeChoice?.catalog_summary ?? datasetRegistry.then(registry =>
          registry?.datasets.find(choice => choice.id === dataset)?.catalog_summary),
        initialDiagnostics: freshDiagnostics ? diagnosticsRequest : undefined,
        scopeCapability: activeChoice?.capabilities?.content_scope ?? null,
        topicsAvailable: supports("wiki_topics"),
        mapAvailable: supports("map_routes"),
        linksAvailable: Promise.all([supports("weapon_matrix"), supports("quest_rewards"), supports("quest_places")])
          .then(([weapon_matrix, quest_rewards, quest_places]) => ({ weapon_matrix, quest_rewards, quest_places })),
        visualAvailable: supports("visual_search"), iconAvailable: supports("icon_search"),
        resultActions: resultActions(dataset),
      });
      disposeSuggestions = attachSuggestions(resultsRoot, api, ids, () => datasetChoices);
      const suspended = !multiple && activeSuspension(history.state?.atlasSuspended, dataset, location.hash);
      if (suspended) {
        resultsRoot.querySelector(".search-primary")?.append(suspensionNotice(suspended, switchDatasets, () => {
          const next = { ...history.state };
          delete next.atlasSuspended;
          history.replaceState(next, "", location.href);
        }));
      }
      if (route.query.get("fixture") === "states") renderStateFixtures(content);
    } else if (route.kind === "entry" && entryOwner(route, history.state, dataset) !== dataset) {
      content.append(createStatePanel({
        kind: "empty",
        title: t("词条与资料库不匹配", "Entry and library do not match"),
        message: t("请在当前资料库中重新选择词条。", "Select an entry in this library."),
        action: { label: t("浏览当前资料库", "Browse this library"), href: "#/search" },
      }));
    } else if (route.kind === "entry") {
      let entryUrl = location.hash;
      const initialDetail = destination?.dataset === dataset && destination.detail.entry.entity_id === route.entityId
        ? destination.detail : undefined;
      destination = undefined;
      const origin = readAcquisitionOrigin(history.state?.acquisitionOrigin, dataset);
      const options: EntryDetailPageOptions = {
        api, initialDetail,
        onReady(detail) {
          currentDetail = detail;
          recordVisit(dataset, detail, route.query);
          reading?.dispose();
          reading = rememberReading(content, dataset, detail, history, location);
        },
        onConfiguration(detail, query) {
          recordVisit(dataset, detail, query);
          if (detail.entry.entity_type !== "weapon") return;
          compareSelections = compareSelections.map(slot => slot.id === detail.entry.entity_id && (slot.dataset ?? dataset) === dataset
            ? { ...slot, ...comparisonConfig(query) } : slot);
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
          if (next.kind === "entry" && next.entityId !== route.entityId) {
            history.pushState({ ...navigationState(), p10EntryDataset: dataset }, "", `${location.pathname}${location.search}${hash}`);
            render();
          } else { entryUrl = hash; push(hash); }
        },
        currentUrl: () => location.href,
        saveEntry,
        compareEntry: mayCompare(activeChoice) ? compareEntry : undefined,
        entryFeedbackEnabled: diagnosticsRequest.then(result => result.capabilities.entry_feedback === true, () => false),
        returnSearchHash: lastSearchHash,
        readQuestPosition: () => history.state?.p10Quest ?? null,
        writeQuestPosition: (position: QuestPosition) => {
          if (location.hash === entryUrl && JSON.stringify(history.state?.p10Quest) !== JSON.stringify(position)) {
            history.replaceState({ ...history.state, p10Quest: position }, "", location.href);
          }
        },
        updateQuestAnchor: (anchor) => {
          const current = resolveRoute(location.hash).route;
          const query = new URLSearchParams(current.kind === "entry" ? current.query : route.query);
          for (const key of ["record", "edition", "mention"]) query.delete(key);
          query.set("anchor", anchor);
          entryUrl = `#/entry/${encodeURIComponent(route.entityId)}?${query.toString()}`;
          history.replaceState(history.state, "", `${location.pathname}${location.search}${entryUrl}`);
          renderedKey = `${getLocale()}|${location.search}|${entryUrl}|${history.state?.p10Navigation ?? ""}`;
        },
        openQuestEntry: (hash) => {
          history.pushState({ ...navigationState(), p10QuestOrigin: entryUrl }, "", `${location.pathname}${location.search}${hash}`);
          render();
          window.scrollTo({ top: 0, behavior: "instant" });
        },
        returnToQuest: history.state?.p10QuestOrigin ? () => history.back() : undefined,
        returnToSearch: () => {
          if (origin) {
            if (history.state?.acquisitionOrigin?.hash === origin.hash) history.back();
            else navigateFromIndex(origin.hash);
            return;
          }
          history.pushState({ p10Navigation: ++navigationId, p10Search: lastSearchPosition }, "", restoreAddress(ids, searchOrigin()));
          render();
        },
      };
      disposePage = mountRoute(content, import("./entry-detail/page"), page => page.mountEntryDetailPage(content, options));
    } else if (guide && ((route.kind === "compare" && !canCompare) || route.kind === "dataset-comparisons")) {
      content.append(createStatePanel({
        kind: "restricted", title: t("玩法摘录不支持对比", "Comparisons unavailable for guide excerpts"),
        message: guideScope(),
        action: { label: t("浏览玩法摘录", "Browse guide excerpts"), href: "#/search" },
      }));
    } else if (route.kind === "dataset-comparisons") {
      const controller = new AbortController();
      disposePage = () => controller.abort();
      content.append(createStatePanel({
        kind: "loading", title: t("正在读取对照资料", "Loading comparison"),
        message: t("正在核对可用的资料库。", "Checking available datasets."),
      }));
      void Promise.all([import("./dataset-comparison/page"), datasetRegistry]).then(([page, registry]) => {
        if (controller.signal.aborted) return;
        page.mountDatasetComparison(content, {
          api, dataset, entityId: route.entityId, query: route.query, datasets: registry?.datasets,
          signal: controller.signal,
        });
      }).catch(() => {
        if (controller.signal.aborted) return;
        content.replaceChildren(createStatePanel({
          kind: "error", title: t("对照页加载失败", "Could not load the comparison page"),
          message: t("请刷新页面后重试。", "Refresh the page and try again."),
        }));
      });
    } else if (route.kind === "feedback") {
      const search = route.query.get("search");
      const reference = search?.startsWith("#/search?") && search.length < 1400
        ? new URL(datasetHref(dataset, searchHash(parseSearchState(resolveRoute(search).route.query))), location.href).href
        : undefined;
      disposePage = mountFeedbackPage(content, api, reference, diagnosticsRequest);
    } else if (route.kind === "saved") {
      const disposeSaved = renderSavedPage(content, library, dataset, mayCompare(activeChoice) ? compareEntry : undefined, api, {
        onSwitchDataset: id => switchDatasets([id]),
        selected: ids,
        compareForDataset: owner => mayCompare(datasetChoices.find(choice => choice.id === owner)) ? compareFor(owner) : undefined,
        entryHref: multiple ? entryHref : undefined,
        datasets: datasetRegistry.then(registry => registry?.datasets ?? null),
      });
      const materials = content.querySelector<HTMLElement>(".crafting-list-host");
      const closeList = materials ? mountCraftingList(materials, api, ids, datasetChoices) : undefined;
      disposePage = () => {
        closeList?.();
        disposeSaved?.();
      };
    } else if (route.kind === "compare") {
      const parsedSlots = parseCompareSlots(route.query, dataset);
      const effectiveSlots: [CompareSlot | null, CompareSlot | null] =
        parsedSlots[0] || parsedSlots[1]
          ? parsedSlots
          : [
            compareSelections[0]
              ? { ...compareSelections[0], dataset: compareSelections[0].dataset ?? dataset }
              : null,
            compareSelections[1]
              ? { ...compareSelections[1], dataset: compareSelections[1].dataset ?? dataset }
              : null,
          ];
      const syncSlots = (slots: [CompareSlot | null, CompareSlot | null]): void => {
        compareSelections = slots
          .filter((s): s is CompareSlot => Boolean(s))
          .map((s) => ({ ...s, label: s.label || t("已选词条", "Selected entry") }));
        refreshComparison();
      };
      disposePage = mountRoute(content, import("./compare-registry"), page =>
        page.mountRegisteredComparison(content, api, registryRequest, {
          slots: effectiveSlots,
          defaultDataset: dataset,
          selectedDatasets: ids,
          returnSearchHash: lastSearchHash,
          onSlotsRead: syncSlots,
          onSlotsChange: (nextSlots, hash) => {
            syncSlots(nextSlots);
            replace(hash);
          },
        }));
    } else if (route.kind === "integrations") {
      content.append(createStatePanel({
        kind: "loading",
        title: t("正在检查问答服务", "Checking Q&A service"),
        message: t("正在确认当前资料库是否支持问答。", "Checking Q&A availability for this dataset."),
      }));
    } else {
      content.append(createStatePanel(placeholderState(route)));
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
    root.append(shell);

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
      disposeSwitch = beginEntrySwitch({
        api, host, ids, choices: datasetChoices, detail: currentDetail, query: route.query,
        commit(target, detail) {
          reading?.save();
          rememberDatasets(ids);
          destination = detail ? { dataset: target.id, detail } : undefined;
          const hash = detail ? entryHash(detail.entry.entity_id) : "#/search";
          history.pushState({ p10Navigation: ++navigationId }, "", selectionHref(target.id, ids, hash));
          render();
          window.scrollTo?.({ top: 0, behavior: "instant" });
          root.querySelector<HTMLElement>("#main-content")?.focus({ preventScroll: true });
        },
      });
      return false;
    }
    let hash = location.hash;
    let defaultDiff = false;
    let atlasSuspended: ReturnType<typeof suspendFilters>;
    if (route.kind === "dataset-comparisons" ||
        (route.kind === "compare" && ids.length === 1 && isGuideDataset(target) && !target?.mod_collection)) {
      hash = "#/search";
    } else if (route.kind === "entry") {
      reading?.save();
    } else if (route.kind === "topic" && next !== context.owner) {
      hash = "#/home";
    } else if (route.kind === "map" && next !== context.owner) {
      hash = target?.available && target.capabilities?.map_routes ? "#/map" : "#/home";
    } else if (route.kind === "feedback") {
      hash = "#/feedback";
    } else if (route.kind === "search") {
      const held = !context.multiple ? activeSuspension(history.state?.atlasSuspended, context.owner, hash) : undefined;
      const params = restoreFilters(route.query, ids, held);
      ({ hash, defaultDiff } = changeSearchScope(params, ids, target, Boolean(history.state?.atlasDefaultDiff)));
      if (ids.length === 1) atlasSuspended = suspendFilters(route.query, context.ids, next, hash);
    }
    const state = {
      p10Navigation: ++navigationId, atlasDefaultDiff: defaultDiff, ...(origin ? {
        p10EntryDataset: origin, reading: history.state?.reading, p10Quest: history.state?.p10Quest,
        skillLists: history.state?.skillLists, entryViews: history.state?.entryViews,
      } : {}),
      ...(atlasSuspended ? { atlasSuspended } : {}),
    };
    history.pushState(state, "", selectionHref(next, ids, hash));
    render();
    if (route.kind === "search") window.scrollTo?.({ top: 0, behavior: "instant" });
    root.querySelector<HTMLElement>(".dataset-picker__trigger")?.focus({ preventScroll: true });
  }

  let datasetChoices: DatasetChoice[] = [];
  let registryLoaded = false;
  let awaitingGuide = false;
  const registryRequest = Promise.resolve().then(() =>
    !disposed && typeof api.datasets === "function" ? api.datasets(lifecycle.signal) : null);
  const datasetRegistry = registryRequest.catch(() => null);

  window.addEventListener("hashchange", render);
  window.addEventListener("popstate", render);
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
      message: t("正在恢复上次选择。", "Restoring your last selection."),
    }));
  } else render();
  void datasetRegistry.then((registry) => {
    if (disposed) return;
    registryLoaded = true;
    datasetChoices = registry?.datasets ?? [];
    if (restoreHome && ["", "#", "#/"].includes(location.hash)) {
      const ids = datasetChoices.length ? selectedDatasets(initial, datasetChoices) : ["eldenring"];
      history.replaceState(history.state, "", selectionHref(ids[0]!, ids, "#/home"));
      render();
      return;
    }
    if (awaitingGuide) {
      renderedKey = "";
      render();
      return;
    }
    const host = root.querySelector<HTMLElement>(".dataset-selector-host");
    const context = datasetContext(new URLSearchParams(location.search), datasetChoices);
    if (host) {
      disposePicker?.();
      disposePicker = renderDatasetPicker(host, datasetChoices, context.ids, switchDatasets);
    }
    const heading = root.querySelector<HTMLElement>(".atlas-heading");
    if (heading) renderSearchHeading(heading, context.selected);
  }).catch(() => { /* Existing single-dataset servers remain usable. */ });

  return () => {
    disposed = true;
    lifecycle.abort();
    settings.dispose();
    preferences.dispose();
    settingsListeners.clear();
    disposeRoute();
    window.removeEventListener("hashchange", render);
    window.removeEventListener("popstate", render);
    document.removeEventListener("keydown", onModalityKeyDown, true);
    document.removeEventListener("pointerdown", onModalityPointer, true);
    document.removeEventListener("mousedown", onModalityPointer, true);
    document.removeEventListener("touchstart", onModalityPointer, true);
    history.scrollRestoration = oldScrollRestoration;
    searchCache.clear();
    skip?.removeEventListener("click", skipToContent);
  };
}

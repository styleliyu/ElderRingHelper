import { createApiClient, type ApiClient } from "./api/client";
import type { AnsweringSettingsResponse, DatasetCapabilities, DatasetChoice, DiagnosticsResponse, HealthResponse } from "./api/types";
import { createStatePanel, type ViewState } from "./components/state-panel";
import { viewStateFixtures } from "./fixtures/view-states";
import { mountEntryDetailPage } from "./entry-detail/page";
import { mountIntegrationsPage } from "./integrations/page";
import { applyRouteRedirect, datasetHref, resolveRoute, type Route } from "./router";
import { mountSearchPage } from "./search/page";
import { SearchCache, type SearchPosition } from "./search/cache";
import { parseSearchState, searchHash } from "./search/state";
import type { QuestPosition } from "./entry-detail/quest-navigation";
import { mountRandomEntry } from "./components/random-entry";
import { BrowserPreferences } from "./settings/preferences";
import { mountFloatingSettings } from "./settings/floating";
import { mountFeedbackPage } from "./feedback/page";
import { renderSavedPage, SavedLibrary, savedToggle } from "./saved";
import { mountRegisteredComparison } from "./compare-registry";
import { guideQuery, guideScope, isGuideDataset, renderDatasetSelector } from "./datasets";
import {
  compareGroupForType,
  compareGroupLabel,
  compareHash,
  compareSlotsHash,
  isComparableType,
  parseCompareSlots,
  type CompareSlot,
  type ComparisonEntry,
} from "./compare";
import { datasetDisplayLabel, detectInitialLocale, getLocale, isEn, setLocale, t, type Locale } from "./i18n";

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
  const disposeRoute = (): void => {
    disposePage?.();
    disposeRandom?.();
    disposeHeaderMenu?.();
    disposePage = null;
    disposeRandom = null;
    disposeHeaderMenu = null;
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
  const datasetSearchPositions = new Map<string, { hash: string; position: SearchPosition | null }>();
  let renderedKey = "";
  let navigationId = typeof history.state?.p10Navigation === "number" ? history.state.p10Navigation : 0;
  const oldScrollRestoration = history.scrollRestoration;
  history.scrollRestoration = "manual";
  const push = (hash: string): void => {
    history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}${hash}`);
    renderedKey = `${location.search}|${hash}|${navigationId}`;
    if (hash.startsWith("#/search")) lastSearchHash = hash;
  };
  const replace = (hash: string): void => {
    history.replaceState(history.state, "", `${location.pathname}${location.search}${hash}`);
    renderedKey = `${getLocale()}|${location.search}|${hash}|${history.state?.p10Navigation ?? ""}`;
    if (hash.startsWith("#/search")) lastSearchHash = hash;
  };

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
      searchParams.delete("dataset");
      const normalizedSuffix = searchParams.size ? `?${searchParams.toString()}` : "";
      history.replaceState(history.state, "", `${location.pathname}${normalizedSuffix}${location.hash}`);
    }
    const dataset = searchParams.get("dataset") ?? "eldenring";
    if (typeof api.setDataset === "function" && api.datasetId !== dataset) {
      datasetSearchPositions.set(api.datasetId, { hash: lastSearchHash, position: lastSearchPosition });
      disposeRoute();
      settings.dispose(); settingsHost.replaceChildren();
      try { api.setDataset(dataset); } catch {
        renderedKey = "";
        settings = makeSettings();
        root.replaceChildren(createStatePanel({
          kind: "error",
          title: t("数据集不可用", "Dataset Unavailable"),
          message: t("链接中的数据集标识无效。", "The dataset identifier in this URL is invalid."),
          action: { label: t("返回原版资料", "Return to Base Game"), href: `${location.pathname}#/search` },
        }));
        return;
      }
      searchCache.clear();
      diagnosticsCache.clear();
      healthCache.clear();
      const savedSearch = datasetSearchPositions.get(dataset);
      lastSearchHash = savedSearch?.hash ?? "#/search"; lastSearchPosition = savedSearch?.position ?? null;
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
    awaitingGuide = dataset.endsWith("-guide") && !registryLoaded;
    if (awaitingGuide) {
      root.replaceChildren(createStatePanel({
        kind: "loading", title: t("正在读取资料库", "Loading dataset"),
        message: t("正在确认收录范围。", "Checking coverage."),
      }));
      return;
    }
    const activeChoice = datasetChoices.find(choice => choice.id === dataset);
    const guide = isGuideDataset(activeChoice) ? activeChoice : undefined;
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
    if (guide) shell.classList.add("app-shell--guide");
    if (route.kind === "search") shell.classList.add("app-shell--search");
    const header = element("header", "site-header");
    const brand = element("a", "brand");
    brand.href = "#/search";
    brand.setAttribute("aria-label", t("交界地手记首页", "Lands Between Compendium Home"));
    brand.append(element("span", "brand-mark"), element("span", undefined, t("交界地手记", "Lands Between")));

    const nav = element("nav", "site-nav");
    nav.setAttribute("aria-label", t("主导航", "Main navigation"));
    nav.append(
      navLink("#/search", t("搜索", "Search"), route.kind === "search"),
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
      if (menuCompareLink) menuCompareLink.href = href;
    };
    refreshComparison();
    if (!guide) nav.append(comparison);
    const compareEntry = (id: string, label: string, entryType?: string): HTMLElement => {
      const control = element("span", "save-control");
      const button = element("button", "button button--quiet compare-toggle", t("对比", "Compare"));
      button.type = "button";
      button.setAttribute("aria-label", `${t("对比：", "Compare: ")}${label}`);
      const status = element("small"); status.setAttribute("role", "status");
      const isSelected = (): boolean =>
        compareSelections.some((item) => item.id === id && (item.dataset ?? dataset) === dataset);
      const refresh = (): void => {
        const selected = isSelected();
        button.textContent = selected ? t("已选", "Selected") : t("对比", "Compare");
        button.setAttribute("aria-pressed", String(selected));
      };
      button.onclick = () => {
        if (isSelected()) {
          compareSelections = compareSelections.filter((item) => !(item.id === id && (item.dataset ?? dataset) === dataset));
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
            compareSelections = [...compareSelections, { id, label, dataset, type: entryType }];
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
    const saveEntry = (id: string, label: string, entryType: string): HTMLElement =>
      savedToggle(library, dataset, () => ({ kind: "entry", id, label, entryType }));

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
    const menuSummary = element("summary", "auxiliary-button", t("更多", "More"));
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
    const currentDsLabel = datasetDisplayLabel(dataset, activeChoice?.label, activeChoice?.label_en);
    aboutBody.append(
      element("p", undefined, isEn() ? `Active dataset: ${currentDsLabel}` : `当前资料库：${currentDsLabel}`),
      element(
        "p",
        "muted",
        guide ? guideScope() : t(
          "数据源自本地解包的游戏参数、官方文本与实证整理；仅展示可验证记录，不杜撰数值。",
          "Built from verified local game params, official text, and curated notes; missing values are never fabricated.",
        ),
      ),
    );
    aboutDisclosure.append(aboutBody);
    tools.append(exploration, ...(!guide ? [menuCompare] : []), feedback, settingsHost, aboutDisclosure, service);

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
    const creator = dataset === "the-hollow-throne"
      ? { name: "TransientMoon", url: "https://space.bilibili.com/17365442" }
      : dataset === "convergence"
        ? { name: "Convergence Team", url: "https://www.convergencemod.com/" }
        : null;
    controls.append(datasetControl, langToggle, menu);
    header.append(brand, nav, controls);
    renderDatasetSelector(datasetHost, datasetChoices, dataset, switchDataset);

    const main = element("main", "main-content");
    main.id = "main-content";
    main.tabIndex = -1;
    if (route.kind !== "entry") {
      const titleClass = route.kind === "search" ? "page-title page-title--search" : "page-title";
      if (route.kind === "search" && guide) {
        const scope = element("div", "guide-scope");
        scope.append(element("h1", "guide-scope__title", currentDsLabel), element("p", undefined, guideScope()));
        main.append(scope);
      } else if (route.kind === "search" && creator) {
        const headingRow = element("div", "page-heading-row");
        headingRow.append(element("h1", titleClass, routeTitle(route)));
        const credit = element("a", "mod-credit mod-credit--banner", t("Mod 作者：", "Mod by ") + creator.name + " ↗");
        credit.href = creator.url;
        credit.target = "_blank";
        credit.rel = "noopener noreferrer";
        credit.title = t("Mod 原作者", "Mod creator") + " · " + creator.name;
        credit.setAttribute("aria-label", credit.title);
        headingRow.append(credit);
        main.append(headingRow);
      } else {
        main.append(element("h1", titleClass, routeTitle(route)));
      }
    }
    disposeRandom = mountRandomEntry(exploration, api, route.kind === "entry" ? route.entityId : undefined, (id) => {
      history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/entry/${encodeURIComponent(id)}`);
      render(); root.querySelector<HTMLElement>("#main-content")?.focus();
    });
    const content = element("section", "content-panel");
    content.setAttribute("aria-label", t("页面内容", "Page content"));
    const freshDiagnostics = !diagnosticsCache.has(dataset);
    const diagnosticsRequest = cachedRequest(diagnosticsCache, dataset, () => api.diagnostics(lifecycle.signal));
    const supports = (capability: keyof DatasetCapabilities) => datasetRegistry.then(registry => !guide && (
      registry?.datasets.some(choice => choice.id === dataset && choice.available
        && choice.capabilities?.[capability] === true) ?? false));
    void diagnosticsRequest.then(diagnostics => {
      if (disposed || root.firstElementChild !== shell) return;
      uiAnsweringEnabled = diagnostics.answering?.ui_enabled !== false
        && (localHost || diagnostics.answering?.status !== "disabled");
      if (uiAnsweringEnabled) nav.insertBefore(navLink("#/integrations", t("问答", "Q&A"), route.kind === "integrations"), guide ? null : comparison);
      if (route.kind === "integrations") {
        if (!uiAnsweringEnabled) {
          history.replaceState(null, "", `${location.pathname}${location.search}#/search`);
          render();
          return;
        }
        content.replaceChildren();
        disposePage = mountIntegrationsPage(content, {
          api,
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
    if (route.kind === "search") {
      const query = guide ? guideQuery(route.query) : route.query;
      if (query !== route.query) replace(searchHash(parseSearchState(query)));
      lastSearchHash = location.hash;
      const resultsRoot = element("div");
      content.append(resultsRoot);
      disposePage = mountSearchPage(resultsRoot, {
        api,
        query,
        guide: Boolean(guide),
        navigate: push,
        replaceNavigate: replace,
        currentUrl: () => location.href,
        cache: searchCache,
        initialDiagnostics: freshDiagnostics ? diagnosticsRequest : undefined,
        library,
        scopeCapability: activeChoice?.capabilities?.content_scope ?? null,
        visualAvailable: supports("visual_search"),
        iconAvailable: supports("icon_search"),
        resultActions: (id, label, type) => {
          const actions = element("div", "record-actions");
          actions.append(saveEntry(id, label, type));
          if (!guide && isComparableType(type)) actions.append(compareEntry(id, label, type));
          return actions;
        },
        readPosition: () => history.state?.p10Search ?? null,
        writePosition: (position: SearchPosition) => {
          const current = resolveRoute(location.hash).route;
          if (current.kind === "search" && searchHash(parseSearchState(current.query)) === position.hash) {
            lastSearchPosition = position;
            history.replaceState({ ...history.state, p10Search: position }, "", location.href);
          }
        },
      });
      if (route.query.get("fixture") === "states") renderStateFixtures(content);
    } else if (route.kind === "entry" && history.state?.p10EntryDataset && history.state.p10EntryDataset !== dataset) {
      const panel = createStatePanel({
        kind: "empty",
        title: t("此数据集没有对应词条", "No Matching Entry in This Dataset"),
        message: t(
          "两套资料没有可靠的对应关系。你可以浏览当前数据集，或切回原数据集继续阅读。",
          "There is no verified cross-dataset match for this entry. Browse this dataset or switch back.",
        ),
        action: { label: t("浏览当前数据集", "Browse Current Dataset"), href: "#/search" },
      });
      const back = element("button", "button button--secondary", t("切回原数据集", "Switch Back")); back.type = "button";
      back.onclick = () => switchDataset(history.state.p10EntryDataset);
      panel.append(back); content.append(panel);
    } else if (route.kind === "entry") {
      let entryUrl = location.hash;
      disposePage = mountEntryDetailPage(content, {
        api,
        guide,
        comparisonAvailable: supports("dataset_comparison"),
        similarAvailable: supports("similar_icons"),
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
            history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}${hash}`);
            render();
          } else { entryUrl = hash; push(hash); }
        },
        currentUrl: () => location.href,
        saveEntry,
        compareEntry: guide ? undefined : compareEntry,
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
          query.set("anchor", anchor);
          entryUrl = `#/entry/${encodeURIComponent(route.entityId)}?${query.toString()}`;
          history.replaceState(history.state, "", `${location.pathname}${location.search}${entryUrl}`);
          renderedKey = `${location.search}|${entryUrl}|${history.state?.p10Navigation ?? ""}`;
        },
        openQuestEntry: (hash) => {
          history.pushState({ p10Navigation: ++navigationId, p10QuestOrigin: entryUrl }, "", `${location.pathname}${location.search}${hash}`);
          render();
          window.scrollTo({ top: 0, behavior: "instant" });
        },
        returnToQuest: history.state?.p10QuestOrigin ? () => history.back() : undefined,
        returnToSearch: () => {
          history.pushState({ p10Navigation: ++navigationId, p10Search: lastSearchPosition }, "", `${location.pathname}${location.search}${lastSearchHash}`);
          render();
        },
      });
    } else if (guide && (route.kind === "compare" || route.kind === "dataset-comparisons")) {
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
      disposePage = renderSavedPage(content, library, dataset, guide ? undefined : compareEntry, api, {
        onSwitchDataset: switchDataset,
        datasets: datasetRegistry.then(registry => registry?.datasets ?? null),
      });
    } else if (route.kind === "compare") {
      const parsedSlots = parseCompareSlots(route.query, dataset);
      const effectiveSlots: [CompareSlot | null, CompareSlot | null] =
        parsedSlots[0] || parsedSlots[1]
          ? parsedSlots
          : [
            compareSelections[0]
              ? { dataset: compareSelections[0].dataset ?? dataset, id: compareSelections[0].id, label: compareSelections[0].label, type: compareSelections[0].type }
              : null,
            compareSelections[1]
              ? { dataset: compareSelections[1].dataset ?? dataset, id: compareSelections[1].id, label: compareSelections[1].label, type: compareSelections[1].type }
              : null,
          ];
      disposePage = mountRegisteredComparison(content, api, registryRequest, {
        slots: effectiveSlots,
        defaultDataset: dataset,
        onSlotsChange: (nextSlots) => {
          compareSelections = nextSlots
            .filter((s): s is CompareSlot => Boolean(s))
            .map((s) => ({ id: s.id, label: s.label ?? s.id, dataset: s.dataset, type: s.type }));
          refreshComparison();
          replace(compareSlotsHash(nextSlots));
        },
      });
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
      const footerCredit = element("a", "mod-credit site-footer__credit", `${datasetDisplayLabel(dataset)} · ${t("作者 ", "By ")}${creator.name} ↗`);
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
      },
      () => {
        if (disposed || !service.isConnected) return;
        service.textContent = t("资料库暂不可用", "Unavailable");
        service.dataset.status = "error";
      },
    );
  };

  function switchDataset(value: string): void {
    const route = resolveRoute(location.hash).route;
    const query = new URLSearchParams(location.search);
    if (value === "eldenring") query.delete("dataset"); else query.set("dataset", value);
    const suffix = query.size ? `?${query}` : "";
    const origin = route.kind === "entry" ? history.state?.p10EntryDataset ?? api.datasetId ?? "eldenring" : undefined;
    let hash = location.hash;
    const targetChoice = datasetChoices.find((choice) => choice.id === value);
    if (route.kind === "dataset-comparisons" || (route.kind === "compare" && isGuideDataset(targetChoice))) {
      hash = "#/search";
    } else if (route.kind === "feedback") {
      hash = "#/feedback";
    } else if (route.kind === "search") {
      const params = new URLSearchParams(route.query);
      params.delete("offset");
      params.delete("cursor");
      const targetScopeCap = targetChoice?.capabilities?.content_scope;
      const targetSupportsScope = targetScopeCap ? targetScopeCap.supported : value === "eldenring";
      if (!targetSupportsScope) {
        params.delete("scope");
      }
      if (value === "eldenring" || isGuideDataset(targetChoice)) {
        params.delete("mod_diff");
      } else if (!params.get("q")?.trim() && !params.has("mod_diff")) {
        // Switching into a Mod browse view defaults to Added & Modified so base-game duplicates stay out of the way.
        params.set("mod_diff", "changed");
      }
      const nextQuery = params.toString();
      hash = nextQuery ? `#/search?${nextQuery}` : "#/search";
    }
    history.pushState({ p10Navigation: ++navigationId, ...(origin ? { p10EntryDataset: origin } : {}) }, "", `${location.pathname}${suffix}${hash}`);
    render();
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
  render();
  void datasetRegistry.then((registry) => {
    if (disposed) return;
    registryLoaded = true;
    datasetChoices = registry?.datasets ?? [];
    if (awaitingGuide) {
      renderedKey = "";
      render();
      return;
    }
    const host = root.querySelector<HTMLElement>(".dataset-selector-host");
    if (host) renderDatasetSelector(host, datasetChoices, api.datasetId ?? "eldenring", switchDataset);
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

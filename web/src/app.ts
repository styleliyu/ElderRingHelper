import { createApiClient, type ApiClient } from "./api/client";
import type { AnsweringSettingsResponse, DiagnosticsResponse, HealthResponse } from "./api/types";
import { createStatePanel, type ViewState } from "./components/state-panel";
import { viewStateFixtures } from "./fixtures/view-states";
import { mountEntryDetailPage } from "./entry-detail/page";
import { mountIntegrationsPage } from "./integrations/page";
import { applyRouteRedirect, resolveRoute, type Route } from "./router";
import { mountSearchPage } from "./search/page";
import { SearchCache, type SearchPosition } from "./search/cache";
import { parseSearchState, searchHash } from "./search/state";
import type { QuestPosition } from "./entry-detail/quest-navigation";
import { mountRandomEntry } from "./components/random-entry";
import { BrowserPreferences } from "./settings/preferences";
import { mountFloatingSettings } from "./settings/floating";
import { mountFeedbackPage } from "./feedback/page";
import { renderSavedPage, SavedLibrary, savedToggle } from "./saved";
import { compareHash, mountComparison, type ComparisonEntry } from "./compare";
import { datasetDisplayLabel, detectInitialLocale, getLocale, setLocale, t, type Locale } from "./i18n";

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
    case "compare": return t("武器对比", "Weapon Comparison");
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
  const localHost = isLoopbackHost(location.hostname);
  let uiAnsweringEnabled = localHost;
  const preferences = new BrowserPreferences();
  const library = new SavedLibrary();
  const selections = new Map<string, ComparisonEntry[]>();
  const settingsListeners = new Set<(state: AnsweringSettingsResponse) => void>();
  const settingsHost = element("div", "settings-host");
  const diagnosticsCache = new Map<string, Promise<DiagnosticsResponse>>();
  const healthCache = new Map<string, Promise<HealthResponse>>();
  const resolvedEntryFeedback = new Map<string, boolean>();
  const getCachedDiagnostics = (datasetKey: string): Promise<DiagnosticsResponse> => {
    const existing = diagnosticsCache.get(datasetKey);
    if (existing) return existing;
    const pending = api.diagnostics();
    diagnosticsCache.set(datasetKey, pending);
    void pending.then(
      (result) => { resolvedEntryFeedback.set(datasetKey, result.capabilities.entry_feedback === true); },
      () => { diagnosticsCache.delete(datasetKey); },
    );
    return pending;
  };
  const getCachedHealth = (datasetKey: string): Promise<HealthResponse> => {
    const existing = healthCache.get(datasetKey);
    if (existing) return existing;
    const pending = api.health();
    healthCache.set(datasetKey, pending);
    void pending.catch(() => { healthCache.delete(datasetKey); });
    return pending;
  };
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
    returnToChat: uiAnsweringEnabled
      ? () => {
        if (resolveRoute(location.hash).route.kind === "integrations") return;
        history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/integrations`);
        render();
      }
      : undefined,
    showApiTab: uiAnsweringEnabled,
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

  const render = (): void => {
    const searchParams = new URLSearchParams(location.search);
    const urlLang = searchParams.get("lang");
    if ((urlLang === "en" || urlLang === "zh") && urlLang !== getLocale()) {
      setLocale(urlLang, false);
      settings.dispose(); settingsHost.replaceChildren();
      settings = makeSettings();
    }
    const dataset = searchParams.get("dataset") ?? "eldenring";
    if (typeof api.setDataset === "function" && api.datasetId !== dataset) {
      datasetSearchPositions.set(api.datasetId, { hash: lastSearchHash, position: lastSearchPosition });
      disposePage?.(); disposeRandom?.();
      settings.dispose(); settingsHost.replaceChildren();
      try { api.setDataset(dataset); } catch {
        root.replaceChildren(createStatePanel({
          kind: "error",
          title: t("数据集不可用", "Dataset Unavailable"),
          message: t("链接中的数据集标识无效。", "The dataset identifier in this URL is invalid."),
          action: { label: t("返回原版资料", "Return to Base Game"), href: `${location.pathname}#/search` },
        }));
        return;
      }
      searchCache.clear();
      diagnosticsCache.delete(dataset);
      healthCache.delete(dataset);
      resolvedEntryFeedback.delete(dataset);
      const savedSearch = datasetSearchPositions.get(dataset);
      lastSearchHash = savedSearch?.hash ?? "#/search"; lastSearchPosition = savedSearch?.position ?? null;
      settings = makeSettings();
    }
    const key = `${getLocale()}|${uiAnsweringEnabled ? "qa" : "noqa"}|${location.search}|${location.hash}|${history.state?.p10Navigation ?? ""}`;
    if (key === renderedKey) return;
    renderedKey = key;
    settings.close(false);
    disposePage?.();
    disposeRandom?.();
    disposeRandom = null;
    disposePage = null;
    const resolution = resolveRoute(location.hash);
    if (!uiAnsweringEnabled && resolution.route.kind === "integrations") {
      history.replaceState(null, "", `${location.pathname}${location.search}#/search`);
      renderedKey = "";
      render();
      return;
    }
    applyRouteRedirect(resolution, location, history);
    const route = resolution.route;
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
      ...(uiAnsweringEnabled ? [navLink("#/integrations", t("问答", "Q&A"), route.kind === "integrations")] : []),
    );
    const comparison = navLink("#/compare", t("对比", "Compare"), route.kind === "compare");
    const refreshComparison = (): void => {
      const selected = selections.get(dataset) ?? [];
      comparison.hidden = !selected.length && route.kind !== "compare";
      comparison.href = compareHash(selected);
      comparison.textContent = selected.length ? `${t("对比", "Compare")} ${selected.length}/2` : t("对比", "Compare");
    };
    refreshComparison();
    nav.append(comparison);
    const compareEntry = (id: string, label: string): HTMLElement => {
      const control = element("span", "save-control");
      const button = element("button", "button button--quiet compare-toggle", t("对比", "Compare"));
      button.type = "button";
      button.setAttribute("aria-label", `${t("对比：", "Compare: ")}${label}`);
      const status = element("small"); status.setAttribute("role", "status");
      const refresh = (): void => {
        const selected = Boolean(selections.get(dataset)?.some(item => item.id === id));
        button.textContent = selected ? t("已选", "Selected") : t("对比", "Compare");
        button.setAttribute("aria-pressed", String(selected));
      };
      button.onclick = () => {
        const items = selections.get(dataset) ?? [];
        if (items.some(item => item.id === id)) selections.set(dataset, items.filter(item => item.id !== id));
        else if (items.length < 2) selections.set(dataset, [...items, { id, label }]);
        else { status.textContent = t("已选两件，请先取消一件", "2 weapons selected; remove one first"); return; }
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
    const tools = element("nav", "auxiliary-tools");
    tools.setAttribute("aria-label", t("辅助功能", "Tools"));
    menu.append(element("summary", "auxiliary-button", t("更多", "More")), tools);
    const exploration = element("div", "random-exploration");
    const feedback = element("a", "auxiliary-button", t("反馈", "Feedback")); feedback.href = "#/feedback";
    tools.append(exploration, feedback, settingsHost, service);
    const controls = element("div", "header-controls");
    const datasetControl = element("div", "dataset-control");
    datasetControl.append(datasetHost);
    const creator = dataset === "the-hollow-throne"
      ? { name: "TransientMoon", url: "https://space.bilibili.com/17365442" }
      : dataset === "convergence"
        ? { name: "Convergence Team", url: "https://www.convergencemod.com/" }
        : null;
    if (creator) {
      const credit = element("a", "mod-credit", t("作者 ", "By ") + creator.name + " ↗");
      credit.href = creator.url;
      credit.target = "_blank";
      credit.rel = "noopener noreferrer";
      credit.title = t("Mod 原作者", "Mod creator") + " · " + creator.name;
      credit.setAttribute("aria-label", credit.title);
      datasetControl.append(credit);
    }
    controls.append(datasetControl, langToggle, menu);
    header.append(brand, nav, controls);
    updateDatasetSelector(datasetHost);

    const main = element("main", "main-content");
    main.id = "main-content";
    main.tabIndex = -1;
    if (route.kind !== "entry") {
      const titleClass = route.kind === "search" ? "page-title page-title--search" : "page-title";
      main.append(element("h1", titleClass, routeTitle(route)));
    }
    disposeRandom = mountRandomEntry(exploration, api, route.kind === "entry" ? route.entityId : undefined, (id) => {
      history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/entry/${encodeURIComponent(id)}`);
      render(); root.querySelector<HTMLElement>("#main-content")?.focus();
    });
    void getCachedDiagnostics(dataset).then(diagnostics => {
      if (disposed) return;
      const serverAllowsUiAnswering = diagnostics.answering?.ui_enabled !== false
        && (localHost || diagnostics.answering?.status !== "disabled");
      if (serverAllowsUiAnswering !== uiAnsweringEnabled) {
        uiAnsweringEnabled = serverAllowsUiAnswering;
        settings.dispose();
        settingsHost.replaceChildren();
        settings = makeSettings();
        renderedKey = "";
        render();
        return;
      }
      if (!exploration.isConnected || diagnostics.capabilities.random_entry !== false) return;
      const button = exploration.querySelector("button"); if (button) button.disabled = true;
      const status = exploration.querySelector('[role="status"]'); if (status) status.textContent = t("随机探索暂未启用。", "Random entry is not enabled.");
      if (route.kind === "entry") exploration.hidden = true;
    }).catch(() => { /* A clicked random button reports connectivity errors. */ });

    const content = element("section", "content-panel");
    content.setAttribute("aria-label", t("页面内容", "Page content"));
    if (route.kind === "search") {
      lastSearchHash = location.hash;
      const resultsRoot = element("div");
      content.append(resultsRoot);
      disposePage = mountSearchPage(resultsRoot, {
        api,
        query: route.query,
        navigate: push,
        currentUrl: () => location.href,
        cache: searchCache,
        library,
        resultActions: (id, label, type) => {
          const actions = element("div", "record-actions");
          actions.append(saveEntry(id, label, type));
          if (type === "weapon") actions.append(compareEntry(id, label));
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
        entityId: route.entityId,
        query: route.query,
        navigate: (hash) => {
          const next = resolveRoute(hash).route;
          if (next.kind === "entry" && next.entityId !== route.entityId) {
            history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}${hash}`);
            render();
          } else { entryUrl = hash; push(hash); }
        },
        currentUrl: () => location.href,
        saveEntry,
        compareEntry,
        entryFeedbackEnabled: resolvedEntryFeedback.get(dataset),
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
    } else if (route.kind === "feedback") {
      const search = route.query.get("search");
      const reference = search?.startsWith("#/search?") && search.length < 1400
        ? new URL(`${location.pathname}${location.search}${search}`, location.href).href : undefined;
      disposePage = mountFeedbackPage(content, api, reference);
    } else if (route.kind === "saved") {
      renderSavedPage(content, library, dataset, compareEntry);
    } else if (route.kind === "compare") {
      disposePage = mountComparison(content, api, route.query.getAll("id"));
    } else if (route.kind === "integrations" && uiAnsweringEnabled) {
      disposePage = mountIntegrationsPage(content, {
        api,
        preferences,
        openSettings: () => settings.open("api"),
        subscribeSettings: (listener) => {
          settingsListeners.add(listener);
          return () => { settingsListeners.delete(listener); };
        },
      });
    } else {
      content.append(createStatePanel(placeholderState(route)));
    }
    main.append(content);

    const footer = element("footer", "site-footer");
    footer.setAttribute("aria-label", t("站点页脚", "Site footer"));
    const beianLink = element("a", "site-footer__beian", "皖ICP备2026039197号-2");
    beianLink.href = "https://beian.miit.gov.cn/";
    beianLink.target = "_blank";
    beianLink.rel = "noopener noreferrer";
    footer.append(beianLink);

    shell.append(header, main, footer);
    root.append(shell);
    if (uiAnsweringEnabled && route.kind === "integrations" && route.query.get("settings") === "1") settings.open("api");

    void getCachedHealth(dataset).then(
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
    let hash = route.kind === "compare" ? compareHash(selections.get(value) ?? []) : location.hash;
    if (route.kind === "search") {
      const params = new URLSearchParams(route.query);
      if (value === "eldenring") {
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

  let datasetChoices: { id: string; label: string; label_en?: string; available: boolean }[] = [];
  function updateDatasetSelector(host: HTMLElement): void {
    host.replaceChildren();
    const current = api.datasetId ?? "eldenring";
    const active = datasetChoices.find(choice => choice.id === current);
    if (datasetChoices.length < 2) {
      host.append(element("span", "dataset-label", datasetDisplayLabel(current, active?.label, active?.label_en)));
      return;
    }
    const label = element("label", "dataset-selector");
    const select = element("select");
    select.setAttribute("aria-label", t("选择资料集", "Select dataset"));
    if (!datasetChoices.some(choice => choice.id === api.datasetId)) {
      const unknown = element("option", undefined, `${t("不可用的数据集：", "Unavailable dataset: ")}${api.datasetId}`);
      unknown.value = api.datasetId; unknown.selected = true; unknown.disabled = true; select.append(unknown);
    }
    for (const choice of datasetChoices) {
      const option = element("option", undefined, datasetDisplayLabel(choice.id, choice.label, choice.label_en));
      option.value = choice.id; option.disabled = !choice.available;
      option.selected = choice.id === (api.datasetId ?? "eldenring");
      select.append(option);
    }
    select.addEventListener("change", () => switchDataset(select.value));
    label.append(select); host.append(label);
  }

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
  if (typeof api.datasets === "function") void api.datasets().then((registry) => {
    if (disposed) return;
    datasetChoices = registry.datasets;
    const host = root.querySelector<HTMLElement>(".dataset-selector-host");
    if (host) updateDatasetSelector(host);
  }).catch(() => { /* Existing single-dataset servers remain usable. */ });

  return () => {
    disposed = true;
    settings.dispose();
    preferences.dispose();
    settingsListeners.clear();
    disposeRandom?.();
    disposePage?.();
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

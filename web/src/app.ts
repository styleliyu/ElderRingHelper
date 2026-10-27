import { createApiClient, type ApiClient } from "./api/client";
import type { AnsweringSettingsResponse, HealthResponse } from "./api/types";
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

function routeTitle(route: Route): { eyebrow: string; title: string; lede: string } {
  switch (route.kind) {
    case "search":
      return {
        eyebrow: "寻找你的下一步",
        title: "在交界地，找到线索。",
        lede: "从名称、地点或你记得的用途开始，探索相关的装备与人物。",
      };
    case "entry":
      return {
        eyebrow: "交界地资料库",
        title: "词条资料",
        lede: "查看效果、数值、获取方式与可核查的依据。",
      };
    case "integrations":
      return {
        eyebrow: "EVIDENCE-FIRST CHAT",
        title: "和交界地资料库对话。",
        lede: "配置第三方 API 后，在这里直接提问；回答只依据本地检索到的可核查资料。",
      };
    case "not-found":
      return {
        eyebrow: "页面未找到",
        title: "这条路径还没有页面。",
        lede: `无法识别 ${route.path}。你可以返回检索入口继续。`,
      };
    case "feedback":
      return { eyebrow: "一起完善交界地手记", title: "反馈与建议", lede: "遇到网站问题、发现资料有误，或有想要的功能，都可以在这里告诉我们。" };
  }
}

function placeholderState(route: Route): ViewState {
  switch (route.kind) {
    case "feedback":
      return { kind: "empty", title: "反馈暂不可用", message: "请稍后重试。" };
    case "search":
      return {
        kind: "empty",
        title: "检索暂不可用",
        message: "请稍后重试。",
      };
    case "entry":
      return {
        kind: "restricted",
        title: "详情暂不可用",
        message: "请返回检索，或稍后重试。",
      };
    case "integrations":
      return {
        kind: "empty",
        title: "问答页面尚未启用",
        message: "配置第三方 API 后，这里会提供证据约束的聊天界面。",
      };
    case "not-found":
      return {
        kind: "error",
        title: "未知路由",
        message: "链接可能已过期，或页面尚未发布。",
        action: { label: "返回检索", href: "#/search" },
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
    element("h2", undefined, "基础状态矩阵"),
    element("p", "muted", "加载、空、错误和 profile 受限状态保持可区分。"),
  );
  const grid = element("div", "state-grid");
  for (const fixture of viewStateFixtures) grid.append(createStatePanel(fixture));
  container.append(heading, grid);
}

function serviceLabel(health: HealthResponse): string {
  return health.status === "ready" ? "资料库已就绪" : "资料库未就绪";
}

export function createApp(root: HTMLElement, dependencies: AppDependencies = {}): () => void {
  const location = dependencies.location ?? window.location;
  const history = dependencies.history ?? window.history;
  const api = dependencies.api ?? createApiClient();
  let disposed = false;
  let disposePage: (() => void) | null = null;
  let disposeRandom: (() => void) | null = null;
  const preferences = new BrowserPreferences();
  const settingsListeners = new Set<(state: AnsweringSettingsResponse) => void>();
  const settingsHost = element("div", "settings-host");
  const makeSettings = () => mountFloatingSettings(settingsHost, {
    api, preferences,
    background: () => root.querySelector<HTMLElement>(".app-shell"),
    onAnsweringChange: (state) => { for (const listener of settingsListeners) listener(state); },
    returnToChat: () => {
      if (resolveRoute(location.hash).route.kind === "integrations") return;
      history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/integrations`);
      render();
    },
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
    const dataset = new URLSearchParams(location.search).get("dataset") ?? "eldenring";
    if (typeof api.setDataset === "function" && api.datasetId !== dataset) {
      datasetSearchPositions.set(api.datasetId, { hash: lastSearchHash, position: lastSearchPosition });
      disposePage?.(); disposeRandom?.();
      settings.dispose(); settingsHost.replaceChildren(); settingsListeners.clear();
      try { api.setDataset(dataset); } catch {
        root.replaceChildren(createStatePanel({ kind: "error", title: "数据集不可用", message: "链接中的数据集标识无效。",
          action: { label: "返回原版资料", href: `${location.pathname}#/search` } }));
        return;
      }
      searchCache.clear();
      const savedSearch = datasetSearchPositions.get(dataset);
      lastSearchHash = savedSearch?.hash ?? "#/search"; lastSearchPosition = savedSearch?.position ?? null;
      settings = makeSettings();
    }
    const key = `${location.search}|${location.hash}|${history.state?.p10Navigation ?? ""}`;
    if (key === renderedKey) return;
    renderedKey = key;
    settings.close(false);
    disposePage?.();
    disposeRandom?.();
    disposeRandom = null;
    disposePage = null;
    const resolution = resolveRoute(location.hash);
    applyRouteRedirect(resolution, location, history);
    const route = resolution.route;
    const title = routeTitle(route);
    root.replaceChildren();

    const shell = element("div", "app-shell");
    if (route.kind === "search") shell.classList.add("app-shell--search");
    const header = element("header", "site-header");
    const brand = element("a", "brand");
    brand.href = "#/search";
    brand.setAttribute("aria-label", "Elden RAG 首页");
    brand.append(element("span", "brand-mark", "ER"), element("span", undefined, "交界地手记"));

    const nav = element("nav", "site-nav");
    nav.setAttribute("aria-label", "主导航");
    nav.append(
      navLink("#/search", "搜索", route.kind === "search"),
      navLink("#/integrations", "问答", route.kind === "integrations"),
    );

    const service = element("span", "service-chip", "检查服务…");
    service.dataset.status = "loading";
    header.append(brand, nav, service);
    const datasetHost = element("div", "dataset-selector-host");
    const tools = element("nav", "auxiliary-tools");
    tools.setAttribute("aria-label", "辅助功能");
    const datasetMenu = element("details", "dataset-menu");
    datasetMenu.append(element("summary", "auxiliary-button", "数据集"), datasetHost);
    const exploration = element("div", "random-exploration");
    const feedback = element("a", "auxiliary-button", "反馈"); feedback.href = "#/feedback";
    tools.append(datasetMenu, exploration, feedback, settingsHost);
    updateDatasetSelector(datasetHost);

    const main = element("main", "main-content");
    main.id = "main-content";
    main.tabIndex = -1;
    const hero = element("section", "hero");
    if (route.kind === "entry" || route.kind === "integrations") hero.classList.add("hero--compact");
    const heroTitle = route.kind === "entry"
      ? element("p", "hero-route-title", title.title)
      : element("h1", undefined, title.title);
    hero.append(
      element("p", "eyebrow", title.eyebrow),
      heroTitle,
      element("p", "lede", title.lede),
    );

    if (route.kind === "entry") {
      hero.replaceChildren(); hero.classList.add("hero--entry");
    }
    disposeRandom = mountRandomEntry(exploration, api, route.kind === "entry" ? route.entityId : undefined, (id) => {
      history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/entry/${encodeURIComponent(id)}`);
      render(); root.querySelector<HTMLElement>("#main-content")?.focus();
    });
    void api.diagnostics().then(diagnostics => {
      if (disposed || !exploration.isConnected || diagnostics.capabilities.random_entry !== false) return;
      const button = exploration.querySelector("button"); if (button) button.disabled = true;
      const status = exploration.querySelector('[role="status"]'); if (status) status.textContent = "随机探索暂未启用。";
      if (route.kind === "entry") exploration.hidden = true;
    }).catch(() => { /* A clicked random button reports connectivity errors. */ });

    const content = element("section", "content-panel");
    content.setAttribute("aria-label", "页面内容");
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
      const panel = createStatePanel({ kind: "empty", title: "此数据集没有对应词条",
        message: "两套资料没有可靠的对应关系。你可以浏览当前数据集，或切回原数据集继续阅读。",
        action: { label: "浏览当前数据集", href: "#/search" } });
      const back = element("button", "button button--secondary", "切回原数据集"); back.type = "button";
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
      disposePage = mountFeedbackPage(content, api);
    } else if (route.kind === "integrations") {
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
    main.append(hero, content);

    shell.append(header, main);
    root.append(shell, tools);
    if (route.kind === "integrations" && route.query.get("settings") === "1") settings.open("api");

    void api.health().then(
      (health) => {
        if (disposed || !service.isConnected) return;
        service.textContent = serviceLabel(health);
        service.dataset.status = health.status;
      },
      () => {
        if (disposed || !service.isConnected) return;
        service.textContent = "资料库暂不可用";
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
    history.pushState({ p10Navigation: ++navigationId, ...(origin ? { p10EntryDataset: origin } : {}) }, "", `${location.pathname}${suffix}${location.hash}`);
    render();
  }

  let datasetChoices: { id: string; label: string; available: boolean }[] = [];
  function updateDatasetSelector(host: HTMLElement): void {
    host.replaceChildren();
    if (datasetChoices.length < 2) return;
    const label = element("label", "dataset-selector", "游戏内容 ");
    const select = element("select");
    select.setAttribute("aria-label", "选择资料集");
    if (!datasetChoices.some(choice => choice.id === api.datasetId)) {
      const unknown = element("option", undefined, `不可用的数据集：${api.datasetId}`);
      unknown.value = api.datasetId; unknown.selected = true; unknown.disabled = true; select.append(unknown);
    }
    for (const choice of datasetChoices) {
      const option = element("option", undefined, choice.label);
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
    history.scrollRestoration = oldScrollRestoration;
    searchCache.clear();
    skip?.removeEventListener("click", skipToContent);
  };
}

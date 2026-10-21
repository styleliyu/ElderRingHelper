import { createApiClient, type ApiClient } from "./api/client";
import type { AnsweringSettingsResponse, HealthResponse } from "./api/types";
import { createStatePanel, type ViewState } from "./components/state-panel";
import { viewStateFixtures } from "./fixtures/view-states";
import { mountEntryDetailPage } from "./entry-detail/page";
import { mountCharactersPage } from "./characters/page";
import { mountIntegrationsPage } from "./integrations/page";
import { applyRouteRedirect, resolveRoute, type Route } from "./router";
import { mountSearchPage } from "./search/page";
import { mountCatalog } from "./search/catalog";
import { SearchCache, type SearchPosition } from "./search/cache";
import { parseSearchState, searchHash } from "./search/state";
import type { QuestPosition } from "./entry-detail/quest-navigation";
import { mountRandomEntry } from "./components/random-entry";
import { BrowserPreferences } from "./settings/preferences";
import { mountFloatingSettings } from "./settings/floating";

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
    case "characters":
      return {
        eyebrow: "交界地人物",
        title: "人物与关系星图。",
        lede: "浏览本体和 DLC 候选，沿已审核关系探索剧情线索。",
      };
    case "integrations":
      return {
        eyebrow: "EVIDENCE-FIRST CHAT",
        title: "和交界地资料库对话。",
        lede: "配置第三方 API 后，在这里直接提问；回答只依据本地检索到的可核查资料。",
      };
    case "not-found":
      return {
        eyebrow: "ROUTE NOT FOUND",
        title: "这条路径还没有页面。",
        lede: `无法识别 ${route.path}。你可以返回检索入口继续。`,
      };
  }
}

function placeholderState(route: Route): ViewState {
  switch (route.kind) {
    case "search":
      return {
        kind: "empty",
        title: "检索组件尚未接入",
        message: "路由、REST client 与状态边界已经就绪；这里不会伪造搜索结果。",
      };
    case "entry":
      return {
        kind: "restricted",
        title: "详情渲染器尚未启用",
        message: "当前仅验证入口与实体 ID 路由，详情数据不会在壳层被猜测补齐。",
      };
    case "characters":
      return {
        kind: "empty",
        title: "人物目录尚未接入",
        message: "当前无法显示关系资料。",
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
  const settings = mountFloatingSettings(settingsHost, {
    api, preferences,
    background: () => root.querySelector<HTMLElement>(".app-shell"),
    onAnsweringChange: (state) => { for (const listener of settingsListeners) listener(state); },
    returnToChat: () => {
      if (resolveRoute(location.hash).route.kind === "integrations") return;
      history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}#/integrations`);
      render();
    },
  });
  const searchCache = new SearchCache();
  let lastSearchHash = "#/search";
  let lastSearchPosition: SearchPosition | null = null;
  let renderedKey = "";
  let navigationId = typeof history.state?.p10Navigation === "number" ? history.state.p10Navigation : 0;
  const oldScrollRestoration = history.scrollRestoration;
  history.scrollRestoration = "manual";
  const push = (hash: string): void => {
    history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}${hash}`);
    renderedKey = `${hash}|${navigationId}`;
    if (hash.startsWith("#/search")) lastSearchHash = hash;
  };

  const render = (): void => {
    const key = `${location.hash}|${history.state?.p10Navigation ?? ""}`;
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
    const header = element("header", "site-header");
    const brand = element("a", "brand");
    brand.href = "#/search";
    brand.setAttribute("aria-label", "Elden RAG 首页");
    brand.append(element("span", "brand-mark", "ER"), element("span", undefined, "交界地手记"));

    const nav = element("nav", "site-nav");
    nav.setAttribute("aria-label", "主导航");
    nav.append(
      navLink("#/search", "搜索", route.kind === "search"),
      navLink("#/characters", "人物", route.kind === "characters"),
      navLink("#/integrations", "问答", route.kind === "integrations"),
    );

    const service = element("span", "service-chip", "检查服务…");
    service.dataset.status = "loading";
    header.append(brand, nav, service);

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
      hero.replaceChildren();
      hero.classList.add("hero--entry");
      const exploration = element("div", "random-exploration");
      disposeRandom = mountRandomEntry(exploration, api, route.entityId, (id) => {
        history.pushState({ p10Navigation: ++navigationId }, "",
          `${location.pathname}${location.search}#/entry/${encodeURIComponent(id)}`);
        render();
        root.querySelector<HTMLElement>("#main-content")?.focus();
      });
      hero.append(exploration);
      void api.diagnostics().then((diagnostics) => {
        if (disposed || !exploration.isConnected) return;
        if (diagnostics.capabilities.random_entry === false) {
          exploration.hidden = true;
          disposeRandom?.();
        }
      }).catch(() => { /* The button reports API errors when clicked. */ });
    }

    const content = element("section", "content-panel");
    content.setAttribute("aria-label", "页面内容");
    if (route.kind === "search") {
      lastSearchHash = location.hash;
      const tabs = element("nav", "explorer-controls");
      const catalogMode = route.query.get("view") === "catalog" || (!route.query.has("view") && !route.query.has("q"));
      tabs.append(navLink("#/search?view=catalog", "词条清单", catalogMode), navLink("#/search?view=search", "搜索", !catalogMode));
      const resultsRoot = element("div");
      content.append(tabs, resultsRoot);
      disposePage = catalogMode ? mountCatalog(resultsRoot, { api, query: route.query, navigate: (hash) => {
        history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}${hash}`);
        render();
      } }) : mountSearchPage(resultsRoot, {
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
    } else if (route.kind === "entry") {
      let entryUrl = location.hash;
      disposePage = mountEntryDetailPage(content, {
        api,
        entityId: route.entityId,
        query: route.query,
        navigate: (hash) => { entryUrl = hash; push(hash); },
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
          renderedKey = `${entryUrl}|${history.state?.p10Navigation ?? ""}`;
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
    } else if (route.kind === "characters") {
      disposePage = mountCharactersPage(content, {
        api,
        query: route.query,
        navigate: (hash) => {
          history.pushState({ p10Navigation: ++navigationId }, "", `${location.pathname}${location.search}${hash}`);
          render();
        },
      });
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

    const footer = element("footer", "site-footer");
    footer.append(
      element("span", undefined, "只读 · 本地优先"),
      element("span", undefined, "资料留在你的设备上"),
      element("a", "text-link", "旧版 Demo 仍可用"),
    );
    const legacyLink = footer.querySelector("a");
    if (legacyLink) legacyLink.setAttribute("href", "/");

    shell.append(header, main, footer);
    root.append(shell);
    root.append(settingsHost);
    if (route.kind === "integrations" && route.query.get("settings") === "1") settings.open("api");

    void api.health().then(
      (health) => {
        if (disposed || !service.isConnected) return;
        service.textContent = serviceLabel(health);
        service.dataset.status = health.status;
      },
      () => {
        if (disposed || !service.isConnected) return;
        service.textContent = "API 未连接";
        service.dataset.status = "error";
      },
    );
  };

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

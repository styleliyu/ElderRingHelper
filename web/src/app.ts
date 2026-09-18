import { createApiClient, type ApiClient } from "./api/client";
import type { HealthResponse } from "./api/types";
import { createStatePanel, type ViewState } from "./components/state-panel";
import { viewStateFixtures } from "./fixtures/view-states";
import { mountEntryDetailPage } from "./entry-detail/page";
import { mountIntegrationsPage } from "./integrations/page";
import { applyRouteRedirect, resolveRoute, type Route } from "./router";
import { mountSearchPage } from "./search/page";
import { mountSettingsPage } from "./settings/page";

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
        eyebrow: "EVIDENCE-FIRST SEARCH",
        title: "在交界地，找到可核查的答案。",
        lede: "按名称、地点、主题、关系和机械数值检索；每个结果都保留命中理由与安全的证据摘要。",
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
    case "settings":
      return {
        eyebrow: "LOCAL SETTINGS",
        title: "设置问答模型。",
        lede: "在本机配置 DeepSeek；密钥只在当前服务运行期间保存在内存中。",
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
    case "integrations":
      return {
        kind: "empty",
        title: "问答页面尚未启用",
        message: "配置第三方 API 后，这里会提供证据约束的聊天界面。",
      };
    case "settings":
      return {
        kind: "empty",
        title: "设置页面尚未启用",
        message: "问答模型设置只在本机 local-full 模式开放。",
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

  const render = (): void => {
    disposePage?.();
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
    brand.append(element("span", "brand-mark", "ER"), element("span", undefined, "Elden RAG"));

    const nav = element("nav", "site-nav");
    nav.setAttribute("aria-label", "主导航");
    nav.append(
      navLink("#/search", "检索", route.kind === "search"),
      navLink("#/integrations", "问答", route.kind === "integrations"),
      navLink("#/settings", "设置", route.kind === "settings"),
    );

    const service = element("span", "service-chip", "检查服务…");
    service.dataset.status = "loading";
    header.append(brand, nav, service);

    const main = element("main", "main-content");
    main.id = "main-content";
    main.tabIndex = -1;
    const hero = element("section", "hero");
    if (route.kind === "entry" || route.kind === "integrations" || route.kind === "settings") hero.classList.add("hero--compact");
    const heroTitle = route.kind === "entry"
      ? element("p", "hero-route-title", title.title)
      : element("h1", undefined, title.title);
    hero.append(
      element("p", "eyebrow", title.eyebrow),
      heroTitle,
      element("p", "lede", title.lede),
    );

    const content = element("section", "content-panel");
    content.setAttribute("aria-label", "页面内容");
    if (route.kind === "search") {
      disposePage = mountSearchPage(content, {
        api,
        query: route.query,
        navigate: (hash) => history.pushState(null, "", `${location.pathname}${location.search}${hash}`),
        currentUrl: () => location.href,
      });
      if (route.query.get("fixture") === "states") renderStateFixtures(content);
    } else if (route.kind === "entry") {
      disposePage = mountEntryDetailPage(content, {
        api,
        entityId: route.entityId,
        query: route.query,
        navigate: (hash) => history.pushState(null, "", `${location.pathname}${location.search}${hash}`),
        currentUrl: () => location.href,
      });
    } else if (route.kind === "integrations") {
      disposePage = mountIntegrationsPage(content, {
        api,
      });
    } else if (route.kind === "settings") {
      disposePage = mountSettingsPage(content, { api });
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
  render();

  return () => {
    disposed = true;
    disposePage?.();
    window.removeEventListener("hashchange", render);
  };
}

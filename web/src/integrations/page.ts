import { ApiClientError, type ApiClient } from "../api/client";
import type { DiagnosticsResponse, IntegrationCapabilities, ServiceProfile } from "../api/types";
import { createStatePanel } from "../components/state-panel";

interface IntegrationsPageOptions {
  api: ApiClient;
  currentUrl: () => string;
  clipboard?: Pick<Clipboard, "writeText"> | null;
}

interface CatalogItem {
  name: string;
  description: string;
}

export const MCP_TOOLS: readonly CatalogItem[] = [
  { name: "search_knowledge", description: "检索知识库并返回有界、带证据的结果。" },
  { name: "answer_question", description: "使用同一证据优先运行时回答问题。" },
  { name: "get_entry_detail", description: "读取一个词条的类型化详情。" },
  { name: "get_service_status", description: "读取服务就绪状态与构建标识。" },
  { name: "get_entry_graph", description: "读取最多二跳的审核关系子图。" },
  { name: "get_crafting_links", description: "读取物品与材料之间的双向制作关系。" },
] as const;

export const MCP_RESOURCES: readonly CatalogItem[] = [
  { name: "eldenring://entries/{entity_id}", description: "词条详情 JSON 资源模板。" },
  { name: "eldenring://schema/entry-detail", description: "词条详情 envelope 的 JSON Schema。" },
] as const;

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

function safeBaseUrl(currentUrl: string): string {
  try {
    return new URL("/", currentUrl).origin;
  } catch {
    return "http://127.0.0.1:8000";
  }
}

function profileLabel(profile: ServiceProfile | null | undefined): string {
  if (profile === "local-full") return "本地完整资料";
  if (profile === "public-demo") return "公开演示资料";
  return "未报告";
}

function availability(enabled: boolean, enabledText = "可用", disabledText = "已关闭"): HTMLSpanElement {
  const badge = element("span", "integration-status", enabled ? enabledText : disabledText);
  badge.dataset.available = String(enabled);
  return badge;
}

function selectCode(code: HTMLElement): void {
  const focusTarget = code.parentElement instanceof HTMLElement ? code.parentElement : code;
  focusTarget.focus();
  const selection = window.getSelection();
  if (!selection) return;
  const range = document.createRange();
  range.selectNodeContents(code);
  selection.removeAllRanges();
  selection.addRange(range);
}

function copyBlock(
  title: string,
  description: string,
  value: string,
  clipboard: Pick<Clipboard, "writeText"> | null | undefined,
  disabled = false,
): HTMLElement {
  const card = element("article", "integration-config");
  const heading = element("div", "integration-config__heading");
  const titleGroup = element("div");
  titleGroup.append(element("h3", undefined, title), element("p", "muted", description));
  const button = element("button", "button button--secondary", "复制");
  button.type = "button";
  button.disabled = disabled;
  heading.append(titleGroup, button);

  const pre = element("pre", "integration-code");
  pre.tabIndex = 0;
  const code = element("code", undefined, value);
  pre.append(code);
  const feedback = element("p", "copy-status");
  feedback.setAttribute("role", "status");
  feedback.setAttribute("aria-live", "polite");
  if (disabled) feedback.textContent = "当前服务已关闭这项接入。";

  button.addEventListener("click", async () => {
    try {
      if (!clipboard) throw new Error("clipboard unavailable");
      await clipboard.writeText(value);
      feedback.textContent = "已复制到剪贴板。";
    } catch {
      selectCode(code);
      feedback.textContent = "无法自动复制；已选中配置，请按 Ctrl+C 手动复制。";
    }
  });
  card.append(heading, pre, feedback);
  return card;
}

function statusCard(label: string, enabled: boolean, description: string): HTMLElement {
  const card = element("article", "integration-capability");
  const heading = element("div", "integration-capability__heading");
  heading.append(element("h3", undefined, label), availability(enabled));
  card.append(heading, element("p", "muted", description));
  return card;
}

function catalog(title: string, items: readonly CatalogItem[]): HTMLElement {
  const section = element("section", "integration-catalog");
  section.append(element("h2", undefined, title));
  const list = element("ul", "integration-catalog__list");
  for (const item of items) {
    const row = element("li");
    row.append(element("code", undefined, item.name), element("span", undefined, item.description));
    list.append(row);
  }
  section.append(list);
  return section;
}

function renderReady(
  target: HTMLElement,
  response: DiagnosticsResponse,
  baseUrl: string,
  clipboard: Pick<Clipboard, "writeText"> | null | undefined,
): void {
  const capabilities: IntegrationCapabilities = response.capabilities;
  const restBase = `${baseUrl}/v1`;
  const openapiUrl = `${baseUrl}/v1/openapi.json`;
  const docsUrl = `${baseUrl}/v1/docs`;
  const mcpUrl = `${baseUrl}/mcp`;
  const configName = response.profile === "public-demo" ? "public-demo" : "local-full";

  const summary = element("section", "integration-summary");
  const summaryHeading = element("div", "integration-summary__heading");
  const title = element("div");
  title.append(
    element("p", "eyebrow", "CURRENT SERVICE"),
    element("h2", undefined, response.status === "ready" ? "服务已就绪" : "索引尚未就绪"),
  );
  summaryHeading.append(title, availability(response.status === "ready", "索引就绪", "索引未就绪"));
  const facts = element("dl", "integration-facts");
  for (const [term, value] of [
    ["资料范围", profileLabel(response.profile)],
    ["当前构建", response.build_id ?? "尚无可用构建"],
    ["接口模式", "只读"],
  ]) {
    const item = element("div");
    item.append(element("dt", undefined, term), element("dd", undefined, value));
    facts.append(item);
  }
  const scopeNote = response.profile === "public-demo"
    ? "公开演示只读取发布清单中的资料，不会回退到本地数据。"
    : "本地完整资料留在当前设备；页面不会显示数据根或文件路径。";
  summary.append(summaryHeading, facts, element("p", "integration-safety", scopeNote));

  const capabilitiesSection = element("section", "integration-section");
  capabilitiesSection.append(element("h2", undefined, "当前能力"));
  const capabilityGrid = element("div", "integration-capability-grid");
  capabilityGrid.append(
    statusCard("REST", capabilities.rest, "浏览器与普通客户端使用同源只读接口。"),
    statusCard("MCP HTTP", capabilities.mcp_http, "Streamable HTTP 固定挂载在 /mcp。"),
    statusCard("MCP stdio", capabilities.mcp_stdio, "由本地 MCP 客户端启动独立只读进程。"),
    statusCard("类型化详情", capabilities.detail, "词条、关系与制作接口由独立开关控制。"),
  );
  capabilitiesSection.append(capabilityGrid);
  if (capabilities.ui_enabled && !capabilities.ui_available) {
    capabilitiesSection.append(element("p", "integration-warning", "新 UI 已启用，但当前服务没有可用的前端构建；REST 与 MCP 不受影响。"));
  }

  const configs = element("section", "integration-section");
  configs.append(element("h2", undefined, "复制接入配置"));
  const configGrid = element("div", "integration-config-grid");
  configGrid.append(
    copyBlock("REST 与 OpenAPI", `交互文档：${docsUrl}`, JSON.stringify({ baseUrl: restBase, openapi: openapiUrl }, null, 2), clipboard),
    copyBlock(
      "MCP Streamable HTTP",
      capabilities.mcp_http ? "适合连接已运行的本地服务。" : "当前服务已关闭 MCP HTTP。",
      JSON.stringify({ mcpServers: { "elden-rag": { type: "streamable-http", url: mcpUrl } } }, null, 2),
      clipboard,
      !capabilities.mcp_http,
    ),
    copyBlock(
      "MCP stdio",
      capabilities.mcp_stdio ? "相对命令不包含本机可执行文件或数据目录。" : "当前配置已关闭 MCP stdio。",
      JSON.stringify({ mcpServers: { "elden-rag": {
        command: "uv",
        args: ["run", "elden-rag", "mcp-stdio", "--config", `config/rag/${configName}.toml`],
      } } }, null, 2),
      clipboard,
      !capabilities.mcp_stdio,
    ),
  );
  configs.append(configGrid);

  const note = element("aside", "integration-safety");
  note.append(
    element("strong", undefined, "安全边界"),
    element("p", undefined, "本页只读取 REST 状态并复制配置，不执行 MCP、不请求或保存令牌，也不显示本地绝对路径、数据根或专有正文。"),
  );
  target.replaceChildren(summary, capabilitiesSection, configs, catalog("只读工具", MCP_TOOLS), catalog("只读资源", MCP_RESOURCES), note);
}

export function mountIntegrationsPage(container: HTMLElement, options: IntegrationsPageOptions): () => void {
  let disposed = false;
  const controller = new AbortController();
  const workspace = element("div", "integrations-page");
  workspace.setAttribute("aria-busy", "true");
  workspace.append(createStatePanel({ kind: "loading", title: "正在读取接入状态", message: "从安全诊断接口读取 profile、build 与能力开关。" }));
  container.append(workspace);

  const clipboard = options.clipboard === undefined ? navigator.clipboard : options.clipboard;
  void options.api.diagnostics(controller.signal).then(
    (response) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      renderReady(workspace, response, safeBaseUrl(options.currentUrl()), clipboard);
    },
    (error: unknown) => {
      if (disposed) return;
      workspace.setAttribute("aria-busy", "false");
      const message = error instanceof ApiClientError
        ? error.message
        : "无法读取服务状态；请确认本地 API 已启动。";
      workspace.replaceChildren(createStatePanel({ kind: "error", title: "接入状态不可用", message }));
    },
  );

  return () => {
    disposed = true;
    controller.abort();
  };
}

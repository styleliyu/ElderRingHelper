import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import type { DiagnosticsResponse } from "../api/types";
import { MCP_RESOURCES, MCP_TOOLS, mountIntegrationsPage } from "./page";

function response(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

function diagnostics(overrides: Partial<DiagnosticsResponse> = {}): DiagnosticsResponse {
  return {
    schema_version: "p3-answer-runtime-v1",
    build_id: "build-safe-2026",
    profile: "local-full",
    status: "ready",
    retrieval: { status: "ready" },
    answering: { status: "disabled" },
    capabilities: {
      rest: true,
      detail: true,
      ui_enabled: true,
      ui_available: true,
      mcp_enabled: true,
      mcp_http: true,
      mcp_stdio: true,
    },
    ...overrides,
  };
}

function apiFor(payload: DiagnosticsResponse): ApiClient {
  return new ApiClient({ fetcher: vi.fn<typeof fetch>().mockResolvedValue(response(payload)) });
}

describe("integrations page", () => {
  it("shows local-full status and contract-accurate REST/MCP entries", async () => {
    const container = document.createElement("section");
    document.body.append(container);
    const writeText = vi.fn().mockResolvedValue(undefined);
    const dispose = mountIntegrationsPage(container, {
      api: apiFor(diagnostics()),
      currentUrl: () => "http://127.0.0.1:8000/ui/#/integrations",
      clipboard: { writeText },
    });

    await vi.waitFor(() => expect(container.textContent).toContain("本地完整资料"));
    expect(container.textContent).toContain("build-safe-2026");
    expect(container.textContent).toContain("MCP Streamable HTTP");
    expect(container.textContent).toContain("MCP stdio");
    for (const tool of MCP_TOOLS) expect(container.textContent).toContain(tool.name);
    for (const resource of MCP_RESOURCES) expect(container.textContent).toContain(resource.name);
    expect(container.textContent).not.toMatch(/[A-Z]:[\\/]/);
    expect(container.textContent).not.toContain("ELDEN_RAG_DATA_ROOT");

    const copy = container.querySelector<HTMLButtonElement>(".integration-config button");
    copy?.click();
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith(expect.stringContaining("/v1/openapi.json")));
    container.querySelectorAll<HTMLButtonElement>(".integration-config button")[2]?.click();
    await vi.waitFor(() => expect(writeText).toHaveBeenCalledWith(expect.stringContaining('"mcpServers"')));
    expect(writeText).toHaveBeenCalledWith(expect.stringContaining("config/rag/local-full.toml"));
    for (const [copied] of writeText.mock.calls) expect(copied).not.toMatch(/(?:^|[\s"'(])[A-Z]:[\\/]/i);
    dispose();
  });

  it("keeps public-demo, disabled HTTP and enabled stdio distinct", async () => {
    const container = document.createElement("section");
    document.body.append(container);
    const payload = diagnostics({
      profile: "public-demo",
      capabilities: {
        rest: true,
        detail: true,
        ui_enabled: true,
        ui_available: true,
        mcp_enabled: true,
        mcp_http: false,
        mcp_stdio: true,
      },
    });
    const dispose = mountIntegrationsPage(container, {
      api: apiFor(payload),
      currentUrl: () => "http://localhost:8000/ui/#/integrations",
      clipboard: { writeText: vi.fn() },
    });

    await vi.waitFor(() => expect(container.textContent).toContain("公开演示资料"));
    const cards = [...container.querySelectorAll(".integration-capability")];
    expect(cards.find((card) => card.textContent?.includes("MCP HTTP"))?.textContent).toContain("已关闭");
    expect(cards.find((card) => card.textContent?.includes("MCP stdio"))?.textContent).toContain("可用");
    expect(container.querySelectorAll<HTMLButtonElement>(".integration-config button")[1]?.disabled).toBe(true);
    expect(container.querySelectorAll<HTMLButtonElement>(".integration-config button")[2]?.disabled).toBe(false);
    expect(container.textContent).toContain("不会回退到本地数据");
    dispose();
  });

  it("renders index-not-ready without turning it into a transport failure", async () => {
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, {
      api: apiFor(diagnostics({ status: "not_ready", build_id: null })),
      currentUrl: () => "http://localhost:8000/ui/#/integrations",
      clipboard: null,
    });

    await vi.waitFor(() => expect(container.textContent).toContain("索引尚未就绪"));
    expect(container.textContent).toContain("尚无可用构建");
    expect(container.textContent).toContain("REST");
    dispose();
  });

  it("selects the configuration for manual copy when clipboard permission is denied", async () => {
    const container = document.createElement("section");
    document.body.append(container);
    const dispose = mountIntegrationsPage(container, {
      api: apiFor(diagnostics()),
      currentUrl: () => "http://localhost:8000/ui/#/integrations",
      clipboard: { writeText: vi.fn().mockRejectedValue(new DOMException("denied", "NotAllowedError")) },
    });

    await vi.waitFor(() => expect(container.querySelector(".integration-config button")).not.toBeNull());
    container.querySelector<HTMLButtonElement>(".integration-config button")?.click();
    await vi.waitFor(() => expect(container.textContent).toContain("已选中配置"));
    expect(window.getSelection()?.toString()).toContain("/v1/openapi.json");
    expect(document.activeElement?.tagName).toBe("PRE");
    dispose();
  });
});

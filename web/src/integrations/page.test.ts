import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import type { AnswerResponse, DiagnosticsResponse } from "../api/types";
import { mountIntegrationsPage } from "./page";
import { BrowserPreferences } from "../settings/preferences";

function response(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

function diagnostics(status: "ready" | "disabled" | "unavailable" = "ready"): DiagnosticsResponse {
  return {
    schema_version: "p3-answer-runtime-v1",
    build_id: "build-safe-2026",
    profile: "local-full",
    status: "ready",
    retrieval: { status: "ready" },
    answering: {
      status,
      provider_id: status === "ready" ? "openai-compatible" : null,
      model_id: status === "ready" ? "third-party-model" : null,
    },
    capabilities: {
      rest: true,
      detail: true,
      ui_enabled: true,
      ui_available: true,
      mcp_enabled: true,
      mcp_http: true,
      mcp_stdio: true,
    },
  };
}

function answer(): AnswerResponse {
  return {
    schema_version: 1,
    build_id: "build-safe-2026",
    status: "ok",
    query: "暗月大剑在哪里获得？",
    answer: "可在菈妮支线后取得。",
    confidence: "supported",
    claims: [{
      claim_id: "claim:one",
      text: "完成对应支线后取得。",
      evidence_ids: ["evidence:one"],
      confidence: "supported",
    }],
    evidence: [{
      evidence_id: "evidence:one",
      evidence_type: "entity_text",
      evidence_kind: "获取方式",
      text: "完成菈妮支线后获得暗月大剑。",
      source_refs: [{ table: "WeaponName" }],
    }],
    model: {
      provider_id: "openai-compatible",
      model_id: "third-party-model",
      protocol_version: "openai-chat-completions-v1",
    },
  };
}

describe("answer chat page", () => {
  it("sends a question through the local answer API and renders cited evidence", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/v1/diagnostics")) return response(diagnostics("ready"));
      if (url.endsWith("/v1/answer")) {
        expect(init?.method).toBe("POST");
        expect(JSON.parse(String(init?.body))).toEqual({ query: "暗月大剑在哪里获得？" });
        return response(answer());
      }
      throw new Error(`unexpected URL: ${url}`);
    });
    const container = document.createElement("section");
    document.body.append(container);
    const dispose = mountIntegrationsPage(container, {
      api: new ApiClient({ fetcher }),
    });

    await vi.waitFor(() => expect(container.textContent).toContain("模型已就绪"));
    const textarea = container.querySelector<HTMLTextAreaElement>("textarea");
    const form = container.querySelector<HTMLFormElement>("form");
    expect(textarea?.disabled).toBe(false);
    if (textarea) textarea.value = "暗月大剑在哪里获得？";
    form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));

    await vi.waitFor(() => expect(container.textContent).toContain("可在菈妮支线后取得。"));
    expect(container.textContent).toContain("查看依据（1）");
    expect(container.textContent).toContain("完成菈妮支线后获得暗月大剑。");
    expect(container.textContent).toContain("openai-compatible · third-party-model");
    expect(fetcher).toHaveBeenCalledTimes(2);
    dispose();
  });

  it("shows safe setup guidance and disables sending when the provider is off", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response(diagnostics("disabled")));
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, {
      api: new ApiClient({ fetcher }),
    });

    await vi.waitFor(() => expect(container.textContent).toContain("等待 API 配置"));
    expect(container.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(true);
    expect(container.textContent).toContain("打开设置");
    expect([...container.querySelectorAll("button")].some((button) => button.textContent === "打开设置")).toBe(true);
    expect(container.textContent).not.toMatch(/sk-[A-Za-z0-9]/);
    dispose();
  });

  it("clears visible conversation history without browser persistence", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input) => (
      String(input).endsWith("/v1/diagnostics") ? response(diagnostics("ready")) : response(answer())
    ));
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, {
      api: new ApiClient({ fetcher }),
    });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    const textarea = container.querySelector<HTMLTextAreaElement>("textarea");
    if (textarea) textarea.value = "暗月大剑在哪里获得？";
    container.querySelector("form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(container.textContent).toContain("可在菈妮支线后取得。"));

    [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "清空对话")
      ?.click();

    expect(container.textContent).not.toContain("可在菈妮支线后取得。");
    expect(container.textContent).toContain("你好。你可以问我武器");
    dispose();
  });

  it("requests global API settings without replacing the conversation", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/v1/diagnostics")) return response(diagnostics("disabled"));
      if (url.endsWith("/v1/settings/answering")) {
        return response({
          provider: "deepseek",
          display_name: "DeepSeek",
          base_url: "https://api.deepseek.com",
          models: ["deepseek-flash", "deepseek-v4-pro"],
          selected_model: "deepseek-flash",
          configured: false,
          source: "none",
          active_provider: null,
          active_model: null,
          session_only: true,
          local_only: true,
          search_ready: true,
          recovery_commands: [],
          session_status: "missing",
        });
      }
      throw new Error(`unexpected URL: ${url}`);
    });
    const container = document.createElement("section");
    document.body.append(container);
    const openSettings = vi.fn();
    const dispose = mountIntegrationsPage(container, {
      api: new ApiClient({ fetcher }),
      openSettings,
    });

    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    [...container.querySelectorAll("button")].find((button) => button.textContent === "问答设置")?.click();
    expect(openSettings).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(container.textContent).toContain("聊天界面已经准备好");
    dispose();
    container.remove();
  });

  it("uses the selected send shortcut live and never submits IME composition", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input) => (
      String(input).endsWith("/v1/diagnostics") ? response(diagnostics("ready")) : response(answer())
    ));
    const container = document.createElement("section");
    const preferences = new BrowserPreferences(null);
    const dispose = mountIntegrationsPage(container, { api: new ApiClient({ fetcher }), preferences });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    const input = container.querySelector("textarea")!;
    input.value = "暗月大剑在哪里获得？";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true, bubbles: true, cancelable: true }));
    expect(fetcher).toHaveBeenCalledTimes(1);
    preferences.update({ sendShortcut: "ctrl-enter" });
    expect(container.textContent).toContain("Ctrl / ⌘ + Enter 发送");
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, shiftKey: true, bubbles: true, cancelable: true }));
    expect(fetcher).toHaveBeenCalledTimes(1);
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", ctrlKey: true, bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(container.textContent).toContain("可在菈妮支线后取得"));
    expect(fetcher).toHaveBeenCalledTimes(2);
    preferences.update({ sendShortcut: "enter" });
    input.value = "另一个问题";
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(3));
    dispose(); preferences.dispose();
  });
});

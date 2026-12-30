import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
import type { AnsweringSettingsResponse, DiagnosticsResponse } from "../api/types";
import { mountSettingsPage } from "./page";

function response(body: unknown): Response {
  return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
}

function diagnostics(
  profile: "local-full" | null,
  status: "ready" | "not_ready" = "ready",
): DiagnosticsResponse {
  return {
    schema_version: "p3-answer-runtime-v1",
    build_id: "build-settings",
    profile,
    status,
    retrieval: { status },
    answering: { status: "disabled" },
    capabilities: {
      rest: true,
      detail: true,
      ui_enabled: true,
      ui_available: true,
      mcp_enabled: false,
      mcp_http: false,
      mcp_stdio: false,
    },
  };
}

function settings(configured = false): AnsweringSettingsResponse {
  return {
    provider: "deepseek",
    display_name: "DeepSeek",
    base_url: "https://api.deepseek.com",
    models: ["deepseek-flash", "deepseek-v4-pro"],
    selected_model: "deepseek-flash",
    configured,
    source: configured ? "session" : "none",
    active_provider: configured ? "deepseek" : null,
    active_model: configured ? "deepseek-flash" : null,
    session_only: true,
    local_only: true,
    search_ready: true,
    recovery_commands: [],
    session_status: configured ? "active" : "missing",
  };
}

describe("answering settings page", () => {
  it("aborts a pending save and ignores late responses after the panel is closed", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "diagnostics").mockResolvedValue(diagnostics("local-full"));
    vi.spyOn(api, "answeringSettings").mockResolvedValue(settings());
    let complete!: (state: AnsweringSettingsResponse) => void;
    const configure = vi.spyOn(api, "configureAnswering").mockImplementation(() => new Promise((resolve) => { complete = resolve; }));
    const onChange = vi.fn();
    const container = document.createElement("section");
    const dispose = mountSettingsPage(container, { api, onChange });
    await vi.waitFor(() => expect(container.querySelector('input[type="password"]')).not.toBeNull());
    container.querySelector<HTMLInputElement>(".settings-consent input")!.click();
    container.querySelector<HTMLInputElement>('input[type="password"]')!.value = "test-local-value";
    container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    expect(configure).toHaveBeenCalledOnce();
    expect(container.querySelectorAll(".settings-form input:disabled, .settings-form select:disabled")).toHaveLength(3);
    dispose();
    expect(configure.mock.calls[0]![1]?.aborted).toBe(true);
    complete(settings(true));
    await Promise.resolve();
    expect(onChange).not.toHaveBeenCalled();
  });
  it("configures the DeepSeek preset without retaining the credential in the input", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/v1/diagnostics")) return response(diagnostics("local-full"));
      if (url.endsWith("/v1/settings/answering") && init?.method === "PUT") {
        expect(JSON.parse(String(init.body))).toEqual({
          provider: "deepseek",
          model: "deepseek-flash",
          credential: "test-session-value",
          allow_local_text: true,
        });
        return response(settings(true));
      }
      if (url.endsWith("/v1/settings/answering/test") && init?.method === "POST") {
        return response({
          provider: "deepseek",
          model: "deepseek-flash",
          status: "reachable",
          message: "DeepSeek 连接测试通过。",
        });
      }
      if (url.endsWith("/v1/settings/answering")) return response(settings(false));
      throw new Error(`unexpected URL: ${url}`);
    });
    const container = document.createElement("section");
    const dispose = mountSettingsPage(container, { api: new ApiClient({ fetcher }) });

    await vi.waitFor(() => expect(container.textContent).toContain("DeepSeek Flash（默认）"));
    expect(container.querySelectorAll(".settings-actions button:not([hidden])")).toHaveLength(1);
    expect(container.querySelector("input[readonly]")).toBeNull();
    expect(container.textContent).toContain("密钥仅暂存于本机内存");
    expect(container.querySelector(".settings-consent")?.textContent).toContain("问题及相关本地资料片段发给 DeepSeek");
    const input = container.querySelector<HTMLInputElement>('input[type="password"]');
    if (input) input.value = "test-session-value";
    const consent = container.querySelector<HTMLInputElement>(".settings-consent input")!;
    expect(consent.checked).toBe(false);
    container.querySelector("form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    expect(fetcher).toHaveBeenCalledTimes(2);
    consent.click();
    container.querySelector("form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));

    await vi.waitFor(() => expect(container.textContent).toContain("DeepSeek 已启用"));
    expect(input?.value).toBe("");
    expect(container.querySelectorAll(".settings-actions button:not([hidden])")).toHaveLength(3);
    expect(container.textContent).not.toContain("test-session-value");
    expect(container.textContent).not.toContain("deepseek-flash");
    [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "测试连接")
      ?.click();
    await vi.waitFor(() => expect(container.textContent).toContain("DeepSeek 连接测试通过"));
    dispose();
  });

  it("rechecks access when retrying a failed request and clears the form when authorization ends", async () => {
    const api = new ApiClient({ mode: "fixture" });
    const check = vi.spyOn(api, "diagnostics").mockResolvedValue(diagnostics("local-full"));
    const load = vi.spyOn(api, "answeringSettings").mockRejectedValueOnce(new Error("offline")).mockResolvedValue(settings(true));
    vi.spyOn(api, "clearAnsweringSettings").mockResolvedValue(settings());
    const container = document.createElement("section");
    const onChange = vi.fn();
    const dispose = mountSettingsPage(container, { api, onChange });
    await vi.waitFor(() => expect(container.textContent).toContain("无法读取问答设置"));
    container.querySelector("button")!.click();
    await vi.waitFor(() => expect(container.querySelector(".settings-form")).not.toBeNull());
    expect(check).toHaveBeenCalledTimes(2);
    expect(load).toHaveBeenCalledTimes(2);
    const input = container.querySelector<HTMLInputElement>("[name=credential]")!;
    const consent = container.querySelector<HTMLInputElement>(".settings-consent input")!;
    expect(consent.checked).toBe(true);
    input.value = "new-draft";
    [...container.querySelectorAll("button")].find(button => button.textContent === "清除本次密钥")!.click();
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledWith(settings()));
    expect(input.value).toBe("");
    expect(consent.checked).toBe(false);
    dispose();
  });

  it("does not request session data if access is withdrawn between opening the tab and reading settings", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "diagnostics").mockResolvedValue({ ...diagnostics("local-full"), answering: { ui_enabled: false } });
    const load = vi.spyOn(api, "answeringSettings");
    const container = document.createElement("section");
    const dispose = mountSettingsPage(container, { api });
    await vi.waitFor(() => expect(container.querySelector("[data-state=restricted]")).not.toBeNull());
    expect(load).not.toHaveBeenCalled();
    expect(container.querySelector("input")).toBeNull();
    dispose();
  });

  it("rejects a padded credential without sending it and revokes expired access reported by a connection check", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "diagnostics").mockResolvedValue(diagnostics("local-full"));
    vi.spyOn(api, "answeringSettings").mockResolvedValue(settings(true));
    const configure = vi.spyOn(api, "configureAnswering");
    vi.spyOn(api, "testAnsweringSettings").mockRejectedValue(new ApiClientError("授权已过期", "http", 401, "answer_session_expired"));
    const onChange = vi.fn();
    const host = document.body.appendChild(document.createElement("section"));
    const dispose = mountSettingsPage(host, { api, onChange });
    await vi.waitFor(() => expect(host.querySelector("form")).not.toBeNull());
    const input = host.querySelector<HTMLInputElement>("[name=credential]")!;
    input.value = " padded ";
    host.querySelector("form")!.requestSubmit();
    expect(configure).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(input);
    expect(host.textContent).toContain("首尾不能有空格");
    const test = [...host.querySelectorAll("button")].find(button => button.textContent === "测试连接")!;
    test.focus();
    test.click();
    await vi.waitFor(() => expect(host.textContent).toContain("授权已过期"));
    expect(test.hidden).toBe(true);
    expect(host.querySelector<HTMLInputElement>(".settings-consent input")!.checked).toBe(false);
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ source: "none", configured: false, active_model: null }));
    dispose();
    host.remove();
  });

  it("does not expose the settings request when the profile is unavailable", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response(diagnostics(null)));
    const container = document.createElement("section");
    const dispose = mountSettingsPage(container, { api: new ApiClient({ fetcher }) });

    await vi.waitFor(() => expect(container.textContent).toContain("请在本机助手中修改问答设置"));
    expect(container.querySelector('input[type="password"]')).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(1);
    dispose();
  });

  it("shows the local-full recovery command before accepting a credential", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async (input) => (
      String(input).endsWith("/v1/diagnostics")
        ? response(diagnostics("local-full", "not_ready"))
        : response({
          ...settings(false),
          search_ready: false,
          recovery_commands: [
            "$env:ELDEN_RAG_DATA_ROOT = (Resolve-Path .\\data).Path",
            "uv run elden-rag serve --config config/rag/local-full.toml --host 127.0.0.1 --port 8000",
          ],
        })
    ));
    const container = document.createElement("section");
    const dispose = mountSettingsPage(container, { api: new ApiClient({ fetcher }) });

    await vi.waitFor(() => expect(container.textContent).toContain("本机资料库尚未就绪"));
    expect(container.querySelector("details")?.open).toBe(false);
    expect(container.querySelector("details summary")?.textContent).toBe("查看重启步骤");
    expect(container.textContent).toContain("ELDEN_RAG_DATA_ROOT");
    expect(container.textContent).toContain("local-full.toml");
    expect(container.querySelector('input[type="password"]')).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(2);
    dispose();
  });
});

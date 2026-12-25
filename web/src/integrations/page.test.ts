import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import type { AnswerResponse, DiagnosticsResponse } from "../api/types";
import { setLocale } from "../i18n";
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
    detail: { status: "ready", build_id: "detail-build" },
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

function citedAnswer(): AnswerResponse {
  const result = answer();
  const target = {
    dataset_id: "convergence", build_id: result.build_id, entity_id: "er:weapon:42", chunk_id: "chunk:1",
    url: "https://invalid.example/",
  };
  result.evidence = [
    { ...result.evidence[0]!, entity_id: target.entity_id, build_id: target.build_id, chunk_id: target.chunk_id },
    { ...result.evidence[0]!, evidence_id: "other", text: "Not cited", entity_id: "er:weapon:61", chunk_id: "chunk:2" },
  ];
  result.retrieval_diagnostics = {
    dataset_id: target.dataset_id,
    citation_targets: { "evidence:one": target, other: { ...target, entity_id: "er:weapon:61", chunk_id: "chunk:2" } },
  };
  return result;
}

function ask(container: HTMLElement): void {
  container.querySelector("textarea")!.value = "暗月大剑在哪里获得？";
  container.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
}

afterEach(() => setLocale("zh", false));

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
    expect(container.querySelector(".chat-evidence a")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(2);
    dispose();
  });

  it.each(["zh", "en"] as const)("opens only a cited, reachable source in the same dataset in %s", async locale => {
    setLocale(locale, false);
    const result = citedAnswer();
    if (locale === "en") {
      result.evidence[0]!.entity_id = null;
      result.evidence[0]!.entity_ids = ["er:weapon:42"];
    }
    const summarize = vi.fn();
    const api = new ApiClient({ datasetId: "convergence", fetcher: async (input, init) => {
      const url = String(input);
      if (url.endsWith("/datasets/convergence/v1/diagnostics")) return response(diagnostics());
      if (url.endsWith("/datasets/convergence/v1/answer")) return response(result);
      if (url.endsWith("/datasets/convergence/v1/entries/summary")) {
        summarize(JSON.parse(String(init?.body)));
        return response({
          schema_version: "entry-summary-v1", dataset_id: "convergence", build_id: "detail-build",
          items: [{ entity_id: "er:weapon:42", entity_type: "weapon", name_zh: "暗月大剑", name_en: "Dark Moon Greatsword" }],
          missing_ids: [],
        });
      }
      throw new Error("unexpected URL");
    } });
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    ask(container);
    await vi.waitFor(() => expect(container.querySelector(".chat-evidence")).not.toBeNull());
    expect(summarize).not.toHaveBeenCalled();
    const details = container.querySelector<HTMLDetailsElement>(".chat-evidence")!;
    details.open = true;
    await vi.waitFor(() => expect(container.querySelectorAll(".chat-evidence a")).toHaveLength(1));
    expect(summarize).toHaveBeenCalledExactlyOnceWith({ entity_ids: ["er:weapon:42"] });
    const link = container.querySelector<HTMLAnchorElement>(".chat-evidence a")!;
    expect(link.origin).toBe(location.origin);
    expect(link.search).toBe(locale === "en" ? "?dataset=convergence&lang=en" : "?dataset=convergence");
    expect(link.hash).toBe("#/entry/er%3Aweapon%3A42");
    expect(link.textContent).toContain(locale === "en" ? "Open entry" : "打开词条");
    expect(link.textContent).toContain(locale === "en" ? "Dark Moon Greatsword" : "暗月大剑");
    expect(link.target).toBe("_blank");
    expect(link.rel).toContain("noopener");
    expect(container.textContent).not.toContain("Not cited");
    dispose();
  });

  it("retains the source text without a link for stale or ambiguous citations", async () => {
    const result = citedAnswer();
    const target = result.retrieval_diagnostics!.citation_targets!["evidence:one"]!;
    const evidence = result.evidence[0]!;
    const cases = [
      { target: { ...target, dataset_id: "eldenring" }, evidence },
      { target: { ...target, build_id: "old" }, evidence },
      { target: { ...target, chunk_id: "other" }, evidence },
      { target: { ...target, entity_id: "other" }, evidence },
      { target, evidence: { ...evidence, build_id: "old" } },
      { target, evidence: { ...evidence, entity_id: null, entity_ids: ["er:weapon:42", "other"] } },
      { target, evidence: { ...evidence, entity_id: "other", entity_ids: ["er:weapon:42"] } },
    ];
    result.evidence = cases.map(({ evidence }, index) => ({ ...evidence, evidence_id: String(index) }));
    result.claims[0]!.evidence_ids = result.evidence.map(item => item.evidence_id);
    result.retrieval_diagnostics!.citation_targets = Object.fromEntries(cases.map(({ target }, index) => [String(index), target]));
    const fetcher = vi.fn<typeof fetch>(async input =>
      response(String(input).endsWith("/v1/diagnostics") ? diagnostics() : result));
    const api = new ApiClient({ datasetId: "convergence", fetcher });
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    ask(container);
    await vi.waitFor(() => expect(container.querySelectorAll(".chat-evidence li")).toHaveLength(cases.length));
    container.querySelector<HTMLDetailsElement>(".chat-evidence")!.open = true;
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(fetcher).toHaveBeenCalledTimes(2);
    expect(container.querySelector(".chat-evidence a")).toBeNull();
    dispose();
  });

  it.each(["wrong dataset", "wrong build", "disabled detail", "missing", "stale detail", "foreign detail", "offline"])(
    "shows text only when the answer or its detail is unavailable (%s)", async reason => {
      const result = citedAnswer();
      const diagnostic = diagnostics();
      if (reason === "wrong dataset") result.retrieval_diagnostics!.dataset_id = "eldenring";
      if (reason === "wrong build") diagnostic.build_id = "different";
      if (reason === "disabled detail") diagnostic.capabilities.detail = false;
      const fetcher = vi.fn<typeof fetch>(async input => {
        const url = String(input);
        if (url.endsWith("/v1/diagnostics")) return response(diagnostic);
        if (url.endsWith("/v1/answer")) return response(result);
        if (reason === "offline") throw new Error("offline");
        return response({
          schema_version: "entry-summary-v1",
          dataset_id: reason === "foreign detail" ? "eldenring" : "convergence",
          build_id: reason === "stale detail" ? "old" : "detail-build",
          items: reason === "missing" ? [] : [{ entity_id: "er:weapon:42", entity_type: "weapon" }],
          missing_ids: reason === "missing" ? ["er:weapon:42"] : [],
        });
      });
      const api = new ApiClient({ datasetId: "convergence", fetcher });
      const container = document.createElement("section");
      const dispose = mountIntegrationsPage(container, { api });
      await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
      ask(container);
      await vi.waitFor(() => expect(container.querySelector(".chat-evidence")).not.toBeNull());
      container.querySelector<HTMLDetailsElement>(".chat-evidence")!.open = true;
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(fetcher).toHaveBeenCalledTimes(["wrong dataset", "wrong build", "disabled detail"].includes(reason) ? 2 : 3);
      expect(container.querySelector(".chat-evidence a")).toBeNull();
      expect(container.textContent).toContain(result.evidence[0]!.text!);
      dispose();
    },
  );

  it("keeps a cancelled answer from reappearing after clearing the thread or unlocking the next request", async () => {
    const api = new ApiClient();
    vi.spyOn(api, "diagnostics").mockResolvedValue(diagnostics());
    let finish!: (value: AnswerResponse) => void;
    vi.spyOn(api, "answer")
      .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
      .mockImplementationOnce(() => new Promise(() => {}));
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    ask(container);
    [...container.querySelectorAll("button")].find(item => item.textContent === "清空对话")!.click();
    expect(container.querySelector("textarea")!.disabled).toBe(false);
    ask(container);
    finish(answer());
    await Promise.resolve();
    expect(api.answer).toHaveBeenCalledTimes(2);
    expect(container.textContent).not.toContain(answer().answer!);
    expect(container.querySelector("textarea")!.disabled).toBe(true);
    dispose();
  });

  it("cancels unfinished source lookups on clear and ignores late results", async () => {
    const api = new ApiClient({ datasetId: "convergence" });
    vi.spyOn(api, "diagnostics").mockResolvedValue(diagnostics());
    vi.spyOn(api, "answer").mockResolvedValue(citedAnswer());
    let finish!: () => void;
    const lookup = vi.spyOn(api, "entrySummaries").mockImplementation(() => new Promise(resolve => {
      finish = () => resolve(new Map([["er:weapon:42", { entity_id: "er:weapon:42", entity_type: "weapon" }]]));
    }));
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    ask(container);
    await vi.waitFor(() => expect(container.querySelector(".chat-evidence")).not.toBeNull());
    const details = container.querySelector<HTMLDetailsElement>(".chat-evidence")!;
    details.open = true;
    await vi.waitFor(() => expect(lookup).toHaveBeenCalledTimes(1));
    expect(container.querySelector("textarea")!.disabled).toBe(false);
    [...container.querySelectorAll("button")].find(item => item.textContent === "清空对话")!.click();
    expect(lookup.mock.calls[0]![1]?.aborted).toBe(true);
    finish();
    await Promise.resolve();
    expect(details.querySelector("a")).toBeNull();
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

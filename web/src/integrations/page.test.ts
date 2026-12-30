import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
import type { AnswerResponse, AnsweringSettingsResponse, DiagnosticsResponse } from "../api/types";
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

function session(configured: boolean): AnsweringSettingsResponse {
  return {
    provider: "deepseek", display_name: "DeepSeek", base_url: "", models: [], selected_model: "deepseek-flash",
    configured, source: configured ? "session" : "none", session_only: true, local_only: true,
    search_ready: true, recovery_commands: [], session_status: configured ? "active" : "missing",
  };
}

afterEach(() => setLocale("zh", false));

describe("answer chat page", () => {
  it.each(["zh", "en"] as const)("renders only measured fields and location clues for structured sources in %s", async locale => {
    setLocale(locale, false);
    const result = answer();
    const base = { evidence_kind: "structured_fact", source_refs: [{ path: "private/source" }] };
    result.evidence = [
      { ...base, evidence_id: "stats", evidence_type: "stat", structured_fact: {
        affinity: "cold", upgrade_level: 0, context: "pvp", fp_cost: 0, weight: 5.5,
        requirements: { intelligence: 14 }, configuration_id: "internal-configuration",
      } },
      { ...base, evidence_id: "route", evidence_type: "acquisition", structured_fact: {
        acquisition_type: "chest", region: "Limgrave", location: "Limgrave", source_entity: "er:location:hidden",
      } },
      { ...base, evidence_id: "unknown", evidence_type: "relationship", structured_fact: {
        evidence: { url: "https://invalid.example" },
      } },
    ];
    result.claims[0]!.evidence_ids = ["stats", "route", "unknown"];
    const api = new ApiClient();
    vi.spyOn(api, "answer").mockResolvedValue(result);
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api, diagnostics: Promise.resolve(diagnostics()) });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    ask(container);
    await vi.waitFor(() => expect(container.querySelectorAll(".chat-evidence li")).toHaveLength(3));
    const sources = container.querySelector<HTMLDetailsElement>(".chat-evidence")!;
    const summary = sources.querySelector("summary")!;
    expect(summary.textContent).toBe(locale === "zh" ? "查看依据" : "View Sources");
    expect(sources.open).toBe(false);
    summary.click();
    expect(sources.open).toBe(true);
    expect(sources.textContent).toContain(locale === "zh" ? "PvP · 寒冷 · +0" : "PvP · Cold · +0");
    expect(sources.textContent).toContain(locale === "zh" ? "智力需求 14" : "Intelligence Req 14");
    expect(sources.textContent).toContain(locale === "zh" ? "专注值消耗 0" : "FP Cost 0");
    expect(sources.textContent).toContain(locale === "zh" ? "宝箱 · Limgrave" : "Chest · Limgrave");
    expect(sources.textContent).not.toMatch(/internal-configuration|private\/source|invalid\.example|er:location|Limgrave · Limgrave/);
    dispose();
  });

  it("keeps the current Q&A owner visible while unconfigured users can search all selected libraries", async () => {
    const api = new ApiClient({ datasetId: "convergence" });
    const answerRequest = vi.spyOn(api, "answer").mockResolvedValue(answer());
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, {
      api, diagnostics: Promise.resolve(diagnostics("disabled")),
      activeChoice: { id: "convergence", label: "法魂测试版", version: "convergence-2.1", available: true },
      selected: ["eldenring", "convergence", "eldenring", "invalid/path", "the-hollow-throne"],
    });
    await vi.waitFor(() => expect(container.querySelector(".chat-scope")).not.toBeNull());
    const scope = container.querySelector(".chat-scope")!;
    expect(scope.textContent).toContain("问答仅查");
    expect(scope.textContent).toContain("法魂测试版");
    expect(scope.textContent).toContain("2.1");
    expect(scope.textContent).toContain("已选 3 个资料库");
    expect(container.querySelector("textarea")!.disabled).toBe(true);
    expect(container.querySelector("textarea")!.getAttribute("aria-describedby")).toContain(scope.id);
    ask(container);
    const input = container.querySelector<HTMLInputElement>(".chat-local__input")!;
    const link = container.querySelector<HTMLAnchorElement>(".chat-local__link")!;
    expect(link.hash).toBe("#/search");
    input.value = " 暗月大剑 & #/entry/dialogue?dataset=other ";
    input.dispatchEvent(new Event("input"));
    expect(link.origin).toBe(location.origin);
    expect(link.target).toBe("_blank");
    expect(link.rel).toContain("noreferrer");
    expect(new URL(link.href).searchParams.get("dataset")).toBe("convergence");
    expect(new URL(link.href).searchParams.get("datasets")).toBe("eldenring,convergence,the-hollow-throne");
    expect([...new URLSearchParams(link.hash.split("?")[1])]).toEqual([["q", input.value.trim()]]);
    const click = vi.spyOn(link, "click").mockImplementation(() => {});
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true }));
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", keyCode: 229 }));
    expect(click).not.toHaveBeenCalled();
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
    expect(click).toHaveBeenCalledOnce();
    expect(answerRequest).not.toHaveBeenCalled();
    dispose();
  });

  it("sends one owner-only question and retries a source lookup without losing locale or multi-selection", async () => {
    setLocale("en", false);
    const api = new ApiClient({ datasetId: "convergence" });
    const answerRequest = vi.spyOn(api, "answer").mockResolvedValue(citedAnswer());
    const lookup = vi.spyOn(api, "entrySummaries")
      .mockRejectedValueOnce(new Error("temporary"))
      .mockResolvedValueOnce(new Map([["er:weapon:42", { entity_id: "er:weapon:42", entity_type: "weapon" }]]));
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, {
      api, diagnostics: Promise.resolve(diagnostics()),
      selected: ["eldenring", "convergence"],
      activeChoice: { id: "eldenring", label: "原版", label_en: "Wrong library", available: true },
    });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    expect(container.querySelector(".chat-scope strong")!.textContent).toBe("Convergence Mod");
    expect(container.textContent).not.toContain("Wrong library");
    ask(container);
    await vi.waitFor(() => expect(container.querySelector(".chat-evidence")).not.toBeNull());
    expect(answerRequest).toHaveBeenCalledExactlyOnceWith({ query: answer().query }, expect.any(AbortSignal));
    expect(lookup).not.toHaveBeenCalled();
    const details = container.querySelector<HTMLDetailsElement>(".chat-evidence")!;
    expect(details.textContent).toContain("How to obtain");
    details.open = true;
    await vi.waitFor(() => expect(details.textContent).toContain("Close and reopen"));
    expect(details.querySelector("a")).toBeNull();
    details.open = false;
    details.open = true;
    await vi.waitFor(() => expect(details.querySelector("a")).not.toBeNull());
    expect(details.querySelector("li strong + a + p")).not.toBeNull();
    const entry = new URL(details.querySelector("a")!.href);
    expect(entry.searchParams.get("dataset")).toBe("convergence");
    expect(entry.searchParams.get("datasets")).toBe("eldenring,convergence");
    expect(entry.searchParams.get("lang")).toBe("en");
    expect(entry.hash).toBe("#/entry/er%3Aweapon%3A42");
    expect(lookup).toHaveBeenCalledTimes(2);
    dispose();
  });

  it("lets the player transfer a draft or last question explicitly and clear it without leaving a URL behind", async () => {
    const api = new ApiClient();
    const answerRequest = vi.spyOn(api, "answer").mockResolvedValue({
      ...answer(), status: "no_evidence", answer: null, claims: [], evidence: [],
    });
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api, diagnostics: Promise.resolve(diagnostics()) });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    const question = container.querySelector("textarea")!;
    const input = container.querySelector<HTMLInputElement>(".chat-local__input")!;
    const transfer = container.querySelector<HTMLButtonElement>(".chat-local__transfer")!;
    const link = container.querySelector<HTMLAnchorElement>(".chat-local__link")!;
    expect(transfer.hidden).toBe(true);
    question.value = "暗月\n大剑";
    question.dispatchEvent(new Event("input"));
    expect(transfer.hidden).toBe(false);
    expect(link.hash).toBe("#/search");
    transfer.click();
    expect(input.value).toBe("暗月 大剑");
    expect(question.value).toBe("暗月\n大剑");
    expect(answerRequest).not.toHaveBeenCalled();
    ask(container);
    await vi.waitFor(() => expect(container.textContent).toContain("没有找到足够资料。请补充具体名称或地点再试。"));
    expect(input.value).toBe("暗月 大剑");
    expect(transfer.textContent).toContain("上次提问");
    transfer.click();
    expect(input.value).toBe(answer().query);
    expect(new URLSearchParams(link.hash.split("?")[1]).get("q")).toBe(answer().query);
    [...container.querySelectorAll("button")].find(button => button.textContent === "清空对话")!.click();
    expect(transfer.hidden).toBe(true);
    expect(input.value).toBe("");
    expect(link.hash).toBe("#/search");
    expect(answerRequest).toHaveBeenCalledOnce();
    dispose();
  });

  it("keeps catalog navigation available when diagnostics fail without inventing a second owner", async () => {
    const api = new ApiClient({ datasetId: "convergence" });
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, {
      api, diagnostics: Promise.reject(new Error("offline")), selected: ["eldenring", "other"],
    });
    await vi.waitFor(() => expect(container.textContent).toContain("问答服务不可用"));
    const link = container.querySelector<HTMLAnchorElement>(".chat-local__link")!;
    expect(link.search).toBe("?dataset=convergence");
    expect(link.textContent).toContain("法魂 Mod");
    expect(container.querySelector("textarea")).toBeNull();
    dispose();
  });

  it("cannot submit an old draft from one library after the API switches to another", async () => {
    const api = new ApiClient();
    const answerRequest = vi.spyOn(api, "answer").mockResolvedValue(answer());
    const container = document.createElement("section");
    const dispose = mountIntegrationsPage(container, { api, diagnostics: Promise.resolve(diagnostics()) });
    await vi.waitFor(() => expect(container.querySelector("textarea")).not.toBeNull());
    api.setDataset("convergence");
    ask(container);
    expect(answerRequest).not.toHaveBeenCalled();
    expect(container.querySelector("textarea")!.value).toBe(answer().query);
    dispose();
  });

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

    await vi.waitFor(() => expect(container.textContent).toContain("可提问"));
    const textarea = container.querySelector<HTMLTextAreaElement>("textarea");
    const form = container.querySelector<HTMLFormElement>("form");
    expect(textarea?.disabled).toBe(false);
    if (textarea) textarea.value = "暗月大剑在哪里获得？";
    form?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));

    await vi.waitFor(() => expect(container.textContent).toContain("可在菈妮支线后取得。"));
    const evidence = container.querySelector<HTMLDetailsElement>(".chat-evidence")!;
    expect(evidence.querySelector("summary")?.textContent).toBe("查看依据");
    expect(evidence.querySelectorAll("li")).toHaveLength(1);
    expect(evidence.querySelector("li strong")?.textContent).toBe("获取方式");
    expect(evidence.querySelector("li p")?.textContent).toBe("完成菈妮支线后获得暗月大剑。");
    expect(container.textContent).toContain("有资料支持");
    expect(container.textContent).toContain("外部问答服务会收到你的问题和相关资料片段");
    expect(container.textContent).not.toMatch(/openai-compatible|third-party-model|Elden RAG|模型|API/);
    expect(container.querySelector(".chat-evidence a")).toBeNull();
    expect(fetcher).toHaveBeenCalledTimes(2);
    dispose();
  });

  it.each([
    ["qualified", "supported", "Some details need checking"],
    ["supported", "qualified", "Some details need checking"],
    ["supported", "uncertain", "This answer is uncertain"],
    ["uncertain", "supported", "This answer is uncertain"],
  ] as const)("qualifies a %s response with a %s claim without showing provider details", async (overall, claim, hint) => {
    setLocale("en", false);
    const result = answer();
    result.confidence = overall;
    result.claims[0]!.confidence = claim;
    const api = new ApiClient();
    vi.spyOn(api, "answer").mockResolvedValue(result);
    const host = document.createElement("section");
    const dispose = mountIntegrationsPage(host, { api, diagnostics: Promise.resolve(diagnostics()) });
    await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
    ask(host);
    await vi.waitFor(() => expect(host.querySelector(".chat-message__meta")?.textContent).toContain(hint));
    expect(host.querySelector(".chat-evidence summary")?.textContent).toBe("View Sources");
    expect(host.querySelectorAll(".chat-evidence li")).toHaveLength(1);
    expect(host.querySelector(".chat-evidence li strong")?.textContent).toBe("How to obtain");
    expect(host.querySelector(".chat-evidence li p")?.textContent).toBe(result.evidence[0]!.text);
    expect(host.textContent).toContain("external Q&A service");
    expect(host.textContent).not.toMatch(/openai-compatible|third-party-model|Elden RAG|API|build-safe-2026/);
    dispose();
  });

  it("never presents a supported tag for missing references or exposes refusal and provider error details", async () => {
    const api = new ApiClient();
    const secret = "provider_timeout: /private/build/score=0.81";
    vi.spyOn(api, "answer")
      .mockResolvedValueOnce({ ...answer(), evidence: [] })
      .mockResolvedValueOnce({ ...answer(), answer: secret, status: "refused", evidence: [], claims: [] })
      .mockResolvedValueOnce({ ...answer(), status: "provider_error", answer: null, evidence: [], claims: [],
        error: { category: "provider_configuration", message: secret, retryable: false } });
    const host = document.createElement("section");
    const dispose = mountIntegrationsPage(host, { api, diagnostics: Promise.resolve(diagnostics()) });
    await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
    for (const hint of ["暂无可核对的引用", "暂时无法回答这个问题", "检查密钥并测试连接"]) {
      ask(host);
      await vi.waitFor(() => expect(host.textContent).toContain(hint));
    }
    expect(host.textContent).not.toContain(secret);
    expect(host.textContent).not.toContain("有资料支持");
    expect(host.querySelector(".chat-evidence")).toBeNull();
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
    const summary = details.querySelector("summary")!;
    expect(summary.textContent).toBe(locale === "en" ? "View Sources" : "查看依据");
    summary.click();
    expect(details.open).toBe(true);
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
    summary.click();
    expect(details.open).toBe(false);
    summary.click();
    expect(details.open).toBe(true);
    expect(details.querySelector("a")).toBe(link);
    expect(summarize).toHaveBeenCalledTimes(1);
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

  it.each(["answer_session_expired", "answer_session_required"])("blocks more sends after %s and keeps the draft through reauthorization", async code => {
    const api = new ApiClient();
    const request = vi.spyOn(api, "answer").mockRejectedValue(new ApiClientError("请重新授权", "http", 401, code));
    const onSessionInvalidated = vi.fn();
    let update!: (value: AnsweringSettingsResponse) => void;
    const host = document.createElement("section");
    const dispose = mountIntegrationsPage(host, {
      api, diagnostics: Promise.resolve(diagnostics()), onSessionInvalidated,
      subscribeSettings(listener) { update = listener; return () => {}; },
    });
    await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
    const draft = host.querySelector("textarea")!;
    draft.value = "保留这段问题\n";
    const send = () => host.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    send();
    await vi.waitFor(() => expect(host.textContent).toContain("请重新授权"));
    expect(draft.disabled).toBe(true);
    expect(host.querySelector(".chat-setup")).not.toBeNull();
    expect(host.querySelector(".chat-local__input")).not.toBeNull();
    send();
    update(session(true));
    expect(draft.value).toBe("保留这段问题\n");
    expect(draft.disabled).toBe(false);
    expect(request).toHaveBeenCalledOnce();
    expect(onSessionInvalidated).toHaveBeenCalledOnce();
    dispose();
  });

  it("keeps an active session after a temporary service failure", async () => {
    const api = new ApiClient();
    vi.spyOn(api, "answer").mockRejectedValue(new ApiClientError("稍后重试", "http", 503, "index_not_ready"));
    const onSessionInvalidated = vi.fn();
    const host = document.createElement("section");
    const dispose = mountIntegrationsPage(host, { api, diagnostics: Promise.resolve(diagnostics()), onSessionInvalidated });
    await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
    ask(host);
    await vi.waitFor(() => expect(host.textContent).toContain("稍后重试"));
    expect(host.querySelector("textarea")!.disabled).toBe(false);
    expect(host.querySelector("textarea")!.value).toBe(answer().query);
    expect(onSessionInvalidated).not.toHaveBeenCalled();
    dispose();
  });

  it("turns off the composer if the provider has been disabled since opening Q&A", async () => {
    const api = new ApiClient();
    const onSessionInvalidated = vi.fn();
    vi.spyOn(api, "answer").mockResolvedValue({
      ...answer(), status: "provider_error", answer: null, claims: [], evidence: [],
      error: { category: "provider_disabled", retryable: false, message: "internal" },
    });
    const host = document.createElement("section");
    const dispose = mountIntegrationsPage(host, { api, diagnostics: Promise.resolve(diagnostics()), onSessionInvalidated });
    await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
    ask(host);
    await vi.waitFor(() => expect(host.querySelector(".chat-setup")).not.toBeNull());
    expect(host.querySelector("textarea")!.value).toBe(answer().query);
    expect(host.querySelector("textarea")!.disabled).toBe(true);
    expect(host.textContent).not.toContain("internal");
    expect(onSessionInvalidated).toHaveBeenCalledOnce();
    dispose();
  });

  it.each(["none", "startup", "session"] as const)("discards a pending answer on change to %s without losing the unsent retry or unlocking a newer request", async source => {
    const api = new ApiClient();
    let finish!: (value: AnswerResponse) => void;
    const request = vi.spyOn(api, "answer")
      .mockReturnValueOnce(new Promise(resolve => { finish = resolve; }))
      .mockReturnValueOnce(new Promise(() => {}));
    let update!: (value: AnsweringSettingsResponse) => void;
    const host = document.createElement("section");
    const dispose = mountIntegrationsPage(host, {
      api, diagnostics: Promise.resolve(diagnostics()),
      subscribeSettings(listener) { update = listener; return () => {}; },
    });
    await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
    ask(host);
    update({ ...session(source === "session"), source, configured: source !== "none" });
    expect(request.mock.calls[0]![1]?.aborted).toBe(true);
    expect(host.querySelector("[data-pending]")).toBeNull();
    expect(host.querySelector("textarea")!.value).toBe(answer().query);
    expect(host.querySelector("textarea")!.disabled).toBe(source === "none");
    expect(host.querySelector<HTMLElement>(".chat-thread")!.hidden).toBe(source === "none");
    update(session(true));
    ask(host);
    finish(answer());
    await Promise.resolve();
    expect(host.querySelector("textarea")!.disabled).toBe(true);
    expect(host.textContent).not.toContain(answer().answer!);
    expect(request).toHaveBeenCalledTimes(2);
    dispose();
    expect(request.mock.calls[1]![1]?.aborted).toBe(true);
  });

  it("keeps expired startup sessions closed until settings confirm a new one", async () => {
    const host = document.createElement("section");
    const state = diagnostics();
    state.answering.session_status = "absolute_expired";
    const dispose = mountIntegrationsPage(host, { api: new ApiClient(), diagnostics: Promise.resolve(state) });
    await vi.waitFor(() => expect(host.querySelector(".chat-setup")).not.toBeNull());
    expect(host.querySelector("textarea")!.disabled).toBe(true);
    dispose();
  });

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

    await vi.waitFor(() => expect(container.textContent).toContain("问答未开启"));
    expect(container.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(true);
    expect(container.querySelector(".chat-workbench")?.firstElementChild).toBe(container.querySelector(".chat-local"));
    expect(container.querySelectorAll('[aria-controls="site-settings"]:not([hidden])')).toHaveLength(1);
    expect(container.querySelector<HTMLElement>(".chat-thread")?.hidden).toBe(true);
    expect(container.textContent).toContain("打开设置");
    expect(container.querySelector(".chat-setup")?.textContent).toContain("请勿将密钥粘贴到问题或搜索框");
    expect(container.querySelector(".chat-local__hint")?.textContent).toContain("网址会包含关键词");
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
    expect(container.textContent).toContain("想了解哪件装备、哪位人物或哪个地点？");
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
    expect(container.textContent).toContain("可以直接查本地图鉴");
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

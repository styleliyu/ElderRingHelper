import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { DatasetChoice, DiagnosticsResponse } from "../api/types";
import { setLocale } from "../i18n";
import { mountIntegrationsPage } from "./page";

const choices: DatasetChoice[] = [
  { id: "eldenring", label: "游戏原版", version: "1.17.1", available: true },
  { id: "example-guide", label: "示例 · Mod 图鉴", label_en: "Example · Mod Compendium", available: true,
    scope: "excerpt", version: "obsolete", release: { game: "er", dataset: "example-guide", release: "1.5-guide-2026-12-26.1" } },
];
const diagnostics: DiagnosticsResponse = {
  schema_version: "test", build_id: "search", status: "ready", retrieval: {}, answering: { status: "disabled" },
  detail: { status: "ready", build_id: "detail" },
  capabilities: { rest: true, detail: true, ui_enabled: true, ui_available: true, mcp_enabled: true, mcp_http: true, mcp_stdio: true },
};

function hit(id: string, summary?: string) {
  return {
    entity_id: id, display_name: "条目 " + id, name_en: "Entry " + id,
    ...(summary && { mod_item: { summary_zh: summary, summary_en: summary, facts: [] } }),
  };
}

function matches(rows: object[], ordered_result_ids?: string[], build = "search") {
  return Response.json({
    build_id: build, status: rows.length ? "ok" : "no_results", total: rows.length,
    groups: [{ results: rows }], ordered_result_ids, weak_results: [hit("weak", "弱匹配")],
  });
}

async function mount(api: ApiClient, selected = [api.datasetId], online = true) {
  const host = document.createElement("main");
  document.body.append(host);
  const dispose = mountIntegrationsPage(host, {
    api, choices, selected, diagnostics: online ? Promise.resolve(diagnostics) : Promise.reject(new Error("offline")),
  });
  await Promise.resolve();
  const button = host.querySelector<HTMLButtonElement>(".chat-local__lookup")!;
  const input = host.querySelector<HTMLInputElement>(".chat-local__input")!;
  const sources = host.querySelector<HTMLDetailsElement>(".chat-sources")!;
  const edit = (text: string) => { input.value = text; input.dispatchEvent(new Event("input")); };
  return { button, edit, input, sources, host, dispose };
}

afterEach(() => {
  vi.useRealTimers();
  setLocale("zh");
});

describe("local catalog excerpts", () => {
  it("requires a click, keeps each library's ranked hits distinct, then folds without another request", async () => {
    const fetcher = vi.fn(async (url: RequestInfo | URL, _init?: RequestInit) => {
      if (String(url).startsWith("/v1/")) return matches([hit("shared", "原版文段")]);
      const row = hit("shared", "普通简介");
      const fact = { label_zh: "替换", value_zh: "月隐 <img>", label_en: "Replaces", value_en: "Moonveil" };
      return matches([
        hit("third", "多余文段"), { ...row, mod_item: { ...row.mod_item!, matched_fact: fact } },
        { ...hit("variant", "变体"), article_entity_id: "shared" },
        { ...hit("other", "独立文段"), article_entity_id: "er:weapon:1", article_name: "主词条" },
      ], ["shared", "variant", "other", "third"]);
    });
    const api = new ApiClient({ fetcher });
    const answer = vi.spyOn(api, "answer");
    const { host, input, button, sources, dispose } = await mount(api, ["eldenring", "example-guide", "eldenring"]);
    expect(button.disabled).toBe(true);
    expect(sources.hidden).toBe(true);
    const draft = host.querySelector("textarea")!;
    draft.value = "  月隐\n大剑  ";
    draft.dispatchEvent(new Event("input"));
    host.querySelector<HTMLButtonElement>(".chat-local__transfer")!.click();
    expect(input.value).toBe("月隐 大剑");
    expect(fetcher).not.toHaveBeenCalled();
    button.click();
    await vi.waitFor(() => expect(sources.textContent).toContain("2/2"));
    expect(sources.open).toBe(true);
    expect(host.querySelector(".chat-thread")!.textContent).not.toContain("原版文段");
    const sections = sources.querySelectorAll("section");
    expect(sections[0]!.textContent).toContain("1.17.1");
    expect(sections[0]!.textContent).toContain("原版文段");
    expect(sections[1]!.textContent).toContain("示例");
    expect(sections[1]!.textContent).toContain("1.5");
    expect(sections[1]!.outerHTML).not.toContain("2026-12-26");
    expect(sections[1]!.textContent).toContain("替换 · 月隐 <img>");
    expect(sources.querySelector("img")).toBeNull();
    expect(sources.textContent).not.toMatch(/普通简介|多余文段|弱匹配|变体|obsolete/);
    const links = sections[1]!.querySelectorAll("a");
    expect(links).toHaveLength(2);
    expect(links[1]!.hash).toBe("#/entry/er%3Aweapon%3A1");
    expect(links[1]!.textContent).toContain("主词条");
    expect(links[1]!.origin).toBe(location.origin);
    expect(links[1]!.rel).toContain("noreferrer");
    expect([...new URL(links[1]!.href).searchParams]).toEqual([["dataset", "example-guide"], ["datasets", "eldenring,example-guide"]]);
    sources.querySelector("summary")!.click();
    expect(sources.open).toBe(false);
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual(["/v1/search?view=player", "/datasets/example-guide/v1/search?view=player"]);
    for (const [, init] of fetcher.mock.calls) {
      expect(JSON.parse(String(init!.body))).toMatchObject({ query: "月隐 大剑", retain_results: false, include_facets: false });
      expect(new Headers(init!.headers).has("authorization")).toBe(false);
    }
    expect(answer).not.toHaveBeenCalled();
    expect(host.querySelector("textarea")!.disabled).toBe(true);
    dispose();
  });

  it("uses only matching entry and build evidence in the requested language", async () => {
    setLocale("en");
    const api = new ApiClient({ fetcher: async url => {
      if (String(url).includes("/search")) return matches([hit("real"), hit("stale")]);
      const id = String(url).includes("/real/") ? "real" : "stale";
      return Response.json({
        status: "found", entry: { entity_id: id, description: "非目标语言" }, build_id: id === "real" ? "detail" : "old",
        sections: [{ kind: "evidence", availability: "available", data: { items: [
          { language: "en", owner_entity_id: "other", text: "Other owner" },
          { language: "en", owner_entity_id: id, text: "Excerpt " + id },
        ] } }],
      });
    } });
    const view = await mount(api);
    view.edit("weapon");
    view.button.click();
    await vi.waitFor(() => expect(view.sources.textContent).toContain("1/1"));
    expect(view.sources.textContent).toContain("Excerpt real");
    expect(view.sources.textContent).toContain("No verified excerpt available.");
    expect(view.sources.textContent).not.toMatch(/Other owner|Excerpt stale|非目标语言/);
    expect(view.sources.querySelector("a")!.search).toBe("?lang=en");
    view.dispose();
  });

  it.each(["zh", "en"] as const)("pairs each library's search and detail indexes for same-ID %s excerpts", async lang => {
    setLocale(lang);
    const fetcher = vi.fn(async (url: RequestInfo | URL, _init?: RequestInit) => {
      const path = String(url);
      const other = path.startsWith("/datasets/convergence/");
      if (path.includes("/search")) {
        return other ? matches([hit("shared"), hit("stale")], undefined, "p1-mod") : matches([hit("shared")]);
      }
      if (path.endsWith("/diagnostics")) {
        return Response.json({ ...diagnostics, build_id: "p1-mod", detail: { status: "ready", build_id: "p5-mod" } });
      }
      const id = path.includes("/stale/") ? "stale" : "shared";
      const owner = other ? "mod" : "base";
      const evidence = { evidence_kind: "物品说明", owner_entity_id: id, language: lang };
      return Response.json({
        status: "found", build_id: other && id === "shared" ? "p5-mod" : "detail",
        entry: { entity_id: id, name_zh: "霜刃", name_en: "Frostblade", aliases: ["Frost Blade"] },
        sections: [{ kind: "evidence", availability: "available", data: { items: [
          { ...evidence, text: lang === "en" ? "Frostblade" : "霜刃" },
          { ...evidence, text: "Frost Blade" },
          { ...evidence, text: "Other owner", owner_entity_id: "foreign" },
          { ...evidence, text: "Other language", language: lang === "en" ? "zh" : "en" },
          { ...evidence, text: [owner, id, lang].join(" / ") },
        ] } }],
      });
    });
    const view = await mount(new ApiClient({ fetcher }), ["eldenring", "convergence"]);
    view.edit("shared");
    view.button.click();
    await vi.waitFor(() => expect(view.sources.textContent).toContain("2/2"));
    const paragraphs = [...view.sources.querySelectorAll("article p")].map(node => node.textContent);
    expect(paragraphs).toEqual([
      "base / shared / " + lang, "mod / shared / " + lang,
      lang === "en" ? "No verified excerpt available." : "暂无可核对的摘录。",
    ]);
    const reads = fetcher.mock.calls.filter(([url]) => String(url).endsWith("/diagnostics"));
    expect(reads).toHaveLength(1);
    expect(reads[0]![0]).toBe("/datasets/convergence/v1/diagnostics");
    expect(reads[0]![1]?.body).toBeUndefined();
    expect(new Headers(reads[0]![1]?.headers).has("authorization")).toBe(false);
    view.dispose();
  });

  it.each([
    { ...diagnostics, build_id: "other-search" },
    { ...diagnostics, status: "not_ready" },
    { ...diagnostics, detail: { status: "disabled", build_id: "old" } },
    { ...diagnostics, detail: { status: "ready" } },
  ])("keeps direct sources but refuses details without a verified index pair", async state => {
    const fetcher = vi.fn(async (url: RequestInfo | URL) => {
      if (String(url).endsWith("/diagnostics")) return Response.json(state);
      return String(url).startsWith("/v1/") ? matches([hit("first", "已有原文")]) : matches([hit("first")]);
    });
    const view = await mount(new ApiClient({ fetcher }), ["eldenring", "convergence"]);
    view.edit("local");
    view.button.click();
    await vi.waitFor(() => expect(view.sources.textContent).toContain("2/2"));
    expect(view.sources.textContent).toContain("已有原文");
    expect(view.sources.textContent).toContain("暂无可核对的摘录");
    expect(fetcher).toHaveBeenCalledTimes(3);
    view.dispose();
  });

  it("cancels and bounds secondary diagnostics without hiding other libraries or issuing detail requests", async () => {
    vi.useFakeTimers();
    const pending: AbortSignal[] = [];
    const fetcher = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      if (String(url).endsWith("/diagnostics")) {
        pending.push(init!.signal!);
        return new Promise<Response>(() => {});
      }
      return String(url).startsWith("/v1/") ? matches([hit("first", "原版说明")]) : matches([hit("second")]);
    });
    const view = await mount(new ApiClient({ fetcher, timeoutMs: 30_000 }), ["eldenring", "convergence"]);
    view.edit("old");
    view.button.click();
    await vi.advanceTimersByTimeAsync(10);
    view.edit("new");
    expect(pending[0]!.aborted).toBe(true);
    view.button.click();
    await vi.advanceTimersByTimeAsync(3100);
    expect(pending[1]!.aborted).toBe(true);
    expect(view.sources.textContent).toContain("2/2");
    expect(view.sources.textContent).toContain("原版说明");
    expect(view.sources.textContent).toContain("暂无可核对的摘录");
    expect(fetcher).toHaveBeenCalledTimes(6);
    view.dispose();
  });

  it("isolates failures and timeouts, queues three at a time and works without Q&A diagnostics", async () => {
    vi.useFakeTimers();
    const calls: AbortSignal[] = [];
    const api = new ApiClient({ fetcher: async (url, init) => {
      calls.push(init!.signal!);
      if (String(url).includes("/bad/")) throw new Error("private server error");
      if (String(url).includes("/empty/")) return matches([]);
      if (String(url).includes("/good/")) return matches([hit("one", "成功命中")]);
      return new Promise<Response>(() => {});
    } });
    const view = await mount(api, ["eldenring", "bad", "empty", "good"], false);
    view.edit("test");
    view.button.click();
    expect(calls).toHaveLength(3);
    await vi.advanceTimersByTimeAsync(10);
    expect(calls).toHaveLength(4);
    expect(view.sources.textContent).toContain("成功命中");
    expect(view.sources.textContent).toContain("未找到相关资料，请试试完整名称。");
    expect(view.sources.textContent).not.toMatch(/private server error|弱匹配/);
    await vi.advanceTimersByTimeAsync(7600);
    expect(calls[0]!.aborted).toBe(true);
    expect(view.sources.textContent).toContain("4/4");
    expect(view.sources.textContent?.match(/查询失败，请稍后重试。/g)).toHaveLength(2);
    view.dispose();
  });

  it("cancels on edits, stop and teardown even if a stale fetch resolves later", async () => {
    const signals: AbortSignal[] = [];
    let finish!: (response: Response) => void;
    const api = new ApiClient({ fetcher: async (_, init) => {
      signals.push(init!.signal!);
      if (signals.length === 2) return matches([hit("new", "新资料")]);
      return new Promise<Response>(resolve => { finish = resolve; });
    } });
    const view = await mount(api);
    view.edit("old");
    view.button.click();
    view.edit("new");
    expect(signals[0]!.aborted).toBe(true);
    expect(view.sources.hidden).toBe(true);
    view.button.click();
    finish(matches([hit("old", "过期资料")]));
    await vi.waitFor(() => expect(view.sources.textContent).toContain("新资料"));
    expect(view.sources.textContent).not.toContain("过期资料");
    view.button.click();
    view.button.click();
    expect(signals[2]!.aborted).toBe(true);
    view.button.click();
    view.dispose();
    expect(signals[3]!.aborted).toBe(true);
    expect(view.sources.querySelector("a")).toBeNull();
  });

  it("blocks an external API base before keywords leave the page", async () => {
    const fetcher = vi.fn<typeof fetch>();
    const view = await mount(new ApiClient({ baseUrl: "https://other.invalid", fetcher }));
    view.edit("private");
    view.button.click();
    await vi.waitFor(() => expect(view.sources.textContent).toContain("查询失败，请稍后重试。"));
    expect(fetcher).not.toHaveBeenCalled();
    view.dispose();
  });
});

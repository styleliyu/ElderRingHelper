import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError, permanentError, temporaryFailure } from "./client";
import { setLocale } from "../i18n";

function response(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("ApiClient", () => {
  it("distinguishes temporary read failures from unavailable or invalid data", () => {
    for (const kind of ["network", "timeout"] as const) {
      expect(temporaryFailure(new ApiClientError("", kind))).toBe(true);
    }
    for (const status of [408, 429, 500, 503, 504]) {
      expect(temporaryFailure(new ApiClientError("", "http", status))).toBe(true);
      expect(permanentError(new ApiClientError("中断", "http", status))).toBe(false);
    }
    for (const status of [400, 403, 404, 409, 422]) {
      expect(temporaryFailure(new ApiClientError("", "http", status))).toBe(false);
      expect(permanentError(new ApiClientError("未收录", "http", status))).toBe("未收录");
    }
    expect(temporaryFailure(new ApiClientError("", "invalid-response", 500))).toBe(false);
    expect(temporaryFailure(new Error())).toBe(false);
    expect(permanentError(new Error("private"))).toBe(false);
  });

  it.each([[1, 8], [7, 8], [9, 9], [10, 10], [12, 12]])(
    "requests room for same-name suggestions across %i selected libraries", async (size, limit) => {
      const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response({ items: [], unavailable: [] }));
      const datasets = Array.from({ length: size }, (_, i) => "book-" + i);
      const client = new ApiClient({ fetcher });
      await client.suggestions("Atlas", datasets, new AbortController().signal);
      const [url, init] = fetcher.mock.calls[0]!;
      expect(url).toBe("/v1/entry-suggestions");
      expect(JSON.parse(String(init?.body))).toEqual({ query: "Atlas", datasets, limit });
    },
  );

  it("binds the native fetch implementation to window", async () => {
    let receiver: unknown;
    const nativeFetch = vi.fn(function (this: unknown) {
      receiver = this;
      return Promise.resolve(response({ status: "ready" }));
    });
    vi.stubGlobal("fetch", nativeFetch);

    try {
      const client = new ApiClient();
      await client.health();
      expect(receiver).toBe(window);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("defaults to the same-origin /v1 surface", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response({ status: "ready" }));
    const client = new ApiClient({ fetcher });
    await client.health();
    expect(fetcher).toHaveBeenCalledWith(
      "/v1/health",
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it("encodes stable entry IDs and query parameters", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response({ status: "found" }));
    const client = new ApiClient({ baseUrl: "http://127.0.0.1:8000/", fetcher });
    await client.entryDetail("er:npc:100/a", new URLSearchParams({ context: "pve" }));
    expect(fetcher.mock.calls[0]?.[0]).toBe(
      "http://127.0.0.1:8000/v1/entries/er%3Anpc%3A100%2Fa/detail?context=pve",
    );
  });

  it("never starts a request that was already cancelled", async () => {
    const controller = new AbortController();
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(response({ status: "ready" }));
    controller.abort();
    await expect(new ApiClient({ fetcher }).health(controller.signal)).rejects.toMatchObject({ kind: "timeout" });
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("lets a cold elemental lookup finish without extending other requests or delaying cancellation", async () => {
    vi.useFakeTimers();
    try {
      const fetcher = vi.fn<typeof fetch>(async () => response({ items: [] }));
      const api = new ApiClient({ fetcher });
      const lookup = api.elementalWeapons("magic");
      const health = api.health();
      vi.advanceTimersByTime(15_000);
      await expect(lookup).resolves.toEqual({ items: [] });
      await expect(health).rejects.toMatchObject({ kind: "timeout" });
      const controller = new AbortController();
      const other = api.elementalWeapons("fire", controller.signal);
      controller.abort();
      expect(fetcher.mock.calls[2]![1]!.signal!.aborted).toBe(true);
      await expect(other).rejects.toMatchObject({ kind: "timeout" });
      const stuck = api.elementalWeapons("holy");
      vi.advanceTimersByTime(30_000);
      await expect(stuck).rejects.toMatchObject({ kind: "timeout" });
    } finally { vi.useRealTimers(); }
  });

  it("retains registry discovery while discarding delayed responses from a previous dataset", async () => {
    const fetcher = vi.fn<typeof fetch>(async () => response({ status: "ready" }));
    const client = new ApiClient({ fetcher });
    const discovery = client.datasets();
    const health = client.health();
    client.setDataset("convergence");
    client.setDataset("eldenring");
    expect(fetcher.mock.calls[1]![1]!.signal!.aborted).toBe(true);
    await expect(health).rejects.toMatchObject({ kind: "timeout" });
    expect(fetcher.mock.calls[0]![1]!.signal!.aborted).toBe(false);
    await expect(discovery).resolves.toHaveProperty("status", "ready");
  });

  it("checks cancellation again after the response body is decoded", async () => {
    const pending = response({});
    const api = new ApiClient({ fetcher: async () => pending });
    vi.spyOn(pending, "json").mockImplementation(async () => {
      api.setDataset("convergence");
      return { status: "ready" };
    });
    await expect(api.health()).rejects.toMatchObject({ kind: "timeout" });
  });

  it("binds comparisons to the current dataset and encodes the whole ID as a single parameter", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => response({ items: [] }));
    const api = new ApiClient({ fetcher });
    await api.datasetComparisons("er:npc:100");
    api.setDataset("convergence");
    await api.datasetComparisons("er:npc:100/a&b#3");
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      "/v1/dataset-comparisons?entity_id=er%3Anpc%3A100",
      "/datasets/convergence/v1/dataset-comparisons?entity_id=er%3Anpc%3A100%2Fa%26b%233",
    ]);
    expect(fetcher.mock.calls[1]?.[1]?.cache).toBe("no-store");
  });

  it("keeps structured HTTP errors distinct from transport errors", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(
      response({ code: "not_found", message: "entry not found" }, 404),
    );
    const client = new ApiClient({ fetcher });
    await expect(client.entryDetail("missing")).rejects.toMatchObject({
      kind: "http",
      status: 404,
      code: "not_found",
    } satisfies Partial<ApiClientError>);
  });

  it.each([
    ["answer_session_expired", 409, "问答授权已过期", "Q&A session expired"],
    ["index_not_ready", 503, "切换资料库", "switch libraries"],
    ["invalid_cursor", 422, "重新搜索", "search again"],
    ["invalid_request", 429, "稍等片刻", "wait a moment"],
    ["internal_error", 500, "稍后重试", "Try again later"],
  ] as const)("maps %s to actionable private errors without discarding retry metadata", async (code, status, zh, en) => {
    const message = "Traceback at D:/private/embeddings score=0.85";
    const client = new ApiClient({ fetcher: async () => response({ code, message, detail: message }, status) });
    try {
      for (const locale of ["zh", "en"] as const) {
        setLocale(locale, false);
        const error = await client.answer({ query: "Moonveil" }).catch(cause => cause as ApiClientError);
        expect(error).toMatchObject({ status, kind: "http", code });
        expect(String(error)).toContain(locale === "zh" ? zh : en);
        expect(String(error)).not.toMatch(/Traceback|private|embeddings|HTTP|score/);
      }
    } finally {
      setLocale("zh", false);
    }
  });

  it.each([
    { dataset_id: "convergence" },
    { schema_version: "unknown" },
    { build_id: "" },
    { items: [{ entity_id: "other" }] },
    { items: [] },
    { items: [{ entity_id: "one" }, { entity_id: "one" }] },
    { missing_ids: ["one"] },
    { missing_ids: ["other"] },
  ])("rejects a mismatched entry summary %j", async overrides => {
    const api = new ApiClient({ fetcher: async () => response({
      schema_version: "entry-summary-v1", dataset_id: "eldenring", build_id: "detail",
      items: [{ entity_id: "one", entity_type: "weapon" }], missing_ids: [],
      ...overrides,
    }) });
    await expect(api.entrySummariesWithMissing(["one"])).rejects.toMatchObject({
      kind: "invalid-response", message: "资料与当前选择不符，请刷新后重试。",
    });
  });

  it("rejects mixed builds across summary batches", async () => {
    let i = 0;
    const api = new ApiClient({ fetcher: async (_, init) => response({
      schema_version: "entry-summary-v1", dataset_id: "eldenring", build_id: String(++i),
      items: [], missing_ids: JSON.parse(String(init?.body)).entity_ids,
    }) });
    await expect(api.entrySummaries(Array.from({ length: 101 }, (_, id) => String(id))))
      .rejects.toMatchObject({ kind: "invalid-response" });
  });

  it("supports an offline public fixture without issuing a request", async () => {
    const fetcher = vi.fn<typeof fetch>();
    const client = new ApiClient({ mode: "fixture", fetcher });
    await expect(client.health()).resolves.toMatchObject({
      status: "ready",
      profile: "local-full",
    });
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("reads the safe integration capability projection", async () => {
    const client = new ApiClient({ mode: "fixture" });
    await expect(client.diagnostics()).resolves.toMatchObject({
      status: "ready",
      profile: "local-full",
      capabilities: { rest: true, mcp_http: true, mcp_stdio: true },
    });
  });

  it("uses the same-origin answering settings contract", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => response({
      provider: "deepseek",
      configured: true,
    }));
    const client = new ApiClient({ fetcher });
    await client.configureAnswering({
      provider: "deepseek",
      model: "deepseek-flash",
      credential: "test-session-value",
      allow_local_text: true,
    });
    expect(fetcher).toHaveBeenLastCalledWith(
      "/v1/settings/answering",
      expect.objectContaining({ method: "PUT", signal: expect.any(AbortSignal) }),
    );
    await client.clearAnsweringSettings();
    expect(fetcher).toHaveBeenLastCalledWith(
      "/v1/settings/answering",
      expect.objectContaining({ method: "DELETE", signal: expect.any(AbortSignal) }),
    );
  });

  it("serves an offline typed detail fixture", async () => {
    const client = new ApiClient({ mode: "fixture" });
    await expect(client.entryDetail("er:weapon:dark-moon-greatsword")).resolves.toMatchObject({
      schema_version: "entry-detail-v1",
      entry: { name_zh: "暗月大剑", detail_kind: "weapon" },
    });
  });

  it("serves matching offline relation and crafting fixtures", async () => {
    const client = new ApiClient({ mode: "fixture" });
    await expect(client.relations("er:character:ranni", new URLSearchParams({ depth: "2" }))).resolves.toMatchObject({
      schema_version: "relation-graph-v1",
      center_entity_id: "er:character:ranni",
      depth: 2,
      total_edges: 4,
    });
    await expect(client.crafting("demo:material:erdleaf-flower", new URLSearchParams({ direction: "outputs" }))).resolves.toMatchObject({
      schema_version: "crafting-links-v1",
      entity_id: "demo:material:erdleaf-flower",
      links: [{ direction: "outputs", product_name_zh: "温热石", quantity: 1, output_quantity: 1 }],
    });
  });
});

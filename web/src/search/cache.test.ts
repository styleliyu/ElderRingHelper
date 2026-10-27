import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureDiagnostics, fixtureSearchResponse } from "../api/fixtures";
import type { SearchRequest, SearchResponse } from "../api/types";
import { SearchCache } from "./cache";

function setup(maxEntries = 20, maxBytes = 5 * 1024 * 1024) {
  let now = 0;
  const cache = new SearchCache(maxEntries, 300_000, maxBytes, () => now);
  const api = new ApiClient({ mode: "fixture" });
  const diagnostics = vi.spyOn(api, "diagnostics").mockResolvedValue(structuredClone(fixtureDiagnostics));
  const search = vi.spyOn(api, "search");
  const run = (query = "moon", refresh = false, signal = new AbortController().signal) => cache.search(api, { query }, signal, refresh);
  return { api, cache, search, diagnostics, run, expire: () => { now = 300_001; } };
}

describe("bounded search memory", () => {
  it("restores appended views only for the same first result cursor and current version", async () => {
    const s = setup();
    const first = await s.run();
    const appended = { ...first, next_cursor: "third" };
    s.cache.saveView("eldenring|moon", appended, first.next_cursor ?? null);
    expect(s.cache.readView("eldenring|moon", first)).toBe(appended);
    expect(s.cache.readView("convergence|moon", first)).toBeUndefined();
    expect(s.cache.readView("eldenring|moon", { ...first, next_cursor: "new-search" })).toBeUndefined();
    s.cache.saveView("eldenring|moon", appended, first.next_cursor ?? null);
    s.expire();
    expect(s.cache.readView("eldenring|moon", first)).toBeUndefined();
  });

  it("reuses successful results but explicitly refreshes and expires", async () => {
    const s = setup();
    const first = await s.run();
    expect(await s.run()).toBe(first);
    expect(s.search).toHaveBeenCalledTimes(1);
    await s.run("moon", true);
    expect(s.search).toHaveBeenCalledTimes(2);
    s.expire();
    await s.run();
    expect(s.search).toHaveBeenCalledTimes(3);
  });

  it.each(["profile", "retrieval", "detail", "unavailable"])("invalidates on %s changes", async (change) => {
    const s = setup();
    await s.run();
    const version = structuredClone(fixtureDiagnostics);
    if (change === "profile") version.profile = null;
    if (change === "retrieval") version.build_id = "new";
    if (change === "detail") version.detail!.build_id = "new";
    if (change === "unavailable") version.detail!.status = "unavailable";
    s.diagnostics.mockResolvedValue(version);
    await s.run();
    expect(s.search).toHaveBeenCalledTimes(2);
  });

  it("requeries when verification fails and does not overwrite good results on refresh failure", async () => {
    const s = setup();
    const good = await s.run();
    s.search.mockRejectedValueOnce(new Error("failure"));
    await expect(s.run("moon", true)).rejects.toThrow("failure");
    expect(await s.run()).toBe(good);
    s.diagnostics.mockRejectedValueOnce(new Error("offline"));
    await s.run();
    expect(s.search).toHaveBeenCalledTimes(3);
  });

  it("evicts least recently used entries and oversized responses", async () => {
    const s = setup(2);
    await s.run("a"); await s.run("b"); await s.run("a"); await s.run("c"); await s.run("b");
    expect(s.search).toHaveBeenCalledTimes(4);
    const small = setup(20, 10);
    await small.run(); await small.run();
    expect(small.search).toHaveBeenCalledTimes(2);
  });

  it("shares requests and one subscriber cancellation does not cancel another", async () => {
    const s = setup();
    let resolve!: (value: SearchResponse) => void;
    s.search.mockImplementation(() => new Promise((done) => { resolve = done; }));
    const controller = new AbortController();
    const a = s.run("moon", false, controller.signal);
    const rejected = expect(a).rejects.toMatchObject({ name: "AbortError" });
    const b = s.run();
    await vi.waitFor(() => expect(s.search).toHaveBeenCalledTimes(1));
    controller.abort();
    await rejected;
    resolve(fixtureSearchResponse({ query: "moon" }));
    await b;
    await s.run();
    expect(s.search).toHaveBeenCalledTimes(1);
  });

  it("does not cache a cancelled request even if its transport ignores abort", async () => {
    const s = setup();
    let resolve!: (value: SearchResponse) => void;
    s.search.mockImplementationOnce(() => new Promise((done) => { resolve = done; }));
    const controller = new AbortController();
    const pending = s.run("moon", false, controller.signal);
    const rejected = expect(pending).rejects.toMatchObject({ name: "AbortError" });
    await vi.waitFor(() => expect(s.search).toHaveBeenCalledTimes(1));
    controller.abort(); await rejected;
    resolve(fixtureSearchResponse({ query: "moon" }));
    await s.run();
    expect(s.search).toHaveBeenCalledTimes(2);
  });

  it("keys all filters, page cursors and order independently", async () => {
    const s = setup();
    const signal = new AbortController().signal;
    const variations: Partial<SearchRequest>[] = [{}, { cursor: "page2" }, { content_scope: "dlc" }, { entity_types: ["weapon"] }, { filters: { stat_min: 0 } }, { stat_context: "pvp" }];
    for (const extra of variations) {
      await s.cache.search(s.api, { query: "moon", ...extra }, signal);
    }
    expect(s.search).toHaveBeenCalledTimes(6);
  });
});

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
  it("rejects a stale diagnostics result after navigation clears the cache", async () => {
    const s = setup();
    let finish!: () => void;
    s.diagnostics.mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve(fixtureDiagnostics);
    }));
    const lookup = s.run();
    s.cache.clear();
    s.api.setDataset("sample");
    finish();
    await expect(lookup).rejects.toMatchObject({ name: "AbortError" });
    expect(s.search).not.toHaveBeenCalled();
  });

  it("prevents a delayed version probe from evicting more recent data", async () => {
    const s = setup();
    let finish!: () => void;
    s.diagnostics.mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve({ ...fixtureDiagnostics, build_id: "old" });
    }));
    const earlier = s.run();
    const latest = await s.run();
    finish();
    await expect(earlier).rejects.toMatchObject({ name: "AbortError" });
    expect(await s.run()).toBe(latest);
    expect(s.search).toHaveBeenCalledTimes(1);
  });

  it("allows a delayed matching version to reuse current data until an explicit clear", async () => {
    const s = setup();
    for (const clear of [false, true]) {
      let finish!: () => void;
      s.diagnostics.mockImplementationOnce(() => new Promise(resolve => {
        finish = () => resolve(fixtureDiagnostics);
      }));
      const earlier = s.run();
      if (clear) s.cache.clear();
      const latest = await s.run();
      finish();
      if (clear) await expect(earlier).rejects.toMatchObject({ name: "AbortError" });
      else expect(await earlier).toBe(latest);
    }
    expect(s.search).toHaveBeenCalledTimes(2);
  });

  it("lets a newer version supersede an older concurrent check that completes first", async () => {
    const s = setup();
    s.diagnostics.mockResolvedValueOnce(fixtureDiagnostics)
      .mockResolvedValue({ ...fixtureDiagnostics, build_id: "updated" });
    const update = { ...fixtureSearchResponse({ query: "moon" }), build_id: "updated" };
    s.search.mockResolvedValueOnce(fixtureSearchResponse({ query: "moon" })).mockResolvedValue(update);
    const early = s.run();
    const late = s.run();
    await expect(early).rejects.toMatchObject({ name: "AbortError" });
    expect(await late).toBe(update);
    expect(await s.run()).toBe(update);
    expect(s.search).toHaveBeenCalledTimes(2);
  });

  it("discards pre-update requests even when a rollback reuses the same build id", async () => {
    const s = setup();
    let finish!: () => void;
    const base = fixtureSearchResponse({ query: "moon" });
    s.search.mockImplementationOnce(() => new Promise(resolve => { finish = () => resolve(base); }));
    const stale = s.run();
    await vi.waitFor(() => expect(s.search).toHaveBeenCalledTimes(1));
    s.diagnostics.mockResolvedValueOnce({ ...fixtureDiagnostics, detail: { status: "ready", build_id: "new" } });
    const updated = await s.run();
    s.cache.saveView("eldenring|moon", updated, updated.next_cursor ?? null);
    const rollback = await s.run();
    finish();
    await expect(stale).rejects.toMatchObject({ name: "AbortError" });
    expect(s.cache.readView("eldenring|moon", rollback)).toBeUndefined();
    expect(await s.run()).toBe(rollback);
    expect(s.search).toHaveBeenCalledTimes(3);
  });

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

  it("keeps recent first pages hot after twenty searches with appended views", async () => {
    const s = setup();
    for (let i = 0; i < 20; i++) {
      const first = await s.run("query-" + i);
      s.cache.saveView("eldenring|" + i, { ...first, next_cursor: "third" }, first.next_cursor ?? null);
    }
    for (let i = 0; i < 3; i++) {
      const page = await s.run("query-19");
      expect(s.cache.readView("eldenring|19", page)?.next_cursor).toBe("third");
    }
    expect(s.search).toHaveBeenCalledTimes(20);
    expect(s.cache.readView("eldenring|0", await s.run("query-0"))).toBeUndefined();
    expect(s.search).toHaveBeenCalledTimes(21);
  });

  it("shares one byte budget across first pages and appended views, dropping stale oversized replacements", async () => {
    const first = fixtureSearchResponse({ query: "moon" });
    const budget = new TextEncoder().encode(JSON.stringify(first)).byteLength + 512;
    const s = setup(20, budget);
    await s.run();
    s.cache.saveView("moon", first, first.next_cursor ?? null);
    expect(s.cache.readView("moon", first)).toBe(first);
    const next = await s.run();
    expect(s.cache.readView("moon", first)).toBeUndefined();
    expect(await s.run()).toBe(next);
    expect(s.search).toHaveBeenCalledTimes(2);
    s.cache.saveView("moon", first, first.next_cursor ?? null);
    s.cache.saveView("moon", { ...first, next_cursor: "x".repeat(budget) }, first.next_cursor ?? null);
    expect(s.cache.readView("moon", first)).toBeUndefined();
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

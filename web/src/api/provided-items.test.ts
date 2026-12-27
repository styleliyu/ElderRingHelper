import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import {
  matchesProvidedItems, type ProvidedAcquisition, type ProvidedItem, type ProvidedItems, type ProvidedItemsQuery,
} from "./provided-items";

const owner = "er:npc:1", build = "detail-1";
const record: ProvidedAcquisition = {
  acquisition_id: "lot:1", member_id: "er:weapon:11", source_member_id: owner,
  method: "enemy_drop", location: "First camp", location_zh: "营地", has_conditions: null,
};
const item: ProvidedItem = {
  entity_id: "er:weapon:10", entity_type: "weapon", name: "试作武器", name_en: null, acquisitions: [record],
};
const second: ProvidedItem = {
  entity_id: "er:goods:2", entity_type: "material", name: "材料", name_en: "Material",
  acquisitions: [{ ...record, acquisition_id: "lot:2", member_id: "er:goods:2", method: "merchant" }],
};
const page: ProvidedItems = {
  dataset_id: "eldenring", build_id: build, entity_id: owner, availability: "available",
  total: 1, record_total: 1, methods: { enemy_drop: 1 }, next_cursor: null, items: [item],
};
const valid = (data: unknown, query: ProvidedItemsQuery = { limit: 20 }) =>
  matchesProvidedItems(data, "eldenring", owner, build, query);

describe("provided item response", () => {
  it("uses the owner's one-hop endpoint and validates against the query snapshot and current build", async () => {
    const result = { ...page, total: 2, record_total: 2, methods: { enemy_drop: 2 } };
    const fetcher = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(result)));
    const api = new ApiClient({ fetcher });
    const query: ProvidedItemsQuery = { method: "enemy_drop", cursor: "page2", limit: 1 };
    const pending = api.providedItems(owner, build, query);
    query.method = "merchant";
    await expect(pending).resolves.toEqual(result);
    expect(fetcher.mock.calls[0]?.[0]).toBe(
      "/v1/entries/er%3Anpc%3A1/provided-items?limit=1&method=enemy_drop&cursor=page2",
    );
    await expect(api.providedItems(owner, build, query)).rejects.toMatchObject({ kind: "invalid-response" });
    await expect(api.providedItems(owner, "other", { limit: 1, cursor: "page2" }))
      .rejects.toMatchObject({ kind: "invalid-response" });
    const aborted = AbortSignal.abort();
    await expect(api.providedItems(owner, build, query, aborted)).rejects.toMatchObject({ kind: "timeout" });
    expect(fetcher).toHaveBeenCalledTimes(3);
  });

  it("distinguishes articles, methods, exact acquisitions and actual source and item members", () => {
    const acquisitions: ProvidedAcquisition[] = [
      record, { ...record, acquisition_id: "lot:3", location: null, has_conditions: false },
      { ...record, acquisition_id: "shop:1", method: "merchant", source_member_id: "er:npc:2", has_conditions: true },
    ];
    expect(valid({ ...page, items: [{ ...item, acquisitions }], record_total: 3,
      methods: { enemy_drop: 1, merchant: 1 } })).toBe(true);
    expect(valid({ ...page, methods: { merchant: 4, enemy_drop: 1 } }, { limit: 20, method: "enemy_drop" })).toBe(true);
    expect(valid({ ...page, items: [{ ...item, acquisitions: [{ ...record, method: "boss_reward" }] }],
      methods: { boss_reward: 1 } }, { limit: 20, method: "boss_reward" })).toBe(true);
  });

  it("accepts filtered empty counts and requires denied or inapplicable responses to disclose no matches", () => {
    const empty = { ...page, availability: "empty", total: 0, record_total: 0, items: [] };
    const filter = { limit: 20, method: "merchant" } as const;
    expect(valid(empty, filter)).toBe(true);
    expect(valid(empty)).toBe(false);
    for (const availability of ["no_data", "not_applicable"]) {
      expect(valid({ ...empty, availability }, filter)).toBe(false);
      expect(valid({ ...empty, availability, methods: {} })).toBe(true);
    }
  });

  it("binds the response to the original library, current owner, build, filter, and page", () => {
    const first = { ...page, total: 2, record_total: 2, methods: { enemy_drop: 1, merchant: 1 }, next_cursor: "next" };
    const last = { ...first, next_cursor: null, items: [second] };
    expect(valid(first, { limit: 1 })).toBe(true);
    expect(valid(last, { limit: 1, cursor: "next" })).toBe(true);
    expect(valid(last, { limit: 1 })).toBe(false);
    expect(valid(first, { limit: 1, cursor: "next" })).toBe(false);
    expect(valid(first, { limit: 2 })).toBe(false);
    expect(valid({ ...first, next_cursor: "not/opaque" }, { limit: 1 })).toBe(false);
    expect(valid(page, { limit: 1, cursor: "stale" })).toBe(false);
    expect(valid(page, { limit: 1, method: "merchant" })).toBe(false);
    expect(matchesProvidedItems({ ...page, dataset_id: "convergence" }, "convergence", owner, build, { limit: 1 }))
      .toBe(false);
    for (const limit of [0, 51, 0.5, Infinity]) expect(valid(page, { limit })).toBe(false);
  });

  it.each([
    { entity_id: "er:npc:other" }, { dataset_id: "other" }, { build_id: "old" }, { availability: "empty" },
    { items: [] }, { items: null }, { total: -1 }, { total: "1" }, { total: Number.MAX_SAFE_INTEGER + 1 },
    { next_cursor: "more" }, { record_total: 0 }, { record_total: 2 }, { methods: null }, { methods: [] },
    { methods: { enemy_drop: -1 } }, { methods: { merchant: 1 } }, { methods: { enemy_drop: 1, pickup: 0 } },
    { methods: { enemy_drop: 2 } }, { methods: { enemy_drop: 1, merchant: 1 } },
  ])("rejects wrong identity, totals or facets %#", change => {
    expect(valid({ ...page, ...change })).toBe(false);
  });

  it("rejects repeated records and members assigned to multiple articles", () => {
    const pair = { ...page, total: 2, record_total: 2, methods: { enemy_drop: 2 } };
    const other = { ...item, entity_id: "er:weapon:20" };
    expect(valid({ ...pair, items: [item, item] })).toBe(false);
    expect(valid({ ...pair, items: [item, other] })).toBe(false);
    expect(valid({ ...pair, items: [item, { ...other, acquisitions: [{ ...record, acquisition_id: "lot:2" }] }] }))
      .toBe(false);
    for (const change of [{ member_id: item.entity_id }, { source_member_id: record.member_id }]) {
      const acquisitions = [{ ...record, member_id: "er:weapon:21", acquisition_id: "lot:2", ...change }];
      expect(valid({ ...pair, items: [{ ...other, acquisitions }, item] })).toBe(false);
    }
    expect(valid({ ...page, record_total: 2, items: [{ ...item, acquisitions: [record, record] }] })).toBe(false);
  });

  it("rejects non-acquisitions, missing bindings, unsafe labels and malformed payloads without throwing", () => {
    for (const data of [null, false, [], {}, undefined]) expect(valid(data)).toBe(false);
    for (const change of [{ entity_id: owner }, { entity_type: "boss" }, { name: "" }, { name_en: 0 },
      { name: "file:///private" }, { acquisitions: [] }, { acquisitions: {} }, { acquisitions: [null] }]) {
      expect(valid({ ...page, items: [{ ...item, ...change }] })).toBe(false);
    }
    for (const change of [{ method: "quest_reward" }, { method: "chest" }, { method: "unknown" },
      { acquisition_id: null }, { acquisition_id: "bad?anchor=x" }, { acquisition_id: "x".repeat(193) },
      { member_id: owner }, { member_id: "" }, { source_member_id: item.entity_id }, { source_member_id: null },
      { has_conditions: 0 }, { location: "<script>" }, { location_zh: [] }]) {
      const acquisitions = [{ ...record, ...change }];
      expect(valid({ ...page, items: [{ ...item, acquisitions }] })).toBe(false);
    }
  });
});

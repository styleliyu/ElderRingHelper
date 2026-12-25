import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureSearchResponse } from "../api/fixtures";
import type { PlayerSearchResponse } from "../api/types";
import { mountComparison } from "../compare";
import { mountSearchPage } from "./page";

const thumbnail = "/datasets/sample/media/entry-images/ei-demo/thumb/1.webp";
const result = {
  group_id: "group:one", entity_id: "er:weapon:1", article_entity_id: "er:weapon:2",
  entity_type: "weapon", display_name: "寒冷大剑", article_name: "大剑", name_en: "Greatsword",
  disambiguation_hint: "短柄", equipment_hint: { weight: 0 },
  image: {
    thumbnail: { url: thumbnail, width: 160, height: 160 },
    detail: { url: thumbnail.replace("/thumb/", "/detail/"), width: 1024, height: 1024 },
  },
  matching_configurations: [{ entity_name: "寒冷大剑", affinity: "cold", upgrade_level: 0, context: "pve",
    branches: [0], values: { requirements: { strength: 12 } } }],
};

function playerResponse(): PlayerSearchResponse {
  return {
    schema_version: "fixture", build_id: "build-1", status: "ok", total: 1,
    groups: [{ name: "weapon", total: 1, results: [{ ...result, mod_diff: "modified" }] }],
    weak_results: [{ group_id: "weak", entity_id: "er:weapon:3", display_name: "长剑", entity_type: "weapon", hit_channels: ["fuzzy"] }],
    ordered_result_ids: [result.entity_id],
    query_conditions: { applied: [{ id: "condition:1", label: "力量 12" }] },
    facet_scope: "strong_matches", facets: { weapon_types: [{ value: "3", count: 1 }] },
  };
}

function transport(body: unknown) {
  return vi.fn<typeof fetch>(async input => {
    const url = String(input);
    if (url.endsWith("/v1/catalog")) return Response.json({ total: 0, offset: 0, limit: 30, items: [], facets: {} });
    if (url.endsWith("/v1/search?view=player")) return Response.json(body);
    throw new Error("Unexpected route " + url);
  });
}

describe("player search responses", () => {
  it("requests the player view without altering search body or dataset", async () => {
    const fetcher = transport(playerResponse());
    const api = new ApiClient({ datasetId: "sample", fetcher });
    const body = { query: "大剑", cursor: "page-2", include_facets: false };
    await api.search(body);
    expect(fetcher).toHaveBeenCalledWith("/datasets/sample/v1/search?view=player",
      expect.objectContaining({ method: "POST", body: JSON.stringify(body) }));
  });

  it("preserves article actions, thumbnail, disambiguation, matching stats and fuzzy suggestions", async () => {
    const api = new ApiClient({ datasetId: "sample", fetcher: transport(playerResponse()) });
    const root = document.createElement("div");
    const resultActions = vi.fn(() => document.createElement("button"));
    const dispose = mountSearchPage(root, {
      api, resultActions, query: new URLSearchParams({ q: "大剑" }), navigate: vi.fn(), currentUrl: () => "/ui/",
    });
    try {
      await vi.waitFor(() => expect(root.querySelector(".result-link")?.textContent).toBe("大剑"));
      expect(root.querySelector(".result-link")?.getAttribute("href")).toBe("#/entry/er%3Aweapon%3A2");
      expect(root.querySelector(".entry-thumbnail img")?.getAttribute("src")).toBe(thumbnail);
      expect(root.querySelector(".result-name-en")?.textContent).toBe("Greatsword");
      expect(root.querySelector(".mod-diff-badge--modified")).not.toBeNull();
      expect(root.querySelector(".catalog-result-hint")?.textContent).toContain("短柄");
      expect(root.querySelector(".automatic-conditions")?.textContent).toContain("力量 12");
      expect(root.querySelector("details.result-matched-configuration")?.textContent).toContain("力量需求 12");
      expect(root.querySelector(".weak-results")?.textContent).toContain("你是否想找");
      expect(resultActions).toHaveBeenCalledWith("er:weapon:2", "大剑", "weapon");
    } finally { dispose(); }
  });

  it("supports the comparison picker without full ranking metadata", async () => {
    const api = new ApiClient({ datasetId: "sample", fetcher: transport(playerResponse()) });
    const host = document.createElement("div");
    const dispose = mountComparison(host, api, {
      slots: [null, null], defaultDataset: "sample", datasets: [{ id: "sample", label: "样例", available: true }],
    });
    try {
      const input = host.querySelector<HTMLInputElement>('[data-compare-side="left"] .compare-picker__input')!;
      input.value = "大剑";
      input.dispatchEvent(new Event("input"));
      await vi.waitFor(() => expect(host.querySelector(".compare-picker__option")?.textContent).toContain("大剑"));
      expect(host.querySelector(".compare-picker__meta")?.textContent).toContain("短柄");
    } finally { dispose(); }
  });

  it("accepts a legacy full server response and the offline fixture", async () => {
    const body = { query: "暗月" };
    const legacy = fixtureSearchResponse(body);
    const fetcher = transport(legacy);
    const api = new ApiClient({ fetcher });
    const fixture = new ApiClient({ mode: "fixture", fetcher });
    expect((await api.search(body)).groups).toEqual(legacy.groups);
    expect((await fixture.search(body)).groups).toEqual(legacy.groups);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});

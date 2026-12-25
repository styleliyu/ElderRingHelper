import { describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { SearchResponse } from "../api/types";
import type { CatalogResponse } from "./catalog";
import { mountSearchPage } from "./page";
import { SearchCache } from "./cache";

function makeSearchResp(overrides: Partial<SearchResponse> = {}): SearchResponse {
  return {
    schema_version: "p1-search-v1",
    build_id: "p1-d-test",
    status: "ok",
    request: { query: "血" },
    query_plan: {},
    total: 2,
    group_totals: { weapon: 2 },
    groups: [
      {
        name: "weapon",
        total: 2,
        results: [
          {
            group_id: "w1",
            entity_id: "er:weapon:1",
            entity_type: "weapon",
            display_name: "尸山血海",
            score: 1,
            channels: ["exact"],
            matched_fields: ["name_zh"],
            reasons: [],
            variants: [],
            evidence: [],
          },
        ],
      },
    ],
    weak_total: 0,
    weak_results: [],
    next_cursor: "cur-2",
    facets: {
      types: [{ value: "weapon", count: 2 }],
      weapon_types: [{ value: "13", count: 2 }],
      effects: [{ value: "bleed", count: 2 }],
    },
    facet_scope: "strong_matches",
    ...overrides,
  };
}

describe("Batch D: dynamic search facets, cursor preservation, and zero-count revocation", () => {
  it("requests include_facets=true on first page, false on next page, and preserves first-page facets across merge and cache", async () => {
    const searchMock = vi.fn()
      .mockResolvedValueOnce(makeSearchResp({ next_cursor: "cur-2" }))
      .mockResolvedValueOnce(makeSearchResp({
        next_cursor: null,
        facets: null,
        facet_scope: null,
        groups: [
          {
            name: "weapon",
            total: 2,
            results: [
              {
                group_id: "w2",
                entity_id: "er:weapon:2",
                entity_type: "weapon",
                display_name: "血河二号",
                score: 0.9,
                channels: ["exact"],
                matched_fields: ["name_zh"],
                reasons: [],
                variants: [],
                evidence: [],
              },
            ],
          },
        ],
      }));
    const catalogMock = vi.fn().mockResolvedValue({
      total: 99,
      offset: 0,
      limit: 1,
      items: [{ id: "er:weapon:99", name: "目录独有物品", type: "weapon", dlc: 0 }],
      facets: { weapon_types: [{ value: "13", count: 99 }] },
      numeric_fields: { weapon: ["weight"] },
      category_labels: {},
    } satisfies CatalogResponse);
    const diagnosticsMock = vi.fn().mockResolvedValue({
      schema_version: "1",
      build_id: "p1-d-test",
      status: "ready",
      profile: "local-full",
      detail: { status: "ready", build_id: "p5-d-test" },
      retrieval: {},
      answering: {},
      capabilities: { rest: true, detail: true, ui_enabled: true, ui_available: true, mcp_enabled: false, mcp_http: false, mcp_stdio: false },
    });

    const host = document.createElement("div");
    document.body.append(host);
    const cache = new SearchCache();
    const dispose = mountSearchPage(host, {
      api: { datasetId: "eldenring", search: searchMock, catalog: catalogMock, diagnostics: diagnosticsMock } as unknown as ApiClient,
      query: new URLSearchParams("q=血&type=weapon"),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/#search",
      cache,
    });

    await vi.waitFor(() => expect(host.textContent).toContain("刀 (2)"));
    expect(searchMock.mock.calls[0]![0]).toMatchObject({ include_facets: true });
    await vi.waitFor(() => expect(host.querySelector(".numeric-shortcuts button")).not.toBeNull());
    expect(catalogMock.mock.calls[0]![0]).toMatchObject({ limit: 1, offset: 0 });
    expect(host.textContent).not.toContain("目录独有物品");
    // Metadata fetch must NOT overwrite dynamic strong-match count (2) with catalog global count (99)!
    expect(host.textContent).not.toContain("刀 (99)");

    // Click Load More -> next page sends include_facets=false and preserves first-page dynamic facets!
    host.querySelector<HTMLButtonElement>(".pagination button")!.click();
    await vi.waitFor(() => expect(searchMock).toHaveBeenCalledTimes(2));
    expect(searchMock.mock.calls[1]![0]).toMatchObject({ cursor: "cur-2", include_facets: false });
    expect(host.textContent).toContain("刀 (2)");
    expect(host.textContent).toContain("血河二号");
    expect(catalogMock).toHaveBeenCalledOnce();

    dispose();
    host.remove();
  });

  it("shows explicit unavailable notice when search returns facet_scope=unavailable", async () => {
    const searchMock = vi.fn().mockResolvedValue(
      makeSearchResp({ facets: null, facet_scope: "unavailable", next_cursor: null }),
    );
    const host = document.createElement("div");
    document.body.append(host);
    const dispose = mountSearchPage(host, {
      api: { datasetId: "eldenring", search: searchMock } as unknown as ApiClient,
      query: new URLSearchParams("q=血"),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/#search",
    });

    await vi.waitFor(() => expect(host.querySelector(".filter-notice")?.textContent).toContain("暂不可用"));
    dispose();
    host.remove();
  });

  it("re-renders updated dynamic facet counts when catalog filters change (no permanent facet cache)", async () => {
    const catalogMock = vi.fn()
      .mockResolvedValueOnce({
        total: 10,
        offset: 0,
        limit: 30,
        items: [{ id: "er:weapon:1", name: "长剑", type: "weapon", dlc: 0 }],
        facets: { weapon_types: [{ value: "3", count: 10 }], effects: [{ value: "bleed", count: 4 }] },
      } satisfies CatalogResponse)
      .mockResolvedValueOnce({
        total: 4,
        offset: 0,
        limit: 30,
        items: [{ id: "er:weapon:1", name: "长剑", type: "weapon", dlc: 0 }],
        facets: { weapon_types: [{ value: "3", count: 4 }], effects: [{ value: "bleed", count: 4 }] },
      } satisfies CatalogResponse);

    const host = document.createElement("div");
    document.body.append(host);
    const dispose = mountSearchPage(host, {
      api: { datasetId: "eldenring", catalog: catalogMock, search: vi.fn() } as unknown as ApiClient,
      query: new URLSearchParams("type=weapon"),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/#search",
    });

    await vi.waitFor(() => expect(host.textContent).toContain("直剑 (10)"));
    expect(catalogMock.mock.calls[0]![0]).toMatchObject({ limit: 30, offset: 0 });
    host.querySelector<HTMLInputElement>('input[name="effects"][value="bleed"]')!.click();
    await vi.waitFor(() => expect(host.textContent).toContain("直剑 (4)"));
    dispose();
    host.remove();
  });
});

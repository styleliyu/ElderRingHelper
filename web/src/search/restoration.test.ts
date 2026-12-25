import { afterEach, expect, it, vi } from "vitest";

import { ApiClientError } from "../api/client";
import { fixtureDiagnostics, fixtureSearchResponse } from "../api/fixtures";
import type { ScopeCapability, SearchRequest } from "../api/types";
import { SavedLibrary, savedSearch } from "../saved";
import type { CatalogResponse } from "./catalog";
import { SearchCache } from "./cache";
import { mountSearchPage } from "./page";

const unsupported: ScopeCapability = { supported: false, status: "unsupported", supported_scopes: ["all"] };
const page: CatalogResponse = {
  total: 60, offset: 0, limit: 30, items: [{ id: "weapon", name: "大剑", type: "weapon", dlc: null }],
  facets: {}, scope_adjusted: true, scope_capability: unsupported, effective_scope: "all",
};

afterEach(() => { localStorage.clear(); document.body.replaceChildren(); });

it("snapshots only appended rows, resumes the next cursor on return and resets on a successful refresh", async () => {
  const root = document.createElement("div"); document.body.append(root);
  const cache = new SearchCache();
  const save = vi.spyOn(cache, "saveView");
  const search = vi.fn(async (body: SearchRequest) => {
    const page = fixtureSearchResponse(body);
    const id = body.cursor ?? "first";
    const row = { ...page.groups[0]!.results[0]!, entity_id: id, group_id: id, article_entity_id: id };
    return { ...page, total: 3, groups: [{ name: row.entity_type, total: 3, results: [row] }],
      ordered_result_ids: [id], weak_results: [], weak_total: 0,
      next_cursor: id === "first" ? "second" : id === "second" ? "third" : null };
  });
  const mount = () => mountSearchPage(root, {
    api: { search, diagnostics: async () => fixtureDiagnostics }, cache,
    query: new URLSearchParams("q=blade"), navigate: vi.fn(), currentUrl: () => "",
  });
  const loaded = (n: number) => vi.waitFor(() => expect(root.querySelectorAll(".result-groups .result-link")).toHaveLength(n));
  const click = (selector: string) => root.querySelector<HTMLButtonElement>(selector)!.click();
  let dispose = mount();
  try {
    await loaded(1);
    expect(save).not.toHaveBeenCalled();
    click(".pagination button"); await loaded(2);
    expect(save).toHaveBeenCalledOnce();
    dispose(); dispose = mount(); await loaded(2);
    expect(search).toHaveBeenCalledTimes(2);
    click(".pagination button"); await loaded(3);
    expect(search.mock.calls.at(-1)?.[0].cursor).toBe("third");
    search.mockRejectedValueOnce(new ApiClientError("timeout", "timeout"));
    click("[data-action=refresh-search]");
    await vi.waitFor(() => expect(root.textContent).toContain("检索超时"));
    dispose(); dispose = mount(); await loaded(3);
    click("[data-action=refresh-search]"); await loaded(1);
    dispose(); dispose = mount(); await loaded(1);
    expect(save).toHaveBeenCalledTimes(2);
    expect(search).toHaveBeenCalledTimes(5);
  } finally { dispose(); }
});

it("normalizes known unsupported scopes in the URL before restoring saved filters", async () => {
  const root = document.createElement("div");
  const replace = vi.fn();
  const catalog = vi.fn().mockResolvedValue({ ...page, scope_adjusted: false });
  const dispose = mountSearchPage(root, {
    api: { catalog, search: vi.fn() }, query: new URLSearchParams("scope=dlc&type=weapon"),
    navigate: vi.fn(), replaceNavigate: replace, currentUrl: () => "", scopeCapability: unsupported,
  });
  try {
    await Promise.resolve();
    expect(catalog.mock.calls[0]?.[0].scope).toBe("all");
    expect(replace).toHaveBeenCalledWith("#/search?type=weapon");
    expect(root.querySelector(".scope-adjustment-banner")).not.toBeNull();
  } finally { dispose(); }
});

it("never reintroduces discarded scope on the next catalog page", async () => {
  const root = document.createElement("div"); document.body.append(root);
  const navigate = vi.fn();
  const catalog = vi.fn().mockResolvedValue(page);
  const dispose = mountSearchPage(root, {
    api: { catalog, search: vi.fn() }, query: new URLSearchParams("scope=dlc"),
    navigate, replaceNavigate: vi.fn(), currentUrl: () => "",
  });
  try {
    await vi.waitFor(() => expect(root.querySelector(".catalog-pagination")).not.toBeNull());
    root.querySelectorAll<HTMLButtonElement>(".catalog-pagination button")[1]!.click();
    expect(navigate.mock.calls.at(-1)?.[0]).toBe("#/search?offset=30");
    expect(catalog.mock.calls.at(-1)?.[0]).toMatchObject({ scope: "all", offset: 30 });
  } finally { dispose(); }
});

it("keeps the saved indicator and cursor request bound to the effective search scope", async () => {
  const root = document.createElement("div"); document.body.append(root);
  const library = new SavedLibrary();
  library.set("eldenring", savedSearch(new URLSearchParams("q=大剑")), true);
  const search = vi.fn(async (body: SearchRequest) => ({
    ...fixtureSearchResponse(body), scope_adjusted: true, scope_capability: unsupported, next_cursor: "next",
  }));
  const dispose = mountSearchPage(root, {
    api: { search }, query: new URLSearchParams("q=大剑&scope=dlc"),
    navigate: vi.fn(), replaceNavigate: vi.fn(), currentUrl: () => "", library,
  });
  try {
    await vi.waitFor(() => expect(root.querySelector(".pagination button")).not.toBeNull());
    expect(root.querySelector(".search-actions .save-toggle")?.getAttribute("aria-pressed")).toBe("true");
    expect(root.querySelector(".selected-filters")?.textContent).not.toContain("DLC");
    root.querySelector<HTMLButtonElement>(".pagination button")!.click();
    expect(search.mock.calls.at(-1)?.[0]).toMatchObject({ content_scope: "all", cursor: "next" });
  } finally { dispose(); }
});

it("rechecks the saved indicator after falling back from a bookmarked visual query", async () => {
  const root = document.createElement("div");
  const library = new SavedLibrary();
  library.set("eldenring", savedSearch(new URLSearchParams("q=大剑")), true);
  const search = vi.fn(async (body: SearchRequest) => fixtureSearchResponse(body));
  const dispose = mountSearchPage(root, {
    api: { search }, query: new URLSearchParams("q=大剑&mode=visual"), visualAvailable: Promise.resolve(false),
    navigate: vi.fn(), replaceNavigate: vi.fn(), currentUrl: () => "", library,
  });
  try {
    await vi.waitFor(() => expect(search).toHaveBeenCalledOnce());
    expect(root.querySelector(".search-actions .save-toggle")?.getAttribute("aria-pressed")).toBe("true");
  } finally { dispose(); }
});

it("cancels a previous catalog facet lookup and ignores its late fallback on a new search", async () => {
  const root = document.createElement("div"); document.body.append(root);
  let finish!: (data: CatalogResponse) => void;
  const catalog = vi.fn().mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValue({ ...page, facets: {}, numeric_fields: {} });
  const search = vi.fn(async (body: SearchRequest) => ({
    ...fixtureSearchResponse(body),
    ...(body.query === "新" ? { facet_scope: "strong_matches" as const, facets: { weapon_types: [{ value: "13", count: 2 }] } } : {}),
  }));
  const dispose = mountSearchPage(root, {
    api: { search, catalog }, query: new URLSearchParams("q=旧&type=weapon"), navigate: vi.fn(), currentUrl: () => "",
  });
  try {
    await vi.waitFor(() => expect(catalog).toHaveBeenCalledTimes(1));
    expect(catalog.mock.calls[0]?.[0]).toMatchObject({ limit: 30, offset: 0 });
    root.querySelector<HTMLInputElement>("[name=query]")!.value = "新";
    root.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(root.textContent).toContain("刀 (2)"));
    expect(catalog.mock.calls[1]?.[0]).toMatchObject({ limit: 1, offset: 0 });
    finish({ ...page, facets: { weapon_types: [{ value: "13", count: 987 }] } });
    await Promise.resolve();
    expect(root.textContent).not.toContain("刀 (987)");
    expect(catalog.mock.calls[0]?.[1].aborted).toBe(true);
  } finally { dispose(); }
});

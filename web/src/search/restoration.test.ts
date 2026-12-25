import { afterEach, expect, it, vi } from "vitest";

import { fixtureSearchResponse } from "../api/fixtures";
import type { ScopeCapability, SearchRequest } from "../api/types";
import { SavedLibrary, savedSearch } from "../saved";
import type { CatalogResponse } from "./catalog";
import { mountSearchPage } from "./page";

const unsupported: ScopeCapability = { supported: false, status: "unsupported", supported_scopes: ["all"] };
const page: CatalogResponse = {
  total: 60, offset: 0, limit: 30, items: [{ id: "weapon", name: "大剑", type: "weapon", dlc: null }],
  facets: {}, scope_adjusted: true, scope_capability: unsupported, effective_scope: "all",
};

afterEach(() => { localStorage.clear(); document.body.replaceChildren(); });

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
    root.querySelector<HTMLInputElement>("[name=query]")!.value = "新";
    root.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(root.textContent).toContain("刀 (2)"));
    finish({ ...page, facets: { weapon_types: [{ value: "13", count: 987 }] } });
    await Promise.resolve();
    expect(root.textContent).not.toContain("刀 (987)");
    expect(catalog.mock.calls[0]?.[1].aborted).toBe(true);
  } finally { dispose(); }
});

import { afterEach, expect, it, vi } from "vitest";

import { ApiClientError } from "../api/client";
import { fixtureSearchResponse } from "../api/fixtures";
import { setLocale } from "../i18n";
import type { CatalogResponse } from "./catalog";
import { mountSearchPage } from "./page";
import { parseSearchState, searchHash } from "./state";
import { attachSuggestions } from "./suggestions";

const page: CatalogResponse = {
  total: 61, offset: 0, limit: 30,
  category_counts: { all: 90, weapons: 67, armor: 23 }, type_counts: { weapon: 67, armor: 23 },
  numeric_fields: { weapon: ["weight"] },
  facets: { acquisition_types: [{ value: "merchant", count: 26 }] },
  items: [{ id: "er:weapon:1", type: "weapon", name: "霜刃", name_en: "Blade of Frost", dlc: null }],
};
const empty: CatalogResponse = { ...page, total: 0, items: [], facets: {}, type_unfiltered_total: 0 };
const cleanups: (() => void)[] = [];
type Options = Parameters<typeof mountSearchPage>[1];

function mount(query: string, options: Partial<Options> = {}) {
  const root = document.createElement("div");
  document.body.append(root);
  const search = vi.fn(async body => fixtureSearchResponse(body));
  const catalog = vi.fn().mockImplementation(async body => ({ ...page, offset: body.offset }));
  const navigate = vi.fn();
  cleanups.push(mountSearchPage(root, {
    api: { catalog, search, datasetId: options.guide ? "frost-guide" : "eldenring" },
    query: new URLSearchParams(query), navigate, currentUrl: () => "", ...options,
  }));
  const mode = root.querySelector<HTMLSelectElement>("[name=mode]")!;
  const input = root.querySelector<HTMLInputElement>("[name=query]")!;
  const button = (selector: string) => root.querySelector<HTMLButtonElement>(selector)!;
  const ready = () => vi.waitFor(() => expect(root.querySelector(".search-results")?.getAttribute("aria-busy")).toBe("false"));
  const url = () => new URLSearchParams(navigate.mock.calls.at(-1)?.[0].split("?")[1]);
  return { root, input, mode, button, search, catalog, ready, url };
}

afterEach(() => {
  for (const dispose of cleanups.splice(0)) dispose();
  setLocale("zh");
  localStorage.clear();
  sessionStorage.clear();
});

it("keeps name validation at the search field and clears it as the player corrects the name", async () => {
  const { root, input, ready, button, catalog } = mount("mode=name");
  await ready();
  input.value = "月".repeat(201);
  input.dispatchEvent(new Event("input", { bubbles: true }));
  button("button[type=submit]").click();
  const alert = root.querySelector<HTMLElement>(".search-primary #search-form-error")!;
  expect(alert.hidden).toBe(false);
  expect(alert.textContent).toContain("200");
  expect(document.activeElement).toBe(input);
  expect(input.getAttribute("aria-errormessage")).toBe(alert.id);
  expect(catalog).toHaveBeenCalledTimes(1);
  input.value = "名刀月隐";
  input.dispatchEvent(new Event("input", { bubbles: true }));
  expect(input.hasAttribute("aria-invalid")).toBe(false);
  expect(alert.hidden).toBe(true);
  input.form!.requestSubmit();
  await ready();
  expect(catalog.mock.calls.at(-1)![0]).toMatchObject({ query: "名刀月隐", name_only: true });
});

it("discards stale clipboard feedback across search changes and competing attempts", async () => {
  const writes: { ok: () => void; fail: () => void }[] = [];
  const { button, root, ready, input } = mount("", {
    copyText: () => new Promise<void>((ok, fail) => writes.push({ ok, fail })),
  });
  await ready();
  const status = root.querySelector(".copy-status")!;
  const copy = button("[data-action=copy-url]");
  copy.click();
  copy.click();
  writes[1]!.ok();
  writes[0]!.fail();
  await Promise.resolve();
  expect(status.textContent).toBe("链接已复制");
  copy.click();
  input.value = "青剑";
  input.form!.requestSubmit();
  await ready();
  writes[2]!.ok();
  await Promise.resolve();
  expect(status.textContent).toBe("");
});

it("restores a named guide page with no visual capability and keeps filters while sorting and paging", async () => {
  const weight = { field: "weight", operator: "lt", value: 20 };
  const query = new URLSearchParams("mode=name&q=Blade+of&category=weapons&type=weapon&acquisition_types=merchant&sort=name_asc&offset=30");
  query.set("numeric", JSON.stringify(weight));
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const view = mount(query.toString(), { guide: true, visualAvailable: Promise.resolve(false),
    readPosition: () => ({ hash: searchHash(parseSearchState(query)), focus: "search-result-er:weapon:1", scrollY: 530 }),
  });
  await view.ready();
  expect(view.mode.value).toBe("name");
  expect(view.mode.querySelector("option[value=visual]")).toBeNull();
  expect(document.activeElement).toBe(view.root.querySelector(".result-link"));
  expect(scroll).toHaveBeenCalledWith({ top: 530, behavior: "instant" });
  const common = { name_only: true, query: "Blade of", types: ["weapon"], acquisition_types: ["merchant"], numeric_conditions: [weight] };
  expect(view.catalog.mock.calls[0]?.[0]).toMatchObject({ ...common, sort: "name_asc", offset: 30 });
  view.input.value = "draft";
  const sort = view.root.querySelector<HTMLSelectElement>(".catalog-sort")!;
  sort.value = "name_en_desc";
  sort.dispatchEvent(new Event("change", { bubbles: true }));
  await view.ready();
  expect(view.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ ...common, sort: "name_en_desc", offset: 0 });
  view.root.querySelectorAll<HTMLButtonElement>(".catalog-pagination button")[1]!.click();
  await view.ready();
  expect(view.url().get("mode")).toBe("name");
  expect(view.url().get("q")).toBe("Blade of");
  expect(view.url().get("offset")).toBe("30");
  expect(view.input.value).toBe("draft");
  view.input.form!.requestSubmit();
  await view.ready();
  expect(view.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ ...common, query: "draft", sort: "name_en_desc", offset: 0 });
  view.button("[data-action=clear-query]").click();
  await view.ready();
  expect(view.url().get("mode")).toBe("name");
  expect(view.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ query: "", sort: "name_en_desc", offset: 0 });
  expect(view.catalog.mock.calls.at(-1)?.[0]).not.toHaveProperty("name_only");
  expect(view.search).not.toHaveBeenCalled();
});

it("keeps a name miss distinct from a missing category and only broadens the search on request", async () => {
  const view = mount("mode=name&scope=base&category=weapons&sort=name_desc&acquisition_types=merchant");
  await view.ready();
  view.catalog.mockResolvedValue(empty);
  view.input.value = "不存在的剑";
  view.input.form!.requestSubmit();
  await view.ready();
  expect(view.root.textContent).toContain("未找到匹配的名称");
  expect(view.root.textContent).toContain("不存在的剑");
  expect(view.root.querySelector("[data-action=browse-all-entries]")).toBeNull();
  expect(view.url().get("acquisition_types")).toBe("merchant");
  view.button("[data-action=clear-empty-filters]").click();
  await view.ready();
  expect(view.catalog.mock.calls.at(-1)?.[0]).toEqual({
    query: "不存在的剑", name_only: true, scope: "all", types: [], sort: "name_desc", offset: 0, limit: 30,
  });
  expect(view.mode.value).toBe("name");
  expect(view.input.value).toBe("不存在的剑");
  expect(view.search).not.toHaveBeenCalled();
  view.button("[data-action=switch-to-text]").click();
  await view.ready();
  expect(view.search.mock.calls[0]?.[0]).toMatchObject({ query: "不存在的剑" });
  expect(view.mode.value).toBe("text");
  expect(view.url().has("mode")).toBe(false);
  expect(view.url().has("sort")).toBe(false);
});

it("never falls back to full text when the catalog endpoint is absent or a request fails", async () => {
  setLocale("en");
  const search = vi.fn();
  const missing = mount("mode=name&q=Ash", { api: { search } });
  expect(missing.root.textContent).toContain("Name search unavailable");
  expect(search).not.toHaveBeenCalled();
  const view = mount("mode=name&q=Ash");
  await view.ready();
  view.catalog.mockRejectedValueOnce(new ApiClientError("timeout", "timeout"));
  view.input.form!.requestSubmit();
  await view.ready();
  expect(view.catalog).toHaveBeenCalledTimes(2);
  view.button(".state-panel--error button").click();
  await view.ready();
  expect(view.catalog.mock.calls[2]?.[0]).toMatchObject({ query: "Ash", name_only: true });
  expect(view.search).not.toHaveBeenCalled();
});

it("retains direct suggestions and submits the full phrase on a switch to name mode", async () => {
  const view = mount("");
  await view.ready();
  const suggestions = vi.fn(async () => ({
    items: [{ dataset: "eldenring", id: "er:weapon:1", name: "Blade of Frost", type: "weapon" }],
    unavailable: [],
  }));
  cleanups.push(attachSuggestions(view.root, { suggestions }, ["eldenring"], () => []));
  view.mode.value = "name";
  view.mode.dispatchEvent(new Event("change", { bubbles: true }));
  await view.ready();
  view.input.focus();
  view.input.value = "Blade of";
  view.input.dispatchEvent(new Event("input", { bubbles: true }));
  await vi.waitFor(() => expect(view.input.getAttribute("aria-expanded")).toBe("true"));
  view.input.form!.requestSubmit();
  await view.ready();
  expect(view.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ query: "Blade of", name_only: true });
  expect(view.input.getAttribute("aria-expanded")).toBe("false");
  expect(view.search).not.toHaveBeenCalled();
});

it("ignores a delayed text response when the player switches a submitted query to name mode", async () => {
  let resolve!: (value: ReturnType<typeof fixtureSearchResponse>) => void;
  const search = vi.fn().mockImplementation(() => new Promise(done => { resolve = done; }));
  const catalog = vi.fn().mockResolvedValue(page);
  const view = mount("q=Blade+of&scope=dlc&all=1&ignore=question&auto=0", { api: { catalog, search } });
  view.mode.value = "name";
  view.mode.dispatchEvent(new Event("change", { bubbles: true }));
  await view.ready();
  expect(search.mock.calls[0]?.[1].aborted).toBe(true);
  expect(catalog.mock.calls[0]?.[0]).toMatchObject({ name_only: true, query: "Blade of", scope: "dlc" });
  expect([...view.url().keys()].sort()).toEqual(["mode", "q", "scope"]);
  resolve(fixtureSearchResponse(search.mock.calls[0]![0]));
  await Promise.resolve();
  expect(view.root.querySelector(".catalog-sort")).not.toBeNull();
  expect(view.root.querySelector(".result-groups")).toBeNull();
  expect(catalog).toHaveBeenCalledOnce();
});

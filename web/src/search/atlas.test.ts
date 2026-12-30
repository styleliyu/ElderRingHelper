import { afterEach, describe, expect, it, vi } from "vitest";

import { fixtureSearchResponse } from "../api/fixtures";
import { setLocale } from "../i18n";
import { savedSearch, SavedLibrary } from "../saved";
import { renderCatalogItem, toCatalogRequest, type CatalogResponse } from "./catalog";
import { catalogSortSelect, catalogViewSwitch } from "./catalog-view";
import { createSearchForm, stateFromForm } from "./filters";
import { mountSearchPage } from "./page";
import { parseSearchState, searchHash, toSearchRequest } from "./state";

const catalog: CatalogResponse = {
  total: 47,
  offset: 0,
  limit: 30,
  category_counts: { all: 47, weapons: 43, arts: 4, armor: 0, mechanics: 0 },
  type_counts: { weapon: 40, shield: 3, skill: 4 },
  numeric_fields: { weapon: ["weight"] },
  category_labels: {},
  facets: {
    weapon_types: [{ value: "1", count: 12 }],
    acquisition_types: [{ value: "merchant", count: 7 }],
  },
  items: [{ id: "weapon:1", name: "银剑", name_en: "Silver Sword", type: "weapon", dlc: null }],
};

type Options = Parameters<typeof mountSearchPage>[1];

const cleanups: (() => void)[] = [];

function mount(query: string, options: Partial<Options> = {}) {
  const root = document.createElement("div");
  document.body.append(root);
  const api = {
    search: vi.fn(async body => fixtureSearchResponse(body)),
    catalog: vi.fn().mockImplementation(async body => ({ ...catalog, offset: body.offset })),
  };
  const navigate = vi.fn();
  const dispose = mountSearchPage(root, {
    api, navigate, currentUrl: () => "", query: new URLSearchParams(query), ...options,
  });
  cleanups.push(dispose);
  return { root, api, navigate };
}

afterEach(() => {
  for (const dispose of cleanups.splice(0)) dispose();
  setLocale("zh");
  localStorage.clear();
  sessionStorage.clear();
  document.body.style.overflow = "";
});

describe("catalog sort and layout", () => {
  it("saves the last valid numeric edit immediately and never toggles the previous filter", async () => {
    const library = new SavedLibrary();
    const { root } = mount("category=weapons", { library });
    await vi.waitFor(() => expect(root.querySelector(".numeric-shortcuts button")).not.toBeNull());
    const save = root.querySelector<HTMLButtonElement>(".search-actions .save-toggle")!;
    root.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.click();
    expect(save.disabled).toBe(true);
    save.click();
    expect(library.list("eldenring")).toEqual([]);
    const value = root.querySelector<HTMLInputElement>("[name=numeric_value]")!;
    value.value = "6.5";
    value.dispatchEvent(new Event("input", { bubbles: true }));
    expect(save.disabled).toBe(false);
    save.click();
    const item = library.list("eldenring")[0]!;
    const query = new URLSearchParams(item.id.split("?")[1]);
    expect(parseSearchState(query).catalogFilters?.numeric_conditions?.[0]).toMatchObject({ field: "weight", value: 6.5 });
    expect(save.getAttribute("aria-pressed")).toBe("true");
    save.click();
    expect(library.list("eldenring")).toEqual([]);
  });

  it.each([true, false])("reserves the image action without an active target while checking availability (%s)", async available => {
    let finish!: (answer: boolean) => void;
    const iconAvailable = new Promise<boolean>(resolve => { finish = resolve; });
    const iconSearch = vi.fn();
    const { root } = mount("", { iconAvailable, api: { search: vi.fn(), catalog: vi.fn().mockResolvedValue(catalog), iconSearch } });
    const submit = root.querySelector(".search-bar [type=submit]")!;
    const reserved = submit.nextElementSibling as HTMLElement;
    expect(reserved.matches(".icon-trigger")).toBe(true);
    expect(reserved.style.visibility).toBe("hidden");
    expect(reserved.tabIndex).toBe(-1);
    reserved.click();
    expect(iconSearch).not.toHaveBeenCalled();
    finish(available);
    await vi.waitFor(() => expect(reserved.isConnected).toBe(false));
    expect(submit.isConnected).toBe(true);
    if (available) expect(submit.nextElementSibling?.matches("button.icon-trigger")).toBe(true);
    else expect(root.querySelector(".icon-trigger")).toBeNull();
  });

  it("sorts the whole filtered catalog and returns to page one without submitting a pending draft", async () => {
    const { root, api, navigate } = mount("category=weapons&scope=base&acquisition_types=merchant&offset=30");
    await vi.waitFor(() => expect(root.querySelector(".catalog-sort")).not.toBeNull());
    root.querySelector<HTMLInputElement>("[name=query]")!.value = "草稿";
    const sort = root.querySelector<HTMLSelectElement>(".catalog-sort")!;
    sort.value = "name_en_desc";
    sort.dispatchEvent(new Event("change", { bubbles: true }));
    expect(api.catalog.mock.calls.at(-1)![0]).toMatchObject({
      query: "", sort: "name_en_desc", offset: 0, scope: "base", acquisition_types: ["merchant"],
    });
    expect(api.search).not.toHaveBeenCalled();
    expect(navigate.mock.calls.at(-1)?.[0]).toContain("sort=name_en_desc");
    expect(navigate.mock.calls.at(-1)?.[0]).not.toContain("offset=");
    await vi.waitFor(() => expect(root.querySelector(".catalog-page-status")?.textContent).toBe("第 1 页，共 2 页"));
    root.querySelectorAll<HTMLButtonElement>(".catalog-pagination button")[1]!.click();
    expect(api.catalog.mock.calls.at(-1)![0]).toMatchObject({ sort: "name_en_desc", offset: 30 });
    const bookmark = savedSearch(new URLSearchParams(navigate.mock.calls.at(-1)![0].split("?")[1]));
    expect(bookmark.id).toContain("sort=name_en_desc");
    expect(bookmark.id).not.toContain("offset=");
    root.querySelector<HTMLInputElement>("[value=arts]")!.click();
    expect(api.catalog.mock.calls.at(-1)![0]).toMatchObject({ sort: "name_en_desc", offset: 0 });
  });

  it("keeps keyword relevance independent of catalog order and rejects unknown orders", () => {
    const state = parseSearchState(new URLSearchParams("sort=name_asc&q=剑&offset=30"));
    expect(searchHash(state)).not.toContain("sort=");
    expect(toSearchRequest(state)).not.toHaveProperty("sort");
    for (const value of ["default", "name_fake", "unknown"]) {
      const input = parseSearchState(new URLSearchParams({ sort: value }));
      expect(toCatalogRequest(input)).not.toHaveProperty("sort");
    }
    setLocale("en");
    const select = catalogSortSelect(parseSearchState(new URLSearchParams("sort=name_desc")), vi.fn());
    expect(select.options[1]?.value).toBe("name_en_asc");
    expect(select.value).toBe("name_desc");
  });

  it("persists a layout across visits and stays usable if preferences are blocked", () => {
    const results = document.createElement("section");
    const views = catalogViewSwitch(results);
    views.querySelector<HTMLButtonElement>("[data-layout=list]")!.click();
    const restored = document.createElement("section");
    const next = catalogViewSwitch(restored);
    expect(restored.dataset.layout).toBe("list");
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    next.querySelector<HTMLButtonElement>("[data-layout=grid]")!.click();
    expect(restored.dataset.layout).toBe("grid");
    expect(next.querySelector("[data-layout=grid]")?.getAttribute("aria-pressed")).toBe("true");
  });
});

describe("catalog data and keyboard interaction", () => {
  it.each([
    ["", true],
    ["&scope=base", false],
    ["&type=weapon", false],
    ["&effects=bleed", false],
    ["&theme=moon", false],
    ["other-dataset", false],
    ["variant", false],
    ["no-access", false],
  ] as const)("offers only unambiguous matching facets for a single exact local result (%s)", async (mode, visible) => {
    const search = vi.fn(async body => {
      const data = fixtureSearchResponse(body);
      const row = { ...data.groups[0]!.results[0]!, hit_channels: ["exact"], article_entity_id: mode === "variant" ? "other" : null };
      return {
        ...data, total: 1, groups: [{ name: "装备", total: 1, results: [row] }], weak_results: [], next_cursor: null,
        facet_scope: "strong_matches" as const,
        facets: {
          types: [{ value: "weapon", count: 1 }],
          weapon_types: [{ value: "13", count: 1 }],
          effects: [{ value: "bleed", count: 2 }],
          acquisition_types: [{ value: "merchant", count: 1 }, { value: "quest_reward", count: 1 }],
          regions: [{ value: "Caelid", count: 1 }],
        },
      };
    });
    const { root } = mount("q=暗月大剑" + (mode.startsWith("&") ? mode : ""), {
      api: { search },
      workshopSource: async () => mode === "no-access" ? undefined : {
        build: "fixture-local-full",
        api: { datasetId: mode === "other-dataset" ? mode : "eldenring", elementalWeapons: vi.fn() },
        book: { id: "eldenring", label: "原版", available: true, capabilities: { weapon_matrix: true } },
      },
    });
    await vi.waitFor(() => expect(root.querySelector(".result-groups .result-link")).not.toBeNull());
    const links = [...root.querySelectorAll<HTMLAnchorElement>(".related-filters a")];
    expect(links.map(a => a.hash)).toEqual(visible ? ["#/search?type=weapon&weapon_types=13", "#/search?type=weapon&regions=Caelid"] : []);
  });

  it("moves current filters into the open sheet and keeps keyboard focus after each removal", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("max-width") }));
    try {
      const { root } = mount("category=weapons&scope=base");
      const chips = () => root.querySelectorAll<HTMLButtonElement>(".selected-filters button");
      await vi.waitFor(() => expect(root.querySelector(".catalog-sort")).not.toBeNull());
      expect(root.querySelectorAll(".search-primary .filter-chip")).toHaveLength(2);
      chips()[0]!.focus();
      chips()[0]!.click();
      expect(chips()).toHaveLength(1);
      expect(document.activeElement).toBe(chips()[0]);
      const toggle = root.querySelector<HTMLButtonElement>(".filter-orb")!;
      toggle.click();
      expect(root.querySelector(".search-filters .filter-chip")).toBe(chips()[0]);
      chips()[0]!.focus();
      chips()[0]!.click();
      expect(chips()).toHaveLength(0);
      expect(document.activeElement).toBe(root.querySelector(".filter-close"));
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      expect(document.activeElement).toBe(toggle);
      expect(root.querySelector(".search-primary .selected-filters")).not.toBeNull();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it.each(["zh", "en"] as const)("keeps the illustrated filter across search, catalog, saved links and reset (%s)", lang => {
    setLocale(lang, false);
    const state = parseSearchState(new URLSearchParams("illustrated=1&category=weapons"));
    const form = createSearchForm(state);
    form.dispatchEvent(new CustomEvent("facetdata", { detail: { ...catalog, illustrated: 17 } }));
    const art = form.querySelector<HTMLInputElement>("[name=illustrated]")!;
    expect(art.checked).toBe(true);
    const label = art.closest("label")!;
    expect(label.hidden).toBe(false);
    expect(label.textContent).toBe(lang === "zh" ? "仅带图标" : "With icons only");
    expect(label.querySelector("small")).toBeNull();
    expect(toCatalogRequest(stateFromForm(form))).toMatchObject({ illustrated: true });
    expect(toSearchRequest({ ...state, query: "moon" }).catalog_filters).toMatchObject({ illustrated: true });
    expect(searchHash(stateFromForm(form))).toContain("illustrated=1");
    form.dispatchEvent(new Event("clearfilters"));
    expect(art.checked).toBe(false);
    expect(searchHash(stateFromForm(form))).not.toContain("illustrated");
    expect(label.hidden).toBe(false);
    form.dispatchEvent(new CustomEvent("facetdata", { detail: { ...catalog, illustrated: 0 } }));
    expect(label.hidden).toBe(true);
  });

  it("keeps a linked icon filter removable across partial metadata, then restores it when available", () => {
    const form = createSearchForm(parseSearchState(new URLSearchParams("illustrated=1")));
    document.body.append(form);
    cleanups.push(() => form.remove());
    const label = form.querySelector<HTMLElement>(".illustrated-filter")!;
    form.dispatchEvent(new CustomEvent("facetmeta", { detail: { ...catalog, illustrated: 0 } }));
    form.dispatchEvent(new CustomEvent("facetdata", { detail: catalog }));
    expect(label.hidden).toBe(false);
    form.querySelector<HTMLButtonElement>(".selected-filters button")!.click();
    expect(stateFromForm(form).catalogFilters?.illustrated).toBeUndefined();
    expect(label.hidden).toBe(true);
    form.dispatchEvent(new CustomEvent("facetmeta", { detail: { ...catalog, illustrated: 9 } }));
    expect(label.hidden).toBe(false);
    expect(label.textContent).toBe("仅带图标");
  });

  it("hides unsupported categories, narrows combined labels, and keeps guide acquisition filters", async () => {
    const { root, api } = mount("", { guide: true });
    await vi.waitFor(() => expect(root.querySelector("[name=acquisition_types]")).not.toBeNull());
    expect(root.querySelector<HTMLInputElement>("[name=category][value=armor]")?.disabled).toBe(true);
    expect(root.querySelector<HTMLButtonElement>(".category-quick [data-category=armor]")?.hidden).toBe(true);
    expect(root.querySelector("[data-category=arts]")?.textContent).toBe("战技");
    root.querySelector<HTMLButtonElement>("[data-category=arts]")!.click();
    expect(root.querySelector("[name=entity_type][value=ash_of_war]")).toBeNull();
    root.querySelector<HTMLInputElement>("[name=acquisition_types]")!.click();
    expect(api.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ acquisition_types: ["merchant"] });
    expect(root.querySelector(".numeric-filters")).toBeNull();
    expect(root.querySelector(".mod-diff-filter")).toBeNull();
  });

  it("preserves a selected subtype without disclosing uncollected ammunition", async () => {
    const { root, api } = mount("category=weapons&type=shield");
    await vi.waitFor(() => expect(root.querySelector("[name=entity_type][value=ammo]")).toBeNull());
    const shield = root.querySelector<HTMLInputElement>("[name=entity_type][value=shield]")!;
    expect(shield.checked).toBe(true);
    root.querySelector<HTMLInputElement>("[name=acquisition_types]")!.click();
    expect(api.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ types: ["shield"] });
  });

  it("does not discard selected filters while other libraries are loading", () => {
    const query = new URLSearchParams("category=weapons&mod_diff=changed&acquisition_types=merchant&effects=bleed");
    query.set("numeric", JSON.stringify({ field: "weight", operator: "lt", value: 7 }));
    const form = createSearchForm(parseSearchState(query), "multi", false, true);
    form.dispatchEvent(new CustomEvent("facetdata", { detail: {
      ...catalog, facets: {}, numeric_fields: {}, mod_diff_applicable: false,
    } }));
    expect(stateFromForm(form).catalogFilters).toEqual({
      mod_diff: "changed", acquisition_types: ["merchant"], effects: ["bleed"],
      numeric_conditions: [{ field: "weight", operator: "lt", value: 7 }],
    });
    expect(form.querySelector<HTMLSelectElement>("[name=mod_diff]")!.disabled).toBe(false);
    expect(sessionStorage.length).toBe(0);
  });

  it.each([false, true])("keeps controls for identical initial counts and refreshes changed counts (%s)", async changed => {
    let finish!: (value: CatalogResponse) => void;
    const pending = new Promise<CatalogResponse>(resolve => { finish = resolve; });
    const { root } = mount("", {
      api: { catalog: vi.fn().mockReturnValue(pending), search: vi.fn() },
      catalogSummary: { ...catalog, mod_diff_applicable: false },
    });
    const choice = () => root.querySelector<HTMLInputElement>("[name=acquisition_types]")!;
    await vi.waitFor(() => expect(choice()).toBeTruthy());
    const original = choice();
    original.closest("details")!.open = true;
    original.focus();
    const data = structuredClone(catalog);
    data.mod_diff_applicable = true;
    if (changed) data.facets.acquisition_types![0]!.count = 3;
    finish(data);
    await vi.waitFor(() => expect(root.querySelector(".catalog-results .result-link")).not.toBeNull());
    if (!changed) expect(choice()).toBe(original);
    expect(choice().closest("label")?.textContent).toBe("购买");
    expect(document.activeElement).toBe(choice());
    choice().click();
    await vi.waitFor(() => expect(choice().closest("label")?.textContent).toContain(changed ? "(3)" : "(7)"));
    choice().click();
    await vi.waitFor(() => expect(choice().closest("label")?.textContent).toBe("购买"));
  });

  it("preserves dynamic keyword facets when delayed catalog metadata arrives and skips the extra catalog call", async () => {
    let resolve!: (summary: CatalogResponse) => void;
    const catalogSummary = new Promise<CatalogResponse>(done => { resolve = done; });
    const search = vi.fn(async body => ({
      ...fixtureSearchResponse(body), facet_scope: "strong_matches" as const,
      facets: { weapon_types: [{ value: "1", count: 2 }] },
    }));
    const load = vi.fn();
    const { root } = mount("q=剑&category=weapons", { api: { search, catalog: load }, catalogSummary });
    await vi.waitFor(() => expect(root.textContent).toContain("短剑 (2)"));
    resolve(catalog);
    await vi.waitFor(() => expect(root.querySelector(".numeric-shortcuts button")).not.toBeNull());
    expect(root.textContent).toContain("短剑 (2)");
    expect(root.textContent).not.toContain("短剑 (12)");
    expect(load).not.toHaveBeenCalled();
    expect(root.querySelector(".catalog-sort")).toBeNull();
    expect(root.querySelector(".category-quick [data-category=arts]")?.textContent).toBe("战技");
  });

  it("keeps the focused facet and local option search while counts change", () => {
    const form = createSearchForm(parseSearchState(new URLSearchParams("category=weapons")));
    document.body.append(form);
    const choices = Array.from({ length: 30 }, (_, i) => ({ value: String(i + 1), count: 5 }));
    const update = () => form.dispatchEvent(new CustomEvent("facetdata", {
      detail: { ...catalog, facets: { weapon_types: choices } },
    }));
    update();
    const field = form.querySelector<HTMLInputElement>(".facet-search-input")!;
    const changed = vi.fn();
    form.addEventListener("filterschange", changed);
    field.value = "直剑";
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.dispatchEvent(new Event("change", { bubbles: true }));
    expect(changed).not.toHaveBeenCalled();
    const direct = form.querySelector<HTMLInputElement>("[name=weapon_types][value='3']")!;
    const list = direct.closest<HTMLElement>(".catalog-options")!;
    list.scrollTop = 36;
    direct.focus();
    direct.click();
    choices[2]!.count = 2;
    update();
    expect(document.activeElement).toBe(form.querySelector("[name=weapon_types][value='3']"));
    expect(form.querySelector(".catalog-options")?.scrollTop).toBe(36);
    expect(form.querySelector<HTMLInputElement>(".facet-search-input")?.value).toBe("直剑");
  });

  it("keeps the mobile sheet modal and restores focus, scrolling and the search shortcut", () => {
    const { root } = mount("", { library: new SavedLibrary() });
    const button = root.querySelector<HTMLButtonElement>(".filter-orb")!;
    document.body.style.overflow = "auto";
    button.click();
    expect(root.querySelector(".search-filters")?.getAttribute("aria-modal")).toBe("true");
    expect(document.body.style.overflow).toBe("hidden");
    expect((document.activeElement as HTMLElement).classList.contains("filter-close")).toBe(true);
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(document.activeElement).toBe(button);
    expect(document.body.style.overflow).toBe("auto");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "/" }));
    expect(document.activeElement).toBe(root.querySelector("[name=query]"));
  });

  it("omits repeated aliases, duplicate facts and empty image frames", () => {
    const fact = { label_zh: "重量", label_en: "Weight", value_zh: "4.5", value_en: "4.5" };
    const row = renderCatalogItem({
      id: "one", name: "Knight’s Sword", name_en: "Knight's   sword", type: "weapon", dlc: null,
      mod_item: { summary_zh: "直剑", summary_en: "A straight sword", facts: [fact, fact] },
    });
    expect(row.querySelector(".result-name-en, .entry-thumbnail, img")).toBeNull();
    expect(row.querySelector(".catalog-facts")?.textContent).toBe("重量 4.5");
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { mountSearchPage } from "./page";
import { fixtureSearchResponse } from "../api/fixtures";
import { parseSearchState, searchHash } from "./state";
import type { CatalogResponse } from "./catalog";
import type { ApiClient } from "../api/client";

const response: CatalogResponse = { total: 61, offset: 0, limit: 30,
  items: [{ id: "er:weapon:1", name: "测试武器", type: "weapon", dlc: 0 }],
  facets: { types: [{ value: "weapon", count: 406 }], effects: [{ value: "bleed", count: 61 }],
    regions: [{ value: "Caelid", count: 24 }] } };

function mount(query = "", data = response) {
  const root = document.createElement("div");
  document.body.append(root);
  const api = { catalog: vi.fn().mockResolvedValue(data), search: vi.fn().mockImplementation(async body => fixtureSearchResponse(body)) };
  const navigate = vi.fn();
  const dispose = mountSearchPage(root, { api, query: new URLSearchParams(query), navigate, currentUrl: () => "" });
  return { root, api, navigate, dispose };
}

afterEach(() => setLocale("zh", false));

describe("unified browsing and search", () => {
  it("retains the scrolled weapon list and focused choice while results update", async () => {
    const data = { ...response, facets: { ...response.facets, weapon_types: Array.from({ length: 40 }, (_, i) => ({ value: String(i + 1), count: 1 })) } };
    const view = mount("category=weapons&type=weapon", data);
    await vi.waitFor(() => expect(view.root.querySelector('[name=weapon_types]')).not.toBeNull());
    const panel = view.root.querySelector<HTMLElement>('.search-filters')!;
    const options = view.root.querySelector<HTMLElement>('[name=weapon_types]')!.closest('.catalog-options')!;
    const choice = options.querySelector<HTMLInputElement>('input[value="40"]')!;
    const expand = options.parentElement!.querySelector<HTMLButtonElement>(".facet-expand-toggle")!;
    expect(expand.textContent).toBe("展开全部");
    expect(choice.closest("label")!.hidden).toBe(true);
    expand.click();
    expect(expand.getAttribute("aria-expanded")).toBe("true");
    expect(choice.closest("label")!.hidden).toBe(false);
    expect(choice.closest("label")!.textContent).toContain("(1)");
    panel.scrollTop = 180; options.scrollTop = 240; choice.focus(); choice.click();
    await vi.waitFor(() => expect(view.api.catalog).toHaveBeenCalledTimes(2));
    await vi.waitFor(() => expect(view.root.querySelector('.search-results')?.getAttribute('aria-busy')).toBe('false'));
    expect(view.root.querySelector('[name=weapon_types][value="40"]')).toBe(choice);
    expect(choice.checked).toBe(true);
    expect(document.activeElement).toBe(choice);
    expect(options.scrollTop).toBe(240);
    expect(panel.scrollTop).toBe(180);
    view.dispose();
  });

  it("jumps within the selected range and rejects out-of-range or fractional pages", async () => {
    const view = mount('type=weapon&effects=bleed&scope=base');
    await vi.waitFor(() => expect(view.root.querySelector('.catalog-page-jump input')).not.toBeNull());
    view.api.catalog.mockImplementation(async body => ({ ...response, offset: body.offset }));
    const jump = (): HTMLInputElement => view.root.querySelector('.catalog-page-jump input')!;
    const go = (): HTMLButtonElement => [...view.root.querySelectorAll<HTMLButtonElement>('.catalog-pagination button')].find(button => button.textContent === '跳转')!;
    const before = view.api.catalog.mock.calls.length;
    for (const value of ['0', '4', '1.5', '']) { jump().value = value; go().click(); }
    expect(view.api.catalog).toHaveBeenCalledTimes(before);
    jump().value = '3'; go().click();
    await vi.waitFor(() => expect(view.root.querySelector('.catalog-page-status')?.textContent).toBe('第 3 页，共 3 页'));
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ offset: 60, effects: ['bleed'], scope: 'base', types: ['weapon'] });
    const input = jump();
    input.value = '2';
    input.scrollIntoView = vi.fn();
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true }));
    expect(input.scrollIntoView).not.toHaveBeenCalled();
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ offset: 60 });
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    expect(input.scrollIntoView).toHaveBeenCalledWith({ block: "nearest", behavior: "instant" });
    await vi.waitFor(() => expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ offset: 30 }));
    view.dispose();
  });
  it("focuses the out-of-range message and returns to the first page without a spare heading", async () => {
    const view = mount("type=weapon&scope=base");
    const panel = view.root.querySelector<HTMLElement>(".search-results")!;
    await vi.waitFor(() => expect(panel.querySelector(".result-link")).not.toBeNull());
    view.api.catalog.mockResolvedValueOnce({ ...response, total: 10, offset: 30, items: [] });
    panel.querySelector<HTMLButtonElement>(".catalog-pagination button:nth-of-type(2)")!.click();
    await vi.waitFor(() => expect(panel.querySelector("h2")?.textContent).toBe("此页已超出收录范围"));
    expect(document.activeElement).toBe(panel.querySelector("h2"));
    expect(panel.querySelector(".results-header, .catalog-results, .catalog-pagination")).toBeNull();
    const first = panel.querySelector<HTMLButtonElement>(".state-panel button")!;
    expect(first.textContent).toBe("返回第一页");
    first.click();
    await vi.waitFor(() => expect(panel.querySelector(".result-link")?.textContent).toBe("测试武器"));
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ offset: 0, scope: "base", types: ["weapon"] });
    expect(document.activeElement).toBe(panel.querySelector(".results-header h2"));
    view.dispose();
  });

  it("cancels old category requests immediately and ignores stale errors and completion", async () => {
    const root = document.createElement("div");
    document.body.append(root);
    const requests: { signal: AbortSignal; resolve: (data: unknown) => void; reject: (error: Error) => void }[] = [];
    const api = { catalog: vi.fn((_body, signal) => new Promise((resolve, reject) => requests.push({ signal, resolve, reject }))), search: vi.fn() };
    const dispose = mountSearchPage(root, { api: api as unknown as ApiClient, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "" });
    root.querySelector<HTMLInputElement>('[name=category][value=weapons]')!.click();
    expect(requests).toHaveLength(2);
    expect(requests[0]!.signal.aborted).toBe(true);
    expect(requests[1]!.signal.aborted).toBe(false);
    requests[1]!.resolve({ ...response, total: 7 });
    await vi.waitFor(() => expect(root.querySelector(".result-link")?.textContent).toBe("测试武器"));
    const weapon = root.querySelector(".result-link");
    requests[0]!.reject(new Error("stale"));
    await Promise.resolve();
    expect(root.querySelector(".result-link")).toBe(weapon);
    expect(root.querySelector(".search-results h2")?.textContent).toBe("词条");
    expect(root.querySelector(".search-results .state-panel, .results-header .count-badge")).toBeNull();
    expect(root.querySelector(".search-results")?.getAttribute("aria-busy")).toBe("false");
    dispose();
  });

  it("debounces complete numeric rows and leaves unsubmitted search words alone", async () => {
    const view = mount("", { ...response, numeric_fields: { weapon: ["requirements.strength", "weight"] } } as typeof response);
    await vi.waitFor(() => expect(view.root.querySelector(".catalog-results")).not.toBeNull());
    view.root.querySelector<HTMLInputElement>('[name=category][value=weapons]')!.click();
    await vi.waitFor(() => expect(view.root.querySelector(".numeric-shortcuts button")).not.toBeNull());
    const shortcuts = [...view.root.querySelectorAll<HTMLButtonElement>(".numeric-shortcuts button")];
    expect(shortcuts.map(button => button.textContent)).toEqual(["力量需求", "重量"]);
    view.root.querySelector<HTMLInputElement>('[name=query]')!.value = "还没提交";
    shortcuts[0]!.click();
    const input = view.root.querySelector<HTMLInputElement>('[name=numeric_value]')!;
    input.value = "10"; input.dispatchEvent(new Event("input", { bubbles: true }));
    const before = view.api.catalog.mock.calls.length;
    await new Promise(resolve => setTimeout(resolve, 100));
    expect(view.api.catalog).toHaveBeenCalledTimes(before);
    await vi.waitFor(() => expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ query: "", numeric_conditions: [
      { field: "requirements.strength", operator: "gt", value: 10 },
    ] }));
    expect(view.api.search).not.toHaveBeenCalled();
    view.dispose();
  });

  it("lets the submitted catalog settle while an unfinished number is still a draft", async () => {
    const data = { ...response, numeric_fields: { weapon: ["weight"] } };
    const { root, api, dispose } = mount("category=weapons", data);
    try {
      const results = root.querySelector(".search-results")!;
      await vi.waitFor(() => expect(results.querySelector(".result-link")).not.toBeNull());
      let settle!: (response: CatalogResponse) => void;
      api.catalog.mockImplementationOnce(() => new Promise(resolve => { settle = resolve; }));
      const scope = root.querySelector<HTMLSelectElement>("[name=content_scope]")!;
      scope.value = "dlc";
      scope.dispatchEvent(new Event("change", { bubbles: true }));
      const signal = api.catalog.mock.calls.at(-1)![1] as AbortSignal;
      expect(results.querySelector("[inert]")).not.toBeNull();
      root.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.click();
      expect(root.querySelector("form")!.dataset.numericComplete).toBe("false");
      expect(signal.aborted).toBe(false);
      settle({ ...data, items: [{ ...data.items[0]!, name: "仕女剑" }] });
      await vi.waitFor(() => expect(results.querySelector(".result-link")?.textContent).toBe("仕女剑"));
      expect(results.querySelector("[inert]")).toBeNull();
      expect(root.querySelector<HTMLInputElement>("[name=numeric_value]")!.value).toBe("");
      expect(api.catalog).toHaveBeenCalledTimes(2);
    } finally { dispose(); root.remove(); }
  });

  it("searches the options by keyboard without jumping to a previous selection", async () => {
    const choices = Array.from({ length: 22 }, (_, i) => ({ value: String(i + 1), count: 1 }));
    const { root, dispose } = mount("category=weapons&weapon_types=1", {
      ...response, facets: { weapon_types: choices },
    });
    try {
      const field = await vi.waitFor(() => {
        const input = root.querySelector<HTMLInputElement>(".facet-search-input");
        expect(input).toBeTruthy();
        return input!;
      });
      const type = (text: string) => {
        field.focus();
        field.value = text;
        field.dispatchEvent(new Event("input", { bubbles: true }));
        field.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      };
      type("直剑");
      expect(document.activeElement).toBe(field.closest("details")!.querySelector('[value="3"]'));
      type("无此类型");
      expect(document.activeElement).toBe(field);
      expect(field.closest("details")!.querySelector<HTMLElement>("[role=status]")!.hidden).toBe(false);
      expect(field.closest("details")!.querySelector<HTMLInputElement>('[value="1"]')!.checked).toBe(true);
      type("");
      expect(field.closest("details")!.querySelector<HTMLElement>("[role=status]")!.hidden).toBe(true);
    } finally { dispose(); root.remove(); }
  });

  it("keeps the native composition alive when a new weapon type count arrives", async () => {
    const data = (count: number) => ({
      ...response, facets: { weapon_types: Array.from({ length: 23 }, (_, i) => ({ value: String(i + 1), count })) },
    });
    const { root, dispose, api } = mount("category=weapons&weapon_types=1", data(1));
    try {
      const field = () => root.querySelector<HTMLInputElement>(".facet-search-input")!;
      const choice = () => root.querySelector<HTMLInputElement>('[name=weapon_types][value="3"]')!;
      await vi.waitFor(() => expect(field()).toBeTruthy());
      const original = field();
      api.catalog.mockResolvedValueOnce(data(9));
      choice().click();
      original.focus();
      original.dispatchEvent(new CompositionEvent("compositionstart"));
      original.value = "jian";
      original.dispatchEvent(new InputEvent("input", { bubbles: true, isComposing: true }));
      await vi.waitFor(() => expect(api.catalog).toHaveBeenCalledTimes(2));
      await vi.waitFor(() => expect(root.querySelector(".search-results")?.ariaBusy).toBe("false"));
      expect(field()).toBe(original);
      expect(document.activeElement).toBe(original);
      expect(choice().closest("label")!.textContent).toContain("(1)");
      original.value = "剑";
      original.dispatchEvent(new CompositionEvent("compositionend"));
      expect(field().value).toBe("剑");
      expect(document.activeElement).toBe(field());
      expect(choice().closest("label")!.textContent).toContain("(9)");
      expect(choice().checked).toBe(true);
    } finally { dispose(); }
  });

  it("preserves item-tree focus during metadata updates and removes only the deepest selected level", async () => {
    const path = "items.crafting.animals.skin";
    const data = { ...response, facets: { subcategories: [{ value: path, count: 4 }] },
      category_labels: { "items.crafting": "制作材料", "items.crafting.animals": "动物素材", [path]: "兽皮" } };
    const { root, api, dispose } = mount("category=items&subcategories=items.crafting.animals", data);
    const leaf = () => root.querySelector<HTMLInputElement>('[value="items.crafting.animals.skin"]')!;
    try {
      await vi.waitFor(() => expect(leaf()).toBeTruthy());
      const choose = async (count: number, selected: string) => {
        api.catalog.mockResolvedValueOnce({ ...data, facets: { subcategories: [{ value: path, count }] } });
        leaf().focus();
        leaf().click();
        await vi.waitFor(() => expect(root.querySelector(".search-results")?.getAttribute("aria-busy")).toBe("false"));
        expect(document.activeElement).toBe(leaf());
        expect(api.catalog.mock.calls.at(-1)![0].subcategories).toEqual([selected]);
      };
      await choose(2, path);
      await choose(4, "items.crafting.animals");
    } finally { dispose(); root.remove(); }
  });

  it("offers effect intersection only beside two or more selected effects", async () => {
    const data = { ...response, facets: { effects: [{ value: "bleed", count: 40 }, { value: "frost", count: 6 }] } };
    const { root, api, dispose } = mount("category=weapons&effect_match=all", data);
    const match = () => root.querySelector<HTMLInputElement>("[data-facet-key=effects] [name=effect_match]")!;
    const toggle = async (value: string) => {
      root.querySelector<HTMLInputElement>('[name=effects][value=' + value + ']')!.click();
      await vi.waitFor(() => expect(root.querySelector(".search-results")?.getAttribute("aria-busy")).toBe("false"));
    };
    try {
      await vi.waitFor(() => expect(match()).toBeTruthy());
      expect(api.catalog.mock.calls[0]![0].effect_match).toBeUndefined();
      expect(match().closest("label")!.hidden).toBe(true);
      await toggle("bleed");
      expect(match().closest("label")!.hidden).toBe(true);
      await toggle("frost");
      expect(match().closest("label")!.hidden).toBe(false);
      match().focus();
      match().click();
      expect(api.catalog.mock.calls.at(-1)![0]).toMatchObject({ effects: ["bleed", "frost"], effect_match: "all" });
      await toggle("bleed");
      expect(match().checked).toBe(false);
      expect(api.catalog.mock.calls.at(-1)![0].effect_match).toBeUndefined();
      expect(root.querySelector(".selected-filters")?.textContent).not.toContain("同时具备");
    } finally { dispose(); root.remove(); }
  });

  it("blocks conflicting limits on a shared link until repaired in the filter panel", async () => {
    const params = new URLSearchParams("category=weapons");
    params.append("numeric", JSON.stringify({ field: "weight", operator: "gt", value: 6 }));
    params.append("numeric", JSON.stringify({ field: "weight", operator: "lt", value: 3 }));
    const { root, api, dispose } = mount(params.toString(), { ...response, numeric_fields: { weapon: ["weight"] } });
    try {
      const alert = root.querySelector<HTMLElement>(".search-primary .form-error")!;
      expect(api.catalog).not.toHaveBeenCalled();
      expect(alert.textContent).toContain("互相冲突");
      expect(root.querySelectorAll(".numeric-row [aria-invalid=true]")).toHaveLength(2);
      root.querySelector<HTMLButtonElement>(".numeric-remove")!.click();
      await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
      expect(api.catalog.mock.calls.at(-1)![0].numeric_conditions).toEqual([{ field: "weight", operator: "lt", value: 3 }]);
      expect(alert.hidden).toBe(true);
    } finally { dispose(); root.remove(); }
  });

  it("lets the player correct an over-limit shared numeric search before requesting results", async () => {
    const params = new URLSearchParams("category=weapons");
    for (let n = 0; n < 21; n++) params.append("numeric", JSON.stringify({ field: "weight", operator: "gt", value: n }));
    const { root, api, dispose } = mount(params.toString(), { ...response, numeric_fields: { weapon: ["weight"] } });
    try {
      expect(api.catalog).not.toHaveBeenCalled();
      expect(root.querySelector(".search-primary .form-error")?.textContent).toContain("20");
      expect(root.querySelector("form")!.dataset.numericComplete).toBe("false");
      expect(root.querySelectorAll(".numeric-row [aria-invalid=true]")).toHaveLength(1);
      root.querySelector<HTMLButtonElement>(".numeric-row:last-child .numeric-remove")!.click();
      await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
      expect(api.catalog.mock.calls.at(-1)![0].numeric_conditions).toHaveLength(20);
      expect(root.querySelector<HTMLElement>(".form-error")!.hidden).toBe(true);
      expect(root.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.disabled).toBe(true);
      root.querySelector<HTMLButtonElement>(".numeric-remove")!.click();
      expect(root.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.disabled).toBe(false);
    } finally { dispose(); root.remove(); }
  });

  it("opens only the next item category and filters a selected parent before the leaf", async () => {
    const data = { ...response, facets: { subcategories: [{ value: "items.crafting.animals", count: 4 }] },
      category_labels: { "items.crafting": "制作材料", "items.crafting.animals": "动物素材" } };
    const view = mount("", data as unknown as typeof response);
    await vi.waitFor(() => expect(view.root.querySelector(".catalog-results")).not.toBeNull());
    view.root.querySelector<HTMLInputElement>('[name=category][value=items]')!.click();
    expect(view.root.querySelector('[value="items.crafting.animals"]')).toBeNull();
    view.root.querySelector<HTMLInputElement>('[value="items.crafting"]')!.click();
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ subcategories: ["items.crafting"] });
    expect(view.root.querySelector('[value="items.crafting.animals"]')).not.toBeNull();
    view.dispose();
  });
  it("selects one category, refreshes immediately and removes the previous category's facets", async () => {
    const data = { ...response, facets: { ...response.facets,
      weapon_types: [{ value: "5", count: 20 }], factions: [{ value: "ranni", label: "菈妮一方", count: 5 }] } };
    const view = mount("", data);
    document.body.append(view.root);
    await vi.waitFor(() => expect(view.root.querySelector("[name=weapon_types]")).not.toBeNull());
    const form = view.root.querySelector("form")!;
    const weaponTypes = form.querySelector<HTMLInputElement>("[name=weapon_types]")!;
    const faction = form.querySelector<HTMLInputElement>("[name=factions]")!;
    expect(weaponTypes.closest("details")!.hidden).toBe(true);
    expect(faction.closest("details")!.hidden).toBe(true);
    const weapon = form.querySelector<HTMLInputElement>('[name=category][value=weapons]')!;
    weapon.click();
    expect(form.querySelector("[name=weapon_types]")!.closest("details")!.open).toBe(true);
    expect(form.querySelector("[name=weapon_types]")!.closest("details")!.hidden).toBe(false);
    expect(form.querySelector("[name=factions]")!.closest("details")!.hidden).toBe(true);
    const effect = form.querySelector<HTMLInputElement>("[name=effects]")!;
    effect.click();
    expect(view.root.textContent).toContain("出血 ×");
    form.querySelector<HTMLInputElement>('[name=category][value=characters]')!.click();
    expect(form.querySelector("[name=factions]")!.closest("details")!.hidden).toBe(false);
    expect(form.querySelector("[name=factions]")!.closest("details")!.open).toBe(true);
    form.querySelector<HTMLInputElement>("[name=factions]")!.click();
    expect(form.querySelector<HTMLInputElement>("[name=effects]")!.checked).toBe(false);
    expect(form.querySelector<HTMLInputElement>("[name=effects]")!.disabled).toBe(true);
    expect(form.querySelectorAll('[name=category]:checked')).toHaveLength(1);
    expect(view.root.querySelector(".selected-filters")!.textContent).not.toContain("出血");
    await vi.waitFor(() => expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ factions: ["ranni"] }));
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ types: ["character", "other_npc"], factions: ["ranni"] });
    expect(view.api.catalog.mock.calls.at(-1)![0]).not.toHaveProperty("effects");
    form.reset();
    expect(form.querySelector<HTMLInputElement>('[name=category][value=characters]')!.checked).toBe(false);
    expect(form.querySelector<HTMLInputElement>("[name=factions]")!.closest("details")!.hidden).toBe(true);
    view.dispose();
    view.root.remove();
  });

  it.each(["zh", "en"] as const)("lists entries without a total and keeps one search form (%s)", async lang => {
    setLocale(lang, false);
    const view = mount("types=weapon&scope=base", { ...response, items: [{ ...response.items[0]!, name_en: "Test Weapon" }] });
    await vi.waitFor(() => expect(view.root.querySelector(".result-link")?.textContent).toBe(lang === "zh" ? "测试武器" : "Test Weapon"));
    expect(view.root.querySelector(".results-header h2")?.textContent).toBe(lang === "zh" ? "词条" : "Entries");
    expect(view.root.querySelector(".results-header")?.textContent).not.toContain("61");
    expect(view.root.querySelector(".catalog-page-status")?.textContent).toBe(lang === "zh" ? "第 1 页，共 3 页" : "Page 1 of 3");
    expect(view.api.catalog.mock.calls[0]![0]).toMatchObject({ query: "", types: ["weapon"], scope: "base" });
    expect(view.api.search).not.toHaveBeenCalled();
    expect(view.root.querySelectorAll("form")).toHaveLength(1);
    expect(view.root.querySelector(".catalog-results a")?.getAttribute("href")).toContain("er%3Aweapon%3A1");
    if (lang === "zh") expect(view.root.querySelector(".catalog-result-name .result-name-en")?.textContent).toBe("Test Weapon");
    else expect(view.root.querySelector(".catalog-result-name")?.textContent).toBe("Test Weapon");
    view.dispose();
  });

  it("keeps detailed scope when adding and clearing a keyword, and resets the page", async () => {
    const view = mount("type=weapon&effects=bleed&offset=30");
    await vi.waitFor(() => expect(view.root.querySelector(".catalog-results")).not.toBeNull());
    const form = view.root.querySelector("form")!;
    const input = form.querySelector<HTMLInputElement>("[name=query]")!;
    input.value = "出血的刀";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(view.api.search).toHaveBeenCalledTimes(1));
    expect(view.api.search.mock.calls[0]![0]).toMatchObject({ query: "出血的刀", entity_types: ["weapon"],
      catalog_filters: { effects: ["bleed"] } });
    expect(view.navigate.mock.calls.at(-1)![0]).not.toContain("offset=");
    input.value = "";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(view.api.catalog).toHaveBeenCalledTimes(2));
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ query: "", types: ["weapon"], effects: ["bleed"], offset: 0 });
    view.dispose();
  });

  it("cancels a pending browse when searching and ignores stale catalogue data", async () => {
    let resolve!: (data: unknown) => void;
    const root = document.createElement("div");
    const api = { catalog: vi.fn().mockReturnValue(new Promise(r => { resolve = r; })),
      search: vi.fn().mockImplementation(async body => fixtureSearchResponse(body)) };
    const dispose = mountSearchPage(root, { api, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "" });
    root.querySelector<HTMLInputElement>("[name=query]")!.value = "月";
    root.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(root.querySelector(".result-groups .catalog-results")).not.toBeNull());
    expect(api.catalog.mock.calls[0]![1].aborted).toBe(true);
    resolve(response);
    await Promise.resolve();
    expect(root.querySelector(".catalog-pagination")).toBeNull();
    expect(root.textContent).not.toContain("测试武器");
    dispose();
  });

  it("preserves faction labels and multiple selections in keyword search", async () => {
    const data = { ...response, facets: { ...response.facets, factions: [
      { value: "carian", label: "卡利亚王室", count: 12 }, { value: "ranni", label: "菈妮一方", count: 5 }] } };
    const view = mount("factions=carian", data);
    await vi.waitFor(() => expect(view.root.textContent).toContain("卡利亚王室 ×"));
    view.root.querySelector<HTMLInputElement>('[name=factions][value=ranni]')!.checked = true;
    view.root.querySelector<HTMLInputElement>("[name=query]")!.value = "魔法师";
    view.root.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(view.api.search).toHaveBeenCalled());
    expect(view.api.search.mock.calls[0]![0].catalog_filters.factions).toEqual(["carian", "ranni"]);
    view.dispose();
  });

  it("normalizes legacy catalogue URLs without exposing a product mode", () => {
    const hash = searchHash(parseSearchState(new URLSearchParams("view=catalog&types=weapon&effects=bleed&offset=30")));
    expect(hash).toContain("type=weapon");
    expect(hash).toContain("effects=bleed");
    expect(hash).toContain("offset=30");
    expect(hash).not.toContain("view=");
  });
});

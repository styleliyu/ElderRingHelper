import { describe, expect, it, vi } from "vitest";
import { mountSearchPage } from "./page";
import { fixtureSearchResponse } from "../api/fixtures";
import { parseSearchState, searchHash } from "./state";

const response = { total: 61, offset: 0, limit: 30,
  items: [{ id: "er:weapon:1", name: "测试武器", type: "weapon", dlc: 0 }],
  facets: { types: [{ value: "weapon", count: 406 }], effects: [{ value: "bleed", count: 61 }],
    regions: [{ value: "Caelid", count: 24 }] } };

function mount(query = "", data = response) {
  const root = document.createElement("div");
  const api = { catalog: vi.fn().mockResolvedValue(data), search: vi.fn().mockImplementation(async body => fixtureSearchResponse(body)) };
  const navigate = vi.fn();
  const dispose = mountSearchPage(root, { api, query: new URLSearchParams(query), navigate, currentUrl: () => "" });
  return { root, api, navigate, dispose };
}

describe("unified browsing and search", () => {
  it("opens facets for selected categories and clears inapplicable conditions when deselected", async () => {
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
    const weapon = form.querySelector<HTMLInputElement>('[data-entity-types="weapon"]')!;
    weapon.click();
    expect(weaponTypes.closest("details")!.open).toBe(true);
    expect(weaponTypes.closest("details")!.hidden).toBe(false);
    expect(faction.closest("details")!.hidden).toBe(true);
    const effect = form.querySelector<HTMLInputElement>("[name=effects]")!;
    effect.click();
    expect(view.root.textContent).toContain("出血 ×");
    form.querySelector<HTMLInputElement>('[data-entity-types="character"]')!.click();
    expect(faction.closest("details")!.hidden).toBe(false);
    expect(faction.closest("details")!.open).toBe(true);
    faction.click();
    weapon.click();
    expect(effect.checked).toBe(false);
    expect(effect.disabled).toBe(true);
    expect(view.root.querySelector(".selected-filters")!.textContent).not.toContain("出血");
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(view.api.catalog).toHaveBeenCalledTimes(2));
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ types: ["character"], factions: ["ranni"] });
    expect(view.api.catalog.mock.calls.at(-1)![0]).not.toHaveProperty("effects");
    form.reset();
    expect(form.querySelector<HTMLInputElement>('[data-entity-types="character"]')!.checked).toBe(false);
    expect(form.querySelector<HTMLInputElement>("[name=factions]")!.closest("details")!.hidden).toBe(true);
    view.dispose();
    view.root.remove();
  });

  it("lists the complete range without a keyword and keeps one search form", async () => {
    const view = mount("types=weapon&scope=base");
    await vi.waitFor(() => expect(view.root.textContent).toContain("共 61 个词条"));
    expect(view.api.catalog.mock.calls[0]![0]).toMatchObject({ query: "", types: ["weapon"], scope: "base" });
    expect(view.api.search).not.toHaveBeenCalled();
    expect(view.root.querySelectorAll("form")).toHaveLength(1);
    expect(view.root.querySelector(".catalog-results a")?.getAttribute("href")).toContain("er%3Aweapon%3A1");
    view.dispose();
  });

  it("keeps detailed scope when adding and clearing a keyword, and resets the page", async () => {
    const view = mount("type=weapon&effects=bleed&regions=Caelid&offset=30");
    await vi.waitFor(() => expect(view.root.querySelector(".catalog-results")).not.toBeNull());
    const form = view.root.querySelector("form")!;
    const input = form.querySelector<HTMLInputElement>("[name=query]")!;
    input.value = "出血的刀";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(view.api.search).toHaveBeenCalledTimes(1));
    expect(view.api.search.mock.calls[0]![0]).toMatchObject({ query: "出血的刀", entity_types: ["weapon"],
      catalog_filters: { effects: ["bleed"], regions: ["Caelid"] } });
    expect(view.navigate.mock.calls.at(-1)![0]).not.toContain("offset=");
    input.value = "";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(view.api.catalog).toHaveBeenCalledTimes(2));
    expect(view.api.catalog.mock.calls.at(-1)![0]).toMatchObject({ query: "", types: ["weapon"], effects: ["bleed"], regions: ["Caelid"], offset: 0 });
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
    await vi.waitFor(() => expect(root.querySelector(".result-grid")).not.toBeNull());
    expect(api.catalog.mock.calls[0]![1].aborted).toBe(true);
    resolve(response);
    await Promise.resolve();
    expect(root.querySelector(".catalog-results")).toBeNull();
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

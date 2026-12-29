import { afterEach, expect, it } from "vitest";
import { toCatalogRequest } from "./catalog";
import { createSearchForm, stateFromForm } from "./filters";
import { parseSearchState, toSearchRequest } from "./state";

afterEach(() => document.body.replaceChildren());

it.each([
  ["item", "subcategories", "items.keys"],
  ["material", "subcategories", "items.crafting.plants"],
  ["consumable", "subcategories", "items.consumables.grease"],
  ["weapon", "weapon_types", "13"],
  ["shield", "weapon_types", "67"],
  ["character", "factions", "ranni"],
])("keeps the linked %s type and facet across an early submission and late counts", (type, facet, value) => {
  const params = new URLSearchParams({ type, [facet]: value });
  const form = createSearchForm(parseSearchState(params));
  document.body.append(form);
  const expected = { types: [type], [facet]: [value] };
  expect(toCatalogRequest(stateFromForm(form))).toMatchObject(expected);
  form.querySelector<HTMLInputElement>("[name=query]")!.value = "月";
  form.dispatchEvent(new Event("submit", { cancelable: true }));
  expect(toSearchRequest(stateFromForm(form))).toMatchObject({
    query: "月", entity_types: [type], catalog_filters: { [facet]: [value] },
  });
  const detail = { facets: { [facet]: [{ value, count: 1 }] }, type_counts: { [type]: 1 } };
  for (const event of ["facetmeta", "facetdata"]) {
    form.dispatchEvent(new CustomEvent(event, { detail }));
    expect(toCatalogRequest(stateFromForm(form))).toMatchObject(expected);
  }
});

it("keeps the full equipment category when no type was linked and the player selects weapons", () => {
  const form = createSearchForm(parseSearchState(new URLSearchParams()));
  document.body.append(form);
  form.querySelector<HTMLInputElement>("[name=category][value=weapons]")!.click();
  expect(stateFromForm(form).entityTypes).toEqual(["weapon", "shield", "ammo"]);
});

it("does not restore a linked subtype cleared by the player while counts are pending", () => {
  const form = createSearchForm(parseSearchState(new URLSearchParams("type=shield")));
  document.body.append(form);
  form.querySelector<HTMLInputElement>("[name=entity_type][value=shield]")!.click();
  const detail = { facets: {}, type_counts: { weapon: 10, shield: 2 } };
  form.dispatchEvent(new CustomEvent("facetmeta", { detail }));
  expect(stateFromForm(form).entityTypes).toEqual(["weapon", "shield", "ammo"]);
});

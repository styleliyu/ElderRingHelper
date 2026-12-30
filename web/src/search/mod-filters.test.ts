import { afterEach, describe, expect, it } from "vitest";
import { renderDatasetPicker } from "../datasets";
import { setLocale } from "../i18n";
import { toCatalogRequest, type CatalogResponse } from "./catalog";
import { mountFilterPanel } from "./filter-panel";
import { createSearchForm, stateFromForm } from "./filters";
import { parseSearchState, serializeSearchState, toSearchRequest } from "./state";

const catalog: CatalogResponse = {
  total: 12, offset: 0, limit: 30, items: [],
  type_counts: { weapon: 5, armor: 3, incantation: 3, mechanic: 1 },
  category_counts: { all: 12, weapons: 5, armor: 3, spells: 3, mechanics: 1 },
  numeric_fields: { weapon: ["requirements.strength", "weight"], armor: ["weight"], incantation: ["fp_cost"] },
  facets: { weapon_types: [{ value: "3", count: 2 }], armor_slots: [{ value: "head", count: 1 }] },
};
const range = { field: "weight", operator: "between", value: 0, upper: 5.5 };

function guide(query = "") {
  const form = createSearchForm(parseSearchState(new URLSearchParams(query)), "guide", true);
  document.body.append(form);
  return form;
}

function update(form: HTMLFormElement, detail = catalog, event = "facetdata") {
  form.dispatchEvent(new CustomEvent(event, { detail }));
}

function edit(form: HTMLFormElement, name: string, value: string) {
  const input = form.querySelector<HTMLInputElement | HTMLSelectElement>(`[name="${name}"]`)!;
  input.value = value;
  input.dispatchEvent(new Event(input instanceof HTMLInputElement ? "input" : "change", { bubbles: true }));
  return input;
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

it("keeps the original game’s location example out of other libraries and categories", () => {
  const state = parseSearchState(new URLSearchParams("category=locations"));
  const original = createSearchForm(state, "eldenring");
  document.body.append(original);
  const input = original.querySelector<HTMLInputElement>("[name=query]")!;
  expect(input.placeholder).toContain("小黄金树");
  original.querySelector<HTMLInputElement>('[name=category][value=weapons]')!.click();
  expect(input.placeholder).toBe("武器名称或描述");
  const mod = createSearchForm(state, "convergence");
  expect(mod.querySelector<HTMLInputElement>("[name=query]")!.placeholder).toBe("地点名称或描述");
});

it("describes only the current library’s available category when its metadata arrives", () => {
  const form = createSearchForm(parseSearchState(new URLSearchParams("category=spells")), "convergence");
  document.body.append(form);
  const input = form.querySelector<HTMLInputElement>("[name=query]")!;
  expect(input.placeholder).toBe("法术名称或描述");
  update(form);
  expect(input.placeholder).toBe("祷告名称或描述");
  form.querySelector<HTMLInputElement>('[name=category][value=mechanics]')!.click();
  expect(input.placeholder).toBe("机制名称或描述");
  form.querySelector<HTMLInputElement>('[name=category][value=all]')!.click();
  expect(input.placeholder).toContain("名称或描述，例如");
});

describe("public name-only catalogs", () => {
  it("keeps only categories and types, even after late detailed facets and a reset", () => {
    const params = new URLSearchParams("q=Star&mode=name&type=weapon&illustrated=1&weapon_types=3&context=pve&theme=fire");
    params.append("numeric", JSON.stringify(range));
    const state = parseSearchState(params);
    const dispose = renderDatasetPicker(document.createElement("div"), [{
      id: "erte-guide", label: "ERTE", available: true, scope: "excerpt", capabilities: { catalog_names_only: true },
    }], ["erte-guide"], () => {});
    const form = createSearchForm(state, "erte-guide", true);
    dispose();
    document.body.append(form);
    const unsupported = ".illustrated-filter, .numeric-filters, .catalog-facets, [name=content_scope], [name=mod_diff], option[value=visual]";
    expect(form.querySelector(unsupported)).toBeNull();
    update(form, { ...catalog, illustrated: 3 }, "facetmeta");
    form.dispatchEvent(new Event("enablevisual"));
    expect(form.querySelector(unsupported)).toBeNull();
    expect(stateFromForm(form).statContext).toBe("any");
    expect(stateFromForm(form).filters).toEqual({});
    expect(toCatalogRequest(stateFromForm(form))).toEqual({
      query: "Star", name_only: true, types: ["weapon"], scope: "all", offset: 0, limit: 30,
    });
    form.querySelector<HTMLInputElement>("[name=category][value=armor]")!.click();
    update(form);
    expect(stateFromForm(form).entityTypes).toEqual(["armor"]);
    form.dispatchEvent(new Event("clearfilters"));
    expect(form.querySelector(unsupported)).toBeNull();
    expect(form.querySelector(".selected-filters")?.childElementCount).toBe(0);
    expect(stateFromForm(form).entityTypes).toEqual([]);

    const local = createSearchForm(state, "erte-guide", true);
    update(local, { ...catalog, illustrated: 3 });
    expect(local.querySelector<HTMLInputElement>("[name=illustrated]")?.checked).toBe(true);
    expect(stateFromForm(local).catalogFilters).toMatchObject({ weapon_types: ["3"], numeric_conditions: [range] });
  });

  it.each(["zh", "en"] as const)("describes title matching in both search modes (%s)", locale => {
    setLocale(locale, false);
    const form = createSearchForm(parseSearchState(new URLSearchParams("q=Star&all=1")), "erte-guide", true, false, true);
    document.body.append(form);
    const query = form.querySelector<HTMLInputElement>("[name=query]")!;
    const hint = form.querySelector(".search-query-hint")!;
    expect(stateFromForm(form).requireAllTerms).toBe(true);
    for (const mode of ["text", "name", "text"]) {
      edit(form, "mode", mode);
      expect(query.placeholder).toMatch(locale === "zh" ? /中.*英文名称/ : /Chinese or English name/);
      expect(query.placeholder + hint.textContent).not.toMatch(/别名|玩法|正文|alias|gameplay|description/i);
    }
  });
});

describe("documented Mod equipment fields", () => {
  it("shows only the documented fields and drops incompatible filters on a category change", () => {
    const form = guide();
    expect(form.querySelector(".numeric-filters")).toBeNull();
    update(form, { ...catalog, numeric_fields: {} });
    expect(form.querySelector(".numeric-filters")).toBeNull();
    update(form);
    expect(form.querySelector(".stat-source")?.textContent).toContain("未标注项不参加匹配");
    expect(form.querySelector("[name=content_scope], [name=mod_diff]")).toBeNull();
    function choose(category: string) {
      form.querySelector<HTMLInputElement>(`[name=category][value=${category}]`)!.click();
      return [...form.querySelectorAll(".numeric-shortcuts button")].map(button => button.textContent);
    }
    expect(choose("weapons")).toEqual(["力量需求", "重量"]);
    const weapon = form.querySelector<HTMLInputElement>("[name=weapon_types]")!;
    expect(weapon.dataset.label).toBe("直剑");
    weapon.click();
    form.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.click();
    edit(form, "numeric_value", "17");
    expect(toCatalogRequest(stateFromForm(form))).toMatchObject({
      weapon_types: ["3"], numeric_conditions: [{ field: "requirements.strength", operator: "gt", value: 17 }],
    });
    expect(choose("armor")).toEqual(["重量"]);
    const slot = form.querySelector<HTMLInputElement>("[name=armor_slots]")!;
    expect(slot.dataset.label).toBe("头部");
    slot.click();
    expect(stateFromForm(form).catalogFilters).toEqual({ armor_slots: ["head"] });
    expect(choose("spells")).toEqual(["专注值消耗"]);
    expect(stateFromForm(form).catalogFilters).toBeUndefined();
    choose("mechanics");
    expect(form.querySelector(".numeric-filters")).toBeNull();
  });

  it("retains zero, decimal bounds, and a zero-result weapon type through keyword and browse links", () => {
    const query = new URLSearchParams("q=剑&category=weapons&type=weapon&weapon_types=3");
    query.append("numeric", JSON.stringify(range));
    const form = guide(query.toString());
    const filters = { weapon_types: ["3"], numeric_conditions: [range] };
    expect(stateFromForm(form).catalogFilters).toEqual(filters);
    update(form, { ...catalog, facets: { weapon_types: [{ value: "3", count: 0 }] } });
    const state = stateFromForm(form);
    expect(parseSearchState(serializeSearchState(state)).catalogFilters).toEqual(filters);
    expect(toSearchRequest(state)).toMatchObject({ query: "剑", entity_types: ["weapon"], catalog_filters: filters });
    expect(toCatalogRequest({ ...state, query: "" })).toMatchObject(filters);
    form.dispatchEvent(new Event("clearfilters"));
    expect(stateFromForm(form).catalogFilters).toBeUndefined();
  });

  it.each([true, false])("restores an unrestricted range before late metadata arrives (multi = %s)", multi => {
    setLocale("en", false);
    const query = new URLSearchParams({ numeric: JSON.stringify(range) });
    const form = createSearchForm(parseSearchState(query), multi ? "multi" : "guide", !multi, multi);
    update(form, { ...catalog, numeric_fields: {} }, "facetmeta");
    if (multi) update(form, { ...catalog, numeric_fields: {}, facets: {} });
    expect(stateFromForm(form).catalogFilters?.numeric_conditions).toEqual([range]);
    update(form);
    expect(form.querySelector(".stat-source")?.textContent).toContain("documented values");
    expect(form.querySelector<HTMLInputElement>("[name=weapon_types]")?.dataset.label).toBe("Straight Sword");
    expect(form.querySelector<HTMLInputElement>("[name=armor_slots]")?.dataset.label).toBe("Head");
    expect(form.querySelector<HTMLSelectElement>("[name=numeric_field]")?.selectedOptions[0]?.textContent).toBe("Weight");
    expect(stateFromForm(form).catalogFilters?.numeric_conditions).toEqual([range]);
    expect(stateFromForm(form).entityTypes).toEqual([]);
  });

  it("points to the invalid end of a mobile range, then accepts an equal bound", () => {
    const form = guide("category=armor");
    const workspace = document.createElement("div"), results = document.createElement("div");
    document.body.append(workspace);
    workspace.append(form, results);
    update(form);
    const dispose = mountFilterPanel(workspace, form, results);
    try {
      const toggle = form.querySelector<HTMLButtonElement>(".filter-orb")!;
      const done = form.querySelector<HTMLButtonElement>(".filter-close")!;
      toggle.click();
      form.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.click();
      edit(form, "numeric_operator", "between");
      edit(form, "numeric_value", "8");
      const upper = edit(form, "numeric_upper", "5");
      expect(form.dataset.numericComplete).toBe("false");
      expect(stateFromForm(form).catalogFilters).toBeUndefined();
      done.click();
      expect(document.activeElement).toBe(upper);
      expect(toggle.getAttribute("aria-expanded")).toBe("true");
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      expect(toggle.getAttribute("aria-expanded")).toBe("false");
      toggle.click();
      expect(document.activeElement).toBe(upper);
      edit(form, "numeric_upper", "8");
      done.click();
      expect(form.dataset.numericComplete).toBe("true");
      expect(document.activeElement).toBe(toggle);
      expect(stateFromForm(form).catalogFilters?.numeric_conditions).toEqual([{ ...range, value: 8, upper: 8 }]);
    } finally {
      dispose();
    }
  });
});

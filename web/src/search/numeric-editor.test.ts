import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { toCatalogRequest, type CatalogResponse } from "./catalog";
import { mountFilterPanel } from "./filter-panel";
import { createSearchForm, stateFromForm } from "./filters";
import { multiSearchHash, readMultiView } from "./multi-state";
import { parseSearchState, serializeSearchState, toSearchRequest } from "./state";

const catalog: CatalogResponse = {
  total: 7, limit: 30, offset: 0, items: [], facets: {}, type_counts: { weapon: 6, sorcery: 1 },
  numeric_fields: {
    weapon: ["requirements.strength", "requirements.dexterity", "weight", "status_buildup.bleed"],
    sorcery: ["fp_cost"],
  },
};
const ids = ["eldenring", "mod"];

function formWith(query = new URLSearchParams(), multi = true) {
  const form = createSearchForm(parseSearchState(query), multi ? "multi" : "guide", !multi, multi);
  document.body.append(form);
  form.dispatchEvent(new CustomEvent("facetdata", { detail: catalog }));
  return form;
}

function edit(row: Element, field: string, value: string) {
  const control = row.querySelector<HTMLInputElement | HTMLSelectElement>("[name=numeric_" + field + "]")!;
  control.value = value;
  control.dispatchEvent(new Event(control instanceof HTMLInputElement ? "input" : "change", { bubbles: true }));
  return control;
}

function add(form: HTMLFormElement, stat: string, comparison: string, value: string) {
  form.querySelector<HTMLButtonElement>(".numeric-shortcuts button")!.click();
  const row = form.querySelector<HTMLElement>(".numeric-row:last-child")!;
  edit(row, "field", stat);
  edit(row, "operator", comparison);
  edit(row, "value", value);
  return row;
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
  history.replaceState(null, "", location.pathname);
});

describe("equipment stat editor", () => {
  it.each([true, false])("sends inclusive, documented caps through existing catalog, search and link formats (multi = %s)", multi => {
    const form = formWith(new URLSearchParams("q=剑"), multi);
    add(form, "requirements.strength", "lte", "16");
    add(form, "requirements.dexterity", "lte", "0");
    add(form, "weight", "lte", "5.5");
    const numeric_conditions = [
      { field: "requirements.strength", operator: "between", value: 0, upper: 16 },
      { field: "requirements.dexterity", operator: "between", value: 0, upper: 0 },
      { field: "weight", operator: "between", value: 0, upper: 5.5 },
    ];
    const state = stateFromForm(form);
    expect(toSearchRequest(state)).toMatchObject({ query: "剑", catalog_filters: { numeric_conditions } });
    expect(toCatalogRequest({ ...state, query: "" })).toMatchObject({ numeric_conditions });
    const restored = formWith(serializeSearchState(state), multi);
    expect(stateFromForm(restored).catalogFilters).toEqual({ numeric_conditions });
    expect([...restored.querySelectorAll<HTMLInputElement>("[name=numeric_value]")].map(el => el.value)).toEqual(["16", "0", "5.5"]);
    expect(restored.querySelector(".selected-filters")?.textContent).toContain("至多 0");
    expect(restored.querySelector("[name=numeric_value]")?.getAttribute("aria-label")).toContain("包含 0 和上限");
    expect(restored.querySelector("[name=numeric_value]")?.getAttribute("aria-label")).toContain("包含 0 和上限");
  });

  it("keeps the upper endpoint when expanding a cap and restores explicit ranges outside the cap allowlist", () => {
    setLocale("en", false);
    const form = formWith();
    const row = add(form, "weight", "lte", "0");
    expect(row.querySelector("option[value=lte]")?.textContent).toBe("At most");
    const lower = row.querySelector<HTMLInputElement>("[name=numeric_value]")!;
    const upper = row.querySelector<HTMLInputElement>("[name=numeric_upper]")!;
    expect(upper.disabled).toBe(true);
    edit(row, "operator", "between");
    expect([lower.value, upper.value, upper.disabled]).toEqual(["0", "0", false]);
    edit(row, "value", "2");
    edit(row, "upper", "6.75");
    edit(row, "operator", "lte");
    expect(lower.value).toBe("6.75");
    edit(row, "field", "fp_cost");
    expect(row.querySelector("option[value=lte]")).toBeNull();
    expect([lower.value, upper.value, upper.hidden]).toEqual(["0", "6.75", false]);
    edit(row, "field", "status_buildup.bleed");
    expect(row.querySelector("option[value=lte]")).toBeNull();
    edit(row, "field", "weight");
    edit(row, "value", "-2");
    const restored = formWith(serializeSearchState(stateFromForm(form)));
    expect(restored.querySelector<HTMLSelectElement>("[name=numeric_operator]")?.value).toBe("between");
    expect(stateFromForm(restored).catalogFilters?.numeric_conditions).toEqual([
      { field: "weight", operator: "between", value: -2, upper: 6.75 },
    ]);
  });

  it("finds mutually exclusive endpoints without blocking a shared inclusive value or another stat", () => {
    const form = formWith();
    const first = add(form, "weight", "gt", "5");
    add(form, "requirements.strength", "lt", "5");
    const last = add(form, "weight", "lte", "5");
    expect(form.dataset.numericComplete).toBe("false");
    expect(form.querySelectorAll(".numeric-row [aria-invalid=true]")).toHaveLength(2);
    expect(form.querySelector(".numeric-message")?.textContent).toContain("重量的条件互相冲突");
    edit(first, "operator", "eq");
    expect(form.dataset.numericComplete).toBe("true");
    edit(last, "operator", "lt");
    expect(form.dataset.numericComplete).toBe("false");
    last.querySelector<HTMLButtonElement>(".numeric-remove")!.click();
    expect(form.dataset.numericComplete).toBe("true");
    expect(form.querySelector(".numeric-row [aria-invalid=true]")).toBeNull();
    expect(form.querySelector<HTMLElement>(".numeric-message")!.hidden).toBe(true);
  });

  it("directs mobile focus to the invalid limit, disables sharing until corrected and accepts zero", () => {
    setLocale("en", false);
    const form = formWith();
    const workspace = document.createElement("div"), results = document.createElement("div");
    document.body.append(workspace);
    workspace.append(form, results);
    const dispose = mountFilterPanel(workspace, form, results);
    try {
      const copy = form.querySelector<HTMLButtonElement>("[data-action=copy-url]")!;
      form.querySelector<HTMLButtonElement>(".filter-orb")!.click();
      const row = add(form, "weight", "lte", "-1");
      const scroll = row.scrollIntoView = vi.fn();
      const done = form.querySelector<HTMLButtonElement>(".filter-close")!;
      done.click();
      expect(document.activeElement).toBe(row.querySelector("[name=numeric_value]"));
      expect(scroll).toHaveBeenCalledWith({ block: "center", behavior: "instant" });
      expect(copy.disabled).toBe(true);
      expect(form.querySelector(".numeric-message")?.textContent).toContain("zero or more");
      const category = form.dataset.category;
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
      expect(workspace.classList.contains("filters-open")).toBe(false);
      expect(form.querySelector(".form-error:not([hidden])")?.textContent).toContain("zero or more");
      form.querySelector<HTMLButtonElement>("button[data-category=talismans]")!.click();
      expect(form.dataset.category).toBe(category);
      expect(workspace.classList.contains("filters-open")).toBe(true);
      expect(document.activeElement).toBe(row.querySelector("[name=numeric_value]"));
      edit(row, "value", "0");
      done.click();
      expect(workspace.classList.contains("filters-open")).toBe(false);
      expect(copy.disabled).toBe(false);
    } finally {
      dispose();
    }
  });

  it("keeps validation with the first invalid row when correcting or deleting multiple conditions", () => {
    const form = formWith();
    const first = add(form, "weight", "between", "10");
    const second = add(form, "requirements.strength", "lte", "-1");
    const message = form.querySelector<HTMLElement>(".numeric-message")!;
    expect(message.parentElement).toBe(first);
    edit(first, "upper", "5");
    expect(message.textContent).toContain("下限不能大于上限");
    first.querySelector<HTMLButtonElement>(".numeric-remove")!.click();
    expect(message.parentElement).toBe(second);
    expect(message.textContent).toContain("不小于 0");
    second.querySelector<HTMLButtonElement>(".numeric-remove")!.click();
    expect(message.hidden).toBe(true);
    expect(form.querySelectorAll(".numeric-message")).toHaveLength(1);
    expect(form.dataset.numericComplete).toBe("true");
  });

  it("flushes an immediate copy before the debounce, even if a previous library just returned", () => {
    const form = formWith();
    const commit = vi.fn(() => {
      const hash = multiSearchHash({ state: stateFromForm(form), show: "mod", per: 12, pages: new Map() }, ids);
      history.replaceState(null, "", hash);
    });
    form.addEventListener("filterschange", event => {
      if (!(event as CustomEvent).detail.debounce) commit();
    });
    const copy = form.querySelector<HTMLButtonElement>("[data-action=copy-url]")!;
    const capture = vi.fn(() => readMultiView(new URLSearchParams(location.hash.split("?")[1]), ids));
    copy.onclick = capture;
    const row = add(form, "weight", "lte", "8.5");
    form.dispatchEvent(new CustomEvent("facetdata", { detail: { ...catalog, numeric_fields: {} } }));
    copy.click();
    expect(capture.mock.results[0]?.value).toMatchObject({
      show: "mod", per: 12, state: { catalogFilters: { numeric_conditions: [
        { field: "weight", operator: "between", value: 0, upper: 8.5 },
      ] } },
    });
    edit(row, "value", "8.5");
    copy.click();
    expect(commit).toHaveBeenCalledOnce();
    edit(row, "value", "");
    copy.click();
    expect(capture).toHaveBeenCalledTimes(2);
    form.dispatchEvent(new Event("clearfilters"));
    expect(copy.disabled).toBe(false);
  });
});

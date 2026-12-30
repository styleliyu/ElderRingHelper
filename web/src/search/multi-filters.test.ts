import { afterEach, describe, expect, it } from "vitest";
import type { DatasetChoice } from "../api/types";
import { setLocale } from "../i18n";
import type { CatalogResponse } from "./catalog";
import { createSearchForm, stateFromForm } from "./filters";
import { multiFilters } from "./multi-filters";
import { multiSearchHash, readMultiView, selectedRegions, unsupportedFilter } from "./multi-state";
import { parseSearchState, serializeSearchState } from "./state";

type Group = {
  choice: DatasetChoice;
  inventory?: CatalogResponse;
  catalog?: CatalogResponse;
  facets?: CatalogResponse["facets"];
};
const row = (value: string, count = 1) => ({ value, count });
const filters = () => {
  const params = new URLSearchParams("type=weapon&guide_roles=fixed_art&regions=Limgrave&acquisition_types=merchant&illustrated=1");
  params.set("numeric", JSON.stringify({ field: "weight", operator: "lt", value: 7 }));
  return parseSearchState(params);
};
function group(id: string, label: string, patch: Partial<CatalogResponse> = {}): Group {
  const { facets, ...metadata } = patch;
  const inventory: CatalogResponse = {
    offset: 0, limit: 1, items: [], total: 5, illustrated: 3,
    type_counts: { weapon: 3, armor: 2 }, numeric_fields: { weapon: ["weight"] },
    facets: {
      regions: [row("Limgrave")], guide_roles: [row("fixed_art")],
      acquisition_types: [row("merchant")], ...facets,
    },
    ...metadata,
  };
  return { choice: { id, label, available: true }, inventory, catalog: inventory, facets: inventory.facets };
}
function setup(groups: Group[], initial = filters()) {
  const form = createSearchForm(initial, "multi", false, true);
  document.body.append(form);
  const update = multiFilters(form, groups.map(source => source.choice), initial);
  const sync = () => update(stateFromForm(form), groups);
  form.addEventListener("filterschange", sync);
  update(initial, groups);
  return { form, sync, notice: form.querySelector<HTMLElement>(".filter-notice")! };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("cross-library filter coverage", () => {
  it("uses the selected values, preserving alternatives, all-effects and item category branches", () => {
    const source = group("one", "甲", {
      facets: {
        acquisition_types: [row("enemy_drop"), row("merchant", 0)],
        effects: [row("bleed")], subcategories: [row("items.tools.pots")],
        mod_diff: [row("modified")], guide_roles: [row("ingredient")],
      },
    });
    const reason = (params: string) => unsupportedFilter(
      source.choice, parseSearchState(new URLSearchParams(params)), source.inventory,
    );
    expect(reason("acquisition_types=merchant")).toBeTruthy();
    expect(reason("acquisition_types=merchant")).toContain("获取途径");
    expect(reason("acquisition_types=merchant&acquisition_types=enemy_drop")).toBeUndefined();
    expect(reason("guide_roles=fixed_art&guide_roles=ingredient")).toBeUndefined();
    expect(reason("effects=bleed&effects=frost&effect_match=all")).toBeTruthy();
    expect(reason("effects=bleed&effects=frost&effect_match=all")).toContain("武器固有效果");
    expect(reason("effects=bleed&effects=frost")).toBeUndefined();
    expect(reason("subcategories=items.tools")).toBeUndefined();
    expect(reason("subcategories=items.keys")).toBeTruthy();
    expect(reason("subcategories=items.keys")).toContain("物品类别");
    expect(reason("factions=missing")).toContain("词条类型");
    expect(unsupportedFilter(source.choice, parseSearchState(new URLSearchParams("factions=missing")), {
      ...source.inventory!, type_counts: { character: 5 },
    })).toContain("已知阵营");
    expect(reason("mod_diff=changed")).toBeUndefined();
    expect(reason("mod_diff=added")).toBeTruthy();
    expect(reason("type=shield")).toBeTruthy();
    expect(reason("type=weapon&type=shield")).toBeUndefined();
    const weapon = parseSearchState(new URLSearchParams("effects=bleed"));
    weapon.catalogFilters!.numeric_conditions = [{ field: "weight", operator: "lt", value: 4 }];
    expect(unsupportedFilter(source.choice, weapon, {
      ...source.inventory!, numeric_fields: { armor: ["weight"] },
    })).toBeTruthy();
    expect(selectedRegions(["Limgrave", "盖利德"], {
      ...source.inventory!, facets: { regions: [row("Limgrave", 0), { ...row("Caelid"), label: "盖利德" }] },
    })).toEqual(["盖利德"]);
  });

  it("intersects numeric type, acquisition, region, guide role and icon coverage and retains removable conditions", () => {
    const sources = [
      group("one", "青灰", { facets: { acquisition_types: [row("enemy_drop")] } }),
      group("two", "银叶", { facets: { guide_roles: [row("craftable")] } }),
      group("three", "白角", { numeric_fields: { armor: ["weight"] } }),
      group("four", "红枝", { illustrated: 0 }),
      group("five", "石塔", { facets: { regions: [row("Caelid")] } }),
    ];
    const { form, notice } = setup(sources);
    expect(notice.hidden).toBe(false);
    expect(notice.textContent).toContain("没有资料库同时支持");
    expect(form.querySelectorAll(".catalog-facets .multi-applies")).toHaveLength(0);
    expect(stateFromForm(form).catalogFilters).toEqual(filters().catalogFilters);
    form.querySelector<HTMLInputElement>("[name=acquisition_types][value=merchant]")!.click();
    expect(notice.textContent).toContain("1/5");
    expect(notice.textContent).toContain("青灰");
    expect(notice.textContent).not.toContain("银叶");
    expect(stateFromForm(form).catalogFilters?.acquisition_types).toBeUndefined();
    expect(stateFromForm(form).catalogFilters?.guide_roles).toEqual(["fixed_art"]);
    expect(stateFromForm(form).catalogFilters?.numeric_conditions).toHaveLength(1);
    const ids = sources.map(source => source.choice.id);
    const view = readMultiView(serializeSearchState(stateFromForm(form)), ids);
    const restored = multiSearchHash(view, ids);
    expect(restored).not.toContain("acquisition_types");
    expect(restored).toContain("guide_roles=fixed_art");
    expect(restored).toContain("illustrated=1");
    form.dispatchEvent(new Event("clearfilters"));
    form.dispatchEvent(new Event("filterschange"));
    expect(notice.hidden).toBe(true);
  });

  it("separates unknown coverage and unavailable datasets and does not infer support from filtered options", () => {
    setLocale("en", false);
    const pending: Group = { choice: { id: "pending", label: "待加载", available: true } };
    const offline: Group = { choice: { id: "offline", label: "离线", available: false } };
    const ready = group("known", "就绪");
    ready.facets = { acquisition_types: [] };
    const { form, sync, notice } = setup([ready, pending, offline]);
    expect(notice.textContent).toContain("1/3");
    expect(notice.textContent).toContain("pending");
    expect(notice.textContent).toContain("offline");
    expect(notice.getAttribute("role")).toBe("status");
    Object.assign(pending, group("pending", "待加载"));
    sync();
    expect(notice.textContent).toContain("2/3");
    expect(stateFromForm(form).catalogFilters?.acquisition_types).toEqual(["merchant"]);
  });

  it("retains an unsupported shared scope and unknown facet until manually removed", () => {
    const state = parseSearchState(new URLSearchParams("scope=dlc&guide_roles=recipe_book"));
    const { form, sync, notice } = setup([group("one", "甲"), group("two", "乙")], state);
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]")!;
    expect(scope.selectedOptions[0]?.disabled).toBe(false);
    form.querySelector<HTMLInputElement>("[name=illustrated]")!.click();
    sync();
    expect(stateFromForm(form).contentScope).toBe("dlc");
    expect(stateFromForm(form).catalogFilters?.guide_roles).toEqual(["recipe_book"]);
    expect(notice.textContent).toContain("没有资料库同时支持");
    scope.value = "all";
    scope.dispatchEvent(new Event("change", { bubbles: true }));
    form.querySelector<HTMLInputElement>("[name=guide_roles][value=recipe_book]")!.click();
    expect(scope.querySelector<HTMLOptionElement>("[value=dlc]")!.disabled).toBe(true);
    expect(notice.hidden).toBe(true);
  });

  it("keeps the icon filter usable while coverage is pending and removable when no source has icons", () => {
    const pending: Group = { choice: { id: "two", label: "乙", available: true } };
    const offline = group("three", "丙");
    offline.choice.available = false;
    const { form, sync } = setup([group("one", "甲", { illustrated: 0 }), pending, offline], parseSearchState(new URLSearchParams()));
    const input = form.querySelector<HTMLInputElement>("[name=illustrated]")!;
    const label = input.closest("label")!;
    expect(label.hidden).toBe(false);
    input.click();
    Object.assign(pending, group("two", "乙", { illustrated: 0 }));
    sync();
    expect(input.checked).toBe(true);
    expect(label.hidden).toBe(false);
    input.click();
    expect(label.hidden).toBe(true);
    pending.inventory!.illustrated = 4;
    sync();
    expect(label.hidden).toBe(false);
    expect(label.textContent).toBe("仅带图标");
    expect(label.querySelector("small")).toBeNull();
    expect(form.querySelector("[name=acquisition_types][value=merchant]")?.closest("label")?.textContent).toBe("购买");
    input.click();
    expect(form.querySelector("[name=acquisition_types][value=merchant]")?.closest("label")?.textContent).toContain("(2)");
  });

  it("keeps composing and selected text intact across slow libraries and applies only the latest facets", () => {
    const types = (n: number) => ({ facets: { weapon_types: Array.from({ length: n }, (_, i) => row(String(i + 1))) } });
    const second = group("other", "乙", types(15));
    const { form, sync } = setup([group("one", "甲", types(15)), second],
      parseSearchState(new URLSearchParams("category=weapons&weapon_types=1")));
    const field = () => form.querySelector<HTMLInputElement>("[data-facet-key=weapon_types] .facet-search-input")!;
    const initial = field();
    initial.focus();
    initial.dispatchEvent(new CompositionEvent("compositionstart"));
    initial.value = "zhijian";
    initial.dispatchEvent(new InputEvent("input", { isComposing: true }));
    const refresh = (count: number) => {
      Object.assign(second, group("other", "乙", types(count)));
      sync();
    };
    refresh(16);
    refresh(18);
    expect(field()).toBe(initial);
    expect(form.querySelectorAll("[name=weapon_types]")).toHaveLength(15);
    initial.value = "直剑";
    initial.dispatchEvent(new CompositionEvent("compositionend"));
    expect(form.querySelectorAll("[name=weapon_types]")).toHaveLength(18);
    expect(document.activeElement).toBe(field());
    expect(field().value).toBe("直剑");
    field().setSelectionRange(0, 1, "backward");
    refresh(20);
    expect(document.activeElement).toBe(field());
    expect([field().selectionStart, field().selectionEnd, field().selectionDirection]).toEqual([0, 1, "backward"]);
    expect(field().id).toBe(initial.id);
  });

  it("waits for all available type counts before hiding an apparently absent category", () => {
    const first = group("one", "甲", {
      category_counts: { all: 3, weapons: 3, armor: 0 }, type_counts: { weapon: 3 },
    });
    const loading: Group = { choice: { id: "two", label: "乙", available: true } };
    const { form, sync } = setup([first, loading], parseSearchState(new URLSearchParams()));
    const armor = form.querySelector<HTMLInputElement>("[name=category][value=armor]")!;
    expect(armor.disabled).toBe(false);
    expect(armor.getAttribute("aria-label") ?? armor.labels?.[0]?.textContent).toBe("防具");
    Object.assign(loading, group("two", "乙", {
      category_counts: { all: 2, weapons: 2, armor: 0 }, type_counts: { weapon: 2 },
    }));
    sync();
    expect(armor.disabled).toBe(true);
    expect(form.querySelector(".category-fieldset legend")?.textContent).toBe("分类");
    expect(form.querySelector(".category-fieldset small")).toBeNull();
    expect(form.querySelector("[value=weapons] + .category-choice")?.textContent).toBe("武器");
  });

  it("names the exception instead of listing nine supported libraries", () => {
    const sources = Array.from({ length: 9 }, (_, index) => group("source-" + index, "例库" + index));
    sources.push(group("missing", "无图库", { illustrated: 0 }));
    const { notice } = setup(sources);
    expect(notice.textContent).toContain("9/10");
    expect(notice.textContent).toContain("无图库");
    expect(notice.textContent).not.toContain("例库0");
  });
});

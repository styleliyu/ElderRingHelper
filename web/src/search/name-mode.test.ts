import { afterEach, describe, expect, it, vi } from "vitest";
import type { EntrySuggestions } from "../api/types";
import { setLocale } from "../i18n";
import { toCatalogRequest, type CatalogResponse } from "./catalog";
import { createSearchForm, stateFromForm } from "./filters";
import { iconSearchButton } from "./icon-dialog";
import { parseSearchState, serializeSearchState, validateSearchState } from "./state";
import { attachSuggestions } from "./suggestions";

function mount(params = "", dataset = "eldenring", guide = false, multi = false) {
  const form = createSearchForm(parseSearchState(new URLSearchParams(params)), dataset, guide, multi);
  document.body.append(form);
  const mode = form.querySelector<HTMLSelectElement>("select[name=mode]")!;
  const input = form.querySelector<HTMLInputElement>("[name=query]")!;
  const all = form.querySelector<HTMLInputElement>("[name=require_all_terms]")!;
  const hint = form.querySelector(".search-query-hint")!;
  const choose = (value: string) => {
    mode.value = value;
    mode.dispatchEvent(new Event("change", { bubbles: true }));
  };
  const type = (text: string) => {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  return { form, mode, input, all, hint, choose, type, read: () => stateFromForm(form) };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
  vi.useRealTimers();
});

describe("name search controls", () => {
  it.each(["name", "text"])("does not submit %s filters on local image selection", async mode => {
    const { form, choose, input, read } = mount("q=sword&mode=" + mode + "&offset=24&type=weapon");
    const previous = read();
    const changed = vi.fn(), upload = vi.fn(), submitted = vi.fn((event: Event) => event.preventDefault());
    const suggestions = vi.fn().mockResolvedValue({ items: [], unavailable: [] });
    const page = new AbortController();
    const trigger = iconSearchButton(upload, "eldenring", () => ({}), false, page.signal, { api: { suggestions } });
    form.querySelector(".search-bar")!.append(trigger);
    form.addEventListener("filterschange", changed);
    form.addEventListener("submit", submitted);
    const bitmap = { width: 128, height: 128, close: vi.fn() };
    vi.stubGlobal("createImageBitmap", vi.fn().mockResolvedValue(bitmap));
    const context = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(),
    } as unknown as CanvasRenderingContext2D);
    try {
      trigger.click();
      const dialog = document.querySelector<HTMLDialogElement>("dialog.icon-dialog[open]")!;
      const file = dialog.querySelector<HTMLInputElement>('input[type="file"]')!;
      expect(file.form).toBeNull();
      const header = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
      const image = { type: "image/png", size: 128, slice: () => ({ arrayBuffer: async () => header.buffer }) };
      Object.defineProperty(file, "files", { value: [image] });
      file.dispatchEvent(new Event("change", { bubbles: true }));
      await vi.waitFor(() => expect(dialog.querySelector("canvas")?.hidden).toBe(false));

      const lookup = dialog.querySelector<HTMLInputElement>(".icon-lookup__picker input")!;
      dialog.querySelector<HTMLDetailsElement>(".icon-lookup__picker")!.open = true;
      expect(lookup.form).toBeNull();
      lookup.value = "shield";
      lookup.dispatchEvent(new Event("input", { bubbles: true }));
      lookup.dispatchEvent(new Event("change", { bubbles: true }));
      const enter = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
      lookup.dispatchEvent(enter);
      expect(enter.defaultPrevented).toBe(true);
      expect(suggestions).toHaveBeenCalledOnce();
      expect(suggestions.mock.calls[0]?.[0]).toBe("shield");
      expect(upload).not.toHaveBeenCalled();
      expect(submitted).not.toHaveBeenCalled();
      expect(changed).not.toHaveBeenCalled();
      expect(input.value).toBe("sword");
      expect(read()).toEqual(previous);
      dialog.dispatchEvent(new Event("close"));
      expect(dialog.isConnected).toBe(false);
      expect(bitmap.close).toHaveBeenCalledOnce();
      expect(document.activeElement).toBe(trigger);
    } finally {
      page.abort();
      context.mockRestore();
      vi.unstubAllGlobals();
    }
    choose(mode === "name" ? "text" : "name");
    expect(changed).toHaveBeenCalledOnce();
  });

  it.each([
    ["eldenring", false, false], ["convergence", false, false], ["clever-guide", true, false],
    ["multi", false, true],
  ] as const)("keeps both ordinary modes available in %s", (dataset, guide, multi) => {
    const { form, mode, input, hint, all, choose, read } = mount("all=1&q=Dark++Moon+Ring", dataset, guide, multi);
    expect([...mode.options].map(option => option.text)).toEqual(["综合搜索", "按名称"]);
    expect(mode.nextElementSibling).toBe(input.closest(".search-query"));
    expect(all.checked).toBe(true);
    const changed = vi.fn();
    form.addEventListener("filterschange", changed);
    choose("name");
    expect(changed).toHaveBeenCalledOnce();
    expect(input.getAttribute("aria-describedby")).toBe(hint.id);
    expect(input.placeholder).toBe("名称或别名");
    expect(hint.textContent).toContain("完整短语");
    expect(hint.textContent).toContain("中英文名称与别名");
    expect(hint.textContent).toContain("不查正文");
    expect(all.disabled).toBe(true);
    expect(all.checked).toBe(false);
    expect(all.closest("label")!.hidden).toBe(true);
    expect(form.querySelector(".selected-filters")?.textContent).not.toContain("全部检索词");
    expect(read()).toMatchObject({ query: "Dark  Moon Ring", nameOnly: true, requireAllTerms: false });
    expect(toCatalogRequest(read())).toMatchObject({ name_only: true, query: "Dark  Moon Ring" });
    choose("text");
    expect(all.disabled).toBe(false);
    expect(all.checked).toBe(false);
    expect(read().nameOnly).toBeUndefined();
    expect(read().visual).toBeUndefined();
  });

  it("keeps empty name browsing and measures Unicode characters without truncating pasted words", () => {
    setLocale("en", false);
    const { input, mode, hint, type, read, choose } = mount("mode=name&all=1");
    expect(mode.selectedOptions[0]!.text).toBe("Name");
    expect(hint.textContent).toContain("Case-insensitive");
    expect(hint.textContent).toContain("200 characters");
    expect(hint.textContent).toContain("Leave blank to browse");
    expect(hint.textContent).toContain("names and aliases");
    expect(serializeSearchState(read()).toString()).toBe("mode=name");
    const phrase = "𠮷".repeat(200);
    type(phrase);
    expect(validateSearchState(read())).toBeNull();
    expect(input.hasAttribute("aria-invalid")).toBe(false);
    type(phrase + "刀");
    expect(read().query).toBe(phrase + "刀");
    expect(validateSearchState(read())).toContain("200");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    choose("text");
    expect(input.hasAttribute("aria-invalid")).toBe(false);
    choose("name");
    type("   ");
    expect(read()).toMatchObject({ query: "", nameOnly: true });
    expect(validateSearchState(read())).toBeNull();
  });

  it("adds appearance once, restores only an untouched old link and keeps user choices after delayed checks", () => {
    const old = mount("mode=visual&q=gold");
    const icon = document.createElement("button");
    icon.type = "button";
    icon.className = "icon-trigger";
    old.form.querySelector(".search-bar")!.append(icon);
    expect(old.mode.value).toBe("text");
    expect(old.mode.querySelector("[value=visual]")).toBeNull();
    for (let i = 0; i < 2; i++) old.form.dispatchEvent(new Event("enablevisual"));
    expect([...old.mode.options].map(option => option.value)).toEqual(["text", "name", "visual"]);
    expect(old.read().visual).toBe(true);
    old.choose("name");
    old.form.dispatchEvent(new Event("disablevisual"));
    expect(old.mode.value).toBe("name");
    expect(old.read().visual).toBeUndefined();
    expect(old.form.querySelector(".icon-trigger")).toBe(icon);
    const delayed = mount("mode=visual");
    delayed.choose("name");
    delayed.form.dispatchEvent(new Event("enablevisual"));
    expect(delayed.read().nameOnly).toBe(true);
    delayed.choose("visual");
    delayed.form.dispatchEvent(new Event("disablevisual"));
    expect(delayed.mode.value).toBe("text");
    expect(delayed.all.disabled).toBe(false);
    expect(delayed.read().visual).toBeUndefined();
  });

  it("restores the precise type for a name query before the first catalog counts arrive", () => {
    const { choose, read } = mount("q=Moon&type=weapon");
    expect(read().entityTypes).toEqual(["weapon", "shield", "ammo"]);
    choose("name");
    expect(read().entityTypes).toEqual(["weapon"]);
  });

  it("keeps filters and subtypes when a name returns no facet counts, then resets explicitly", () => {
    const params = new URLSearchParams("mode=name&q=星&type=weapon&weapon_types=3&illustrated=1&scope=dlc&effects=bleed");
    params.set("numeric", JSON.stringify({ field: "weight", operator: "lt", value: 4 }));
    const { form, read, input, mode } = mount(params.toString());
    const empty: CatalogResponse = { total: 0, offset: 0, limit: 30, items: [], facets: {}, numeric_fields: {} };
    form.dispatchEvent(new CustomEvent("facetdata", { detail: empty }));
    expect(read()).toMatchObject({
      nameOnly: true, entityTypes: ["weapon"], contentScope: "dlc",
      catalogFilters: { weapon_types: ["3"], effects: ["bleed"], illustrated: true,
        numeric_conditions: [{ field: "weight", operator: "lt", value: 4 }] },
    });
    expect(form.querySelector<HTMLInputElement>("[name=weapon_types]")!.checked).toBe(true);
    const changed = vi.fn();
    form.addEventListener("filterschange", changed);
    form.dispatchEvent(new CustomEvent("clearfilters", { detail: { nameOnly: true } }));
    expect(read().catalogFilters).toBeUndefined();
    expect(read().nameOnly).toBe(true);
    expect(input.value).toBe("");
    form.dispatchEvent(new Event("clearfilters"));
    expect(mode.value).toBe("text");
    expect(serializeSearchState(read()).toString()).toBe("");
    expect(changed).not.toHaveBeenCalled();
  });

  it("preserves incompatible legacy conditions for explicit validation without changing text resubmissions", () => {
    const { form, choose, read } = mount("q=Moon&theme=night&stat_min=0&context=pve");
    choose("name");
    expect(read()).toMatchObject({ statContext: "pve", filters: { theme: "night", stat_min: 0 } });
    expect(validateSearchState(read())).toContain("高级匹配");
    form.dispatchEvent(new CustomEvent("clearfilters", { detail: { nameOnly: true } }));
    expect(validateSearchState(read())).toBeNull();
    const restored = mount("mode=name&q=Moon&theme=night");
    expect(validateSearchState(restored.read())).toContain("高级匹配");
    restored.choose("text");
    restored.form.dispatchEvent(new Event("submit", { cancelable: true }));
    expect(restored.read()).toMatchObject({ statContext: "any", filters: {} });
    restored.choose("name");
    expect(validateSearchState(restored.read())).toBeNull();
  });

  it("keeps keyboard entry jumps separate from a phrase submission and dismisses stale suggestions", async () => {
    vi.useFakeTimers();
    const { form, input, type, choose, read } = mount("mode=name");
    const suggestions = vi.fn(async (): Promise<EntrySuggestions> => ({
      items: [{ dataset: "eldenring", id: "er:weapon:moon", type: "weapon", name: "月", name_en: "Moon" }],
      unavailable: [],
    }));
    const dispose = attachSuggestions(form, { suggestions }, ["eldenring"],
      () => [{ id: "eldenring", label: "原版", available: true }]);
    const press = (key: string) => input.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key, cancelable: true }));
    try {
      input.focus();
      type("moon");
      await vi.advanceTimersByTimeAsync(250);
      expect(input.getAttribute("aria-expanded")).toBe("true");
      expect(press("Enter")).toBe(true);
      expect(press("ArrowDown")).toBe(false);
      form.dispatchEvent(new Event("enablevisual"));
      choose("visual");
      expect(input.getAttribute("aria-expanded")).toBe("false");
      expect(press("Enter")).toBe(true);
      choose("name");
      expect(read()).toMatchObject({ nameOnly: true, query: "moon", requireAllTerms: false });
      expect(read().visual).toBeUndefined();
    } finally {
      dispose();
    }
  });
});

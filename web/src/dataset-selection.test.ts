import { afterEach, describe, expect, it, vi } from "vitest";
import type { DatasetChoice } from "./api/types";
import {
  datasetScopeLabel, datasetShortName, datasetVersion, guideScope, rememberDatasets, renderDatasetPicker, selectedDatasets,
} from "./datasets";
import { setLocale } from "./i18n";
import { renderSearchHeading } from "./atlas-header";
import { datasetFullName, datasetReferenceLabel, datasetRelease } from "./dataset-selection";
import { datasetHref, entryHash, selectionHref } from "./router";

const choices: DatasetChoice[] = [
  { id: "eldenring", label: "游戏原版", available: true, scope: "excerpt",
    release: { game: "eldenring", dataset: "eldenring", release: "1.17.1" } },
  { id: "convergence", label: "法魂 Mod", available: true, version: "convergence-3.0.2.0/regulation-11711000" },
  { id: "reforged-guide", label: "法环重铸 · 玩法指南", label_en: "Elden Ring Reforged · Gameplay Guide",
    available: true, scope: "excerpt", version: "guide-2026-12-26.1",
    mod_collection: { items: 90, with_facts: 78, illustrated: 46 } },
  { id: "offline", label: "离线库", label_en: "Offline", available: false },
];

const registryIds = [
  "eldenring", "convergence", "the-hollow-throne", "reforged-guide", "graceborne-guide",
  "clever-guide", "onimusha-guide", "golden-age-guide", "erte-guide", "age-of-night-guide",
];

const collections: DatasetChoice[] = [
  { id: "golden-age-guide", label: "褪色燃烧·黄金时代", label_en: "Golden Age",
    available: true, scope: "excerpt", version: "guide-2026-12-26.1" },
  { id: "erte-guide", label: "法环污染版（ERTE）", label_en: "Elden Ring Tainted Edition (ERTE)",
    available: true, scope: "excerpt", version: "erte-notes-2026-12-26.1" },
  { id: "age-of-night-guide", label: "黑夜时代", label_en: "The Age of Night",
    available: true, scope: "excerpt", version: "1.5.0-guide-2026-12-26.1" },
];

function registry(size: number): DatasetChoice[] {
  return registryIds.slice(0, size).map((id, index) => ({
    id, available: true, scope: id.endsWith("-guide") ? "excerpt" : "snapshot",
    label: `测试库 ${index + 1} · Mod 图鉴`,
    label_en: `Elden Ring: Test Collection ${index + 1} · Mod Compendium`,
  }));
}

function mount(selected = ["eldenring"], list = choices) {
  const host = document.createElement("div");
  document.body.append(host);
  const change = vi.fn();
  const dispose = renderDatasetPicker(host, list, selected, change);
  const trigger = host.querySelector<HTMLButtonElement>(".dataset-picker__trigger")!;
  const dialog = host.querySelector("dialog")!;
  const action = (name: string) => host.querySelector<HTMLButtonElement>(`.dataset-picker__${name}`)!;
  const check = (id: string) => host.querySelector<HTMLInputElement>(`input[value="${id}"]`)!;
  const quick = host.querySelector<HTMLSelectElement>(".dataset-selector select")!;
  return { host, change, dispose, trigger, dialog, action, check, quick };
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
});

describe("dataset selection and deep links", () => {
  it("uses the remembered order only for a bare entry point and normalizes old base aliases", () => {
    rememberDatasets(["missing", "reforged-guide", "vanilla", "base", "bad id", "reforged-guide"]);
    const read = (query = "") => selectedDatasets(new URLSearchParams(query), choices);
    expect(read()).toEqual(["reforged-guide", "eldenring"]);
    expect(read("dataset=convergence")).toEqual(["convergence"]);
    expect(read("dataset=vanilla")).toEqual(["eldenring"]);
    expect(read("datasets=reforged-guide,base&dataset=eldenring")).toEqual(["reforged-guide", "eldenring"]);
    expect(read("datasets=base,offline&datasets=base,missing,bad%2Fid")).toEqual(["eldenring", "offline", "missing"]);
    expect(read("dataset=convergence&datasets=base")).toEqual(["convergence", "eldenring"]);
    expect(read("datasets=,bad%20id,")).toEqual(["eldenring"]);
  });

  it("does not break selection on malformed or blocked local storage", () => {
    const read = vi.spyOn(Storage.prototype, "getItem").mockReturnValueOnce("{")
      .mockReturnValueOnce("[null, {}, 3, \"convergence\"]").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(["eldenring"]);
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(["convergence"]);
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(["eldenring"]);
    expect(() => rememberDatasets(["reforged-guide"])).not.toThrow();
    expect(selectedDatasets(new URLSearchParams("dataset=offline"), choices)).toEqual(["offline"]);
    expect(read).toHaveBeenCalledTimes(3);
  });

  it("round trips the owner, language, exact entry id and selection without carrying unrelated parameters", () => {
    setLocale("en", false);
    history.replaceState(null, "", "/ui/?dataset=convergence&datasets=convergence,eldenring&private=1#/search");
    const hash = entryHash("er:weapon:101/a#b");
    const base = new URL(datasetHref("eldenring", hash), location.href);
    expect(base.searchParams.get("dataset")).toBe("eldenring");
    expect(base.searchParams.get("datasets")).toBe("convergence,eldenring");
    expect(base.searchParams.get("lang")).toBe("en");
    expect(base.searchParams.has("private")).toBe(false);
    expect(base.hash).toBe(hash);
    expect(datasetHref("reforged-guide", hash)).toBe("/ui/?dataset=reforged-guide&lang=en" + hash);
    expect(selectionHref("eldenring", ["eldenring", "base", "!"], hash)).toBe("/ui/?lang=en" + hash);
    expect(() => selectionHref("bad/owner", ["eldenring"], hash)).toThrow(TypeError);
  });

  it("separates a guide edition from a game release and only calls reviewed collections curated", () => {
    expect(datasetVersion(choices[0]!)).toBe("1.17.1");
    expect(datasetVersion(choices[1]!)).toBe("3.0.2.0");
    expect(datasetScopeLabel(choices[2]!)).toBe("精选图鉴");
    expect(datasetScopeLabel({ ...choices[2]!, mod_collection: undefined })).toBe("玩法摘录");
    expect(datasetShortName(choices[2]!)).toBe("法环重铸");
    setLocale("en", false);
    expect(datasetShortName(choices[2]!)).toBe("Reforged");
    expect(datasetVersion({ ...choices[2]!, version: "26.2-guide-2026-12-26.1" })).toBe("26.2");
    expect(datasetVersion({ ...choices[2]!, version: "alpha-guide-2026-12-26.1" })).toBe("Alpha");
    expect(datasetVersion(choices[2]!)).toBe("");
    expect(datasetRelease(choices[2]!)).toBe("guide-2026-12-26.1");
    expect(datasetVersion(choices[3]!)).toBe("");
  });

  it("keeps player versions, hiding internal build identifiers in both text and tooltips", () => {
    const id = "the-hollow-throne";
    const game = { id, label: "重回巅峰 Mod", available: true, version: "tht-2.4-1.17.1/regulation-11711000" };
    expect(datasetVersion(game)).toBe("2.4");
    expect(datasetRelease(game)).toBe(game.version);
    for (const version of ["p1-80c35dbf", "guide-1", "dev-local", "build.12", "regulation-11711000", "11711000"]) {
      expect(datasetVersion({ ...game, version })).toBe("");
    }
    const raw = "10-guide-2026-12-26.5";
    const mod = { ...choices[2]!, id: "onimusha-guide", label: "鬼武者", version: raw };
    const { host, trigger } = mount([mod.id], [mod, game]);
    const heading = document.createElement("header");
    trigger.click();
    for (const selected of [[mod], [game], [game, mod]]) {
      renderSearchHeading(heading, selected);
      const copy = [host, heading].flatMap(root => [root.textContent, ...Array.from(
        root.querySelectorAll("[title], [aria-label]"), el => [el.getAttribute("title"), el.getAttribute("aria-label")],
      )]).flat().join(" ");
      expect(copy).toContain("v10");
      expect(copy).not.toMatch(/regulation-|tht-2\.4|guide-2026|2026-12-26/);
    }
    expect(host.querySelector('[data-dataset="onimusha-guide"] .dataset-picker__version')?.textContent)
      .toBe("v10");
    expect(datasetVersion({ ...mod, version: "v10-guide-2026-12-26.5" })).toBe("v10");
    expect(datasetRelease(mod)).toBe(raw);
  });

  it("falls back to a real translated name or library position rather than an internal key", () => {
    const id = "gone-library-42";
    const missing = { id, label: id, available: false };
    expect(datasetFullName({ ...missing, label_en: "A real name" })).toBe("A real name");
    expect(datasetReferenceLabel(id, 3)).toBe("第 3 项未加载");
    const header = document.createElement("header");
    renderSearchHeading(header, [missing]);
    expect(header.textContent).toContain("未加载的资料库");
    expect(header.textContent).toContain("暂不可用");
    expect(header.textContent).not.toContain(id);
    setLocale("en", false);
    expect(datasetFullName({ ...missing, label: "可识别的库名", label_en: id })).toBe("可识别的库名");
    expect(datasetReferenceLabel(id, 2)).toBe("Library 2 not loaded");
    expect(datasetScopeLabel({ ...choices[0]!, scope: "snapshot" })).toBe("Base game");
    expect(datasetScopeLabel({ ...choices[1]!, scope: "snapshot" })).toBe("Standalone collection");
  });
});

describe("dataset picker", () => {
  it.each(["zh", "en"] as const)("identifies name-only catalogs by scope and edition without counters in %s", locale => {
    setLocale(locale, false);
    const en = locale === "en";
    const scope = en ? "Names & categories only" : "仅名称与分类";
    const limited = collections.map(choice => ({
      ...choice, capabilities: { catalog_names_only: true },
      catalog_summary: { total: 19, illustrated: 0, type_counts: { weapon: 19 }, category_counts: { weapons: 19 },
        numeric_fields: {}, facets: {}, category_labels: {}, mod_diff_applicable: false },
    }));
    const { trigger, dialog, quick, action, check } = mount([limited[0]!.id], [...choices, ...limited]);
    trigger.click();
    for (const choice of limited) {
      const row = check(choice.id).closest("label")!;
      expect(row.querySelector(".dataset-picker__scope")?.textContent).toBe(scope);
      const version = choice.id === "age-of-night-guide" ? "1.5.0" : "";
      expect(datasetVersion(choice)).toBe(version);
      expect(row.querySelector(".dataset-picker__version")?.textContent).toBe(version || undefined);
      expect(row.outerHTML).not.toContain("2026-12-26");
      expect(row.querySelector(".dataset-picker__coverage")?.textContent).toBe(scope);
      expect(row.querySelector(".dataset-picker__totals")).toBeNull();
      expect(row.querySelector(".dataset-picker__image-status")).toBeNull();
      expect(quick.querySelector<HTMLOptionElement>(`option[value="${choice.id}"]`)?.label).toContain(scope);
      expect(guideScope(choice)).toContain(en ? "Chinese or English name" : "中英文名称");
      expect(guideScope(choice)).toContain(en ? "category" : "分类");
      expect(guideScope(choice)).not.toMatch(/别名|正文|数值|反查|alias|description|stats/i);
    }
    expect(datasetScopeLabel({ ...limited[0]!, available: false })).toBe(en ? "Unavailable" : "暂不可用");
    expect(datasetScopeLabel(collections[0]!)).toBe(en ? "Guide excerpts" : "玩法摘录");
    expect(guideScope()).not.toMatch(/别名|玩法|alias|gameplay/i);
    expect(guideScope(collections[0]!)).toContain(en ? "aliases" : "别名");
    action("find").click();
    const input = dialog.querySelector<HTMLInputElement>(".dataset-picker__query")!;
    input.value = en ? "catalog" : "目录";
    input.dispatchEvent(new Event("input"));
    expect([...dialog.querySelectorAll<HTMLElement>(".dataset-picker__row:not([hidden])")].map(row => row.dataset.dataset))
      .toEqual(limited.map(choice => choice.id));
  });

  it("does not use stale media or collection totals as a fallback for a names-only catalog", () => {
    const stale = { ...choices[2]!, capabilities: { catalog_names_only: true, icon_search: true } };
    const { trigger, action, check } = mount([stale.id], [stale, choices[0]!]);
    trigger.click();
    const row = check(stale.id).closest("label")!;
    expect(action("by-image").disabled).toBe(true);
    expect(row.querySelector(".dataset-picker__totals, .dataset-picker__image-status")).toBeNull();
    expect(row.textContent).toContain("仅名称与分类");
    expect(guideScope(stale)).not.toContain("装备");
  });

  it.each(["zh", "en"] as const)("uses registered %s names, independent navigation symbols and explicit editions", locale => {
    setLocale(locale, false);
    const initial = mount(["eldenring"], registry(7));
    for (const item of collections) expect(initial.dialog.querySelector(`[data-dataset="${item.id}"]`)).toBeNull();
    initial.dispose();

    const list = [...registry(7), ...collections];
    const { dialog, quick, trigger, check, change } = mount(["erte-guide"], list);
    const names = locale === "en" ? ["Golden Age", "ERTE", "The Age of Night"] : ["黄金时代", "ERTE", "黑夜时代"];
    expect(collections.map(datasetShortName)).toEqual(names);
    expect(collections.map(datasetVersion)).toEqual(["", "", "1.5.0"]);
    expect([...quick.options].slice(-3).map(option => option.label)).toEqual(names);
    expect(trigger.querySelector(".dataset-picker__label")?.textContent).toBe("ERTE");
    expect(trigger.querySelector(".dataset-picker__badge")).toBeNull();
    expect(trigger.textContent).toBe("ERTE");
    expect(trigger.getAttribute("aria-label")).toBe(locale === "en" ? "Choose datasets · ERTE" : "选择资料库 · ERTE");
    trigger.click();
    const symbols = [...dialog.querySelectorAll(".dataset-picker__row .entry-sigil path")];
    expect(new Set(symbols.map(path => path.getAttribute("d"))).size).toBe(10);
    expect(dialog.querySelector(".dataset-picker__row img")).toBeNull();
    const labels = [...dialog.querySelectorAll<HTMLElement>(".dataset-picker__name")].slice(-3);
    expect(labels.map(el => el.title)).toEqual(collections.map(choice => locale === "en" ? choice.label_en : choice.label));
    expect(labels.map(el => el.textContent)).toEqual(names);
    expect(dialog.textContent).not.toContain("erte-notes");
    expect(dialog.outerHTML).not.toContain("2026-12-26");
    expect(document.activeElement).toBe(check("erte-guide"));
    check("erte-guide").dispatchEvent(new KeyboardEvent("keydown", { key: "End", bubbles: true }));
    expect(document.activeElement).toBe(check("age-of-night-guide"));
    check("age-of-night-guide").click();
    check("age-of-night-guide").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    expect(change).toHaveBeenCalledExactlyOnceWith(["erte-guide", "age-of-night-guide"]);
  });

  it.each([8, 9, 10])("renders exactly %i registered choices, groups all guides and round trips the full selection", size => {
    const items = registry(size);
    const ids = items.map(choice => choice.id);
    const { dialog, quick, trigger, action, change, dispose } = mount(["eldenring"], items);
    trigger.click();
    expect([...dialog.querySelectorAll<HTMLInputElement>("[name=datasets]")].map(input => input.value)).toEqual(ids);
    expect(quick.options).toHaveLength(size);
    expect(quick.querySelectorAll("optgroup:last-child option")).toHaveLength(size - 3);
    action("all").click();
    expect(action("count").textContent).toBe(`已选 ${size} / ${size}`);
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(ids);
    dispose();
    const reordered = [...items].reverse();
    expect(selectedDatasets(new URLSearchParams(), reordered)).toEqual(ids);
    const link = new URL(selectionHref(ids.at(-1)!, ids, "#/search"), location.href);
    expect(selectedDatasets(link.searchParams, reordered)).toEqual(ids);
    const reopened = mount(ids, reordered);
    expect(reopened.action("badge").textContent).toBe(String(size));
    expect(reopened.trigger.getAttribute("aria-label")).toContain(`已选 ${size} 个`);
    reopened.trigger.click();
    expect(document.activeElement).toBe(reopened.check("eldenring"));
  });

  it("uses the registered display names and edition, never a different dataset's release", () => {
    setLocale("en", false);
    const items = registry(10);
    const guide = items[8]!;
    guide.label = "ERTE · Mod Compendium";
    delete guide.label_en;
    guide.release = { game: "eldenring", dataset: items[7]!.id, release: "wrong-release" };
    expect(datasetVersion(guide)).toBe("");
    guide.version = "preview.3-guide-2000-01-02.1";
    expect(datasetVersion(guide)).toBe("preview.3");
    const { dialog, quick, trigger } = mount([guide.id], items);
    expect(quick.title).toBe(guide.label);
    expect(quick.selectedOptions[0]?.label).toBe("ERTE");
    expect(trigger.title).toBe("ERTE");
    expect(datasetShortName(items[9]!)).toBe("Test Collection 10");
    expect(dialog.querySelector<HTMLElement>('[data-dataset="erte-guide"] .dataset-picker__version')?.title).toBe(datasetVersion(guide));
    expect(dialog.innerHTML).not.toContain("wrong-release");
  });

  it("keeps the requested order across an offline member until the user explicitly applies", () => {
    const items = registry(10).reverse();
    items.find(item => item.id === "erte-guide")!.available = false;
    const selected = ["erte-guide", "golden-age-guide", "eldenring", "age-of-night-guide"];
    rememberDatasets(selected);
    const { trigger, action, change, check } = mount(selected, items);
    trigger.click();
    expect(document.activeElement).toBe(check("golden-age-guide"));
    expect(check("erte-guide").disabled).toBe(true);
    expect(action("count").textContent).toBe("已选 3 / 9");
    action("all").click();
    expect(action("count").textContent).toBe("已选 9 / 9");
    action("cancel").click();
    expect(change).not.toHaveBeenCalled();
    expect(selectedDatasets(new URLSearchParams(), items)).toEqual(selected);
    trigger.click();
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(selected.slice(1));
  });

  it("keeps a single catalog's identity and focus without a badge, catalog totals or card counts", () => {
    const guide: DatasetChoice = {
      ...choices[2]!,
      catalog_summary: {
        total: 111, illustrated: 47, category_counts: {}, type_counts: {}, numeric_fields: {},
        mod_diff_applicable: false, facets: {}, category_labels: {},
      },
    };
    const { trigger, dialog, action, check } = mount([guide.id], [guide]);
    expect(trigger.querySelector(".dataset-picker__badge")).toBeNull();
    expect(trigger.textContent).toBe("法环重铸");
    trigger.click();
    expect(document.activeElement).toBe(check(guide.id));
    expect(dialog.querySelector(".dataset-picker__totals")).toBeNull();
    expect(dialog.querySelector(".dataset-picker__coverage")?.textContent).toBe("精选图鉴搜图未标注");
    expect(dialog.textContent).not.toMatch(/111 条|47 条|90 条|46 条|带图数/);
    expect(action("count").getAttribute("role")).toBe("status");
    expect(action("count").textContent).toBe("已选 1 / 1");
  });

  it("keeps image search, appearance search and service availability independent without listing counts", () => {
    const list: DatasetChoice[] = [
      { ...choices[0]!, capabilities: { icon_search: true } },
      { ...choices[1]!, capabilities: { visual_search: true, similar_icons: true },
        catalog_summary: { total: 18, illustrated: 7, category_counts: {}, type_counts: {}, numeric_fields: {},
          mod_diff_applicable: false, facets: {}, category_labels: {} } },
      { ...choices[2]!, capabilities: { icon_search: false }, mod_collection: { items: 4, illustrated: 0, with_facts: 3 } },
      { ...choices[3]!, capabilities: { icon_search: true }, mod_collection: { items: 8, illustrated: 6, with_facts: 1 } },
    ];
    const { trigger, check, action } = mount(["reforged-guide"], list);
    const row = (id: string) => check(id).closest("label")!;
    trigger.click();
    for (const { id } of list) {
      expect(row(id).querySelector(".dataset-picker__totals")).toBeNull();
      expect(row(id).textContent).not.toMatch(/带图数未提供|\d+ 条|条带图/);
    }
    expect(row("eldenring").querySelector(".dataset-picker__image-status")?.classList.contains("is-enabled")).toBe(true);
    expect(row("eldenring").querySelector(".dataset-picker__image-status")?.textContent).toBe("可搜图");
    expect(row("convergence").querySelector(".dataset-picker__image-status")?.classList.contains("is-enabled")).toBe(false);
    expect(row("convergence").textContent).toContain("搜图未标注");
    expect(row("reforged-guide").textContent).toContain("精选图鉴");
    expect(row("reforged-guide").textContent).toContain("未启用搜图");
    expect(check("reforged-guide").disabled).toBe(false);
    expect(row("offline").querySelector(".dataset-picker__image-status, .dataset-picker__totals")).toBeNull();
    expect(check("offline").disabled).toBe(true);
    action("by-image").click();
    expect(check("eldenring").checked).toBe(true);
    expect(action("count").textContent).toBe("已选 1 / 3");
  });

  it.each(["zh", "en"] as const)("separates known text-only rows from unreported image support in %s", locale => {
    setLocale(locale, false);
    const en = locale === "en";
    const summary = { total: 253, illustrated: 0, category_counts: {}, type_counts: {}, numeric_fields: {},
      mod_diff_applicable: false, facets: {}, category_labels: {} };
    const noTotal = { ...summary };
    Reflect.deleteProperty(noTotal, "total");
    const list: DatasetChoice[] = [
      { ...choices[2]!, catalog_summary: summary },
      { ...choices[1]!, catalog_summary: summary, capabilities: { icon_search: false } },
      { ...choices[0]!, catalog_summary: noTotal },
      { ...collections[0]!, mod_collection: { items: 10, illustrated: 0, with_facts: 9 } },
      { ...collections[1]!, catalog_summary: { ...summary, illustrated: 3 } },
    ];
    const { trigger, check, action, change, dialog } = mount(["reforged-guide"], list);
    expect(action("by-image").disabled).toBe(true);
    trigger.click();
    const cell = (id: string) => check(id).closest("label")!.querySelector(".dataset-picker__image-status")!.textContent;
    expect(cell("reforged-guide")).toBe(en ? "No icons yet" : "暂无图");
    expect(dialog.querySelector(".dataset-picker__totals")).toBeNull();
    expect(dialog.textContent).not.toMatch(/253 entries|0 illustrated|253 条|条带图|Icon count unknown|带图数未提供/);
    expect(cell("convergence")).toBe(en ? "Image search off" : "未启用搜图");
    expect(cell("eldenring")).toBe(en ? "Image search unknown" : "搜图未标注");
    expect(cell("golden-age-guide")).toBe(en ? "No card icons" : "资料卡暂无图");
    expect(cell("erte-guide")).toBe(en ? "Image search unknown" : "搜图未标注");
    expect(action("by-image").disabled).toBe(true);
    expect(action("notice").textContent).toBe(en ? "Image search unavailable" : "暂无可搜图库");
    action("clear").click();
    expect(action("notice").textContent).toContain(en ? "at least one" : "至少选择一个");
    action("all").click();
    expect(action("count").textContent).toBe(en ? "5 / 5 selected" : "已选 5 / 5");
    expect(action("all").getAttribute("aria-label")).toBe(en ? "Select all" : "全选");
    expect(change).not.toHaveBeenCalled();
  });

  it("stages only image-enabled datasets in registration order, preserving cancel, offline warnings and all", () => {
    const list = registry(10).reverse();
    const selected = [list[0]!.id, list[6]!.id];
    for (const index of [1, 5, 6, 9]) list[index]!.capabilities = { icon_search: true };
    list[6]!.available = false;
    const expected = [list[1]!.id, list[5]!.id, list[9]!.id];
    rememberDatasets(selected);
    const { trigger, check, action, change, dialog } = mount(selected, list);
    trigger.click();
    expect(action("by-image").getAttribute("aria-label")).toContain("3 个资料库");
    action("by-image").click();
    expect(action("notice").textContent).toContain("应用时会移除不可用的资料库");
    expect(action("by-image").disabled).toBe(true);
    expect(document.activeElement).toBe(check(expected[0]!));
    expect(dialog.open).toBe(true);
    expect(change).not.toHaveBeenCalled();
    action("cancel").click();
    expect(selectedDatasets(new URLSearchParams(), list)).toEqual(selected);
    trigger.click();
    expect(check(selected[0]!).checked).toBe(true);
    expect(check(expected[0]!).checked).toBe(false);
    action("by-image").click();
    action("all").click();
    expect(action("count").textContent).toBe("已选 9 / 9");
    action("clear").click();
    expect(action("apply").disabled).toBe(true);
    action("by-image").click();
    expect(action("count").textContent).toBe("已选 3 / 9");
    document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    expect(change).toHaveBeenCalledExactlyOnceWith(expected);
    expect(selectedDatasets(new URLSearchParams(), list)).toEqual(expected);
  });

  it("never invents zero counts or enables an empty image-search selection when data is missing", () => {
    setLocale("en", false);
    const list = [Number.NaN, -1, 2.5, 6].map((illustrated, index) => ({
      ...choices[2]!, id: `test-${index}-guide`,
      catalog_summary: { total: 5, illustrated, category_counts: {}, type_counts: {}, numeric_fields: {},
        mod_diff_applicable: false, facets: {}, category_labels: {} },
    }));
    const { trigger, action, check, change, dialog } = mount([list[0]!.id], list);
    trigger.click();
    expect(action("by-image").disabled).toBe(true);
    expect(action("by-image").title).toContain("No datasets with confirmed image search support");
    expect(dialog.textContent).not.toMatch(/NaN|undefined|illustrated|5 entries|Icon count unknown/);
    expect(dialog.querySelector(".dataset-picker__totals")).toBeNull();
    for (const item of list) {
      const row = check(item.id).closest("label")!;
      expect(row.querySelector(".dataset-picker__image-status")?.textContent).toBe("Image search unknown");
      expect(row.querySelector(".is-enabled")).toBeNull();
    }
    action("by-image").click();
    expect(check(list[0]!.id).checked).toBe(true);
    expect(change).not.toHaveBeenCalled();
  });

  it("stages all and clear, excludes unmounted choices, and commits once", () => {
    const { trigger, dialog, action, check, change, dispose } = mount(["convergence"]);
    trigger.click();
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(dialog.open).toBe(true);
    expect(document.activeElement).toBe(check("convergence"));
    expect(check("offline").disabled).toBe(true);
    expect(check("reforged-guide").closest("label")?.textContent).toContain("精选图鉴");
    expect(dialog.querySelector(".dataset-picker__totals")).toBeNull();
    action("clear").click();
    expect(action("apply").disabled).toBe(true);
    expect(action("count").textContent).toContain("已选 0");
    action("all").click();
    expect(check("offline").checked).toBe(false);
    expect(action("count").textContent).toBe("已选 3 / 3");
    expect(change).not.toHaveBeenCalled();
    action("apply").click();
    expect(dialog.open).toBe(false);
    expect(change).toHaveBeenCalledExactlyOnceWith(["eldenring", "convergence", "reforged-guide"]);
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(["eldenring", "convergence", "reforged-guide"]);
    dispose();
    expect(trigger.isConnected).toBe(false);
  });

  it("cancels drafts, restores focus and keeps the existing preference on Escape and backdrop dismissal", () => {
    rememberDatasets(["convergence"]);
    const { trigger, dialog, check, action, change } = mount(["convergence"]);
    for (const close of [() => action("cancel").click(), () => dialog.click(),
      () => dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }))]) {
      trigger.click();
      expect(check("eldenring").checked).toBe(false);
      check("eldenring").click();
      close();
      expect(dialog.open).toBe(false);
      expect(document.activeElement).toBe(trigger);
      expect(trigger.getAttribute("aria-expanded")).toBe("false");
    }
    expect(change).not.toHaveBeenCalled();
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(["convergence"]);
  });

  it("supports keyboard navigation, native checkbox changes, and stable ordered selection", () => {
    const { trigger, check, change } = mount(["convergence"]);
    trigger.click();
    const key = (value: string) => document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: value, bubbles: true }));
    key("End");
    expect(document.activeElement).toBe(check("reforged-guide"));
    key("ArrowDown");
    expect(document.activeElement).toBe(check("eldenring"));
    check("eldenring").click();
    key("Enter");
    expect(change).toHaveBeenCalledExactlyOnceWith(["convergence", "eldenring"]);
  });

  it("leaves missing linked datasets visible without offering to fetch them", () => {
    setLocale("en", false);
    const { trigger, check, dialog, quick, action, change } = mount(["never-loaded", "reforged-guide", "eldenring"]);
    trigger.click();
    expect(dialog.getAttribute("aria-label")).toBe("Choose datasets");
    expect(check("never-loaded").disabled).toBe(true);
    expect(dialog.textContent).toContain("Linked dataset is not loaded");
    expect(dialog.textContent).not.toContain("never-loaded");
    expect(trigger.title).toContain("Library 1 not loaded");
    expect(action("badge").textContent).toBe("3");
    expect(trigger.getAttribute("aria-label")).toContain("3 selected, Library 1 not loaded");
    expect(trigger.getAttribute("aria-label")).not.toContain("never-loaded");
    expect(quick.selectedIndex).toBe(-1);
    quick.value = "reforged-guide";
    quick.dispatchEvent(new Event("change"));
    expect(check("reforged-guide").checked).toBe(true);
    expect(check("eldenring").checked).toBe(false);
    expect(change).not.toHaveBeenCalled();
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(["reforged-guide"]);
  });

  it("preserves the original single-change interface outside the dialog", () => {
    const { quick, change } = mount();
    quick.value = "offline";
    quick.dispatchEvent(new Event("change"));
    expect(change).not.toHaveBeenCalled();
    quick.value = "convergence";
    quick.dispatchEvent(new Event("change"));
    expect(change).toHaveBeenCalledExactlyOnceWith(["convergence"]);
  });
});

function openPresets(selected?: string[], list?: DatasetChoice[]) {
  const picker = mount(selected, list);
  const { dialog } = picker;
  const control = (name: string) => dialog.querySelector<HTMLButtonElement>(`.dataset-presets__${name}`)!;
  const field = dialog.querySelector<HTMLInputElement>(".dataset-presets__name")!;
  const panel = dialog.querySelector<HTMLElement>(".dataset-presets__panel")!;
  const save = (name: string): void => {
    field.value = name;
    control("save").click();
  };
  picker.trigger.click();
  expect(panel.hidden).toBe(true);
  control("toggle").click();
  return { ...picker, control, panel, field, save };
}

describe("finding datasets inside the picker", () => {
  function searchable() {
    const list: DatasetChoice[] = [
      ...choices,
      { id: "the-hollow-throne", label: "重回巅峰 Mod", label_en: "The Hollow Throne Mod", available: true },
      { id: "clever-guide", label: "Clever 招式包", label_en: "Clever’s Moveset Modpack", available: true, scope: "excerpt" },
      { id: "onimusha-guide", label: "鬼武者", label_en: "Onimusha", available: true, scope: "excerpt" },
      { id: "graceborne-guide", label: "Graceborne", available: true, scope: "excerpt" },
      ...collections,
    ];
    return list;
  }

  function start(ids = ["eldenring"]) {
    const view = mount(ids, searchable());
    const { trigger, action, dialog } = view;
    trigger.click();
    const query = dialog.querySelector<HTMLInputElement>(".dataset-picker__query")!;
    const search = (term: string) => {
      query.value = term;
      query.dispatchEvent(new Event("input", { bubbles: true }));
    };
    const shown = () => [...dialog.querySelectorAll<HTMLElement>(".dataset-picker__row:not([hidden])")]
      .map(row => row.dataset.dataset);
    const key = (value: string, composing = false) => document.activeElement!.dispatchEvent(
      new KeyboardEvent("keydown", { key: value, bubbles: true, cancelable: true, isComposing: composing }),
    );
    expect(action("filters").hidden).toBe(true);
    expect(action("tools").hidden).toBe(false);
    return { ...view, query, search, shown, key };
  }

  it.each(["en", "zh"] as const)("looks up registered names, aliases, IDs and initials in %s", locale => {
    setLocale(locale, false);
    const { action, query, search, shown, check, change } = start();
    action("find").click();
    expect(document.activeElement).toBe(query);
    expect(action("tools").hidden).toBe(true);
    expect(action("filters").hidden).toBe(false);
    expect(action("notice").textContent).toBe("");
    for (const [term, id] of [
      ["污染版", "erte-guide"], ["ＥＲＴＥ", "erte-guide"], ["重铸", "reforged-guide"], ["ERR", "reforged-guide"],
      ["Golden Age", "golden-age-guide"], ["褪色燃烧", "golden-age-guide"], ["AON", "age-of-night-guide"],
      ["T.H.T.", "the-hollow-throne"], ["重回巅峰", "the-hollow-throne"], ["CMM", "clever-guide"],
      ["Clever's Moveset", "clever-guide"], ["鬼武者", "onimusha-guide"], ["onimusha-guide", "onimusha-guide"],
      ["Base Game", "eldenring"], ["vanilla", "eldenring"], ["法魂", "convergence"],
    ] as const) {
      search(term);
      expect(shown(), term).toEqual([id]);
      expect(action("notice").textContent).toMatch(locale === "en" ? /^1 shown/ : /^显示 1 个/);
    }
    search("unregistered");
    expect(shown()).toEqual([]);
    expect(action("empty").hidden).toBe(false);
    expect(action("matches").disabled).toBe(true);
    action("reset-search").click();
    expect(document.activeElement).toBe(query);
    expect(shown()).toHaveLength(11);
    expect(action("notice").textContent).toBe("");
    expect(check("eldenring").checked).toBe(true);
    expect(change).not.toHaveBeenCalled();
  });

  it("adds only enabled matches in registration order, preserving hidden selections until Apply", () => {
    const ids = ["convergence", "eldenring"];
    rememberDatasets(ids);
    const { action, search, shown, change, check, key } = start(ids);
    key("/");
    search("鬼武者，THT、重铸, offline");
    expect(shown()).toEqual(["reforged-guide", "offline", "the-hollow-throne", "onimusha-guide"]);
    expect(action("notice").textContent).toBe("显示 4 个 · 另已选 2 个");
    action("matches").click();
    expect(action("count").textContent).toBe("已选 5 / 10");
    expect(check("offline").checked).toBe(false);
    expect(check("eldenring").checked).toBe(true);
    expect(action("matches").disabled).toBe(true);
    expect(change).not.toHaveBeenCalled();
    expect(selectedDatasets(new URLSearchParams(), searchable())).toEqual(ids);
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith([...ids, "reforged-guide", "the-hollow-throne", "onimusha-guide"]);
  });

  it("reviews the current draft, removes only shown selections and can cancel the entire draft", () => {
    const ids = ["erte-guide", "age-of-night-guide", "convergence", "golden-age-guide"];
    const { action, trigger, search, shown, change, check, key } = start(ids);
    const panel = action("panel");
    vi.spyOn(panel, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 320, 565));
    action("find").click();
    action("only").click();
    expect(action("only").getAttribute("aria-pressed")).toBe("true");
    expect(shown()).toEqual(["convergence", "golden-age-guide", "erte-guide", "age-of-night-guide"]);
    check("convergence").click();
    expect(document.activeElement).toBe(check("golden-age-guide"));
    search("时代");
    expect(shown()).toEqual(["golden-age-guide", "age-of-night-guide"]);
    action("matches").click();
    expect(shown()).toEqual([]);
    expect(panel.style.height).toBe("565px");
    expect(action("count").textContent).toBe("已选 1 / 10");
    expect(check("erte-guide").checked).toBe(true);
    key("Escape");
    expect(panel.style.height).toBe("");
    expect(action("tools").hidden).toBe(false);
    expect(action("filters").hidden).toBe(true);
    expect(document.activeElement).toBe(action("find"));
    expect(shown()).toHaveLength(11);
    action("cancel").click();
    expect(change).not.toHaveBeenCalled();
    trigger.click();
    expect(ids.every(id => check(id).checked)).toBe(true);
    action("find").click();
    expect(action("only").getAttribute("aria-pressed")).toBe("false");
  });

  it("limits keyboard focus to visible and available rows and never submits a composing search", () => {
    const { query, action, search, shown, key, check, change, dialog } = start(["offline", "eldenring"]);
    key("/");
    expect(action("notice").textContent).toBe("应用时会移除不可用的资料库");
    search("离线库, ERTE, 鬼武者");
    expect(action("notice").textContent).toContain("应用时会移除不可用的资料库");
    key("ArrowDown");
    expect(document.activeElement).toBe(check("onimusha-guide"));
    key("ArrowUp");
    expect(document.activeElement).toBe(check("erte-guide"));
    key("Home");
    expect(document.activeElement).toBe(check("onimusha-guide"));
    key("End");
    expect(document.activeElement).toBe(check("erte-guide"));
    key("/");
    search("offline");
    expect(shown()).toEqual(["offline"]);
    expect(action("matches").disabled).toBe(true);
    key("Enter");
    expect(document.activeElement).toBe(query);
    search("鬼武者");
    key("Enter", true);
    key("Escape", true);
    expect(check("onimusha-guide").checked).toBe(false);
    expect(document.activeElement).toBe(query);
    key("Enter");
    expect(check("onimusha-guide").checked).toBe(true);
    expect(dialog.open).toBe(true);
    expect(change).not.toHaveBeenCalled();
    key("Escape");
    expect(dialog.open).toBe(true);
    key("Escape");
    expect(dialog.open).toBe(false);
    expect(change).not.toHaveBeenCalled();
  });
});

describe("player dataset presets", () => {
  const key = "elden-rag:dataset-presets:v1";
  const pair = ["reforged-guide", "eldenring"];

  it("restores all ten members in player order after the registry is reordered", () => {
    const items = registry(10);
    const order = [...registryIds].reverse();
    const first = openPresets(order, items);
    first.save("全部资料库");
    first.action("cancel").click();
    first.dispose();
    const reordered = [...items.slice(4), ...items.slice(0, 4)];
    const { check, control, action, change } = openPresets(["eldenring"], reordered);
    control("use").click();
    expect(document.activeElement).toBe(check(order[0]!));
    expect(change).not.toHaveBeenCalled();
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(order);
  });

  it("keeps presets independent from the current URL, selection and the remembered home page", () => {
    rememberDatasets(["convergence"]);
    const original = openPresets();
    expect(original.panel.textContent).toContain("勾选至少两个资料库");
    expect(original.panel.querySelector<HTMLElement>(".dataset-presets__form")?.hidden).toBe(true);
    original.action("clear").click();
    for (const id of pair) original.check(id).click();
    original.save("  重铸与原版  ");
    expect(original.panel.textContent).toContain("已保存「重铸与原版」");
    expect(original.control("use").getAttribute("aria-pressed")).toBe("true");
    original.action("cancel").click();
    expect(original.change).not.toHaveBeenCalled();
    original.dispose();
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(["convergence"]);

    const { control, panel, check, action, change, trigger } = openPresets(["convergence"]);
    const url = location.href;
    control("use").click();
    expect(panel.hidden).toBe(true);
    expect(check("convergence").checked).toBe(false);
    expect(pair.every(id => check(id).checked)).toBe(true);
    expect(action("notice").textContent).toContain("重铸与原版");
    expect(location.href).toBe(url);
    expect(change).not.toHaveBeenCalled();
    action("cancel").click();
    trigger.click();
    expect(check("convergence").checked).toBe(true);
    control("toggle").click();
    control("use").click();
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(pair);
    expect(selectedDatasets(new URLSearchParams(), choices)).toEqual(pair);
  });

  it("identifies missing and temporarily unavailable members without substituting a working subset", () => {
    localStorage.setItem(key, JSON.stringify([{ name: "旧组合", ids: ["eldenring", "missing", "offline"] }]));
    const { control, panel, check, change, action } = openPresets(["convergence"]);
    expect(panel.textContent).toContain("缺少资料库");
    expect(panel.textContent).toContain("第 2 项未加载");
    expect(panel.textContent).not.toContain("missing");
    expect(panel.textContent).toContain("暂不可用：离线库");
    expect(control("use").disabled).toBe(true);
    control("use").click();
    expect(check("convergence").checked).toBe(true);
    expect(check("eldenring").checked).toBe(false);
    expect(change).not.toHaveBeenCalled();
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(["convergence"]);
  });

  it("rejects incomplete or malformed presets as a unit and retains the original data", () => {
    const rows = [
      { name: "空", ids: [] },
      { name: "重复", ids: ["eldenring", "eldenring"] },
      { name: "破损", ids: [...pair, "../x"] },
      { name: "还原", ids: pair },
    ];
    localStorage.setItem(key, JSON.stringify(rows));
    const { panel, control } = openPresets();
    expect(panel.querySelectorAll(".dataset-presets__row")).toHaveLength(1);
    expect(control("use").textContent).toContain("还原");
    expect(panel.textContent).toContain("本机存储不可用");
    expect(localStorage.getItem(key)).toBe(JSON.stringify(rows));
  });

  it("handles an empty name, a duplicate name and display-only characters without overwriting anything", () => {
    setLocale("en", false);
    const { panel, save, check, control } = openPresets(pair);
    save("  ");
    expect(panel.textContent).toContain("Enter a name");
    save("<em>Build</em>");
    check("convergence").click();
    save("<EM>BUILD</EM>");
    expect(panel.textContent).toContain("already in use");
    expect(panel.querySelector("em")).toBeNull();
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual([{ name: "<em>Build</em>", ids: pair }]);
    expect(control("replace").hidden).toBe(false);
    control("replace").click();
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual([{ name: "<em>Build</em>", ids: [...pair, "convergence"] }]);
    control("undo").click();
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual([{ name: "<em>Build</em>", ids: pair }]);
  });

  it("allows removal with undo and preserves the previous ordering", () => {
    const { save, check, control, panel } = openPresets(pair);
    save("近战");
    check("convergence").click();
    save("远程");
    expect(control("use").textContent).toContain("远程");
    control("edit").click();
    control("remove").click();
    expect(control("use").textContent).toContain("近战");
    expect(control("undo").hidden).toBe(false);
    expect(document.activeElement).toBe(control("undo"));
    control("undo").click();
    expect(control("use").textContent).toContain("远程");
    expect(panel.querySelectorAll(".dataset-presets__row")).toHaveLength(2);
    control("edit").click();
    control("remove").click();
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual([{ name: "近战", ids: pair }]);
  });

  it("renames an unavailable preset without replacing missing members or changing the draft", () => {
    const rows = [{ name: "旧组合", ids: ["missing", "offline", "eldenring"] }, { name: "Base", ids: pair }];
    localStorage.setItem(key, JSON.stringify(rows));
    const { panel, field, control, save, action, change } = openPresets(["convergence"]);
    const stored = () => JSON.parse(localStorage.getItem(key)!);
    expect(control("use").disabled).toBe(true);
    control("edit").click();
    expect(document.activeElement).toBe(field);
    expect(field.value).toBe("旧组合");
    expect(panel.querySelector<HTMLElement>(".dataset-presets__members-option")?.hidden).toBe(true);
    save("ＢＡＳＥ");
    expect(panel.textContent).toContain("已有同名组合");
    expect(control("replace").hidden).toBe(true);
    expect(stored()).toEqual(rows);
    save("  存档对照  ");
    expect(stored()).toEqual([{ name: "存档对照", ids: rows[0]!.ids }, rows[1]]);
    expect(control("use").disabled).toBe(true);
    control("undo").click();
    expect(stored()).toEqual(rows);
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(["convergence"]);
  });

  it("only replaces members after explicit confirmation for this exact selection", () => {
    setLocale("en", false);
    const { control, save, panel, action, check, change } = openPresets(pair);
    const stored = () => JSON.parse(localStorage.getItem(key)!);
    save("Pair");
    check("convergence").click();
    control("edit").click();
    const box = panel.querySelector<HTMLInputElement>(".dataset-presets__update")!;
    expect(box.checked).toBe(false);
    expect(box.closest("label")?.textContent).toBe("Use 3 selected datasets");
    save("Renamed");
    expect(stored()).toEqual([{ name: "Renamed", ids: pair }]);
    control("edit").click();
    box.click();
    action("clear").click();
    expect(box.checked).toBe(false);
    expect(box.closest("label")?.hidden).toBe(true);
    check("convergence").click();
    check("eldenring").click();
    expect(box.checked).toBe(false);
    box.click();
    control("save").click();
    expect(stored()).toEqual([{ name: "Renamed", ids: ["convergence", "eldenring"] }]);
    expect(change).not.toHaveBeenCalled();
    control("undo").click();
    expect(stored()).toEqual([{ name: "Renamed", ids: pair }]);
    action("cancel").click();
    expect(change).not.toHaveBeenCalled();
  });

  it("cancels inline edits before closing presets and restores the unfinished new name", () => {
    const { control, field, panel, save, dialog } = openPresets(pair);
    save("法术");
    field.value = "未保存的组合";
    const edit = control("edit");
    edit.click();
    expect(edit.getAttribute("aria-expanded")).toBe("true");
    field.value = "不要写入";
    field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    expect(field.value).toBe("未保存的组合");
    expect(document.activeElement).toBe(edit);
    expect(edit.getAttribute("aria-expanded")).toBe("false");
    expect(panel.hidden).toBe(false);
    expect(dialog.open).toBe(true);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual([{ name: "法术", ids: pair }]);
  });

  it("respects IME editing and collapses the group before closing the whole picker", () => {
    const { field, panel, change, dialog, control } = openPresets(pair);
    field.value = "武器对照";
    const press = (key: string, isComposing = false) => document.activeElement!.dispatchEvent(
      new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, isComposing }),
    );
    expect(document.activeElement).toBe(field);
    press("Enter", true);
    press("Escape", true);
    expect(panel.hidden).toBe(false);
    expect(localStorage.getItem(key)).toBeNull();
    press("Enter");
    expect(control("use").textContent).toContain("武器对照");
    expect(change).not.toHaveBeenCalled();
    press("Escape");
    expect(document.activeElement).toBe(control("toggle"));
    expect(dialog.open).toBe(true);
    expect(panel.hidden).toBe(true);
    press("Escape");
    expect(dialog.open).toBe(false);
  });

  it("does not overwrite a newer edit from a different tab", () => {
    const { panel, save } = openPresets(pair);
    const other = JSON.stringify([{ name: "其他页面", ids: pair }]);
    localStorage.setItem(key, other);
    save("刚添加");
    expect(panel.textContent).toContain("组合已在其他页面更改");
    expect(localStorage.getItem(key)).toBe(other);
  });

  it("keeps temporary presets across a remount while persistence is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    const first = openPresets(pair);
    first.save("临时组合");
    expect(first.panel.textContent).toContain("改动仅保留至页面刷新");
    first.dispose();
    setLocale("en", false);
    const { panel, control, action, change } = openPresets(["convergence"]);
    expect(panel.textContent).toContain("Changes last until you reload");
    expect(control("use").textContent).toContain("临时组合");
    control("use").click();
    action("apply").click();
    expect(change).toHaveBeenCalledExactlyOnceWith(pair);
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import type { CatalogSummary, DatasetChoice } from "./api/types";
import { datasetCoverageButton } from "./dataset-coverage";
import { ACQUISITION_LABELS_EN, setLocale } from "./i18n";
import { resolveRoute } from "./router";
import { LABELS } from "./search/catalog";
import { parseSearchState } from "./search/state";

const summary: CatalogSummary = {
  total: 42, illustrated: 13, category_counts: { all: 42, weapons: 9, armor: 0, items: 33 },
  type_counts: { shield: 9, item: 33 }, category_labels: {}, numeric_fields: {}, mod_diff_applicable: false,
  facets: { guide_roles: [
    { value: "ingredient", count: 1 }, { value: "craftable", count: 6 }, { value: "recipe_book", count: 2 },
    { value: "fixed_art", count: 4 }, { value: "default_art", count: 0 }, { value: "unknown", count: 100 },
  ] },
};
const base: DatasetChoice = {
  id: "eldenring", label: "游戏原版", version: "1.17.1", scope: "excerpt", available: true, catalog_summary: summary,
};
const mod: DatasetChoice = {
  id: "clever-guide", label: "Clever 招式包", label_en: "Clever", version: "26.2-guide-2026-12-26.1",
  scope: "excerpt", available: true, catalog_summary: { ...summary, illustrated: 0 },
  mod_collection: { items: 12, illustrated: 0, with_facts: 11, with_acquisition: 8 },
};

function mount(choices: DatasetChoice[]) {
  const host = document.createElement("div");
  document.body.append(host);
  const trigger = datasetCoverageButton(choices);
  host.append(trigger);
  expect(host.querySelector("dialog")).toBeNull();
  trigger.click();
  const dialog = host.querySelector("dialog")!;
  const links = [...dialog.querySelectorAll("a")];
  return { host, trigger, dialog, links };
}

afterEach(() => {
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
});

describe("catalog coverage", () => {
  it.each(["zh", "en"] as const)("distinguishes quest clues and mixed drops while preserving acquisition links in %s", locale => {
    setLocale(locale, false);
    const keys = Object.keys(ACQUISITION_LABELS_EN).filter(key => Object.hasOwn(LABELS, key)
      && key !== "unknown" && key !== "author_guide");
    const acquisition_types = keys.map((value, index) => ({ value, count: index + 1 }));
    const { dialog } = mount([{ ...base, catalog_summary: { ...summary, facets: { acquisition_types } } }]);
    const links = [...dialog.querySelectorAll<HTMLAnchorElement>(".dataset-coverage__routes a")];
    expect(links.map(link => link.hash)).toEqual(keys.map(key => `#/search?acquisition_types=${key}`));
    const labels = locale === "en" ? ACQUISITION_LABELS_EN : LABELS;
    const clue = locale === "en" ? "Quest clues" : "支线获取线索";
    const drop = locale === "en" ? "Enemy or NPC drop" : "敌人或 NPC 掉落";
    expect(keys).toContain("quest_reward");
    expect(keys).toContain("enemy_drop");
    for (const [i, { value }] of acquisition_types.entries()) {
      const label = value === "quest_reward" ? clue : value === "enemy_drop" ? drop : labels[value]!;
      expect(links[i]!.textContent).toBe(label);
      expect(links[i]!.getAttribute("aria-label")).toBe(`${locale === "en" ? "Base Game" : "游戏原版"} · ${label}`);
    }
  });

  it("deduplicates the selection and offers every available catalog without a rollup or overlapping counts", () => {
    const choices = Array.from({ length: 10 }, (_, i) => ({
      ...mod, id: `lib-${i}`, available: i !== 9, capabilities: { icon_search: i % 3 === 0 },
      catalog_summary: { ...summary, total: 1000, category_counts: { all: 1000, weapons: 750, items: 500 } },
    }));
    const { dialog } = mount([...choices, choices[1]!]);
    expect(dialog.querySelectorAll("section")).toHaveLength(10);
    expect(dialog.querySelector(".dataset-coverage__summary, .dataset-coverage__metric, .dataset-coverage__note")).toBeNull();
    expect(dialog.querySelector(".dataset-coverage__header")?.children).toHaveLength(3);
    expect(dialog.querySelectorAll("section a[href*='illustrated=1']")).toHaveLength(9);
    expect(dialog.querySelectorAll("section a[href*='category=weapons']")).toHaveLength(9);
    expect(dialog.querySelectorAll("section a[href*='category=items']")).toHaveLength(9);
    expect([...dialog.querySelectorAll(".dataset-coverage__status")].map(el => el.textContent))
      .toEqual(choices.map(item => !item.available ? "暂不可用" : item.capabilities.icon_search ? "可搜图" : "可用"));
    expect(dialog.textContent).not.toMatch(/9,000|1,?000|750|500|已统计|合计|已整理/);
  });

  it("never substitutes card counts or invalid icon totals for actionable catalog links", () => {
    const missing = { ...mod, catalog_summary: undefined };
    const invalid = { ...base, id: "unknown", catalog_summary: { ...summary, illustrated: 43 } };
    const { dialog } = mount([base, invalid, missing]);
    expect(dialog.querySelector(".dataset-coverage__summary, .dataset-coverage__partial, .dataset-coverage__cards")).toBeNull();
    expect(dialog.textContent).not.toMatch(/未提供|已统计|张资料卡|词条数/);
    expect(dialog.querySelector('[data-dataset="eldenring"] a[href*="illustrated"]')?.textContent).toBe("带图词条");
    expect(dialog.querySelector('[data-dataset="unknown"] a[href*="illustrated"]')).toBeNull();
    expect(dialog.querySelector('[data-dataset="unknown"] a')?.textContent).toBe("全部词条");
    expect(dialog.querySelector('[data-dataset="clever-guide"] a')).toBeNull();
    expect(dialog.querySelector('[data-dataset="clever-guide"] .dataset-coverage__edition')?.textContent).toContain("精选图鉴");
  });

  it("shows the available actions for zero or missing icon coverage without leaving an empty row", () => {
    setLocale("en", false);
    const missing = { ...base, capabilities: { icon_search: false }, catalog_summary: undefined };
    const { dialog } = mount([missing, { ...mod, catalog_summary: undefined }]);
    expect(dialog.querySelector(".dataset-coverage__summary, .dataset-coverage__totals, a, details")).toBeNull();
    expect(dialog.textContent).not.toMatch(/Unknown|unavailable|curated cards/i);
    const empty = mount([missing, { ...mod, capabilities: { icon_search: false } }]);
    expect(empty.dialog.querySelector(".dataset-coverage__summary, .dataset-coverage__number")).toBeNull();
    expect(empty.links.map(a => a.textContent)).toContain("All entries");
    expect(empty.links.every(a => a.closest("section")?.dataset.dataset === mod.id && !a.hash.includes("illustrated"))).toBe(true);
    expect(mount([base]).dialog.querySelector(".dataset-coverage__summary")).toBeNull();
  });

  it.each([0, -1, NaN, 0.5])("keeps library identity but no dummy counters or shortcuts for a total of %s", total => {
    const { dialog } = mount([{ ...base, catalog_summary: { ...summary, total } }]);
    expect(dialog.querySelector("h3")?.textContent).toBe("游戏原版");
    expect(dialog.querySelector(".dataset-coverage__edition")?.textContent).toBe("1.17.1 · 部分收录");
    expect(dialog.querySelector("section")?.childElementCount).toBe(1);
    expect(dialog.querySelector("a, details, .dataset-coverage__totals")).toBeNull();
  });

  it.each(["zh", "en"] as const)("keeps the restricted catalog version and category routes despite stale media and sources in %s", locale => {
    setLocale(locale, false);
    const en = locale === "en";
    const { dialog, links } = mount([{ ...mod,
      capabilities: { catalog_names_only: true, icon_search: true },
      mod_collection: { ...mod.mod_collection!, items: summary.total },
      catalog_summary: { ...summary, facets: { ...summary.facets, acquisition_types: [{ value: "pickup", count: 8 }] } },
    }]);
    expect(dialog.querySelector(".dataset-coverage__edition")?.textContent).toBe(en
      ? "26.2 · Catalog 2026-12-26 · Names & categories only" : "26.2 · 目录 2026-12-26 · 仅名称与分类");
    expect(dialog.querySelector(".dataset-coverage__status")?.textContent).toBe(en ? "Available" : "可用");
    expect(dialog.querySelector("summary")?.textContent).toBe(en ? "Browse by category" : "按分类浏览");
    expect(links.map(link => link.hash)).toEqual(["#/search", "#/search?category=weapons", "#/search?category=items"]);
    expect(links[0]!.textContent).toBe(en ? "All entries" : "全部词条");
    expect(dialog.querySelector(".dataset-coverage__value, .dataset-coverage__cards, .dataset-coverage__number")).toBeNull();
  });

  it("links the verified acquisition union and each route to exact filters within the same selection", () => {
    setLocale("en", false);
    history.replaceState({}, "", "/ui/?dataset=eldenring&datasets=eldenring,clever-guide&lang=en#/search?show=clever-guide&q=old");
    const curated: DatasetChoice = { ...mod, mod_collection: { ...mod.mod_collection!, items: summary.total },
      catalog_summary: { ...summary, facets: { acquisition_types: [
        { value: "pickup", count: 7 }, { value: "merchant", count: 6 },
      ] } } };
    const { dialog } = mount([base, curated]);
    const row = dialog.querySelector('[data-dataset="clever-guide"]')!;
    expect(row.textContent).not.toContain("curated cards");
    const filtered = [...row.querySelectorAll<HTMLAnchorElement>('a[href*="acquisition_types="]')];
    expect(filtered.map(a => a.textContent)).toEqual(["Acquisition notes", "Pickup", "Merchant"]);
    expect(filtered.map(a => a.getAttribute("aria-label"))).toEqual(["Clever · Acquisition notes", "Clever · Pickup", "Clever · Merchant"]);
    expect(filtered.map(link => {
      const url = new URL(link.href);
      expect(url.searchParams.get("datasets")).toBe("eldenring,clever-guide");
      expect(url.searchParams.get("lang")).toBe("en");
      const query = resolveRoute(url.hash).route.query;
      expect(query.get("show")).toBe(mod.id);
      expect(query.has("q")).toBe(false);
      return parseSearchState(query).catalogFilters?.acquisition_types;
    })).toEqual([["merchant", "pickup"], ["pickup"], ["merchant"]]);
  });

  it("keeps only verified individual routes when acquisition facets are incomplete, conflicting or unsupported", () => {
    const partial: DatasetChoice = { ...mod, mod_collection: { ...mod.mod_collection!, items: summary.total },
      catalog_summary: { ...summary, facets: { acquisition_types: [
        { value: "pickup", count: 2 }, { value: "pickup", count: 5 }, { value: "chest", count: 3 },
        { value: "merchant", count: 0 }, { value: "unknown", count: 2 }, { value: "title", count: 1 },
        { value: "enemy_drop", count: 100 }, { value: "pickup&show=elsewhere", count: 1 },
      ] } } };
    const { dialog } = mount([partial]);
    expect(dialog.textContent).not.toContain("含获取说明");
    expect(dialog.querySelector(".dataset-coverage__number, .dataset-coverage__value")).toBeNull();
    const links = dialog.querySelectorAll<HTMLAnchorElement>('a[href*="acquisition_types="]');
    expect(links).toHaveLength(1);
    expect(links[0]!.hash).toBe("#/search?acquisition_types=chest");
    expect(links[0]!.textContent).toBe("宝箱");
  });

  it.each([
    [42, 43, 30], [42, 29, 30], [42, 25, 12], [42, 30.5, 30], [41, 31, 30],
  ] as const)("retains individual routes but no invalid union for %i cards, %s notes and %i per source", (items, notes, count) => {
    const { dialog } = mount([{ ...mod, mod_collection: { ...mod.mod_collection!, items, with_acquisition: notes },
      catalog_summary: { ...summary, facets: { acquisition_types: [{ value: "pickup", count }, { value: "merchant", count }] } },
    }]);
    const routes = [...dialog.querySelectorAll<HTMLAnchorElement>('a[href*="acquisition_types="]')];
    expect(routes.map(a => a.hash)).toEqual(["#/search?acquisition_types=pickup", "#/search?acquisition_types=merchant"]);
    expect(dialog.textContent).not.toMatch(/含获取说明|张资料卡/);
    expect(dialog.querySelector(".dataset-coverage__number, .dataset-coverage__value")).toBeNull();
  });

  it("jumps to registered datasets without changing selection, filtering or navigation", () => {
    setLocale("en", false);
    const erte = { ...mod, id: "erte-guide", label: "法环污染版（ERTE）", label_en: "Elden Ring Tainted Edition (ERTE)",
      version: "erte-notes-2026-12-26.1" };
    const choices = [base, mod,
      { ...mod, id: "golden-age-guide", label: "褪色燃烧·黄金时代", label_en: "Golden Age", version: "guide-2026-12-26.1" },
      { ...mod, id: "age-of-night-guide", label: "黑夜时代", label_en: "The Age of Night", available: false },
      erte,
    ];
    const initial = location.href;
    const { dialog, trigger } = mount(choices);
    const select = dialog.querySelector("select")!;
    expect(select.getAttribute("aria-label")).toBe("Jump to dataset");
    expect([...select.options].slice(1).map(option => option.value)).toEqual(choices.map(choice => choice.id));
    expect(select.options[5]?.textContent).toBe("ERTE");
    for (const choice of choices.slice(-2)) {
      select.value = choice.id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      expect(select.selectedIndex).toBe(0);
      expect(document.activeElement?.textContent).toBe(choice.label_en);
      expect(document.activeElement?.closest("section")?.dataset.dataset).toBe(choice.id);
      expect(dialog.open).toBe(true);
    }
    const row = dialog.querySelector('[data-dataset="erte-guide"]')!;
    expect(row.textContent).toContain("Guide 2026-12-26");
    expect(row.textContent).not.toContain("2026-12-26.1");
    expect(row.textContent).not.toContain("erte-notes");
    expect(dialog.querySelector('details[open]')?.closest("section")?.dataset.dataset).toBe(base.id);
    expect(location.href).toBe(initial);
    document.activeElement?.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(document.activeElement).toBe(trigger);
  });

  it("opens on demand next to its trigger and only links to nonempty supported categories and roles", () => {
    const { trigger, dialog, links } = mount([base]);
    expect(trigger.nextElementSibling).toBe(dialog);
    expect(dialog.open).toBe(true);
    expect(dialog.querySelector("select")).toBeNull();
    expect(dialog.textContent).toContain("1.17.1 · 部分收录");
    expect(dialog.querySelector("details")?.open).toBe(true);
    expect(links.map(link => link.hash)).toEqual([
      "#/search", "#/search?illustrated=1", "#/search?guide_roles=craftable",
      "#/search?guide_roles=recipe_book", "#/search?guide_roles=ingredient",
      "#/search?guide_roles=fixed_art", "#/search?category=weapons", "#/search?category=items",
    ]);
    expect(links.map(link => link.textContent)).toEqual([
      "全部词条", "带图词条", "制作配方", "制作笔记", "制作材料", "固定战技装备", "盾牌", "物品",
    ]);
    for (const link of links) expect(link.getAttribute("aria-label")).toBe(`游戏原版 · ${link.textContent}`);
    expect(dialog.querySelector(".dataset-coverage__value, .dataset-coverage__number, .dataset-coverage__note")).toBeNull();
  });

  it("retains the original combination, owner and locale and focuses the chosen dataset only", () => {
    setLocale("en", false);
    history.replaceState(null, "", "/ui/?dataset=clever-guide&datasets=eldenring,clever-guide&lang=en#/search?q=x&page.eldenring=4&show=clever-guide");
    const { dialog, links } = mount([base, mod]);
    expect([...dialog.querySelectorAll("h3")].map(el => el.textContent)).toEqual(["Base Game", "Clever"]);
    expect([...dialog.querySelectorAll("details")].map(el => el.open)).toEqual([false, true]);
    for (const link of links) {
      const target = new URL(link.href);
      expect(target.searchParams.get("dataset")).toBe("clever-guide");
      expect(target.searchParams.get("datasets")).toBe("eldenring,clever-guide");
      expect(target.searchParams.get("lang")).toBe("en");
      expect(link.hash).toContain(`show=${link.closest("section")?.dataset.dataset}`);
      expect(link.hash).not.toMatch(/page\.|q=x/);
    }
    expect(links.some(link => link.hash === "#/search?illustrated=1&show=eldenring")).toBe(true);
    expect(links.some(link => link.hash.includes("illustrated=1&show=clever-guide"))).toBe(false);
    expect(dialog.querySelector('[data-dataset="clever-guide"] .dataset-coverage__edition')?.textContent)
      .toBe("26.2 · Guide 2026-12-26 · Curated entries");
    expect(dialog.textContent).not.toMatch(/curated cards|with acquisition notes|Totals count|may overlap/);
  });

  it("preserves version, scope and unavailable guidance without inert statistics or empty controls", () => {
    const missing = { ...base, catalog_summary: undefined };
    const offline = { ...base, id: "offline", label: "离线库", available: false };
    const { dialog } = mount([mod, missing, offline]);
    const [curated, absent, disabled] = dialog.querySelectorAll("section");
    expect(curated?.querySelector("a")?.textContent).toBe("全部词条");
    expect(curated?.querySelector(".dataset-coverage__edition")?.textContent).toBe("26.2 · 资料 2026-12-26 · 精选图鉴");
    expect(curated?.querySelector('a[href*="illustrated"], a[href*="acquisition_types"]')).toBeNull();
    expect(curated?.textContent).not.toMatch(/带图词条|张资料卡|含获取说明/);
    expect(absent?.querySelector(".dataset-coverage__edition")?.textContent).toBe("1.17.1 · 部分收录");
    expect(disabled?.querySelector<HTMLElement>(".is-offline")?.title).toContain("请稍后重试");
    expect(disabled?.textContent).toContain("暂不可用");
    for (const row of [absent, disabled]) {
      expect(row?.childElementCount).toBe(1);
      expect(row?.querySelector("a, details, .dataset-coverage__totals")).toBeNull();
    }
  });

  it("offers no shortcuts without catalog support and does not infer an acquisition count", () => {
    const { links, dialog } = mount([{ ...mod, capabilities: { catalog: false },
      mod_collection: { items: 12, illustrated: 0, with_facts: 11 } }]);
    expect(links).toHaveLength(0);
    expect(dialog.querySelector(".dataset-coverage__edition")?.textContent).toContain("精选图鉴");
    expect(dialog.querySelector(".dataset-coverage__totals, .dataset-coverage__cards")).toBeNull();
    expect(dialog.textContent).not.toContain("含获取说明");
    expect(dialog.querySelector("details")).toBeNull();
  });

  it("handles Escape, close, the backdrop and ordinary link navigation without leaving detached dialogs", () => {
    const { host, dialog, trigger } = mount([base]);
    expect(document.activeElement).toBe(dialog.querySelector("button"));
    dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    expect(host.querySelector("dialog")).toBeNull();
    expect(document.activeElement).toBe(trigger);
    trigger.click();
    host.querySelector("dialog button")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    trigger.click();
    host.querySelector("dialog")!.click();
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    trigger.click();
    const follow = vi.fn((event: MouseEvent) => event.preventDefault());
    host.addEventListener("click", follow, { once: true });
    const link = host.querySelector<HTMLAnchorElement>("dialog a")!;
    const child = document.createElement("span");
    child.textContent = link.textContent;
    link.replaceChildren(child);
    child.click();
    expect(follow).toHaveBeenCalledOnce();
    expect(document.querySelector("dialog")).toBeNull();
    trigger.click();
    host.remove();
    expect(document.querySelector("dialog")).toBeNull();
  });
});

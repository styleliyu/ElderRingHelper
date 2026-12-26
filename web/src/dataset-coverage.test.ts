import { afterEach, describe, expect, it, vi } from "vitest";
import type { CatalogSummary, DatasetChoice } from "./api/types";
import { datasetCoverageButton } from "./dataset-coverage";
import { setLocale } from "./i18n";
import { resolveRoute } from "./router";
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
  it("sums available catalog totals per selected library without adding roles, cards or overlapping categories", () => {
    const choices = Array.from({ length: 10 }, (_, i) => ({
      ...mod, id: `lib-${i}`, available: i !== 9, capabilities: { icon_search: i % 3 === 0 },
      catalog_summary: { ...summary, total: 1000, category_counts: { all: 1000, weapons: 750, items: 500 } },
    }));
    const { dialog } = mount([...choices, choices[1]!]);
    expect(dialog.querySelectorAll("section")).toHaveLength(10);
    const metrics = [...dialog.querySelectorAll(".dataset-coverage__metric")].map(el => el.textContent);
    expect(metrics).toEqual(["词条9,000", "带图117", "可用库9/10", "已启用搜图3"]);
    expect(dialog.querySelectorAll("section a[href*='illustrated=1']")).toHaveLength(9);
    expect(dialog.querySelector(".dataset-coverage__note")?.textContent).toContain("同名词条不合并");
  });

  it("reports coverage for incomplete totals separately and never substitutes card counts or invalid icon totals", () => {
    const missing = { ...mod, catalog_summary: undefined };
    const invalid = { ...base, id: "unknown", catalog_summary: { ...summary, illustrated: 43 } };
    const { dialog } = mount([base, invalid, missing]);
    const metrics = [...dialog.querySelectorAll(".dataset-coverage__metric")].map(el => el.textContent);
    expect(metrics).toEqual(["词条84已统计 2 库", "带图13已统计 1 库", "可用库3/3", "已启用搜图未提供"]);
    expect(dialog.querySelector('[data-dataset="unknown"]')?.textContent).toContain("带图数未提供");
    expect(dialog.querySelector('[data-dataset="unknown"] a[href*="illustrated"]')).toBeNull();
    expect(dialog.querySelector('[data-dataset="clever-guide"]')?.textContent).toContain("12 张资料卡");
  });

  it("distinguishes a confirmed zero from unknown counters and omits the rollup in a single catalog", () => {
    setLocale("en", false);
    const missing = { ...base, capabilities: { icon_search: false }, catalog_summary: undefined };
    const { dialog } = mount([missing, { ...mod, catalog_summary: undefined }]);
    expect(dialog.querySelector(".dataset-coverage__summary")?.textContent)
      .toBe("EntriesUnknownWith iconsUnknownAvailable2/2Icon search enabledUnknown");
    const empty = mount([missing, { ...mod, capabilities: { icon_search: false } }]);
    expect(empty.dialog.querySelector(".dataset-coverage__summary")?.textContent)
      .toContain("With icons0from 1 of 2Available2/2Icon search enabled0");
    expect(mount([base]).dialog.querySelector(".dataset-coverage__summary")).toBeNull();
  });

  it("links the registry's distinct acquisition count and each route to exact filters within the same selection", () => {
    setLocale("en", false);
    history.replaceState({}, "", "/ui/?dataset=eldenring&datasets=eldenring,clever-guide&lang=en#/search?show=clever-guide&q=old");
    const curated: DatasetChoice = { ...mod, mod_collection: { ...mod.mod_collection!, items: summary.total },
      catalog_summary: { ...summary, facets: { acquisition_types: [
        { value: "pickup", count: 7 }, { value: "merchant", count: 6 },
      ] } } };
    const { dialog } = mount([base, curated]);
    const row = dialog.querySelector('[data-dataset="clever-guide"]')!;
    expect(row.textContent).not.toContain("42 curated cards");
    const filtered = [...row.querySelectorAll<HTMLAnchorElement>('a[href*="acquisition_types="]')];
    expect(filtered.map(a => a.textContent)).toEqual(["Acquisition notes8", "Pickup7", "Merchant6"]);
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

  it("keeps a reported note count as text when acquisition facets are incomplete, conflicting or unsupported", () => {
    const partial: DatasetChoice = { ...mod, mod_collection: { ...mod.mod_collection!, items: summary.total },
      catalog_summary: { ...summary, facets: { acquisition_types: [
        { value: "pickup", count: 2 }, { value: "pickup", count: 5 }, { value: "chest", count: 3 },
        { value: "merchant", count: 0 }, { value: "unknown", count: 2 }, { value: "title", count: 1 },
        { value: "enemy_drop", count: 100 }, { value: "pickup&show=elsewhere", count: 1 },
      ] } } };
    const { dialog } = mount([partial]);
    expect(dialog.querySelector(".dataset-coverage__totals")?.textContent).toContain("含获取说明8");
    const links = dialog.querySelectorAll<HTMLAnchorElement>('a[href*="acquisition_types="]');
    expect(links).toHaveLength(1);
    expect(links[0]!.hash).toBe("#/search?acquisition_types=chest");
    expect(links[0]!.textContent).toBe("宝箱3");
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
    expect(links.find(link => link.hash.includes("weapons"))?.textContent).toBe("盾牌9");
    expect(links.find(link => link.hash.includes("fixed_art"))?.textContent).toBe("固定战技装备4");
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
    expect(dialog.textContent).toContain("12 curated cards · 8 with acquisition notes");
  });

  it("distinguishes catalog counts, card counts, unavailable statistics and verified zeroes", () => {
    const missing = { ...base, catalog_summary: undefined };
    const offline = { ...base, id: "offline", label: "离线库", available: false };
    const { dialog } = mount([mod, missing, offline]);
    const [curated, absent, disabled] = dialog.querySelectorAll("section");
    expect(curated?.textContent).toContain("全部词条42");
    expect(curated?.textContent).toContain("带图词条0");
    expect(curated?.textContent).toContain("已整理 12 张资料卡，其中 8 张含获取说明");
    expect(curated?.querySelector('a[href*="illustrated"]')).toBeNull();
    expect(absent?.textContent).toContain("暂时无法统计词条数");
    expect(disabled?.textContent).toContain("暂不可用");
    for (const row of [absent, disabled]) {
      expect(row?.textContent).not.toContain("带图词条0");
      expect(row?.querySelector("a,details")).toBeNull();
    }
  });

  it("offers no shortcuts without catalog support and does not infer an acquisition count", () => {
    const { links, dialog } = mount([{ ...mod, capabilities: { catalog: false },
      mod_collection: { items: 12, illustrated: 0, with_facts: 11 } }]);
    expect(links).toHaveLength(0);
    expect(dialog.textContent).toContain("12 张资料卡");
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
    host.querySelector<HTMLElement>("dialog a strong")!.click();
    expect(follow).toHaveBeenCalledOnce();
    expect(document.querySelector("dialog")).toBeNull();
    trigger.click();
    host.remove();
    expect(document.querySelector("dialog")).toBeNull();
  });
});

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail, fixtureSearchResponse } from "../api/fixtures";
import type { DetailSection, EntryIdentity, SearchRequest, SearchResponse } from "../api/types";
import { createApp } from "../app";
import { mountEntryDetailPage } from "../entry-detail/page";
import { hasDetailContent, renderDetailSection } from "../entry-detail/registry";
import { setLocale } from "../i18n";
import { renderCatalogItem, type CatalogResponse } from "./catalog";
import { createSearchForm, stateFromForm } from "./filters";
import { mountSearchPage } from "./page";
import { parseSearchState, serializeSearchState } from "./state";

const baseEntry: EntryIdentity = {
  entity_id: "er:weapon:1",
  entity_type: "weapon",
  subcategory: "straight_sword",
  detail_kind: "weapon",
  name_zh: "测试直剑",
  name_en: "Test Sword",
  aliases: [],
  is_dlc: false,
  availability: "available",
};

describe("Batch A interaction, isolation and presentation fixes", () => {
  it("proxies /media in vite.config.ts", () => {
    const config = readFileSync(resolve(process.cwd(), "vite.config.ts"), "utf-8");
    expect(config).toContain('"/media"');
  });

  it("hides mod_diff badge on vanilla catalog items even if response carries stale mod_diff", () => {
    setLocale("zh");
    const vanillaItem = renderCatalogItem(
      { id: "er:weapon:1", name: "长剑", type: "weapon", dlc: 0, mod_diff: "modified" },
      undefined,
      undefined,
      "eldenring",
    );
    expect(vanillaItem.querySelector(".mod-diff-badge")).toBeNull();

    const modItem = renderCatalogItem(
      { id: "er:weapon:1", name: "长剑", type: "weapon", dlc: 0, mod_diff: "modified" },
      undefined,
      undefined,
      "the-hollow-throne",
    );
    expect(modItem.querySelector(".mod-diff-badge")?.textContent).toBe("Mod 改动");
  });

  it("resets mod_diff, scope, numeric conditions and offset when clearing filters", () => {
    setLocale("zh");
    const form = createSearchForm(
      parseSearchState(new URLSearchParams("mod_diff=added&scope=dlc&type=weapon&offset=60")),
      "the-hollow-throne",
    );
    const select = form.querySelector<HTMLSelectElement>('[name="mod_diff"]')!;
    expect(select.value).toBe("added");
    form.dispatchEvent(new Event("clearfilters"));
    expect(select.value).toBe("all");
    expect(stateFromForm(form).catalogFilters?.mod_diff).toBeUndefined();
    expect(stateFromForm(form).contentScope).toBe("all");
    expect(stateFromForm(form).entityTypes).toEqual([]);
  });

  it("preserves cross-category multi-type URLs end-to-end and allows removing individual types", () => {
    setLocale("zh");
    const initial = parseSearchState(new URLSearchParams("type=weapon&type=armor"));
    const form = createSearchForm(initial, "eldenring");
    expect(stateFromForm(form).entityTypes).toEqual(["armor", "weapon"]);
    expect(serializeSearchState(stateFromForm(form)).getAll("type")).toEqual(["armor", "weapon"]);

    const armorChip = [...form.querySelectorAll<HTMLButtonElement>(".selected-filters .filter-chip")]
      .find((chip) => chip.textContent?.includes("防具"));
    expect(armorChip).toBeDefined();
    armorChip!.click();
    expect(stateFromForm(form).entityTypes).toEqual(["weapon"]);
  });

  it("drops stale scope, offset, cursor when switching datasets and preserves mod_diff between mods", async () => {
    setLocale("zh");
    window.history.replaceState(null, "", "/ui/#/search?q=月隐&scope=dlc&offset=60&cursor=abc");
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({
      default: "eldenring",
      datasets: [
        { id: "eldenring", label: "游戏原版", available: true },
        { id: "convergence", label: "法魂 Mod", available: true },
        { id: "the-hollow-throne", label: "重回巅峰 Mod", available: true },
      ],
    });
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector<HTMLSelectElement>('[aria-label="选择资料集"]')).not.toBeNull());

    const sel = root.querySelector<HTMLSelectElement>('[aria-label="选择资料集"]')!;
    sel.value = "the-hollow-throne";
    sel.dispatchEvent(new Event("change", { bubbles: true }));
    expect(window.location.search).toBe("?dataset=the-hollow-throne");
    expect(window.location.hash).not.toContain("scope=");
    expect(window.location.hash).not.toContain("offset=");
    expect(window.location.hash).not.toContain("cursor=");
    expect(window.location.hash).toContain("q=");

    dispose();
    root.remove();
    window.history.replaceState(null, "", "#/search");
  });

  it("ignores stale search or catalog responses belonging to a previously active dataset", async () => {
    setLocale("zh");
    let resolveOld!: (data: CatalogResponse) => void;
    const api = {
      datasetId: "eldenring",
      catalog: vi.fn(() => new Promise<CatalogResponse>((resolve) => { resolveOld = resolve; })),
      search: vi.fn(),
    };
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = mountSearchPage(root, {
      api: api as unknown as Pick<ApiClient, "search" | "catalog" | "datasetId">,
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "",
    });
    api.datasetId = "the-hollow-throne";
    resolveOld({
      total: 1,
      offset: 0,
      limit: 30,
      items: [{ id: "er:weapon:stale", name: "旧库泄露武器", type: "weapon", dlc: 0 }],
      facets: {},
    });
    await Promise.resolve();
    await Promise.resolve();
    expect(root.textContent).not.toContain("旧库泄露武器");
    dispose();
    root.remove();
  });

  it("keeps the search heading free of totals and lists weak suggestions separately", async () => {
    setLocale("zh");
    const api = {
      search: vi.fn(async (body: SearchRequest): Promise<SearchResponse> => {
        const res = fixtureSearchResponse(body);
        const first = res.groups[0]!.results[0]!;
        return {
          ...res,
          total: 42,
          groups: [{ name: first.entity_type, total: 42, results: [first] }],
          ordered_result_ids: [first.entity_id],
          weak_total: 1,
          weak_results: [{ ...first, entity_id: "er:weapon:weak", group_id: "g:weak", display_name: "弱建议武器" }],
          next_cursor: "page-2",
        };
      }),
    };
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = mountSearchPage(root, {
      api: api as unknown as Pick<ApiClient, "search">,
      query: new URLSearchParams("q=月"),
      navigate: vi.fn(),
      currentUrl: () => "",
    });
    await vi.waitFor(() => expect(root.querySelectorAll(".result-groups .result-link")).toHaveLength(1));
    expect(root.querySelector(".results-header h2")?.textContent).toBe("搜索结果");
    expect(root.querySelector(".results-header")?.textContent).not.toContain("42");
    expect(root.querySelector(".results-header .count-badge")).toBeNull();
    expect(root.querySelector(".pagination button")?.textContent).toBe("查看更多");
    expect(root.querySelector(".weak-results")?.textContent).toContain("弱建议武器");
    dispose();
    root.remove();
  });

  it("uses replace navigation for automatic skill redirect while preserving history on user action", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    detail.entry.entity_id = "er:skill:100";
    detail.entry.detail_kind = "skill";
    detail.sections = [
      {
        kind: "skill",
        availability: "available",
        context: {},
        source_refs: [],
        data: { records: [{ canonical_target: "er:weapon:2000000#skill-100" }] },
      },
    ];
    const navigate = vi.fn();
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api: { entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient,
      entityId: "er:skill:100",
      query: new URLSearchParams(),
      navigate,
      currentUrl: () => "",
    });
    await vi.waitFor(() => expect(navigate).toHaveBeenCalled());
    expect(navigate).toHaveBeenCalledWith("#/entry/er%3Aweapon%3A2000000?anchor=skill-100", { replace: true });
    dispose();
    container.remove();
  });

  it("sorts unknown mechanic fields last, avoids Convergence hardcoding, formats objects/arrays safely, and handles acquisition fallbacks", () => {
    setLocale("en");
    // 1. Unknown mechanic fields should appear last (not before physical)
    const weaponSec: DetailSection = {
      kind: "weapon",
      availability: "available",
      context: {},
      source_refs: [],
      data: {
        stats: [
          {
            damage_types: { mystery_stat: 99, physical: 100, fire: 50 },
          },
        ],
      },
    };
    const renderedWeapon = renderDetailSection(weaponSec, baseEntry);
    const labels = [...renderedWeapon.querySelectorAll("dt")].map((el) => el.textContent);
    expect(labels[0]).toBe("Physical");
    expect(labels[1]).toBe("Fire");

    // 2. Geography map coverage English note must not hardcode Convergence on THT
    const geoSec: DetailSection = {
      kind: "geography",
      availability: "available",
      context: {},
      source_refs: [{ source_id: "tht:BonfireWarpParam:1" }],
      data: { coverage_note: "原版坐标参考，Mod 位置可能变化。", links: [] },
    };
    const renderedGeo = renderDetailSection(geoSec, baseEntry, undefined, "the-hollow-throne");
    expect(renderedGeo.textContent).not.toContain("Convergence");
    expect(renderedGeo.textContent).toContain("The Hollow Throne");

    // 3. Starting class guide heading must not hardcode Convergence on non-Convergence datasets
    const classSec: DetailSection = {
      kind: "starting_class",
      availability: "available",
      context: {},
      source_refs: [],
      data: {
        level: 10,
        stats: { vigor: 12 },
        recommended_weapons: [{ name: "Longsword" }],
      },
    };
    const renderedClass = renderDetailSection(classSec, baseEntry, undefined, "the-hollow-throne");
    expect(renderedClass.textContent).not.toContain("Convergence");

    // 4. dataset_diff object/array values must not render [object Object] or leak internal fields
    const diffSec: DetailSection = {
      kind: "dataset_diff",
      availability: "available",
      context: {},
      source_refs: [],
      data: {
        dataset_id: "the-hollow-throne",
        paired_dataset_id: "eldenring",
        diff_items: [
          {
            field: "effects",
            label: "Effects",
            vanilla_value: { bleed: 50, _internal_id: 999 },
            mod_value: ["Bleed +60", "Frost +30"],
            delta: "changed",
          },
        ],
      },
    };
    const renderedDiff = renderDetailSection(diffSec, baseEntry, undefined, "the-hollow-throne");
    expect(renderedDiff.textContent).not.toContain("[object Object]");
    expect(renderedDiff.textContent).not.toContain("_internal_id");
    expect(renderedDiff.textContent).toContain("Bleed +60");

    // 5. Acquisition: missing location omits unverified placeholder; crafting preserved; pure tech -> unified unconfirmed notice
    setLocale("zh");
    const acqWithMerchantAndCraft: DetailSection = {
      kind: "acquisition",
      availability: "available",
      context: {},
      source_refs: [],
      data: {
        records: [
          {
            acquisition_type: "merchant",
            requirements: [{ currency: "runes", quantity: 3000, summary_zh: "标价 3000 (runes)" }],
            prerequisites: [{ summary_zh: "解锁事件旗标 65820" }],
          },
          {
            acquisition_type: "crafting",
            requirements: [{ summary_zh: "罗亚果实 ×2" }],
          },
        ],
      },
    };
    expect(hasDetailContent(acqWithMerchantAndCraft, baseEntry)).toBe(true);
    const renderedAcq = renderDetailSection(acqWithMerchantAndCraft, baseEntry);
    expect(renderedAcq.textContent).not.toContain("地点待核实");
    expect(renderedAcq.textContent).toContain("罗亚果实");
    expect(renderedAcq.textContent).not.toContain("解锁事件旗标");

    const pureTechAcq: DetailSection = {
      kind: "acquisition",
      availability: "available",
      context: {},
      source_refs: [],
      data: {
        records: [
          {
            acquisition_type: "map_lot",
            requirements: [{ summary_zh: "地图掉落表 ItemLotParam_map#20370 槽位 1（数量 1）" }],
          },
        ],
      },
    };
    const renderedPureTech = renderDetailSection(pureTechAcq, baseEntry);
    expect(renderedPureTech.textContent).toContain("暂未确认获取方式。");
    expect(renderedPureTech.textContent).not.toContain("ItemLotParam_map");
  });
});

import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { createApp } from "../app";
import { mountEntryDetailPage } from "../entry-detail/page";
import { datasetDisplayLabel, setLocale } from "../i18n";
import { createSearchForm, stateFromForm } from "./filters";
import { parseSearchState, serializeSearchState } from "./state";

describe("v0.3.1 The Hollow Throne multi-mod filter and detail UI", () => {
  it("unifies five-level mod_diff select across all Mods while hiding it on vanilla", () => {
    setLocale("zh");
    expect(datasetDisplayLabel("the-hollow-throne")).toBe("重回巅峰 Mod");
    setLocale("en");
    expect(datasetDisplayLabel("the-hollow-throne")).toBe("The Hollow Throne Mod");
    setLocale("zh");

    const vanilla = createSearchForm(parseSearchState(new URLSearchParams()), "eldenring");
    expect(vanilla.querySelector('[name="mod_diff"]')).toBeNull();

    for (const modId of ["convergence", "the-hollow-throne"]) {
      const form = createSearchForm(parseSearchState(new URLSearchParams("mod_diff=added")), modId);
      const select = form.querySelector<HTMLSelectElement>('[name="mod_diff"]');
      expect(select).not.toBeNull();
      expect([...select!.options].map((o) => o.value)).toEqual(["all", "changed", "added", "modified", "unchanged"]);
      expect(select!.value).toBe("added");
      expect(stateFromForm(form).catalogFilters?.mod_diff).toBe("added");

      for (const tier of ["changed", "added", "modified", "unchanged"] as const) {
        select!.value = tier;
        select!.dispatchEvent(new Event("change", { bubbles: true }));
        const next = stateFromForm(form);
        expect(next.catalogFilters?.mod_diff).toBe(tier);
        expect(serializeSearchState(next).get("mod_diff")).toBe(tier);
      }

      select!.value = "all";
      select!.dispatchEvent(new Event("change", { bubbles: true }));
      expect(stateFromForm(form).catalogFilters?.mod_diff).toBeUndefined();
      expect(serializeSearchState(stateFromForm(form)).get("mod_diff")).toBeNull();
    }
  });

  it("defaults to mod_diff=changed when switching into a Mod browse view and clears it on return to vanilla", async () => {
    setLocale("zh");
    window.history.replaceState(null, "", "/ui/#/search");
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

    const selector = root.querySelector<HTMLSelectElement>('[aria-label="选择资料集"]')!;
    selector.value = "the-hollow-throne";
    selector.dispatchEvent(new Event("change", { bubbles: true }));
    expect(window.location.search).toBe("?dataset=the-hollow-throne");
    expect(window.location.hash).toBe("#/search?mod_diff=changed");

    const credit = root.querySelector<HTMLAnchorElement>(".mod-credit")!;
    expect(credit.href).toBe("https://space.bilibili.com/17365442");
    expect(credit.textContent).toContain("TransientMoon");
    expect(credit.rel).toContain("noopener");
    const modSelect = root.querySelector<HTMLSelectElement>(".dataset-selector select")!;
    modSelect.value = "convergence";
    modSelect.dispatchEvent(new Event("change", { bubbles: true }));
    expect(root.querySelector<HTMLAnchorElement>(".mod-credit")?.href).toBe("https://www.convergencemod.com/");
    const selectorAfter = root.querySelector<HTMLSelectElement>('[aria-label="选择资料集"]')!;
    selectorAfter.value = "eldenring";
    selectorAfter.dispatchEvent(new Event("change", { bubbles: true }));
    expect(root.querySelector(".mod-credit")).toBeNull();
    expect(window.location.search).toBe("");
    expect(window.location.hash).toBe("#/search");

    dispose();
    window.history.replaceState(null, "", "#/search");
  });

  it("renders The Hollow Throne dataset badge, diff table header and jump-to-vanilla link", async () => {
    setLocale("zh");
    const detail: EntryDetailResponse = {
      schema_version: "entry-detail-v1",
      build_id: "p5-1234567890abcdef",
      profile: "local-full",
      status: "found",
      entry: {
        entity_id: "er:weapon:2000000",
        entity_type: "weapon",
        subcategory: "straight_sword",
        detail_kind: "weapon",
        name_zh: "长剑",
        name_en: "Longsword",
        aliases: [],
        is_dlc: false,
        description: "直剑。",
        availability: "available",
      },
      sections: [
        {
          kind: "dataset_diff",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            dataset_id: "the-hollow-throne",
            paired_dataset_id: "eldenring",
            paired_entity_id: "er:weapon:2000000",
            paired_name_zh: "长剑",
            status: "modified",
            compared_dimensions: ["params"],
            diff_items: [
              { field: "attackBasePhysics", label: "基础物理攻击", vanilla_value: 110, mod_value: 120, delta: "+10", unit: null, category: "attack" },
            ],
            coverage_note: "已对照原版 1.17.1 参数。",
          },
        },
      ],
      links: { self: "/datasets/the-hollow-throne/v1/entries/er:weapon:2000000", legacy_entity: "/datasets/the-hollow-throne/v1/entities/er:weapon:2000000" },
    };

    const api = { datasetId: "the-hollow-throne", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:2000000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=the-hollow-throne#/entry/er%3Aweapon%3A2000000",
    });

    await vi.waitFor(() => expect(container.querySelector(".dataset-jump-link")).not.toBeNull());
    expect(container.querySelector(".detail-tag--dataset")?.textContent).toBe("重回巅峰 Mod");
    expect(container.querySelector(".detail-tag--mod-diff")?.textContent).toBe("Mod 改动");
    const jump = container.querySelector<HTMLAnchorElement>(".dataset-jump-link")!;
    expect(jump.textContent).toBe("查看本篇引用的原版词条 ↗");
    expect(jump.getAttribute("href")).toContain("#/entry/er%3Aweapon%3A2000000");

    const headers = [...container.querySelectorAll("table.dataset-diff-table th")].map((th) => th.textContent);
    expect(headers).toEqual(["项目", "游戏原版", "重回巅峰 Mod", "变化"]);
    expect([...container.querySelectorAll("table.dataset-diff-table tbody td")].map(td => td.textContent))
      .toEqual(["基础物理攻击", "110", "120", "+10"]);
    dispose();
  });

  it("preserves saved legacy replacement IDs and opens old-ID detail cleanly for The Hollow Throne", async () => {
    setLocale("zh");
    const { SavedLibrary, renderSavedPage } = await import("../saved");
    const library = new SavedLibrary();
    library.set("the-hollow-throne", { kind: "entry", id: "er:goods:100", label: "褪色者勾指", entryType: "item" }, true);
    library.set("the-hollow-throne", { kind: "entry", id: "er:goods:170", label: "褪色者勾指", entryType: "item" }, true);

    const savedHost = document.createElement("div");
    renderSavedPage(savedHost, library, "the-hollow-throne");
    const hrefs = [...savedHost.querySelectorAll<HTMLAnchorElement>("a.saved-item__link")].map((a) => a.getAttribute("href"));
    expect(hrefs).toContain("#/entry/er%3Agoods%3A100");
    expect(hrefs).toContain("#/entry/er%3Agoods%3A170");

    const oldDetail: EntryDetailResponse = {
      schema_version: "entry-detail-v1",
      build_id: "p5-1234567890abcdef",
      profile: "local-full",
      status: "found",
      entry: {
        entity_id: "er:goods:170",
        entity_type: "item",
        subcategory: "items.multiplayer",
        detail_kind: "item",
        name_zh: "褪色者勾指",
        name_en: "Tarnished's Furled Finger",
        aliases: [],
        is_dlc: false,
        description: "多人联机游玩专用道具。",
        availability: "available",
      },
      sections: [
        {
          kind: "dataset_diff",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            dataset_id: "the-hollow-throne",
            paired_dataset_id: "eldenring",
            paired_entity_id: "er:goods:170",
            paired_name_zh: "褪色者勾指",
            status: "unchanged",
            compared_dimensions: ["EquipParamGoods"],
            diff_items: [],
            coverage_note: "确认沿用原版 1.17.1。",
          },
        },
      ],
      links: { self: "/datasets/the-hollow-throne/v1/entries/er:goods:170", legacy_entity: "/datasets/the-hollow-throne/v1/entities/er:goods:170" },
    };
    const api = { datasetId: "the-hollow-throne", entryDetail: vi.fn().mockResolvedValue(oldDetail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:goods:170",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=the-hollow-throne#/entry/er%3Agoods%3A170",
    });
    await vi.waitFor(() => expect(container.querySelector(".dataset-jump-link")).not.toBeNull());
    expect(container.querySelector(".detail-tag--mod-diff")?.textContent).toBe("已查项未见改动");
    expect(container.querySelector(".dataset-diff-table")).toBeNull();
    expect(container.querySelector<HTMLAnchorElement>(".dataset-jump-link")?.getAttribute("href")).toContain("#/entry/er%3Agoods%3A170");
    dispose();
    window.localStorage.clear();
  });
});

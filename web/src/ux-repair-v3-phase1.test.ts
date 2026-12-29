import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "./api/client";
import type { DetailSection, EntryDetailResponse, EntryIdentity } from "./api/types";
import { createApp } from "./app";
import { mountComparison } from "./compare";
import { mountEntryDetailPage } from "./entry-detail/page";
import { renderDetailSection } from "./entry-detail/registry";
import { datasetDisplayLabel, setLocale } from "./i18n";
import { weaponTypeLabel } from "./search/catalog";

function makeEntry(overrides: Partial<EntryIdentity> = {}): EntryIdentity {
  return {
    entity_id: "er:weapon:9000000",
    entity_type: "weapon",
    detail_kind: "weapon",
    subcategory: "katana",
    availability: "available",
    name_zh: "打刀",
    name_en: "Uchigatana",
    aliases: [],
    is_dlc: false,
    description: "芦苇之地武士持有的刀。",
    ...overrides,
  };
}

function makeSection(kind: string, data: Record<string, unknown>): DetailSection {
  return {
    kind,
    availability: "available",
    context: {},
    data,
    source_refs: [],
  };
}

function weaponDetail(overrides: Partial<EntryDetailResponse> = {}): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1",
    build_id: "p5-v3-test",
    profile: "local-full",
    status: "found",
    entry: overrides.entry ? makeEntry(overrides.entry) : makeEntry(),
    sections: overrides.sections ?? [
      makeSection("weapon", {
        equipment_type: "weapon",
        detail_kind: "weapon",
        supports_affinity: true,
        available_affinities: ["standard", "heavy", "fire"],
        available_upgrade_levels: [0, 10, 25],
        stats: [
          {
            projection_version: "p10-equipment-v1",
            game_version: "1.17.1",
            source_refs: [{ source_id: "fixture-base", revision: "r1", game_version: "1.17.1" }],
            context: "shared",
            affinity: "standard",
            upgrade_level: 0,
            weight: 5.5,
            attack_power: { physical: 115 },
            scaling_coefficients: { strength: 0.35, dexterity: 0.5 },
            requirements: { strength: 11, dexterity: 15 },
            guard_absorption: { physical: 45 },
            guard_boost: 30,
          },
        ],
      }),
    ],
    links: overrides.links ?? { self: "/entries/er:weapon:9000000", legacy_entity: "/entities/er:weapon:9000000" },
    weapon_affinities: overrides.weapon_affinities,
    reinforcement: overrides.reinforcement,
  };
}

describe("Catalog UX Repair V3 Phase 1", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
    localStorage.clear();
    setLocale("zh", false);
    window.history.replaceState(null, "", "/ui/#/search");
  });

  it("1.1: never renders Mod diff or cross-dataset Mod link on vanilla eldenring", async () => {
    const detail = weaponDetail({
      sections: [
        ...weaponDetail().sections,
        makeSection("dataset_diff", {
          dataset_id: "eldenring",
          paired_dataset_id: "convergence",
          paired_entity_id: "er:weapon:9000000",
          paired_name_zh: "打刀",
          status: "modified",
          diff_items: [
            { field: "EquipParamWeapon.correctAgility", label: "灵巧补正系数", vanilla_value: 50, mod_value: 85, delta: "+35" },
          ],
        }),
      ],
    });
    const api = { datasetId: "eldenring", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:9000000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/#/entry/er%3Aweapon%3A9000000",
    });
    await vi.waitFor(() => expect(container.textContent).toContain("打刀"));
    expect(container.querySelector('[data-section-kind="dataset_diff"]')).toBeNull();
    expect(container.textContent).not.toContain("查看法魂版本");
    expect(container.textContent).not.toContain("差异对照");
    dispose();
  });

  it("1.3: 武器工坊标题下可切换质变，按合法档位原地强化、归零和满级", async () => {
    const entryDetail = vi.fn(async (_id: string, query: URLSearchParams) => {
      const aff = query.get("affinity") ?? "standard";
      const lvl = Number(query.get("upgrade_level") ?? "0");
      const base = weaponDetail();
      const weaponSec = base.sections[0]!;
      const stats = (weaponSec.data as { stats: Record<string, unknown>[] }).stats[0]!;
      stats.affinity = aff;
      stats.upgrade_level = lvl;
      stats.attack_power = { physical: aff === "heavy" ? 130 + lvl * 5 : 115 + lvl * 4 };
      return base;
    });
    const navigate = vi.fn();
    const api = { datasetId: "the-hollow-throne", entryDetail } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:9000000",
      query: new URLSearchParams(),
      navigate,
      currentUrl: () => "http://localhost/ui/?dataset=the-hollow-throne#/entry/er%3Aweapon%3A9000000",
    });

    await vi.waitFor(() => expect(container.querySelector("#section-weapon > details.weapon-workshop")).not.toBeNull());
    const section = container.querySelector("#section-weapon")!;
    expect(section.querySelector(".detail-section__header h2")?.textContent).toBe("武器工坊");
    expect(section.querySelector(".detail-section__header .stat-toolbar")).toBeNull();
    const workshop = section.querySelector<HTMLDetailsElement>(".detail-section__header ~ details.weapon-workshop")!;
    const summary = workshop.querySelector<HTMLElement>(":scope > summary")!;
    expect(summary.textContent).toContain("普通 +0");
    expect(workshop.open).toBe(false);
    summary.click();
    expect(workshop.open).toBe(true);
    const toolbar = workshop.querySelector(".stat-toolbar")!;
    const radios = [...toolbar.querySelectorAll<HTMLInputElement>(".weapon-affinity-selector label input[type=radio]")];
    const affinity = () => toolbar.querySelector<HTMLInputElement>(".weapon-affinity-selector input:checked")?.value;
    const upgrade = toolbar.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
    const shortcut = (label: string) => [...toolbar.querySelectorAll<HTMLButtonElement>(".weapon-upgrade-selector button")]
      .find(button => button.textContent === label)!;
    expect(radios.map(input => [input.value, input.closest("label")?.textContent?.trim()])).toEqual([
      ["standard", "普通"], ["heavy", "厚重"], ["fire", "火焰"],
    ]);
    expect(affinity()).toBe("standard");
    expect(upgrade.getAttribute("aria-label")).toBe("强化等级");
    expect(upgrade.value).toBe("0");
    expect(shortcut("−").disabled).toBe(true);

    radios[1]!.closest("label")!.click();
    await vi.waitFor(() => expect(container.textContent).toContain("130"));
    expect(affinity()).toBe("heavy");
    expect(toolbar.querySelectorAll(".weapon-affinity-selector input:checked")).toHaveLength(1);
    const afterSelection = entryDetail.mock.calls.length;
    radios[1]!.click();
    expect(entryDetail).toHaveBeenCalledTimes(afterSelection);

    for (const [action, level, power] of [
      ["+", "10", "180"], ["+", "25", "255"], ["−", "10", "180"], ["归零", "0", "130"], ["满级", "25", "255"],
    ] as const) {
      const calls = entryDetail.mock.calls.length;
      shortcut(action).click();
      expect(upgrade.value).toBe(level);
      expect(entryDetail).toHaveBeenCalledTimes(calls + 1);
      expect(entryDetail.mock.calls.at(-1)?.[1].get("upgrade_level")).toBe(level);
      await vi.waitFor(() => expect(window.location.hash).toContain("upgrade=" + level));
      expect(section.textContent).toContain(power);
      expect(affinity()).toBe("heavy");
    }
    expect(shortcut("+").disabled).toBe(true);
    summary.click();
    expect(workshop.open).toBe(false);
    expect(summary.textContent).toContain("厚重 +25");
    summary.click();
    expect(affinity()).toBe("heavy");
    expect(upgrade.value).toBe("25");

    expect(navigate).not.toHaveBeenCalled();
    expect(entryDetail.mock.calls.at(-1)?.[1]?.toString()).toContain("include=weapon");
    expect(window.location.hash).toContain("affinity=heavy");
    expect(window.location.hash).toContain("upgrade=25");
    dispose();
  });

  it("1.4: supports cross-dataset weapon comparison with semantic diff polarity and non-weapon same-type comparisons", async () => {
    const detailsByKey: Record<string, EntryDetailResponse> = {
      "eldenring::er:weapon:9000000": weaponDetail(),
      "convergence::er:weapon:9000000": weaponDetail({
        sections: [
          makeSection("weapon", {
            equipment_type: "weapon",
            detail_kind: "weapon",
            available_affinities: ["standard"],
            available_upgrade_levels: [0],
            stats: [
              {
                projection_version: "p10-equipment-v1",
                game_version: "conv",
                source_refs: [{ source_id: "fixture-mod", revision: "r2", game_version: "conv" }],
                context: "shared",
                affinity: "standard",
                upgrade_level: 0,
                weight: 4.5, // lighter -> better (green)
                attack_power: { physical: 135 }, // higher -> better (green)
                scaling_coefficients: { strength: 0.35, dexterity: 0.65 },
                requirements: { strength: 14, dexterity: 15 }, // higher req -> worse (red)
                guard_absorption: { physical: 50 },
                guard_boost: 32,
              },
            ],
          }),
        ],
      }),
      "eldenring::er:spell:comet": weaponDetail({
        entry: makeEntry({
          entity_id: "er:spell:comet",
          entity_type: "sorcery",
          detail_kind: "sorcery",
          subcategory: "sorcery",
          name_zh: "彗星",
          name_en: "Comet",
          description: "发射巨大辉石彗星。",
        }),
        sections: [
          makeSection("spell", { stats: [{ fp_cost: 24, stamina_cost: 18, requirements: { intelligence: 52 } }] }),
        ],
      }),
      "eldenring::er:spell:shard": weaponDetail({
        entry: makeEntry({
          entity_id: "er:spell:shard",
          entity_type: "sorcery",
          detail_kind: "sorcery",
          subcategory: "sorcery",
          name_zh: "辉石魔砾",
          name_en: "Glintstone Pebble",
          description: "发射辉石魔砾。",
        }),
        sections: [
          makeSection("spell", { stats: [{ fp_cost: 7, stamina_cost: 10, requirements: { intelligence: 10 } }] }),
        ],
      }),
    };

    const makeMockApi = (datasetId: string): ApiClient =>
      ({
        datasetId,
        forDataset: (nextDs: string) => makeMockApi(nextDs),
        entryDetail: vi.fn(async (id: string) => detailsByKey[`${datasetId}::${id}`]!),
        search: vi.fn(async () => ({
          groups: [
            {
              entity_type: "sorcery",
              results: [
                {
                  entity_id: "er:spell:shard",
                  article_entity_id: "er:spell:shard",
                  entity_type: "sorcery",
                  display_name: "辉石魔砾",
                  article_name: "辉石魔砾",
                },
              ],
            },
          ],
        })),
      }) as unknown as ApiClient;

    // Cross-dataset weapon comparison
    const host1 = document.createElement("div");
    document.body.append(host1);
    const dispose1 = mountComparison(host1, makeMockApi("eldenring"), {
      defaultDataset: "eldenring",
      slots: [
        { dataset: "eldenring", id: "er:weapon:9000000" },
        { dataset: "convergence", id: "er:weapon:9000000" },
      ],
      datasets: [
        { id: "eldenring", label: "游戏原版", available: true },
        { id: "convergence", label: "Convergence", available: true },
      ],
    });

    await vi.waitFor(() => expect(host1.querySelector(".comparison-notice")?.textContent).toContain("强化上限不同"));
    expect(host1.querySelector("table")?.dataset.delta).toBe("false");
    host1.querySelector<HTMLButtonElement>('[data-compare-control="base"]')!.click();
    await vi.waitFor(() => expect(host1.querySelector("table")?.dataset.delta).toBe("true"));
    const rows = [...host1.querySelectorAll("tbody tr")];
    const weightRow = rows.find((r) => r.textContent?.includes("重量"));
    const strReqRow = rows.find((r) => r.textContent?.includes("力气需求"));
    const physRow = rows.find((r) => r.textContent?.includes("物理基础攻击"));
    expect(weightRow?.querySelector(".diff-positive")?.textContent).toBe("-1");
    expect(strReqRow?.querySelector(".diff-negative")?.textContent).toBe("+3");
    expect(physRow?.querySelector(".diff-positive")?.textContent).toBe("+20");
    expect(host1.textContent).toContain("补正系数");
    expect(host1.textContent).toContain("防御减伤");
    dispose1();

    // Non-weapon (spell) comparison with inline search picker for the 2nd slot + Escape dismissal
    const host2 = document.createElement("div");
    document.body.append(host2);
    const dispose2 = mountComparison(host2, makeMockApi("eldenring"), {
      defaultDataset: "eldenring",
      slots: [{ dataset: "eldenring", id: "er:spell:comet" }, null],
      datasets: [{ id: "eldenring", label: "游戏原版", available: true }],
    });
    await vi.waitFor(() => expect(host2.textContent).toContain("彗星"));
    const rightInput = host2.querySelector<HTMLInputElement>('[data-compare-side="right"] .compare-picker__input')!;
    rightInput.value = "辉石";
    rightInput.dispatchEvent(new Event("input"));
    await vi.waitFor(() => expect(host2.querySelector(".compare-picker__option")?.textContent).toContain("辉石魔砾"));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(host2.querySelector<HTMLElement>('[data-compare-side="right"] .compare-picker__results')?.hidden).toBe(true);
    rightInput.dispatchEvent(new Event("focus"));
    expect(host2.querySelector<HTMLElement>('[data-compare-side="right"] .compare-picker__results')?.hidden).toBe(false);
    host2.querySelector<HTMLButtonElement>(".compare-picker__option")!.click();
    await vi.waitFor(() => expect(host2.textContent).toContain("法术消耗与需求"));
    expect(host2.textContent).toContain("专注消耗");
    dispose2();
  });

  it("1.5: eliminates ghost crafting TOC anchor, maps weapon type 33, fixes Convergence label, normalizes ?dataset=vanilla, hides standard mode, and adds 404 return button", async () => {
    // 1.5.3 Weapon type 33
    expect(weaponTypeLabel(33)).toBe("徒手");
    setLocale("en", false);
    expect(weaponTypeLabel(33)).toBe("Unarmed");
    setLocale("zh", false);

    // 1.5.4 Convergence Chinese dropdown label
    expect(datasetDisplayLabel("convergence", "Convergence")).toBe("法魂 Mod");

    // 1.5.6 Hide default mechanic "模式: standard"
    const mechNode = renderDetailSection(
      makeSection("mechanic", {
        mode: "standard",
        summary: "出血会在量表攒满时触发百分比伤害。",
        rules: ["出血按最大生命值结算"],
      }),
      makeEntry({ entity_id: "er:mechanic:bleed", entity_type: "mechanic", detail_kind: "mechanic", subcategory: "mechanic", name_zh: "出血" }),
    );
    expect(mechNode.textContent).toContain("出血会在量表攒满时触发百分比伤害");
    expect(mechNode.textContent).not.toContain("standard");

    // 1.5.1 Ghost TOC anchor "制作关系" must not appear when crafting returns 0 links
    const noCraftDetail = weaponDetail({
      links: { self: "/entries/er:weapon:9000000", legacy_entity: "/entities/er:weapon:9000000", crafting: "/entries/er:weapon:9000000/crafting" },
      sections: [
        ...weaponDetail().sections,
        makeSection("overview", { summary: "武士名刀。" }),
      ],
    });
    const craftApi = {
      datasetId: "eldenring",
      entryDetail: vi.fn().mockResolvedValue(noCraftDetail),
      crafting: vi.fn().mockResolvedValue({ schema_version: "crafting-v1", status: "found", links: [], total_links: 0 }),
    } as unknown as ApiClient;
    const detailContainer = document.createElement("main");
    document.body.append(detailContainer);
    const disposeDetail = mountEntryDetailPage(detailContainer, {
      api: craftApi,
      entityId: "er:weapon:9000000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/#/entry/er%3Aweapon%3A9000000",
    });
    await vi.waitFor(() => expect(detailContainer.querySelector(".detail-directory")).not.toBeNull());
    await vi.waitFor(() => expect(craftApi.crafting).toHaveBeenCalled());
    expect(detailContainer.querySelector(".detail-directory")?.textContent).not.toContain("制作关系");
    disposeDetail();

    // 1.5.7 404 detail page shows "返回检索" return button
    const notFoundApi = {
      datasetId: "eldenring",
      entryDetail: vi.fn().mockRejectedValue(new ApiClientError("not found", "http", 404, "not_found")),
    } as unknown as ApiClient;
    const nfContainer = document.createElement("main");
    document.body.append(nfContainer);
    const disposeNf = mountEntryDetailPage(nfContainer, {
      api: notFoundApi,
      entityId: "er:missing:999",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/#/entry/er%3Amissing%3A999",
    });
    await vi.waitFor(() => expect(nfContainer.textContent).toContain("没有找到这个词条"));
    expect(nfContainer.textContent).toContain("返回检索");
    disposeNf();

    // 1.5.5 ?dataset=vanilla alias normalizes to eldenring without 404
    window.history.replaceState(null, "", "/ui/?dataset=vanilla#/search");
    const appRoot = document.createElement("div");
    document.body.append(appRoot);
    const disposeApp = createApp(appRoot, { api: new ApiClient({ mode: "fixture" }) });
    await vi.waitFor(() => expect(appRoot.querySelector("[data-status=ready]")).not.toBeNull());
    expect(window.location.search).not.toContain("dataset=vanilla");
    disposeApp();
  });
});

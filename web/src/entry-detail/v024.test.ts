import { describe, expect, it, vi } from "vitest";

import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { mountEntryDetailPage } from "./page";

function baseDetail(overrides: Partial<EntryDetailResponse> = {}): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1",
    build_id: "p5-0123456789abcdef",
    profile: "local-full",
    status: "found",
    entry: {
      entity_id: "er:class:3007",
      entity_type: "class",
      subcategory: "class",
      detail_kind: "class",
      name_zh: "辉石魔法师",
      name_en: "Glint Sorcerer",
      aliases: [],
      is_dlc: null,
      description: "曾在雷亚卢卡利亚学院学习。",
      availability: "available",
    },
    sections: [],
    links: { self: "/v1/entries/er:class:3007", legacy_entity: "/v1/entities/er:class:3007" },
    ...overrides,
  };
}

describe("v0.2.4 starting class detail and dataset diff UI", () => {
  it("renders Convergence class guide sections collapsed by default without tier suffix and restores open state", async () => {
    sessionStorage.clear();
    const detail = baseDetail({
      sections: [
        {
          kind: "starting_class",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            dataset_id: "convergence",
            level: 10,
            stats: { vigor: 12, mind: 15, endurance: 10, strength: 8, dexterity: 10, intelligence: 18, faith: 7, arcane: 9 },
            primary_stats: ["intelligence"],
            summary: "专精：智力 - 魔力属性伤害",
            starting_equipment: [{ slot: "right_hand", slot_label: "右手武器", name: "辉石杖", entity_id: "er:weapon:33000000" }],
            starting_spells: [{ slot: "spell_1", slot_label: "初始法术", name: "辉石迅魔砾", entity_id: "er:goods:4001" }],
            starting_items: [],
            spell_runes: [
              { name: "闪光辉石卢恩", entity_id: "er:goods:9001", location_text: "湖傍结晶洞窟", location_entity_id: "er:place:10" },
              { name: "幽影辉石卢恩", entity_id: "er:goods:9005", location_text: "利亚指头遗迹", location_entity_id: "er:place:20" },
            ],
            armor_sets: [
              {
                title: null,
                items: [
                  {
                    name: "魔法剑士套装",
                    entity_id: null,
                    linked_entities: [
                      { name: "魔法剑士尖帽", entity_id: "er:protector:100" },
                      { name: "魔法剑士旅行服", entity_id: "er:protector:101" },
                    ],
                    location_text: "于罗杰尔处获取",
                    location_entity_id: null,
                  },
                ],
              },
            ],
            recommended_weapons: [
              { name: "名刀月隐", entity_id: "er:weapon:9060000", location_text: "学院结晶洞窟", location_entity_id: "er:place:30" },
              {
                name: "石像鬼大剑/戟",
                entity_id: null,
                linked_entities: [
                  { name: "石像鬼大剑", entity_id: "er:weapon:3190000" },
                  { name: "石像鬼戟", entity_id: "er:weapon:18150000" },
                ],
                location_text: "永恒之城",
                location_entity_id: null,
              },
            ],
            guide_note_ids: ["er:goods:8807", "er:goods:8877"],
          },
        },
      ],
    });
    const api = { datasetId: "convergence", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:class:3007",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=convergence#/entry/er%3Aclass%3A3007",
    });

    await vi.waitFor(() => expect(container.querySelector(".starting-class-section")).not.toBeNull());
    expect(container.querySelector(".entry-badges")?.textContent).toContain("职业");
    expect(container.querySelector(".entry-heading .class-summary")?.textContent).toBe("专精：智力 - 魔力属性伤害");
    expect(container.querySelectorAll(".class-summary")).toHaveLength(1);
    expect(container.querySelector(".class-stat--primary")?.textContent).toContain("智力");
    expect(container.querySelectorAll(".class-gear-slot")[1]?.textContent).toBe("法术槽 1");

    const disclosures = [...container.querySelectorAll<HTMLDetailsElement>(".class-guide-disclosure")];
    expect(disclosures.length).toBe(3);
    expect(disclosures.every((item) => item.open === false)).toBe(true);
    expect(disclosures[0]!.querySelector("summary")?.textContent).toBe("法术卢恩路线");
    expect(disclosures[0]!.querySelector("summary")?.textContent).not.toContain("闪光 → 幽影");
    expect(disclosures[1]!.querySelector("summary")?.textContent).toBe("推荐防具套装");
    expect(disclosures[2]!.querySelector("summary")?.textContent).toBe("推荐武器清单");
    expect(disclosures.map(group => group.querySelectorAll(".class-guide-item").length)).toEqual([2, 1, 2]);
    expect([...disclosures[0]!.querySelectorAll(".class-guide-index")].map(item => item.textContent)).toEqual(["1.", "2."]);
    expect([...disclosures[0]!.querySelectorAll("a")].map(a => a.hash)).toEqual([
      "#/entry/er%3Agoods%3A9001", "#/entry/er%3Aplace%3A10", "#/entry/er%3Agoods%3A9005", "#/entry/er%3Aplace%3A20",
    ]);
    const sublinks = [...container.querySelectorAll<HTMLAnchorElement>(".class-guide-sublink")];
    expect(sublinks.map((a) => a.textContent)).toEqual(["魔法剑士尖帽", "魔法剑士旅行服", "石像鬼大剑", "石像鬼戟"]);

    // Open one guide and simulate return mount -> open state restored
    disclosures[0]!.open = true;
    disclosures[0]!.dispatchEvent(new Event("toggle"));
    dispose();

    const container2 = document.createElement("main");
    document.body.append(container2);
    const dispose2 = mountEntryDetailPage(container2, {
      api,
      entityId: "er:class:3007",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=convergence#/entry/er%3Aclass%3A3007",
    });
    await vi.waitFor(() => expect(container2.querySelector(".starting-class-section")).not.toBeNull());
    const restored = [...container2.querySelectorAll<HTMLDetailsElement>(".class-guide-disclosure")];
    expect(restored[0]!.open).toBe(true);
    expect(restored[1]!.open).toBe(false);
    dispose2();
  });

  it("keeps class progression usable when the browser blocks access to session storage", async () => {
    const detail = baseDetail({
      sections: [{
        kind: "starting_class", availability: "available", context: {}, source_refs: [],
        data: { dataset_id: "convergence", level: 9, spell_runes: [{ name: "闪光冰霜卢恩", entity_id: "er:goods:8381" }] },
      }],
    });
    const storage = vi.spyOn(window, "sessionStorage", "get").mockImplementation(() => {
      throw new DOMException("Storage disabled", "SecurityError");
    });
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api: { datasetId: "convergence", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient,
      entityId: "er:class:3007", query: new URLSearchParams(), navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=convergence#/entry/er%3Aclass%3A3007",
    });
    try {
      const group = await vi.waitFor(() => {
        const disclosure = container.querySelector<HTMLDetailsElement>(".class-guide-disclosure");
        expect(disclosure).not.toBeNull();
        return disclosure!;
      });
      group.querySelector("summary")!.click();
      group.dispatchEvent(new Event("toggle"));
      expect(group.open).toBe(true);
      expect(group.querySelector("a")?.hash).toBe("#/entry/er%3Agoods%3A8381");
      expect(storage.mock.calls.length).toBeGreaterThanOrEqual(2);
    } finally {
      dispose();
      storage.mockRestore();
      container.remove();
    }
  });

  it("renders bidirectional cross-dataset jump button and collapsible diff table", async () => {
    const detail = baseDetail({
      entry: {
        entity_id: "er:weapon:3180000",
        entity_type: "weapon",
        subcategory: "weapon",
        detail_kind: "weapon",
        name_zh: "大剑",
        name_en: "Claymore",
        aliases: [],
        is_dlc: null,
        description: "大剑说明。",
        availability: "available",
      },
      sections: [
        {
          kind: "dataset_diff",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            dataset_id: "convergence",
            paired_dataset_id: "eldenring",
            paired_entity_id: "er:weapon:3180000",
            paired_name_zh: "大剑",
            status: "modified",
            compared_dimensions: ["text", "params"],
            diff_items: [
              { field: "attackBasePhysics", label: "基础物理攻击", vanilla_value: 138, mod_value: 159, delta: "+21", unit: null, category: "attack" },
            ],
            coverage_note: "已对照原版文本与基础参数。",
          },
        },
      ],
    });
    const api = { datasetId: "convergence", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:3180000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=convergence#/entry/er%3Aweapon%3A3180000",
    });

    await vi.waitFor(() => expect(container.querySelector(".dataset-jump-link")).not.toBeNull());
    const jump = container.querySelector<HTMLAnchorElement>(".dataset-jump-link")!;
    expect(jump.textContent).toBe("查看本篇引用的原版词条 ↗");
    expect(jump.getAttribute("href")).toContain("#/entry/er%3Aweapon%3A3180000");
    expect(container.querySelector(".detail-tag--mod-diff")?.textContent).toBe("Mod 改动");
    const diffSection = container.querySelector<HTMLElement>("section[data-section-kind='dataset_diff']")!;
    expect(diffSection).not.toBeNull();
    expect(diffSection.querySelector("h2")?.textContent).toBe("与原版差异对照");
    expect(diffSection.querySelectorAll("tbody tr")).toHaveLength(1);
    expect(diffSection.textContent).toContain("+21");
    dispose();
  });
});

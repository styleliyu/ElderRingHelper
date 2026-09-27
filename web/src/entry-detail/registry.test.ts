import { describe, expect, it } from "vitest";

import type { DetailSection, EntryIdentity } from "../api/types";
import { renderDetailSection } from "./registry";

const entry = {
  entity_id: "er:npc:10",
  entity_type: "creature",
  subcategory: "creature",
  detail_kind: "creature",
  name_zh: "测试生物",
  aliases: [],
  is_dlc: false,
  availability: "available",
} satisfies EntryIdentity;

function section(data: Record<string, unknown>, kind = "drops"): DetailSection {
  return {
    kind,
    availability: "available",
    context: { context: "shared" },
    source_refs: [],
    data,
  };
}

describe("acquisition conditions", () => {
  it("shows multiple methods and their own conditions and versions safely", () => {
    const data = section({ records: [
      { acquisition_type: "quest_reward", location: "测试地点", prerequisites: ["先取得信物"],
        requirements: [{ summary_zh: "<img src=x onerror=alert(1)>" }], game_version: "1.17.1",
        source_refs: [{ source_id: "one", game_version: "1.17.1" }] },
      { acquisition_type: "merchant", prerequisites: ["完成支线"], requirements: ["支付卢恩"],
        source_refs: [{ source_id: "two", game_version: "1.16" }] },
    ] }, "acquisition");
    const node = renderDetailSection(data, entry);
    const cards = node.querySelectorAll(".acquisition-card");
    expect(cards).toHaveLength(2);
    expect(cards[0]?.textContent).toContain("先取得信物");
    expect(cards[0]?.textContent).toContain("1.17.1");
    expect(cards[0]?.textContent).not.toContain("1.16");
    expect(cards[1]?.textContent).toContain("支付卢恩");
    expect(cards[1]?.textContent).toContain("1.16");
    expect(node.querySelector("img")).toBeNull();
    expect(cards[0]?.textContent).toContain("<img src=x onerror=alert(1)>");
  });

  it("renders partial records and keeps unknown conditions distinct from verified absence", () => {
    const data = section({ records: [
      { acquisition_type: "pickup", prerequisites: [], requirements: null, is_repeatable: false },
    ] }, "acquisition");
    data.availability = "partial";
    const node = renderDetailSection(data, entry);
    expect(node.textContent).toContain("前置条件：尚未核验");
    expect(node.textContent).toContain("其他要求：尚未核验");
    expect(node.textContent).toContain("具体地点：尚未核验");
    expect(node.textContent).toContain("不可重复获得");
    expect(node.textContent).not.toMatch(/无法获得|无前置条件|每周目一次/u);
  });

  it("preserves zero and false in structured requirements", () => {
    const node = renderDetailSection(section({ records: [
      { acquisition_type: "merchant", prerequisites: [false], requirements: { quantity: 0 } },
    ] }, "acquisition"), entry);
    expect(node.textContent).toContain("false");
    expect(node.textContent).toContain('"quantity": 0');
    expect(node.querySelector("details")?.open).toBe(false);
  });
});

describe("drop relation detail section", () => {
  it("renders creature drops as navigable entity links without probability copy", () => {
    const node = renderDetailSection(section({
      direction: "creature_to_items",
      entities: [{
        entity_id: "er:weapon:20",
        entity_type: "weapon",
        name_zh: "测试武器",
        name_en: "Test Weapon",
      }],
    }), entry);

    expect(node.textContent).toContain("可能掉落以下物品");
    expect(node.textContent).toContain("测试武器");
    expect(node.textContent).not.toMatch(/掉落率|概率/u);
    expect(node.querySelector("a")?.getAttribute("href")).toContain("er%3Aweapon%3A20");
  });

  it("keeps player reference values collapsed and visibly qualified", () => {
    const node = renderDetailSection(section({
      records: [{
        entity_id: "er:skill:5430",
        name_zh: "孤月斩",
        name_en: "Solitary Moon Slash",
        description: "专用战技的官方说明。",
        classification: "dedicated",
        binding_kind: "built_in",
        is_primary: true,
        canonical_target: "er:weapon:3550000#skill-5430",
        linked_weapons: [],
        reference_values: [{
          reference_id: "ref:1",
          action_label: "重攻击追击",
          attack_display: "玩家表格原值",
          game_version: "1.16",
          source_credit: "用户提供图片",
          verification_status: "manually_transcribed",
        }],
      }],
    }, "skill"), entry);

    const details = node.querySelector("details");
    expect(details?.open).toBe(false);
    expect(details?.textContent).toContain("仅供对照，不参与检索或问答");
    expect(details?.textContent).toContain("1.16");
  });

  it("renders one default active slot separately from compatible candidates", () => {
    const defaultSkill = {
      entity_id: "er:skill:800",
      name_zh: "碎步",
      classification: "shared",
      binding_kind: "built_in",
      is_primary: true,
      slot_role: "default_active",
      is_default: true,
      is_replaceable: true,
      compatibility_category: "dagger",
      resolution_status: "resolved",
      canonical_target: "er:skill:800",
      linked_weapons: [],
      reference_values: [],
      source_refs: [],
    };
    const candidate = {
      ...defaultSkill,
      entity_id: "er:skill:100",
      name_zh: "狮子斩",
      binding_kind: "ash_compatible",
      is_primary: false,
      slot_role: "compatible_candidate",
      is_default: false,
      canonical_target: "er:skill:100",
    };
    const node = renderDetailSection(section({
      records: [defaultSkill],
      active_slot: {
        capacity: 1,
        state: "resolved",
        active_source: "default",
        default_skill: defaultSkill,
        active_skill: defaultSkill,
        is_replaceable: true,
        compatibility_category: "dagger",
        compatible_candidates: [candidate],
      },
    }, "skill"), entry);

    expect(node.textContent).not.toContain("当前生效槽位");
    expect(node.textContent).not.toContain("玩家存档");
    expect(node.textContent).toContain("默认生效");
    expect(node.textContent).toContain("兼容候选（1）");
    expect(node.textContent).toContain("候选不表示已经同时装备");
    expect(node.textContent).toContain("可替换候选");
  });
});


describe("equipment numeric projection", () => {
  it("separates armor defence, percentages, resistance and poise", () => {
    const node = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", game_version: "1.17.1", weight: 0,
      defense: { physical: 0 }, damage_negation: { physical: 12.5, magic: 0, holy: null },
      resistances: { poison: 0, scarlet_rot: 12 }, poise: 23,
    }] }, "armor"), entry);
    expect(node.textContent).toContain("版本 1.17.1");
    expect(node.textContent).toContain("防御力");
    expect(node.textContent).toContain("12.5%");
    expect(node.textContent).toContain("0%");
    expect(node.textContent).toContain("尚未核验");
    expect(node.textContent).toContain("强韧度23");
    expect(node.textContent).toContain("不适用武器强化与质变");
    expect(node.textContent).not.toContain("能力补正");
  });

  it("renders the selected weapon variant, intrinsic values and zero buildup", () => {
    const node = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", game_version: "1.17.1",
      upgrade_level: 25, affinity: "heavy", context: "shared",
      attack_power: { physical: 181.7, magic: 0 }, requirements: { strength: 5 },
      scaling_coefficients: { strength: 0.823451 }, guard_absorption: { physical: 35 },
      guard_boost: 20.8, status_buildup: { poison: 0, bleed: null },
    }] }, "weapon"), entry);
    expect(node.textContent).toContain("+25 · 厚重");
    expect(node.textContent).toContain("基础攻击力（不含属性加成）物理181");
    expect(node.textContent).toContain("能力补正系数力气0.823");
    expect(node.textContent).toContain("防御减伤率物理35%");
    expect(node.textContent).toContain("防御强度20");
    expect(node.textContent).toContain("中毒0 点");
    expect(node.textContent).toContain("出血尚未核验");
    expect(node.textContent).not.toContain("攻击力与减伤");
  });
});

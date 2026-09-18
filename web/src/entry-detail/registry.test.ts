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

    expect(node.textContent).toContain("当前生效槽位（最多 1 个）");
    expect(node.textContent).toContain("默认生效");
    expect(node.textContent).toContain("兼容候选（1）");
    expect(node.textContent).toContain("候选不表示已经同时装备");
    expect(node.textContent).toContain("可替换候选");
  });
});

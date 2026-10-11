import { describe, expect, it } from "vitest";

import type { DetailSection, EntryIdentity } from "../api/types";
import { renderDetailSection, renderQuestStage } from "./registry";
import type { QuestStageData } from "../api/types";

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

describe("entry enrichments", () => {
  it("does not show orphaned choices without their quest stage", () => {
    const root = renderDetailSection(section({ conversations: [], coverage_note: "内部采集状态", menu_options: [
      { label: "忘记就行了", effect: "之后加入蕾妲阵营。", evidence_status: "guide" },
      { label: "和穆尔交谈", effect: "具体分支影响尚未核对", evidence_status: "unknown" },
      { label: "和穆尔交谈", effect: "具体分支影响尚未核对", evidence_status: "unknown" },
    ] }, "dialogue_archive"), entry);
    expect(root.querySelectorAll(".dialogue-choice")).toHaveLength(0);
    expect(root.textContent).not.toContain("之后加入蕾妲阵营");
    expect(root.textContent).not.toContain("尚未核对");
    expect(root.textContent).not.toContain("内部采集状态");
    expect(root.querySelector("input")).toBeNull();
  });

  it("renders a local PNG map with its landmark marker and rejects other image sources", () => {
    const map = { data_uri: "data:image/png;base64,aGVsbG8=", alt: "地点地图", caption: "大地图地标" };
    const root = renderDetailSection(section({ map_image: map }, "geography"), entry);
    expect(root.querySelector("img")?.alt).toBe("地点地图");
    expect(root.querySelector(".location-map__pin")).not.toBeNull();
    for (const source of ["https://example.com/map.png", "data:image/svg+xml;base64,aGVsbG8=", "javascript:alert(1)"]) {
      const invalid = renderDetailSection(section({ map_image: { ...map, data_uri: source } }, "geography"), entry);
      expect(invalid.querySelector("img")).toBeNull();
    }
  });
  it("links regions and item locations without rendering injected HTML", () => {
    const root = renderDetailSection(section({ links: [
      { entity_id: "er:place:1", name: "盖利德", relation: "region" },
      { entity_id: "er:goods:1", name: "<img src=x>", relation: "item", note: "宝箱" },
    ], coverage_note: "部分收录" }, "geography"), entry);
    expect(root.textContent).toContain("所属地区");
    expect(root.querySelector("a")?.getAttribute("href")).toBe("#/entry/er%3Aplace%3A1");
    expect(root.querySelector("img")).toBeNull();
    expect(root.textContent).not.toContain("部分收录");
  });

  it("shows attributed biography and ignores unsafe source links", () => {
    const data = section({ paragraphs: ["人物介绍"], attribution: "有来源的整理" }, "biography");
    data.source_refs = [{ source_id: "wiki", url: "javascript:alert(1)" }];
    const root = renderDetailSection(data, entry);
    expect(root.textContent).toContain("人物介绍");
    expect(root.querySelector("a")).toBeNull();
  });

  it("keeps dialogue partners and choice effects inside a collapsed stage dialogue", () => {
    const stage = { stage_id: "stage:1", display_order: 1, title_zh: "开始", script_verification_status: "partial",
      conditions: [], state_changes: [], locations: [], rewards: [], transitions: [], field_evidence: [], mentions: [],
      dialogue_links: [{ dialogue_link_id: "r1", document_id: "d1", speaker_attribution: "manual_review",
        speaker: { entity_id: "er:npc:1", role: "character", name_zh: "菈妮" }, listener_label: "褪色者（玩家）",
        lines: [{ document_id: "d1", text: "你好。" }], choices: [{ label: "我想帮忙", response: [{ document_id: "d2", text: "<script>bad</script>" }], effect: "接受委托", evidence_status: "guide" }], field_evidence: [] }],
    } satisfies QuestStageData;
    const root = renderQuestStage(stage, entry, new Map([[stage.stage_id, stage]]));
    expect(root.textContent).toContain("对话对象：褪色者（玩家）");
    expect(root.textContent).toContain("后续影响：接受委托");
    expect(root.textContent).not.toContain("攻略记载");
    expect(root.querySelector<HTMLDetailsElement>(".dialogue-text")?.open).toBe(false);
    expect(root.querySelector("script")).toBeNull();
  });
});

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

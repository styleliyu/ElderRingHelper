import { describe, expect, it } from "vitest";

import type { DetailSection, EntryIdentity } from "../api/types";
import { hasDetailContent, renderDetailSection, renderQuestStage, renderSameNameConfigurations } from "./registry";
import type { QuestStageData } from "../api/types";
import { setLocale } from "../i18n";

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
  it("compares separate same-name configurations without merging values or inventing a form name", () => {
    const root = renderSameNameConfigurations([
      {entity_id:"er:weapon:1",name:"同名之刃",hint:{weapon_type:14,weight:0},stat:{attack_power:{physical:0},requirements:{strength:9}}},
      {entity_id:"er:weapon:2",name:"同名之刃",hint:{weapon_type:5,weight:3.5},stat:{attack_power:{physical:142},requirements:{strength:17},status_buildup:{madness:60}}},
    ],"er:weapon:1");
    const rows = [...root.querySelectorAll("li")];
    expect(rows[0]?.querySelector("a")?.textContent).toBe("同名之刃（当前）");
    expect(rows[0]?.textContent).toContain("双头剑");
    expect(rows[0]?.textContent).toContain("重量 0");
    expect(rows[0]?.textContent).toContain("物理 0");
    expect(rows[0]?.textContent).not.toContain("142");
    expect(rows[1]?.textContent).toContain("大剑");
    expect(rows[1]?.textContent).toContain("物理 142");
    expect(rows[1]?.textContent).toContain("发狂 60");
    expect(rows[1]?.querySelector("a")?.getAttribute("href")).toContain("er%3Aweapon%3A2");
    expect(root.textContent).toContain("同名装备配置");
    expect(root.textContent).not.toContain("同一装备的不同形态");
  });

  it("shows bound Mod map context without promoting unrelated internal coverage notes", () => {
    const mod = section({coverage_note:"传送分组：测试地区。入口待核验。",links:[],positions:[]},"geography");
    mod.source_refs=[{source_id:"convergence:BonfireWarpParam:1"}];
    expect(renderDetailSection(mod,entry).textContent).toContain("传送分组：测试地区");
    const original = section({coverage_note:"内部检查记录",links:[],positions:[]},"geography");
    expect(renderDetailSection(original,entry).textContent).not.toContain("内部检查记录");
  });

  it.each([[-1, "暂无数据"], [null, "暂无数据"], [0, "0 FP"], [3, "3 FP"]])("distinguishes summon FP cost %s from missing data", (cost, expected) => {
    const root = renderDetailSection(section({ equipment_type: "spirit_ash", stats: [{ fp_cost: cost, upgrade_level: 10 }] }, "equipment"), entry);
    expect(root.querySelector(".mechanic-card")?.textContent).toContain(`专注消耗${expected}`);
    expect(root.textContent).not.toContain("-1 FP");
  });

  it("shows player-readable Mod versions when they distinguish multiple stat cards", () => {
    const root = renderDetailSection(section({ stats: [{ game_version: "convergence-3.0.2.0/regulation-11711000",
      projection_version: "p10-equipment-v1", weight: 0, upgrade_level: 0, attack_power: { physical: 0 },
    }, { game_version: "convergence-3.0.1.0/regulation-11701000", weight: 10 }] }, "weapon"), entry);
    expect(root.querySelector(".mechanic-card")?.textContent).toContain("法魂 3.0.2.0");
    expect(root.querySelector(".mechanic-card")?.textContent).not.toContain("regulation-");
  });
  it("keeps equipment zeros, unknown values and units in grouped rows", () => {
    const root = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", weight: 10, upgrade_level: 0, affinity: "standard",
      attack_power: { physical: 142, fire: 0, holy: null }, requirements: { strength: 17, dexterity: 9 },
      scaling_coefficients: { strength: 0.44, dexterity: 0.36 }, guard_absorption: { physical: 68, fire: 36 },
      guard_boost: 44, status_buildup: { bleed: 0, frost: null },
    }] }, "weapon"), entry);
    const groups = [...root.querySelectorAll(".mechanic-group")];
    expect(groups.find(group => group.querySelector("h4")?.textContent?.startsWith("基础攻击力"))?.textContent).toContain("火0");
    expect(root.textContent).toContain("圣暂无数据");
    expect(root.textContent).toContain("物理68%");
    expect(root.textContent).toContain("出血0 点");
    expect(root.textContent).toContain("冻伤暂无数据");
    expect(root.textContent).toContain("力气0.44");
    expect(root.textContent).toContain("基础攻击力（不含属性加成）");
    const attack = groups.find(group => group.querySelector("h4")?.textContent?.startsWith("基础攻击力"))!;
    expect([...attack.querySelectorAll("dt")].map(node => node.textContent)).toEqual(["物理", "火", "圣"]);
  });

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

  it("keeps partial event locations and acquisition hints explicit in both languages", () => {
    const location = "Event reward associated with Trial Cave. Trigger conditions are unconfirmed.";
    const locationZh = "场景事件奖励与「试炼洞」有关，触发条件未确认。";
    const clue = section({ records: [{
      acquisition_type: "unknown", location, location_zh: locationZh,
      source_refs: [{ source_id: "local_original_game_geography", kind: "fact" }],
    }] }, "acquisition");
    clue.availability = "partial";
    const places = section({ links: [{
      entity_id: "er:place:1", relation: "location", name: "试炼洞", name_en: "Trial Cave",
      note: "场景事件奖励，触发条件未确认。",
    }] }, "geography");
    try {
      setLocale("zh", false);
      expect(renderDetailSection(clue, entry).querySelector(".acquisition-card")?.textContent).toContain(locationZh);
      expect(renderDetailSection(places, entry).textContent).toContain("场景事件奖励，触发条件未确认。");
      setLocale("en", false);
      const card = renderDetailSection(clue, entry).querySelector(".acquisition-card");
      expect(card?.textContent).toContain("Acquisition Clue");
      expect(card?.textContent).toContain(location);
      const root = renderDetailSection(places, entry);
      expect(root.querySelector(".geography-group a")?.textContent).toBe("Trial Cave");
      expect(root.querySelector(".geography-group small")?.textContent).toBe("Event reward. Trigger conditions are unconfirmed.");
      expect(root.textContent).not.toContain("触发条件");
    } finally { setLocale("zh", false); }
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
    expect(hasDetailContent(data, entry)).toBe(false);
    expect(node.textContent).not.toMatch(/前置条件：尚未核验|其他要求：尚未核验|具体地点：尚未核验/u);
    expect(node.textContent).not.toMatch(/无法获得|无前置条件|每周目一次/u);
  });

  it("shows a zero price without exposing unlabeled raw conditions", () => {
    const node = renderDetailSection(section({ records: [
      { acquisition_type: "merchant", prerequisites: [false], requirements: { currency: "runes", quantity: 0 } },
    ] }, "acquisition"), entry);
    expect(node.textContent).toContain("0 卢恩");
    expect(node.textContent).not.toMatch(/false|quantity/u);
  });

  it("shows a shared class-guide instruction once and keeps different methods", () => {
    const guide = (doc: string, summary: string) => ({
      acquisition_type: "chest", prerequisites: [{ mapping_status: "in_game_guide", document_id: doc, summary_zh: summary }],
    });
    const node = renderDetailSection(section({ records: [
      guide("scout", "摩恩城尖塔宝箱"), guide("wanderer", "摩恩城尖塔宝箱"), guide("knight", "高塔底层宝箱"),
      { acquisition_type: "unknown", prerequisites: [{ summary_zh: "地图中配置了物品拾取记录；具体位置、宝箱类型、开放条件与路线尚未核验。" }],
        requirements: [{ summary_zh: "该掉落槽位配置数量 1；实际概率、条件和连续掉落行尚未核验。" }] },
    ] }, "acquisition"), entry);
    expect([...node.querySelectorAll(".acquisition-card")].map(card => card.textContent)).toEqual([
      expect.stringContaining("摩恩城尖塔宝箱"), expect.stringContaining("高塔底层宝箱"),
    ]);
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
    expect(details?.querySelector("summary")?.textContent).toBe("参考战斗数值（玩家整理）");
    expect(details?.textContent).toContain("用户提供图片");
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
    expect(node.querySelector(".skill-slot")?.textContent).toContain("碎步");
    expect(node.querySelector(".skill-slot")?.textContent).not.toContain("狮子斩");
    expect(node.querySelector(".skill-candidates")?.textContent).toContain("狮子斩");
    expect(node.querySelector(".skill-candidates")?.textContent).not.toContain("碎步");
    expect(node.textContent).toContain("可替换候选");
  });
});


describe("equipment numeric projection", () => {
  it("skips empty and inapplicable stat groups without erasing a verified zero", () => {
    const root = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", not_applicable_fields: ["status_buildup.bleed", "guard_boost"],
      requirements: { strength: 0 }, scaling_coefficients: {}, attack_power: { unknown_field: 0 },
      status_buildup: { bleed: null },
    }] }, "weapon"), entry);
    expect(root.querySelectorAll(".mechanic-group")).toHaveLength(1);
    expect(root.querySelector(".detail-stat--zero dd")?.textContent).toBe("0");
    expect(root.textContent).not.toMatch(/异常累积|防御强度|unknown_field/);
  });

  it("hides an empty default skill while retaining real replacements and the standalone skill", () => {
    const empty = { entity_id: "er:skill:0", canonical_target: "er:skill:0", name_zh: "无战技", name_en: "No Skill", linked_weapons: [], reference_values: [], source_refs: [] };
    const real = { ...empty, entity_id: "er:skill:100", canonical_target: "er:skill:100", name_zh: "格挡", name_en: "Parry" };
    const weapon = { ...entry, entity_type: "shield", detail_kind: "shield" };
    const data = section({ active_slot: { active_skill: empty, state: "resolved", is_replaceable: true, compatible_candidates: [empty, real] } }, "skill");
    expect(hasDetailContent(data, weapon)).toBe(true);
    const node = renderDetailSection(data, weapon);
    expect(node.textContent).toContain("格挡");
    expect(node.textContent).toContain("兼容候选（1）");
    expect(node.textContent).not.toMatch(/无战技|No Skill|默认生效/u);
    expect(hasDetailContent(section({ active_slot: { active_skill: empty, compatible_candidates: [] } }, "skill"), weapon)).toBe(false);
    expect(renderDetailSection(section({ records: [empty] }, "skill"), entry).textContent).toContain("无战技");
  });
  it("separates armor defence, percentages, resistance and poise", () => {
    const allZeroNode = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", game_version: "1.17.1", weight: 0,
      defense: { physical: 0 }, damage_negation: { physical: 12.5, magic: 0, holy: null },
      resistances: { poison: 0, scarlet_rot: 12 }, poise: 23,
    }] }, "armor"), entry);
    expect(allZeroNode.textContent).not.toContain("版本 1.17.1");
    expect(allZeroNode.textContent).not.toContain("防御力");
    expect(allZeroNode.textContent).toContain("12.5%");
    expect(allZeroNode.textContent).toContain("0%");
    expect(allZeroNode.textContent).toContain("圣暂无数据");
    expect(allZeroNode.textContent).toContain("强韧度23");
    expect(allZeroNode.textContent).not.toContain("不适用武器强化与质变");
    expect(allZeroNode.textContent).not.toContain("能力补正");

    const nonZeroNode = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", game_version: "1.17.1", weight: 10,
      defense: { physical: 18, magic: 0 }, damage_negation: { physical: 12.5 },
      resistances: { poison: 10 }, poise: 23,
    }] }, "armor"), entry);
    expect(nonZeroNode.textContent).toContain("防御力");
    expect(nonZeroNode.textContent).toContain("18");
  });

  it("preserves recorded fractional shield guard boost and values above 100", () => {
    const node = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", context: "shared", affinity: "standard", upgrade_level: 25,
      guard_boost: 60.720000000000006, guard_absorption: { holy: 101.2 },
    }] }, "weapon"), { ...entry, entity_type: "shield", detail_kind: "shield" });
    expect(node.textContent).toContain("盾牌数值");
    expect(node.textContent).toContain("防御强度60.72");
    expect(node.textContent).not.toContain("60.720");
    expect(node.textContent).toContain("圣101.2%");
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
    expect(node.textContent).toContain("出血暂无数据");
    expect(node.textContent).not.toContain("攻击力与减伤");
  });
});

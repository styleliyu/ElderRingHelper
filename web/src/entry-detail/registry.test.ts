import { describe, expect, it } from "vitest";

import type { DetailSection, EntryIdentity, EvidenceItem, QuestlineData, QuestStageData, SkillData, SkillRecord } from "../api/types";
import { hasDetailContent, renderDetailSection, renderQuestStage, renderSameNameConfigurations } from "./registry";
import { activateQuestStage } from "./quest-navigation";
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
  it("keeps near-integer products aligned in the article and namesake list without rounding up real fractions", () => {
    const attack_power = { physical: 100 * 1.13, magic: 112.999999999, fire: 112.9 };
    const view = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", attack_power, guard_boost: 50 * 1.14,
    }] }, "weapon"), entry);
    expect(view.textContent).toContain("物理113魔力112火112");
    expect(view.textContent).toContain("防御强度57");
    const names = renderSameNameConfigurations([{
      entity_id: "er:weapon:1", name: "Test", hint: { weapon_type: 5 }, stat: { attack_power },
    }], "er:weapon:1");
    expect(names.textContent).toContain("物理 113 / 魔力 112 / 火 112");
  });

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
    expect(root.querySelector("summary")?.textContent).toBe("同名装备配置");
    expect(rows).toHaveLength(2);
    expect(root.querySelector('[aria-current="page"]')).toBe(rows[0]!.querySelector("a"));
    expect(root.textContent).not.toContain("同一装备的不同形态");
  });

  it("keeps English progression, the starting level and the selected namesake without totals", () => {
    setLocale("en", false);
    try {
      const gear = { name_en: "Blade +7", entity_id: "er:weapon:10" };
      const view = renderDetailSection(section({
        level: 10, spell_runes: [{ name_en: "Rune" }],
        armor_sets: [{ items: [{ name_en: "Guard" }] }], recommended_weapons: [gear],
      }, "starting_class"), entry);
      expect([...view.querySelectorAll(".class-guide-disclosure summary")].map(s => s.textContent)).toEqual([
        "Spell Rune Progression", "Recommended Armor Sets", "Recommended Weapons",
      ]);
      expect(view.querySelector(".class-stat-grid dd")?.textContent).toBe("10");
      expect(view.querySelector(".class-guide-name a")?.textContent).toBe("Blade +7");
      const peers = renderSameNameConfigurations([{
        ...gear, name: gear.name_en, hint: { weapon_type: 5, weight: 0 },
      }], gear.entity_id);
      expect(peers.querySelector("summary")?.textContent).toBe("Same-Name Configurations");
      expect(peers.querySelector('[aria-current="page"]')?.textContent).toBe("Blade +7 (Current)");
      expect(peers.textContent).toContain("Weight 0");
    } finally { setLocale("zh", false); }
  });

  it.each(["relationship_summary", "crafting"])("leaves %s totals out of the directory but keeps availability states", kind => {
    const data = section(kind === "crafting" ? { records: [{ recipe_id: "123" }] } : { relation_count: 8 }, kind);
    expect(hasDetailContent(data, entry)).toBe(false);
    expect(hasDetailContent({ ...data, availability: "partial" }, entry)).toBe(false);
    const unavailable = { ...data, availability: "restricted_by_profile" as const };
    expect(hasDetailContent(unavailable, entry)).toBe(true);
    expect(renderDetailSection(unavailable, entry).querySelector(".detail-availability")?.textContent).toContain("当前资料范围未开放");
  });

  it.each(["zh", "en"] as const)("removes only evidence totals and preserves source IDs, upgrade level and full dialogue (%s)", locale => {
    setLocale(locale, false);
    try {
      const source = "游戏内简体中文对话 · 角色台词";
      const items: EvidenceItem[] = [
        { evidence_id: "dialogue", evidence_type: "chunk", evidence_kind: "对话片段", text: "One.\nTwo.\nThree.",
          context_excerpt: "One.", source_summary: source + " · 3 条连续记录", source_refs: [] },
        { evidence_id: "stats", evidence_type: "stat", upgrade_level: 12, source_summary: "Stats · 4 条记录", source_refs: [] },
        { evidence_id: "full", evidence_type: "chunk", source_summary: "Notes · 5 records", source_refs: [] },
        { evidence_id: "id", evidence_type: "chunk", source_summary: "Notes · 记录 123", source_refs: [] },
        { evidence_id: "bare", evidence_type: "chunk", source_summary: "6 consecutive records", text: "Keep this text.", source_refs: [] },
      ];
      const root = renderDetailSection(section({ items }, "evidence"), entry);
      const meta = (id: string) => [...root.querySelectorAll(`[data-evidence-id="${id}"] .detail-tag`)].map(tag => tag.textContent);
      expect(meta("dialogue")).toEqual(locale === "zh" ? [source, "完整对话"] : ["In-Game Chinese Dialogue · Character Lines", "Full Dialogue"]);
      expect(root.querySelector(".detail-evidence__dialogue")?.textContent).toBe("One.\nTwo.\nThree.");
      expect(meta("stats")).toEqual(["Stats", locale === "zh" ? "强化 +12" : "Upgrade +12"]);
      expect(meta("full")).toEqual(["Notes"]);
      expect(meta("id")).toEqual([locale === "zh" ? "Notes · 记录 123" : "Notes · Record 123"]);
      expect(root.querySelector('[data-evidence-id="bare"] .detail-evidence__meta')).toBeNull();
      expect(root.querySelector('[data-evidence-id="bare"] p')?.textContent).toBe("Keep this text.");
    } finally { setLocale("zh", false); }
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
  it("keeps playable versions and omits build dates in equipment comparisons", () => {
    const stats = ["1.17.1", "tht-1.17.1-2026.09.28/regulation-11711000", "2026.12.26",
      "convergence-2026.12.26", "tht-2026.12.26"].map(game_version => ({ game_version, weight: 3 }));
    const root = renderDetailSection(section({ stats }, "weapon"), entry);
    expect(root.textContent).toContain("重回巅峰 1.17.1");
    expect(root.textContent).not.toMatch(/2026|regulation-/);
  });
  it("keeps equipment zeros, unknown values and units in grouped rows", () => {
    const root = renderDetailSection(section({ stats: [{
      projection_version: "p10-equipment-v1", weight: 10, upgrade_level: 0, affinity: "standard",
      attack_power: { physical: 142, fire: 0, holy: null }, requirements: { strength: 17, dexterity: 9 },
      scaling_coefficients: { strength: 0.44, dexterity: 0.36 }, guard_absorption: { physical: 68, fire: 36 },
      guard_boost: 44, status_buildup: { bleed: 0, frost: null },
    }] }, "weapon"), entry);
    const groups = [...root.querySelectorAll(".mechanic-group")];
    expect(groups.find(group => group.querySelector("h4")?.textContent?.startsWith("攻击力"))?.textContent).toContain("火0");
    expect(root.textContent).toContain("圣暂无数据");
    expect(root.textContent).toContain("物理68%");
    expect(root.textContent).toContain("出血0 点");
    expect(root.textContent).toContain("冻伤暂无数据");
    expect(root.textContent).toContain("力气0.44");
    expect(root.textContent).toContain("攻击力（不含属性补正）");
    const attack = groups.find(group => group.querySelector("h4")?.textContent?.startsWith("攻击力"))!;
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
    expect([...root.querySelectorAll("summary")].map(el => el.textContent)).toEqual(["所属地区", "这里的物品"]);
    expect(root.querySelector("a")?.getAttribute("href")).toBe("#/entry/er%3Aplace%3A1");
    expect(root.querySelector("img")).toBeNull();
    expect(root.textContent).not.toContain("部分收录");
  });

  it("deduplicates related locations by target, visible label and note without numbering the heading", () => {
    const link = { entity_id: "er:place:40020", relation: "location", name: "驱暗地下墓地" };
    const links = [
      { ...link, note: "场景宝物；具体触发条件见获取方式" },
      { ...link, note: "宝箱；具体触发条件见获取方式" },
    ];
    const render = (items: unknown[]) => renderDetailSection(section({ links: items }, "geography"), entry);
    try {
      setLocale("en", false);
      const group = render([links[0], links[0]]).querySelector("details")!;
      expect(group.open).toBe(true);
      expect(group.querySelector("summary")?.textContent).toBe("Related Locations");
      expect(group.querySelectorAll("a")).toHaveLength(1);
      expect(group.querySelector("small")?.textContent).toBe("Field treasure");
      expect(group.querySelector("a")?.getAttribute("href")).toBe("#/entry/er%3Aplace%3A40020");
      const view = render([...links, { ...link, note: "宝箱" }, { ...link, entity_id: "er:place:2" },
        { ...link, name_en: "Other room" }, { ...link, entity_id: "" },
        ...links.map(row => ({ ...row, relation: "item" }))]);
      const places = view.querySelector('[data-relation="location"]')!;
      expect(places.querySelector("summary")?.textContent).toBe("Related Locations");
      expect([...places.querySelectorAll("a")].map(a => a.textContent)).toEqual([
        link.name, link.name, link.name, "Other room",
      ]);
      expect([...places.querySelectorAll("small")].map(n => n.textContent)).toEqual(["Field treasure", "Chest"]);
      expect(view.querySelector('[data-relation="item"] summary')?.textContent).toBe("Items Found Here");
      expect(view.querySelectorAll('[data-relation="item"] a')).toHaveLength(2);
      expect(render([{ ...link, relation: "item", entity_id: "" }]).querySelector("details")).toBeNull();
    } finally { setLocale("zh", false); }
    const chinese = render([...links, links[0]]);
    expect(chinese.querySelector("summary")?.textContent).toBe("相关地点");
    expect(chinese.querySelectorAll("a")).toHaveLength(2);
    expect([...chinese.querySelectorAll("small")].map(n => n.textContent)).toEqual(["场景宝物", "宝箱"]);
    const uniform = render([links[0], { ...link, entity_id: "er:place:200", note: "场景宝物；触发条件参见获取方式" }]);
    expect(uniform.querySelectorAll("a")).toHaveLength(2);
    expect(uniform.querySelectorAll("small")).toHaveLength(1);
    expect(uniform.querySelector("details > small")?.textContent).toBe("场景宝物");
    expect(uniform.textContent).not.toContain("获取方式");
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

  it.each(["zh", "en"] as const)("keeps the real stage numbers and current step on one ordered timeline (%s)", locale => {
    setLocale(locale, false);
    try {
      const stages = [8, 3].map((order): QuestStageData => ({
        stage_id: "er:quest:test:stage:s" + order, display_order: order, title_zh: "阶段", title_en: "Stage",
        script_verification_status: "unverified", conditions: [], state_changes: [], locations: [], rewards: [],
        transitions: [], field_evidence: [], dialogue_links: [],
      }));
      const data = { quest_id: "er:quest:test", characters: [], stages, scope: "base_game", field_evidence: [] } satisfies QuestlineData;
      const node = renderDetailSection(section(data, "questline"), entry);
      expect(node.querySelectorAll("ol.questline-stages")).toHaveLength(1);
      expect(node.querySelector(".questline-directory, .quest-flow")).toBeNull();
      const list = node.querySelector("ol.questline-stages")!;
      expect(list.getAttribute("aria-label")).toBe(locale === "zh" ? "支线阶段顺序" : "Quest stage order");
      const steps = [...list.querySelectorAll<HTMLElement>(":scope > li.questline-stage")];
      expect(steps.map(step => step.querySelector(".quest-step__index")?.textContent)).toEqual(["3", "8"]);
      expect(steps.map(step => step.querySelector(".quest-step__title")?.textContent))
        .toEqual(locale === "zh" ? ["阶段", "阶段"] : ["Stage", "Stage"]);
      expect(list.querySelector("[aria-current=step]")).toBeNull();
      for (const step of steps) {
        activateQuestStage(step);
        expect([...list.querySelectorAll("[aria-current=step]")]).toEqual([step]);
        expect(list.querySelectorAll(".quest-step__body")).toHaveLength(2);
      }
    } finally { setLocale("zh", false); }
  });

  it("keeps dialogue partners and choice effects inside a collapsed stage dialogue", () => {
    const stage = { stage_id: "stage:1", display_order: 1, title_zh: "开始", script_verification_status: "partial",
      conditions: [], state_changes: [], locations: [], rewards: [], transitions: [], field_evidence: [], mentions: [],
      dialogue_links: [{ dialogue_link_id: "r1", document_id: "d1", speaker_attribution: "manual_review",
        speaker: { entity_id: "er:npc:1", role: "character", name_zh: "菈妮" }, listener_label: "褪色者（玩家）",
        lines: [{ document_id: "d1", text: "你好。" }], choices: [{ label: "我想帮忙", response: [{ document_id: "d2", text: "<script>bad</script>" }], effect: "接受委托", evidence_status: "guide" }], field_evidence: [] }],
    } satisfies QuestStageData;
    const root = renderQuestStage(stage, entry, new Map([[stage.stage_id, stage]]));
    const dialogue = root.querySelector("details.dialogue-text")!;
    expect(dialogue.querySelector("summary")?.textContent).toBe("对白");
    expect(dialogue.querySelector(".quest-dialogue > .muted")?.textContent).toBe("菈妮 → 褪色者（玩家）");
    expect(dialogue.querySelector("a")?.getAttribute("href")).toBe("#/entry/er%3Anpc%3A1");
    expect(dialogue.querySelector(".dialogue-choice h5")?.textContent).toBe("回复「我想帮忙」");
    expect(dialogue.querySelector(".dialogue-choice .muted")?.textContent).toBe("可能的影响 · 接受委托");
    expect(dialogue.textContent).toContain("<script>bad</script>");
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

  it.each([
    ["战技：裂风\n向前挥剑。", "向前挥剑。"],
    ["专用战技：裂风\r\n向前挥剑。", "向前挥剑。"],
    ["战技：风暴\n向前挥剑。", "战技：风暴\n向前挥剑。"],
    ["战技：裂风", "战技：裂风"],
  ])("only removes a duplicate skill heading with a body (%s)", (description, expected) => {
    const node = renderDetailSection(section({ records: [{
      entity_id: "er:skill:11", name_zh: "裂风", description,
      classification: "dedicated", binding_kind: "built_in", is_primary: true,
      canonical_target: "er:weapon:1#skill-11", linked_weapons: [], reference_values: [],
    }] }, "skill"), entry);
    expect(node.querySelector(".skill-card .detail-description")?.textContent).toBe(expected);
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

  it.each(["zh", "en"] as const)("keeps the compatible list behind one disclosure and preserves filtering and links (%s)", locale => {
    setLocale(locale, false);
    const candidates = Array.from({ length: 10 }, (_, n): SkillRecord => ({
      entity_id: "er:skill:" + n, canonical_target: "er:skill:" + n, name_zh: "战技" + n, name_en: "Skill " + n,
      classification: "shared", binding_kind: "ash_compatible", is_primary: false, slot_role: "compatible_candidate",
      is_default: false, is_replaceable: true, resolution_status: "resolved", source_refs: [],
      description_en: n === 9 ? "Cold wind" : "Fire", linked_weapons: [], reference_values: [],
    }));
    const root = renderDetailSection(section({
      active_slot: { capacity: 1, active_source: "default", is_replaceable: true, state: "resolved", compatible_candidates: candidates },
    } satisfies SkillData, "skill"), entry);
    document.body.append(root);
    try {
      const details = root.querySelector<HTMLDetailsElement>(".skill-candidates-disclosure")!;
      expect(root.querySelector(".skill-candidates-preview, .skill-preview-chip")).toBeNull();
      const filter = details.querySelector("input")!;
      const status = details.querySelector<HTMLElement>('[role="status"]')!;
      const visible = () => [...details.querySelectorAll<HTMLElement>(".skill-card:not([hidden])")].map(card => card.dataset.skillId);
      const search = (query: string) => {
        filter.value = query;
        filter.dispatchEvent(new Event("input"));
      };
      expect(details.open).toBe(false);
      expect(details.querySelector(".skill-candidates-summary__title")?.textContent).toBe(locale === "zh" ? "可替换战技" : "Compatible Ashes");
      details.querySelector("summary")!.click();
      expect(details.open).toBe(true);
      filter.focus();
      expect(details.querySelector(".skill-candidates-filter__count")).toBeNull();
      expect(status.hidden).toBe(true);
      search("  COLD  ");
      expect(visible()).toEqual(["er:skill:9"]);
      expect(details.textContent).not.toMatch(/(?:显示|Showing)\s*\d+\s*\//);
      search("nothing");
      expect(visible()).toEqual([]);
      expect(status.hidden).toBe(false);
      expect(status.textContent).toBe(locale === "zh" ? "没有匹配的兼容战技。" : "No compatible skills match this filter.");
      search("");
      expect(visible()).toEqual(candidates.map(item => item.entity_id));
      expect(status.hidden).toBe(true);
      search("战技9");
      expect(document.activeElement).toBe(filter);
      details.open = false;
      details.querySelector("summary")!.click();
      expect(filter.value).toBe("战技9");
      expect(visible()).toEqual(["er:skill:9"]);
      search("");
      expect(visible()).toEqual(candidates.map(item => item.entity_id));
      details.querySelector<HTMLAnchorElement>('[data-skill-id="er:skill:3"] h3 a')!.focus();
      expect(document.activeElement?.getAttribute("href")).toBe("#/entry/er%3Askill%3A3");
    } finally { root.remove(); setLocale("zh", false); }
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
    expect(node.textContent).toContain("自带战技");
    expect(node.querySelector(".skill-candidates-summary__title")?.textContent).toBe("可替换战技");
    expect(node.querySelectorAll(".skill-candidates .skill-card")).toHaveLength(1);
    expect(node.querySelector<HTMLDetailsElement>(".skill-candidates-disclosure")?.open).toBe(true);
    expect(node.querySelector(".skill-candidates input, .skill-candidates-preview")).toBeNull();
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
    expect(node.querySelector(".skill-candidates-summary__title")?.textContent).toBe("可替换战技");
    expect([...node.querySelectorAll(".skill-candidates h3 a")].map(a => a.getAttribute("href")))
      .toEqual(["#/entry/er%3Askill%3A100"]);
    expect(node.textContent).not.toMatch(/无战技|No Skill|自带战技/u);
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
    expect(node.textContent).toContain("攻击力（不含属性补正）物理181");
    expect(node.textContent).toContain("能力补正系数力气0.823");
    expect(node.textContent).toContain("防御减伤率物理35%");
    expect(node.textContent).toContain("防御强度20");
    expect(node.textContent).toContain("中毒0 点");
    expect(node.textContent).toContain("出血暂无数据");
    expect(node.textContent).not.toContain("攻击力与减伤");
  });
});

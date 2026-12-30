import { afterEach, describe, expect, it, vi } from "vitest";
import type { DetailSection } from "../api/types";
import { setLocale } from "../i18n";
import {
  acquisitionDetails, acquisitionLocationLabel, isActionableAcquisitionRecord, questAcquisitionCards,
  renderPublicAcquisitionSection, revealAcquisition, trackerRegion,
} from "./acquisition-view";

afterEach(() => setLocale("zh", false));

function acquisition(records: unknown[]): DetailSection {
  return { kind: "acquisition", availability: "available", context: { context: "shared" }, source_refs: [], data: { records } };
}

function render(records: unknown[], dataset = "eldenring") {
  return renderPublicAcquisitionSection(acquisition(records), dataset);
}

it.each(["zh", "en"] as const)("only labels verified dialogue rewards (%s)", locale => {
  setLocale(locale, false);
  const record = { acquisition_type: "quest_reward", region: "Caelid" };
  const label = locale === "zh" ? "对话奖励" : "Dialogue reward";
  const title = (row: object) => render([row]).querySelector(".acquisition-card strong")?.textContent;
  expect(title({ ...record, via_dialogue: true })).toBe(label);
  expect(title(record)).not.toBe(label);
  expect(title({ ...record, via_dialogue: "true" })).not.toBe(label);
  expect(title({ ...record, acquisition_type: "pickup", via_dialogue: true })).not.toBe(label);
});

it.each(["zh", "en"] as const)("only identifies an NPC drop from the verified acquisition (%s)", locale => {
  setLocale(locale, false);
  const row = { acquisition_type: "enemy_drop", region: "Limgrave", via_npc: true };
  const text = locale === "zh" ? "NPC 掉落" : "NPC drop";
  const title = (item: object) => render([item]).querySelector(".acquisition-card strong")?.textContent;
  expect(title(row)).toBe(text);
  expect(title({ ...row, via_npc: "true" })).not.toBe(text);
  expect(title({ ...row, acquisition_type: "pickup" })).not.toBe(text);
  expect(title({ ...row, via_npc: undefined })).toBe(locale === "zh" ? "敌人掉落" : "Enemy Drop");
});

describe("guide-derived quest regions", () => {
  const guide = {
    acquisition_id: "er:quest-acquisition:demo.s99.a1", acquisition_type: "quest_reward",
    region: "Lake District", region_zh: "湖区", earliest_stage: "er:quest:demo:stage:s99",
    source_entity_id: "er:npc:20", source_refs: [
      { source_id: "er_quest_tracker", kind: "fact" }, { source_id: "p9_full_mapping", kind: "fact" },
    ],
  };

  it.each(["zh", "en"] as const)("points to the exact step before showing a tracker region (%s)", locale => {
    setLocale(locale, false);
    const root = render([guide, ...Array.from({ length: 5 }, (_, i) => ({
      acquisition_type: "pickup", location: `Place ${i}`,
    }))]);
    const card = revealAcquisition(root, guide.acquisition_id)!;
    const zh = locale === "zh";
    const label = zh ? "支线获取线索" : "Quest clues";
    expect(card.matches(".acquisition-card--guide")).toBe(true);
    expect(card.querySelector("strong")?.textContent).toBe(label);
    expect(root.querySelector("option[value=quest_reward]")?.textContent).toContain(label);
    expect(card.querySelector(".acquisition-caveat")?.textContent)
      .toBe(zh ? "攻略关联地区 · 湖区" : "Guide region · Lake District");
    expect(card.querySelector("a")?.getAttribute("href"))
      .toBe("#/entry/er%3Anpc%3A20?anchor=quest-stage-er%3Aquest%3Ademo%3Astage%3As99");
    expect(card.querySelector("a")?.textContent).toContain(zh ? "查看步骤" : "quest step");
    expect(card.textContent).not.toMatch(/奖励|reward|99|具体位置待确认/i);
    expect(card.textContent).toContain("mhogeveen");
  });

  it.each(["zh", "en"] as const)("keeps the tracker step and caveat when a conflicting region is withheld (%s)", locale => {
    setLocale(locale, false);
    const root = render([{ ...guide, region: null, region_zh: null }]);
    const card = revealAcquisition(root, guide.acquisition_id)!;
    const zh = locale === "zh";
    expect(card.querySelector("strong")?.textContent).toBe(zh ? "支线获取线索" : "Quest clues");
    expect(card.matches(".acquisition-card--guide")).toBe(true);
    expect(card.querySelector(".acquisition-caveat")?.textContent)
      .toBe(zh ? "地点待核实" : "Location unconfirmed");
    expect(card.querySelector("a")?.getAttribute("href"))
      .toBe("#/entry/er%3Anpc%3A20?anchor=quest-stage-er%3Aquest%3Ademo%3Astage%3As99");
    expect(card.textContent).not.toMatch(/奖励|reward|99|攻略关联地区|Guide region/i);
    expect(card.textContent).toContain("mhogeveen");
  });

  it("does not downgrade a specific location, another dataset, or evidence outside the tracker mapping", () => {
    for (const [record, dataset] of [
      [{ ...guide, location: "North gate", location_zh: "北门" }, "eldenring"],
      [{ ...guide, acquisition_id: "p10-placement:sample" }, "eldenring"],
      [{ ...guide, source_refs: [guide.source_refs[0]] }, "eldenring"],
      [{ ...guide, source_refs: [guide.source_refs[0], { ...guide.source_refs[1], kind: "opinion" }] }, "eldenring"],
      [guide, "convergence"],
    ] as const) {
      const root = render([record], dataset);
      expect(root.textContent).not.toContain("攻略关联地区");
      expect(root.querySelector(".acquisition-card--guide")).toBeNull();
      expect(root.textContent).toContain("任务奖励");
      if ("location" in record) expect(root.textContent).toContain("湖区 · 北门");
    }
  });

  it("uses only matching catalog region names for Chinese-only tracker zones in English", () => {
    setLocale("en", false);
    const zone = (region: string) => trackerRegion({ ...guide, region, region_zh: null });
    expect(zone("湖之利耶尼亚")).toBe("Liurnia of the Lakes");
    expect(zone("逐渐崩毁的法姆·亚兹拉")).toBe("Crumbling Farum Azula");
    expect(zone("王城罗德尔")).toBe("Leyndell, Royal Capital");
    expect(zone("王城罗德尔外城的一处商铺")).toBe("王城罗德尔外城的一处商铺");
    expect(zone("支线奖励")).toBe("支线奖励");
  });

  it("identifies exact quest steps outside the filter without expanding or reordering the list", () => {
    const root = render([
      guide,
      ...Array.from({ length: 6 }, (_, i) => ({ acquisition_type: "pickup", location: `Gate ${i}` })),
      { ...guide, acquisition_id: "quest:2", earliest_stage: "er:quest:demo:stage:s3", location: "Pool" },
    ]);
    const filter = root.querySelector("select")!;
    filter.value = "pickup";
    filter.dispatchEvent(new Event("change"));
    const before = [...root.querySelectorAll(".acquisition-card")];
    const cards = questAcquisitionCards(root);
    expect(cards.map(card => card.dataset.acquisitionId)).toEqual([guide.acquisition_id, "quest:2"]);
    expect(filter.value).toBe("pickup");
    expect(root.querySelector(".acquisition-more-toggle")?.getAttribute("aria-expanded")).toBe("false");
    expect([...root.querySelectorAll(".acquisition-card")]).toEqual(before);
    for (const card of cards) {
      expect(card.matches(".acquisition-card--quest")).toBe(true);
      expect(card.querySelector(":scope > a.acquisition-stage")).toBeTruthy();
      expect(root.contains(card)).toBe(false);
    }
    const second = cards[1]!;
    acquisitionDetails(second).open = true;
    const target = revealAcquisition(root, "quest:2")!;
    expect(target).toBe(second);
    expect(target.querySelectorAll(":scope > details")).toHaveLength(1);
    expect(acquisitionDetails(target).open).toBe(true);
    expect(target.querySelector(".acquisition-stage")?.getAttribute("href")).toContain("s3");
  });
});

const source = { source_id: "local_regulation", game_version: "1.1", revision: "r1" };
const bare = {
  acquisition_id: "p10-shop:120:er:weapon:90", acquisition_type: "merchant",
  requirements: [{ currency: "runes", quantity: 500 }], prerequisites: [],
  source_refs: [source, { url: "https://shop.example/row" }],
};
const located = {
  ...bare, acquisition_id: "er-ap:62:120:er:weapon:90",
  region: "Test", region_zh: "测试区域", location: "Test :: Sample - from Nomadic Merchant",
  source_refs: [source, { source_id: "er_archipelago_locations", url: "https://place.example/item" }],
};

describe("location labels shared with the map", () => {
  const location = { ...located, location_zh: null };

  it("shares the article's fallback for an untranslated merchant and preserves hyphenated names", () => {
    expect(acquisitionLocationLabel(location)).toBe("流浪商人");
    const row = { ...location, location: "Test :: Gold-Tipped Blade - Variant - near Hill-Top Gate - West" };
    expect(acquisitionLocationLabel(row)).toBe("Hill-Top Gate - West 附近");
    expect(render([row]).querySelector(".acquisition-card > p")?.textContent)
      .toBe("测试区域 · " + acquisitionLocationLabel(row));
    setLocale("en", false);
    expect(acquisitionLocationLabel(row)).toBe("near Hill-Top Gate - West");
    expect(acquisitionLocationLabel(location)).toBe("from Nomadic Merchant");
  });

  it("prefers the selected language, strips only known regions and leaves ordinary multi-part names intact", () => {
    const row = {
      acquisition_id: null, region: "Test (1)", region_zh: "测试区域",
      location: "Test (1) :: Far-East - Shrine", location_zh: "测试区域 · 东门 - 祭坛",
    };
    expect(acquisitionLocationLabel(row)).toBe("东门 - 祭坛");
    setLocale("en", false);
    expect(acquisitionLocationLabel(row)).toBe("Far-East - Shrine");
    expect(acquisitionLocationLabel({ ...row, location: null })).toBe("东门 - 祭坛");
    expect(acquisitionLocationLabel({ ...row, acquisition_id: "mod:1", location: "Far-East - Shrine" }))
      .toBe("Far-East - Shrine");
  });

  it("returns an empty label when only a region, item name or map code is available", () => {
    for (const raw of [null, "Test", "Test :: Item-Name", "Test :: Item-Name - m60_01_23 (region unconfirmed)"]) {
      expect(acquisitionLocationLabel({ ...location, location: raw })).toBe("");
    }
    expect(acquisitionLocationLabel({ ...location, location: null, region: null, region_zh: null })).toBe("");
  });
});

describe("shop rows and route identity", () => {
  it("joins only the same table row and member, retaining both IDs, the price once and both references", () => {
    const records = [bare, located];
    const snapshot = structuredClone(records);
    const root = render(records);
    const card = root.querySelector<HTMLElement>(".acquisition-card")!;
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(1);
    expect(card.dataset.acquisitionId).toBe(located.acquisition_id);
    expect(JSON.parse(card.dataset.acquisitionIds!)).toEqual([located.acquisition_id, bare.acquisition_id]);
    expect(card.textContent?.match(/500 卢恩/g)).toHaveLength(1);
    expect(card.textContent).toContain("测试区域 · 流浪商人");
    expect(card.textContent).not.toMatch(/::|er-ap|Sample|local_regulation/);
    expect([...card.querySelectorAll("a")].map(a => a.hostname)).toEqual(["place.example", "shop.example"]);
    expect(card.querySelector(".acquisition-details > .acquisition-references")?.textContent).toContain("ER Archipelago");
    expect(card.querySelectorAll("details")).toHaveLength(1);
    const details = acquisitionDetails(card);
    expect(details.open).toBe(false);
    expect(details.querySelector("summary")?.textContent).toBe("线索详情");
    expect(details.querySelector(".acquisition-original p")?.textContent).toContain("from Nomadic Merchant");
    expect(card.querySelector(":scope > p + .acquisition-price + details")).toBe(details);
    expect(revealAcquisition(root, bare.acquisition_id)).toBe(card);
    expect(revealAcquisition(root, located.acquisition_id)).toBe(card);
    expect(records).toEqual(snapshot);
  });

  it.each([
    { acquisition_id: "p10-shop:121:er:weapon:90" },
    { acquisition_id: "p10-shop:120:er:weapon:91" },
    { location: "Next village" },
    { prerequisites: [{ summary_en: "After the battle" }] },
    { requirements: [{ currency: "runes", quantity: 501 }] },
    { source_entity_id: "er:npc:12" },
    { is_repeatable: false },
    { source_refs: [{ ...source, game_version: "1.2" }] },
    { source_refs: [{ ...source, revision: "r2" }] },
  ])("keeps conflicting evidence separate (%o)", change => {
    expect(render([located, { ...bare, ...change }]).querySelectorAll(".acquisition-card")).toHaveLength(2);
  });

  it("does not guess a location for an ambiguous, unversioned or different dataset offer", () => {
    const other = { ...located, acquisition_id: "er-ap:63:120:er:weapon:90", location: "Next village" };
    expect(render([located, bare, other]).querySelectorAll(".acquisition-card")).toHaveLength(3);
    expect(render([{ ...located, source_refs: [] }, { ...bare, source_refs: [] }]).querySelectorAll(".acquisition-card")).toHaveLength(2);
    expect(render([bare, located], "convergence").querySelectorAll(".acquisition-card")).toHaveLength(2);
    expect(render([bare]).textContent).toContain("商人与出售地点待确认");
    expect(revealAcquisition(render([located, { ...located, region: "Elsewhere" }]), located.acquisition_id)).toBeNull();
  });
});

describe("unlocated shop menus", () => {
  const rows = [2, 12, 22, 32].map(n => ({
    acquisition_type: "merchant", acquisition_id: `er-ap:7770457:${900000 + n}:er:goods:7010`,
    unconfirmed_merchant: true, source_refs: [{ source_id: "local_regulation", revision: "r1", game_version: "1.2" }],
  }));

  it.each(["zh", "en"] as const)("retains every menu target under one notice after located offers (%s)", locale => {
    setLocale(locale, false);
    const root = render([...rows, located]);
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(2);
    expect(root.querySelector(".acquisition-card")).toBe(revealAcquisition(root, located.acquisition_id));
    const notice = revealAcquisition(root, rows[0]!.acquisition_id)!;
    expect(notice.querySelector("strong")?.textContent).toBe(locale === "zh" ? "待核商店菜单" : "Unverified shop menu");
    expect(notice.textContent).not.toMatch(/条待核记录|unverified records/);
    expect(notice.textContent).toContain(locale === "zh" ? "商人与出售地点待确认" : "Merchant and location unconfirmed");
    expect(notice.querySelector(".acquisition-price, .acquisition-location-links")).toBeNull();
    expect(JSON.parse(notice.dataset.acquisitionIds!)).toEqual(rows.map(row => row.acquisition_id));
    for (const row of rows) {
      expect(isActionableAcquisitionRecord(row)).toBe(false);
      expect(revealAcquisition(root, row.acquisition_id)).toBe(notice);
    }
  });

  it("does not merge distinct sources, members or game versions", () => {
    const row = rows[0]!;
    const root = render([row, { ...rows[1], game_version: "1.3" },
      { ...row, acquisition_id: "er-ap:7770459:900002:er:goods:7010" },
      { ...row, acquisition_id: "er-ap:7770457:900002:er:goods:7030" },
      { ...rows[2], source_refs: [{ ...row.source_refs[0], revision: "r2" }] }]);
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(5);
  });

  it("ignores unsupported rows and filters unverified menus separately from purchases", () => {
    const row = rows[0]!;
    expect(render([row], "convergence").querySelector(".acquisition-card")).toBeNull();
    expect(render([{ ...row, unconfirmed_merchant: "true" }, { ...row, source_refs: [] },
      { ...row, acquisition_id: "p10-shop:900002:er:goods:7010" }, { ...row, acquisition_type: "pickup" },
    ]).querySelector(".acquisition-card")).toBeNull();
    const root = render([...rows, located, ...Array(4).fill({ acquisition_type: "pickup", location: "Place" })]);
    expect(root.querySelector('option[value="merchant"]')?.textContent).toBe("商人购买");
    expect(root.querySelector('option[value="pending_menu"]')?.textContent).toBe("待核菜单");
    const filter = root.querySelector("select")!;
    expect(filter.textContent).not.toMatch(/[（）\d]/);
    filter.value = "merchant";
    filter.dispatchEvent(new Event("change"));
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(1);
    expect(root.textContent).not.toContain("待核商店菜单");
    expect(revealAcquisition(root, rows[3]!.acquisition_id)?.textContent).toContain("待核商店菜单");
    expect(filter.value).toBe("");
  });
});

describe("reading acquisition routes", () => {
  it("focuses the first newly visible route on expansion without taking focus during restoration", () => {
    const root = render(Array.from({ length: 7 }, (_, i) => ({
      acquisition_id: `pickup:${i}`, acquisition_type: "pickup", location: `Place ${i}`,
    })));
    const more = root.querySelector<HTMLButtonElement>(".acquisition-more-toggle")!;
    const before = document.createElement("button");
    document.body.append(before, root);
    try {
      before.focus();
      more.click();
      expect(document.activeElement).toBe(before);
      vi.stubGlobal("scrollY", 2000);
      vi.stubGlobal("scrollTo", vi.fn());
      more.getBoundingClientRect = () => new DOMRect(0, more.getAttribute("aria-expanded") === "true" ? 312 : -1240, 95, 44);
      more.focus();
      more.click();
      expect(document.activeElement).toBe(more);
      expect(more.getAttribute("aria-expanded")).toBe("false");
      expect(window.scrollTo).toHaveBeenCalledWith({ top: 448, behavior: "instant" });
      more.click();
      expect(document.activeElement).toBe(root.querySelector('[data-acquisition-id="pickup:5"]'));
      expect(document.activeElement?.getAttribute("tabindex")).toBe("-1");
    } finally {
      vi.unstubAllGlobals();
      before.remove();
      root.remove();
    }
  });

  it("keeps class guide instructions visible and groups their credit with the other sources", () => {
    const root = render([{
      acquisition_type: "unknown", prerequisites: [{ mapping_status: "in_game_guide", summary_zh: "打倒守门人" }],
      source_refs: [source],
    }], "convergence");
    expect(root.querySelector(".acquisition-card > .acquisition-conditions")?.textContent).toContain("打倒守门人");
    const details = root.querySelectorAll<HTMLDetailsElement>(".acquisition-card > details");
    expect(details).toHaveLength(1);
    expect(details[0]!.open).toBe(false);
    expect(details[0]!.textContent).toContain("法魂职业指南");
    expect(details[0]!.textContent).toContain("游戏参数");
  });

  it.each([
    ["风车村多明努拉", "风车村多明努拉"],
    ["河尾洞窟", "于河尾洞窟击败血怪之首后获得"],
  ])("shows a guide place once and preserves the full instruction for %s", (location, summary_zh) => {
    const root = render([{
      acquisition_type: "unknown", location, prerequisites: [{ mapping_status: "in_game_guide", summary_zh }],
    }], "convergence");
    expect(root.querySelector(".acquisition-card > .acquisition-conditions")?.textContent).toBe(summary_zh);
    expect(root.querySelectorAll(".acquisition-card > p")).toHaveLength(1);
    expect(root.querySelector(".acquisition-details")?.textContent).toContain("法魂职业指南");
  });

  it("keeps an independently recorded room if the instruction only gives an action", () => {
    const root = render([{
      acquisition_type: "unknown", location: "风车村多明努拉",
      prerequisites: [{ mapping_status: "in_game_guide", summary_zh: "击败使徒后获得" }],
    }], "convergence");
    expect([...root.querySelectorAll(".acquisition-card > p")].map(p => p.textContent)).toEqual(["风车村多明努拉", "击败使徒后获得"]);
  });

  it("keeps the Mod merchant guide separate from a price with no confirmed seller", () => {
    const root = render([{
      acquisition_type: "merchant", prerequisites: [{
        mapping_status: "in_game_guide", summary_zh: "击败首领后可在解指处购买",
      }],
    }, {
      acquisition_type: "merchant", requirements: [{ summary_zh: "4000 卢恩", summary_en: "4000 Runes" }],
    }], "convergence");
    const cards = root.querySelectorAll(".acquisition-card");
    expect(cards).toHaveLength(2);
    expect(cards[0]!.querySelector(":scope > p.acquisition-conditions")?.textContent).toBe("击败首领后可在解指处购买");
    expect(cards[0]!.textContent).not.toMatch(/待确认|前置条件|4000/u);
    expect(cards[1]!.querySelector(".acquisition-price")?.textContent).toContain("4000 卢恩");
    expect(cards[1]!.textContent).toContain("商人与出售地点待确认");
    expect(cards[1]!.textContent).not.toContain("解指");
    for (const cost of [
      { summary_zh: "0 卢恩", summary_en: "0 Runes" },
      { summary_zh: "4000 卢恩", summary_en: "5000 Runes" },
      { summary_zh: "4000 卢恩", summary_en: "4000 Runes", mapping_status: "unmapped" },
    ]) {
      const section = render([{ acquisition_type: "merchant", region: "Test", requirements: [cost] }], "convergence");
      expect(section.querySelector(".acquisition-price")).toBeNull();
    }
  });

  it("retains both table references inside the author's clue without repeating its heading", () => {
    const text = "完成挑战后获得。";
    const credit = "表8/表15（正文第35、40页）";
    const root = render([{
      acquisition_type: "author_guide", requirements: [{ summary_zh: `作者说明 · ${credit}  ${text}` }],
    }], "the-hollow-throne");
    expect(root.querySelector(".acquisition-card > .acquisition-conditions")?.textContent).toBe(text);
    expect(root.querySelector(".acquisition-details")?.textContent).toContain(credit);
    expect(root.textContent?.match(/作者说明/g)).toHaveLength(1);
    expect(root.textContent).not.toContain("取得说明");
  });

  it.each(["zh", "en"] as const)("links each ingredient by name, keeping the amount and exchange requirement (%s)", locale => {
    setLocale(locale, false);
    const root = render([{
      acquisition_type: "crafting", requirements: [{ entity_id: "er:goods:1", summary_zh: "果实 × 3", summary_en: "Fruit × 3" }],
    }, {
      acquisition_type: "remembrance_exchange", requirements: [{
        entity_id: "er:goods:2", summary_zh: "交换需要 祖灵之王的追忆 × 1", summary_en: "Requires Remembrance × 1",
      }],
    }]);
    const links = [...root.querySelectorAll<HTMLAnchorElement>(".acquisition-conditions a")];
    expect(links.map(link => link.textContent)).toEqual(locale === "zh" ? ["果实", "祖灵之王的追忆"] : ["Fruit", "Remembrance"]);
    expect(links.map(link => link.hash)).toEqual(["#/entry/er%3Agoods%3A1", "#/entry/er%3Agoods%3A2"]);
    expect(links.map(link => link.parentElement!.textContent)).toEqual(locale === "zh"
      ? ["果实 × 3", "交换需要 祖灵之王的追忆 × 1"] : ["Fruit × 3", "Requires Remembrance × 1"]);
  });

  it("lets an exact ID reveal a filtered, collapsed route without guessing a missing target", () => {
    const pickups = Array.from({ length: 7 }, (_, i) => ({
      acquisition_id: `pickup:${i}`, acquisition_type: "pickup", location: `Place ${i}`,
    }));
    const root = render([located, ...pickups, bare]);
    const filter = root.querySelector("select")!;
    const more = root.querySelector<HTMLButtonElement>(".acquisition-more-toggle")!;
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(5);
    expect(more.textContent).toBe("展开更多获取记录");
    filter.value = "merchant";
    filter.dispatchEvent(new Event("change"));
    expect(more.hidden).toBe(true);
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(1);
    expect(revealAcquisition(root, "pickup:99")).toBeNull();
    expect(filter.value).toBe("merchant");
    const target = revealAcquisition(root, "pickup:6");
    expect(filter.value).toBe("");
    expect(more.getAttribute("aria-expanded")).toBe("true");
    expect(target?.textContent).toContain("Place 6");
    expect(root.contains(target)).toBe(true);
    more.click();
    expect(root.contains(target)).toBe(false);
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(5);
  });

  it("hides machine coordinates and does not treat the item name as a location", () => {
    const items = ["Test :: Item - m60_01_23 (region unconfirmed)", "Test :: Item"].map((location, index) => ({
      ...located, acquisition_type: "pickup", acquisition_id: `er-ap:${index}:120:er:weapon:90`, location,
    }));
    expect(render(items).textContent).toContain("测试区域（区域待确认）");
    setLocale("en", false);
    const root = render(items);
    expect(root.textContent).toContain("Test (region unconfirmed)");
    expect(root.textContent).not.toMatch(/m60|::|Item/);
    expect(root.querySelectorAll(".acquisition-caveat")).toHaveLength(2);
  });

  it("shows known steps, preserves their links, and distinguishes unconfirmed conditions", () => {
    setLocale("en", false);
    const root = render([{
      acquisition_type: "pickup",
      prerequisites: [{ summary_en: "Find the key", entity_id: "er:goods:22" }, { summary_en: "Unlock the door" }],
      requirements: [{ mapping_status: "unmapped", summary_en: "EventFlag" }],
      source_refs: [{ url: "javascript:alert(1)" }, { url: "https://secret@hidden.example" }],
    }]);
    expect(root.querySelectorAll("ol.acquisition-conditions > li")).toHaveLength(2);
    expect(root.querySelector("li > a")?.getAttribute("href")).toContain("er%3Agoods%3A22");
    expect(root.textContent).toContain("Some conditions remain unconfirmed.");
    expect(root.textContent).not.toMatch(/unmapped|EventFlag/);
    expect(root.querySelector(".acquisition-references")).toBeNull();
    expect(root.querySelector(".acquisition-details")).toBeNull();
    expect(questAcquisitionCards(root)).toHaveLength(0);
  });

  it("retains the quest stage, both guide credits, and approved external references", () => {
    const root = render([{
      acquisition_type: "quest_reward", earliest_stage: "er:quest:fixture:stage:s2", source_entity_id: "er:npc:20",
      source_refs: [{ source_id: "er_quest_tracker" }, { source_id: "questpath_lang_en" }, { source_id: "questpath_lang_zh_cn" }],
    }, {
      acquisition_type: "author_guide", requirements: [{ summary_zh: "抵达桥头" }],
      source_refs: [{ url: "https://author.example/route" }],
    }]);
    expect(root.querySelector("a")?.getAttribute("href")).toContain("er%3Anpc%3A20?anchor=");
    expect(root.textContent).toContain("mhogeveen");
    expect(root.textContent?.match(/QuestPath contributors/g)).toHaveLength(1);
    expect(root.textContent).toContain("抵达桥头");
    expect(root.textContent).toContain("author.example");
  });

  it("aggregates only unqualified drops and does not borrow a restricted sibling's creatures", () => {
    const drop = { acquisition_type: "enemy_drop", location: "距赐福「测试」约 30 米", acquisition_id: "first" };
    const second = { ...drop, acquisition_id: "second", location: "距赐福「测试」约 50 米", source_refs: [{ url: "https://drops.example" }] };
    const qualified = { ...drop, acquisition_id: "third", prerequisites: [{ mapping_status: "unmapped" }] };
    const restricted: DetailSection = {
      ...acquisition([]), kind: "drops", availability: "restricted_by_profile",
      data: { direction: "item_to_creatures", entities: [{ entity_id: "er:npc:11", name_zh: "不可见敌人" }] },
    };
    const root = renderPublicAcquisitionSection(acquisition([drop, second, qualified, located]), "eldenring", [restricted]);
    const combined = root.querySelector(".acquisition-card--aggregated");
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(3);
    expect(root.querySelector(".acquisition-aggregate-summary")?.textContent).toBe("距离按直线估算。");
    expect(combined?.textContent).not.toContain("2 处");
    expect(root.textContent).not.toContain("不可见敌人");
    expect(combined?.textContent).toContain("30–50 米");
    expect(combined?.textContent).toContain("drops.example");
    expect(revealAcquisition(root, "second")).toBe(combined);
    expect(revealAcquisition(root, "third")).not.toBe(combined);
    const blocked = renderPublicAcquisitionSection({ ...acquisition([located]), availability: "restricted_by_profile" });
    expect(revealAcquisition(blocked, located.acquisition_id)).toBeNull();
    expect(blocked.querySelector(".acquisition-card")).toBeNull();
  });

  it("keeps a multi-site route addressable with distances instead of record totals", () => {
    const first = { acquisition_type: "enemy_drop", location: "距赐福「甲」约 11 米", acquisition_id: "route-1" };
    const both = { ...first, location: `${first.location}；距赐福「乙」约 12 米`, acquisition_id: "route-2" };
    const root = render([first, both]);
    expect(root.textContent).not.toMatch(/条掉落线索|处赐福附近/);
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(2);
    const target = revealAcquisition(root, "route-2");
    expect(target?.textContent).toContain("11 米");
    expect(target?.textContent).toContain("12 米");
    expect(target?.textContent).toContain("甲");
    expect(target?.textContent).toContain("乙");
    expect(target?.querySelector(".acquisition-sites")).toBeNull();
  });

  it.each(["zh", "en"] as const)("keeps the two nearest drop sites visible, with every further range in the same disclosure (%s)", locale => {
    setLocale(locale, false);
    const drop = {
      acquisition_type: "enemy_drop", acquisition_id: "long-route", region: "Lake", region_zh: "湖区",
      location: "距赐福「北岸」约 90 米；距赐福「南岸」约 23 米；距赐福「东岸」约 81 米；距赐福「西岸」约 44 米；距赐福「东岸」约 250 米",
      source_refs: [{ url: "https://drops.example" }],
    };
    const root = render([drop]);
    const card = revealAcquisition(root, drop.acquisition_id)!;
    const main = [...card.querySelectorAll(":scope > p")].map(p => p.textContent);
    expect(main[0]).toContain(locale === "zh" ? "湖区 · 赐福「南岸」附近（约 23 米）" : 'Lake · Near "南岸" (~23m)');
    expect(main[1]).toContain(locale === "zh" ? "赐福「西岸」附近（约 44 米）" : 'Near "西岸" (~44m)');
    expect(main.join(" ")).not.toMatch(/北岸|东岸/);
    expect(card.querySelector(".acquisition-caveat")?.textContent).toMatch(/直线|straight-line/);
    const details = card.querySelector<HTMLDetailsElement>(":scope > .acquisition-details")!;
    expect(details.open).toBe(false);
    expect(details.querySelector(".acquisition-references a")?.textContent).toBe("drops.example");
    const extra = [...details.querySelectorAll(".acquisition-sites li")].map(row => row.textContent);
    expect(extra).toHaveLength(2);
    expect(extra[0]).toMatch(/东岸.*81–250/);
    expect(extra[1]).toMatch(/北岸.*90/);
    expect(card.querySelectorAll(":scope > details")).toHaveLength(1);
    expect(card.dataset.acquisitionId).toBe(drop.acquisition_id);
  });

  it("does not abbreviate an encounter with a condition, actor or additional directions", () => {
    const route = { acquisition_type: "enemy_drop", acquisition_id: "site-list",
      location: "距赐福「甲」约 1 米；距赐福「乙」约 2 米；距赐福「丙」约 3 米" };
    for (const change of [{ requirements: [{ summary_zh: "击败守卫" }] }, { source_entity_id: "er:npc:9" },
      { location: route.location + "；绕过院墙向南" }]) {
      const card = render([{ ...route, ...change }]).querySelector(".acquisition-card")!;
      expect(card.querySelector(".acquisition-sites")).toBeNull();
      expect(card.querySelector(":scope > p")?.textContent).toContain("丙");
    }
  });
});

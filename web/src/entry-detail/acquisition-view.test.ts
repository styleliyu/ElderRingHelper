import { afterEach, describe, expect, it } from "vitest";
import type { DetailSection } from "../api/types";
import { setLocale } from "../i18n";
import { acquisitionLocationLabel, renderPublicAcquisitionSection, revealAcquisition } from "./acquisition-view";

afterEach(() => setLocale("zh", false));

function acquisition(records: unknown[]): DetailSection {
  return { kind: "acquisition", availability: "available", context: { context: "shared" }, source_refs: [], data: { records } };
}

function render(records: unknown[], dataset = "eldenring") {
  return renderPublicAcquisitionSection(acquisition(records), dataset);
}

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
    expect(card.querySelector("details.acquisition-references")?.textContent).toContain("ER Archipelago");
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

describe("reading acquisition routes", () => {
  it("lets an exact ID reveal a filtered, collapsed route without guessing a missing target", () => {
    const pickups = Array.from({ length: 7 }, (_, i) => ({
      acquisition_id: `pickup:${i}`, acquisition_type: "pickup", location: `Place ${i}`,
    }));
    const root = render([located, ...pickups, bare]);
    const filter = root.querySelector("select")!;
    const more = root.querySelector<HTMLButtonElement>(".acquisition-more-toggle")!;
    expect(root.querySelectorAll(".acquisition-card")).toHaveLength(5);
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
    expect(root.textContent).toContain("2 条掉落线索");
    expect(root.textContent).not.toContain("不可见敌人");
    expect(combined?.textContent).toContain("30–50 米");
    expect(combined?.textContent).toContain("drops.example");
    expect(revealAcquisition(root, "second")).toBe(combined);
    expect(revealAcquisition(root, "third")).not.toBe(combined);
    const blocked = renderPublicAcquisitionSection({ ...acquisition([located]), availability: "restricted_by_profile" });
    expect(revealAcquisition(blocked, located.acquisition_id)).toBeNull();
    expect(blocked.querySelector(".acquisition-card")).toBeNull();
  });

  it("keeps a multi-site route addressable once and counts distinct references", () => {
    const first = { acquisition_type: "enemy_drop", location: "距赐福「甲」约 11 米", acquisition_id: "route-1" };
    const both = { ...first, location: `${first.location}；距赐福「乙」约 12 米`, acquisition_id: "route-2" };
    const root = render([first, both]);
    expect(root.textContent).toContain("2 条掉落线索，分布在 2 处赐福附近");
    const target = revealAcquisition(root, "route-2");
    expect(target?.textContent).toContain("甲");
    expect(target?.textContent).toContain("乙");
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, GuideOutfit } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { guideOutfit } from "./guide-outfit";

const dataset = "onimusha-guide";
const prefix = "er:armor:onimusha-guide-yagyu-";

function detail(at = 0, suffix = ""): EntryDetailResponse & { guide_outfit: GuideOutfit } {
  const base = fixtureEntryDetail("er:weapon:dark-moon-greatsword")!;
  const members: GuideOutfit["members"] = [
    { entity_id: prefix + "armor", slot: "chest", name_zh: "柳生装束", name_en: "Yagyu Armor", unit_runes: 10000 },
    { entity_id: prefix + "gauntlets", slot: "arms", name_zh: "柳生护手", name_en: "Yagyu Gauntlets", unit_runes: 10000 },
    { entity_id: prefix + "greaves", slot: "legs", name_zh: "柳生腿甲", name_en: "Yagyu Greaves", unit_runes: 10000 },
  ];
  if (suffix) for (const member of members) member.entity_id += suffix;
  const { entity_id, name_zh, name_en } = members[at]!;
  return {
    ...base, build_id: "test-build", data_version: "test-1",
    entry: { ...base.entry, entity_type: "armor", entity_id, name_zh, name_en },
    guide_outfit: { members, starting_class_zh: "柳生", starting_class_en: "Yagyu" },
  };
}

function mount(model = detail()) {
  const panel = guideOutfit(model, dataset)!;
  document.body.append(panel);
  const boxes = [...panel.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')];
  const reset = panel.querySelector<HTMLButtonElement>(".guide-outfit__reset")!;
  const remaining = () => panel.querySelector('[role="status"]')!.textContent;
  const total = () => panel.querySelector(".guide-outfit__total")!.textContent;
  const checked = () => boxes.map(box => box.checked);
  return { panel, boxes, reset, remaining, total, checked };
}

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("Onimusha matching armor", () => {
  it("shows the active piece, links the other two and distinguishes unit prices from the full sum", () => {
    const { panel, boxes, reset, remaining, total, checked } = mount(detail(1));
    expect(panel.matches("section.guide-outfit")).toBe(true);
    expect(panel.querySelector('[aria-current="page"]')?.textContent).toBe("柳生护手");
    expect([...panel.querySelectorAll("a")].map(a => a.hash)).toEqual([
      entryHash(prefix + "armor"), entryHash(prefix + "greaves"),
    ]);
    expect([...panel.querySelectorAll<HTMLElement>(".guide-outfit__row")].map(row => row.dataset.slot))
      .toEqual(["chest", "arms", "legs"]);
    expect(panel.querySelector(".guide-outfit__class")?.textContent).toContain("柳生出身开局自带三件");
    expect(panel.textContent).toContain("圆桌厅堂鬼武者商店单件原价");
    expect(panel.textContent).toContain("不代表可整套购买或享有套装折扣");
    expect(checked()).toEqual([false, false, false]);
    expect(boxes.map(input => input.getAttribute("aria-label"))).toEqual([
      "已有 · 柳生装束 · 身体", "已有 · 柳生护手 · 手部", "已有 · 柳生腿甲 · 腿部",
    ]);
    expect(reset.disabled).toBe(true);
    expect(total()).toBe("全套原价 30,000 卢恩");
    expect(remaining()).toBe("还差 3 件 · 补齐 30,000 卢恩");
    expect(sessionStorage.length).toBe(0);
    boxes[0]!.labels![0]!.click();
    expect(remaining()).toBe("还差 2 件 · 补齐 20,000 卢恩");
    expect(reset.disabled).toBe(false);
    boxes[1]!.click();
    boxes[2]!.click();
    expect(remaining()).toBe("已集齐 · 补齐 0 卢恩");
    expect(total()).toBe("全套原价 30,000 卢恩");
    reset.click();
    expect(document.activeElement).toBe(boxes[0]);
    expect(checked()).toEqual([false, false, false]);
    expect(sessionStorage.length).toBe(0);
  });

  it("sums each missing piece separately, supports English labels and omits absent class data", () => {
    setLocale("en", false);
    const model = detail();
    const outfit = model.guide_outfit;
    outfit.starting_class_zh = outfit.starting_class_en = null;
    outfit.members[1]!.unit_runes = 13500;
    outfit.members[2]!.unit_runes = 22000;
    const { panel, boxes, remaining, total } = mount(model);
    expect(panel.querySelector(".guide-outfit__class")).toBeNull();
    expect(panel.textContent).toContain("No bundle or discount is assumed");
    expect(panel.querySelector("a")?.textContent).toBe("Yagyu Gauntlets");
    expect(boxes[1]!.getAttribute("aria-label")).toBe("Owned · Yagyu Gauntlets · Arms");
    expect(total()).toBe("Full set · 45,500 runes");
    boxes[2]!.click();
    boxes[0]!.click();
    expect(remaining()).toBe("1 missing · 13,500 runes to complete");
    boxes[1]!.click();
    expect(remaining()).toBe("Set complete · 0 runes needed");
    boxes[0]!.click();
    expect(remaining()).toBe("1 missing · 10,000 runes to complete");
  });

  it("shares owned IDs across entry, order and language changes while isolating builds, tiers and prices", () => {
    const first = mount();
    first.boxes[0]!.click();
    first.boxes[2]!.click();
    first.panel.remove();
    const next = detail(1);
    next.guide_outfit.members.reverse();
    setLocale("en", false);
    const back = mount(next);
    expect(back.checked()).toEqual([true, false, true]);
    expect(back.panel.textContent).toContain("Restored checked pieces for this tab.");
    expect(back.remaining()).toBe("1 missing · 10,000 runes to complete");
    expect(back.panel.querySelector('[aria-current="page"]')?.textContent).toBe("Yagyu Gauntlets");
    expect(mount({ ...detail(), build_id: "new" }).reset.disabled).toBe(true);
    expect(mount({ ...detail(), data_version: "new" }).reset.disabled).toBe(true);
    const otherPrices = detail();
    otherPrices.guide_outfit.members[2]!.unit_runes++;
    expect(mount(otherPrices).reset.disabled).toBe(true);
    const higher = detail(0, "-2");
    const otherTier = mount(higher);
    expect(otherTier.reset.disabled).toBe(true);
    otherTier.boxes[1]!.click();
    back.reset.click();
    expect(mount().reset.disabled).toBe(true);
    expect(mount(higher).checked()).toEqual([false, true, false]);
  });

  it("drops malformed, duplicate and foreign owned IDs without touching other session records", () => {
    const first = mount();
    first.boxes[0]!.click();
    const key = sessionStorage.key(0)!;
    sessionStorage.setItem("unrelated", "keep");
    for (const raw of ["{", "null", "1", "[false]", JSON.stringify([prefix + "armor", "other"]),
      JSON.stringify([prefix + "armor", prefix + "armor"]), " ".repeat(2049)]) {
      sessionStorage.setItem(key, raw);
      expect(mount().reset.disabled).toBe(true);
      expect(sessionStorage.getItem(key)).toBeNull();
    }
    expect(sessionStorage.getItem("unrelated")).toBe("keep");
  });

  it.each(["blocked", "quota", "no build"])("works in memory when persistence fails (%s)", mode => {
    const fail = () => { throw new DOMException("Storage unavailable"); };
    const model = detail();
    if (mode === "blocked") vi.spyOn(window, "sessionStorage", "get").mockImplementation(fail);
    if (mode === "quota") vi.spyOn(Storage.prototype, "setItem").mockImplementation(fail);
    if (mode === "no build") model.build_id = "";
    const { panel, boxes, reset, remaining } = mount(model);
    boxes[1]!.click();
    expect(remaining()).toContain("20,000");
    expect(panel.textContent).toContain("刷新后不保留");
    reset.click();
    expect(remaining()).toContain("30,000");
  });

  it("rejects missing or partial sets, unrelated entries, repeated slots and unsafe amounts", () => {
    expect(guideOutfit(detail(), "reforged-guide")).toBeNull();
    expect(guideOutfit(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!, dataset)).toBeNull();
    const invalid: ((value: ReturnType<typeof detail>) => void)[] = [
      d => { d.entry.entity_type = "weapon"; },
      d => { d.entry.entity_id = prefix + "armor-max"; },
      d => { d.guide_outfit.members.pop(); },
      d => { d.guide_outfit.members[1]!.slot = "chest"; },
      d => { d.guide_outfit.members[1]!.entity_id = prefix + "armor"; },
      d => { d.guide_outfit.members[1]!.entity_id = "er:armor:other-guide-armor"; },
      d => { d.guide_outfit.members[1]!.entity_id += "?foreign=true"; },
      d => { d.guide_outfit.members[1]!.name_en = " "; },
      d => { d.guide_outfit.starting_class_en = null; },
      ...[0, -1, 1.5, Infinity, Number.MAX_SAFE_INTEGER].map(n => (d: ReturnType<typeof detail>) => {
        d.guide_outfit.members[2]!.unit_runes = n;
      }),
    ];
    for (const change of invalid) {
      const model = detail();
      change(model);
      expect(guideOutfit(model, dataset)).toBeNull();
    }
  });
});

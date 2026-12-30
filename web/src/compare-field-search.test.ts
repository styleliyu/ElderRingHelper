import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { DetailStat, EntryDetailResponse, ModItemFact } from "./api/types";
import type { CompareSlot } from "./compare-state";
import { renderComparisonData, type ComparisonFilterState } from "./compare-table";
import { setLocale } from "./i18n";

const host = document.createElement("div");
const pair: [CompareSlot, CompareSlot] = [{ dataset: "eldenring", id: "one" }, { dataset: "convergence", id: "one" }];
const input = () => host.querySelector<HTMLInputElement>(".comparison-filter__search")!;
const toggle = () => host.querySelector<HTMLButtonElement>(".comparison-field-toggle")!;
const visible = (table = ".comparison-table") => [...host.querySelectorAll(table + " tbody tr:not([hidden]) th")]
  .map(cell => cell.firstChild?.textContent);

beforeEach(() => { document.body.append(host); });
afterEach(() => {
  host.remove();
  host.replaceChildren();
  setLocale("zh", false);
});

function find(text: string) {
  input().value = text;
  input().dispatchEvent(new Event("input", { bubbles: true }));
}

function escape(composing = false) {
  input().dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", isComposing: composing, bubbles: true }));
}

function weapon(level = 0, weight = 5): EntryDetailResponse {
  const stats: DetailStat = {
    affinity: "standard", context: "shared", game_version: "1.17.1", projection_version: "p10-equipment-v1",
    source_refs: [{ source_id: "fixture", revision: "r1" }],
    weight, upgrade_level: level, guard_boost: 42,
    requirements: { strength: 15, dexterity: 10, faith: 0, intelligence: 9, arcane: 0 },
    guard_absorption: { physical: 65, holy: 27, magic: 29 },
    attack_power: { physical: 120, magic: 64 },
  };
  return {
    entry: { detail_kind: "weapon", entity_type: "weapon" },
    sections: [{ kind: "weapon", data: { stats: [stats] } },
      { kind: "skill", data: { records: [{ name_zh: "独有技能", name_en: "A special move" }] } }],
  } as unknown as EntryDetailResponse;
}

it("uses both label languages for scalar, map and text fields within the current change filter", () => {
  renderComparisonData(host, [weapon(), weapon(0, 6)], pair, ["A", "B"], "weapon", false);
  expect(toggle()).toBeNull();
  expect(host.querySelectorAll("input")).toHaveLength(1);
  find("ｗｅｉｇｈｔ");
  expect(visible()).toEqual(["重量"]);
  find("GUARD_boost");
  expect(visible()).toEqual(["防御强度"]);
  find("Guard 魔力");
  expect(visible()).toEqual(["魔力防御减伤"]);
  find("default skill");
  expect(visible()).toEqual(["默认战技"]);
  find("独有技能");
  expect(visible()).toEqual([]);
  host.querySelector<HTMLButtonElement>('[data-compare-filter="different"]')!.click();
  find("Guard Boost");
  expect(visible()).toEqual([]);
  find("负重");
  expect(visible()).toEqual(["重量"]);
});

it("keeps the field query usable when upgrade levels no longer allow a difference", () => {
  setLocale("en", false);
  const state: ComparisonFilterState = {};
  const render = (level: number) => {
    host.replaceChildren();
    renderComparisonData(host, [weapon(), weapon(level)], pair, ["A", "B"], "weapon", false, state);
  };
  render(0);
  find("防御强度");
  expect(visible()).toEqual(["Guard Boost"]);
  const outside = document.createElement("button");
  document.body.append(outside);
  outside.focus();
  render(1);
  expect(document.activeElement).toBe(outside);
  outside.remove();
  expect(host.querySelector(".comparison-filter, .comparison-baseline")).toBeNull();
  expect(toggle().getAttribute("aria-expanded")).toBe("true");
  expect(input().value).toBe("防御强度");
  expect(visible()).toEqual(["Guard Boost"]);
  find("力气 需求");
  expect(visible()).toEqual(["Strength Req"]);
  render(0);
  expect(input().value).toBe("力气 需求");
  expect(visible()).toEqual(["Strength Req"]);
});

function guide(label: string, en: string, count: number): EntryDetailResponse {
  const facts: ModItemFact[] = [{ label_zh: label, label_en: en, value_zh: "宝箱", value_en: "Chest" }];
  for (let i = 1; i <= count; i++) {
    facts.push({ label_zh: "材料 " + i, label_en: "Material " + i, value_zh: "正文", value_en: "Details" });
  }
  return { entry: { entity_type: "weapon", detail_kind: "generic" }, sections: [],
    mod_item: { facts, sources: [], summary_zh: "词条说明", summary_en: "Entry text" } } as unknown as EntryDetailResponse;
}

it("keeps a long guide collapsed until requested, with both original labels and a keyboard exit", () => {
  setLocale("en", false);
  const ds: [CompareSlot, CompareSlot] = [{ dataset: "a-guide", id: "a" }, { dataset: "b-guide", id: "b" }];
  renderComparisonData(host, [guide("获取", "Reward route", 9), guide("获取方式", "Merchant route", 9)],
    ds, ["A", "B"], "weapon", true);
  const panel = host.querySelector<HTMLElement>(".comparison-field-panel")!;
  expect(panel.hidden).toBe(true);
  expect(toggle().getAttribute("aria-controls")).toBe(panel.id);
  const initial = visible();
  input().scrollIntoView = vi.fn();
  toggle().scrollIntoView = vi.fn();
  toggle().click();
  expect(panel.querySelector('[role="status"]')?.textContent).toBe("");
  expect(document.activeElement).toBe(input());
  expect(input().scrollIntoView).toHaveBeenCalledExactlyOnceWith({ block: "nearest", behavior: "instant" });
  for (const text of ["reward", "Merchant ROUTE", "获取方式", "How to obtain"]) {
    find(text);
    expect(visible()).toEqual(["How to obtain"]);
  }
  find("材料 ３");
  expect(visible()).toEqual(["Material 3"]);
  expect(panel.textContent).toContain("Showing 1 of " + initial.length);
  find("Chest");
  expect(visible()).toEqual([]);
  expect(panel.textContent).toContain("No matching rows");
  escape(true);
  expect(input().value).toBe("Chest");
  escape();
  expect(visible()).toEqual(initial);
  expect(document.activeElement).toBe(input());
  expect(input().scrollIntoView).toHaveBeenCalledOnce();
  expect(toggle().scrollIntoView).not.toHaveBeenCalled();
  escape();
  expect(panel.hidden).toBe(true);
  expect(document.activeElement).toBe(toggle());
  expect(toggle().scrollIntoView).toHaveBeenCalledExactlyOnceWith({ block: "nearest", behavior: "instant" });
  toggle().click();
  find("Merchant");
  toggle().click();
  expect(visible()).toEqual(initial);
  expect(host.querySelector(".comparison-baseline")).toBeNull();
});

it("adds no find controls to short source comparisons", () => {
  renderComparisonData(host, [guide("获取", "Source", 0), guide("获取", "Source", 1)], pair,
    ["A", "B"], "weapon", true);
  expect(host.querySelector(".comparison-field-toggle, .comparison-filter__search")).toBeNull();
});

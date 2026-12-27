import { afterEach, expect, it } from "vitest";
import type { DetailStat, EntryDetailResponse } from "./api/types";
import { renderComparisonData } from "./compare-table";
import type { CompareSlot } from "./compare-state";
import { setLocale } from "./i18n";

const slots: [CompareSlot, CompareSlot] = [{ dataset: "eldenring", id: "one" }, { dataset: "convergence", id: "one" }];
const host = document.createElement("div");
afterEach(() => {
  host.replaceChildren();
  setLocale("zh", false);
});

function detail(stat: DetailStat, kind = "weapon", skill?: string) {
  const weapon: DetailStat = {
    upgrade_level: 0, affinity: "standard", context: "shared", projection_version: "p10-equipment-v1",
    game_version: "1.17.1", source_refs: [{ source_id: "fixture", revision: "r1" }], ...stat,
  };
  return {
    entry: { entity_id: "one", entity_type: kind, detail_kind: kind },
    sections: [
      { kind, data: { stats: [kind === "weapon" ? weapon : stat] } },
      ...(skill ? [{ kind: "skill", data: { records: [{ name_zh: skill, name_en: skill }] } }] : []),
    ],
  } as unknown as EntryDetailResponse;
}

const visible = () => [...host.querySelectorAll("tbody tr:not([hidden])")].map(row =>
  [...row.children].map(cell => cell.textContent));
const filter = (mode: string) => host.querySelector<HTMLButtonElement>(`[data-compare-filter="${mode}"]`)!;

it("compares fractional shield guard boost without truncating the inputs or difference", () => {
  const left = detail({ guard_boost: 60.720000000000006 });
  const right = detail({ guard_boost: 50.6 });
  left.entry.entity_type = right.entry.entity_type = "shield";
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false);
  expect(visible()).toContainEqual(["防御强度", "60.72", "50.6", "-10.12"]);
});

it("distinguishes numeric changes, text changes, one-sided fields and absent data", () => {
  const left = detail({
    weight: null, requirements: { strength: 12, faith: 0 }, attack_power: { physical: 1500.91 },
    guard_absorption: { holy: 15, fire: 4 }, scaling_coefficients: { strength: 0.9996 },
    not_applicable_fields: ["guard_absorption.fire"],
  }, "weapon", "战技甲");
  const right = detail({
    weight: null, requirements: { strength: 10 }, attack_power: { physical: 2510.01 },
    guard_absorption: { holy: 11.25, fire: 0 }, scaling_coefficients: { strength: 1.0004 },
  }, "weapon", "战技乙");
  renderComparisonData(host, [left, right], slots, ["剑", "剑"], "weapon", false);
  expect(host.querySelector('[data-result="unavailable"] th')?.textContent).toBe("重量");
  expect(visible()).toContainEqual(["力气补正系数", "1", "1", "0"]);
  filter("different").click();
  expect(visible()).toEqual([
    ["力气需求", "12", "10", "-2"], ["物理基础攻击", "1,500", "2,510", "+1,010"],
    ["圣防御减伤", "15%", "11.25%", "-3.75 个百分点"],
  ]);
  expect(host.querySelector("tr:not([hidden]) .diff-positive")?.textContent).toBe("-2");
  filter("changes").click();
  expect(visible()).toHaveLength(4);
  expect(visible().every(row => !row.includes("暂无数据") && !row.includes("0"))).toBe(true);
  filter("text").click();
  expect(visible()).toEqual([["默认战技", "战技甲", "战技乙", "不同"]]);
  filter("missing").click();
  expect(visible()).toEqual([
    ["信仰需求仅左侧", "0", "暂无数据", "暂无数据"],
    ["火防御减伤仅右侧", "不适用", "0%", "暂无数据"],
  ]);
  filter("all").click();
  expect(visible()).toHaveLength(8);
});

it("keeps explicit armor zeroes separate from missing or inapplicable fields in English", () => {
  setLocale("en", false);
  const left = detail({ weight: 0, poise: 10, defense: { physical: 0 }, damage_negation: { fire: 2.25 } }, "armor");
  const right = detail({
    weight: 8, poise: 10, defense: { physical: 13 }, damage_negation: { fire: 7.5 },
    not_applicable_fields: ["defense", "weight"],
  }, "armor");
  renderComparisonData(host, [left, right], slots, ["A", "B"], "armor", false);
  filter("missing").click();
  expect(visible()).toEqual([
    ["WeightLeft only", "0", "Not applicable", "N/A"], ["Physical DefenseLeft only", "0", "Not applicable", "N/A"],
  ]);
  filter("different").click();
  expect(visible()).toEqual([["Fire Negation", "2.25%", "7.5%", "+5.25 pp"]]);
});

it("does not calculate a delta across incompatible projections or substitute +0 for an unknown upgrade", () => {
  const left = detail({ upgrade_level: 0, weight: 3, projection_version: "p10" });
  const compare = (right: DetailStat, selected = slots) => {
    host.replaceChildren();
    renderComparisonData(host, [left, detail(right)], selected, ["A", "B"], "weapon", false);
    expect(visible()).toEqual([["重量", "3", "4"]]);
    expect(host.querySelector(".comparison-filter")).toBeNull();
  };
  compare({ upgrade_level: 0, weight: 4, projection_version: "other" });
  compare({ weight: 4, projection_version: "p10", upgrade_level: null });
  compare({ upgrade_level: 0, weight: 4, projection_version: "p10" }, [{ ...slots[0], upgrade: 2 }, slots[1]]);
});

it.each<DetailStat>([
  { source_refs: [] }, { source_refs: [{ source_id: "fixture", revision: null }] },
  { source_refs: [{ source_id: "fixture", revision: "r1", game_version: "old" }] },
  { source_refs: [{ source_id: "fixture", revision: "r1", kind: "opinion" }] },
  { projection_version: null }, { game_version: null }, { affinity: null }, { context: null },
])("shows recorded zeros but withholds deltas without verified sources or configurations %o", missing => {
  renderComparisonData(host, [detail({ weight: 0 }), detail({ weight: 2, ...missing })], slots, ["A", "B"], "weapon", false);
  expect(visible()).toEqual([["重量", "0", "2"]]);
  expect(host.querySelector(".comparison-notice")?.textContent).toContain("来源");
});

it("does not compare different metrics merely because they have the same element or attribute", () => {
  const left = detail({ requirements: { strength: 18 }, attack_power: { fire: 100 }, weight: 3 });
  const right = detail({ scaling_coefficients: { strength: 0.3 }, guard_absorption: { fire: 100 }, weight: 3 });
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false);
  expect(filter("different").disabled).toBe(true);
  filter("missing").click();
  expect(visible()).toHaveLength(4);
  expect(visible().every(row => row.at(-1) === "暂无数据")).toBe(true);
});

it("keeps a verified shared setting compatible with implicit shared data, and omits ambiguous rows", () => {
  const left = detail({ weight: 10 });
  const right = detail({ weight: 13 });
  const selected: [CompareSlot, CompareSlot] = [{ ...slots[0], context: "shared" }, slots[1]];
  renderComparisonData(host, [left, right], selected, ["A", "B"], "weapon", false);
  expect(visible()).toEqual([["重量", "10", "13", "+3"]]);
  host.replaceChildren();
  (right.sections[0]!.data!.stats as DetailStat[]).push({ weight: 99 });
  renderComparisonData(host, [left, right], selected, ["A", "B"], "weapon", false);
  expect(visible()).toEqual([["重量", "10", "暂无数据"]]);
  expect(host.querySelector(".comparison-notice")?.textContent).toContain("来源");
});

it("reverses displayed signed values without changing the selected rows or comparing missing fields", () => {
  setLocale("en", false);
  const left = detail({ weight: 4.25, requirements: { strength: 0, faith: 9 }, guard_absorption: { fire: 7.25 },
    attack_power: { physical: 2010.99 }, scaling_coefficients: { strength: 0.5143 } });
  const right = detail({ weight: 5, requirements: { strength: 6 }, guard_absorption: { fire: 3.5 },
    attack_power: { physical: 900.1 }, scaling_coefficients: { strength: 0.5141 } });
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false);
  const baseline = (side: string) => host.querySelector<HTMLButtonElement>('[data-compare-baseline="' + side + '"]')!;
  expect(baseline("left").getAttribute("aria-pressed")).toBe("true");
  expect(baseline("right").getAttribute("aria-label")).toContain("B");
  filter("different").click();
  baseline("right").click();
  expect(baseline("right").getAttribute("aria-pressed")).toBe("true");
  expect(host.querySelector("thead th:last-child")?.textContent).toBe("Left − Right");
  expect(visible().map(row => row.at(-1))).toEqual(["-0.75", "-6", "+1,110", "+3.75 pp"]);
  filter("missing").click();
  expect(visible().map(row => row.slice(1))).toEqual([["9", "N/A", "N/A"]]);
  filter("all").click();
  expect(visible().map(row => row.at(-1))).toContain("0");
  baseline("left").click();
  expect(visible().map(row => row.at(-1))).toEqual(["+0.75", "+6", "N/A", "-1,110", "0", "-3.75 pp"]);
});

it("does not subtract different dataset builds, patch snapshots, contexts or item types", () => {
  const same: [CompareSlot, CompareSlot] = [slots[0], { dataset: slots[0].dataset, id: "two" }];
  const check = (a: EntryDetailResponse, b: EntryDetailResponse, pair = same) => {
    host.replaceChildren();
    renderComparisonData(host, [a, b], pair, ["A", "B"], "weapon", false);
    expect(host.querySelector(".comparison-baseline")).toBeNull();
    expect(host.querySelector("table")?.dataset.delta).toBe("false");
    expect(host.querySelector(".comparison-notice")).not.toBeNull();
  };
  const a = detail({ weight: 7 });
  const b = detail({ weight: 3 });
  check({ ...a, build_id: "old" }, { ...b, build_id: "new" });
  check({ ...a, data_version: "x" }, { ...b, data_version: "y" });
  check(detail({ weight: 7, game_version: "1.16" }), detail({ weight: 3, game_version: "1.17" }));
  check(a, b, [{ ...slots[0], context: "pvp" }, slots[1]]);
  check(a, detail({ weight: 3 }, "shield"), slots);
  check(a, detail({ weight: 3, affinity: "blood" }), slots);
});

import { afterEach, expect, it } from "vitest";
import type { DetailStat, EnemyStat, EntryDetailResponse } from "./api/types";
import { renderComparisonControls } from "./compare-controls";
import { enemyPhaseLabel, enemyStats } from "./compare-fields";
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

it("uses the same short enemy labels and keeps negation changes in percentage points", () => {
  const enemy = (hp: number, stance: number, fire: number) => {
    const stat = { hp, stance, damage_negation: { fire }, value_scope: "npc_base", cycle: 0, multiplayer: "solo" };
    return detail(stat, "enemy");
  };
  renderComparisonData(host, [enemy(250, 80, -20), enemy(300, 70, 0)], slots, ["A", "B"], "enemy", false);
  expect(host.querySelector("caption")?.textContent).toBe("生物与首领数值");
  expect(visible()).toEqual([
    ["血量", "250", "300", "+50"],
    ["韧性", "80", "70", "-10"],
    ["火减伤率", "-20%", "0%", "+20 个百分点"],
  ]);
});

function bossDetail(forms: readonly (readonly [string, string])[]): EntryDetailResponse {
  const stats = forms.map(([phase, name_zh], i): EnemyStat => ({
    phase, value_scope: "npc_base", variant_id: "npc:" + i, regions: ["m20_01_00_00"],
    hp: 100 + i, stance: 80, cycle: null, multiplayer: null, damage_negation: {}, resistances: {}, limitations: [],
    encounter: { member_id: "er:npc:" + (i + 1), member_type: "boss", game_version: "1.17.1", basis: "healthbar",
      instance_count: 1, name_zh, name_en: null, is_dlc: false },
    source_refs: ["local_regulation", "local_original_game"].map(source_id => ({ source_id, game_version: "1.17.1" })),
  }));
  return {
    ...detail({}, "boss"), profile: "local-full", build_id: "test",
    sections: [{ kind: "enemy", availability: "partial", context: { context: "pve", game_version: "1.17.1" },
      source_refs: [], data: { projection_version: "p10-enemy-v1", stats } }],
  };
}

it.each([
  { forms: [["promised_consort", "“约定之王”拉塔恩"], ["starscourge", "“碎星”拉塔恩"], ["consort_of_miquella", "“米凯拉的王”拉塔恩"]] },
  { forms: [["lord_of_blasphemy", "“亵渎君王”拉卡德"], ["god_devouring_serpent", "噬神大蛇"]] },
  { forms: [["lord_of_blood", "“鲜血君王”蒙格"], ["the_omen", "“恶兆之子”蒙格"]] },
  { forms: [["impaler", "“穿刺者”梅瑟莫"], ["base_serpent", "“恶之蛇”梅瑟莫"]] },
] as const)("labels checked boss forms without changing selected table rows ($forms.0.0)", ({ forms }) => {
  const boss = bossDetail(forms);
  const pair: [CompareSlot, CompareSlot] = [{ ...slots[0], phase: 1 }, { ...slots[0], phase: 0 }];
  const expected = forms.map(([, name]) => name.replace(/[“”]/g, ""));
  renderComparisonControls(host, "enemy", pair, [boss, boss], () => {}, () => {});
  const selects = [...host.querySelectorAll("select")];
  expect(selects.map(select => select.value)).toEqual(["1", "0"]);
  for (const select of selects) expect([...select.options].map(o => o.textContent)).toEqual(expected);
  expect(enemyStats(boss).map(row => row.phase)).toEqual(forms.map(([key]) => key));
  expect(enemyStats(boss).map(enemyPhaseLabel)).toEqual(expected);
  renderComparisonData(host, [boss, boss], pair, ["甲", "乙"], "enemy", false);
  expect(visible()[0]).toEqual(["血量", "101", "100", "-1"]);
});

it("shows raw disabled status thresholds without comparing them as active values or inferring immunity", () => {
  const boss = bossDetail([["impaler", "“穿刺者”梅瑟莫"], ["base_serpent", "“恶之蛇”梅瑟莫"]]);
  const [left, right] = enemyStats(boss);
  left!.disabled_statuses = ["madness", "death_blight", "bleed"];
  left!.resistances = {
    madness: { state: "known", threshold: 999 }, death_blight: { state: "immune", threshold: null },
    bleed: { state: "known", threshold: 0 }, frost: { state: "known", threshold: 25 },
  };
  right!.resistances = {
    madness: { state: "known", threshold: 50 }, death_blight: { state: "known", threshold: 100 },
    bleed: { state: "known", threshold: 0 }, frost: { state: "known", threshold: 35 },
  };
  renderComparisonData(host, [boss, boss], [{ ...slots[0], phase: 0 }, { ...slots[0], phase: 1 }],
    ["甲", "乙"], "enemy", false);
  const values = (label: string) => visible().find(([name]) => name?.startsWith(label))?.slice(1);
  expect(values("发狂")).toEqual(["999", "50", "不同"]);
  expect(values("死亡咒死")).toEqual(["—", "100", "—"]);
  expect(values("出血")).toEqual(["0", "0", "一致"]);
  expect(values("冻伤")).toEqual(["25", "35", "+10"]);
  expect(host.textContent).not.toMatch(/停用|免疫/);
});

it("does not infer a title from an unchecked key, stale version or a different member", () => {
  const boss = bossDetail([["starscourge", "“碎星”拉塔恩"]]);
  const section = boss.sections[0]!;
  const row = enemyStats(boss)[0]!;
  const proof = row.encounter!;
  for (const candidate of [
    { ...row, encounter: undefined },
    { ...row, encounter: { ...proof, game_version: "1.17" } },
    { ...row, encounter: { ...proof, name_zh: "“约定之王”拉塔恩" } },
    { ...row, encounter: { ...proof, member_type: "creature" } },
    { ...row, encounter: { ...proof, member_id: "er:weapon:1" } },
    { ...row, source_refs: row.source_refs.slice(0, 1) },
    { ...row, phase: "unknown_phase" },
  ]) {
    const response = { ...boss, sections: [{ ...section, data: { ...section.data, stats: [candidate] } }] };
    expect(enemyStats(response).map(enemyPhaseLabel)).toEqual(["形态 1"]);
  }
  for (const changed of [
    { ...section, availability: "restricted_by_profile" as const },
    { ...section, context: { context: "pvp" as const, game_version: "1.17.1" } },
    { ...section, data: { ...section.data, projection_version: "future" } },
  ]) expect(enemyStats({ ...boss, sections: [changed] }).map(enemyPhaseLabel)).toEqual(["形态 1"]);
});

it("does not report a one-point equipment difference from a floating-point product", () => {
  const left = detail({ attack_power: { physical: 100 * 1.13, fire: 112.9992 }, guard_boost: 50 * 1.14 });
  const right = detail({ attack_power: { physical: 113, fire: 113 }, guard_boost: 57 });
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false);
  expect(visible()).toContainEqual(["物理基础攻击", "113", "113", "0"]);
  expect(visible()).toContainEqual(["防御强度", "57", "57", "0"]);
  expect(visible()).toContainEqual(["火基础攻击", "112", "113", "+1"]);
  host.replaceChildren();
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false, { raw: true });
  expect(visible()).toContainEqual(["火基础攻击", "112.9992", "113", "+0.0008"]);
});

it("compares fractional shield guard boost without truncating the inputs or difference", () => {
  const left = detail({ guard_boost: 60.720000000000006 });
  const right = detail({ guard_boost: 50.6 });
  left.entry.entity_type = right.entry.entity_type = "shield";
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false);
  expect(visible()).toContainEqual(["防御强度", "60.72", "50.6", "-10.12"]);
});

it("never infers that an unresolved default skill is fixed", () => {
  const left = detail({}, "weapon", "未确认战技");
  const right = detail({}, "weapon", "已确认战技");
  left.sections[1]!.data!.active_slot = { state: "unresolved", is_replaceable: false };
  renderComparisonData(host, [left, right], slots, ["A", "B"], "weapon", false);
  expect(host.textContent).not.toMatch(/未确认战技|不可更换|不可替换|可替换战灰/);
  expect(host.textContent).toContain("已确认战技");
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
  expect(filter("all").textContent).toBe("全部");
  expect(filter("different").textContent).toBe("数值变化 3");
  expect(filter("text").textContent).toBe("文字变化 1");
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

it("reports identical comparable values without showing empty change filters", () => {
  const same = detail({ weight: 3, requirements: { strength: 10 }, attack_power: { fire: 100 } });
  renderComparisonData(host, [same, same], slots, ["甲", "乙"], "weapon", false);
  expect(host.querySelector(".comparison-filter__status")?.textContent).toContain("没有差异");
  expect(host.querySelector("[data-compare-filter]")).toBeNull();
  expect(visible()).toHaveLength(3);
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

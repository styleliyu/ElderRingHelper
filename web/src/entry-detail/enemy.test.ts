import { describe, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EnemyStat, EntryIdentity } from "../api/types";
import { rememberReading } from "../entry-reading";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { enemyDirectoryLink, enemyLocation } from "./enemy-pin";
import { renderDetailSection } from "./registry";

const entry = { entity_id: "er:npc:1", entity_type: "boss", subcategory: "boss", detail_kind: "boss", aliases: [], is_dlc: false, availability: "available" } satisfies EntryIdentity;
const stat: EnemyStat = {
  variant_id: "npc:123", value_scope: "npc_base", phase: "boss_phase_1", cycle: null, multiplayer: null,
  regions: ["m15_00_00_00"], hp: 0, stance: 80, damage_negation: { physical: 0, fire: null, holy: -20 },
  resistances: { poison: { state: "known", threshold: 999 }, bleed: { state: "known", threshold: 0 },
    sleep: { state: "immune", threshold: null }, madness: { state: "unknown", threshold: null } },
  limitations: ["immunity_unverified"], source_refs: [],
};
const linked: EnemyStat = {
  ...stat,
  source_refs: [{ source_id: "local_original_game", game_version: "1.17.1" },
    { source_id: "local_regulation", game_version: "1.17.1" }],
  encounter: { basis: "healthbar", member_id: "er:npc:2", member_type: "boss", game_version: "1.17.1",
    name_zh: "守门人", name_en: "Gatekeeper", instance_count: 1, is_dlc: false },
};
function render(stats = [stat], version = "p10-enemy-v1", identity: EntryIdentity = entry, request?: { member: string; variant: string }) {
  return renderDetailSection({ kind: "enemy", availability: "partial", context: { game_version: "1.17.1", context: "pve" },
    source_refs: [], data: { projection_version: version, stats } }, identity, undefined, "eldenring", request?.member, request?.variant);
}
function pick(select: HTMLSelectElement, index: number) {
  select.selectedIndex = index;
  select.dispatchEvent(new Event("change"));
  expect(select.selectedIndex).toBe(index);
  expect(select.options[index]?.selected).toBe(true);
}

describe("enemy details", () => {
  it("shows boss evidence on a character article and switches repeated localized names without merging their stats", () => {
    const node = render([{ ...linked, phase: null }, { ...linked, phase: null, hp: 500, encounter: {
      ...linked.encounter!, member_id: "er:npc:3", instance_count: 2, is_dlc: true,
    } }], undefined, { ...entry, entity_type: "character", detail_kind: "character" });
    expect(node.textContent).toContain("Boss 数值与抗性");
    const select = node.querySelector("select")!;
    expect([...select.options].map(o => o.textContent)).toEqual(["守门人 · 本体 · 单独记录", "守门人 · DLC · 共用记录"]);
    expect(node.querySelector(".enemy-binding")?.textContent).toContain("本体 · 血条记录");
    expect(node.textContent).not.toContain("多场战斗共用");
    pick(select, 1);
    expect(node.textContent).toContain("500 HP");
    expect(node.querySelector(".enemy-binding")?.textContent).toContain("DLC · 血条记录");
    expect(node.textContent).toContain("多场战斗共用这组数值");
    expect(node.querySelector(".enemy-selection")?.textContent).not.toContain("本体");
    expect(node.outerHTML).not.toMatch(/er:npc|npc:123|m15_00|遭遇 2/);
  });

  it("separates unlinked rows, keeps creature classification and does not infer immunity from a local health bar", () => {
    const node = render([stat, { ...linked, limitations: [], encounter: { ...linked.encounter!, member_type: "creature" } }],
      undefined, { ...entry, entity_type: "creature", detail_kind: "creature" });
    expect(node.textContent).toContain("敌人数值与抗性");
    expect(node.textContent).not.toContain("Boss");
    expect(node.textContent).toContain("催眠免疫待核实");
    expect(node.textContent).toContain("已确认该敌人的血条和基础数值");
    const selector = node.querySelector("select")!;
    expect([...selector.options].map(o => o.textContent)).toEqual(["守门人", "第一阶段 · 仅基础值"]);
    pick(selector, 1);
    expect(node.querySelector(".enemy-binding")).toBeNull();
    expect(selector.selectedOptions[0]?.textContent).toBe("第一阶段 · 仅基础值");
    expect(node.querySelector(".enemy-selection")?.textContent).not.toContain("守门人");
  });

  it("rejects stale and unsupported evidence before displaying member labels", () => {
    for (const row of [
      { ...linked, encounter: { ...linked.encounter!, game_version: "1.10" } },
      { ...linked, source_refs: linked.source_refs.slice(0, 1) },
      { ...linked, encounter: { ...linked.encounter!, member_id: "er:weapon:2" } },
      { ...linked, encounter: { ...linked.encounter!, basis: "phase_record" as const } },
    ]) {
      const node = render([row]);
      expect(node.querySelector(".enemy-binding")).toBeNull();
      expect(node.textContent).not.toContain("守门人");
      expect(node.textContent).toContain("999 点");
    }
  });

  it("uses the English phase evidence and distinguishes a shared pool from additional encounters", () => {
    setLocale("en", false);
    try {
      const node = render([{ ...linked, variant_id: "phase:er:npc:2", hp_shared: true,
        encounter: { ...linked.encounter!, basis: "phase_record", instance_count: null } }]);
      expect(node.querySelector(".enemy-binding")?.textContent).toContain("Gatekeeper");
      expect(node.textContent).toContain("Base game · Phase record");
      expect(node.textContent).toContain("The phase record links the health bar");
      expect(node.textContent).toContain("Shared Base HP");
      expect(node.textContent).not.toMatch(/Multiple instances|[\u4e00-\u9fff]/);
    } finally {
      setLocale("zh", false);
    }
  });
  it("distinguishes zero, immunity, unknown and numeric 999 without claiming final combat values", () => {
    const node = render();
    expect(node.textContent).toContain("0 HP");
    expect(node.textContent).toContain("80 点");
    expect(node.textContent).toContain("999 点");
    expect(node.textContent).toContain("免疫");
    expect(node.textContent).toContain("火暂无数据");
    expect(node.textContent).toContain("发狂—");
    expect(node.querySelector(".enemy-resistance h4")?.firstChild?.textContent).toBe("异常抗性阈值");
    expect(node.textContent).not.toContain("数值 999 保留为阈值");
    expect(node.textContent).not.toMatch(/npc:123|m15_00|boss_phase_1/);
    const labels = [...node.querySelectorAll("dt")].map(label => label.textContent);
    for (const removed of ["词条形态", "周目", "联机", "区域"]) expect(labels).not.toContain(removed);
    expect(labels.slice(0, 2)).toEqual(["血量", "韧性"]);
    const creature = render([stat], undefined, { ...entry, entity_type: "creature", detail_kind: "creature" });
    expect([...creature.querySelectorAll(".enemy-base dt")].map(dt => dt.textContent)).toEqual(["血量", "韧性"]);
  });
  it("switches one variant at a time using a labelled keyboard control", () => {
    const node = render([stat, { ...stat, variant_id: "npc:124", hp: 321 }]);
    expect(node.querySelectorAll(".mechanic-card")).toHaveLength(1);
    const select = node.querySelector("select")!;
    expect(select.closest("label")?.textContent).toContain("阶段与形态");
    select.value = "1";
    select.dispatchEvent(new Event("change"));
    expect(node.textContent).toContain("321 HP");
    expect(node.textContent).not.toContain("0 HP");
    expect(node.querySelectorAll(".mechanic-card")).toHaveLength(1);
  });
  it("keeps Godfrey and Hoarah Loux as phases of one boss with a shared health bar", () => {
    const node = render([{ ...stat, phase: "first_elden_lord_phase_1", hp_shared: true, hp: 3186 },
      { ...stat, phase: "hoarah_loux", hp_shared: true, hp: 3186 }]);
    const select = node.querySelector("select")!;
    expect([...select.options].map(option => option.textContent))
      .toEqual(["第一阶段 · 葛孚雷 · 仅基础值", "第二阶段 · 荷莱·露 · 仅基础值"]);
    expect(node.querySelector(".enemy-base dt")?.textContent).toBe("共用血量");
    expect(node.textContent).toContain("不是进入该阶段时的剩余血量");
    select.value = "1";
    select.dispatchEvent(new Event("change"));
    expect(select.selectedOptions[0]?.textContent).toBe("第二阶段 · 荷莱·露 · 仅基础值");
    expect(node.querySelector(".enemy-current-phase")?.textContent).toBe("第二阶段 · 荷莱·露");
    expect(node.textContent).not.toContain("版本 1.17.1");
  });
  it("omits removed context strings and rejects unknown projections", () => {
    const node = render([{ ...stat, multiplayer: "<img src=x onerror=alert(1)>" }]);
    expect(node.querySelector("img")).toBeNull();
    expect(node.textContent).not.toContain("<img src=x onerror=alert(1)>");
    expect(render([stat], "future").textContent).not.toContain("0 HP");
    expect(render([{ ...stat, value_scope: "future" } as unknown as EnemyStat]).querySelector(".enemy-card")).toBeNull();
    expect(render([{ ...stat, phase: null }]).querySelector(".enemy-scope")?.textContent).toContain("阶段未标注");
  });

  it("separates signed percentages from point thresholds and preserves unknown fields", () => {
    const node = render([{ ...stat, damage_negation: { ...stat.damage_negation, slash: 22.5 } }]);
    const damage = node.querySelector(".enemy-negation")!;
    const statuses = node.querySelector(".enemy-resistance")!;
    expect(damage.querySelectorAll("dt")).toHaveLength(8);
    expect(damage.textContent).toContain("物理0%");
    expect(damage.textContent).toContain("斩击+22.5%");
    expect(damage.textContent).toContain("圣-20%");
    expect(damage.textContent).toContain("打击暂无数据");
    expect(statuses.querySelectorAll("dt")).toHaveLength(7);
    expect(statuses.textContent).not.toContain("%");
    expect(statuses.textContent).toContain("出血0 点");
    expect(statuses.textContent).toContain("中毒999 点");
    expect(statuses.textContent).toContain("催眠免疫待核实");
    expect(statuses.textContent).toContain("冻伤—");
  });

  it("changes encounter, phase, cycle and mode without mixing sources, values or options", () => {
    const first: EnemyStat = {
      ...stat, phase: "promised_consort", cycle: 0, multiplayer: "solo", hp: 101, regions: ["m12", "m14"],
      limitations: [], source_refs: [{ source_id: "one", kind: "fact", game_version: "1.17.1", url: "https://first.example/ref" }],
    };
    const node = render([
      first,
      { ...first, hp: 202, multiplayer: "coop", regions: ["m14", "m12"], source_refs: [] },
      { ...first, hp: 303, cycle: 1, source_refs: [{ source_id: "local_regulation", game_version: "1.17.1" }] },
      { ...first, phase: "consort_of_miquella", hp: 404, cycle: 3, source_refs: [], resistances: {} },
      { ...first, phase: "starscourge", regions: ["m60"], hp: 505, cycle: null, multiplayer: null, source_refs: [],
        damage_negation: { magic: -14 }, resistances: { madness: { state: "known", threshold: 24 } } },
    ]);
    const select = node.querySelector("select")!;
    const labels = [
      "约定之王拉塔恩 · 仅基础值 · 周目 0 · 单人", "约定之王拉塔恩 · 仅基础值 · 周目 0 · 合作",
      "约定之王拉塔恩 · 仅基础值 · 周目 1 · 单人", "米凯拉的王拉塔恩 · 仅基础值 · 周目 3 · 单人",
      "碎星拉塔恩 · 仅基础值",
    ];
    function choose(index: number) {
      pick(select, index);
      expect(node.querySelectorAll("select")).toHaveLength(1);
      expect([...select.options].map(option => option.textContent)).toEqual(labels);
      expect(select.options[select.selectedIndex]?.textContent).toBe(labels[index]);
      expect(node.querySelectorAll(".mechanic-card")).toHaveLength(1);
    }
    expect(select.selectedIndex).toBe(0);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("周目 0 · 单人");
    expect(node.querySelector(".enemy-sources a")?.getAttribute("href")).toBe("https://first.example/ref");
    expect(node.querySelector(".enemy-resistance")?.textContent).toContain("催眠免疫");
    expect(node.textContent).not.toContain("免疫待核实");
    choose(1);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("周目 0 · 合作");
    expect(node.textContent).toContain("202 HP");
    expect(node.querySelector(".enemy-sources a")).toBeNull();
    expect(node.textContent).toContain("免疫待核实");
    choose(2);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("周目 1 · 单人");
    expect(node.textContent).toContain("303 HP");
    expect(node.querySelector(".enemy-sources")?.textContent).toContain("游戏基础参数 · v1.17.1");
    choose(3);
    expect(node.textContent).toContain("404 HP");
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("米凯拉的王拉塔恩 · PvE · 周目 3");
    expect(node.querySelector(".enemy-current-phase")?.textContent).toBe("米凯拉的王拉塔恩");
    expect(node.textContent).not.toContain("999");
    choose(4);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("碎星拉塔恩 · PvE · 周目未核实 · 联机条件未核实");
    expect(node.textContent).toContain("505 HP");
    expect(node.textContent).toContain("魔力-14%");
    expect(node.textContent).toContain("发狂24 点");
    expect(node.outerHTML).not.toMatch(/m12|m14|m60|npc:123|first\.example|游戏基础参数|404 HP/);
    expect(node.querySelector(".enemy-selection")?.textContent).not.toContain("米凯拉的王拉塔恩");
    choose(0);
    expect(node.querySelector(".enemy-sources a")?.getAttribute("href")).toBe("https://first.example/ref");
    expect(node.textContent).toContain("101 HP");
  });

  it("requires a traceable, same-version fact and an explicit immunity state", () => {
    const node = render([{ ...stat, limitations: [], source_refs: [
      { source_id: "local_regulation", game_version: "1.15.0" },
      { source_id: "other", kind: "opinion", url: "https://opinion.example" },
      { source_id: "unknown", kind: "fact", url: "javascript:alert(0)" },
    ] }]);
    expect(node.textContent).toContain("免疫待核实");
    expect(node.querySelector(".enemy-sources a")).toBeNull();
    expect(node.outerHTML).not.toMatch(/1\.15\.0|opinion\.example|javascript:/);
    const reported = render([{ ...stat, limitations: [], source_refs: [{ source_id: "local_original_game" }],
      resistances: { poison: { state: "known", threshold: 999 }, madness: { state: "unknown", threshold: null } } }]);
    expect([...reported.querySelectorAll(".enemy-resistance dd")].map(el => el.textContent)).not.toContain("免疫");
    expect(reported.textContent).toContain("发狂—");
  });

  it("keeps unresolved forms and unverified conditions readable in English without disclosing internal keys", () => {
    setLocale("en", false);
    try {
      const node = render([{ ...stat, phase: "not_named", regions: [], cycle: 2, multiplayer: "coop",
        limitations: ["cycle_unverified", "multiplayer_unverified", "repeat_proc_unverified", "immunity_unverified"] },
        { ...stat, phase: "base_serpent" }]);
      expect(node.querySelector(".enemy-sources")?.textContent).toContain("Encounter location unverified.");
      expect(node.textContent).toContain("999 pts");
      expect(node.textContent).toContain("Immunity unverified");
      expect(node.textContent).toContain("Thresholds for repeat triggers are unverified.");
      expect(node.textContent).toContain("Cycle unverified · Multiplayer unverified");
      expect(node.textContent).not.toMatch(/not_named|m15_00|Cycle 2|Co-op|[\u4e00-\u9fff]/);
      pick(node.querySelector("select")!, 1);
      expect(node.querySelector(".enemy-scope")?.textContent).toContain("Base Serpent Messmer");
    } finally {
      setLocale("zh", false);
    }
  });
});

describe("enemy record comparison", () => {
  const first: EnemyStat = { ...linked, cycle: 0, multiplayer: "solo", limitations: [] };
  const second: EnemyStat = {
    ...first, phase: "boss_phase_2", damage_negation: { physical: 12.5, fire: 0 },
    resistances: { poison: { state: "known", threshold: 749 }, bleed: { state: "known", threshold: 40 } },
  };

  function action(node: HTMLElement, name: "pin" | "clear") {
    const button = node.querySelector<HTMLButtonElement>(`button[data-enemy-action="${name}"]`);
    expect(button, `expected the ${name} action`).toBeInstanceOf(HTMLButtonElement);
    return button!;
  }
  function cell(node: HTMLElement, metric: string, side: "baseline" | "current" | "delta") {
    const row = node.querySelector(`.enemy-comparison tr[data-metric="${metric}"]`)!;
    return row.querySelector(`td[data-side="${side}"]`)?.textContent?.trim() ?? "";
  }
  function compare(a: EnemyStat, b: EnemyStat) {
    const node = render([a, b]);
    action(node, "pin").click();
    pick(node.querySelector("select")!, 1);
    return node;
  }

  it("keeps the resistance table and reading link on the checked selection even with a pinned phase", () => {
    const phase: EnemyStat = { ...second, variant_id: "phase:er:npc:2",
      encounter: { ...second.encounter!, basis: "phase_record", instance_count: null } };
    const creature: EnemyStat = { ...linked, variant_id: "npc:124", phase: null,
      encounter: { ...linked.encounter!, member_id: "er:npc:3", member_type: "creature" } };
    const node = render([first, phase, creature, { ...phase, variant_id: "phase:er:npc:4" }], undefined, entry,
      { member: "er:npc:2", variant: phase.variant_id });
    const selector = node.querySelector("select")!;
    const link = enemyDirectoryLink(node, "build", new AbortController().signal)!;
    expect(selector.selectedIndex).toBe(1);
    expect(enemyLocation(node, "build")).toEqual({ enemy: "er:npc:2", variant: "phase:er:npc:2", edition: "build" });
    expect(link.hidden).toBe(false);
    expect(link.textContent).toBe("首领抗性表");
    expect(link.hash).toBe("#/boss-resistances?forms=er%3Anpc%3A2&edition=build");
    action(node, "pin").click();
    pick(selector, 2);
    expect(enemyLocation(node, "build")).toEqual({ enemy: "er:npc:3", variant: "npc:124", edition: "build" });
    expect(link.textContent).toBe("敌人抗性表");
    expect(link.hash).toBe("#/boss-resistances?forms=er%3Anpc%3A3&edition=build&member_type=creature&variant=npc%3A124");
    pick(selector, 3);
    expect(enemyLocation(node, "build")).toBeUndefined();
    expect(link.hidden).toBe(true);
    expect(link.hasAttribute("href")).toBe(false);
    pick(selector, 0);
    expect(link.hidden).toBe(false);
    expect(enemyLocation(node, "build")).toEqual({ enemy: "er:npc:2", variant: "npc:123", edition: "build" });
    expect(link.hash).toBe("#/boss-resistances?forms=er%3Anpc%3A2&edition=build");
  });

  const opening = { ...first, damage_negation: {
    physical: 0, strike: -10.5, slash: -10.5, pierce: 0, magic: 30, fire: -20, lightning: 10, holy: 30,
  } };
  const finale = { ...second, damage_negation: {
    physical: 10, strike: -5, slash: 20, pierce: 15, magic: 10, fire: 0, lightning: 0, holy: 15,
  } };
  const negation = (node: HTMLElement) =>
    [...node.querySelectorAll(".enemy-negation dd")].map(dd => dd.textContent);

  it("shows signed negation once per type through selection, pinning and clearing", () => {
    const node = render([opening, finale]);
    const initial = ["0%", "-10.5%", "-10.5%", "0%", "+30%", "-20%", "+10%", "+30%"];
    expect(negation(node)).toEqual(initial);
    expect(node.querySelector(".enemy-summary")).toBeNull();
    const phase = node.querySelector("select")!;
    pick(phase, 1);
    expect(negation(node)).toEqual(["+10%", "-5%", "+20%", "+15%", "+10%", "0%", "0%", "+15%"]);
    action(node, "pin").click();
    pick(phase, 0);
    expect(node.querySelector(".enemy-summary")).toBeNull();
    expect(node.textContent).not.toMatch(/最低项|物理基础减免|元素基础减免/);
    expect(node.querySelectorAll("tr[data-metric]")).toHaveLength(17);
    expect(cell(node, "strike", "delta")).toBe("-5.5 个百分点");
    expect(cell(node, "fire", "delta")).toBe("-20 个百分点");
    expect([...node.querySelectorAll("caption")].map(el => el.textContent))
      .toEqual(["数值", "伤害减免", "异常抗性阈值"]);
    for (const head of node.querySelectorAll("thead")) {
      expect([...head.querySelectorAll('th[scope="col"]')].map(th => th.textContent))
        .toEqual(["指标", "基准 第二阶段 · 周目 0 · 单人", "当前 第一阶段 · 周目 0 · 单人", "差值"]);
      expect([...head.querySelectorAll("small")].map(el => el.textContent))
        .toEqual(["第二阶段 · 周目 0 · 单人", "第一阶段 · 周目 0 · 单人"]);
    }
    action(node, "clear").click();
    expect(negation(node)).toEqual(initial);
  });

  it("keeps record numbers in every compact column heading when both phases have the same name", () => {
    const node = compare(first, { ...second, phase: first.phase });
    const headers = node.querySelectorAll("thead");
    expect(headers).toHaveLength(3);
    for (const head of headers) {
      expect([...head.querySelectorAll('[role="columnheader"] small')].map(name => name.textContent))
        .toEqual(["第一阶段 · 本体 · 周目 0 · 单人 · 记录 1", "第一阶段 · 本体 · 周目 0 · 单人 · 记录 2"]);
      expect([...head.querySelectorAll("th span")].map(side => side.textContent)).toEqual(["基准", "当前"]);
    }
    expect(node.querySelector("[data-side=delta]")).toBeNull();
  });

  it("keeps tied damage types in their own rows with their signed changes", () => {
    setLocale("en", false);
    try {
      const node = compare(opening, { ...finale, damage_negation: { ...finale.damage_negation, slash: -5 } });
      expect(cell(node, "strike", "current")).toBe("-5%");
      expect(cell(node, "slash", "current")).toBe("-5%");
      expect(node.querySelector(".enemy-summary")).toBeNull();
      expect(cell(node, "slash", "delta")).toBe("+5.5 pp");
    } finally { setLocale("zh", false); }
  });

  it("keeps disjoint families independent when neither record covers both", () => {
    const node = compare({ ...opening, damage_negation: { physical: 0, slash: 0, pierce: 0, strike: -10 } },
      { ...finale, damage_negation: { magic: 0, lightning: 0, holy: 20, fire: -30 } });
    expect(cell(node, "strike", "baseline")).toBe("-10%");
    expect(cell(node, "strike", "current")).toBe("暂无数据");
    expect(cell(node, "fire", "baseline")).toBe("暂无数据");
    expect(cell(node, "fire", "current")).toBe("-30%");
    expect(node.querySelector('[data-metric="strike"] [data-side="delta"]')).toBeNull();
  });

  it("retains zeroes and repeated values while leaving incomplete or non-finite readings unknown", () => {
    const node = render([{ ...first, damage_negation: {
      physical: 0, strike: 0, slash: 0, pierce: 0, magic: NaN, fire: -25, lightning: -25, holy: Infinity,
    } }]);
    expect(negation(node)).toEqual(["0%", "0%", "0%", "0%", "暂无数据", "-25%", "-25%", "暂无数据"]);
    const partial = compare(opening, { ...finale, damage_negation: { strike: null, slash: 12, pierce: -5, holy: 0 } });
    expect(cell(partial, "strike", "delta")).toBe("—");
    expect(cell(partial, "slash", "delta")).toBe("+22.5 个百分点");
    expect(cell(partial, "pierce", "delta")).toBe("-5 个百分点");
  });

  it("requires matching parameter evidence per side and never borrows it from a health bar or another version", () => {
    for (const source_refs of [
      [], opening.source_refs.slice(0, 1), [{ source_id: "local_regulation", game_version: "1.17" }],
      [{ source_id: "local_regulation", kind: "opinion" as const, game_version: "1.17.1" }],
    ]) {
      const node = compare(opening, { ...finale, source_refs });
      expect(node.querySelector('[data-sources="baseline"]')?.textContent).toContain("游戏基础参数");
      expect(node.querySelector('[data-sources="current"]')?.textContent).not.toContain("游戏基础参数");
      expect(node.querySelector("[data-side=delta]")).toBeNull();
      expect(cell(node, "strike", "current")).toBe("-5%");
    }
  });

  it("uses the full version for evidence and keeps the selected record local to each card", () => {
    const version = "convergence-2.1/regulation-17";
    const section = (game_version: string) => renderDetailSection({
      kind: "enemy", availability: "partial", context: { game_version, context: "pve" }, source_refs: [],
      data: { projection_version: "p10-enemy-v1", stats: [{ ...finale, source_refs: [
        { source_id: "review", kind: "fact", game_version: version, url: "https://review.example/ref" },
      ] }] },
    }, entry);
    const original = render([opening]);
    const mod = section(version);
    expect(section("convergence-2.1/regulation-18").querySelector(".enemy-sources a")).toBeNull();
    expect(mod.querySelector(".enemy-sources a")?.getAttribute("href")).toBe("https://review.example/ref");
    expect(mod.querySelector('[data-metric="fire"] dd')?.textContent).toBe("0%");
    expect(original.querySelector('[data-metric="fire"] dd')?.textContent).toBe("-20%");
  });

  it("keeps side-by-side values when phase transition effects are unverified", () => {
    setLocale("en", false);
    try {
      const encounter = { ...linked.encounter!, basis: "phase_record" as const, instance_count: null };
      const row = { encounter, variant_id: "phase:" + encounter.member_id };
      const node = compare({ ...opening, ...row }, { ...finale, ...row });
      expect(node.querySelector(".enemy-summary")).toBeNull();
      expect(cell(node, "strike", "baseline")).toBe("-10.5%");
      expect(cell(node, "fire", "current")).toBe("0%");
      expect(node.textContent).toContain("Transition modifiers are unverified.");
      expect(node.textContent).not.toMatch(/lowest types changed|[\u4e00-\u9fff]|→/);
      expect(node.querySelector("[data-side=delta]")).toBeNull();
    } finally { setLocale("zh", false); }
  });

  it.each([
    ["zh", "阶段与形态", "第一阶段 · 本体 · 周目 0 · 单人 · 记录 ", "第二阶段", "周目 0 · 单人", "点"],
    ["en", "Phase / Form", "Phase 1 · Base game · Cycle 0 · Solo · Record ", "Phase 2", "Cycle 0 · Solo", "pts"],
  ] as const)("distinguishes members with the same phase in one stable selector in %s", (locale, phase, caption, secondPhase, mode, unit) => {
    setLocale(locale, false);
    const other = { ...first, hp: 123, encounter: { ...first.encounter!, member_id: "er:npc:3" } };
    const node = render([first, second, other]);
    document.body.append(node);
    try {
      const select = node.querySelector("select")!;
      expect([...node.querySelectorAll(".enemy-control > span")].map(el => el.textContent)).toEqual([phase]);
      const labels = [caption + "1", secondPhase + " · " + mode, caption + "2"];
      expect([...select.options].map(option => option.textContent)).toEqual(labels);
      select.focus();
      pick(select, 1);
      expect(document.activeElement).toBe(select);
      expect(select.options[select.selectedIndex]?.textContent).toBe(labels[1]);
      expect(node.querySelector(".enemy-current-phase")?.textContent).toBe(secondPhase);
      action(node, "pin").click();
      select.focus();
      pick(select, 2);
      expect(document.activeElement).toBe(select);
      expect(select.options[select.selectedIndex]?.textContent).toBe(labels[2]);
      expect(node.querySelectorAll("select")).toHaveLength(1);
      expect(cell(node, "hp", "current")).toBe("123 HP");
      expect(cell(node, "poison", "baseline")).toBe("749 " + unit);
      expect(cell(node, "poison", "current")).toBe("999 " + unit);
      expect(cell(node, "poison", "delta")).toBe("");
      pick(select, 0);
      expect(cell(node, "hp", "current")).toBe("0 HP");
      expect(select.options[select.selectedIndex]?.textContent).toBe(labels[0]);
      pick(select, 1);
      expect(action(node, "pin").getAttribute("aria-disabled")).toBe("true");
      expect(node.outerHTML).not.toMatch(/er:npc|npc:123|boss_phase_/);
    } finally {
      node.remove();
      setLocale("zh", false);
    }
  });

  it("keeps the direct phase selector when each linked member has just one phase", () => {
    const node = render([first, { ...second, encounter: { ...second.encounter!, member_id: "er:npc:3" } }]);
    const selector = node.querySelector("select")!;
    expect(node.querySelectorAll("select")).toHaveLength(1);
    expect(node.querySelector(".enemy-control > span")?.textContent).toBe("阶段与形态");
    expect([...selector.options].map(option => option.textContent))
      .toEqual(["第一阶段 · 周目 0 · 单人", "第二阶段 · 周目 0 · 单人"]);
    pick(selector, 1);
    expect(node.querySelector(".enemy-current-phase")?.textContent).toBe("第二阶段");
  });

  it.each(["zh", "en"] as const)("keeps distinct member names with their verified phase in %s", locale => {
    setLocale(locale, false);
    try {
      const stage = (id: string, phase: string, name: string): EnemyStat => ({
        ...linked, phase, variant_id: "phase:" + id, encounter: { ...linked.encounter!,
          member_id: id, name_zh: name, name_en: name, basis: "phase_record", instance_count: null },
      });
      const node = render([
        stage("er:npc:3", "blade_of_miquella", "Blade"),
        stage("er:npc:4", "goddess_of_rot", "Goddess"),
      ]);
      const select = node.querySelector("select")!;
      for (const index of [0, 1, 0]) {
        pick(select, index);
        const phase = node.querySelector(".enemy-current-phase")!.textContent;
        expect([...select.options].filter(option => option.selected).map(option => option.text)).toEqual([phase]);
        expect(node.querySelector(".enemy-scope")?.textContent).toContain(phase);
        expect(node.querySelector(".enemy-binding strong")?.textContent).toBe(index ? "Goddess" : "Blade");
      }
      action(node, "pin").click();
      pick(select, 1);
      expect(node.querySelector(".enemy-comparison__baseline")?.textContent).toContain(select.options[0]!.text);
      expect(node.querySelector(".enemy-comparison__current")?.textContent).toContain(select.options[1]!.text);
    } finally { setLocale("zh", false); }
  });

  it("matches single-card metric keys and source roles to the selected comparison sides", () => {
    const node = render([first, second]);
    const keys = (host: HTMLElement, selector: string) =>
      [...host.querySelectorAll<HTMLElement>(selector)].map(row => row.dataset.metric);
    const single = ".enemy-card .detail-stat[data-metric]";
    const metrics = keys(node, single);
    expect(new Set(metrics).size).toBe(17);
    expect(keys(render([first]), single)).toEqual(metrics);
    expect(node.querySelector('[data-metric="bleed"] dd')?.textContent).toBe("0 点");
    expect(node.querySelector('[data-metric="madness"] dd')?.textContent).toBe("—");
    const sources = ".enemy-card > details.enemy-sources";
    const baseline = node.querySelector(sources);
    expect(baseline).not.toBeNull();
    action(node, "pin").click();
    pick(node.querySelector("select")!, 1);
    expect(keys(node, ".enemy-comparison tr[data-metric]")).toEqual(metrics);
    expect(node.querySelector("[data-sources=baseline] > details.enemy-sources")).toBe(baseline);
    const current = node.querySelector("[data-sources=current] > details.enemy-sources");
    expect(current).not.toBeNull();
    action(node, "clear").click();
    expect(node.querySelector(sources)).toBe(current);
    expect(keys(node, single)).toEqual(metrics);
    expect(node.querySelector('[data-metric="poison"] dd')?.textContent).toBe("749 点");
  });

  function readingSession(stats: EnemyStat[]) {
    const host = document.createElement("main");
    document.body.append(host);
    const detail = { ...fixtureEntryDetail("er:character:ranni"), entry };
    history.replaceState({}, "", "/ui/" + entryHash(entry.entity_id));
    let reading: ReturnType<typeof rememberReading> | undefined;
    function open(rows = stats) {
      reading?.dispose();
      host.replaceChildren(render(rows));
      reading = rememberReading(host, "eldenring", detail, history, location);
      return host;
    }
    return { open, save: () => reading!.save(), close() {
      reading?.dispose();
      host.remove();
      history.replaceState({}, "", "/ui/#/home");
      setLocale("zh", false);
    } };
  }

  it("opens the unique checked boss member without reindexing other forms or overriding the saved pair", () => {
    const variants: EnemyStat[] = [
      { ...first, hp: 100, phase: "promised_consort", encounter: {
        ...first.encounter!, is_dlc: true, name_zh: "“约定之王”拉塔恩",
      } },
      { ...first, hp: 200, phase: "starscourge", encounter: {
        ...first.encounter!, member_id: entry.entity_id, name_zh: "“碎星”拉塔恩",
      } },
      { ...first, hp: 300, phase: "consort_of_miquella", encounter: {
        ...first.encounter!, member_id: "er:npc:3", is_dlc: true, name_zh: "“米凯拉的王”拉塔恩",
      } },
    ];
    const session = readingSession(variants);
    try {
      const node = session.open();
      const select = () => node.querySelector("select")!;
      expect([...select().options].map(o => o.textContent)).toEqual([
        "“约定之王”拉塔恩 · DLC · 周目 0 · 单人", "“碎星”拉塔恩 · 周目 0 · 单人", "“米凯拉的王”拉塔恩 · DLC · 周目 0 · 单人",
      ]);
      expect(select().value).toBe("1");
      expect(node.querySelector(".enemy-base dd")?.textContent).toBe("200 HP");
      expect(node.querySelector(".enemy-binding")?.textContent).toContain("本体");
      action(node, "pin").click();
      pick(select(), 0);
      expect(cell(node, "hp", "baseline")).toBe("200 HP");
      expect(cell(node, "hp", "current")).toBe("100 HP");
      action(node, "pin").click();
      pick(select(), 2);
      session.save();
      session.open();
      expect(select().value).toBe("2");
      expect(cell(node, "hp", "baseline")).toBe("100 HP");
      expect(cell(node, "hp", "current")).toBe("300 HP");
      action(node, "clear").click();
      pick(select(), 0);
      session.save();
      session.open();
      expect(select().value).toBe("0");
      expect(node.querySelector(".enemy-base dd")?.textContent).toBe("100 HP");
    } finally { session.close(); }
  });

  it("matches a repeated boss title by member rather than by name or position", () => {
    const same = { ...first, phase: null, encounter: { ...first.encounter!, name_zh: "神兽舞狮", is_dlc: true } };
    const node = render([same, { ...same, hp: 190, encounter: { ...same.encounter, member_id: entry.entity_id } }],
      undefined, { ...entry, is_dlc: true });
    const selector = node.querySelector("select")!;
    expect(selector.selectedIndex).toBe(1);
    expect(selector.selectedOptions[0]?.textContent).toBe("神兽舞狮 · DLC · 周目 0 · 单人 · 记录 1");
    expect(node.querySelector(".enemy-base dd")?.textContent).toBe("190 HP");
    pick(selector, 0);
    expect(selector.options[selector.selectedIndex]?.textContent).toBe("神兽舞狮 · DLC · 周目 0 · 单人 · 记录 2");
    expect(node.querySelector(".enemy-base dd")?.textContent).toBe("0 HP");
  });

  it("retains the first option for an unverified, ambiguous or non-boss member", () => {
    const match = { ...second, hp: 123, encounter: { ...second.encounter!, member_id: entry.entity_id } };
    for (const rows of [
      [first, { ...match, source_refs: [] }],
      [first, { ...match, encounter: { ...match.encounter, game_version: "1.10" } }],
      [first, { ...match, encounter: { ...match.encounter, is_dlc: true } }],
      [first, { ...match, encounter: { ...match.encounter, member_type: "creature" as const } }],
      [first, match, { ...match, hp: 250, cycle: 2 }],
    ]) {
      const node = render(rows);
      expect(node.querySelector("select")?.value).toBe("0");
      expect(node.querySelector(".enemy-base dd")?.textContent).toBe("0 HP");
    }
  });

  it.each(["only", "single", "baseline", "current", "both"])("restores the matching %s source panels", mode => {
    const session = readingSession(mode === "only" ? [first] : [first, second]);
    try {
      const node = session.open();
      if (mode !== "only") {
        if (mode !== "single") action(node, "pin").click();
        pick(node.querySelector("select")!, 1);
      }
      const sources = () => [...node.querySelectorAll<HTMLDetailsElement>(".enemy-sources")];
      const expected = mode === "only" || mode === "single" ? [true] : [mode !== "current", mode !== "baseline"];
      expect(sources()).toHaveLength(expected.length);
      sources().forEach((source, i) => { source.open = expected[i]!; });
      session.save();
      setLocale("en", false);
      session.open();
      expect(sources().map(source => source.open)).toEqual(expected);
      session.open([{ ...first, phase: "boss_phase_3" }]);
      expect(sources().map(source => source.open)).toEqual([false]);
    } finally { session.close(); }
  });

  it.each(["single", "baseline", "current"])("persists %s evidence before an immediate history traversal", mode => {
    const session = readingSession([first, second]);
    try {
      const node = session.open();
      if (mode !== "single") {
        action(node, "pin").click();
        pick(node.querySelector("select")!, 1);
      }
      const selector = (mode === "single" ? ".enemy-card" : `[data-sources=${mode}]`) + " > details.enemy-sources";
      for (const open of [true, false]) {
        window.dispatchEvent(new Event("scroll"));
        const source = node.querySelector<HTMLDetailsElement>(selector)!;
        source.open = open;
        source.dispatchEvent(new Event("toggle"));
        expect(history.state.reading.enemySources).toEqual(open ? [mode] : []);
        session.open();
        expect(node.querySelector<HTMLDetailsElement>(selector)?.open).toBe(open);
      }
    } finally { session.close(); }
  });

  it("replays both members after a language switch, and remembers replacement and clearing immediately", () => {
    const session = readingSession([first, second]);
    try {
      const node = session.open();
      action(node, "pin").click();
      const select = node.querySelector("select")!;
      select.focus();
      pick(select, 1);
      session.save();
      setLocale("en", false);
      session.open();
      expect(node.querySelectorAll("tr[data-metric]")).toHaveLength(17);
      expect(cell(node, "poison", "baseline")).toBe("999 pts");
      expect(cell(node, "poison", "current")).toBe("749 pts");
      expect(document.activeElement).toBe(node.querySelector("select"));
      expect(JSON.stringify(history.state)).not.toMatch(/Gatekeeper|749|999|m15_00/);
      expect(node.outerHTML).not.toMatch(/npc:123|er:npc|m15_00/);
      action(node, "pin").click();
      session.open();
      expect(action(node, "pin").getAttribute("aria-disabled")).toBe("true");
      expect(node.querySelector(".enemy-comparison")).toBeNull();
      pick(node.querySelector("select")!, 0);
      expect(cell(node, "poison", "baseline")).toBe("749 pts");
      action(node, "clear").click();
      session.open();
      expect(action(node, "clear").hidden).toBe(true);
      expect(node.querySelector(".enemy-comparison")).toBeNull();
      expect(node.querySelector("select")!.value).toBe("0");
    } finally { session.close(); }
  });

  it("does not reuse a baseline for a different member with the same name, variant and phase", () => {
    const other = { ...first, hp: 123, encounter: { ...first.encounter!, member_id: "er:npc:3" } };
    const replacement = { ...first, hp: 456, encounter: { ...first.encounter!, member_id: "er:npc:4" } };
    const session = readingSession([first, other]);
    try {
      const node = session.open();
      action(node, "pin").click();
      pick(node.querySelector("select")!, 1);
      session.save();
      session.open([replacement, other]);
      expect(action(node, "clear").hidden).toBe(true);
      expect(node.querySelector("select")!.value).toBe("1");
      session.open([first, replacement]);
      expect(action(node, "clear").hidden).toBe(true);
      expect(node.querySelector("select")!.value).toBe("0");
      session.open();
      expect(cell(node, "hp", "current")).toBe("123 HP");
    } finally { session.close(); }
  });

  it("requires one exact option and the checked phase identity before restoring a pin", () => {
    const other = { ...first, hp: 123, encounter: { ...first.encounter!, member_id: "er:npc:3" } };
    const session = readingSession([first, second, other]);
    try {
      const node = session.open();
      pick(node.querySelector("select")!, 1);
      action(node, "pin").click();
      pick(node.querySelector("select")!, 2);
      session.save();
      const saved = history.state.reading;
      expect(saved.enemyView.baseline.choices).toEqual(["1"]);
      expect(saved.enemy).toEqual(["2"]);
      session.open();
      expect(cell(node, "poison", "baseline")).toBe("749 点");
      expect(cell(node, "hp", "current")).toBe("123 HP");
      for (const choices of [[], ["0"], ["2"], ["3"], ["0", "1"], ["0", "3"], ["0", "1", "0"], [1], [0, 1], null]) {
        const enemyView = { ...saved.enemyView, baseline: { ...saved.enemyView.baseline, choices } };
        history.replaceState({ reading: { ...saved, enemyView } }, "");
        session.open();
        expect(action(node, "clear").hidden).toBe(true);
        expect(node.querySelector("select")!.value).toBe("2");
        expect(node.querySelector(".enemy-base dd")?.textContent).toBe("123 HP");
        expect(node.querySelectorAll("select")).toHaveLength(1);
      }
    } finally { session.close(); }
  });

  it("does not persist a comparison without checked member identities", () => {
    const session = readingSession([stat, { ...stat, phase: "boss_phase_2" }]);
    try {
      const node = session.open();
      action(node, "pin").click();
      pick(node.querySelector("select")!, 1);
      expect(node.querySelector(".enemy-comparison")).not.toBeNull();
      session.save();
      session.open();
      expect(action(node, "clear").hidden).toBe(true);
    } finally { session.close(); }
  });

  it("offers no comparison for a single readable row or an unsupported projection", () => {
    const unsupported = { ...second, value_scope: "future" } as unknown as EnemyStat;
    for (const node of [render([first]), render([first, unsupported]), render([first, second], "future")]) {
      expect(node.querySelector("[data-enemy-action], .enemy-comparison")).toBeNull();
    }
  });

  it("pins, replaces and clears the baseline without duplicating the selected record", () => {
    const node = render([first, second]);
    const select = node.querySelector("select")!;
    action(node, "pin").click();
    expect(node.querySelectorAll(".enemy-card")).toHaveLength(1);
    expect(node.querySelector(".enemy-comparison")).toBeNull();
    pick(select, 1);
    expect(node.querySelector(".enemy-comparison__baseline")?.textContent).toContain("第一阶段");
    expect(node.querySelector(".enemy-comparison__current")?.textContent).toContain("第二阶段");
    expect(cell(node, "physical", "baseline")).toBe("0%");
    expect(cell(node, "physical", "current")).toBe("+12.5%");
    expect(cell(node, "physical", "delta")).toMatch(/^\+12\.5\s*个百分点$/);
    expect(cell(node, "poison", "baseline")).toBe("999 点");
    expect(cell(node, "poison", "delta")).toBe("-250 点");
    expect(cell(node, "bleed", "delta")).toBe("+40 点");
    expect(cell(node, "fire", "baseline")).toBe("暂无数据");
    expect(cell(node, "fire", "current")).toBe("0%");
    expect(cell(node, "fire", "delta")).not.toMatch(/\d/);
    action(node, "pin").click();
    expect(node.querySelector(".enemy-comparison")).toBeNull();
    expect(node.querySelectorAll(".enemy-card")).toHaveLength(1);
    expect(node.querySelector(".enemy-card")?.textContent).toContain("749 点");
    pick(select, 0);
    expect(cell(node, "physical", "delta")).toMatch(/^-12\.5\s*个百分点$/);
    expect(cell(node, "poison", "delta")).toBe("+250 点");
    action(node, "clear").click();
    expect(node.querySelector(".enemy-comparison")).toBeNull();
    expect(node.querySelector(".enemy-card")?.textContent).toContain("999 点");
    pick(select, 1);
    expect(node.querySelector(".enemy-comparison")).toBeNull();
    expect(node.querySelector(".enemy-card")?.textContent).toContain("749 点");
  });

  it.each<[string, Partial<EnemyStat>, string]>([
    ["missing cycle", { cycle: null }, "周目"],
    ["unspecified phase", { phase: null }, "阶段"],
    ["unrecognised phase", { phase: "not_an_approved_phase" }, "阶段"],
    ["duplicate phase", { phase: first.phase }, "阶段"],
    ["unverified multiplayer", { limitations: ["multiplayer_unverified"] }, "参与条件"],
    ["different cycle", { cycle: 1 }, "周目"],
    ["different play mode", { multiplayer: "coop" }, "参与条件"],
    ["different region", { regions: ["m12"] }, "区域"],
    ["unverified area effects", { limitations: ["region_effects_unverified"] }, "区域"],
    ["unverified combat modifiers", { limitations: ["dynamic_effects_unverified"] }, "战斗修正"],
    ["missing local parameters", { source_refs: linked.source_refs.slice(0, 1) }, "遭遇"],
    ["stale encounter", { encounter: { ...linked.encounter!, game_version: "1.10" } }, "遭遇"],
    ["multiple instances", { encounter: { ...linked.encounter!, instance_count: 2 } }, "遭遇"],
    ["different content", { encounter: { ...linked.encounter!, is_dlc: true } }, "遭遇"],
    ["different base record", { variant_id: "npc:124" }, "遭遇"],
  ])("shows both values and explains why a delta is unavailable for %s", (_, change, reason) => {
    const node = compare(first, { ...second, ...change });
    expect(node.querySelector(".enemy-comparison__reasons li")?.textContent).toContain(reason);
    expect(cell(node, "physical", "baseline")).toBe("0%");
    expect(cell(node, "physical", "current")).toBe("+12.5%");
    expect(cell(node, "poison", "baseline")).toBe("999 点");
    expect(cell(node, "poison", "current")).toBe("749 点");
    expect(node.querySelector('.enemy-comparison td[data-side="delta"]')).toBeNull();
  });

  it.each([[], ["   "], ["m12", "m14"]].map(regions => ({ regions })))(
    "rejects matching but ambiguous area lists $regions", ({ regions }) => {
      const node = compare({ ...first, regions }, { ...second, regions });
      expect(node.querySelector(".enemy-comparison__reasons")?.textContent).toContain("区域");
      expect(node.querySelector('td[data-side="delta"]')).toBeNull();
    },
  );

  it("does not equate two unknown conditions or subtract a shared health pool", () => {
    const unknown = compare(linked, { ...linked, phase: "boss_phase_2" });
    expect(unknown.querySelector(".enemy-comparison__reasons")?.textContent).toContain("周目与参与条件尚未核实");
    expect(unknown.querySelector('td[data-side="delta"]')).toBeNull();
    const shared = compare({ ...first, hp_shared: true, hp: 300 }, { ...second, hp_shared: true, hp: 300 });
    expect(cell(shared, "hp", "baseline")).toBe("300 HP");
    expect(cell(shared, "hp", "current")).toBe("300 HP");
    expect(cell(shared, "hp", "delta")).toBe("—");
    expect(cell(shared, "stance", "delta")).toBe("0 点");
  });

  it("never subtracts explicit immunity or unknown values even when other metrics are comparable", () => {
    const source_refs: EnemyStat["source_refs"] = [...first.source_refs,
      { source_id: "review", kind: "fact", game_version: "1.17.1", url: "https://review.example/ref" }];
    const node = compare({ ...first, source_refs }, { ...second, source_refs, resistances: {
      ...second.resistances, sleep: { state: "known", threshold: 999 }, madness: { state: "known", threshold: 0 },
    } });
    expect(cell(node, "poison", "delta")).toBe("-250 点");
    expect(cell(node, "sleep", "baseline")).toBe("免疫");
    expect(cell(node, "sleep", "current")).toBe("999 点");
    expect(cell(node, "madness", "baseline")).toBe("—");
    expect(cell(node, "madness", "current")).toBe("0 点");
    for (const metric of ["sleep", "madness"]) {
      expect(cell(node, metric, "delta")).toBe("—");
    }
  });

  it("keeps disabled thresholds visible but out of rankings and pinned differences", () => {
    const record: EnemyStat = { ...first, disabled_statuses: ["bleed", "poison"], resistances: {
      ...first.resistances, frost: { state: "known", threshold: 10 }, scarlet_rot: { state: "known", threshold: 15 },
      sleep: { state: "known", threshold: 20 }, madness: { state: "known", threshold: 25 },
      death_blight: { state: "known", threshold: 30 },
    } };
    const low = (node: HTMLElement) => [...node.querySelectorAll<HTMLElement>(".enemy-resistance .enemy-lowest")]
      .map(row => row.dataset.metric);
    const card = render([record]);
    expect(card.querySelector('[data-metric="bleed"] dd')?.textContent).toBe("0");
    expect(card.querySelector('[data-metric="poison"] dd')?.textContent).toBe("999");
    expect(card.textContent).not.toContain("停用");
    const unknown = render([{ ...record, disabled_statuses: ["madness"], resistances: {
      ...record.resistances, madness: { state: "unknown", threshold: null },
    } }]);
    expect(unknown.querySelector('[data-metric="madness"] dd')?.textContent).toBe("—");
    expect(low(card)).toEqual(["frost"]);
    expect(low(render([{ ...record, limitations: ["equipped_defences_unverified"] }]))).toEqual([]);
    const stale = render([{ ...record, source_refs: first.source_refs.slice(0, 1) }]);
    expect(stale.textContent).not.toContain("停用");
    expect(stale.querySelector('[data-metric="poison"] dd')?.textContent).toBe("999 点");
    expect(low(stale)).toEqual([]);
    const node = compare(record, { ...second, resistances: { ...second.resistances, frost: { state: "known", threshold: 20 } } });
    expect(cell(node, "poison", "baseline")).toBe("999");
    expect(cell(node, "poison", "current")).toBe("749 点");
    expect(cell(node, "poison", "delta")).toBe("—");
    expect(cell(node, "bleed", "delta")).toBe("—");
    expect(cell(node, "frost", "delta")).toBe("+10 点");
  });

  it("keeps repeated names, provenance and immunity evidence separate across members", () => {
    const node = compare(
      { ...first, phase: null, source_refs: [...first.source_refs,
        { source_id: "one", kind: "fact", game_version: "1.17.1", url: "https://one.example/ref" }] },
      { ...second, phase: null, encounter: { ...second.encounter!, member_id: "er:npc:3" },
        source_refs: [...second.source_refs,
          { source_id: "two", kind: "fact", game_version: "1.17.1", url: "https://two.example/ref" }],
        limitations: ["immunity_unverified"], resistances: { ...second.resistances, sleep: { state: "immune", threshold: null } } },
    );
    expect(node.querySelector(".enemy-comparison__baseline")?.textContent).toBe("基准 守门人 · 本体 · 周目 0 · 单人 · 记录 1");
    expect(node.querySelector(".enemy-comparison__current")?.textContent).toBe("当前 守门人 · 本体 · 周目 0 · 单人 · 记录 2");
    expect(node.querySelector(".enemy-comparison__reasons li")?.textContent?.trim()).toBeTruthy();
    for (const [side, host] of [["baseline", "one"], ["current", "two"]]) {
      const links = node.querySelectorAll<HTMLAnchorElement>(`[data-sources="${side}"] a`);
      expect([...links].map(a => a.href)).toEqual([`https://${host}.example/ref`]);
    }
    expect(cell(node, "physical", "delta")).not.toMatch(/\d/);
    expect(cell(node, "sleep", "baseline")).toBe("免疫");
    expect(cell(node, "sleep", "current")).toBe("免疫待核实");
    expect(cell(node, "sleep", "delta")).not.toMatch(/\d/);
    expect(cell(node, "madness", "baseline")).toBe("—");
    expect(node.outerHTML).not.toMatch(/er:npc|npc:123|m15_00/);
  });

  it("keeps the labelled English selector focused and comparison actions keyboard accessible", () => {
    setLocale("en", false);
    try {
      const node = render([first, second]);
      document.body.append(node);
      const select = node.querySelector("select")!;
      expect(select.closest("label")?.textContent).toContain("Phase / Form");
      const pin = action(node, "pin");
      expect(pin.tabIndex).toBe(0);
      pin.focus();
      expect(document.activeElement).toBe(pin);
      pin.click();
      select.focus();
      pick(select, 1);
      expect(document.activeElement).toBe(select);
      expect(node.querySelector(".enemy-comparison__baseline")?.textContent).toContain("Phase 1");
      expect(node.querySelector(".enemy-comparison__current")?.textContent).toContain("Phase 2");
      expect(cell(node, "physical", "delta")).toBe("+12.5 pp");
      expect(cell(node, "poison", "delta")).toBe("-250 pts");
      expect(node.textContent).not.toMatch(/[\u4e00-\u9fff]|boss_phase|er:npc|m15_00/);
      const clear = action(node, "clear");
      expect(clear.tabIndex).toBe(0);
      clear.focus();
      expect(document.activeElement).toBe(clear);
      clear.click();
      expect(node.querySelector(".enemy-comparison")).toBeNull();
    } finally {
      setLocale("zh", false);
    }
  });
});

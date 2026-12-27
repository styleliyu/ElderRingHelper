import { describe, expect, it } from "vitest";
import type { EnemyStat, EntryIdentity } from "../api/types";
import { setLocale } from "../i18n";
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
function render(stats = [stat], version = "p10-enemy-v1", identity: EntryIdentity = entry) {
  return renderDetailSection({ kind: "enemy", availability: "partial", context: { game_version: "1.17.1", context: "pve" },
    source_refs: [], data: { projection_version: version, stats } }, identity);
}
function pick(select: HTMLSelectElement, index: number) {
  select.selectedIndex = index;
  select.dispatchEvent(new Event("change"));
}

describe("enemy details", () => {
  it("shows boss evidence on a character article and switches repeated localized names without merging their stats", () => {
    const node = render([{ ...linked, phase: null }, { ...linked, phase: null, hp: 500, encounter: {
      ...linked.encounter!, member_id: "er:npc:3", instance_count: 2, is_dlc: true,
    } }], undefined, { ...entry, entity_type: "character", detail_kind: "character" });
    expect(node.textContent).toContain("Boss 数值与抗性");
    const select = node.querySelector("select")!;
    expect([...select.options].map(o => o.textContent)).toEqual(["守门人 · 记录 1", "守门人 · 记录 2"]);
    expect(node.querySelector(".enemy-binding")?.textContent).toContain("本体 · 血条记录");
    expect(node.textContent).not.toContain("多个实例");
    pick(select, 1);
    expect(node.textContent).toContain("500 HP");
    expect(node.querySelector(".enemy-binding")?.textContent).toContain("DLC · 血条记录");
    expect(node.textContent).toContain("多个实例共用这组参数");
    expect(node.outerHTML).not.toMatch(/er:npc|npc:123|m15_00|本体|遭遇 2/);
  });

  it("separates unlinked rows, keeps creature classification and does not infer immunity from a local health bar", () => {
    const node = render([stat, { ...linked, limitations: [], encounter: { ...linked.encounter!, member_type: "creature" } }],
      undefined, { ...entry, entity_type: "creature", detail_kind: "creature" });
    expect(node.textContent).toContain("敌人数值与抗性");
    expect(node.textContent).not.toContain("Boss");
    expect(node.textContent).toContain("催眠免疫待核实");
    expect(node.textContent).toContain("已核对血条事件、敌人实例与基础参数");
    const selector = node.querySelector("select")!;
    expect(selector.options.length).toBe(2);
    pick(selector, 1);
    expect(node.querySelector(".enemy-binding")).toBeNull();
    expect(node.textContent).not.toContain("守门人");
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
    expect(node.textContent).toContain("发狂暂无数据");
    expect(node.textContent).toContain("基础异常抗性阈值");
    expect(node.textContent).toContain("数值 999 保留为阈值");
    expect(node.textContent).not.toMatch(/npc:123|m15_00|boss_phase_1/);
    const labels = [...node.querySelectorAll("dt")].map(label => label.textContent);
    for (const removed of ["词条形态", "周目", "联机", "区域"]) expect(labels).not.toContain(removed);
    expect(node.querySelector(".mechanic-card dt")?.textContent).toBe("基础血量");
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
    expect([...select.options].map(option => option.textContent)).toEqual(["第一阶段 · 葛孚雷", "第二阶段 · 荷莱·露"]);
    expect(node.textContent).toContain("共用血量基础值");
    expect(node.textContent).toContain("不是进入该阶段时的剩余血量");
    select.value = "1";
    select.dispatchEvent(new Event("change"));
    expect(select.selectedOptions[0]?.textContent).toBe("第二阶段 · 荷莱·露");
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
    expect(statuses.textContent).toContain("冻伤暂无数据");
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
    const controls = () => [...node.querySelectorAll("select")];
    expect(controls().map(select => select.options.length)).toEqual([2, 2, 2, 2]);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("周目 0 · 单人");
    expect(node.querySelector(".enemy-sources a")?.getAttribute("href")).toBe("https://first.example/ref");
    expect(node.querySelector(".enemy-resistance")?.textContent).toContain("催眠免疫");
    expect(node.textContent).not.toContain("免疫待核实");
    pick(controls()[3]!, 1);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("周目 0 · 合作");
    expect(node.textContent).toContain("202 HP");
    expect(node.querySelector(".enemy-sources a")).toBeNull();
    expect(node.textContent).toContain("免疫待核实");
    pick(controls()[2]!, 1);
    expect(controls()).toHaveLength(3);
    expect(node.textContent).toContain("303 HP");
    expect(node.querySelector(".enemy-sources")?.textContent).toContain("游戏基础参数 · v1.17.1");
    pick(controls()[1]!, 1);
    expect(controls()).toHaveLength(2);
    expect(node.textContent).toContain("404 HP");
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("米凯拉的王拉塔恩 · PvE · 周目 3");
    expect(node.querySelector(".enemy-current-phase")?.textContent).toBe("米凯拉的王拉塔恩");
    expect(node.textContent).not.toContain("999");
    pick(controls()[0]!, 1);
    expect(controls()).toHaveLength(1);
    expect(node.querySelectorAll(".mechanic-card")).toHaveLength(1);
    expect(node.querySelector(".enemy-scope")?.textContent).toContain("碎星拉塔恩 · PvE · 周目未核实 · 联机条件未核实");
    expect(node.textContent).toContain("505 HP");
    expect(node.textContent).toContain("魔力-14%");
    expect(node.textContent).toContain("发狂24 点");
    expect(node.outerHTML).not.toMatch(/m12|m14|m60|npc:123|first\.example|米凯拉的王拉塔恩|游戏基础参数|404 HP/);
    pick(controls()[0]!, 0);
    expect(controls()).toHaveLength(4);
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
    expect(reported.textContent).toContain("发狂暂无数据");
  });

  it("keeps unresolved forms and unverified conditions readable in English without disclosing internal keys", () => {
    setLocale("en", false);
    try {
      const node = render([{ ...stat, phase: "not_named", regions: [], cycle: 2, multiplayer: "coop",
        limitations: ["cycle_unverified", "multiplayer_unverified", "repeat_proc_unverified", "immunity_unverified"] },
        { ...stat, phase: "base_serpent" }]);
      expect(node.textContent).toContain("Location unverified");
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
    expect(cell(node, "madness", "baseline")).toBe("暂无数据");
    expect(cell(node, "madness", "current")).toBe("0 点");
    for (const metric of ["sleep", "madness"]) {
      expect(cell(node, metric, "delta")).toBe("—");
    }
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
    expect(node.querySelector(".enemy-comparison__baseline")?.textContent).toContain("守门人 · 记录 1");
    expect(node.querySelector(".enemy-comparison__current")?.textContent).toContain("守门人 · 记录 2");
    expect(node.querySelector(".enemy-comparison__reasons li")?.textContent?.trim()).toBeTruthy();
    for (const [side, host] of [["baseline", "one"], ["current", "two"]]) {
      const links = node.querySelectorAll<HTMLAnchorElement>(`[data-sources="${side}"] a`);
      expect([...links].map(a => a.href)).toEqual([`https://${host}.example/ref`]);
    }
    expect(cell(node, "physical", "delta")).not.toMatch(/\d/);
    expect(cell(node, "sleep", "baseline")).toBe("免疫");
    expect(cell(node, "sleep", "current")).toBe("免疫待核实");
    expect(cell(node, "sleep", "delta")).not.toMatch(/\d/);
    expect(cell(node, "madness", "baseline")).toBe("暂无数据");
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

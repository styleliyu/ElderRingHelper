import { afterEach, describe, expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, ModItemFact } from "../api/types";
import { setLocale } from "../i18n";
import { guideFp } from "./guide-fp";

const dataset = "reforged-guide";
const wiki = "https://err.fandom.com/wiki/";
const revision = "2026-03-07 · r1234";
function fact(label_zh: string, label_en: string, value_zh: string, value_en = value_zh): ModItemFact {
  return { label_zh, label_en, value_zh, value_en };
}

function sample(kind = "weapon") {
  const data = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  const weapon = kind === "weapon" || kind === "shield";
  const skill = kind === "skill";
  const name = skill ? "Sample Skill" : "Sample";
  data.build_id = "p5-" + "a".repeat(16);
  data.data_version = "sha256:" + "a".repeat(64);
  Object.assign(data.entry, {
    entity_type: kind, detail_kind: kind, subcategory: "mod_guide", name_en: name, name_zh: "示例",
    entity_id: "er:" + kind + ":reforged-guide-" + (skill ? "skill-sample-skill" : "sample"),
    availability: "available", verification_status: "reviewed",
  });
  data.mod_stats = { fp_cost: 460 };
  const box = skill ? "Weapon infobox · Unique Skill" : (weapon ? "Weapon" : "Spell") + " infobox · Acquisition · Information";
  data.mod_item = {
    summary_zh: "向前挥击。", summary_en: "Strike forward.",
    facts: [
      weapon ? fact("战技消耗 FP", "Skill FP cost", "460") : fact("消耗 FP", "FP cost", "460"),
      weapon ? fact("战技", "Skill", "示例战技", "Sample Skill")
        : skill ? fact("自带此战技", "Equipped by default", "示例", "Sample") : fact("记忆空格", "Slots", "1"),
    ],
    sources: [{ url: wiki + "Sample", locator: "ERR Wiki · Sample · " + box, revision }],
  };
  return data;
}

function mount(data = sample()) {
  const panel = guideFp(data, dataset)!;
  document.body.append(panel);
  const input = panel.querySelector("input")!;
  const output = panel.querySelector("output")!;
  const enter = (value: string) => {
    input.value = value;
    input.dispatchEvent(new Event("input"));
    return output.textContent;
  };
  return { panel, input, output, enter };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("listed Reforged FP costs", () => {
  it("starts closed and empty and computes a full additional cost for exact multiples", () => {
    const { panel, input, output, enter } = mount();
    expect(panel.matches("details:not([open])")).toBe(true);
    const summary = panel.querySelector("summary")!;
    expect(summary.textContent).toContain("战技次数");
    expect(summary.textContent).toContain("460 FP");
    summary.click();
    expect(panel.querySelector("label")!.control).toBe(input);
    expect(output.htmlFor.contains(input.id)).toBe(true);
    expect(output.textContent).toBe("");
    expect(input.value).toBe("");
    expect(panel.textContent).toContain("低强化减免、回蓝、精力或冷却");
    expect(enter("0")).toBe("最多 0 次 · 剩余 0 FP · 再用一次还差 460 FP");
    expect(enter("４５９")).toBe("最多 0 次 · 剩余 459 FP · 再用一次还差 1 FP");
    expect(enter("920")).toBe("最多 2 次 · 剩余 0 FP · 再用一次还差 460 FP");
    expect(enter("1000")).toBe("最多 2 次 · 剩余 80 FP · 再用一次还差 380 FP");
    panel.querySelector("button")!.click();
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("");
    expect(output.textContent).toBe("");
    enter("920");
    expect(mount().input.value).toBe("");
  });

  it("does not turn malformed or oversized input into a usable budget", () => {
    setLocale("en", false);
    const data = sample("sorcery");
    data.mod_item!.facts.push(fact("命中回蓝", "FP on hit", "命中回复 50 FP。", "Restore 50 FP on hit."));
    const { input, panel, enter } = mount(data);
    expect(panel.textContent).toContain("FP recovery");
    expect(enter("500")).toBe("Up to 1 cast · 40 FP left · 420 FP short of one more");
    for (const value of ["-1", "+2", "4.6", "4e2", "100 FP", "9007199254740992"]) {
      expect(enter(value)).toContain("whole number");
      expect(input.getAttribute("aria-invalid")).toBe("true");
    }
    expect(enter("")).toBe("");
    expect(input.hasAttribute("aria-invalid")).toBe(false);
    expect(enter("1380")).toContain("3 casts");
  });

  it.each(["weapon", "shield", "sorcery", "incantation", "skill"])("supports reviewed %s cards", kind => {
    expect(guideFp(sample(kind), dataset)).not.toBeNull();
  });

  it("checks the weapon and the named PvE skill together when a generic table is used", () => {
    const data = sample("skill");
    const sources = data.mod_item!.sources;
    sources[0]!.locator = "ERR Wiki · Sample · Weapon infobox";
    expect(guideFp(data, dataset)).toBeNull();
    sources.push({ url: wiki + "Skills", locator: "ERR Wiki · Skills · Sample Skill · PvE", revision });
    expect(guideFp(data, dataset)).not.toBeNull();
    sources.push({ ...sources[1]! });
    expect(guideFp(data, dataset)).toBeNull();
    sources.pop();
    sources[1]!.revision = "unknown";
    expect(guideFp(data, dataset)).toBeNull();
    sources[1]!.revision = revision;
    sources[1]!.locator = "ERR Wiki · Skills · Other · PvE";
    expect(guideFp(data, dataset)).toBeNull();
  });

  it("rejects ambiguous and nonpositive amounts even if the numeric projection looks usable", () => {
    for (const amount of ["0", "-4", "460.0", "460 ( - 100)", "(180 300)", "4 (+2)", "460 FP", "0460", "460 "]) {
      const data = sample();
      data.mod_item!.facts[0] = fact("战技消耗 FP", "Skill FP cost", amount);
      data.mod_stats!.fp_cost = Number(amount);
      expect(guideFp(data, dataset)).toBeNull();
    }
    for (const row of [fact("起手消耗 FP", "Initial FP cost", "20"), fact("召唤消耗 FP", "Summon FP", "20"),
      fact("消耗 FP", "FP cost", "460"), fact("战技消耗 FP", "Skill FP cost", "460"),
      fact("后续", "Follow-up", "120"), fact("持续消耗", "Upkeep", "3")]) {
      const data = sample();
      data.mod_item!.facts.push(row);
      expect(guideFp(data, dataset)).toBeNull();
    }
  });

  it("refuses missing or conflicting sources, review, identity, version and cost evidence", () => {
    expect(guideFp(sample(), "eldenring")).toBeNull();
    expect(guideFp(sample("spirit_ash"), dataset)).toBeNull();
    const changes: ((data: EntryDetailResponse) => void)[] = [
      d => { d.data_version = null; }, d => { d.build_id = "p5-" + "b".repeat(16); },
      d => { Object.assign(d.entry, { verification_status: "unverified" }); },
      d => { d.entry.availability = "partial"; }, d => { d.entry.subcategory = "base"; },
      d => { d.entry.entity_id = "er:weapon:reforged-guide-another"; },
      d => { d.sections.find(s => s.kind === "overview")!.availability = "error"; },
      d => { delete d.mod_stats; }, d => { d.mod_stats!.fp_cost = 46; },
      d => { d.mod_item!.facts[0]!.value_en = "45"; }, d => { d.mod_item!.facts[0]!.label_en = "FP cost"; },
      d => { d.mod_item!.facts[1]!.value_en = "Stone Fortress"; },
      d => { d.mod_item!.sources[0]!.url = wiki + "Other"; },
      d => { d.mod_item!.sources[0]!.revision = "unknown"; },
      d => { d.mod_item!.sources[0]!.revision = "2026-02-30 · r123"; },
      d => { d.mod_item!.sources.push({ ...d.mod_item!.sources[0]! }); },
      d => { d.mod_item!.summary_zh = "按住施法键可维持。"; },
      d => { d.mod_item!.summary_zh = "可接两段追击。"; },
      d => { d.mod_item!.summary_en = "Hold to keep firing."; },
      d => { d.mod_item!.summary_en = "Each extra attack costs 70 FP."; },
      d => { d.mod_item!.facts.push(fact("其他", "Notes", "每秒消耗 50 FP。", "Drains FP.")); },
      d => { d.mod_item!.facts.push(fact("命中回蓝", "FP on hit", "追加 1 次消耗 90 FP。", "Costs 90 FP.")); },
    ];
    changes.forEach((change, index) => {
      const data = sample();
      change(data);
      expect(guideFp(data, dataset), "case " + index).toBeNull();
    });
  });
});

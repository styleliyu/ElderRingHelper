import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DetailStat, EntryDetailResponse, EntryLinks, SkillLinkKind } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mechanics } from "./mechanic-evidence";
import { mountMechanicLinks } from "./mechanic-links";
import { renderDetailSection } from "./registry";

const ruleId = "er:mechanic:vanilla-weapon-scaling";
const first = "er:weapon:1000000";
const second = "er:weapon:9060000";
const chosen = "er:weapon:777";
const version = "1.17.1";
const ref = { source_id: "local_regulation", revision: "sha256:" + "a".repeat(64), game_version: version };
const stat: DetailStat = { game_version: version, context: "shared", affinity: "standard", upgrade_level: 0, source_refs: [ref] };

function detail(id: string) {
  const value = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  value.schema_version = "entry-detail-v1";
  value.profile = "local-full";
  value.build_id = "detail-build";
  value.data_version = "detail-source";
  const type = id === ruleId ? "mechanic" : "weapon";
  Object.assign(value.entry, { entity_id: id, entity_type: type, detail_kind: type, name_zh: "示例装备", name_en: "Example" });
  return value;
}

function mechanic() {
  const value = detail(ruleId);
  value.sections = [{
    kind: "mechanic", availability: "available", context: { context: "shared", game_version: version },
    source_refs: ["vanilla:TutorialBody:302000,402320", "vanilla:MenuValueTableParam:100..106"].map(source_id => ({
      source_id, kind: "fact", revision: version, game_version: version,
    })),
    data: { mode: "standard", dataset_id: "eldenring", evidence_level: "game_param",
      rules: [{ trigger: "测试触发", effect: "<b>测试限制</b>" }],
      thresholds: [..."SABCDE-"].map(label => ({ label, range_display: "test" })) },
  }];
  return value;
}

function weapon(id = first, configure: DetailStat = stat) {
  const value = detail(id);
  const replaceable = id !== second;
  const active = {
    entity_id: "er:skill:1", binding_kind: "built_in", slot_role: "default_active", is_default: true,
    is_replaceable: replaceable, resolution_status: "resolved", source_refs: [{ ...ref, kind: "fact" }],
  };
  const compatible = {
    entity_id: "er:skill:2", binding_kind: "ash_compatible", slot_role: "compatible_candidate",
    is_default: false, resolution_status: "resolved",
  };
  value.sections = [
    { kind: "weapon", availability: "available", context: {
      context: "shared", game_version: version, affinity: configure.affinity, upgrade_level: configure.upgrade_level,
    }, source_refs: [ref],
      data: { detail_kind: "weapon", equipment_type: "weapon", stats: [configure] } },
    { kind: "skill", availability: "available", context: { context: "shared" }, source_refs: [ref],
      data: { active_slot: {
        capacity: 1, state: "resolved", active_source: "default", is_replaceable: replaceable, default_skill: active,
        active_skill: active, compatible_candidates: replaceable ? [compatible] : [],
      } } },
  ];
  return value;
}

function links(id: string, kind: SkillLinkKind): EntryLinks {
  const compatible = kind === "ash_compatible";
  const available = id !== second || !compatible;
  const skill = compatible ? "er:skill:2" : "er:skill:1";
  return {
    dataset_id: "eldenring", build_id: "detail-build", entity_id: id, kind, direction: "out",
    availability: available ? "available" : "empty", total: Number(available), weapon_types: [1], next_cursor: null,
    items: available ? [{ id: skill, name: compatible ? "战吼" : "碎步", name_en: "Example skill", entity_type: "skill",
      weapon_type: 1, bindings: [{ edge_id: "binding", weapon_id: id, skill_id: skill, ash_id: compatible ? "er:gem:12" : null,
        source_kind: "equipment_binding", slot_role: compatible ? "compatible_candidate" : "default_active",
        replaceable: id !== second, replacement_basis: "slot", weapon_type: 1 }] }] : [],
  };
}

function mount(source: EntryDetailResponse, pages: EntryDetailResponse[], query?: URLSearchParams, enabled = true, dataset = "eldenring") {
  const api = new ApiClient({ datasetId: dataset });
  const load = vi.spyOn(api, "entryDetail").mockRejectedValue(new Error("Unexpected detail request"));
  for (const page of pages) load.mockResolvedValueOnce(page);
  const read = vi.spyOn(api, "entryLinks").mockImplementation(async (id, _, filter) => links(id, filter.kind));
  const root = document.createElement("div");
  root.innerHTML = source.entry.entity_type === "mechanic"
    ? '<section data-section-kind="mechanic"><ul class="mechanic-rule-list"></ul>'
      + '<div><table class="mechanic-threshold-table"></table></div></section>'
    : '<section data-section-kind="weapon"></section>';
  document.body.append(root);
  const abort = new AbortController();
  const actions = mountMechanicLinks(root, {
    api, detail: source, query, signal: abort.signal, linksAvailable: Promise.resolve(enabled),
  });
  return { root, read, load, actions, abort };
}

const settle = () => new Promise<void>(resolve => setTimeout(resolve, 0));

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("base game weapon rules", () => {
  it("keeps threshold labels distinct without duplicating full-width grades or empty related links", () => {
    const source = mechanic();
    const section = source.sections[0]!;
    section.data!.thresholds = ["S (Ｓ)", "S+ (Ｓ+)", "A（A）", "B (C)", "-", "S++"].map(label => ({ label, range_display: "0" }));
    section.data!.related_entities = [{ entity_id: "er:weapon:111" }];
    const rendered = renderDetailSection(section, source.entry, source.sections, "eldenring");
    expect([...rendered.querySelectorAll("tbody th")].map(item => item.textContent)).toEqual(["S", "S+", "A", "B (C)", "-", "S++"]);
    expect(rendered.querySelector("tbody td")?.textContent).toBe("0");
    expect(rendered.querySelector(".mechanic-related-list")).toBeNull();
    expect(rendered.textContent).not.toContain("er:weapon:");
  });

  it("keeps all twenty grades in descending reading order across both halves", () => {
    const source = mechanic();
    const section = source.sections[0]!;
    const grades = ["U", ...[..."SABCDE"].flatMap(letter => [letter + "+", letter, letter + "-"]), "-"];
    section.data!.thresholds = grades.map((label, index) => ({ label, range_display: String(19 - index) }));
    const rendered = renderDetailSection(section, source.entry, source.sections, "the-hollow-throne");
    expect(rendered.querySelectorAll(".mechanic-grades table")).toHaveLength(2);
    expect([...rendered.querySelectorAll("tbody th")].map(item => item.textContent)).toEqual(grades);
  });

  it.each([first, second])("leaves weapon %s free of duplicate rules and slot requests", async id => {
    const { root, load, read } = mount(weapon(id), [mechanic()]);
    await settle();
    expect(root.querySelector('[data-section-kind="weapon"]')!.childNodes).toHaveLength(0);
    expect(load).not.toHaveBeenCalled();
    expect(read).not.toHaveBeenCalled();
  });

  it("keeps the equip load link in sync without requesting scaling rules on a weapon", async () => {
    const config = { ...stat, weight: 3, projection_version: "p10-equipment-v1" };
    const source = weapon(first, config);
    source.entry.subcategory = "weapon";
    source.sections[0]!.context = { context: "shared", game_version: version };
    const loadRule = mechanics.find(item => item.id === "er:mechanic:vanilla-equip-load")!;
    const page = mechanic();
    page.entry.entity_id = loadRule.id;
    page.sections[0]!.source_refs = loadRule.sources.map(source_id => ({
      source_id, kind: "fact", revision: version, game_version: version,
    }));
    page.sections[0]!.data!.rules = Array.from({ length: loadRule.rules }, () => ({ title: "重量", description: "负重" }));
    const { root, load, read, actions } = mount(source, [page]);
    actions!.update({ ...config, affinity: "heavy", upgrade_level: 13 });
    await settle();
    expect(load.mock.calls.map(([id]) => id)).toEqual([loadRule.id]);
    expect(read).not.toHaveBeenCalled();
    expect(root.querySelector("details")).toBeNull();
    expect(root.querySelector(".mechanic-links__reason")).toBeNull();
    expect(root.textContent).not.toContain("武器参数");
    const link = root.querySelector<HTMLAnchorElement>(".mechanic-links--related a")!;
    expect(link.hash).toContain(entryHash(loadRule.id));
    expect(link.hash).toContain("from_affinity=heavy&from_upgrade=13");
    actions!.update({ ...config, game_version: "different" });
    expect(root.querySelector(".mechanic-links--related:not([hidden])")).toBeNull();
  });

  it("keeps verified replaceable and fixed skills on the mechanic article", async () => {
    const origin = new URLSearchParams({ from_weapon: first, from_affinity: "heavy", from_upgrade: "13" });
    const selected = weapon(first, { ...stat, affinity: "heavy", upgrade_level: 13 });
    const { root, load, read } = mount(mechanic(), [selected, weapon(second)], origin);
    await settle();
    expect(load.mock.calls.map(([id]) => id)).toEqual([first, second]);
    expect(read).toHaveBeenCalledTimes(4);
    const tools = root.querySelector<HTMLDetailsElement>(".mechanic-rule-list + div + details.mechanic-links:last-child")!;
    expect(tools.open).toBe(false);
    expect(tools.querySelector("summary")!.textContent).toBe("按补正查武器");
    tools.querySelector("summary")!.click();
    expect(tools.open).toBe(true);
    const examples = tools.querySelectorAll(".mechanic-links__example");
    expect(examples).toHaveLength(2);
    expect(examples[0]!.querySelector("a")?.getAttribute("href"))
      .toBe(entryHash(first) + "?context=shared&upgrade=13&affinity=heavy&anchor=section-weapon");
    expect(examples[0]!.querySelector("[data-state=replaceable]")?.textContent).toContain("默认 · 碎步");
    expect(examples[0]!.querySelector(".mechanic-links__ashes a")?.getAttribute("href"))
      .toBe(entryHash("er:gem:12") + "?anchor=section-skill-links");
    expect(examples[1]!.querySelector("[data-state=fixed]")?.textContent).toContain("固定战技");
    expect(examples[1]!.querySelector(".mechanic-links__ashes")).toBeNull();
    const search = root.querySelector(".mechanic-links__search")!;
    const query = () => new URLSearchParams(search.querySelector("a")!.hash.split("?")[1]).get("q");
    expect(query()).toContain("补正C 厚重质变 +13");
    search.querySelector("input")!.click();
    expect(query()).toMatch(/补正C$/);
    expect(root.querySelector("b")).toBeNull();
    expect(root.textContent).not.toContain("测试触发");
  });

  it.each(["wrong member", "missing Ash", "no records"])("keeps the article slot unknown for %s", async issue => {
    const { read, root } = mount(mechanic(), [weapon(), weapon(second)]);
    read.mockImplementation(async (id, _, { kind }) => {
      const page = links(id, kind);
      if (id === first && kind === "ash_compatible") {
        if (issue === "wrong member") page.items[0]!.bindings[0]!.weapon_id = second;
        if (issue === "missing Ash") page.items[0]!.bindings[0]!.ash_id = null;
        if (issue === "no records") throw new Error();
      }
      return page;
    });
    await settle();
    expect(root.querySelector("[data-state=unknown]")?.textContent).toBe("暂不确定能否更换战技。");
    expect(root.querySelector(".mechanic-links__ashes")).toBeNull();
    expect(root.querySelector("[data-state=fixed]")).not.toBeNull();
  });

  it("does not request examples without capabilities or a verified live base game rule", async () => {
    const closed = mount(mechanic(), []);
    closed.abort.abort();
    const wrongRule = mechanic();
    wrongRule.sections[0]!.source_refs[0]!.kind = "opinion";
    const other = mechanic();
    other.sections[0]!.data!.dataset_id = "convergence";
    const blank = mechanic();
    blank.sections[0]!.data!.rules = [{ trigger: "测试触发", effect: " " }];
    const views = [
      closed, mount(mechanic(), [], undefined, false), mount(mechanic(), [], undefined, true, "convergence"),
      mount(wrongRule, []), mount(other, []), mount(blank, []),
    ];
    await settle();
    for (const { load, read, root } of views) {
      expect(load).not.toHaveBeenCalled();
      expect(read).not.toHaveBeenCalled();
      expect(root.querySelector(".mechanic-links, .mechanic-links__search")).toBeNull();
    }
  });

  it("rejects examples from a different edition or without verified shared stats", async () => {
    const invalid = [
      weapon(first, { ...stat, context: "pvp" }), weapon(first, { ...stat, source_refs: [] }),
      { ...weapon(), build_id: "new-build" }, { ...weapon(), data_version: "other" },
    ];
    for (const context of [{ context: "pvp" }, { game_version: "1.10" }, { affinity: "heavy" }, { upgrade_level: 1 }]) {
      const mismatched = weapon();
      Object.assign(mismatched.sections[0]!.context, context);
      invalid.push(mismatched);
    }
    const missing = weapon();
    missing.sections[0]!.context = {};
    invalid.push(missing);
    for (const entry of invalid) {
      const { root, read } = mount(mechanic(), [entry, weapon(second)]);
      await settle();
      expect(read.mock.calls.map(([id]) => id)).toEqual([second, second]);
      expect(root.querySelectorAll(".mechanic-links__example")).toHaveLength(1);
      expect(root.querySelector("[data-state=fixed]")).not.toBeNull();
    }
  });

  it("returns to the originating weapon configuration and restricts the grade query to the base game", async () => {
    setLocale("en", false);
    const origin = new URLSearchParams({ from_weapon: chosen, from_affinity: "keen", from_upgrade: "8" });
    const selected = weapon(chosen, { ...stat, affinity: "keen", upgrade_level: 8 });
    const { root, load } = mount(mechanic(), [selected, weapon(), weapon(second)], origin);
    await vi.waitFor(() => expect(root.querySelectorAll(".mechanic-links__example")).toHaveLength(3));
    expect(load.mock.calls[0]?.[1]?.get("upgrade_level")).toBe("8");
    expect(load.mock.calls[0]?.[1]?.get("affinity")).toBe("keen");
    expect(root.querySelector(".mechanic-links__example a")?.getAttribute("href"))
      .toBe(entryHash(chosen) + "?context=shared&upgrade=8&affinity=keen&anchor=section-weapon");
    expect(root.querySelectorAll("[data-state=replaceable]")).toHaveLength(2);
    expect(root.querySelectorAll("[data-state=fixed]")).toHaveLength(1);
    const search = root.querySelector(".mechanic-links__search")!;
    const [attribute, grade] = search.querySelectorAll("select");
    expect(grade?.options).toHaveLength(6);
    expect(grade?.value).toBe("C");
    attribute!.value = "dexterity";
    grade!.value = "B";
    grade!.dispatchEvent(new Event("change", { bubbles: true }));
    const target = search.querySelector("a")!;
    const q = () => new URLSearchParams(target.hash.split("?")[1]);
    expect(q().get("q")).toBe("weapons with B dexterity scaling +8 keen affinity");
    expect(q().get("type")).toBe("weapon");
    expect(target.search).toBe("?lang=en");
    search.querySelector("input")!.click();
    expect(q().get("q")).toBe("weapons with B dexterity scaling");
  });

  it("never substitutes a requested form that lacks records or invents a grade table", async () => {
    const page = mechanic();
    page.sections[0]!.source_refs.pop();
    const origin = new URLSearchParams({ from_weapon: chosen, from_affinity: "keen", from_upgrade: "8" });
    const { root } = mount(page, [weapon(chosen), weapon(), weapon(second)], origin);
    await vi.waitFor(() => expect(root.querySelectorAll(".mechanic-links__example")).toHaveLength(2));
    expect(root.querySelector(".mechanic-links__search")).toBeNull();
    expect(root.textContent).not.toContain("正在阅读");
  });

  it("rejects arbitrary article IDs supplied in a query", async () => {
    const origin = new URLSearchParams({ from_weapon: "er:skill:1", from_affinity: "standard", from_upgrade: "0" });
    const { root, load } = mount(mechanic(), [weapon(), weapon(second)], origin);
    await vi.waitFor(() => expect(root.querySelectorAll(".mechanic-links__example")).toHaveLength(2));
    expect(load.mock.calls.map(call => call[0])).toEqual([first, second]);
    expect(root.querySelector(".mechanic-links__search input")).toBeNull();
  });
});

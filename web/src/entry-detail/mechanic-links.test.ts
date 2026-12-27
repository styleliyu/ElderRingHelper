import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DetailStat, EntryDetailResponse, EntryLinks, SkillLinkKind } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountMechanicLinks } from "./mechanic-links";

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
    { kind: "weapon", availability: "available", context: {}, source_refs: [ref],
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
    items: available ? [{ id: skill, name: compatible ? "候选" : "默认", name_en: "Example skill", entity_type: "skill",
      weapon_type: 1, bindings: [{ edge_id: "binding", weapon_id: id, skill_id: skill, ash_id: compatible ? "er:gem:12" : null,
        source_kind: "equipment_binding", slot_role: compatible ? "compatible_candidate" : "default_active",
        replaceable: id !== second, replacement_basis: "slot", weapon_type: 1 }] }] : [],
  };
}

function mount(source: EntryDetailResponse, pages: EntryDetailResponse[], query?: URLSearchParams, enabled = true, dataset = "eldenring") {
  const api = new ApiClient({ datasetId: dataset });
  const load = vi.spyOn(api, "entryDetail");
  for (const page of pages) load.mockResolvedValueOnce(page);
  const read = vi.spyOn(api, "entryLinks").mockImplementation(async (id, _, filter) => links(id, filter.kind));
  const root = document.createElement("div");
  root.innerHTML = '<section data-section-kind="weapon"></section><section data-section-kind="mechanic">'
    + '<ul class="mechanic-rule-list"></ul><div><table class="mechanic-threshold-table"></table></div></section>';
  document.body.append(root);
  const abort = new AbortController();
  const actions = mountMechanicLinks(root, {
    api, detail: source, query, signal: abort.signal, linksAvailable: Promise.resolve(enabled),
  });
  async function open() {
    await vi.waitFor(() => expect(root.querySelector("details")).not.toBeNull());
    root.querySelector("details")!.open = true;
    await vi.waitFor(() => expect(root.querySelector(".mechanic-links__slot")).not.toBeNull());
  }
  return { root, api, read, load, actions, open, abort };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("base game weapon rules", () => {
  it("checks the stored slot and links to the actual Ash only on demand", async () => {
    const { root, read, load, open, actions } = mount(weapon(), [mechanic()]);
    await vi.waitFor(() => expect(root.querySelector("summary")?.textContent).toContain("普通 +0"));
    expect(read).not.toHaveBeenCalled();
    expect(load.mock.calls[0]?.[0]).toBe(ruleId);
    expect(root.textContent).toContain("测试触发");
    expect(root.querySelector("b")).toBeNull();
    await open();
    expect(read).toHaveBeenCalledTimes(2);
    expect(root.querySelector('[data-state="replaceable"]')).not.toBeNull();
    expect(root.querySelector(".mechanic-links__ashes a")?.getAttribute("href"))
      .toBe(entryHash("er:gem:12") + "?anchor=section-skill-links");
    actions?.update({ ...stat, affinity: "heavy", upgrade_level: 13 });
    expect(root.querySelector("summary")?.textContent).toContain("厚重 +13");
    const jump = root.querySelector<HTMLAnchorElement>(".mechanic-links__body > a")!;
    expect(jump.hash).toContain(entryHash(ruleId));
    expect(jump.hash).toContain("from_affinity=heavy&from_upgrade=13");
    actions?.update({ ...stat, game_version: "different" });
    expect(root.querySelector("details")?.hidden).toBe(true);
  });

  it("requires an explicit nonreplaceable slot and a matching binding for fixed skills", async () => {
    const view = mount(weapon(second), [mechanic()]);
    await view.open();
    expect(view.root.querySelector("[data-state=fixed]")?.textContent).toContain("固定战技");
    expect(view.root.querySelector(".mechanic-links__ashes")).toBeNull();
  });

  it("leaves the slot unknown when the matching member, compatible Ash or source is missing", async () => {
    for (const issue of ["wrong member", "missing Ash", "no records"]) {
      const { read, root, open } = mount(weapon(), [mechanic()]);
      read.mockImplementation(async (id, _, { kind }) => {
        const page = links(id, kind);
        if (kind === "ash_compatible") {
          if (issue === "wrong member") page.items[0]!.bindings[0]!.weapon_id = second;
          if (issue === "missing Ash") page.items[0]!.bindings[0]!.ash_id = null;
          if (issue === "no records") throw new Error();
        }
        return page;
      });
      await open();
      expect(root.querySelector("[data-state=unknown]")?.textContent).toContain("未知");
      expect(root.querySelector(".mechanic-links__ashes")).toBeNull();
    }
  });

  it("hides unverified links when capabilities, build, source or context do not match", async () => {
    const denied = mount(weapon(), [mechanic()], undefined, false);
    const mod = mount(weapon(), [mechanic()], undefined, true, "convergence");
    const closed = mount(weapon(), [mechanic()]);
    closed.abort.abort();
    const invalid = mount(weapon(first, { ...stat, context: "pvp" }), [mechanic()]);
    const missing = mount(weapon(first, { ...stat, source_refs: [] }), [mechanic()]);
    const wrongRule = mechanic();
    wrongRule.sections[0]!.source_refs[0]!.kind = "opinion";
    const other = mechanic();
    other.sections[0]!.data!.dataset_id = "convergence";
    const blocked = [wrongRule, other, { ...mechanic(), build_id: "new-build" }, { ...mechanic(), data_version: "other" }]
      .map(page => mount(weapon(), [page]));
    await new Promise(resolve => setTimeout(resolve, 0));
    for (const view of [denied, mod, closed, invalid, missing]) expect(view.load).not.toHaveBeenCalled();
    for (const view of blocked) {
      expect(view.load).toHaveBeenCalledOnce();
      expect(view.root.querySelector(".mechanic-links")).toBeNull();
      expect(view.read).not.toHaveBeenCalled();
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

import { afterEach, describe, expect, it } from "vitest";

import type { DetailStat, EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { entryDirectory } from "./directory";
import { loadControl, loadEvidence, loadExamples } from "./mechanic-load";
import { renderDetailSection } from "./registry";

const version = "1.17.1";
const ruleId = "er:mechanic:vanilla-equip-load";
const reference = { source_id: "local_regulation", revision: "sha256:" + "a".repeat(64), game_version: version, kind: null };
const stat: DetailStat = {
  game_version: version, context: "shared", projection_version: "p10-equipment-v1",
  weight: 1.2, upgrade_level: 0, affinity: "standard", source_refs: [reference],
};

function page(type = "weapon", id = "er:weapon:123"): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1", status: "found", profile: "local-full", data_version: "test-source",
    build_id: "test-build", links: { self: "", legacy_entity: "" },
    entry: { entity_id: id, entity_type: type, subcategory: type, detail_kind: type, aliases: [],
      availability: "available", is_dlc: false, name_zh: "测试装备", name_en: "Test equipment" },
    sections: [{
      kind: type === "armor" ? "armor" : "weapon", availability: "available",
      context: { context: "shared", game_version: version }, source_refs: [reference],
      data: { equipment_type: type, detail_kind: type === "armor" ? undefined : type, stats: [structuredClone(stat)] },
    }],
  };
}

function rule() {
  const value = page("mechanic", ruleId);
  value.sections = [{
    kind: "mechanic", availability: "available", context: { game_version: version, context: "shared" },
    source_refs: ["vanilla:MenuValueTableParam:50..53", "vanilla:GR_MenuText:10510..10516,30401"].map(source_id => ({
      source_id, kind: "fact", game_version: version, revision: version,
    })),
    data: { dataset_id: "eldenring", mode: "standard", evidence_level: "game_param", thresholds: [] },
  }];
  return value;
}

function anchor(detail: EntryDetailResponse) {
  const section = detail.sections.find(item => item.kind === "weapon" || item.kind === "armor")!;
  const rendered = renderDetailSection(section, detail.entry, detail.sections, "eldenring");
  entryDirectory(() => {}).add(rendered, section.kind, "Stats");
  return rendered.id;
}

function values(control: HTMLElement, before: string, limit: string) {
  const [current, maximum] = control.querySelectorAll("input");
  current!.value = before;
  maximum!.value = limit;
  current!.dispatchEvent(new Event("input"));
  return control.querySelector("output")!;
}

afterEach(() => setLocale("zh", false));

describe("equip-load evidence", () => {
  it.each([["weapon", "er:weapon:1", "武器"], ["shield", "er:weapon:2", "盾牌"], ["armor", "er:protector:3", "防具"]])(
    "uses the rendered %s chapter, including shields rendered as weapon stats", (type, id, label) => {
      const detail = page(type, id);
      const result = loadEvidence(detail);
      expect(result?.anchor).toBe(anchor(detail));
      expect(result?.note).toContain(label);
      expect(result?.note).toContain("1.2");
      setLocale("en", false);
      expect(loadEvidence(detail)?.note).toContain("equip load");
    },
  );

  it("uses a refreshed weapon stat and never recycles the old value when evidence disappears", () => {
    expect(loadEvidence(page(), { ...stat, upgrade_level: 2, weight: 7.8 })?.note).toContain("7.8");
    for (const update of [
      { game_version: "other" }, { context: "pvp" as const }, { projection_version: null },
      { source_refs: [] }, { source_refs: [{ ...reference, kind: "opinion" as const }] },
      { source_refs: [{ ...reference, game_version: "old" }] }, { source_refs: [{ ...reference, revision: "unknown" }] },
      { source_refs: [{ ...reference, source_id: "local_game_zh_text" }] }, { not_applicable_fields: ["weight"] },
    ]) expect(loadEvidence(page(), { ...stat, ...update })).toBeUndefined();
    for (const weight of [null, undefined, 0, -1, NaN, Infinity]) expect(loadEvidence(page(), { ...stat, weight })).toBeUndefined();
  });

  it("rejects ammunition, mismatched types, absent chapters, and unsupported compact sections", () => {
    for (const [type, id] of [["weapon", "er:protector:9"], ["armor", "er:weapon:9"], ["shield", "er:weapon:abc"],
      ["talisman", "er:accessory:1"], ["ammo", "er:weapon:9"]]) expect(loadEvidence(page(type, id))).toBeUndefined();
    for (const update of [{ subcategory: "arrow" }, { subcategory: "bolt" }, { detail_kind: "ammo" },
      { availability: "restricted" }]) {
      const sample = page();
      Object.assign(sample.entry, update);
      expect(loadEvidence(sample)).toBeUndefined();
    }
    for (const update of [{ availability: "restricted" }, { context: {} }, { source_refs: [] },
      { data: { detail_kind: "ammo", equipment_type: "weapon", stats: [stat] } },
      { data: { detail_kind: "weapon", equipment_type: "weapon", stats: [stat, stat] } }]) {
      const sample = page();
      Object.assign(sample.sections[0]!, update);
      expect(loadEvidence(sample)).toBeUndefined();
    }
  });
});

describe("local equip-load check", () => {
  it("requires both same-version rule records and never reads menu values as percentages", () => {
    const source = rule();
    source.sections[0]!.data!.thresholds = [1, 2, 3, 4].map(value => ({ label: "ignored", range_display: value + "%" }));
    const view = loadControl(source)!;
    expect(view.textContent).toContain("轻、中、重、过重");
    expect(view.textContent).not.toMatch(/%|ignored|MenuValueTableParam/);
    expect(view.querySelector("select")).toBeNull();
    expect(values(view, "4", "4").value).toContain("剩余 0");
    source.sections[0]!.source_refs.pop();
    expect(loadControl(source)).toBeUndefined();
    const other = rule();
    other.sections[0]!.source_refs[0]!.revision = "other";
    expect(loadControl(other)).toBeUndefined();
    for (const update of [{ dataset_id: "convergence" }, { mode: "alternate" }, { evidence_level: "guide" }]) {
      const changed = rule();
      Object.assign(changed.sections[0]!.data!, update);
      expect(loadControl(changed)).toBeUndefined();
    }
    expect(loadControl(page())).toBeUndefined();
  });

  it("previews one change from the original total without compounding or floating-point noise", () => {
    const view = loadControl(rule(), [page()])!;
    const select = view.querySelector("select")!;
    expect(select.options).toHaveLength(3);
    expect(view.querySelectorAll("label")).toHaveLength(3);
    const result = values(view, "2.1", "3.1");
    expect(result.getAttribute("aria-live")).toBe("polite");
    expect(result.value).toContain("剩余 1");
    select.selectedIndex = 1;
    select.dispatchEvent(new Event("change"));
    expect(result.value).toBe("总重量 3.3 / 3.1 · 超出上限 0.2");
    select.selectedIndex = 2;
    select.dispatchEvent(new Event("change"));
    expect(result.value).toBe("总重量 0.9 / 3.1 · 剩余 2.2");
    expect(values(view, "0.2", "3.1").value).toContain("无法卸下");
    for (const input of [["", "3"], ["-1", "3"], ["1.23", "3"], ["2", "0"], ["2", ""]]) {
      expect(values(view, input[0]!, input[1]!).value).toContain("请输入");
    }
  });

  it("keeps only distinct supported examples from this edition and renders their names as text", () => {
    setLocale("en", false);
    const example = page();
    example.entry.name_en = "<b>Sample</b>";
    const stale = page("armor", "er:protector:1");
    const other = page("shield", "er:weapon:2");
    const view = loadControl(rule(), [example, example, { ...stale, build_id: "old" }, { ...other, data_version: "old" }])!;
    expect(view.querySelectorAll("option")).toHaveLength(3);
    expect(view.textContent).toContain("Equip <b>Sample</b>");
    expect(view.querySelector("b")).toBeNull();
    expect(values(view, "1.1", "3.2").value).toBe("Load 1.1 / 3.2 · 2.1 remaining");
  });
});

it("offers each supported example once for both actions and uses its rendered anchor", () => {
  const examples = ["weapon", "armor", "shield"].map((type, index) => page(type, loadExamples[index]));
  expect(new Set(loadExamples).size).toBe(examples.length);
  for (const item of examples) expect(loadEvidence(item)?.anchor).toBe(anchor(item));
  expect(loadControl(rule(), examples)?.querySelectorAll("option").length).toBe(1 + examples.length * 2);
});

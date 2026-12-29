import { afterEach, describe, expect, it } from "vitest";
import type { DetailSection, DetailSourceReference, EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { entryDirectory } from "./directory";
import { craftingEvidence, craftingExamples } from "./mechanic-crafting";
import { renderDetailSection } from "./registry";

const build = "exe 2.7.1.0; Steam build 25080141";
const version = "1.17.1";
const ref = (source_id: string, game_version: string): DetailSourceReference => ({
  source_id, kind: "fact", game_version, revision: "sha256:" + "a".repeat(64),
});

function item(id: number, type: string, subcategory: string): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1", profile: "local-full", status: "found", build_id: "current", data_version: "source",
    entry: {
      entity_id: `er:goods:${id}`, entity_type: type, detail_kind: type, subcategory,
      name_zh: "示例", name_en: "Example", aliases: [], is_dlc: false, availability: "available",
    },
    sections: [{
      kind: "overview", availability: "available", context: { context: "shared", game_version: build },
      source_refs: [ref("local_regulation", build)], data: { description: "示例说明" },
    }],
    links: { self: "/detail", legacy_entity: "/entity", crafting: "/crafting" },
  };
}

function product() {
  const detail = item(300, "consumable", "items.consumables.throwing");
  const refs = [ref("detail_recipes", version), ref("detail_recipe_edges", version)];
  const row = {
    acquisition_type: "crafting", acquisition_id: "p10-crafting:er:recipe:30100", game_version: null,
    requirements: [{ entity_id: "er:goods:20760", quantity: 1 }, { entity_id: "er:goods:20802", quantity: 2 }],
    source_refs: structuredClone(refs),
  };
  const section: DetailSection = {
    kind: "acquisition", availability: "available", context: { context: "shared", game_version: version },
    source_refs: refs, data: { records: [row] },
  };
  detail.sections.push(section);
  return { detail, section, row };
}

afterEach(() => setLocale("zh", false));

describe("local crafting evidence", () => {
  it("points all five examples at sections rendered by the entry directory", () => {
    const bottle = item(9510, "consumable", "items.unresolved");
    bottle.entry.description = "制作调香类道具所需的容器";
    bottle.sections[0]!.data!.description = bottle.entry.description;
    expect(craftingEvidence(bottle)).toBeUndefined();
    bottle.sections[0]!.source_refs.push(ref("local_game_zh_text", build));
    expect(craftingEvidence(bottle)?.note).toBe("调制香药需要空调香瓶，使用香药后可再用。");
    const pages = [
      product().detail, item(8500, "item", "items.tools.crafting"), item(9300, "item", "items.cookbooks"),
      item(9500, "consumable", "items.tools.pots"), bottle,
    ];
    expect(craftingExamples).toEqual(pages.map(page => page.entry.entity_id));
    for (const detail of pages) {
      const evidence = craftingEvidence(detail)!;
      const section = detail.sections.at(-1)!;
      const shell = renderDetailSection(section, detail.entry, detail.sections, "eldenring");
      entryDirectory(() => {}).add(shell, section.kind, section.kind);
      expect(evidence.anchor).toBe(shell.id);
      expect(evidence.note).not.toMatch(/er:|sha256|p10-|已解锁此配方/);
    }
  });

  it("reads the row's recipe sources even when another acquisition sets the section's context", () => {
    const { detail, section, row } = product();
    section.context.game_version = build;
    section.data = { records: [{ acquisition_type: "merchant" }, row] };
    expect(craftingEvidence(detail)?.note).toContain("2 种材料");
    setLocale("en", false);
    expect(craftingEvidence(detail)?.note).toContain("2 ingredients");
    row.requirements.pop();
    expect(craftingEvidence(detail)?.note).toContain("1 ingredient.");
  });

  it.each([
    { acquisition_type: "merchant" }, { acquisition_id: "p10-shop:30100" }, { game_version: "other" },
    { source_refs: [] }, { requirements: [] }, { requirements: [null] },
    { requirements: [{ entity_id: "er:goods:300", quantity: 1 }] },
    { requirements: [{ entity_id: "er:goods:1", quantity: 0 }] },
    { requirements: [{ entity_id: "er:goods:1", quantity: 1, mapping_status: "unmapped" }] },
    { requirements: [{ entity_id: "er:goods:1", quantity: 1 }, { entity_id: "er:goods:1", quantity: 1 }] },
  ])("does not infer a recipe from incomplete requirements or unrelated records (%o)", change => {
    const { detail, row } = product();
    Object.assign(row, change);
    expect(craftingEvidence(detail)).toBeUndefined();
  });

  it("rejects stale, ambiguous and inaccessible evidence", () => {
    const { detail, section, row } = product();
    section.source_refs[0]!.revision = "sha256:" + "b".repeat(64);
    expect(craftingEvidence(detail)).toBeUndefined();
    section.source_refs = structuredClone(row.source_refs);
    section.data = { records: [row, row] };
    expect(craftingEvidence(detail)).toBeUndefined();
    section.data = { records: [row] };
    section.availability = "restricted_by_profile";
    expect(craftingEvidence(detail)).toBeUndefined();
    section.availability = "available";
    row.source_refs[1]!.kind = "opinion";
    expect(craftingEvidence(detail)).toBeUndefined();
  });

  it.each([9500, 9501, 2009500])("identifies a verified pot (%i) even without its name", id => {
    const detail = item(id, "consumable", "items.tools.pots");
    expect(craftingEvidence(detail)?.note).toContain("空壶");
    setLocale("en", false);
    expect(craftingEvidence(detail)?.note).toContain("empty pot");
  });

  it.each([
    [20760, "material", "items.crafting"], [1760, "consumable", "items.crafting"],
    [2020027, "consumable", "items.crafting.minerals"], [1, "material", "items.crafting.animals"],
    [2, "material", "items.crafting.plants"],
  ] as const)("recognizes structured ingredient categories, including consumables (%i)", (id, type, category) => {
    expect(craftingEvidence(item(id, type, category))?.note).toContain("制作材料");
  });

  it("never infers containers, tools or recipes from text or the generic crafting URL", () => {
    for (const page of [
      item(1700, "consumable", "items.consumables.throwing"), item(9510, "consumable", "items.unresolved"),
      item(300, "consumable", "items.tools.pots"), item(8501, "item", "items.tools.crafting"),
      item(9500, "consumable", "items.consumables.throwing"), item(1, "material", "items.reinforcement.smithing"),
      item(9300, "item", "items.spellbooks"), item(2, "material", "items.crafting.unknown"),
    ]) {
      page.entry.name_zh = "壶 工具皮袋 制作笔记";
      page.entry.name_en = "Cracked Pot Crafting Kit Cookbook";
      expect(craftingEvidence(page)).toBeUndefined();
    }
  });

  it("requires an accessible description, a matching build and shared fact evidence", () => {
    const detail = item(9300, "item", "items.cookbooks");
    const section = detail.sections[0]!;
    for (const change of [
      { data: { description: "" } }, { availability: "restricted" }, { source_refs: [] },
      { context: { context: "pvp", game_version: build } }, { source_refs: [ref("local_regulation", "old")] },
    ]) {
      expect(craftingEvidence({ ...detail, sections: [Object.assign(structuredClone(section), change)] })).toBeUndefined();
    }
    expect(craftingEvidence({ ...detail, build_id: "" })).toBeUndefined();
    detail.entry.entity_id = "mod:goods:9300";
    expect(craftingEvidence(detail)).toBeUndefined();
  });
});

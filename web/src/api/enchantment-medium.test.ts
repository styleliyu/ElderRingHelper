import { expect, it } from "vitest";
import { isEnchantmentMedium } from "./enchantment-medium";
import type { EntryDetailResponse } from "./types";

function medium(id: number, kind: string, dlc: boolean): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1", profile: "local-full", build_id: "test-detail", status: "found",
    entry: { entity_id: "er:goods:" + id, entity_type: kind, detail_kind: kind, is_dlc: dlc,
      availability: "available", aliases: [], subcategory: kind },
    sections: [], links: { self: "" },
  };
}

it.each([
  [1400, "consumable", false], [1590, "consumable", false],
  [2001450, "consumable", true], [2001550, "consumable", true],
  [4660, "sorcery", false], [6250, "incantation", false],
] as const)("只接受与核准类型和本篇或 DLC 标记一致的 %i", (id, kind, dlc) => {
  const detail = medium(id, kind, dlc);
  expect(isEnchantmentMedium(detail)).toBe(true);
  expect(isEnchantmentMedium({ ...detail, entry: { ...detail.entry, availability: "partial" } })).toBe(true);
  for (const patch of [
    { is_dlc: !dlc }, { is_dlc: null }, { detail_kind: "item" }, { entity_type: "item" },
    { availability: "restricted_by_profile" as const }, { availability: "no_data" as const },
  ]) expect(isEnchantmentMedium({ ...detail, entry: { ...detail.entry, ...patch } })).toBe(false);
  expect(isEnchantmentMedium(medium(id, kind === "sorcery" ? "incantation" : "sorcery", dlc))).toBe(false);
});

it("庆典油脂按词条放行，不从油脂分类或名称推断坚盾油脂", () => {
  const festive = medium(2001600, "consumable", true);
  festive.entry.subcategory = "items.runes";
  expect(isEnchantmentMedium(festive)).toBe(true);
  const shield = medium(1690, "consumable", false);
  shield.entry.subcategory = "items.consumables.grease";
  shield.entry.name_zh = "坚盾油脂";
  expect(isEnchantmentMedium(shield)).toBe(false);
  expect(isEnchantmentMedium(medium(4470, "sorcery", false))).toBe(false);
  expect(isEnchantmentMedium(medium(2007010, "incantation", true))).toBe(false);
});

it("拒绝缺失构建、错版、受限资料和图鉴词条", () => {
  const detail = medium(2001500, "consumable", true);
  for (const patch of [
    { build_id: "" }, { build_id: " " }, { schema_version: "future" }, { profile: "public" },
    { status: "missing" }, { mod_item: { summary_zh: "", summary_en: "", facts: [], sources: [] } },
  ]) expect(isEnchantmentMedium({ ...detail, ...patch } as EntryDetailResponse)).toBe(false);
});

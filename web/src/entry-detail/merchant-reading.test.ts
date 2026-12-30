import { expect, it } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, GuideLink } from "../api/types";
import { inventory } from "./guide-stock-data";
import { sellerLinks, stockItemLinks } from "./merchant-reading";

const owner = "reforged-guide";
const shop = { entity_type: "npc", entity_id: "er:npc:reforged-guide-merchant-eve", name_zh: "晚星", name_en: "Eve" };
const item = { entity_type: "material", entity_id: "er:material:reforged-guide-star-dust", name_zh: "星尘", name_en: "Star Dust" };
const evidence = {
  evidence_id: item.entity_id,
  evidence_zh: "晚星出售，限购 2，单价 100 卢恩、不限量，单价 300 卢恩。",
  evidence_en: "Sold by Eve, stock 2 at 100 runes each / unlimited at 300 runes each.",
  kind: "related", source_type: "mod_guide", qualifier_zh: null, qualifier_en: null,
} as const;

function detail(entry = shop): EntryDetailResponse {
  const data = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  Object.assign(data, { schema_version: "entry-detail-v1", profile: "local-full", data_version: "1", build_id: "build" });
  Object.assign(data.entry, entry, { availability: "available", subcategory: "mod_guide" });
  data.mod_item = {
    summary_zh: "示例", summary_en: "Example",
    sources: [{ url: "https://err.fandom.com/wiki/Merchants#Eve",
      locator: "ERR Wiki · Merchants · Eve · inventory 7.1", revision: "2026-01-01 · r42" }],
    facts: [
      { label_zh: "商店版本", label_en: "Inventory version",
        value_zh: "重铸 7.1 商店清单。", value_en: "Reforged 7.1 shop inventory." },
      { label_zh: "不限量商品", label_en: "Unlimited stock",
        value_zh: "星尘（300 卢恩）", value_en: "Stardust (300 runes)" },
      { label_zh: "限量商品", label_en: "Limited stock",
        value_zh: "星尘 ×2（单价 100 卢恩）", value_en: "Stardust ×2 (100 runes each)" },
    ],
  };
  return data;
}

it("links both price tiers when a bilingual quote lists limited stock first and spells the name with a space", () => {
  const data = detail();
  const link: GuideLink = { ...item, ...evidence, direction: "incoming" };
  data.guide_links = [link];
  const stock = inventory(data, owner)!;
  const read = () => stockItemLinks(data, owner, stock);
  expect(stock.rows.map(row => row.limit)).toEqual([null, 2]);
  expect(stock.rows.map(row => read().get(row))).toEqual([item.entity_id, item.entity_id]);
  expect(stockItemLinks(data, owner, { ...stock, version: "7.2" }).size).toBe(0);
  expect(stockItemLinks(data, owner, { ...stock, revision: "2026-01-01 · r41" }).size).toBe(0);
  link.evidence_en = link.evidence_en.replace("300", "200");
  expect(read().size).toBe(0);
  link.evidence_en = evidence.evidence_en;
  link.name_en = "Stardust Arrow";
  expect(read().size).toBe(0);
  link.name_en = item.name_en;
  const other = item.entity_id + "-other";
  data.guide_links.push({ ...link, entity_id: other, evidence_id: other });
  expect(read().size).toBe(0);
  data.guide_links = [{ ...link, evidence_id: other }];
  expect(read().size).toBe(0);
});

it("distinguishes a shop from a mode requirement using the same sentence and keeps ambiguous shops unlinked", () => {
  const ash = { ...item, entity_type: "spirit_ash", entity_id: "er:spirit_ash:reforged-guide-star" };
  const data = detail(ash);
  const sale = { label_zh: "商店货源", label_en: "Shop", value_zh: evidence.evidence_zh, value_en: evidence.evidence_en };
  data.mod_item!.facts = [data.mod_item!.facts[0]!, sale];
  const merchant: GuideLink = { ...shop, ...evidence, direction: "outgoing", evidence_id: ash.entity_id };
  const condition: GuideLink = { ...merchant, entity_type: "mechanic", entity_id: "er:mechanic:reforged-guide-night",
    name_zh: "夜间", name_en: "Night", qualifier_zh: "夜间限定", qualifier_en: "Only at night" };
  expect(sellerLinks(data, owner, [condition, merchant]).get(sale)).toBe(merchant);
  const version = data.mod_item!.facts[0]!;
  data.mod_item!.facts.push({ ...version, label_zh: "商店版本 ", label_en: " Inventory version" });
  expect(sellerLinks(data, owner, [merchant]).size).toBe(0);
  data.mod_item!.facts.pop();
  version.value_en = "Reforged 7.2 shop inventory.";
  expect(sellerLinks(data, owner, [merchant]).size).toBe(0);
  version.value_en = "Reforged 7.1 shop inventory.";
  const source = data.mod_item!.sources[0]!;
  data.mod_item!.sources.unshift({ ...source, locator: "ERR Wiki · Merchants · Eve" });
  expect(sellerLinks(data, owner, [condition, merchant]).get(sale)).toBe(merchant);
  expect(sellerLinks(data, owner, [condition]).size).toBe(0);
  expect(sellerLinks(data, owner, [merchant, { ...merchant, entity_id: shop.entity_id + "-other" }]).size).toBe(0);
  expect(sellerLinks(data, "eldenring", [merchant]).size).toBe(0);
  data.mod_item!.sources[0]!.revision = "2026-01-01 · r43";
  expect(sellerLinks(data, owner, [merchant]).size).toBe(0);
  data.mod_item!.sources.pop();
  expect(sellerLinks(data, owner, [merchant]).size).toBe(0);
});

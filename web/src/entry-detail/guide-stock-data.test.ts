import { afterEach, expect, it } from "vitest";
import type { ModItemFact } from "../api/types";
import { setLocale } from "../i18n";
import { inventory, type Offer, type StockDetail } from "./guide-stock-data";

const dataset = "reforged-guide";
const merchants = "https://err.fandom.com/wiki/Merchants#";
const revision = "2026-01-01 · r42";

function fact(label_zh: string, label_en: string, value_zh: string, value_en: string): ModItemFact {
  return { label_zh, label_en, value_zh, value_en };
}

function sample() {
  return {
    status: "found",
    entry: {
      entity_type: "npc", entity_id: "er:npc:reforged-guide-merchant-sample",
      name_zh: "测试商人", name_en: "Test Merchant",
    },
    mod_item: {
      sources: [{
        url: merchants + "Test_Merchant", locator: "ERR Wiki · Merchants · Test Merchant · inventory 7.2.1", revision,
      }],
      facts: [
        fact("商店版本", "Inventory version", "重铸 7.2.1 商店清单。", "Reforged 7.2.1 shop inventory."),
        fact("限量商品", "Limited stock", "辉石 ×1（单价 20 卢恩）、辉石 ×3（单价 30 卢恩）、箭组 ×2（每组 80 卢恩，仅限 Tarnished Pack 扩展）",
          "Glintstone ×1 (20 runes each) · Glintstone ×3 (30 runes each) · Arrow (x5) ×2 (80 runes per set, Tarnished Pack only)"),
        fact("不限量商品", "Unlimited stock", "辉石（50 卢恩，搬到火山官邸后）",
          "Glintstone (50 runes, after moving to Volcano Manor)"),
      ],
    },
  } satisfies StockDetail;
}

afterEach(() => { setLocale("zh", false); });

it("retains both original names for every price tier and set independently of the display language", () => {
  const detail = sample();
  const snapshot = structuredClone(detail);
  setLocale("zh", false);
  const zh = inventory(detail, dataset)!;
  setLocale("en", false);
  const en = inventory(detail, dataset)!;
  const identity = (row: Offer) => [row.nameZh, row.nameEn, row.price, row.limit, row.set, row.pack];
  expect(zh.rows.map(identity)).toEqual([
    ["辉石", "Glintstone", 20, 1, false, false],
    ["辉石", "Glintstone", 30, 3, false, false],
    ["箭组", "Arrow (x5)", 80, 2, true, true],
    ["辉石", "Glintstone", 50, null, false, false],
  ]);
  expect(en.rows.map(identity)).toEqual(zh.rows.map(identity));
  expect(zh.rows.map(r => r.name)).toEqual(zh.rows.map(r => r.nameZh));
  expect(en.rows.map(r => r.name)).toEqual(en.rows.map(r => r.nameEn));
  expect(zh.rows.at(-1)?.condition).toBe("搬到火山官邸后");
  expect(en.rows.at(-1)?.condition).toBe("after moving to Volcano Manor");
  expect(en).toMatchObject({ version: "7.2.1", revision, partial: false });
  expect(detail).toEqual(snapshot);
});

it("accepts a minimal merchant payload but rejects missing or unrelated inventory evidence", () => {
  const detail = sample();
  const { entry, mod_item } = detail;
  expect(inventory(detail, "clever-guide")).toBeUndefined();
  expect(inventory({ ...detail, status: "missing" }, dataset)).toBeUndefined();
  expect(inventory({ ...detail, entry: { ...entry, name_en: null } }, dataset)).toBeUndefined();
  expect(inventory({ ...detail, entry: { ...entry, name_zh: " " } }, dataset)).toBeUndefined();
  expect(inventory({ ...detail, mod_item: null }, dataset)).toBeUndefined();
  expect(inventory({ ...detail, mod_item: { ...mod_item, sources: [] } }, dataset)).toBeUndefined();
  mod_item.sources[0]!.url = merchants + "Another_Merchant";
  expect(inventory(detail, dataset)).toBeUndefined();
});

it("requires one matching bilingual inventory version distinct from the wiki revision", () => {
  const detail = sample();
  const { facts, sources } = detail.mod_item;
  const edition = facts[0]!;
  expect(inventory(detail, dataset)).toMatchObject({ version: "7.2.1", revision });
  facts.push({ ...edition, label_zh: "商店版本 ", label_en: " Inventory version" });
  expect(inventory(detail, dataset)).toBeUndefined();
  facts.pop();
  edition.value_en = "Reforged 7.2.2 shop inventory.";
  expect(inventory(detail, dataset)).toBeUndefined();
  edition.value_zh = "重铸 7.2.2 商店清单。";
  expect(inventory(detail, dataset)).toBeUndefined();
  sources[0]!.locator = "ERR Wiki · Merchants · Test Merchant · inventory 7.2.2";
  expect(inventory(detail, dataset)).toMatchObject({ version: "7.2.2", revision });
  for (const version of ["", "2026-01-01", "r42", "7.2.2 · r42"]) {
    edition.value_zh = "重铸 " + version + " 商店清单。";
    edition.value_en = "Reforged " + version + " shop inventory.";
    sources[0]!.locator = "ERR Wiki · Merchants · Test Merchant · inventory " + version;
    expect(inventory(detail, dataset)).toBeUndefined();
  }
});

it("keeps an invalid bilingual group out of comparisons without dropping a verified unlimited offer", () => {
  const detail = sample();
  const limited = detail.mod_item.facts[1]!;
  limited.value_en = limited.value_en.replace("30 runes", "29 runes");
  const result = inventory(detail, dataset)!;
  expect(result.partial).toBe(true);
  expect(result.keys).toEqual(new Set(["商店版本", "不限量商品"]));
  expect(result.rows).toHaveLength(1);
  expect(result.rows[0]).toMatchObject({ nameZh: "辉石", nameEn: "Glintstone", limit: null, price: 50 });
  expect(result.raw).toContain(limited);
});

it("rejects a missing bilingual counterpart even when the rest of the group has valid prices", () => {
  const detail = sample();
  const unlimited = detail.mod_item.facts[2]!;
  unlimited.value_zh += "、木箭（10 卢恩）";
  const result = inventory(detail, dataset)!;
  expect(result.partial).toBe(true);
  expect(result.rows.map(row => row.limit)).toEqual([1, 3, 2]);
  expect(result.keys.has("不限量商品")).toBe(false);
});

it("only exposes pledge prices with the matching revision and a supported limited-stock total", () => {
  const detail = sample();
  const { facts, sources } = detail.mod_item;
  facts[2] = fact("不限量商品", "Unlimited stock", "木箭（16 卢恩，咖列折后 4）",
    "Arrow (16 runes, 4 at Kalé with pledge)");
  facts.push(fact("供货誓约", "Supply Pledge", "从零买齐所需限量商品共需 110 卢恩，可领取供货誓约。",
    "Buying the required limited stock from scratch costs 110 runes and unlocks the Supply Pledge."));
  sources.push({ url: merchants + "Supply_Pledge_Items", locator: "ERR Wiki · Merchants · Supply Pledge Items",
    revision: "2026-01-01 · r41" });
  const missing = inventory(detail, dataset)!;
  expect(missing.partial).toBe(true);
  expect(missing.rows.map(row => row.nameEn)).not.toContain("Arrow");
  sources[1]!.revision = revision;
  const verified = inventory(detail, dataset)!;
  expect(verified).toMatchObject({ partial: false, pledge: 110 });
  expect(verified.rows.at(-1)).toMatchObject({ nameZh: "木箭", nameEn: "Arrow", limit: null, price: 16, discount: 4 });
  facts[1]!.value_zh = facts[1]!.value_zh.replace("单价 20", "单价 21");
  facts[1]!.value_en = facts[1]!.value_en.replace("20 runes", "21 runes");
  const inconsistent = inventory(detail, dataset)!;
  expect(inconsistent.pledge).toBeUndefined();
  expect(inconsistent.rows.map(row => row.nameEn)).not.toContain("Arrow");
});

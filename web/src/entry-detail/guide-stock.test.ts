import { afterEach, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, ModItemFact } from "../api/types";
import { setLocale } from "../i18n";
import { guideStock } from "./guide-stock";

const id = "reforged-guide";
const shopUrl = "https://err.fandom.com/wiki/Merchants#";
function fact(label_zh: string, label_en: string, value_zh: string, value_en: string): ModItemFact {
  return { label_zh, label_en, value_zh, value_en };
}

function shop(): EntryDetailResponse {
  const data = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  data.entry = { ...data.entry, entity_type: "npc", entity_id: "er:npc:reforged-guide-merchant-sample",
    name_zh: "示例商人", name_en: "Sample Trader" };
  data.mod_item = {
    summary_zh: "示例", summary_en: "Sample",
    sources: [
      { url: shopUrl + "Sample_Trader", locator: "ERR Wiki · Merchants · Sample Trader · inventory 7.2.1", revision: "2026-01-01 · r42" },
      { url: shopUrl + "Supply_Pledge_Items", locator: "ERR Wiki · Merchants · Supply Pledge Items", revision: "2026-01-01 · r42" },
    ],
    facts: [
      fact("商店版本", "Inventory version", "重铸 7.2.1 商店清单。", "Reforged 7.2.1 shop inventory."),
      fact("供货誓约", "Supply Pledge", "从零买齐所需限量商品共需 280 卢恩，可领取供货誓约。",
        "Buying the required limited stock from scratch costs 280 runes and unlocks the Supply Pledge."),
      fact("不限量商品", "Unlimited stock", "箭（16 卢恩，咖列折后 4）、火箭（12 卢恩，搬到火山官邸后）",
        "Arrow (16 runes, 4 at Kalé with pledge) · Fire Arrow (12 runes, after moving to Volcano Manor)"),
      fact("限量商品", "Limited stock",
        "锻片 ×1（单价 20 卢恩）、锻片 ×2（单价 30 卢恩）、暖石 ×1（单价 50 卢恩，仅限 Tarnished Pack 扩展）、晶石组 ×2（每组 100 卢恩）",
        "Shard ×1 (20 runes each) · Shard ×2 (30 runes each) · Stone ×1 (50 runes each, Tarnished Pack only) · Crystal (x3) ×2 (100 runes per set)"),
      fact("地点", "Location", "山崖", "Cliff"),
    ],
  };
  return data;
}

function setQuantity(input: HTMLInputElement, quantity: string) {
  input.value = quantity;
  input.dispatchEvent(new Event("input"));
}

afterEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
  setLocale("zh", false);
});

it("keeps price tiers and sets separate and never counts the pledge threshold as a purchase", () => {
  const { element, keys } = guideStock(shop(), id)!;
  expect(keys).toEqual(new Set(["限量商品", "不限量商品", "商店版本", "供货誓约"]));
  expect(element.matches("details:not([open])")).toBe(true);
  expect(element.querySelector("summary")!.textContent).toContain("库存版本 7.2.1");
  expect(element.querySelector(".guide-stock__info")?.textContent).toBe("库存版本 7.2.1");
  element.querySelector("summary")!.click();
  const inputs = [...element.querySelectorAll("input")];
  expect(inputs.map(input => input.max)).toEqual(["1", "2", "1", "2", "", ""]);
  expect(inputs[0]!.getAttribute("aria-label")).not.toBe(inputs[1]!.getAttribute("aria-label"));
  const status = element.querySelector("[role=status]")!;
  expect(status.textContent).toBe("合计 0 卢恩");
  setQuantity(inputs[4]!, "3");
  expect(status.textContent).toBe("合计 48 卢恩");
  const buttons = [...element.querySelectorAll("button")];
  buttons[0]!.click();
  expect(inputs.map(input => input.value)).toEqual(["1", "2", "0", "2", "0", "0"]);
  expect(status.textContent).toBe("合计 280 卢恩");
  expect([...element.querySelectorAll(".guide-stock__subtotal")].slice(0, 4).map(el => el.textContent))
    .toEqual(["20 卢恩", "60 卢恩", "0 卢恩", "200 卢恩"]);
  setQuantity(inputs[4]!, "1");
  buttons[1]!.click();
  expect(status.textContent).toBe("合计 346 卢恩");
  document.body.append(element);
  buttons.at(-1)!.focus();
  buttons.at(-1)!.click();
  expect(inputs.every(input => input.value === "0")).toBe(true);
  expect(status.textContent).toBe("合计 0 卢恩");
  expect(document.activeElement).toBe(status);
  element.remove();
});

it("keeps the reference price and conditions visible in English and withholds invalid totals", () => {
  setLocale("en", false);
  const { element } = guideStock(shop(), id)!;
  expect(element.textContent).toContain("At Kalé with the pledge · 4 runes");
  expect(element.textContent).toContain("after moving to Volcano Manor");
  expect(element.textContent).toContain("100 runes per set");
  const inputs = [...element.querySelectorAll("input")];
  const status = element.querySelector("[role=status]")!;
  for (const value of ["2", "-1", "0.5", "1e2"]) {
    setQuantity(inputs[0]!, value);
    expect(inputs[0]!.getAttribute("aria-invalid")).toBe("true");
    expect(status.textContent).not.toContain("Total");
  }
  setQuantity(inputs[0]!, "1");
  setQuantity(inputs[4]!, "999999999999999");
  expect(inputs[4]!.getAttribute("aria-invalid")).toBe("true");
  setQuantity(inputs[4]!, "100");
  expect(status.textContent).toBe("Total 1,620 runes");
});

it("does not claim a discount or pledge eligibility without the matching sources and cost", () => {
  const missing = shop();
  missing.mod_item!.sources.pop();
  const partial = guideStock(missing, id)!;
  expect(partial.keys.has("不限量商品")).toBe(false);
  expect(partial.element.textContent).toContain("仅列已确认的库存，其他商品见原文。");
  expect(partial.element.querySelectorAll("input")).toHaveLength(4);
  const wrong = shop();
  const pledge = wrong.mod_item!.facts[1]!;
  pledge.value_en = pledge.value_en.replace("280", "330");
  pledge.value_zh = pledge.value_zh.replace("280", "330");
  const result = guideStock(wrong, id)!;
  expect(result.keys).toEqual(new Set(["商店版本", "限量商品"]));
  expect(result.element.textContent).not.toContain("誓约");
});

it("keeps an entire bad group as prose, even if only one cap, price, unit or condition is wrong", () => {
  for (const [before, after] of [["×2", "×3"], ["30 runes", "300 runes"], ["per set", "each"],
    ["Tarnished Pack only", "during Blaidd’s quest"], ["20 runes each", "free"]] as const) {
    const data = shop();
    const facts = data.mod_item!.facts;
    facts[3]!.value_en = facts[3]!.value_en.replace(before, after);
    facts[2] = fact("不限量商品", "Unlimited stock", "箭（16 卢恩）", "Arrow (16 runes)");
    const result = guideStock(data, id)!;
    expect(result.keys).toEqual(new Set(["商店版本", "不限量商品"]));
    expect(result.element.querySelectorAll("input")).toHaveLength(1);
    expect(result.element.querySelector(".guide-stock__actions")).toBeNull();
  }
});

it("requires a single matching merchant, version and inventory source", () => {
  expect(guideStock(shop(), "other-guide")).toBeNull();
  const changes: Array<(data: EntryDetailResponse) => void> = [
    d => { d.entry.entity_type = "item"; },
    d => { d.entry.entity_id = "er:npc:other-guide-merchant-sample"; },
    d => { d.entry.name_en = "Other"; },
    d => { d.mod_item!.sources[0]!.url = shopUrl + "Other"; },
    d => { d.mod_item!.sources[0]!.url = "https://err.fandom.com.example.org/wiki/Merchants#Sample_Trader"; },
    d => { d.mod_item!.sources[0]!.locator += "0"; },
    d => { d.mod_item!.facts[0]!.value_en = "Reforged 7.2.2 shop inventory."; },
    d => { d.mod_item!.facts.push(d.mod_item!.facts[0]!); },
  ];
  for (const change of changes) {
    const data = shop();
    change(data);
    expect(guideStock(data, id)).toBeNull();
  }
});

it("restores each tier across navigation and locale changes, then clears only this merchant", () => {
  const { element } = guideStock(shop(), id)!;
  expect(sessionStorage.length).toBe(0);
  element.querySelector("button")!.click();
  const inputs = element.querySelectorAll("input");
  setQuantity(inputs[0]!, "0");
  setQuantity(inputs[4]!, "3");
  setQuantity(inputs[1]!, "3"); // Invalid edits cannot replace a valid budget.
  const other = shop();
  other.entry.entity_id += "-other";
  const otherStore = guideStock(other, id)!.element;
  expect(otherStore.querySelector("[role=status]")!.textContent).toBe("合计 0 卢恩");
  setQuantity(otherStore.querySelector("input")!, "1");

  setLocale("en", false);
  const reopened = guideStock(shop(), id)!.element;
  expect(reopened.querySelector("summary")!.textContent).toContain("Restored shopping quantities for this tab.");
  expect(reopened.querySelector(".guide-stock__preview")!.textContent).toBe("Total 308 runes");
  expect([...reopened.querySelectorAll("input")].map(input => input.value)).toEqual(["0", "2", "0", "2", "3", "0"]);
  reopened.querySelector<HTMLButtonElement>(".guide-stock__footer button")!.click();
  expect(reopened.querySelector(".guide-stock__session")!.textContent).toBe("");
  expect(sessionStorage.length).toBe(1);
  expect(guideStock(shop(), id)!.element.querySelector("[role=status]")!.textContent).toBe("Total 0 runes");
  expect(guideStock(other, id)!.element.querySelector("[role=status]")!.textContent).toBe("Total 20 runes");
});

it("isolates editions, inventory versions and source revisions even with identical prices", () => {
  guideStock(shop(), id)!.element.querySelector("button")!.click();
  const builds = [shop(), shop(), shop(), shop()];
  builds[0]!.build_id += "-new";
  builds[1]!.data_version += ".1";
  for (const source of builds[2]!.mod_item!.sources) source.revision = "2026-01-02 · r43";
  const version = builds[3]!.mod_item!;
  version.facts[0] = fact("商店版本", "Inventory version", "重铸 7.2.2 商店清单。", "Reforged 7.2.2 shop inventory.");
  version.sources[0]!.locator = "ERR Wiki · Merchants · Sample Trader · inventory 7.2.2";
  for (const data of builds) {
    expect(guideStock(data, id)!.element.querySelector("[role=status]")!.textContent).toBe("合计 0 卢恩");
  }
  expect(guideStock(shop(), id)!.element.textContent).toContain("已恢复本标签页的选购数量。");
});

it("discards a stale budget if prices, batches, qualifying conditions or tier order change in place", () => {
  const edits = [
    ["12", "13", "12", "13"],
    ["搬到火山官邸后", "仅限永恒轮回模式", "after moving to Volcano Manor", "Eternal Return mode only"],
    ["晶石组", "小晶石组", "Crystal (x3)", "Crystal (x2)"],
    ["单价 20", "每组 20", "20 runes each", "20 runes per set"],
    ["锻片 ×1（单价 20 卢恩）、锻片 ×2（单价 30 卢恩）", "锻片 ×2（单价 30 卢恩）、锻片 ×1（单价 20 卢恩）",
      "Shard ×1 (20 runes each) · Shard ×2 (30 runes each)", "Shard ×2 (30 runes each) · Shard ×1 (20 runes each)"],
  ] as const;
  for (const [before, after, beforeEn, afterEn] of edits) {
    guideStock(shop(), id)!.element.querySelector("button")!.click();
    const data = shop();
    for (const row of data.mod_item!.facts.slice(2)) {
      row.value_zh = row.value_zh.replace(before, after);
      row.value_en = row.value_en.replace(beforeEn, afterEn);
    }
    const view = guideStock(data, id)!.element;
    expect(view.querySelectorAll("input")).toHaveLength(6);
    expect(view.querySelector("[role=status]")!.textContent).toBe("合计 0 卢恩");
    expect(sessionStorage.length).toBe(0);
  }
});

it("never saves unversioned or partial inventory, and removes a draft when the last item is set to zero", () => {
  const unversioned = shop();
  unversioned.build_id = "";
  const partial = shop();
  partial.mod_item!.sources.pop();
  for (const data of [unversioned, partial]) {
    const view = guideStock(data, id)!.element;
    setQuantity(view.querySelector("input")!, "1");
    expect(view.querySelector("[role=status]")!.textContent).toBe("合计 20 卢恩");
    expect(view.textContent).toContain("仅本页可用");
    expect(sessionStorage.length).toBe(0);
  }
  const input = guideStock(shop(), id)!.element.querySelector("input")!;
  setQuantity(input, "1");
  expect(sessionStorage.length).toBe(1);
  setQuantity(input, "0");
  expect(sessionStorage.length).toBe(0);
});

it("rejects damaged quantities as a whole, including unsafe totals and overstock", () => {
  guideStock(shop(), id)!.element.querySelector("button")!.click();
  const key = sessionStorage.key(0)!;
  const record = JSON.parse(sessionStorage.getItem(key)!);
  const amounts = [[], [1], [1, 2, 1, 2, 0, 2, 0], ...[-1, 1.5, 2, "1", null].map(x => [1, 2, x, 2, 0, 2]),
    [Number.MAX_SAFE_INTEGER, 1, 1, 2, 0, 2], [Math.floor(Number.MAX_SAFE_INTEGER / 16), 1, 1, 2, 0, 2]];
  for (const raw of ["{", "null", "[]", ...amounts.map(quantities => JSON.stringify({ ...record, quantities }))]) {
    sessionStorage.setItem(key, raw);
    const view = guideStock(shop(), id)!.element;
    expect([...view.querySelectorAll("input")].every(input => input.value === "0")).toBe(true);
    expect(sessionStorage.getItem(key)).toBeNull();
  }
});

it("keeps the calculator usable with denied storage or a full quota and drops stale values on write failure", () => {
  const view = guideStock(shop(), id)!.element;
  view.querySelector("button")!.click();
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
  setQuantity(view.querySelector("input")!, "0");
  expect(view.querySelector("[role=status]")!.textContent).toBe("合计 260 卢恩");
  expect(view.textContent).toContain("仅本页可用，刷新后不保留。");
  expect(sessionStorage.length).toBe(0);
  vi.spyOn(window, "sessionStorage", "get").mockImplementation(() => { throw new Error("blocked"); });
  setLocale("en", false);
  const blocked = guideStock(shop(), id)!.element;
  blocked.querySelector("button")!.click();
  expect(blocked.textContent).toContain("Changes won’t survive a reload.");
  expect(blocked.querySelector("[role=status]")!.textContent).toBe("Total 280 runes");
  blocked.querySelector<HTMLButtonElement>(".guide-stock__footer button")!.click();
  expect(blocked.querySelector("[role=status]")!.textContent).toBe("Total 0 runes");
});

import { afterEach, expect, it, vi } from "vitest";
import { merchantButton, type MarketContext } from "../components/merchant-button";
import { setLocale } from "../i18n";
import { openMerchantMarket, priceIndex } from "./merchant-market";

function shop(name: string, product: string, price = 200) {
  return {
    status: "found",
    entry: {
      entity_id: "er:npc:reforged-guide-merchant-" + name.toLowerCase(),
      entity_type: "npc", name_zh: "商人" + name, name_en: name,
    },
    mod_item: {
      facts: [
        { label_zh: "商店版本", label_en: "Inventory version",
          value_zh: "重铸 7.0 商店清单。", value_en: "Reforged 7.0 shop inventory." },
        { label_zh: "限量商品", label_en: "Limited stock",
          value_zh: "碎片 ×2（单价 " + price + " 卢恩）", value_en: product + " ×2 (" + price + " runes each)" },
      ],
      sources: [{ url: "https://err.fandom.com/wiki/Merchants#" + name, revision: "2026-01-01 · r8",
        locator: "ERR Wiki · Merchants · " + name + " · inventory 7.0" }],
    },
  };
}

function sample() {
  return { dataset_id: "reforged-guide", build_id: "detail", search_build_id: "ranked", shops: [
    shop("Sun", "Shard"), shop("Moon", "Shard", 100), shop("Stars", "Fragment", 50),
  ] };
}

function context(load = vi.fn().mockResolvedValue(sample())) {
  return {
    count: 3, detailBuild: "detail", signal: new AbortController().signal,
    selected: ["eldenring", "reforged-guide", "clever-guide"], load,
  } satisfies MarketContext;
}

afterEach(() => {
  document.querySelector<HTMLButtonElement>('[data-action="market-close"]')?.click();
  document.body.replaceChildren();
  sessionStorage.clear();
  setLocale("zh", false);
});

it("shows both names for a conflicting translation and never combines its stock", () => {
  const data = priceIndex(sample(), context())!;
  expect(data.shops).toBe(3);
  expect(data.list.map(row => row.title)).toEqual(["碎片 · Shard", "碎片 · Fragment"]);
  expect(data.list[0]?.lots.map(row => row.price)).toEqual([100, 200]);
});

it("rejects wrong builds, unknown merchants, partial inventories and mixed sources", () => {
  const page = sample(), ctx = context();
  expect(priceIndex(page, { ...ctx, count: 1 })).toBeUndefined();
  expect(priceIndex(page, { ...ctx, shop: "er:npc:old" })).toBeUndefined();
  expect(priceIndex({ ...page, dataset_id: "eldenring" }, ctx)).toBeUndefined();
  expect(priceIndex({ ...page, build_id: "obsolete" }, ctx)).toBeUndefined();
  expect(priceIndex({ ...page, shops: [page.shops[0]!, page.shops[0]!] }, {})).toBeUndefined();
  page.shops[0]!.mod_item.sources[0]!.revision = "2026-01-01 · r9";
  expect(priceIndex(page, ctx)).toBeUndefined();
  const partial = sample();
  partial.shops[2]!.mod_item.facts[1]!.value_zh = "碎片 ×1（单价 50 卢恩）";
  expect(priceIndex(partial, ctx)).toBeUndefined();
});

it("loads once on demand, computes purchases locally and preserves the selected datasets", async () => {
  const ctx = context();
  const trigger = merchantButton(ctx);
  document.body.append(trigger);
  expect(ctx.load).not.toHaveBeenCalled();
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector(".market-total")).toBeTruthy());
  expect(document.querySelector(".market-meta")?.textContent).toBe("重铸 7.0");
  expect(document.querySelector(".market-found")).toBeNull();
  expect(document.querySelector(".market-product")?.textContent).not.toMatch(/· \d+ 家/);
  const query = document.querySelector<HTMLInputElement>(".market-query")!;
  const amount = document.querySelector<HTMLInputElement>(".market-quantity")!;
  amount.value = "3";
  amount.dispatchEvent(new Event("input"));
  expect(document.querySelector(".market-total")?.getAttribute("data-total")).toBe("400");
  const href = new URL(document.querySelector<HTMLAnchorElement>(".market-lot a")!.href);
  expect(href.searchParams.get("dataset")).toBe("reforged-guide");
  expect(href.searchParams.get("datasets")).toBe(ctx.selected.join(","));
  expect(decodeURIComponent(href.hash)).toBe("#/entry/er:npc:reforged-guide-merchant-moon");
  query.value = "FRAG";
  query.dispatchEvent(new Event("input"));
  expect(amount.value).toBe("1");
  expect(document.querySelector(".market-total")?.getAttribute("data-total")).toBe("50");
  amount.value = "3";
  amount.dispatchEvent(new Event("input"));
  expect(document.querySelector(".market-total")?.getAttribute("data-total")).toBe("100");
  expect(document.querySelector(".market-total")?.getAttribute("data-missing")).toBe("1");
  amount.value = "-1";
  amount.dispatchEvent(new Event("input"));
  expect(amount.getAttribute("aria-invalid")).toBe("true");
  expect(document.querySelector("[data-total]")).toBeNull();
  query.value = "No match";
  query.dispatchEvent(new Event("input"));
  expect(document.querySelector(".market-lot")).toBeNull();
  expect(amount.disabled).toBe(true);
  expect(ctx.load).toHaveBeenCalledOnce();
  document.querySelector<HTMLButtonElement>('[data-action="market-close"]')!.click();
  expect(document.querySelector(".merchant-market")).toBeNull();
  expect(document.activeElement).toBe(trigger);
});

it("cancels a pending price request when the owning page is left", async () => {
  const owner = new AbortController();
  const load = vi.fn().mockResolvedValue(sample());
  const trigger = document.createElement("button");
  openMerchantMarket({ ...context(load), signal: owner.signal }, trigger);
  const [signal] = load.mock.calls[0]!;
  owner.abort();
  await Promise.resolve();
  expect(signal.aborted).toBe(true);
  expect(document.querySelector(".merchant-market")).toBeNull();
});

it("offers an explicit retry for unavailable or incomplete data", async () => {
  setLocale("en", false);
  const ctx = context(vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(sample()));
  openMerchantMarket(ctx, document.createElement("button"));
  await vi.waitFor(() => expect(document.querySelector(".market-body button")?.textContent).toBe("Retry"));
  document.querySelector<HTMLButtonElement>(".market-body button")!.click();
  await vi.waitFor(() => expect(document.querySelector(".market-seller")?.textContent).toBe("Moon"));
  expect(ctx.load).toHaveBeenCalledTimes(2);
});

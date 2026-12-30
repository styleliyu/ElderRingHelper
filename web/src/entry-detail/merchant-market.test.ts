import { afterEach, expect, it, vi } from "vitest";
import { ApiClientError } from "../api/client";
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
  history.replaceState(null, "", "/ui/");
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
  expect(document.querySelector(".market-meta")?.hasAttribute("title")).toBe(false);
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
  expect(document.querySelector<HTMLElement>(".market-choice")!.hidden).toBe(true);
  expect(document.querySelector<HTMLElement>(".market-empty")!.hidden).toBe(false);
  expect(document.querySelector<HTMLElement>(".market-plan__add")!.hidden).toBe(true);
  expect(ctx.load).toHaveBeenCalledOnce();
  document.querySelector<HTMLButtonElement>('[data-action="market-close"]')!.click();
  expect(document.querySelector(".merchant-market")).toBeNull();
  expect(document.activeElement).toBe(trigger);
});

it("keeps a pending quantity when the player cancels a composition in the shop search", async () => {
  const trigger = merchantButton(context());
  document.body.append(trigger);
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector(".market-total")).toBeTruthy());
  const query = document.querySelector<HTMLInputElement>(".market-query")!;
  const quantity = document.querySelector<HTMLInputElement>(".market-quantity")!;
  query.value = "Shard";
  query.dispatchEvent(new Event("input"));
  quantity.value = "3";
  quantity.dispatchEvent(new Event("input"));
  query.dispatchEvent(new CompositionEvent("compositionstart"));
  query.value = "Shardduan";
  query.dispatchEvent(new InputEvent("input", { isComposing: true }));
  expect(document.querySelector(".market-total")?.getAttribute("data-total")).toBe("400");
  query.value = "Shard";
  query.dispatchEvent(new InputEvent("input", { isComposing: true }));
  query.dispatchEvent(new CompositionEvent("compositionend"));
  expect(quantity.value).toBe("3");
  query.dispatchEvent(new CompositionEvent("compositionstart"));
  query.value = "Fragment";
  query.dispatchEvent(new CompositionEvent("compositionend"));
  expect(quantity.value).toBe("1");
  expect(document.querySelector(".market-total")?.getAttribute("data-total")).toBe("50");
});

it("keeps each shelf identifiable without a generic item count and restores the visited row", async () => {
  const page = sample();
  const facts = page.shops[1]!.mod_item.facts[1]!;
  facts.value_zh += "、暖石 ×2（单价 80 卢恩）";
  facts.value_en += " · Stone ×2 (80 runes each)";
  const trigger = merchantButton(context(vi.fn().mockResolvedValue(page)));
  document.body.append(trigger);
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector(".market-other")).toBeTruthy());
  const shelf = document.querySelector<HTMLDetailsElement>(".market-other")!;
  const summary = shelf.querySelector("summary")!;
  expect(summary.textContent).toBe("同店另售");
  expect(summary.getAttribute("aria-label")).toContain("商人Moon");
  summary.click();
  await vi.waitFor(() => expect(shelf.querySelector(".market-pick")).toBeTruthy());
  expect(shelf.querySelector(".market-tiers")!.textContent).toContain("80 卢恩 · 限购 2");
  shelf.querySelector<HTMLButtonElement>(".market-pick")!.click();
  expect(document.querySelector(".market-choice span")!.textContent).toBe("暖石");
  document.querySelector<HTMLButtonElement>(".market-back")!.click();
  expect(document.querySelector(".market-other[open] .market-pick")).toBe(document.activeElement);
});

it("reopens a price view only for its original history entry and edition across repeated traversals", async () => {
  const ctx = context();
  const trigger = merchantButton(ctx);
  document.body.append(trigger);
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector(".market-total")).toBeTruthy());
  const fill = (field: string, value: string) => {
    const input = document.querySelector<HTMLInputElement>(field)!;
    input.value = value;
    input.dispatchEvent(new Event("input"));
  };
  fill(".market-query", "Shard");
  fill(".market-quantity", "3333");
  const seller = document.querySelectorAll<HTMLAnchorElement>(".market-seller")[1]!;
  seller.addEventListener("click", e => e.preventDefault());
  seller.focus();
  seller.click();
  trigger.remove();
  expect(document.querySelector(".merchant-market")).toBeNull();
  expect(history.state).toEqual({ marketVisit: expect.any(Number) });
  expect(location.href).not.toMatch(/Shard|3333/);
  const original = location.href;
  history.replaceState(history.state, "", "#/search");
  openMerchantMarket(ctx, trigger, true);
  expect(document.querySelector(".merchant-market")).toBeNull();
  history.replaceState(history.state, "", original);
  openMerchantMarket({ ...ctx, detailBuild: "other" }, trigger, true);
  expect(document.querySelector(".merchant-market")).toBeNull();
  for (let i = 0; i < 2; ++i) {
    const owner = new AbortController();
    const next = merchantButton({ ...ctx, signal: owner.signal });
    document.body.append(next);
    await vi.waitFor(() => expect(document.querySelector(".market-total")).toBeTruthy());
    expect(document.querySelector<HTMLInputElement>(".market-query")!.value).toBe("Shard");
    expect(document.querySelector<HTMLInputElement>(".market-quantity")!.value).toBe("3333");
    expect(document.activeElement).toBe(document.querySelectorAll(".market-seller")[1]);
    owner.abort();
    next.remove();
    expect(document.querySelector(".merchant-market")).toBeNull();
  }
  const update = vi.fn().mockResolvedValue({ ...sample(), search_build_id: "new" });
  openMerchantMarket(context(update), trigger, true);
  await vi.waitFor(() => expect(document.querySelector(".merchant-market")).toBeNull());
  expect(update).toHaveBeenCalledOnce();
});

it.each([
  [".market-seller", "add"],
  [".market-plan__seller", "remove"],
])("restores %s after the shopping list changed on a linked merchant page (%s)", async (selector, action) => {
  const ctx = context();
  const trigger = merchantButton(ctx);
  document.body.append(trigger);
  trigger.click();
  const ready = () => vi.waitFor(() => expect(document.querySelector(".market-total")).toBeTruthy());
  const press = (key: string) => document.querySelector<HTMLButtonElement>(key)!.click();
  await ready();
  press(".market-plan__add");
  press(".market-plan__toggle");
  const seller = [...document.querySelectorAll<HTMLAnchorElement>(selector)].at(-1)!;
  seller.addEventListener("click", e => e.preventDefault());
  seller.focus();
  seller.click();
  const before = { state: history.state, url: location.href };
  history.replaceState(null, "", seller.href);
  openMerchantMarket({ ...ctx, query: "Fragment" }, trigger);
  await ready();
  if (action === "remove") press(".market-plan__toggle");
  press(".market-plan__" + action);
  press('[data-action="market-close"]');
  history.replaceState(before.state, "", before.url);
  openMerchantMarket(ctx, trigger, true);
  await ready();
  expect(document.querySelectorAll(".market-plan__item")).toHaveLength(action === "add" ? 2 : 0);
  if (action === "add") {
    expect(document.activeElement).toBe(document.querySelectorAll(selector)[1]);
    expect((document.activeElement as HTMLAnchorElement).href).toBe(seller.href);
  } else {
    expect(document.activeElement).toBe(document.querySelector(".market-query"));
    expect(document.querySelector(".market-plan__toggle")?.getAttribute("aria-expanded")).toBe("false");
  }
});

it("keeps a late shop module from taking focus after the player has resumed typing", async () => {
  const ctx = context();
  const trigger = merchantButton(ctx);
  const other = document.createElement("input");
  document.body.append(trigger, other);
  trigger.focus();
  trigger.click();
  trigger.click();
  expect(trigger.getAttribute("aria-busy")).toBe("true");
  expect(document.activeElement).toBe(trigger);
  other.focus();
  other.value = "5";
  await vi.waitFor(() => expect(trigger.hasAttribute("aria-busy")).toBe(false));
  expect(ctx.load).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(other);
  expect(other.value).toBe("5");
  expect(document.querySelector(".merchant-market")).toBeNull();
  trigger.focus();
  trigger.click();
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector(".market-total")).not.toBeNull());
  expect(ctx.load).toHaveBeenCalledOnce();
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

it.each(["loading", "failed"])("restores a mobile price sheet on Forward after leaving it while %s", async state => {
  vi.stubGlobal("innerWidth", 390);
  const owner = new AbortController();
  try {
    const load = vi.fn().mockResolvedValue(sample());
    if (state === "loading") load.mockReturnValueOnce(new Promise(() => {}));
    else load.mockRejectedValueOnce(new Error("offline"));
    const ctx = { ...context(load), signal: owner.signal };
    const trigger = document.createElement("button");
    document.body.append(trigger);
    openMerchantMarket(ctx, trigger);
    if (state === "failed") await vi.waitFor(() => expect(document.querySelector(".market-body button")).not.toBeNull());
    const entry = history.state;
    expect(entry).toEqual({ marketVisit: expect.any(Number) });
    history.replaceState(null, "");
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(load.mock.calls[0]![0].aborted).toBe(true);
    expect(document.querySelector(".merchant-market")).toBeNull();
    history.replaceState(entry, "");
    openMerchantMarket(ctx, trigger, true);
    await vi.waitFor(() => expect(document.querySelector(".market-total")).not.toBeNull());
    expect(load).toHaveBeenCalledTimes(2);
    expect(history.state).toEqual(entry);
    expect(document.activeElement).toBe(document.querySelector(".market-query"));
  } finally {
    owner.abort();
    vi.unstubAllGlobals();
  }
});

it("keeps keyboard focus on a failed retry and ignores repeated activation until it settles", async () => {
  let fail!: (error: Error) => void;
  const load = vi.fn().mockRejectedValueOnce(new Error("offline"))
    .mockReturnValueOnce(new Promise((_, reject) => { fail = reject; })).mockResolvedValueOnce(sample());
  openMerchantMarket(context(load), document.createElement("button"));
  await vi.waitFor(() => expect(document.querySelector(".market-body button")).not.toBeNull());
  const retry = document.querySelector<HTMLButtonElement>(".market-body button")!;
  retry.focus();
  retry.click();
  retry.click();
  expect(load).toHaveBeenCalledTimes(2);
  expect(document.activeElement).toBe(retry);
  expect(retry.getAttribute("aria-busy")).toBe("true");
  fail(new Error("offline"));
  await vi.waitFor(() => expect(retry.hasAttribute("aria-busy")).toBe(false));
  expect(document.activeElement).toBe(retry);
  retry.click();
  await vi.waitFor(() => expect(document.querySelector(".market-total")).not.toBeNull());
  expect(load).toHaveBeenCalledTimes(3);
});

it("moves focus to Close if the inventory retry is denied", async () => {
  const load = vi.fn().mockRejectedValueOnce(new ApiClientError("slow", "http", 408))
    .mockRejectedValueOnce(new ApiClientError("当前无法访问", "http", 403));
  openMerchantMarket(context(load), document.createElement("button"));
  await vi.waitFor(() => expect(document.querySelector(".market-body button")).not.toBeNull());
  const retry = document.querySelector<HTMLButtonElement>(".market-body button")!;
  retry.focus();
  retry.click();
  await vi.waitFor(() => expect(document.querySelector(".market-body [role=status]")?.textContent).toBe("当前无法访问"));
  expect(retry.isConnected).toBe(false);
  expect(document.activeElement).toBe(document.querySelector('[data-action="market-close"]'));
  expect(load).toHaveBeenCalledTimes(2);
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

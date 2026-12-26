import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import type { BasketItem, BasketProduct } from "./merchant-basket";
import { marketIngredients, type IngredientNeed, type IngredientOffer } from "./market-ingredients";

const material = "er:material:reforged-guide-";
const merchant = "er:npc:reforged-guide-merchant-";
const edition = { version: "2.3.4.1", revision: "2026-11-01 · r14111" };

function source(id: string, nameZh: string, nameEn: string, missing: number,
  slug: string, seller: string, price: number, limit: number | null) {
  const need: IngredientNeed = { id: material + id, nameZh, nameEn, missing };
  const offer: IngredientOffer = {
    entity_id: need.id, name_zh: nameZh, name_en: nameEn, merchant_id: merchant + slug, price, limit, ...edition,
  };
  const lot: BasketProduct["lots"][number] = {
    nameZh, nameEn, condition: "", merchantId: offer.merchant_id, merchant: seller, price, limit, set: false,
  };
  const product: BasketProduct = { title: nameZh, lots: [lot] };
  return { need, offer, lot, product };
}

function pinion() {
  return source("flight-pinion", "拨风羽毛", "Flight Pinion", 3, "patches", "帕奇", 800, null);
}

function sample() {
  const records = [pinion(),
    source("stormhawk-feather", "风暴鹰羽毛", "Stormhawk Feather", 6, "gatekeeper-gostoc", "门卫葛托克", 500, 5),
    source("rada-fruit", "拉答果实", "Rada Fruit", 91, "moore", "穆尔", 300, 90)];
  const needs = [
    ...records.map(row => row.need),
    { id: material + "thin-beast-bones", nameZh: "细小兽骨", nameEn: "Thin Beast Bones", missing: 36 },
    { id: material + "rainbow-stone", nameZh: "虹彩石", nameEn: "Rainbow Stone", missing: 6 },
  ];
  return { needs, offers: records.map(row => row.offer), list: records.map(row => row.product) };
}

function mount(needs: IngredientNeed[], offers: IngredientOffer[] | undefined, list: BasketProduct[], size = 0) {
  const plan = { size, replace: vi.fn((_items: readonly BasketItem[]) => true) };
  const section = marketIngredients(needs, offers, { ...edition, list }, plan);
  document.body.append(section);
  const row = (i: number) => section.querySelector<HTMLElement>('[data-ingredient="' + needs[i]!.id + '"]')!;
  const button = (part: string) => section.querySelector<HTMLButtonElement>(".market-ingredients__" + part)!;
  const status = () => section.querySelector('[role="status"]')!.textContent;
  return { section, plan, row, button, status };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
});

describe("Crafting list to Reforged shopping list", () => {
  it("imports only the three proven products, caps finite lots and leaves unsupported costs unknown", () => {
    const { needs, offers, list } = sample();
    const { section, plan, row, button, status } = mount(needs, offers.reverse(), list.reverse());
    expect(plan.replace).not.toHaveBeenCalled();
    expect(section.querySelector(".market-ingredients__subtotal")!.textContent).toBe("可购小计 31,900 卢恩");
    expect(row(0).textContent).toContain("帕奇 · 单价 800 卢恩 · 不限量");
    expect(row(0).dataset.state).toBe("verified");
    expect(row(1).textContent).toContain("可购 5 · 2,500 卢恩");
    expect(row(2).textContent).toContain("穆尔 · 单价 300 卢恩 · 限购 90");
    for (const index of [1, 2]) {
      expect(row(index).dataset.state).toBe("partial");
      expect(row(index).textContent).toContain("仍缺 1");
    }
    for (const index of [3, 4]) {
      expect(row(index).dataset.state).toBe("unverified");
      expect(row(index).dataset.quantity).toBeUndefined();
      expect(row(index).textContent).toContain("货源未核实");
      expect(row(index).textContent).not.toContain("卢恩");
    }
    button("apply").click();
    expect(plan.replace).toHaveBeenCalledExactlyOnceWith([
      { nameZh: "拨风羽毛", nameEn: "Flight Pinion", set: false, quantity: 3 },
      { nameZh: "风暴鹰羽毛", nameEn: "Stormhawk Feather", set: false, quantity: 5 },
      { nameZh: "拉答果实", nameEn: "Rada Fruit", set: false, quantity: 90 },
    ]);
    expect(status()).toContain("制作清单保持不变");
    expect(needs.map(need => need.missing)).toEqual([3, 6, 91, 36, 6]);
  });

  it("requires a second explicit action on an existing list and lets the user back out", () => {
    const { needs, offers, list } = sample();
    const { plan, button, status } = mount(needs, offers, list, 4);
    button("apply").click();
    expect(status()).toContain("已有 4 种商品");
    expect(plan.replace).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(button("cancel"));
    button("cancel").click();
    expect(button("confirm").hidden).toBe(true);
    expect(document.activeElement).toBe(button("apply"));
    button("confirm").click();
    expect(plan.replace).not.toHaveBeenCalled();
    button("apply").click();
    plan.size = 2;
    button("confirm").click();
    expect(status()).toContain("采购单已变更");
    expect(plan.replace).not.toHaveBeenCalled();
    button("apply").click();
    button("confirm").click();
    expect(plan.replace).toHaveBeenCalledOnce();
    expect(button("confirm").hidden).toBe(true);
  });

  it("uses the live list size and cancels a pending replacement when focus moves to a different control", () => {
    const { needs, offers, list } = sample();
    const { plan, button } = mount(needs, offers, list);
    const outside = document.createElement("button");
    document.body.append(outside);
    plan.size = 1;
    button("apply").click();
    expect(plan.replace).not.toHaveBeenCalled();
    outside.focus();
    expect(button("confirm").hidden).toBe(true);
    expect(document.activeElement).toBe(outside);
    button("confirm").click();
    expect(plan.replace).not.toHaveBeenCalled();
  });

  it("shows English availability and leaves the action retryable after a refused update", () => {
    setLocale("en", false);
    const { needs, offers, list } = sample();
    const { plan, section, row, button, status } = mount(needs, offers, list);
    plan.replace.mockReturnValueOnce(false);
    expect(section.getAttribute("aria-label")).toBe("Missing ingredients");
    expect(row(1).textContent).toContain("Stormhawk Feather · Need 6");
    expect(row(1).textContent).toContain("Still short 1");
    expect(row(4).textContent).toContain("Unverified · excluded");
    button("apply").click();
    expect(status()).toContain("Import failed");
    button("apply").click();
    expect(status()).toContain("Shopping list updated");
  });

  it("requires matching IDs, both names, one unconditional unit lot and exact prices, limits and versions", () => {
    const invalid: ((model: ReturnType<typeof pinion>) => void)[] = [
      m => { m.need.id = material + "copy"; },
      m => { m.need.id = m.offer.entity_id = "er:material:other-guide-flight-pinion"; },
      m => { m.need.id = m.offer.entity_id = "er:weapon:reforged-guide-flight-pinion"; },
      m => { m.need.nameEn += " [2]"; },
      m => { m.need.nameZh += "【2】"; },
      m => { m.offer.name_en = "flight pinion"; },
      m => { m.offer.name_zh = "拨风 羽毛"; },
      m => { m.offer.version = "2.3.4.0"; },
      m => { m.offer.revision = "2026-11-01 · r14110"; },
      m => { m.offer.merchant_id = merchant + "moore"; },
      m => { m.offer.merchant_id = m.lot.merchantId = "er:npc:other-guide-merchant-patches"; },
      m => { m.lot.nameEn += " [3]"; },
      m => { m.lot.nameZh = "破损羽毛"; },
      m => { m.lot.price++; },
      m => { m.lot.limit = 1; },
      m => { m.offer.limit = 1; },
      m => { m.offer.limit = m.lot.limit = 0; },
      m => { m.offer.price = m.lot.price = Number.MAX_SAFE_INTEGER; },
      m => { m.offer.price = m.lot.price = 0; },
      m => { m.need.missing = -1; },
      m => { m.need.missing = 2.1; },
      m => { m.lot.set = true; },
      m => { m.lot.condition = "task required"; },
      m => { Object.assign(m.lot, { pack: true }); },
      m => { Object.assign(m.offer, { set: true }); },
      m => { m.product.lots.push({ ...m.lot, merchantId: merchant + "moore" }); },
      m => { m.product.lots.push({ ...m.lot, limit: 3 }); },
    ];
    for (const change of invalid) {
      const model = pinion();
      change(model);
      const { section, plan, button } = mount([model.need], [model.offer], [model.product], 2);
      expect(button("apply").disabled, change.toString()).toBe(true);
      expect(section.querySelector(".market-ingredients__subtotal")).toBeNull();
      button("apply").click();
      expect(plan.replace).not.toHaveBeenCalled();
      section.remove();
    }
  });

  it("never uses a name-only, duplicate or contradictory binding and preserves unrelated verified rows", () => {
    const p = pinion();
    for (const choices of [
      mount([p.need], undefined, [p.product]),
      mount([p.need], [], [p.product]),
      mount([p.need], [p.offer, p.offer], [p.product]),
      mount([p.need], [p.offer, { ...p.offer, entity_id: material + "another" }], [p.product]),
      mount([p.need], [p.offer], [p.product, p.product]),
      mount([p.need, p.need], [p.offer], [p.product]),
      mount([p.need, { ...p.need, id: material + "another" }], [p.offer], [p.product]),
    ]) {
      expect(choices.button("apply").disabled).toBe(true);
      expect(choices.section.textContent).not.toContain("0 卢恩");
    }
    const { needs, offers, list } = sample();
    offers[0]!.revision = "wrong";
    const { plan, button, section } = mount(needs, offers, list);
    expect(section.textContent).toContain("29,500 卢恩");
    button("apply").click();
    expect(plan.replace.mock.calls[0]![0].map(item => item.quantity)).toEqual([5, 90]);
  });

  it("excludes fulfilled ingredients and states the per-line cap separately from a merchant limit", () => {
    const p = pinion();
    p.need.missing = 10004;
    const { plan, row, button } = mount([p.need], [p.offer], [p.product]);
    expect(row(0).textContent).toContain("本单可列 9999");
    expect(row(0).textContent).toContain("仍缺 5");
    button("apply").click();
    expect(plan.replace.mock.calls[0]![0][0]!.quantity).toBe(9999);
    p.need.missing = 0;
    const empty = mount([p.need], [p.offer], [p.product]);
    expect(empty.section.querySelector("button")).toBeNull();
    expect(empty.section.textContent).toContain("没有缺料");
  });
});

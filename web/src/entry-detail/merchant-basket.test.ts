import { afterEach, expect, it, vi } from "vitest";
import { basketKey, basketSession, combineBasket, planBasket, type BasketItem, type BasketProduct } from "./merchant-basket";

type Lot = BasketProduct["lots"][number];

const blade: Lot = {
  merchantId: "kale", merchant: "咖列", nameZh: "砥石刀碎片", nameEn: "Whetblade Fragment",
  price: 6000, limit: 1, set: false, condition: "",
};
const stone = { ...blade, nameZh: "遗迹石", nameEn: "Ruin Fragment", price: 300, limit: null };
const fragment = { title: blade.nameZh, lots: [{ ...blade, price: 24000 }, blade] };
const ruin = { title: stone.nameZh, lots: [
  stone, { ...stone, merchantId: "gatekeeper-gostoc", merchant: "葛托克", price: 100, limit: 10 },
] };

function item({ nameZh, nameEn, set }: Lot, quantity: number): BasketItem {
  return { nameZh, nameEn, set, quantity };
}

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
});

it("shares Kalé's two limited tiers across additions and splits Ruin Fragments between stores", () => {
  const requests = [Object.freeze(item(blade, 1)), item(stone, 12), item(blade, 2)];
  const plan = planBasket([ruin, fragment], requests);
  expect(plan).toEqual({
    total: 31600,
    shops: [
      { merchantId: "kale", merchant: "咖列", subtotal: 30600, lines: [
        { title: blade.nameZh, set: false, price: 6000, quantity: 1, subtotal: 6000 },
        { title: blade.nameZh, set: false, price: 24000, quantity: 1, subtotal: 24000 },
        { title: stone.nameZh, set: false, price: 300, quantity: 2, subtotal: 600 },
      ] },
      { merchantId: "gatekeeper-gostoc", merchant: "葛托克", subtotal: 1000, lines: [
        { title: stone.nameZh, set: false, price: 100, quantity: 10, subtotal: 1000 },
      ] },
    ],
    shortages: [{ title: blade.nameZh, set: false, missing: 1 }],
  });
  expect(planBasket([fragment, ruin], requests)).toEqual(plan);
});

it("ignores pledge discounts and conditional supplies, even if that leaves nothing to buy", () => {
  const arrow = {
    ...blade, nameZh: "托莉娜箭", nameEn: "St. Trina's Arrow", merchantId: "imprisoned", merchant: "囚犯",
    price: 180, discount: 45, limit: null,
  };
  const finger = {
    ...blade, nameZh: "溃烂血指", nameEn: "Festering Bloody Finger", merchantId: "patches", merchant: "帕奇",
    price: 2000, limit: 5, condition: "搬到利耶尼亚远眺岛后",
  };
  const products = [{ title: arrow.nameZh, lots: [arrow] }, { title: finger.nameZh, lots: [finger] }];
  const shortages = [{ title: finger.nameZh, set: false, missing: 2 }];
  expect(planBasket(products, [item(finger, 2)])).toEqual({ total: 0, shops: [], shortages });
  expect(planBasket(products, [item(arrow, 2), item(finger, 2)])).toMatchObject({
    total: 360, shops: [{ subtotal: 360, lines: [{ price: 180, quantity: 2 }] }], shortages,
  });
});

it("separates translation collisions and per-set rows, using the price index's exact identity", () => {
  const other = { ...blade, nameEn: "Other", price: 1 };
  const bundle = { ...blade, set: true, price: 2 };
  const products = [blade, other, bundle].map(lot => ({ title: lot.nameEn, lots: [lot] }));
  expect(basketKey(item(blade, 2))).toBe(JSON.stringify([blade.nameZh, blade.nameEn, false]));
  expect(planBasket(products, [item(blade, 1), item(other, 1), item(bundle, 3)])).toMatchObject({
    total: 6003, shops: [{ lines: [{ price: 6000 }, { price: 1 }, { price: 2, quantity: 1, set: true }] }],
    shortages: [{ title: blade.nameEn, set: true, missing: 2 }],
  });
});

it("refuses unknown or ambiguous products, inconsistent shop labels and unsafe combined totals", () => {
  expect(planBasket([], [])).toEqual({ total: 0, shops: [], shortages: [] });
  const request = [item(blade, 1)];
  for (const products of [
    [ruin], [fragment, fragment], [{ title: "empty", lots: [] }],
    [{ ...fragment, lots: [blade, stone] }], [{ ...fragment, lots: [{ ...blade, merchant: "" }] }],
  ]) expect(planBasket(products, request)).toBeNull();
  for (const change of [{ merchant: "葛托克" }, { price: Number.MAX_SAFE_INTEGER }]) {
    const second = { title: stone.nameZh, lots: [{ ...stone, ...change }] };
    expect(planBasket([fragment, second], [...request, item(stone, 1)])).toBeNull();
  }
});

it("accepts up to 9999 units per merged product and fails atomically on invalid requests", () => {
  expect(combineBasket([item(blade, 1), item(stone, 9999), item(blade, 9998)])).toEqual([
    item(blade, 9999), item(stone, 9999),
  ]);
  expect(planBasket([fragment], [item(blade, 9999), item(blade, 1)])).toBeNull();
  for (const quantity of [0, -1, 1.5, NaN, Infinity, 10000]) {
    expect(planBasket([fragment], [item(blade, 1), item(blade, quantity)])).toBeNull();
  }
  for (const invalid of [{ nameEn: "x\n" }, { nameZh: "" }, { nameZh: 9 }, { set: 0 }, { quantity: "1" }]) {
    expect(combineBasket([item(blade, 1), { ...item(stone, 1), ...invalid }])).toBeNull();
  }
});

it("persists only merged identities and quantities, scoped to one library and both builds", () => {
  const session = basketSession("a:b", "c");
  const quote = { ...blade, quantity: 1 };
  expect(session.save([quote, item(blade, 1)])).toBe(true);
  const key = sessionStorage.key(0)!;
  expect(key).toContain("reforged-guide");
  expect(JSON.parse(sessionStorage.getItem(key)!)).toEqual([item(blade, 2)]);
  expect(localStorage.getItem(key)).toBeNull();
  expect(basketSession("a", "b:c").read()).toEqual([]);
  expect(basketSession("a:b", "d").read()).toEqual([]);
  const next = basketSession("d", "c");
  expect(next.read()).toEqual([]);
  expect(next.save([item(stone, 4)])).toBe(true);
  expect(session.save([item(blade, 0)])).toBe(false);
  expect(session.read()).toEqual([item(blade, 2)]);
  expect(session.save([])).toBe(true);
  expect(sessionStorage.getItem(key)).toBeNull();
  expect(next.read()).toEqual([item(stone, 4)]);
});

it("never trusts corrupt or enriched stored data or creates a key with an empty build", () => {
  const session = basketSession("d", "s");
  session.save([item(blade, 1)]);
  const key = sessionStorage.key(0)!;
  for (const bad of ["{", "null", "[null]", "{}", JSON.stringify([item(blade, 1), item(stone, -1)]),
    JSON.stringify([{ ...item(stone, 2), price: 5 }])]) {
    sessionStorage.setItem(key, bad);
    expect(session.read()).toEqual([]);
  }
  expect(basketSession("", "s").save([item(blade, 1)])).toBe(false);
  expect(basketSession("d", " ").save([item(blade, 1)])).toBe(false);
  expect(sessionStorage.length).toBe(1);
});

it("degrades gracefully on blocked storage and quota failures", () => {
  const session = basketSession("d", "s");
  function blocked(): never { throw new Error("unavailable"); }
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(blocked);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(blocked);
  vi.spyOn(Storage.prototype, "removeItem").mockImplementation(blocked);
  expect(session.read()).toEqual([]);
  expect(session.save([item(blade, 1)])).toBe(false);
  expect(session.save([])).toBe(false);
});

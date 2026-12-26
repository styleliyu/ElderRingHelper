import { expect, it } from "vitest";
import { cheapestLots, type ShopLot } from "./merchant-prices";

function lot(merchant: string, nameZh: string, nameEn: string, price: number, limit: number | null): ShopLot {
  return { merchantId: "er:npc:reforged-guide-merchant-" + merchant, nameZh, nameEn, price, limit, set: false, condition: "" };
}

const fragment = lot("kale", "砥石刀碎片", "Whetblade Fragment", 6000, 1);

it("keeps Kalé's 6000 and 24000 rune tiers separate, returns original indices and reports any shortage", () => {
  const lots = Object.freeze([Object.freeze({ ...fragment, price: 24000 }), Object.freeze(fragment)]);
  expect(cheapestLots(lots, 1)).toEqual({
    total: 6000, missing: 0, picks: [{ index: 1, quantity: 1, subtotal: 6000 }],
  });
  expect(cheapestLots(lots, 3)).toEqual({
    total: 30000, missing: 1, picks: [
      { index: 1, quantity: 1, subtotal: 6000 },
      { index: 0, quantity: 1, subtotal: 24000 },
    ],
  });
});

it("buys the ten cheaper Ruin Fragments from Gostoc before Kalé's unlimited stock", () => {
  const lots = [
    lot("kale", "遗迹石", "Ruin Fragment", 300, null),
    lot("gatekeeper-gostoc", "遗迹石", "Ruin Fragment", 100, 10),
  ];
  expect(cheapestLots(lots, 12)).toEqual({
    total: 1600, missing: 0, picks: [
      { index: 1, quantity: 10, subtotal: 1000 },
      { index: 0, quantity: 2, subtotal: 600 },
    ],
  });
});

it("never budgets the pledge price and breaks a tie in favor of unlimited stock", () => {
  const arrow = (merchant: string, price: number, limit: number | null) =>
    lot(merchant, "托莉娜箭", "St. Trina's Arrow", price, limit);
  const lots = [
    arrow("nomadic-merchant-east-limgrave", 90, 30),
    arrow("isolated-merchant-raya-lucaria-academy", 180, 50),
    { ...arrow("imprisoned-merchant-mohgwyn-dynasty-mausoleum", 180, null), discount: 45 },
  ];
  expect(cheapestLots(lots, 35)).toEqual({
    total: 3600, missing: 0, picks: [
      { index: 0, quantity: 30, subtotal: 2700 },
      { index: 2, quantity: 5, subtotal: 900 },
    ],
  });
});

it("counts bundles in sets and preserves the original order for equal finite lots", () => {
  const lantern = (merchant: string) => ({
    ...lot(merchant, "携带照明灯及武器工匠的制作笔记【8】", "Lantern + Armorer's Cookbook [8]", 2000, 1), set: true,
  });
  const lots = [lantern("isolated-merchant-weeping-peninsula"), lantern("nomadic-merchant-south-liurnia-of-the-lakes")];
  expect(cheapestLots(lots, 3)).toEqual({
    total: 4000, missing: 1, picks: [
      { index: 0, quantity: 1, subtotal: 2000 },
      { index: 1, quantity: 1, subtotal: 2000 },
    ],
  });
  expect(cheapestLots([{ ...lot("hermit-merchant-leyndell", "调香瓶(三只一组)", "Perfume Bottle (x3)", 2000, 1),
    set: true }], 2)).toEqual({ total: 2000, missing: 1, picks: [{ index: 0, quantity: 1, subtotal: 2000 }] });
});

it("excludes the additional Patches tier after his move and explains zero eligible supply", () => {
  const finger = lot("patches", "溃烂血指", "Festering Bloody Finger", 2000, 5);
  const conditional = { ...finger, condition: "搬到利耶尼亚远眺岛后" };
  expect(cheapestLots([conditional, finger], 8)).toEqual({
    total: 10000, missing: 3, picks: [{ index: 1, quantity: 5, subtotal: 10000 }],
  });
  for (const lots of [[], [conditional], [{ ...conditional, condition: "Tarnished Pack only" }]]) {
    expect(cheapestLots(lots, 8)).toEqual({ total: 0, missing: 8, picks: [] });
  }
});

it("rejects mixed exact names or units even when a mismatched tier is conditional", () => {
  for (const change of [
    { nameZh: "砥石刀" }, { nameEn: "Whetblade fragment" }, { set: true }, { merchantId: "" },
    { nameZh: " " }, { nameEn: "" }, { condition: undefined }, { set: 1 },
  ]) {
    expect(cheapestLots([fragment, { ...fragment, condition: "locked", ...change } as ShopLot], 1)).toBeNull();
  }
});

it("accepts only safe positive integral amounts and handles 9999 units at full price", () => {
  const arrow = { ...lot("nomadic-merchant-east-limgrave", "箭矢", "Arrow", 40, null), discount: 10 };
  expect(cheapestLots([arrow], 9999)).toEqual({
    total: 399960, missing: 0, picks: [{ index: 0, quantity: 9999, subtotal: 399960 }],
  });
  expect(cheapestLots([arrow], 10000)).toBeNull();
  for (const value of [0, -1, 0.1, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
    expect(cheapestLots([arrow], value)).toBeNull();
    for (const key of ["price", "limit", "discount"]) {
      expect(cheapestLots([{ ...arrow, [key]: value }], 1)).toBeNull();
    }
  }
});

it("rejects integer overflow in a batch, a requested subtotal or the final sum", () => {
  const max = Number.MAX_SAFE_INTEGER;
  expect(cheapestLots([{ ...fragment, price: max, limit: 2 }], 1)).toBeNull();
  expect(cheapestLots([{ ...fragment, price: max, limit: null }], 2)).toBeNull();
  expect(cheapestLots([fragment, { ...fragment, price: max }], 2)).toBeNull();
  expect(cheapestLots([{ ...fragment, price: max }], 1)?.total).toBe(max);
});

import { cheapestLots, type ShopLot } from "./merchant-prices";

export const BASKET_OWNER = "reforged-guide";

export interface BasketItem {
  nameZh: string;
  nameEn: string;
  set: boolean;
  quantity: number;
}

export interface BasketProduct {
  title: string;
  lots: (ShopLot & { merchant: string })[];
}

export interface BasketPlan {
  total: number;
  shops: {
    merchantId: string;
    merchant: string;
    subtotal: number;
    lines: { title: string; set: boolean; price: number; quantity: number; subtotal: number }[];
  }[];
  shortages: { title: string; set: boolean; missing: number }[];
}

type Identity = Pick<BasketItem, "nameZh" | "nameEn" | "set">;

export function basketKey(item: Identity): string {
  return JSON.stringify([item.nameZh, item.nameEn, item.set]);
}

function label(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.trim() === value && !/[\p{Cc}\p{Cs}]/u.test(value);
}

function validIdentity(item: Identity): boolean {
  return !!item && label(item.nameZh) && label(item.nameEn) && typeof item.set === "boolean";
}

export function combineBasket(items: unknown, stored = false): BasketItem[] | null {
  if (!Array.isArray(items)) return null;
  const merged = new Map<string, BasketItem>();
  for (const item of items) {
    if (!validIdentity(item) || !Number.isSafeInteger(item.quantity) || item.quantity < 1 || item.quantity > 9999) return null;
    if (stored && Object.keys(item).some(key => !["nameZh", "nameEn", "set", "quantity"].includes(key))) return null;
    const key = basketKey(item);
    const previous = merged.get(key);
    if (previous) {
      previous.quantity += item.quantity;
      if (previous.quantity > 9999) return null;
    } else {
      const { nameZh, nameEn, set, quantity } = item;
      merged.set(key, { nameZh, nameEn, set, quantity });
    }
  }
  return [...merged.values()];
}

export function planBasket(products: readonly BasketProduct[], items: readonly BasketItem[]): BasketPlan | null {
  const requests = combineBasket(items);
  if (!requests || !Array.isArray(products)) return null;
  const plan: BasketPlan = { total: 0, shops: [], shortages: [] };
  if (!requests.length) return plan;

  const byKey = new Map<string, BasketProduct>();
  for (const product of products) {
    if (!label(product?.title) || !Array.isArray(product.lots) || !validIdentity(product.lots[0])) return null;
    const key = basketKey(product.lots[0]);
    if (byKey.has(key)) return null;
    byKey.set(key, product);
  }

  const shops = new Map<string, BasketPlan["shops"][number]>();
  // Price each merged request once so separate additions share the same finite lots.
  for (const request of requests) {
    const product = byKey.get(basketKey(request));
    if (!product) return null;
    const { title, lots } = product;
    const budget = cheapestLots(lots, request.quantity);
    if (!budget || !Number.isSafeInteger(plan.total + budget.total)) return null;
    plan.total += budget.total;
    if (budget.missing) plan.shortages.push({ title, set: request.set, missing: budget.missing });
    for (const { index, quantity, subtotal } of budget.picks) {
      const { merchantId, merchant, price, set } = lots[index]!;
      if (!label(merchant)) return null;
      let shop = shops.get(merchantId);
      if (!shop) {
        shop = { merchantId, merchant, subtotal: 0, lines: [] };
        shops.set(merchantId, shop);
        plan.shops.push(shop);
      }
      if (shop.merchant !== merchant) return null;
      shop.subtotal += subtotal;
      shop.lines.push({ title, set, price, quantity, subtotal });
    }
  }
  return plan;
}

export function basketSession(detailBuild: string, searchBuild: string) {
  const key = label(detailBuild) && label(searchBuild)
    ? "elden-rag:merchant-basket:v1:" + JSON.stringify([BASKET_OWNER, detailBuild, searchBuild]) : null;
  return {
    read(): BasketItem[] {
      if (!key) return [];
      try {
        const raw = window.sessionStorage.getItem(key);
        return raw ? combineBasket(JSON.parse(raw), true) ?? [] : [];
      } catch { return []; }
    },
    save(items: readonly BasketItem[]): boolean {
      if (!key) return false;
      const rows = combineBasket(items);
      if (!rows) return false;
      try {
        if (rows.length) window.sessionStorage.setItem(key, JSON.stringify(rows));
        else window.sessionStorage.removeItem(key);
        return true;
      } catch { return false; }
    },
  };
}

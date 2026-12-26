export interface ShopLot {
  merchantId: string;
  nameZh: string;
  nameEn: string;
  price: number;
  limit: number | null;
  set: boolean;
  condition: string;
  discount?: number;
}

interface LotPick {
  index: number;
  quantity: number;
  subtotal: number;
}

function validLabel(value: string): boolean {
  return typeof value === "string" && value.length > 0 && value.trim() === value;
}

function positiveInteger(value: number): boolean {
  return Number.isSafeInteger(value) && value > 0;
}

export function cheapestLots(
  lots: readonly ShopLot[], quantity: number,
): { total: number; missing: number; picks: LotPick[] } | null {
  if (!Array.isArray(lots) || !positiveInteger(quantity) || quantity > 9999) return null;
  const first = lots[0];
  const eligible: number[] = [];
  for (let index = 0; index < lots.length; index++) {
    const lot = lots[index];
    if (!lot || !first || !validLabel(lot.merchantId) || !validLabel(lot.nameZh) || !validLabel(lot.nameEn)
      || lot.nameZh !== first.nameZh || lot.nameEn !== first.nameEn || typeof lot.set !== "boolean" || lot.set !== first.set
      || typeof lot.condition !== "string" || !positiveInteger(lot.price)
      || (lot.limit !== null && (!positiveInteger(lot.limit) || !Number.isSafeInteger(lot.price * lot.limit)))
      || (lot.discount !== undefined && !positiveInteger(lot.discount))) return null;
    if (lot.condition === "") eligible.push(index);
  }

  // A Supply Pledge is a separate unlock. Compare the unpurchased lots at their ordinary prices.
  eligible.sort((a, b) => {
    const left = lots[a]!, right = lots[b]!;
    return left.price - right.price || Number(left.limit !== null) - Number(right.limit !== null) || a - b;
  });
  const picks: LotPick[] = [];
  let total = 0, missing = quantity;
  for (const index of eligible) {
    const lot = lots[index]!;
    const count = Math.min(missing, lot.limit ?? missing);
    const subtotal = count * lot.price;
    total += subtotal;
    if (!Number.isSafeInteger(subtotal) || !Number.isSafeInteger(total)) return null;
    picks.push({ index, quantity: count, subtotal });
    missing -= count;
    if (!missing) break;
  }
  return { total, missing, picks };
}

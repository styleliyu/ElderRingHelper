import { attributes, type Attribute } from "./api/weapon-matrix";

export type PlayerStats = Partial<Record<Attribute, number>>;

const key = "elden-rag:player-stats:v1:eldenring";

function stats(value: unknown): PlayerStats | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  const result: PlayerStats = {};
  for (const [name, amount] of Object.entries(value)) {
    if (!attributes.includes(name as Attribute)) return null;
    if (amount === undefined) continue;
    if (typeof amount !== "number" || !Number.isSafeInteger(amount) || amount < 0) return null;
    result[name as Attribute] = amount;
  }
  return Object.keys(result).length ? result : null;
}

export function readPlayerStats(): PlayerStats | null {
  try {
    return stats(JSON.parse(localStorage.getItem(key) ?? "null"));
  } catch { return null; }
}

export function savePlayerStats(value: PlayerStats): boolean {
  try {
    const current = stats(value);
    if (!current) return false;
    localStorage.setItem(key, JSON.stringify(current));
    return true;
  } catch { return false; }
}

export function clearPlayerStats(): boolean {
  try {
    localStorage.removeItem(key);
    return true;
  } catch { return false; }
}

// Character points are handed to one navigation in this tab. The URL stays shareable.
export const workshopSearch = "#/search?category=weapons&type=weapon";
const transfers = new WeakMap<object, { points: PlayerStats; cancel: AbortController; hash: string }>();

export function sendWorkshopStats(owner: object, points: PlayerStats, hash = workshopSearch) {
  transfers.get(owner)?.cancel.abort();
  const cancel = new AbortController();
  const stop = () => cancel.abort();
  const timeout = window.setTimeout(stop, 15000);
  transfers.set(owner, { points: { ...points }, cancel, hash });
  for (const type of ["pointerdown", "keydown", "pagehide", "popstate", "hashchange"]) {
    window.addEventListener(type, stop, { capture: true, signal: cancel.signal });
  }
  cancel.signal.addEventListener("abort", () => {
    clearTimeout(timeout);
    transfers.delete(owner);
  }, { once: true });
}

export function takeWorkshopStats(owner: object, hash = workshopSearch) {
  const transfer = transfers.get(owner);
  if (!transfer) return;
  transfer.cancel.abort();
  if (location.hash === hash && hash === transfer.hash) return transfer.points;
}

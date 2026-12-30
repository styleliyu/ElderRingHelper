import type { EntryIdentity, ModItem, ModItemFact } from "../api/types";
import { t } from "../i18n";

export interface StockDetail {
  status: string;
  entry: Pick<EntryIdentity, "entity_id" | "entity_type" | "name_zh" | "name_en">;
  mod_item?: Pick<ModItem, "facts" | "sources"> | null;
}

export const MERCHANTS = "https://err.fandom.com/wiki/Merchants#";
export const MERCHANT_ID = /^er:npc:reforged-guide-merchant-[a-z0-9]+(?:-[a-z0-9]+)*$/;
const PACK = "仅限 Tarnished Pack 扩展";
const CONDITIONS = new Map([
  [PACK, "Tarnished Pack only"],
  ["布莱泽任务中解锁", "during Blaidd’s quest"],
  ["搬到葛瑞克王座厅后", "after moving to Godrick’s throne room"],
  ["仅限永恒轮回模式", "Eternal Return mode only"],
  ["搬到利耶尼亚远眺岛后", "after moving to Scenic Isle"],
  ["完成任务并搬回蒙流洞窟后", "after the quest and return to Murkwater Cave"],
  ["搬到火山官邸后", "after moving to Volcano Manor"],
]);

export interface Offer {
  name: string;
  nameZh: string;
  nameEn: string;
  price: number;
  limit: number | null;
  set: boolean;
  condition: string;
  pack: boolean;
  discount?: number;
}

function single(facts: ModItemFact[], zh: string, en: string): ModItemFact | undefined {
  const matches = facts.filter(row => row.label_zh.trim() === zh || row.label_en.trim() === en);
  const row = matches[0];
  return matches.length === 1 && row?.label_zh === zh && row.label_en === en ? row : undefined;
}

export function stockNameKey(name: string) {
  return name.normalize("NFKC").toLowerCase().replace(/[’‘]/gu, "'").replace(/[\s【】[\]]/gu, "");
}

export function inventoryVersion(facts: ModItemFact[]) {
  if (!Array.isArray(facts) || !facts.every(f => f && [f.label_zh, f.label_en, f.value_zh, f.value_en]
    .every(value => typeof value === "string"))) return;
  const edition = single(facts, "商店版本", "Inventory version");
  const version = edition?.value_zh.match(/^重铸 (\d+(?:\.\d+){1,5}) 商店清单。$/u)?.[1];
  if (version && edition?.value_en === "Reforged " + version + " shop inventory.") return version;
}

function shopEvidence({ entry, mod_item: item }: StockDetail) {
  if (!item || !entry.name_en?.trim() || !entry.name_zh?.trim() || !Array.isArray(item.sources)
    || !item.sources.every(s => s && typeof s.locator === "string" && typeof s.url === "string")) return;
  const version = inventoryVersion(item.facts);
  if (!version) return;
  const inventories = item.sources.filter(s => s.locator?.includes(" · inventory "));
  const source = inventories[0];
  if (inventories.length !== 1 || !source?.url?.startsWith(MERCHANTS)
    || source.locator !== "ERR Wiki · Merchants · " + entry.name_en + " · inventory " + version
    || typeof source.revision !== "string" || !/^\d{4}-\d{2}-\d{2} · r[1-9]\d*$/.test(source.revision)) return;
  try {
    if (decodeURIComponent(source.url.slice(MERCHANTS.length)).replaceAll("_", " ") !== entry.name_en) return;
  } catch { return; }
  const hasDiscountSource = item.sources.some(s => s.url === MERCHANTS + "Supply_Pledge_Items"
    && s.locator === "ERR Wiki · Merchants · Supply Pledge Items" && s.revision === source.revision);
  const pledge = single(item.facts, "供货誓约", "Supply Pledge");
  const amount = Number(pledge?.value_zh.match(/^从零买齐所需限量商品共需 ([1-9]\d*) 卢恩，可领取供货誓约。$/u)?.[1]);
  const pledgeCost = Number.isSafeInteger(amount) && pledge?.value_en ===
    "Buying the required limited stock from scratch costs " + amount + " runes and unlocks the Supply Pledge."
    ? amount : undefined;
  return { version, revision: source.revision, pledgeCost, hasDiscountSource };
}

function offer(zh: string, en: string, finite: boolean): Offer | null {
  const match = /^([^×（）]+?)(?: ×([1-9]\d*))?（(?:(单价|每组) )?([1-9]\d*) 卢恩(?:，([^，（）]+))?）$/u.exec(zh);
  if (!match || finite !== Boolean(match[2]) || finite !== Boolean(match[3])) return null;
  const name = match[1]!;
  const english = en.split(finite ? " ×" : " (")[0]!;
  if (!name.trim() || !english.trim() || name.trim() !== name || english.trim() !== english || english.includes("×")) return null;
  const price = Number(match[4]);
  const limit = finite ? Number(match[2]) : null;
  const set = match[3] === "每组";
  if (!Number.isSafeInteger(price * (limit ?? 1))) return null;
  const extra = match[5] ?? "";
  const priceMatch = /^咖列折后 ([1-9]\d*)$/u.exec(extra);
  const discount = priceMatch ? Number(priceMatch[1]) : undefined;
  if (discount !== undefined && (finite || discount * 4 !== price)) return null;
  const condition = CONDITIONS.get(extra);
  if (extra && !condition && !discount) return null;
  // Reconstruct the corresponding English tier, including quantity, unit and any qualifying clause.
  const suffix = discount ? discount + " at Kalé with pledge" : condition;
  const unit = finite ? (set ? " per set" : " each") : "";
  const expected = english + (finite ? " ×" + limit : "") + " (" + price + " runes" + unit + (suffix ? ", " + suffix : "") + ")";
  if (expected !== en) return null;
  return { name: t(name, english), nameZh: name, nameEn: english, price, limit, set, discount, pack: extra === PACK,
    condition: condition ? t(extra, condition) : "" };
}

function parseGroup(fact: ModItemFact) {
  const label = /^(不?限量商品)( [1-9]\d*)?$/u.exec(fact.label_zh);
  if (!label) return;
  const finite = label[1] === "限量商品";
  if (fact.label_en !== (finite ? "Limited stock" : "Unlimited stock") + (label[2] ?? "")) return;
  const zh = fact.value_zh.split("、");
  const en = fact.value_en.split(" · ");
  if (zh.length !== en.length || zh.length > (finite ? 4 : 3)) return;
  const rows: Offer[] = [];
  for (const [i, name] of zh.entries()) {
    const row = offer(name, en[i]!, finite);
    if (!row) return;
    rows.push(row);
  }
  return { key: fact.label_zh, finite, rows, part: Number(label[2] ?? 0) };
}

export function inventory(detail: StockDetail, dataset: string) {
  const { entry, mod_item: item } = detail;
  if (dataset !== "reforged-guide" || entry.entity_type !== "npc" || detail.status !== "found"
    || !MERCHANT_ID.test(entry.entity_id) || !item) return;
  const evidence = shopEvidence(detail);
  if (!evidence) return;
  const raw = item.facts.filter(f => /^(?:不?限量商品)/u.test(f.label_zh.trim())
    || /^(?:un)?limited stock/i.test(f.label_en.trim()));
  const groups = raw.flatMap(f => {
    const group = parseGroup(f);
    return group && single(item.facts, f.label_zh, f.label_en) ? [group] : [];
  });
  const parts = [true, false].map(finite => groups.filter(g => g.finite === finite));
  const complete = groups.length === raw.length && parts.every(list =>
    list.every((group, i) => group.part === (list.length === 1 ? 0 : i + 1)));
  const limited = groups.filter(g => g.finite).flatMap(g => g.rows);
  const required = limited.reduce((sum, r) => sum + (r.pack ? 0 : r.price * r.limit!), 0);
  const pledge = complete && evidence.pledgeCost === required ? required : undefined;
  const keys = new Set(["商店版本"]);
  if (pledge) keys.add("供货誓约");
  const rows: Offer[] = [];
  for (const group of groups) {
    if (group.rows.some(r => r.discount) && !(pledge && evidence.hasDiscountSource)) continue;
    keys.add(group.key);
    rows.push(...group.rows);
  }
  if (!rows.length) return;
  const partial = !complete || groups.some(g => !keys.has(g.key));
  const { version, revision } = evidence;
  return { rows, keys, version, revision, partial, pledge, raw };
}

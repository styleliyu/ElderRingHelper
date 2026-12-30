import type { EntryDetailResponse, GuideLink, ModItemFact } from "../api/types";
import { hasText, verifiedGuideLinks } from "./guide-link-data";
import { inventoryVersion, MERCHANT_ID, MERCHANTS, stockNameKey as key, type inventory, type Offer } from "./guide-stock-data";

type Stock = NonNullable<ReturnType<typeof inventory>>;
const GOODS = /^er:(?:ammo|armor|consumable|item|material|shield|spirit_ash|talisman|weapon):reforged-guide-[a-z0-9]+(?:-[a-z0-9]+)*$/;

function readable(detail: EntryDetailResponse, dataset: string) {
  const { entry } = detail;
  return dataset === "reforged-guide" && detail.profile === "local-full" && detail.status === "found"
    && detail.schema_version === "entry-detail-v1" && hasText(detail.build_id) && hasText(detail.data_version)
    && (!("dataset_id" in detail) || detail.dataset_id === dataset) && entry.subcategory === "mod_guide"
    && hasText(entry.entity_id) && entry.entity_id.split(":")[1] === entry.entity_type
    && hasText(entry.name_zh) && hasText(entry.name_en) && ["available", "partial"].includes(entry.availability)
    && Array.isArray(detail.sections)
    && detail.sections.some(row => row?.kind === "overview" && ["available", "partial"].includes(row.availability));
}

function related(link: GuideLink, direction: GuideLink["direction"], item: string) {
  return link.kind === "related" && link.direction === direction && link.evidence_id === item
    && link.recipe == null && link.qualifier_zh == null && link.qualifier_en == null;
}

function spelling(name: string) {
  return name.toLowerCase().replaceAll(" ", "");
}

// The inventory has already checked both translations. Preserve each tier's
// condition in both languages, including when only one language is on screen.
function tier(offer: Offer, zh: string, en: string) {
  const { price, limit, set, discount } = offer;
  const cap = limit === null ? "不限量" : "限购 " + limit;
  const stock = limit === null ? "unlimited" : "stock " + limit;
  let cn = cap + "，" + (set ? "每组 " : "单价 ") + price + " 卢恩";
  let english = stock + " at " + price + " runes " + (set ? "per set" : "each");
  if (discount) {
    cn += "，取得供货誓约后在咖列处每件 " + discount + " 卢恩";
    english += ", " + discount + " at Kalé with the Supply Pledge";
  } else if (offer.condition) {
    const extra = zh.match(/ 卢恩，([^，（）]+)）$/u)?.[1];
    const clause = en.match(/ runes(?: each| per set)?, (.+)\)$/u)?.[1];
    if (!extra || !clause) return;
    cn += "（" + extra + "）";
    english += " (" + clause + ")";
  }
  return { cn, english };
}

export function stockItemLinks(detail: EntryDetailResponse, dataset: string, stock: Stock) {
  const targets = new Map<Offer, string>();
  if (stock.partial || !readable(detail, dataset) || !MERCHANT_ID.test(detail.entry.entity_id)) return targets;
  const links = verifiedGuideLinks(detail, dataset);
  if (!links.length || !inventorySources(detail, stock)?.has(detail.entry.name_en!)) return targets;
  const zh = stock.raw.flatMap(fact => fact.value_zh.split("、"));
  const en = stock.raw.flatMap(fact => fact.value_en.split(" · "));
  const rows = stock.rows.map((offer, i) => ({ offer, quote: tier(offer, zh[i]!, en[i]!) }));
  for (const offer of stock.rows) {
    const cn = key(offer.nameZh), english = key(offer.nameEn);
    const matches = links.filter(link => key(link.name_zh) === cn || key(link.name_en) === english);
    const [link] = matches;
    if (!link || matches.length !== 1 || !related(link, "incoming", link.entity_id) || !GOODS.test(link.entity_id)
        || link.name_zh !== offer.nameZh || spelling(link.name_en) !== spelling(offer.nameEn)
        || links.some(other => other !== link && other.entity_id === link.entity_id)) continue;
    const lots = rows.filter(row => key(row.offer.nameZh) === cn || key(row.offer.nameEn) === english);
    if (lots.some(row => !row.quote || row.offer.nameZh !== offer.nameZh || row.offer.nameEn !== offer.nameEn
        || row.offer.set !== offer.set)) continue;
    // An item's quote can list limited stock first, just as the shop presents it.
    const matchesQuote = () => link.evidence_zh === detail.entry.name_zh + "出售，" + lots.map(row => row.quote!.cn).join("、") + "。"
      && link.evidence_en === "Sold by " + detail.entry.name_en + ", " + lots.map(row => row.quote!.english).join(" / ") + ".";
    if (!matchesQuote()) {
      lots.sort((a, b) => Number(a.offer.limit === null) - Number(b.offer.limit === null));
      if (!matchesQuote()) continue;
    }
    targets.set(offer, link.entity_id);
  }
  return targets;
}

function inventorySources(detail: EntryDetailResponse, stock?: Stock) {
  const item = detail.mod_item;
  if (!item || !Array.isArray(item.sources)) return;
  const version = inventoryVersion(item.facts);
  if (!version || (stock && stock.version !== version)) return;
  const sellers = new Set<string>();
  let revision = stock?.revision ?? "";
  for (const ref of item.sources) {
    if (!ref || typeof ref.url !== "string" || typeof ref.locator !== "string") return;
    if (!ref.url.startsWith(MERCHANTS) && !ref.locator.startsWith("ERR Wiki · Merchants · ")) continue;
    if (!ref.url.startsWith(MERCHANTS) || !/^\d{4}-\d{2}-\d{2} · r[1-9]\d*$/.test(ref.revision)
        || (revision && revision !== ref.revision)) return;
    revision = ref.revision;
    if (ref.url === MERCHANTS + "Supply_Pledge_Items" && ref.locator === "ERR Wiki · Merchants · Supply Pledge Items") continue;
    let merchant: string;
    try { merchant = decodeURIComponent(ref.url.slice(MERCHANTS.length)).replaceAll("_", " "); } catch { return; }
    const shop = "ERR Wiki · Merchants · " + merchant;
    const stock = shop + " · inventory " + version;
    if (ref.locator === shop && item.sources.some(other => other?.url === ref.url
        && other.revision === revision && other.locator === stock)) continue;
    if (sellers.has(merchant) || ref.locator !== stock) return;
    sellers.add(merchant);
  }
  return sellers;
}

export function sellerLinks(detail: EntryDetailResponse, dataset: string, links: GuideLink[]) {
  const targets = new Map<ModItemFact, GuideLink>();
  if (!links.length || !readable(detail, dataset) || !GOODS.test(detail.entry.entity_id)) return targets;
  const sources = inventorySources(detail);
  if (!sources?.size) return targets;
  const facts = detail.mod_item!.facts;
  for (const fact of facts) {
    const label = /^商店货源( [1-9]\d*)?$/u.exec(fact?.label_zh);
    if (!label || fact.label_en !== "Shop" + (label[1] ?? "")
        || facts.some(other => other !== fact && (other?.label_zh === fact.label_zh || other?.label_en === fact.label_en
          || other?.value_zh === fact.value_zh || other?.value_en === fact.value_en))) continue;
    const matches = links.filter(link => link.entity_type === "npc"
      && (link.evidence_zh === fact.value_zh || link.evidence_en === fact.value_en));
    const [link] = matches;
    if (!link || matches.length !== 1 || !related(link, "outgoing", detail.entry.entity_id)
        || !MERCHANT_ID.test(link.entity_id) || !sources.has(link.name_en)
        || link.evidence_zh !== fact.value_zh || link.evidence_en !== fact.value_en
        || !fact.value_zh.startsWith(link.name_zh + "出售，") || !fact.value_en.startsWith("Sold by " + link.name_en + ", ")
        || links.some(other => other !== link && (other.entity_id === link.entity_id
          || key(other.name_zh) === key(link.name_zh) || key(other.name_en) === key(link.name_en)))) continue;
    targets.set(fact, link);
  }
  return targets;
}

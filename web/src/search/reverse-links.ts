import { itemTypes } from "../api/map-routes";
import { isEnchantmentMedium } from "../api/enchantment-medium";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import type { LookupApi } from "./icon-lookup";
import { questItems, readAcquisition, readDrops, readGuide, readRemembrance, visibleRecords } from "./reverse-sources";
import { readCrafting, readEnchantableWeapons, readGrace, readMap, readProvider, readQuestPlaces, readQuests } from "./reverse-queries";

export interface ReverseContext {
  api: LookupApi;
  book: DatasetChoice;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  current: () => boolean;
  href: (id: string, anchor?: string) => string;
  page: (hash: string) => string;
}

export interface ReverseLink { label: string; href: string }
export interface ReverseRow extends ReverseLink { note?: string; related?: ReverseLink[] }
export interface ReverseGroup {
  title: string;
  rows: ReverseRow[];
  total?: number;
  all?: ReverseLink;
  more?: () => Promise<ReverseGroup>;
}

const items = new Set<string>(itemTypes);
const providers = new Set(["character", "npc", "creature", "boss"]);
export const skillTarget = (type: string) => ["weapon", "shield", "skill", "ash_of_war"].includes(type);

export function supported(owner: string, type: string) {
  return items.has(type) || providers.has(type) || type === "location" || type === "skill"
    || (owner.endsWith("-guide") && ["other_npc", "class", "mechanic"].includes(type));
}

export function canLookupInLibrary(book: DatasetChoice) {
  const caps = book.capabilities;
  if (!book.available || !caps || caps.detail === false) return false;
  return caps.detail === true || (!book.id.endsWith("-guide") && caps.entry_links === true)
    || (book.id === "eldenring" && Boolean(caps.map_routes || caps.quest_places || caps.quest_rewards || caps.provided_items || caps.wiki_topics));
}

export function canLookupTarget(book: DatasetChoice | undefined, type: string) {
  if (!book || !canLookupInLibrary(book) || !supported(book.id, type)) return false;
  const caps = book.capabilities!;
  if (book.id.endsWith("-guide")) return caps.detail === true;
  if (skillTarget(type) && caps.entry_links) return true;
  if (type === "location") return book.id === "eldenring" && Boolean(caps.map_routes || caps.quest_places);
  if (providers.has(type)) return Boolean(caps.detail || (book.id === "eldenring" && caps.provided_items));
  return items.has(type) && Boolean(caps.detail || (book.id === "eldenring"
    && (caps.map_routes || (caps.quest_rewards && type !== "ammo") || caps.wiki_topics)));
}

export function reverseReads(ctx: ReverseContext): Promise<ReverseGroup[]>[] {
  const { api, book, detail } = ctx;
  const caps = book.capabilities!;
  if (book.id.endsWith("-guide")) return [readGuide(ctx)];
  const type = detail.entry.entity_type;
  const item = items.has(type);
  const provider = providers.has(type);
  const vanilla = book.id === "eldenring" && api.datasetId === book.id;
  const reads: Promise<ReverseGroup[]>[] = [];
  const records = item ? visibleRecords(detail) : [];
  const drops = (item || provider) && caps.detail ? readDrops(ctx) : [];
  if (provider && vanilla && caps.provided_items && api.providedItems) {
    const items = readProvider(ctx, drops.length > 0);
    reads.push(items);
    if (drops.length) reads.push(items.then(groups => groups.some(group => group.rows.length) ? [] : drops, () => drops));
  } else if (drops.length) reads.push(Promise.resolve(drops));
  if (provider && caps.detail) reads.push(questItems(ctx));
  if (records.length && caps.detail) reads.push(readAcquisition(ctx, records));
  if ((item || type === "location") && vanilla && caps.map_routes && api.mapPage) reads.push(readMap(ctx));
  if (type === "location" && vanilla && caps.map_routes && api.mapPage) reads.push(readGrace(ctx));
  if (type === "location" && vanilla && caps.quest_places && api.questPlaces) reads.push(readQuestPlaces(ctx));
  if (vanilla && caps.weapon_matrix && api.enchantableWeapons && isEnchantmentMedium(detail)) {
    reads.push(readEnchantableWeapons(ctx));
  }
  if (item && type !== "ammo" && vanilla && caps.quest_rewards && api.questRewards) reads.push(readQuests(ctx));
  if (item && (detail.remembrance_rewards?.length || records.some(row => row.acquisition_type === "remembrance_exchange"))) {
    reads.push(readRemembrance(ctx, records));
  }
  if (item && caps.detail && detail.links?.crafting && api.crafting) reads.push(readCrafting(ctx));
  return reads;
}

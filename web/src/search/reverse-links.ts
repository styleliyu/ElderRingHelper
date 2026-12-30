import { itemTypes } from "../api/map-routes";
import { isEnchantmentMedium } from "../api/enchantment-medium";
import type { DatasetChoice, EntryDetailResponse } from "../api/types";
import { isNameOnlyCatalog } from "../dataset-selection";
import { isActionableAcquisitionRecord } from "../entry-detail/acquisition-view";
import { getLocale } from "../i18n";
import type { LookupApi } from "./icon-lookup";
import { readingRelations } from "./reverse-reading";
import { canReadCookbook, readCookbook } from "./reverse-recipes";
import { readQuestText } from "./reverse-quest-text";
import { canReadMentions, readMentions } from "./reverse-mentions";
import { questItems, readAcquisition, readDrops, readGuide, readRemembrance, visibleRecords } from "./reverse-sources";
import { readCrafting, readEnchantableWeapons, readGrace, readMap, readProvider, readQuestPlaces, readQuests } from "./reverse-queries";

export interface ReverseContext {
  api: LookupApi;
  article?: HTMLElement;
  mentionsReady?: Promise<void>;
  providedLimit?: number;
  book: DatasetChoice;
  detail: EntryDetailResponse;
  signal: AbortSignal;
  current: () => boolean;
  href: (id: string, anchor?: string) => string;
  page: (hash: string) => string;
}

export interface ReverseLink { label: string; href: string }
export interface ReverseRecipe {
  id: string;
  label: string;
  load: () => Promise<{ links: ReverseLink[]; note?: string } | undefined>;
}
export interface ReverseRow extends ReverseLink {
  note?: string;
  directions?: string;
  related?: ReverseLink[];
  recipe?: ReverseRecipe;
  trial?: ReverseLink;
}
export interface ReverseGroup {
  kind?: "mentions" | "provided" | "built_in" | "ash_compatible";
  title: string;
  rows: ReverseRow[];
  total?: number;
  all?: ReverseLink;
  more?: (limit?: number) => Promise<ReverseGroup>;
}

const items = new Set<string>(itemTypes);
const providers = new Set(["character", "npc", "creature", "boss"]);
export const skillTarget = (type: string) => ["weapon", "shield", "skill", "ash_of_war"].includes(type);

export function supported(owner: string, type: string) {
  return items.has(type) || providers.has(type) || type === "location" || type === "skill"
    || (owner === "eldenring" && type === "class")
    || (["eldenring", "convergence", "the-hollow-throne"].includes(owner) && type === "mechanic")
    || (owner.endsWith("-guide") && ["other_npc", "class", "mechanic"].includes(type));
}

export function canLookupInLibrary(book: DatasetChoice) {
  const caps = book.capabilities;
  if (!book.available || !caps || caps.detail === false || isNameOnlyCatalog(book)) return false;
  return caps.detail === true || (!book.id.endsWith("-guide") && caps.entry_links === true)
    || (book.id === "eldenring" && Boolean(caps.map_routes || caps.quest_places || caps.quest_rewards || caps.provided_items || caps.wiki_topics));
}

export function canLookupTarget(book: DatasetChoice | undefined, type: string) {
  if (!book || !canLookupInLibrary(book) || !supported(book.id, type)) return false;
  const caps = book.capabilities!;
  if (book.id.endsWith("-guide")) return caps.detail === true;
  if (type === "class" || type === "mechanic") return caps.detail === true && caps.entry_links === true;
  if (skillTarget(type) && caps.entry_links) return true;
  if (type === "location") return (caps.detail === true && caps.entry_links === true)
    || (book.id === "eldenring" && Boolean(caps.map_routes || caps.quest_places));
  if (providers.has(type)) return Boolean(caps.detail || (book.id === "eldenring" && caps.provided_items));
  return items.has(type) && Boolean(caps.detail || (book.id === "eldenring"
    && (caps.map_routes || (caps.quest_rewards && type !== "ammo") || caps.wiki_topics)));
}

type Reader = (ctx: ReverseContext) => Promise<ReverseGroup[]> | Promise<ReverseGroup[]>[];

// The entry already has its detail. Plan the same reads as the dialog without starting them.
function readers({ api, book, detail }: Pick<ReverseContext, "api" | "book" | "detail">): Reader[] {
  const caps = book.capabilities!;
  const reads: Reader[] = [];
  const mentions = canReadMentions({ api, book, detail });
  if (book.id.endsWith("-guide")) {
    if (detail.guide_links?.length || detail.mod_item?.acquisition_evidence?.length) reads.push(readGuide);
    if (mentions) reads.push(readMentions);
    return reads;
  }
  const type = detail.entry.entity_type;
  const item = items.has(type);
  const provider = providers.has(type);
  const vanilla = book.id === "eldenring" && api.datasetId === book.id;
  const records = item ? visibleRecords(detail) : [];
  const visible = (kind: string) => caps.detail && detail.sections.some(section =>
    section.kind === kind && section.data && ["available", "partial"].includes(section.availability));
  const hasDrops = (item || provider) && visible("drops");
  const provided = provider && vanilla && caps.provided_items && api.providedItems;
  if (provided || hasDrops) reads.push(ctx => {
    const drops = hasDrops ? readDrops(ctx) : [];
    if (!provided) return Promise.resolve(drops);
    const list = readProvider(ctx, drops.length > 0);
    if (!drops.length) return list;
    return [list, list.then(groups => groups.some(group => group.rows.length) ? [] : drops, () => drops)];
  });
  if (provider && visible("questline")) {
    reads.push(questItems);
    if (vanilla && type === "character") reads.push(readQuestText);
  }
  const acquisitions = caps.detail && records.some(isActionableAcquisitionRecord);
  const quests = item && type !== "ammo" && vanilla && caps.quest_rewards && api.questRewards;
  if (acquisitions || quests) reads.push(ctx => {
    const steps = quests && readQuests(ctx);
    const tasks = steps ? [steps] : [];
    if (acquisitions) tasks.push(readAcquisition(ctx, records, steps ? steps.catch(() => []) : undefined));
    return tasks;
  });
  if ((item || type === "location") && vanilla && caps.map_routes && api.mapPage) reads.push(readMap);
  if (type === "location" && vanilla && caps.map_routes && api.mapPage) reads.push(readGrace);
  if (type === "location" && vanilla && caps.quest_places && api.questPlaces) reads.push(readQuestPlaces);
  if (vanilla && caps.weapon_matrix && api.enchantableWeapons && isEnchantmentMedium(detail)) {
    reads.push(readEnchantableWeapons);
  }
  if (item && (detail.remembrance_rewards?.length || (vanilla && caps.wiki_topics && api.readTopic
    && records.some(row => row.acquisition_type === "remembrance_exchange" && row.acquisition_id)))) {
    reads.push(ctx => readRemembrance(ctx, records));
  }
  if (item && caps.detail && detail.links?.crafting && api.crafting) reads.push(readCrafting);
  if (vanilla && canReadCookbook({ api, book, detail })) reads.push(readCookbook);
  if (vanilla && caps.detail) reads.push(...readingRelations({ api, book, detail }));
  if (mentions) reads.push(readMentions);
  return reads;
}

export function canReadSkillLinks(api: LookupApi, book: DatasetChoice, type: string) {
  return skillTarget(type) && !book.id.endsWith("-guide") && book.capabilities?.entry_links && Boolean(api.entryLinks);
}

export function canLookupEntry(api: LookupApi, book: DatasetChoice, detail: EntryDetailResponse) {
  const type = detail.entry.entity_type;
  return canLookupTarget(book, type) && (canReadSkillLinks(api, book, type) || readers({ api, book, detail }).length > 0);
}

export function reverseReads(ctx: ReverseContext): Promise<ReverseGroup[]>[] {
  const { api, book, detail, signal } = ctx;
  const { build_id: build, data_version: version, entry } = detail;
  const { entity_id: id, entity_type: type, detail_kind: kind, name_zh: name, name_en: english } = entry;
  const owner = book.id, clientOwner = api.datasetId, release = book.release?.release, locale = getLocale();
  const current = () => ctx.current() && !signal.aborted && getLocale() === locale
    && book.id === owner && api.datasetId === clientOwner && (!clientOwner || clientOwner === owner)
    && book.release?.release === release && detail.status === "found" && detail.profile === "local-full"
    && canLookupTarget(book, type) && detail.build_id === build && detail.data_version === version
    && (!("dataset_id" in detail) || detail.dataset_id === owner) && detail.entry === entry
    && entry.entity_id === id && entry.entity_type === type && entry.detail_kind === kind
    && entry.name_zh === name && entry.name_en === english && ["available", "partial"].includes(entry.availability);
  if (!current()) return [];
  return readers(ctx).flatMap(read => read({ ...ctx, current })).map(async result => {
    const groups = await result;
    return current() ? groups : [];
  });
}

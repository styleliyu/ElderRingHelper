import type { DatasetCapabilities, DatasetChoice, EntryDetailResponse, EntrySummaryItem } from "../api/types";
import { isNameOnlyCatalog } from "../dataset-selection";
import { parseDetailState, serializeDetailState } from "../entry-detail/state";
import { AFFINITY_LABELS_EN, t } from "../i18n";
import { entryHash } from "../router";

export interface Visit {
  owner: string;
  build: string;
  id: string;
  config: string;
  section?: string;
}

const KEY = "atlas.recent";
const LIMIT = 24;

export function visitKey({ owner, build, id }: Visit) {
  return JSON.stringify([owner, build, id]);
}

// Directory targets only. Row, stage, source and mention identifiers stay out of local history.
const sections = new Map<string, [string, string, (keyof DatasetCapabilities)?]>([
  ["section-overview", ["概览", "Overview"]],
  ["section-starting-class", ["职业属性与导引", "Class Guide"]],
  ["section-mechanic", ["机制规则", "Mechanics"]],
  ["section-equipment", ["装备效果", "Equipment"]],
  ["section-weapon", ["武器数值", "Weapon Stats"]],
  ["section-armor", ["防具数值", "Armor Stats"]],
  ["section-spell", ["法术需求", "Spell Stats"]],
  ["section-skill", ["战技", "Skill"]],
  ["section-enemy", ["敌人数值", "Enemy Stats"]],
  ["section-drops", ["掉落", "Drops"]],
  ["section-acquisition", ["获取", "Acquisition"]],
  ["section-geography", ["地点", "Locations"]],
  ["section-dataset-diff", ["差异对照", "Mod Diff"]],
  ["section-biography", ["人物资料", "Biography"]],
  ["section-questline", ["支线", "Questline"]],
  ["section-dialogue-archive", ["人物对白", "Dialogue"]],
  ["section-evidence", ["来源", "Sources"]],
  ["section-relations", ["人物关系", "Relationships"]],
  ["section-crafting", ["制作关系", "Crafting"]],
  ["section-guide-links", ["相关词条", "Related entries"]],
  ["guide-excerpt", ["图鉴摘录", "Guide excerpt"]],
  ["section-mentions", ["正文提及", "Mentions", "entry_links"]],
  ["section-cookbook", ["笔记配方", "Cookbook recipes", "entry_links"]],
  ["section-skill-links", ["关联装备", "Linked equipment", "entry_links"]],
  ["section-provided-items", ["可获得的物品", "Obtainable items", "provided_items"]],
  ["section-quest-rewards", ["支线获取线索", "Quest clues", "quest_rewards"]],
  ["section-quest-item-mentions", ["支线提及", "Quest mentions", "quest_rewards"]],
  ["section-quest-places", ["相关支线步骤", "Related quest steps", "quest_places"]],
  ["section-enchantable-weapons", ["可附魔武器", "Enchantable weapons", "weapon_matrix"]],
]);

function localSection(value: unknown): value is string {
  return typeof value === "string" && sections.has(value)
    && ["http:", "https:"].includes(location.protocol) && ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
}

function configuration(query: URLSearchParams) {
  const state = parseDetailState(query);
  if (state.upgradeLevel !== null && state.upgradeLevel > 25) state.upgradeLevel = null;
  if (!Object.hasOwn(AFFINITY_LABELS_EN, state.affinity.replace(/^affinity:/, ""))) state.affinity = "";
  return serializeDetailState(state);
}

function write(entries: Visit[]) {
  try {
    const rows = entries.slice(0, LIMIT).map(({ owner, build, id, config, section }) => ({
      owner, build, id, config: Object.fromEntries(new URLSearchParams(config)), section,
    }));
    if (rows.length) localStorage.setItem(KEY, JSON.stringify(rows));
    else localStorage.removeItem(KEY);
    return true;
  } catch { return false; }
}

function address(owner: unknown, build: unknown, id: unknown) {
  if (typeof owner !== "string" || !/^[a-z][a-z0-9-]{0,47}$/.test(owner)
    || typeof build !== "string" || !/^[A-Za-z0-9._-]{1,96}$/.test(build)
    || typeof id !== "string" || !/^[A-Za-z0-9_.:-]{1,256}$/.test(id)) return;
  return { owner, build, id };
}

function readVisit(row: unknown): Visit | undefined {
  if (!row || typeof row !== "object") return;
  const { owner, build, id, config, section } = row as Record<string, unknown>;
  const entry = address(owner, build, id);
  if (!entry) return;
  // Read the old config string without rewriting storage merely by visiting home.
  let query: URLSearchParams;
  if (typeof config === "string" && config.length <= 300) {
    query = new URLSearchParams(config);
  } else if (config && typeof config === "object" && !Array.isArray(config)) {
    query = new URLSearchParams();
    for (const key of ["context", "upgrade", "affinity"]) {
      const value = (config as Record<string, unknown>)[key];
      if (typeof value === "string" && value.length <= 40) query.set(key, value);
    }
  } else return;
  return { ...entry, config: configuration(query).toString(), ...(localSection(section) ? { section } : {}) };
}

function storedVisits(): Visit[] | undefined {
  let raw: string | null;
  try { raw = localStorage.getItem(KEY); } catch { return; }
  try {
    const list: unknown = JSON.parse(raw ?? "[]");
    if (!Array.isArray(list)) return [];
    const entries = new Map<string, Visit>();
    for (const row of list) {
      const visit = readVisit(row);
      if (!visit) continue;
      const key = visitKey(visit);
      if (!entries.has(key)) entries.set(key, visit);
      if (entries.size === LIMIT) break;
    }
    return [...entries.values()];
  } catch { return []; }
}

export function recentVisits(): Visit[] {
  return storedVisits() ?? [];
}

export function forgetVisits(owners: string[]) {
  const visits = storedVisits();
  return !!visits && write(visits.filter(item => !owners.includes(item.owner)));
}

export function forgetVisit(visit: Visit) {
  const visits = storedVisits();
  if (!visits) return false;
  const key = visitKey(visit);
  return write(visits.filter(item => visitKey(item) !== key));
}

export function recordVisit(owner: string, detail: EntryDetailResponse, query: URLSearchParams) {
  const entry = address(owner, detail.build_id, detail.entry?.entity_id);
  if (detail.status !== "found" || !entry || ("dataset_id" in detail && detail.dataset_id !== owner)) return;
  const visits = storedVisits();
  if (!visits) return;
  const section = visits.find(item => item.owner === owner && item.build === entry.build && item.id === entry.id)?.section;
  const tail = visits.filter(item => item.owner !== owner || (item.build === entry.build && item.id !== entry.id));
  write([{ ...entry, config: configuration(query).toString(), section }, ...tail]);
}

export function recordVisitSection(owner: string, detail: EntryDetailResponse, anchor: string) {
  if (detail.status !== "found" || detail.profile !== "local-full" || !localSection(anchor)
    || ("dataset_id" in detail && detail.dataset_id !== owner)) return;
  const visits = recentVisits();
  const visit = visits.find(item => item.owner === owner && item.build === detail.build_id && item.id === detail.entry?.entity_id);
  if (!visit || visit.section === anchor) return;
  visit.section = anchor;
  write(visits);
}

export function visitSectionLabel(visit: Visit, book: DatasetChoice, summary: EntrySummaryItem) {
  const { section, owner } = visit;
  if (!localSection(section) || owner !== book.id || summary.entity_id !== visit.id || !book.available
    || isNameOnlyCatalog(book) || book.capabilities?.detail !== true
    || (book.release && (book.release.dataset !== owner || book.release.game !== "eldenring"))) return;
  const [zh, en, capability] = sections.get(section)!;
  const guide = owner.endsWith("-guide");
  if (guide && !["section-overview", "section-guide-links", "guide-excerpt", "section-mentions"].includes(section)) return;
  if (!guide && (section === "guide-excerpt" || section === "section-guide-links")) return;
  const required = guide && section === "section-mentions" ? "guide_mentions" : capability;
  if (required && book.capabilities?.[required] !== true) return;
  if (section === "section-weapon" && summary.entity_type === "shield") return t("盾牌数值", "Shield Stats");
  return t(zh, en);
}

export function readingLink(visit: Visit, includeSection = true) {
  const config = configuration(new URLSearchParams(visit.config));
  if (includeSection && localSection(visit.section)) config.set("anchor", visit.section);
  return entryHash(visit.id) + (config.size ? "?" + config : "");
}

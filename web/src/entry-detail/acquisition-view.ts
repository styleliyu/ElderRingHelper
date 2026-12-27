import type { DetailSection, DropRelationData } from "../api/types";
import {
  containsHan, displayGameVersion, record as asRecord, records as asRecords, resolveModDatasetFromSection, text as cleanText,
} from "./section-data";
import { entryHash } from "../router";
import { ACQUISITION_LABELS_EN, datasetDisplayLabel, displayEntryNames, isEn, t } from "../i18n";
import { questStageAnchor } from "./quest-text";
import { publicSourceUrl } from "./source-links";
import "./acquisition-view.css";

const ACQUISITION_LABELS: Record<string, string> = {
  author_guide: "作者说明",
  pickup: "拾取",
  map_lot: "地图拾取",
  chest: "宝箱",
  merchant: "商人购买",
  enemy_drop: "敌人掉落",
  boss_reward: "首领奖励",
  remembrance_exchange: "追忆兑换",
  dragon_communion_exchange: "龙飨兑换",
  ash_duplication: "战灰复制",
  quest_reward: "任务奖励",
  crafting: "制作",
  starting_equipment: "初始装备",
  unknown: "获取线索",
  drop: "敌人掉落",
  purchase: "购买",
  reward: "奖励",
  quest: "任务获得",
  starting: "初始获得",
};

const ACQUISITION_INTERNAL_RE = /(?:[A-Za-z]+Param|事件旗标|发放根|连续奖励行|同组奖励记录|cost_type_[0-9]+|^(?:未核验|unmapped|unknown)$)/i;

const TRAILING_AUDIT_SUFFIX_RE = /(?:[；;，,]\s*(?:完整触发条件|具体任务条件|具体解锁物品|具体首领身份|各触发分支|其他制作条件|出现条件|通行路线|交换或归还条件|实际商店开放|实际开放的商店|价格修正和交换材料|回复与其他使用条件)[^。；;]*?尚未(?:完整)?核验[。.]?)/g;

const ACQUISITION_CURRENCY_LABELS: Record<string, readonly [string, string]> = {
  runes: ["卢恩", "Runes"],
  dragon_heart: ["龙心脏", "Dragon Heart"],
  remembrance: ["追忆", "Remembrance"],
  lost_ashes_of_war: ["丧失战灰", "Lost Ashes of War"],
  starlight_shard: ["星光碎片", "Starlight Shard"],
};

function el<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function stripAuditText(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed || ACQUISITION_INTERNAL_RE.test(trimmed)) return null;
  const cleaned = trimmed
    .replace(/（(?:掉落实例的)?直线位置参考[；;][^）]*?尚未(?:完整)?核验）/g, "（直线位置参考）")
    .replace(TRAILING_AUDIT_SUFFIX_RE, "")
    .replace(/[；;，,\s]+$/g, "")
    .trim();
  if (!cleaned || ACQUISITION_INTERNAL_RE.test(cleaned) || /尚未(?:完整)?核验[。.]?$/.test(cleaned)) {
    return null;
  }
  return cleaned;
}

function formatCurrencySummary(mapping: Record<string, unknown>): string | null {
  const currency = cleanText(mapping.currency);
  const qty = mapping.quantity;
  if (!currency || typeof qty !== "number" || !Number.isFinite(qty)) return null;
  if (currency === "runes" && qty === 0 && typeof mapping.summary_zh === "string" && mapping.summary_zh.includes("尚未核验")) {
    return null;
  }
  const labels = ACQUISITION_CURRENCY_LABELS[currency];
  if (!labels) return null;
  const unit = isEn() ? labels[1] : labels[0];
  const outQty = mapping.output_quantity;
  const yieldSuffix =
    typeof outQty === "number" && outQty > 1
      ? isEn()
        ? ` (yields ×${outQty})`
        : `（获得 ×${outQty}）`
      : "";
  return `${qty} ${unit}${yieldSuffix}`;
}

function isUnconfirmedCondition(value: unknown): boolean {
  const status = asRecord(value)?.mapping_status;
  return status === "unmapped" || status === "unknown" || status === "ambiguous";
}

function extractReadableConditions(value: unknown): { text: string | null; entityId: string | null }[] {
  const items = Array.isArray(value) ? value : value == null ? [] : [value];
  const out: { text: string | null; entityId: string | null }[] = [];
  for (const item of items) {
    const mapping = asRecord(item);
    if (mapping) {
      if (isUnconfirmedCondition(mapping)) continue;
      const target = cleanText(mapping.entity_id);
      const currencyText = formatCurrencySummary(mapping);
      const rawSummary =
        currencyText
        ?? (isEn()
          ? (cleanText(mapping.summary_en)
            ?? (containsHan(cleanText(mapping.summary)) ? null : cleanText(mapping.summary))
            ?? cleanText(mapping.description)
            ?? cleanText(mapping.text)
            ?? cleanText(mapping.summary_zh)
            ?? cleanText(mapping.summary))
          : (cleanText(mapping.summary_zh)
            ?? cleanText(mapping.summary)
            ?? cleanText(mapping.description)
            ?? cleanText(mapping.text)));
      const readable = rawSummary ? stripAuditText(rawSummary) : null;
      if (!readable && !target) continue;
      out.push({ text: readable, entityId: target });
    } else {
      const rawStr = cleanText(item);
      const readable = rawStr ? stripAuditText(rawStr) : null;
      if (readable) out.push({ text: readable, entityId: null });
    }
  }
  return out;
}

const GRACE_DISTANCE_RE = /^距赐福[“"「]([^”"」]+)[”"」]约\s*(\d+(?:\.\d+)?)\s*米(?:（[^）]*）|\([^)]*\))?$/;
const INITIAL_VISIBLE_ACQUISITIONS = 5;

type RecordData = Record<string, unknown>;
interface Route {
  item: RecordData;
  ids: string[];
  refs: RecordData[];
}

function sourceVersions(item: RecordData): string[] {
  return [...new Set(asRecords(item.source_refs)
    .map(ref => cleanText(ref.game_version))
    .filter((version): version is string => Boolean(version)))].sort();
}

function shopIdentity(item: RecordData): string | null {
  if (item.acquisition_type !== "merchant" || typeof item.acquisition_id !== "string") return null;
  // Both importers put the ShopLineupParam row and the exact equipment member after their own prefix.
  return /^(?:er-ap:\d+|p10-shop):(\d+:er:[a-z_]+:\d+)$/.exec(item.acquisition_id)?.[1] ?? null;
}

function sameShopOffer(located: RecordData, bare: RecordData): boolean {
  const places = ["region", "region_zh", "location", "location_zh"];
  if (!places.some(field => cleanText(located[field])) || places.some(field => cleanText(bare[field]))) return false;
  const versions = sourceVersions(located);
  if (!cleanText(located.game_version) && !versions.length) return false;
  const revisions = new Set([...asRecords(located.source_refs), ...asRecords(bare.source_refs)]
    .filter(ref => ref.source_id === "local_regulation")
    .map(ref => cleanText(ref.revision)));
  if (revisions.size > 1) return false;
  if (JSON.stringify(versions) !== JSON.stringify(sourceVersions(bare))) return false;
  const fields = ["source_entity_id", "earliest_stage", "is_repeatable", "game_version", "prerequisites", "requirements"];
  return fields.every(key => JSON.stringify(located[key]) === JSON.stringify(bare[key]));
}

function guideIdentity(item: RecordData): string | null {
  const [condition] = asRecords(item.prerequisites);
  if (condition?.mapping_status !== "in_game_guide" || !Array.isArray(item.prerequisites)
    || item.prerequisites.length !== 1 || item.requirements != null || !cleanText(condition.summary_zh)) return null;
  const content = { ...condition };
  delete content.document_id;
  return JSON.stringify([item.acquisition_type, item.region, item.region_zh, item.location, item.location_zh,
    item.earliest_stage, item.source_entity_id, item.is_repeatable, item.game_version, sourceVersions(item), content]);
}

function collectRoutes(items: RecordData[], datasetId?: string): Route[] {
  const guides = new Map<string, Route>();
  const shops = new Map<string, Route[]>();
  const routes: Route[] = [];
  for (const item of items) {
    const id = cleanText(item.acquisition_id);
    const refs = asRecords(item.source_refs);
    const guideKey = guideIdentity(item);
    const sameGuide = guideKey ? guides.get(guideKey) : undefined;
    if (sameGuide) {
      if (id) sameGuide.ids.push(id);
      sameGuide.refs.push(...refs);
      continue;
    }
    const route = { item, ids: id ? [id] : [], refs };
    routes.push(route);
    if (guideKey) guides.set(guideKey, route);
    const key = datasetId === "eldenring" ? shopIdentity(item) : null;
    if (key) {
      const family = shops.get(key) ?? [];
      family.push(route);
      shops.set(key, family);
    }
  }
  const hidden = new Set<Route>();
  for (const family of shops.values()) {
    if (family.length !== 2) continue;
    const located = family.find(route => route.ids[0]?.startsWith("er-ap:"));
    const bare = family.find(route => route.ids[0]?.startsWith("p10-shop:"));
    if (!located || !bare || !sameShopOffer(located.item, bare.item)) continue;
    located.ids.push(...bare.ids);
    located.refs.push(...bare.refs);
    hidden.add(bare);
  }
  return routes.filter(route => !hidden.has(route));
}

const revealers = new WeakMap<HTMLElement, (id: string) => HTMLElement | null>();

export function revealAcquisition(section: HTMLElement, acquisitionId: string): HTMLElement | null {
  return revealers.get(section)?.(acquisitionId) ?? null;
}

function stripRegionPrefix(region: string | null, location: string | null): string | null {
  const reg = region?.trim();
  const loc = location?.trim();
  if (!reg || !loc) return loc || null;
  const escaped = reg.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const stripped = loc.replace(new RegExp(`^${escaped}\\s*(?:::|·|\\||—|–)\\s*`, "i"), "").trim();
  return stripped && stripped.toLowerCase() !== reg.toLowerCase() ? stripped : null;
}

export function formatRegionAndLocation(region: string | null, location: string | null): string {
  return [region?.trim(), stripRegionPrefix(region, location)].filter(Boolean).join(" · ");
}

interface GraceAggregate {
  grace: string;
  minDist: number;
  maxDist: number;
  count: number;
}

function parseGraceSegments(raw: string): { graces: GraceAggregate[]; remainder: string[] } | null {
  const parts = raw
    .split(/[；;]\s*/)
    .map((seg) => stripAuditText(seg))
    .filter((seg): seg is string => Boolean(seg));
  if (!parts.length) return null;
  const byGrace = new Map<string, GraceAggregate>();
  const remainder: string[] = [];
  for (const part of parts) {
    const match = GRACE_DISTANCE_RE.exec(part);
    if (!match) {
      remainder.push(part);
      continue;
    }
    const grace = match[1]!.trim();
    const dist = Number(match[2]);
    if (!Number.isFinite(dist)) {
      remainder.push(part);
      continue;
    }
    const prev = byGrace.get(grace);
    if (prev) {
      prev.minDist = Math.min(prev.minDist, dist);
      prev.maxDist = Math.max(prev.maxDist, dist);
      prev.count += 1;
    } else {
      byGrace.set(grace, { grace, minDist: dist, maxDist: dist, count: 1 });
    }
  }
  if (!byGrace.size) return null;
  return {
    graces: [...byGrace.values()].sort((a, b) => a.minDist - b.minDist || b.count - a.count || a.grace.localeCompare(b.grace)),
    remainder: [...new Set(remainder)],
  };
}

function formatGraceAggregateText(agg: GraceAggregate): string {
  const distRange = agg.minDist === agg.maxDist
    ? (isEn() ? `~${agg.minDist}m` : `约 ${agg.minDist} 米`)
    : (isEn() ? `~${agg.minDist}–${agg.maxDist}m` : `约 ${agg.minDist}–${agg.maxDist} 米`);
  if (isEn()) {
    return agg.count > 1
      ? `Near "${agg.grace}" (${agg.count} spots, ${distRange})`
      : `Near "${agg.grace}" (${distRange})`;
  }
  return agg.count > 1
    ? `赐福「${agg.grace}」附近（${agg.count} 处，${distRange}）`
    : `赐福「${agg.grace}」附近（${distRange}）`;
}

function cleanPlace(value: unknown): string | null {
  const raw = cleanText(value);
  if (!raw) return null;
  const parsed = parseGraceSegments(raw);
  if (parsed && parsed.graces.length > 0 && parsed.remainder.length === 0) {
    // Collapse redundant per-instance distances around the same Site of Grace.
    const compact = parsed.graces.map(formatGraceAggregateText);
    return compact.join(isEn() ? "; " : "；");
  }
  const parts = raw
    .split(/[；;]\s*(?=距赐福)/)
    .map((seg) => stripAuditText(seg))
    .filter((seg): seg is string => Boolean(seg));
  if (!parts.length) return null;
  return [...new Set(parts)].join("；");
}

function pureDrop(item: RecordData): GraceAggregate[] | null {
  if (!["enemy_drop", "drop"].includes(String(item.acquisition_type))) return null;
  if (cleanText(item.source_entity_id) || cleanText(item.earliest_stage)) return null;
  if ([item.requirements, item.prerequisites].some(value => value != null && (!Array.isArray(value) || value.length))) return null;
  const raw = cleanText(item.location_zh) ?? cleanText(item.location);
  const parsed = raw && parseGraceSegments(raw);
  return parsed && !parsed.remainder.length ? parsed.graces : null;
}

interface AggregatedGraceDropCard extends Route {
  kind: "aggregated_grace_drop";
  regionLabel: string | null;
  grace: GraceAggregate;
}

type AcquisitionRenderEntry = (Route & { kind: "record" }) | AggregatedGraceDropCard;

function aggregatePureGraceDrops(routes: Route[]) {
  const drops = routes.map(route => pureDrop(route.item));
  const dropCount = drops.filter(Boolean).length;
  const entries: AcquisitionRenderEntry[] = [];
  const groups = new Map<string, AggregatedGraceDropCard>();
  const sites = new Set<string>();
  for (const [index, route] of routes.entries()) {
    const graces = drops[index];
    if (!graces || dropCount < 2) {
      entries.push({ kind: "record", ...route });
      continue;
    }
    const { item, refs, ids } = route;
    const region = regionName(item);
    const siteKey = (grace: GraceAggregate) => JSON.stringify([item.region, item.region_zh, grace.grace]);
    for (const grace of graces) sites.add(siteKey(grace));
    // One acquisition ID must still resolve to one card when the source names multiple sites.
    if (graces.length !== 1) {
      entries.push({ kind: "record", ...route });
      continue;
    }
    const grace = graces[0]!;
    const key = JSON.stringify([siteKey(grace), item.acquisition_type, item.is_repeatable, item.game_version, sourceVersions(item)]);
    const existing = groups.get(key);
    if (existing) {
      existing.grace.minDist = Math.min(existing.grace.minDist, grace.minDist);
      existing.grace.maxDist = Math.max(existing.grace.maxDist, grace.maxDist);
      existing.grace.count += grace.count;
      existing.ids.push(...ids);
      existing.refs.push(...refs);
    } else {
      groups.set(key, {
        kind: "aggregated_grace_drop", item, refs: [...refs], ids: [...ids], regionLabel: region, grace: { ...grace },
      });
    }
  }
  const byFrequency = [...groups.values()].sort((a, b) => b.grace.count - a.grace.count
    || a.grace.minDist - b.grace.minDist || a.grace.grace.localeCompare(b.grace.grace));
  return { entries: [...entries, ...byFrequency], dropCount, siteCount: sites.size };
}

export function isActionableAcquisitionRecord(item: Record<string, unknown>): boolean {
  const kind = cleanText(item.acquisition_type) ?? "unknown";
  const hasPlace = Boolean(
    cleanPlace(item.location)
    || cleanPlace(item.location_zh)
    || cleanPlace(item.region)
    || cleanPlace(item.region_zh),
  );
  const reqs = extractReadableConditions(item.requirements);
  const prereqs = extractReadableConditions(item.prerequisites);
  const hasReadableCondition = reqs.length > 0 || prereqs.length > 0;
  if ((kind === "crafting" || kind === "starting_equipment") && (hasReadableCondition || hasPlace || asRecords(item.source_refs).length > 0)) {
    return true;
  }
  return Boolean(hasPlace || cleanText(item.source_entity_id) || cleanText(item.earliest_stage) || hasReadableCondition);
}

function sourceLabel(id: unknown): string | null {
  switch (id) {
    case "local_regulation": return t("游戏参数", "Game parameters");
    case "p10_local_original_game": return t("原版游戏记录", "Base game records");
    case "local_game_zh_text":
    case "local_game_en_text": return t("游戏内文本", "In-game text");
    case "er_archipelago_locations": return t("地点资料 · ER Archipelago", "Locations · ER Archipelago");
    case "p10_archipelago_vanilla_tables": return t("原版数据表 · ER Archipelago", "Base game tables · ER Archipelago");
    case "detail_recipes":
    case "detail_recipe_edges": return t("制作配方", "Crafting recipes");
    case "er_quest_tracker": return "er-quest-tracker · mhogeveen";
    case "questpath_lang_zh_cn":
    case "questpath_lang_en": return "QuestPath-Lang · QuestPath contributors";
    default: return null;
  }
}

function appendSourceLinks(parent: HTMLElement, refs: RecordData[]): void {
  const labels = new Set<string>();
  const urls = new Set<string>();
  for (const ref of refs) {
    const label = sourceLabel(ref.source_id);
    if (label) labels.add(label);
    const url = publicSourceUrl(cleanText(ref.url));
    if (url) urls.add(url.href);
  }
  if (!urls.size && !labels.size) return;
  const disclosure = el("details", "questline-evidence acquisition-references");
  disclosure.append(el("summary", undefined, t("参考来源", "References")));
  for (const label of labels) disclosure.append(el("span", undefined, label));
  for (const url of urls) {
    const link = el("a", "text-link", new URL(url).hostname);
    link.href = url;
    link.rel = "noopener noreferrer";
    disclosure.append(link);
  }
  parent.append(disclosure);
}

export function methodLabel(kind: string): string {
  const labels = isEn() ? ACQUISITION_LABELS_EN : ACQUISITION_LABELS;
  return Object.hasOwn(labels, kind) ? labels[kind]! : t("获取线索", "Acquisition Clue");
}

const MAP_CODE_RE = /\bm\d{2}(?:_\d{2}){1,3}\b/gi;
const REGION_PENDING_RE = /\s*(?:\(region unconfirmed\)|（区域待确认）)$/i;

function placeName(value: unknown): string | null {
  const raw = cleanText(value);
  if (!raw) return null;
  const cleaned = raw.replace(REGION_PENDING_RE, "").replace(MAP_CODE_RE, "").trim();
  return /^\(\d+\)$/.test(cleaned) ? null : cleanPlace(cleaned);
}

function localizedHint(location: string | null): string | null {
  if (!location) return null;
  const match = /^(near|around|at|from) (.+)$/i.exec(location);
  if (!match) return null;
  const subject = match[2]!;
  switch (match[1]!.toLowerCase()) {
    case "near": return `${subject} 附近`;
    case "around": return `${subject} 周边`;
    case "at": return `位于 ${subject}`;
    case "from": return subject === "Nomadic Merchant" ? "流浪商人" : `从 ${subject} 处获得`;
    default: return null;
  }
}

export function regionName(item: RecordData): string | null {
  const region = isEn() ? placeName(item.region) ?? placeName(item.region_zh)
    : placeName(item.region_zh) ?? placeName(item.region);
  const pending = [item.location, item.location_zh, item.region, item.region_zh]
    .some(value => typeof value === "string" && REGION_PENDING_RE.test(value));
  if (!region || !pending) return region;
  return isEn() ? `${region} (region unconfirmed)` : `${region}（区域待确认）`;
}

function acquisitionPlaceParts(item: RecordData) {
  const isAp = cleanText(item.acquisition_id)?.startsWith("er-ap:");
  const region = placeName(item.region);
  const regionZh = placeName(item.region_zh);
  const withoutRegion = (value: unknown) => stripRegionPrefix(regionZh, stripRegionPrefix(region, placeName(value)));
  let raw = cleanText(item.location);
  if (isAp && raw?.includes(" :: ")) {
    // Only ER Archipelago encodes "region :: item - clue". Keep hyphens inside both names.
    const row = raw.slice(raw.indexOf(" :: ") + 4);
    const action = row.match(/ - ((?:near|around|at|from|reward from|dropped by) .+)$/i);
    const separator = row.indexOf(" - ");
    raw = action?.[1] ?? (separator < 0 ? null : row.slice(separator + 3));
  }
  const original = withoutRegion(raw);
  const localized = withoutRegion(item.location_zh) ?? (isAp && !isEn() ? localizedHint(original) : null);
  const place = isEn() ? original ?? localized : localized ?? original;
  return { original, localized, place };
}

export function acquisitionLocationLabel(item: {
  acquisition_id: string | null;
  location: string | null;
  location_zh: string | null;
  region: string | null;
  region_zh: string | null;
}): string {
  return acquisitionPlaceParts(item).place ?? "";
}

function appendPlace(card: HTMLElement, item: RecordData): void {
  const { original, localized, place } = acquisitionPlaceParts(item);
  const region = regionName(item);
  const text = formatRegionAndLocation(region, place);
  if (text) card.append(el("p", undefined, text));
  if (!isEn() && localized && original && original !== localized) {
    const disclosure = el("details", "acquisition-original");
    disclosure.append(
      el("summary", undefined, "英文地点"),
      el("p", "muted", formatRegionAndLocation(placeName(item.region), original)),
    );
    card.append(disclosure);
  }
  if (!place && (item.location || item.location_zh || region)) {
    card.append(el("p", "acquisition-caveat", t("具体位置待确认。", "Exact location unconfirmed.")));
  } else if (!place && !item.source_entity_id && item.acquisition_type === "merchant") {
    card.append(el("p", "acquisition-caveat", t("商人与出售地点待确认。", "Merchant and location unconfirmed.")));
  } else if ([item.location, item.location_zh].some(value => typeof value === "string" && parseGraceSegments(value))) {
    card.append(el("p", "acquisition-caveat", t("与赐福的距离按直线估算。", "Distances from Sites of Grace are straight-line estimates.")));
  }
}

function appendConditionGroup(card: HTMLElement, label: string, value: unknown, ordered = false): void {
  const items = extractReadableConditions(value);
  if (!items.length) return;
  const list = el(items.length > 1 && ordered ? "ol" : "ul", "acquisition-conditions");
  for (const item of items) {
    const line = el("li", undefined, item.text ?? "");
    if (item.entityId) {
      const link = el("a", "text-link", t("查看词条", "View Entry"));
      link.href = entryHash(item.entityId);
      line.append(item.text ? " " : "", link);
    }
    list.append(line);
  }
  card.append(el("h4", undefined, label), list);
}

export function renderPublicAcquisitionSection(
  section: DetailSection,
  datasetId?: string,
  allSections?: DetailSection[],
): HTMLElement {
  const shell = el("section", "detail-section");
  shell.dataset.sectionKind = "acquisition";
  shell.append(el("h2", undefined, t("如何获得", "Acquisition")));

  const unconfirmedCopy = t("暂未确认获取方式。", "Acquisition method unconfirmed.");

  if (section.availability === "no_data") {
    shell.append(el("p", "muted acquisition-unconfirmed", unconfirmedCopy));
    return shell;
  }
  if (section.availability !== "available" && section.availability !== "partial") {
    const restrictedCopy = section.availability === "restricted_by_profile"
      ? [t("当前资料范围未开放", "Unavailable in Current Scope"), t("此部分未包含在当前可用的数据范围中。", "This section is not included in the active data scope.")]
      : [t("暂不可用", "Temporarily Unavailable"), t("这部分资料目前无法展示。", "This section cannot be displayed right now.")];
    const panel = el("div", `detail-availability detail-availability--${section.availability}`);
    panel.append(el("strong", undefined, restrictedCopy[0]), el("p", undefined, restrictedCopy[1]));
    shell.append(panel);
    return shell;
  }

  const items = collectRoutes(asRecords(section.data?.records).filter(isActionableAcquisitionRecord), datasetId);
  if (!items.length) {
    shell.append(el("p", "muted acquisition-unconfirmed", unconfirmedCopy));
    return shell;
  }

  const { entries, dropCount, siteCount } = aggregatePureGraceDrops(items);
  const versionOf = (entry: AcquisitionRenderEntry) => displayGameVersion(cleanText(entry.item.game_version))
    ?? entry.refs.map(ref => displayGameVersion(cleanText(ref.game_version))).find(Boolean);
  const showVersion = new Set(entries.map(versionOf).filter(Boolean)).size > 1;
  const dropsSection = allSections?.find(sec => sec.kind === "drops" && ["available", "partial"].includes(sec.availability));
  const dropData = dropsSection?.data as unknown as DropRelationData | null | undefined;
  const dropCreatures = dropData?.direction === "item_to_creatures" ? (dropData.entities ?? []) : [];

  const summaryBar = siteCount ? el("div", "acquisition-aggregate-summary") : null;
  if (summaryBar) {
    summaryBar.append(el(
      "p",
      "muted",
      isEn()
        ? `${dropCount} drop records near ${siteCount} Sites of Grace. Distances are straight-line estimates.`
        : `${dropCount} 条掉落线索，分布在 ${siteCount} 处赐福附近。距离按直线估算。`,
    ));
    if (dropCreatures.length > 0) {
      const creatureRow = el("div", "detail-tag-list");
      creatureRow.append(el("span", "muted", t("已验证掉落敌人：", "Verified droppers: ")));
      for (const creature of dropCreatures.slice(0, 6)) {
        const names = displayEntryNames(creature.name_zh, creature.name_en);
        const link = el("a", "detail-tag", names.primary || t("查看敌人", "View enemy"));
        link.href = entryHash(creature.entity_id);
        creatureRow.append(link);
      }
      summaryBar.append(creatureRow);
    }
    shell.append(summaryBar);
  }

  const list = el("ol", "acquisition-list");

  const renderBody = (entry: AcquisitionRenderEntry): HTMLLIElement => {
    if (entry.kind === "aggregated_grace_drop") {
      const card = el("li", "acquisition-card acquisition-card--aggregated");
      const heading = el("strong", undefined, t("敌人掉落", "Enemy Drop"));
      card.append(heading);
      const placeLine = entry.regionLabel
        ? `${entry.regionLabel} · ${formatGraceAggregateText(entry.grace)}`
        : formatGraceAggregateText(entry.grace);
      card.append(el("p", undefined, placeLine));
      return card;
    }

    const { item } = entry;
    const card = el("li", "acquisition-card");
    const kind = cleanText(item.acquisition_type) ?? "unknown";
    card.append(el("strong", undefined, methodLabel(kind)));
    appendPlace(card, item);

    const stage = cleanText(item.earliest_stage);
    const stageNumber = stage?.match(/^er:quest:[^:]+:stage:s(\d+)$/)?.[1];
    const actor = cleanText(item.source_entity_id);
    if (stageNumber && stage && actor) {
      const link = el("a", "text-link", isEn() ? `View Quest Stage ${stageNumber}` : `查看支线第 ${stageNumber} 阶段`);
      link.href = `${entryHash(actor)}?anchor=${encodeURIComponent(questStageAnchor(stage))}`;
      card.append(link);
    } else {
      if (stage && !stage.startsWith("er:")) {
        card.append(el("p", "muted", isEn() ? `Earliest stage: ${stage}` : `最早阶段：${stage}`));
      }
      if (actor) {
        const actorLink = el("a", "text-link", t("查看关联来源", "View Source Entry"));
        actorLink.href = entryHash(actor);
        card.append(actorLink);
      }
    }

    const steps = Array.isArray(item.prerequisites) && item.prerequisites.length > 1;
    appendConditionGroup(card, steps ? t("前置条件与步骤", "Prerequisites and steps") : t("前置条件", "Prerequisites"), item.prerequisites, steps);
    const cost = Array.isArray(item.requirements) && item.requirements.length === 1
      ? asRecord(item.requirements[0]) : asRecord(item.requirements);
    const price = kind === "merchant" && cost && !cost.entity_id && !isUnconfirmedCondition(cost)
      ? formatCurrencySummary(cost) : null;
    if (price) {
      const line = el("p", "acquisition-price");
      line.append(el("span", undefined, t("标价", "Price")), price);
      card.append(line);
    } else if (kind === "author_guide") {
      appendConditionGroup(card, t("取得说明", "Instructions"), item.requirements, true);
    } else if (kind === "crafting") {
      appendConditionGroup(card, t("制作材料", "Ingredients"), item.requirements);
    } else {
      appendConditionGroup(card, t("其他要求", "Requirements"), item.requirements);
    }
    if ([item.prerequisites, item.requirements].some(value =>
      (Array.isArray(value) ? value : [value]).some(isUnconfirmedCondition))) {
      card.append(el("p", "acquisition-caveat", t("部分条件仍待确认。", "Some conditions remain unconfirmed.")));
    }
    if (asRecords(item.prerequisites).some((row) => row.mapping_status === "in_game_guide")) {
      const guideDataset = resolveModDatasetFromSection(section, datasetId);
      const guideSource =
        guideDataset === "convergence"
          ? t("来源：法魂职业指南", "Source: Convergence Class Guide")
          : guideDataset
            ? isEn()
              ? `Source: ${datasetDisplayLabel(guideDataset)} Guide`
              : `来源：${datasetDisplayLabel(guideDataset)}指南`
            : t("来源：游戏内职业指南", "Source: In-Game Class Guide");
      card.append(el("p", "muted", guideSource));
    }
    return card;
  };

  const cards = new Map<AcquisitionRenderEntry, HTMLLIElement>();
  const cardFor = (entry: AcquisitionRenderEntry): HTMLLIElement => {
    const cached = cards.get(entry);
    if (cached) return cached;
    const { item, ids } = entry;
    const card = renderBody(entry);
    if (ids[0]) {
      card.dataset.acquisitionId = ids[0];
      card.dataset.acquisitionIds = JSON.stringify([...new Set(ids)]);
    }
    const version = versionOf(entry);
    if (showVersion && version) {
      card.append(el("p", "muted", isEn() ? `Version ${version}` : `版本 ${version}`));
    }
    appendSourceLinks(card, entry.refs);
    if (item.is_repeatable === true) card.append(el("span", "detail-tag", t("可重复获得", "Repeatable")));
    if (item.is_repeatable === false) card.append(el("span", "detail-tag", t("不可重复获得", "One-time only")));
    cards.set(entry, card);
    return card;
  };

  const methodFor = (entry: AcquisitionRenderEntry) => cleanText(entry.item.acquisition_type) ?? "unknown";
  const methods = new Map<string, number>();
  for (const entry of entries) {
    const method = methodFor(entry);
    methods.set(method, (methods.get(method) ?? 0) + 1);
  }
  let expanded = false;
  const filter = el("select");
  const toggle = el("button", "button button--quiet acquisition-more-toggle");
  toggle.type = "button";

  const filtered = () => filter.value ? entries.filter(entry => methodFor(entry) === filter.value) : entries;
  const renderList = () => {
    const selected = filtered();
    const extra = selected.length - INITIAL_VISIBLE_ACQUISITIONS;
    const visible = expanded ? selected : selected.slice(0, INITIAL_VISIBLE_ACQUISITIONS);
    list.replaceChildren(...visible.map(cardFor));
    list.classList.toggle("acquisition-list--single", selected.length === 1);
    if (summaryBar) summaryBar.hidden = !selected.some(entry => ["enemy_drop", "drop"].includes(methodFor(entry)));
    toggle.hidden = extra <= 0;
    toggle.setAttribute("aria-expanded", String(expanded));
    if (toggle.hidden) {
      toggle.textContent = "";
      return;
    }
    toggle.textContent = expanded ? t("收起更多获取记录", "Show fewer acquisition records")
      : t(`展开其余 ${extra} 条获取记录`, `Show ${extra} more acquisition record${extra === 1 ? "" : "s"}`);
  };
  if (methods.size > 1 && entries.length > INITIAL_VISIBLE_ACQUISITIONS) {
    const toolbar = el("label", "acquisition-filter", t("获取方式", "Acquisition method"));
    const all = el("option", undefined, t(`全部（${entries.length}）`, `All (${entries.length})`));
    all.value = "";
    filter.append(all);
    for (const [method, count] of methods) {
      const option = el("option", undefined, t(`${methodLabel(method)}（${count}）`, `${methodLabel(method)} (${count})`));
      option.value = method;
      filter.append(option);
    }
    filter.onchange = () => {
      expanded = false;
      renderList();
    };
    toolbar.append(filter);
    shell.append(toolbar);
  }
  shell.append(list);
  if (entries.length > INITIAL_VISIBLE_ACQUISITIONS) {
    toggle.onclick = () => {
      expanded = !expanded;
      renderList();
    };
    shell.append(toggle);
  }
  renderList();
  revealers.set(shell, id => {
    const matches = entries.filter(entry => entry.ids.includes(id));
    const target = matches[0];
    if (!target || matches.length !== 1) return null;
    const cached = cards.get(target);
    if (cached && list.contains(cached)) return cached;
    if (filter.value && filter.value !== methodFor(target)) filter.value = "";
    expanded = filtered().indexOf(target) >= INITIAL_VISIBLE_ACQUISITIONS;
    renderList();
    return cardFor(target);
  });
  return shell;
}

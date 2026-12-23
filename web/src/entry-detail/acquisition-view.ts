import type { DetailSection, DropRelationData } from "../api/types";
import { entryHash } from "../router";
import { ACQUISITION_LABELS_EN, datasetDisplayLabel, displayEntryNames, isEn, t } from "../i18n";
import { questStageAnchor } from "./quest-text";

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

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asRecords(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.map(asRecord).filter((item): item is Record<string, unknown> => item !== null)
    : [];
}

function cleanText(value: unknown): string | null {
  if (typeof value === "string" && value.trim()) return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

function containsHan(value: string | null): boolean {
  return value !== null && /[\u3400-\u9fff]/u.test(value);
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

function extractReadableConditions(value: unknown): { text: string | null; entityId: string | null }[] {
  const items = Array.isArray(value) ? value : value == null ? [] : [value];
  const out: { text: string | null; entityId: string | null }[] = [];
  for (const item of items) {
    const mapping = asRecord(item);
    if (mapping) {
      const target = cleanText(mapping.entity_id);
      if (mapping.mapping_status === "unmapped" && !target) continue;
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

export function formatRegionAndLocation(region: string | null, location: string | null): string {
  const reg = region?.trim() || null;
  let loc = location?.trim() || null;
  if (reg && loc) {
    const escaped = reg.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const prefixRe = new RegExp(`^${escaped}\\s*(?:::|·|\\||—|–)\\s*`, "i");
    const stripped = loc.replace(prefixRe, "").trim();
    if (stripped) loc = stripped;
    else loc = null;
    if (loc && loc.toLowerCase() === reg.toLowerCase()) loc = null;
  }
  return [...new Set([reg, loc].filter(Boolean))].join(" · ");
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

function isPureGraceDropRecord(item: Record<string, unknown>): boolean {
  const kind = cleanText(item.acquisition_type) ?? "unknown";
  if (kind !== "enemy_drop" && kind !== "drop") return false;
  if (cleanText(item.source_entity_id) || cleanText(item.earliest_stage)) return false;
  if (extractReadableConditions(item.requirements).length > 0) return false;
  if (extractReadableConditions(item.prerequisites).length > 0) return false;
  const rawLoc = cleanText(item.location_zh) ?? cleanText(item.location);
  if (!rawLoc) return false;
  const parsed = parseGraceSegments(rawLoc);
  return Boolean(parsed && parsed.graces.length > 0 && parsed.remainder.length === 0);
}

interface AggregatedGraceDropCard {
  kind: "aggregated_grace_drop";
  regionLabel: string | null;
  grace: GraceAggregate;
  sourceRecordCount: number;
}

type AcquisitionRenderEntry =
  | { kind: "record"; item: Record<string, unknown>; version: string | null | undefined }
  | AggregatedGraceDropCard;

function aggregatePureGraceDrops(
  items: Record<string, unknown>[],
  versions: (string | null | undefined)[],
): AcquisitionRenderEntry[] {
  const pureIndices: number[] = [];
  for (let i = 0; i < items.length; i++) {
    if (isPureGraceDropRecord(items[i]!)) pureIndices.push(i);
  }
  // Only aggregate when there are multiple redundant enemy_drop grace-distance records
  // (or a single record containing many grace spots).
  if (pureIndices.length < 2) {
    return items.map((item, idx) => ({ kind: "record", item, version: versions[idx] }));
  }

  const pureSet = new Set(pureIndices);
  const nonPure: AcquisitionRenderEntry[] = [];
  for (let i = 0; i < items.length; i++) {
    if (!pureSet.has(i)) nonPure.push({ kind: "record", item: items[i]!, version: versions[i] });
  }

  const byGraceKey = new Map<string, { regionLabel: string | null; grace: GraceAggregate; sourceRecordCount: number }>();
  for (const idx of pureIndices) {
    const item = items[idx]!;
    const regionLabel = isEn()
      ? (cleanText(item.region) ?? cleanText(item.region_zh))
      : (cleanText(item.region_zh) ?? cleanText(item.region));
    const rawLoc = cleanText(item.location_zh) ?? cleanText(item.location) ?? "";
    const parsed = parseGraceSegments(rawLoc);
    if (!parsed) continue;
    for (const g of parsed.graces) {
      const key = `${regionLabel ?? ""}|${g.grace}`;
      const existing = byGraceKey.get(key);
      if (existing) {
        existing.grace.minDist = Math.min(existing.grace.minDist, g.minDist);
        existing.grace.maxDist = Math.max(existing.grace.maxDist, g.maxDist);
        existing.grace.count += g.count;
        existing.sourceRecordCount += 1;
      } else {
        byGraceKey.set(key, {
          regionLabel,
          grace: { ...g },
          sourceRecordCount: 1,
        });
      }
    }
  }

  const aggregated: AggregatedGraceDropCard[] = [...byGraceKey.values()]
    .sort((a, b) => b.grace.count - a.grace.count || a.grace.minDist - b.grace.minDist || a.grace.grace.localeCompare(b.grace.grace))
    .map((entry) => ({
      kind: "aggregated_grace_drop",
      regionLabel: entry.regionLabel,
      grace: entry.grace,
      sourceRecordCount: entry.sourceRecordCount,
    }));

  return [...nonPure, ...aggregated];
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

function resolveModDatasetFromSection(section: DetailSection, datasetId?: string): string | null {
  if (datasetId && datasetId !== "eldenring") return datasetId;
  for (const source of section.source_refs ?? []) {
    const id = String(source.source_id ?? "");
    if (id.startsWith("convergence:")) return "convergence";
    if (id.startsWith("tht:") || id.startsWith("the-hollow-throne:")) return "the-hollow-throne";
  }
  return null;
}

function displayGameVersion(value: string | null | undefined): string | null {
  const convergence = /^convergence-([0-9.]+)(?:\/regulation-[0-9]+)?$/.exec(value ?? "");
  if (convergence) return isEn() ? `Convergence ${convergence[1]}` : `法魂 ${convergence[1]}`;
  const tht = /^tht-([0-9.]+)(?:-[0-9.]+)?(?:\/regulation-[0-9]+)?$/.exec(value ?? "");
  if (tht) return isEn() ? `The Hollow Throne ${tht[1]}` : `重回巅峰 ${tht[1]}`;
  return /^\d+(?:\.\d+)+$/.test(value ?? "") ? value! : null;
}

function appendSourceLinks(parent: HTMLElement, sources: (string | null | undefined)[]): void {
  const urls = new Set<string>();
  for (const source of sources) {
    try {
      const url = new URL(source ?? "");
      if (url.protocol === "https:" && !url.username && !url.password) urls.add(url.href);
    } catch {
      /* Ignore non-web URLs. */
    }
  }
  if (!urls.size) return;
  const disclosure = el("details", "questline-evidence");
  disclosure.append(el("summary", undefined, t("参考来源", "References")));
  for (const url of urls) {
    const link = el("a", "text-link", new URL(url).hostname);
    link.href = url;
    link.rel = "noopener noreferrer";
    disclosure.append(link);
  }
  parent.append(disclosure);
}

function appendConditionGroup(card: HTMLElement, label: string, value: unknown): void {
  const items = extractReadableConditions(value);
  if (!items.length) return;
  const list = el("ul", "acquisition-conditions");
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

  const guides = new Set<string>();
  const items = asRecords(section.data?.records).filter((item) => {
    if (!isActionableAcquisitionRecord(item)) return false;
    const [condition] = asRecords(item.prerequisites);
    if (
      condition?.mapping_status !== "in_game_guide"
      || !Array.isArray(item.prerequisites)
      || item.prerequisites.length !== 1
      || item.requirements != null
    ) {
      return true;
    }
    const sourceVersions = [
      ...new Set(asRecords(item.source_refs).map((source) => cleanText(source.game_version)).filter(Boolean)),
    ].sort();
    const key = JSON.stringify([
      item.acquisition_type,
      item.region_zh ?? item.region,
      item.location_zh ?? item.location,
      item.earliest_stage,
      item.source_entity_id,
      item.is_repeatable,
      item.game_version ?? sourceVersions,
      condition.summary_zh,
    ]);
    if (guides.has(key)) return false;
    guides.add(key);
    return true;
  });

  if (!items.length) {
    shell.append(el("p", "muted acquisition-unconfirmed", unconfirmedCopy));
    return shell;
  }

  const versions = items.map(
    (item) =>
      displayGameVersion(cleanText(item.game_version))
      ?? asRecords(item.source_refs).map((source) => displayGameVersion(cleanText(source.game_version))).find(Boolean),
  );
  const showVersion = new Set(versions.filter(Boolean)).size > 1;
  const entries = aggregatePureGraceDrops(items, versions);
  const aggregatedCount = entries.filter((entry) => entry.kind === "aggregated_grace_drop").length;

  // Surface verified drop creatures from the sibling drops section when enemy_drop records were aggregated.
  const dropsSection = allSections?.find((sec) => sec.kind === "drops");
  const dropData = dropsSection?.data as unknown as DropRelationData | null | undefined;
  const dropCreatures = dropData?.direction === "item_to_creatures" ? (dropData.entities ?? []) : [];

  if (aggregatedCount > 0) {
    const summaryBar = el("div", "acquisition-aggregate-summary");
    summaryBar.append(el(
      "p",
      "muted",
      isEn()
        ? `Grouped ${items.length} enemy drop instances by nearby Site of Grace (${aggregatedCount} grace areas).`
        : `已将 ${items.length} 条敌人掉落记录按附近赐福聚合去重（共 ${aggregatedCount} 处赐福周边，直线距离供参考）。`,
    ));
    if (dropCreatures.length > 0) {
      const creatureRow = el("div", "detail-tag-list");
      creatureRow.append(el("span", "muted", t("已验证掉落敌人：", "Verified droppers: ")));
      for (const creature of dropCreatures.slice(0, 6)) {
        const names = displayEntryNames(creature.name_zh, creature.name_en);
        const link = el("a", "detail-tag", names.primary || creature.entity_id);
        link.href = entryHash(creature.entity_id);
        creatureRow.append(link);
      }
      summaryBar.append(creatureRow);
    }
    shell.append(summaryBar);
  }

  const list = el("ol", entries.length === 1 ? "acquisition-list acquisition-list--single" : "acquisition-list");

  const renderEntryCard = (entry: AcquisitionRenderEntry): HTMLLIElement => {
    if (entry.kind === "aggregated_grace_drop") {
      const card = el("li", "acquisition-card acquisition-card--aggregated");
      const heading = el("strong", undefined, t("敌人掉落", "Enemy Drop"));
      card.append(heading);
      const placeLine = entry.regionLabel
        ? `${entry.regionLabel} · ${formatGraceAggregateText(entry.grace)}`
        : formatGraceAggregateText(entry.grace);
      card.append(el("p", undefined, placeLine));
      if (entry.grace.count > 1) {
        card.append(el(
          "span",
          "detail-tag",
          isEn() ? `${entry.grace.count} drop spots` : `周边 ${entry.grace.count} 个敌人点位`,
        ));
      }
      return card;
    }

    const { item, version } = entry;
    const card = el("li", "acquisition-card");
    const kind = cleanText(item.acquisition_type) ?? "unknown";
    if (kind === "author_guide") {
      for (const cond of extractReadableConditions(item.requirements)) {
        if (cond.text) card.append(el("p", undefined, cond.text));
      }
      return card;
    }
    const kindLabel = isEn()
      ? (ACQUISITION_LABELS_EN[kind] ?? ACQUISITION_LABELS[kind] ?? "Acquisition")
      : (ACQUISITION_LABELS[kind] ?? "获取方式");
    card.append(el("strong", undefined, kindLabel));

    const originalRegion = cleanPlace(item.region);
    const originalLocation = cleanPlace(item.location);
    if (isEn()) {
      const region = originalRegion ?? cleanPlace(item.region_zh);
      const loc = originalLocation ?? cleanPlace(item.location_zh);
      const locationText = formatRegionAndLocation(region, loc);
      if (locationText) card.append(el("p", undefined, locationText));
    } else {
      const region = cleanPlace(item.region_zh) ?? originalRegion;
      const localizedLocation =
        cleanPlace(item.location_zh) ?? (containsHan(originalLocation) ? originalLocation : null);
      const locationText = formatRegionAndLocation(region, localizedLocation ?? originalLocation);
      if (locationText) card.append(el("p", undefined, locationText));
      if (localizedLocation && originalLocation && originalLocation !== localizedLocation) {
        const original = el("details", "acquisition-original");
        original.append(
          el("summary", undefined, "英文地点"),
          el("p", "muted", formatRegionAndLocation(originalRegion, originalLocation)),
        );
        card.append(original);
      }
    }

    const stage = cleanText(item.earliest_stage);
    const stageNumber = stage?.match(/^er:quest:[^:]+:stage:s(\d+)$/)?.[1];
    const actor = cleanText(item.source_entity_id);
    if (stageNumber && stage && actor) {
      const link = el("a", "text-link", isEn() ? `View Quest Stage ${stageNumber}` : `查看支线第 ${stageNumber} 阶段`);
      link.href = `${entryHash(actor)}?anchor=${encodeURIComponent(questStageAnchor(stage))}`;
      card.append(link);
    } else if (stage && !stage.startsWith("er:")) {
      card.append(el("p", "muted", isEn() ? `Earliest stage: ${stage}` : `最早阶段：${stage}`));
    } else if (actor) {
      const actorLink = el("a", "text-link", t("查看关联来源", "View Source Entry"));
      actorLink.href = entryHash(actor);
      card.append(actorLink);
    }

    appendConditionGroup(card, t("前置条件", "Prerequisites"), item.prerequisites);
    appendConditionGroup(card, t("其他要求", "Requirements"), item.requirements);

    if (showVersion && version) {
      card.append(el("p", "muted", isEn() ? `Version ${version}` : `版本 ${version}`));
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
    appendSourceLinks(card, asRecords(item.source_refs).map((source) => cleanText(source.url)));
    if (item.is_repeatable === true) card.append(el("span", "detail-tag", t("可重复获得", "Repeatable")));
    if (item.is_repeatable === false) card.append(el("span", "detail-tag", t("不可重复获得", "One-time only")));
    return card;
  };

  const initialEntries = entries.slice(0, INITIAL_VISIBLE_ACQUISITIONS);
  const extraEntries = entries.slice(INITIAL_VISIBLE_ACQUISITIONS);
  for (const entry of initialEntries) list.append(renderEntryCard(entry));
  shell.append(list);

  if (extraEntries.length > 0) {
    let expanded = false;
    const toggleLabel = (open: boolean): string =>
      open
        ? t("收起更多获取记录", "Show fewer acquisition records")
        : isEn()
          ? (extraEntries.length === 1 ? "Show 1 more acquisition record" : `Show ${extraEntries.length} more acquisition records`)
          : `展开其余 ${extraEntries.length} 条获取记录`;
    const toggle = el("button", "button button--quiet acquisition-more-toggle", toggleLabel(false));
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", "false");
    const extraNodes: HTMLLIElement[] = [];
    toggle.onclick = () => {
      expanded = !expanded;
      toggle.setAttribute("aria-expanded", String(expanded));
      if (expanded) {
        if (!extraNodes.length) {
          for (const entry of extraEntries) extraNodes.push(renderEntryCard(entry));
        }
        for (const li of extraNodes) list.append(li);
      } else {
        for (const li of extraNodes) li.remove();
      }
      toggle.textContent = toggleLabel(expanded);
    };
    shell.append(toggle);
  }
  return shell;
}

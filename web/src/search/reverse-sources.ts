import type { DropRelationData, EntryDetailResponse, GuideLink, QuestlineData } from "../api/types";
import { questId, stageOf } from "../api/quest-directory";
import type { RemembranceAcquisition } from "../api/wiki-topics";
import {
  acquisitionLocationLabel, formatRegionAndLocation, isActionableAcquisitionRecord,
  methodLabel as acquisitionLabel, trackerClue, type MethodEvidence,
} from "../entry-detail/acquisition-view";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { verifiedGuideLinks } from "../entry-detail/guide-link-data";
import { rewardLink, trackerItem } from "../entry-detail/quest-reward-index";
import { questStageAnchor } from "../entry-detail/quest-text";
import { ACQUISITION_LABELS_EN, displayEntryNames, localizedName, t } from "../i18n";
import { topicHash } from "../router";
import { LABELS } from "./catalog";
import { ownsEntry } from "./multi-icon-source";
import type { ReverseContext, ReverseGroup, ReverseRow } from "./reverse-links";

type RecordData = Record<string, unknown>;
const string = (v: unknown) => typeof v === "string" && v.trim() ? v.trim() : null;

export function methodLabel(key: unknown, row?: MethodEvidence) {
  if (key === "quest_reward" && row?.via_dialogue === true || key === "enemy_drop" && row?.via_npc === true) {
    return acquisitionLabel(key, row);
  }
  return typeof key === "string" && key !== "unknown" && Object.hasOwn(LABELS, key) && Object.hasOwn(ACQUISITION_LABELS_EN, key)
    ? t(LABELS[key]!, ACQUISITION_LABELS_EN[key]!) : t("获取线索", "Acquisition clue");
}

export function briefClue(value: string): string {
  if (value.length <= 108) return value;
  const first = value.split(/[；;]/, 1)[0]!;
  return first.length <= 108 ? first + " …" : value.slice(0, 105) + "…";
}

function visible(detail: EntryDetailResponse, kind: string) {
  return detail.sections.filter(section => section.kind === kind && ["available", "partial"].includes(section.availability));
}

export function visibleRecords(detail: EntryDetailResponse): RecordData[] {
  return visible(detail, "acquisition").flatMap(section => {
    const rows = section.data?.records;
    return Array.isArray(rows) ? rows.filter(row => row && typeof row === "object" && !Array.isArray(row)) : [];
  });
}

export function readDrops(ctx: ReverseContext): ReverseGroup[] {
  const { book, detail, href } = ctx;
  const toItems = ["character", "npc", "boss", "creature"].includes(detail.entry.entity_type);
  const rows = new Map<string, ReverseRow>();
  for (const section of visible(detail, "drops")) {
    const data = section.data as unknown as DropRelationData | undefined;
    if (data?.direction !== (toItems ? "creature_to_items" : "item_to_creatures") || !Array.isArray(data.entities)) continue;
    for (const item of data.entities) {
      if (!item || !ownsEntry(book.id, item.entity_id, item.entity_type) || item.entity_id === detail.entry.entity_id) continue;
      const label = localizedName(item.name_zh, item.name_en, "", "");
      if (label) rows.set(item.entity_id, { label, href: href(item.entity_id), note: entryTypeLabel(item.entity_type) });
    }
  }
  return rows.size ? [{ title: toItems ? t("掉落记录", "Drop records") : t("掉落此物的敌人", "Enemies that drop this"),
    rows: [...rows.values()] }] : [];
}

export async function questItems(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { detail, book, href } = ctx;
  const id = detail.entry.entity_id;
  const rewards: ReverseRow[] = [];
  const guideItems: ReverseRow[] = [];
  for (const section of visible(detail, "questline")) {
    const quest = section.data as unknown as QuestlineData | undefined;
    if (!quest || !questId(quest.quest_id) || !quest.characters?.some(actor => actor.role === "character" && actor.entity_id === id)) continue;
    for (const step of quest.stages ?? []) {
      if (!stageOf(step.stage_id, quest.quest_id)) continue;
      for (const reward of step.rewards ?? []) {
        const item = Array.isArray(reward.field_evidence) && rewardLink(reward);
        if (!item || !ownsEntry(book.id, item.entity_id, "item")) continue;
        const label = displayEntryNames(item.name_zh, item.name_en).primary;
        const guide = trackerItem(reward);
        const quantity = !guide && reward.amount && Number.isSafeInteger(reward.amount) && reward.amount > 0
          ? "× " + reward.amount : "";
        const questName = localizedName(quest.name_zh, quest.name_en, "支线", "Quest");
        const index = t(`第 ${step.display_order} 步`, `Step ${step.display_order}`);
        const risk = step.script_verification_status === "conflicted" ? t("资料有分歧", "Sources disagree")
          : step.script_verification_status !== "verified" ? t("条件待核实", "Conditions unverified") : "";
        const rows = guide ? guideItems : rewards;
        const anchor = book.id === "eldenring" && book.capabilities?.quest_rewards ? "section-quest-rewards" : undefined;
        const basis = guide ? t("攻略关联", "Guide record") : quantity;
        rows.push({ label, href: href(item.entity_id, anchor), note: [basis, risk].filter(Boolean).join(" · "),
          related: [{ label: questName + " · " + index, href: href(id, questStageAnchor(step.stage_id)) }] });
      }
    }
  }
  return [
    { title: t("相关支线奖励", "Related quest rewards"), rows: rewards },
    { title: t("支线关联物品", "Related quest items"), rows: guideItems },
  ].filter(group => group.rows.length);
}

function location(row: RecordData) {
  const region = string(row.region);
  const region_zh = string(row.region_zh);
  const place = acquisitionLocationLabel({
    acquisition_id: string(row.acquisition_id), location: string(row.location), location_zh: string(row.location_zh),
    region, region_zh,
  });
  return formatRegionAndLocation(localizedName(region_zh, region, "", ""), place);
}

export async function readAcquisition(ctx: ReverseContext, records: RecordData[], quests?: Promise<ReverseGroup[]>): Promise<ReverseGroup[]> {
  const { detail, api, book, signal, href } = ctx;
  const id = detail.entry.entity_id;
  const chapter = href(id, "section-acquisition");
  const clues = records.filter(isActionableAcquisitionRecord);
  const ids = new Set<string>();
  for (const row of clues) {
    const source = string(row.source_entity_id);
    if (source && source !== id && ownsEntry(book.id, source, "item")) ids.add(source);
    if (ids.size === 100) break;
  }
  const summaries = ids.size ? await api.entrySummaries?.([...ids], signal, detail.build_id) : undefined;
  if (!ctx.current()) return [];
  const rows = new Map<string, ReverseRow>();
  for (const row of clues) {
    const source = string(row.source_entity_id);
    const actor = source && ids.has(source) ? summaries?.get(source) : null;
    const stage = string(row.earliest_stage);
    const numbered = stage?.match(/^er:quest:[^:]+:stage:s(\d+)$/)?.[1];
    const guide = book.id === "eldenring" ? trackerClue(row) : null;
    const method = guide ? t("支线获取线索", "Quest clues") : methodLabel(row.acquisition_type, row);
    const place = guide ?? briefClue(location(row));
    let link = chapter;
    let label = method;
    let note = place;
    if (source && actor?.entity_id === source && ownsEntry(book.id, source, actor.entity_type)) {
      const step = numbered && stage && ["character", "npc"].includes(actor.entity_type);
      label = displayEntryNames(actor.name_zh, actor.name_en).primary;
      link = href(source, step ? questStageAnchor(stage!) : undefined);
      if (step && guide && (await quests)?.some(group => group.rows.some(item => item.href === link && item.directions))) continue;
      note = [method, step && !guide ? t(`第 ${numbered} 阶段`, `Stage ${numbered}`) : "", place].filter(Boolean).join(" · ");
    } else if (!place && row.acquisition_type === "unknown") continue;
    else if (!guide && book.capabilities?.map_routes && api.mapPage) note = "";
    rows.set(JSON.stringify([link, label, note]), { label, href: link, note });
  }
  return [{ title: t("获取方式与来源", "Acquisition sources"), rows: [...rows.values()],
    all: { label: t("核对获取条件", "Check requirements"), href: chapter } }];
}

function costs(acquisition: RemembranceAcquisition, id: string, name: string) {
  return acquisition.requirements.map(row => row.currency === "runes"
    ? t(`${row.quantity} 卢恩`, `${row.quantity} runes`)
    : (row.entity_id === id ? name : t("其他材料", "Other material")) + " × " + row.quantity).join(" + ");
}

export async function readRemembrance(ctx: ReverseContext, records: RecordData[]): Promise<ReverseGroup[]> {
  const { api, detail, book, signal, page, href } = ctx;
  const id = detail.entry.entity_id;
  const title = t("追忆兑换", "Remembrance exchange");
  const rows = new Map<string, ReverseRow>();
  for (const item of detail.remembrance_rewards ?? []) {
    if (!ownsEntry(book.id, item.entity_id, "item") || item.entity_id === id) continue;
    const label = localizedName(item.name_zh, item.name_en, "", "");
    if (label) rows.set(item.entity_id, { label, href: href(item.entity_id) });
  }
  if (book.id !== "eldenring" || api.datasetId !== book.id || !book.capabilities?.wiki_topics || !api.readTopic) {
    return [{ title, rows: [...rows.values()] }];
  }
  const ids = new Set(records.filter(row => row.acquisition_type === "remembrance_exchange")
    .map(row => string(row.acquisition_id)).filter(Boolean));
  if (!ids.size && !rows.size) return [];
  const topic = await api.readTopic("remembrances", detail.build_id, signal);
  if (!ctx.current() || topic.id !== "remembrances" || topic.dataset_id !== book.id || topic.build_id !== detail.build_id) {
    throw new Error();
  }
  const groups: ReverseGroup[] = [];
  for (const group of topic.items) {
    const origin = group.entity_id === id;
    const match = group.rewards.flatMap(reward => reward.acquisitions.filter(record =>
      (reward.entity_id === id || record.member_id === id) && ids.has(record.acquisition_id)));
    if ((!origin || !rows.size) && !match.length) continue;
    if (!ownsEntry(book.id, group.entity_id, "item")) throw new Error();
    const name = displayEntryNames(group.name, group.name_en).primary;
    const exchanges: ReverseRow[] = [];
    if (!origin) {
      exchanges.push({ label: name, href: href(group.entity_id),
        note: match.map(record => costs(record, group.entity_id, name)).join(" / ") });
    }
    for (const reward of group.rewards) {
      if (reward.entity_id === id || reward.acquisitions.some(record => record.member_id === id)) continue;
      if (!ownsEntry(book.id, reward.entity_id, reward.entity_type)) throw new Error();
      const cost = reward.acquisitions.map(record => costs(record, group.entity_id, name)).join(" / ");
      exchanges.push({ label: displayEntryNames(reward.name, reward.name_en).primary, href: href(reward.entity_id),
        note: origin ? cost : [t("同一追忆的其他选择", "Alternative reward"), cost].filter(Boolean).join(" · ") });
    }
    groups.push({ title, rows: exchanges, all: { label: t("对照兑换条件", "Compare exchange costs"),
      href: page(topicHash("remembrances", new URLSearchParams({ pick: group.entity_id }))) } });
  }
  return groups.length ? groups : [{ title, rows: [...rows.values()] }];
}

function guideRelation(link: GuideLink): string {
  const out = link.direction === "outgoing";
  switch (link.kind) {
    case "default_skill": return out ? t("自带战技", "Default skill") : t("自带此战技", "Comes with this skill");
    case "fixed_skill": return out ? t("固定战技", "Fixed skill") : t("固定使用此战技", "Has this fixed skill");
    case "compatible_ash": return out ? t("可装配战灰", "Compatible Ash of War") : t("可装配此战灰", "Can equip this Ash");
    case "crafting_ingredient": return out ? t("所需材料", "Ingredient") : t("可制作产物", "Crafted item");
    case "recipe_unlock": return out ? t("解锁配方", "Recipe unlock") : t("可解锁产物", "Unlocked product");
    default: return entryTypeLabel(link.entity_type);
  }
}

export async function readGuide(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { detail, book, href } = ctx;
  const groups: ReverseGroup[] = [];
  const item = detail.mod_item;
  if (item?.acquisition_evidence?.length) {
    const pairs = [[item.summary_zh, item.summary_en], ...item.facts.map(f => [f.value_zh, f.value_en])];
    const rows: ReverseRow[] = [];
    for (const [index, record] of item.acquisition_evidence.entries()) {
      if (record.method !== item.acquisition_types?.[index] || !record.evidence_zh || !record.evidence_en
        || !pairs.some(([zh, en]) => zh?.includes(record.evidence_zh) && en?.includes(record.evidence_en))) continue;
      rows.push({ label: methodLabel(record.method), note: briefClue(t(record.evidence_zh, record.evidence_en)),
        href: href(detail.entry.entity_id, "section-overview") });
    }
    groups.push({ title: t("获取线索", "Acquisition clues"), rows });
  }
  if (!detail.guide_links?.length) return groups;
  if (!ctx.current()) return [];
  const links = verifiedGuideLinks(detail, book.id);
  groups.push({ title: t("指南关联", "Guide links"),
    rows: links.map(link => ({
      label: t(link.name_zh, link.name_en), href: href(link.entity_id),
      note: [guideRelation(link), t(link.qualifier_zh ?? "", link.qualifier_en ?? "")].filter(Boolean).join(" · "),
    })), all: { label: t("查看关联依据", "Check link evidence"), href: href(detail.entry.entity_id, "section-guide-links") } });
  return groups;
}

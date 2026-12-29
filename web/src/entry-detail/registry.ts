import { foldRepeatedLines } from "./description-lines";
import type {
  DetailSection,
  DetailStat,
  EnemyStat,
  DropRelationData,
  EntryIdentity,
  EvidenceItem,
  QuestDialogueLinkData,
  QuestEntityLink,
  QuestlineData,
  QuestMention,
  QuestRewardData,
  QuestStageData,
  QuestTransitionData,
  SkillRecord,
  WeaponSkillSlot,
  SameNameConfiguration,
} from "../api/types";
import { button, element, textLink } from "../dom";
import {
  containsHan, displayGameVersion, evidenceOwner, record, records, resolveModDatasetFromSection, text,
} from "./section-data";
import { entryHash } from "../router";
import {
  CLASS_GEAR_SLOT_LABELS_EN,
  datasetDisplayLabel,
  displayEntryNames,
  GEOGRAPHY_NOTES_EN,
  isEn,
  localizedName,
  MECHANIC_LABELS_EN,
  SKILL_CLASSIFICATION_LABELS_EN,
  SKILL_CLASSIFICATION_LABELS_ZH,
  t,
} from "../i18n";
import { weaponTypeLabel } from "../search/catalog";
import { floorDisplayedStat } from "../stat-display";
import { attributes } from "../api/weapon-matrix";
import { orderedEvidence, sourceGroup, sourceGroupLabel } from "./evidence-order";
import { publicSourceUrl } from "./source-links";
import { isActionableAcquisitionRecord, renderPublicAcquisitionSection } from "./acquisition-view";
import { appendLocationReferences } from "./location-reference";
import { hasPublicDiffContent, renderPublicDatasetDiffSection } from "./diff-view";
import { questStageAnchor, questTextFragment } from "./quest-text";
import { rewardLink, trackerItem } from "./quest-reward-index";
import { mountQuestFlow, questLocationHeading, questLocations } from "./quest-flow";
import { questFragmentFormat, questGuideName, questProse, questRouteLabel } from "./quest-wording";
import { enemyPin, singleEnemyView } from "./enemy-pin";
import { checkedEnemyRow, enemyPhase, enemyRecordLabels } from "./enemy-phase";
import { enemyCycle, enemyMode, enemyValues, lowestMeasures } from "./enemy-values";
import {
  englishDescriptionFromSections, evidenceItemsFromSections, MECHANIC_LABELS, mechanicLabel, statContext, stripLeadingTitle,
} from "./entry-summary";
import { markMeasure } from "./weapon-reference";
import { strengthRequirement, type AttackEstimate } from "./workshop-attack";
import type { StatusEstimate } from "./workshop-status";

export { guideExcerpt, MECHANIC_LABELS, statContext } from "./entry-summary";

type SectionRenderer = (
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
  datasetId?: string,
) => HTMLElement;

const AVAILABILITY_COPY: Record<string, readonly [string, string]> = {
  empty: ["暂无支线资料", ""],
  restricted: ["当前资料范围未开放", ""],
  unavailable: ["支线资料不可用", "请稍后再试。"],
  error: ["支线资料读取失败", ""],
  no_data: ["暂无资料", ""],
  not_applicable: ["不适用于此词条", ""],
  restricted_by_profile: ["当前资料范围未开放", ""],
  unsupported_version: ["所选版本不可用", "换一个游戏版本，或清除版本条件后再试。"],
};

const AVAILABILITY_COPY_EN: Record<string, readonly [string, string]> = {
  empty: ["No Questline Data", "This entry has no associated questline stages."],
  restricted: ["Unavailable in Current Scope", "This questline section is not included in the active data scope."],
  unavailable: ["Questline Unavailable", "Please try again later."],
  error: ["Failed to Load Questline", "The questline section could not be loaded; other entry sections are unaffected."],
  no_data: ["No Data Available", "No reliable records are available yet; missing values are never guessed or filled with 0."],
  not_applicable: ["Not Applicable", "This section does not apply to this entry type."],
  restricted_by_profile: ["Unavailable in Current Scope", "This section is not included in the active data scope."],
  unsupported_version: ["Version Unavailable", "Choose another game version or clear the version filter."],
};

function readableSection(section: DetailSection): boolean {
  return section.availability === "available" || section.availability === "partial";
}

function unavailable(section: DetailSection): HTMLElement | null {
  if (readableSection(section)) return null;
  const copy = isEn()
    ? (AVAILABILITY_COPY_EN[section.availability] ?? ["Temporarily Unavailable", "This section cannot be displayed right now."])
    : (AVAILABILITY_COPY[section.availability] ?? ["暂不可用", ""]);
  const panel = element("div", `detail-availability detail-availability--${section.availability}`);
  panel.append(element("strong", undefined, copy[0]));
  if (copy[1]) panel.append(element("p", undefined, copy[1]));
  return panel;
}

function sectionShell(title: string, section: DetailSection): HTMLElement {
  const shell = element("section", "detail-section");
  shell.dataset.sectionKind = section.kind;
  shell.append(element("h2", undefined, title));
  const empty = unavailable(section);
  if (empty) shell.append(empty);
  return shell;
}

const COMPACT_STAT_LABELS = [
  ["Strength", "STR"], ["Dexterity", "DEX"], ["Intelligence", "INT"], ["Faith", "FAI"], ["Arcane", "ARC"],
  ["Physical", "Phys."], ["Lightning", "Ltng."],
] as const;

function addDefinition(grid: HTMLElement, label: string, value: unknown, unit = "", metric?: string): void {
  const shown = text(value);
  if (shown === null) return;
  const display = `${shown}${unit}`;
  const isMissing = shown === "暂无数据" || shown === "N/A";
  const isZero = !isMissing && /^0(?:\.0+)?(?:\s*(?:%|点|FP|HP))?$/.test(display.trim());
  const item = element("div", `detail-stat${isMissing ? " detail-stat--missing" : isZero ? " detail-stat--zero" : ""}`);
  if (metric) item.dataset.metric = metric;
  const term = element("dt", undefined, label);
  const compact = COMPACT_STAT_LABELS.find(([full, short]) => label === full || label === short);
  if (compact) {
    const [full, short] = compact;
    term.dataset.compact = short;
    term.title = full;
    term.setAttribute("aria-label", full);
  }
  item.append(term, element("dd", undefined, display));
  markMeasure(item, value, unit);
  grid.append(item);
}

const MECHANIC_ORDER = Object.keys(MECHANIC_LABELS);

function mechanicRank(key: string): number {
  const index = MECHANIC_ORDER.indexOf(key.toLowerCase());
  return index === -1 ? MECHANIC_ORDER.length : index;
}

function mechanicEntries<T>(value: Record<string, T>): [string, T][] {
  return Object.entries(value).sort(([left], [right]) => mechanicRank(left) - mechanicRank(right));
}

export { AFFINITY_LABELS_ZH as AFFINITY_LABELS } from "../i18n";

export const ITEM_DETAIL_KINDS: ReadonlySet<string> = new Set([
  "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
  "material", "consumable", "item", "ash_of_war", "spirit_ash",
]);

function addMap(grid: HTMLElement, value: unknown): number {
  const map = record(value);
  if (!map) return 0;
  let count = 0;
  for (const [key, item] of mechanicEntries(map)) {
    const label = mechanicLabel(key);
    if (label && text(item) !== null) {
      addDefinition(grid, label, item);
      count += 1;
    }
  }
  return count;
}

function addMechanicGroup(parent: HTMLElement, title: string, value: unknown): number {
  const group = element("section", "mechanic-group");
  const grid = element("dl", "detail-stat-grid");
  const count = addMap(grid, value);
  if (!count) return 0;
  group.append(element("h4", undefined, title), grid);
  parent.append(group);
  return count;
}

function equipmentGroup(parent: HTMLElement, title: string, value: Record<string, number | null> | null | undefined,
  unit = "", truncate = false, coating?: string, estimate?: AttackEstimate, status?: StatusEstimate): number {
  if (!value) return 0;
  const group = element("section", "mechanic-group");
  const grid = element("dl", "detail-stat-grid");
  let total = 0;
  for (const [key, amount] of mechanicEntries(value)) {
    const label = mechanicLabel(key);
    if (!label) continue;
    if (typeof amount !== "number" || !Number.isFinite(amount)) {
      addDefinition(grid, label, t("暂无数据", "N/A"));
    } else {
      const scaled = key !== coating && status && Object.hasOwn(status, key) ? status[key as keyof StatusEstimate] : undefined;
      const displayed = scaled?.value ?? (truncate ? floorDisplayedStat(amount) : Number(amount.toFixed(3)));
      addDefinition(grid, label, displayed, unit);
      if (scaled) {
        const cell = grid.lastElementChild!;
        cell.classList.add("status-estimate");
        cell.querySelector("dd")?.append(element("small", "attack-bonus", "感应 +" + scaled.bonus));
      }
      if (estimate) total += displayed;
      if (key === coating) grid.lastElementChild?.classList.add("coated");
      const bonus = estimate?.bonus[key as keyof AttackEstimate["bonus"]];
      if (bonus != null && bonus > 0) {
        const added = floorDisplayedStat(amount) - floorDisplayedStat(amount - bonus);
        grid.lastElementChild?.querySelector("dd")?.append(element("small", "attack-bonus", "补正 +" + added));
      }
    }
  }
  if (!grid.childElementCount) return 0;
  group.append(element("h4", undefined, title), grid);
  if (estimate) {
    group.classList.add("workshop-estimate");
    group.dataset.attackTotal = String(total);
    group.querySelector("h4")?.append(element("strong", undefined, "合计 " + total));
  }
  parent.append(group);
  return grid.childElementCount;
}

export function renderMechanicBody(section: DetailSection, shield = false, coating?: string, estimate?: AttackEstimate,
  preview?: { status?: StatusEstimate; twoHanded: boolean }): HTMLElement {
  const stats = Array.isArray(section.data?.stats) ? section.data.stats as DetailStat[] : [];
  if (!stats.length) {
    return element("p", "muted", t("暂无数值。", "No stat records available."));
  }
  const list = element("div", "mechanic-list");
  const showVersion = new Set(stats.map(stat => displayGameVersion(stat.game_version)).filter(Boolean)).size > 1;
  for (const stat of stats) {
    const card = element("article", "mechanic-card");
    const context = statContext(stat, showVersion);
    if (context || stats.length > 1) card.append(element("h3", undefined, context || t("基础数值", "Base Stats")));
    const grid = element("dl", "detail-stat-grid");
    addDefinition(grid, t("重量", "Weight"), stat.weight);
    if (stat.projection_version === "p10-equipment-v1" && section.kind === "armor") {
      addDefinition(grid, t("强韧度", "Poise"), stat.poise ?? t("暂无数据", "N/A"));
    } else if (stat.projection_version === "p10-equipment-v1" && !stat.not_applicable_fields?.includes("guard_boost")) {
      const boost = stat.guard_boost;
      addDefinition(grid, t("防御强度", "Guard Boost"), boost == null ? t("暂无数据", "N/A")
        : shield ? Number(boost.toFixed(5)) : floorDisplayedStat(boost));
    }
    if (section.kind === "equipment" && section.data?.equipment_type === "spirit_ash") {
      const cost = typeof stat.fp_cost === "number" && stat.fp_cost >= 0 ? stat.fp_cost : null;
      addDefinition(grid, t("专注消耗", "FP Cost"), cost ?? t("暂无数据", "N/A"), cost === null ? "" : " FP");
    } else addDefinition(grid, t("专注消耗", "FP Cost"), stat.fp_cost, " FP");
    addDefinition(grid, t("精力消耗", "Stamina Cost"), stat.stamina_cost);
    if (grid.childElementCount) card.append(grid);
    let mechanicCount = grid.childElementCount;
    if (stat.projection_version === "p10-equipment-v1") {
      const armor = section.kind === "armor";
      if (armor) {
        const hasNonZeroDefense = stat.defense != null
          && Object.values(stat.defense).some((value) => typeof value === "number" && Number.isFinite(value) && value !== 0);
        if (hasNonZeroDefense) {
          mechanicCount += equipmentGroup(card, t("防御力", "Defense"), stat.defense);
        }
        mechanicCount += equipmentGroup(card, t("伤害减伤率", "Damage Negation"), stat.damage_negation, "%");
        mechanicCount += equipmentGroup(card, t("异常抗性", "Resistances"), stat.resistances, isEn() ? "" : " 点");
      } else {
        const heading = estimate ? (preview?.twoHanded ? "双手攻击力估算" : "单手攻击力估算")
          : t("攻击力（不含属性补正）", "Base Attack Power (Excl. Scaling)");
        mechanicCount += equipmentGroup(card, heading, stat.attack_power, "", true, coating, estimate);
        if (estimate && preview?.twoHanded) card.lastElementChild?.setAttribute("data-grip", "two");
        const buildup = { ...stat.status_buildup } as Record<string, number | null>;
        for (const field of stat.not_applicable_fields ?? []) {
          if (field.startsWith("status_buildup.")) delete buildup[field.slice("status_buildup.".length)];
        }
        const scaled = preview?.status && Object.keys(preview.status).some(key => key !== coating);
        const statuses = equipmentGroup(card, scaled ? "异常累积估算" : t("异常累积（不含属性加成）", "Status Buildup (Base)"),
          buildup, isEn() ? "" : " 点", false, coating, undefined, preview?.status);
        if (statuses) card.lastElementChild?.classList.add("weapon-buildup");
        mechanicCount += statuses;
        const strength = !Array.isArray(stat.requirements) ? stat.requirements?.strength : undefined;
        const dual = preview?.twoHanded && typeof strength === "number" && strength > 0;
        mechanicCount += addMechanicGroup(card, dual ? "能力需求（双手）" : t("能力需求", "Attribute Requirements"),
          dual ? { ...stat.requirements, strength: strengthRequirement(strength, true) } : stat.requirements);
        mechanicCount += equipmentGroup(card, t("能力补正系数", "Attribute Scaling"), stat.scaling_coefficients);
        mechanicCount += equipmentGroup(card, t("防御减伤率", "Guarded Damage Negation"), stat.guard_absorption, "%");
      }
    } else {
      mechanicCount += addMechanicGroup(card, t("攻击力与减伤", "Attack & Negation"), stat.damage_types);
      mechanicCount += addMechanicGroup(card, t("能力需求", "Requirements"), stat.requirements);
      mechanicCount += addMechanicGroup(card, t("能力补正", "Scaling"), stat.scaling);
      mechanicCount += addMechanicGroup(card, t("异常累积", "Status Buildup"), stat.status_buildup);
    }
    if (!mechanicCount) card.append(element("p", "muted", t("暂无数值。", "No stat records available.")));
    list.append(card);
  }
  return list;
}

function renderMechanics(section: DetailSection, title: string, shield = false): HTMLElement {
  const shell = sectionShell(title, section);
  if (!readableSection(section)) return shell;
  shell.append(renderMechanicBody(section, shield));
  return shell;
}

export function hasItemDescription(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
): boolean {
  const description = isEn()
    ? (englishDescriptionFromSections(allSections, entry) ?? text(section.data?.description) ?? entry.description)
    : (text(section.data?.description) ?? entry.description);
  return ITEM_DETAIL_KINDS.has(entry.detail_kind)
    && section.availability === "available"
    && Boolean(description?.trim());
}

function overview(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
): HTMLElement {
  const isItemDescription = ITEM_DETAIL_KINDS.has(entry.detail_kind);
  const shell = sectionShell(isItemDescription ? t("物品说明", "Description") : t("概览", "Overview"), section);
  if (section.availability !== "available") return shell;
  const description = isEn()
    ? (englishDescriptionFromSections(allSections, entry) ?? text(section.data?.description) ?? entry.description ?? null)
    : (text(section.data?.description) ?? entry.description ?? null);
  if (description) {
    const body = element("p", "detail-description", description);
    if (isItemDescription && !isEn() && entry.name_zh) foldRepeatedLines(body, entry.name_zh);
    shell.append(body);
  }
  if (isItemDescription) {
    if (!description) shell.append(element("p", "muted", t("暂无说明文本。", "No description text available.")));
    return shell;
  }
  const facts = records(section.data?.facts);
  if (facts.length) {
    const list = element("ul", "fact-list");
    for (const fact of facts) {
      const statement = text(fact.evidence) ?? text(fact.relation) ?? text(fact.theme) ?? text(fact.subtype);
      if (statement) list.append(element("li", undefined, statement));
    }
    if (list.childElementCount) shell.append(list);
  }
  if (!description && !facts.length) shell.append(element("p", "muted", t("这条资料暂时没有概览文字。", "No overview text available for this entry yet.")));
  return shell;
}

export interface CompactScalarItem {
  label: string;
  value: string;
}

export function extractCompactEquipmentSummary(
  section: DetailSection,
  entry: EntryIdentity,
): CompactScalarItem[] | null {
  if (section.kind !== "equipment" || entry.detail_kind !== "talisman") return null;
  if (!readableSection(section)) return null;
  const stats = Array.isArray(section.data?.stats) ? (section.data.stats as DetailStat[]) : [];
  if (stats.length !== 1) return null;
  const stat = stats[0]!;
  const hasNestedMap = (value: unknown): boolean => {
    const obj = record(value);
    return Boolean(obj && Object.values(obj).some((v) => v !== null && v !== undefined && String(v).trim() !== ""));
  };
  if (
    hasNestedMap(stat.damage_types)
    || hasNestedMap(stat.requirements)
    || hasNestedMap(stat.scaling)
    || hasNestedMap(stat.status_buildup)
    || hasNestedMap(stat.attack_power)
    || hasNestedMap(stat.damage_negation)
    || hasNestedMap(stat.resistances)
    || hasNestedMap(stat.defense)
    || hasNestedMap(stat.guard_absorption)
    || hasNestedMap(stat.scaling_coefficients)
  ) {
    return null;
  }
  const items: CompactScalarItem[] = [];
  if (text(stat.weight) !== null) items.push({ label: t("重量", "Weight"), value: String(stat.weight) });
  if (text(stat.fp_cost) !== null) items.push({ label: t("专注消耗", "FP Cost"), value: `${stat.fp_cost} FP` });
  if (text(stat.stamina_cost) !== null) items.push({ label: t("精力消耗", "Stamina Cost"), value: String(stat.stamina_cost) });
  if (!items.length || items.length > 2) return null;
  return items;
}

function acquisition(section: DetailSection, _entry: EntryIdentity, allSections?: DetailSection[], datasetId?: string): HTMLElement {
  return renderPublicAcquisitionSection(section, datasetId, allSections);
}

function material(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("物品用途", "Item Usage"), section);
  if (section.availability === "available") {
    const category = text(section.data?.category);
    shell.append(element("p", undefined, category ? `${t("类别：", "Category: ")}${category}` : t("用途资料仍在整理。", "Usage information is still being compiled.")));
  }
  return shell;
}

function location(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
): HTMLElement {
  const shell = sectionShell(t("地点说明", "Location Description"), section);
  if (section.availability === "available") {
    const description = isEn()
      ? (englishDescriptionFromSections(allSections, entry) ?? text(section.data?.description))
      : text(section.data?.description);
    shell.append(element("p", "detail-description", description ?? t("地点说明仍在整理。", "Location description is still being compiled.")));
  }
  return shell;
}

const EVIDENCE_KIND_EN: Record<string, string> = {
  "物品说明": "Item Description",
  "人物说明": "Character Profile",
  "游戏内文本": "In-Game Text",
  "对话片段": "Dialogue Excerpt",
  "结构化数值": "Structured Stats",
  "地点说明": "Location Description",
};

function localizeEvidenceTitle(item: EvidenceItem): string {
  if (!isEn()) return item.title ?? (item.text ? "查看原文" : "查看数值来源");
  const raw = item.title?.trim();
  const kindEn = item.evidence_kind ? (EVIDENCE_KIND_EN[item.evidence_kind] ?? null) : null;
  const primaryRelated = item.related_entities?.[0];
  const entityEn = primaryRelated?.name_en?.trim();
  const langSuffix = item.language === "en" ? " (EN)" : item.language === "zh" ? " (ZH)" : "";
  if (entityEn && kindEn) return `${entityEn} · ${kindEn}${langSuffix}`;
  if (raw && !containsHan(raw)) return raw;
  if (raw) {
    let translated = raw
      .replace(/（英文）/g, " (EN)")
      .replace(/（中文）/g, " (ZH)")
      .replace(/物品说明/g, "Item Description")
      .replace(/人物说明/g, "Character Profile")
      .replace(/游戏内文本/g, "In-Game Text")
      .replace(/对话片段/g, "Dialogue Excerpt")
      .replace(/结构化数值/g, "Structured Stats")
      .replace(/说话者待确认/g, "Unknown Speaker");
    if (!containsHan(translated)) return translated;
    if (kindEn) return `${kindEn}${langSuffix}`;
  }
  return item.text ? "View Evidence Excerpt" : "View Structured Evidence";
}

function localizeSourceSummary(summary: string | null | undefined): string | null {
  if (!summary) return null;
  summary = summary.replace(/(?:^|\s*·\s*)\d+\s*(?:条(?:连续)?记录|(?:consecutive )?records?)\s*$/i, "");
  if (!isEn() || !containsHan(summary)) return summary;
  return summary
    .replace(/游戏内简体中文对话/g, "In-Game Chinese Dialogue")
    .replace(/游戏内英文对话/g, "In-Game English Dialogue")
    .replace(/角色台词/g, "Character Lines")
    .replace(/游戏内英文文本/g, "In-Game English Text")
    .replace(/游戏内(?:简体)?中文文本/g, "In-Game Chinese Text")
    .replace(/英文文本资料/g, "English Text Archive")
    .replace(/中文文本资料/g, "Chinese Text Archive")
    .replace(/武器名称与说明/g, "Weapon Text")
    .replace(/防具名称与说明/g, "Armor Text")
    .replace(/护符名称与说明/g, "Talisman Text")
    .replace(/道具名称与说明/g, "Item Text")
    .replace(/战灰名称与说明/g, "Ash of War Text")
    .replace(/战技名称与说明/g, "Skill Text")
    .replace(/法术名称与说明/g, "Spell Text")
    .replace(/魔法名称与说明/g, "Sorcery Text")
    .replace(/祷告名称与说明/g, "Incantation Text")
    .replace(/地点名称与说明/g, "Location Text")
    .replace(/对话文本/g, "Dialogue Text")
    .replace(/结构化参数/g, "Structured Params")
    .replace(/记录/g, "Record");
}

function evidence(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("依据与出处", "Sources & Evidence"), section);
  if (!readableSection(section)) return shell;
  const items = orderedEvidence(Array.isArray(section.data?.items) ? section.data.items as EvidenceItem[] : []);
  if (!items.length) {
    shell.append(element("p", "muted", t("暂无可展开的证据摘录。", "No evidence excerpts available.")));
    return shell;
  }
  const createDisclosure = (item: EvidenceItem): HTMLDetailsElement => {
    const disclosure = element("details", "detail-evidence");
    disclosure.dataset.evidenceId = item.evidence_id;
    disclosure.dataset.language = item.language ?? "unknown";
    disclosure.append(element("summary", undefined, localizeEvidenceTitle(item)));
    const metadata = element("div", "detail-evidence__meta");
    const sourceSummary = localizeSourceSummary(item.source_summary);
    if (sourceSummary) metadata.append(element("span", "detail-tag", sourceSummary));
    if (item.upgrade_level !== undefined && item.upgrade_level !== null) {
      metadata.append(element("span", "detail-tag", isEn() ? `Upgrade +${item.upgrade_level}` : `强化 +${item.upgrade_level}`));
    }
    const fullDialogue = item.complete_text === true || item.evidence_kind === "对话片段";
    if (fullDialogue) metadata.append(element("span", "detail-tag", t("完整对话", "Full Dialogue")));
    for (const label of (item.variant_labels ?? []).slice(0, 4)) {
      metadata.append(element("span", "detail-tag", label));
    }
    for (const related of item.related_entities ?? []) {
      const link = textLink(
        entryHash(related.entity_id),
        localizedName(related.name_zh, related.name_en, "查看关联词条", "View related entry"),
        "detail-evidence__entity",
      );
      link.title = isEn()
        ? (related.name_zh && related.name_en ? related.name_zh : related.role)
        : (related.name_en && related.name_zh ? related.name_en : related.role);
      metadata.append(link);
    }
    if (metadata.childElementCount) disclosure.append(metadata);
    const excerpt = fullDialogue ? item.text : item.context_excerpt ?? item.text;
    if (excerpt) disclosure.append(element("p", fullDialogue ? "detail-evidence__dialogue" : undefined, excerpt));
    const structured = record(item.structured_fact);
    if (structured) {
      const grid = element("dl", "detail-stat-grid");
      addMap(grid, structured);
      if (grid.childElementCount) disclosure.append(grid);
    }
    return disclosure;
  };

  const list = element("div", "detail-evidence-list");
  let currentGroup = "";
  let groupList: HTMLElement = list;
  const grouped = new Set<number>();
  const preferredLanguage = isEn() ? "en" : "zh";
  for (const [index, item] of items.entries()) {
    if (grouped.has(index)) continue;
    const canGroupLanguages = item.evidence_kind === "物品说明" || item.evidence_kind === "人物说明";
    const ownerId = evidenceOwner(item);
    const siblings = canGroupLanguages && ownerId
      ? items
        .map((candidate, candidateIndex) => ({ candidate, candidateIndex }))
        .filter(({ candidate, candidateIndex }) => !grouped.has(candidateIndex)
          && candidate.evidence_kind === item.evidence_kind
          && evidenceOwner(candidate) === ownerId
          && candidate.game_version === item.game_version
          && (!item.series_id || candidate.series_id === item.series_id)
          && JSON.stringify([...(candidate.variant_labels ?? [])].map(value => value.normalize('NFKC')).sort())
            === JSON.stringify([...(item.variant_labels ?? [])].map(value => value.normalize('NFKC')).sort())
          && candidate.upgrade_level === item.upgrade_level
          && (candidateIndex === index || candidate.language !== item.language))
      : [{ candidate: item, candidateIndex: index }];
    const primary = siblings.find(({ candidate }) => candidate.language === preferredLanguage) ?? siblings[0];
    if (!primary) continue;
    grouped.add(primary.candidateIndex);
    const disclosure = createDisclosure(primary.candidate);
    const alternatives = siblings.filter(({ candidateIndex }) => candidateIndex !== primary.candidateIndex);
    for (const alternative of alternatives) {
      grouped.add(alternative.candidateIndex);
      const languages = createDisclosure(alternative.candidate);
      languages.className = "detail-evidence__languages";
      const altLang = alternative.candidate.language;
      languages.querySelector("summary")!.textContent = altLang === "en"
        ? t("查看英文原文", "View English Original")
        : altLang === "zh"
          ? t("查看中文原文", "View Chinese Original")
          : t("查看其他语言版本", "View Other Language");
      disclosure.append(languages);
    }
    if (currentGroup !== sourceGroup(item)) {
      currentGroup = sourceGroup(item);
      groupList = element("section", "evidence-source-group");
      groupList.append(element("h3", undefined, sourceGroupLabel(currentGroup)));
      list.append(groupList);
    }
    groupList.append(disclosure);
  }
  shell.append(list);
  return shell;
}

function generic(section: DetailSection): HTMLElement {
  return sectionShell(t("基本资料", "Basic Information"), section);
}

const SKILL_CLASSIFICATION_LABELS: Record<string, string> = {
  ...SKILL_CLASSIFICATION_LABELS_ZH, unresolved: "关系待确认",
};

function canonicalSkillHref(target: string): string {
  const [entityId, anchor] = target.split("#", 2);
  const base = entryHash(entityId ?? target);
  return anchor ? `${base}?anchor=${encodeURIComponent(anchor)}` : base;
}

function resolveSkillDescription(
  item: SkillRecord,
  allSections?: DetailSection[],
): string | null {
  if (isEn()) {
    if (text(item.description_en)) return text(item.description_en);
    // Fallback: inspect English evidence items belonging to this skill if present on the page.
    const enEvidence = evidenceItemsFromSections(allSections).find((ev) => {
      if (ev.language !== "en" || !text(ev.text)) return false;
      const owner = evidenceOwner(ev);
      return owner === item.entity_id || ev.related_entities?.some((r) => r.entity_id === item.entity_id);
    });
    if (enEvidence?.text) {
      return stripLeadingTitle(enEvidence.text, [item.name_en]);
    }
    if (text(item.description) && !containsHan(item.description ?? null)) {
      return text(item.description);
    }
    return text(item.description);
  }
  return text(item.description) ?? text(item.description_en);
}

function renderSkillCard(
  item: SkillRecord,
  badge?: string,
  options: { compact?: boolean; self?: boolean; allSections?: DetailSection[] } = {},
): HTMLElement {
  const card = element("article", options.compact ? "skill-card skill-card--compact" : "skill-card");
  card.id = `skill-${item.entity_id.split(":").at(-1) ?? "unknown"}`;
  const names = displayEntryNames(item.name_zh, item.name_en);
  const classLabel = isEn()
    ? (SKILL_CLASSIFICATION_LABELS_EN[item.classification] ?? "Skill")
    : (SKILL_CLASSIFICATION_LABELS[item.classification] ?? "战技");
  if (options.self) {
    card.append(element("small", "muted", classLabel));
  } else {
    const heading = element("div", "skill-card__heading");
    const title = element("h3");
    title.append(textLink(canonicalSkillHref(item.canonical_target), names.primary || t("查看战技", "View skill"), ""));
    heading.append(title, element("span", "detail-tag", badge ?? classLabel));
    card.append(heading);
    if (names.secondary) card.append(element("p", "entry-name-en", names.secondary));
  }
  const resolvedDesc = resolveSkillDescription(item, options.allSections);
  if (resolvedDesc) {
    const headingLine = /^(?:专用)?战技[：:] *(.+?)\r?\n/.exec(resolvedDesc);
    const body = headingLine && headingLine[1] === names.primary
      ? resolvedDesc.slice(headingLine[0].length).trimStart() || resolvedDesc : resolvedDesc;
    card.append(element("p", options.compact ? "detail-description skill-card__desc-compact" : "detail-description", body));
  }
  if (!options.compact
    && item.linked_weapons.length > 0
    && (item.linked_weapons.length > 1 || item.classification !== "dedicated")) {
    const weapons = element("div", "skill-weapons");
    weapons.append(element("h4", undefined, t("关联武器", "Linked Weapons")));
    const links = element("div", "detail-tag-list");
    for (const weapon of item.linked_weapons) {
      const weaponLink = textLink(
        entryHash(weapon.entity_id),
        localizedName(weapon.name_zh, weapon.name_en, "查看武器", "View weapon"),
        "detail-tag",
      );
      links.append(weaponLink);
    }
    weapons.append(links);
    card.append(weapons);
  }
  if (!options.compact && item.reference_values.length) {
    const reference = element("details", "skill-reference");
    reference.append(element("summary", undefined, t("参考战斗数值（玩家整理）", "Reference Combat Values (Community)")));
    const first = item.reference_values[0]!;
    reference.append(element("p", "muted", [displayGameVersion(first.game_version), first.source_credit].filter(Boolean).join(" · ")));
    for (const row of item.reference_values) {
      const grid = element("dl", "detail-stat-grid");
      addDefinition(grid, t("动作阶段", "Action"), row.action_label);
      addDefinition(grid, t("FP 消耗", "FP Cost"), row.fp_cost_display);
      addDefinition(grid, t("韧体", "Hyper Armor"), row.poise_display);
      addDefinition(grid, t("攻击倍率/基础攻击力", "Motion Value / Base Attack"), row.attack_display);
      addDefinition(grid, t("特殊加成", "Special Modifier"), row.special_modifier_display);
      addDefinition(grid, t("削韧", "Stance Damage"), row.stance_damage_display);
      addDefinition(grid, t("伤害类型", "Damage Type"), row.damage_type_display);
      addDefinition(grid, t("备注", "Notes"), row.notes);
      reference.append(grid);
    }
    card.append(reference);
  }
  return card;
}

function noSkill(item: { name_zh?: unknown; name_en?: unknown } | null | undefined): boolean {
  return item?.name_zh === "无战技" || item?.name_en === "No Skill";
}

const COLLAPSE_CANDIDATES_THRESHOLD = 6;

function skill(section: DetailSection, entry: EntryIdentity, allSections?: DetailSection[]): HTMLElement {
  const shell = sectionShell(t("战技", "Skill"), section);
  if (section.availability !== "available") return shell;
  const items = (Array.isArray(section.data?.records) ? section.data.records : []) as SkillRecord[];
  const slot = record(section.data?.active_slot) as WeaponSkillSlot | null;
  if (slot) {
    const active = element("section", "skill-slot");
    const hiddenDefault = ["weapon", "shield", "ammo"].includes(entry.detail_kind) && noSkill(slot.active_skill);
    if (slot.active_skill && !hiddenDefault) {
      active.append(renderSkillCard(slot.active_skill, t("自带战技", "Default Active"), { allSections }));
    } else if (!hiddenDefault) {
      active.append(element("p", "muted", t("当前没有可确认的默认战技。", "No confirmed default skill.")));
    }
    if (!hiddenDefault && slot.state === "unresolved") {
      active.append(element(
        "p",
        "detail-availability detail-availability--unavailable",
        t("战技兼容类别尚未解析，未推测候选。", "Compatible skill category unresolved; candidates are not guessed."),
      ));
    } else if (!hiddenDefault && !slot.is_replaceable) {
      active.append(element("p", "muted", t("此武器的默认战技不可替换。", "This weapon's default skill cannot be replaced.")));
    } else if (!hiddenDefault && slot.is_replaceable && !slot.compatible_candidates.length) {
      active.append(element("p", "muted", t("此武器支持替换兼容战灰。", "This weapon supports swapping compatible Ashes of War.")));
    }
    if (active.childElementCount) shell.append(active);
    const replacements = slot.compatible_candidates.filter(item => !hiddenDefault || !noSkill(item));
    if (replacements.length) {
      const candidates = element("section", "skill-candidates");
      candidates.dataset.skillOwner = entry.entity_id;
      const shouldCollapse = replacements.length > COLLAPSE_CANDIDATES_THRESHOLD;
      const disclosure = element("details", "skill-candidates-disclosure");
      disclosure.open = !shouldCollapse;
      const summary = element("summary", "skill-candidates-summary");
      summary.append(
        element("span", "skill-candidates-summary__title", t("可替换战技", "Compatible Ashes")),
        element(
          "span",
          "muted skill-candidates-summary__hint",
          t("不限当前质变", "Skills that can replace the default slot"),
        ),
      );
      disclosure.append(summary);

      const body = element("div", "skill-candidates-body");
      const list = element("div", "skill-list skill-list--compact");
      const cardEntries: { card: HTMLElement; searchKey: string }[] = [];
      for (const item of replacements) {
        const card = renderSkillCard(item, t("可替换候选", "Compatible"), { compact: true, allSections });
        card.dataset.skillId = item.entity_id;
        const key = [item.name_zh, item.name_en, item.description, item.description_en]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        cardEntries.push({ card, searchKey: key });
        list.append(card);
      }

      if (shouldCollapse) {
        const filterInput = element("input", "skill-candidates-filter__input");
        filterInput.type = "search";
        filterInput.placeholder = t("筛选兼容战灰/战技名称或效果…", "Filter compatible skills by name or effect…");
        filterInput.setAttribute("aria-label", t("筛选兼容战技", "Filter compatible skills"));
        const emptyHint = element("p", "muted skill-candidates-filter__empty", t("没有匹配的兼容战技。", "No compatible skills match this filter."));
        emptyHint.setAttribute("role", "status");
        emptyHint.hidden = true;
        filterInput.addEventListener("input", () => {
          const needle = filterInput.value.trim().toLowerCase();
          let found = false;
          for (const { card, searchKey } of cardEntries) {
            card.hidden = !searchKey.includes(needle);
            if (!card.hidden) found = true;
          }
          emptyHint.hidden = found;
        });
        body.append(filterInput, emptyHint);
      }

      body.append(list);
      disclosure.append(body);
      candidates.append(disclosure);

      shell.append(candidates);
    }
    return shell;
  }
  if (!items.length) return shell;
  const list = element("div", "skill-list");
  for (const item of items) {
    list.append(renderSkillCard(item, undefined, { allSections, self: item.entity_id === entry.entity_id }));
  }
  shell.append(list);
  return shell;
}

function drops(section: DetailSection): HTMLElement {
  const data = section.data as unknown as DropRelationData | null | undefined;
  const title = data?.direction === "creature_to_items"
    ? t("可能掉落以下物品", "Potential Item Drops")
    : t("可能由以下生物掉落", "Dropped By");
  const shell = sectionShell(title, section);
  if (section.availability !== "available" || !data?.entities.length) return shell;
  if (data.direction === "creature_to_items") {
    shell.append(element("p", "muted", t(
      "掉落按敌人记录，具体遭遇与阶段尚未核实。",
      "Drops are listed for this enemy. The exact encounter and phase are unverified.",
    )));
  }
  const list = element("ul", "drop-relation-list");
  for (const item of data.entities) {
    const row = element("li", "drop-relation-item");
    const names = displayEntryNames(item.name_zh, item.name_en);
    const link = textLink(entryHash(item.entity_id), names.primary || t("查看详情", "View details"), "");
    row.append(link);
    if (names.secondary) {
      row.append(element("span", "muted", names.secondary));
    }
    list.append(row);
  }
  shell.append(list);
  return shell;
}

const QUEST_TRANSITION_LABELS: Record<string, readonly [string, string]> = {
  normal: ["继续", "Next Step"],
  optional: ["可选分支", "Optional Branch"],
  exclusive: ["互斥分支", "Exclusive Branch"],
  failure: ["风险", "Failure Branch"],
  terminal: ["支线结束", "Quest End"],
};

function questLink(link: QuestEntityLink): HTMLElement {
  const anchor = textLink(
    entryHash(link.entity_id),
    localizedName(link.name_zh, link.name_en, "相关词条", "Related Entry"),
    "questline-link",
  );
  const alt = isEn() ? link.name_zh : link.name_en;
  if (alt && alt !== anchor.textContent) anchor.title = alt;
  return anchor;
}

function sourceLinks(parent: HTMLElement, sources: (string | null | undefined)[], dialogueSources: (string | null | undefined)[] = []): void {
  const urls = new Set<string>();
  for (const source of sources) {
    const url = publicSourceUrl(source);
    if (url) urls.add(url.href);
  }
  const dialogueUrls = new Set<string>();
  for (const source of dialogueSources) {
    const url = publicSourceUrl(source);
    if (url && !urls.has(url.href)) dialogueUrls.add(url.href);
  }
  if (!urls.size && !dialogueUrls.size) return;
  const disclosure = element("details", "questline-evidence");
  disclosure.append(element("summary", undefined, t("参考来源", "References")));
  for (const url of [...urls, ...dialogueUrls]) {
    const scope = dialogueUrls.has(url) ? t("对白 · ", "Dialogue · ") : "";
    const link = textLink(url, scope + new URL(url).hostname);
    link.rel = "noopener noreferrer";
    disclosure.append(link);
  }
  parent.append(disclosure);
}

function questText(value: string | null | undefined): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

function questLocalized(zh: string | null | undefined, en: string | null | undefined): string | null {
  return isEn() ? (questText(en) ?? questText(zh)) : (questText(zh) ?? questText(en));
}

function questSimpleList<T>(
  parent: HTMLElement,
  title: string,
  values: T[],
  render: (value: T) => HTMLElement | null,
): HTMLElement | undefined {
  const items = values.map(render).filter((value): value is HTMLElement => value !== null);
  if (!items.length) return;
  const block = element("div", "questline-block");
  block.append(element("h4", undefined, title));
  const list = element("ul", "questline-list");
  for (const item of items) {
    const listItem = element("li");
    listItem.append(item);
    list.append(listItem);
  }
  block.append(list);
  parent.append(block);
  return block;
}

function questSummaryItem(text: string, path: string, mentions: QuestMention[] = []): HTMLElement {
  const item = element("span", "questline-list__text");
  item.append(questTextFragment(text, path, mentions));
  return item;
}

function questRewardItem(reward: QuestRewardData): HTMLElement {
  const item = element("span", "questline-list__text");
  const link = rewardLink(reward);
  const name = link ? questLink(link)
    : element("span", undefined, questLocalized(reward.name_zh, reward.name_en) ?? t("暂无奖励名称", "Unnamed Reward"));
  item.append(name);
  if (link && !trackerItem(reward) && reward.amount != null && reward.amount > 1) item.append(element("span", "muted", ` × ${reward.amount}`));
  if (reward.mapping_status === "ambiguous") item.append(element("small", "muted", t(" · 同名物品待确认", " · Item match uncertain")));
  return item;
}

function questDialogues(parent: HTMLElement, entry: EntryIdentity, dialogues: QuestDialogueLinkData[]) {
  const scenes = dialogues.filter(item => item.lines?.length || item.choices?.length || item.speaker || item.listener_label);
  if (!scenes.length) return;
  const body = element("details", "dialogue-text");
  const choicesOnly = scenes.every(item => !item.lines?.length && item.choices?.length);
  body.append(element("summary", undefined, choicesOnly ? t("交谈选择", "Dialogue Choices") : t("对白", "Dialogue")));
  for (const scene of scenes) {
    const part = element("div", "quest-dialogue");
    if (scene.scene_title && scene.scene_title !== "交谈选择") part.append(element("h4", undefined, scene.scene_title));
    const self = scene.speaker?.entity_id === entry.entity_id;
    const player = scene.listener_label === "褪色者（玩家）" || scene.listener_label === "玩家";
    if (!self || !player || (!scene.lines?.length && !scene.choices?.length)) {
      const speakers = element("div", "muted");
      if (scene.speaker) speakers.append(questLink(scene.speaker));
      if (scene.listener_label) speakers.append((scene.speaker ? " → " : t("对话对象 ", "Listener ")) + scene.listener_label);
      if (speakers.childNodes.length) part.append(speakers);
    }
    if (scene.scene_context) part.append(element("p", "muted", scene.scene_context));
    for (const line of scene.lines ?? []) part.append(element("p", undefined, line.text));
    for (const choice of scene.choices ?? []) {
      const branch = element("section", "dialogue-choice");
      branch.append(element("h5", undefined, isEn() ? `Player choice: ${choice.label}` : `回复「${choice.label}」`));
      if (choice.condition) {
        const condition = choice.condition.replace(/；完整触发条件尚未脚本核验$/, "，其他条件还不确定");
        branch.append(element("p", "muted", isEn() ? `Condition: ${choice.condition}` : `出现条件：${condition}`));
      }
      for (const line of choice.response) branch.append(element("p", undefined, line.text));
      if (choice.effect) {
        const label = choice.evidence_status === "game_script" ? t("影响 · ", "Outcome: ") : t("可能的影响 · ", "Possible outcome: ");
        branch.append(element("p", "muted", label + choice.effect));
      }
      part.append(branch);
    }
    body.append(part);
  }
  parent.append(body);
}

function visibleBranches(stage: QuestStageData, stages: Map<string, QuestStageData>): QuestTransitionData[] {
  return stage.transitions.filter(edge => edge.from_stage_id === stage.stage_id
    && Object.hasOwn(QUEST_TRANSITION_LABELS, edge.transition_type)
    && (edge.transition_type === "terminal"
      ? edge.to_stage_id == null
      : !!edge.to_stage_id && stages.has(edge.to_stage_id)));
}

function branchRisk(transition: QuestTransitionData): boolean {
  return transition.transition_type === "exclusive" || transition.transition_type === "failure";
}

function questStageLink(entry: EntryIdentity, stage: QuestStageData, label: string): HTMLAnchorElement {
  const link = element("a", "questline-stage-link", label);
  link.dataset.questAnchor = questStageAnchor(stage.stage_id);
  link.href = `${entryHash(entry.entity_id)}?anchor=${encodeURIComponent(link.dataset.questAnchor)}`;
  return link;
}

function questTransitionItem(
  transition: QuestTransitionData, entry: EntryIdentity, stages: Map<string, QuestStageData>, heading?: string,
): HTMLElement {
  const target = transition.to_stage_id ? stages.get(transition.to_stage_id) : undefined;
  const original = questLocalized(transition.label_zh, transition.label_en);
  const label = !isEn() && original && transition.label_zh ? questRouteLabel(transition, original) : original;
  const item = element("li", "quest-branch");
  item.dataset.kind = transition.transition_type;
  item.dataset.questTransition = transition.transition_id;
  const fallback = QUEST_TRANSITION_LABELS[transition.transition_type]?.[isEn() ? 1 : 0] ?? t("分支", "Branch");
  const kind = heading ?? (!isEn() && label && transition.transition_type !== "failure" ? "" : fallback);
  if (kind) item.append(element("span", "quest-branch__kind", kind));
  else item.classList.add("quest-branch--direct");
  if (target && target.stage_id !== transition.from_stage_id) {
    const title = questLocalized(target.title_zh, target.title_en) ?? t("下一阶段", "Next Stage");
    const link = questStageLink(entry, target, label ?? title);
    link.append(element("small", undefined, t(` → 第 ${target.display_order} 步`, ` → Step ${target.display_order}`)));
    item.append(link);
  } else {
    item.append(element("span", undefined, label ?? (target ? t("仍在当前步骤", "Stay on this step") : t("结束", "End"))));
  }
  if (!label && branchRisk(transition)) item.append(element("small", "muted", t("具体选择尚无记录", "The choice is not documented")));
  const from = stages.get(transition.from_stage_id);
  for (const id of new Set(transition.condition_ids)) {
    const condition = from?.conditions.find(value => value.condition_id === id);
    const text = questLocalized(condition?.summary_zh, condition?.summary_en);
    if (text && (text === original || text === label || text === questLocalized(from?.next_zh, from?.next_en))) continue;
    item.append(element("small", "muted", text ?? t("暂无分支条件说明", "No branch condition details")));
  }
  return item;
}

export function renderQuestStage(
  stage: QuestStageData,
  entry: EntryIdentity,
  stages: Map<string, QuestStageData>,
): HTMLElement {
  const step = element("li", "questline-stage");
  step.id = questStageAnchor(stage.stage_id);
  step.tabIndex = -1;
  const heading = element("h3", "questline-stage__heading");
  heading.id = `${step.id}-heading`;
  const originalTitle = questLocalized(stage.title_zh, stage.title_en) ?? t("未命名阶段", "Untitled Stage");
  const title = !isEn() && stage.title_zh ? questProse(stage, "title", originalTitle) : originalTitle;
  const transitions = visibleBranches(stage, stages);
  const risk = transitions.some(branchRisk);
  heading.append(
    element("span", "quest-step__index", String(stage.display_order)),
    element("span", "quest-step__title", title),
  );
  if (risk) {
    const failure = transitions.some(edge => edge.transition_type === "failure");
    const marker = element("span", "quest-step__risk", failure ? t("可能错过", "Missable") : t("分歧", "Decision"));
    marker.toggleAttribute("data-missable", failure);
    heading.append(marker);
  }
  const body = element("div", "quest-step__body");
  const card = element("div", "quest-step__content");
  body.append(card);
  step.append(heading, body);
  const shown = new Set<string>();
  const localized = (zh?: string | null, en?: string | null): [string | null, string] =>
    isEn()
      ? (questText(en) ? [questText(en), "en"] : [questText(zh), "zh"])
      : (questText(zh) ? [questText(zh), "zh"] : [questText(en), "en"]);
  const action = questLocalized(stage.next_zh, stage.next_en);
  const primary = action ? "next" : questLocalized(stage.recap_zh, stage.recap_en) ? "recap" : "hint";
  const [instruction, instructionLanguage] = localized(stage[`${primary}_zh`], stage[`${primary}_en`]);
  const textBlock = (field: "next" | "recap" | "hint" | "warning", parent = card): void => {
    const [value, language] = localized(stage[`${field}_zh`], stage[`${field}_en`]);
    if (!value || shown.has(value.trim())) return;
    shown.add(value.trim());
    const path = `${field}_${language}`;
    const zh = language === "zh" && !isEn();
    const plainChinese = zh && !stage.mentions?.some(m => m.field_path === path);
    const text = plainChinese ? questProse(stage, field, value) : value;
    if (!text || (text !== value && shown.has(text.trim()))) return;
    const block = element("p", "questline-block quest-step__" + field);
    block.dataset.questField = path;
    const format = zh && !plainChinese ? questFragmentFormat(stage, field) : undefined;
    block.append(questTextFragment(text, path, stage.mentions, format));
    // A warning can repeat the instruction verbatim while only the instruction carries links.
    if (field === "warning" && instruction === value && language === instructionLanguage && !block.querySelector("a")) {
      const source = `${primary}_${language}`;
      const linked = questTextFragment(value, source, stage.mentions, zh ? questFragmentFormat(stage, primary) : undefined);
      if (linked.querySelector("a")) {
        block.dataset.questField = source;
        block.replaceChildren(linked);
      }
    }
    parent.append(block);
    shown.add(text.trim());
  };
  questSimpleList(card, t("触发条件", "Trigger Conditions"), stage.conditions, (condition) => {
    const index = stage.conditions.indexOf(condition);
    const [condText, language] = localized(condition.summary_zh, condition.summary_en);
    // Guide instructions duplicate the main step; actual predicates are never hidden.
    if (condition.condition_type === "guide_instruction" && condText && condText.trim() === instruction?.trim()) return null;
    return questSummaryItem(condText ?? t("暂无触发条件说明", "No trigger condition details"),
      `conditions.${index}.summary_${language}`, stage.mentions);
  })?.classList.add("quest-conditions");
  textBlock("warning");
  textBlock(primary);
  questSimpleList(card, questLocationHeading(stage), questLocations(stage), questLink);
  const confirmed = stage.rewards.filter(item => rewardLink(item) && !trackerItem(item));
  const related = stage.rewards.filter(item => rewardLink(item) && trackerItem(item));
  questSimpleList(card, t("奖励", "Rewards"), confirmed, questRewardItem);
  questSimpleList(card, t("关联物品", "Related items"), related, questRewardItem);
  questSimpleList(card, t("物品待确认", "Unconfirmed items"), stage.rewards.filter(item => !rewardLink(item)), questRewardItem);
  const notes = element("div", "quest-step__notes");
  textBlock("hint", notes);
  textBlock("recap", notes);
  if (notes.childElementCount) card.append(notes);
  questSimpleList(card, t("状态变化", "State Changes"), stage.state_changes, (change) => {
    const index = stage.state_changes.indexOf(change);
    const [changeText, language] = localized(change.summary_zh, change.summary_en);
    if (change.state_type === "guide_outcome" && changeText && shown.has(changeText.trim())) return null;
    return questSummaryItem(changeText ?? t("暂无后续变化说明", "No state change details"),
      `state_changes.${index}.summary_${language}`, stage.mentions);
  });
  const dialogueEvidence = stage.dialogue_links.flatMap(item => item.field_evidence);
  const stepEvidence = [
    ...stage.field_evidence,
    ...stage.conditions.flatMap((item) => item.field_evidence),
    ...stage.state_changes.flatMap((item) => item.field_evidence),
    ...stage.rewards.flatMap((item) => item.field_evidence),
    ...transitions.flatMap((item) => item.field_evidence),
  ];
  const stageEvidence = [...stepEvidence, ...dialogueEvidence];
  const script = stage.script_verification_status;
  const hasScript = stageEvidence.some(item => item.level === "game_script"
    && item.source_refs?.some(ref => ref.kind !== "opinion" && ref.source_id));
  const hasGuide = stageEvidence.some(item => item.level === "guide" && item.source_refs?.length);
  if (script === "conflicted") {
    card.prepend(element("small", "quest-step__conflict", t("这一步的触发条件有不同说法。", "Sources disagree about this step.")));
  } else if (script === "partial" || (!hasScript && !hasGuide)) {
    card.append(element("small", "muted", t("这一步可能还有其他条件。", "Other conditions may apply.")));
  }

  const only = transitions.length === 1 ? transitions[0] : undefined;
  const order = [...stages.values()];
  const adjacent = order[order.indexOf(stage) + 1];
  const genericEnd = only?.transition_type === "terminal" && stage.stage_id.endsWith(":stage:s99")
    && only.label_zh === "死亡或中断（不属于正常后续）";
  const plain = only && !only.condition_ids.length && (genericEnd || !questLocalized(only.label_zh, only.label_en));
  if (only?.transition_type === "normal" && adjacent && only.to_stage_id === adjacent.stage_id) {
    step.classList.add("questline-stage--continues");
  }
  if (transitions.length && !(plain && (only?.transition_type === "terminal" || step.classList.contains("questline-stage--continues")))) {
    const block = element("div", "quest-branches");
    const list = element("ul", "questline-list");
    const groups = [...new Set(transitions.filter(edge => edge.transition_type === "exclusive" && edge.branch_group)
      .map(edge => edge.branch_group))];
    const oneChoice = transitions.length > 1 && transitions.every(edge => edge.transition_type === "exclusive"
      && edge.branch_group && edge.branch_group === transitions[0]?.branch_group);
    if (oneChoice) {
      list.classList.add("questline-list--exclusive");
      list.setAttribute("aria-label", t("互斥分支", "Exclusive choices"));
    }
    const optionalPair = !isEn() && transitions.length === 2
      && transitions.some(edge => edge.transition_type === "optional" && edge.label_zh?.startsWith("可选"))
      && transitions.some(edge => edge.transition_type === "normal" && edge.label_zh?.startsWith("跳过"))
      && transitions.every(edge => !edge.condition_ids.length && edge.to_stage_id && edge.to_stage_id !== stage.stage_id);
    if (optionalPair) list.classList.add("questline-list--optional");
    const routeHeading = oneChoice && !isEn() ? "分支" : undefined;
    const forward = (edge: QuestTransitionData) => stages.get(edge.to_stage_id ?? "")?.display_order ?? -1;
    const routes = !isEn() && groups.length < 2 && transitions.every(edge => forward(edge) > stage.display_order)
      ? [...transitions].sort((a, b) => forward(a) - forward(b)) : transitions;
    for (const transition of routes) {
      const heading = groups.length > 1 && transition.transition_type === "exclusive" && transition.branch_group
        ? t("互斥分支 ", "Exclusive Branch ") + (groups.indexOf(transition.branch_group) + 1)
        : routeHeading;
      list.append(questTransitionItem(transition, entry, stages, heading));
    }
    block.append(list);
    if (isEn() && risk && transitions.some(edge => edge.field_evidence.some(item =>
      item.field_path === "transition_type" && item.level === "reviewed_derivation"))) {
      block.append(element("small", "muted", "Inferred branches. Recovery is unverified."));
    }
    body.append(block);
  } else if (!transitions.length) {
    card.append(element("small", "muted", t("后续走向尚无记录。", "No follow-up step is documented.")));
  }
  const references = element("div", "quest-step__references");
  questDialogues(references, entry, stage.dialogue_links);
  const urls = (items: typeof stageEvidence) => items.flatMap(item => (item.source_refs ?? []).map(source => source.url));
  sourceLinks(references, urls(stepEvidence), urls(dialogueEvidence));
  if (references.childElementCount) body.append(references);
  step.querySelectorAll<HTMLAnchorElement>("a.questline-link").forEach((link, index) => { link.id = `${step.id}-link-${index}`; });
  return step;
}

function questline(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell(t("角色支线", "Character Questline"), section);
  shell.classList.add("quest-reading");
  if (!readableSection(section)) return shell;
  const data = section.data as unknown as QuestlineData | null | undefined;
  if (!data) {
    shell.append(element("p", "muted", t("当前没有可展示的支线阶段。", "No questline stages available.")));
    return shell;
  }
  const stages = [...data.stages].sort((left, right) => left.display_order - right.display_order || left.stage_id.localeCompare(right.stage_id));
  const heading = element("div", "questline-heading");
  const scope = data.scope === "dlc" ? t("黄金树幽影", "Shadow of the Erdtree") : t("本篇", "Base Game");
  const linear = stages.every((stage, index) => {
    const next = stages[index + 1];
    const [edge] = stage.transitions;
    if (!edge) return !next;
    if (stage.transitions.length !== 1 || edge.from_stage_id !== stage.stage_id) return false;
    return next ? edge.transition_type === "normal" && edge.to_stage_id === next.stage_id
      : edge.transition_type === "terminal" && edge.to_stage_id == null;
  });
  const count = t(linear ? `${stages.length} 步` : `共 ${stages.length} 条`, `${stages.length} steps`);
  heading.append(element("span", "muted", scope + " · " + count));
  shell.append(heading);
  const others = data.characters.filter(character => character.entity_id !== entry.entity_id);
  if (others.length) {
    const characters = element("div", "questline-related");
    characters.append(element("span", "muted", t("相关人物", "Related Characters")));
    for (const character of others) characters.append(questLink(character));
    shell.append(characters);
  }
  if (stages.length) {
    const list = element("ol", "questline-stages");
    list.setAttribute("aria-label", t("支线阶段顺序", "Quest stage order"));
    const stagesById = new Map(stages.map((stage) => [stage.stage_id, stage]));
    for (const stage of stages) list.append(renderQuestStage(stage, entry, stagesById));
    shell.append(list);
    mountQuestFlow(shell, entry, data);
    if (list.querySelector(".quest-step__notes")) {
      const toggle = element("label", "quest-notes");
      const input = element("input", "quest-notes-toggle");
      input.type = "checkbox";
      input.autocomplete = "off";
      toggle.append(input, t("显示剧情补充", "Show story notes"));
      heading.append(toggle);
    }
  } else {
    shell.append(element("p", "muted", t("这条支线还没有详细步骤。", "Only the questline title is recorded; stage details are not yet available.")));
  }
  sourceLinks(shell, data.field_evidence.flatMap(item => (item.source_refs ?? []).map(source => source.url)));
  return shell;
}

function enemyMemberName(stat: EnemyStat): string | undefined {
  const name = isEn() ? stat.encounter?.name_en : stat.encounter?.name_zh;
  if (typeof name !== "string" || /[<>\\/]|(?:^|\s)(?:er:|npc:|m\d+_)/i.test(name)) return;
  return name.trim() || undefined;
}

function enemySources(stat: EnemyStat, section: DetailSection) {
  const node = element("details", "enemy-sources");
  node.append(element("summary", undefined, t("数值依据与适用范围", "Sources and scope")));
  const refs = new Set<string>();
  let hasEvidence = false;
  for (const source of stat.source_refs) {
    if (source.kind === "opinion" || (source.game_version && section.context.game_version
      && source.game_version !== section.context.game_version)) continue;
    const local = source.source_id === "local_regulation" ? t("游戏基础参数", "Base parameters")
      : source.source_id === "local_original_game" ? t("游戏内遭遇记录", "In-game encounter records") : null;
    const url = publicSourceUrl(source.url);
    if (!local && url && source.kind === "fact" && source.game_version
      && source.game_version === section.context.game_version) hasEvidence = true;
    const name = local ?? (source.kind === "fact" ? url?.href : null);
    if (!name) continue;
    const version = source.game_version && /^\d+(?:\.\d+){1,3}$/.test(source.game_version)
      ? ` · v${source.game_version}` : "";
    const key = name + version;
    if (refs.has(key)) continue;
    refs.add(key);
    if (local) node.append(element("p", undefined, local + version));
    else if (url) {
      const link = textLink(url.href, url.hostname + version);
      link.rel = "noopener noreferrer";
      node.append(link);
    }
  }
  if (!refs.size) node.append(element("p", undefined, t("当前形态暂无可核实的出处。", "No verified source for this form.")));
  const proof = stat.encounter;
  if (proof?.basis === "phase_record") {
    node.append(element("p", undefined, t(
      "按已有阶段记录核对血条和角色参数。转阶段时的效果尚未核实。",
      "The phase record links the health bar and base stats. Transition effects are unverified.",
    )));
  } else if (proof?.basis === "healthbar") {
    node.append(element("p", undefined, t(
      "已确认该敌人的血条和基础数值。具体地点及触发条件尚未核实。",
      "The health bar event, enemy instance and base stats are linked. The exact location and trigger are unverified.",
    )));
  } else if (!stat.regions.length) {
    node.append(element("p", undefined, t("遭遇地点尚未核实。", "Encounter location unverified.")));
  } else if (stat.regions.length > 1) {
    node.append(element("p", undefined, t("此记录关联多个区域，未细分地点。", "This record spans multiple areas without a location breakdown.")));
  } else {
    node.append(element("p", undefined, t("区域记录仅用于分组，具体场次待核实。", "Area records group the stats. Specific encounters are unverified.")));
  }
  if (stat.limitations.includes("region_effects_unverified") || stat.limitations.includes("dynamic_effects_unverified")) {
    node.append(element("p", undefined, t(
      "仅列基础值，区域和战斗中的动态修正尚未核实。",
      "Base values only. Area and in-combat modifiers are unverified.",
    )));
  }
  return { node, immunity: hasEvidence };
}

function enemyRecord(stat: EnemyStat, section: DetailSection, title: string) {
  const sources = enemySources(stat, section);
  const context = section.context.context === "pve" ? "PvE" : section.context.context === "pvp" ? "PvP" : null;
  const conditions = [context, enemyCycle(stat), enemyMode(stat)].filter(Boolean).join(" · ");
  const proof = stat.encounter;
  const name = enemyMemberName(stat);
  const edition = proof?.is_dlc == null ? null : proof.is_dlc ? "DLC" : t("本体", "Base game");
  const basis = proof?.basis === "phase_record" ? t("阶段记录", "Phase record") : t("血条记录", "Health bar record");
  const badge = proof ? [edition, basis].filter(Boolean).join(" · ") : null;
  const notes = [];
  if (stat.limitations.includes("equipped_defences_unverified")) {
    notes.push("这里只列基础值，实际防护还取决于这场战斗的装备。");
  }
  if (proof?.instance_count && proof.instance_count > 1) notes.push(t(
    "多场战斗共用这组数值，尚不能区分具体场次。",
    "Multiple instances share these stats. Separate encounters are unconfirmed.",
  ));
  const scope = [name && !title.includes(name) ? name : null, badge, conditions].filter(Boolean).join(" · ");
  return {
    ...enemyValues(stat, { title, scope, notes, sources: sources.node }, sources),
    name, badge, conditions,
  };
}

function enemyCard(record: ReturnType<typeof enemyRecord>, boss: boolean): HTMLElement {
  const card = element("article", "mechanic-card enemy-card");
  const { stat, column, badge, name, conditions } = record;
  const phase = enemyPhase(stat);
  if (badge) {
    const binding = element("div", "enemy-binding");
    if (name && name !== phase) binding.append(element("strong", undefined, name));
    binding.append(element("span", undefined, badge));
    card.append(binding);
  }
  const label = phase ?? (boss && !badge ? t("阶段未标注", "Phase unspecified") : null);
  card.append(element("p", "enemy-scope", [label, conditions].filter(Boolean).join(" · ")));
  const base = element("dl", "detail-stat-grid enemy-base");
  for (const row of record.base.rows) {
    const title = row.key === "hp" && stat.hp_shared ? t("共用血量", "Shared Base HP") : row.label;
    addDefinition(base, title, row.shown, "", row.key);
  }
  card.append(base);
  for (const note of column.notes) card.append(element("p", "muted", note));
  if (stat.hp_shared) card.append(element("p", "muted", t(
    "两个阶段共用血条，此值不是进入该阶段时的剩余血量。",
    "Both phases share a health bar. This is the base HP, independent of HP remaining at the transition.",
  )));
  for (const [kind, group] of [["negation", record.damage], ["resistance", record.resistance]] as const) {
    const block = element("section", "enemy-metrics enemy-" + kind);
    const heading = element("h4", undefined, group.title);
    if (phase && kind === "resistance") heading.append(element("small", "enemy-current-phase", phase));
    const values = element("dl", "enemy-values");
    const lowest = lowestMeasures(stat, group);
    for (const row of group.rows) {
      addDefinition(values, row.label, row.shown, "", row.key);
      if (lowest.includes(row)) {
        values.lastElementChild?.classList.add("enemy-lowest");
        values.lastElementChild?.querySelector("dt")?.append(element("small", "", t("最低", "Lowest")));
      }
    }
    block.append(heading, values);
    for (const note of group.notes) block.append(element("p", "muted", note));
    card.append(block);
  }
  card.append(column.sources);
  return card;
}

function enemy(section: DetailSection, entry: EntryIdentity, requested?: string, variant?: string): HTMLElement {
  const readable = readableSection(section);
  const stats = readable && section.data?.projection_version === "p10-enemy-v1" && Array.isArray(section.data.stats)
    ? (section.data.stats as EnemyStat[]).filter(row => row?.value_scope === "npc_base")
      .map(row => checkedEnemyRow({ ...row }, section)) : [];
  const boss = entry.entity_type === "boss" || (entry.entity_type === "character"
    && stats.some(stat => stat.encounter?.member_type === "boss"));
  const shell = sectionShell(boss ? t("Boss 数值与抗性", "Boss Stats") : t("敌人数值与抗性", "Enemy Stats"), section);
  if (!readable) return shell;
  if (section.data?.projection_version !== "p10-enemy-v1") {
    shell.append(element("p", "muted", t("当前敌人数值版本暂不能展示。", "This enemy stat format cannot be displayed.")));
    return shell;
  }
  if (!stats.length) return shell;
  const bound = stats.some(row => row.encounter);
  if (bound) stats.sort((a, b) => Number(!!b.encounter) - Number(!!a.encounter));

  const controls = element("div", "enemy-controls");
  const selected = element("div", "mechanic-list enemy-selection");
  if (stats.length === 1) {
    singleEnemyView(selected, stats[0]!);
    selected.append(enemyCard(enemyRecord(stats[0]!, section, ""), boss));
    shell.append(selected);
    return shell;
  }
  const labels = enemyRecordLabels(stats, enemyMemberName);
  const records = stats.map((stat, index) => enemyRecord(stat, section, labels[index]!));
  const matches = entry.entity_type === "boss" ? stats.filter(row =>
    row.encounter?.member_type === "boss" && row.encounter.member_id === entry.entity_id
    && (entry.is_dlc == null || row.encounter.is_dlc === entry.is_dlc)) : [];
  const targets = requested ? stats.filter(row => row.encounter?.member_id === requested
    && (!variant || row.variant_id === variant)) : [];
  const initial = targets.length === 1 ? targets[0]! : matches.length === 1 ? matches[0]! : stats[0]!;
  const index = stats.indexOf(initial);
  const pin = enemyPin(records[index]!, selected, record => enemyCard(record, boss));
  pin.show(records[index]!);
  const label = element("label", "enemy-control");
  const select = element("select");
  labels.forEach((title, n) => select.add(new Option(title, String(n))));
  select.selectedIndex = index;
  select.addEventListener("change", () => {
    const record = records[select.selectedIndex];
    if (record) pin.show(record);
  });
  const caption = stats.every(row => enemyPhase(row)) ? t("阶段与形态", "Phase / Form") : t("敌人记录", "Enemy record");
  label.append(element("span", undefined, caption), select);
  controls.append(label, pin.bar);
  shell.append(controls, selected);
  return shell;
}

function unknown(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("其他资料", "Additional Information"), section);
  if (section.availability === "available") {
    shell.append(element(
      "p",
      "muted",
      t("这部分资料暂时无法显示。", "This section cannot be safely rendered here; other content is unaffected."),
    ));
  }
  return shell;
}


function dialogueArchive(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("人物对白", "Dialogue Archive"), section);
  const conversations = records(section.data?.conversations) as unknown as QuestDialogueLinkData[];
  const list = element("div", "dialogue-archive-list");
  const scenes = new Map<string, HTMLDetailsElement>();
  for (const dialogue of conversations) {
    if (!dialogue.scene_title || dialogue.guide_stage_id) continue;
    let details = scenes.get(dialogue.scene_title);
    if (!details) {
      details = element("details", "dialogue-archive-scene");
      details.append(element("summary", undefined, dialogue.scene_title));
      scenes.set(dialogue.scene_title, details);
      list.append(details);
    }
    if (dialogue.scene_context) details.append(element("p", "muted", dialogue.scene_context));
    const speakerName = localizedName(dialogue.speaker?.name_zh, dialogue.speaker?.name_en, "说话者待确认", "Unknown Speaker");
    const listenerName = dialogue.listener_label ?? t("交谈对象待确认", "Unknown Listener");
    details.append(element("p", "muted", `${speakerName} → ${listenerName}`));
    for (const line of dialogue.lines ?? []) details.append(element("p", "dialogue-line", line.text));
  }
  shell.append(list);
  return shell;
}

function englishLoreExcerptsFromSections(
  allSections: DetailSection[] | undefined,
  entry: EntryIdentity,
): { title: string; text: string }[] {
  const items = evidenceItemsFromSections(allSections).filter(
    (item) => item.language === "en" && Boolean(text(item.text)),
  );
  const seen = new Set<string>();
  const result: { title: string; text: string }[] = [];
  for (const item of items) {
    const raw = item.text!.trim();
    const splitIndex = raw.indexOf("\n\n");
    let cite = item.related_entities?.[0]?.name_en?.trim() || "";
    let body = raw;
    if (splitIndex > 0 && splitIndex < 120) {
      const firstLine = raw.slice(0, splitIndex).trim();
      const rest = raw.slice(splitIndex + 2).trim();
      if (rest && !firstLine.includes("\n")) {
        cite = cite || firstLine;
        body = rest;
      }
    }
    if (!cite) cite = entry.name_en?.trim() || "In-Game Text";
    const dedupeKey = body.toLowerCase().slice(0, 120);
    if (seen.has(dedupeKey)) continue;
    seen.add(dedupeKey);
    result.push({ title: cite, text: body });
    if (result.length >= 8) break;
  }
  return result;
}

function biography(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
): HTMLElement {
  const shell = sectionShell(t("人物介绍", "Biography"), section);
  const rawParagraphs = (Array.isArray(section.data?.paragraphs) ? section.data.paragraphs : [])
    .filter((paragraph): paragraph is string => typeof paragraph === "string" && Boolean(paragraph.trim()));
  const enProfile = isEn() ? englishDescriptionFromSections(allSections, entry) : null;
  const enExcerpts = isEn() ? englishLoreExcerptsFromSections(allSections, entry) : [];

  if (isEn() && enProfile) {
    shell.append(element("p", "detail-description", enProfile));
  } else if (isEn() && enExcerpts.length && rawParagraphs.every((p) => containsHan(p))) {
    // Prefer English in-game lore excerpts below rather than displaying untranslated Chinese paragraphs.
  } else {
    for (const paragraph of rawParagraphs) {
      shell.append(element("p", "detail-description", paragraph));
    }
  }

  const hasVisibleParagraphs = shell.querySelector("p.detail-description") !== null;
  if (isEn() && enExcerpts.length) {
    const details = element("details", "biography-excerpts");
    details.open = !hasVisibleParagraphs;
    details.append(element("summary", undefined, "In-Game Lore Excerpts"));
    for (const excerpt of enExcerpts) {
      const quote = element("blockquote");
      quote.append(element("p", undefined, excerpt.text), element("cite", "muted", excerpt.title));
      details.append(quote);
    }
    shell.append(details);
    return shell;
  }

  const excerpts = records(section.data?.excerpts);
  if (excerpts.length) {
    const details = element("details", "biography-excerpts");
    details.open = !hasVisibleParagraphs;
    details.append(element("summary", undefined, t("游戏原文中的人物记述", "In-Game Lore Excerpts")));
    for (const excerpt of excerpts) {
      const quote = element("blockquote");
      quote.append(element("p", undefined, text(excerpt.text) ?? ""), element("cite", "muted", text(excerpt.title) ?? t("游戏文本", "In-Game Text")));
      details.append(quote);
    }
    shell.append(details);
  }
  return shell;
}

const GEOGRAPHY_GROUPS = [
  ["region", "所属地区", "Region"],
  ["contains", "区域内地点", "Sub-locations"],
  ["item", "这里的物品", "Items Found Here"],
  ["location", "相关地点", "Related Locations"],
  ["quest", "相关人物支线", "Related Questlines"],
  ["enemy", "这里的敌人", "Enemies Here"],
] as const;

function geography(section: DetailSection, entry: EntryIdentity, _allSections?: DetailSection[], datasetId?: string): HTMLElement {
  const shell = sectionShell(t("地点与获取位置", "Locations & Map"), section);
  if (!readableSection(section)) return shell;
  const coverage = text(section.data?.coverage_note);
  if (coverage && section.source_refs.some(source => /^(?:convergence|tht|the-hollow-throne):/.test(source.source_id))) {
    const modId = resolveModDatasetFromSection(section, datasetId);
    const modName = modId ? datasetDisplayLabel(modId) : "Mod";
    const shownCoverage = isEn() && containsHan(coverage)
      ? `Map references reflect base game coordinates; ${modName} placements may differ.`
      : coverage;
    shell.append(element("p", "muted geography-coverage", shownCoverage));
  }
  const mapImages = records(section.data?.map_images);
  const legacyImage = record(section.data?.map_image);
  if (legacyImage) mapImages.push(legacyImage);
  appendLocationReferences(shell, mapImages, entry);
  const links = records(section.data?.links);
  const seenLocations = new Set<string>();
  for (const [relation, zh, en] of GEOGRAPHY_GROUPS) {
    const heading = t(zh, en);
    const group = links.filter(link => link.relation === relation);
    if (!group.length) continue;
    const details = element("details", "geography-group");
    details.dataset.relation = relation;
    details.open = relation === "region" || relation === "location";
    const list = element("ul");
    for (const item of group) {
      const id = text(item.entity_id);
      const name = isEn() ? (text(item.name_en) ?? text(item.name)) : text(item.name);
      if (!id || !name) continue;
      const original = text(item.note);
      const note = isEn() && original && containsHan(original) ? GEOGRAPHY_NOTES_EN[original] : original;
      if (relation === "location") {
        const key = JSON.stringify([id, name, note]);
        if (seenLocations.has(key)) continue;
        seenLocations.add(key);
      }
      const row = element("li");
      const link = textLink(entryHash(id), name, "questline-link");
      row.append(link);
      if (note) row.append(element("small", "muted", note));
      list.append(row);
    }
    if (!list.childElementCount) continue;
    details.append(element("summary", undefined, heading), list);
    shell.append(details);
  }
  return shell;
}

export function renderSameNameConfigurations(peers: SameNameConfiguration[], selected: string): HTMLElement {
  const panel = element("details", "same-name-configurations");
  panel.open = true;
  panel.append(element("summary", undefined, t("同名装备配置", "Same-Name Configurations")));
  const list = element("ul", "configuration-peers");
  for (const peer of peers) {
    const item = element("li");
    const link = textLink(entryHash(peer.entity_id), peer.name);
    if (peer.entity_id === selected) {
      link.setAttribute("aria-current", "page");
      link.textContent += t("（当前）", " (Current)");
    }
    const weightText = peer.hint.weight == null ? "" : isEn() ? `Weight ${peer.hint.weight}` : `重量 ${peer.hint.weight}`;
    item.append(link, element("span", "muted", [weaponTypeLabel(peer.hint.weapon_type), weightText].filter(Boolean).join(" · ")));
    const values = peer.stat?.attack_power ?? peer.stat?.damage_types;
    const attack = values
      ? Object.entries(values)
        .filter(([key]) => Boolean(mechanicLabel(key)))
        .map(([key, value]) => `${mechanicLabel(key)} ${typeof value === "number" ? floorDisplayedStat(value) : t("暂无数据", "N/A")}`)
        .join(" / ")
      : t("暂无数据", "N/A");
    item.append(element("p", "configuration-peer-values", `${t("基础攻击：", "Base Attack: ")}${attack}`));
    const buildup = Object.entries(peer.stat?.status_buildup ?? {})
      .filter(([key, value]) => Boolean(mechanicLabel(key)) && typeof value === "number" && value > 0)
      .map(([key, value]) => `${mechanicLabel(key)} ${value}`);
    if (buildup.length) item.append(element("p", "configuration-peer-values", `${t("异常累积：", "Status Buildup: ")}${buildup.join(" / ")}`));
    const requirements = record(peer.stat?.requirements);
    if (requirements) {
      item.append(element(
        "p",
        "configuration-peer-values",
        `${t("能力需求：", "Requirements: ")}${Object.entries(requirements)
          .filter(([key]) => Boolean(mechanicLabel(key)))
          .map(([key, value]) => `${mechanicLabel(key)} ${value ?? t("暂无数据", "N/A")}`)
          .join(" / ")}`,
      ));
    }
    list.append(item);
  }
  panel.append(list);
  return panel;
}

const CLASS_STATS = [
  ["vigor", "生命力", "Vigor"],
  ["mind", "集中力", "Mind"],
  ["endurance", "耐力", "Endurance"],
  ...attributes.map(key => [key, MECHANIC_LABELS[key]!, MECHANIC_LABELS_EN[key]!] as const),
] as const;

function renderClassGearCard(title: string, items: Record<string, unknown>[], canPreview: boolean): HTMLElement {
  const card = element("div", "class-gear-card");
  card.append(element("h3", undefined, title));
  const list = element("ul", "class-gear-list");
  for (const item of items) {
    const li = element("li");
    const rawSlotLabel = text(item.slot_label);
    const slotKey = text(item.slot);
    const spellSlot = slotKey?.match(/^spell_([1-9]\d*)$/)?.[1];
    const slotLabel = spellSlot
      ? t(`法术槽 ${spellSlot}`, `Spell Slot ${spellSlot}`)
      : isEn()
        ? ((slotKey && CLASS_GEAR_SLOT_LABELS_EN[slotKey]) || (rawSlotLabel && CLASS_GEAR_SLOT_LABELS_EN[rawSlotLabel]) || rawSlotLabel)
        : rawSlotLabel;
    if (slotLabel) li.append(element("span", "class-gear-slot muted", slotLabel));
    const name = isEn()
      ? (text(item.name_en) ?? text(item.name) ?? "")
      : (text(item.name) ?? text(item.name_en) ?? "");
    if (!name) continue;
    const entityId = typeof item.entity_id === "string" ? item.entity_id.trim() : "";
    const label = element("span", "class-gear-name");
    label.append(entityId ? textLink(entryHash(entityId), name, "text-link class-guide-link") : name);
    if (typeof item.quantity === "number" && item.quantity > 1) {
      label.append(element("span", "muted", ` ×${item.quantity}`));
    }
    li.append(label);
    if (canPreview && entityId) {
      const preview = button(t("预览", "Preview"), undefined, "class-gear-preview");
      preview.dataset.previewId = entityId;
      preview.setAttribute("aria-label", t(`预览${name}`, `Preview ${name}`));
      preview.setAttribute("aria-haspopup", "dialog");
      preview.setAttribute("aria-expanded", "false");
      li.append(preview);
    }
    list.append(li);
  }
  card.append(list);
  return card;
}

function renderGuideItemRow(item: Record<string, unknown>, index?: number): HTMLLIElement {
  const li = element("li", "class-guide-item");
  if (index !== undefined) li.append(element("span", "class-guide-index", `${index + 1}.`));
  const nameWrap = element("span", "class-guide-name");
  const name = isEn()
    ? (text(item.name_en) ?? text(item.name) ?? "")
    : (text(item.name) ?? text(item.name_en) ?? "");
  const entityId = text(item.entity_id);
  const linkedEntities = records(item.linked_entities).filter(ref => text(ref.entity_id) && (text(ref.name) || text(ref.name_en)));
  if (entityId) {
    const link = textLink(entryHash(entityId), name, "text-link class-guide-link");
    nameWrap.append(link);
  } else {
    nameWrap.append(element("span", undefined, name));
  }
  li.append(nameWrap);
  const locText = isEn()
    ? (text(item.location_text_en) ?? text(item.location_text))
    : text(item.location_text);
  const locId = text(item.location_entity_id);
  if (locText) {
    const locWrap = element("span", "class-guide-location muted");
    if (locId) {
      const locLink = textLink(entryHash(locId), locText, "text-link class-guide-link class-guide-loc-link");
      locWrap.append(locLink);
    } else {
      locWrap.textContent = locText;
    }
    li.append(locWrap);
  }
  if (!entityId && linkedEntities.length) {
    const subWrap = element("div", "class-guide-sublinks");
    for (const ref of linkedEntities) {
      const refId = text(ref.entity_id)!;
      const refName = isEn() ? (text(ref.name_en) ?? text(ref.name)!) : (text(ref.name) ?? text(ref.name_en)!);
      const subLink = textLink(entryHash(refId), refName, "class-guide-link class-guide-sublink");
      subWrap.append(subLink);
    }
    li.append(subWrap);
  }
  return li;
}

function startingClass(section: DetailSection, _entry: EntryIdentity, _allSections?: DetailSection[], datasetId?: string): HTMLElement {
  const shell = sectionShell(t("职业属性与开局装备", "Starting Class Stats & Gear"), section);
  shell.classList.add("starting-class-section");
  if (!readableSection(section)) return shell;
  const data = section.data;
  if (!data) return shell;

  const summary = isEn() ? (text(data.summary_en) ?? text(data.summary)) : text(data.summary);
  if (summary) shell.append(element("p", "detail-description class-summary", summary));

  const level = typeof data.level === "number" ? data.level : null;
  const stats = record(data.stats) ?? {};
  const primarySet = new Set(Array.isArray(data.primary_stats) ? data.primary_stats.map(String) : []);
  const statGrid = element("dl", "detail-stat-grid class-stat-grid");
  if (level !== null) addDefinition(statGrid, t("初始等级", "Starting Level"), level);
  for (const [key, zh, en] of CLASS_STATS) {
    const value = stats[key];
    if (typeof value !== "number") continue;
    const item = element("div", `detail-stat${primarySet.has(key) ? " class-stat--primary" : ""}`);
    item.append(
      element("dt", undefined, t(zh, en)),
      element("dd", undefined, String(value)),
    );
    statGrid.append(item);
  }
  if (statGrid.childElementCount) shell.append(statGrid);

  const equipment = records(data.starting_equipment);
  const spells = records(data.starting_spells);
  const items = records(data.starting_items);
  const weapons = equipment.filter(row => ["right_hand", "right_hand_2", "left_hand", "left_hand_2", "ammo"].includes(String(row.slot ?? "")));
  const armors = equipment.filter(row => ["helm", "chest", "gauntlets", "legs"].includes(String(row.slot ?? "")));
  const gearGrid = element("div", "class-gear-grid");
  const canPreview = !!datasetId && data.dataset_id === datasetId;
  if (weapons.length) gearGrid.append(renderClassGearCard(t("初始武器与盾牌", "Starting Weapons & Shields"), weapons, canPreview));
  if (armors.length) gearGrid.append(renderClassGearCard(t("初始防具", "Starting Armor"), armors, canPreview));
  if (spells.length || items.length) gearGrid.append(renderClassGearCard(t("初始法术与道具", "Starting Spells & Items"), [...spells, ...items], canPreview));
  if (gearGrid.childElementCount) shell.append(gearGrid);

  const runes = records(data.spell_runes);
  const armorSets = records(data.armor_sets);
  const recommendedWeapons = records(data.recommended_weapons);

  if (runes.length || armorSets.length || recommendedWeapons.length) {
    const guidesWrap = element("div", "class-guides");
    const modId = resolveModDatasetFromSection(section, datasetId);
    const guideHeading = modId === "convergence"
      ? t("法魂职业导引（按推图顺序，按需展开）", "Convergence Class Guide (Progression Order)")
      : t("职业导引（按推图顺序，按需展开）", "Class Guide (Progression Order)");
    guidesWrap.append(element("h3", "class-guides-heading", guideHeading));

    if (runes.length) {
      const details = element("details", "class-guide-disclosure");
      details.dataset.guideGroup = "spell_runes";
      details.append(element("summary", undefined, t("法术卢恩路线", "Spell Rune Progression")));
      const ol = element("ol", "class-guide-list");
      runes.forEach((item, index) => ol.append(renderGuideItemRow(item, index)));
      details.append(ol);
      guidesWrap.append(details);
    }

    if (armorSets.length) {
      const details = element("details", "class-guide-disclosure");
      details.dataset.guideGroup = "armor_sets";
      details.append(element("summary", undefined, t("推荐防具套装", "Recommended Armor Sets")));
      const groupsWrap = element("div", "class-armor-groups");
      for (const group of armorSets) {
        const groupItems = records(group.items);
        if (!groupItems.length) continue;
        const title = isEn() ? (text(group.title_en) ?? text(group.title)) : text(group.title);
        if (title && groupItems.length > 1) {
          const box = element("div", "class-armor-set-card");
          box.append(element("h4", undefined, title));
          const ul = element("ul", "class-guide-list");
          for (const item of groupItems) ul.append(renderGuideItemRow(item));
          box.append(ul);
          groupsWrap.append(box);
        } else {
          const ul = element("ul", "class-guide-list class-guide-list--compact");
          for (const item of groupItems) ul.append(renderGuideItemRow(item));
          groupsWrap.append(ul);
        }
      }
      details.append(groupsWrap);
      guidesWrap.append(details);
    }

    if (recommendedWeapons.length) {
      const details = element("details", "class-guide-disclosure");
      details.dataset.guideGroup = "recommended_weapons";
      details.append(element("summary", undefined, t("推荐武器清单", "Recommended Weapons")));
      const ol = element("ol", "class-guide-list");
      recommendedWeapons.forEach((item, index) => ol.append(renderGuideItemRow(item, index)));
      details.append(ol);
      guidesWrap.append(details);
    }

    const noteIds = Array.isArray(data.guide_note_ids) ? data.guide_note_ids.map(String).filter(Boolean) : [];
    if (noteIds.length) {
      const foot = element("p", "muted class-guide-sources");
      foot.append(t("原始纸条：", "Source Notes: "));
      noteIds.forEach((nid, idx) => {
        if (idx > 0) foot.append(" · ");
        const link = textLink(
          entryHash(nid),
          idx === 0 ? t("职业之路纸条", "Class Path Note") : t("推荐武器纸条", "Recommended Weapons Note"),
          "text-link class-guide-link",
        );
        foot.append(link);
      });
      guidesWrap.append(foot);
    }
    shell.append(guidesWrap);
  }
  return shell;
}

function datasetDiff(section: DetailSection): HTMLElement {
  return renderPublicDatasetDiffSection(section);
}

const MECHANIC_EVIDENCE_LABELS: Record<string, readonly [string, string]> = {
  game_param: ["游戏数值", "Verified by Game Params"],
  game_text: ["游戏说明", "Verified by Game Text"],
  author_manual: ["作者教程", "Verified by Author Manual"],
  pending: ["待核实", "Pending Verification"],
};

const MECHANIC_MODE_LABELS: Record<string, readonly [string, string]> = {
  standard: ["标准模式", "Standard Mode"],
  randomizer: ["随机模式", "Randomizer Mode"],
  challenge: ["挑战模式", "Challenge Mode"],
};

function mechanic(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("机制规则", "Game Mechanic"), section);
  const data = section.data;
  if (!data) return shell;

  const meta: string[] = [];
  const mode = text(data.mode);
  if (mode && mode.toLowerCase() !== "standard") {
    const mapped = MECHANIC_MODE_LABELS[mode.toLowerCase()];
    if (mapped) meta.push(isEn() ? mapped[1] : mapped[0]);
  }
  const evLevel = text(data.evidence_level);
  if (evLevel && MECHANIC_EVIDENCE_LABELS[evLevel]) {
    const [zh, en] = MECHANIC_EVIDENCE_LABELS[evLevel];
    meta.push(isEn() ? en : zh);
  }
  const lines = (value: unknown): string[] => Array.isArray(value)
    ? [...new Set(value.flatMap(item => typeof item === "string" && item.trim() ? [item.trim()] : []))] : [];
  const scope = lines(data.applies_to);
  if (scope.length) meta.push(t("适用于", "Applies to ") + scope.join(isEn() ? ", " : "、"));
  if (meta.length) shell.append(element("p", "mechanic-meta muted", meta.join(" · ")));

  const summary = text(data.summary);
  if (summary) shell.append(element("p", "detail-description mechanic-summary", summary));

  const rules = records(data.rules);
  if (rules.length) {
    const list = element("ul", "mechanic-rule-list");
    for (const rule of rules) {
      const li = element("li", "mechanic-rule-item");
      const title = text(rule.title);
      const desc = text(rule.description);
      const trigger = text(rule.trigger);
      const effect = text(rule.effect);
      if (title) li.append(element("h3", "mechanic-rule-title", title));
      if (trigger && trigger !== title && trigger !== desc) li.append(element("p", "mechanic-rule-trigger", `${t("条件 · ", "Trigger: ")}${trigger}`));
      if (desc) li.append(element("p", "mechanic-rule-desc", desc));
      if (effect) li.append(element("p", "mechanic-rule-effect", `${t("效果：", "Effect: ")}${effect}`));
      const exceptions = lines(rule.exceptions);
      if (exceptions.length) {
        const ul = element("ul", "mechanic-list mechanic-rule-exceptions");
        for (const value of exceptions) ul.append(element("li", undefined, value));
        li.append(element("h4", "mechanic-rule-exceptions-title", t("例外", "Exceptions")), ul);
      }
      if (li.childElementCount) list.append(li);
    }
    if (list.childElementCount) shell.append(list);
  }

  const fields = ["label", "range_display", "value_display", "note"];
  const thresholds = records(data.thresholds).filter(row => fields.some(key => text(row[key])));
  if (thresholds.length) {
    const columns = fields.filter(key => thresholds.some(row => text(row[key])));
    function label(row: Record<string, unknown>) {
      const raw = text(row.label) ?? "";
      const match = /^([A-Z][+-]*|-)\s*\(\1\)$/.exec(raw.normalize("NFKC"));
      return match?.[1] ?? raw;
    }
    const grades = columns.length === 2 && columns[0] === "label" && columns[1] === "range_display"
      && thresholds.every(row => /^(?:[A-Z][+-]*|-)$/.test(label(row)));
    const titles: Record<string, string> = {
      label: grades ? t("补正等级", "Scaling grade") : t("项目", "Item"),
      range_display: grades ? t("补正区间", "Scaling range") : t("条件", "Condition"),
      value_display: t("效果", "Effect"),
      note: t("说明", "Note"),
    };
    function table(rows: typeof thresholds) {
      const view = element("table", "mechanic-threshold-table");
      const head = view.createTHead().insertRow();
      for (const key of columns) {
        const th = element("th", undefined, titles[key]);
        th.scope = "col";
        head.append(th);
      }
      const body = view.createTBody();
      for (const row of rows) {
        const tr = body.insertRow();
        for (const key of columns) {
          const value = key === "label" ? label(row) : text(row[key]) ?? "";
          const cell = element(key === "label" ? "th" : "td", undefined,
            grades && key === "range_display" ? value.replace(/^>=/, "≥") : value);
          if (key === "label") cell.scope = "row";
          else if (columns.length > 2) cell.dataset.heading = titles[key];
          tr.append(cell);
        }
      }
      return view;
    }
    if (grades) {
      const group = element("div", "mechanic-grades");
      const cut = thresholds.length > 10 ? Math.ceil(thresholds.length / 2) : thresholds.length;
      group.append(table(thresholds.slice(0, cut)));
      if (cut < thresholds.length) group.append(table(thresholds.slice(cut)));
      shell.append(group);
    } else shell.append(table(thresholds));
  }

  const notes = element("dl", "mechanic-notes");
  function note(title: string, values: string[]) {
    if (!values.length) return;
    notes.append(element("dt", undefined, title));
    const body = element("dd");
    for (const value of values) body.append(element("p", undefined, value));
    notes.append(body);
  }
  note(t("限制与例外", "Limitations & Exceptions"), lines(data.limitations));
  note(t("原版对比", "Comparison vs. Base Game"), lines([data.vanilla_comparison]));
  note(t("影响范围", "Global Impacts"), lines(data.global_impacts));
  const links = element("dd", "mechanic-related-list");
  for (const item of records(data.related_entities)) {
    const id = text(item.entity_id);
    const zh = text(item.name_zh), en = text(item.name_en);
    if (!id || (!zh && !en)) continue;
    const name = displayEntryNames(zh, en).primary;
    const line = element("p");
    line.append(textLink(entryHash(id), name));
    const role = text(item.role);
    if (role && role !== name) line.append(" · ", role);
    links.append(line);
  }
  if (links.childElementCount) notes.append(element("dt", undefined, t("相关词条", "Related Entries")), links);
  if (notes.childElementCount) shell.append(notes);
  return shell;
}

const SECTION_REGISTRY: Record<string, SectionRenderer> = {
  dialogue_archive: dialogueArchive,
  biography,
  geography,
  starting_class: startingClass,
  mechanic,
  dataset_diff: datasetDiff,
  overview,
  acquisition,
  weapon: (section, entry) => entry.entity_type === "shield"
    ? renderMechanics(section, t("盾牌数值", "Shield Stats"), true)
    : renderMechanics(section, t("武器数值", "Weapon Stats")),
  armor: (section) => renderMechanics(section, t("防具数值", "Armor Stats")),
  spell: (section) => renderMechanics(section, t("法术消耗与需求", "Spell Stats & Requirements")),
  equipment: (section) => renderMechanics(section, t("装备效果", "Equipment Stats")),
  material,
  location,
  relationship_summary: section => sectionShell(t("相关记录", "Related Records"), section),
  evidence,
  crafting: section => sectionShell(t("制作信息", "Crafting"), section),
  generic,
  skill,
  drops,
  questline,
};

export function renderDetailSection(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
  datasetId?: string,
  enemyMember?: string,
  variant?: string,
): HTMLElement {
  if (section.kind === "enemy") return enemy(section, entry, enemyMember, variant);
  const content = (SECTION_REGISTRY[section.kind] ?? unknown)(section, entry, allSections, datasetId);
  if (!["questline", "evidence", "dialogue_archive"].includes(section.kind)) return content;
  const disclosure = element("details", "detail-section detail-disclosure");
  disclosure.dataset.sectionKind = section.kind;
  const summaryTitle = section.kind === "questline"
    ? t("支线流程", "Questline")
    : section.kind === "dialogue_archive"
      ? t("人物对白", "Dialogue Archive")
      : t("资料来源", "Sources");
  const summary = element("summary", undefined, summaryTitle);
  if (section.kind === "questline" && readableSection(section)) {
    const data = section.data as unknown as QuestlineData | undefined;
    const name = questLocalized(data?.name_zh, data?.name_en);
    if (name) summary.textContent = t("支线 · ", "Quest · ") + (!isEn() && data?.quest_id ? questGuideName(data.quest_id, name) : name);
    if (!isEn() && data?.name_en) summary.title = data.name_en;
    if (content.querySelector(".questline-stage")) summary.dataset.start = t("阅读支线", "Read quest");
  }
  disclosure.append(summary);
  content.querySelector("h2")?.remove();
  content.removeAttribute("data-section-kind");
  content.classList.remove("detail-section");
  disclosure.append(content);
  return disclosure;
}

export function hasDetailContent(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
  datasetId?: string,
): boolean {
  if (["no_data", "not_applicable", "empty"].includes(section.availability)) return false;
  if (!readableSection(section)) return true;
  if (section.kind === "generic") return false;
  // The relation and crafting widgets supply the actual links and their own empty states.
  if (section.kind === "relationship_summary" || section.kind === "crafting") return false;
  const data = section.data;
  if (!data) return false;
  if (section.kind === "dataset_diff") return hasPublicDiffContent(section, datasetId);
  if (section.kind === "starting_class") return typeof data.level === "number";
  if (section.kind === "mechanic") {
    return Boolean(
      text(data.summary)
      || records(data.rules).length > 0
      || records(data.thresholds).length > 0
      || (Array.isArray(data.limitations) && data.limitations.length > 0)
      || text(data.vanilla_comparison)
      || (Array.isArray(data.global_impacts) && data.global_impacts.length > 0)
      || records(data.related_entities).length > 0,
    );
  }
  if (section.kind === "acquisition") return records(data.records).some(isActionableAcquisitionRecord);
  if (section.kind === "geography") return [data.links, data.positions, data.map_images].some(value => Array.isArray(value) && value.length > 0) || Boolean(data.map_image);
  if (section.kind === "material") return Boolean(text(data.category) && !["material", "item", "consumable"].includes(String(data.category)));
  if (section.kind === "location") return Boolean(text(data.description) || (isEn() && englishDescriptionFromSections(allSections, entry)));
  if (section.kind === "dialogue_archive") return records(data.conversations).some(row => text(row.scene_title) && !row.guide_stage_id);
  if (section.kind === "skill" && ["weapon", "shield", "ammo"].includes(entry.detail_kind)) {
    const active = record(record(data.active_slot)?.active_skill);
    if (noSkill(active)) return records(record(data.active_slot)?.compatible_candidates).some(item => !noSkill(item));
  }
  const ignored = new Set(["source_refs", "context", "available_contexts", "equipment_type", "spell_type", "coverage_note", "category"]);
  const actual = (value: unknown): boolean => {
    if (typeof value === "number") return Number.isFinite(value);
    if (typeof value === "string") return Boolean(value.trim());
    if (Array.isArray(value)) return value.some(actual);
    const object = record(value);
    return Boolean(object && Object.entries(object).some(([key, child]) => !ignored.has(key) && actual(child)));
  };
  return actual(data);
}

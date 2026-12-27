import type {
  DetailSection,
  DetailStat,
  EnemyStat,
  DropRelationData,
  EntryIdentity,
  EvidenceItem,
  QuestConditionData,
  QuestDialogueLinkData,
  QuestEntityLink,
  QuestEvidence,
  QuestlineData,
  QuestMention,
  QuestRewardData,
  QuestStageData,
  QuestStateChangeData,
  QuestTransitionData,
  SkillRecord,
  WeaponSkillSlot,
  SameNameConfiguration,
} from "../api/types";
import { containsHan, displayGameVersion, record, records, resolveModDatasetFromSection, text } from "./section-data";
import { entryHash } from "../router";
import {
  CLASS_GEAR_SLOT_LABELS_EN,
  CLASS_STAT_LABELS_EN,
  datasetDisplayLabel,
  displayEntryNames,
  GEOGRAPHY_GROUP_LABELS_EN,
  GEOGRAPHY_NOTES_EN,
  isEn,
  localizeAffinity,
  localizedName,
  MECHANIC_LABELS_EN,
  QUEST_TRANSITION_LABELS_EN,
  SKILL_CLASSIFICATION_LABELS_EN,
  t,
} from "../i18n";
import { weaponTypeLabel } from "../search/catalog";
import { evidenceOwner, orderedEvidence, sourceGroup, sourceGroupLabel } from "./evidence-order";
import { publicSourceUrl } from "./source-links";
import { isActionableAcquisitionRecord, renderPublicAcquisitionSection } from "./acquisition-view";
import { appendLocationReferences } from "./location-reference";
import { hasPublicDiffContent, renderPublicDatasetDiffSection } from "./diff-view";
import { questStageAnchor, questTextFragment } from "./quest-text";
import { activateQuestStage } from "./quest-navigation";
import { mountQuestFlow } from "./quest-flow";
import "./quest-steps.css";
import "./encounter.css";
// Both reading views render through this registry.
import "./name-lookup.css";
import "./reader.css";
import { enemyPin } from "./enemy-pin";
import { enemyCycle, enemyMode, enemyPhase, enemyValues } from "./enemy-values";
import { markMeasure } from "./weapon-reference";

type SectionRenderer = (
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
  datasetId?: string,
) => HTMLElement;

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const AVAILABILITY_COPY: Record<string, readonly [string, string]> = {
  empty: ["暂无支线资料", "当前词条没有关联的支线流程。"],
  restricted: ["当前资料范围未开放", "此部分支线资料未包含在当前可用的数据范围中。"],
  unavailable: ["支线资料不可用", "请稍后再试。"],
  error: ["支线资料读取失败", "支线区块暂时无法读取，其他词条资料不受影响。"],
  no_data: ["暂无资料", "资料库中还没有可靠内容；这里不会用 0 或猜测补齐。"],
  not_applicable: ["不适用于此词条", "这类词条不需要这部分资料。"],
  restricted_by_profile: ["当前资料范围未开放", "此部分未包含在当前可用的数据范围中。"],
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

function unavailable(section: DetailSection): HTMLElement | null {
  if (section.availability === "available" || section.availability === "partial") return null;
  const copy = isEn()
    ? (AVAILABILITY_COPY_EN[section.availability] ?? ["Temporarily Unavailable", "This section cannot be displayed right now."])
    : (AVAILABILITY_COPY[section.availability] ?? ["暂不可用", "这部分资料目前无法展示。"]);
  const panel = element("div", `detail-availability detail-availability--${section.availability}`);
  panel.append(element("strong", undefined, copy[0]), element("p", undefined, copy[1]));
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

function addDefinition(grid: HTMLElement, label: string, value: unknown, unit = ""): void {
  const shown = text(value);
  if (shown === null) return;
  const display = `${shown}${unit}`;
  const isMissing = shown === "暂无数据" || shown === "N/A";
  const isZero = !isMissing && /^0(?:\.0+)?(?:\s*(?:%|点|FP|HP))?$/.test(display.trim());
  const item = element("div", `detail-stat${isMissing ? " detail-stat--missing" : isZero ? " detail-stat--zero" : ""}`);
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

export const MECHANIC_LABELS: Record<string, string> = {
  physical: "物理", magic: "魔力", fire: "火", lightning: "雷", holy: "圣",
  strength: "力气", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
  str: "力气", dex: "灵巧", int: "智力", fai: "信仰", arc: "感应",
  bleed: "出血", blood_loss: "出血", frost: "冻伤", poison: "中毒", rot: "腐败", sleep: "催眠", madness: "发狂",
  scarlet_rot: "猩红腐败", death_blight: "死亡咒死", strike: "打击", slash: "斩击", pierce: "突刺",
};

function mechanicLabel(key: string): string | undefined {
  const normalized = key.toLowerCase();
  if (isEn()) return MECHANIC_LABELS_EN[normalized] ?? MECHANIC_LABELS[normalized];
  return MECHANIC_LABELS[normalized];
}

const MECHANIC_ORDER = [
  "physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy",
  "strength", "str", "dexterity", "dex", "intelligence", "int", "faith", "fai", "arcane", "arc",
  "bleed", "blood_loss", "frost", "poison", "scarlet_rot", "rot", "sleep", "madness", "death_blight",
];

function mechanicRank(key: string): number {
  const index = MECHANIC_ORDER.indexOf(key.toLowerCase());
  return index === -1 ? MECHANIC_ORDER.length : index;
}

function mechanicEntries<T>(value: Record<string, T>): [string, T][] {
  return Object.entries(value).sort(([left], [right]) => mechanicRank(left) - mechanicRank(right));
}

export const AFFINITY_LABELS: Record<string, string> = {
  standard: "普通", heavy: "厚重", keen: "锋利", quality: "优质", fire: "火焰",
  flame_art: "焰术", lightning: "雷电", sacred: "神圣", magic: "魔力", cold: "寒冷",
  poison: "毒", blood: "血", occult: "神秘",
};

function affinityLabel(key: string): string {
  return localizeAffinity(key);
}

const ITEM_DESCRIPTION_KINDS = new Set([
  "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
  "material", "consumable", "item", "ash_of_war", "spirit_ash",
]);

function evidenceItemsFromSections(allSections?: DetailSection[]): EvidenceItem[] {
  const section = allSections?.find((candidate) => candidate.kind === "evidence");
  return Array.isArray(section?.data?.items) ? (section.data.items as EvidenceItem[]) : [];
}

function stripLeadingTitle(body: string, titleCandidates: (string | null | undefined)[]): string {
  const trimmed = body.trim();
  const splitIndex = trimmed.indexOf("\n\n");
  if (splitIndex <= 0) return trimmed;
  const heading = trimmed.slice(0, splitIndex).trim();
  const rest = trimmed.slice(splitIndex + 2).trim();
  if (!rest) return trimmed;
  const normalizedHeading = heading.toLowerCase();
  for (const candidate of titleCandidates) {
    const clean = candidate?.trim().toLowerCase();
    if (!clean) continue;
    if (normalizedHeading === clean || normalizedHeading === `${clean} ashes`) return rest;
  }
  return trimmed;
}

function englishDescriptionFromSections(
  allSections: DetailSection[] | undefined,
  entry: EntryIdentity,
  requireOwner = false,
): string | null {
  const candidates = evidenceItemsFromSections(allSections).filter((item) => {
    if (item.language !== "en" || !text(item.text)) return false;
    const owner = evidenceOwner(item);
    return owner === entry.entity_id || (!requireOwner && !owner);
  });
  if (!candidates.length) return null;
  const score = (item: EvidenceItem): number => {
    const official = item.source_summary?.startsWith("游戏内英文文本") ? 0 : 10;
    const kindScore = item.evidence_kind === "物品说明" || item.evidence_kind === "人物说明"
      ? 0
      : item.evidence_kind === "游戏内文本"
        ? 1
        : 2;
    return official + kindScore;
  };
  const best = [...candidates].sort((left, right) => score(left) - score(right))[0];
  if (!best?.text) return null;
  return stripLeadingTitle(best.text, [entry.name_en]);
}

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

export function statContext(stat: DetailStat, showVersion = false): string {
  const parts: string[] = [];
  const version = showVersion ? displayGameVersion(stat.game_version) : null;
  if (version) parts.push(isEn() ? `Version ${version}` : `版本 ${version}`);
  if (stat.upgrade_level !== null && stat.upgrade_level !== undefined) parts.push(`+${stat.upgrade_level}`);
  if (stat.affinity) parts.push(affinityLabel(stat.affinity));
  if (stat.context === "pve") parts.push("PVE");
  if (stat.context === "pvp") parts.push("PVP");
  return parts.join(" · ");
}

function equipmentGroup(parent: HTMLElement, title: string, value: Record<string, number | null> | null | undefined, unit = "", truncate = false): number {
  if (!value) return 0;
  const group = element("section", "mechanic-group");
  const grid = element("dl", "detail-stat-grid");
  for (const [key, amount] of mechanicEntries(value)) {
    const label = mechanicLabel(key);
    if (!label) continue;
    if (typeof amount !== "number" || !Number.isFinite(amount)) {
      addDefinition(grid, label, t("暂无数据", "N/A"));
    } else {
      addDefinition(grid, label, truncate ? Math.floor(amount) : Number(amount.toFixed(3)), unit);
    }
  }
  if (!grid.childElementCount) return 0;
  group.append(element("h4", undefined, title), grid);
  parent.append(group);
  return grid.childElementCount;
}

export function renderMechanicBody(section: DetailSection, shield = false): HTMLElement {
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
        : shield ? Number(boost.toFixed(5)) : Math.floor(boost));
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
        mechanicCount += addMechanicGroup(card, t("能力需求", "Attribute Requirements"), stat.requirements);
        mechanicCount += equipmentGroup(card, t("能力补正系数", "Attribute Scaling"), stat.scaling_coefficients);
        mechanicCount += equipmentGroup(card, t("基础攻击力（不含属性加成）", "Base Attack Power (Excl. Scaling)"), stat.attack_power, "", true);
        mechanicCount += equipmentGroup(card, t("防御减伤率", "Guarded Damage Negation"), stat.guard_absorption, "%");
        const buildup = { ...stat.status_buildup } as Record<string, number | null>;
        for (const field of stat.not_applicable_fields ?? []) {
          if (field.startsWith("status_buildup.")) delete buildup[field.slice("status_buildup.".length)];
        }
        mechanicCount += equipmentGroup(card, t("异常累积（不含属性加成）", "Status Buildup (Base)"), buildup, isEn() ? "" : " 点");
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
  if (section.availability !== "available" && section.availability !== "partial") return shell;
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
  return ITEM_DESCRIPTION_KINDS.has(entry.detail_kind)
    && section.availability === "available"
    && Boolean(description?.trim());
}

export function guideExcerpt(entry: EntryIdentity, sections: DetailSection[]): HTMLParagraphElement | null {
  const english = isEn() ? englishDescriptionFromSections(sections, entry, true) : null;
  const text = english ?? entry.description?.trim();
  if (!text) return null;
  const body = element("p", "detail-description", text);
  body.lang = english ? "en" : "zh-CN";
  return body;
}

function overview(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
): HTMLElement {
  const isItemDescription = ITEM_DESCRIPTION_KINDS.has(entry.detail_kind);
  const shell = sectionShell(isItemDescription ? t("物品说明", "Description") : t("概览", "Overview"), section);
  if (section.availability !== "available") return shell;
  const description = isEn()
    ? (englishDescriptionFromSections(allSections, entry) ?? text(section.data?.description) ?? entry.description ?? null)
    : (text(section.data?.description) ?? entry.description ?? null);
  if (description) shell.append(element("p", "detail-description", description));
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
  if (section.availability !== "available" && section.availability !== "partial") return null;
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
  if (!isEn()) return item.title ?? (item.text ? "查看证据摘录" : "查看结构化依据");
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
  if (!isEn() || !containsHan(summary)) return summary;
  return summary
    .replace(/游戏内英文文本/g, "In-Game English Text")
    .replace(/游戏内中文文本/g, "In-Game Chinese Text")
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
  if (section.availability !== "available" && section.availability !== "partial") return shell;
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
      const link = element(
        "a",
        "detail-evidence__entity",
        localizedName(related.name_zh, related.name_en, "查看关联词条", "View related entry"),
      );
      link.href = entryHash(related.entity_id);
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

function generic(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell(t("基本资料", "Basic Information"), section);
  if (section.availability === "available") {
    const label = localizedName(entry.name_zh, entry.name_en, "此词条", "This entry");
    shell.append(element(
      "p",
      "muted",
      isEn()
        ? `${label} currently uses a generic layout; more details will be added as structured data becomes available.`
        : `${label}目前以通用资料展示，更多细节会在有可靠数据时补充。`,
    ));
  }
  return shell;
}

function relationshipSummary(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("相关记录", "Related Records"), section);
  if (section.availability === "available") {
    const count = typeof section.data?.relation_count === "number" ? section.data.relation_count : 0;
    shell.append(element(
      "p",
      undefined,
      count
        ? (isEn() ? `${count} related character, location, or event records indexed.` : `已收录 ${count} 条相关人物、地点或事件记录。`)
        : t("暂未收录关联记录。", "No related records indexed yet."),
    ));
  }
  return shell;
}

function craftingSummary(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("制作信息", "Crafting"), section);
  if (section.availability === "available") {
    const count = Array.isArray(section.data?.records) ? section.data.records.length : 0;
    shell.append(element(
      "p",
      undefined,
      count
        ? (isEn() ? `${count} crafting recipes indexed.` : `已收录 ${count} 条制作记录。`)
        : t("暂未收录制作方式。", "No crafting recipes indexed yet."),
    ));
  }
  return shell;
}

const SKILL_CLASSIFICATION_LABELS: Record<string, string> = {
  dedicated: "专属战技",
  shared: "通用战技",
  unresolved: "关系待确认",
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
  options: { compact?: boolean; allSections?: DetailSection[] } = {},
): HTMLElement {
  const card = element("article", options.compact ? "skill-card skill-card--compact" : "skill-card");
  card.id = `skill-${item.entity_id.split(":").at(-1) ?? "unknown"}`;
  const heading = element("div", "skill-card__heading");
  const title = element("h3");
  const names = displayEntryNames(item.name_zh, item.name_en);
  const link = element("a", undefined, names.primary || t("查看战技", "View skill"));
  link.href = canonicalSkillHref(item.canonical_target);
  title.append(link);
  const classLabel = isEn()
    ? (SKILL_CLASSIFICATION_LABELS_EN[item.classification] ?? "Skill")
    : (SKILL_CLASSIFICATION_LABELS[item.classification] ?? "战技");
  heading.append(
    title,
    element("span", "detail-tag", badge ?? classLabel),
  );
  card.append(heading);
  if (names.secondary) card.append(element("p", "entry-name-en", names.secondary));
  const resolvedDesc = resolveSkillDescription(item, options.allSections);
  if (resolvedDesc) {
    card.append(element("p", options.compact ? "detail-description skill-card__desc-compact" : "detail-description", resolvedDesc));
  }
  if (!options.compact
    && item.linked_weapons.length > 0
    && (item.linked_weapons.length > 1 || item.classification !== "dedicated")) {
    const weapons = element("div", "skill-weapons");
    weapons.append(element("h4", undefined, t("关联武器", "Linked Weapons")));
    const links = element("div", "detail-tag-list");
    for (const weapon of item.linked_weapons) {
      const weaponLink = element(
        "a",
        "detail-tag",
        localizedName(weapon.name_zh, weapon.name_en, "查看武器", "View weapon"),
      );
      weaponLink.href = entryHash(weapon.entity_id);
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
const CANDIDATE_PREVIEW_COUNT = 8;

function skill(section: DetailSection, entry: EntryIdentity, allSections?: DetailSection[]): HTMLElement {
  const shell = sectionShell(t("战技", "Skill"), section);
  if (section.availability !== "available") return shell;
  const items = (Array.isArray(section.data?.records) ? section.data.records : []) as SkillRecord[];
  const slot = record(section.data?.active_slot) as WeaponSkillSlot | null;
  if (slot) {
    const active = element("section", "skill-slot");
    const hiddenDefault = ["weapon", "shield", "ammo"].includes(entry.detail_kind) && noSkill(slot.active_skill);
    if (slot.active_skill && !hiddenDefault) {
      active.append(renderSkillCard(slot.active_skill, t("默认生效", "Default Active"), { allSections }));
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
      const shouldCollapse = replacements.length > COLLAPSE_CANDIDATES_THRESHOLD;
      const disclosure = element("details", "skill-candidates-disclosure");
      disclosure.open = !shouldCollapse;
      const summary = element("summary", "skill-candidates-summary");
      summary.append(
        element(
          "span",
          "skill-candidates-summary__title",
          isEn() ? `Compatible Ashes (${replacements.length})` : `兼容候选（${replacements.length}）`,
        ),
        element(
          "span",
          "muted skill-candidates-summary__hint",
          t("可替换默认槽位的战技", "Skills that can replace the default slot"),
        ),
      );
      disclosure.append(summary);

      const body = element("div", "skill-candidates-body");
      const list = element("div", "skill-list skill-list--compact");
      const cardEntries: { card: HTMLElement; searchKey: string }[] = [];
      for (const item of replacements) {
        const card = renderSkillCard(item, t("可替换候选", "Compatible"), { compact: true, allSections });
        const key = [item.name_zh, item.name_en, item.description, item.description_en]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        cardEntries.push({ card, searchKey: key });
        list.append(card);
      }

      if (shouldCollapse) {
        const filterRow = element("div", "skill-candidates-filter");
        const filterInput = element("input", "skill-candidates-filter__input");
        filterInput.type = "search";
        filterInput.placeholder = t("筛选兼容战灰/战技名称或效果…", "Filter compatible skills by name or effect…");
        filterInput.setAttribute("aria-label", t("筛选兼容战技", "Filter compatible skills"));
        const countStatus = element(
          "span",
          "muted skill-candidates-filter__count",
          isEn() ? `Showing ${replacements.length} / ${replacements.length}` : `显示 ${replacements.length} / ${replacements.length} 项`,
        );
        const emptyHint = element("p", "muted skill-candidates-filter__empty", t("没有匹配的兼容战技。", "No compatible skills match this filter."));
        emptyHint.hidden = true;
        filterInput.addEventListener("input", () => {
          const needle = filterInput.value.trim().toLowerCase();
          let shown = 0;
          for (const entryItem of cardEntries) {
            const matched = !needle || entryItem.searchKey.includes(needle);
            entryItem.card.hidden = !matched;
            if (matched) shown += 1;
          }
          countStatus.textContent = isEn()
            ? `Showing ${shown} / ${replacements.length}`
            : `显示 ${shown} / ${replacements.length} 项`;
          emptyHint.hidden = shown > 0;
        });
        filterRow.append(filterInput, countStatus);
        body.append(filterRow, emptyHint);
      }

      body.append(list);
      disclosure.append(body);
      candidates.append(disclosure);

      if (shouldCollapse) {
        const preview = element("div", "skill-candidates-preview");
        preview.setAttribute("aria-label", t("部分兼容战灰预览", "Preview of compatible skills"));
        const previewItems = replacements.slice(0, CANDIDATE_PREVIEW_COUNT);
        for (const item of previewItems) {
          const names = displayEntryNames(item.name_zh, item.name_en);
          const chip = element("button", "detail-tag skill-preview-chip", names.primary || t("查看战技", "View skill"));
          chip.type = "button";
          chip.addEventListener("click", () => {
            disclosure.open = true;
            const targetCard = cardEntries[replacements.indexOf(item)]?.card;
            if (targetCard) {
              const filter = disclosure.querySelector<HTMLInputElement>(".skill-candidates-filter__input");
              if (targetCard.hidden && filter) {
                filter.value = "";
                filter.dispatchEvent(new Event("input"));
              }
              targetCard.querySelector("a")?.focus({ preventScroll: true });
              targetCard.scrollIntoView?.({ block: "nearest" });
            }
          });
          preview.append(chip);
        }
        if (replacements.length > CANDIDATE_PREVIEW_COUNT) {
          const moreChip = element(
            "button",
            "detail-tag skill-preview-chip skill-preview-chip--more",
            isEn()
              ? `+${replacements.length - CANDIDATE_PREVIEW_COUNT} more · Expand`
              : `展开全部 ${replacements.length} 项 ▾`,
          );
          moreChip.type = "button";
          moreChip.addEventListener("click", () => {
            disclosure.open = true;
            disclosure.querySelector<HTMLInputElement>(".skill-candidates-filter__input")?.focus();
          });
          preview.append(moreChip);
        }
        const syncPreviewVisibility = (): void => {
          preview.hidden = disclosure.open;
        };
        disclosure.addEventListener("toggle", syncPreviewVisibility);
        syncPreviewVisibility();
        candidates.append(preview);
      }

      shell.append(candidates);
    }
    return shell;
  }
  if (!items.length) return shell;
  const list = element("div", "skill-list");
  for (const item of items) {
    list.append(renderSkillCard(item, undefined, { allSections }));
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
    const link = element("a", undefined, names.primary || t("查看详情", "View details"));
    link.href = entryHash(item.entity_id);
    row.append(link);
    if (names.secondary) {
      row.append(element("span", "muted", names.secondary));
    }
    list.append(row);
  }
  shell.append(list);
  return shell;
}

const QUEST_TRANSITION_LABELS: Record<string, string> = {
  normal: "后续步骤",
  optional: "可选分支",
  exclusive: "互斥分支",
  failure: "失败分支",
  terminal: "支线结束",
};

function questLink(link: QuestEntityLink): HTMLElement {
  const anchor = element(
    "a",
    "questline-link",
    localizedName(link.name_zh, link.name_en, "相关词条", "Related Entry"),
  );
  anchor.href = entryHash(link.entity_id);
  const alt = isEn() ? link.name_zh : link.name_en;
  if (alt && alt !== anchor.textContent) anchor.title = alt;
  return anchor;
}

function sourceLinks(parent: HTMLElement, sources: (string | null | undefined)[]): void {
  const urls = new Set<string>();
  for (const source of sources) {
    const url = publicSourceUrl(source);
    if (url) urls.add(url.href);
  }
  if (!urls.size) return;
  const disclosure = element("details", "questline-evidence");
  disclosure.append(element("summary", undefined, t("参考来源", "References")));
  for (const url of urls) {
    const link = element("a", "text-link", new URL(url).hostname);
    link.href = url;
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

function questTextBlock(parent: HTMLElement, title: string, value: string | null, className?: string, path = "", mentions: QuestMention[] = []): void {
  if (!value) return;
  const block = element("div", className ?? "questline-block");
  const textNode = element("p");
  textNode.append(questTextFragment(value, path, mentions));
  block.append(element("h4", undefined, title), textNode);
  parent.append(block);
}

function questSimpleList<T>(
  parent: HTMLElement,
  title: string,
  values: T[],
  render: (value: T) => HTMLElement | null,
): void {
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
}

function questConditionItem(condition: QuestConditionData, path = "", mentions: QuestMention[] = []): HTMLElement {
  const item = element("span");
  item.append(questTextFragment(
    questLocalized(condition.summary_zh, condition.summary_en) ?? t("暂无触发条件说明", "No trigger condition details"),
    path,
    mentions,
  ));
  item.className = "questline-list__text";
  return item;
}

function questStateItem(change: QuestStateChangeData, path = "", mentions: QuestMention[] = []): HTMLElement {
  const item = element("span");
  item.append(questTextFragment(
    questLocalized(change.summary_zh, change.summary_en) ?? t("暂无后续变化说明", "No state change details"),
    path,
    mentions,
  ));
  item.className = "questline-list__text";
  return item;
}

function questRewardItem(reward: QuestRewardData): HTMLElement {
  const item = element("span", "questline-list__text");
  const name = reward.mapping_status === "mapped" && reward.entity?.role === "reward"
    ? questLink(reward.entity)
    : element("span", undefined, questLocalized(reward.name_zh, reward.name_en) ?? t("暂无奖励名称", "Unnamed Reward"));
  item.append(name);
  if (reward.amount !== null && reward.amount !== undefined) item.append(element("span", "muted", ` × ${reward.amount}`));
  if (reward.mapping_status === "ambiguous") item.append(element("small", "muted", t(" · 同名物品待确认", " · Item match uncertain")));
  return item;
}

function questDialogueItem(dialogue: QuestDialogueLinkData): HTMLElement {
  const item = element("span", "questline-list__text");

  if (dialogue.speaker) {
    item.append(element("span", "muted", t(" · 说话者：", " · Speaker: ")), questLink(dialogue.speaker));
  }
  if (dialogue.listener_label) {
    item.append(element("span", "muted", isEn() ? ` · Listener: ${dialogue.listener_label}` : ` · 对话对象：${dialogue.listener_label}`));
  }
  if (dialogue.lines?.length || dialogue.choices?.length) {
    const body = element("details", "dialogue-text");
    const sceneSummary = dialogue.scene_title === "交谈选择" && isEn()
      ? "Dialogue Choices"
      : (dialogue.scene_title ?? t("查看对白与回复选项", "View Dialogue & Choices"));
    body.append(element("summary", undefined, sceneSummary));
    if (dialogue.scene_context) body.append(element("p", "muted", dialogue.scene_context));
    for (const line of dialogue.lines ?? []) body.append(element("p", undefined, line.text));
    for (const choice of dialogue.choices ?? []) {
      const branch = element("section", "dialogue-choice");
      branch.append(element("h5", undefined, isEn() ? `Player choice: ${choice.label}` : `玩家回复：${choice.label}`));
      if (choice.condition) branch.append(element("p", "muted", isEn() ? `Condition: ${choice.condition}` : `出现条件：${choice.condition}`));
      for (const line of choice.response) branch.append(element("p", undefined, line.text));
      branch.append(element("p", "muted", isEn() ? `Outcome: ${choice.effect}` : `后续影响：${choice.effect}`));
      if (choice.evidence_status !== "game_script") {
        branch.append(element("small", "muted", t("对话影响尚未核实脚本", "Dialogue effects are not script-verified")));
      }
      body.append(branch);
    }
    item.append(body);
  }
  return item;
}

function visibleBranches(stage: QuestStageData, stages: Map<string, QuestStageData>): QuestTransitionData[] {
  return stage.transitions.filter(edge => edge.from_stage_id === stage.stage_id && (
    edge.to_stage_id ? stages.has(edge.to_stage_id) : edge.transition_type === "terminal" && edge.to_stage_id == null
  ));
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

function questTransitionItem(transition: QuestTransitionData, entry: EntryIdentity, stages: Map<string, QuestStageData>): HTMLElement {
  const target = transition.to_stage_id ? stages.get(transition.to_stage_id) : undefined;
  const label = questLocalized(transition.label_zh, transition.label_en);
  const item = element("div", "quest-branch");
  item.dataset.kind = transition.transition_type;
  const transitionLabel = isEn()
    ? (QUEST_TRANSITION_LABELS_EN[transition.transition_type] ?? "Branch")
    : (QUEST_TRANSITION_LABELS[transition.transition_type] ?? "分支");
  item.append(element("span", "quest-branch__kind", transitionLabel));
  if (label) item.append(element("span", "quest-branch__action", label));
  else if (branchRisk(transition)) item.append(element("span", "muted", t("具体选择尚无记录", "The choice is not documented")));
  if (transition.condition_ids.length) {
    const from = stages.get(transition.from_stage_id);
    const summaries = transition.condition_ids.map(id => from?.conditions.find(value => value.condition_id === id))
      .map(condition => questLocalized(condition?.summary_zh, condition?.summary_en));
    for (const summary of new Set(summaries)) item.append(element("p", "muted", summary ?? t("暂无分支条件说明", "No branch condition details")));
  }
  if (target && target.stage_id !== transition.from_stage_id) {
    const title = questLocalized(target.title_zh, target.title_en) ?? t("下一阶段", "Next Stage");
    item.append(questStageLink(entry, target, `→ ${target.display_order}. ${title}`));
  } else if (target) {
    item.append(element("span", "muted", t("仍在当前步骤", "Stay on this step")));
  }
  return item;
}

export function renderQuestStage(
  stage: QuestStageData,
  entry: EntryIdentity,
  stages: Map<string, QuestStageData>,
  choices?: Set<QuestStageData>,
): HTMLElement {
  const step = element("li", "questline-stage");
  step.id = questStageAnchor(stage.stage_id);
  step.tabIndex = -1;
  const panel = element("details", "quest-step");
  const heading = element("summary", "questline-stage__heading");
  heading.id = `${step.id}-heading`;
  const title = questLocalized(stage.title_zh, stage.title_en) ?? t("未命名阶段", "Untitled Stage");
  const transitions = visibleBranches(stage, stages);
  const risk = transitions.some(branchRisk);
  heading.append(
    element("span", "quest-step__index", String(stage.display_order)),
    element("span", "quest-step__title", title),
  );
  if (risk) heading.append(element("span", "quest-step__risk", t("留意选择", "Decision")));
  const body = element("div", "quest-step__body");
  const card = element("div", "quest-step__content");
  body.append(card);
  panel.append(heading, body);
  panel.open = stages.values().next().value === stage;
  heading.addEventListener("click", event => {
    if (panel.open || !step.closest(".quest-reading")) return;
    event.preventDefault();
    activateQuestStage(step);
    step.scrollIntoView?.({ block: "start", behavior: "instant" });
  });
  panel.addEventListener("toggle", () => {
    if (panel.open) activateQuestStage(step);
  });
  step.append(panel);
  if (choices?.size) {
    const links = element("nav", "quest-step__choices");
    links.setAttribute("aria-label", t("关联选择", "Related choices"));
    for (const source of choices) {
      const sourceTitle = questLocalized(source.title_zh, source.title_en);
      const label = t(`← 查看第 ${source.display_order} 步的选择`, `← Choices at step ${source.display_order}`);
      links.append(questStageLink(entry, source, sourceTitle ? `${label} · ${sourceTitle}` : label));
    }
    card.append(links);
  }
  const shown = new Set<string>();
  const localized = (zh?: string | null, en?: string | null): [string | null, string] =>
    isEn()
      ? (questText(en) ? [questText(en), "en"] : [questText(zh), "zh"])
      : (questText(zh) ? [questText(zh), "zh"] : [questText(en), "en"]);
  const textBlock = (field: "next" | "recap" | "hint" | "warning", headingTitle: string): void => {
    const [blockText, language] = localized(stage[`${field}_zh`], stage[`${field}_en`]);
    // Exact duplicates only; warnings always remain in their explicit block.
    if (blockText && (field === "warning" || !shown.has(blockText.trim()))) {
      questTextBlock(card, headingTitle, blockText, field === "warning" ? "questline-block questline-block--warning" : undefined, `${field}_${language}`, stage.mentions);
      shown.add(blockText.trim());
    }
  };
  textBlock("next", t("步骤", "Step"));
  textBlock("warning", t("注意", "Warning"));
  questSimpleList(card, t("触发条件", "Trigger Conditions"), stage.conditions, (condition) => {
    const index = stage.conditions.indexOf(condition);
    const [condText, language] = localized(condition.summary_zh, condition.summary_en);
    // Guide instructions duplicate the main step; actual predicates are never hidden.
    if (condition.condition_type === "guide_instruction" && condText && shown.has(condText.trim())) return null;
    return questConditionItem(condition, `conditions.${index}.summary_${language}`, stage.mentions);
  });
  questSimpleList(card, t("本步地点", "Locations at this step"), stage.locations, questLink);
  questSimpleList(card, t("奖励", "Rewards"), stage.rewards, questRewardItem);
  textBlock("hint", t("补充", "Notes"));
  textBlock("recap", t("阶段回顾", "Stage Recap"));
  questSimpleList(card, t("相关对话", "Related Dialogue"), stage.dialogue_links, questDialogueItem);
  questSimpleList(card, t("状态变化", "State Changes"), stage.state_changes, (change) => {
    const index = stage.state_changes.indexOf(change);
    const [changeText, language] = localized(change.summary_zh, change.summary_en);
    if (change.state_type === "guide_outcome" && changeText && shown.has(changeText.trim())) return null;
    return questStateItem(change, `state_changes.${index}.summary_${language}`, stage.mentions);
  });
  const stageEvidence = [
    ...stage.field_evidence,
    ...stage.conditions.flatMap((item) => item.field_evidence),
    ...stage.state_changes.flatMap((item) => item.field_evidence),
    ...stage.rewards.flatMap((item) => item.field_evidence),
    ...stage.dialogue_links.flatMap((item) => item.field_evidence),
    ...transitions.flatMap((item) => item.field_evidence),
  ];
  const script = stage.script_verification_status;
  const hasScript = stageEvidence.some(item => item.level === "game_script"
    && item.source_refs?.some(ref => ref.kind !== "opinion" && ref.source_id));
  const hasGuide = stageEvidence.some(item => item.level === "guide" && item.source_refs?.length);
  const basis = script === "conflicted"
    ? t("资料存在分歧，触发条件待确认。", "Sources disagree about this step. Its triggers remain uncertain.")
    : hasScript && (script === "verified" || script === "partial")
      ? t("本步有脚本依据，未核实的条件仍需确认。", "Script evidence is available for this step. Some conditions may still need confirmation.")
      : hasGuide
        ? t("按攻略整理，尚未核实脚本触发条件。", "Guide-based instructions. Script triggers are unverified.")
        : t("资料来源不完整，触发条件待确认。", "Sources are incomplete. Triggers are unverified.");
  card.prepend(element("span", "quest-step__basis", basis));
  if (transitions.length) {
    const block = element("div", "questline-block quest-branches");
    block.append(element("h4", undefined, t("后续分支", "Next Branches")));
    if (risk) {
      const notes = [];
      const inferred = transitions.filter(branchRisk).some(edge => edge.field_evidence.some(item =>
        item.field_path === "transition_type" && item.level === "reviewed_derivation",
      ));
      if (inferred) notes.push(t("分支关系含推断。", "Some branches are inferred."));
      if (transitions.some(item => item.transition_type === "exclusive")) {
        notes.push(t("互斥选项可能使其他路线无法继续。", "Exclusive choices may close other paths."));
      }
      if (transitions.some(item => item.transition_type === "failure")) {
        notes.push(t("失败分支可能错过后续步骤或奖励。", "Failure may prevent later steps or rewards."));
      }
      notes.push(t("补救方式未单独核实。", "Recovery options have not been independently verified."));
      block.append(element("div", "quest-branches__notice", notes.join(isEn() ? " " : "")));
    }
    const list = element("ul", "questline-list");
    for (const transition of transitions) {
      const item = element("li");
      item.append(questTransitionItem(transition, entry, stages));
      list.append(item);
    }
    block.append(list);
    body.append(block);
  } else {
    card.append(element("span", "quest-step__basis", t("后续走向尚无记录。", "No follow-up step is documented.")));
  }
  sourceLinks(card, stageEvidence.flatMap((item: QuestEvidence) => (item.source_refs ?? []).map(source => source.url)));
  card.querySelectorAll<HTMLAnchorElement>("a.questline-link").forEach((link, index) => { link.id = `${step.id}-link-${index}`; });
  return step;
}

function questline(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell(t("角色支线", "Character Questline"), section);
  shell.classList.add("quest-reading");
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  const data = section.data as unknown as QuestlineData | null | undefined;
  if (!data) {
    shell.append(element("p", "muted", t("当前没有可展示的支线阶段。", "No questline stages available.")));
    return shell;
  }
  const heading = element("div", "questline-heading");
  heading.append(element("h3", undefined, questLocalized(data.name_zh, data.name_en) ?? t("未命名支线", "Untitled Questline")));
  heading.append(element("span", "detail-tag", data.scope === "dlc" ? t("黄金树幽影", "Shadow of the Erdtree") : t("基础游戏", "Base Game")));
  if (!isEn() && data.name_en && data.name_en !== data.name_zh) heading.append(element("p", "entry-name-en", data.name_en));
  shell.append(heading);
  if (data.characters.length) {
    const characters = element("div", "questline-related");
    characters.append(element("h4", undefined, t("相关人物", "Related Characters")));
    for (const character of data.characters) characters.append(questLink(character));
    shell.append(characters);
  }
  const stages = [...data.stages].sort((left, right) => left.display_order - right.display_order || left.stage_id.localeCompare(right.stage_id));
  if (stages.length) {
    const directory = element("nav", "questline-directory");
    directory.setAttribute("aria-label", t("支线阶段目录", "Quest stage directory"));
    const menu = element("details");
    menu.append(element("summary", undefined, t(`查看全部 ${stages.length} 步`, `Browse all steps (${stages.length})`)));
    const links = element("ol");
    for (const stage of stages) {
      const title = questLocalized(stage.title_zh, stage.title_en) ?? t("未命名阶段", "Untitled Stage");
      const link = questStageLink(entry, stage, `${stage.display_order}. ${title}`);
      if (stage === stages[0]) link.setAttribute("aria-current", "step");
      const item = element("li");
      item.append(link);
      links.append(item);
    }
    menu.append(links);
    directory.append(menu);
    shell.append(directory);
    const list = element("ol", "questline-stages");
    list.setAttribute("aria-label", t("支线阶段顺序", "Quest stage order"));
    const stagesById = new Map(stages.map((stage) => [stage.stage_id, stage]));
    const choices = new Map<string, Set<QuestStageData>>();
    for (const stage of stages) {
      for (const edge of visibleBranches(stage, stagesById)) {
        const target = edge.to_stage_id;
        if (!target || target === stage.stage_id || (!branchRisk(edge) && edge.transition_type !== "optional")) continue;
        if (!choices.has(target)) choices.set(target, new Set());
        choices.get(target)!.add(stage);
      }
    }
    for (const stage of stages) list.append(renderQuestStage(stage, entry, stagesById, choices.get(stage.stage_id)));
    shell.append(list);
    mountQuestFlow(shell, entry, data);
  } else {
    shell.append(element("p", "muted", t("当前只有流程名称，阶段内容尚未接入。", "Only the questline title is recorded; stage details are not yet available.")));
  }
  sourceLinks(shell, data.field_evidence.flatMap(item => (item.source_refs ?? []).map(source => source.url)));
  return shell;
}

function checkedEnemyRow(stat: EnemyStat, section: DetailSection): EnemyStat {
  const proof = stat.encounter;
  if (!proof) return stat;
  const version = section.context.game_version;
  const local = (sourceId: string) => stat.source_refs.some(ref => ref.source_id === sourceId
    && ref.kind !== "opinion" && ref.game_version === version);
  if (section.context.context === "pve" && version && proof.game_version === version
    && /^er:npc:[0-9]+$/.test(proof.member_id) && ["creature", "boss"].includes(proof.member_type)
    && local("local_original_game") && local("local_regulation")
    && ((proof.basis === "healthbar" && Number.isSafeInteger(proof.instance_count) && Number(proof.instance_count) > 0)
      || (proof.basis === "phase_record" && proof.member_type === "boss" && stat.phase
        && stat.variant_id === "phase:" + proof.member_id))) return stat;
  const clean = { ...stat };
  delete clean.encounter;
  return clean;
}

function enemyMemberName(stat: EnemyStat): string | undefined {
  const name = isEn() ? stat.encounter?.name_en : stat.encounter?.name_zh;
  if (typeof name !== "string" || /[<>\\/]|(?:^|\s)(?:er:|npc:|m\d+_)/i.test(name)) return;
  return name.trim() || undefined;
}

function enemySources(stat: EnemyStat, section: DetailSection): { node: HTMLElement; hasEvidence: boolean } {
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
      && source.game_version === section.context.game_version) {
      hasEvidence = true;
    }
    const name = local ?? (source.kind === "fact" ? url?.href : null);
    if (!name) continue;
    const version = source.game_version && /^\d+(?:\.\d+){1,3}$/.test(source.game_version)
      ? ` · v${source.game_version}` : "";
    const key = name + version;
    if (refs.has(key)) continue;
    refs.add(key);
    if (local) node.append(element("p", undefined, local + version));
    else if (url) {
      const link = element("a", "text-link", url.hostname + version);
      link.href = url.href;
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
      "已核对血条事件、敌人实例与基础参数。具体地点及触发条件尚未核实。",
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
  return { node, hasEvidence };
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
  if (proof?.instance_count && proof.instance_count > 1) notes.push(t(
    "多个实例共用这组参数，尚不能区分具体场次。",
    "Multiple instances share these stats. Separate encounters are unconfirmed.",
  ));
  const scope = [name && !title.includes(name) ? name : null, badge, conditions].filter(Boolean).join(" · ");
  return {
    ...enemyValues(stat, { title, scope, notes, sources: sources.node }, sources.hasEvidence, mechanicLabel),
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
  const label = phase ?? (boss ? t("阶段未标注", "Phase unspecified") : null);
  card.append(element("p", "enemy-scope", [label, conditions].filter(Boolean).join(" · ")));
  const base = element("dl", "detail-stat-grid enemy-base");
  for (const row of record.base.rows) {
    const title = row.key === "hp" && stat.hp_shared ? t("共用血量基础值", "Shared Base HP") : row.label;
    addDefinition(base, title, row.shown);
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
    for (const row of group.rows) addDefinition(values, row.label, row.shown);
    block.append(heading, values);
    for (const note of group.notes) block.append(element("p", "muted", note));
    card.append(block);
  }
  card.append(column.sources);
  return card;
}

function enemy(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const readable = section.availability === "available" || section.availability === "partial";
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
    selected.append(enemyCard(enemyRecord(stats[0]!, section, ""), boss));
    shell.append(selected);
    return shell;
  }
  const form = (index: number): string => t(`形态 ${index + 1}`, `Form ${index + 1}`);
  const dimensions: {
    label: string;
    key: (stat: EnemyStat, index: number) => string;
    caption: (rows: EnemyStat[], index: number) => string;
  }[] = [
    {
      label: t("记录依据", "Evidence"),
      key: stat => stat.encounter ? "bound" : "base",
      caption: rows => rows[0]!.encounter ? t("有血条记录", "Health bar linked") : t("仅基础参数", "Base stats only"),
    },
    {
      label: stats.some(row => row.phase) ? t("阶段与形态", "Phase / Form") : t("敌人记录", "Enemy record"),
      key: stat => stat.encounter?.member_id ?? "",
      caption: (rows, index) => {
        const row = rows[0]!;
        const name = enemyMemberName(row);
        const phase = enemyPhase(row);
        const title = phase || name || form(index);
        const repeated = stats.some(other => other.encounter && other.encounter.member_id !== row.encounter?.member_id
          && (enemyPhase(other) || enemyMemberName(other)) === title);
        return repeated ? [title, t("记录", "Record") + " " + (index + 1)].join(" · ") : title;
      },
    },
    {
      label: t("参数记录", "Stat record"),
      key: stat => JSON.stringify([...new Set(stat.regions)].sort()),
      caption: (rows, index) => {
        if (bound) return t("记录", "Record") + " " + (index + 1);
        const n = new Set(rows.map(row => row.phase)).size;
        const name = n > 1 ? t(`${n} 种形态`, `${n} forms`) : enemyPhase(rows[0]!);
        const encounter = rows[0]!.regions.length ? t(`记录 ${index + 1}`, `Record ${index + 1}`)
          : t("地点未核实", "Location unverified");
        return [encounter, name].filter(Boolean).join(" · ");
      },
    },
    {
      label: t("阶段与形态", "Phase / Form"),
      key: stat => stat.phase ?? "",
      caption: (rows, index) => enemyPhase(rows[0]!) ?? form(index),
    },
    { label: t("周目", "Cycle"), key: enemyCycle, caption: rows => enemyCycle(rows[0]!) },
    { label: t("参与条件", "Play mode"), key: enemyMode, caption: rows => enemyMode(rows[0]!) },
    { label: t("阶段与形态", "Phase / Form"), key: (_, index) => String(index), caption: (_, index) => form(index) },
  ];
  const titles = stats.map((stat, index) => enemyPhase(stat) || enemyMemberName(stat) || form(index));
  const records = new Map(stats.map((stat, index) => {
    const title = titles[index]!;
    const suffix = titles.indexOf(title) === titles.lastIndexOf(title) ? "" : t(" · 记录 ", " · Record ") + (index + 1);
    return [stat, enemyRecord(stat, section, title + suffix)];
  }));
  const pin = enemyPin(records.get(stats[0]!)!, selected, record => enemyCard(record, boss));
  // Rebuild only dependent selectors so an unavailable combination can never be selected.
  function choose(rows: EnemyStat[], depth: number): void {
    const dimension = dimensions[depth];
    if (rows.length === 1 || !dimension) {
      pin.show(records.get(rows[0]!)!);
      return;
    }
    const groups = new Map<string, EnemyStat[]>();
    rows.forEach((stat, index) => {
      const key = dimension.key(stat, index);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key)!.push(stat);
    });
    const choices = [...groups.values()];
    if (choices.length > 1) {
      const label = element("label", "enemy-control");
      const select = element("select");
      choices.forEach((group, index) => {
        const option = element("option", undefined, dimension.caption(group, index));
        option.value = String(index);
        select.append(option);
      });
      label.append(element("span", undefined, dimension.label), select);
      controls.append(label);
      select.addEventListener("change", () => {
        const group = choices[select.selectedIndex];
        if (!group) return;
        while (label.nextElementSibling) label.nextElementSibling.remove();
        choose(group, depth + 1);
      });
    }
    choose(choices[0]!, depth + 1);
  }
  choose(stats, 0);
  if (controls.childElementCount) shell.append(controls);
  shell.append(pin.bar, selected);
  return shell;
}

function unknown(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("其他资料", "Additional Information"), section);
  if (section.availability === "available") {
    shell.append(element(
      "p",
      "muted",
      t("这部分资料暂不能在当前页面安全展示，其他内容不受影响。", "This section cannot be safely rendered here; other content is unaffected."),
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

function geography(section: DetailSection, entry: EntryIdentity, _allSections?: DetailSection[], datasetId?: string): HTMLElement {
  const shell = sectionShell(t("地点与获取位置", "Locations & Map"), section);
  if (section.availability !== "available" && section.availability !== "partial") return shell;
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
  const labels: Record<string, string> = isEn()
    ? GEOGRAPHY_GROUP_LABELS_EN
    : { region: "所属地区", contains: "区域内地点", item: "这里的物品", location: "相关地点", quest: "相关人物支线", enemy: "这里的敌人" };
  const links = records(section.data?.links);
  for (const [relation, heading] of Object.entries(labels)) {
    const group = links.filter(link => link.relation === relation);
    if (!group.length) continue;
    const details = element("details", "geography-group");
    details.dataset.relation = relation;
    details.open = relation === "region" || relation === "location";
    details.append(element("summary", undefined, isEn() ? `${heading} (${group.length})` : `${heading}（${group.length}）`));
    const list = element("ul");
    for (const item of group) {
      const id = text(item.entity_id);
      const name = isEn() ? (text(item.name_en) ?? text(item.name)) : text(item.name);
      if (!id || !name) continue;
      const row = element("li");
      const link = element("a", "questline-link", name);
      link.href = entryHash(id);
      row.append(link);
      const original = text(item.note);
      const note = isEn() && original && containsHan(original) ? GEOGRAPHY_NOTES_EN[original] : original;
      if (note) row.append(element("small", "muted", note));
      list.append(row);
    }
    details.append(list);
    shell.append(details);
  }
  return shell;
}

export function renderSameNameConfigurations(peers: SameNameConfiguration[], selected: string): HTMLElement {
  const panel = element("details", "same-name-configurations");
  panel.open = true;
  panel.append(element("summary", undefined, isEn() ? `Same-Name Configurations (${peers.length})` : `同名装备配置（${peers.length}）`));
  const list = element("ul", "configuration-peers");
  for (const peer of peers) {
    const item = element("li");
    const link = element("a", "text-link", peer.name);
    link.href = entryHash(peer.entity_id);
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
        .map(([key, value]) => `${mechanicLabel(key)} ${typeof value === "number" ? Math.floor(value) : t("暂无数据", "N/A")}`)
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

const CLASS_STAT_LABELS: readonly [string, string][] = [
  ["vigor", "生命力"],
  ["mind", "集中力"],
  ["endurance", "耐力"],
  ["strength", "力气"],
  ["dexterity", "灵巧"],
  ["intelligence", "智力"],
  ["faith", "信仰"],
  ["arcane", "感应"],
];

function renderClassGearCard(title: string, items: Record<string, unknown>[]): HTMLElement {
  const card = element("div", "class-gear-card");
  card.append(element("h3", undefined, title));
  const list = element("ul", "class-gear-list");
  for (const item of items) {
    const li = element("li");
    const rawSlotLabel = text(item.slot_label);
    const slotKey = text(item.slot);
    const slotLabel = isEn()
      ? ((slotKey && CLASS_GEAR_SLOT_LABELS_EN[slotKey]) || (rawSlotLabel && CLASS_GEAR_SLOT_LABELS_EN[rawSlotLabel]) || rawSlotLabel)
      : rawSlotLabel;
    if (slotLabel) li.append(element("span", "class-gear-slot muted", slotLabel));
    const name = isEn()
      ? (text(item.name_en) ?? text(item.name) ?? "")
      : (text(item.name) ?? text(item.name_en) ?? "");
    const entityId = text(item.entity_id);
    if (entityId) {
      const link = element("a", "text-link class-guide-link", name);
      link.href = entryHash(entityId);
      li.append(link);
    } else {
      li.append(element("span", undefined, name));
    }
    const qty = typeof item.quantity === "number" && item.quantity > 1 ? ` ×${item.quantity}` : "";
    if (qty) li.append(element("span", "muted", qty));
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
    const link = element("a", "text-link class-guide-link", name);
    link.href = entryHash(entityId);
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
      const locLink = element("a", "text-link class-guide-link class-guide-loc-link", locText);
      locLink.href = entryHash(locId);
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
      const subLink = element("a", "class-guide-link class-guide-sublink", refName);
      subLink.href = entryHash(refId);
      subWrap.append(subLink);
    }
    li.append(subWrap);
  }
  return li;
}

function startingClass(section: DetailSection, _entry: EntryIdentity, _allSections?: DetailSection[], datasetId?: string): HTMLElement {
  const shell = sectionShell(t("职业属性与开局装备", "Starting Class Stats & Gear"), section);
  shell.classList.add("starting-class-section");
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  const data = section.data;
  if (!data) return shell;

  const summary = isEn() ? (text(data.summary_en) ?? text(data.summary)) : text(data.summary);
  if (summary) shell.append(element("p", "detail-description class-summary", summary));

  const level = typeof data.level === "number" ? data.level : null;
  const stats = record(data.stats) ?? {};
  const primarySet = new Set(Array.isArray(data.primary_stats) ? data.primary_stats.map(String) : []);
  const statGrid = element("dl", "detail-stat-grid class-stat-grid");
  if (level !== null) addDefinition(statGrid, t("初始等级", "Starting Level"), level);
  for (const [key, label] of CLASS_STAT_LABELS) {
    const value = stats[key];
    if (typeof value !== "number") continue;
    const item = element("div", `detail-stat${primarySet.has(key) ? " class-stat--primary" : ""}`);
    item.append(
      element("dt", undefined, isEn() ? (CLASS_STAT_LABELS_EN[key] ?? label) : label),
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
  if (weapons.length) gearGrid.append(renderClassGearCard(t("初始武器与盾牌", "Starting Weapons & Shields"), weapons));
  if (armors.length) gearGrid.append(renderClassGearCard(t("初始防具", "Starting Armor"), armors));
  if (spells.length || items.length) gearGrid.append(renderClassGearCard(t("初始法术与道具", "Starting Spells & Items"), [...spells, ...items]));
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
      details.append(element("summary", undefined, isEn() ? `Spell Rune Progression · ${runes.length} tiers` : `法术卢恩路线 · ${runes.length} 阶`));
      const ol = element("ol", "class-guide-list");
      runes.forEach((item, index) => ol.append(renderGuideItemRow(item, index)));
      details.append(ol);
      guidesWrap.append(details);
    }

    if (armorSets.length) {
      const details = element("details", "class-guide-disclosure");
      details.dataset.guideGroup = "armor_sets";
      details.append(element("summary", undefined, isEn() ? `Recommended Armor Sets · ${armorSets.length} sets` : `推荐防具套装 · ${armorSets.length} 套`));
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
      details.append(element("summary", undefined, isEn() ? `Recommended Weapons · ${recommendedWeapons.length} items` : `推荐武器清单 · ${recommendedWeapons.length} 件`));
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
        const link = element(
          "a",
          "text-link class-guide-link",
          idx === 0 ? t("职业之路纸条", "Class Path Note") : t("推荐武器纸条", "Recommended Weapons Note"),
        );
        link.href = entryHash(nid);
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

  const metaBar = element("div", "mechanic-meta");
  const mode = text(data.mode);
  if (mode && mode.toLowerCase() !== "standard") {
    const mapped = MECHANIC_MODE_LABELS[mode.toLowerCase()];
    const modeLabel = mapped ? (isEn() ? mapped[1] : mapped[0]) : mode;
    metaBar.append(element("span", "detail-tag", `${t("模式：", "Mode: ")}${modeLabel}`));
  }
  const evLevel = text(data.evidence_level);
  if (evLevel && MECHANIC_EVIDENCE_LABELS[evLevel]) {
    const [zh, en] = MECHANIC_EVIDENCE_LABELS[evLevel];
    metaBar.append(element("span", "detail-tag", isEn() ? en : zh));
  }
  const appliesTo = Array.isArray(data.applies_to)
    ? data.applies_to.map(text).filter((v): v is string => Boolean(v))
    : [];
  if (appliesTo.length) {
    metaBar.append(element("span", "muted mechanic-scope", `${t("适用范围：", "Applies to: ")}${appliesTo.join(isEn() ? ", " : "、")}`));
  }
  if (metaBar.childElementCount) shell.append(metaBar);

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
      if (title) li.append(element("strong", "mechanic-rule-title", title));
      if (trigger) li.append(element("p", "mechanic-rule-trigger", `${t("触发条件：", "Trigger: ")}${trigger}`));
      if (desc) li.append(element("p", "mechanic-rule-desc", desc));
      if (effect) li.append(element("p", "mechanic-rule-effect", `${t("效果：", "Effect: ")}${effect}`));
      if (Array.isArray(rule.exceptions)) {
        const exceptions = element("ul", "mechanic-list mechanic-rule-exceptions");
        for (const value of rule.exceptions) {
          if (typeof value === "string" && value.trim()) exceptions.append(element("li", undefined, value.trim()));
        }
        if (exceptions.childElementCount) {
          li.append(element("h4", "mechanic-rule-exceptions-title", t("例外", "Exceptions")), exceptions);
        }
      }
      if (li.childElementCount) list.append(li);
    }
    if (list.childElementCount) {
      shell.append(element("h3", "mechanic-subheading", t("规则与触发条件", "Rules & Triggers")), list);
    }
  }

  const thresholds = records(data.thresholds);
  if (thresholds.length) {
    shell.append(element("h3", "mechanic-subheading", t("数值与分界表", "Thresholds & Tiers")));
    const wrap = element("div", "dataset-diff-table-wrap");
    const table = element("table", "dataset-diff-table mechanic-threshold-table");
    const thead = element("thead");
    const headRow = element("tr");
    const columns = ([
      ["label", t("档位", "Tier")],
      ["range_display", t("区间 / 阈值", "Range / Threshold")],
      ["value_display", t("效果 / 数值", "Value / Effect")],
      ["note", t("说明", "Note")],
    ] as const).filter(([key]) => thresholds.some(row => text(row[key])));
    for (const [, title] of columns) headRow.append(element("th", undefined, title));
    thead.append(headRow);
    const tbody = element("tbody");
    for (const row of thresholds) {
      const tr = element("tr");
      for (const [key] of columns) tr.append(element("td", undefined, text(row[key]) ?? "—"));
      tbody.append(tr);
    }
    table.append(thead, tbody);
    wrap.append(table);
    shell.append(wrap);
  }

  const limitations = Array.isArray(data.limitations)
    ? data.limitations.map(text).filter((v): v is string => Boolean(v))
    : [];
  if (limitations.length) {
    shell.append(element("h3", "mechanic-subheading", t("限制与例外", "Limitations & Exceptions")));
    const ul = element("ul", "mechanic-list");
    for (const item of limitations) ul.append(element("li", undefined, item));
    shell.append(ul);
  }

  const vanillaComparison = text(data.vanilla_comparison);
  if (vanillaComparison) {
    shell.append(element("h3", "mechanic-subheading", t("原版对比", "Comparison vs. Base Game")));
    shell.append(element("p", "mechanic-comparison", vanillaComparison));
  }

  const globalImpacts = Array.isArray(data.global_impacts)
    ? data.global_impacts.map(text).filter((v): v is string => Boolean(v))
    : [];
  if (globalImpacts.length) {
    shell.append(element("h3", "mechanic-subheading", t("全局影响", "Global Impacts")));
    const ul = element("ul", "mechanic-list");
    for (const item of globalImpacts) ul.append(element("li", undefined, item));
    shell.append(ul);
  }

  const related = records(data.related_entities);
  if (related.length) {
    shell.append(element("h3", "mechanic-subheading", t("相关词条", "Related Entries")));
    const ul = element("ul", "mechanic-related-list");
    for (const item of related) {
      const entityId = text(item.entity_id);
      if (!entityId) continue;
      const names = displayEntryNames(text(item.name_zh), text(item.name_en));
      const li = element("li");
      const link = element("a", "text-link", names.primary || entityId);
      link.href = entryHash(entityId);
      li.append(link);
      const role = text(item.role);
      if (role) li.append(element("span", "muted", isEn() ? ` (${role})` : `（${role}）`));
      ul.append(li);
    }
    if (ul.childElementCount) shell.append(ul);
  }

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
  relationship_summary: relationshipSummary,
  evidence,
  crafting: craftingSummary,
  generic,
  skill,
  drops,
  questline,
  enemy,
};

export function renderDetailSection(
  section: DetailSection,
  entry: EntryIdentity,
  allSections?: DetailSection[],
  datasetId?: string,
): HTMLElement {
  const content = (SECTION_REGISTRY[section.kind] ?? unknown)(section, entry, allSections, datasetId);
  if (!["questline", "evidence", "dialogue_archive"].includes(section.kind)) return content;
  const disclosure = element("details", "detail-section detail-disclosure");
  disclosure.dataset.sectionKind = section.kind;
  const summaryTitle = section.kind === "questline"
    ? t("支线流程", "Questline")
    : section.kind === "dialogue_archive"
      ? t("人物对白", "Dialogue Archive")
      : t("资料来源", "Sources");
  disclosure.append(element("summary", undefined, summaryTitle));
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
  if (!["available", "partial"].includes(section.availability)) return true;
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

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
import { entryHash } from "../router";
import { DIFF_FIELD_LABELS_EN, isEn, MECHANIC_LABELS_EN, t } from "../i18n";
import { weaponTypeLabel } from "../search/catalog";
import { evidenceOwner, orderedEvidence, sourceGroup } from "./evidence-order";
import { questStageAnchor, questTextFragment } from "./quest-text";

type SectionRenderer = (section: DetailSection, entry: EntryIdentity) => HTMLElement;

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

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.map(record).filter((item): item is Record<string, unknown> => item !== null) : [];
}

function containsHan(value: string | null): boolean {
  return value !== null && /[\u3400-\u9fff]/u.test(value);
}

function text(value: unknown): string | null {
  if (typeof value === "string" && value.trim()) return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return null;
}

const AVAILABILITY_COPY = {
  empty: ["暂无支线资料", "当前词条没有关联的支线流程。"],
  restricted: ["当前资料范围未开放", "此部分支线资料未包含在当前可用的数据范围中。"],
  unavailable: ["支线资料不可用", "请稍后再试。"],
  error: ["支线资料读取失败", "支线区块暂时无法读取，其他词条资料不受影响。"],
  no_data: ["暂无资料", "资料库中还没有可靠内容；这里不会用 0 或猜测补齐。"],
  not_applicable: ["不适用于此词条", "这类词条不需要这部分资料。"],
  restricted_by_profile: ["当前资料范围未开放", "此部分未包含在当前可用的数据范围中。"],
  unsupported_version: ["所选版本不可用", "换一个游戏版本，或清除版本条件后再试。"],
} as const;

function unavailable(section: DetailSection): HTMLElement | null {
  if (section.availability === "available" || section.availability === "partial") return null;
  const copy = AVAILABILITY_COPY[section.availability] ?? ["暂不可用", "这部分资料目前无法展示。"];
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

function addDefinition(grid: HTMLElement, label: string, value: unknown, unit = ""): void {
  const shown = text(value);
  if (shown === null) return;
  const display = `${shown}${unit}`;
  const isMissing = shown === "暂无数据";
  const isZero = !isMissing && /^0(?:\.0+)?(?:\s*(?:%|点|FP|HP))?$/.test(display.trim());
  const item = element("div", `detail-stat${isMissing ? " detail-stat--missing" : isZero ? " detail-stat--zero" : ""}`);
  item.append(element("dt", undefined, label), element("dd", undefined, display));
  grid.append(item);
}

export const MECHANIC_LABELS: Record<string, string> = {
  physical: "物理", magic: "魔力", fire: "火", lightning: "雷", holy: "圣",
  strength: "力气", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
  str: "力气", dex: "灵巧", int: "智力", fai: "信仰", arc: "感应",
  bleed: "出血", blood_loss: "出血", frost: "冻伤", poison: "中毒", rot: "腐败", sleep: "催眠", madness: "发狂",
  scarlet_rot: "猩红腐败", death_blight: "死亡咒死", strike: "打击", slash: "斩击", pierce: "突刺",
};

const MECHANIC_ORDER = [
  "physical", "strike", "slash", "pierce", "magic", "fire", "lightning", "holy",
  "strength", "str", "dexterity", "dex", "intelligence", "int", "faith", "fai", "arcane", "arc",
  "bleed", "blood_loss", "frost", "poison", "scarlet_rot", "rot", "sleep", "madness", "death_blight",
];

function mechanicEntries<T>(value: Record<string, T>): [string, T][] {
  return Object.entries(value).sort(([left], [right]) => MECHANIC_ORDER.indexOf(left.toLowerCase()) - MECHANIC_ORDER.indexOf(right.toLowerCase()));
}

export const AFFINITY_LABELS: Record<string, string> = {
  standard: "普通", heavy: "厚重", keen: "锋利", quality: "优质", fire: "火焰",
  flame_art: "焰术", lightning: "雷电", sacred: "神圣", magic: "魔力", cold: "寒冷",
  poison: "毒", blood: "血", occult: "神秘",
};

const ITEM_DESCRIPTION_KINDS = new Set([
  "weapon", "ammo", "shield", "armor", "talisman", "sorcery", "incantation", "spell",
  "material", "consumable", "item", "ash_of_war", "spirit_ash",
]);

function addMap(grid: HTMLElement, value: unknown): number {
  const map = record(value);
  if (!map) return 0;
  let count = 0;
  for (const [key, item] of mechanicEntries(map)) {
    const label = MECHANIC_LABELS[key.toLowerCase()];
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

function displayGameVersion(value: string | null | undefined): string | null {
  const convergence = /^convergence-([0-9.]+)(?:\/regulation-[0-9]+)?$/.exec(value ?? "");
  if (convergence) return `法魂 ${convergence[1]}`;
  return /^\d+(?:\.\d+)+$/.test(value ?? "") ? value! : null;
}

export function statContext(stat: DetailStat, showVersion = false): string {
  const parts: string[] = [];
  const version = showVersion ? displayGameVersion(stat.game_version) : null;
  if (version) parts.push(`版本 ${version}`);
  if (stat.upgrade_level !== null && stat.upgrade_level !== undefined) parts.push(`+${stat.upgrade_level}`);
  if (stat.affinity) parts.push(AFFINITY_LABELS[stat.affinity] ?? stat.affinity);
  if (stat.context === "pve") parts.push("PVE");
  if (stat.context === "pvp") parts.push("PVP");
  return parts.join(" · ");
}

function equipmentGroup(parent: HTMLElement, title: string, value: Record<string, number | null> | null | undefined, unit = "", truncate = false): number {
  if (!value) return 0;
  const group = element("section", "mechanic-group");
  const grid = element("dl", "detail-stat-grid");
  for (const [key, amount] of mechanicEntries(value)) {
    const label = MECHANIC_LABELS[key];
    if (!label) continue;
    const shown = amount == null ? "暂无数据" : `${truncate ? Math.floor(amount) : Number(amount.toFixed(3))}${unit}`;
    addDefinition(grid, label, shown);
  }
  group.append(element("h4", undefined, title), grid);
  parent.append(group);
  return grid.childElementCount;
}

function renderMechanics(section: DetailSection, title: string): HTMLElement {
  const shell = sectionShell(title, section);
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  const stats = Array.isArray(section.data?.stats) ? section.data.stats as DetailStat[] : [];
  if (!stats.length) {
    shell.append(element("p", "muted", t("暂无数值。", "No stat records available.")));
    return shell;
  }
  const list = element("div", "mechanic-list");
  const showVersion = new Set(stats.map(stat => displayGameVersion(stat.game_version)).filter(Boolean)).size > 1;
  for (const stat of stats) {
    const card = element("article", "mechanic-card");
    const context = statContext(stat, showVersion);
    if (context || stats.length > 1) card.append(element("h3", undefined, context || t("基础数值", "Base Stats")));
    const grid = element("dl", "detail-stat-grid");
    addDefinition(grid, t("重量", "Weight"), stat.weight);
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
        mechanicCount += equipmentGroup(card, t("防御力", "Defense"), stat.defense);
        mechanicCount += equipmentGroup(card, t("伤害减伤率", "Damage Negation"), stat.damage_negation, "%");
        mechanicCount += equipmentGroup(card, t("异常抗性", "Resistances"), stat.resistances, isEn() ? "" : " 点");
        const poise = element("dl", "detail-stat-grid");
        addDefinition(poise, t("强韧度", "Poise"), stat.poise ?? t("暂无数据", "N/A"));
        card.append(poise);
        mechanicCount += poise.childElementCount;
      } else {
        mechanicCount += equipmentGroup(card, t("基础攻击力（不含属性加成）", "Base Attack Power (Excl. Scaling)"), stat.attack_power, "", true);
        mechanicCount += addMechanicGroup(card, t("能力需求", "Attribute Requirements"), stat.requirements);
        mechanicCount += equipmentGroup(card, t("能力补正系数", "Attribute Scaling"), stat.scaling_coefficients);
        mechanicCount += equipmentGroup(card, t("防御减伤率", "Guarded Damage Negation"), stat.guard_absorption, "%");
        const guard = element("dl", "detail-stat-grid");
        addDefinition(guard, t("防御强度", "Guard Boost"), stat.guard_boost == null ? t("暂无数据", "N/A") : Math.floor(stat.guard_boost));
        card.append(guard);
        mechanicCount += guard.childElementCount;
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
  shell.append(list);
  return shell;
}

export function hasItemDescription(section: DetailSection, entry: EntryIdentity): boolean {
  return ITEM_DESCRIPTION_KINDS.has(entry.detail_kind)
    && section.availability === "available"
    && Boolean((text(section.data?.description) ?? entry.description)?.trim());
}

function overview(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const isItemDescription = ITEM_DESCRIPTION_KINDS.has(entry.detail_kind);
  const shell = sectionShell(isItemDescription ? t("物品说明", "Description") : t("概览", "Overview"), section);
  if (section.availability !== "available") return shell;
  const description = text(section.data?.description) ?? entry.description ?? null;
  if (description) shell.append(element("p", "detail-description", description));
  if (isItemDescription) {
    if (!description) shell.append(element("p", "muted", "暂无说明文本。"));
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
  if (!description && !facts.length) shell.append(element("p", "muted", "这条资料暂时没有概览文字。"));
  return shell;
}

const ACQUISITION_LABELS: Record<string, string> = {
  pickup: "拾取", chest: "宝箱", merchant: "商人购买", enemy_drop: "敌人掉落",
  boss_reward: "首领奖励", remembrance_exchange: "追忆兑换", quest_reward: "任务奖励",
  crafting: "制作", starting_equipment: "初始装备", unknown: "获取线索",
  drop: "敌人掉落", purchase: "购买", reward: "奖励", quest: "任务获得", starting: "初始获得",
};
const ACQUISITION_INTERNAL = /^(?:(?:配置基础标价|地图中配置了物品拾取记录；|该掉落槽位配置数量).*|尚未核验|未确认|unmapped)$/i;

function acquisitionConditions(card: HTMLElement, label: string, value: unknown): void {
  const items = Array.isArray(value) ? value : value == null ? [] : [value];
  const list = element("ul", "acquisition-conditions");
  for (const item of items) {
    const mapping = record(item);
    const summary = mapping
      ? text(mapping.summary_zh) ?? text(mapping.summary) ?? text(mapping.description) ?? text(mapping.text)
        ?? (mapping.currency === "runes" && typeof mapping.quantity === "number" ? `${mapping.quantity} 卢恩` : null)
      : text(item);
    const target = text(mapping?.entity_id);
    const readable = summary && !ACQUISITION_INTERNAL.test(summary) ? summary : null;
    if (!readable && !target) continue;
    const line = element("li", undefined, readable ?? "");
    if (target) { const link = element("a", "text-link", "查看词条"); link.href = entryHash(target); line.append(" ", link); }
    list.append(line);
  }
  if (list.childElementCount) card.append(element("h4", undefined, label), list);
}

function usefulAcquisition(item: Record<string, unknown>): boolean {
  const conditions = [...records(item.prerequisites), ...records(item.requirements), ...(record(item.requirements) ? [record(item.requirements)!] : [])];
  const summaries = [...conditions.map(row => text(row.summary_zh) ?? text(row.summary) ?? ""),
    ...[item.prerequisites, item.requirements].flatMap(value => Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [])];
  if (summaries.some(summary => /商店条目配置；尚未确认|未绑定商店|未确认实际开放的商店/.test(summary))) return false;
  return Boolean(text(item.location) || text(item.location_zh) || text(item.region) || text(item.source_entity_id)
    || summaries.some(summary => summary && !ACQUISITION_INTERNAL.test(summary))
    || conditions.some(row => typeof row.entity_id === "string" || row.currency === "runes" && typeof row.quantity === "number"));
}

function acquisition(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("如何获得", "Acquisition"), section);
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  const guides = new Set<string>();
  const items = records(section.data?.records).filter(item => {
    if (!usefulAcquisition(item)) return false;
    const [condition] = records(item.prerequisites);
    if (condition?.mapping_status !== "in_game_guide" || !Array.isArray(item.prerequisites)
      || item.prerequisites.length !== 1 || item.requirements != null) return true;
    const sourceVersions = [...new Set(records(item.source_refs).map(source => text(source.game_version)).filter(Boolean))].sort();
    const key = JSON.stringify([item.acquisition_type, item.region_zh ?? item.region, item.location_zh ?? item.location,
      item.earliest_stage, item.source_entity_id, item.is_repeatable, item.game_version ?? sourceVersions, condition.summary_zh]);
    if (guides.has(key)) return false;
    guides.add(key);
    return true;
  });
  if (!items.length) {
    shell.append(element("p", "muted", "暂无获取方式。"));
    return shell;
  }
  const list = element("ol", items.length === 1 ? "acquisition-list acquisition-list--single" : "acquisition-list");
  // A source version is useful here only when it distinguishes the available methods.
  const versions = items.map(item => displayGameVersion(text(item.game_version))
    ?? records(item.source_refs).map(source => displayGameVersion(text(source.game_version))).find(Boolean));
  const showVersion = new Set(versions.filter(Boolean)).size > 1;
  for (const [index, item] of items.entries()) {
    const card = element("li", "acquisition-card");
    const kind = text(item.acquisition_type) ?? "unknown";
    card.append(element("strong", undefined, ACQUISITION_LABELS[kind] ?? "获取方式"));
    const originalRegion = text(item.region);
    const originalLocation = text(item.location);
    const region = text(item.region_zh) ?? originalRegion;
    const localizedLocation = text(item.location_zh)
      ?? (containsHan(originalLocation) ? originalLocation : null);
    const location = [...new Set([region, localizedLocation ?? originalLocation].filter(Boolean))].join(" · ");
    if (location) card.append(element("p", undefined, location));
    if (localizedLocation && originalLocation && originalLocation !== localizedLocation) {
      const original = element("details", "acquisition-original");
      original.append(
        element("summary", undefined, "英文地点"),
        element("p", "muted", [...new Set([originalRegion, originalLocation].filter(Boolean))].join(" · ")),
      );
      card.append(original);
    }
    const stage = text(item.earliest_stage);
    const stageNumber = stage?.match(/^er:quest:[^:]+:stage:s(\d+)$/)?.[1];
    const actor = text(item.source_entity_id);
    if (stageNumber && stage && actor) {
      const link = element("a", "text-link", `查看支线第 ${stageNumber} 阶段`);
      link.href = `${entryHash(actor)}?anchor=${encodeURIComponent(questStageAnchor(stage))}`;
      card.append(link);
    } else if (stage && !stage.startsWith("er:")) card.append(element("p", "muted", `最早阶段：${stage}`));
    acquisitionConditions(card, "前置条件", item.prerequisites);
    acquisitionConditions(card, "其他要求", item.requirements);
    const version = versions[index];
    if (showVersion && version) card.append(element("p", "muted", `版本 ${version}`));
    if (records(item.prerequisites).some(row => row.mapping_status === "in_game_guide")) {
      card.append(element("p", "muted", "来源：法魂职业指南"));
    }
    sourceLinks(card, records(item.source_refs).map(source => text(source.url)));
    if (item.is_repeatable === true) card.append(element("span", "detail-tag", "可重复获得"));
    if (item.is_repeatable === false) card.append(element("span", "detail-tag", "不可重复获得"));
    list.append(card);
  }
  shell.append(list);
  return shell;
}

function material(section: DetailSection): HTMLElement {
  const shell = sectionShell("物品用途", section);
  if (section.availability === "available") {
    const category = text(section.data?.category);
    shell.append(element("p", undefined, category ? `类别：${category}` : "用途资料仍在整理。"));
  }
  return shell;
}

function location(section: DetailSection): HTMLElement {
  const shell = sectionShell("地点说明", section);
  if (section.availability === "available") {
    shell.append(element("p", "detail-description", text(section.data?.description) ?? "地点说明仍在整理。"));
  }
  return shell;
}

function evidence(section: DetailSection): HTMLElement {
  const shell = sectionShell(t("依据与出处", "Sources & Evidence"), section);
  if (section.availability !== "available") return shell;
  const items = orderedEvidence(Array.isArray(section.data?.items) ? section.data.items as EvidenceItem[] : []);
  if (!items.length) {
    shell.append(element("p", "muted", "暂无可展开的证据摘录。"));
    return shell;
  }
  const createDisclosure = (item: EvidenceItem): HTMLDetailsElement => {
    const disclosure = element("details", "detail-evidence");
    disclosure.dataset.evidenceId = item.evidence_id;
    disclosure.dataset.language = item.language ?? "unknown";
    disclosure.append(element("summary", undefined, item.title ?? (item.text ? "查看证据摘录" : "查看结构化依据")));
    const metadata = element("div", "detail-evidence__meta");
    if (item.source_summary) metadata.append(element("span", "detail-tag", item.source_summary));
    if (item.upgrade_level !== undefined && item.upgrade_level !== null) metadata.append(element("span", "detail-tag", `强化 +${item.upgrade_level}`));
    const fullDialogue = item.complete_text === true || item.evidence_kind === "对话片段";
    if (fullDialogue) metadata.append(element("span", "detail-tag", "完整对话"));
    for (const label of (item.variant_labels ?? []).slice(0, 4)) {
      metadata.append(element("span", "detail-tag", label));
    }
    for (const related of item.related_entities ?? []) {
      const link = element("a", "detail-evidence__entity", related.name_zh ?? related.name_en ?? related.entity_id);
      link.href = entryHash(related.entity_id);
      link.title = related.name_en && related.name_zh ? related.name_en : related.role;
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
    const primary = siblings.find(({ candidate }) => candidate.language === "zh") ?? siblings[0];
    if (!primary) continue;
    grouped.add(primary.candidateIndex);
    const disclosure = createDisclosure(primary.candidate);
    const alternatives = siblings.filter(({ candidateIndex }) => candidateIndex !== primary.candidateIndex);
    for (const alternative of alternatives) {
      grouped.add(alternative.candidateIndex);
      const languages = createDisclosure(alternative.candidate);
      languages.className = "detail-evidence__languages";
      languages.querySelector("summary")!.textContent = alternative.candidate.language === "en" ? "查看英文原文" : "查看其他语言版本";
      disclosure.append(languages);
    }
    if (currentGroup !== sourceGroup(item)) {
      currentGroup = sourceGroup(item);
      groupList = element("section", "evidence-source-group");
      groupList.append(element("h3", undefined, currentGroup));
      list.append(groupList);
    }
    groupList.append(disclosure);
  }
  shell.append(list);
  return shell;
}

function generic(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell("基本资料", section);
  if (section.availability === "available") {
    shell.append(element("p", "muted", `${entry.name_zh ?? entry.name_en ?? "此词条"}目前以通用资料展示，更多细节会在有可靠数据时补充。`));
  }
  return shell;
}

function relationshipSummary(section: DetailSection): HTMLElement {
  const shell = sectionShell("相关记录", section);
  if (section.availability === "available") {
    const count = typeof section.data?.relation_count === "number" ? section.data.relation_count : 0;
    shell.append(element("p", undefined, count ? `已收录 ${count} 条相关人物、地点或事件记录。` : "暂未收录关联记录。"));
  }
  return shell;
}

function craftingSummary(section: DetailSection): HTMLElement {
  const shell = sectionShell("制作信息", section);
  if (section.availability === "available") {
    const count = Array.isArray(section.data?.records) ? section.data.records.length : 0;
    shell.append(element("p", undefined, count ? `已收录 ${count} 条制作记录。` : "暂未收录制作方式。"));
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

function renderSkillCard(item: SkillRecord, badge?: string): HTMLElement {
  const card = element("article", "skill-card");
  card.id = `skill-${item.entity_id.split(":").at(-1) ?? "unknown"}`;
  const heading = element("div", "skill-card__heading");
  const title = element("h3");
  const link = element("a", undefined, item.name_zh ?? item.name_en ?? item.entity_id);
  link.href = canonicalSkillHref(item.canonical_target);
  title.append(link);
  heading.append(
    title,
    element(
      "span",
      "detail-tag",
      badge ?? SKILL_CLASSIFICATION_LABELS[item.classification] ?? "战技",
    ),
  );
  card.append(heading);
  if (item.name_en && item.name_en !== item.name_zh) card.append(element("p", "entry-name-en", item.name_en));
  if (item.description) card.append(element("p", "detail-description", item.description));
  if (item.linked_weapons.length > 0
    && (item.linked_weapons.length > 1 || item.classification !== "dedicated")) {
    const weapons = element("div", "skill-weapons");
    weapons.append(element("h4", undefined, "关联武器"));
    const links = element("div", "detail-tag-list");
    for (const weapon of item.linked_weapons) {
      const weaponLink = element("a", "detail-tag", weapon.name_zh ?? weapon.name_en ?? weapon.entity_id);
      weaponLink.href = entryHash(weapon.entity_id);
      links.append(weaponLink);
    }
    weapons.append(links);
    card.append(weapons);
  }
  if (item.reference_values.length) {
    const reference = element("details", "skill-reference");
    reference.append(element("summary", undefined, "参考战斗数值（玩家整理）"));
    const first = item.reference_values[0]!;
    reference.append(element("p", "muted", [displayGameVersion(first.game_version), first.source_credit].filter(Boolean).join(" · ")));
    for (const row of item.reference_values) {
      const grid = element("dl", "detail-stat-grid");
      addDefinition(grid, "动作阶段", row.action_label);
      addDefinition(grid, "FP 消耗", row.fp_cost_display);
      addDefinition(grid, "韧体", row.poise_display);
      addDefinition(grid, "攻击倍率/基础攻击力", row.attack_display);
      addDefinition(grid, "特殊加成", row.special_modifier_display);
      addDefinition(grid, "削韧", row.stance_damage_display);
      addDefinition(grid, "伤害类型", row.damage_type_display);
      addDefinition(grid, "备注", row.notes);
      reference.append(grid);
    }
    card.append(reference);
  }
  return card;
}

function noSkill(item: { name_zh?: unknown; name_en?: unknown } | null | undefined): boolean {
  return item?.name_zh === "无战技" || item?.name_en === "No Skill";
}

function skill(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell("战技", section);
  if (section.availability !== "available") return shell;
  const items = (Array.isArray(section.data?.records) ? section.data.records : []) as SkillRecord[];
  const slot = record(section.data?.active_slot) as WeaponSkillSlot | null;
  if (slot) {
    const active = element("section", "skill-slot");
    const hiddenDefault = ["weapon", "shield", "ammo"].includes(entry.detail_kind) && noSkill(slot.active_skill);
    if (slot.active_skill && !hiddenDefault) active.append(renderSkillCard(slot.active_skill, "默认生效"));
    else if (!hiddenDefault) active.append(element("p", "muted", "当前没有可确认的默认战技。"));
    if (!hiddenDefault && slot.state === "unresolved") {
      active.append(element("p", "detail-availability detail-availability--unavailable", "战技兼容类别尚未解析，未推测候选。"));
    } else if (!hiddenDefault && !slot.is_replaceable) {
      active.append(element("p", "muted", "此武器的默认战技不可替换。"));
    }
    if (active.childElementCount) shell.append(active);
    const replacements = slot.compatible_candidates.filter(item => !hiddenDefault || !noSkill(item));
    if (replacements.length) {
      const candidates = element("section", "skill-candidates");
      candidates.append(
        element("h3", undefined, `兼容候选（${replacements.length}）`),
        element("p", "muted", "可替换默认槽位的战技"),
      );
      const list = element("div", "skill-list");
      for (const item of replacements) list.append(renderSkillCard(item, "可替换候选"));
      candidates.append(list);
      shell.append(candidates);
    }
    return shell;
  }
  if (!items.length) return shell;
  const list = element("div", "skill-list");
  for (const item of items) {
    list.append(renderSkillCard(item));
  }
  shell.append(list);
  return shell;
}

function drops(section: DetailSection): HTMLElement {
  const data = section.data as unknown as DropRelationData | null | undefined;
  const title = data?.direction === "creature_to_items"
    ? "可能掉落以下物品"
    : "可能由以下生物掉落";
  const shell = sectionShell(title, section);
  if (section.availability !== "available" || !data?.entities.length) return shell;
  const list = element("ul", "drop-relation-list");
  for (const item of data.entities) {
    const row = element("li", "drop-relation-item");
    const link = element("a", undefined, item.name_zh ?? item.name_en ?? item.entity_id);
    link.href = entryHash(item.entity_id);
    row.append(link);
    if (item.name_en && item.name_en !== item.name_zh) {
      row.append(element("span", "muted", item.name_en));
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
  const anchor = element("a", "questline-link", link.name_zh ?? link.name_en ?? "相关词条");
  anchor.href = entryHash(link.entity_id);
  if (link.name_en && link.name_en !== link.name_zh) anchor.title = link.name_en;
  return anchor;
}

function sourceLinks(parent: HTMLElement, sources: (string | null | undefined)[]): void {
  const urls = new Set<string>();
  for (const source of sources) {
    try {
      const url = new URL(source ?? "");
      if (url.protocol === "https:" && !url.username && !url.password) urls.add(url.href);
    } catch { /* Only readable web sources belong in the page. */ }
  }
  if (!urls.size) return;
  const disclosure = element("details", "questline-evidence");
  disclosure.append(element("summary", undefined, "参考来源"));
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
  return questText(zh) ?? questText(en);
}

function questTextBlock(parent: HTMLElement, title: string, value: string | null, className?: string, path = "", mentions: QuestMention[] = []): void {
  if (!value) return;
  const block = element("div", className ?? "questline-block");
  const text = element("p");
  text.append(questTextFragment(value, path, mentions));
  block.append(element("h4", undefined, title), text);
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
  item.append(questTextFragment(questLocalized(condition.summary_zh, condition.summary_en) ?? "暂无触发条件说明", path, mentions));
  item.className = "questline-list__text";
  return item;
}

function questStateItem(change: QuestStateChangeData, path = "", mentions: QuestMention[] = []): HTMLElement {
  const item = element("span");
  item.append(questTextFragment(questLocalized(change.summary_zh, change.summary_en) ?? "暂无后续变化说明", path, mentions));
  item.className = "questline-list__text";
  return item;
}

function questRewardItem(reward: QuestRewardData): HTMLElement {
  const item = element("span", "questline-list__text");
  const name = reward.entity ? questLink(reward.entity) : element("span", undefined, questLocalized(reward.name_zh, reward.name_en) ?? "暂无奖励名称");
  item.append(name);
  if (reward.amount !== null && reward.amount !== undefined) item.append(element("span", "muted", ` × ${reward.amount}`));
  return item;
}

function questDialogueItem(dialogue: QuestDialogueLinkData): HTMLElement {
  const item = element("span", "questline-list__text");

  if (dialogue.speaker) {
    item.append(element("span", "muted", " · 说话者："), questLink(dialogue.speaker));
  }
  if (dialogue.listener_label) item.append(element("span", "muted", ` · 对话对象：${dialogue.listener_label}`));
  if (dialogue.lines?.length || dialogue.choices?.length) {
    const body = element("details", "dialogue-text");
    body.append(element("summary", undefined, dialogue.scene_title ?? "查看对白与回复选项"));
    if (dialogue.scene_context) body.append(element("p", "muted", dialogue.scene_context));
    for (const line of dialogue.lines ?? []) body.append(element("p", undefined, line.text));
    for (const choice of dialogue.choices ?? []) {
      const branch = element("section", "dialogue-choice");
      branch.append(element("h5", undefined, `玩家回复：${choice.label}`));
      if (choice.condition) branch.append(element("p", "muted", `出现条件：${choice.condition}`));
      for (const line of choice.response) branch.append(element("p", undefined, line.text));
      branch.append(element("p", "muted", `后续影响：${choice.effect}`));
      body.append(branch);
    }
    item.append(body);
  }
  return item;
}

function questTransitionItem(transition: QuestTransitionData, entry: EntryIdentity, stages: Map<string, QuestStageData>): HTMLElement | null {
  const target = transition.to_stage_id ? stages.get(transition.to_stage_id) : undefined;
  const label = questLocalized(transition.label_zh, transition.label_en);
  if (!target && !label && !transition.condition_ids.length) return null;
  const item = element("span", "questline-list__text");
  item.append(element("span", "detail-tag", QUEST_TRANSITION_LABELS[transition.transition_type] ?? "分支"));
  if (label) item.append(element("span", undefined, ` ${label}`));
  if (target) {
    const link = element("a", "questline-stage-link", ` → ${questLocalized(target.title_zh, target.title_en) ?? "下一阶段"}`);
    link.dataset.questAnchor = questStageAnchor(target.stage_id);
    link.href = `${entryHash(entry.entity_id)}?anchor=${encodeURIComponent(link.dataset.questAnchor)}`;
    item.append(link);
  }
  if (transition.condition_ids.length) {
    const from = stages.get(transition.from_stage_id);
    const summaries = transition.condition_ids.map(id => from?.conditions.find(value => value.condition_id === id))
      .map(condition => questLocalized(condition?.summary_zh, condition?.summary_en));
    for (const summary of new Set(summaries)) item.append(element("p", "muted", summary ?? "暂无分支条件说明"));
  }
  return item;
}

export function renderQuestStage(stage: QuestStageData, entry: EntryIdentity, stages: Map<string, QuestStageData>): HTMLElement {
  const card = element("li", "questline-stage");
  card.id = questStageAnchor(stage.stage_id);
  card.tabIndex = -1;
  const heading = element("div", "questline-stage__heading");
  const title = questLocalized(stage.title_zh, stage.title_en) ?? "未命名阶段";
  heading.append(element("h3", undefined, `${stage.display_order}. ${title}`));
  card.append(heading);
  const shown = new Set<string>();
  const localized = (zh?: string | null, en?: string | null): [string | null, string] => [questLocalized(zh, en), questText(zh) ? "zh" : "en"];
  const textBlock = (field: "next" | "recap" | "hint" | "warning", title: string): void => {
    const [text, language] = localized(stage[`${field}_zh`], stage[`${field}_en`]);
    // Exact duplicates only; warnings always remain in their explicit block.
    if (text && (field === "warning" || !shown.has(text.trim()))) {
      questTextBlock(card, title, text, field === "warning" ? "questline-block questline-block--warning" : undefined, `${field}_${language}`, stage.mentions);
      shown.add(text.trim());
    }
  };
  textBlock("next", "步骤");
  textBlock("recap", "阶段回顾");
  textBlock("hint", "补充");
  textBlock("warning", "注意");
  questSimpleList(card, "触发条件", stage.conditions, (condition) => {
    const index = stage.conditions.indexOf(condition);
    const [text, language] = localized(condition.summary_zh, condition.summary_en);
    // Guide instructions duplicate the main step; actual predicates are never hidden.
    if (condition.condition_type === "guide_instruction" && text && shown.has(text.trim())) return null;
    return questConditionItem(condition, `conditions.${index}.summary_${language}`, stage.mentions);
  });
  questSimpleList(card, "地点", stage.locations, questLink);
  questSimpleList(card, "相关对话", stage.dialogue_links, questDialogueItem);
  questSimpleList(card, "状态变化", stage.state_changes, (change) => {
    const index = stage.state_changes.indexOf(change);
    const [text, language] = localized(change.summary_zh, change.summary_en);
    if (change.state_type === "guide_outcome" && text && shown.has(text.trim())) return null;
    return questStateItem(change, `state_changes.${index}.summary_${language}`, stage.mentions);
  });
  questSimpleList(card, "奖励", stage.rewards, questRewardItem);
  questSimpleList(card, "后续分支", stage.transitions, (transition) => questTransitionItem(transition, entry, stages));
  const evidence = [
    ...stage.field_evidence,
    ...stage.conditions.flatMap((item) => item.field_evidence),
    ...stage.state_changes.flatMap((item) => item.field_evidence),
    ...stage.rewards.flatMap((item) => item.field_evidence),
    ...stage.dialogue_links.flatMap((item) => item.field_evidence),
    ...stage.transitions.flatMap((item) => item.field_evidence),
  ];
  sourceLinks(card, evidence.flatMap((item: QuestEvidence) => (item.source_refs ?? []).map(source => source.url)));
  card.querySelectorAll<HTMLAnchorElement>("a.questline-link").forEach((link, index) => { link.id = `${card.id}-link-${index}`; });
  return card;
}

function questline(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const shell = sectionShell("角色支线", section);
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  const data = section.data as unknown as QuestlineData | null | undefined;
  if (!data) {
    shell.append(element("p", "muted", "当前没有可展示的支线阶段。"));
    return shell;
  }
  const heading = element("div", "questline-heading");
  heading.append(element("h3", undefined, questLocalized(data.name_zh, data.name_en) ?? "未命名支线"));
  heading.append(element("span", "detail-tag", data.scope === "dlc" ? "黄金树幽影" : "基础游戏"));
  if (data.name_en && data.name_en !== data.name_zh) heading.append(element("p", "entry-name-en", data.name_en));
  shell.append(heading);
  if (data.characters.length) {
    const characters = element("div", "questline-related");
    characters.append(element("h4", undefined, "相关人物"));
    for (const character of data.characters) characters.append(questLink(character));
    shell.append(characters);
  }
  const stages = [...data.stages].sort((left, right) => left.display_order - right.display_order || left.stage_id.localeCompare(right.stage_id));
  if (stages.length) {
    const directory = element("nav", "questline-directory");
    directory.setAttribute("aria-label", "支线阶段目录");
    directory.append(element("h4", undefined, "阶段目录"));
    const links = element("ol");
    for (const stage of stages) {
      const link = element("a", "questline-stage-link", `${stage.display_order}. ${questLocalized(stage.title_zh, stage.title_en) ?? "未命名阶段"}`);
      link.dataset.questAnchor = questStageAnchor(stage.stage_id);
      link.href = `${entryHash(entry.entity_id)}?anchor=${encodeURIComponent(link.dataset.questAnchor)}`;
      const item = element("li");
      item.append(link);
      links.append(item);
    }
    directory.append(links);
    shell.append(directory);
    const list = element("ol", "questline-stages");
    list.setAttribute("aria-label", "支线阶段顺序");
    const stagesById = new Map(stages.map((stage) => [stage.stage_id, stage]));
    for (const stage of stages) list.append(renderQuestStage(stage, entry, stagesById));
    shell.append(list);
  } else {
    shell.append(element("p", "muted", "当前只有流程名称，阶段内容尚未接入。"));
  }
  sourceLinks(shell, data.field_evidence.flatMap(item => (item.source_refs ?? []).map(source => source.url)));
  return shell;
}

function enemy(section: DetailSection): HTMLElement {
  const shell = sectionShell("Boss 与敌人数值", section);
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  if (section.data?.projection_version !== "p10-enemy-v1") {
    shell.append(element("p", "muted", "当前敌人数值版本暂不能展示。"));
    return shell;
  }
  const stats = Array.isArray(section.data.stats) ? section.data.stats as EnemyStat[] : [];
  if (!stats.length) return shell;
  const phaseLabels: Record<string, string> = {
    boss_phase_1: "第一阶段", boss_phase_2: "第二阶段", beast_clergyman: "野兽祭司",
    black_blade: "黑剑", blade_of_miquella: "第一阶段 · 米凯拉的锋刃", goddess_of_rot: "第二阶段 · 腐败女神",
    first_elden_lord_phase_1: "第一阶段 · 葛孚雷", hoarah_loux: "第二阶段 · 荷莱·露",
    first_elden_lord_phase_2: "黄金幻影 · 葛孚雷",
  };
  const selected = element("div", "mechanic-list");
  const show = (stat: EnemyStat): void => {
    const card = element("article", "mechanic-card");
    const grid = element("dl", "detail-stat-grid");
    addDefinition(grid, stat.hp_shared ? "共用血量基础值" : "基础血量", stat.hp ?? "暂无数据", stat.hp === null ? "" : " HP");
    addDefinition(grid, "基础架势", stat.stance ?? "暂无数据", stat.stance === null ? "" : " 点");
    card.append(grid);
    if (stat.hp_shared) card.append(element("p", "muted", "两个阶段共用血条，此值不是进入该阶段时的剩余血量。"));
    equipmentGroup(card, "伤害减伤", stat.damage_negation, "%");
    const resistance = element("section", "mechanic-group");
    resistance.append(element("h4", undefined, "基础异常抗性阈值"));
    const thresholds = element("dl", "detail-stat-grid");
    for (const [key, value] of Object.entries(stat.resistances)) {
      if (!MECHANIC_LABELS[key]) continue;
      const shown = value.state === "immune" ? "免疫" : value.state === "unknown" || value.threshold === null ? "暂无数据" : `${value.threshold} 点`;
      addDefinition(thresholds, MECHANIC_LABELS[key], shown);
    }
    resistance.append(thresholds, element("p", "muted", "数值 999 保留为阈值；免疫状态需要单独依据。"));
    card.append(resistance);
    selected.replaceChildren(card);
  };
  if (stats.length > 1) {
    const label = element("label", "detail-condition");
    label.append(element("span", undefined, "阶段与形态"));
    const select = element("select");
    stats.forEach((stat, index) => {
      const option = element("option", undefined, stat.phase && phaseLabels[stat.phase] ? phaseLabels[stat.phase] : `形态 ${index + 1}`);
      option.value = String(index);
      select.append(option);
    });
    select.addEventListener("change", () => {
      const stat = stats[Number(select.value)];
      if (stat) show(stat);
    });
    label.append(select);
    shell.append(label);
  }
  shell.append(selected);
  show(stats[0]!);
  return shell;
}

function unknown(section: DetailSection): HTMLElement {
  const shell = sectionShell("其他资料", section);
  if (section.availability === "available") {
    shell.append(element("p", "muted", "这部分资料暂不能在当前页面安全展示，其他内容不受影响。"));
  }
  return shell;
}


function dialogueArchive(section: DetailSection): HTMLElement {
  const shell = sectionShell("人物对白", section);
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
    details.append(element("p", "muted", `${dialogue.speaker?.name_zh ?? dialogue.speaker?.name_en ?? "说话者待确认"} → ${dialogue.listener_label ?? "交谈对象待确认"}`));
    for (const line of dialogue.lines ?? []) details.append(element("p", "dialogue-line", line.text));
  }
  shell.append(list);
  return shell;
}

function biography(section: DetailSection): HTMLElement {
  const shell = sectionShell("人物介绍", section);
  for (const paragraph of Array.isArray(section.data?.paragraphs) ? section.data.paragraphs : []) {
    if (typeof paragraph === "string") shell.append(element("p", "detail-description", paragraph));
  }
  const excerpts = records(section.data?.excerpts);
  if (excerpts.length) {
    const details = element("details", "biography-excerpts");
    details.open = !Array.isArray(section.data?.paragraphs) || !section.data.paragraphs.length;
    details.append(element("summary", undefined, "游戏原文中的人物记述"));
    for (const excerpt of excerpts) {
      const quote = element("blockquote");
      quote.append(element("p", undefined, text(excerpt.text) ?? ""), element("cite", "muted", text(excerpt.title) ?? "游戏文本"));
      details.append(quote);
    }
    shell.append(details);
  }
  return shell;
}

function geography(section: DetailSection): HTMLElement {
  const shell = sectionShell("地点与获取位置", section);
  const coverage = text(section.data?.coverage_note);
  if (coverage && section.source_refs.some(source => source.source_id.startsWith("convergence:"))) {
    shell.append(element("p", "muted geography-coverage", coverage));
  }
  const mapImages = records(section.data?.map_images);
  const legacyImage = record(section.data?.map_image);
  if (legacyImage) mapImages.push(legacyImage);
  for (const mapImage of mapImages) {
    const imageUri = text(mapImage.data_uri);
    if (!imageUri || imageUri.length > 2_000_000 || !/^data:image\/(?:png|webp);base64,[A-Za-z0-9+/=]+$/.test(imageUri)) continue;
    const figure = element("figure", "location-map");
    const frame = element("div", "location-map__frame");
    const image = element("img");
    image.src = imageUri;
    image.alt = text(mapImage?.alt) ?? "原版游戏地图位置参考";
    image.loading = "lazy";
    const pin = element("span", "location-map__pin");
    pin.setAttribute("aria-hidden", "true");
    frame.append(image, pin);
    figure.append(frame, element("figcaption", "muted", (text(mapImage?.caption)?.split(" · ")[0] ?? "地点位置") + " · 红圈标记位置"));
    shell.append(figure);
  }
  const labels: Record<string, string> = { region: "所属地区", contains: "区域内地点", item: "这里的物品", location: "相关地点", quest: "相关人物支线", enemy: "这里的敌人" };
  const links = records(section.data?.links);
  for (const [relation, heading] of Object.entries(labels)) {
    const group = links.filter(link => link.relation === relation);
    if (!group.length) continue;
    const details = element("details", "geography-group");
    details.dataset.relation = relation;
    details.open = relation === "region" || relation === "location";
    details.append(element("summary", undefined, `${heading}（${group.length}）`));
    const list = element("ul");
    for (const item of group) {
      const id = text(item.entity_id), name = text(item.name);
      if (!id || !name) continue;
      const row = element("li");
      const link = element("a", "questline-link", name);
      link.href = entryHash(id);
      row.append(link);
      const note = text(item.note);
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
  panel.append(element("summary", undefined, `同名装备配置（${peers.length}）`));
  const list = element("ul", "configuration-peers");
  for (const peer of peers) {
    const item = element("li");
    const link = element("a", "text-link", peer.name);
    link.href = entryHash(peer.entity_id);
    if (peer.entity_id === selected) { link.setAttribute("aria-current", "page"); link.textContent += "（当前）"; }
    item.append(link, element("span", "muted", [weaponTypeLabel(peer.hint.weapon_type), peer.hint.weight == null ? "" : `重量 ${peer.hint.weight}`].filter(Boolean).join(" · ")));
    const values = peer.stat?.attack_power ?? peer.stat?.damage_types;
    const attack = values ? Object.entries(values).filter(([key]) => key in MECHANIC_LABELS)
      .map(([key, value]) => `${MECHANIC_LABELS[key]} ${typeof value === "number" ? Math.floor(value) : "暂无数据"}`).join(" / ") : "暂无数据";
    item.append(element("p", "configuration-peer-values", `基础攻击：${attack}`));
    const buildup = Object.entries(peer.stat?.status_buildup ?? {})
      .filter(([key, value]) => MECHANIC_LABELS[key] && typeof value === "number" && value > 0)
      .map(([key, value]) => `${MECHANIC_LABELS[key]} ${value}`);
    if (buildup.length) item.append(element("p", "configuration-peer-values", `异常累积：${buildup.join(" / ")}`));
    const requirements = record(peer.stat?.requirements);
    if (requirements) item.append(element("p", "configuration-peer-values", `能力需求：${Object.entries(requirements)
      .filter(([key]) => key in MECHANIC_LABELS).map(([key, value]) => `${MECHANIC_LABELS[key]} ${value ?? "暂无数据"}`).join(" / ")}`));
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
    const slotLabel = text(item.slot_label);
    if (slotLabel) li.append(element("span", "class-gear-slot muted", slotLabel));
    const name = text(item.name) ?? "";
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
  const name = text(item.name) ?? "";
  const entityId = text(item.entity_id);
  const linkedEntities = records(item.linked_entities).filter(ref => text(ref.entity_id) && text(ref.name));
  if (entityId) {
    const link = element("a", "text-link class-guide-link", name);
    link.href = entryHash(entityId);
    nameWrap.append(link);
  } else {
    nameWrap.append(element("span", undefined, name));
  }
  li.append(nameWrap);
  const locText = text(item.location_text);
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
      const refName = text(ref.name)!;
      const subLink = element("a", "class-guide-link class-guide-sublink", refName);
      subLink.href = entryHash(refId);
      subWrap.append(subLink);
    }
    li.append(subWrap);
  }
  return li;
}

function startingClass(section: DetailSection): HTMLElement {
  const shell = sectionShell("职业属性与开局装备", section);
  shell.classList.add("starting-class-section");
  if (section.availability !== "available" && section.availability !== "partial") return shell;
  const data = section.data;
  if (!data) return shell;

  const summary = text(data.summary);
  if (summary) shell.append(element("p", "detail-description class-summary", summary));

  const level = typeof data.level === "number" ? data.level : null;
  const stats = record(data.stats) ?? {};
  const primarySet = new Set(Array.isArray(data.primary_stats) ? data.primary_stats.map(String) : []);
  const statGrid = element("dl", "detail-stat-grid class-stat-grid");
  if (level !== null) addDefinition(statGrid, "初始等级", level);
  for (const [key, label] of CLASS_STAT_LABELS) {
    const value = stats[key];
    if (typeof value !== "number") continue;
    const item = element("div", `detail-stat${primarySet.has(key) ? " class-stat--primary" : ""}`);
    item.append(element("dt", undefined, label), element("dd", undefined, String(value)));
    statGrid.append(item);
  }
  if (statGrid.childElementCount) shell.append(statGrid);

  const equipment = records(data.starting_equipment);
  const spells = records(data.starting_spells);
  const items = records(data.starting_items);
  const weapons = equipment.filter(row => ["right_hand", "right_hand_2", "left_hand", "left_hand_2", "ammo"].includes(String(row.slot ?? "")));
  const armors = equipment.filter(row => ["helm", "chest", "gauntlets", "legs"].includes(String(row.slot ?? "")));
  const gearGrid = element("div", "class-gear-grid");
  if (weapons.length) gearGrid.append(renderClassGearCard("初始武器与盾牌", weapons));
  if (armors.length) gearGrid.append(renderClassGearCard("初始防具", armors));
  if (spells.length || items.length) gearGrid.append(renderClassGearCard("初始法术与道具", [...spells, ...items]));
  if (gearGrid.childElementCount) shell.append(gearGrid);

  const runes = records(data.spell_runes);
  const armorSets = records(data.armor_sets);
  const recommendedWeapons = records(data.recommended_weapons);

  if (runes.length || armorSets.length || recommendedWeapons.length) {
    const guidesWrap = element("div", "class-guides");
    guidesWrap.append(element("h3", "class-guides-heading", "法魂职业导引（按推图顺序，按需展开）"));

    if (runes.length) {
      const details = element("details", "class-guide-disclosure");
      details.dataset.guideGroup = "spell_runes";
      details.append(element("summary", undefined, `法术卢恩路线 · ${runes.length} 阶`));
      const ol = element("ol", "class-guide-list");
      runes.forEach((item, index) => ol.append(renderGuideItemRow(item, index)));
      details.append(ol);
      guidesWrap.append(details);
    }

    if (armorSets.length) {
      const details = element("details", "class-guide-disclosure");
      details.dataset.guideGroup = "armor_sets";
      details.append(element("summary", undefined, `推荐防具套装 · ${armorSets.length} 套`));
      const groupsWrap = element("div", "class-armor-groups");
      for (const group of armorSets) {
        const groupItems = records(group.items);
        if (!groupItems.length) continue;
        const title = text(group.title);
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
      details.append(element("summary", undefined, `推荐武器清单 · ${recommendedWeapons.length} 件`));
      const ol = element("ol", "class-guide-list");
      recommendedWeapons.forEach((item, index) => ol.append(renderGuideItemRow(item, index)));
      details.append(ol);
      guidesWrap.append(details);
    }

    const noteIds = Array.isArray(data.guide_note_ids) ? data.guide_note_ids.map(String).filter(Boolean) : [];
    if (noteIds.length) {
      const foot = element("p", "muted class-guide-sources");
      foot.append("原始纸条：");
      noteIds.forEach((nid, idx) => {
        if (idx > 0) foot.append(" · ");
        const link = element("a", "text-link class-guide-link", idx === 0 ? "职业之路纸条" : "推荐武器纸条");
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
  const data = section.data;
  const items = records(data?.diff_items);
  const isVanillaSide = text(data?.dataset_id) === "eldenring";
  const title = isVanillaSide
    ? (isEn() ? `Diff vs. Convergence Mod · ${items.length} changes` : `与法魂 Mod 差异对照 · ${items.length} 项改动`)
    : (isEn() ? `Diff vs. Base Game · ${items.length} changes` : `与原版差异对照 · ${items.length} 项改动`);
  const shell = sectionShell(title, section);
  if (!data || !items.length) return shell;
  const tableWrap = element("div", "dataset-diff-table-wrap");
  const table = element("table", "dataset-diff-table");
  const thead = element("thead");
  const headRow = element("tr");
  for (const heading of isEn() ? ["Field", "Base Game", "Convergence Mod", "Delta"] : ["字段", "游戏原版", "法魂 Mod", "变化"]) {
    headRow.append(element("th", undefined, heading));
  }
  thead.append(headRow);
  const tbody = element("tbody");
  for (const item of items) {
    const tr = element("tr");
    const unit = text(item.unit) ?? "";
    const formatCell = (value: unknown): string => {
      if (value === null || value === undefined || value === "") return "—";
      if (typeof value === "number") return `${value}${unit}`;
      return String(value);
    };
    const fieldKey = text(item.field) ?? "";
    const fieldLabel = isEn()
      ? (DIFF_FIELD_LABELS_EN[fieldKey] ?? MECHANIC_LABELS_EN[fieldKey] ?? text(item.label) ?? fieldKey)
      : (text(item.label) ?? fieldKey);
    tr.append(
      element("td", "diff-col-field", fieldLabel),
      element("td", "diff-col-val", formatCell(item.vanilla_value)),
      element("td", "diff-col-val", formatCell(item.mod_value)),
      element("td", "diff-col-delta", text(item.delta) ?? "—"),
    );
    tbody.append(tr);
  }
  table.append(thead, tbody);
  tableWrap.append(table);
  shell.append(tableWrap);
  const note = text(data.coverage_note);
  if (note) shell.append(element("p", "muted dataset-diff-note", note));
  return shell;
}

const SECTION_REGISTRY: Record<string, SectionRenderer> = {
  dialogue_archive: dialogueArchive,
  biography,
  geography,
  starting_class: startingClass,
  dataset_diff: datasetDiff,
  overview,
  acquisition,
  weapon: (section) => renderMechanics(section, t("武器数值", "Weapon Stats")),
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

export function renderDetailSection(section: DetailSection, entry: EntryIdentity): HTMLElement {
  const content = (SECTION_REGISTRY[section.kind] ?? unknown)(section, entry);
  if (!["questline", "evidence", "dialogue_archive", "dataset_diff"].includes(section.kind)) return content;
  const disclosure = element("details", `detail-section detail-disclosure${section.kind === "dataset_diff" ? " dataset-diff-disclosure" : ""}`);
  disclosure.dataset.sectionKind = section.kind;
  const summaryTitle = section.kind === "dataset_diff"
    ? (content.querySelector("h2")?.textContent ?? t("与原版差异对照", "Mod Diff"))
    : section.kind === "questline"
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

export function hasDetailContent(section: DetailSection, entry: EntryIdentity): boolean {
  if (["no_data", "not_applicable", "empty"].includes(section.availability)) return false;
  if (!["available", "partial"].includes(section.availability)) return true;
  const data = section.data;
  if (!data) return false;
  if (section.kind === "dataset_diff") return records(data.diff_items).length > 0;
  if (section.kind === "starting_class") return typeof data.level === "number";
  if (section.kind === "acquisition") return records(data.records).some(usefulAcquisition);
  if (section.kind === "geography") return [data.links, data.positions, data.map_images].some(value => Array.isArray(value) && value.length > 0) || Boolean(data.map_image);
  if (section.kind === "material") return Boolean(text(data.category) && !["material", "item", "consumable"].includes(String(data.category)));
  if (section.kind === "location") return Boolean(text(data.description));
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

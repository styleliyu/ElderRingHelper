import type { AnswerEvidence } from "../api/types";
import { ACQUISITION_LABELS_EN, isEn, localizeAffinity, STAT_FILTER_LABELS_EN, t } from "../i18n";
import { LABELS as CATALOG_LABELS } from "../search/catalog";
import { STAT_LABELS } from "../search/filters";

export function sourceLabel(item: AnswerEvidence): string {
  switch (item.evidence_type) {
    case "acquisition": return t("获取方式", "How to obtain");
    case "stat": return t("数值资料", "Stats");
    case "location": return t("地点说明", "Location description");
    case "npc_dialogue": return t("对话片段", "Dialogue excerpt");
    case "world_text": return t("游戏内文本", "In-game text");
    case "entity_name": case "alias": return t("词条名称", "Entry name");
    case "relation": case "relationship": return t("关联资料", "Related entries");
  }
  switch (item.evidence_kind) {
    case "获取方式": return t("获取方式", "How to obtain");
    case "物品说明": return t("物品说明", "Item description");
    case "人物说明": return t("人物说明", "Character profile");
    case "地点说明": return t("地点说明", "Location description");
    case "对话片段": return t("对话片段", "Dialogue excerpt");
    case "游戏内文本": return t("游戏内文本", "In-game text");
    case "结构化数值": return t("数值资料", "Stats");
    case "reviewed_summary": return t("资料摘要", "Summary");
    default: return item.text ? t("资料摘录", "Excerpt") : t("词条资料", "Entry data");
  }
}

type Fact = Record<string, unknown>;

function displayText(value: unknown): value is string {
  return typeof value === "string" && Boolean(value.trim()) &&
    !/^(?:er:|unknown$|[a-z]+:\/|\/)|\\/iu.test(value.trim());
}

function stats(fact: Fact): string {
  const values: string[] = [];
  for (const [key, label] of Object.entries(isEn() ? STAT_FILTER_LABELS_EN : STAT_LABELS)) {
    const measured = key.split(".").reduce<unknown>((row, part) =>
      row && typeof row === "object" ? (row as Fact)[part] : undefined, fact);
    const value = fact.field === key ? fact.value : measured;
    if (typeof value !== "number" || !Number.isFinite(value)) continue;
    const unit = fact.field === key && typeof fact.unit === "string" ? fact.unit.trim() : "";
    if (unit && !/^[%\p{L}]{1,12}$/u.test(unit)) continue;
    values.push(`${label} ${value}${unit}`);
  }
  if (!values.length) return "";
  const axes: string[] = [];
  if (fact.context === "pve" || fact.context === "pvp") axes.push(fact.context === "pve" ? "PvE" : "PvP");
  if (fact.context === "shared") axes.push(t("通用", "Shared"));
  if (displayText(fact.affinity)) axes.push(localizeAffinity(fact.affinity));
  if (typeof fact.upgrade_level === "number") axes.push(`+${fact.upgrade_level}`);
  return [axes.filter(Boolean).join(" · "), values.join(" · ")].filter(Boolean).join("\n");
}

function acquisition(fact: Fact): string {
  const kind = fact.acquisition_type;
  const parts: string[] = [];
  if (typeof kind === "string" && Object.hasOwn(ACQUISITION_LABELS_EN, kind)) {
    const label = (isEn() ? ACQUISITION_LABELS_EN : CATALOG_LABELS)[kind];
    if (label) parts.push(label);
  }
  for (const value of [fact.region, fact.location, fact.source_entity]) {
    if (displayText(value)) parts.push(value.trim());
  }
  return [...new Set(parts)].join(" · ");
}

export function sourceText(item: AnswerEvidence): string {
  if (item.text?.trim()) return item.text;
  const fact = item.structured_fact;
  const brief = fact && (item.evidence_type === "stat" ? stats(fact)
    : item.evidence_type === "acquisition" ? acquisition(fact) : "");
  return brief || t("此条记录没有可展示的原文。", "This record has no excerpt to display.");
}

import type { Locale } from "../i18n";
import { ownsEntry } from "../search/multi-icon-source";

export interface ReadingMention {
  id: string;
  text: string;
  language: "zh" | "en";
  start: number;
  field?: { label: string; sha256: string };
}

export interface MentionSource {
  id: string;
  name: string;
  name_en: string | null;
  entity_type: string;
  field_label?: string;
}

export interface ReadingMentions {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  availability: "available" | "empty" | "no_data";
  outgoing: ReadingMention[];
  incoming: { total: number; items: MentionSource[]; next_cursor: string | null };
}

function present(value: unknown): value is string {
  return typeof value === "string" && Boolean(value.trim());
}

function fieldLabel(value: unknown): value is string {
  return present(value) && value === value.trim() && [...value].length <= 64 && !/[\u0000-\u001f\u007f]/u.test(value);
}

const chapterLibraries = new Set(["eldenring", "convergence", "the-hollow-throne"]);
function chapterLabel(dataset: string, label: string, type?: string) {
  if (!chapterLibraries.has(dataset)) return false;
  if (["人物介绍", "游戏原文"].includes(label)) {
    return type === undefined || ["character", "npc", "boss", "creature"].includes(type);
  }
  return ["机制说明", "规则说明", "规则效果"].includes(label) && (type === undefined || type === "mechanic");
}

export function matchesReadingMentions(
  value: unknown, datasetId: string, entityId: string, buildId: string, limit: number, cursor?: string, lang?: Locale,
): value is ReadingMentions {
  const data = value as ReadingMentions | null;
  if (!data || data.dataset_id !== datasetId || data.build_id !== buildId || data.entity_id !== entityId
    || !["available", "empty", "no_data"].includes(data.availability) || !data.incoming
    || !Array.isArray(data.outgoing) || data.outgoing.length > 64) return false;
  const { total, items, next_cursor: next } = data.incoming;
  const owned = (id: string) => !lang || ownsEntry(datasetId, id, id.split(":")[1] ?? "");
  if (datasetId.endsWith("-guide") !== Boolean(lang) || !owned(entityId)) return false;
  const realTarget = (id: unknown) => present(id) && id !== entityId && id === id.trim() && id.length <= 256 && owned(id);
  if (!Number.isSafeInteger(total) || total < 0 || !Array.isArray(items) || items.length > Math.min(total, limit)
    || (items.length > 0) !== (total > 0)
    || (next !== null && (!present(next) || next.length > 2048 || next === cursor || total <= items.length))
    || (!cursor && (next === null) !== (items.length === total))
    || (data.availability === "available") !== (total > 0 || data.outgoing.length > 0)) return false;
  return items.every(item => item && realTarget(item.id) && present(item.name)
    && (item.name_en === null || typeof item.name_en === "string") && present(item.entity_type)
    && (item.field_label === undefined || (lang ? fieldLabel(item.field_label)
      : chapterLabel(datasetId, item.field_label, item.entity_type))))
    && new Set(items.map(item => item.id)).size === items.length
    && data.outgoing.every(link => link && realTarget(link.id) && present(link.text)
      && (lang ? link.language === lang : ["zh", "en"].includes(link.language))
      && (link.field === undefined || ((lang ? fieldLabel(link.field?.label)
        : link.language === "zh" && chapterLabel(datasetId, link.field?.label))
        && typeof link.field.sha256 === "string" && /^[0-9a-f]{64}$/.test(link.field.sha256)))
      && Number.isSafeInteger(link.start) && link.start >= 0)
    && new Set(data.outgoing.map(link => link.language + "/" + link.id)).size === data.outgoing.length;
}

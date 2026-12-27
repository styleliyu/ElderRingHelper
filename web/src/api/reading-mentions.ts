export interface ReadingMention {
  id: string;
  text: string;
  language: "zh" | "en";
  start: number;
}

export interface MentionSource {
  id: string;
  name: string;
  name_en: string | null;
  entity_type: string;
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

export function matchesReadingMentions(
  value: unknown, datasetId: string, entityId: string, buildId: string, limit: number, cursor?: string,
): value is ReadingMentions {
  const data = value as ReadingMentions | null;
  if (!data || data.dataset_id !== datasetId || data.build_id !== buildId || data.entity_id !== entityId
    || !["available", "empty", "no_data"].includes(data.availability) || !data.incoming
    || !Array.isArray(data.outgoing) || data.outgoing.length > 64) return false;
  const { total, items, next_cursor: next } = data.incoming;
  const realTarget = (id: unknown) => present(id) && id !== entityId && id === id.trim() && id.length <= 256;
  if (!Number.isSafeInteger(total) || total < 0 || !Array.isArray(items) || items.length > Math.min(total, limit)
    || (items.length > 0) !== (total > 0)
    || (next !== null && (!present(next) || next.length > 2048 || next === cursor || total <= items.length))
    || (!cursor && (next === null) !== (items.length === total))
    || (data.availability === "available") !== (total > 0 || data.outgoing.length > 0)) return false;
  return items.every(item => item && realTarget(item.id) && present(item.name)
    && (item.name_en === null || typeof item.name_en === "string") && present(item.entity_type))
    && new Set(items.map(item => item.id)).size === items.length
    && data.outgoing.every(link => link && realTarget(link.id) && present(link.text)
      && ["zh", "en"].includes(link.language) && Number.isSafeInteger(link.start) && link.start >= 0)
    && new Set(data.outgoing.map(link => link.language + "/" + link.id)).size === data.outgoing.length;
}

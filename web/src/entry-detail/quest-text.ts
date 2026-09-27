import type { QuestMention } from "../api/types";
import { entryHash } from "../router";

/** Preserve exact text and use code points, never HTML or UTF-16 offsets. */
export function questTextFragment(text: string, path: string, mentions: QuestMention[] = []): DocumentFragment {
  const result = document.createDocumentFragment();
  const points = Array.from(text);
  const spans = mentions.filter((item) => item.field_path === path).sort((a, b) => a.start - b.start);
  let cursor = 0;
  for (const mention of spans) {
    if (mention.mapping_status !== "mapped" || !mention.entity_id || !/^(?:er|demo):[^:]+:.+$/.test(mention.entity_id)
        || !mention.evidence_ids?.length || !Number.isInteger(mention.start) || !Number.isInteger(mention.end)
        || mention.start < cursor || mention.end <= mention.start || mention.end > points.length
        || points.slice(mention.start, mention.end).join("") !== mention.label) continue;
    if (spans.some((other) => other !== mention && other.start < mention.end && mention.start < other.end)) continue;
    result.append(document.createTextNode(points.slice(cursor, mention.start).join("")));
    const link = document.createElement("a");
    link.className = "questline-link";
    link.href = entryHash(mention.entity_id);
    link.textContent = mention.label;
    result.append(link);
    cursor = mention.end;
  }
  result.append(document.createTextNode(points.slice(cursor).join("")));
  return result;
}

export function questStageAnchor(stageId: string): string {
  return `quest-stage-${stageId}`;
}

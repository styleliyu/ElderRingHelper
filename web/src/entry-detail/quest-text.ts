import { textLink } from "../dom";
import type { QuestMention } from "../api/types";
import { entryHash } from "../router";

/** Validate offsets against the original code points before formatting unlinked text. */
export function questTextFragment(
  text: string, path: string, mentions: QuestMention[] = [], format?: (part: string) => string,
): DocumentFragment {
  const result = document.createDocumentFragment();
  const points = Array.from(text);
  const spans = mentions.filter((item) => item.field_path === path).sort((a, b) => a.start - b.start);
  const plain = (part: string) => document.createTextNode(format ? format(part) : part);
  let cursor = 0;
  for (const mention of spans) {
    if (mention.mapping_status !== "mapped" || !mention.entity_id || !/^(?:er|demo):[^:]+:.+$/.test(mention.entity_id)
        || !mention.evidence_ids?.length || !Number.isInteger(mention.start) || !Number.isInteger(mention.end)
        || mention.start < cursor || mention.end <= mention.start || mention.end > points.length
        || points.slice(mention.start, mention.end).join("") !== mention.label) continue;
    if (spans.some((other) => other !== mention && other.start < mention.end && mention.start < other.end)) continue;
    result.append(plain(points.slice(cursor, mention.start).join("")));
    const link = textLink(entryHash(mention.entity_id), mention.label, "questline-link");
    if (/^(?:next|hint|warning|recap)_(?:zh|en)$/.test(path)
        && /^er:(?:weapon|protector|accessory|goods|gem):[0-9]+$/.test(mention.entity_id)) {
      link.dataset.questItemMention = mention.entity_id;
    }
    result.append(link);
    cursor = mention.end;
  }
  result.append(plain(points.slice(cursor).join("")));
  return result;
}

export function questStageAnchor(stageId: string): string {
  return `quest-stage-${stageId}`;
}

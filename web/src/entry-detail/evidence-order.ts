import type { EvidenceItem } from "../api/types";
import { isEn, SOURCE_GROUP_LABELS_EN } from "../i18n";

export const SOURCE_GROUPS = ["游戏文本", "物品说明", "结构化数值", "攻略流程", "其他", "未归属"] as const;

export function sourceGroupLabel(group: string): string {
  return isEn() ? (SOURCE_GROUP_LABELS_EN[group] ?? group) : group;
}

export function evidenceOwner(item: EvidenceItem): string | null {
  // Absence in an old response may use explicit roles; a new explicit null
  // means the server could not establish ownership.
  if (item.owner_entity_id !== undefined) return item.owner_entity_id;
  return item.related_entities?.find((entity) => ["当前词条", "证据所属词条"].includes(entity.role))?.entity_id ?? null;
}

export function sourceGroup(item: EvidenceItem): string {
  if (!evidenceOwner(item)) return "未归属";
  const kind = item.evidence_kind ?? "";
  if (["物品说明", "人物说明"].includes(kind)) return "物品说明";
  if (item.evidence_type === "stat" || /数值|参数/.test(kind)) return "结构化数值";
  if (/guide|quest/i.test(item.evidence_type) || /攻略|流程/.test(kind)) return "攻略流程";
  if (/游戏.*文本|对话/.test(kind)) return "游戏文本";
  return "其他";
}

function stable(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(stable).join(",")}]`;
  if (value && typeof value === "object") return `{${Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => `${JSON.stringify(key)}:${stable(item)}`).join(",")}}`;
  return JSON.stringify(value) ?? "null";
}

export function orderedEvidence(items: EvidenceItem[]): EvidenceItem[] {
  const unique = new Map<string, EvidenceItem>();
  // Only exact duplicate records disappear. Same text or ID with another
  // source/context is not sufficient proof of duplicate evidence.
  for (const item of items) unique.set(stable(item), item);
  const compare = (a: string, b: string): number => a.localeCompare(b, "zh-CN", { numeric: true });
  return [...unique.values()].sort((a, b) =>
    SOURCE_GROUPS.indexOf(sourceGroup(a) as typeof SOURCE_GROUPS[number]) - SOURCE_GROUPS.indexOf(sourceGroup(b) as typeof SOURCE_GROUPS[number])
    || compare(a.series_id ?? evidenceOwner(a) ?? "", b.series_id ?? evidenceOwner(b) ?? "")
    || compare(a.game_version ?? "", b.game_version ?? "")
    || (a.upgrade_level ?? Number.MAX_SAFE_INTEGER) - (b.upgrade_level ?? Number.MAX_SAFE_INTEGER)
    || compare(evidenceOwner(a) ?? "", evidenceOwner(b) ?? "")
    || compare(a.evidence_id, b.evidence_id),
  );
}

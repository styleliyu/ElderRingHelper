import type { QuestChoiceGroup, QuestChoiceTopic, RemembranceGroup, RemembranceTopic } from "../api/wiki-topics";
import { aliasKey, entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, localizedName, t } from "../i18n";
import type { QuestRecord } from "../api/quest-directory";

export type Topic = RemembranceTopic | QuestChoiceTopic;
type Named = { name: string; name_en: string | null };
export const articleName = (item: Named) => displayEntryNames(item.name, item.name_en).primary;
export const stepNumber = (n: number) => t(`第 ${n} 步`, `Step ${n}`);
export const scopeName = (scope: string) => scope === "dlc" ? "DLC"
  : scope === "unknown" ? t("范围未定", "Unknown scope") : t("本篇", "Base game");
export const kindName = (kind: string) => kind === "failure" ? t("可能错过", "Possible lockout")
  : kind === "exclusive" ? t("互斥选择", "Exclusive choice") : entryTypeLabel(kind);

interface Option {
  kind: string;
  kinds?: string[];
  key: string;
}

export interface RecordGroup {
  id: string;
  article: string;
  scope: string;
  label: string;
  hint: string;
  options: Option[];
  data: RemembranceGroup | QuestChoiceGroup | QuestRecord;
}

export function topicGroups(topic: Topic): RecordGroup[] {
  if (topic.id === "remembrances") return topic.items.map(group => {
    const material = [group.name, group.name_en];
    return {
      id: group.entity_id, article: group.entity_id, scope: group.scope,
      label: articleName(group), data: group,
      hint: group.rewards.map(articleName).join(" · "),
      options: group.rewards.map(reward => ({
        kind: reward.entity_type,
        key: aliasKey([...material, reward.name, reward.name_en].join(" ")),
      })),
    };
  });
  return topic.items.map(group => {
    const { source, characters } = group;
    const common = [group.quest_name, group.quest_name_en, source.title_zh, source.title_en,
      ...characters.flatMap(person => [person.name, person.name_en])];
    return {
      id: source.stage_id, article: characters[0]!.member_id,
      scope: group.scope === "base_game" ? "base" : group.scope,
      label: characters.map(articleName).join(" · "), data: group,
      hint: stepNumber(source.display_order) + " · " + localizedName(source.title_zh, source.title_en, "", ""),
      options: group.choices.map(choice => ({
        kind: choice.kind, key: aliasKey([...common, choice.label_zh, choice.label_en,
          choice.target.title_zh, choice.target.title_en].join(" ")),
      })),
    };
  });
}

export function filterGroups(groups: RecordGroup[], query: string, scope: string, kind: string) {
  const tokens = query.trim().split(/\s+/).map(aliasKey).filter(Boolean);
  return groups.flatMap(group => {
    if (scope && group.scope !== scope) return [];
    const matches = group.options.map(row =>
      (!kind || row.kind === kind || row.kinds?.includes(kind) === true) && tokens.every(token => row.key.includes(token)));
    if (!matches.some(Boolean)) return [];
    return [{ group, matches: matches.every(Boolean) ? undefined : matches }];
  });
}

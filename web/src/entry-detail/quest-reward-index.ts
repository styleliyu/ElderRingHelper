import type { EntryIdentity, QuestRewardData } from "../api/types";
import { element as node } from "../dom";
import { localizedName } from "../i18n";
import { entryHash } from "../router";

export function rewardLink(reward: QuestRewardData) {
  const link = reward.entity;
  if (reward.mapping_status !== "mapped" || link?.role !== "reward"
      || !/^(?:er|demo):(?:weapon|protector|accessory|goods|gem):[a-z0-9_.:-]+$/i.test(link.entity_id)
      || !localizedName(link.name_zh, link.name_en, "", "")) return;
  const bindings = reward.field_evidence.filter(field => field.field_path === "entity_id");
  const field = bindings[0];
  if (!field || bindings.length !== 1 || field.level === "unknown" || !field.source_refs?.length
      || !field.source_refs.every(ref => ref.kind === "fact" && ref.source_id)) return;
  return link;
}

export function trackerItem(reward: QuestRewardData) {
  return reward.field_evidence.some(field => ["entity_id", "mapping_status"].includes(field.field_path)
    && field.source_refs?.some(ref => ref.kind === "fact" && ref.source_id === "er_quest_tracker"));
}

export function stepLink(entry: EntryIdentity, article: HTMLElement, label: string) {
  const link = node("a", "questline-stage-link", label);
  link.dataset.questAnchor = article.id;
  link.href = entryHash(entry.entity_id) + "?anchor=" + encodeURIComponent(article.id);
  return link;
}

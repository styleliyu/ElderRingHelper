import type { PlayerSearchResult } from "../api/types";
import { questStageAnchor } from "../entry-detail/quest-text";
import { t } from "../i18n";
import { entryHash } from "../router";

/** The server checks evidence on the matched member, not on its folded article. */
export function intentLink(result: PlayerSearchResult): { hash: string; label: string } | undefined {
  if (!result.entity_id || result.matching_configurations?.length || result.hit_channels?.includes("fuzzy")) return;
  const base = entryHash(result.entity_id) + "?anchor=";
  switch (result.intent_section) {
    case "acquisition":
      return { hash: base + "section-acquisition", label: t("查看获取方式", "View acquisition") };
    case "questline":
      if (result.entity_type !== "character") return;
      if (result.intent_quest_stage !== undefined) {
        const step = result.intent_quest_stage;
        if (!step || !Number.isSafeInteger(step.display_order) || step.display_order < 1 || step.display_order > 1000
          || !result.hit_channels?.includes("questline") || !result.entity_id.startsWith("er:npc:")
          || !/^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$/.test(step.stage_id)) return;
        return {
          hash: base + encodeURIComponent(questStageAnchor(step.stage_id)),
          label: t(`查看支线第 ${step.display_order} 步`, `View quest step ${step.display_order}`),
        };
      }
      return { hash: base + "section-questline", label: t("查看支线", "View questline") };
    case "relationship_summary":
      if (result.entity_type !== "character" && result.entity_type !== "boss") return;
      return { hash: base + "section-relations", label: t("查看人物关系", "View relationships") };
  }
}

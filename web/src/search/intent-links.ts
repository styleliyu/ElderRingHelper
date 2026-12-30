import type { PlayerSearchResponse, PlayerSearchResult } from "../api/types";
import { questStageAnchor } from "../entry-detail/quest-text";
import { t } from "../i18n";
import { entryHash, relationRecord } from "../router";

function isPlaceId(id: unknown): boolean {
  return typeof id === "string" && /^er:place:[1-9]\d{0,19}$/.test(id);
}

/** An ambiguous title can still have an exact, role-verified place in the main results. */
export function allowsResultIntent(data: PlayerSearchResponse, row: PlayerSearchResult, dataset?: string): boolean {
  return data.status === "ok" || (dataset === "eldenring" && data.status === "ambiguous"
    && data.facet_scope === "strong_matches" && !data.degraded_reason && !data.query_conditions?.issues?.length
    && row.intent_section === "geography" && !row.matching_configurations?.length);
}

/** The server checks evidence on the matched member, not on its folded article. */
export function intentLink(result: PlayerSearchResult): { hash: string; label: string } | undefined {
  const channels = result.hit_channels ?? [];
  if (!result.entity_id || result.matching_configurations?.length || !Array.isArray(channels) || channels.includes("fuzzy")) return;
  if (result.intent_section === "geography") {
    if (result.entity_type !== "location" || !channels.includes("exact")
      || !isPlaceId(result.entity_id) || (result.article_entity_id != null && !isPlaceId(result.article_entity_id))) return;
    return { hash: entryHash(result.entity_id), label: t("查看此地点", "View this place") };
  }
  const base = entryHash(result.entity_id) + "?anchor=";
  switch (result.intent_section) {
    case "acquisition":
      return { hash: base + "section-acquisition", label: t("查看获取方式", "View acquisition") };
    case "questline":
      if (result.entity_type !== "character") return;
      if (result.intent_quest_stage !== undefined) {
        const step = result.intent_quest_stage;
        if (!step || !Number.isSafeInteger(step.display_order) || step.display_order < 1 || step.display_order > 1000
          || !channels.includes("questline") || !result.entity_id.startsWith("er:npc:")
          || !/^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$/.test(step.stage_id)) return;
        return {
          hash: base + encodeURIComponent(questStageAnchor(step.stage_id)),
          label: t(`查看支线第 ${step.display_order} 步`, `View quest step ${step.display_order}`),
        };
      }
      return { hash: base + "section-questline", label: t("查看支线", "View questline") };
    case "relationship_summary":
      if (result.entity_type !== "character" && result.entity_type !== "boss") return;
      if (result.intent_relation) {
        const { relationship_id: relation, build_id: edition } = result.intent_relation;
        if (typeof relation === "string" && typeof edition === "string") {
          const query = new URLSearchParams({ anchor: "section-relations", relation, edition });
          if (relationRecord(query)) {
            return { hash: entryHash(result.entity_id) + "?" + query, label: t("查看这条关系", "View this relationship") };
          }
        }
      }
      return { hash: base + "section-relations", label: t("查看人物关系", "View relationships") };
  }
}

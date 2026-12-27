import type { ApiClient } from "../api/client";
import { isEnchantmentMedium } from "../api/enchantment-medium";
import type { DatasetCapabilities, EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import type { CatalogResponse } from "./catalog";
import type { SearchState } from "./state";

export type LinkCapabilities = Pick<DatasetCapabilities, "weapon_matrix" | "quest_rewards" | "quest_places">;
export type RelatedApi = Partial<Pick<ApiClient,
  "datasetId" | "catalog" | "entryDetail" | "enchantableWeapons" | "questRewards" | "questPlaces">>;

const questions: [keyof LinkCapabilities, RegExp][] = [
  ["weapon_matrix", /^(.+?)(?:可以|能|可)(?:涂抹?|附魔|用)(?:在|于)?(?:哪些|什么|哪种)武器(?:上)?$/],
  ["weapon_matrix", /^(?:哪些|什么|哪种)武器(?:可以|能|可)(?:使用|用|涂抹?|附魔)(.+?)(?:附魔)?$/],
  ["weapon_matrix", /^(?:what|which) weapons? can (?:i )?(?:use|apply|be (?:enchanted|buffed|used) with|(?:buff|enchant) with) (.+?)(?: on| to)?$/],
  ["weapon_matrix", /^(?:what|which) weapons? can (.+?) (?:enchant|buff|be (?:used on|applied to))$/],
  ["quest_rewards", /^(.+?)是(?:哪条|哪个|什么)(?:支线(?:任务)?|任务)(?:的)?奖励$/],
  ["quest_rewards", /^(?:哪条|哪个)(?:支线(?:任务)?|任务)(?:会|可以|能)?(?:奖励|获得)(.+)$/],
  ["quest_rewards", /^(?:which|what) (?:side )?quest(?:line)? (?:rewards?|gives?(?: you)?) (.+)$/],
  ["quest_rewards", /^(?:which|what) quest is (.+?) a reward (?:for|from)$/],
  ["quest_places", /^(.+?)(?:有|包含)(?:哪些|什么)(?:支线(?:任务)?|任务线)$/],
  ["quest_places", /^(?:(?:which|what) )?(?:side )?quests? (?:(?:are|take place) )?(?:in|at) (.+)$/],
];
const rewards = new Set(["weapon", "shield", "armor", "talisman", "sorcery", "incantation",
  "ash_of_war", "spirit_ash", "material", "consumable", "item"]);

function normalize(text: string) {
  return text.normalize("NFKC").replace(/[’‘]/g, "'").trim().replace(/\s+/g, " ").toLowerCase();
}

export async function relatedShortcut(
  state: Pick<SearchState, "query" | "contentScope" | "entityTypes">, api: RelatedApi,
  enabled: Promise<LinkCapabilities> | undefined, signal: AbortSignal,
) {
  const current = () => !signal.aborted && api.datasetId === "eldenring";
  if (!current() || !enabled || !api.catalog) return;
  const query = normalize(state.query).replace(/[?。!.]+$/, "").trim();
  const question = questions.find(([, pattern]) => pattern.test(query));
  if (!question) return;
  const [kind, pattern] = question;
  const name = pattern.exec(query)?.[1]?.trim();
  if (!name || name.length > 120 || /附近|周边/.test(name) || !(await enabled)[kind] || !current()) return;
  const scope = state.contentScope;
  const page = await api.catalog<CatalogResponse & { build_id: string }>({ exact_names: [name], scope, limit: 2 }, signal);
  const [item] = page.items;
  const build = page.build_id;
  const named = (zh?: string | null, en?: string | null) => [zh, en].some(value => value && normalize(value) === name);
  if (!current() || !build?.trim() || page.scope_adjusted || page.total !== 1 || page.items.length !== 1 || !item
    || !/^er:[a-z_]+:\d+$/.test(item.id) || (page.effective_scope && page.effective_scope !== scope)
    || !named(item.name, item.name_en) || (scope !== "all" && item.dlc !== Number(scope === "dlc"))
    || (state.entityTypes.length && !state.entityTypes.includes(item.type)
      && !(kind === "weapon_matrix" && state.entityTypes.includes("weapon")))) return;
  const { id, type } = item;
  const valid = (data: { entity_id: string; dataset_id: string; build_id: string; availability: string; total: number }) =>
    current() && data.entity_id === id && data.dataset_id === api.datasetId && data.build_id === build
    && data.availability === "available" && data.total > 0;
  const link = (section: string, label: string) => ({
    href: entryHash(id) + "?anchor=section-" + section,
    label: displayEntryNames(item.name, item.name_en).primary + " · " + label,
  });
  if (kind === "weapon_matrix") {
    if (!api.entryDetail || !api.enchantableWeapons || !["sorcery", "incantation", "consumable"].includes(type)) return;
    const detail = await api.entryDetail<EntryDetailResponse>(id, undefined, signal);
    if (!current() || detail.build_id !== build || detail.entry?.entity_id !== id || detail.entry.entity_type !== type
      || !named(detail.entry.name_zh, detail.entry.name_en) || !isEnchantmentMedium(detail)) return;
    const data = await api.enchantableWeapons(id, build, { limit: 1 }, signal);
    if (valid(data) && /^sha256:[a-f0-9]{64}$/.test(data.source_revision ?? "") && data.items[0]?.affinities.length) {
      return link("enchantable-weapons", t("可附魔武器", "Enchantable weapons"));
    }
  } else if (kind === "quest_rewards") {
    if (!api.questRewards || !rewards.has(type)) return;
    const data = await api.questRewards(id, build, signal);
    if (valid(data) && data.items.some(row => row.reward_id === id && row.character_id.startsWith("er:npc:")
      && row.quest_id.startsWith("er:quest:") && row.stage_id.startsWith(row.quest_id + ":stage:")
      && ["reviewed_derivation", "game_script", "guide"].includes(row.evidence_level))) {
      return link("quest-rewards", t("支线奖励来源", "Quest reward sources"));
    }
  } else if (api.questPlaces && type === "location") {
    const data = await api.questPlaces(id, build, signal);
    if (valid(data) && data.items.some(row => row.location_id === id && row.relation === "stage_location"
      && row.evidence_level === "reviewed_derivation" && !row.mention_languages.length
      && (scope === "all" || row.scope === (scope === "base" ? "base_game" : "dlc")))) {
      return link("quest-places", t("相关支线步骤", "Related quest steps"));
    }
  }
}

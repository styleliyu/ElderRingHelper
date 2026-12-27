import type { ApiClient } from "../api/client";
import { aliasKey } from "../entry-detail/entry-controls";
import { collectionHash, topicTitle } from "../home/topics";
import { displayEntryNames, t } from "../i18n";
import type { TopicId } from "../api/wiki-topics";
import { topicHash } from "../router";
import { nearbyShortcut } from "./map-shortcut";
import { relatedShortcut, type LinkCapabilities, type RelatedApi } from "./related-shortcut";
import type { SearchState } from "./state";

type ShortcutApi = RelatedApi & Partial<Pick<ApiClient, "wikiTopics" | "readTopic" | "mapPage" | "wikiCollections">>;
type ShortcutQuery = Pick<SearchState, "query" | "visual" | "contentScope" | "nameOnly" | "entityTypes">;

function relatedTopic(text: string): TopicId | undefined {
  const query = text.normalize("NFKC").toLowerCase().replace(/[\p{P}\s]/gu, "");
  if (/^(?:全?追忆|(?:all)?remembrances?)$/.test(query)
    || /追忆/.test(query) && /换|奖励|武器|卢恩/.test(query)
    || /remembrance/.test(query) && /exchange|trad(?:e|ing)|reward|weapon|runes?/.test(query)) return "remembrances";
  if (/支线|任务/.test(query) && /分歧|错过|分支|冲突|失败|互斥|选择/.test(query)
    || /quest/.test(query) && /branch|lockout|missable|choice|conflict|failure/.test(query)) return "quest-choices";
}

async function topicShortcut(
  topic: TopicId, state: ShortcutQuery, api: ShortcutApi, enabled: Promise<boolean> | undefined, signal: AbortSignal,
) {
  if (!enabled || !api.wikiTopics || !await enabled || signal.aborted) return;
  const data = await api.wikiTopics(signal);
  if (signal.aborted || data.dataset_id !== api.datasetId || api.datasetId !== "eldenring"
    || !data.items.some(item => item.id === topic && item.availability === "available" && item.total)) return;
  const query = new URLSearchParams();
  if (state.contentScope !== "all") query.set("scope", state.contentScope);
  const title = topicTitle(topic);
  const generic = { href: topicHash(topic, query), label: t("相关专题 · ", "Related topic · ") + title };
  if (!api.readTopic || /^(?:全?追忆|(?:all\s+)?remembrances?)$/i.test(state.query.trim())) return generic;
  const details = await api.readTopic(topic, data.build_id, signal);
  if (signal.aborted || details.id !== topic || details.dataset_id !== api.datasetId || details.build_id !== data.build_id
    || details.availability !== "available") return;
  const text = aliasKey(state.query);
  const names = new Map<string, { name: string; pick: string }>();
  let inScope = false;
  for (const group of details.items) {
    const scope = group.scope === "base_game" ? "base" : group.scope;
    if (state.contentScope !== "all" && scope !== state.contentScope) continue;
    inScope = true;
    const pick = "source" in group ? group.source.stage_id : group.entity_id;
    for (const item of "characters" in group ? group.characters : [group]) {
      if (!names.has(item.entity_id) && [item.name, item.name_en].some(name => name && text.includes(aliasKey(name)))) {
        names.set(item.entity_id, { name: displayEntryNames(item.name, item.name_en).primary, pick });
      }
    }
  }
  if (!inScope) return;
  const [match] = names.values();
  if (names.size !== 1 || !match) return generic;
  query.set("q", match.name);
  query.set("pick", match.pick);
  return { href: topicHash(topic, query), label: match.name + " · " + title };
}

async function collectionShortcut(
  state: ShortcutQuery, api: ShortcutApi, enabled: Promise<boolean> | undefined, signal: AbortSignal,
) {
  if (!api.wikiCollections || state.entityTypes.length || state.contentScope !== "all" || !enabled || !await enabled) return;
  const key = aliasKey(state.query).replace(/^(全(?:部)?|all)/, "").replace(/(?:专题|topic)$/, "");
  if (signal.aborted || !key) return;
  const data = await api.wikiCollections(signal);
  const normalized = (name: string) => aliasKey(name).replace(/的/g, "");
  const hits = data.items.filter(item => [item.title, item.title_en].some(name => normalized(name).includes(normalized(key))));
  if (hits.length !== 1 || data.dataset_id !== api.datasetId) return;
  const item = hits[0]!;
  return { href: collectionHash(item.slug), label: t("相关专题 · ", "Related topic · ") + t(item.title, item.title_en) };
}

export function showTopicShortcut(
  form: HTMLElement, state: ShortcutQuery, api: ShortcutApi, enabled: Promise<boolean> | undefined,
  signal: AbortSignal, mapAvailable?: Promise<boolean>, linksAvailable?: Promise<LinkCapabilities>,
) {
  form.querySelector(".search-topic")?.remove();
  if (api.datasetId !== "eldenring" || state.visual || state.nameOnly) return;
  const topic = relatedTopic(state.query);
  const lookup = topic ? topicShortcut(topic, state, api, enabled, signal)
    : /专题|传说|\b(?:topic|legendary)\b/i.test(state.query)
      ? collectionShortcut(state, api, enabled, signal)
    : nearbyShortcut(state, api, mapAvailable, signal).then(match => match ?? relatedShortcut(state, api, linksAvailable, signal));
  void lookup.then(match => {
    if (!match || signal.aborted || api.datasetId !== "eldenring") return;
    const link = document.createElement("a");
    link.className = "text-link search-topic";
    link.href = match.href;
    link.textContent = match.label + " →";
    form.querySelector(".search-primary")?.append(link);
  }).catch(() => { /* Optional links must not interrupt text search. */ });
}

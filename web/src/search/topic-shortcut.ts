import { textLink } from "../dom";
import { topicTerms } from "../topics/playstyles";
import type { ApiClient } from "../api/client";
import type { QuestRecord } from "../api/quest-directory";
import { aliasKey } from "../entry-detail/entry-controls";
import { collectionHash, topicTitle } from "../home/topics";
import { displayEntryNames, t } from "../i18n";
import type { TopicId } from "../api/wiki-topics";
import { topicHash } from "../router";
import { nearbyShortcut } from "./map-shortcut";
import { relatedShortcut, type LinkCapabilities, type RelatedApi } from "./related-shortcut";
import type { SearchState } from "./state";

type ShortcutApi = RelatedApi & Partial<Pick<ApiClient, "wikiTopics" | "readTopic" | "mapPage" | "wikiCollections" | "localReader">>;
type ShortcutQuery = Pick<SearchState, "query" | "visual" | "contentScope" | "nameOnly" | "entityTypes">;

function questItemsQuery(query: string, state: ShortcutQuery) {
  if (state.contentScope !== "all" || state.entityTypes.length) return;
  const match = /^(?:所有|全部|有哪些)?([\p{Script=Han}]{0,20}?)的?(?:支线(?:任务)?|任务)的?(奖励|关联物品|物品)(?:表|一览|清单|有哪些)?$/u.exec(query);
  if (!match || /哪|什么|怎么|获得|排除|不要|谁/u.test(match[1]!)) return;
  const params = new URLSearchParams({ items: match[2] === "奖励" ? "reward" : match[2] === "关联物品" ? "guide_item" : "all" });
  if (match[1]) params.set("find", match[1]);
  return params;
}

async function questItemsShortcut(params: URLSearchParams, api: ShortcutApi, signal: AbortSignal,
    enabled?: Promise<boolean>, links?: Promise<LinkCapabilities>) {
  if (!api.wikiTopics || !(await links)?.quest_rewards || !await enabled || signal.aborted) return;
  const index = await api.wikiTopics(signal);
  if (signal.aborted || index.dataset_id !== "eldenring" || !index.build_id
    || !index.items.some(item => item.id === "quest-choices" && item.availability === "available" && item.total)) return;
  params.set("edition", index.build_id);
  const label = params.get("items") === "reward" ? "按已复核奖励查步骤"
    : params.get("items") === "guide_item" ? "按攻略关联物品查步骤" : "支线步骤物品一览";
  return { href: topicHash("quest-choices", params), label: params.has("find") ? label + " · " + params.get("find") : label };
}

function characterScope({ entityTypes }: ShortcutQuery) {
  return !entityTypes.length || entityTypes.includes("character")
    && entityTypes.every(type => type === "character" || type === "other_npc");
}

function relatedTopic(query: string, state: ShortcutQuery): TopicId | undefined {
  if (/^(?:全?追忆|(?:all)?remembrances?)$/.test(query)
    || /追忆/.test(query) && /换|奖励|武器|卢恩/.test(query)
    || /remembrance/.test(query) && /exchange|trad(?:e|ing)|reward|weapon|runes?/.test(query)) return "remembrances";
  if (/^(?:可能错过|关键选择)$/.test(query) && characterScope(state)
    || /支线|任务/.test(query) && /分歧|错过|分支|冲突|失败|互斥|选择/.test(query)
    || /quest/.test(query) && /branch|lockout|missable|choice|conflict|failure/.test(query)) return "quest-choices";
}

function questNameQuery(query: string, state: ShortcutQuery) {
  if (!characterScope(state)) return;
  if (/^(?:全部|所有)?(?:人物|角色|npc)?(?:支线(?:任务)?|任务线)(?:一览|列表|清单)?$/.test(query)) return "";
  const match = /^([\p{Script=Han}d]{1,32}?)的?(?:支线(?:任务)?|任务线?)$/u.exec(query);
  const name = match?.[1];
  if (name && !/附近|周边|哪些|哪条|哪个|什么|怎么|如何|排除|不要|获得|奖励|有无/.test(name)) return name;
}

function questNames(row: QuestRecord, displayName: string) {
  const names = [row.name, displayName].flatMap(name => [name, name.replace(/的任务$/, "")]);
  for (const actor of row.characters) {
    names.push(actor.name, actor.name.replace(/^(?:“[^”]+”|「[^」]+」)/, ""));
  }
  return names;
}

async function questDirectoryShortcut(term: string, state: ShortcutQuery, api: ShortcutApi, signal: AbortSignal,
    enabled?: Promise<boolean>, links?: Promise<LinkCapabilities>) {
  if (!api.wikiTopics || !api.localReader || signal.aborted || !await enabled || (await links)?.quest_rewards !== true) return;
  const local = api.localReader();
  const active = () => !signal.aborted && api.datasetId === "eldenring" && local?.datasetId === "eldenring";
  if (!local || typeof local.questDirectory !== "function" || !active()) return;
  const index = await api.wikiTopics(signal);
  if (!active() || index.dataset_id !== "eldenring" || !index.build_id
    || !index.items.some(item => item.id === "quest-choices" && item.availability === "available" && item.total)) return;
  const [{ readDirectory }, { questGuideName }] = await Promise.all([
    import("../api/quest-directory"), import("../entry-detail/quest-wording"),
  ]);
  if (!active()) return;
  const data = await readDirectory(local, index.build_id, signal);
  if (!active()) return;
  const matches = data.items.flatMap(row => {
    if (state.contentScope !== "all" && state.contentScope !== (row.scope === "base_game" ? "base" : "dlc")) return [];
    if (!term) return [{ row, name: "" }];
    const name = questNames(row, questGuideName(row.quest_id, row.name)).find(value => aliasKey(value) === term);
    return name ? [{ row, name }] : [];
  });
  const first = matches[0];
  if (!first) return;
  const params = new URLSearchParams({ view: "quests" });
  if (state.contentScope !== "all") params.set("scope", state.contentScope);
  if (term) {
    params.set("q", first.name);
    if (matches.length === 1) params.set("pick", first.row.quest_id);
  }
  const label = term ? "人物支线 · " + questGuideName(first.row.quest_id, first.name) : "人物支线";
  return { href: topicHash("quest-choices", params), label };
}

async function topicShortcut(
  topic: TopicId, state: ShortcutQuery, api: ShortcutApi, enabled: Promise<boolean> | undefined, signal: AbortSignal,
) {
  if (!enabled || !api.wikiTopics || !await enabled || signal.aborted) return;
  const data = await api.wikiTopics(signal);
  if (signal.aborted || data.dataset_id !== api.datasetId || api.datasetId !== "eldenring"
    || !data.items.some(item => item.id === topic && item.availability === "available" && item.total)) return;
  const query = new URLSearchParams();
  if (topic === "quest-choices") query.set("view", "choices");
  if (state.contentScope !== "all") query.set("scope", state.contentScope);
  const title = topic === "quest-choices" ? t("支线关键选择", "Quest choices and lockouts") : topicTitle(topic);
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
      const key = "member_id" in item ? item.member_id : item.entity_id;
      if (!names.has(key) && [item.name, item.name_en].some(name => name && text.includes(aliasKey(name)))) {
        names.set(key, { name: displayEntryNames(item.name, item.name_en).primary, pick });
      }
    }
  }
  if (!inScope) return;
  const [match] = names.values();
  if (!match) return generic;
  if (names.size > 1 && (topic !== "quest-choices"
    || [...names.values()].some(item => aliasKey(item.name) !== aliasKey(match.name)))) return generic;
  query.set("q", match.name);
  if (names.size === 1) query.set("pick", match.pick);
  return { href: topicHash(topic, query), label: match.name + " · " + title };
}

const styles = [
  ["风暴", "storm", "storm-skills"], ["鞭子", "whip", "whip-tricks"], ["催眠", "sleep", "saint-trinas-sleep"],
  ["盾牌", "shield"], ["猩红腐败", "scarlet rot"], ["调香瓶", "perfume bottle"],
  ["冻伤", "frostbite"], ["龙飨", "dragon communion"],
] as const;

const playTerms = new Set((
  "软鞭 石鞘剑 咆哮 拳脚 中毒 弓弩 流纹 投掷壶 大弓 弩炮 指头魔法 箭雨 星雨 火焰雨 " +
  "弹反 防御反击 盾刺 跳劈 黑夜魔法 熔岩魔法 黄金律法 灵药 砥石刀 锻造石 雷电羊球 自伤 后撤步 " +
  "居合 伤龙斩 大刀 轻大剑 单翼架式 负重 韧性 精力 记忆石 铃兰 黄金种子 圣杯露滴 " +
  "死诞者 灵火 双头剑 反手剑 兽爪 钩爪 古龙雷电 辉剑 黑焰 重力魔法 癫火 熔炉百相 亚历山大 蒙格温 火焰骑士"
).split(" "));
const playAliases = new Map([
  ["太刀", "刀与居合"], ["打刀", "刀与居合"], ["防反", "防御反击"], ["跳攻", "跳劈"], ["毒", "中毒"], ["出血", "出血武器与切腹"],
  ["出血武器", "出血武器与切腹"], ["骨灰", "骨灰召唤"], ["召唤", "骨灰召唤"],
  ["壶", "投掷壶"], ["翻滚", "雷电羊球"], ["弓箭", "弓弩"], ["后跃", "后撤步"],
]);

function buildStyle(query: string): readonly [string, string?, string?] | undefined {
  const match = /^(?:(?:如何|怎么)?只?用(.+)通关(?:艾尔登法环)?|(.+?)(?:流派?|玩法|builds?))$/.exec(query);
  const question = /(?:怎么选|怎么用|怎么解|能强化吗|推荐|对比|如何选择)$/.test(query);
  const term = match?.[1] ?? match?.[2] ?? (question ? query : /专题$/.test(query) ? query.slice(0, -2) : "");
  if (term === "癫火" || term === "海妲支线") return [term, undefined, "frenzied-flame"];
  if (term === "黑焰" || term === "神皮黑焰") return [term, undefined, "godskin-black-flame"];
  const aliases = Object.entries(topicTerms).filter(([, words]) => words.includes(term));
  if (aliases.length === 1) return [term, undefined, aliases[0]![0]];
  if (!match) return;
  const key = match[1] ?? match[2]!;
  const known = styles.find(([zh, en]) => key === zh || key === aliasKey(en));
  if (known) return known;
  const title = playAliases.get(key);
  if (title || playTerms.has(key)) return [title || key];
}

async function collectionShortcut(
  state: ShortcutQuery, api: ShortcutApi, enabled: Promise<boolean> | undefined, signal: AbortSignal,
  style?: ReturnType<typeof buildStyle>,
) {
  if (!api.wikiCollections || state.entityTypes.length || state.contentScope !== "all" || !enabled || !await enabled) return;
  const key = aliasKey(state.query).replace(/^(全(?:部)?|all)/, "").replace(/(?:专题|topic)$/, "");
  if (signal.aborted || api.datasetId !== "eldenring" || !key) return;
  const data = await api.wikiCollections(signal);
  const normalized = (name: string) => aliasKey(name).replace(/的/g, "");
  const english = style?.[1] && new RegExp("\\b" + style[1] + "\\b", "i");
  const slug = style?.[2];
  const hits = data.items.filter(item => {
    if (!style) return [item.title, item.title_en].some(name => normalized(name).includes(normalized(key)));
    if (item.slug === slug) return true;
    // A bilingual playstyle can also name another topic. Curated terms point to a specific slug.
    if (slug && !english) return false;
    return item.title.includes(style[0]) || !!english && english.test(item.title_en);
  });
  if (hits.length !== 1 || data.dataset_id !== api.datasetId || (slug && hits[0]!.slug !== slug)) return;
  const item = hits[0]!;
  return { href: collectionHash(item.slug), label: t("相关专题 · ", "Related topic · ") + t(item.title, item.title_en) };
}

export function showTopicShortcut(
  form: HTMLElement, state: ShortcutQuery, api: ShortcutApi, enabled: Promise<boolean> | undefined,
  signal: AbortSignal, mapAvailable?: Promise<boolean>, linksAvailable?: Promise<LinkCapabilities>,
) {
  form.querySelector(".search-topic")?.remove();
  if (api.datasetId !== "eldenring" || state.visual || state.nameOnly) return;
  const query = aliasKey(state.query);
  const items = questItemsQuery(query, state);
  const topic = relatedTopic(query, state);
  const quest = questNameQuery(query, state);
  const style = buildStyle(query);
  const lookup = items ? questItemsShortcut(items, api, signal, enabled, linksAvailable)
    : topic ? topicShortcut(topic, state, api, enabled, signal)
    : quest !== undefined ? questDirectoryShortcut(quest, state, api, signal, enabled, linksAvailable)
    : style || /专题|传说|\b(?:topic|legendary)\b/i.test(state.query)
      ? collectionShortcut(state, api, enabled, signal, style)
    : nearbyShortcut(state, api, mapAvailable, signal).then(match => match ?? relatedShortcut(state, api, linksAvailable, signal));
  void lookup.then(match => {
    if (!match || signal.aborted || api.datasetId !== "eldenring") return;
    const link = textLink(match.href, match.href.startsWith("#/topic/") ? match.label : match.label + " →", "text-link search-topic");
    form.querySelector(".search-primary")?.append(link);
  }).catch(() => { /* Optional links must not interrupt text search. */ });
}

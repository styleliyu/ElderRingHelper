import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryDetailResponse, EntrySummaryItem } from "../api/types";
import { datasetRelease, isNameOnlyCatalog } from "../dataset-selection";
import { element, textLink } from "../dom";
import { displayEntryNames, t } from "../i18n";
import { mechanicNoteQuery, modMechanicNote, modMechanicRows, ownsModMechanic, type MechanicPage } from "../mod-mechanics";
import { entryHash } from "../router";
import { playerName } from "../search/player-display";
import "./mod-rules.css";

interface Options {
  api: ApiClient;
  book: DatasetChoice;
  detail: EntryDetailResponse;
  content: HTMLElement;
  signal: AbortSignal;
}

// A shared topic orders reading suggestions only. The target supplies its own conditions.
const topics: [RegExp, string, string][] = [
  [/质变|砥石|词缀/, "质变与词缀", "Affinities"],
  [/弹反|弹刀|格挡|防御|反击|枪反|处决/, "防御与反击", "Defense and counters"],
  [/形态|握法|变形|化身|仿身|切换/, "形态切换", "Forms"],
  [/按键|操作|输入|连击|连段|闪避|滑步|滑铲|翻滚|动作|重击|取消/, "操作与连段", "Controls and combos"],
  [/首领|头目|Boss|再战|连战|复活/i, "首领挑战", "Boss encounters"],
  [/法术|施法|触媒|附魔|流派|专注值|回蓝/, "施法与消耗", "Casting and costs"],
  [/召唤|骨灰|灵体/, "召唤", "Summoning"],
  [/异常|冻伤|中毒|出血|发狂/, "异常状态", "Status effects"],
  [/职业|出身|初始|开局|解锁|成长/, "开局与成长", "Starting out"],
  [/强化|锻造|武器|防具|护符|装备|补正/, "装备与强化", "Equipment and upgrades"],
  [/商店|商人|交易|购买|兑换|制作|精炼/, "交易与制作", "Trade and crafting"],
  [/主线|支线|进度|路线|进入|传送|赐福|搜集/, "探索与进度", "Exploration"],
  [/难度|周目|联机|在线/, "难度与联机", "Difficulty and co-op"],
];

function group(source: EntrySummaryItem, target: EntrySummaryItem) {
  if (source.subcategory && !["mod_guide", "unknown"].includes(source.subcategory)
    && source.subcategory === target.subcategory) {
    return { priority: 0, label: t("同类机制", "Same category") };
  }
  for (const [key, label] of [
    ["combat", t("战斗机制", "Combat")],
    ["progression", t("成长与进度", "Progression")],
    ["world", t("世界与探索", "Exploration")],
  ] as const) {
    if (source.subcategory?.split("_").includes(key) && target.subcategory?.split("_").includes(key)) {
      return { priority: 1, label };
    }
  }
  const topic = topics.find(([pattern]) => pattern.test(source.name_zh ?? "") && pattern.test(target.name_zh ?? ""));
  if (topic) return { priority: 2, label: t("同主题 · " + topic[1], "Topic · " + topic[2]) };
  return { priority: 3, label: t("其他机制", "Other mechanics") };
}

async function mechanismIndex({ api, book, detail, signal }: Options) {
  const ids = new Set<string>();
  let total: number | undefined;
  // The current guides include a mechanics directory larger than the catalogue's 100-row page.
  for (let offset = 0; offset < 200; offset += 100) {
    if (signal.aborted || api.datasetId !== book.id) return;
    const page = await api.catalog<MechanicPage>({ types: ["mechanic"], scope: "all", offset, limit: 100 }, signal);
    if (page.build_id !== detail.build_id || (page.dataset_id !== undefined && page.dataset_id !== book.id)
      || page.offset !== offset || !Array.isArray(page.items) || !Number.isSafeInteger(page.total)
      || page.total < 2 || (total !== undefined && total !== page.total)) return;
    total = page.total;
    for (const item of modMechanicRows(page, book.id)) ids.add(item.id);
    if (offset + 100 >= total) break;
  }
  if (!ids.has(detail.entry.entity_id) || signal.aborted || api.datasetId !== book.id) return;
  return api.entrySummaries([...ids], signal, detail.build_id);
}

function linkedHashes(content: HTMLElement, except?: HTMLElement) {
  const hashes = new Set<string>();
  for (const link of content.querySelectorAll<HTMLAnchorElement>('a[href^="#/entry/"]')) {
    if (!except?.contains(link)) hashes.add(link.hash.split("?")[0]!);
  }
  return hashes;
}

function guideEdition(detail: EntryDetailResponse) {
  return detail.mod_item?.facts.find(row => row.label_zh === "适用版本")?.value_zh.trim();
}

export async function mountModRules(options: Options): Promise<void> {
  const { api, book, detail, content, signal } = options;
  const owner = book.id;
  const id = detail.entry.entity_id;
  const guide = owner.endsWith("-guide");
  const release = datasetRelease(book);
  const current = () => !signal.aborted && api.datasetId === owner && content.dataset.dataset === owner
    && book.available && book.id === owner && datasetRelease(book) === release && !isNameOnlyCatalog(book)
    && book.capabilities?.catalog !== false && book.capabilities?.detail !== false
    && (!book.release || (book.release.dataset === owner && book.release.game === "eldenring"));
  if (!current() || !release || !ownsModMechanic(owner, id) || !detail.build_id?.trim() || detail.status !== "found"
    || !modMechanicNote(detail, book)) return;
  const host = content.querySelector<HTMLElement>(guide
    ? '.detail-sections > .guide-profile[data-section-kind="overview"]'
    : '.detail-sections > [data-section-kind="mechanic"]');
  if (!host || host.querySelector(".mod-rules")) return;
  const entries = await mechanismIndex(options);
  const source = entries?.get(id);
  if (!current() || !entries || !source || source.entity_id !== id || source.entity_type !== "mechanic"
    || source.subcategory !== detail.entry.subcategory || playerName(source.name_zh) !== playerName(detail.entry.name_zh)
    || (guide && !source.mod_item)) return;

  const existing = linkedHashes(content);
  for (const link of detail.guide_links ?? []) existing.add(entryHash(link.entity_id));
  for (const peer of detail.catalog_navigation?.peers ?? []) existing.add(entryHash(peer.id));
  const candidates = [...entries.values()].filter(item => item.entity_type === "mechanic"
    && item.entity_id !== id && ownsModMechanic(owner, item.entity_id) && !existing.has(entryHash(item.entity_id))
    && playerName(item.name_zh) && (!guide || item.mod_item))
    .map(item => ({ item, ...group(source, item) }))
    .sort((a, b) => a.priority - b.priority);
  const best = candidates.filter(candidate => candidate.priority < 3);
  const choices = (best.length ? best : candidates).slice(0, 3);
  const rows = await Promise.all(choices.map(async ({ item, label }) => {
    const other = await api.entryDetail<EntryDetailResponse>(item.entity_id, mechanicNoteQuery(owner), signal)
      .catch(() => undefined);
    if (!current() || !other || other.status !== "found" || other.entry?.entity_id !== item.entity_id
      || other.entry.subcategory !== item.subcategory || playerName(other.entry.name_zh) !== playerName(item.name_zh)
      || other.build_id !== detail.build_id
      || other.data_version !== detail.data_version || other.profile !== detail.profile) return;
    if (guide && guideEdition(detail) !== guideEdition(other)) return;
    const note = modMechanicNote(other, book, item.mod_item?.source_version);
    const name = playerName(displayEntryNames(item.name_zh, item.name_en).primary);
    if (!note || !name) return;
    const row = element("li");
    const link = textLink(entryHash(item.entity_id), name);
    row.append(link, element("small", "muted", label));
    const context = [guide && item.mod_item?.source_version ? note.source : "", note.condition].filter(Boolean);
    if (context.length) row.append(element("p", undefined, context.join(" · ")));
    return { row, hash: entryHash(item.entity_id) };
  }));
  if (!current() || !content.contains(host) || host.querySelector(".mod-rules")) return;
  const panel = element("div", "mod-rules");
  const list = element("ul");
  panel.append(element("h3", undefined, t("本库延伸阅读", "Further reading")), list);
  // Mention links may arrive after the article, including on a later page of incoming mentions.
  const refresh = () => {
    if (!current()) return;
    const linked = linkedHashes(content, panel);
    const links = rows.flatMap(result => result && !linked.has(result.hash) ? [result.row] : []).slice(0, 2);
    if (links.length === list.children.length && links.every((row, i) => row === list.children[i])) return;
    list.replaceChildren(...links);
    panel.hidden = !links.length;
  };
  refresh();
  if (!list.childElementCount) return;
  host.insertBefore(panel, host.querySelector(":scope > .guide-sources"));
  const observer = new MutationObserver(refresh);
  observer.observe(content, { childList: true, subtree: true });
  signal.addEventListener("abort", () => observer.disconnect(), { once: true });
}

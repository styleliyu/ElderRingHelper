import type { ApiClient } from "../api/client";
import type { EntrySummaryItem } from "../api/types";
import type { TopicSummary } from "../api/wiki-topics";
import { button } from "../dom";
import { mountEntryFeedback } from "../entry-detail/feedback";
import { mountReader } from "../entry-detail/reader";
import { topicTitle } from "../home/topics";
import { isEn, t } from "../i18n";
import { resolveRoute, topicHash, type TopicKey } from "../router";
import { renderCollections } from "./collections";
import { control, icon, node, paintIcons, showGroup, watchSearch } from "./details";
import { filterGroups, kindName, scopeName, topicGroups, type Topic } from "./index";
import { markCurrent, plainClick, revealStart, topicActive, topicPosition } from "./position";
import { mountQuestItems } from "./quest-items";
import { readDirectory, type QuestDirectory } from "../api/quest-directory";
import { directoryGroups, questTab, questTabs } from "./quest-directory";
import "./page.css";
import "./tiles.css";

export interface TopicView {
  id: TopicKey;
  build: string;
  selected: string;
  focus?: string;
  toolbar?: "language" | "library";
  expanded?: boolean;
  filter?: { group: string; term: string; scope?: string; kind?: string; method?: string; uncheckedOnly?: boolean };
  top?: number;
  y: number;
  offset: number;
}

export interface TopicOptions {
  api: ApiClient;
  topic: TopicKey;
  readingOnly?: boolean;
  questDirectory?: boolean;
  from?: string;
  homeHref?: string;
  query: URLSearchParams;
  initialMain?: Element | null;
  feedback: Promise<boolean>;
  onPosition?(save: (locale?: boolean) => void): void;
  read(): TopicView | undefined;
  write(view: TopicView, hash: string): void;
  openItem(hash: string, acquisitionId: string, build: string): void;
}

function navigation(copy: string, label: string) {
  const arrow = button(copy, undefined, "button button--quiet");
  arrow.ariaLabel = label;
  return arrow;
}

function renderTopic(root: HTMLElement, data: Topic | QuestDirectory, options: TopicOptions, signal: AbortSignal) {
  const { api, query } = options;
  const exchanges = data.id === "remembrances";
  const directory = data.id === "directory";
  const groups = directory ? directoryGroups(data) : topicGroups(data);
  const filter = node("div", "topic-filters");
  const search = node("input", "topic-search");
  search.type = "search";
  search.maxLength = 128;
  search.placeholder = directory ? "人物或步骤" : exchanges ? t("追忆或奖励", "Find a Remembrance or reward")
    : t("人物、任务或分支", "Find a character, quest or branch");
  search.ariaLabel = directory ? "查人物、步骤或提醒" : search.placeholder;
  search.value = (query.get("q") ?? "").slice(0, search.maxLength);
  const scope = control("topic-scope", t("全部范围", "All regions"), groups.map(group => group.scope), scopeName, query.get("scope"));
  const kind = directory ? control("topic-kind", "全部步骤", ["warning", "exclusive", "failure"],
    key => key === "warning" ? "有提醒" : kindName(key), query.get("kind"))
    : control("topic-kind", exchanges ? t("全部奖励", "All reward types") : t("全部分支", "All branch types"),
    groups.flatMap(group => group.options.map(row => row.kind)), kindName, query.get("kind"));
  const clear = button(t("重置", "Reset"));
  filter.append(search, scope, kind, clear);

  const content = node("div", "topic-layout");
  const sidebar = node("div", "topic-index");
  const controls = node("div", "topic-move");
  const previous = navigation("←", t("上一组", "Previous group"));
  const next = navigation("→", t("下一组", "Next group"));
  const count = node("span", "topic-position");
  count.role = "status";
  controls.append(previous, count, next);
  const picker = node("select", "topic-picker");
  const list = node("nav", "topic-list");
  picker.ariaLabel = list.ariaLabel = directory ? "选择人物支线" : exchanges ? t("选择追忆", "Choose a Remembrance") : t("选择关键步骤", "Choose a decision point");
  sidebar.append(controls, picker, list);
  const detail = node("section", "topic-detail");
  detail.setAttribute("aria-labelledby", "topic-selection");
  const empty = node("div");
  empty.role = "status";
  content.append(sidebar, detail);
  root.append(filter, content, empty);

  let rows: ReturnType<typeof filterGroups>;
  let save: ReturnType<typeof topicPosition> | undefined;
  let disposeFeedback: (() => void) | undefined;
  let icons = new Map<string, EntrySummaryItem>();

  function choose(position = picker.selectedIndex) {
    const row = rows[position];
    if (!row && sidebar.hidden) return save?.();
    disposeFeedback?.();
    previous.disabled = position <= 0;
    next.disabled = position + 1 >= rows.length;
    controls.hidden = rows.length <= 1;
    sidebar.hidden = !row;
    count.textContent = `${position + 1} / ${rows.length}`;
    picker.selectedIndex = position;
    if (!row) {
      const message = exchanges ? "没有匹配的追忆或奖励" : "没有匹配的支线";
      detail.replaceChildren(node("h2", "", t(message, "No matching records")));
      if (isEn()) detail.append(node("p", "topic-note", "Try another name or reset the filters."));
      empty.append(detail);
    } else {
      if (empty.firstChild) content.append(detail);
      const active = list.children[position] as HTMLButtonElement;
      markCurrent(list, active);
      const y = active.offsetTop;
      const room = list.clientHeight - active.offsetHeight;
      if (y < list.scrollTop || y > list.scrollTop + room) list.scrollTop = y - room / 2;
      showGroup(detail, row.group, row.matches, data.build_id);
      paintIcons(detail, icons);
      if (!directory) disposeFeedback = mountEntryFeedback(detail, api, row.group.article, data.build_id, [], options.feedback);
    }
    detail.querySelector("h2")!.id = "topic-selection";
    if (save && row) revealStart(content);
    save?.();
  }

  function update(selected = picker.value) {
    rows = filterGroups(groups, search.value, scope.value, kind.value);
    clear.disabled = !search.value && !scope.value && !kind.value;
    picker.replaceChildren();
    list.replaceChildren();
    for (const [index, { group }] of rows.entries()) {
      const label = exchanges ? group.label : group.label + " · " + group.hint;
      picker.add(new Option(label, group.id, false, group.id === selected));
      const row = button("", () => choose(index), "topic-row");
      const description = node("span", "topic-row-text");
      description.append(node("strong", "", group.label), node("small", "", group.hint));
      row.append(icon(group.article, group.label, exchanges ? "item" : "character"), description);
      if (group.scope === "dlc") row.append(node("small", "topic-dlc", "DLC"));
      list.append(row);
    }
    paintIcons(list, icons);
    choose();
  }

  picker.onchange = () => choose();
  previous.onclick = () => choose(picker.selectedIndex - 1);
  next.onclick = () => choose(picker.selectedIndex + 1);
  watchSearch(search, update, signal);
  scope.onchange = kind.onchange = () => update();
  clear.onclick = () => {
    scope.value = kind.value = search.value = "";
    update("");
    search.focus();
  };
  signal.addEventListener("abort", () => disposeFeedback?.(), { once: true });
  update(query.get("pick") ?? "");
  const view = directory ? "quests" : options.questDirectory && !exchanges ? "choices" : undefined;
  save = topicPosition(root, options, data.build_id, signal, { list, picker, search, scope, kind, view });
  const ids = groups.flatMap(group => [group.article, ...("rewards" in group.data
    ? group.data.rewards.map(reward => reward.entity_id) : [])]);
  void api.entrySummaries(ids, signal, data.build_id).then(result => {
    if (!topicActive(api, signal)) return;
    icons = result;
    paintIcons(root, icons);
  }).catch(() => { /* Keep the labels and category symbols when icons cannot be loaded. */ });
  return save;
}

function matchesIndex(topic: Topic, row: TopicSummary, build: string) {
  return topic.dataset_id === "eldenring" && topic.build_id === build && topic.items.length === row.total
    && (["id", "availability", "total", "relation_total", "article_total"] as const).every(key => topic[key] === row[key]);
}

export function mountTopic(host: HTMLElement, options: TopicOptions): () => void {
  const { api, topic } = options;
  const controller = new AbortController();
  const { signal } = controller;
  const root = node("div", "topic-page");
  const article = topic === "collections" && !!options.query.get("set");
  if (article) root.classList.add("topic-collection");
  const back = node("a", "text-link topic-home", t("← 首页", "← Home"));
  back.href = options.homeHref ?? "#/home";
  if (options.homeHref) back.onclick = event => {
    if (!plainClick(event)) return;
    event.preventDefault();
    history.back();
  };
  const from = options.from;
  let fromDirectory = false;
  if (typeof from === "string" && from.startsWith("#/")) {
    const { route } = resolveRoute(from);
    if (route.kind === "entry" || route.kind === "search" || route.kind === "home" || route.kind === "topic" || route.kind === "saved") {
      back.href = from;
      if (route.kind === "topic") {
        fromDirectory = route.topic === "collections" && !route.query.has("set");
        back.textContent = fromDirectory ? t("← 专题目录", "← All topics") : t("← 上一专题", "← Previous topic");
        if (topic === "quest-choices" && route.topic === topic) back.textContent = "← " + questTab(route.query)[1];
      }
      if (route.kind === "saved") back.textContent = t("← 返回收藏", "← Back to Saved");
      if (route.kind === "entry") back.textContent = t("← 返回词条", "← Back to entry");
      if (route.kind === "search") back.textContent = t("← 返回搜索", "← Back to search");
      back.onclick = event => {
        if (plainClick(event) && history.state?.topicFrom === from) {
          event.preventDefault();
          history.back();
        }
      };
    }
  }
  const header = node("header", "topic-title");
  const title = node("h1", "", article ? "" : topicTitle(topic));
  const status = node("p", "topic-note");
  status.role = "status";
  header.append(title, status);
  root.append(back, header);
  if (topic !== "collections" || options.query.has("set")) {
    const directory = node("a", "text-link topic-home", t("全部专题", "All topics"));
    directory.href = topicHash("collections");
    if (options.readingOnly && topic !== "collections") {
      host.replaceChildren(directory);
      return () => {};
    }
    if (!fromDirectory) back.after(directory);
  }
  host.replaceChildren(root);
  const current = () => topicActive(api, signal);
  async function load() {
    if (!current()) return;
    root.setAttribute("aria-busy", "true");
    status.textContent = t("正在读取专题…", "Loading topic…");
    try {
      if (topic === "collections") {
        const main = host.closest("#main-content");
        const initialMain = document.activeElement === main ? main : null;
        const collection = await renderCollections(root, title, status, { ...options, initialMain }, signal);
        if (current() && collection) mountReader(host, root, api, collection, signal, collection.rememberOrigin);
        return;
      }
      const index = await api.wikiTopics(signal);
      if (!current()) return;
      const row = index.items.find(item => item.id === topic);
      if (index.dataset_id !== api.datasetId || !row || row.availability !== "available" || !row.total) {
        status.textContent = t("当前版本暂无相关内容。", "No records available in this edition.");
        return;
      }
      const local = topic === "quest-choices" && options.questDirectory && !options.readingOnly && api.localReader?.();
      if (local) {
        const tab = questTabs(header, options.query, index.build_id);
        if (tab === "items") {
          status.remove();
          mountQuestItems(root, { ...options, api: local }, index.build_id, signal);
          return;
        }
        if (tab === "quests") {
          const directory = await readDirectory(local, index.build_id, signal);
          if (!current()) return;
          status.remove();
          renderTopic(root, directory, options, signal);
          return;
        }
      }
      const data = await api.readTopic(topic, index.build_id, signal);
      if (!current()) return;
      if (!matchesIndex(data, row, index.build_id)) throw new Error("Topic index changed");
      status.remove();
      const rememberOrigin = renderTopic(root, data, options, signal);
      mountReader(host, root, api, data, signal, rememberOrigin);
    } catch {
      if (!current()) return;
      root.querySelector(".collection-lead")?.remove();
      header.append(status);
      status.textContent = t("专题暂时无法打开。", "This edition of the topic could not be loaded.");
      const again = button(t("重试", "Retry"), () => { again.remove(); void load(); }, "button button--secondary");
      root.append(again);
    } finally {
      if (current() && !title.textContent) title.textContent = t("专题", "Topic");
      root.removeAttribute("aria-busy");
    }
  }
  void load();
  return () => controller.abort();
}

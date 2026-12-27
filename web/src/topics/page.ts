import type { ApiClient } from "../api/client";
import type { EntrySummaryItem } from "../api/types";
import type { TopicSummary } from "../api/wiki-topics";
import { mountEntryFeedback } from "../entry-detail/feedback";
import { mountReader } from "../entry-detail/reader";
import { topicTitle, topicTotals } from "../home/topics";
import { t } from "../i18n";
import { resolveRoute, topicHash, type TopicKey } from "../router";
import { renderCollections } from "./collections";
import { icon, node, paintIcons, showGroup } from "./details";
import { filterGroups, kindName, scopeName, topicGroups, type Topic } from "./index";
import "./page.css";
import "./tiles.css";

interface TopicView {
  id: TopicKey;
  build: string;
  selected: string;
  focus?: string;
  y: number;
  offset: number;
}

export interface TopicOptions {
  api: ApiClient;
  topic: TopicKey;
  readingOnly?: boolean;
  from?: string;
  query: URLSearchParams;
  feedback: Promise<boolean>;
  read(): TopicView | undefined;
  write(view: TopicView, hash: string): void;
  openItem(hash: string, acquisitionId: string, build: string): void;
}

function control(cls: string, title: string, entries: string[], label: (id: string) => string, value: string | null) {
  const select = node("select", cls);
  select.setAttribute("aria-label", title);
  select.add(new Option(title, ""));
  for (const key of new Set(entries)) select.add(new Option(label(key), key));
  if (value && entries.includes(value)) select.value = value;
  return select;
}

function navigation(copy: string, label: string) {
  const button = node("button", "button button--secondary", copy);
  button.type = "button";
  button.setAttribute("aria-label", label);
  return button;
}

function renderTopic(root: HTMLElement, data: Topic, options: TopicOptions, signal: AbortSignal) {
  const { api, query } = options;
  const exchanges = data.id === "remembrances";
  const groups = topicGroups(data);
  const filter = node("div", "topic-filters");
  const search = node("input", "topic-search");
  search.type = "search";
  search.maxLength = 128;
  search.placeholder = exchanges ? t("搜索追忆或奖励", "Find a Remembrance or reward")
    : t("搜索人物、任务或分支", "Find a character, quest or branch");
  search.setAttribute("aria-label", search.placeholder);
  search.value = (query.get("q") ?? "").slice(0, search.maxLength);
  const scope = control("topic-scope", t("全部范围", "All regions"), groups.map(group => group.scope), scopeName, query.get("scope"));
  const kind = control("topic-kind", exchanges ? t("全部奖励类型", "All reward types") : t("全部分支类型", "All branch types"),
    groups.flatMap(group => group.options.map(row => row.kind)), kindName, query.get("kind"));
  const clear = node("button", "button button--quiet", t("重置", "Reset"));
  clear.type = "button";
  filter.append(search, scope, kind, clear);

  const content = node("div", "topic-layout");
  const sidebar = node("div", "topic-index");
  const controls = node("div", "topic-move");
  const previous = navigation("←", t("上一组", "Previous group"));
  const next = navigation("→", t("下一组", "Next group"));
  const count = node("span", "topic-position");
  count.setAttribute("role", "status");
  controls.append(previous, count, next);
  const navTitle = exchanges ? t("选择追忆", "Choose a Remembrance") : t("选择关键步骤", "Choose a decision point");
  const picker = node("select", "topic-picker");
  picker.setAttribute("aria-label", navTitle);
  const list = node("nav", "topic-list");
  list.setAttribute("aria-label", navTitle);
  sidebar.append(controls, picker, list);
  const detail = node("section", "topic-detail");
  detail.setAttribute("aria-labelledby", "topic-selection");
  content.append(sidebar, detail);
  root.append(filter, content);

  const prior = options.read();
  let selected = query.get("pick") ?? "";
  let rows = filterGroups(groups, search.value, scope.value, kind.value);
  let disposeFeedback: (() => void) | undefined;
  let icons = new Map<string, EntrySummaryItem>();
  const save = (focus?: string) => {
    if (signal.aborted || api.datasetId !== data.dataset_id) return;
    const query = new URLSearchParams();
    if (search.value.trim()) query.set("q", search.value.trim());
    if (scope.value) query.set("scope", scope.value);
    if (kind.value) query.set("kind", kind.value);
    if (selected) query.set("pick", selected);
    options.write({
      id: data.id, build: data.build_id, selected, focus, y: window.scrollY, offset: list.scrollTop,
    }, topicHash(data.id, query));
  };

  function choose(id: string, persist = true) {
    const position = Math.max(rows.findIndex(row => row.group.id === id), 0);
    const row = rows[position];
    disposeFeedback?.();
    selected = row?.group.id ?? "";
    previous.disabled = !position;
    next.disabled = position + 1 >= rows.length;
    count.textContent = row ? `${position + 1} / ${rows.length}` : "0 / 0";
    picker.value = selected;
    sidebar.hidden = !row;
    content.classList.toggle("is-empty", !row);
    if (!row) {
      const message = node("h2", "", t("没有符合条件的记录", "No matching records"));
      message.id = "topic-selection";
      detail.replaceChildren(message, node("p", "topic-note", t("换个关键词或重置筛选。", "Try another name or reset the filters.")));
    } else {
      for (const button of list.querySelectorAll("button")) {
        if (button.value === selected) button.setAttribute("aria-current", "true");
        else button.removeAttribute("aria-current");
      }
      const active = list.querySelector<HTMLElement>("[aria-current]");
      if (active && list.clientHeight) {
        const y = active.offsetTop;
        if (y < list.scrollTop || y + active.offsetHeight > list.scrollTop + list.clientHeight) {
          list.scrollTop = y - (list.clientHeight - active.offsetHeight) / 2;
        }
      }
      showGroup(detail, row.group, row.matches, data.build_id);
      detail.querySelector("h2")!.id = "topic-selection";
      paintIcons(detail, icons);
      disposeFeedback = mountEntryFeedback(detail, api, row.group.article, data.build_id, [], options.feedback);
    }
    if (persist) save();
  }

  function update(persist = true) {
    rows = filterGroups(groups, search.value, scope.value, kind.value);
    clear.disabled = !search.value && !scope.value && !kind.value;
    picker.replaceChildren();
    list.replaceChildren();
    for (const { group } of rows) {
      const label = exchanges ? group.label : group.label + " · " + group.hint;
      picker.add(new Option(label, group.id));
      const button = node("button", "topic-row");
      button.type = "button";
      button.value = group.id;
      const description = node("span", "topic-row-text");
      description.append(node("strong", "", group.label), node("small", "", group.hint));
      button.append(icon(group.article, group.label, exchanges ? "item" : "character"), description);
      if (group.scope === "dlc") button.append(node("small", "topic-dlc", "DLC"));
      button.onclick = () => choose(group.id);
      list.append(button);
    }
    paintIcons(list, icons);
    choose(selected, persist);
  }

  picker.onchange = () => choose(picker.value);
  previous.onclick = () => choose(rows[picker.selectedIndex - 1]!.group.id);
  next.onclick = () => choose(rows[picker.selectedIndex + 1]!.group.id);
  search.oninput = event => { if (!(event instanceof InputEvent && event.isComposing)) update(); };
  search.addEventListener("compositionend", () => update(), { signal });
  scope.onchange = kind.onchange = () => update();
  clear.onclick = () => {
    scope.value = kind.value = search.value = selected = "";
    update();
    search.focus();
  };
  detail.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.metaKey || event.altKey || event.ctrlKey || event.shiftKey) return;
    const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[data-topic-key]") : null;
    if (!link) return;
    save(link.dataset.topicKey);
    if (link.dataset.acquisitionId) {
      event.preventDefault();
      options.openItem(link.hash, link.dataset.acquisitionId, data.build_id);
    }
  }, { signal });
  signal.addEventListener("abort", () => disposeFeedback?.(), { once: true });
  update(false);
  if (prior?.id === data.id && prior.build === data.build_id && prior.selected === selected && prior.focus) {
    const target = [...detail.querySelectorAll<HTMLElement>("[data-topic-key]")].find(el => el.dataset.topicKey === prior.focus);
    if (target) {
      list.scrollTop = prior.offset;
      target.focus({ preventScroll: true });
      if (prior.y) window.scrollTo({ top: prior.y, behavior: "instant" });
    }
  }
  const ids = groups.flatMap(group => [group.article, ...("rewards" in group.data
    ? group.data.rewards.map(reward => reward.entity_id) : [])]);
  void api.entrySummaries(ids, signal, data.build_id).then(result => {
    if (signal.aborted || api.datasetId !== data.dataset_id) return;
    icons = result;
    paintIcons(root, icons);
  }).catch(() => { /* Keep the labels and category symbols when icons cannot be loaded. */ });
}

function matchesIndex(topic: Topic, row: TopicSummary, build: string) {
  return topic.id === row.id && topic.dataset_id === "eldenring" && topic.build_id === build
    && topic.availability === row.availability && topic.items.length === row.total && topic.total === row.total
    && topic.relation_total === row.relation_total && topic.article_total === row.article_total;
}

export function mountTopic(host: HTMLElement, options: TopicOptions): () => void {
  const { api, topic } = options;
  const controller = new AbortController();
  const { signal } = controller;
  const root = node("div", "topic-page");
  const back = node("a", "text-link topic-home", t("← 首页", "← Home"));
  back.href = "#/home";
  const from = options.from;
  if (typeof from === "string" && from.startsWith("#/")) {
    const { route } = resolveRoute(from);
    if (route.kind === "entry" || route.kind === "search") {
      back.href = from;
      back.textContent = route.kind === "entry" ? t("← 返回词条", "← Back to entry") : t("← 返回搜索", "← Back to search");
      back.onclick = event => {
        if (event.defaultPrevented || event.button || event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
        if (history.state?.topicFrom === from) {
          event.preventDefault();
          history.back();
        }
      };
    }
  }
  const header = node("header", "topic-title");
  const title = node("h1", "", topicTitle(topic));
  const status = node("p", "topic-note");
  status.setAttribute("role", "status");
  header.append(title, status);
  root.append(back, header);
  if (topic !== "collections" || options.query.has("set")) {
    const directory = node("a", "text-link topic-home", t("全部专题", "All topics"));
    directory.href = topicHash("collections");
    if (options.readingOnly && topic !== "collections") {
      host.replaceChildren(directory);
      return () => {};
    }
    back.after(directory);
  }
  host.replaceChildren(root);
  const current = () => !signal.aborted && api.datasetId === "eldenring";
  async function load() {
    if (!current()) return;
    status.textContent = t("正在读取专题…", "Loading topic…");
    try {
      if (topic === "collections") {
        const build_id = await renderCollections(root, title, status, options, signal);
        if (current() && build_id) mountReader(host, root, api, { build_id }, signal);
        return;
      }
      const index = await api.wikiTopics(signal);
      if (!current()) return;
      const row = index.items.find(item => item.id === topic);
      if (index.dataset_id !== api.datasetId || !row || row.availability !== "available" || !row.total) {
        status.textContent = t("当前版本暂无可查记录。", "No records available in this edition.");
        return;
      }
      const data = await api.readTopic(topic, index.build_id, signal);
      if (!current()) return;
      if (!matchesIndex(data, row, index.build_id)) throw new Error("Topic index changed");
      status.textContent = topicTotals(data);
      renderTopic(root, data, options, signal);
      mountReader(host, root, api, { build_id: data.build_id }, signal);
    } catch {
      if (!current()) return;
      status.textContent = t("暂时无法读取当前版本的专题。", "This edition of the topic could not be loaded.");
      const again = node("button", "button button--secondary", t("重试", "Retry"));
      again.type = "button";
      again.onclick = () => { again.remove(); void load(); };
      root.append(again);
    }
  }
  void load();
  return () => controller.abort();
}

import { element as node, button as makeButton, statusElement } from "../dom";
import { ApiClientError } from "../api/client";
import type { DatasetChoice, PlayerSearchResponse, PlayerSearchResult } from "../api/types";
import { datasetScopeLabel, datasetShortName, datasetVersion } from "../dataset-selection";
import { isEn, t } from "../i18n";
import { resolveRoute } from "../router";
import { renderCatalogResults, type ResultActions } from "./catalog";
import { PageUnavailable, type GroupPage } from "./multi-query";
import type { ReadingArticle, ReadingPage } from "./multi-reading";
import { renderSearchResult } from "./page";
import { allowsResultIntent } from "./intent-links";
import { bindingLabel, prepareSearchPresentation } from "./question";
import { renderVisualResults } from "./visual";

export { node };

export function button(className: string, label: string, action: () => void): HTMLButtonElement {
  return makeButton(label, action, className);
}

export function enableGroupNavigation(tabs: HTMLElement, panels: HTMLElement): void {
  tabs.setAttribute("aria-description", t(
    "左右键移动，回车切库，下键进入结果，Esc 返回此处。",
    "Use Left and Right to move, Enter to select, Down for results and Escape to return.",
  ));
  const hint = node("span", "multi-nav-hint");
  hint.setAttribute("aria-hidden", "true");
  hint.append(node("kbd", "", "← →"), t("选库", "Move"), node("kbd", "", "Enter"), t("切换", "Select"),
    node("kbd", "", "↓"), t("进入结果", "Results"), node("kbd", "", "Esc"), t("返回", "Return"));
  tabs.append(hint);
  const focus = (target?: HTMLElement | null) => {
    target?.focus({ preventScroll: true });
    target?.scrollIntoView?.({ block: "nearest", inline: "nearest", behavior: "instant" });
  };
  tabs.addEventListener("click", event => {
    if (!(event.target instanceof Element) || !event.target.closest(".multi-tab")) return;
    if (panels.getBoundingClientRect().top < tabs.getBoundingClientRect().bottom - 1) {
      panels.scrollIntoView?.({ block: "start", behavior: "instant" });
    }
  });
  tabs.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.altKey || event.metaKey || event.ctrlKey) return;
    const source = event.target;
    if (!(source instanceof HTMLButtonElement)) return;
    const buttons = [...tabs.querySelectorAll<HTMLButtonElement>(".multi-tab:enabled:not([hidden])")];
    const index = buttons.indexOf(source);
    if (index < 0) return;
    const last = buttons.length - 1;
    const next = { ArrowLeft: index ? index - 1 : last, ArrowRight: index === last ? 0 : index + 1, Home: 0, End: last };
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (source.getAttribute("aria-pressed") !== "true") source.click();
      const first = [...panels.querySelectorAll<HTMLElement>(".result-link, .multi-group__notice button, .multi-misses button")]
        .find(item => !item.closest("[hidden], [inert], details:not([open])"));
      focus(first ?? (panels.hidden ? panels.parentElement?.querySelector<HTMLElement>("#multi-progress")
        : panels.querySelector<HTMLElement>(".multi-group:not([hidden]) h3"))
        ?? panels.parentElement?.querySelector<HTMLElement>("#multi-include-text"));
    } else if (Object.hasOwn(next, event.key)) {
      event.preventDefault();
      focus(buttons[next[event.key as keyof typeof next]]);
    }
  });
  panels.addEventListener("keydown", event => {
    if (event.key !== "Escape" || event.defaultPrevented || event.isComposing ||
        (event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable]"))) return;
    const picker = getComputedStyle(tabs).display === "none"
      ? tabs.parentElement?.querySelector<HTMLElement>(".multi-source")
      : tabs.querySelector<HTMLElement>('.multi-tab[aria-pressed="true"]');
    if (!picker) return;
    event.preventDefault();
    focus(picker);
  });
}

export function createGroup(choice: DatasetChoice, show: () => void, refresh: () => void) {
  const name = datasetShortName(choice);
  const caption = [datasetVersion(choice), choice.available && datasetScopeLabel(choice)].filter(Boolean).join(" · ");
  const tab = button("multi-tab", "", show);
  tab.id = `dataset-tab-${choice.id}`;
  tab.dataset.datasetId = choice.id;
  tab.title = [name, caption].filter(Boolean).join(" · ");
  const tabCount = node("span", "multi-tab__count");
  tab.append(node("span", "multi-tab__name", name), tabCount);
  const section = node("section", "multi-group");
  section.id = `dataset-results-${choice.id}`;
  section.dataset.datasetId = choice.id;
  tab.setAttribute("aria-controls", section.id);
  const heading = node("div", "multi-group__heading");
  const title = node("h3", "multi-group__title", name);
  title.tabIndex = -1;
  title.id = `dataset-title-${choice.id}`;
  section.setAttribute("aria-labelledby", title.id);
  const count = node("span", "multi-group__count");
  const info = node("span", "multi-group__info", caption);
  info.hidden = !caption;
  const reload = button("button button--quiet results-refresh", t("刷新", "Refresh"), refresh);
  reload.id = `dataset-refresh-${choice.id}`;
  reload.dataset.action = "refresh-search";
  reload.setAttribute("aria-label", t(`刷新${name}`, `Refresh ${name}`));
  heading.append(title, count, info, reload);
  const notice = statusElement("div", "multi-group__notice");
  const body = node("div", "multi-group__body");
  section.append(heading, notice, body);
  const articles: ReadingArticle[] = [];
  return { choice, name, tab, tabCount, section, title, count, caption, info, reload, notice, body, articles,
    readingPage: undefined as ReadingPage | undefined };
}

export type GroupElements = ReturnType<typeof createGroup>;

export function groupStatus(group: GroupElements, status: string, label: string, hint = label): void {
  if (status !== "ready" && status !== "prompt") {
    group.articles.length = 0;
    group.readingPage = undefined;
  }
  group.tab.dataset.status = group.section.dataset.status = status;
  group.tabCount.textContent = label;
  group.count.textContent = hint;
  group.tab.setAttribute("aria-label", [group.name, hint].join(" · "));
  group.section.setAttribute("aria-busy", String(status === "loading"));
  group.reload.hidden = status !== "ready";
}

export function renderFailure(
  group: GroupElements, error: unknown, retry: () => void, restart: () => void,
): void {
  const expired = error instanceof PageUnavailable
    || (error instanceof ApiClientError && ["invalid_cursor", "cursor_mismatch"].includes(error.code ?? ""));
  const reason = expired
    ? t("该页已失效或超出收录范围。", "This page has expired or is out of range.")
    : error instanceof ApiClientError && error.kind === "timeout"
      ? t("加载超时，请重试。", "Loading timed out. Try again.")
      : t("暂时无法加载。", "Could not load this library.");
  if (group.body.childElementCount) {
    groupStatus(group, "stale", t("未更新", "Not updated"), t("保留上一页", "Previous results kept"));
  } else {
    groupStatus(group, "error", t("失败", "Failed"));
  }
  group.notice.replaceChildren(
    node("span", "", reason),
    button("button button--quiet", expired ? t("返回第一页", "First page") : t("重试", "Retry"), expired ? restart : retry),
  );
}

function rankedResults(data: PlayerSearchResponse): PlayerSearchResult[] {
  const rows = data.groups.flatMap(group => group.results);
  const ids = data.ordered_result_ids;
  if (!ids || ids.length !== rows.length || new Set(ids).size !== rows.length) return rows;
  const byId = new Map(rows.map(row => [row.entity_id, row]));
  return ids.every(id => byId.has(id)) ? ids.map(id => byId.get(id)!) : rows;
}

interface PageActions {
  actions: ResultActions;
  page: number;
  go: (page: number) => void;
  findText: () => void;
}

function renderMatches(
  target: HTMLElement, data: PlayerSearchResponse, choice: DatasetChoice, controls: PageActions,
): number | undefined {
  const { conditions, prompt, notice } = prepareSearchPresentation(data);
  const issues = isEn() && conditions?.issues_en?.length ? conditions.issues_en : conditions?.issues;
  const hints = isEn() && conditions?.notices_en?.length ? conditions.notices_en : conditions?.notices;
  const meaning = isEn() && conditions?.interpretation_en ? conditions.interpretation_en : conditions?.interpretation;
  const applied = conditions?.applied?.map(item => isEn() && item.label_en ? item.label_en : item.label);
  const messages = new Set([prompt?.message, notice, ...(issues ?? []), ...(hints ?? [])].filter(Boolean));
  if (data.degraded_reason) messages.add(t("部分资料暂时无法加载，结果可能不完整。", "Some data is unavailable. Results may be incomplete."));
  if (applied?.length) {
    const parts = meaning ? [...applied.filter(label => !meaning.includes(label)), meaning] : applied;
    const prefix = issues?.length ? t("尚未执行 · ", "Not applied · ") : "";
    messages.add(prefix + parts.join(" · "));
  }
  if (messages.size) {
    const summary = node("div", "multi-conditions");
    for (const message of messages) summary.append(node("p", "", message));
    if (prompt || notice || applied?.length || issues?.length) {
      summary.append(button("button button--quiet", t("各库按原文搜索", "Search as text in all datasets"), controls.findText));
    }
    target.append(summary);
  }
  const seen = new Set<string>();
  const add = (items: PlayerSearchResult[], weak: boolean): void => {
    const list = node("ul", "catalog-results");
    for (const item of items) {
      const id = item.article_entity_id || item.entity_id;
      if (seen.has(id)) continue;
      seen.add(id);
      const binding = bindingLabel(conditions?.question, item.entity_id);
      list.append(renderSearchResult(item, controls.actions, choice.id, binding,
        !weak && allowsResultIntent(data, item, choice.id), conditions));
    }
    if (!list.childElementCount) return;
    if (weak) {
      const details = node("details", "multi-related");
      details.open = !data.total;
      details.append(node("summary", "", t("可能相关", "Related entries")), list);
      target.append(details);
    } else target.append(list);
  };
  if (!prompt) add(rankedResults(data), false);
  add(data.weak_results, true);
  if (controls.page > 1 || data.next_cursor) {
    const nav = node("nav", "catalog-pagination multi-pages");
    const previous = button("button button--quiet", t("上一页", "Previous"), () => controls.go(controls.page - 1));
    previous.disabled = controls.page === 1;
    const next = button("button button--quiet", t("下一页", "Next"), () => controls.go(controls.page + 1));
    next.disabled = !data.next_cursor;
    nav.append(previous, node("span", "catalog-page-status", t(`第 ${controls.page} 页`, `Page ${controls.page}`)), next);
    target.append(nav);
  }
  if (conditions?.retention_unavailable) {
    target.append(node("p", "muted", t("请缩小范围重新搜索。", "Narrow the search to see more matches.")));
  }
  return prompt || (issues?.length && !data.total) ? undefined : data.total;
}

export function renderGroupPage(group: GroupElements, page: GroupPage, controls: PageActions): number | undefined {
  const { body, choice, articles } = group;
  const fragment = node("div", "");
  articles.length = 0;
  group.readingPage = undefined;
  // All three renderers call actions once for each main entry they actually show.
  const rows: { id: string; name: string; type: string; control: HTMLElement }[] = [];
  const actions: ResultActions = (id, name, type) => {
    const control = controls.actions(id, name, type);
    rows.push({ id, name, type, control });
    return control;
  };
  let total: number | undefined;
  switch (page.kind) {
    case "catalog": {
      const { data } = page;
      total = data.total;
      if (total) {
        renderCatalogResults(fragment, data, offset => controls.go(1 + Math.floor(offset / data.limit)), actions, choice.id);
        fragment.querySelector(".results-header")?.remove();
      }
      break;
    }
    case "visual":
      if (!page.data.cards.length) { total = 0; break; }
      renderVisualResults(fragment, page.data, actions);
      fragment.querySelector(".visual-heading")?.remove();
      total = fragment.querySelector(".visual-grid")?.childElementCount ?? 0;
      if (!total) {
        throw new ApiClientError(t("无法确认候选图标所属资料库", "Unverified icon ownership"), "invalid-response");
      }
      break;
    case "search":
      total = renderMatches(fragment, page.data, choice, { ...controls, actions });
      break;
  }
  const pager = fragment.querySelector(".catalog-pagination");
  if (pager) {
    pager.setAttribute("aria-label", t(`${group.name}分页`, `${group.name} pagination`));
    const [previous, next, go] = pager.querySelectorAll("button");
    const number = pager.querySelector("input");
    const prefix = `dataset-pager-${choice.id}-`;
    if (previous) previous.id = prefix + "previous";
    if (next) next.id = prefix + "next";
    if (number) number.id = prefix + "number";
    if (go) go.id = prefix + "go";
  }
  for (const list of fragment.querySelectorAll<HTMLElement>(".catalog-results, .visual-grid")) {
    list.dataset.items = String(list.childElementCount);
  }
  const used = new Set<string>();
  for (const link of fragment.querySelectorAll<HTMLAnchorElement>(".result-link, .result-configuration-link, .place-variants a")) {
    const route = resolveRoute(link.hash).route;
    if (route.kind !== "entry") continue;
    const id = route.entityId;
    if (route.query.size) link.dataset.configuration = route.query.toString();
    const base = `search-result-${choice.id}:${encodeURIComponent(id)}`;
    let unique = base;
    for (let suffix = 2; used.has(unique); suffix++) unique = `${base}:${suffix}`;
    used.add(unique);
    link.id = unique;
    link.dataset.datasetId = choice.id;
    link.dataset.entityId = id;
    link.setAttribute("aria-describedby", group.title.id);
  }
  for (const [index, control] of fragment.querySelectorAll<HTMLElement>("button, input, summary").entries()) {
    if (!control.id) control.id = `multi-${choice.id}-action-${index}`;
  }
  const build = "build_id" in page.data && page.data.build_id;
  if (typeof build === "string" && build.trim()) {
    // Even a library with no title match can have an explicit replacement.
    group.readingPage = { build, search: page.kind === "search" };
    for (const { id, name, type, control } of rows) {
      const row = control.parentElement;
      const link = row?.querySelector<HTMLAnchorElement>(":scope > .catalog-result-text .result-link, :scope > .visual-entry");
      if (!link || link.dataset.datasetId !== choice.id || (row?.dataset.articleId ?? link.dataset.entityId) !== id) continue;
      // A matched configuration can link to a member. Its settings do not identify the main article.
      const query = link.dataset.entityId === id ? link.dataset.configuration : undefined;
      articles.push({ owner: choice.id, id, name, type, link, query, ...group.readingPage });
    }
  }
  body.replaceChildren(...fragment.childNodes);
  return total;
}

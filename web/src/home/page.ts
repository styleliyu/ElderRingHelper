import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntrySummaryItem } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { entrySigil } from "../components/sigil";
import { datasetCoverageButton } from "../dataset-coverage";
import { datasetScopeLabel, datasetShortName, datasetTitle, datasetVersion } from "../dataset-selection";
import { displayEntryNames, isEn, t } from "../i18n";
import { selectionHref } from "../router";
import { toCatalogRequest } from "../search/catalog";
import { CATEGORIES, coveredCategoryLabel } from "../search/categories";
import { iconSearchButton } from "../search/icon-dialog";
import { multiIconButton, type MultiIconOptions } from "../search/multi-icon";
import { iconMethod } from "../search/multi-icon-source";
import { iconCount } from "../search/multi-state";
import { parseSearchState } from "../search/state";
import { attachSuggestions } from "../search/suggestions";
import { canLookupInLibrary, objectLookupButton } from "../search/icon-lookup";
import { forgetVisits, readingLink, recentVisits } from "./reading";
import { loadTopics } from "./topics";
import "../topics/tiles.css";
import "./home.css";

function node<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text?: string) {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text) item.textContent = text;
  return item;
}
function link(href: string, cls: string, text: string) {
  const item = node("a", cls, text);
  item.href = href;
  return item;
}
function count(n: number) {
  return n.toLocaleString(isEn() ? "en-US" : "zh-CN");
}

function search(navigate: (hash: string) => void, signal: AbortSignal) {
  const bar = node("div", "search-bar");
  const form = node("form", "wiki-home__query");
  form.setAttribute("role", "search");
  const label = node("label", "search-query");
  const input = node("input");
  input.type = "search";
  input.autocomplete = "off";
  input.name = "query";
  input.maxLength = 200;
  input.placeholder = t("搜索词条、别名或描述", "Search by name, alias or description");
  input.setAttribute("aria-keyshortcuts", "/");
  const key = node("kbd", "search-shortcut", "/");
  key.setAttribute("aria-hidden", "true");
  label.append(node("span", "field__label", t("搜索词条", "Search entries")), input, key);
  const submit = node("button", "button button--primary", t("搜索", "Search"));
  submit.type = "submit";
  form.append(label, submit);
  form.onsubmit = event => {
    event.preventDefault();
    const q = input.value.trim();
    navigate(q ? "#/search?" + new URLSearchParams({ q }) : "#/search");
  };
  document.addEventListener("keydown", event => {
    if (event.key !== "/" || event.defaultPrevented || event.isComposing || event.altKey || event.metaKey || event.ctrlKey
      || document.querySelector("dialog[open]") || !(event.target instanceof Element)
      || event.target.closest("input, textarea, select, [contenteditable]")) return;
    event.preventDefault();
    input.focus();
  }, { signal });
  bar.append(form);
  return bar;
}

type ImageActions = Pick<MultiIconOptions, "entryHref" | "resultActions">;

function imageSearch(
  api: ApiClient, choices: DatasetChoice[], ids: string[], signal: AbortSignal, actions?: ImageActions,
) {
  const selected = choices.filter(book => ids.includes(book.id));
  if (!selected.some(book => iconMethod(book) === "rgb" && iconCount(book) !== 0)) return;
  const state = () => parseSearchState(new URLSearchParams());
  if (ids.length > 1) {
    if (actions) return multiIconButton({ api, choices: selected, ...actions }, state, signal);
    return;
  }
  if (api.datasetId !== ids[0] || !api.iconSearch) return;
  return iconSearchButton(api.iconSearch.bind(api), api.datasetId, () => toCatalogRequest(state()), false, signal, { api });
}

function directory(books: DatasetChoice[]) {
  const section = node("section", "wiki-home__directory");
  const top = node("div", "wiki-home__line");
  top.append(node("h2", "", t("分类目录", "Categories")), link("#/search", "text-link", t("全部词条 →", "All entries →")));
  const routes = books.find(item => item.capabilities?.map_routes);
  if (routes) {
    const href = selectionHref(routes.id, books.map(item => item.id), "#/map");
    top.querySelector("h2")!.after(link(href, "text-link", routes.id === "eldenring"
      ? t("地点与获取", "Find by location") : t("获取指引", "Acquisition guide")));
  }
  section.append(top);
  const list = node("ul");
  const summaries = books.map(book => book.catalog_summary);
  for (const category of CATEGORIES) {
    const [id, , types] = category;
    if (id === "all") continue;
    const numbers = summaries.map(item => item?.category_counts?.[id]);
    const total = numbers.length && numbers.every((n): n is number => typeof n === "number" && n >= 0)
      ? numbers.reduce((sum, value) => sum + value, 0) : undefined;
    if (total === 0) continue;
    const name = coveredCategoryLabel(category, books.length === 1 ? books[0]?.catalog_summary?.type_counts : undefined);
    const row = node("li");
    const item = link("#/search?category=" + id, "", name);
    item.prepend(entrySigil(types[0] ?? id));
    if (total !== undefined) item.append(node("small", "", count(total)));
    row.append(item);
    list.append(row);
  }
  section.append(list);
  return section;
}

async function resume(host: HTMLElement, api: ApiClient, books: DatasetChoice[], ids: string[], signal: AbortSignal) {
  const visits = recentVisits().filter(v => books.some(choice => choice.available && choice.id === v.owner)).slice(0, 6);
  if (!visits.length) return;
  const summaries = new Map<string, Map<string, EntrySummaryItem>>();
  const owners = [...new Set(visits.map(visit => visit.owner))];
  await Promise.allSettled(owners.map(async owner => {
    const client = api.forDataset(owner);
    const entries = visits.filter(v => v.owner === owner);
    const build = entries[0]!.build;
    const loaded = await client.entrySummaries(entries.filter(v => v.build === build).map(v => v.id), signal, build);
    if (client.datasetId === owner) summaries.set(owner, loaded);
  }));
  if (signal.aborted) return;
  const list = node("ul");
  for (const visit of visits) {
    const item = summaries.get(visit.owner)?.get(visit.id);
    if (!item || list.childElementCount >= 4) continue;
    const choice = books.find(book => book.id === visit.owner)!;
    const name = displayEntryNames(item.name_zh, item.name_en).primary;
    if (!name) continue;
    const row = node("li");
    const entry = link(selectionHref(visit.owner, ids, readingLink(visit)), "", "");
    const text = node("span", "", name);
    if (ids.length > 1) text.append(node("small", "", datasetShortName(choice)));
    entry.append(entryThumbnail(item.image, name, "compact", visit.owner) ?? entrySigil(item.entity_type), text);
    row.append(entry);
    list.append(row);
  }
  if (!list.childElementCount) return;
  const top = node("div", "wiki-home__line");
  const clear = node("button", "button button--quiet", t("清除记录", "Clear history"));
  clear.type = "button";
  clear.title = t("仅清除本机当前所选资料库的阅读记录", "Clear local reading history for the selected libraries");
  clear.onclick = () => {
    forgetVisits(ids);
    host.hidden = true;
    host.replaceChildren();
    host.parentElement?.querySelector<HTMLInputElement>("[name=query]")?.focus({ preventScroll: true });
  };
  top.append(node("h2", "", t("继续阅读", "Continue reading")), clear);
  host.append(top, list);
  host.hidden = false;
}

export function mountHome(
  host: HTMLElement, api: ApiClient, choices: DatasetChoice[], ids: string[], navigate: (hash: string) => void,
  imageActions?: ImageActions,
) {
  const controller = new AbortController();
  const { signal } = controller;
  const books = choices.filter(book => book.available);
  const book = books[0];
  const home = node("div", "wiki-home");
  const intro = node("header", "wiki-home__intro");
  const vanilla = book?.id === "eldenring" && ids.length === 1;
  const title = ids.length > 1 ? t("跨库阅读", "Browse libraries")
    : vanilla ? t("艾尔登法环", "Elden Ring")
    : book ? datasetTitle(book) : t("交界地手记", "Lands Between Compendium");
  const total = books.length && books.every(item => Number.isSafeInteger(item.catalog_summary?.total))
    ? books.reduce((n, item) => n + item.catalog_summary!.total, 0) : undefined;
  const editions = book && ids.length === 1 ? [vanilla ? t("原版图鉴", "Base game") : datasetScopeLabel(book), datasetVersion(book)]
    : books.map(datasetShortName);
  if (total !== undefined) editions.push(t(`${count(total)} 篇词条`, `${count(total)} entries`));
  const meta = node("div", "wiki-home__edition");
  meta.append(node("p", "", editions.filter(Boolean).join(" · ")));
  if (books.some(item => item.catalog_summary)) meta.append(datasetCoverageButton(books));
  intro.append(node("h1", "", title), meta);
  const recent = node("section", "wiki-home__recent");
  recent.hidden = true;
  const feature = node("section", "wiki-home__topics");
  feature.hidden = true;
  const bar = search(navigate, signal);
  const tools = node("div", "wiki-home__tools");
  const image = imageSearch(api, choices, ids, signal, imageActions);
  if (image) tools.append(image);
  if (books.some(canLookupInLibrary)) tools.append(objectLookupButton(api, books, signal));
  if (tools.childElementCount) bar.append(tools);
  home.append(intro, bar, recent, directory(books), feature);
  host.append(home);
  const cleanup = attachSuggestions(home, api, ids, () => choices);
  void resume(recent, api, books, ids, signal);
  const access = books.find(item => item.id === "eldenring")?.capabilities;
  if (access?.wiki_topics === true || access?.reading_collections === true) {
    void loadTopics(feature, api.forDataset("eldenring"), ids, signal, access.wiki_topics !== true)
      .catch(() => { feature.hidden = true; });
  }
  return () => { controller.abort(); cleanup(); };
}

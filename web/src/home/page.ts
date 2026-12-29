import { deferWhilePressed, element as node } from "../dom";
import type { ApiClient } from "../api/client";
import type { DatasetChoice } from "../api/types";
import type { TopicCollections } from "../api/wiki-topics";
import { categoryDirectory } from "./directory";
import { loadRecent } from "./recent";
import { resumeSwitch } from "./resume-switch";
import { homePosition, saveHome, visitKeys } from "./position";
import { replacementVersions } from "../mod-replacement-intent";
import { datasetCoverageButton } from "../dataset-coverage";
import { datasetScopeLabel, datasetShortName, datasetTitle, datasetVersion, isNameOnlyCatalog } from "../dataset-selection";
import { t } from "../i18n";
import { selectionHref } from "../router";
import { toCatalogRequest } from "../search/catalog";
import { iconSearchButton } from "../search/icon-dialog";
import { multiIconButton, type MultiIconOptions } from "../search/multi-icon";
import { iconMethod } from "../search/multi-icon-source";
import { iconCount } from "../search/multi-state";
import { parseSearchState } from "../search/state";
import { attachSuggestions } from "../search/suggestions";
import { canLookupInLibrary, objectLookupButton } from "../search/icon-lookup";
import { loadTopics } from "./topics";
import { modShortcuts } from "./mod-shortcuts";
import "../topics/tiles.css";
import "./home.css";

function link(href: string, cls?: string, text?: string) {
  const item = node("a", cls, text);
  item.href = href;
  return item;
}

function homePanels(home: HTMLElement, signal: AbortSignal, restore?: () => void) {
  const refreshResume = resumeSwitch(home, signal);
  const ready = new Map<HTMLElement, HTMLElement>();
  const { pressed, run } = deferWhilePressed(home, signal);
  const showPanels = () => {
    for (const [slot, panel] of ready) slot.replaceWith(panel);
    ready.clear();
    refreshResume();
    restore?.();
  };
  return {
    pressed,
    async load(slot: HTMLElement, fill: (panel: HTMLElement) => Promise<void>) {
      const panel = slot.cloneNode() as HTMLElement;
      await fill(panel);
      if (signal.aborted || panel.hidden) return;
      ready.set(slot, panel);
      run(showPanels);
    },
  };
}

function search(navigate: (hash: string) => void, signal: AbortSignal, namesOnly: boolean) {
  const bar = node("div", "search-bar");
  const form = node("form", "wiki-home__query");
  form.role = "search";
  const label = node("label", "search-query");
  const input = node("input");
  input.type = "search";
  input.autocomplete = "off";
  input.name = "query";
  input.maxLength = 200;
  input.placeholder = namesOnly ? t("按中英文名称查找", "Search by name") : t("搜词条或描述", "Search by name, alias or description");
  input.ariaKeyShortcuts = "/";
  const key = node("kbd", "search-shortcut", "/");
  key.ariaHidden = "true";
  label.append(node("span", "field__label", t("搜索词条", "Search entries")), input, key);
  const submit = node("button", "button button--primary", t("搜索", "Search"));
  submit.type = "submit";
  form.append(label, submit);
  form.onsubmit = event => {
    event.preventDefault();
    saveHome(document.activeElement === input ? input : submit, input);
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
  return { bar, input };
}

type ImageActions = Pick<MultiIconOptions, "entryHref" | "resultActions" | "library">;

function imageSearch(
  api: ApiClient, choices: DatasetChoice[], ids: string[], signal: AbortSignal, actions?: ImageActions,
) {
  const selected = choices.filter(book => ids.includes(book.id) && book.available && !isNameOnlyCatalog(book));
  if (!selected.some(book => iconMethod(book) === "rgb" && iconCount(book) !== 0)) return;
  const state = () => parseSearchState(new URLSearchParams());
  if (ids.length > 1) {
    if (actions) return multiIconButton({ api, choices: selected, ...actions }, state, signal);
    return;
  }
  if (api.datasetId !== ids[0] || !api.iconSearch) return;
  return iconSearchButton(api.iconSearch.bind(api), api.datasetId, () => toCatalogRequest(state()), false, signal, { api, library: actions?.library });
}

export function libraryDirectory(book?: DatasetChoice) {
  if (book?.available && book.capabilities?.entry_links === true && book.capabilities.catalog === true
    && book.capabilities.detail === true && !isNameOnlyCatalog(book)) {
    if (book.id === "eldenring") return "boss-resistances";
    if (book.id === "convergence" || book.id === "the-hollow-throne") return "mod-changes";
  }
}

export function hasReplacementDirectory(books: DatasetChoice[], ids: string[]): boolean {
  const sides = ["eldenring", "onimusha-guide"];
  if (ids.length === 1 ? !sides.includes(ids[0]!) : !sides.every(id => ids.includes(id))) return false;
  return !!replacementVersions(books);
}

function directory(books: DatasetChoice[], ids: string[]) {
  const section = node("section", "wiki-home__directory");
  const top = node("div", "wiki-home__line");
  top.append(node("h2", "", t("分类目录", "Categories")));
  const routes = books.find(item => item.capabilities?.map_routes);
  if (routes) {
    const href = selectionHref(routes.id, ids, "#/map");
    top.append(link(href, "text-link", routes.id === "eldenring"
      ? t("地点与获取", "Find by location") : t("获取指引", "Acquisition guide")));
  }
  top.append(link("#/search", "text-link", t("全部词条", "All entries")));
  section.append(top);
  const quick = modShortcuts(books, ids);
  if (quick) section.append(quick);
  const list = categoryDirectory(books, ids);
  section.append(list);
  section.hidden = !list.childElementCount;
  return section;
}

export function mountHome(
  host: HTMLElement, api: ApiClient, choices: DatasetChoice[], ids: string[], navigate: (hash: string) => void,
  imageActions?: ImageActions, registry: DatasetChoice[] = choices,
) {
  const controller = new AbortController();
  const { signal } = controller;
  const books = choices.filter(book => book.available && ids.includes(book.id));
  const book = ids.length === 1 ? books[0] : undefined;
  const home = node("div", "wiki-home");
  const intro = node("header", "wiki-home__intro");
  const vanilla = book?.id === "eldenring";
  const title = ids.length > 1 ? t("跨库阅读", "Browse libraries")
    : vanilla ? t("艾尔登法环", "Elden Ring")
    : book ? datasetTitle(book) : t("交界地手记", "Lands Between Compendium");
  intro.append(node("h1", "", title));
  if (books.length) {
    const editions = book ? [vanilla ? t("原版图鉴", "Base game") : datasetScopeLabel(book), datasetVersion(book)]
      : books.map(datasetShortName);
    const meta = node("div", "wiki-home__edition");
    const names = editions.filter(Boolean).join(" · ");
    const caption = node("p", "", names);
    if (books.length > 3) {
      caption.textContent = editions.slice(0, 2).join(" · ") + t(` 等 ${books.length} 库`, ` + ${books.length - 2}`);
      caption.title = names;
    }
    if (books.length < ids.length) caption.append(t(` · ${ids.length - books.length} 库暂不可用`, ` · ${ids.length - books.length} unavailable`));
    meta.append(caption);
    if (books.some(item => item.catalog_summary)) meta.append(datasetCoverageButton(books));
    const shortcuts = node("div", "wiki-home__shortcuts");
    const directory = libraryDirectory(book);
    if (directory) shortcuts.append(link("#/" + directory, "text-link",
      vanilla ? t("首领抗性", "Boss resistances") : t("浏览改动", "Browse changes")));
    const base = books.find(item => item.id === "eldenring");
    if (!book && libraryDirectory(base) === "boss-resistances") {
      shortcuts.append(link(selectionHref("eldenring", ids, "#/boss-resistances"), "text-link", t("首领抗性", "Boss resistances")));
    }
    if (hasReplacementDirectory(registry, ids) && api.localReader?.()) {
      shortcuts.append(link("#/mod-replacements", "text-link", book?.id === "onimusha-guide"
        ? t("原版替换对照", "Original items") : t("鬼武者替换对照", "Onimusha replacements")));
    }
    intro.append(meta);
    if (shortcuts.childElementCount) intro.append(shortcuts);
  }
  const recent = node("section", "wiki-home__recent");
  const checklist = node("section", "wiki-home__collection-resume");
  const pairs = node("section", "wiki-home__pairs");
  recent.dataset.resume = "recent";
  checklist.dataset.resume = "collections";
  pairs.dataset.resume = "pairs";
  const feature = node("section", "wiki-home__topics");
  recent.hidden = checklist.hidden = pairs.hidden = feature.hidden = true;
  const { bar, input } = search(navigate, signal, !!books.length && books.every(isNameOnlyCatalog));
  const tools = node("div", "wiki-home__tools");
  const image = imageSearch(api, choices, ids, signal, imageActions);
  if (image) tools.append(image);
  if (books.some(canLookupInLibrary)) tools.append(objectLookupButton(api, books, signal));
  if (tools.childElementCount) bar.append(tools);
  home.append(intro, bar, recent, checklist, pairs, directory(books, ids), feature);
  host.append(home);
  const panels = homePanels(home, signal, homePosition(home, input, signal));
  void panels.load(recent, panel => loadRecent(panel, api, books, ids, signal, input, panels.pressed,
    (link, key) => visitKeys.set(link, key))).catch(() => {});
  if (books.filter(item => item.capabilities?.detail === true && !isNameOnlyCatalog(item)).length >= 2) {
    void panels.load(pairs, async panel => {
      const { loadReadingPairs } = await import("./reading-pairs");
      if (!signal.aborted) await loadReadingPairs(panel, api, books, ids, signal, input, panels.pressed);
    }).catch(() => {});
  }
  const original = books.find(item => item.id === "eldenring");
  const access = original?.capabilities;
  let library: Promise<TopicCollections | undefined> | undefined;
  if (original && !isNameOnlyCatalog(original) && (access?.wiki_topics === true || access?.reading_collections === true)) {
    const client = api.forDataset("eldenring");
    const readingOnly = access.wiki_topics !== true;
    const index = readingOnly ? undefined : Promise.resolve().then(() => client.wikiTopics(signal)).catch(() => undefined);
    const catalog = Promise.resolve().then(() => client.wikiCollections(signal, undefined, readingOnly)).catch(() => undefined);
    library = Promise.all([catalog, index]).then(([data, records]) => {
      if (signal.aborted || data?.dataset_id !== "eldenring" || !data.build_id
        || client.datasetId !== "eldenring" || (records && records.build_id !== data.build_id)) return;
      return data;
    });
    void library.then(data => {
      if (!signal.aborted && data?.items.length) input.placeholder = t("搜词条、描述或专题", "Search entries, descriptions or topics");
    });
    void panels.load(feature, panel => loadTopics(panel, client, ids, signal, readingOnly, library, index)).catch(() => {});
    if (!readingOnly && vanilla) {
      void panels.load(checklist, async panel => {
        const { loadCollectionResume } = await import("./collection-resume");
        if (!signal.aborted) await loadCollectionResume(panel, client, original, ids, signal, library);
      }).catch(() => {});
    }
  } else if (book && !vanilla && book.id === api.datasetId) {
    void panels.load(feature, async panel => {
      const { loadModMechanics } = await import("../mod-mechanics");
      await loadModMechanics(panel, api, book, signal);
    }).catch(() => {});
  }
  if (ids.length > 1 && books.filter(item => item.id !== "eldenring").length > 1) {
    const shelf = node("section", "mod-mechanics-shelf");
    shelf.hidden = true;
    home.append(shelf);
    void panels.load(shelf, async panel => {
      const { loadModMechanicsShelf } = await import("../mod-mechanics-shelf");
      if (!signal.aborted) await loadModMechanicsShelf(panel, api, books, ids, signal);
    }).catch(() => {});
  }
  const cleanup = attachSuggestions(home, api, ids, () => choices, undefined, library);
  return () => { controller.abort(); cleanup(); };
}

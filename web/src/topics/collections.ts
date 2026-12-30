import type { EntrySummaryItem } from "../api/types";
import { hasItemRoutes } from "../api/wiki-topics";
import type { Collection, CollectionAcquisitions, CollectionRecord, TopicCollections, TopicDirectory, WikiTopics } from "../api/wiki-topics";
import { button, deferWhilePressed } from "../dom";
import { methodLabel, regionName } from "../entry-detail/acquisition-view";
import { aliasKey, entryTypeLabel } from "../entry-detail/entry-controls";
import { collectionTile, indexTile, loadCovers } from "../home/topics";
import { displayEntryNames, t } from "../i18n";
import { acquisitionHash, entryHash } from "../router";
import { control, icon, node, paintIcons, preview, watchSearch } from "./details";
import { collectionProgress } from "./collection-progress";
import { directoryEntries } from "./directory-entries";
import type { TopicOptions, TopicView } from "./page";
import { playstyle, playstyles, topicTerms } from "./playstyles";
import { revealStart, topicActive, topicOffset, topicPosition } from "./position";

function directory(host: HTMLElement, library: TopicCollections | TopicDirectory, options: TopicOptions, indexes?: WikiTopics) {
  const live = library.build_id === indexes?.build_id
    ? indexes.items.filter(row => row.availability === "available" && row.total) : [];
  const tiles = new Map(library.items.map(item => [item, collectionTile(item)]));
  const byEntry = !options.readingOnly && "names" in library && Object.keys(library.names).length
    ? directoryEntries(tiles, library.names) : undefined;
  const words = new Map<HTMLAnchorElement, string>();
  for (const [item, link] of tiles) {
    words.set(link, aliasKey([item.title, item.title_en, item.lead, item.lead_en, ...(topicTerms[item.slug] ?? []),
      ...item.chapters.flatMap(ch => [ch.label, ch.label_en, ch.blurb, ch.blurb_en])].join(" ")));
  }
  const find = node("input");
  find.type = "search";
  find.maxLength = 96;
  find.placeholder = byEntry ? "玩法或词条，空格分隔" : t("玩法、流派或专题", "Find a playstyle or topic");
  find.ariaLabel = byEntry ? "搜玩法或词条名，多个词用空格分开" : find.placeholder;
  const bar = node("div", "collection-filter");
  const choices = node("div");
  choices.role = "group";
  choices.ariaLabel = t("专题分类", "Topic categories");
  const picker = node("select", "topic-picker");
  picker.ariaLabel = choices.ariaLabel;
  const empty = node("p", "topic-note");
  empty.role = "status";
  const view = options.read();
  const prior = view?.id === "collections" && !view.selected && view.build === library.build_id ? view.filter : undefined;
  let selected = prior?.group ?? options.query.get("group") ?? "";
  find.value = prior?.term ?? "";
  const groups = new Map<string, HTMLElement>();
  const choose = (id: string) => {
    if (!id) find.value = "";
    selected = id;
    filter();
  };
  const choice = (id: string, title: string) => {
    const pick = button(title, () => choose(id), "text-link");
    pick.value = id;
    choices.append(pick);
    picker.add(new Option(title, id));
  };
  choice("", t("全部分类", "All topics"));
  const group = (id: string, heading: string, links: HTMLAnchorElement[]) => {
    if (!links.length) return;
    choice(id, heading);
    const section = node("section", "collection-group");
    groups.set(id, section);
    for (const link of links) link.dataset.topicKey = link.hash;
    section.append(node("h2", "", heading), ...links);
    host.append(section);
  };
  function filter() {
    if (host.isConnected) revealStart(host);
    const terms = find.value.trim().split(/\s+/).map(aliasKey).filter(Boolean);
    picker.value = selected;
    for (const tab of choices.querySelectorAll("button")) tab.ariaPressed = String(tab.value === selected);
    let found = false;
    for (const [id, section] of groups) {
      let show = false;
      for (const link of section.querySelectorAll("a")) {
        const text = words.get(link) ?? aliasKey(link.textContent);
        link.hidden = !(byEntry ? byEntry(link, text, terms) : terms.every(term => text.includes(term)));
        if (!link.hidden) show = true;
      }
      section.hidden = !show || !!selected && selected !== id;
      if (!section.hidden) found = true;
    }
    empty.textContent = found ? "" : t("没有匹配的专题。", "No matches. Try another word or choose All.");
  }
  const links = (test: (item: Collection) => boolean) => library.items.filter(test).map(item => tiles.get(item)!);
  for (const style of playstyles) group(style[0], t(style[1], style[2]), links(item => playstyle(item.slug) === style));
  group("themes", t("主题阅读", "Themes"), links(item => !item.target && !playstyle(item.slug)));
  group("sets", t("收集一览", "Collections"), [
    ...live.filter(row => row.id === "remembrances").map(indexTile),
    ...links(item => !!item.target),
  ]);
  group("quests", t("支线查阅", "Quest reference"), live.filter(row => row.id === "quest-choices").map(indexTile));
  if (tiles.size > 4 || groups.has(selected)) {
    if (!groups.has(selected)) selected = "";
    const results = node("div");
    results.append(empty, ...groups.values());
    bar.append(find, picker, choices);
    host.append(bar, results);
    picker.onchange = () => choose(picker.value);
    watchSearch(find, filter);
    filter();
    return () => ({ term: find.value, group: selected });
  }
}

function articleKind({ subcategory, entity_type }: EntrySummaryItem) {
  return subcategory === "arrow" || subcategory === "bolt" ? "ammo" : entity_type;
}

function article(item: EntrySummaryItem | undefined, selected: boolean, build: string) {
  if (!item?.name_zh && !item?.name_en) throw new Error("Missing topic entry");
  const { entity_id: id } = item;
  const kind = articleKind(item);
  const name = displayEntryNames(item.name_zh, item.name_en).primary;
  const row = node("li", "collection-item");
  const detail = node("a", "topic-article");
  detail.href = entryHash(id);
  detail.dataset.topicKey = id;
  if (selected) detail.ariaCurrent = "true";
  const label = node("span", "", name);
  const subtitle = node("small", "topic-note");
  label.append(subtitle);
  detail.append(icon(id, name, kind), label);
  row.append(detail);
  const button = preview(id, name);
  button.dataset.topicKey = id + "/preview";
  row.append(button);
  const route = node("a", "text-link");
  function select(first?: CollectionRecord, unknown = false) {
    const summary = first ? [regionName(first), methodLabel(first.acquisition_type)].filter(Boolean).join(" · ")
      : unknown ? t("获取方式未知", "Acquisition unknown") : entryTypeLabel(kind);
    subtitle.textContent = item!.is_dlc ? "DLC · " + summary : summary;
    if (!first) return;
    if (!route.parentNode) {
      route.dataset.topicKey = id + "/get";
      route.dataset.build = build;
      button.before(route);
    }
    const recipe = first.acquisition_type === "crafting";
    route.textContent = recipe ? t("制作", "Craft") : t("获取", "Obtain");
    route.href = acquisitionHash(id, first.acquisition_id, build);
    route.dataset.acquisitionId = first.acquisition_id;
    route.ariaLabel = recipe ? t(`制作${name}`, `Craft ${name}`) : t(`获取${name}`, `How to obtain ${name}`);
  }
  return { row, select };
}

async function chapterList(
  host: HTMLElement, item: Collection, options: TopicOptions, build: string,
  signal: AbortSignal, prior?: TopicView["filter"], focus?: string,
) {
  const { api, query, readingOnly } = options;
  const local = readingOnly ? undefined : signal;
  const pick = query.get("pick");
  const read = () => api.collectionAcquisitions(item, build, signal).catch(() => undefined);
  const request = local && hasItemRoutes(item) ? read() : undefined;
  // A saved source filter requires the actual routes. Other chapters can be read while they load.
  const [entries, initial] = await Promise.all([
    api.entrySummaries(item.chapters.flatMap(ch => ch.entries), signal, build),
    request && !prior?.method ? Promise.race([request, new Promise<null>(resolve => setTimeout(resolve, 600, null))]) : request,
  ]);
  if (!topicActive(api, signal)) return;
  const bar = node("div", "chapter-filter");
  const search = node("input");
  search.type = "search";
  search.ariaLabel = search.placeholder = t("在本专题内查找", "Search this topic");
  search.maxLength = 96;
  search.value = prior?.term ?? "";
  const group = control("topic-chapters", t("全部章节", "All chapters"), [], String, null);
  const scope = control("topic-scope", t("全部范围", "Base game & DLC"), ["base", "dlc"],
    key => key === "base" ? t("本篇", "Base game") : "DLC", prior?.scope ?? null);
  const items = [...entries.values()];
  const kind = control("topic-type", t("全部类别", "All types"), items.map(articleKind), entryTypeLabel, prior?.kind ?? null);
  const empty = node("p", "topic-note");
  empty.role = "status";
  bar.append(search, group);
  const mixed = new Set(items.map(row => row.is_dlc));
  if (mixed.has(true) && mixed.has(false)) bar.append(scope);
  else scope.value = "";
  if (kind.length > 2) bar.append(kind);
  else kind.value = "";
  const method = control("topic-method", t("全部途径", "All sources"), [], String, null);
  const routes = new Map<string, CollectionRecord[]>();
  if (item.chapters.length > 1) host.append(bar);
  const checklist = node("div");
  if (local) host.append(checklist);
  if (bar.parentNode || local) host.append(empty);
  const completeSet = !!item.target;
  const chapters = item.chapters.map(chapter => {
    const section = node("section", "collection-chapter");
    const intro = node("div", "");
    intro.append(node("h2", "", t(chapter.label, chapter.label_en)), node("p", "", t(chapter.blurb, chapter.blurb_en)));
    const list = node("ul", "");
    const key = chapter.entries[0]!;
    group.add(new Option(t(chapter.label, chapter.label_en), key, false, prior?.group === key));
    const rows = chapter.entries.map(id => {
      const entry = entries.get(id)!;
      const { row, select } = article(entry, id === pick, build);
      list.append(row);
      return { id, row, select, dlc: entry.is_dlc, type: articleKind(entry), name: aliasKey([entry.name_zh, entry.name_en].join(" ")) };
    });
    const words = aliasKey([chapter.label, chapter.label_en, chapter.blurb, chapter.blurb_en].join(" "));
    section.append(intro, list);
    host.append(section);
    return { section, key, rows, words };
  });
  paintIcons(host, entries);
  let progress: ReturnType<typeof collectionProgress> | undefined;
  const filter = () => {
    const term = aliasKey(search.value);
    const matches = (record: CollectionRecord) => !method.value || record.acquisition_type === method.value;
    const eligible = ({ id, type, dlc }: typeof chapters[number]["rows"][number]) =>
      (!progress || progress.includes(id)) && (!kind.value || type === kind.value) && (!scope.value || dlc === (scope.value === "dlc"));
    // Narrowing a name match must not turn a mention in another chapter into a result.
    const byName = chapters.some(ch => ch.rows.some(row => row.name.includes(term)));
    let found = false;
    for (const { section, key, rows, words } of chapters) {
      const context = !byName && words.includes(term);
      let visible = false;
      for (const item of rows) {
        const records = routes.get(item.id);
        const route = records?.find(record => matches(record) && (!term || byName || context
          || aliasKey([regionName(record), methodLabel(record.acquisition_type)].join(" ")).includes(term)));
        item.row.hidden = !eligible(item) || !!method.value && !route || !context && !item.name.includes(term) && (byName || !route);
        if (!item.row.hidden) {
          item.select(route, completeSet && !!records);
          visible = true;
        }
      }
      section.hidden = !visible || !!group.value && key !== group.value;
      if (!section.hidden) found = true;
    }
    empty.textContent = found || pending.ariaDisabled === "true" ? "" : t("没有匹配的词条。", "No matches. Try another term or filter.");
  };
  if (local) {
    const rows = new Map(chapters.flatMap(chapter => chapter.rows.map(item => [item.id, item.row] as const)));
    progress = collectionProgress(checklist, item.slug, build, rows, local, filter, prior?.uncheckedOnly);
  }
  watchSearch(search, filter, local);
  group.onchange = scope.onchange = kind.onchange = method.onchange = filter;
  let savedMethod = prior?.method;
  const reset = button(t("重置", "Reset"), () => {
    savedMethod = undefined;
    search.value = group.value = scope.value = kind.value = method.value = "";
    progress?.reset();
    filter();
    search.focus({ preventScroll: true });
  });
  bar.append(reset);
  const pending = button("", () => {
    if (pending.ariaDisabled !== "true") wait(read());
  }, "button button--quiet topic-retry");
  const guard = request && !initial ? deferWhilePressed(host, signal) : undefined;
  function addRoutes(data: CollectionAcquisitions) {
    const methods = new Set(data.items.flatMap(row => row.records.map(record => record.acquisition_type)));
    for (const row of data.items) routes.set(row.entity_id, row.records);
    if (methods.size > 1 || data.items.some(row => !row.records.length)) {
      for (const key of methods) {
        if (key !== "unknown") method.add(new Option(methodLabel(key), key, false, savedMethod === key));
      }
      if (method.length > 1) reset.before(method);
    }
    if (document.activeElement === pending) {
      const next = method.isConnected ? method : bar.isConnected ? search : host.querySelector<HTMLElement>(".topic-article");
      next?.focus({ preventScroll: true });
    }
    pending.remove();
  }
  function wait(loading: Promise<CollectionAcquisitions | undefined>) {
    pending.ariaDisabled = "true";
    pending.textContent = t("查找途径…", "Loading sources…");
    void loading.then(data => guard?.run(() => {
      if (!topicActive(api, signal)) return;
      const anchor = document.activeElement?.closest<HTMLElement>(".collection-item");
      const top = anchor?.getBoundingClientRect().top;
      pending.ariaDisabled = "false";
      if (data) addRoutes(data);
      else pending.textContent = t("重试获取方式", "Retry sources");
      filter();
      const route = anchor?.querySelector<HTMLElement>("[data-acquisition-id]");
      if (route && route.dataset.topicKey === focus && document.activeElement?.matches(".topic-article")) {
        route.focus({ preventScroll: true });
      }
      const offset = topicOffset(anchor ?? undefined, top);
      if (offset && top !== undefined && top >= 0 && top < innerHeight) scrollBy({ top: offset, behavior: "instant" });
    }));
  }
  if (initial) addRoutes(initial);
  else if (request) {
    (bar.parentNode ? reset : empty).before(pending);
    if (focus?.endsWith("/get")) {
      for (const event of ["pointerdown", "keydown"]) host.addEventListener(event, () => { focus = undefined; }, { once: true, signal });
    }
    wait(request);
  }
  filter();
  return () => ({
    term: search.value, group: group.value, scope: scope.value, kind: kind.value,
    method: method.value, uncheckedOnly: progress?.uncheckedOnly(),
  });
}

export async function renderCollections(
  root: HTMLElement, title: HTMLElement, status: HTMLElement, options: TopicOptions, signal: AbortSignal,
) {
  const { api, query, readingOnly } = options;
  const slug = query.get("set");
  const [library, indexes] = await Promise.all([
    !slug && !readingOnly && api.wikiDirectory ? api.wikiDirectory(signal).catch(error => {
      if (!topicActive(api, signal)) throw error;
      return api.wikiCollections(signal);
    }) : api.wikiCollections(signal, undefined, readingOnly),
    slug || readingOnly ? undefined : api.wikiTopics(signal).catch(() => undefined),
  ]);
  if (!topicActive(api, signal)) return;
  const build = library.build_id;
  const host = node("div", "collection-content");
  let filters;
  if (!slug) {
    filters = directory(host, library, options, indexes);
    if (host.childElementCount) status.remove();
    else status.textContent = t("当前版本暂无专题。", "No topics in this edition.");
  } else {
    const item = library.items.find(entry => entry.slug === slug);
    if (!item) {
      status.textContent = t("此版本未收录该专题。", "This topic is unavailable in this edition.");
      return;
    }
    title.textContent = t(item.title, item.title_en);
    const lead = node("p", "collection-lead", t(item.lead, item.lead_en));
    root.append(lead, status);
    const style = playstyle(slug);
    const prior = options.read();
    const resume = options.from && (/^#\/saved(?:\?|$)/.test(options.from)
      || query.has("pick") && /^#\/home(?:\?|$)/.test(options.from));
    const saved = prior?.id === "collections" && prior.selected === slug && prior.build === build ? prior : undefined;
    filters = await chapterList(host, item, options, build, signal,
      saved?.filter ?? (!prior && resume ? { group: "", term: "", uncheckedOnly: false } : undefined), saved?.focus);
    if (!topicActive(api, signal)) return;
    host.prepend(lead);
    if (style) {
      const next = library.items.filter(other => other !== item && playstyle(other.slug) === style);
      if (next.length) {
        const section = node("section", "collection-group");
        section.append(node("h2", "", t("换个打法", "Try another approach")));
        for (const other of next) {
          const link = collectionTile(other);
          link.dataset.topicKey = link.hash;
          section.append(link);
        }
        host.append(section);
      }
    }
    if (item.target) {
      status.textContent = t("本篇", "Base game");
      title.after(status);
    } else status.remove();
  }
  root.append(host);
  loadCovers(host, api, build, signal);
  const rememberOrigin = topicPosition(host, options, build, signal, undefined, filters);
  return slug ? { build_id: build, rememberOrigin } : undefined;
}

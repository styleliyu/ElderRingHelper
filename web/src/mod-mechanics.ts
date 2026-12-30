import { ApiClientError, type ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse, EntrySummaryItem, ModItemFact } from "./api/types";
import { originQuery } from "./atlas-navigation";
import { datasetRelease, datasetShortName, isNameOnlyCatalog } from "./dataset-selection";
import { button, element as el, textLink } from "./dom";
import { visitKeys } from "./home/position";
import { displayEntryNames, getLocale, t } from "./i18n";
import { mechanicGroups, mechanicTopic, pickMechanics, topics } from "./mod-mechanic-topics";
import { guideFact, mechanicPreview, mechanicTerms, visible } from "./mod-mechanic-categories";
import { mechanicsLookup, type MechanicIndex, type MechanicNote as Note, type MechanicTitle } from "./mod-mechanics-directory";
import { entryHash, selectionHref } from "./router";
import type { CatalogResponse } from "./search/catalog";
import { guardPendingRows } from "./search/interaction";
import { cardFactText, playerName } from "./search/player-display";
import "./mod-mechanics.css";

export type MechanicPage = CatalogResponse & { build_id: string; dataset_id?: string };

export function hasModMechanics(owner: string) {
  return topics.has(owner);
}

export function mechanicNoteQuery(owner: string) {
  return new URLSearchParams({ include: owner.endsWith("-guide") ? "overview" : "mechanic" });
}

export function ownsModMechanic(owner: string, id: string) {
  const prefix = owner === "convergence" ? "conv" : owner === "the-hollow-throne" ? "tht" : owner;
  return topics.has(owner) && typeof id === "string" && id.startsWith("er:mechanic:" + prefix + "-")
    && /^er:mechanic:[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id);
}

export function modMechanicRows(page: MechanicPage, owner: string) {
  return page.items.filter(row => row.type === "mechanic" && playerName(row.name) && ownsModMechanic(owner, row.id)
    && (owner.endsWith("-guide") || row.mod_diff === "added" || row.mod_diff === "modified"));
}

export function guideCondition(facts: ModItemFact[], labels: RegExp) {
  return facts.filter(fact => labels.test(fact.label_zh)).map(guideFact).find(Boolean) ?? "";
}

function guideNote(detail: EntryDetailResponse, book: DatasetChoice, source?: ModItemFact): Note | undefined {
  const card = detail.mod_item;
  if (detail.entry.subcategory !== "mod_guide" || !card || !Array.isArray(card.facts)
    || !detail.sections.some(row => row.kind === "overview" && row.availability === "available")) return;
  const summary = visible(t(card.summary_zh, card.summary_en));
  if (!summary) return;
  const condition = guideCondition(card.facts, /条件|要求|限制|适用范围|时机|触发|操作|输入|按住|点按|形态|负重/);
  const version = source ?? card.facts.find(fact => /^(适用版本|版本|资料版本|版本记录)$/.test(fact.label_zh));
  const full = guideFact(version);
  const text = full && version ? cardFactText(version).replace(/ · Wiki 资料$/u, "") : "";
  const compact = mechanicRevision(book, text);
  const reference = text.match(/单体版|独立版/u)?.[0];
  const guideVersion = compact !== text && reference ? compact + " · 操作参考" + reference
    : /参照原版|默认键位/u.test(text) ? text : compact;
  return {
    summary, condition, guideVersion,
    source: [t("图鉴摘录", "Guide excerpt"), full].filter(Boolean).join(" · "),
  };
}

// Clever's applicability field also describes the evidence specific to each article.
export function mechanicRevision(book: DatasetChoice, version?: string) {
  if (book.id === "clever-guide" && version) {
    const release = /^(\d+(?:\.\d+)+)-guide-\d{4}-\d{2}-\d{2}(?:\.\d+)?$/.exec(datasetRelease(book))?.[1];
    const pack = "整包 " + release;
    const applies = version.replace(/，依据 \d+\.\d+ 改动/u, "");
    if (release && applies.includes(pack) && applies.match(/\d+\.\d+[\w.+-]*/g)?.every(tag => tag === release)) return pack;
  }
  return version;
}

export function mechanicEdition(item: EntryDetailResponse | EntrySummaryItem) {
  return item.mod_item?.facts?.find(row => row.label_zh === "适用版本")?.value_zh.trim();
}

function gameNote(detail: EntryDetailResponse, book: DatasetChoice, manual: boolean): Note | undefined {
  const section = detail.sections.find(row => row.kind === "mechanic");
  const data = section?.data;
  if (!section || !data || data.dataset_id !== book.id || data.mode !== "standard" || section.availability !== "available"
    || section.context.context !== "shared" || !section.source_refs?.length) return;
  const release = datasetRelease(book);
  const version = section.context.game_version;
  if (!version || (version !== release && version !== release.replace(/\/regulation-\d+$/, ""))) return;
  const evidence = data.evidence_level === "game_text" ? t("游戏说明", "Game text")
    : data.evidence_level === "game_param" ? t("游戏数值", "Game stats")
    : data.evidence_level === "author_manual" ? t("作者教程", "Author guide") : "";
  const summary = visible(data.summary);
  const scope = Array.isArray(data.applies_to) ? data.applies_to.map(visible) : [];
  const condition = scope.length && scope.every(Boolean)
    ? t("适用", "Applies to") + " · " + scope.join(t("、", ", ")) : "";
  // A manual pick can rely on either visible field. Presets require both.
  if (!evidence || !(manual ? summary || condition : summary && condition)) return;
  return {
    summary, condition,
    source: t("标准模式", "Standard mode") + " · " + evidence,
  };
}

export function modMechanicNote(detail: EntryDetailResponse, book: DatasetChoice, source?: ModItemFact, manual = false) {
  if (isNameOnlyCatalog(book) || !ownsModMechanic(book.id, detail.entry.entity_id)
    || ("dataset_id" in detail && detail.dataset_id !== book.id)
    || detail.entry.entity_type !== "mechanic" || detail.entry.availability !== "available") return;
  return book.id.endsWith("-guide") ? guideNote(detail, book, source) : gameNote(detail, book, manual);
}

export function mechanicsDirectory(owner: string, ids: string[] = [owner]) {
  const query = new URLSearchParams({ category: "mechanics" });
  if (ids.length > 1) query.set("show", owner);
  return selectionHref(owner, ids, "#/search?" + query);
}

type Library = {
  api: ApiClient;
  book: DatasetChoice;
  signal: AbortSignal;
  current: () => boolean;
  stale: () => void;
};

export function mechanicDirectory({ api, book, signal, current, stale }: Library, comparison?: string[]) {
  const owner = book.id;
  const guide = owner.endsWith("-guide");
  const namesOnly = isNameOnlyCatalog(book);
  const index: MechanicIndex = { build: "", rows: [], loaded: 0, total: 0, limited: false };
  const seen = new Set<string>();

  async function nextPage() {
    if (!current()) return false;
    const offset = index.loaded;
    try {
      const page = await api.catalog<MechanicPage>({ types: ["mechanic"], scope: "all", limit: 100, offset }, signal);
      if (!current()) return false;
      if (!page.build_id?.trim() || (page.dataset_id !== undefined && page.dataset_id !== owner)
        || (index.build && (page.build_id !== index.build || page.total !== index.total))) {
        stale();
        return false;
      }
      if (page.offset !== offset || !Array.isArray(page.items) || page.items.length > 100
        || !Number.isSafeInteger(page.total) || page.total < offset + page.items.length
        || (!page.items.length && offset < page.total)) return false;

      // The catalogue need not carry a dataset ID. Bind visible titles to this book and build in one batch.
      const eligibleRows = modMechanicRows(page, owner);
      const titles = comparison ? eligibleRows : page.items.filter(row => row.type === "mechanic" && ownsModMechanic(owner, row.id)
        && playerName(row.name));
      const unique = new Set(titles.map(row => row.id));
      if (unique.size !== titles.length || titles.some(row => seen.has(row.id))) return false;
      const entries = await api.entrySummaries([...unique], signal, page.build_id);
      if (!current()) return false;
      const eligible = new Set(eligibleRows.map(row => row.id));
      const rows: MechanicTitle[] = [];
      for (const row of titles) {
        const item = entries.get(row.id);
        const name = playerName(row.name);
        if (!item || item.entity_id !== row.id || item.entity_type !== "mechanic") continue;
        const title = playerName(displayEntryNames(name, playerName(row.name_en)).primary);
        if (!title) continue;
        const readable = !namesOnly && !!datasetRelease(book) && eligible.has(row.id)
          && playerName(item.name_zh) === name && (!guide || !!item.mod_item);
        if (comparison && (!readable || !visible(title) || (guide && item.subcategory !== "mod_guide"))) continue;
        rows.push({
          id: row.id, name, title, href: selectionHref(owner, comparison ?? [owner], entryHash(row.id)), readable,
          topic: readable && !comparison ? mechanicTopic(owner, name) : undefined,
          terms: readable && !comparison ? mechanicPreview(item) : undefined,
          subcategory: item.subcategory, source: readable ? item.mod_item?.source_version : undefined,
          edition: comparison && guide ? mechanicEdition(item) : undefined,
        });
      }
      for (const id of unique) seen.add(id);
      index.build = page.build_id;
      index.total = page.total;
      index.loaded += page.items.length;
      index.limited ||= rows.length !== page.items.length || (page.type_unfiltered_total ?? 0) > page.total
        || (book.catalog_summary?.type_counts?.mechanic ?? 0) > page.total;
      index.rows.push(...rows);
      return true;
    } catch (error) {
      if (error instanceof ApiClientError && error.kind === "invalid-response") stale();
      return false;
    }
  }
  return { index, nextPage };
}

function noteReader({ api, book, signal, current, stale }: Library, index: MechanicIndex) {
  const notes = new Map<string, Promise<Note | undefined>>();
  let edition: { profile: string; data?: string | null; guide?: string } | undefined;

  async function load(row: MechanicTitle) {
    const detail = await api.entryDetail<EntryDetailResponse>(row.id, mechanicNoteQuery(book.id), signal);
    if (!current() || detail.status !== "found") return;
    if (detail.build_id !== index.build || ("dataset_id" in detail && detail.dataset_id !== book.id)
      || (edition && (detail.profile !== edition.profile || detail.data_version !== edition.data))) {
      stale();
      return;
    }
    if (detail.entry?.entity_id !== row.id || detail.entry.subcategory !== row.subcategory
      || playerName(detail.entry.name_zh) !== row.name) return;
    const note: Note | undefined = modMechanicNote(detail, book, row.source);
    if (!note) return;
    const facts = book.id.endsWith("-guide") ? detail.mod_item?.facts ?? [] : [];
    const version = book.id.endsWith("-guide") ? mechanicEdition(detail) : undefined;
    const revision = mechanicRevision(book, version);
    if ((revision && edition?.guide && revision !== edition.guide)
      || (row.source?.label_zh === "适用版本" && version !== row.source.value_zh.trim())) return;
    edition = { profile: detail.profile, data: detail.data_version, guide: revision || edition?.guide };
    const label = row.topic?.condition;
    if (label) note.condition = guideCondition(facts, label) || note.condition;
    note.terms = mechanicTerms(detail);
    return note;
  }

  return async (row: MechanicTitle) => {
    if (!current() || !row.readable) return;
    let request = notes.get(row.id);
    if (!request) {
      request = load(row).catch(() => undefined);
      notes.set(row.id, request);
    }
    const note = await request;
    if (!note && notes.get(row.id) === request) notes.delete(row.id);
    return current() ? note : undefined;
  };
}

export async function loadModMechanics(
  host: HTMLElement, api: ApiClient, book: DatasetChoice, signal: AbortSignal, restorePosition?: () => void, retrying = false,
): Promise<void> {
  if (!retrying) {
    host.hidden = true;
    host.replaceChildren();
  }
  const owner = book.id;
  const priorities = topics.get(owner);
  const namesOnly = isNameOnlyCatalog(book);
  const release = datasetRelease(book);
  const locale = getLocale();
  let changed = false;
  const current = () => !changed && !signal.aborted && api.datasetId === owner && book.id === owner && book.available
    && getLocale() === locale && namesOnly === isNameOnlyCatalog(book) && datasetRelease(book) === release
    && book.capabilities?.catalog !== false && book.capabilities?.detail !== false
    && (!book.release || (book.release.dataset === owner && book.release.game === "eldenring"));
  if (!current() || !priorities || book.catalog_summary?.type_counts?.mechanic === 0) return;
  const line = el("div", "wiki-home__line");
  const heading = el("h2", undefined, t("机制目录", "Mechanic index"));
  const all = textLink(mechanicsDirectory(owner), t("全部机制", "All mechanics"));
  visitKeys.set(all, "mechanics");
  line.append(heading, all);
  const stale = () => {
    if (!current()) return;
    changed = true;
    host.hidden = false;
    line.replaceChildren(heading, all);
    host.replaceChildren(line, el("p", "muted", "当前目录版本已变化，请从“全部机制”重新查看。"));
  };
  const library = { api, book, signal, current, stale };
  const { index, nextPage } = mechanicDirectory(library);
  if (!await nextPage()) {
    if (!current()) return;
    const retry = button("重试", async () => {
      retry.disabled = true;
      retry.textContent = "读取中…";
      await loadModMechanics(host, api, book, signal, restorePosition, true);
      if (current() && document.activeElement === document.body) host.querySelector<HTMLElement>("summary, button")?.focus();
    });
    host.replaceChildren(line, el("p", "muted", "暂时无法读取机制目录。"), retry);
    host.hidden = false;
    return;
  }
  if (!current()) return;
  if (!namesOnly && index.loaded < index.total) await nextPage();
  if (!current()) return;
  if (!index.rows.length && index.loaded === index.total) {
    if (retrying) host.replaceChildren(line, el("p", "muted", "暂无可读机制。"));
    return;
  }
  const read = noteReader(library, index);
  const available = index.rows.filter(row => row.readable);
  const groups = mechanicGroups(owner, available);
  const featured = available.length ? pickMechanics(available, priorities.flatMap(topic => topic.titles)) : pickMechanics(index.rows, []);
  const edition = (owner === "clever-guide" ? "整包" : datasetShortName(book)) + " " + release.split("-guide-")[0];
  const list = el("ul");
  list.setAttribute("aria-live", "polite");
  const select = el("select", "mod-mechanics__topic");
  const key: unknown = history.state?.homeView?.key;
  const directoryLink = typeof key === "string" && key.startsWith("m:");
  const saved = directoryLink ? key.slice(2) : key;
  const previous = typeof saved === "string" ? index.rows.find(row => {
    const url = new URL(row.href, location.href);
    return originQuery(url.search) + url.hash === saved;
  }) : undefined;
  if (groups.length >= 2) {
    select.setAttribute("aria-label", "选择玩法主题");
    for (const group of groups) {
      const selected = !!previous && group.ids.includes(previous.id);
      select.append(new Option(group.label, group.label, false, selected));
    }
    line.insertBefore(select, all);
  }

  guardPendingRows(host);
  let generation = 0;
  async function show() {
    if (!current()) return;
    const turn = ++generation;
    const ids = groups[select.selectedIndex]?.ids ?? featured;
    list.inert = true;
    // A partial list of titles moves the next link under a pressed finger as each note arrives.
    const rows = await Promise.all(ids.map(async id => {
      const row = index.rows.find(item => item.id === id)!;
      const li = el("li");
      const link = textLink(row.href, "", "mod-mechanics__link");
      link.append(el("h3", undefined, row.title));
      li.append(link);
      const note = await read(row);
      if (!note) return li;
      link.append(el("p", undefined, note.summary));
      const scope = /^适用 · 全部\s*\d+\s*个(.+)$/u.exec(note.condition)?.[1];
      const condition = scope && note.summary.includes(scope) ? "" : note.condition;
      const version = note.guideVersion?.startsWith(edition + " · ") ? note.guideVersion.slice(edition.length + 3) : note.guideVersion;
      const context = [condition, version && version !== edition && !row.title.includes(version) && !note.summary.includes(version) && version]
        .filter(Boolean).join(" · ");
      if (context) link.append(el("small", "muted", context));
      return li;
    }));
    if (!current() || generation !== turn) return;
    list.replaceChildren(...rows);
    list.inert = false;
  }

  select.addEventListener("change", show, { signal });
  const initial = groups[select.selectedIndex]?.ids ?? featured;
  const restore = previous && (directoryLink || !initial.includes(previous.id)) ? previous : undefined;
  if (available.length) heading.textContent = t("机制导览", "Mechanics");
  const lookup = mechanicsLookup({
    index, current, signal, nextPage, read, restore, restorePosition, subject: select,
    toggle(open) {
      select.hidden = open;
      if (open) list.remove();
      else {
        host.append(list);
        if (!list.childElementCount) void show();
      }
    },
  });
  if (!lookup.open) await show();
  if (!current()) return;
  host.classList.add("mod-mechanics");
  select.hidden = lookup.open;
  host.replaceChildren(line, lookup);
  if (!lookup.open) host.append(list);
  host.hidden = false;
}

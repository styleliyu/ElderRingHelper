import { type ApiClient } from "./api/client";
import type { DatasetChoice, EntrySummaryItem } from "./api/types";
import { datasetIds, datasetShortName } from "./dataset-selection";
import { readingPicker } from "./reading-picker";
import {
  fetchDetail, readingPairTitle, readingSide, requestHomeReadingPair, sameEdition, type ReadingPair,
} from "./entry-detail/reading-pairs";
import { internalGuideText } from "./entry-detail/source-links";
import {
  detailHash, parseDetailState, serializeDetailState, toDetailRequestQuery, validateDetailState,
} from "./entry-detail/state";
import { displayEntryNames } from "./i18n";
import { resolveRoute, selectionHref } from "./router";
import type { SavedLibrary } from "./saved";
import type { SavedDatasets } from "./saved-context";
import type { SavedRow } from "./saved-row";
import { ownsEntry } from "./search/multi-icon-source";
import { playerName } from "./search/player-display";

interface SavedReadingOptions {
  api?: Partial<Pick<ApiClient, "datasetId">>;
  library: Pick<SavedLibrary, "has">;
  selected: readonly string[];
  records: readonly SavedRow[];
  choices: () => SavedDatasets | undefined;
  signal: AbortSignal;
  current: () => boolean;
  remember: (link: HTMLAnchorElement) => void;
}

interface SavedReading {
  summary: (record: SavedRow, item: EntrySummaryItem) => void;
  refresh: () => void;
}

interface Article {
  owner: string;
  id: string;
  type: string;
  title: string;
  library: string;
  edition: string;
  link: HTMLAnchorElement;
  href: string;
  query: string;
}

function supportsReading(api: SavedReadingOptions["api"]): api is ApiClient {
  return !!api?.datasetId && "datasets" in api && typeof api.datasets === "function"
    && "forDataset" in api && typeof api.forDataset === "function";
}

function bookFor(choices: SavedDatasets | undefined, id: string): DatasetChoice | undefined {
  const matches = choices?.filter(choice => choice.id === id);
  const book = matches?.[0];
  if (matches?.length !== 1 || !book?.label || book.available !== true) return;
  const { release, capabilities } = book;
  if (capabilities?.catalog_names_only || capabilities?.detail === false || capabilities?.catalog === false
    || (release && (release.game !== "eldenring" || release.dataset !== id || !release.release?.trim()))) return;
  return { ...book, label: book.label, available: true };
}

function edition(book: DatasetChoice) {
  return JSON.stringify([book.id, book.release?.release, book.version, book.scope, !!book.mod_collection,
    !!book.capabilities?.entry_links, !!book.capabilities?.guide_mentions]);
}

function summaryTitle(item: EntrySummaryItem) {
  const zh = playerName(item.name_zh), en = playerName(item.name_en);
  if (!zh && !en) return;
  const name = displayEntryNames(zh, en).primary;
  if (name && !internalGuideText(name)) return name;
}

function savedSettings(link: HTMLAnchorElement, owner: string, id: string, ids: string[]) {
  if (link.href !== new URL(selectionHref(owner, ids, link.hash), location.href).href) return;
  const { route } = resolveRoute(link.hash);
  if (route.kind !== "entry" || route.entityId !== id) return;
  const state = parseDetailState(route.query);
  const query = serializeDetailState(state);
  if (validateDetailState(state) || route.query.size !== query.size) return;
  for (const [key, value] of route.query) {
    if (query.get(key === "upgrade_level" ? "upgrade" : key) !== value) return;
  }
  return query.toString();
}

async function verifyArticle(api: ApiClient, book: DatasetChoice, article: Article, signal: AbortSignal) {
  const { owner, id, type } = article;
  const client = api.forDataset(owner);
  if (signal.aborted || client.datasetId !== owner) throw new Error("Library changed");
  const info = await client.diagnostics(signal);
  const build = info.detail?.build_id;
  if (signal.aborted || client.datasetId !== owner || info.status !== "ready" || !info.capabilities.detail
    || ("dataset_id" in info && info.dataset_id !== owner) || (info.profile && info.profile !== "local-full")
    || info.detail?.status !== "ready" || typeof build !== "string" || !build.trim()) throw new Error("Edition changed");
  const entry = (await client.entrySummaries([id], signal, build)).get(id);
  if (signal.aborted || client.datasetId !== owner || entry?.entity_id !== id
    || entry.entity_type !== type || !summaryTitle(entry)) throw new Error("Entry unavailable");
  // Plain bookmarks carry no historic weapon settings. Freeze this library's actual defaults independently.
  const query = new URLSearchParams(article.query);
  const detail = await fetchDetail(client, owner, id, signal, build, toDetailRequestQuery(parseDetailState(query)));
  const side = readingSide(book, detail, query);
  if (signal.aborted || !side || detail.entry.entity_type !== type || !readingPairTitle(detail)) {
    throw new Error("Entry or settings changed");
  }
  return side;
}

function handOff(api: ApiClient, library: SavedReadingOptions["library"], pair: ReadingPair, link: HTMLAnchorElement) {
  requestHomeReadingPair(api, pair, link.href, (book, detail) =>
    pair.every(side => library.has(side.dataset, { kind: "entry", id: side.id, label: "" }))
    && pair.some(side => sameEdition(side, book, detail)));
  link.click();
}

export function mountSavedReading(heading: HTMLElement, options: SavedReadingOptions): SavedReading {
  const { api, library, selected, records, choices, signal, current, remember } = options;
  const ids = datasetIds(selected);
  if (!supportsReading(api) || !ids.includes(api.datasetId) || ids.length < 2 || ids.length !== selected.length
    || signal.aborted) return { summary() {}, refresh() {} };
  const owner = api.datasetId;
  const confirmed = new WeakMap<SavedRow, Article>();
  const changedBooks = new Set<string>();

  function summary(record: SavedRow, item: EntrySummaryItem) {
    confirmed.delete(record);
    const { owner, item: saved } = record;
    const book = bookFor(choices(), owner);
    if (signal.aborted || !book || !ids.includes(owner) || saved.kind !== "entry" || !record.available
      || item.entity_id !== saved.id || !ownsEntry(owner, saved.id, item.entity_type)) return;
    const title = summaryTitle(item);
    const link = record.row.querySelector<HTMLAnchorElement>("a.saved-item__link[href]");
    if (!title || !link) return;
    const query = savedSettings(link, owner, saved.id, ids);
    if (query === undefined) return;
    confirmed.set(record, {
      owner, id: saved.id, type: item.entity_type, title, library: datasetShortName(book),
      edition: edition(book), link, href: link.href, query,
    });
  }

  const live = () => !signal.aborted && current() && root.isConnected && api.datasetId === owner
    && selected.length === ids.length && ids.every((id, i) => selected[i] === id);
  function visible(): Article[] {
    if (!live()) return [];
    const registry = choices();
    return records.flatMap(record => {
      const article = confirmed.get(record);
      if (!article || changedBooks.has(article.owner)
        || record.item.kind !== "entry" || record.owner !== article.owner || record.item.id !== article.id
        || !record.available || record.filterType !== article.type || !article.link.isConnected
        || article.link.href !== article.href || !record.row.contains(article.link)
        || article.link.closest("[hidden], [inert], [aria-disabled=true]")) return [];
      const book = bookFor(registry, article.owner);
      return book && edition(book) === article.edition && library.has(article.owner, record.item) ? [article] : [];
    });
  }

  const { root, update: refresh, reset } = readingPicker<Article>({
    api, source: "saved", current: live, visible, verify: verifyArticle,
    label: item => [item.library, item.title],
    book: (choices, item) => {
      const book = bookFor(choices, item.owner);
      if (book && edition(book) === item.edition) return book;
      changedBooks.add(item.owner);
    },
    read: (pair, item, link) => {
      link.href = selectionHref(item.owner, ids, detailHash(item.id, parseDetailState(new URLSearchParams(pair[0].query))));
      remember(item.link);
      handOff(api, library, pair, link);
    },
  });
  heading.after(root);
  window.addEventListener("storage", refresh, { signal });
  signal.addEventListener("abort", () => {
    reset();
    root.remove();
  }, { once: true });
  return { summary, refresh };
}

import { ApiClientError, type ApiClient } from "./api/client";
import type { DatasetChoice, EntrySummaryItem } from "./api/types";
import { datasetIds, datasetShortName } from "./dataset-selection";
import { button, element } from "./dom";
import { entryTypeLabel } from "./entry-detail/entry-controls";
import {
  bounded, fetchDetail, readingPairTitle, readingSide, requestHomeReadingPair, sameEdition, type ReadingPair,
} from "./entry-detail/reading-pairs";
import { internalGuideText } from "./entry-detail/source-links";
import {
  detailHash, parseDetailState, serializeDetailState, toDetailRequestQuery, validateDetailState,
} from "./entry-detail/state";
import { displayEntryNames, t } from "./i18n";
import { resolveRoute, selectionHref } from "./router";
import type { SavedLibrary } from "./saved";
import type { SavedDatasets } from "./saved-context";
import type { SavedRow } from "./saved-row";
import { ownsEntry } from "./search/multi-icon-source";
import { playerName } from "./search/player-display";
import "./saved-reading.css";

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
  const unavailable = new WeakSet<Article>();
  const changedBooks = new Set<string>();
  const root = element("details", "saved-reading");
  root.hidden = true;
  const fields = element("div", "saved-reading__fields");
  const left = element("select"), right = element("select");
  left.setAttribute("aria-label", t("左侧收藏词条", "Left saved entry"));
  right.setAttribute("aria-label", t("右侧收藏词条", "Right saved entry"));
  const open = button(t("并读所选", "Read together"), undefined, "button button--secondary");
  open.disabled = true;
  const hint = t("从不同资料库各选一条，仅本次并读。", "Choose one entry from each of two libraries for this reading.");
  const status = element("small", "muted", hint);
  status.setAttribute("role", "status");
  fields.append(left, right, open);
  root.append(element("summary", "", t("跨库并读", "Read across libraries")), fields, status);
  heading.after(root);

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
      if (!article || unavailable.has(article) || changedBooks.has(article.owner)
        || record.item.kind !== "entry" || record.owner !== article.owner || record.item.id !== article.id
        || !record.available || record.filterType !== article.type || !article.link.isConnected
        || article.link.href !== article.href || !record.row.contains(article.link)
        || article.link.closest("[hidden], [inert], [aria-disabled=true]")) return [];
      const book = bookFor(registry, article.owner);
      return book && edition(book) === article.edition && library.has(article.owner, record.item) ? [article] : [];
    });
  }

  let rows: Article[] = [];
  let active: AbortController | undefined;
  let failed = false;
  const chosen = (field: HTMLSelectElement) => rows[field.selectedIndex - 1];
  function controls() {
    const a = chosen(left), b = chosen(right);
    for (const [field, other] of [[left, b], [right, a]] as const) {
      for (const option of field.options) {
        option.disabled = !!other && rows[option.index - 1]?.owner === other.owner;
      }
    }
    open.disabled = !!active || !a || !b || a.owner === b.owner;
  }
  function cancel() {
    active?.abort();
    active = undefined;
    failed = false;
    status.textContent = hint;
    controls();
  }
  function refresh() {
    const next = visible();
    fields.hidden = new Set(next.map(item => item.owner)).size < 2;
    root.hidden = fields.hidden && !(failed && root.open);
    if (root.hidden) root.open = false;
    if (!root.open || fields.hidden) next.length = 0;
    if (next.length === rows.length && next.every((item, i) => item === rows[i])) return;
    const a = chosen(left), b = chosen(right);
    rows = next;
    const positions = new Map<string, number>();
    const labels = rows.map(item => {
      const n = (positions.get(item.owner) ?? 0) + 1;
      positions.set(item.owner, n);
      return [item.library, n + ". " + item.title, entryTypeLabel(item.type)].join(" · ");
    });
    for (const [field, previous] of [[left, a], [right, b]] as const) {
      field.replaceChildren(new Option(field.getAttribute("aria-label")!, ""));
      rows.forEach((item, i) => field.append(new Option(labels[i]!, String(i + 1), false, item === previous)));
    }
    if (a !== chosen(left) || b !== chosen(right)) cancel();
    else controls();
  }

  open.onclick = async () => {
    refresh();
    const a = chosen(left), b = chosen(right);
    if (active || !root.open || !a || !b || a.owner === b.owner) return;
    const request = new AbortController();
    active = request;
    controls();
    status.textContent = t("正在核对两库词条…", "Checking both entries…");
    const valid = () => {
      refresh();
      return active === request && root.open && chosen(left) === a && chosen(right) === b;
    };
    const verify = async (): Promise<ReadingPair> => {
      const registry = await api.datasets(request.signal);
      if (request.signal.aborted || !valid()) throw new Error("Selection changed");
      const first = bookFor(registry.datasets, a.owner), second = bookFor(registry.datasets, b.owner);
      if (!first || edition(first) !== a.edition) changedBooks.add(a.owner);
      if (!second || edition(second) !== b.edition) changedBooks.add(b.owner);
      if (!first || !second || changedBooks.has(a.owner) || changedBooks.has(b.owner)) throw new Error("Edition changed");
      const check = async (book: DatasetChoice, article: Article) => {
        try { return await verifyArticle(api, book, article, request.signal); }
        catch (error) {
          if (!request.signal.aborted && (!(error instanceof ApiClientError) || error.kind === "invalid-response"
            || [401, 403, 404, 410].includes(error.status ?? 0))) unavailable.add(article);
          throw error;
        }
      };
      return Promise.all([check(first, a), check(second, b)]);
    };
    try {
      const pair = await bounded(request, verify());
      if (request.signal.aborted || !valid()) return;
      const link = element("a");
      link.hidden = true;
      link.href = selectionHref(a.owner, ids, detailHash(a.id, parseDetailState(new URLSearchParams(pair[0].query))));
      remember(a.link);
      root.append(link);
      try { handOff(api, library, pair, link); }
      finally { link.remove(); }
    } catch {
      if (active !== request || !root.open || !live()) return;
      failed = true;
      left.selectedIndex = right.selectedIndex = 0;
      status.textContent = t("未能核对两端，请刷新收藏后重选。", "Could not verify both entries. Refresh and choose again.");
      refresh();
    } finally {
      request.abort();
      if (active === request) {
        active = undefined;
        controls();
      }
    }
  };
  left.onchange = right.onchange = cancel;
  root.ontoggle = () => {
    if (!root.open) cancel();
    refresh();
  };
  window.addEventListener("storage", refresh, { signal });
  signal.addEventListener("abort", () => {
    cancel();
    root.remove();
  }, { once: true });
  return { summary, refresh };
}

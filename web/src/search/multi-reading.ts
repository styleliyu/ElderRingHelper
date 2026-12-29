import { ApiClientError, type ApiClient } from "../api/client";
import type { DatasetChoice } from "../api/types";
import { isNameOnlyCatalog } from "../dataset-selection";
import { button, element } from "../dom";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import {
  bounded, fetchDetail, readingPairTitle, readingSide, requestHomeReadingPair, sameEdition, type ReadingPair,
} from "../entry-detail/reading-pairs";
import { parseDetailState, toDetailRequestQuery } from "../entry-detail/state";
import { t } from "../i18n";
import { originalDataset, replacementDataset } from "../mod-replacement-intent";
import type { MultiSearchOptions } from "./multi";
import { ownsEntry } from "./multi-icon-source";
import { attachMultiRelations, resultBuild } from "./multi-relations";
import type { GroupElements } from "./multi-results";
import { playerName } from "./player-display";
import "./multi-reading.css";

export interface ReadingPage {
  build: string;
  search: boolean;
}

export interface ReadingArticle extends ReadingPage {
  owner: string;
  id: string;
  name: string;
  type: string;
  link: HTMLAnchorElement;
  query?: string;
}

function edition(book: DatasetChoice) {
  const { id, available, release, capabilities } = book;
  if (!available || isNameOnlyCatalog(book) || capabilities?.catalog === false || capabilities?.detail === false
    || (release && (release.dataset !== id || release.game !== "eldenring" || !release.release?.trim()))) return;
  return JSON.stringify([id, book.version, release?.release, book.scope, !!book.mod_collection,
    !!capabilities?.entry_links, !!capabilities?.guide_mentions, !!capabilities?.visual_search]);
}

async function verifyArticle(api: ApiClient, book: DatasetChoice, article: ReadingArticle, signal: AbortSignal) {
  const client = api.forDataset(book.id);
  if (client.datasetId !== article.owner || signal.aborted) throw new Error("Library changed");
  const build = await resultBuild(client, book.id, article, signal);
  const query = new URLSearchParams(article.query);
  const detail = await fetchDetail(client, book.id, article.id, signal, build, toDetailRequestQuery(parseDetailState(query)));
  const side = readingSide(book, detail, query);
  if (!side || detail.entry.entity_type !== article.type || !readingPairTitle(detail)) throw new Error("Entry changed");
  return side;
}

function openPair(api: ApiClient, pair: ReadingPair, link: HTMLAnchorElement) {
  requestHomeReadingPair(api, pair, link.href,
    (choice, detail) => pair.some(side => sameEdition(side, choice, detail)));
  link.click();
}

export function mountMultiReading(
  options: MultiSearchOptions, groups: GroupElements[], panels: HTMLElement, signal: AbortSignal,
  currentPage: () => boolean, remember: (focus: string) => void,
) {
  const { api } = options;
  const owner = api.datasetId;
  const books = groups.map(group => ({ group, id: group.choice.id, stamp: edition(group.choice) }));
  const selected = () => currentPage() && api.datasetId === owner && options.choices.length === books.length
    && books.every(({ id }, i) => options.choices[i]?.id === id);
  const sameBook = ({ group, stamp }: (typeof books)[number], index: number) =>
    !!stamp && stamp === edition(group.choice) && stamp === edition(options.choices[index]!);
  const relations = attachMultiRelations(options, groups, () => selected() && books.every((book, index) =>
    (book.id !== originalDataset && book.id !== replacementDataset) || sameBook(book, index)), remember);
  const unavailable = new WeakSet<ReadingArticle>();
  const root = element("details", "multi-reading");
  root.hidden = true;
  const summary = element("summary", "", t("跨库并读", "Read across libraries"));
  summary.id = "multi-reading-toggle";
  const fields = element("div", "multi-reading__fields");
  const left = element("select");
  const right = element("select");
  left.setAttribute("aria-label", t("左侧词条", "Left entry"));
  right.setAttribute("aria-label", t("右侧词条", "Right entry"));
  const open = button(t("并读所选", "Read together"), undefined, "button button--secondary");
  const status = element("small", "muted");
  status.setAttribute("role", "status");
  fields.append(left, right, open);
  root.append(summary, fields, status);
  panels.before(root);

  const hint = t("从不同资料库各选一条，仅本次并读。", "Pick one result from each of two libraries for this reading.");
  let rows: ReadingArticle[] = [];
  let active: AbortController | undefined;
  let failed = false;
  const chosen = (field: HTMLSelectElement) => rows[field.selectedIndex - 1];
  function visible() {
    if (!selected() || !root.isConnected) return [];
    return books.flatMap((book, i) => {
      const { group, id } = book;
      if (!sameBook(book, i)
        || !["ready", "prompt"].includes(group.section.dataset.status ?? "") || !panels.contains(group.section)
        || !group.section.contains(group.body)) return [];
      const seen = new Set<string>();
      return group.articles.filter(article => {
        if (article.owner !== id || article.link.dataset.datasetId !== id || unavailable.has(article)
          || !ownsEntry(id, article.id, article.type) || !playerName(article.name)
          || !article.link.isConnected || !group.body.contains(article.link)
          || article.link.closest("[hidden], [inert], details:not([open])")
          || seen.has(article.id)) return false;
        seen.add(article.id);
        return true;
      });
    });
  }

  function controls() {
    const a = chosen(left), b = chosen(right);
    for (const [field, other] of [[left, b], [right, a]] as const) {
      for (const option of field.options) {
        option.disabled = !!other && option.index > 0 && rows[option.index - 1]?.owner === other.owner;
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

  function update() {
    const next = visible();
    const onlyReplacement = relations.update(next);
    fields.hidden = (onlyReplacement && !root.open) || new Set(next.map(article => article.owner)).size < 2;
    root.hidden = fields.hidden && !(failed && root.open);
    if (root.hidden) root.open = false;
    if (!root.open || fields.hidden) next.length = 0;
    if (next.length === rows.length && next.every((row, i) => row === rows[i])) return;
    const a = chosen(left), b = chosen(right);
    rows = next;
    const positions = new Map<string, number>();
    const labels = rows.map(item => {
      const book = books.find(book => book.id === item.owner)!.group;
      const n = (positions.get(item.owner) ?? 0) + 1;
      positions.set(item.owner, n);
      return [book.name, n + ". " + playerName(item.name), entryTypeLabel(item.type)].join(" · ");
    });
    for (const [field, previous] of [[left, a], [right, b]] as const) {
      field.replaceChildren(new Option(field.getAttribute("aria-label")!, ""));
      for (const [index, item] of rows.entries()) {
        field.append(new Option(labels[index]!, String(index + 1), false, item === previous));
      }
    }
    if (a !== chosen(left) || b !== chosen(right)) cancel();
    else controls();
  }

  function reset() {
    relations.reset();
    root.open = false;
    root.hidden = true;
    rows = [];
    left.replaceChildren();
    right.replaceChildren();
    cancel();
  }

  open.onclick = async () => {
    update();
    const a = chosen(left), b = chosen(right);
    if (!root.open || active || !a || !b || a.owner === b.owner) return;
    const request = new AbortController();
    active = request;
    controls();
    status.textContent = t("正在核对两库词条…", "Checking both entries…");
    const current = () => {
      update();
      return active === request && root.open && chosen(left) === a && chosen(right) === b;
    };
    const verify = async (): Promise<ReadingPair> => {
      const registry = await api.datasets(request.signal);
      if (request.signal.aborted || !current()) throw new Error("Selection changed");
      const live = (article: ReadingArticle) => {
        const source = books.find(book => book.id === article.owner)!;
        const matches = registry.datasets.filter(item => item.id === article.owner);
        const book = matches[0];
        if (!source.stamp || matches.length !== 1 || !book || source.stamp !== edition(book)) {
          source.stamp = undefined;
          throw new Error("Library changed");
        }
        return book;
      };
      const first = live(a), second = live(b);
      const check = async (book: DatasetChoice, article: ReadingArticle) => {
        try { return await verifyArticle(api, book, article, request.signal); }
        catch (error) {
          if (!request.signal.aborted && (!(error instanceof ApiClientError) || error.kind === "invalid-response"
            || [403, 404, 410].includes(error.status ?? 0))) unavailable.add(article);
          throw error;
        }
      };
      return Promise.all([check(first, a), check(second, b)]);
    };
    try {
      const pair = await bounded(request, verify());
      if (request.signal.aborted || !current()) return;
      const first = pair[0];
      const link = element("a");
      link.hidden = true;
      link.href = options.entryHref(first.dataset, first.id) + (first.query ? "?" + first.query : "");
      link.onclick = () => remember(summary.id);
      root.append(link);
      openPair(api, pair, link);
      link.remove();
    } catch {
      if (active !== request || !root.open || !currentPage()) return;
      failed = true;
      left.selectedIndex = right.selectedIndex = 0;
      status.textContent = t("未能核对两端，请刷新结果后重选。", "Could not verify both entries. Refresh and choose again.");
      update();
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
    update();
  };
  const observer = new MutationObserver(update);
  observer.observe(panels, { subtree: true, childList: true, attributeFilter: ["hidden", "inert", "open", "data-status"] });
  signal.addEventListener("abort", () => {
    observer.disconnect();
    reset();
  }, { once: true });
  reset();
  return { reset, update };
}

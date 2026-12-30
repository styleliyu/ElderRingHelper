import { type ApiClient } from "../api/client";
import type { DatasetChoice } from "../api/types";
import { isNameOnlyCatalog } from "../dataset-selection";
import { readingPicker } from "../reading-picker";
import {
  fetchDetail, readingPairTitle, readingSide, requestHomeReadingPair, sameEdition, type ReadingPair,
} from "../entry-detail/reading-pairs";
import { parseDetailState, toDetailRequestQuery } from "../entry-detail/state";
import { originalDataset, replacementDataset } from "../mod-replacement-intent";
import type { MultiSearchOptions } from "./multi";
import { ownsEntry } from "./multi-icon-source";
import { attachMultiRelations, resultBuild } from "./multi-relations";
import type { GroupElements } from "./multi-results";
import { playerName } from "./player-display";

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

  function visible() {
    if (!selected() || !root.isConnected) return [];
    return books.flatMap((book, i) => {
      const { group, id } = book;
      if (!sameBook(book, i)
        || !["ready", "prompt"].includes(group.section.dataset.status ?? "") || !panels.contains(group.section)
        || !group.section.contains(group.body)) return [];
      const seen = new Set<string>();
      return group.articles.filter(article => {
        if (article.owner !== id || article.link.dataset.datasetId !== id
          || !ownsEntry(id, article.id, article.type) || !playerName(article.name)
          || !article.link.isConnected || !group.body.contains(article.link)
          || article.link.closest("[hidden], [inert], details:not([open])")
          || seen.has(article.id)) return false;
        seen.add(article.id);
        return true;
      });
    });
  }

  const { root, update, reset } = readingPicker<ReadingArticle>({
    api, source: "multi", current: currentPage, visible, relations, verify: verifyArticle,
    label: item => [books.find(book => book.id === item.owner)!.group.name, playerName(item.name)],
    book: (choices, item) => {
      const source = books.find(book => book.id === item.owner)!;
      const matches = choices.filter(choice => choice.id === item.owner);
      const book = matches[0];
      if (source.stamp && matches.length === 1 && book && source.stamp === edition(book)) return book;
      source.stamp = undefined;
    },
    read: (pair, _item, link) => {
      const first = pair[0];
      link.href = options.entryHref(first.dataset, first.id) + (first.query ? "?" + first.query : "");
      link.onclick = () => remember("multi-reading-toggle");
      openPair(api, pair, link);
    },
  });
  const observer = new MutationObserver(update);
  observer.observe(panels, { subtree: true, childList: true, attributeFilter: ["hidden", "inert", "open", "data-status"] });
  signal.addEventListener("abort", () => {
    observer.disconnect();
    reset();
  }, { once: true });
  reset();
  return { root, reset, update };
}

import type { DatasetChoice } from "../api/types";
import type { TopicCollections } from "../api/wiki-topics";
import { text } from "../api/wiki-validation";
import { aliasKey } from "../entry-detail/entry-controls";
import { topicTerms } from "../topics/playstyles";

export function topicAccess(ids: string[], choices: DatasetChoice[]) {
  const books = choices.filter(book => book.id === "eldenring");
  const book = books[0];
  const caps = book?.capabilities;
  if (!ids.includes("eldenring") || books.length !== 1 || book?.available !== true || !caps || caps.catalog_names_only
    || (book.release && (book.release.dataset !== book.id || book.release.game !== "eldenring"))
    || (caps.wiki_topics !== true && caps.reading_collections !== true)) return;
  return JSON.stringify([ids, book.api_prefix, book.version, book.release?.release,
    caps.wiki_topics === true, caps.reading_collections === true]);
}

/** Home has already checked the directory against its edition. Index only visible headings and explicit aliases. */
export function topicLookup(library: TopicCollections | undefined) {
  if (library?.dataset_id !== "eldenring" || !text(library.build_id) || !library.items.length) return;
  const build = library.build_id;
  const known = new Set<string>();
  const normalize = (term: string) => aliasKey(term).replace(/专题$/u, "");
  const rows = library.items.map(({ slug, title, title_en }) => {
    if (!text(slug, 72) || !/^[a-z]+(?:-[a-z0-9]+)*$/.test(slug) || known.has(slug)
      || !text(title) || !text(title_en)) throw new Error("Invalid topic heading");
    known.add(slug);
    const names = [title, title_en].map(normalize);
    const aliases = Object.hasOwn(topicTerms, slug) ? topicTerms[slug]!.map(normalize) : [];
    const parts = title.split(/[与、]/u).map(normalize).filter(part => part.length >= 2);
    return { slug, title, title_en, names, aliases, parts };
  });
  return (query: string) => {
    const key = normalize(query);
    if (!key || library.dataset_id !== "eldenring" || library.build_id !== build) return [];
    const matches = rows.flatMap(row => {
      const rank = row.names.includes(key) ? 0 : row.aliases.includes(key) ? 1 : row.parts.includes(key) ? 2 : -1;
      return rank < 0 ? [] : [{ row, rank }];
    });
    return matches.sort((a, b) => a.rank - b.rank).slice(0, 2).map(hit => hit.row);
  };
}

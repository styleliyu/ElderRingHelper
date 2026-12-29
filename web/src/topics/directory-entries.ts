import type { Collection } from "../api/wiki-topics";
import { element as el } from "../dom";
import { aliasKey } from "../entry-detail/entry-controls";
import { collectionHash } from "../home/topics";

export function directoryEntries(tiles: Map<Collection, HTMLAnchorElement>, names: Record<string, string>) {
  const articles = new Map(Object.entries(names).map(([id, name]) => [id, { id, name, key: aliasKey(name) }]));
  const exact = new Set([...articles.values()].map(row => row.key));
  const entries = new Map([...tiles].map(([item, link]) => {
    const rows = item.chapters.flatMap(ch => ch.entries.flatMap(id => articles.get(id) ?? []));
    const label = el("small", "collection-matches");
    label.hidden = true;
    link.querySelector("div")?.append(label);
    return [link, { rows, label, slug: item.slug }];
  }));
  return (link: HTMLAnchorElement, words: string, terms: string[]) => {
    const card = entries.get(link);
    if (!card) return terms.every(term => (terms.length < 2 || !exact.has(term)) && words.includes(term));
    const { rows, label, slug } = card;
    const hits = new Set<typeof rows[number]>();
    const found = terms.every(term => {
      const matches = exact.has(term) ? rows.filter(row => row.key === term) : rows.filter(row => row.key.includes(term));
      for (const row of matches) hits.add(row);
      return matches.length > 0 || (terms.length < 2 || !exact.has(term)) && words.includes(term);
    });
    const matched = found ? [...hits] : [];
    const labels = [...new Set(matched.map(row => row.name))];
    label.hidden = labels.length === 0;
    label.textContent = labels.slice(0, 3).join(" · ") + (labels.length > 3 ? " 等" : "");
    link.href = collectionHash(slug, matched.length === 1 ? matched[0]?.id : undefined);
    return found;
  };
}

import type { CatalogSummary, DatasetChoice } from "../api/types";
import { entrySigil } from "../components/sigil";
import { element } from "../dom";
import { ENTITY_TYPE_LABELS_EN, ENTRY_TYPE_LABELS_ZH, t } from "../i18n";
import { CATEGORIES, coveredCategoryLabel } from "../search/categories";
import "./directory.css";

type Category = typeof CATEGORIES[number];
type Coverage = { count?: number; types?: Record<string, number> };

const shortcuts: Record<string, string[]> = {
  weapons: ["shield", "ammo"],
  spells: ["sorcery", "incantation"],
  items: ["material", "consumable"],
};

function coverage(summaries: (CatalogSummary | undefined)[], [key, , members]: Category): Coverage {
  if (!summaries.length) return {};
  let count = 0, complete = true;
  const types: Record<string, number> = {};
  for (const summary of summaries) {
    const total = summary?.category_counts?.[key];
    if (!summary || total === undefined || !Number.isSafeInteger(total) || total < 0
      || !Number.isSafeInteger(summary.total) || total > summary.total
      || (summary.category_counts.all !== undefined && summary.category_counts.all !== summary.total)) return {};
    count += total;
    // An article may be both a creature and a boss. Only the category count is deduplicated.
    let bound = 0;
    for (const type of members) {
      const n = summary.type_counts?.[type] ?? 0;
      if (!Number.isSafeInteger(n) || n < 0 || n > total) return {};
      types[type] = (types[type] ?? 0) + n;
      bound += n;
    }
    if (bound < total) complete = false;
  }
  if (!Number.isSafeInteger(count)) return {};
  return { count, types: complete ? types : undefined };
}

function subtypeLinks(category: string, types: Record<string, number>) {
  if (Object.values(types).filter(n => n > 0).length < 2) return;
  const links = element("span", "wiki-directory__links");
  for (const type of shortcuts[category] ?? []) {
    const n = types[type];
    if (!n) continue;
    const name = t(ENTRY_TYPE_LABELS_ZH[type]!, ENTITY_TYPE_LABELS_EN[type]!);
    const link = element("a", "", name);
    link.href = "#/search?" + new URLSearchParams({ category, type });
    link.title = t(`${name} · ${n} 条`, `${name} · ${n} entries`);
    links.append(link);
  }
  if (links.childElementCount) return links;
}

export function categoryDirectory(books: DatasetChoice[], ids: string[]): HTMLElement {
  const list = element("ul", "wiki-directory");
  const selected = [...new Set(ids)];
  if (!books.some(book => selected.includes(book.id) && book.available && book.capabilities?.catalog !== false)) return list;
  const summaries = selected.map(id => {
    const [book, duplicate] = books.filter(choice => choice.id === id);
    if (!duplicate && book?.available && book.capabilities?.catalog !== false) return book.catalog_summary;
  });
  const vanilla = selected.length === 1 && selected[0] === "eldenring";
  for (const category of CATEGORIES) {
    const [id, , members] = category;
    if (id === "all") continue;
    const { count, types } = coverage(summaries, category);
    if (count === 0) continue;
    const name = coveredCategoryLabel(category, types);
    const icon = members.find(type => types?.[type]) ?? members[0] ?? id;
    const row = element("li");
    const line = element("div", "wiki-directory__line");
    const link = element("a", "wiki-directory__category");
    link.href = "#/search?category=" + id;
    link.append(entrySigil(icon), element("span", "", name));
    line.append(link);
    if (count !== undefined) {
      const amount = element("span", "wiki-directory__count", String(count));
      const label = selected.length > 1
        ? t(`${count} 条，同名词条按库分别计数`, `${count} entries, counted separately in each library`)
        : t(`${count} 条`, `${count} entries`);
      link.setAttribute("aria-label", name + " · " + label);
      link.title = name + " · " + label;
      amount.title = label;
      amount.setAttribute("aria-hidden", "true");
      line.append(amount);
    }
    const links = vanilla && types && subtypeLinks(id, types);
    if (links) line.append(links);
    row.append(line);
    list.append(row);
  }
  return list;
}

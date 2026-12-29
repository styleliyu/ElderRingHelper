import type { CatalogSummary, DatasetChoice } from "../api/types";
import { datasetShortName, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { element, textLink } from "../dom";
import { t } from "../i18n";
import { selectionHref } from "../router";
import { filterLabel } from "../search/catalog";

type Shortcut = readonly ["guide_roles" | "subcategories" | "acquisition_types" | "types", string];
const role = (value: string): Shortcut => ["guide_roles", value];
const items = (value: string): Shortcut => ["subcategories", "items." + value];
const method = (value: string): Shortcut => ["acquisition_types", value];

const picks = new Map<string, Shortcut[]>([
  ["convergence", [items("spell_runes"), items("relics"), items("great_runes")]],
  ["the-hollow-throne", [method("author_guide"), method("ash_duplication"), method("dragon_communion_exchange")]],
  ["reforged-guide", [role("craftable"), role("recipe_book"), role("shop_stock")]],
  ["graceborne-guide", [role("forms"), role("controls"), role("combat_tips")]],
  ["clever-guide", [role("controls"), role("forms"), role("default_art")]],
  ["onimusha-guide", [role("upgrade_attack"), role("armor_set"), role("fixed_art")]],
  ["age-of-night-guide", [role("encounter_reference"), items("remembrances"), method("boss_reward")]],
  ["erte-guide", [["types", "boss"], method("boss_reward"), role("default_art")]],
  ["golden-age-guide", [role("combat_tips"), method("boss_reward"), method("remembrance_exchange")]],
]);

function confirmed(catalog: CatalogSummary, [key, value]: Shortcut) {
  const options = catalog.facets?.[key];
  if (!Array.isArray(options)) return;
  const matches = options.filter(option => option?.value === value);
  const row = matches.length === 1 ? matches[0] : undefined;
  if (!row || !Number.isSafeInteger(row.count) || row.count <= 0 || row.count >= catalog.total) return;
  const query = new URLSearchParams();
  let label: string | undefined;
  if (key === "subcategories") {
    // The label dictionary is shared by libraries. Only a populated leaf proves local coverage.
    const total = catalog.category_counts?.items;
    if (!total || !Number.isSafeInteger(total) || total > catalog.total || total <= row.count
      || options.some(other => typeof other?.value !== "string" || other.value.startsWith(value + "."))) return;
    label = catalog.category_labels?.[value] ?? row.label;
    if (!label || (row.label && label !== row.label)) return;
    query.set("category", "items");
  }
  if (key === "types") {
    const total = catalog.category_counts?.creatures;
    if (catalog.type_counts?.boss !== row.count || !total || !Number.isSafeInteger(total)
      || total > catalog.total || total <= row.count) return;
  }
  query.set(key === "types" ? "type" : key, value);
  const name = filterLabel(key, { value, count: row.count, label });
  if (!name || name === value) return;
  return { query, name, count: row.count };
}

function shortcuts(book: DatasetChoice, ids: string[], owner: string) {
  const { id, catalog_summary: catalog, capabilities: caps, release } = book;
  const choices = picks.get(id);
  if (!choices || book.available !== true || caps?.catalog !== true || caps.detail !== true || isNameOnlyCatalog(book)
    || !catalog || !Number.isSafeInteger(catalog.total) || catalog.total < 1
    || (catalog.category_counts?.all !== undefined && catalog.category_counts.all !== catalog.total)
    || (release && (release.game !== "eldenring" || release.dataset !== id))
    || (book.api_prefix !== undefined && book.api_prefix !== "/datasets/" + id)
    || (id.endsWith("-guide") && !isGuideDataset(book))) return [];
  const title = datasetShortName(book);
  return choices.flatMap(choice => {
    const target = confirmed(catalog, choice);
    if (!target) return [];
    const { name, count, query } = target;
    if (ids.length > 1) query.set("show", id);
    const link = textLink(selectionHref(owner, ids, "#/search?" + query), name);
    link.setAttribute("aria-label", [title, name, count].join(" · "));
    link.append(element("small", "muted", String(count)));
    return [link];
  });
}

export function modShortcuts(books: DatasetChoice[], ids: string[]) {
  const active = new URLSearchParams(location.search).get("dataset");
  const owner = active && ids.includes(active) ? active : ids[0];
  if (!owner) return;
  const groups = ids.flatMap(id => {
    const matches = books.filter(book => book.id === id);
    const book = matches.length === 1 ? matches[0] : undefined;
    if (!book) return [];
    const links = shortcuts(book, ids, owner);
    return links.length ? [{ book, links }] : [];
  });
  if (!groups.length) return;
  const tools = element("nav", "wiki-home__mod-quick");
  tools.setAttribute("aria-label", t("Mod 速查", "Mod shortcuts"));
  const links = element("div");
  const selection = ids.join(",");
  const saved = history.state?.homeMod;
  const current = (saved?.selection === selection && groups.find(group => group.book.id === saved.id))
    || groups.find(group => group.book.id === owner) || groups[0]!;
  if (groups.length > 1) {
    const select = element("select");
    select.setAttribute("aria-label", t("选择速查资料库", "Choose a library for shortcuts"));
    links.setAttribute("aria-live", "polite");
    for (const { book } of groups) {
      select.append(new Option(datasetShortName(book), book.id, false, current.book === book));
    }
    select.onchange = () => {
      const picked = groups.find(group => group.book.id === select.value);
      if (!picked) return;
      links.replaceChildren(...picked.links);
      history.replaceState({ ...history.state, homeMod: { selection, id: picked.book.id } }, "");
    };
    tools.append(select);
  } else {
    tools.append(element("strong", "", ids.length > 1 ? datasetShortName(current.book) : t("玩法速查", "Quick links")));
  }
  links.append(...current.links);
  tools.append(links);
  return tools;
}

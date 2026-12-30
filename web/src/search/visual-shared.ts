import { button, element } from "../dom";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { t } from "../i18n";
import { catalogTextKey } from "./catalog-view";
import { onSearchInput } from "./interaction";
import type { VisualEntry } from "./visual";

function matchesName(names: string[], value: string): boolean {
  const query = catalogTextKey(value);
  if (!query || names.some(name => name === query)) return true;
  const parts = query.replace(/第\s*(\d+)\s*[册卷本]/gu, " $1 ").match(/\d+|[\p{Letter}]+/gu);
  if (!parts?.length) return false;
  return names.some(name => parts.every(part => /^\d+$/.test(part)
    ? name.match(/\d+/g)?.includes(part) : name.includes(part)));
}

export function sharedEntries(entries: VisualEntry[], icon: HTMLElement,
  append: (row: HTMLElement, entry: VisualEntry) => void): HTMLDetailsElement {
  const details = element("details", "visual-shared");
  const summary = element("summary");
  const count = element("span", "visual-shared__count");
  count.setAttribute("aria-live", "polite");
  summary.append(icon, count);

  const filters = element("div", "visual-shared__filters");
  const types = new Set(entries.map(entry => entry.type));
  const type = element("select");
  if (types.size > 1) {
    type.setAttribute("aria-label", t("筛选同图词条类型", "Filter shared entries by type"));
    type.append(new Option(t("全部类型", "All types"), ""));
    for (const value of types) type.append(new Option(entryTypeLabel(value), value));
    filters.append(type);
  }
  const name = element("input");
  name.type = "search";
  name.placeholder = t("筛选名称", "Filter by name");
  name.setAttribute("aria-label", t("按名称筛选同图词条", "Filter shared entries by name"));
  name.autocomplete = "off";
  name.spellcheck = false;
  filters.append(name);

  // Multi-library links and crop picks are attached after rendering. Keep each row intact.
  const list = element("ul", "visual-shared__entries");
  const rows = entries.map(entry => {
    const row = element("li");
    append(row, entry);
    list.append(row);
    return { row, type: entry.type, names: [entry.name, entry.name_en ?? ""].map(catalogTextKey) };
  });
  details.append(summary, filters, list);

  function reset() {
    name.value = type.value = "";
    filter();
    name.focus({ preventScroll: true });
  }
  const clear = button(t("清除同图筛选", "Clear shared filters"), reset);
  const picked = new MutationObserver(filter);
  function filter() {
    picked.disconnect();
    const term = catalogTextKey(name.value);
    let retained = false;
    let matches = 0;
    for (const item of rows) {
      const match = (!type.value || item.type === type.value) && matchesName(item.names, term);
      if (match) matches++;
      // Returning to a confirmed crop must still reach its button, even when the filter excludes it.
      const keep = !match && item.row.querySelector('.icon-crop-pick[aria-pressed="true"]');
      if (keep) {
        retained = true;
        picked.observe(keep, { attributeFilter: ["aria-pressed"] });
      }
      const hide = !match && !keep;
      if (hide && item.row.contains(document.activeElement)) name.focus({ preventScroll: true });
      if (item.row.hidden !== hide) item.row.hidden = hide;
    }
    const total = rows.length;
    if (matches) clear.remove();
    else if (!clear.parentElement) list.before(clear);
    const title = term || type.value
      ? t(`同图候选 · ${matches}/${total}`, `Shared entries · ${matches}/${total}`)
      : t(`同图候选 · ${total} 项`, `Shared entries · ${total}`);
    count.textContent = retained ? t(`${title} · 保留已选项`, `${title} + picked`) : title;
  }
  type.onchange = filter;
  onSearchInput(name, filter);
  name.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === "Enter") event.preventDefault();
    if (event.key === "Escape" && (name.value || type.value)) {
      event.preventDefault();
      event.stopPropagation();
      reset();
    }
  };
  filter();
  return details;
}

import { button, element, textLink, statusElement } from "../dom";
import { t } from "../i18n";
import { onSearchInput } from "./interaction";
import type { LookupView } from "./lookup-history";
import type { ReverseGroup, ReverseRow } from "./reverse-links";

function renderRow(item: ReverseRow, current: () => boolean) {
  const { href, label, note, related, recipe, trial } = item;
  const row = element("li");
  row.append(textLink(href, label, "icon-lookup__entry"));
  if (trial) {
    const link = textLink(trial.href, trial.label, "icon-lookup__entry");
    link.setAttribute("aria-label", label + " · " + trial.label);
    row.append(link);
  }
  const extra = item.directions ? element("details") : row;
  if (item.directions) {
    extra.append(element("summary", "text-link", t("线索详情", "Clue details")));
    row.append(element("span", "", item.directions), extra);
  }
  if (note) extra.append(element("small", "muted", note));
  if (related?.length) {
    const links = element("div", "icon-lookup__also");
    for (const item of related) links.append(textLink(item.href, item.label, "icon-lookup__entry"));
    extra.append(links);
  }
  if (!recipe) return { row };
  const { id, load } = recipe;
  const panel = element("details");
  const summary = element("summary", "text-link", recipe.label);
  summary.setAttribute("aria-label", label + " · " + recipe.label);
  const body = statusElement("div", "icon-lookup__also");
  panel.append(summary, body);
  row.append(panel);
  let pending: Promise<void> | undefined, loaded = false;
  async function read() {
    body.textContent = t("正在核对…", "Checking…");
    try {
      const result = await load();
      if (!current()) return;
      if (!result) {
        body.textContent = t("暂无可核对的记录。", "No verified records.");
        return;
      }
      const { links } = result;
      item.related = [...(related ?? []), ...links];
      loaded = true;
      if (panel.open) row.dataset.recipe = id;
      body.replaceChildren(...links.map(link => textLink(link.href, link.label, "icon-lookup__entry")));
      if (result.note) body.append(element("small", "muted", result.note));
    } catch {
      if (!current()) return;
      body.replaceChildren(button(t("核对失败，重试", "Retry"), () => {
        if (!current()) return;
        summary.focus();
        pending = read();
      }));
    }
  }
  function expand() {
    if (!current()) return;
    panel.open = true;
    if (loaded) row.dataset.recipe = id;
    return pending ??= read();
  }
  panel.ontoggle = () => {
    if (panel.open) void expand();
    else delete row.dataset.recipe;
  };
  return { row, expand };
}

const normalize = (value: string) => value.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
const matches = (row: ReverseRow, query: string) => !query ||
  [row.label, row.note, row.directions, row.trial?.label, ...(row.related ?? []).map(item => item.label)]
    .some(text => text && normalize(text).includes(query));

interface Group {
  title: string;
  count: number;
  restoreRecipe: (id: string) => Promise<void> | undefined;
  filter: (category: string, query: string, limit: number, retry: () => void) => Promise<boolean>;
}
const groups = new WeakMap<HTMLElement, Group>();

export function relatedGroup(group: ReverseGroup, current: () => boolean) {
  const section = element("div", "icon-lookup__group icon-lookup__related");
  if (group.kind) section.dataset.kind = group.kind;
  section.dataset.relation = group.title;
  const title = element("strong"), list = element("ul"), controls = element("div", "icon-lookup__more");
  const rows = [...group.rows];
  const recipes = new Map<ReverseRow, ReturnType<typeof renderRow>>();
  function render(item: ReverseRow) {
    const rendered = recipes.get(item) ?? renderRow(item, current);
    if (item.recipe) recipes.set(item, rendered);
    return rendered;
  }
  const total = group.total ?? rows.length;
  const step = group.kind === "provided" ? 4 : 12;
  let more = group.more, pending: Promise<void> | undefined;
  let retryFilter: (() => void) | undefined;
  let query = "", shown = 0, generation = 0;
  const label = t("查看更多", "Show more");
  const next = button(label, async () => {
    if (!current() || next.disabled) return;
    if (retryFilter) return retryFilter();
    const focused = document.activeElement;
    const ticket = generation;
    next.disabled = true;
    try {
      const start = shown;
      const needed = start + step - rows.length;
      if (more && (query || needed > 0)) await load(query ? undefined : needed);
      if (ticket !== generation || !current()) return;
      const follow = document.activeElement === focused || document.activeElement === document.body;
      paint(start + step);
      if (follow) list.children[start]?.querySelector("a")?.focus();
    } catch {
      if (ticket === generation && current()) {
        next.textContent = t("加载失败，重试", "Load failed. Retry");
        next.disabled = false;
        if (focused === next && document.activeElement === document.body) next.focus();
      }
    } finally {
      if (ticket === generation) next.disabled = false;
    }
  });
  controls.append(next);
  if (group.all) controls.append(textLink(group.all.href, group.all.label, "icon-lookup__entry"));
  section.append(title, list, controls);

  function load(limit?: number) {
    if (!pending && more) {
      pending = more(limit).then(page => {
        if (!current()) return;
        if (page.total !== total || page.title !== group.title || !page.rows.length
          || rows.length + page.rows.length > total) throw new Error();
        rows.push(...page.rows);
        more = page.more;
      }).finally(() => { pending = undefined; });
    }
    return pending;
  }

  function paint(limit: number) {
    const visible = rows.filter(row => matches(row, query));
    const count = query ? visible.length : rows.length < total && !more
      ? t(`列出 ${rows.length} / ${total}`, `Showing ${rows.length} of ${total}`) : null;
    title.textContent = count === null ? group.title : group.title + " · " + count;
    const page = visible.slice(0, limit);
    const note = page.length > 1 && page[0]?.note;
    const shared = note && page.every(item => item.trial && item.note === note);
    if (shared) title.append(element("small", "muted", note));
    list.replaceChildren(...page.map(item => render(shared ? { ...item, note: undefined } : item).row));
    shown = list.childElementCount;
    section.hidden = !shown && !more;
    next.hidden = shown === visible.length && !more;
    next.textContent = label;
    controls.hidden = next.hidden && !group.all;
  }

  groups.set(section, {
    title: group.title, count: total,
    restoreRecipe(id) {
      const row = rows.find(row => row.recipe?.id === id);
      return row && render(row).expand?.();
    },
    async filter(category, value, limit, retry) {
      const ticket = ++generation;
      retryFilter = undefined;
      next.disabled = false;
      if (category && category !== group.title) {
        section.hidden = true;
        return true;
      }
      query = value;
      paint(limit);
      // One cursor chain per group, shared when the reader edits a search in progress.
      if (query || limit > rows.length) {
        next.disabled = true;
        try {
          while (more && (query || limit > rows.length)) {
            await load(query ? undefined : limit - rows.length);
            if (!current() || ticket !== generation) return true;
          }
        } catch {
          if (!current() || ticket !== generation) return true;
          paint(limit);
          retryFilter = retry;
          next.textContent = t("重试", "Retry");
          return false;
        } finally {
          if (ticket === generation) next.disabled = false;
        }
        paint(limit);
      }
      return !query || rows.length >= total;
    },
  });
  paint(4);
  return section;
}

export type RelationFilter = Pick<LookupView, "filter" | "category"> & { edited?: boolean };

export async function browseRelations(result: HTMLElement, status: HTMLElement, current: () => boolean,
  view?: LookupView, search: RelationFilter = view ?? {}) {
  const sections = [...result.querySelectorAll<HTMLElement>(".icon-lookup__group")];
  const entries = sections.flatMap(section => {
    const group = groups.get(section);
    return group ? [{ group, section }] : [];
  });
  if (!entries.length) return;
  for (const section of sections) if (!groups.has(section)) section.hidden = true;
  if (view?.recipe && !search.edited) {
    const origin = entries.find(item => item.group.title === view.relation);
    await origin?.group.restoreRecipe(view.recipe);
    if (!current()) return;
  }
  if (search.filter === undefined && entries.every(item => item.group.count <= 4)
    && entries.reduce((count, item) => count + item.group.count, 0) <= 6) return;
  const bar = element("div", "icon-lookup__line relation-filter");
  const category = element("select");
  category.setAttribute("aria-label", t("关联类别", "Relation"));
  category.add(new Option(t("全部关联", "All links"), ""));
  for (const title of new Set(entries.map(item => item.group.title))) category.add(new Option(title, title));
  category.hidden = category.options.length <= 2;
  if (search.category && entries.some(item => item.group.title === search.category)) category.value = search.category;
  const input = element("input");
  input.type = "search";
  input.maxLength = 80;
  input.autocomplete = "off";
  input.placeholder = t("在关联中查找", "Find in links");
  input.setAttribute("aria-label", input.placeholder);
  if (typeof search.filter === "string") input.value = search.filter.slice(0, input.maxLength);
  const info = statusElement("p", "muted");
  bar.append(category, input);
  status.after(bar, info);
  let generation = 0;
  async function filter(restore?: LookupView) {
    const ticket = ++generation;
    const query = normalize(input.value);
    info.textContent = query ? t("查找中…", "Searching…") : "";
    const complete = await Promise.all(entries.map(({ group, section }) => {
      const origin = restore && (restore.kind ? section.dataset.kind === restore.kind
        : restore.relation ? group.title === restore.relation : sections[restore.group] === section);
      return group.filter(category.value, query, origin ? Math.max(4, restore.size) : 4, () => {
        input.focus();
        void filter(restore);
      });
    }));
    if (!current() || generation !== ticket) return;
    const limited = entries.filter((_, i) => !complete[i]).map(item => item.group.title);
    const none = entries.every(item => item.section.hidden);
    info.textContent = [
      none ? t("已列出的关联中没有匹配项。", "No matching links in the listed results.") : "",
      limited.length ? t(limited.join("、") + "仅查了已载入的条目。", limited.join(", ") + " searched loaded entries only.") : "",
    ].filter(Boolean).join(" ");
  }
  const apply = () => {
    search.edited = true;
    search.category = category.value;
    search.filter = input.value;
    void filter();
  };
  category.onchange = apply;
  onSearchInput(input, apply);
  if (view || search.edited) await filter(search.edited ? undefined : view);
}

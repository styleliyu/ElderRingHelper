import type { MentionSource, ReadingMentions } from "../api/reading-mentions";
import { button, element, textLink } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { displayEntryNames, t, type Locale } from "../i18n";
import { mentionFieldLabel, mentionHref } from "./chapter-mentions";
import { entryTypeLabel } from "./entry-controls";
import type { MentionView } from "./reading-mentions";

export const PAGE_SIZE = 20;
const SUMMARY_SIZE = 3;
type Incoming = ReadingMentions["incoming"];
type SourceThumbnail = { entityId: string; host: HTMLElement; label: string };

interface ListOptions {
  entityId: string;
  first: Incoming;
  initial: MentionView;
  lang?: Locale;
  history?: PanelHistory;
  current(): boolean;
  attach(section: HTMLElement): void;
  hydrate?: (targets: SourceThumbnail[]) => void;
  more(cursor: string, limit: number): Promise<Incoming>;
}

export function mentionPreview(id: string, name: string, inline = false) {
  const control = button(inline ? "" : t("预览", "Preview"));
  control.dataset.previewId = id;
  control.setAttribute("aria-label", t("预览" + name, "Preview " + name));
  control.setAttribute("aria-haspopup", "dialog");
  if (inline) control.className = "reading-mention-peek";
  return control;
}

function sourceRow(item: MentionSource, entityId: string, guide: boolean, grouped: boolean) {
  const row = element("li");
  const name = displayEntryNames(item.name, item.name_en).primary;
  const href = mentionHref(item.id, entityId, guide ? undefined : item.field_label);
  const link = textLink(href, name);
  link.setAttribute("aria-label", name);
  const preview = mentionPreview(item.id, name);
  link.dataset.mentionHref = preview.dataset.mentionHref = href;
  const source = element("div", "reading-mentions__source");
  source.append(link);
  if (guide || item.field_label) {
    const label = item.field_label ? mentionFieldLabel(item.field_label, guide) : t("图鉴概述", "Guide summary");
    source.append(element("small", undefined, label));
    link.setAttribute("aria-label", name + " · " + label);
    preview.setAttribute("aria-label", t("预览", "Preview ") + name + " · " + label);
  }
  if (!grouped) row.append(element("small", undefined, entryTypeLabel(item.entity_type)));
  row.append(source, preview);
  return { row, target: { entityId: item.id, host: link, label: name } };
}

function sourceList(entityId: string, guide: boolean) {
  const host = element("div", "reading-mentions__sources");
  const groups = new Map<string, { heading: HTMLElement; list: HTMLUListElement }>();
  let displayed: MentionSource[] = [];
  const render = (items: MentionSource[], page: number, expanded: boolean, complete: boolean) => {
    const targets: SourceThumbnail[] = [];
    const start = page * PAGE_SIZE;
    const visible = items.slice(start, start + (expanded ? PAGE_SIZE : SUMMARY_SIZE));
    // Group within the page so late results cannot displace the open preview's trigger.
    if (expanded !== !!groups.size || displayed.length !== visible.length
      || visible.some((item, index) => item !== displayed[index])) {
      host.replaceChildren();
      groups.clear();
      const summary = element("ul");
      if (!expanded) host.append(summary);
      for (const item of visible) {
        if (expanded && !groups.has(item.entity_type)) {
          const group = element("div", "reading-mentions__group");
          const heading = element("h3");
          const list = element("ul");
          groups.set(item.entity_type, { heading, list });
          group.append(heading, list);
          host.append(group);
        }
        const list = groups.get(item.entity_type)?.list ?? summary;
        const { row, target } = sourceRow(item, entityId, guide, expanded);
        list.append(row);
        targets.push(target);
      }
      displayed = visible;
    }
    for (const [type, { heading, list }] of groups) {
      const count = items.filter(item => item.entity_type === type).length;
      const shown = list.childElementCount;
      const amount = shown === count ? String(count) : `${shown} / ${count}`;
      heading.textContent = entryTypeLabel(type) + (complete ? " (" + amount + ")" : "");
    }
    return targets;
  };
  return { host, render };
}

function groupSelect(
  items: MentionSource[], key: (item: MentionSource) => string, label: (value: string) => string,
  title: string, all: string, saved?: string,
) {
  const counts = (rows: MentionSource[]) => {
    const groups = new Map<string, number>();
    for (const item of rows) {
      const value = key(item);
      groups.set(value, (groups.get(value) ?? 0) + 1);
    }
    return groups;
  };
  const groups = counts(items);
  const select = element("select");
  select.setAttribute("aria-label", title);
  select.append(new Option(all, ""));
  for (const [value] of [...groups].sort((a, b) => b[1] - a[1])) {
    select.append(new Option(label(value), value));
  }
  if (groups.size > 1 && saved && groups.has(saved)) select.value = saved;
  select.hidden = groups.size < 2;
  const update = (rows: MentionSource[]) => {
    const available = counts(rows);
    for (const option of select.options) {
      if (!option.value) continue;
      const count = available.get(option.value) ?? 0;
      option.textContent = label(option.value) + " (" + count + ")";
      option.disabled = !count && !option.selected;
    }
  };
  return { select, update, accepts: (item: MentionSource) => !select.value || select.value === key(item) };
}

function searchKey(value: string) {
  return value.normalize("NFKC").toLowerCase().replace(/\s+/gu, "");
}

function filtersFor(items: MentionSource[], initial: MentionView, guide: boolean, change: () => void) {
  const host = element("div", "reading-mentions__filters");
  const search = element("input");
  search.type = "search";
  search.maxLength = 128;
  search.placeholder = t("查找来源名称", "Find a source by name");
  search.setAttribute("aria-label", search.placeholder);
  if (typeof initial.query === "string" && initial.query.length <= search.maxLength) search.value = initial.query;
  const type = groupSelect(items, item => item.entity_type, entryTypeLabel,
    t("来源类型", "Source type"), t("全部类型", "All types"), initial.sourceType);
  const fieldKey = (item: MentionSource) => item.field_label ? "field:" + item.field_label : "summary";
  const summary = guide ? t("图鉴概述", "Guide summary") : t("物品说明", "Item description");
  const field = groupSelect(items, fieldKey, key => key === "summary" ? summary : mentionFieldLabel(key.slice(6), guide),
    t("提及栏位", "Mention field"), t("全部栏位", "All fields"), initial.field);
  const clear = button(t("清除筛选", "Clear filters"), () => {
    search.value = type.select.value = field.select.value = "";
    change();
    search.focus({ preventScroll: true });
  });
  search.oninput = type.select.onchange = field.select.onchange = change;
  host.append(search);
  if (!type.select.hidden) host.append(type.select);
  if (!field.select.hidden) host.append(field.select);
  host.append(clear);
  const matches = () => {
    const query = searchKey(search.value);
    clear.hidden = !search.value && !type.select.value && !field.select.value;
    const named = items.filter(item => !query || searchKey(item.name).includes(query)
      || searchKey(item.name_en ?? "").includes(query));
    const byType = named.filter(type.accepts);
    type.update(named.filter(field.accepts));
    field.update(byType);
    return byType.filter(field.accepts);
  };
  const state = () => ({ query: search.value, sourceType: type.select.value, field: field.select.value });
  return { host, matches, state };
}

// Only a complete cursor chain can supply cross-page counts or a negative search result.
async function allSources({ first, more, current }: ListOptions) {
  const seen = new Set<string>();
  const items = [...first.items];
  let cursor = first.next_cursor;
  while (cursor && current()) {
    if (seen.has(cursor) || items.length >= first.total) throw new Error("Invalid mention cursor");
    seen.add(cursor);
    const page = await more(cursor, first.total - items.length > PAGE_SIZE ? 100 : PAGE_SIZE);
    if (!current()) return;
    if (page.total !== first.total || !page.items.length) throw new Error("Changed mention list");
    items.push(...page.items);
    cursor = page.next_cursor;
  }
  if (items.length !== first.total || new Set(items.map(item => item.id)).size !== first.total) {
    throw new Error("Incomplete mention list");
  }
  return items;
}

export async function mountMentionList(options: ListOptions) {
  const { first, entityId, initial, lang, current, history } = options;
  const { total } = first;
  const area = element("section", "detail-section reading-mentions");
  area.dataset.sectionKind = "mentions";
  const header = element("h2", undefined, t("其他词条中的提及", "Mentioned in other entries"));
  header.tabIndex = -1;
  const note = element("p", "muted", lang
    ? t("点名称查看中文概述或图鉴分栏中的原文。提及不代表适用。", "Open a name to read the English summaries or guide sections. Mentions do not imply compatibility.")
    : t("点名称定位原文，也可先预览上下文。提及不代表适用。", "Select a name to read the passage or preview its context. Mentions do not imply compatibility."));
  const status = element("div", "reading-mentions__count muted");
  status.setAttribute("role", "status");
  const list = sourceList(entityId, !!lang);
  const nav = element("div", "reading-mentions__nav");
  area.append(header, note, status, list.host, nav);
  let expanded = initial.expanded && total > SUMMARY_SIZE;
  let page = typeof initial.page === "number" && Number.isSafeInteger(initial.page) && initial.page >= 0
    ? initial.page : initial.cursors.length;
  let sources = first.next_cursor ? undefined : first.items;
  let filters: ReturnType<typeof filtersFor> | undefined;
  let loading = false;
  let failed = false;
  let attached = false;

  function show(focus = false) {
    if (!current()) return;
    if (expanded && sources && !filters) {
      filters = filtersFor(sources, initial, !!lang, () => { page = 0; show(); });
      status.before(filters.host);
    }
    if (filters) filters.host.hidden = !expanded;
    const matches = expanded && filters ? filters.matches() : first.items;
    const count = expanded && sources ? matches.length : total;
    const pages = Math.ceil(count / PAGE_SIZE);
    page = Math.min(page, Math.max(0, pages - 1));
    const displayedPage = expanded && sources ? page : 0;
    const targets = list.render(matches, displayedPage, expanded, !!sources);
    nav.replaceChildren();
    status.hidden = !expanded && total > SUMMARY_SIZE;
    status.textContent = count === total
      ? t(`共 ${total} 个来源`, `${total} sources`)
      : t(`找到 ${count} 个来源，共 ${total} 个`, `${count} of ${total} sources`);
    if (expanded && !sources) {
      status.textContent = failed
        ? t(`共 ${total} 个来源，暂时只能显示前 ${first.items.length} 个。`, `Only the first ${first.items.length} of ${total} sources are available.`)
        : t(`正在读取全部 ${total} 个来源…`, `Loading all ${total} sources…`);
      if (failed) nav.append(button(t("重试", "Retry"), () => void load()));
    }
    if (expanded && pages > 1 && !failed) {
      const prev = button(t("上一页", "Previous"), () => { page--; show(true); });
      const next = button(t("下一页", "Next"), () => { page++; show(true); });
      prev.disabled = page === 0;
      next.disabled = page + 1 >= pages || (!sources && page > 0);
      nav.append(prev, element("span", undefined, `${displayedPage + 1} / ${pages}`), next);
    }
    if (total > SUMMARY_SIZE) {
      const toggle = button(expanded ? t("收起", "Show fewer") : t("查看全部", "View all"), () => {
        expanded = !expanded;
        page = 0;
        show(true);
        if (expanded && !sources) void load();
      });
      toggle.setAttribute("aria-expanded", String(expanded));
      if (expanded) nav.append(toggle);
      else {
        const label = element("label", "reading-mentions__expand");
        toggle.setAttribute("aria-label", t(`查看全部 ${total} 个来源`, `View all ${total} sources`));
        label.append(toggle, t(`${total} 个来源`, `${total} sources`));
        nav.append(label);
      }
    }
    if (!expanded || sources || !initial.expanded) history?.write("mentions", {
      expanded, cursors: [], ...(lang && { lang }), ...(expanded && { page, ...filters?.state() }),
    });
    if (!current()) return;
    if (!attached) {
      attached = true;
      options.attach(area);
    }
    if (targets.length && area.isConnected && current()) options.hydrate?.(targets);
    if (focus) {
      header.focus({ preventScroll: true });
      header.scrollIntoView?.({ block: "start" });
    }
  }

  async function load() {
    if (loading || !current()) return;
    loading = true;
    const retrying = failed;
    failed = false;
    if (retrying) show();
    area.setAttribute("aria-busy", "true");
    try {
      sources = await allSources({ ...options, current: () => expanded && current() });
    } catch {
      failed = true;
    } finally {
      loading = false;
      area.removeAttribute("aria-busy");
    }
    if (expanded) show();
  }

  if (expanded && !sources) await load();
  else show();
}

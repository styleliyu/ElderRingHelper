import { ApiClientError, type ApiClient } from "../api/client";
import type { DatasetChoice, EntrySummaryItem } from "../api/types";
import { entryThumbnail } from "../components/entry-image";
import { entrySigil } from "../components/sigil";
import { datasetShortName, isNameOnlyCatalog } from "../dataset-selection";
import { button, element as node, textLink } from "../dom";
import { statContext } from "../entry-detail/entry-summary";
import { parseDetailState } from "../entry-detail/state";
import { displayEntryNames, getLocale, t } from "../i18n";
import { selectionHref } from "../router";
import { forgetVisit, forgetVisits, readingLink, recentVisits, visitKey, visitSectionLabel, type Visit } from "./reading";
import "./recent.css";

const PREVIEW = 4;
const normalize = (text: string) => text.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
const filters = new Map<string, { target: string; value: string }>();

interface Summary {
  book: DatasetChoice;
  item: EntrySummaryItem;
  current: () => boolean;
}

function edition(book: DatasetChoice) {
  const { id, available, api_prefix, release, capabilities } = book;
  if (!available || capabilities?.detail === false || isNameOnlyCatalog(book)
    || (api_prefix !== undefined && api_prefix !== (id === "eldenring" ? "" : "/datasets/" + id))) return;
  return JSON.stringify([id, book.version, release, book.scope, capabilities?.detail, capabilities?.batch_icon_build]);
}

async function readLibrary(
  api: ApiClient, book: DatasetChoice, visits: Visit[], signal: AbortSignal, active: () => boolean,
  summaries: Map<string, Summary>,
) {
  const version = edition(book);
  if (!version || !visits.length) return;
  const owner = book.id;
  const client = api.forDataset(owner);
  const current = () => active() && client.datasetId === owner && edition(book) === version;
  const builds = [...new Set(visits.map(visit => visit.build))];
  const mounted = book.capabilities?.batch_icon_build;
  if (mounted) builds.sort((a, b) => Number(b === mounted) - Number(a === mounted));
  // Summary responses are checked against the requested detail build, even when all IDs are missing.
  for (const build of builds) {
    if (!current()) return;
    const rows = visits.filter(visit => visit.build === build);
    let result: Map<string, EntrySummaryItem>;
    try {
      result = await client.entrySummaries(rows.map(visit => visit.id), signal, build);
    } catch (error) {
      if (error instanceof ApiClientError && error.kind !== "invalid-response") return;
      continue;
    }
    if (!current()) return;
    for (const visit of rows) {
      const item = result.get(visit.id);
      if (!item || item.entity_id !== visit.id || typeof item.entity_type !== "string" || !item.entity_type.trim()
        || (item.name_zh != null && typeof item.name_zh !== "string")
        || (item.name_en != null && typeof item.name_en !== "string")
        || !(item.name_zh?.trim() || item.name_en?.trim())) continue;
      summaries.set(visitKey(visit), { item, book, current });
    }
    return;
  }
}

function card(visit: Visit, summary: Summary, ids: string[]) {
  const { item, book } = summary;
  const name = displayEntryNames(item.name_zh, item.name_en).primary;
  const chapter = visitSectionLabel(visit, book, item);
  const { context, upgradeLevel, affinity } = parseDetailState(new URLSearchParams(visit.config));
  const settings = statContext({ context: context || null, upgrade_level: upgradeLevel, affinity });
  const library = datasetShortName(book);
  const meta = [ids.length > 1 && library, settings, chapter].filter(Boolean).join(" · ");
  const href = selectionHref(visit.owner, ids, readingLink(visit, !!chapter));
  const terms = [item.name_zh, item.name_en, library, settings, chapter].map(part => normalize(part ?? ""));
  return { visit, summary, key: visitKey(visit), name, meta, href, terms };
}

type Card = ReturnType<typeof card>;

function matches(row: Card, query: string) {
  return query.trim().split(/\s+/).every(word => row.terms.some(term => term.includes(normalize(word))));
}

export async function loadRecent(
  host: HTMLElement, api: ApiClient, books: DatasetChoice[], ids: string[], signal: AbortSignal, input: HTMLInputElement,
  pressed: () => EventTarget | null | undefined, register: (a: HTMLAnchorElement, key: string) => void,
) {
  host.hidden = true;
  const owner = api.datasetId, locale = getLocale();
  const scope = JSON.stringify([owner, ids]);
  const source = JSON.stringify([window.navigation?.currentEntry?.key ?? history.state?.p10Navigation, scope]);
  const active = () => !signal.aborted && getLocale() === locale && JSON.stringify([api.datasetId, ids]) === scope;
  const visits = recentVisits().filter(visit => ids.includes(visit.owner));
  if (!active() || !ids.includes(owner) || !visits.length) return;
  const summaries = new Map<string, Summary>();
  await Promise.allSettled(books.filter(book => ids.includes(book.id)
    && books.filter(other => other.id === book.id).length === 1).map(book =>
    readLibrary(api, book, visits.filter(visit => visit.owner === book.id), signal, active, summaries)));
  if (!active() || !summaries.size) return;

  const cards = () => recentVisits().flatMap(visit => {
    const summary = summaries.get(visitKey(visit));
    return summary?.current() ? [card(visit, summary, ids)] : [];
  });
  let rows = cards();
  if (!rows.length) return;
  let removable = visits.length > 1;
  const target = rows.find(row => row.key === history.state?.homeView?.key);
  let expanded = history.state?.recentOpen === scope || (!!target && rows.indexOf(target) >= PREVIEW);
  const line = node("div", "wiki-home__line");
  const clear = button(t(ids.length > 1 ? "清空所选库记录" : "清空本库记录", "Clear history"), undefined, "recent-clear");
  clear.title = t("仅清除本机当前所选资料库的阅读记录", "Clear local reading history for the selected libraries");
  const more = button("", undefined, "recent-more");
  const filter = node("div", "recent-filter");
  const search = node("input");
  search.type = "search";
  search.autocomplete = "off";
  search.maxLength = 80;
  search.placeholder = t("查找读过的词条", "Find a recent entry");
  search.setAttribute("aria-label", search.placeholder);
  const saved = filters.get(source);
  if (expanded && target && saved?.target === target.key && matches(target, saved.value)) search.value = saved.value;
  const count = node("small", "muted");
  count.setAttribute("role", "status");
  const list = node("ul");
  list.id = "recent-entries";
  more.setAttribute("aria-controls", list.id);
  filter.append(search, count, clear);
  line.append(node("h2", "", t("继续阅读", "Continue reading")), more);
  host.append(line, filter, list);

  function remember(open: boolean) {
    filters.delete(source);
    try { history.replaceState({ ...history.state, recentOpen: open ? scope : undefined }, ""); } catch { /* Optional. */ }
  }

  function refresh(index: number) {
    rows = cards();
    if (!rows.length) {
      remember(false);
      host.hidden = true;
      host.replaceChildren();
      host.dispatchEvent(new Event("resume-empty", { bubbles: true }));
      input.focus({ preventScroll: true });
      return;
    }
    removable = recentVisits().filter(visit => ids.includes(visit.owner)).length > 1;
    render();
    const next = list.children[Math.min(index, list.childElementCount - 1)]?.querySelector("a");
    (next ?? search).focus();
  }

  function rowFor(row: Card, index: number) {
    const { key, summary, name, meta, href, visit } = row;
    const li = node("li");
    const link = textLink(href, "", "recent-link");
    register(link, key);
    const title = node("span", "recent-title", name);
    if (meta) title.append(node("small", "", meta));
    const icon = entryThumbnail(summary.item.image, name, "compact", visit.owner) ?? entrySigil(summary.item.entity_type);
    icon.setAttribute("aria-hidden", "true");
    link.append(icon, title);
    link.onclick = link.onauxclick = (event: MouseEvent) => {
      if (!link.isConnected || link.getAttribute("href") !== href || !summary.current()
        || !cards().some(item => item.key === key && item.href === href)) {
        event.preventDefault();
        if (link.isConnected && active()) refresh(index);
        return;
      }
      if (expanded && !event.defaultPrevented && !event.button && !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) {
        filters.delete(source);
        if (search.value) filters.set(source, { target: key, value: search.value.slice(0, search.maxLength) });
        if (filters.size > 12) filters.delete(filters.keys().next().value!);
      }
    };
    li.append(link);
    if (removable && expanded) {
      const remove = button("×", undefined, "recent-remove");
      remove.title = [t("移除记录", "Remove from history"), name, meta].filter(Boolean).join(" · ");
      remove.setAttribute("aria-label", remove.title);
      remove.onclick = event => {
        if (!summary.current() || !li.isConnected || (event.detail && pressed() !== remove)) return;
        if (forgetVisit(visit)) refresh(index);
        else remove.textContent = t("重试", "Retry");
      };
      li.append(remove);
    }
    return li;
  }

  function render() {
    more.textContent = expanded ? t("收起", "Show less") : rows.length > PREVIEW
      ? t("全部 " + rows.length + " 条", "View all " + rows.length) : t("管理", "Manage");
    search.hidden = count.hidden = rows.length <= 1 && !search.value;
    more.setAttribute("aria-expanded", String(expanded));
    filter.hidden = !expanded;
    clear.hidden = !!search.value.trim();
    const shown = expanded ? rows.filter(row => matches(row, search.value)) : rows.slice(0, PREVIEW);
    count.textContent = shown.length ? shown.length + " / " + rows.length : t("没有匹配的记录", "No matches");
    list.replaceChildren(...shown.map(rowFor));
    list.hidden = !shown.length;
  }
  clear.onclick = event => {
    if (!active() || !clear.isConnected || (event.detail && pressed() !== clear)) return;
    if (forgetVisits(ids)) refresh(0);
    else clear.textContent = t("重试清除", "Retry clearing");
  };
  more.onclick = event => {
    if (!active() || !more.isConnected) return;
    expanded = !expanded;
    remember(expanded);
    search.value = "";
    render();
    if (expanded && !event.detail && !search.hidden) search.focus();
  };
  search.oninput = () => { if (active()) render(); };
  render();
  host.hidden = false;
}

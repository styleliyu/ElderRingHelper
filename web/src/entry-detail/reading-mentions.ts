import type { ApiClient } from "../api/client";
import type { ReadingMention, ReadingMentions } from "../api/reading-mentions";
import type { PanelHistory } from "../entry-reading";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import { entryTypeLabel } from "./entry-controls";

const PAGE_SIZE = 20;
const SUMMARY_SIZE = 3;

interface View {
  expanded: boolean;
  cursors: string[];
}

interface Options {
  api: ApiClient;
  entityId: string;
  build: string;
  sections: HTMLElement;
  signal: AbortSignal;
  history?: PanelHistory;
  highlight: string | null;
  attach(section: HTMLElement): void;
}

function action(label: string, run?: () => void) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button button--quiet";
  button.textContent = label;
  if (run) button.onclick = run;
  return button;
}

function preview(id: string, name: string, inline = false) {
  const button = action(inline ? "" : t("预览", "Preview"));
  button.dataset.previewId = id;
  button.setAttribute("aria-label", t("预览" + name, "Preview " + name));
  button.setAttribute("aria-haspopup", "dialog");
  if (inline) button.className = "reading-mention-peek";
  return button;
}

// Offsets belong to one translation of one trimmed description. Never search for a replacement span.
export function linkDescription(body: HTMLElement, outgoing: ReadingMention[], highlight: string | null): void {
  if (body.childElementCount || !outgoing.length) return;
  const original = body.textContent ?? "";
  const text = original.trim();
  const leading = original.length - original.trimStart().length;
  const matching = outgoing.filter(({ start, text: literal }) => text.slice(start, start + literal.length) === literal);
  const preferred = matching.filter(item => item.language === (isEn() ? "en" : "zh"));
  const spans = (preferred.length ? preferred : matching).sort((a, b) => a.start - b.start);
  const fragment = document.createDocumentFragment();
  let end = 0;
  let highlighted = false;
  for (const span of spans) {
    if (spans.some(other => other !== span && other.start < span.start + span.text.length
      && span.start < other.start + other.text.length)) continue;
    const start = leading + span.start;
    const link = document.createElement("a");
    link.className = "reading-mention";
    link.href = entryHash(span.id);
    link.textContent = span.text;
    link.title = t("阅读词条 · " + span.text, "Read entry · " + span.text);
    if (span.id === highlight) {
      highlighted = true;
      link.setAttribute("aria-current", "location");
    }
    fragment.append(original.slice(end, start), link, preview(span.id, span.text, true));
    end = start + span.text.length;
  }
  if (end) {
    fragment.append(original.slice(end));
    body.replaceChildren(fragment);
  }
  const alternate = outgoing.find(item => item.id === highlight && item.language !== (isEn() ? "en" : "zh"));
  if (!highlighted && alternate) {
    const note = document.createElement("p");
    note.className = "muted reading-mention-note";
    note.textContent = t("英文说明中提到「" + alternate.text + "」。", "Mentioned in the Chinese description as “" + alternate.text + "”.");
    body.after(note);
  }
}

export async function mountReadingMentions(options: Options): Promise<void> {
  const { api, build, entityId, signal, history, sections, highlight } = options;
  const dataset = api.datasetId;
  const current = () => !signal.aborted && dataset === api.datasetId;
  if (!current()) return;
  const area = document.createElement("section");
  area.className = "detail-section reading-mentions";
  area.dataset.sectionKind = "mentions";
  const header = document.createElement("h2");
  header.tabIndex = -1;
  const note = document.createElement("p");
  note.className = "muted";
  note.textContent = t("按中英文说明中的名称收录，仅供延伸阅读。", "Collected from names in Chinese and English descriptions for further reading.");
  const list = document.createElement("ul");
  const nav = document.createElement("div");
  nav.className = "reading-mentions__nav";
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  area.append(header, note, list, nav, status);
  const saved = history?.read("mentions");
  const initial: View = saved?.expanded && Array.isArray(saved.cursors)
    && saved.cursors.every(item => typeof item === "string" && item.length > 0 && item.length <= 2048)
    ? saved : { expanded: false, cursors: [] };
  let attached = false;
  let loading = false;
  let first: ReadingMentions | undefined;

  function render(page: ReadingMentions, view: View, focus: boolean) {
    const { total, items, next_cursor } = page.incoming;
    header.textContent = t(`其他词条中的提及（${total}）`, `Mentioned in ${total} ${total === 1 ? "entry" : "entries"}`);
    list.replaceChildren();
    nav.replaceChildren();
    for (const item of view.expanded ? items : items.slice(0, SUMMARY_SIZE)) {
      const row = document.createElement("li");
      const type = document.createElement("small");
      type.textContent = entryTypeLabel(item.entity_type);
      const name = displayEntryNames(item.name, item.name_en).primary;
      const link = document.createElement("a");
      link.className = "text-link";
      link.href = entryHash(item.id) + "?anchor=section-overview&mention=" + encodeURIComponent(entityId);
      link.textContent = name;
      row.append(type, link, preview(item.id, name));
      list.append(row);
    }
    if (view.expanded && total > PAGE_SIZE) {
      const previous = action(t("上一页", "Previous"), () => void load({ expanded: true, cursors: view.cursors.slice(0, -1) }, true));
      previous.disabled = !view.cursors.length;
      const next = action(t("下一页", "Next"), () => {
        if (next_cursor) void load({ expanded: true, cursors: [...view.cursors, next_cursor] }, true);
      });
      next.disabled = !next_cursor;
      const count = document.createElement("span");
      count.textContent = `${view.cursors.length + 1} / ${Math.ceil(total / PAGE_SIZE)}`;
      nav.append(previous, count, next);
    }
    if (total > SUMMARY_SIZE) {
      const label = view.expanded ? t("收起", "Show fewer") : t(`查看全部 ${total} 篇`, `View all ${total}`);
      const toggle = action(label, () => void load({ expanded: !view.expanded, cursors: [] }, true));
      toggle.setAttribute("aria-expanded", String(view.expanded));
      nav.append(toggle);
    }
    if (!attached) {
      attached = true;
      options.attach(area);
    }
    history?.write("mentions", view);
    if (focus) {
      header.focus({ preventScroll: true });
      header.scrollIntoView?.({ block: "start" });
    }
  }

  async function load(view: View, focus = false): Promise<void> {
    if (loading || !current()) return;
    loading = true;
    area.setAttribute("aria-busy", "true");
    status.replaceChildren();
    const cursor = view.cursors.at(-1);
    try {
      const result = !cursor && first ? first : await api.readingMentions(entityId, build, PAGE_SIZE, cursor, signal);
      if (!current()) return;
      if (!cursor) first = result;
      if (!attached) {
        const description = sections.querySelector<HTMLElement>(':scope > [data-section-kind="overview"] > .detail-description');
        if (description) linkDescription(description, result.outgoing, highlight);
      }
      if (result.incoming.total) render(result, view, focus);
    } catch {
      if (!current()) return;
      if (cursor && !attached) {
        loading = false;
        return load({ expanded: true, cursors: [] });
      }
      if (attached) {
        status.append(t("这一页暂时无法读取。", "Could not load this page."),
          action(t("重试", "Retry"), () => void load(view, true)));
      }
    } finally {
      area.removeAttribute("aria-busy");
      loading = false;
    }
  }
  await load(initial);
}

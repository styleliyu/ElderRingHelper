import type { ApiClient } from "../api/client";
import type { EntryDetailResponse, EntrySummaryItem } from "../api/types";
import type { Collection, TopicChapter } from "../api/wiki-topics";
import { element } from "../dom";
import { t } from "../i18n";
import { ownsEntry } from "../search/multi-icon-source";
import { relatedEntry } from "./catalog-reading";
import { ITEM_DETAIL_KINDS } from "./registry";
import "./topic-related.css";

interface Passage {
  item: Collection;
  chapter: TopicChapter;
}

function chapterRow(entry: EntrySummaryItem | undefined, id: string) {
  if (entry?.entity_id !== id || !ownsEntry("eldenring", id, entry.entity_type)) return;
  const name = t(entry.name_zh ?? "", entry.name_en ?? "");
  if (typeof name !== "string" || !name.trim() || name.trim() === id || name.trim() === "[redacted]") return;
  const kind = entry.subcategory === "arrow" || entry.subcategory === "bolt" ? "ammo" : entry.entity_type;
  return { id, kind, row: relatedEntry(id, name.trim(), kind) };
}

export async function prepareTopicGroups(
  api: Pick<ApiClient, "entrySummaries">, passages: Passage[], article: string, build: string, signal: AbortSignal,
) {
  const groups = new Map<string, HTMLDetailsElement>();
  const ids = new Set(passages.flatMap(p => p.chapter.entries));
  ids.delete(article);
  if (!ids.size) return groups;
  const entries = await api.entrySummaries([...ids], signal, build);
  if (signal.aborted) return groups;
  const shown = new Set<string>();
  const featured = new Set<string>();
  for (const { item, chapter } of passages) {
    const members = [...new Set(chapter.entries)].filter(id => id !== article);
    const rows = members.map(id => chapterRow(entries.get(id), id));
    // A missing summary invalidates this chapter even if that ID appeared in an earlier topic.
    if (!rows.every(row => row !== undefined)) continue;
    const fresh = rows.filter(({ id }) => !shown.has(id));
    if (!fresh.length) continue;
    if (fresh.some(({ kind }) => kind === "skill" || ITEM_DETAIL_KINDS.has(kind))) featured.add(item.slug);
    members.forEach(id => shown.add(id));
    const group = element("details", "topic-related");
    group.dataset.passage = item.slug;
    const heading = t(chapter.label, chapter.label_en);
    const label = t("同节阅读", "In this section");
    const summary = element("summary", undefined, heading === t(item.title, item.title_en) ? label : label + " · " + heading);
    summary.append(element("small", "muted", t("（" + fresh.length + " 条）", " (" + fresh.length + ")")));
    const note = element("p", "muted", t(
      "同节收录仅供延伸阅读，装备适配和制作配方请查词条。",
      "Grouped for reading. Check individual entries for compatibility and recipes.",
    ));
    const list = element("div", "topic-siblings");
    list.append(...fresh.map(({ row }) => row));
    group.append(summary, note, list);
    groups.set(item.slug, group);
  }
  const rank = ({ item }: Passage) => featured.has(item.slug) ? 0 : groups.has(item.slug) ? 1 : 2;
  passages.sort((a, b) => rank(a) - rank(b));
  return groups;
}

// Open the saved disclosure before entry-topics-ready. The shared reader owns focus and scrolling.
export function reopenTopic(
  detail: EntryDetailResponse, link: HTMLAnchorElement, group?: HTMLDetailsElement, more?: HTMLDetailsElement,
) {
  const saved = window.history.state?.reading;
  if (saved?.owner !== "eldenring" || saved.entity !== detail.entry.entity_id || saved.build !== detail.build_id
    || !Number.isFinite(saved.y) || saved.passage !== link.dataset.passage || !saved.focus) return;
  if (group && [...group.querySelectorAll<HTMLElement>(saved.preview ? "button[data-preview-id]" : "a[href]")]
    .some(node => (saved.preview ? node.dataset.previewId : node.getAttribute("href")) === saved.focus)) {
    group.open = true;
  } else if (saved.preview || link.getAttribute("href") !== saved.focus) return;
  if (more) more.open = true;
}

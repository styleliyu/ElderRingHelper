import type { ApiClient } from "../api/client";
import type { EntrySummaryItem } from "../api/types";
import type { Collection, TopicChapter } from "../api/wiki-topics";
import { element } from "../dom";
import { t } from "../i18n";
import { ownsEntry } from "../search/multi-icon-source";
import { relatedEntry } from "./catalog-reading";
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
  return { id, row: relatedEntry(id, name.trim(), kind) };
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
  for (const { item, chapter } of passages) {
    const members = [...new Set(chapter.entries)].filter(id => id !== article);
    const rows = members.map(id => chapterRow(entries.get(id), id));
    // A missing summary invalidates this chapter even if that ID appeared in an earlier topic.
    if (!rows.every(row => row !== undefined)) continue;
    const fresh = rows.filter(({ id }) => !shown.has(id));
    if (!fresh.length) continue;
    members.forEach(id => shown.add(id));
    const group = element("details", "topic-related");
    group.dataset.passage = item.slug;
    const heading = t(chapter.label, chapter.label_en);
    const summary = element("summary", undefined, t("同节词条", "In section"));
    summary.setAttribute("aria-label", heading + " · " + summary.textContent);
    const list = element("div", "topic-siblings");
    list.append(...fresh.map(({ row }) => row));
    group.append(summary, element("p", "muted", heading), list);
    groups.set(item.slug, group);
  }
  return groups;
}

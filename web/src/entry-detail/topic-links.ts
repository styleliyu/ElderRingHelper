import { element, renderNow, textLink } from "../dom";
import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import type { TopicId } from "../api/wiki-topics";
import { collectionHash } from "../home/topics";
import { getLocale, t } from "../i18n";
import { topicHash } from "../router";
import { catalogOnly, relatedEntry } from "./catalog-reading";
import { questStageAnchor } from "./quest-text";
import { prepareTopicGroups } from "./topic-related";

function jump(topic: TopicId, pick: string, text: string) {
  return textLink(topicHash(topic, new URLSearchParams({ pick })), text, "text-link entry-topic-link");
}

export async function attachTopicLinks(
  root: HTMLElement, api: Pick<ApiClient, "datasetId" | "readTopic" | "wikiCollections" | "entrySummaries">,
  detail: EntryDetailResponse, signal: AbortSignal,
  readingOnly = false,
  updateLayout = renderNow,
) {
  if (signal.aborted || api.datasetId !== "eldenring" || detail.status !== "found") return;
  const article = detail.entry.entity_id;
  const intro = root.querySelector('[data-section-kind="overview"], [data-section-kind="biography"]')
    ?? root.querySelector('section[data-section-kind="skill"]') ?? root;
  if (api.wikiCollections) {
    const local = !readingOnly && detail.profile === "local-full" && !detail.catalog_navigation
      && !catalogOnly(detail) && ["available", "partial"].includes(detail.entry.availability);
    const locale = getLocale();
    const build = detail.build_id;
    const current = () => !signal.aborted && api.datasetId === "eldenring" && getLocale() === locale
      && detail.build_id === build && detail.entry.entity_id === article;
    void api.wikiCollections(signal, detail.build_id, readingOnly, article).then(async data => {
      if (!current() || data.dataset_id !== api.datasetId || data.build_id !== build) return;
      const topics = data.items.flatMap(item => {
        const chapter = item.chapters.find(ch => ch.entries.includes(article));
        return chapter ? [{ item, chapter }] : [];
      });
      if (!topics.length) return;
      let groups: Map<string, HTMLDetailsElement> | undefined;
      if (local) {
        // Keep shared companions with the most relevant passage, even when they occur in several collections.
        const name = detail.entry.name_zh?.trim();
        const named = ({ chapter }: typeof topics[number]) => Number(!!name && chapter.label.includes(name));
        topics.sort((a, b) => named(b) - named(a)
          || a.chapter.entries.indexOf(article) - b.chapter.entries.indexOf(article));
        try {
          groups = await prepareTopicGroups(api, topics, article, build, signal);
        } catch { /* Keep the verified topic links if summaries are unavailable. */ }
        if (!current()) return;
      }
      // Catalog entries can use the chapter itself as their main reading text.
      const panel = readingOnly && detail.catalog_navigation ? undefined : element("details", "more-topics entry-topics");
      let host: HTMLElement = panel ?? element("div", "catalog-reading");
      if (panel) {
        panel.append(element("summary", undefined, t("相关专题", "Related topics")));
        // Recommendations can arrive while a reader is about to follow a quest step.
        const quest = root.querySelector(':scope > [data-section-kind="questline"]');
        updateLayout(() => {
          if (quest) quest.after(panel);
          else intro.append(panel);
        });
      } else intro.insertBefore(host, intro.querySelector(":scope > h3, :scope > a"));
      const passages: { text: HTMLElement; slug: string; ids: string[] }[] = [];
      for (const [index, { item, chapter }] of topics.entries()) {
        if (index === (panel ? 4 : 2)) {
          const extra = element("details", "more-topics");
          extra.append(element("summary", undefined, t("更多相关专题", "More related topics")));
          host.append(extra);
          host = extra;
        }
        const link = textLink(
          collectionHash(item.slug, article),
          (panel ? "" : t("专题 · ", "Topic · ")) + t(item.title, item.title_en),
          "text-link entry-topic-link",
        );
        if (panel) {
          const row = element("div");
          link.dataset.passage = item.slug;
          link.title = t(chapter.label, chapter.label_en);
          row.append(link);
          const group = groups?.get(item.slug);
          if (group) row.append(group);
          host.append(row);
          continue;
        }
        const text = element("p", undefined, t(chapter.blurb, chapter.blurb_en));
        host.append(link, text);
        const ids = chapter.entries.filter(id => id !== article);
        if (ids.length) passages.push({ text, slug: item.slug, ids });
      }
      if (!passages.length) return;
      const entries = await api.entrySummaries(passages.flatMap(p => p.ids), signal, detail.build_id);
      if (!current()) return;
      for (const { text, slug, ids } of passages) {
        const rows = ids.map(id => {
          const entry = entries.get(id);
          if (entry?.entity_id !== id || !entry.entity_type) return;
          const name = t(entry.name_zh ?? "", entry.name_en ?? "").trim();
          if (!name || name === id) return;
          return relatedEntry(id, name, entry.entity_type);
        });
        if (!rows.every(row => row !== undefined)) continue;
        const group = element("div", "topic-siblings");
        group.dataset.passage = slug;
        const heading = element("small", "muted", t("同节阅读", "In this section"));
        group.append(heading, ...rows);
        text.after(group);
      }
    }).catch(() => {}).finally(() => {
      if (current()) root.dispatchEvent(new Event("entry-topics-ready", { bubbles: true }));
    });
  }
  if (readingOnly) return;
  const exchange = root.querySelector(".remembrance-rewards");
  const acquisition = root.querySelector('[data-section-kind="acquisition"]');
  const records = new Set<string>();
  if (acquisition) {
    for (const section of detail.sections) {
      const source = section.data?.records;
      if (section.kind !== "acquisition" || !["available", "partial"].includes(section.availability) || !Array.isArray(source)) continue;
      for (const row of source) {
        if (row?.acquisition_type === "remembrance_exchange" && typeof row.acquisition_id === "string") records.add(row.acquisition_id);
      }
    }
  }
  const risks = root.querySelectorAll<HTMLElement>(".questline-stage:has(.quest-step__risk)");
  const type = exchange || records.size ? "remembrances" : risks.length ? "quest-choices" : null;
  if (!type) return;
  const data = await api.readTopic(type, detail.build_id, signal);
  if (signal.aborted || data.dataset_id !== api.datasetId || data.build_id !== detail.build_id || data.id !== type) return;
  if (data.id === "remembrances") {
    for (const group of data.items) {
      if (exchange && group.entity_id === article) {
        exchange.append(jump(data.id, article, t("对照兑换条件", "Compare exchange costs")));
      }
      if (acquisition && group.rewards.some(item => item.acquisitions.some(record =>
        records.has(record.acquisition_id) && (item.entity_id === article || record.member_id === article)))) {
        acquisition.append(jump(data.id, group.entity_id, t("同一份追忆还能换什么", "Other rewards for this Remembrance")));
      }
    }
  } else {
    for (const group of data.items) {
      if (!group.characters.some(actor => actor.member_id === article)) continue;
      const source = [...risks].find(stage => stage.id === questStageAnchor(group.source.stage_id));
      const risk = source?.querySelector<HTMLElement>(".quest-step__risk");
      if (!risk || risk.querySelector("a")) continue;
      const link = jump(data.id, group.source.stage_id, t("分支对照", "Compare choices"));
      if (risk.hasAttribute("data-missable")) risk.append(" · ", link);
      else risk.replaceChildren(link);
    }
  }
}

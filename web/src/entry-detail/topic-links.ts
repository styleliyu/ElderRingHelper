import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import type { TopicId } from "../api/wiki-topics";
import { collectionHash } from "../home/topics";
import { t } from "../i18n";
import { topicHash } from "../router";
import { questStageAnchor } from "./quest-text";

function jump(topic: TopicId, pick: string, text: string) {
  const link = document.createElement("a");
  link.href = topicHash(topic, new URLSearchParams({ pick }));
  link.className = "text-link entry-topic-link";
  link.textContent = text + " →";
  return link;
}

export async function attachTopicLinks(
  root: HTMLElement, api: Pick<ApiClient, "datasetId" | "readTopic" | "wikiCollections">, detail: EntryDetailResponse, signal: AbortSignal,
  readingOnly = false,
) {
  if (signal.aborted || api.datasetId !== "eldenring" || detail.status !== "found") return;
  const article = detail.entry.entity_id;
  const intro = root.querySelector('[data-section-kind="overview"], [data-section-kind="biography"]')
    ?? root.querySelector('[data-section-kind="evidence"]') ?? (readingOnly ? root : null);
  if (intro && api.wikiCollections) {
    void api.wikiCollections(signal, detail.build_id, readingOnly).then(data => {
      if (signal.aborted || data.dataset_id !== api.datasetId || data.build_id !== detail.build_id) return;
      for (const item of data.items) {
        const chapter = item.chapters.find(ch => ch.entries.includes(article));
        if (!chapter) continue;
        const link = document.createElement("a");
        link.className = "text-link entry-topic-link";
        link.href = collectionHash(item.slug, article);
        link.textContent = t("专题 · ", "Topic · ") + t(item.title, item.title_en) + " →";
        if (readingOnly && detail.catalog_navigation) {
          const lead = document.createElement("p");
          lead.append(link, t(chapter.blurb, chapter.blurb_en));
          intro.append(lead);
        } else intro.append(link);
      }
    }).catch(() => {});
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
      source?.querySelector(".quest-step__body")?.append(jump(
        data.id, group.source.stage_id, t("对照这一步的分支", "Compare choices at this step"),
      ));
    }
  }
}

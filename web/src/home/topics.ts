import { element, textLink } from "../dom";
import type { ApiClient } from "../api/client";
import type { Collection, TopicCollections, TopicSummary, WikiTopics } from "../api/wiki-topics";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { t } from "../i18n";
import { selectionHref, topicHash, type TopicKey } from "../router";
import { covers } from "../topics/playstyles";
import { topicPicks } from "./topic-picks";

export function topicTitle(id: TopicKey) {
  if (id === "collections") return t("专题目录", "All topics");
  return id === "remembrances" ? t("追忆兑换表", "Remembrance exchanges")
    : t("人物支线", "Quest choices and lockouts");
}

export function collectionHash(slug: string, pick?: string) {
  const query = new URLSearchParams({ set: slug });
  if (pick) query.set("pick", pick);
  return topicHash("collections", query);
}

function tile(href: string, name: string, cover?: string, caption?: string) {
  const link = element("a", "home-topic");
  link.href = href;
  if (cover) {
    const emblem = element("span", "topic-emblem");
    emblem.setAttribute("aria-hidden", "true");
    emblem.dataset.cover = cover;
    link.append(emblem);
  }
  const text = element("div");
  text.append(element("h3", undefined, name));
  if (caption) text.append(element("small", undefined, caption));
  link.append(text);
  return link;
}

export function collectionTile(item: Collection) {
  const cover = covers[item.slug];
  return tile(collectionHash(item.slug), t(item.title, item.title_en),
    cover && item.chapters.some(ch => ch.entries.includes(cover)) ? cover : undefined,
    item.target ? t("本篇", "Base game") : t(item.lead, item.lead_en));
}

export function indexTile(row: TopicSummary) {
  return tile(topicHash(row.id), topicTitle(row.id), row.id === "remembrances" ? "er:goods:2950" : undefined);
}

export function loadCovers(host: HTMLElement, api: ApiClient, build: string, signal: AbortSignal) {
  if (api.datasetId !== "eldenring" || signal.aborted) return;
  hydrateEntryThumbnails([...host.querySelectorAll<HTMLElement>("[data-cover]")].map(slot => ({
    host: slot, entityId: slot.dataset.cover!, label: "", size: "compact",
  })), api, signal, build);
}

export async function loadTopics(
  host: HTMLElement, client: ApiClient, ids: string[], signal: AbortSignal, readingOnly = false,
  libraryRequest?: Promise<TopicCollections | undefined>, indexRequest?: Promise<WikiTopics | undefined>,
) {
  const address = location.href;
  const active = () => !signal.aborted && client.datasetId === "eldenring" && ids.includes("eldenring") && location.href === address;
  if (!active()) return;
  const [catalog, series] = await Promise.all([
    readingOnly ? undefined : (indexRequest ?? client.wikiTopics(signal)).catch(() => undefined),
    (libraryRequest ?? client.wikiCollections(signal, undefined, readingOnly)).catch(() => undefined),
  ]);
  const index = catalog?.dataset_id === "eldenring" && catalog.build_id?.trim() ? catalog : undefined;
  const library = series?.dataset_id === "eldenring" && series.build_id?.trim() ? series : undefined;
  const build = index?.build_id ?? library?.build_id;
  if (!active() || !build) return;
  const topics = library?.build_id === build ? library.items : [];
  const records = index?.items.filter(row => row.availability === "available" && row.total > 0) ?? [];
  const shortcuts = element("div", "topic-picks__shortcuts");
  for (const key of ["remembrances", "quest-choices"]) {
    const record = records.find(row => row.id === key);
    if (!record) continue;
    const link = indexTile(record);
    link.href = selectionHref("eldenring", ids, link.hash);
    shortcuts.append(link);
  }
  if (!topics.length && !shortcuts.childElementCount) return;
  host.classList.add("topic-picks");
  const line = element("div", "wiki-home__line topic-picks__title");
  line.append(element("h2", undefined, t("原版专题", "Elden Ring topics")));
  host.append(line);
  const footer = element("div", "topic-picks__footer");
  if (shortcuts.childElementCount) footer.append(shortcuts);
  if (topics.length) {
    const directory = textLink("", "");
    const list = element("div", "topic-picks__list");
    const tiles = new Map<Collection, HTMLAnchorElement>();
    const picks = topicPicks(topics, build, ids, readingOnly, () => host.isConnected && active(), (group, visible) => {
      const query = group.id ? new URLSearchParams({ group: group.id }) : undefined;
      directory.href = selectionHref("eldenring", ids, topicHash("collections", query));
      const label = group.id ? t("本类专题", "View group") : t("全部专题", "All topics");
      directory.textContent = label;
      directory.setAttribute("aria-label", group.id ? label + " · " + group.title : label);
      list.replaceChildren(...visible.map(item => {
        const existing = tiles.get(item);
        if (existing) return existing;
        const link = collectionTile(item);
        link.href = selectionHref("eldenring", ids, link.hash);
        tiles.set(item, link);
        return link;
      }));
      if (list.isConnected) loadCovers(list, client, build, signal);
    });
    if (picks.select) line.append(picks.select);
    line.append(directory);
    host.append(list);
    footer.append(picks.pager);
  }
  host.append(footer);
  host.hidden = false;
  loadCovers(host, client, build, signal);
}

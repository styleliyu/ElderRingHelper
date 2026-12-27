import type { ApiClient } from "../api/client";
import type { Collection, TopicSummary } from "../api/wiki-topics";
import { entryThumbnail } from "../components/entry-image";
import { entrySigil } from "../components/sigil";
import { t } from "../i18n";
import { selectionHref, topicHash, type TopicKey } from "../router";

export function topicTitle(id: TopicKey) {
  if (id === "collections") return t("专题目录", "All topics");
  return id === "remembrances" ? t("追忆兑换表", "Remembrance exchanges")
    : t("支线分歧与错过", "Quest choices and lockouts");
}

export function collectionHash(slug: string, pick?: string) {
  const query = new URLSearchParams({ set: slug });
  if (pick) query.set("pick", pick);
  return topicHash("collections", query);
}

export function topicTotals(topic: TopicSummary) {
  const { total, article_total: articles, relation_total: links } = topic;
  const n = (count: number, label: string, plural = label + "s") => count + " " + (count === 1 ? label : plural);
  return topic.id === "remembrances"
    ? t(`${total} 份追忆 · ${articles} 件奖励`, n(total, "Remembrance") + " · " + n(articles, "reward"))
    : t(`${total} 个关键步骤 · ${links} 条分支`, n(total, "decision point") + " · " + n(links, "branch", "branches"));
}

function tile(href: string, name: string, caption: string, icon: string, cover?: string) {
  const link = document.createElement("a");
  link.className = "home-topic";
  link.href = href;
  const emblem = document.createElement("span");
  emblem.className = "topic-emblem";
  emblem.setAttribute("aria-hidden", "true");
  if (cover) emblem.dataset.cover = cover;
  emblem.append(entrySigil(icon));
  const title = document.createElement("h3");
  title.textContent = name;
  const info = document.createElement("small");
  info.textContent = caption;
  link.append(emblem, title, info);
  return link;
}

export function collectionTile(item: Collection) {
  const count = item.chapters.reduce((n, ch) => n + ch.entries.length, 0);
  const caption = item.target ? t(`本篇 · 全 ${count} 件`, `Base game · All ${count} entries`)
    : t(item.lead, item.lead_en);
  return tile(collectionHash(item.slug), t(item.title, item.title_en), caption,
    item.target ? "weapon" : "spell", item.chapters[0]!.entries[0]);
}

export function indexTile(row: TopicSummary) {
  const exchange = row.id === "remembrances";
  const name = exchange && row.total === 25 ? t("全追忆", "All Remembrances") : topicTitle(row.id);
  return tile(topicHash(row.id), name, topicTotals(row), exchange ? "item" : "character",
    exchange ? "er:goods:2950" : undefined);
}

export async function loadCovers(host: HTMLElement, api: ApiClient, build: string, signal: AbortSignal) {
  const emblems = [...host.querySelectorAll<HTMLElement>("[data-cover]")];
  if (!emblems.length) return;
  const entries = await api.entrySummaries(emblems.map(el => el.dataset.cover!), signal, build);
  if (signal.aborted || api.datasetId !== "eldenring") return;
  for (const el of emblems) {
    const item = entries.get(el.dataset.cover!);
    const image = entryThumbnail(item?.image, "", "compact", api.datasetId);
    if (image) el.append(image);
  }
}

export async function loadTopics(
  host: HTMLElement, client: ApiClient, ids: string[], signal: AbortSignal, readingOnly = false,
) {
  if (client.datasetId !== "eldenring" || !ids.includes("eldenring")) return;
  const [index, library] = await Promise.all([
    readingOnly ? undefined : client.wikiTopics(signal).catch(() => undefined),
    client.wikiCollections(signal, undefined, readingOnly).catch(() => undefined),
  ]);
  const build = index?.build_id ?? library?.build_id;
  if (signal.aborted || !build || client.datasetId !== "eldenring") return;
  const topics = library?.build_id === build ? library.items : [];
  const records = index?.items.filter(row => row.availability === "available" && row.total) ?? [];
  if (!topics.length && !records.length) return;
  const line = document.createElement("div");
  line.className = "wiki-home__line";
  const title = document.createElement("h2");
  title.textContent = t("原版专题", "Elden Ring topics");
  line.append(title);
  if (topics.length) {
    const all = document.createElement("a");
    all.href = selectionHref("eldenring", ids, topicHash("collections"));
    all.className = "text-link";
    all.textContent = t("全部专题 →", "All topics →");
    line.append(all);
  }
  host.append(line);
  const add = (link: HTMLAnchorElement) => {
    link.href = selectionHref("eldenring", ids, link.hash);
    host.append(link);
  };
  const exchange = records.find(row => row.id === "remembrances");
  const quest = records.find(row => row.id === "quest-choices");
  const armaments = topics.find(item => item.slug === "legendary-armaments");
  if (exchange) add(indexTile(exchange));
  if (armaments) add(collectionTile(armaments));
  const motifs = topics.filter(item => !item.target);
  const picks = ["godskin-black-flame", "warrior-jars"].map(slug => motifs.find(item => item.slug === slug));
  for (const item of new Set([...picks, ...motifs, ...topics])) {
    if (host.childElementCount >= 5) break;
    if (item && item !== armaments) add(collectionTile(item));
  }
  if (quest) {
    const tool = indexTile(quest);
    tool.classList.add("home-topic--guide");
    add(tool);
  }
  host.hidden = false;
  void loadCovers(host, client, build, signal).catch(() => {});
}

import type { EntrySummaryItem } from "../api/types";
import type { Collection, CollectionAcquisitions, CollectionRecord, TopicCollections, WikiTopics } from "../api/wiki-topics";
import { methodLabel, regionName } from "../entry-detail/acquisition-view";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { collectionTile, indexTile, loadCovers } from "../home/topics";
import { displayEntryNames, t } from "../i18n";
import { acquisitionHash, entryHash, topicHash } from "../router";
import { icon, node, paintIcons, preview } from "./details";
import type { TopicOptions } from "./page";

function directory(host: HTMLElement, library: TopicCollections, indexes?: WikiTopics) {
  const live = library.build_id === indexes?.build_id
    ? indexes.items.filter(row => row.availability === "available" && row.total) : [];
  const group = (heading: string, links: HTMLAnchorElement[]) => {
    if (!links.length) return;
    const section = node("section", "collection-group");
    section.append(node("h2", "", heading), ...links);
    host.append(section);
  };
  group(t("主题阅读", "Themes"), library.items.filter(item => !item.target).map(collectionTile));
  group(t("收集一览", "Collections"), [
    ...live.filter(row => row.id === "remembrances").map(indexTile),
    ...library.items.filter(item => item.target).map(collectionTile),
  ]);
  group(t("支线查阅", "Quest reference"), live.filter(row => row.id === "quest-choices").map(indexTile));
  for (const link of host.querySelectorAll<HTMLAnchorElement>(".home-topic")) link.dataset.topicKey = link.hash;
}

function article(item: EntrySummaryItem, selected: boolean, build: string, records?: CollectionRecord[]) {
  const { entity_id: id, entity_type: kind } = item;
  const name = displayEntryNames(item.name_zh, item.name_en).primary;
  const row = node("li", "collection-item");
  const detail = node("a", "topic-article");
  detail.href = entryHash(id);
  detail.dataset.topicKey = id;
  if (selected) detail.setAttribute("aria-current", "true");
  const label = node("span", "", name);
  const first = records?.[0];
  const summary = first ? [regionName(first), methodLabel(first.acquisition_type),
    records.length > 1 && t(`共 ${records.length} 条线索`, `${records.length} clues`)].filter(Boolean).join(" · ")
    : records ? t("获取方式待补", "Acquisition unknown") : entryTypeLabel(kind);
  label.append(node("small", "topic-note", summary));
  detail.append(icon(id, name, kind), label);
  row.append(detail);
  if (first) {
    const route = node("a", "text-link", t("获取", "Obtain"));
    route.href = acquisitionHash(id, first.acquisition_id, build);
    route.dataset.acquisitionId = first.acquisition_id;
    route.dataset.build = build;
    route.setAttribute("aria-label", t(`获取${name}`, `How to obtain ${name}`));
    route.dataset.topicKey = id + "/get";
    row.append(route);
  }
  row.append(preview(id, name));
  return row;
}

function chapterList(
  host: HTMLElement, item: Collection, entries: Map<string, EntrySummaryItem>, pick: string | null,
  build: string, acquisitions?: CollectionAcquisitions,
) {
  host.append(node("p", "collection-lead", t(item.lead, item.lead_en)));
  const routes = new Map(acquisitions?.items.map(row => [row.entity_id, row.records]));
  for (const chapter of item.chapters) {
    const section = node("section", "collection-chapter");
    const intro = node("div", "");
    intro.append(node("h2", "", t(chapter.label, chapter.label_en)), node("p", "", t(chapter.blurb, chapter.blurb_en)));
    const list = node("ul", "");
    for (const id of chapter.entries) list.append(article(entries.get(id)!, id === pick, build, routes.get(id)));
    section.append(intro, list);
    host.append(section);
  }
  paintIcons(host, entries);
}

function restore(host: HTMLElement, options: TopicOptions, build: string, selected: string, signal: AbortSignal) {
  const prior = options.read();
  host.addEventListener("click", event => {
    if (event.defaultPrevented || event.button || event.metaKey || event.altKey || event.ctrlKey || event.shiftKey) return;
    const focus = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-topic-key]")?.dataset.topicKey : null;
    if (focus) options.write({ id: "collections", build, selected, focus, y: window.scrollY, offset: 0 },
      topicHash("collections", options.query));
  }, { signal });
  if (prior?.id === "collections" && prior.selected === selected && prior.build === build && prior.focus) {
    const link = [...host.querySelectorAll<HTMLElement>("[data-topic-key]")].find(el => el.dataset.topicKey === prior.focus);
    if (link) {
      link.focus({ preventScroll: true });
      window.scrollTo({ top: prior.y, behavior: "instant" });
      return;
    }
  }
  host.querySelector<HTMLElement>("[aria-current]")?.scrollIntoView?.({ block: "center" });
}

export async function renderCollections(
  root: HTMLElement, title: HTMLElement, status: HTMLElement, options: TopicOptions, signal: AbortSignal,
) {
  const { api, query, readingOnly } = options;
  const slug = query.get("set");
  const current = () => !signal.aborted && api.datasetId === "eldenring";
  const [library, indexes] = await Promise.all([
    api.wikiCollections(signal, undefined, readingOnly),
    slug || readingOnly ? undefined : api.wikiTopics(signal).catch(() => undefined),
  ]);
  if (!current()) return;
  const build = library.build_id;
  const host = node("div", "collection-content");
  if (!slug) {
    directory(host, library, indexes);
    status.textContent = host.childElementCount ? "" : t("当前版本暂无专题。", "No topics in this edition.");
    void loadCovers(host, api, build, signal).catch(() => {});
  } else {
    const item = library.items.find(entry => entry.slug === slug);
    if (!item) {
      status.textContent = t("当前版本未收录这个专题。", "This topic is unavailable in this edition.");
      return;
    }
    const ids = item.chapters.flatMap(ch => ch.entries);
    const [entries, acquisitions] = await Promise.all([
      api.entrySummaries(ids, signal, build),
      item.target && !readingOnly ? api.collectionAcquisitions(item, build, signal).catch(() => undefined) : undefined,
    ]);
    if (!current()) return;
    if (ids.some(id => !entries.get(id)?.name_zh && !entries.get(id)?.name_en)) throw new Error("Missing topic entry");
    title.textContent = t(item.title, item.title_en);
    status.textContent = item.target ? t(`本篇 · 全 ${ids.length} 件`, `Base game · All ${ids.length} entries`)
      : t(`${ids.length} 篇词条`, `${ids.length} entries`);
    chapterList(host, item, entries, query.get("pick"), build, acquisitions);
  }
  root.append(host);
  restore(host, options, build, slug ?? "", signal);
  return slug ? build : undefined;
}

import type { ApiClient } from "../api/client";
import { originalGameSource } from "../api/local-crafting";
import type { DatasetChoice } from "../api/types";
import type { TopicCollections } from "../api/wiki-topics";
import { element, textLink } from "../dom";
import { t } from "../i18n";
import { selectionHref } from "../router";
import { checkedCollectionSlugs, readCollectionChecks } from "../topics/collection-progress";
import { collectionHash } from "./topics";
import "./collection-resume.css";

export async function loadCollectionResume(
  host: HTMLElement, api: ApiClient, book: DatasetChoice, ids: string[], signal: AbortSignal,
  library?: Promise<TopicCollections | undefined>,
): Promise<void> {
  host.hidden = true;
  const active = () => !signal.aborted && ids.length === 1 && ids[0] === book.id && api.datasetId === book.id
    && originalGameSource(book) && book.capabilities?.wiki_topics === true
    && book.capabilities.reading_collections !== true && book.capabilities.catalog !== false;
  if (!active()) return;
  const local = api.localReader?.();
  if (!local || local.datasetId !== book.id) return;
  const directory = await (library ?? local.wikiCollections(signal)).catch(() => undefined);
  if (!active() || !directory || directory.dataset_id !== book.id || !directory.build_id.trim()) return;
  const slugs = checkedCollectionSlugs(directory.build_id);
  if (!slugs?.size) return;

  const list = element("ul");
  for (const item of directory.items) {
    if (!slugs.has(item.slug)) continue;
    const entries = item.chapters.flatMap(chapter => chapter.entries);
    const checked = readCollectionChecks(directory.build_id, item.slug, entries);
    if (!checked) return;
    if (!checked.size) continue;
    const next = entries.find(id => !checked.has(id));
    if (!next) continue;

    const row = element("li");
    const link = element("a");
    link.href = selectionHref(book.id, ids, collectionHash(item.slug, next));
    const title = t(item.title, item.title_en);
    const count = t("已勾 ", "Checked ") + checked.size + " / " + entries.length;
    link.title = t("跳到首个未勾词条", "Go to the first unchecked entry");
    link.ariaLabel = [title, count, link.title].join(" · ");
    const progress = element("progress");
    progress.max = entries.length;
    progress.value = checked.size;
    progress.ariaHidden = "true";
    link.append(element("strong", "", title), element("small", "", count), progress);
    row.append(link);
    list.append(row);
    if (list.childElementCount === 3) break;
  }
  if (!list.childElementCount) return;

  const line = element("div", "wiki-home__line");
  line.append(element("h2", "", t("继续收集", "Resume checklists")),
    textLink(selectionHref(book.id, ids, "#/saved"), t("全部清单", "View all in Saved")));
  host.replaceChildren(line, list);
  host.hidden = false;
}

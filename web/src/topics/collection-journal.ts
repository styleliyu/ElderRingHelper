import type { ApiClient } from "../api/client";
import type { DatasetChoice } from "../api/types";
import type { TopicCollections } from "../api/wiki-topics";
import { element } from "../dom";
import { collectionHash } from "../home/topics";
import { t } from "../i18n";
import { datasetHref } from "../router";
import { checkedCollectionSlugs, readCollectionChecks } from "./collection-progress";
import { plainClick, topicOffset } from "./position";
import "./collection-journal.css";

function localTopics(api: ApiClient, book: DatasetChoice) {
  const caps = book.capabilities;
  return api.datasetId === "eldenring" && book.id === api.datasetId && book.available === true
    && (!book.release || book.release.dataset === book.id)
    && caps?.wiki_topics === true && caps.reading_collections !== true
    && caps.catalog_names_only !== true && caps.catalog !== false && caps.detail !== false;
}

function journalRows(library: TopicCollections, names: Record<string, string> | undefined, slugs: Set<string>) {
  const list = element("ul");
  for (const item of library.items) {
    if (!slugs.has(item.slug)) continue;
    const ids = item.chapters.flatMap(chapter => chapter.entries);
    const marked = readCollectionChecks(library.build_id, item.slug, ids);
    if (!marked) return;
    if (!marked.size) continue;

    const pick = ids.find(id => !marked.has(id));
    const row = element("li");
    const link = element("a", "collection-journal__link");
    link.dataset.checklist = item.slug;
    link.href = datasetHref(library.dataset_id, collectionHash(item.slug, pick));
    const progress = t("已勾 ", "Checked ") + marked.size + " / " + ids.length;
    let action = t("已全部勾选 · 回看", "All checked · Review");
    if (pick) {
      const name = names?.[pick];
      action = name ? t("首个未勾 · ", "First unchecked · ") + name
        : t("前往首个未勾词条", "Go to first unchecked entry");
    }
    link.append(
      element("strong", "", t(item.title, item.title_en)),
      element("span", "collection-journal__count", progress),
      element("span", "collection-journal__target", action),
    );
    row.append(link);
    list.append(row);
  }
  return list.childElementCount ? list : undefined;
}

export async function mountCollectionJournal(
  tools: HTMLElement, api: ApiClient, book: DatasetChoice, build: string, signal: AbortSignal,
): Promise<void> {
  const active = () => !signal.aborted && localTopics(api, book);
  if (!active() || typeof build !== "string" || !build.trim()) return;

  let saved = history.state?.collectionJournal;
  if (saved) history.replaceState({ ...history.state, collectionJournal: undefined }, "");
  const marked = checkedCollectionSlugs(build);
  if (!marked?.size) return;
  if (saved?.build === build && marked.has(saved.slug) && Number.isFinite(saved.top)) {
    for (const type of ["pointerdown", "keydown", "wheel", "touchstart"]) {
      window.addEventListener(type, () => { saved = undefined; }, { signal, passive: true, once: true });
    }
  } else saved = undefined;
  let library: TopicCollections;
  let names: Record<string, string> | undefined;
  try {
    if (api.wikiDirectory) {
      const directory = await api.wikiDirectory(signal);
      library = directory;
      names = directory.names;
    } else {
      library = await api.wikiCollections(signal, build);
    }
  } catch { return; }
  if (!active() || library?.dataset_id !== book.id || library.build_id !== build) return;

  const panel = element("details", "collection-journal");
  const summary = element("summary");
  const body = element("div");
  panel.append(summary, body);
  function refresh() {
    const slugs = active() && checkedCollectionSlugs(build);
    const list = slugs && journalRows(library, names, slugs);
    if (!list) {
      panel.remove();
      return;
    }
    const count = list.childElementCount;
    summary.textContent = t(`专题清单进度 · ${count} 篇`, `Topic checklists · ${count}`);
    body.replaceChildren(list);
    if (!panel.parentNode) tools.append(panel);
  }
  function guard(event: MouseEvent) {
    if (!active()) {
      event.preventDefault();
      panel.remove();
      return;
    }
    const link = event.target instanceof Element && event.target.closest("a");
    if (!link || !plainClick(event)) return;
    const state = history.state;
    const collectionJournal = { build, slug: link.dataset.checklist, top: link.getBoundingClientRect().top };
    history.replaceState({ ...state, collectionJournal, savedView: state?.savedView && { ...state.savedView, key: undefined } }, "");
  }
  panel.addEventListener("click", guard, { signal });
  panel.addEventListener("auxclick", guard, { signal });
  panel.addEventListener("toggle", () => {
    if (!panel.open) return;
    refresh();
    if (!saved || document.activeElement !== document.body) return;
    // The next unchecked entry can change while reading the same checklist.
    const link = [...body.querySelectorAll("a")].find(a => a.dataset.checklist === saved.slug);
    if (link?.isConnected) {
      link.focus({ preventScroll: true });
      scrollBy({ top: topicOffset(link, saved.top), behavior: "instant" });
    }
    saved = undefined;
  }, { signal });
  signal.addEventListener("abort", () => panel.remove(), { once: true });
  refresh();
  if (saved && document.activeElement === document.body) panel.open = true;
  else saved = undefined;
}

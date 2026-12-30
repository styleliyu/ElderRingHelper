import type { ApiClient } from "../api/client";
import type { TopicChapter, TopicCollections } from "../api/wiki-topics";
import { deferWhilePressed, element } from "../dom";
import { collectionHash } from "../home/topics";
import { getLocale, t } from "../i18n";
import { selectionHref } from "../router";
import { localGallery } from "./screenshot-batch-access";
import { cropSection, entryLink, groupedCrops, keepIconPosition, showCropLinks, type Picked } from "./screenshot-results";
import "./screenshot-topics.css";

export type ScreenshotTopicsApi = Partial<Pick<ApiClient,
  "datasetId" | "healthUrl" | "datasets" | "diagnostics" | "wikiDirectory" | "wikiCollections">>;
const owner = "eldenring";

function local(api: ScreenshotTopicsApi) {
  return api.datasets && api.diagnostics && (api.wikiDirectory || api.wikiCollections) && localGallery(api, owner);
}

async function permitted(api: ScreenshotTopicsApi, build: string, signal: AbortSignal) {
  if (!local(api) || !api.datasets || !api.diagnostics || signal.aborted) return false;
  const [registry, state] = await Promise.all([api.datasets(signal), api.diagnostics(signal)]);
  const books = registry.datasets.filter(book => book.id === owner);
  const book = books[0], caps = book?.capabilities;
  return !signal.aborted && local(api) && registry.default === owner && books.length === 1
    && book?.available === true && book.api_prefix === "" && caps?.entry_links === true
    && caps.wiki_topics === true && caps.reading_collections !== true
    && caps.catalog === true && caps.detail === true && caps.catalog_names_only !== true
    && state.profile === "local-full" && state.status === "ready" && state.capabilities?.detail === true
    && state.detail?.status === "ready" && state.detail.build_id === build;
}

function sharedTopics(data: TopicCollections, picks: Map<string, Picked>, current: () => boolean) {
  const list = element("ul");
  // The local collection contract lists canonical articles. A member or alias cannot substitute for one.
  for (const item of data.items) {
    const chapters = new Map<string, TopicChapter>();
    for (const chapter of item.chapters) {
      for (const id of chapter.entries) if (picks.has(id)) chapters.set(id, chapter);
    }
    if (chapters.size !== picks.size) continue;
    const row = element("li");
    row.append(element("strong", "", t(item.title, item.title_en)));
    const shared = new Set(chapters.values()).size === 1 && chapters.values().next().value;
    if (shared) row.append(element("div", "screenshot-topics__chapter", t(shared.label, shared.label_en)));
    for (const [id, { crop, target }] of picks) {
      const chapter = chapters.get(id)!;
      const href = selectionHref(owner, [owner], collectionHash(item.slug, id));
      const link = entryLink(href, target.name, current);
      link.append(element("span", "", shared ? crop : [crop, t(chapter.label, chapter.label_en)].join(" · ")));
      row.append(link);
    }
    list.append(row);
  }
  return list;
}

export function mountScreenshotTopics(host: HTMLElement, client: () => ScreenshotTopicsApi | undefined) {
  const panel = element("details", "screenshot-topics screenshot-relations");
  panel.hidden = true;
  host.append(panel);

  let previous: readonly Picked[] | undefined;
  let check: AbortController | undefined;
  let release: (() => void) | undefined;
  function clear() {
    previous = undefined;
    check?.abort();
    check = undefined;
    release?.();
    release = undefined;
    panel.open = false;
    panel.hidden = true;
  }
  function sync(picks: readonly Picked[], valid: () => boolean) {
    if (previous === picks) return;
    clear();
    previous = picks;
    const group = groupedCrops(picks, item => item.owner === owner).get(owner);
    if (!group || group.length < 2) return;
    const build = group[0]!.target.build;
    if (!build.trim()) return;
    const items = new Map(group.map(pick => [pick.target.id, pick]));
    const locale = getLocale();
    const { signal } = check = new AbortController();
    const allowed = () => !signal.aborted && panel.isConnected && locale === getLocale();
    async function prepare() {
      const api = client();
      const press = deferWhilePressed(host.closest("dialog") ?? host, signal);
      if (!api || !await permitted(api, build, signal) || !allowed() || !valid()) return;
      release = cropSection(panel, {
        title: t("原版 · 查共同专题", "Base game · Shared topics"),
        unavailable: t("当前版本无法核实共同专题。", "Cannot verify topics for this edition."),
        allowed,
        async read(status, body, request, live) {
          status.textContent = t("正在查共同专题…", "Checking shared topics…");
          const ready = await permitted(api, build, request);
          if (!live()) return;
          if (!ready || !client()) return clear();
          // Only the whole directory is requested. Picked entry IDs stay in the browser.
          const directory = api.wikiDirectory ? await api.wikiDirectory(request) : await api.wikiCollections!(request);
          if (!live()) return;
          if (directory.dataset_id !== owner || directory.build_id !== build) return clear();
          const verified = await permitted(api, build, request);
          if (!live()) return;
          if (!verified || !client()) return clear();
          const list = sharedTopics(directory, items, live);
          if (!list.childElementCount) {
            const labels = [...items.values()].map(({ target }) => target.name).join(t("、", ", "));
            status.textContent = t(`暂无同时收录${labels}的专题。`, `No topic covers ${labels} together.`);
            return;
          }
          showCropLinks(status, body, list);
        },
      }, valid);
      press.run(() => {
        if (!allowed() || !valid()) return;
        const restore = keepIconPosition();
        panel.hidden = false;
        restore?.();
      });
    }
    void prepare().catch(() => { if (!signal.aborted) clear(); });
  }
  return { sync, clear };
}

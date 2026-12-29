import type { ApiClient } from "../api/client";
import type { TopicChapter, TopicCollections } from "../api/wiki-topics";
import { element, textLink } from "../dom";
import { collectionHash } from "../home/topics";
import { getLocale, t } from "../i18n";
import { selectionHref } from "../router";
import type { verifiedCropItem } from "./icon-saved";
import "./screenshot-topics.css";

export type ScreenshotTopicsApi = Partial<Pick<ApiClient,
  "datasetId" | "healthUrl" | "datasets" | "diagnostics" | "wikiDirectory" | "wikiCollections">>;
type Picked = { crop: string; target: NonNullable<ReturnType<typeof verifiedCropItem>> };
const owner = "eldenring";

function local(api: ScreenshotTopicsApi) {
  if (api.datasetId !== owner || !api.healthUrl || !api.datasets || !api.diagnostics
    || (!api.wikiDirectory && !api.wikiCollections) || import.meta.env.VITE_API_MODE === "fixture"
    || !["http:", "https:"].includes(location.protocol)
    || !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname)) return false;
  const url = new URL(api.healthUrl, document.baseURI);
  return url.origin === location.origin && url.pathname === "/v1/health"
    && !url.username && !url.password && !url.search && !url.hash;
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

function articles(picks: readonly Picked[]) {
  const items = new Map<string, Picked>();
  let build = "";
  for (const pick of picks) {
    const entry = pick.target;
    if (entry.owner !== owner) continue;
    if (!entry.build.trim() || (build && build !== entry.build)) return;
    build = entry.build;
    const prior = items.get(entry.id);
    if (prior && (prior.target.type !== entry.type || prior.target.name !== entry.name)) return;
    if (!prior) items.set(entry.id, pick);
  }
  if (items.size >= 2) return { items, build };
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
    for (const [id, { crop, target }] of picks) {
      const chapter = chapters.get(id)!;
      const href = selectionHref(owner, [owner], collectionHash(item.slug, id));
      const link = textLink(href, target.name);
      link.append(element("span", "", [crop, t(chapter.label, chapter.label_en)].join(" · ")));
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.onclick = link.onauxclick = (event: Event) => {
        if (!current() || !link.isConnected || link.origin !== location.origin || link.getAttribute("href") !== href) {
          event.preventDefault();
        }
      };
      row.append(link);
    }
    list.append(row);
  }
  return list;
}

export function mountScreenshotTopics(host: HTMLElement, client: () => ScreenshotTopicsApi | undefined) {
  const panel = element("details", "screenshot-topics");
  panel.hidden = true;
  const title = element("summary");
  const names = element("div", "screenshot-topics__names");
  const status = element("div");
  status.setAttribute("role", "status");
  const results = element("div");
  panel.append(title, names, status, results);
  host.append(panel);

  let previous: readonly Picked[] | undefined;
  let check: AbortController | undefined;
  let reading: AbortController | undefined;
  function stop() {
    reading?.abort();
    reading = undefined;
    status.textContent = "";
    results.replaceChildren();
  }
  function clear() {
    previous = undefined;
    check?.abort();
    check = undefined;
    stop();
    panel.ontoggle = null;
    panel.open = false;
    panel.hidden = true;
    title.textContent = names.textContent = "";
  }
  function sync(picks: readonly Picked[], valid: () => boolean) {
    if (previous === picks) return;
    clear();
    previous = picks;
    const group = articles(picks);
    if (!group) return;
    const { build, items } = group;
    const locale = getLocale();
    const { signal } = check = new AbortController();
    const current = () => !signal.aborted && panel.isConnected && locale === getLocale() && valid();
    async function prepare() {
      const api = client();
      if (!api || !await permitted(api, build, signal) || !current()) return;
      title.textContent = t(`原版 ${items.size} 项 · 查共同专题`, `Base game · Topics shared by ${items.size} entries`);
      panel.hidden = false;
      panel.ontoggle = () => {
        stop();
        if (!panel.open || !current()) return;
        const request = reading = new AbortController();
        const live = () => !request.signal.aborted && panel.open && !panel.hidden && current();
        const labels = [...items.values()].map(({ target }) => target.name).join(t("、", ", "));
        names.textContent = t(`只查原版 · ${labels}`, `Base game only · ${labels}`);
        status.textContent = t("正在查共同专题…", "Checking shared topics…");
        void read(api, request.signal, live).catch(() => {
          if (live()) status.textContent = t("暂时无法核对原版专题，请收起后重试。", "Cannot verify topics. Reopen to retry.");
        });
      };
    }
    async function read(api: ScreenshotTopicsApi, request: AbortSignal, live: () => boolean) {
      const allowed = await permitted(api, build, request);
      if (!live()) return;
      if (!allowed || !client()) return clear();
      // Fetch the whole local index. No article IDs are included in the request.
      const directory = api.wikiDirectory ? await api.wikiDirectory(request) : await api.wikiCollections!(request);
      if (!live()) return;
      if (directory.dataset_id !== owner || directory.build_id !== build) return clear();
      const verified = await permitted(api, build, request);
      if (!live()) return;
      if (!verified || !client()) return clear();
      const list = sharedTopics(directory, items, live);
      if (!list.childElementCount) {
        status.textContent = t("当前版本没有同时收录这些词条的作者专题。", "No topic in this edition covers all these entries.");
        return;
      }
      status.textContent = t("同篇仅表示作者共同收录，配方和实测搭配需另行核实。点词条在新标签页查看。",
        "Shared coverage does not confirm a recipe or tested pairing. Open an entry in a new tab.");
      results.append(list);
    }
    void prepare().catch(() => { if (!signal.aborted) clear(); });
  }
  return { sync, clear };
}

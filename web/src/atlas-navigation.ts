import type { DatasetChoice } from "./api/types";
import { datasetIds, linkedDatasets } from "./dataset-selection";
import { guideQuery, isGuideDataset, selectedDatasets } from "./datasets";
import { resolveRoute, selectionHref, type Route } from "./router";
import type { SearchPosition } from "./search/cache";

export interface SearchOrigin {
  selection: string;
  owner: string;
  hash: string;
  position: SearchPosition | null;
}

type EntryRoute = Extract<Route, { kind: "entry" }>;

export interface AcquisitionOrigin {
  hash: string;
  owner: string;
  build?: string;
  acquisitionId?: string;
}

export function readAcquisitionOrigin(origin: AcquisitionOrigin | undefined, owner: string) {
  if (!origin || typeof origin.hash !== "string" || origin.owner !== owner || !origin.hash.startsWith("#/")) return;
  const source = resolveRoute(origin.hash).route;
  if (source.kind === "map" || source.kind === "entry" || source.kind === "topic") return origin;
}

export function entryOwner(route: EntryRoute, state: unknown, current: string): string {
  const stored = state && typeof state === "object" && "p10EntryDataset" in state ? state.p10EntryDataset : null;
  return datasetIds([route.query.get("entry_for"), stored])[0] ?? current;
}

export function previousEntry(hash: unknown, owner: string, current: string): string | undefined {
  if (typeof hash !== "string" || !hash.startsWith("#/entry/")) return;
  const { route } = resolveRoute(hash);
  if (route.kind === "entry" && route.entityId !== current && entryOwner(route, null, owner) === owner) return hash;
}

export function captureLibrarySource(location: Location, history: History, replacingSheet = false) {
  const route = resolveRoute(location.hash).route;
  const { owner, ids } = datasetContext(new URLSearchParams(location.search), []);
  if (route.kind !== "entry" || !ids.includes(owner) || entryOwner(route, history.state, owner) !== owner) return;
  const nav = window.navigation;
  const current = nav?.currentEntry;
  // A phone sheet occupies the history slot that the destination replaces.
  const source = replacingSheet && current ? nav.entries?.()[current.index - 1] : current;
  return { owner, ids, hash: location.hash, key: source?.key, steps: 1 };
}

export function librarySource(state: History["state"]) {
  const origin = state?.librarySource;
  if (!origin || !Array.isArray(origin.ids) || typeof origin.owner !== "string"
    || typeof origin.hash !== "string" || !origin.hash.startsWith("#/entry/")) return;
  const ids = datasetIds(origin.ids);
  const route = resolveRoute(origin.hash).route;
  const owner: string = origin.owner;
  if (!ids.includes(owner) || route.kind !== "entry" || entryOwner(route, null, owner) !== owner) return;
  const href = selectionHref(owner, ids, origin.hash);
  return {
    owner, href, entityId: route.entityId,
    back() {
      const nav = window.navigation;
      const current = nav?.currentEntry;
      if (current && origin.key) {
        const source = nav.entries?.().find(entry => entry.key === origin.key && entry.index < current.index);
        if (source?.url) {
          const address = new URL(source.url);
          if (address.pathname === location.pathname && address.hash === origin.hash
              && originQuery(address.search) === originQuery(new URL(href, location.href).search)) {
            history.go(source.index - current.index);
            return;
          }
        }
      } else if (!nav && Number.isSafeInteger(origin.steps) && origin.steps > 0 && origin.steps < history.length) {
        history.go(-origin.steps);
        return;
      }
      location.assign(href);
    },
  };
}

export function readingIndex(address: unknown) {
  if (typeof address !== "string" || !/^(?:\?[^#]*)?#\//.test(address)) return;
  const hash = address.slice(address.indexOf("#"));
  const { route } = resolveRoute(hash);
  if (["search", "home", "saved", "compare", "dataset-comparisons", "boss-resistances",
    "mod-changes", "mod-replacements"].includes(route.kind)) return { address, route };
}

export function datasetContext(params: URLSearchParams, choices: DatasetChoice[]) {
  // Explicit hashes without a dataset are old base-game links. Preferences
  // only apply to a fresh visit, before a route has been written.
  const ids = params.has("dataset") || params.has("datasets")
    ? selectedDatasets(params, choices) : ["eldenring"];
  const owner = params.get("dataset") ?? ids[0] ?? "eldenring";
  const selection = ids.join(",");
  const selected = ids.map(id => choices.find(choice => choice.id === id)
    ?? { id, label: id, available: false });
  return { ids, owner, selection, selected, multiple: ids.length > 1 };
}

export function changeSearchScope(
  query: URLSearchParams, ids: string[], target: DatasetChoice | undefined, previousWasDefault: boolean,
): { hash: string; defaultDiff: boolean } {
  const single = ids.length === 1;
  const guide = isGuideDataset(target);
  const params = new URLSearchParams(single && guide ? guideQuery(query, target) : query);
  for (const key of [...params.keys()]) {
    if (key === "cursor" || key === "offset" || key === "show" || key.startsWith("page.")) params.delete(key);
  }
  if (previousWasDefault && params.get("mod_diff") === "changed") params.delete("mod_diff");
  let defaultDiff = false;
  if (single) {
    params.delete("per");
    const base = ids[0] === "eldenring";
    if (!(target?.capabilities?.content_scope?.supported ?? base)) params.delete("scope");
    if (base || guide) params.delete("mod_diff");
    else if (!params.get("q")?.trim() && !params.has("mod_diff")) {
      params.set("mod_diff", "changed");
      defaultDiff = true;
    }
  }
  return { hash: params.size ? `#/search?${params}` : "#/search", defaultDiff };
}

export function originQuery(search: string) {
  const params = new URLSearchParams(search);
  params.delete("lang");
  // Generated links can omit the default owner, including the first library in a selection.
  if (params.get("dataset") === (linkedDatasets(params)[0] ?? "eldenring")) params.delete("dataset");
  return params.toString();
}

export function followAtlasLink(
  event: MouseEvent, location: Location, history: History, origin: SearchOrigin, navigation: () => number,
  render: (after?: () => void) => void,
  readingDeparture?: (link: HTMLAnchorElement) => ((id: number) => void) | undefined,
): void {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
  if (!link || link.target || link.hasAttribute("download")) return;
  const target = new URL(link.href, location.href);
  if (target.origin !== location.origin || target.pathname !== location.pathname || !target.hash.startsWith("#/")) return;
  const route = resolveRoute(target.hash).route;
  const lookup = history.state?.lookupFor;
  const fromLookup = (route.kind === "entry" || route.kind === "compare") && !!lookup?.id
    && lookup.href === location.href && link.closest("dialog.same-name-lookup[open]")?.id === lookup.id;
  const departure = route.kind === "entry" ? readingDeparture?.(link) : undefined;
  if (route.kind === "not-found" || (target.href === location.href && !fromLookup && !departure)) return;
  event.preventDefault();
  const destination = datasetContext(target.searchParams, []);
  const keepOrigin = origin.selection === destination.selection;
  const sameScope = target.search === location.search || originQuery(target.search) === originQuery(location.search);
  const home = /^#\/home(?:\?|$)/.test(location.hash) && link.closest(".wiki-home")
    ? datasetContext(new URLSearchParams(location.search), []) : undefined;
  const promoting = route.kind === "entry" && link.closest(".wiki-reader--sheet")
    && history.state?.previewFor === location.href;
  const fromArticle = route.kind === "compare" && link.closest(".entry-detail-content, .entry-switch");
  const source = (route.kind === "entry" && !sameScope) || fromArticle
    ? captureLibrarySource(location, history, !!promoting || fromLookup) : undefined;
  const section = link.hasAttribute("data-promote") ? link.dataset.fromSection
    : link.closest<HTMLElement>("[data-section-kind]")?.dataset.sectionKind;
  const comparisonSide = route.kind === "entry" && location.hash.startsWith("#/compare")
    ? link.closest<HTMLElement>("[data-compare-side]")?.dataset.compareSide : undefined;
  const state = {
    p10Navigation: navigation(),
    ...(comparisonSide === "left" || comparisonSide === "right" ? { comparisonSide } : {}),
    ...(source ? { librarySource: source } : {}),
    ...(route.kind === "entry" && readingIndex(location.hash)
      ? { indexFrom: (target.search === location.search ? "" : location.search || "?") + location.hash } : {}),
    ...(route.kind === "entry" && home ? { homeSteps: 1 } : {}),
    ...(route.kind === "topic" && home && !sameScope && home.selection === destination.selection
      && home.ids.includes(home.owner) ? { homeOwner: home.owner } : {}),
    ...(route.kind === "topic" && sameScope && (/^#\/(entry\/|(?:home|search)(?:\?|$))/.test(location.hash)
        || /^#\/topic\/collections(?:\?|$)/.test(location.hash) && link.hasAttribute("data-topic-key")
        || /^#\/topic\/quest-choices(?:\?|$)/.test(location.hash) && link.closest(".quest-tabs")
        || /^#\/saved(?:\?|$)/.test(location.hash) && link.matches(".collection-journal__link"))
      ? { topicFrom: location.hash } : {}),
    ...(route.kind === "entry" && sameScope && location.hash.startsWith("#/entry/")
      ? { entryFrom: location.hash, ...(section && ["skill", "skill_links", "mentions", "cookbook", "crafting-links"].includes(section)
        ? { entryFromSection: section } : {}) } : {}),
    ...(route.kind === "entry" && sameScope && /^#\/(map(?:\?|$)|topic\/)/.test(location.hash)
      ? { acquisitionOrigin: {
        hash: location.hash, owner: destination.owner, acquisitionId: link.dataset.acquisitionId, build: link.dataset.build,
      } } : {}),
    ...(keepOrigin ? { atlasOrigin: origin } : {}),
    ...(route.kind === "entry" ? { p10EntryDataset: destination.owner } : {}),
  };
  // Returning to a registered reading table must not push a new sheet over the forward entry.
  if (promoting || (fromLookup && !departure)) history.replaceState(state, "", target.href);
  else history.pushState(state, "", target.href);
  departure?.(state.p10Navigation);
  // Avoid forcing layout of a freshly mounted page when already at the top.
  render(window.scrollY || window.scrollX ? () => window.scrollTo?.({ top: 0, behavior: "instant" }) : undefined);
}

export function restoreAddress(ids: string[], origin: SearchOrigin): string {
  return selectionHref(ids.includes(origin.owner) ? origin.owner : ids[0]!, ids, origin.hash);
}

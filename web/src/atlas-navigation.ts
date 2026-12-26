import type { DatasetChoice } from "./api/types";
import { datasetIds } from "./dataset-selection";
import { guideQuery, isGuideDataset, selectedDatasets } from "./datasets";
import { entryHash, resolveRoute, selectionHref, type Route } from "./router";
import type { SearchPosition } from "./search/cache";

export interface SearchOrigin {
  selection: string;
  owner: string;
  hash: string;
  position: SearchPosition | null;
}

type EntryRoute = Extract<Route, { kind: "entry" }>;

export function entryOwner(route: EntryRoute, state: unknown, current: string): string {
  const stored = state && typeof state === "object" && "p10EntryDataset" in state ? state.p10EntryDataset : null;
  return datasetIds([route.query.get("entry_for"), stored])[0] ?? current;
}

export function scopedEntryHash(route: EntryRoute, owner: string, target: string): string {
  const params = new URLSearchParams(route.query);
  if (owner === target) params.delete("entry_for");
  else params.set("entry_for", owner);
  return entryHash(route.entityId) + (params.size ? "?" + params : "");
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

export function followAtlasLink(
  event: MouseEvent, location: Location, history: History, origin: SearchOrigin, navigation: () => number,
  render: () => void,
): void {
  if (event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
  const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
  if (!link || link.target || link.hasAttribute("download")) return;
  const target = new URL(link.href, location.href);
  if (target.origin !== location.origin || target.pathname !== location.pathname || !target.hash.startsWith("#/")) return;
  const route = resolveRoute(target.hash).route;
  if (route.kind === "not-found" || (target.search === location.search && route.kind !== "entry")) return;
  event.preventDefault();
  const destination = datasetContext(target.searchParams, []);
  const keepOrigin = origin.selection === destination.selection;
  history.pushState({
    p10Navigation: navigation(),
    ...(keepOrigin ? { atlasOrigin: origin } : {}),
    ...(route.kind === "entry" ? { p10EntryDataset: destination.owner } : {}),
  }, "", target.href);
  render();
  if (route.kind === "entry") window.scrollTo?.({ top: 0, behavior: "instant" });
}

export function restoreAddress(ids: string[], origin: SearchOrigin): string {
  return selectionHref(ids.includes(origin.owner) ? origin.owner : ids[0]!, ids, origin.hash);
}

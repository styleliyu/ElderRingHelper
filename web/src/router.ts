import { isEn } from "./i18n";
import { datasetIds, selectedDatasets } from "./dataset-selection";

export type TopicKey = import("./api/wiki-topics").TopicId | "collections";

export type Route =
  | { kind: "home"; query: URLSearchParams }
  | { kind: "topic"; topic: TopicKey; query: URLSearchParams }
  | { kind: "map"; query: URLSearchParams }
  | { kind: "search"; query: URLSearchParams }
  | { kind: "entry"; entityId: string; query: URLSearchParams }
  | { kind: "integrations"; query: URLSearchParams }
  | { kind: "feedback"; query: URLSearchParams }
  | { kind: "saved"; query: URLSearchParams }
  | { kind: "compare"; query: URLSearchParams }
  | { kind: "dataset-comparisons"; entityId: string; query: URLSearchParams }
  | { kind: "not-found"; path: string; query: URLSearchParams };

export interface RouteResolution {
  route: Route;
  redirectTo?: string;
}

const DEFAULT_ROUTE = "#/home";

function decodeSegment(value: string): string | null {
  try {
    const decoded = decodeURIComponent(value).trim();
    return decoded || null;
  } catch {
    return null;
  }
}

function splitHash(hash: string): { path: string; query: URLSearchParams } {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  const [path = "", query = ""] = raw.split("?", 2);
  return { path: path.startsWith("/") ? path : `/${path}`, query: new URLSearchParams(query) };
}

export function entryHash(entityId: string): string {
  return `#/entry/${encodeURIComponent(entityId)}`;
}

export function acquisitionRecord(query: URLSearchParams) {
  const id = query.get("record");
  const build = query.get("edition");
  if (query.get("anchor") !== "section-acquisition" || query.getAll("record").length !== 1
    || query.getAll("edition").length !== 1 || !id || !build
    || !/^[A-Za-z0-9._:-]{1,192}$/.test(id) || !/^[A-Za-z0-9._-]{1,96}$/.test(build)) return;
  return { id, build };
}

export function acquisitionHash(memberId: string, record: string, edition: string): string {
  const query = new URLSearchParams({ anchor: "section-acquisition", record, edition });
  return entryHash(memberId) + "?" + (acquisitionRecord(query) ? query : "anchor=section-acquisition");
}

export function topicHash(topic: TopicKey, query?: URLSearchParams): string {
  return `#/topic/${topic}${query?.size ? `?${query}` : ""}`;
}

export function datasetComparisonHash(entityId: string, query?: URLSearchParams): string {
  return `#/dataset-comparisons/${encodeURIComponent(entityId)}${query?.size ? `?${query}` : ""}`;
}

export function selectionHref(datasetId: string, ids: string[], hash: string): string {
  const [owner] = datasetIds([datasetId]);
  if (!owner) throw new TypeError("Invalid dataset identifier");
  const selected = datasetIds(ids);
  if (!selected.includes(owner)) selected.unshift(owner);
  const params = new URLSearchParams();
  if (owner !== "eldenring" || selected[0] !== owner) params.set("dataset", owner);
  if (selected.length > 1) params.set("datasets", selected.join(","));
  if (isEn()) params.set("lang", "en");
  return `${window.location.pathname}${params.size ? `?${params}` : ""}${hash}`;
}

export function datasetHref(datasetId: string, hash: string): string {
  const params = new URLSearchParams(window.location.search);
  // A shared URL can name its owner separately from the other selected libraries.
  const ids = params.has("datasets") ? selectedDatasets(params, []) : [];
  const [target] = datasetIds([datasetId]);
  return selectionHref(datasetId, target && ids.includes(target) ? ids : [], hash);
}

export function resolveRoute(hash: string): RouteResolution {
  if (!hash || hash === "#" || hash === "#/") {
    return { route: { kind: "home", query: new URLSearchParams() }, redirectTo: DEFAULT_ROUTE };
  }

  const { path, query } = splitHash(hash);
  const legacyMatch = /^\/entity\/(.+)$/.exec(path);
  if (legacyMatch) {
    const entityId = decodeSegment(legacyMatch[1] ?? "");
    if (entityId) {
      const suffix = query.size ? `?${query.toString()}` : "";
      return {
        route: { kind: "entry", entityId, query },
        redirectTo: `${entryHash(entityId)}${suffix}`,
      };
    }
  }

  if (path === "/home") return { route: { kind: "home", query } };
  if (path === "/topic/remembrances") return { route: { kind: "topic", topic: "remembrances", query } };
  if (path === "/topic/quest-choices") return { route: { kind: "topic", topic: "quest-choices", query } };
  if (path === "/topic/collections") return { route: { kind: "topic", topic: "collections", query } };
  if (path === "/map") return { route: { kind: "map", query } };
  if (path === "/search") return { route: { kind: "search", query } };
  if (path === "/integrations") return { route: { kind: "integrations", query } };
  if (path === "/feedback") return { route: { kind: "feedback", query } };
  if (path === "/saved") return { route: { kind: "saved", query } };
  if (path === "/compare") return { route: { kind: "compare", query } };
  const comparison = /^\/dataset-comparisons\/([^/]+)$/.exec(path);
  if (comparison) {
    const entityId = decodeSegment(comparison[1] ?? "");
    if (entityId) return { route: { kind: "dataset-comparisons", entityId, query } };
  }
  if (path === "/settings") {
    const settingsQuery = new URLSearchParams(query);
    settingsQuery.set("settings", "1");
    return {
      route: { kind: "integrations", query: settingsQuery },
      redirectTo: `#/integrations?${settingsQuery.toString()}`,
    };
  }

  const entryMatch = /^\/entry\/(.+)$/.exec(path);
  if (entryMatch) {
    const entityId = decodeSegment(entryMatch[1] ?? "");
    if (entityId) return { route: { kind: "entry", entityId, query } };
  }

  return { route: { kind: "not-found", path, query } };
}

export function applyRouteRedirect(
  resolution: RouteResolution,
  location: Pick<Location, "pathname" | "search">,
  history: Pick<History, "replaceState">,
): void {
  if (!resolution.redirectTo) return;
  history.replaceState(null, "", `${location.pathname}${location.search}${resolution.redirectTo}`);
}

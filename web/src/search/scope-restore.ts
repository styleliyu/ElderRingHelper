import type { DatasetChoice } from "../api/types";
import { changeSearchScope } from "../atlas-navigation";
import { datasetRelease, datasetShortName, isGuideDataset, isNameOnlyCatalog } from "../dataset-selection";
import { guideQuery } from "../datasets";
import { resolveRoute } from "../router";
import { selectedRegions } from "./multi-state";
import { numericCondition } from "./numeric-editor";
import { CATALOG_FILTER_KEYS, parseSearchState } from "./state";
import {
  activeSuspension, restoreFilters, sameLibraries, scopeQuery, suspendFilters, suspensionNotice, type SuspendedFilters,
} from "./suspended-filters";

interface Selection { owner: string; ids: string[] }
interface SearchSwitch { hash: string; defaultDiff: boolean; atlasSuspended?: SuspendedFilters }
interface HistoryFields { atlasSuspended?: unknown; atlasDefaultDiff?: unknown }

const search = (params: URLSearchParams) => params.size ? "#/search?" + params : "#/search";

function versions(ids: string[], choices: DatasetChoice[]): string[] | undefined {
  const result: string[] = [];
  for (const id of ids) {
    const matches = choices.filter(choice => choice.id === id);
    const book = matches[0];
    if (matches.length !== 1 || !book?.available || (book.release && book.release.dataset !== id)) return;
    result.push(JSON.stringify([
      id, book.release?.game, datasetRelease(book), book.version, book.scope, isNameOnlyCatalog(book),
      book.catalog_summary?.total, book.catalog_summary?.illustrated,
    ]));
  }
  return result;
}

function sourceAvailable(saved: SuspendedFilters, choices: DatasetChoice[]): boolean {
  const current = versions(saved.libraries, choices);
  if (!current || current.some((value, i) => value !== saved.versions[i])) return false;
  if (saved.libraries.length !== 1) return true;
  const book = choices.find(choice => choice.id === saved.sourceOwner);
  return !!book && compatible(new URLSearchParams(saved.source), book).toString() === saved.source;
}

// Only the unfiltered registry summary describes a library's coverage. Zero
// results for a particular search cannot establish that a filter is unsupported.
function compatible(query: URLSearchParams, book: DatasetChoice): URLSearchParams {
  if (isNameOnlyCatalog(book)) return guideQuery(query, book);
  const guide = isGuideDataset(book);
  const params = new URLSearchParams(guide ? guideQuery(query, book) : query);
  const summary = book.catalog_summary;
  const scope = book.capabilities?.content_scope;
  const state = parseSearchState(params);
  if (!(scope?.supported ?? book.id === "eldenring") || scope?.supported_scopes?.includes(state.contentScope) === false) {
    params.delete("scope");
  }
  if (state.visual && !book.capabilities?.visual_search) params.delete("mode");
  if (book.id === "eldenring" || summary?.mod_diff_applicable === false) params.delete("mod_diff");
  if ((summary?.illustrated ?? book.mod_collection?.illustrated) === 0) params.delete("illustrated");
  if (!guide) params.delete("guide_roles");
  if (!summary) return params;

  const numeric = state.catalogFilters?.numeric_conditions;
  const types = state.entityTypes.length ? state.entityTypes
    : params.has("weapon_types") || params.has("effects") ? ["weapon"] : [];
  if (numeric?.length && summary.numeric_fields && !Object.entries(summary.numeric_fields).some(([type, fields]) =>
    (!types.length || types.includes(type)) && numeric.every(row => fields.includes(row.field))
  )) params.delete("numeric");

  if (!summary.facets) return params;
  for (const key of CATALOG_FILTER_KEYS) {
    const selected = params.getAll(key);
    if (!selected.length) continue;
    const options = summary.facets[key] ?? [];
    const supported = key === "regions"
      ? selectedRegions(selected, { ...summary, items: [], offset: 0, limit: 1 })
      : selected.filter(value => options.some(row => row.count > 0 && (
        row.value === value || (key === "subcategories" && row.value.startsWith(value + "."))
      )));
    if (selected.length === supported.length) continue;
    params.delete(key);
    if (key === "effects" && params.get("effect_match") === "all") {
      params.delete("effect_match");
      continue;
    }
    for (const value of supported) params.append(key, value);
  }
  return params;
}

function draftChanged(host: ParentNode | undefined, query: URLSearchParams): boolean {
  const field = host?.querySelector<HTMLInputElement>(".search-bar [name=query]");
  if (!field) return false;
  if (field.value.trim() !== (query.get("q") ?? "").trim()) return true;
  // The first switch can happen before a manual number's debounce has elapsed.
  // Compare drafts only. They are never used to construct the next address.
  const rows = field.form?.querySelectorAll<HTMLElement>(".numeric-row:not([data-player-stat])");
  if (!rows?.length) return false;
  const submitted = parseSearchState(query).catalogFilters?.numeric_conditions ?? [];
  return rows.length !== submitted.length || [...rows].some((row, i) => {
    const draft = numericCondition(row);
    const saved = submitted[i];
    return !draft || !saved || draft.field !== saved.field || draft.operator !== saved.operator
      || draft.value !== saved.value || draft.upper !== saved.upper;
  });
}

export function switchSearchScope(
  query: URLSearchParams, from: Selection, next: string[], choices: DatasetChoice[], state: HistoryFields | null,
  host?: ParentNode,
): SearchSwitch {
  const target = choices.find(choice => choice.id === next[0]);
  const dirty = draftChanged(host, query);
  const origin = versions(from.ids, choices);
  const previous = !dirty && origin && activeSuspension(state?.atlasSuspended, from.owner, search(query), from.ids);
  const held = previous && sourceAvailable(previous, choices) ? previous : undefined;
  if (held && sameLibraries(held.libraries, next)) {
    const original = restoreFilters(query, next, held);
    if (original !== query) {
      const restored = scopeQuery(original, next, true);
      return { hash: search(restored), defaultDiff: held.defaultDiff };
    }
  }

  const wasDefault = state?.atlasDefaultDiff === true;
  const reordered = !dirty && !!origin && next.length > 1 && sameLibraries(from.ids, next);
  const projected = reordered
    ? { hash: search(scopeQuery(query, next, true)), defaultDiff: false }
    : changeSearchScope(scopeQuery(query, from.ids), next, target, wasDefault);
  if (!target) return projected;
  const route = resolveRoute(projected.hash).route;
  if (route.kind !== "search") return projected;
  const limited = next.length === 1 ? compatible(route.query, target) : route.query;
  const hash = search(scopeQuery(limited, next, reordered));
  const result: SearchSwitch = { hash, defaultDiff: projected.defaultDiff && limited.has("mod_diff") };
  if (dirty || !versions(next, choices)) return result;

  // Carry the original scope across intermediate selections, even when the
  // source is one of several books now selected. Only an exact return resumes it.
  const sourceVersions = held?.versions ?? origin;
  if (sourceVersions) {
    const record = suspendFilters(
      held ? new URLSearchParams(held.source) : query, held?.libraries ?? from.ids, next[0]!, hash,
      { sourceOwner: held?.sourceOwner ?? from.owner, current: next, versions: sourceVersions,
        defaultDiff: held?.defaultDiff ?? wasDefault },
    );
    if (record) result.atlasSuspended = record;
  }
  return result;
}

export function mountScopeNotice(
  host: HTMLElement, owner: string, ids: string[], choices: DatasetChoice[], history: History, location: Location,
  restore: (ids: string[]) => void,
): void {
  const active = () => activeSuspension(history.state?.atlasSuspended, owner, location.hash, ids);
  const saved = active();
  const primary = host.querySelector<HTMLElement>(".search-primary");
  const form = primary?.closest("form");
  if (!saved || !primary || !form || primary.querySelector(".scope-paused")
      || !versions(ids, choices) || !sourceAvailable(saved, choices)) return;
  const source = saved.libraries.length === 1 && choices.find(choice => choice.id === saved.sourceOwner);
  const editing = new AbortController();
  const current = (): boolean => {
    const record = active();
    return !!record && record.sourceOwner === saved.sourceOwner && record.source === saved.source
      && record.limited === saved.limited && sameLibraries(record.libraries, saved.libraries);
  };
  const forget = (): void => {
    editing.abort();
    notice.remove();
    if (!current()) return;
    const next = { ...history.state };
    delete next.atlasSuspended;
    history.replaceState(next, "", location.href);
  };
  const submitted = new URLSearchParams(saved.limited);
  const notice: HTMLElement = suspensionNotice(saved, libraries => {
    if (!notice.isConnected || !current()) return;
    if (draftChanged(host, submitted)) forget();
    else restore(libraries);
  }, forget, source ? datasetShortName(source) : undefined);
  if (draftChanged(host, submitted)) return forget();
  primary.append(notice);
  // A pending draft or debounced number can precede any change to the hash.
  for (const event of ["input", "change", "reset", "clearfilters"]) {
    form.addEventListener(event, ({ target }) => {
      if (target !== form && (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)
          || !target.name || target.type === "file" || target.closest("dialog"))) return;
      if (notice.isConnected) forget();
    }, { capture: true, signal: editing.signal });
  }
}

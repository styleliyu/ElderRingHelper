import { button, element } from "../dom";
import { datasetIds } from "../dataset-selection";
import { STAT_FILTER_LABELS_ZH, t } from "../i18n";
import { resolveRoute } from "../router";
import { GROUP_SIZE, readMultiView } from "./multi-state";
import { CATALOG_FILTER_KEYS, parseSearchState, serializeSearchState } from "./state";

export interface SuspendedFilters {
  sourceOwner: string;
  libraries: string[];
  versions: string[];
  source: string;
  defaultDiff: boolean;
  owner: string;
  current: string[];
  limited: string;
  removed: string;
}

function validIds(ids: unknown): ids is string[] {
  if (!Array.isArray(ids) || !ids.length) return false;
  const normalized = datasetIds(ids);
  return normalized.length === ids.length && normalized.every((id, i) => id === ids[i]);
}

export function sameLibraries(left: string[], right: string[]): boolean {
  return left.length === right.length && left.every(id => right.includes(id));
}

// Read only the submitted route. The live form and the effective request can
// also contain private player rows that must never travel between libraries.
export function scopeQuery(query: URLSearchParams, ids: string[], positions = false): URLSearchParams {
  const multi = ids.length > 1 ? readMultiView(query, ids) : undefined;
  const state = multi?.state ?? parseSearchState(query);
  delete state.cursor;
  if (!positions || query.getAll("offset").length !== 1 || !/^[1-9]\d{0,6}$/.test(query.get("offset") ?? "")
      || state.offset !== Number(query.get("offset"))) delete state.offset;
  const rows = state.catalogFilters?.numeric_conditions;
  if (rows && state.catalogFilters) {
    state.catalogFilters.numeric_conditions = rows.filter(row =>
      Object.hasOwn(STAT_FILTER_LABELS_ZH, row.field)
      && Object.keys(row).every(key => ["field", "operator", "value", "upper"].includes(key))
      && (row.operator === "between" ? row.upper! >= row.value : row.upper === undefined));
  }
  const params = serializeSearchState(state);
  if (multi) {
    if (multi.per !== GROUP_SIZE) params.set("per", String(multi.per));
    if (positions && multi.show && query.getAll("show").length === 1) params.set("show", multi.show);
    // Catalogue pages are offsets. Text pages can require a retained cursor
    // chain whose validity cannot be established by a switch.
    const knownSize = !query.has("per") || (query.getAll("per").length === 1 && query.get("per") === String(multi.per));
    if (positions && knownSize && (!state.query || state.nameOnly)) {
      for (const [id, page] of multi.pages) {
        if (query.getAll("page." + id).length === 1) params.set("page." + id, String(page));
      }
    }
  }
  return params;
}

function difference(source: URLSearchParams, limited: URLSearchParams): string {
  const removed = new URLSearchParams();
  for (const key of new Set(source.keys())) {
    const values = source.getAll(key);
    const current = limited.getAll(key);
    if (values.length === current.length && values.every((value, i) => value === current[i])) continue;
    for (const value of values) removed.append(key, value);
  }
  return removed.toString();
}

interface Transition {
  sourceOwner: string;
  current: string[];
  versions: string[];
  defaultDiff: boolean;
}

export function suspendFilters(
  original: URLSearchParams, libraries: string[], owner: string, limitedHash: string,
  transition?: Transition,
): SuspendedFilters | undefined {
  if (!validIds(libraries) || (!transition && libraries.length > 1 && !libraries.includes(owner))) return;
  const { sourceOwner, current, versions, defaultDiff } = transition ?? {
    sourceOwner: libraries[0]!, current: [owner], versions: libraries.map(() => ""), defaultDiff: false,
  };
  if (!validIds(current) || !current.includes(owner) || !libraries.includes(sourceOwner)
      || sameLibraries(libraries, current) || versions.length !== libraries.length) return;
  const { route } = resolveRoute(limitedHash);
  if (route.kind !== "search") return;
  const source = scopeQuery(original, libraries, true);
  const limited = scopeQuery(route.query, current);
  if (source.get("q") !== limited.get("q")) return;
  const removed = difference(source, limited);
  // Returning to a Mod catalogue reapplies its automatic default by itself.
  if (!removed || (defaultDiff && removed === "mod_diff=changed")) return;
  return {
    sourceOwner, libraries: [...libraries], versions: [...versions], source: source.toString(), defaultDiff,
    owner, current: [...current], limited: limited.toString(), removed,
  };
}

export function activeSuspension(
  value: unknown, owner: string, hash: string, ids: string[] = [owner],
): SuspendedFilters | undefined {
  if (!value || typeof value !== "object") return;
  const record = value as Partial<SuspendedFilters>;
  if (record.owner !== owner || !validIds(ids) || !validIds(record.current) || !sameLibraries(record.current, ids)
      || !validIds(record.libraries) || typeof record.sourceOwner !== "string"
      || typeof record.source !== "string" || typeof record.defaultDiff !== "boolean"
      || !Array.isArray(record.versions) || record.versions.some(version => typeof version !== "string")) return;
  const verified = suspendFilters(new URLSearchParams(record.source), record.libraries, owner, hash, {
    sourceOwner: record.sourceOwner, current: ids, versions: record.versions, defaultDiff: record.defaultDiff,
  });
  if (verified && verified.source === record.source && verified.limited === record.limited
      && verified.removed === record.removed) return verified;
}

export function restoreFilters(query: URLSearchParams, next: string[], state?: SuspendedFilters): URLSearchParams {
  if (!state || !validIds(next)) return query;
  const saved = activeSuspension(state, state.owner, "#/search?" + query, state.current);
  if (!saved || !sameLibraries(saved.libraries, next)) return query;
  const source = new URLSearchParams(saved.source);
  const restored = new URLSearchParams();
  // Keep the order of unaffected fields in links, replacing a repeated filter as a unit.
  for (const key of new Set([...query.keys(), ...source.keys()])) {
    for (const value of source.getAll(key)) restored.append(key, value);
  }
  return restored;
}

export function suspensionNotice(
  state: SuspendedFilters, restore: (ids: string[]) => void, forget: () => void, sourceName?: string,
): HTMLElement {
  const notice = element("div", "scope-paused");
  const keys = new URLSearchParams(state.removed);
  const names = [
    keys.has("scope") && t("本体／DLC", "Base/DLC"),
    keys.has("mod_diff") && t("模组改动", "Mod changes"),
    keys.has("mode") && t("检索模式", "Search mode"),
    ["stat_field", "stat_min", "stat_max", "numeric", "context"].some(key => keys.has(key))
      && t("数值条件", "Stat filters"),
    [...CATALOG_FILTER_KEYS, "illustrated", "effect_match", "category", "type", "sort"].some(key => keys.has(key))
      && t("目录筛选", "Catalog filters"),
    ["theme", "subtype", "relation", "region", "location", "acquisition_type", "ignore", "auto", "all"]
      .some(key => keys.has(key)) && t("检索条件", "Search filters"),
    [...keys.keys()].some(key => ["offset", "show", "per"].includes(key) || key.startsWith("page."))
      && t("浏览位置", "Page position"),
  ].filter(Boolean).join(t("、", ", "));
  const text = element("span");
  text.setAttribute("role", "status");
  text.textContent = t("已暂存" + names + "，切回可恢复。", "Paused " + names + ". Return to restore.");
  const resume = button(sourceName ? t("切回" + sourceName, "Back to " + sourceName)
    : state.libraries.length === 1 ? t("切回原库", "Back to library") : t("切回原组合", "Return to selection"));
  const clear = button(t("不再恢复", "Discard"));
  resume.onclick = () => restore([...state.libraries]);
  clear.onclick = () => {
    const input = notice.closest("form")?.querySelector<HTMLInputElement>('[name="query"]');
    forget();
    notice.remove();
    input?.focus({ preventScroll: true });
  };
  notice.append(text, resume, clear);
  return notice;
}

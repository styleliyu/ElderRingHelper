import { datasetIds } from "../dataset-selection";
import { t } from "../i18n";
import { resolveRoute } from "../router";
import { parseSearchState, serializeSearchState } from "./state";

const pausable = new Set(["scope", "mod_diff", "mode", "stat_field", "stat_min", "stat_max", "context", "numeric"]);

interface SuspendedFilters {
  owner: string;
  libraries: string[];
  limited: string;
  removed: string;
}

function canonical(query: URLSearchParams): URLSearchParams {
  const normalized = serializeSearchState(parseSearchState(query));
  normalized.delete("cursor");
  normalized.delete("offset");
  return normalized;
}

function asSearch(hash: string): URLSearchParams | undefined {
  const { route } = resolveRoute(hash);
  return route.kind === "search" ? canonical(route.query) : undefined;
}

// This record belongs only to the history entry for a temporary single-library search.
export function suspendFilters(
  original: URLSearchParams, libraries: string[], owner: string, limitedHash: string,
): SuspendedFilters | undefined {
  if (libraries.length < 2 || !libraries.includes(owner)) return;
  const limited = asSearch(limitedHash);
  if (!limited) return;
  const removed = new URLSearchParams();
  for (const [key, value] of canonical(original)) {
    if (pausable.has(key) && !limited.has(key)) removed.append(key, value);
  }
  if (!removed.size) return;
  return { owner, libraries: [...libraries], limited: limited.toString(), removed: removed.toString() };
}

export function activeSuspension(value: unknown, owner: string, hash: string): SuspendedFilters | undefined {
  if (!value || typeof value !== "object") return;
  const record = value as Partial<SuspendedFilters>;
  if (record.owner !== owner || !Array.isArray(record.libraries) || !record.libraries.includes(owner)
    || record.libraries.length < 2 || record.libraries.length > 12 || typeof record.removed !== "string"
    || typeof record.limited !== "string" || asSearch(hash)?.toString() !== record.limited) return;
  const ids = datasetIds(record.libraries);
  if (ids.length !== record.libraries.length || ids.some((id, i) => id !== record.libraries![i])) return;
  const params = new URLSearchParams(record.removed);
  if (!params.size || [...params.keys()].some(k => !pausable.has(k))) return;
  return { owner, libraries: ids, limited: record.limited, removed: params.toString() };
}

export function restoreFilters(query: URLSearchParams, next: string[], state?: SuspendedFilters): URLSearchParams {
  if (!state || next.length !== state.libraries.length || !state.libraries.every(id => next.includes(id))
    || canonical(query).toString() !== state.limited) return query;
  const restored = new URLSearchParams(query);
  const values = new URLSearchParams(state.removed);
  for (const [key, value] of values) {
    if (pausable.has(key) && !query.has(key)) restored.append(key, value);
  }
  return restored;
}

export function suspensionNotice(
  state: SuspendedFilters, restore: (ids: string[]) => void, forget: () => void,
): HTMLElement {
  const notice = document.createElement("div");
  notice.className = "scope-paused";
  const keys = new URLSearchParams(state.removed);
  const names = [
    keys.has("scope") && t("本体／DLC", "Base/DLC"),
    keys.has("mod_diff") && t("模组改动", "Mod changes"),
    keys.has("mode") && t("外观检索", "Appearance"),
    ["stat_field", "stat_min", "stat_max", "numeric", "context"].some(key => keys.has(key))
      && t("数值条件", "Stat filters"),
  ].filter(Boolean).join(t("、", ", "));
  const text = document.createElement("span");
  text.setAttribute("role", "status");
  text.textContent = t("当前库不支持" + names + "，切回原组合可恢复。", "Paused in this library — " + names + ". Return to restore.");
  const resume = document.createElement("button");
  const clear = document.createElement("button");
  resume.type = clear.type = "button";
  resume.className = clear.className = "button button--quiet";
  resume.textContent = t("切回原组合", "Return to selection");
  clear.textContent = t("不再恢复", "Discard");
  resume.onclick = () => restore(state.libraries);
  clear.onclick = () => {
    const input = notice.closest("form")?.querySelector<HTMLInputElement>('[name="query"]');
    forget();
    notice.remove();
    input?.focus({ preventScroll: true });
  };
  notice.append(text, resume, clear);
  return notice;
}

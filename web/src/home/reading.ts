import type { EntryDetailResponse } from "../api/types";
import { parseDetailState, serializeDetailState } from "../entry-detail/state";
import { entryHash } from "../router";

export interface Visit {
  owner: string;
  build: string;
  id: string;
  config: string;
}

const KEY = "atlas.recent";
const LIMIT = 24;
function write(entries: Visit[]) {
  try {
    if (entries.length) localStorage.setItem(KEY, JSON.stringify(entries.slice(0, LIMIT)));
    else localStorage.removeItem(KEY);
  } catch { /* Storage is optional in private browsing. */ }
}

export function recentVisits(): Visit[] {
  try {
    const list: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    if (!Array.isArray(list)) return [];
    return list.slice(0, LIMIT).filter(row => row && typeof row === "object"
      && [row.owner, row.build, row.id, row.config].every(value => typeof value === "string" && value.length <= 300)
      && !!row.owner && !!row.id && !!row.build);
  } catch { return []; }
}

export function forgetVisits(owners: string[]) {
  write(recentVisits().filter(item => !owners.includes(item.owner)));
}

export function recordVisit(owner: string, detail: EntryDetailResponse, query: URLSearchParams) {
  const id = detail.entry?.entity_id;
  const build = detail.build_id;
  if (detail.status !== "found" || !owner || !id || !build) return;
  const config = serializeDetailState(parseDetailState(query)).toString();
  const tail = recentVisits().filter(item => item.owner !== owner || (item.build === build && item.id !== id));
  write([{ owner, build, id, config }, ...tail]);
}

export function readingLink(visit: Visit) {
  const config = serializeDetailState(parseDetailState(new URLSearchParams(visit.config)));
  return entryHash(visit.id) + (config.size ? "?" + config : "");
}

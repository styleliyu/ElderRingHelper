import type { ApiClient } from "../api/client";
import type {
  DiagnosticsResponse, EntryDetailResponse, EvidenceItem, ModItemFact, ModItemPreview, PlayerSearchResponse,
} from "../api/types";
import { evidenceOwner } from "../entry-detail/evidence-order";
import { isEn, localizedName } from "../i18n";

export interface LocalHit {
  id: string;
  name: string;
  excerpt: string;
}

function factText(fact?: ModItemFact): string {
  if (!fact) return "";
  const pair = isEn() ? [fact.label_en, fact.value_en] : [fact.label_zh, fact.value_zh];
  return pair.every(part => part?.trim()) ? pair.join(" · ") : "";
}

function guideText(item?: ModItemPreview): string {
  if (!item) return "";
  return factText(item.matched_fact) || localizedName(item.summary_zh, item.summary_en, "", "")
    || factText(item.facts?.[0]);
}

function strongHits(data: PlayerSearchResponse): LocalHit[] {
  if (data.status === "no_results" || !data.total) return [];
  const rows = data.groups.flatMap(group => group.results);
  const order = data.ordered_result_ids;
  const byId = new Map(rows.map(row => [row.entity_id, row]));
  const ranked = order?.length === rows.length && new Set(order).size === rows.length && order.every(id => byId.has(id))
    ? order.map(id => byId.get(id)!) : rows;
  const hits = new Map<string, LocalHit>();
  for (const row of ranked) {
    const id = row.article_entity_id || row.entity_id;
    const name = localizedName(row.article_name || row.display_name, row.name_en, "", "");
    if (!name || typeof id !== "string" || !id.trim() || id.trim() !== id || hits.has(id)) continue;
    hits.set(id, { id, name, excerpt: guideText(row.mod_item) });
    if (hits.size === 2) break;
  }
  return [...hits.values()];
}

function detailText(detail: EntryDetailResponse, id: string, build: string): string {
  if (detail.status !== "found" || !build || detail.build_id !== build || detail.entry?.entity_id !== id) return "";
  const text = guideText(detail.mod_item);
  if (text) return text;
  // The item name and description can be separate rows with the same evidence kind.
  const titles = new Set([detail.entry.name_zh, detail.entry.name_en, ...(detail.entry.aliases ?? [])]
    .map(title => title?.trim().toLowerCase()));
  const prose = (value: unknown) => typeof value === "string" && !titles.has(value.trim().toLowerCase())
    ? value.trim() : "";
  const available = detail.sections.filter(section => section.availability === "available");
  const items = available.find(section => section.kind === "evidence")?.data?.items;
  const owned: EvidenceItem[] = Array.isArray(items)
    ? items.filter(item => item && evidenceOwner(item) === id && prose(item.text))
    : [];
  const local = owned.filter(item => item.language === (isEn() ? "en" : "zh"));
  const description = available.find(section => section.kind === "overview")?.data?.description;
  return local.find(item => ["物品说明", "人物说明"].includes(item.evidence_kind ?? ""))?.text?.trim()
    || (isEn() && local[0]?.text?.trim())
    || prose(description) || prose(detail.entry.description) || local[0]?.text?.trim() || "";
}

// Give each request its own deadline so a slow detail cannot hide the other hits.
async function bounded<T>(signal: AbortSignal, ms: number, fetch: (child: AbortSignal) => Promise<T>): Promise<T> {
  signal.throwIfAborted();
  const request = new AbortController();
  const cancel = () => request.abort();
  signal.addEventListener("abort", cancel, { once: true });
  const timer = window.setTimeout(cancel, ms);
  try {
    const cancelled = new Promise<never>((_, reject) => {
      request.signal.addEventListener("abort", () => reject(request.signal.reason), { once: true });
    });
    return await Promise.race([fetch(request.signal), cancelled]);
  } finally {
    window.clearTimeout(timer);
    signal.removeEventListener("abort", cancel);
  }
}

export async function localHits(
  api: ApiClient, query: string, signal: AbortSignal,
): Promise<{ hits: LocalHit[]; build: string }> {
  const endpoint = new URL(api.healthUrl, document.baseURI);
  if (endpoint.origin !== location.origin || endpoint.username || endpoint.password || endpoint.search || endpoint.hash) {
    throw new Error("Local catalog requires a same-origin API");
  }
  const data = await bounded(signal, 7500, child => api.search({
    query, limit: 6, limit_per_group: 3, include_facets: false, retain_results: false,
  }, child));
  return { hits: strongHits(data), build: data.build_id };
}

/** Search and detail indexes have independent build IDs, paired by this library's diagnostics. */
export async function localDetailBuild(
  api: ApiClient, searchBuild: string, signal: AbortSignal, known?: DiagnosticsResponse,
): Promise<string> {
  if (!searchBuild?.trim()) return "";
  try {
    const state = known ?? await bounded(signal, 3000, child => api.diagnostics(child));
    const detail = state.detail;
    if (state.status !== "ready" || state.build_id !== searchBuild || state.capabilities?.detail === false
      || detail?.status !== "ready" || typeof detail.build_id !== "string" || !detail.build_id.trim()) return "";
    return detail.build_id;
  } catch {
    return "";
  }
}

export async function localExcerpt(api: ApiClient, id: string, build: string, signal: AbortSignal): Promise<string> {
  try {
    const detail = await bounded(signal, 3000, child => api.entryDetail<EntryDetailResponse>(id, undefined, child));
    return detailText(detail, id, build);
  } catch {
    return "";
  }
}

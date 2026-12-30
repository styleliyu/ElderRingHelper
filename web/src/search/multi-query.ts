import { ApiClientError, type ApiClient } from "../api/client";
import type { DatasetChoice, PlayerSearchResponse } from "../api/types";
import { t } from "../i18n";
import { toCatalogRequest, type CatalogResponse } from "./catalog";
import { DatasetRequestQueue } from "./multi-queue";
import { GROUP_SIZE, type GroupSize } from "./multi-state";
import { searchHash, toSearchRequest, type SearchState } from "./state";
import { matchesVisualResponse, type VisualResponse } from "./visual";

export type GroupPage =
  | { kind: "catalog"; data: CatalogResponse }
  | { kind: "search"; data: PlayerSearchResponse; facets?: CatalogResponse["facets"] }
  | { kind: "visual"; data: VisualResponse };

interface CachedPage { page: GroupPage; expires: number; bytes: number }

class MultiCache {
  private entries = new Map<string, CachedPage>();
  private pending = new Map<string, symbol>();
  private bytes = 0;

  // A slow, earlier lookup must not overwrite a completed refresh from another view.
  startRead(key: string) {
    const token = Symbol();
    this.pending.set(key, token);
    return () => this.pending.get(key) === token && this.pending.delete(key);
  }

  private remove(key: string): void {
    const row = this.entries.get(key);
    if (row) this.bytes -= row.bytes;
    this.entries.delete(key);
  }

  get(key: string): GroupPage | undefined {
    const row = this.entries.get(key);
    if (!row) return;
    if (row.expires <= Date.now()) {
      this.remove(key);
      return;
    }
    this.entries.delete(key);
    this.entries.set(key, row);
    return row.page;
  }

  set(key: string, page: GroupPage): void {
    const now = Date.now();
    for (const [id, row] of this.entries) if (row.expires <= now) this.remove(id);
    this.remove(key);
    const bytes = new TextEncoder().encode(key + JSON.stringify(page)).byteLength;
    if (bytes > 5 * 1024 * 1024) return;
    this.entries.set(key, { page, bytes, expires: now + 120_000 });
    this.bytes += bytes;
    while (this.entries.size > 72 || this.bytes > 5 * 1024 * 1024) {
      this.remove(this.entries.keys().next().value!);
    }
  }

  clearSequence(prefix: string): void {
    for (const key of this.entries.keys()) if (key.startsWith(prefix)) this.remove(key);
  }
}

// Keep cursor chains in this app only. A shared URL carries page numbers.
const sessions = new WeakMap<ApiClient, MultiCache>();

export class PageUnavailable extends Error {}
export class ScopeUnavailable extends Error {}

function checkScope(data: CatalogResponse | PlayerSearchResponse, state: SearchState): void {
  if (data.scope_adjusted || (data.effective_scope && data.effective_scope !== state.contentScope)) {
    throw new ScopeUnavailable();
  }
}

function validateCounts(data: CatalogResponse | PlayerSearchResponse): void {
  const count = (value: number) => Number.isSafeInteger(value) && value >= 0;
  const facets = Object.values(data.facets ?? {});
  if (!count(data.total) || facets.some(rows => !Array.isArray(rows)
      || rows.some(row => !count(row?.count) || typeof row?.value !== "string"))) {
    throw new ApiClientError(t("无法读取资料库统计", "Invalid dataset counts"), "invalid-response");
  }
  if ("items" in data && (!data.facets || !Array.isArray(data.items)
      || !count(data.offset) || !count(data.limit) || data.limit === 0
      || !Object.values(data.category_counts ?? {}).every(count)
      || !Object.values(data.type_counts ?? {}).every(count)
      || !Object.values(data.numeric_fields ?? {}).every(Array.isArray))) {
    throw new ApiClientError(t("无法读取目录", "Invalid catalog"), "invalid-response");
  }
}

export function isInventory(state: SearchState): boolean {
  return !state.query && !state.entityTypes.length && state.contentScope === "all" && !state.catalogFilters;
}

export function libraryKey(choice: DatasetChoice) {
  const summary = choice.catalog_summary;
  return JSON.stringify([choice.id, choice.release, choice.version, choice.scope, summary?.total, summary?.illustrated]);
}

export class DatasetQueries {
  private readonly cache: MultiCache;
  private readonly selection: AbortSignal;
  private readonly prefix: string;
  private readonly published?: CatalogResponse;

  constructor(
    private readonly api: ApiClient, private readonly choice: DatasetChoice,
    private readonly queue = new DatasetRequestQueue(),
  ) {
    this.selection = api.selectionSignal;
    this.cache = sessions.get(api) ?? new MultiCache();
    sessions.set(api, this.cache);
    const summary = choice.catalog_summary;
    // Payloads carry both languages. Order is an explicit part of the query, independent of UI locale.
    this.prefix = libraryKey(choice);
    if (summary) {
      const catalog = { ...summary, offset: 0, limit: 1, items: [] };
      try {
        validateCounts(catalog);
        this.published = catalog;
      } catch { /* Request this dataset's own metadata when its registry summary is incomplete. */ }
    }
  }

  get inventory(): CatalogResponse | undefined {
    const hit = this.cache.get(this.prefix + ":inventory");
    return hit?.kind === "catalog" ? hit.data : this.published;
  }

  private rememberInventory(data: CatalogResponse): CatalogResponse {
    const summary = { ...data, offset: 0, limit: 1, items: [] };
    this.cache.set(this.prefix + ":inventory", { kind: "catalog", data: summary });
    return summary;
  }

  private check(api: ApiClient, signal: AbortSignal, data: object): void {
    this.selection?.throwIfAborted();
    if (signal.aborted || api.datasetId !== this.choice.id) throw new DOMException("Cancelled", "AbortError");
    if ("dataset_id" in data && data.dataset_id !== this.choice.id) {
      throw new ApiClientError(t("资料库不匹配", "Dataset mismatch"), "invalid-response");
    }
  }

  private checkVisual(): void {
    if (!this.choice.available || !this.choice.capabilities?.visual_search || libraryKey(this.choice) !== this.prefix) {
      throw new ApiClientError(t("当前库未启用外观检索", "Appearance search is unavailable here"), "invalid-response");
    }
  }

  private run<T>(signal: AbortSignal, request: (active: AbortSignal) => Promise<T>, background = false): Promise<T> {
    return this.queue.run(this.choice.id, signal, request, background, this.selection);
  }

  async loadInventory(signal: AbortSignal, options: { refresh?: boolean; background?: boolean } = {}): Promise<CatalogResponse> {
    signal.throwIfAborted();
    this.selection?.throwIfAborted();
    const cached = this.inventory;
    if (cached && (this.published || !options.refresh)) return cached;
    const api = this.api.forDataset(this.choice.id);
    const data = await this.run(signal, active =>
      api.catalog<CatalogResponse>({ query: "", scope: "all", types: [], offset: 0, limit: 1 }, active), options.background);
    this.check(api, signal, data);
    validateCounts(data);
    return this.rememberInventory(data);
  }

  async request(
    state: SearchState, page: number, signal: AbortSignal, refresh = false, per: GroupSize = GROUP_SIZE,
  ): Promise<GroupPage> {
    signal.throwIfAborted();
    this.selection?.throwIfAborted();
    const key = this.prefix + "|" + per + "|" + searchHash(state) + "|";
    if (state.query && state.visual && !state.nameOnly) this.checkVisual();
    // A cancelled refresh must not evict a valid page just before navigation back.
    const cached = refresh ? undefined : this.cache.get(key + page);
    if (cached) return cached;
    const api = this.api.forDataset(this.choice.id);
    const body = { ...toCatalogRequest(state), strict_scope: state.contentScope !== "all", limit: per };
    let result: GroupPage;
    if (!state.query || state.nameOnly) {
      const offset = (page - 1) * per;
      // Prefetch whole pages only after a page turn, up to 36 entries per request.
      const limit = page === 1 ? per : per * Math.min(3, Math.floor(36 / per));
      const data = await this.run(signal, active =>
        api.catalog<CatalogResponse>({ ...body, offset, limit }, active));
      this.check(api, signal, data);
      validateCounts(data);
      checkScope(data, state);
      if (data.offset !== offset || (offset && offset >= data.total)) throw new PageUnavailable();
      if (refresh) this.cache.clearSequence(key);
      const slice = (start: number): GroupPage => ({
        kind: "catalog",
        data: { ...data, offset: offset + start, limit: per, items: data.items.slice(start, start + per) },
      });
      for (let start = per; start < data.items.length; start += per) {
        this.cache.set(key + (page + start / per), slice(start));
      }
      result = slice(0);
      if (isInventory(state)) this.rememberInventory(data);
    } else if (state.visual) {
      const finish = this.cache.startRead(key);
      let latest: boolean;
      try {
        const data = await this.run(signal, active =>
          api.visualSearch<VisualResponse>({ ...body, query: state.query, offset: 0, limit: 30 }, active));
        this.check(api, signal, data);
        this.checkVisual();
        if (!matchesVisualResponse(data, this.choice.id)) {
          throw new ApiClientError(t("资料库不匹配", "Dataset mismatch"), "invalid-response");
        }
        result = { kind: "visual", data };
      } finally {
        latest = finish();
      }
      if (!latest) return result;
      if (refresh) this.cache.clearSequence(key);
    } else {
      return this.search(api, key, state, page, signal, refresh, per);
    }
    this.cache.set(key + page, result);
    return result;
  }

  private async search(
    api: ApiClient, key: string, state: SearchState, page: number, signal: AbortSignal, refresh: boolean, per: GroupSize,
  ): Promise<GroupPage> {
    let previous: Extract<GroupPage, { kind: "search" }> | undefined;
    let first = page;
    while (first > 1) {
      const cached = refresh ? undefined : this.cache.get(key + (first - 1));
      if (cached?.kind === "search") { previous = cached; break; }
      first--;
      if (page - first > 32) throw new PageUnavailable();
    }
    for (let current = first; current <= page; current++) {
      const cursor = previous?.data.next_cursor;
      if (previous && !cursor) throw new PageUnavailable();
      const data = await this.run(signal, active => api.search({
        ...toSearchRequest(state, current === 1),
        strict_scope: state.contentScope !== "all", limit_per_group: per,
        cursor: cursor ?? null,
      }, active));
      this.check(api, signal, data);
      validateCounts(data);
      checkScope(data, state);
      if (previous && (data.build_id !== previous.data.build_id || data.next_cursor === cursor)) {
        throw new PageUnavailable();
      }
      const facets = data.facet_scope === "unavailable" ? {}
        : data.facet_scope === "strong_matches" && data.facets ? data.facets : previous?.facets;
      previous = { kind: "search", data, facets };
      if (refresh && current === first) this.cache.clearSequence(key);
      this.cache.set(key + current, previous);
    }
    if (!previous) throw new PageUnavailable();
    return previous;
  }
}

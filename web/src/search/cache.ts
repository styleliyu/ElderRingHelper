import type { ApiClient } from "../api/client";
import type { DiagnosticsResponse, SearchRequest, PlayerSearchResponse } from "../api/types";

type SearchApi = Pick<ApiClient, "search" | "diagnostics"> & { datasetId?: string };
interface Cached<T> { response: T; expires: number; bytes: number; firstCursor?: string | null }
interface Pending { promise: Promise<PlayerSearchResponse>; controller: AbortController; users: number }

function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === "object") return Object.fromEntries(
    Object.entries(value).filter(([, item]) => item !== undefined)
      .sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => [key, canonical(item)]),
  );
  return value;
}

function versionKey(value: DiagnosticsResponse): string | null {
  if (value.status !== "ready" || !value.profile || !value.build_id) return null;
  const detail = value.detail;
  if (!detail || !["ready", "disabled"].includes(String(detail.status))) return null;
  if (detail.status === "ready" && typeof detail.build_id !== "string") return null;
  return JSON.stringify([value.profile, value.build_id, detail.status, detail.build_id ?? null, "p10-ui-v1"]);
}

/** Page-lifetime only. No text, results or profile state enters browser storage. */
export class PageCache<T> {
  protected entries = new Map<string, Cached<T>>();
  private usedBytes = 0;

  constructor(
    protected readonly maxEntries = 20,
    private readonly ttlMs = 300_000,
    private readonly maxBytes = 5 * 1024 * 1024,
    private readonly now = () => Date.now(),
  ) {}

  protected clearPages(): void {
    this.entries.clear();
    this.usedBytes = 0;
  }

  protected remove(key: string): void {
    const entry = this.entries.get(key);
    if (!entry) return;
    this.entries.delete(key);
    this.usedBytes -= entry.bytes;
  }

  protected lookup(key: string): Cached<T> | undefined {
    const entry = this.entries.get(key);
    if (!entry) return;
    if (entry.expires <= this.now()) {
      this.remove(key);
      return;
    }
    this.entries.delete(key);
    this.entries.set(key, entry);
    return entry;
  }

  protected store(key: string, response: T, firstCursor?: string | null): void {
    this.remove(key);
    const bytes = new TextEncoder().encode(key + (firstCursor ?? "") + JSON.stringify(response)).byteLength;
    if (bytes > this.maxBytes || this.maxEntries < 1) return;
    const now = this.now();
    for (const [id, entry] of this.entries) if (entry.expires <= now) this.remove(id);
    this.entries.set(key, { response, expires: now + this.ttlMs, bytes, firstCursor });
    this.usedBytes += bytes;
    while (this.entries.size > this.maxEntries || this.usedBytes > this.maxBytes) {
      this.remove(this.entries.keys().next().value!);
    }
  }
}

export class SearchCache extends PageCache<PlayerSearchResponse> {
  private pending = new Map<string, Pending>();
  private version: string | null = null;
  private nextCheck = 0;
  private appliedCheck = 0;
  private clearedThrough = 0;

  clear(): void {
    this.clearedThrough = this.nextCheck;
    this.invalidate(null);
  }

  private invalidate(version: string | null): void {
    this.version = version;
    this.clearPages();
    for (const request of this.pending.values()) request.controller.abort();
    this.pending.clear();
  }

  saveView(key: string, response: PlayerSearchResponse, firstCursor: string | null): void {
    this.store(`view:${key}`, response, firstCursor);
  }

  clearView(key: string): void {
    this.remove(`view:${key}`);
  }

  readView(key: string, first: PlayerSearchResponse): PlayerSearchResponse | undefined {
    const view = this.lookup(`view:${key}`);
    if (!view) return;
    if (view.response.build_id !== first.build_id || view.firstCursor !== (first.next_cursor ?? null)) {
      this.clearView(key);
      return;
    }
    return view.response;
  }

  async search(
    api: SearchApi, request: SearchRequest, signal: AbortSignal, refresh = false,
    initialDiagnostics?: Promise<DiagnosticsResponse>,
  ): Promise<PlayerSearchResponse> {
    const dataset = api.datasetId ?? "eldenring";
    const check = ++this.nextCheck;
    let version: string | null = null;
    let diagnostics: DiagnosticsResponse | null = null;
    try {
      diagnostics = await (initialDiagnostics ?? api.diagnostics(signal));
      version = versionKey(diagnostics);
    } catch { /* search reports connectivity */ }
    // Concurrent checks for the same build may share work. An older check cannot reactivate a different build.
    const stale = (): boolean => signal.aborted || dataset !== (api.datasetId ?? "eldenring")
      || check <= this.clearedThrough || (check < this.appliedCheck && version !== this.version);
    if (stale()) throw new DOMException("Cancelled", "AbortError");
    this.appliedCheck = Math.max(check, this.appliedCheck);
    if (!version || version !== this.version) this.invalidate(version);
    if (!version) {
      const result = await api.search(request, signal);
      if (stale()) throw new DOMException("Cancelled", "AbortError");
      return result;
    }
    const key = JSON.stringify([dataset, version, canonical({
      ...request, query: request.query.normalize("NFKC").trim(),
      entity_types: [...new Set(request.entity_types ?? [])].sort(),
    })]);
    const hit = !refresh && this.lookup(key);
    if (hit) return hit.response;
    let pending = this.pending.get(key);
    if (!pending) {
      const controller = new AbortController();
      const promise = api.search(request, controller.signal).then((response) => {
        if (controller.signal.aborted || dataset !== (api.datasetId ?? "eldenring")) {
          throw new DOMException("Cancelled", "AbortError");
        }
        if (response.build_id === diagnostics?.build_id) this.store(key, response);
        return response;
      }).finally(() => { if (this.pending.get(key)?.promise === promise) this.pending.delete(key); });
      pending = { controller, users: 0, promise };
      this.pending.set(key, pending);
      if (this.pending.size > this.maxEntries) {
        const oldest = this.pending.keys().next().value!;
        this.pending.get(oldest)!.controller.abort();
        this.pending.delete(oldest);
      }
    }
    const shared = pending;
    shared.users++;
    return new Promise<PlayerSearchResponse>((resolve, reject) => {
      let finished = false;
      const release = (): boolean => {
        if (finished) return false;
        finished = true;
        signal.removeEventListener("abort", abort);
        if (--shared.users === 0 && this.pending.get(key) === shared) {
          shared.controller.abort();
          this.pending.delete(key);
        }
        return true;
      };
      const abort = (): void => { if (release()) reject(new DOMException("Cancelled", "AbortError")); };
      signal.addEventListener("abort", abort, { once: true });
      shared.promise.then(
        (value) => { if (release()) resolve(value); },
        (error: unknown) => { if (release()) reject(error); },
      );
    });
  }
}

export interface SearchPosition {
  hash: string;
  scrollY: number;
  focus: string | null;
  shared?: { name: string; type?: string; top: number };
}

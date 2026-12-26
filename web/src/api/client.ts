import { fixtureResponse } from "./fixtures";
import { t } from "../i18n";
import { requestErrorMessage } from "./player-messages";
import type {
  AnsweringSettingsResponse,
  AnsweringSettingsTestResponse,
  AnsweringSettingsUpdate,
  AnswerRequest,
  AnswerResponse,
  ApiErrorPayload,
  DatasetChoice,
  DatasetComparisonResponse,
  DiagnosticsResponse,
  EntrySummaryItem,
  EntrySummaryResponse,
  EntrySuggestions,
  HealthResponse,
  PlayerSearchResponse,
  SearchRequest,
  SiteFeedbackBody,
} from "./types";

export type ApiMode = "live" | "fixture";
type Fetcher = typeof fetch;

export class ApiClientError extends Error {
  constructor(
    message: string,
    readonly kind: "http" | "network" | "timeout" | "invalid-response" | "fixture",
    readonly status?: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = "ApiClientError";
  }
}

export interface ApiClientOptions {
  datasetId?: string;
  baseUrl?: string;
  mode?: ApiMode;
  fetcher?: Fetcher;
  timeoutMs?: number;
}

function normalizeBaseUrl(value: string): string {
  const trimmed = value.trim();
  if (!trimmed || trimmed === "/") return "";
  return trimmed.replace(/\/$/, "");
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly mode: ApiMode;
  private readonly fetcher: Fetcher;
  private readonly timeoutMs: number;
  private selectedDataset: string;
  private readonly pending = new Set<AbortController>();

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = normalizeBaseUrl(options.baseUrl ?? "");
    this.mode = options.mode ?? "live";
    this.fetcher = options.fetcher ?? window.fetch.bind(window);
    this.timeoutMs = options.timeoutMs ?? 10_000;
    this.selectedDataset = options.datasetId ?? "eldenring";
  }

  get datasetId(): string { return this.selectedDataset; }

  forDataset(datasetId: string): ApiClient {
    if (!/^[a-z][a-z0-9-]{0,47}$/.test(datasetId)) {
      throw new ApiClientError(t("请选择有效的资料库。", "Choose an available library."), "invalid-response");
    }
    if (datasetId === this.selectedDataset) return this;
    return new ApiClient({
      datasetId,
      baseUrl: this.baseUrl,
      mode: this.mode,
      fetcher: this.fetcher,
      timeoutMs: this.timeoutMs,
    });
  }

  setDataset(value: string): void {
    if (!/^[a-z][a-z0-9-]{0,47}$/.test(value)) throw new ApiClientError(t("请选择有效的资料库。", "Choose an available library."), "invalid-response");
    if (value === this.selectedDataset) return;
    for (const request of this.pending) request.abort("dataset_changed");
    this.pending.clear();
    this.selectedDataset = value;
  }

  datasets(signal?: AbortSignal): Promise<{ default: string; datasets: DatasetChoice[] }> {
    return this.request("/v1/datasets?include_unavailable=true", { signal }, this.timeoutMs, true);
  }

  suggestions(query: string, datasets: string[], signal: AbortSignal): Promise<EntrySuggestions> {
    if (this.mode === "fixture") return Promise.resolve({ items: [], unavailable: [] });
    const limit = Math.min(12, Math.max(8, datasets.length));
    return this.request("/v1/entry-suggestions", {
      method: "POST", body: JSON.stringify({ query, datasets, limit }), signal,
    }, Math.min(this.timeoutMs, 2600), true);
  }

  datasetComparisons(entityId: string, signal?: AbortSignal): Promise<DatasetComparisonResponse> {
    const query = new URLSearchParams({ entity_id: entityId });
    return this.request(`/v1/dataset-comparisons?${query}`, { signal, cache: "no-store" });
  }

  get healthUrl(): string {
    return `${this.baseUrl}${this.datasetPrefix}/v1/health`;
  }

  private get datasetPrefix(): string { return this.datasetId === "eldenring" ? "" : `/datasets/${encodeURIComponent(this.datasetId)}`; }

  health(signal?: AbortSignal): Promise<HealthResponse> {
    return this.request<HealthResponse>("/v1/health", { signal });
  }

  diagnostics(signal?: AbortSignal): Promise<DiagnosticsResponse> {
    return this.request<DiagnosticsResponse>("/v1/diagnostics", { signal });
  }

  catalog<T>(body: unknown, signal?: AbortSignal): Promise<T> {
    return this.request<T>("/v1/catalog", { method: "POST", body: JSON.stringify(body), signal });
  }

  merchantStock<T>(signal?: AbortSignal): Promise<T> {
    return this.request<T>("/v1/catalog/merchant-stock", { signal, cache: "no-store" });
  }

  visualSearch<T>(body: unknown, signal?: AbortSignal): Promise<T> {
    return this.request<T>("/v1/visual-search", { method: "POST", body: JSON.stringify(body), signal }, 30_000);
  }

  iconSearch<T>(body: unknown, signal?: AbortSignal): Promise<T> {
    return this.request<T>("/v1/icon-search", { method: "POST", body: JSON.stringify(body), signal }, 30_000);
  }


  randomEntry(excludeEntityId?: string, signal?: AbortSignal): Promise<{
    status: "found" | "empty"; entity_id: string | null; build_id: string;
  }> {
    const query = new URLSearchParams();
    if (excludeEntityId) query.set("exclude_entity_id", excludeEntityId);
    return this.request(`/v1/entities/random?${query}`, { signal, cache: "no-store" });
  }

  entryFeedback(body: { schema_version: 1; entity_id: string; build_id: string;
    content: string; reference_urls: string[] }, key: string, signal?: AbortSignal): Promise<{
    receipt_id: string; status: "submitted";
  }> {
    return this.request("/v1/entry-feedback", { method: "POST", body: JSON.stringify(body),
      headers: { "Idempotency-Key": key }, signal, cache: "no-store" });
  }

  siteFeedback(body: SiteFeedbackBody, key: string, signal?: AbortSignal): Promise<{
    receipt_id: string; status: "submitted";
  }> {
    return this.request("/v1/site-feedback", { method: "POST", body: JSON.stringify(body),
      headers: { "Idempotency-Key": key }, signal, cache: "no-store" });
  }

  answeringSettings(signal?: AbortSignal): Promise<AnsweringSettingsResponse> {
    return this.request<AnsweringSettingsResponse>("/v1/settings/answering", { signal });
  }

  configureAnswering(
    body: AnsweringSettingsUpdate,
    signal?: AbortSignal,
  ): Promise<AnsweringSettingsResponse> {
    return this.request<AnsweringSettingsResponse>("/v1/settings/answering", {
      method: "PUT",
      body: JSON.stringify(body),
      signal,
    });
  }

  clearAnsweringSettings(signal?: AbortSignal): Promise<AnsweringSettingsResponse> {
    return this.request<AnsweringSettingsResponse>("/v1/settings/answering", {
      method: "DELETE",
      signal,
    });
  }

  testAnsweringSettings(signal?: AbortSignal): Promise<AnsweringSettingsTestResponse> {
    return this.request<AnsweringSettingsTestResponse>("/v1/settings/answering/test", {
      method: "POST",
      signal,
    });
  }

  search(body: SearchRequest, signal?: AbortSignal): Promise<PlayerSearchResponse> {
    return this.request<PlayerSearchResponse>("/v1/search?view=player", {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    });
  }

  answer(body: AnswerRequest, signal?: AbortSignal): Promise<AnswerResponse> {
    return this.request<AnswerResponse>("/v1/answer", {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }, 75_000);
  }

  entryDetail<T>(entityId: string, query = new URLSearchParams(), signal?: AbortSignal): Promise<T> {
    return this.getEntryResource<T>(entityId, "detail", query, signal);
  }

  relations<T>(entityId: string, query = new URLSearchParams(), signal?: AbortSignal): Promise<T> {
    return this.getEntryResource<T>(entityId, "relations", query, signal);
  }

  crafting<T>(entityId: string, query = new URLSearchParams(), signal?: AbortSignal): Promise<T> {
    return this.getEntryResource<T>(entityId, "crafting", query, signal);
  }

  async entrySummariesWithMissing(
    entityIds: readonly string[],
    signal?: AbortSignal,
    expectedBuild?: string,
  ): Promise<{ items: Map<string, EntrySummaryItem>; missingIds: string[] }> {
    const unique = [...new Set(entityIds.map((id) => id.trim()).filter(Boolean))];
    const map = new Map<string, EntrySummaryItem>();
    const missingIds: string[] = [];
    if (!unique.length || this.mode === "fixture") return { items: map, missingIds };
    const chunks: string[][] = [];
    for (let i = 0; i < unique.length; i += 100) {
      chunks.push(unique.slice(i, i + 100));
    }
    const responses = await Promise.all(
      chunks.map((batch) =>
        this.request<EntrySummaryResponse>("/v1/entries/summary", {
          method: "POST",
          body: JSON.stringify({ entity_ids: batch }),
          signal,
        }),
      ),
    );
    const build = expectedBuild ?? responses[0]?.build_id;
    const invalidSummary = () => new ApiClientError(
      t("词条摘要与当前资料库不匹配。", "Entry summaries do not match the current dataset."), "invalid-response",
    );
    for (const [index, res] of responses.entries()) {
      if (res.schema_version !== "entry-summary-v1" || res.dataset_id !== this.datasetId ||
          typeof build !== "string" || !build.trim() || res.build_id !== build ||
          !Array.isArray(res.items) || !Array.isArray(res.missing_ids)) {
        throw invalidSummary();
      }
      const remaining = new Set(chunks[index]);
      for (const item of res.items) {
        if (!remaining.delete(item?.entity_id)) throw invalidSummary();
        map.set(item.entity_id, item);
      }
      for (const missing of res.missing_ids) {
        if (!remaining.delete(missing)) throw invalidSummary();
        missingIds.push(missing);
      }
      if (remaining.size) throw invalidSummary();
    }
    return { items: map, missingIds };
  }

  async entrySummaries(entityIds: readonly string[], signal?: AbortSignal, expectedBuild?: string): Promise<Map<string, EntrySummaryItem>> {
    const { items } = await this.entrySummariesWithMissing(entityIds, signal, expectedBuild);
    return items;
  }

  private getEntryResource<T>(
    entityId: string,
    resource: "detail" | "relations" | "crafting",
    query: URLSearchParams,
    signal?: AbortSignal,
  ): Promise<T> {
    const suffix = query.size ? `?${query.toString()}` : "";
    return this.request<T>(`/v1/entries/${encodeURIComponent(entityId)}/${resource}${suffix}`, { signal });
  }

  private async request<T>(path: string, init: RequestInit, timeoutMs = this.timeoutMs, registry = false): Promise<T> {
    if (init.signal?.aborted) throw new ApiClientError(t("请求已取消。", "Request cancelled."), "timeout");
    if (this.mode === "fixture") {
      try {
        return fixtureResponse(path, init) as T;
      } catch {
        throw new ApiClientError(t("示例资料暂不可用，请换个词条试试。", "Sample data is unavailable. Try a different entry."), "fixture");
      }
    }

    const timeoutController = new AbortController();
    if (!registry) this.pending.add(timeoutController);
    const timeoutId = window.setTimeout(() => timeoutController.abort(), timeoutMs);
    const relayAbort = () => timeoutController.abort();
    init.signal?.addEventListener("abort", relayAbort, { once: true });

    try {
      const response = await this.fetcher(`${this.baseUrl}${registry ? "" : this.datasetPrefix}${path}`, {
        ...init,
        headers: { accept: "application/json", "content-type": "application/json", ...init.headers },
        signal: timeoutController.signal,
      });
      if (timeoutController.signal.aborted) throw timeoutController.signal.reason;
      const payload = (await response.json().catch(() => null)) as T | ApiErrorPayload | null;
      if (timeoutController.signal.aborted) throw timeoutController.signal.reason;
      if (!response.ok) {
        const errorPayload = payload && typeof payload === "object" ? payload as ApiErrorPayload : {};
        const code = typeof errorPayload.code === "string" ? errorPayload.code : undefined;
        throw new ApiClientError(
          requestErrorMessage(path, response.status, code),
          "http",
          response.status,
          code,
        );
      }
      if (payload === null || typeof payload !== "object") {
        throw new ApiClientError(t("无法读取资料，请刷新页面后重试。", "Could not read the data. Refresh the page and try again."), "invalid-response", response.status);
      }
      return payload as T;
    } catch (error) {
      if (error instanceof ApiClientError) throw error;
      if (timeoutController.signal.aborted) {
        throw new ApiClientError(
          init.signal?.aborted || timeoutController.signal.reason === "dataset_changed"
            ? t("请求已取消。", "Request cancelled.")
            : t("请求超时，请稍后重试。", "Request timed out. Please try again."),
          "timeout",
        );
      }
      throw new ApiClientError(t("连接中断，请确认助手正在运行并重试。", "Connection lost. Check that the helper is running and try again."), "network");
    } finally {
      window.clearTimeout(timeoutId);
      this.pending.delete(timeoutController);
      init.signal?.removeEventListener("abort", relayAbort);
    }
  }
}

export function createApiClient(env: ImportMetaEnv = import.meta.env): ApiClient {
  return new ApiClient({
    baseUrl: env.VITE_API_BASE ?? "",
    mode: env.VITE_API_MODE === "fixture" ? "fixture" : "live",
  });
}

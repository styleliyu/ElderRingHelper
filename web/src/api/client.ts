import { fixtureResponse } from "./fixtures";
import type {
  AnsweringSettingsResponse,
  AnsweringSettingsTestResponse,
  AnsweringSettingsUpdate,
  AnswerRequest,
  AnswerResponse,
  ApiErrorPayload,
  DiagnosticsResponse,
  HealthResponse,
  SearchRequest,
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

function errorMessage(payload: ApiErrorPayload, fallback: string): string {
  const candidate = payload.message ?? payload.detail;
  return typeof candidate === "string" && candidate.trim() ? candidate : fallback;
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly mode: ApiMode;
  private readonly fetcher: Fetcher;
  private readonly timeoutMs: number;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = normalizeBaseUrl(options.baseUrl ?? "");
    this.mode = options.mode ?? "live";
    this.fetcher = options.fetcher ?? window.fetch.bind(window);
    this.timeoutMs = options.timeoutMs ?? 10_000;
  }

  get healthUrl(): string {
    return `${this.baseUrl}/v1/health`;
  }

  health(signal?: AbortSignal): Promise<HealthResponse> {
    return this.request<HealthResponse>("/v1/health", { signal });
  }

  diagnostics(signal?: AbortSignal): Promise<DiagnosticsResponse> {
    return this.request<DiagnosticsResponse>("/v1/diagnostics", { signal });
  }

  catalog<T>(body: unknown, signal?: AbortSignal): Promise<T> {
    return this.request<T>("/v1/catalog", { method: "POST", body: JSON.stringify(body), signal });
  }

  characterGraph<T>(query = new URLSearchParams(), signal?: AbortSignal): Promise<T> {
    const suffix = query.size ? `?${query.toString()}` : "";
    return this.request<T>(`/v1/characters/graph${suffix}`, { signal });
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

  search<T>(body: SearchRequest, signal?: AbortSignal): Promise<T> {
    return this.request<T>("/v1/search", {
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

  private getEntryResource<T>(
    entityId: string,
    resource: "detail" | "relations" | "crafting",
    query: URLSearchParams,
    signal?: AbortSignal,
  ): Promise<T> {
    const suffix = query.size ? `?${query.toString()}` : "";
    return this.request<T>(`/v1/entries/${encodeURIComponent(entityId)}/${resource}${suffix}`, { signal });
  }

  private async request<T>(path: string, init: RequestInit, timeoutMs = this.timeoutMs): Promise<T> {
    if (this.mode === "fixture") {
      try {
        return fixtureResponse(path, init) as T;
      } catch (error) {
        throw new ApiClientError(
          error instanceof Error ? error.message : "fixture request failed",
          "fixture",
        );
      }
    }

    const timeoutController = new AbortController();
    const timeoutId = window.setTimeout(() => timeoutController.abort(), timeoutMs);
    const relayAbort = () => timeoutController.abort();
    init.signal?.addEventListener("abort", relayAbort, { once: true });

    try {
      const response = await this.fetcher(`${this.baseUrl}${path}`, {
        ...init,
        headers: { accept: "application/json", "content-type": "application/json", ...init.headers },
        signal: timeoutController.signal,
      });
      const payload = (await response.json().catch(() => null)) as T | ApiErrorPayload | null;
      if (!response.ok) {
        const errorPayload = payload && typeof payload === "object" ? payload as ApiErrorPayload : {};
        throw new ApiClientError(
          errorMessage(errorPayload, `请求失败（HTTP ${response.status}）`),
          "http",
          response.status,
          errorPayload.code,
        );
      }
      if (payload === null || typeof payload !== "object") {
        throw new ApiClientError("服务返回了无法识别的响应。", "invalid-response", response.status);
      }
      return payload as T;
    } catch (error) {
      if (error instanceof ApiClientError) throw error;
      if (timeoutController.signal.aborted) {
        throw new ApiClientError(
          init.signal?.aborted ? "请求已取消。" : "请求超时，请稍后重试。",
          "timeout",
        );
      }
      throw new ApiClientError("无法连接到本地知识库服务。", "network");
    } finally {
      window.clearTimeout(timeoutId);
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

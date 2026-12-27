import { t } from "../i18n";
import { requestErrorMessage } from "./player-messages";
import { matchesMatrix, type WeaponMatrix } from "./weapon-matrix";
import { validMapPage, validMapRegionQuery, type MapResponses } from "./map-routes";
import type { MapPoints } from "./map-points";
import type { ReadingMentions } from "./reading-mentions";
import type { EnchantableWeaponsQuery, EnchantableWeapons } from "./enchantable-weapons";
import type { Collection, QuestChoiceTopic, RemembranceTopic, TopicCollections, TopicId, WikiTopics } from "./wiki-topics";
import { matchesProvidedItems, type ProvidedItems, type ProvidedItemsQuery } from "./provided-items";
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
  EntryLinks, LinkDirection, SkillLinkKind, QuestRewards, QuestPlaces,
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
  private readyMap?: string;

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

  async wikiTopics(signal?: AbortSignal): Promise<WikiTopics> {
    const [validator, data] = await Promise.all([
      import("./wiki-topics"), this.request<WikiTopics>("/v1/topics", { signal, cache: "no-store" }),
    ]);
    if (!validator.matchesWikiTopics(data, this.datasetId)) {
      throw new ApiClientError(t("专题目录与资料库不符。", "Topic index does not match this library."), "invalid-response");
    }
    return data;
  }

  async wikiCollections(signal?: AbortSignal, build?: string, readingOnly = false): Promise<TopicCollections> {
    const dataset = this.datasetId;
    const path = readingOnly ? "/v1/reading/collections" : "/v1/topics/collections";
    const [validator, data] = await Promise.all([
      import("./wiki-topics"), this.request<unknown>(path, { signal, cache: "no-store" }),
    ]);
    if (dataset !== this.datasetId || !validator.matchesCollections(data, dataset, build) || (readingOnly && !data.items.length)) {
      throw new ApiClientError(t("专题目录与资料库不符。", "Topic index does not match this library."), "invalid-response");
    }
    return data;
  }

  async collectionAcquisitions(series: Collection, build: string, signal?: AbortSignal) {
    const invalid = () => new ApiClientError(t("专题记录与当前版本不符。", "Mismatched collection records."), "invalid-response");
    if (!series.target || !/^[a-z]+(?:-[a-z0-9]+)*$/.test(series.slug)) throw invalid();
    const [validator, data] = await Promise.all([
      import("./wiki-topics"),
      this.request<unknown>(`/v1/topics/collections/${series.slug}/acquisitions`, { signal, cache: "no-store" }),
    ]);
    if (!validator.matchesCollectionAcquisitions(data, this.datasetId, build, series)) throw invalid();
    return data;
  }

  async readTopic(id: TopicId, build: string, signal?: AbortSignal): Promise<RemembranceTopic | QuestChoiceTopic> {
    const [validator, data] = await Promise.all([
      import("./wiki-topics"),
      this.request<RemembranceTopic | QuestChoiceTopic>(`/v1/topics/${id}`, { signal, cache: "no-store" }),
    ]);
    const matches = id === "remembrances" ? validator.matchesRemembranceTopic : validator.matchesQuestChoiceTopic;
    if (!matches(data, this.datasetId, build)) {
      throw new ApiClientError(t("专题内容与当前版本不符。", "The topic does not match this edition."), "invalid-response");
    }
    return data;
  }

  async mapPage<T extends keyof MapResponses>(endpoint: T, query: URLSearchParams, signal?: AbortSignal) {
    const dataset = this.datasetId;
    if (!validMapRegionQuery(query, endpoint)) {
      throw new ApiClientError(t("请重新选取地区。", "Select the regions again."), "invalid-response", 422, "invalid-region");
    }
    const timeout = this.readyMap === dataset ? this.timeoutMs : Math.max(this.timeoutMs, 60_000);
    const page = await this.request<MapResponses[T]>(
      `/v1/map/${endpoint}?${query}`, { signal, cache: "no-store" }, timeout,
    );
    if (this.datasetId !== dataset || !validMapPage(page, endpoint, query, dataset)) {
      throw new ApiClientError(t("地点线索与当前资料库不符。", "Location data does not match this library."), "invalid-response");
    }
    if (page.availability !== "no_data") this.readyMap = dataset;
    return page;
  }

  async worldData(endpoint: "basemap" | "landmarks" | "grace-pins", query: URLSearchParams, signal?: AbortSignal): Promise<unknown> {
    if (this.datasetId !== "eldenring") return null;
    const suffix = query.size ? "?" + query : "";
    const data = await this.request<unknown>("/v1/map/" + endpoint + suffix, { signal, cache: "no-store" },
      Math.max(this.timeoutMs, endpoint === "basemap" ? 15_000 : 60_000));
    return this.datasetId === "eldenring" ? data : null;
  }

  async mapPoints(query: URLSearchParams, build: string, signal?: AbortSignal): Promise<MapPoints> {
    const params = new URLSearchParams(query);
    if (!validMapRegionQuery(params, "markers")) {
      throw new ApiClientError(t("精确点位仅支持单个地区。", "Markers support a single region."), "invalid-response", 422, "invalid-region");
    }
    const [{ validMapPoints }, data] = await Promise.all([
      import("./map-points"),
      this.request<MapPoints>(`/v1/map/markers?${params}`, { signal, cache: "no-store" }),
    ]);
    if (!validMapPoints(data, this.datasetId, build, params)) {
      throw new ApiClientError(t("点位与当前线索不符。", "These markers do not match the current clues."), "invalid-response");
    }
    return data;
  }

  weaponEffects(entityId: string, affinity: string, level: number, signal?: AbortSignal): Promise<unknown> {
    return this.getEntryResource<unknown>(entityId, "weapon-effects",
      new URLSearchParams({ affinity, upgrade_level: String(level) }), signal);
  }

  async enchantableWeapons(
    entityId: string, buildId: string, query: EnchantableWeaponsQuery, signal?: AbortSignal,
  ): Promise<EnchantableWeapons> {
    const filter = { ...query };
    const params = new URLSearchParams({ limit: String(filter.limit) });
    if (filter.affinity !== undefined) params.set("affinity", filter.affinity);
    if (filter.weaponType !== undefined) params.set("weapon_type", String(filter.weaponType));
    if (filter.cursor !== undefined) params.set("cursor", filter.cursor);
    const [{ matchesEnchantableWeapons }, data] = await Promise.all([
      import("./enchantable-weapons"),
      this.getEntryResource<unknown>(entityId, "enchantable-weapons", params, signal),
    ]);
    if (!matchesEnchantableWeapons(data, this.datasetId, entityId, buildId, filter)) {
      throw new ApiClientError(t("可附魔武器与当前条件不符。", "Enchantable weapons do not match these filters."), "invalid-response");
    }
    return data;
  }

  async weaponMatrix(id: string, build: string, version: string, signal?: AbortSignal): Promise<WeaponMatrix> {
    const data = await this.getEntryResource<WeaponMatrix>(id, "matrix", new URLSearchParams(), signal);
    if (!matchesMatrix(data, this.datasetId, id, build, version)) {
      throw new ApiClientError(t("强化数据与当前版本不符。", "Upgrade data does not match this edition."), "invalid-response");
    }
    return data;
  }

  async readingMentions(
    entityId: string, buildId: string, limit: number, cursor?: string, signal?: AbortSignal,
  ): Promise<ReadingMentions> {
    const query = new URLSearchParams({ limit: String(limit) });
    if (cursor) query.set("cursor", cursor);
    const [{ matchesReadingMentions }, data] = await Promise.all([
      import("./reading-mentions"),
      this.getEntryResource<ReadingMentions>(entityId, "mentions", query, signal),
    ]);
    if (!matchesReadingMentions(data, this.datasetId, entityId, buildId, limit, cursor)) {
      throw new ApiClientError(t("正文提及与当前词条不符。", "Mentions do not match this entry."), "invalid-response");
    }
    return data;
  }

  async providedItems(
    entityId: string, buildId: string, query: ProvidedItemsQuery, signal?: AbortSignal,
  ): Promise<ProvidedItems> {
    const filter = { ...query };
    const params = new URLSearchParams({ limit: String(filter.limit) });
    if (filter.method) params.set("method", filter.method);
    if (filter.cursor) params.set("cursor", filter.cursor);
    const data = await this.getEntryResource<ProvidedItems>(entityId, "provided-items", params, signal);
    if (!matchesProvidedItems(data, this.datasetId, entityId, buildId, filter)) {
      throw new ApiClientError(t("物品来源与当前词条不符。", "Item sources do not match this entry."), "invalid-response");
    }
    return data;
  }

  async questPlaces(entityId: string, buildId: string, signal?: AbortSignal): Promise<QuestPlaces> {
    const [validator, data] = await Promise.all([
      import("./quest-places"), this.getEntryResource<unknown>(entityId, "quest-places", new URLSearchParams(), signal),
    ]);
    if (!validator.isQuestPlaces(data, this.datasetId, entityId, buildId)) {
      throw new ApiClientError(t("支线地点与当前词条不符。", "Quest locations do not match this entry."), "invalid-response");
    }
    return data;
  }

  async questRewards(entityId: string, buildId: string, signal?: AbortSignal): Promise<QuestRewards> {
    const [data, { validItemMentions }] = await Promise.all([
      this.getEntryResource<QuestRewards>(entityId, "quest-rewards", new URLSearchParams(), signal), import("./quest-places"),
    ]);
    const present = (value: unknown) => typeof value === "string" && !!value.trim() && !/[\x00-\x1f\x7f]/.test(value);
    const optional = (value: unknown) => value === null || present(value);
    const evidence = (value: string) => ["guide", "game_script", "reviewed_derivation", "unknown"].includes(value);
    if (this.datasetId !== "eldenring" || !buildId || data?.build_id !== buildId
      || data.dataset_id !== this.datasetId || data.entity_id !== entityId
      || !["available", "empty", "no_data", "not_applicable"].includes(data.availability)
      || !Array.isArray(data.items) || data.items.length !== data.total || (data.total > 0) !== (data.availability === "available")
      || !data.items.every(step => step && present(step.character_id) && present(step.quest_id) && present(step.stage_id)
        && present(step.reward_id) && present(step.quest_name) && present(step.character_name)
        && optional(step.quest_name_en) && optional(step.character_name_en) && optional(step.title_zh) && optional(step.title_en)
        && (present(step.title_zh) || present(step.title_en)) && typeof step.has_warning === "boolean"
        && (step.amount === null || (Number.isSafeInteger(step.amount) && step.amount > 0))
        && Number.isSafeInteger(step.display_order) && step.display_order >= 0 && evidence(step.evidence_level)
        && ["unverified", "partial", "verified", "conflicted"].includes(step.script_verification_status)
        && Array.isArray(step.branches) && step.branches.every(branch => branch && present(branch.stage_id)
          && optional(branch.label_zh) && optional(branch.label_en)
          && ["optional", "exclusive", "failure"].includes(branch.kind) && evidence(branch.evidence_level)))
      || !validItemMentions(data.mentions, entityId, data.items)
      || (data.mentions.length && !["available", "empty"].includes(data.availability))) {
      throw new ApiClientError(t("支线奖励与当前词条不符。", "Quest rewards do not match this entry."), "invalid-response");
    }
    return data;
  }

  async entryLinks(
    entityId: string, build: string,
    filter: { kind: SkillLinkKind; direction: LinkDirection; limit: number; cursor?: string; weaponType?: number },
    signal?: AbortSignal,
  ): Promise<EntryLinks> {
    const { kind, direction, limit, cursor, weaponType } = filter;
    const query = new URLSearchParams({ kind, direction, limit: String(limit) });
    if (cursor) query.set("cursor", cursor);
    if (weaponType !== undefined) query.set("weapon_type", String(weaponType));
    const data = await this.getEntryResource<EntryLinks>(entityId, "links", query, signal);
    if (data?.dataset_id !== this.datasetId || data.build_id !== build || data.entity_id !== entityId
      || data.kind !== kind || data.direction !== direction || !Number.isSafeInteger(data.total) || data.total < 0
      || !Array.isArray(data.items) || data.items.length > Math.min(data.total, limit)
      || !Array.isArray(data.weapon_types) || !data.weapon_types.every(Number.isSafeInteger)
      || new Set(data.weapon_types).size !== data.weapon_types.length
      || !["available", "empty", "no_data", "not_applicable"].includes(data.availability)
      || (data.availability === "available") !== (data.items.length > 0)
      || (!data.items.length && (data.total !== 0 || data.next_cursor !== null))
      || (data.next_cursor !== null && data.total <= data.items.length)
      || (data.next_cursor !== null && (typeof data.next_cursor !== "string" || !data.next_cursor || data.next_cursor === cursor))
      || new Set(data.items.map(item => item?.id)).size !== data.items.length
      || !data.items.every(item => typeof item?.id === "string" && item.id && typeof item.name === "string" && item.name
        && (item.name_en === null || typeof item.name_en === "string")
        && (item.weapon_type === null || Number.isSafeInteger(item.weapon_type))
        && (direction === "in" ? ["weapon", "shield"].includes(item.entity_type) : item.entity_type === "skill")
        && Array.isArray(item.bindings) && item.bindings.length && item.bindings.every(binding =>
          binding?.source_kind === "equipment_binding" && typeof binding.edge_id === "string" && binding.edge_id
          && typeof binding.weapon_id === "string" && binding.weapon_id && typeof binding.skill_id === "string" && binding.skill_id
          && (binding.ash_id === null || typeof binding.ash_id === "string") && typeof binding.replaceable === "boolean"
          && ["slot", "infusion_enabled"].includes(binding.replacement_basis)
          && (binding.weapon_type === null || data.weapon_types.includes(binding.weapon_type))
          && (item.weapon_type === null || binding.weapon_type === item.weapon_type)
          && (weaponType === undefined || binding.weapon_type === weaponType)
          && (kind === "built_in" ? binding.slot_role === "default_active"
            : binding.slot_role === "compatible_candidate" && binding.replaceable && !!binding.ash_id)))) {
      throw new ApiClientError(t("词条关联与当前版本不符。", "Links do not match this edition."), "invalid-response");
    }
    return data;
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
    resource: "detail" | "relations" | "crafting" | "links" | "matrix" | "weapon-effects" | "enchantable-weapons"
      | "quest-rewards" | "quest-places" | "provided-items" | "mentions",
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
        if (import.meta.env.DEV || import.meta.env.MODE === "test" || import.meta.env.VITE_API_MODE === "fixture") {
          const { fixtureResponse } = await import("./fixtures");
          return fixtureResponse(path, init) as T;
        }
        throw new Error("Fixtures are excluded from live builds");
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

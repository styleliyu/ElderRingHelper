import { ApiClient, ApiClientError } from "../api/client";
import type { DatasetChoice } from "../api/types";
import { datasetShortName, datasetVersion } from "../dataset-selection";
import { ownedIconPath, ownsEntry } from "./multi-icon-source";
import type { VisualResponse } from "./visual";

export type BatchApi = Partial<Pick<ApiClient, "datasetId" | "datasets" | "diagnostics" | "iconSearch" | "healthUrl">>;
export type BatchTarget = { id: string; api: BatchApi; request: Record<string, unknown> };
export interface BatchSource {
  api: BatchApi;
  targets: () => BatchTarget[];
  scope: () => string;
  prepare?: () => void;
}
export type BatchLibrary = { id: string; label: string; build: string; edition: string };
export class BatchAccessChanged extends Error {
  constructor(readonly owner?: string) { super(); }
}

async function access<T>(request: Promise<T>, owner?: string): Promise<T> {
  try {
    return await request;
  } catch (error) {
    if (error instanceof ApiClientError && [401, 403, 404, 410, 503].includes(error.status ?? 0)) {
      throw new BatchAccessChanged(owner);
    }
    throw error;
  }
}

const prefix = (id: string) => id === "eldenring" ? "" : "/datasets/" + id;

export function localGallery(api: BatchApi, id: string | undefined) {
  if (!id || !/^[a-z][a-z0-9-]{0,47}$/.test(id) || api.datasetId !== id || !api.healthUrl
    || import.meta.env.VITE_API_MODE === "fixture" || !["http:", "https:"].includes(location.protocol)
    || !["127.0.0.1", "[::1]", "localhost"].includes(location.hostname)) return false;
  const endpoint = new URL(api.healthUrl, document.baseURI);
  return endpoint.origin === location.origin && !endpoint.username && !endpoint.password && !endpoint.search
    && !endpoint.hash && endpoint.pathname === prefix(id) + "/v1/health";
}

export function batchScope(source: BatchSource) {
  try {
    if (!localGallery(source.api, source.api.datasetId) || !source.api.datasets) return;
    const targets = source.targets();
    if (!targets.length || targets.length > 12 || new Set(targets.map(t => t.id)).size !== targets.length
      || targets.some(({ id, api, request }) => !localGallery(api, id) || !api.diagnostics || !api.iconSearch
        || !request || "rgb" in request || "entity_id" in request || "reference" in request)) return;
    const signature = JSON.stringify([location.href, source.api.datasetId, source.scope(),
      targets.map(({ id, request }) => [id, request])]);
    return { targets, signature };
  } catch {
    return;
  }
}

// The public projection can expose game icons and the same profile. The request-scoped
// entry/guide permissions additionally require an approved local reader for this edition.
function approved(choice: DatasetChoice) {
  const { id, capabilities: caps } = choice;
  const illustrated = choice.catalog_summary?.illustrated ?? choice.mod_collection?.illustrated;
  return choice.available === true && choice.api_prefix === prefix(id) && caps?.catalog === true
    && caps.detail === true && caps.catalog_names_only !== true && caps.icon_search === true
    && Array.isArray(caps.indexed_icon_sources) && caps.indexed_icon_sources.includes(id)
    && typeof illustrated === "number" && Number.isSafeInteger(illustrated) && illustrated > 0
    && (id.endsWith("-guide") ? caps.guide_mentions === true
      : ["eldenring", "convergence", "the-hollow-throne"].includes(id) && caps.entry_links === true);
}

export async function batchLibraries(
  root: BatchApi, targets: BatchTarget[], signal: AbortSignal,
): Promise<BatchLibrary[]> {
  if (!root.datasets || !localGallery(root, root.datasetId)) throw new Error();
  const registry = await access(root.datasets(signal));
  signal.throwIfAborted();
  if (registry.default !== "eldenring" || !Array.isArray(registry.datasets)) throw new BatchAccessChanged();
  return Promise.all(targets.map(async ({ id, api }) => {
    const rows = registry.datasets.filter(book => book.id === id);
    const book = rows[0];
    if (rows.length !== 1 || !book || !approved(book) || !api.diagnostics || !localGallery(api, id)) throw new BatchAccessChanged(id);
    const state = await access(api.diagnostics(signal), id);
    signal.throwIfAborted();
    const build = state.detail?.build_id;
    if (!localGallery(api, id) || state.status !== "ready" || state.profile !== "local-full"
      || state.schema_version !== "p3-answer-runtime-v1" || state.capabilities?.detail !== true
      || !state.build_id?.trim() || state.detail?.status !== "ready" || typeof build !== "string" || !build.trim()
      || book.capabilities?.batch_icon_build !== build) {
      throw new BatchAccessChanged(id);
    }
    const edition = JSON.stringify([state.build_id, build, book.release, book.version]);
    const label = [datasetShortName(book), datasetVersion(book)].filter(Boolean).join(" · ");
    if (!label.trim()) throw new BatchAccessChanged(id);
    return { id, label, build, edition };
  }));
}

export async function searchBatchCrop(
  target: BatchTarget, book: BatchLibrary, rgb: string, signal: AbortSignal,
): Promise<VisualResponse> {
  signal.throwIfAborted();
  if (book.id !== target.id || !localGallery(target.api, target.id) || rgb.length !== 224 * 224 * 4) throw new Error();
  const request: Record<string, unknown> = { ...target.request, query: "", offset: 0, limit: 12, rgb, batch_build: book.build };
  delete request.name_only;
  delete request.require_all_terms;
  // Pin this upload to the proven endpoint. A redirect must never forward a confirmed crop.
  const client = new ApiClient({
    datasetId: book.id, baseUrl: location.origin,
    fetcher: (url, init) => window.fetch(url, { ...init, mode: "same-origin", redirect: "error", cache: "no-store" }),
  });
  const data = await access(client.iconSearch<VisualResponse>(request, signal), book.id);
  signal.throwIfAborted();
  if (data.dataset_id !== book.id || data.build_id !== book.build || !Array.isArray(data.cards) || data.cards.length > 12
    || data.cards.some(card => !card || !["strong", "possible"].includes(card.match)
      || typeof card.thumbnail !== "string" || !ownedIconPath(book.id, card.thumbnail, "thumb")
      || !Array.isArray(card.entries) || !card.entries.length
      || card.entries.some(item => !item || !ownsEntry(book.id, item.id, item.type) || typeof item.name !== "string"
        || (item.name_en != null && typeof item.name_en !== "string") || (!item.name.trim() && !item.name_en?.trim())))) {
    throw new BatchAccessChanged(book.id);
  }
  return data;
}

import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import { isGuideDataset, isNameOnlyCatalog } from "./dataset-selection";
import { verifiedReplacements } from "./entry-detail/replacements";
import { readingIntent } from "./entry-reading";

export const originalDataset = "eldenring";
export const replacementDataset = "onimusha-guide";
export const replacementKinds = {
  weapon: "武器", shield: "盾牌", talisman: "护符", spirit_ash: "骨灰",
};
const baseTypes: Record<keyof typeof replacementKinds, string> = {
  weapon: "weapon", shield: "weapon", talisman: "accessory", spirit_ash: "goods",
};

export interface ReplacementSide {
  entity_id: string;
  entity_type: keyof typeof replacementKinds;
  name_zh: string;
  name_en: string;
  is_dlc: boolean | null;
}
export interface ReplacementRow { original: ReplacementSide; mod: ReplacementSide }
export interface ReplacementPage {
  dataset_id: string;
  build_id: string;
  version: string;
  base_build_id: string;
  base_version: string;
  total: number;
  offset: number;
  limit: number;
  counts: Record<string, number>;
  items: ReplacementRow[];
}

function readableVersion(books: readonly DatasetChoice[], id: string) {
  const [book, duplicate] = books.filter(item => item.id === id);
  const release = book?.release;
  if (duplicate || !book?.available || book.capabilities?.mod_replacements !== true
      || book.capabilities.catalog !== true || book.capabilities.detail !== true || isNameOnlyCatalog(book)
      || (id === replacementDataset && !isGuideDataset(book))
      || release?.dataset !== id || release.game !== originalDataset || !release.release?.trim()
      || (book.version != null && book.version !== release.release)) return;
  return release.release;
}

export function replacementVersions(books: readonly DatasetChoice[]) {
  const base = readableVersion(books, originalDataset);
  const mod = readableVersion(books, replacementDataset);
  if (base && mod) return { base, mod };
}

function label(value: unknown) {
  return typeof value === "string" && !!value.trim() && value === value.trim()
    && !/[<>\u0000-\u001f\u007f]/.test(value);
}

function validSide(side: ReplacementSide, original: boolean) {
  if (!side || typeof side.entity_type !== "string" || !Object.hasOwn(replacementKinds, side.entity_type)
      || !label(side.name_zh) || !label(side.name_en)
      || (side.is_dlc !== null && typeof side.is_dlc !== "boolean")
      || typeof side.entity_id !== "string") return false;
  const [root, type, id, extra] = side.entity_id.split(":");
  if (root !== "er" || !id || extra !== undefined) return false;
  if (original) return type === baseTypes[side.entity_type] && /^\d+$/.test(id);
  return type === side.entity_type && /^onimusha-guide-[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id);
}

export function validReplacementPage(
  page: ReplacementPage, books: readonly DatasetChoice[],
  origin: { baseBuild: string; modBuild: string; limit: number; offset: number; type?: string },
) {
  const versions = replacementVersions(books);
  if (!versions || !page || page.dataset_id !== replacementDataset || page.version !== versions.mod
      || page.base_version !== versions.base || !label(origin.baseBuild) || !label(origin.modBuild)
      || page.base_build_id !== origin.baseBuild || page.build_id !== origin.modBuild
      || page.offset !== origin.offset || page.limit !== origin.limit
      || (origin.type && !Object.hasOwn(replacementKinds, origin.type))
      || !Number.isSafeInteger(page.total) || page.total < 0
      || !page.counts || typeof page.counts !== "object" || Array.isArray(page.counts)
      || !Array.isArray(page.items) || page.items.length !== Math.max(0, Math.min(page.limit, page.total - page.offset))) return false;
  let total = 0;
  for (const [type, count] of Object.entries(page.counts)) {
    if (!Object.hasOwn(replacementKinds, type) || !Number.isSafeInteger(count) || count <= 0) return false;
    if (!origin.type || origin.type === type) total += count;
  }
  if (total !== page.total) return false;
  const mods = new Set<string>();
  const counts = { ...page.counts };
  for (const row of page.items) {
    if (!row || !validSide(row.original, true) || !validSide(row.mod, false)
      || row.original.entity_type !== row.mod.entity_type || mods.has(row.mod.entity_id)
      || (origin.type && origin.type !== row.mod.entity_type)) return false;
    const remaining = counts[row.mod.entity_type];
    if (!remaining) return false;
    counts[row.mod.entity_type] = remaining - 1;
    mods.add(row.mod.entity_id);
  }
  return true;
}

interface Destination { dataset: string; id: string }
interface Request {
  href: string; from: Destination & { build: string }; to: Destination; version: string; intent: AbortController;
}
const pending = new WeakMap<ApiClient, Request>();

// The public URL remains a normal entry link. Opening a second tab cannot replay this click.
export function requestReplacementIntent(
  api: ApiClient, href: string, from: Request["from"], to: Destination, version: string,
) {
  pending.get(api)?.intent.abort();
  if (from.dataset === to.dataset || ![from.dataset, to.dataset].includes(originalDataset)
      || ![from.dataset, to.dataset].includes(replacementDataset) || !label(from.build) || !label(version)) return;
  const intent = readingIntent();
  pending.set(api, { href, from, to, version, intent });
  const stop = () => intent.abort();
  const timer = window.setTimeout(stop, 30_000);
  for (const event of ["popstate", "hashchange", "pagehide"]) {
    window.addEventListener(event, stop, { signal: intent.signal });
  }
  intent.signal.addEventListener("abort", () => {
    window.clearTimeout(timer);
    pending.delete(api);
  }, { once: true });
}

export function takeReplacementIntent(
  api: ApiClient, detail: EntryDetailResponse, books: readonly DatasetChoice[], ids: readonly string[],
): Destination | undefined {
  const request = pending.get(api);
  if (!request) return;
  request.intent.abort();
  const { href, from, to, version } = request;
  if (href !== location.href || api.datasetId !== from.dataset || !api.localReader()
      || !ids.includes(from.dataset) || !ids.includes(to.dataset)
      || replacementVersions(books)?.mod !== version || detail.schema_version !== "entry-detail-v1"
      || detail.status !== "found" || detail.profile !== "local-full" || detail.entry?.availability !== "available"
      || detail.entry.entity_id !== from.id || detail.build_id !== from.build
      || ("dataset_id" in detail && detail.dataset_id !== from.dataset)) return;
  if (verifiedReplacements(detail, from.dataset, ids).some(({ item }) =>
    item.dataset === to.dataset && item.entity_id === to.id && item.version === version)) return to;
}

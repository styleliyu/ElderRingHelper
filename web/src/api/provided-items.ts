import { itemTypes, type RouteClue } from "./map-routes";

export const providedMethods = ["merchant", "enemy_drop", "boss_reward"] as const;
export type ProvidedMethod = typeof providedMethods[number];

export interface ProvidedItemsQuery {
  method?: ProvidedMethod;
  limit: number;
  cursor?: string;
}

export interface ProvidedAcquisition {
  acquisition_id: string;
  member_id: string;
  source_member_id: string;
  method: ProvidedMethod;
  has_conditions: boolean | null;
  location: string | null;
  location_zh: string | null;
}

export interface ProvidedItem {
  entity_id: string;
  name: string;
  name_en: string | null;
  entity_type: RouteClue["entity_type"];
  acquisitions: ProvidedAcquisition[];
}

export interface ProvidedItems {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  availability: "available" | "empty" | "no_data" | "not_applicable";
  total: number;
  record_total: number;
  methods: Partial<Record<ProvidedMethod, number>>;
  next_cursor: string | null;
  items: ProvidedItem[];
}

const object = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const count = (value: unknown): value is number =>
  typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
const label = (value: unknown): value is string =>
  typeof value === "string" && !!value.trim() && !/[\x00-\x1f\x7f]|[a-z]:[\\/]|:\/\/|\\|[<>]/i.test(value);
const entity = (value: unknown): value is string =>
  typeof value === "string" && value.length <= 256 && /^er:[a-z0-9_]+:[A-Za-z0-9._:-]+$/.test(value);
const cursor = (value: unknown): value is string =>
  typeof value === "string" && /^[A-Za-z0-9_-]{1,2048}$/.test(value);
const method = (value: unknown): value is ProvidedMethod => providedMethods.some(key => key === value);
const facets = (value: unknown): value is ProvidedItems["methods"] =>
  object(value) && Object.entries(value).every(([key, n]) => method(key) && count(n));

function validAcquisition(row: unknown, selected?: ProvidedMethod): row is ProvidedAcquisition {
  return object(row) && method(row.method) && (!selected || row.method === selected)
    && typeof row.acquisition_id === "string" && /^[A-Za-z0-9._:-]{1,192}$/.test(row.acquisition_id)
    && entity(row.member_id) && entity(row.source_member_id) && row.member_id !== row.source_member_id
    && (row.has_conditions === null || typeof row.has_conditions === "boolean")
    && (row.location === null || label(row.location)) && (row.location_zh === null || label(row.location_zh));
}

function validItem(row: unknown, selected?: ProvidedMethod): row is ProvidedItem {
  return object(row) && entity(row.entity_id) && label(row.name) && (row.name_en === null || label(row.name_en))
    && itemTypes.some(kind => row.entity_type === kind)
    && Array.isArray(row.acquisitions) && row.acquisitions.length > 0
    && row.acquisitions.every((item: unknown) => validAcquisition(item, selected));
}

export function matchesProvidedItems(
  data: unknown, datasetId: string, entityId: string, buildId: string, query: ProvidedItemsQuery,
): data is ProvidedItems {
  const { limit, method: selected, cursor: previous } = query;
  if (datasetId !== "eldenring" || !entity(entityId) || !label(buildId)
    || !count(limit) || limit < 1 || limit > 50 || (selected !== undefined && !method(selected))
    || (previous !== undefined && !cursor(previous))
    || !object(data) || data.dataset_id !== datasetId || data.build_id !== buildId || data.entity_id !== entityId
    || !count(data.total) || !count(data.record_total) || data.record_total < data.total
    || !facets(data.methods) || !Array.isArray(data.items)) return false;

  const { total, record_total, items, next_cursor: next, availability, methods } = data;
  // A single item can belong to more than one method. Facets count distinct
  // articles before filtering, whereas record_total counts the selected routes.
  const counts = providedMethods.map(key => methods[key] ?? 0);
  if (selected && (methods[selected] ?? 0) !== total) return false;
  if (!selected) {
    const sum = counts.reduce((a, b) => a + b, 0);
    if (counts.some(n => n > total) || sum < total || sum > record_total) return false;
  }
  if (total === 0) {
    return !items.length && !record_total && next === null && (availability === "empty"
      || ((availability === "no_data" || availability === "not_applicable") && !counts.some(Boolean)));
  }
  if (availability !== "available" || !items.length || items.length > Math.min(limit, total)
    || (previous && items.length === total)
    || (!previous && (next !== null) !== (items.length < total))
    || (next !== null && (!cursor(next) || next === previous || items.length !== limit || total <= limit))) return false;

  const sources = new Set([entityId]), records = new Set<string>(), members = new Map<string, string>();
  const pageCounts = new Map<ProvidedMethod, number>();
  for (const item of items) {
    if (!validItem(item, selected) || members.has(item.entity_id)) return false;
    members.set(item.entity_id, item.entity_id);
    const seen = new Set<ProvidedMethod>();
    for (const row of item.acquisitions) {
      if (!row || records.has(row.acquisition_id)
        || (members.has(row.member_id) && members.get(row.member_id) !== item.entity_id)) return false;
      records.add(row.acquisition_id);
      sources.add(row.source_member_id);
      members.set(row.member_id, item.entity_id);
      seen.add(row.method);
    }
    for (const key of seen) pageCounts.set(key, (pageCounts.get(key) ?? 0) + 1);
  }
  for (const id of sources) if (members.has(id)) return false;
  const remaining = total - items.length;
  if (records.size + remaining > record_total || (!remaining && records.size !== record_total)) return false;
  return providedMethods.every(key => {
    const shown = pageCounts.get(key) ?? 0;
    const declared = methods[key] ?? 0;
    return shown <= declared && (selected !== undefined || declared <= shown + remaining);
  });
}

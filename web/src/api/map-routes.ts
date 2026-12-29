export const methods = ["pickup", "chest", "merchant", "enemy_drop", "boss_reward", "quest_reward",
  "crafting", "remembrance_exchange", "starting_equipment", "unknown"] as const;
export type Method = typeof methods[number] | "author_guide";
const guideMethods = {
  convergence: ["chest", "merchant", "enemy_drop", "unknown"],
  "the-hollow-throne": ["author_guide"],
} as const;

export function mapMethods(dataset: string): readonly Method[] {
  return dataset === "convergence" || dataset === "the-hollow-throne" ? guideMethods[dataset] : methods;
}
export const itemTypes = ["weapon", "shield", "ammo", "armor", "talisman", "ash_of_war", "sorcery",
  "incantation", "spirit_ash", "material", "consumable", "item"] as const;
export const itemScopes = ["base", "dlc", "unknown"] as const;
type ItemType = typeof itemTypes[number];
type ItemScope = typeof itemScopes[number];

interface MapCounts {
  entity_types: Partial<Record<ItemType, number>>;
  scopes: Partial<Record<ItemScope, number>>;
}

interface GraceIdentity {
  id: string;
  name: string;
  name_en: string | null;
  entity_id: string | null;
  identity: "entity" | "text";
}

export interface GraceReference extends GraceIdentity {
  source: "nearest_grace" | "recorded_location";
  distances_m: number[];
}

export interface GraceGroup extends GraceIdentity, MapCounts {
  total: number;
  article_total: number;
  methods: Partial<Record<Method, number>>;
  distance_min_m: number;
  distance_max_m: number;
  distance_total: number;
}

export interface RouteClue {
  route_id: string;
  acquisition_id: string | null;
  entity_id: string;
  member_id: string | null;
  evidence_scope: "article" | "member";
  name: string;
  name_en: string | null;
  entity_type: ItemType;
  scope: ItemScope;
  method: Method;
  source_kind: "acquisition" | "place_link";
  region: string | null;
  region_zh: string | null;
  region_id: string | null;
  region_status: "derived" | "unconfirmed" | "missing" | "recorded";
  location: string | null;
  location_zh: string | null;
  place_id: string | null;
  source_entity_id: string | null;
  grace_refs?: GraceReference[];
  has_conditions: boolean | null;
  via_dialogue?: true;
  via_npc?: true;
  precision: "place" | "text" | "region" | "unknown";
  guide_source?: "in_game_guide" | "author_guide" | null;
  guide_hint_zh?: string | null;
}

export interface MapPlace extends MapCounts {
  id: string;
  name: string;
  name_en: string | null;
  region: string | null;
  region_zh: string | null;
  region_id: string | null;
  total: number;
  article_total: number;
  methods: Partial<Record<Method, number>>;
}

export interface MapPage<T> extends MapCounts {
  dataset_id: string;
  build_id: string;
  availability: "available" | "empty" | "no_data";
  total: number;
  next_cursor: string | null;
  marker_status: "no_verified_positions" | "verified_subset";
  items: T[];
}
export interface MapRoutes extends MapPage<RouteClue> {
  article_total: number;
  article_route_totals?: Record<string, number> | null;
  methods: Partial<Record<Method, number>>;
  regions: { id: string; name: string; total: number }[];
  text_locations?: { name: string; total: number; article_total: number }[];
}
export interface MapPlaces extends MapPage<MapPlace> { route_total: number }
export interface MapGraces extends MapPage<GraceGroup> { route_total: number; article_total: number }
export interface MapResponses { routes: MapRoutes; places: MapPlaces; graces: MapGraces }

type RegionEndpoint = keyof MapResponses | "markers";
const regionLimit = 40;
const regionLength = 96;
// The API counts Unicode code points. A supplementary character occupies two UTF-16 units.
const maxRegionUnits = regionLength * 2;

function regionSet(ids: readonly string[], knownIds?: ReadonlySet<string>) {
  if (!Array.isArray(ids) || !ids.length || ids.length > regionLimit) return null;
  const selected = new Set<string>();
  for (const id of ids) {
    if (typeof id !== "string" || !id || id.length > maxRegionUnits || id.trim() !== id
      || (id.length > regionLength && [...id].length > regionLength)
      || /[|\p{C}]|[^\S ]/u.test(id) || selected.has(id) || (knownIds && !knownIds.has(id))) return null;
    selected.add(id);
  }
  return selected;
}

/** Change only the region selection. Never turn an invalid selection into an unfiltered request. */
export function setMapRegions(query: URLSearchParams, ids: readonly string[], knownIds?: ReadonlySet<string>): void {
  const selected = regionSet(ids, knownIds);
  if (!selected) throw new RangeError("Invalid map region selection");
  const single = selected.size === 1;
  query.delete(single ? "regions" : "region");
  query.set(single ? "region" : "regions", ids.join("|"));
}

function parseRegions(query: URLSearchParams, endpoint: RegionEndpoint, knownIds?: ReadonlySet<string>) {
  const single = query.getAll("region"), multi = query.getAll("regions");
  if (single.length + multi.length > 1) return null;
  if (!multi.length) return single.length ? regionSet(single, knownIds) : new Set<string>();
  const raw = multi[0]!;
  if (endpoint === "markers" || raw.length > regionLimit * (maxRegionUnits + 1) - 1 || !raw.includes("|")) return null;
  return regionSet(raw.split("|"), knownIds);
}

export function validMapRegionQuery(
  query: URLSearchParams, endpoint: RegionEndpoint, knownIds?: ReadonlySet<string>,
): boolean {
  return parseRegions(query, endpoint, knownIds) !== null;
}

const present = (value: unknown) => typeof value === "string" && value.trim().length > 0;
const count = (n: number) => Number.isSafeInteger(n) && n >= 0;
const totals = (values: Record<string, number>, keys: readonly string[], expected: number) =>
  values && typeof values === "object" && !Array.isArray(values)
  && Object.entries(values).every(([key, total]) => keys.includes(key) && count(total))
  && Object.values(values).reduce((sum, total) => sum + total, 0) === expected;

function countsMatch(data: MapCounts, expected: number, query: URLSearchParams) {
  const type = query.get("entity_type"), scope = query.get("scope");
  return totals(data.entity_types, itemTypes, expected) && totals(data.scopes, itemScopes, expected)
    && (!type || !expected || data.entity_types[type as ItemType] === expected)
    && (!scope || !expected || scope === "all" || data.scopes[scope as ItemScope] === expected);
}

function validGrace(ref: GraceIdentity) {
  return ref && typeof ref.id === "string" && /^[0-9a-f]{64}$/.test(ref.id)
    && present(ref.name) && (ref.name_en === null || present(ref.name_en))
    && (ref.identity === "entity" ? present(ref.entity_id) : ref.identity === "text" && ref.entity_id === null);
}

function validReferences(refs: GraceReference[] | undefined, query: URLSearchParams) {
  const target = query.get("grace_id");
  const distance = query.get("within_m");
  if (distance !== null && (!target || !/^[1-9]\d{0,4}$/.test(distance) || Number(distance) > 10000)) return false;
  if (refs === undefined) return target === null;
  return Array.isArray(refs) && refs.every(ref => validGrace(ref)
    && ["nearest_grace", "recorded_location"].includes(ref.source)
    && Array.isArray(ref.distances_m) && ref.distances_m.length > 0 && ref.distances_m.every(count)
    && (distance === null || ref.distances_m.every(value => value <= Number(distance)))
    && new Set(ref.distances_m).size === ref.distances_m.length)
    && (target === null || refs.length === 1 && refs[0]?.id === target);
}

function validArticlePage(data: MapRoutes, query: URLSearchParams) {
  const totals = data.article_route_totals;
  if (!query.has("group_by")) return totals == null;
  if (query.get("group_by") !== "article" || !totals || typeof totals !== "object" || Array.isArray(totals)) return false;
  const ids = data.items.map(row => row.entity_id);
  if (ids.length > data.article_total || (data.next_cursor !== null && ids.length >= data.article_total)
    || new Set(ids).size !== ids.length || Object.keys(totals).length !== ids.length) return false;
  let sum = 0;
  for (const id of ids) {
    const size = totals[id];
    if (!Object.hasOwn(totals, id) || size === undefined || !count(size) || size < 1) return false;
    sum += size;
  }
  const unseen = data.article_total - ids.length;
  return unseen ? sum + unseen <= data.total : sum === data.total;
}

function validRouteRegions(data: MapRoutes, selected: ReadonlySet<string>) {
  if (!Array.isArray(data.regions)) return false;
  const remaining = new Map<string, number>();
  let total = 0;
  for (const region of data.regions) {
    if (!region || !present(region.id) || !present(region.name) || !count(region.total) || remaining.has(region.id)
      || (selected.size > 1 && (!selected.has(region.id) || !region.total))) return false;
    remaining.set(region.id, region.total);
    total += region.total;
  }
  // A single region can be a translated alias. Multi-selection uses exact facet IDs, even on article pages.
  if (selected.size < 2) return total <= data.total;
  if (total !== data.total) return false;
  for (const row of data.items) {
    if (!row?.region) return false;
    const left = remaining.get(row.region);
    if (!left) return false;
    remaining.set(row.region, left - 1);
  }
  return true;
}

function validClue(row: RouteClue, query: URLSearchParams, dataset: string) {
  return row && present(row.name) && present(row.entity_id)
    && itemTypes.includes(row.entity_type) && itemScopes.includes(row.scope)
    && (!query.has("entity_type") || query.get("entity_type") === row.entity_type)
    && (!query.has("scope") || query.get("scope") === "all" || query.get("scope") === row.scope)
    && (row.evidence_scope === "member" ? present(row.member_id) : row.evidence_scope === "article" && row.member_id === null)
    && typeof row.route_id === "string" && /^[a-f0-9]{64}$/.test(row.route_id)
    && mapMethods(dataset).includes(row.method) && (row.has_conditions === null || typeof row.has_conditions === "boolean")
    && (row.via_dialogue === undefined || row.via_dialogue === true && dataset === "eldenring"
      && row.method === "quest_reward" && row.source_kind === "acquisition")
    && (row.via_npc === undefined || row.via_npc === true && dataset === "eldenring"
      && row.method === "enemy_drop" && row.source_kind === "acquisition")
    && ["place", "text", "region", "unknown"].includes(row.precision)
    && ["unconfirmed", "derived", "missing", "recorded"].includes(row.region_status)
    && (row.precision !== "place" || present(row.place_id))
    && [row.location, row.location_zh, row.region, row.region_zh, row.region_id, row.name_en, row.place_id, row.acquisition_id]
      .every(value => value === null || present(value))
    && (row.source_kind === "acquisition"
      ? row.evidence_scope === "member" && !!row.acquisition_id && /^[A-Za-z0-9._:-]{1,192}$/.test(row.acquisition_id)
      : row.source_kind === "place_link" && row.precision === "place" && row.evidence_scope === "article" && row.acquisition_id === null)
    && (!query.has("route_id") || row.route_id === query.get("route_id"))
    && (!query.has("acquisition_id") || row.acquisition_id === query.get("acquisition_id"))
    && (!query.has("entity_id") || [row.entity_id, row.member_id].includes(query.get("entity_id")!))
    && (!query.has("place_id") || query.get("place_id") === row.place_id)
    && validReferences(row.grace_refs, query)
    && (!query.has("method") || query.get("method") === row.method);
}

function validGuideRoutes(data: MapRoutes, query: URLSearchParams, dataset: string) {
  const locations = data.text_locations;
  if (dataset === "eldenring") {
    return (locations === undefined || Array.isArray(locations) && !locations.length)
      && data.items.every(row => row.guide_source == null && row.guide_hint_zh == null);
  }
  const caption = dataset === "convergence";
  if (!Object.hasOwn(guideMethods, dataset) || data.marker_status !== "no_verified_positions" || data.regions.length
    || !Array.isArray(locations) || (!caption && locations.length)
    || Object.keys(data.scopes).some(scope => scope !== "unknown")
    || (data.total && ["region", "regions", "grace_id", "within_m", "place_id"].some(k => query.has(k)))) return false;
  const text = (s: unknown) => typeof s === "string" && present(s) && s.length <= 320 && [...s].length <= 160
    && !/[\p{C}]|[^\S ]/u.test(s);
  const at = query.get("location");
  const labels = new Set<string>();
  let total = 0;
  for (const item of locations) {
    if (!item || !text(item.name) || labels.has(item.name)
      || (at !== null && (item.name !== at || item.article_total !== data.article_total))
      || !count(item.article_total) || !count(item.total) || item.article_total < 1
      || item.article_total > Math.min(data.article_total, item.total)) return false;
    labels.add(item.name);
    total += item.total;
  }
  const guide = caption ? "in_game_guide" : "author_guide";
  return total <= data.total && (at === null || total === data.total) && data.items.every(row =>
    row.guide_source === guide && text(row.guide_hint_zh) && row.source_kind === "acquisition"
    && row.member_id === row.entity_id && row.scope === "unknown" && row.has_conditions === null
    && !["source_refs", "source_tags", "positions", "map_id", "x", "y"].some(key => Object.hasOwn(row, key))
    && row.region === null && row.region_id === null && row.region_zh === null && row.region_status === "missing"
    && !row.grace_refs?.length && row.place_id === null && row.source_entity_id === null && row.location_zh === null
    && (at === null || row.location === at)
    && (row.location ? row.precision === "text" && labels.has(row.location) : row.precision === "unknown"));
}

export function validMapPage(
  page: MapRoutes | MapPlaces | MapGraces, endpoint: keyof MapResponses, query: URLSearchParams, dataset: string,
) {
  const limit = Number(query.get("limit") ?? 20);
  const selected = parseRegions(query, endpoint);
  if (!selected || !count(limit) || limit < 1 || limit > 50 || page?.dataset_id !== dataset || !present(page.build_id)
    || (dataset !== "eldenring" && endpoint !== "routes")
    || (selected.size > 1 && page.marker_status !== "no_verified_positions")
    || !["no_verified_positions", "verified_subset"].includes(page.marker_status)
    || (page.availability === "no_data" && page.marker_status !== "no_verified_positions")
    || !["available", "empty", "no_data"].includes(page.availability) || !Array.isArray(page.items)
    || !count(page.total) || page.items.length > Math.min(limit, page.total)
    || (page.availability === "available") !== (page.items.length > 0)
    || (page.total > 0) !== (page.items.length > 0)
    || (page.next_cursor !== null && (!present(page.next_cursor) || page.next_cursor.length > 2048
      || page.total <= page.items.length || page.next_cursor === query.get("cursor")))) return false;
  const method = query.get("method") as Method | null;
  if (endpoint === "graces") {
    const { items, route_total, article_total } = page as MapGraces;
    return count(route_total) && count(article_total) && article_total <= route_total
      && (page.total > 0) === (article_total > 0) && (article_total > 0) === (route_total > 0)
      && countsMatch(page, route_total, query)
      && items.every(group => validGrace(group) && count(group.total) && group.total <= route_total
        && count(group.article_total) && group.article_total > 0 && group.article_total <= Math.min(group.total, article_total)
        && count(group.distance_total) && group.distance_total > 0
        && count(group.distance_min_m) && count(group.distance_max_m) && group.distance_min_m <= group.distance_max_m
        && totals(group.methods, methods, group.total) && countsMatch(group, group.total, query)
        && (!method || group.methods[method] === group.total))
      && new Set(items.map(item => item.id)).size === items.length;
  }
  if (endpoint === "places") {
    const { items, route_total } = page as MapPlaces;
    return count(route_total) && route_total >= page.total && countsMatch(page, route_total, query)
      && items.every(item => item && present(item.id) && present(item.name) && (item.name_en === null || present(item.name_en))
      && [item.region, item.region_zh, item.region_id].every(value => value === null || present(value))
      && (selected.size < 2 || (item.region !== null && selected.has(item.region)))
      && count(item.total) && count(item.article_total) && item.article_total > 0 && item.article_total <= item.total
      && totals(item.methods, methods, item.total) && countsMatch(item, item.total, query)
      && (!method || item.methods[method] === item.total))
      && items.reduce((sum, item) => sum + item.total, 0) <= route_total
      && new Set(items.map(item => item.id)).size === items.length;
  }
  const data = page as MapRoutes;
  return count(data.article_total) && data.article_total <= page.total && (data.article_total > 0) === (page.total > 0)
    && totals(data.methods, mapMethods(dataset), data.total) && countsMatch(data, data.total, query)
    && (!method || !data.total || data.methods[method] === data.total)
    && validRouteRegions(data, selected)
    && data.items.every(item => validClue(item, query, dataset)) && validGuideRoutes(data, query, dataset)
    && new Set(data.items.map(item => item.route_id)).size === page.items.length
    && validArticlePage(data, query);
}

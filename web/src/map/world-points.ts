import { itemScopes, itemTypes, methods, type RouteClue } from "../api/map-routes";
import { displayEntryNames, t } from "../i18n";
import { acquisitionHash, entryHash } from "../router";
import type { Basemap, WorldLayer } from "./world-tiles";

export interface Landmark {
  entity_id: string;
  name: string;
  name_en: string | null;
  entity_type: typeof itemTypes[number] | "location";
  scope: typeof itemScopes[number];
  kind: "place" | "item_reference" | "grace";
  grace_id?: string;
  named_only?: boolean;
  named_references?: {
    route_id: string; member_id: string; entity_id: string; acquisition_id: string | null;
    name: string; name_en: string | null; evidence_scope: "article" | "member"; region: string; method: typeof methods[number];
  }[];
  layer: WorldLayer;
  x: number;
  y: number;
  region: string | null;
  route_total: number;
}
interface LandmarkList {
  dataset_id: "eldenring";
  build_id: string;
  availability: "available" | "empty";
  total: number;
  items: Landmark[];
}

export function positions(value: unknown, map: Basemap, graces = false): Landmark[] | undefined {
  const data = value as LandmarkList | null;
  if (!data || data.dataset_id !== "eldenring" || data.build_id !== map.build_id
    || !Array.isArray(data.items) || data.total !== data.items.length
    || data.availability !== (data.total ? "available" : "empty")) return;
  const seen = new Set<string>();
  const entity = (id: string) => typeof id === "string" && /^er:[a-z0-9_]+:[a-z0-9._:-]+$/i.test(id);
  for (const row of data.items) {
    const layer = row && map.layers.find(l => l.id === row.layer);
    if (!layer || !entity(row.entity_id)
      || typeof row.name !== "string" || !row.name.trim() || (row.name_en !== null && typeof row.name_en !== "string")
      || (row.region !== null && typeof row.region !== "string") || !itemScopes.includes(row.scope)
      || !Number.isSafeInteger(row.route_total) || row.route_total < 0
      || !Number.isFinite(row.x) || !Number.isFinite(row.y) || row.x < 0 || row.y < 0 || row.x >= 10496 || row.y >= 10496) return;
    if (graces) {
      if (row.kind !== "grace" || row.entity_type !== "location" || !row.route_total
        || typeof row.grace_id !== "string" || !/^[a-f0-9]{64}$/.test(row.grace_id)) return;
    } else if (row.grace_id !== undefined || (row.entity_type === "location" ? row.kind !== "place"
      : !itemTypes.includes(row.entity_type) || row.kind !== "item_reference")) return;
    if (row.named_only !== undefined || row.named_references !== undefined) {
      const refs = row.named_references;
      if (typeof row.named_only !== "boolean" || row.kind === "item_reference" || !Array.isArray(refs)
        || !refs.length || refs.some(r => !r || !entity(r.member_id) || !entity(r.entity_id)
          || typeof r.route_id !== "string" || !/^[a-f0-9]{64}$/.test(r.route_id)
          || typeof r.name !== "string" || !r.name.trim() || (r.name_en !== null && typeof r.name_en !== "string")
          || typeof r.region !== "string" || !methods.includes(r.method)
          || (r.evidence_scope === "article" ? r.acquisition_id !== null || r.entity_id !== r.member_id
            : r.evidence_scope !== "member" || typeof r.acquisition_id !== "string"
              || !r.acquisition_id.trim() || r.acquisition_id.length > 512))) return;
    }
    const id = key(row);
    if (seen.has(id)) return;
    seen.add(id);
  }
  // A sheet can have transparent margins trimmed off. Never snap outside references to an edge.
  return data.items.filter(row => {
    const layer = map.layers.find(l => l.id === row.layer)!;
    const x = (row.x - layer.origin_x) * layer.scale, y = (row.y - layer.origin_y) * layer.scale;
    return x >= 0 && y >= 0 && x < layer.width && y < layer.height;
  });
}

export const key = (row: Landmark) => row.grace_id ?? [row.entity_id, row.layer, row.x, row.y].join("/");
export const title = (row: Landmark) => displayEntryNames(row.name, row.name_en).primary;
export const typeName = (row: Landmark) => row.kind === "place" ? t("地点", "Place")
  : row.kind === "grace" ? t("赐福", "Site of Grace") : t("物品参照", "Item reference");

/** Keep directions relative to other results with the same name, even when panning hides one of them. */
export function directions(points: readonly Landmark[]) {
  const groups = new Map<string, Landmark[]>();
  for (const p of points) {
    const name = [p.layer, p.kind, title(p)].join("/");
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name)!.push(p);
  }
  const labels = new Map<Landmark, string>();
  for (const group of groups.values()) {
    if (group.length !== 2) continue;
    const a = group[0]!, b = group[1]!;
    if (a.x === b.x && a.y === b.y) continue;
    const east = Math.abs(a.x - b.x) > Math.abs(a.y - b.y);
    const first = east ? a.x < b.x : a.y < b.y;
    labels.set(first ? a : b, east ? t("偏西", "West") : t("偏北", "North"));
    labels.set(first ? b : a, east ? t("偏东", "East") : t("偏南", "South"));
  }
  return labels;
}

export function locateEntry(points: readonly Landmark[], entryId: string, clues: readonly RouteClue[]) {
  const direct = points.filter(p => p.kind === "grace" ? "grace/" + p.grace_id === entryId : p.entity_id === entryId);
  if (direct.length) return direct.length === 1 ? direct[0] : undefined;
  const rows = clues.filter(clue => clue.entity_id === entryId);
  if (!rows.length) return;
  const places = points.filter(p => rows.some(row => (p.kind === "place" && row.place_id === p.entity_id)
    || p.named_references?.some(ref => ref.route_id === row.route_id)));
  if (places.length) return places.length === 1 ? places[0] : undefined;
  const graces = new Set(rows.flatMap(row => row.grace_refs?.map(ref => ref.id) ?? []));
  if (graces.size === 1) return points.find(p => p.grace_id && graces.has(p.grace_id));
}

export interface Spot { x: number; y: number; rows: Landmark[] }
interface Camera { x: number; y: number; scale: number; width: number; height: number }
export function cluster(rows: readonly Landmark[], view: Camera, active?: string): Spot[] {
  const spots: Spot[] = [];
  const first = active && rows.find(p => key(p) === active);
  const ordered = first ? [first, ...rows.filter(p => p !== first)] : rows;
  for (const row of ordered) {
    const x = view.width / 2 + (row.x - view.x) * view.scale;
    const y = view.height / 2 + (row.y - view.y) * view.scale;
    if (x < 0 || x > view.width || y < 0 || y > view.height) continue;
    const near = spots.find(p => Math.abs(x - p.x) < 40 && Math.abs(y - p.y) < 40);
    if (near) near.rows.push(row);
    else spots.push({ x, y, rows: [row] });
  }
  return spots;
}

export function markerLink(point: Landmark, build?: string) {
  const card = document.createElement("div");
  card.className = "world-card";
  const type = document.createElement("span");
  type.textContent = typeName(point);
  const name = document.createElement("a");
  name.textContent = title(point);
  name.href = entryHash(point.entity_id);
  name.dataset.routeKey = "pin/" + key(point);
  const open = document.createElement("a");
  open.textContent = t("查看词条", "Entry");
  open.href = name.href;
  card.append(type, name);
  if (point.named_only && build && point.named_references?.length === 1) {
    const ref = point.named_references[0]!;
    open.textContent = t("查看出处", "Source");
    open.href = ref.acquisition_id ? acquisitionHash(ref.member_id, ref.acquisition_id, build) : entryHash(ref.member_id);
  } else if (point.grace_id) {
    open.textContent = t("附近物品", "Nearby items");
    open.href = "#/map?grace_id=" + point.grace_id;
  } else if (point.route_total) {
    open.textContent = point.kind === "place" ? t("相关物品", "Items") : t("获取方式", "Sources");
    open.href = "#/map?" + new URLSearchParams([[point.kind === "place" ? "place_id" : "entity_id", point.entity_id]]);
  }
  open.dataset.routeKey = "pin-more/" + key(point);
  card.append(open);
  return card;
}

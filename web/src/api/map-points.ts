import { createSpatialIndex, type SpatialScope } from "../map/spatial";
import type { SpatialRoute, SpatialViewOptions } from "../map/spatial-view";
import { itemScopes, itemTypes } from "./map-routes";

export type MapSheet = Pick<SpatialViewOptions, "space" | "source">;
export interface MapPoints {
  dataset_id: string;
  build_id: string;
  availability: "available" | "empty" | "no_data";
  sheets: MapSheet[];
}

export function sheetKey(sheet: SpatialScope) {
  return JSON.stringify([sheet.dataset_id, sheet.build_id, sheet.frame_id, sheet.map_id, sheet.map_layer, sheet.floor]);
}

function matchesRoute(route: SpatialRoute, query: URLSearchParams): boolean {
  const entity = query.get("entity_id");
  const scope = query.get("scope");
  return route && typeof route.name === "string" && !!route.name.trim()
    && (route.name_en === null || (typeof route.name_en === "string" && !!route.name_en.trim()))
    && itemTypes.includes(route.entity_type) && itemScopes.includes(route.scope)
    && (!entity || route.member_id === entity || route.entity_id === entity)
    && (!scope || scope === "all" || scope === route.scope)
    && (["route_id", "acquisition_id", "method", "entity_type"] as const)
      .every(key => !query.has(key) || query.get(key) === route[key]);
}

export function validMapPoints(data: MapPoints, dataset: string, build: string, query: URLSearchParams): boolean {
  if (dataset !== "eldenring" || data?.dataset_id !== dataset || !build || data.build_id !== build
    || !["available", "empty", "no_data"].includes(data.availability) || !Array.isArray(data.sheets)
    || (data.availability === "available") !== (data.sheets.length > 0)) return false;
  const sheets = new Set<string>();
  const seen = new Set<string>();
  for (const sheet of data.sheets) {
    const { space, source } = sheet ?? {};
    if (space?.build_id !== build || space.dataset_id !== dataset || sheets.has(sheetKey(space))
      || !Array.isArray(source?.routes) || !Array.isArray(source.markers) || !Array.isArray(source.approvals)
      || !source.markers.length || source.markers.length !== source.approvals.length
      || !source.routes.every(row => matchesRoute(row, query))) return false;
    sheets.add(sheetKey(space));
    try {
      const index = createSpatialIndex(space, source);
      const ids = new Set<string>();
      for (const marker of source.markers) {
        if (!marker || seen.has(marker.marker_id) || !index.locate(space, marker.marker_id)) return false;
        seen.add(marker.marker_id);
        ids.add(marker.route_id);
      }
      if (source.routes.length !== ids.size) return false;
    } catch {
      return false;
    }
  }
  return true;
}

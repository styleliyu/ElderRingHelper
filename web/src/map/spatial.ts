/**
 * One immutable map sheet per index. The caller supplies independently approved
 * point and route manifests, never raw game coordinates or client-made approvals.
 * This second check cannot grant publication rights or authorize a basemap.
 */
interface Build {
  readonly dataset_id: string;
  readonly build_id: string;
}

export interface SpatialScope extends Build {
  /** Versioned projection and continuous display sheet, not a source tile number. */
  readonly frame_id: string;
  readonly map_id: string;
  readonly map_layer: "lands_between" | "underground" | "realm_of_shadow";
  readonly floor: number;
}

export interface SpatialSpace extends SpatialScope {
  /** Extent in the approved projection's pixels, with origin at the top left. */
  readonly width: number;
  readonly height: number;
}

interface Binding {
  readonly entity_id: string;
  readonly member_id: string;
  readonly route_id: string;
  readonly acquisition_id: string;
  readonly method: "pickup" | "chest";
}

/** Authoritative, already visible member acquisition. Place links cannot bind a point. */
export interface ItemRoute extends Build, Binding {
  readonly source_kind: "acquisition";
  readonly evidence_scope: "member";
}

export interface SpatialTarget extends Binding {
  readonly marker_id: string;
  readonly x: number;
  readonly y: number;
}

export interface PointMarker extends SpatialScope, SpatialTarget {
  readonly role: "target";
  readonly precision: "exact";
  readonly verification: "verified";
}

/** A separate ledger must bind the exact approved geometry, item and acquisition. */
export interface PointApproval extends SpatialScope, SpatialTarget {
  readonly review_id: string;
  readonly authorization_id: string;
  readonly independent: true;
  readonly decision: "approved";
  readonly display_allowed: true;
}

export interface SpatialSource {
  readonly routes: readonly ItemRoute[];
  readonly markers: readonly PointMarker[];
  readonly approvals: readonly PointApproval[];
}

export interface SpatialViewport extends SpatialScope {
  /** [left, right) × [top, bottom) in projection coordinates. Panning past an edge is valid. */
  readonly left: number;
  readonly top: number;
  readonly right: number;
  readonly bottom: number;
  readonly width_px: number;
  readonly height_px: number;
  /** CSS pixels. Zero preserves only exact co-location. */
  readonly radius_px: number;
  readonly selected_marker_id?: string;
}

export interface SpatialSite {
  readonly x: number;
  readonly y: number;
  /** All physical targets at this exact point, retaining distinct routes for one item. */
  readonly targets: readonly SpatialTarget[];
}

export interface SpatialCluster {
  /** A real target, never a centroid. Its site and target appear first. */
  readonly anchor: SpatialTarget;
  readonly sites: readonly SpatialSite[];
  readonly item_count: number;
}

export interface SpatialResult {
  /** In-view only. The selected anchor, if visible, heads the first cluster. */
  readonly selected: SpatialTarget | null;
  readonly clusters: readonly SpatialCluster[];
  readonly site_count: number;
  readonly target_count: number;
  /** Distinct visible entries in traversal order, for reverse lookup across sites. */
  readonly item_ids: readonly string[];
}

export interface SpatialIndex {
  /** Restrict to eligible routes before grouping sites or selecting an anchor. */
  query(view: SpatialViewport, routeIds?: ReadonlySet<string>): SpatialResult;
  /** Recenter a selected target outside the viewport without broadening the visible counts. */
  locate(scope: SpatialScope, markerId: string): SpatialTarget | null;
}

// Entity keys contain the source parameter family, not the catalog's display type.
const itemId = (value: string) => typeof value === "string"
  && /^er:(weapon|goods|protector|accessory|gem):[A-Za-z0-9._:-]{1,160}$/.test(value);
const id = (value: string) => typeof value === "string" && /^[A-Za-z0-9._:-]{1,192}$/.test(value)
  && !/^(unknown|unmapped|null|none)$/i.test(value);
const sameBuild = (a: Build, b: Build) => a?.dataset_id === b.dataset_id && a.build_id === b.build_id;
const sameScope = (a: SpatialScope, b: SpatialScope) => sameBuild(a, b) && a.frame_id === b.frame_id
  && a.map_id === b.map_id && a.map_layer === b.map_layer && a.floor === b.floor;
const sameBinding = (a: Binding, b: Binding) => a.route_id === b.route_id && a.acquisition_id === b.acquisition_id
  && a.entity_id === b.entity_id && a.member_id === b.member_id && a.method === b.method;
const sameTarget = (a: SpatialTarget, b: SpatialTarget) => sameBinding(a, b) && a.marker_id === b.marker_id
  && a.x === b.x && a.y === b.y;

function validRoute(route: ItemRoute) {
  return route.evidence_scope === "member" && route.source_kind === "acquisition"
    && (route.method === "pickup" || route.method === "chest") && id(route.acquisition_id)
    && typeof route.route_id === "string" && /^[a-f0-9]{64}$/.test(route.route_id)
    && itemId(route.entity_id) && itemId(route.member_id);
}

/** Exact repeats are harmless. A disagreement quarantines the whole key, regardless of arrival order. */
function unique<T>(rows: readonly T[], key: (row: T) => string, equal: (a: T, b: T) => boolean) {
  const result = new Map<string, T | null>();
  for (const row of rows) {
    const k = key(row);
    const previous = result.get(k);
    if (previous === undefined) result.set(k, row);
    else if (previous !== null && !equal(previous, row)) result.set(k, null);
  }
  return result;
}

function admitted(space: SpatialSpace, input: SpatialSource) {
  const targets = new Map<string, SpatialTarget>();
  if (!Array.isArray(input?.markers) || !Array.isArray(input.routes) || !Array.isArray(input.approvals)) {
    return targets;
  }
  const routes = unique(input.routes.filter(row => sameBuild(row, space)), row => row.route_id,
    (a, b) => sameBinding(a, b) && a.source_kind === b.source_kind && a.evidence_scope === b.evidence_scope);
  const approvals = unique(input.approvals.filter(row => sameScope(row, space)), row => row.marker_id,
    (a, b) => sameTarget(a, b) && a.review_id === b.review_id && a.authorization_id === b.authorization_id
      && a.independent === b.independent && a.decision === b.decision && a.display_allowed === b.display_allowed);
  const markers = unique(input.markers.filter(row => sameScope(row, space)), row => row.marker_id,
    (a, b) => sameTarget(a, b) && a.role === b.role && a.precision === b.precision
      && a.verification === b.verification);
  for (const [marker_id, marker] of markers) {
    if (!marker || !id(marker_id) || marker.role !== "target" || marker.precision !== "exact"
      || marker.verification !== "verified" || !Number.isFinite(marker.x) || !Number.isFinite(marker.y)
      || marker.x < 0 || marker.x >= space.width || marker.y < 0 || marker.y >= space.height) continue;
    const approval = approvals.get(marker_id);
    if (!approval || !sameTarget(approval, marker) || !id(approval.review_id) || !id(approval.authorization_id)
      || approval.independent !== true || approval.decision !== "approved"
      || approval.display_allowed !== true) continue;
    const route = routes.get(marker.route_id);
    if (!route || !validRoute(route) || !sameBinding(route, marker)) continue;
    const { entity_id, member_id, route_id, acquisition_id, method, x, y } = marker;
    targets.set(marker_id, Object.freeze({ marker_id, entity_id, member_id, route_id, acquisition_id, method, x, y }));
  }
  return targets;
}

const pixels = (value: number) => Number.isFinite(value) && value > 0 && value <= Number.MAX_SAFE_INTEGER;

function validView(view: SpatialViewport) {
  return [view.left, view.right, view.top, view.bottom].every(Number.isFinite)
    && Number.isFinite(view.right - view.left) && view.right > view.left
    && Number.isFinite(view.bottom - view.top) && view.bottom > view.top
    && pixels(view.width_px) && pixels(view.height_px)
    && (view.radius_px === 0 || (pixels(view.radius_px)
      && Math.max(view.width_px, view.height_px) / view.radius_px <= Number.MAX_SAFE_INTEGER));
}

function inView(view: SpatialViewport, point: SpatialSite | SpatialTarget) {
  return view.left <= point.x && point.x < view.right && view.top <= point.y && point.y < view.bottom;
}

/** The sheet grid is independent of zoom. Exact bounds are checked after fetching intersecting cells. */
function siteGrid(space: SpatialSpace, targets: ReadonlyMap<string, SpatialTarget>) {
  const sites = new Map<string, SpatialTarget[]>();
  for (const target of targets.values()) {
    const key = target.x + "," + target.y;
    const group = sites.get(key);
    if (group) group.push(target);
    else sites.set(key, [target]);
  }
  const side = Math.min(256, Math.max(1, Math.ceil(Math.sqrt(sites.size / 8))));
  const cell = (n: number, extent: number) => Math.floor(Math.max(0, Math.min(n / extent, 1)) * side);
  const grid = new Map<number, SpatialSite[]>();
  const ordered: SpatialSite[] = [];
  const compare = (a: SpatialSite, b: SpatialSite) => a.y - b.y || a.x - b.x;
  for (const entries of sites.values()) {
    entries.sort((a, b) => a.marker_id < b.marker_id ? -1 : a.marker_id > b.marker_id ? 1 : 0);
    const { x, y } = entries[0]!;
    const site = Object.freeze({ x, y, targets: Object.freeze(entries) });
    ordered.push(site);
    const bucket = cell(y, space.height) * side + cell(x, space.width);
    const group = grid.get(bucket);
    if (group) group.push(site);
    else grid.set(bucket, [site]);
  }
  ordered.sort(compare);
  function clipped(view: SpatialViewport) {
    if (view.left <= 0 && view.top <= 0 && view.right >= space.width && view.bottom >= space.height) {
      return ordered.slice();
    }
    const visible: SpatialSite[] = [];
    const lastX = Math.min(side - 1, cell(view.right, space.width));
    const lastY = Math.min(side - 1, cell(view.bottom, space.height));
    for (let iy = cell(view.top, space.height); iy <= lastY; iy++) {
      for (let ix = cell(view.left, space.width); ix <= lastX; ix++) {
        const group = grid.get(iy * side + ix);
        if (!group) continue;
        for (const site of group) if (inView(view, site)) visible.push(site);
      }
    }
    return visible.sort(compare);
  }
  return (view: SpatialViewport, selected: SpatialTarget | null, routes?: ReadonlySet<string>): SpatialSite[] => {
    let visible = clipped(view);
    if (routes) {
      const filtered: SpatialSite[] = [];
      for (const site of visible) {
        const targets = site.targets.filter(t => routes.has(t.route_id));
        if (targets.length) filtered.push({ x: site.x, y: site.y, targets });
      }
      visible = filtered;
    }
    if (selected) {
      const i = visible.findIndex(site => site.x === selected.x && site.y === selected.y);
      const site = visible.splice(i, 1)[0]!;
      visible.unshift({ x: site.x, y: site.y, targets: [selected, ...site.targets.filter(t => t !== selected)] });
    }
    return visible;
  };
}

interface ClusterSeed {
  px: number;
  py: number;
  sites: SpatialSite[];
}

/**
 * Only anchors occupy the pixel grid. A dense crowd near one anchor costs one
 * comparison per site. The first qualifying anchor wins, so a selected target
 * always has priority. No transitive merging through a chain of nearby sites.
 */
function cluster(view: SpatialViewport, visible: SpatialSite[], selected: SpatialTarget | null): SpatialResult {
  const radius = view.radius_px;
  const buckets = new Map<number, Map<number, number[]>>();
  const seeds: ClusterSeed[] = [];
  for (const site of visible) {
    const px = (site.x - view.left) / (view.right - view.left) * view.width_px;
    const py = (site.y - view.top) / (view.bottom - view.top) * view.height_px;
    const col = radius ? Math.floor(px / radius) : 0;
    const row = radius ? Math.floor(py / radius) : 0;
    let match = seeds.length;
    if (radius) {
      for (let dy = -1; dy <= 1; dy++) {
        const line = buckets.get(row + dy);
        if (!line) continue;
        for (let dx = -1; dx <= 1; dx++) {
          const ids = line.get(col + dx);
          if (!ids) continue;
          for (const i of ids) {
            const seed = seeds[i]!;
            if (i < match && (px - seed.px) ** 2 + (py - seed.py) ** 2 <= radius ** 2) match = i;
          }
        }
      }
    }
    if (match === seeds.length) {
      if (radius) {
        let line = buckets.get(row);
        if (!line) {
          line = new Map();
          buckets.set(row, line);
        }
        const ids = line.get(col);
        if (ids) ids.push(match);
        else line.set(col, [match]);
      }
      seeds.push({ px, py, sites: [site] });
    } else seeds[match]!.sites.push(site);
  }
  const items = new Set<string>();
  let target_count = 0;
  const clusters = seeds.map(({ sites }) => {
    const uniqueItems = new Set<string>();
    for (const site of sites) {
      for (const target of site.targets) {
        uniqueItems.add(target.entity_id);
        items.add(target.entity_id);
        target_count++;
      }
    }
    return { anchor: sites[0]!.targets[0]!, sites, item_count: uniqueItems.size };
  });
  return { selected, clusters, site_count: visible.length, target_count, item_ids: [...items] };
}

/**
 * Build once when scope or either manifest changes. Invalid rows are excluded
 * from lookup and every count. A stale query or malformed viewport returns no hits.
 */
export function createSpatialIndex(space: SpatialSpace, input: SpatialSource): SpatialIndex {
  const sheet = { ...space };
  if (![sheet.dataset_id, sheet.build_id, sheet.frame_id, sheet.map_id].every(id)
    || !["lands_between", "underground", "realm_of_shadow"].includes(sheet.map_layer)
    || !Number.isSafeInteger(sheet.floor) || !pixels(sheet.width) || !pixels(sheet.height)) {
    throw new RangeError("Invalid map space");
  }
  const targets = admitted(sheet, input);
  const visible = siteGrid(sheet, targets);
  return {
    locate(scope, markerId) {
      return sameScope(scope, sheet) ? targets.get(markerId) ?? null : null;
    },
    query(view, routeIds) {
      if (!sameScope(view, sheet) || !validView(view)) {
        return { selected: null, clusters: [], site_count: 0, target_count: 0, item_ids: [] };
      }
      const target = view.selected_marker_id ? targets.get(view.selected_marker_id) : null;
      const selected = target && inView(view, target) && (!routeIds || routeIds.has(target.route_id)) ? target : null;
      return cluster(view, visible(view, selected, routeIds), selected);
    },
  };
}

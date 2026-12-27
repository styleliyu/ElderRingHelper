import { expect, it } from "vitest";
import {
  createSpatialIndex, type ItemRoute, type PointApproval, type PointMarker, type SpatialSource,
  type SpatialSpace, type SpatialViewport,
} from "./spatial";

const space: SpatialSpace = {
  dataset_id: "test", build_id: "build-1", map_id: "sheet", frame_id: "frame-1",
  map_layer: "lands_between", floor: 0, width: 1000, height: 1000,
};
const view: SpatialViewport = {
  ...space, left: 0, top: 0, right: 1000, bottom: 1000, width_px: 1000, height_px: 1000, radius_px: 10,
};
const empty = { clusters: [], selected: null, target_count: 0, site_count: 0, item_ids: [] };

function fixture(n: number, x = 10, y = 10, item = n, layer = space) {
  const entity = "er:weapon:" + item;
  const binding = {
    entity_id: entity, member_id: entity + ":member", acquisition_id: "source-" + n,
    route_id: n.toString(16).padStart(64, "0"), method: "chest" as const,
  };
  const route: ItemRoute = {
    dataset_id: layer.dataset_id, build_id: layer.build_id, ...binding,
    evidence_scope: "member", source_kind: "acquisition",
  };
  const point = { ...layer, ...binding, marker_id: "m-" + n, x, y };
  const marker: PointMarker = { ...point, role: "target", precision: "exact", verification: "verified" };
  const approval: PointApproval = {
    ...point, independent: true, decision: "approved", display_allowed: true,
    review_id: "review-" + n, authorization_id: "display-" + n,
  };
  return { marker, route, approval };
}

type Row = ReturnType<typeof fixture>;

function source(rows: Row[]): SpatialSource {
  return {
    markers: rows.map(row => row.marker), approvals: rows.map(row => row.approval),
    routes: rows.map(row => row.route),
  };
}

function index(...rows: Row[]) {
  return createSpatialIndex(space, source(rows));
}

it("requires three separately bound inputs and does not leak restricted rows into counts or selection", () => {
  const { marker, approval, route } = fixture(1);
  for (const missing of ["markers", "approvals", "routes"]) {
    const input = { markers: [{ ...marker, ...approval }], approvals: [approval], routes: [route], [missing]: [] };
    const idx = createSpatialIndex(space, input);
    expect(idx.query({ ...view, selected_marker_id: marker.marker_id })).toEqual(empty);
    expect(idx.locate(space, marker.marker_id)).toBeNull();
    expect(createSpatialIndex(space, { ...input, [missing]: null }).query(view)).toEqual(empty);
  }
});

const invalid: [keyof Row, Record<string, unknown>][] = [
  ["marker", { role: "reference" }], ["marker", { role: "entrance" }],
  ["marker", { precision: "range" }], ["marker", { verification: "pending" }],
  ["marker", { verification: "conflicted" }], ["marker", { frame_id: "old" }],
  ["marker", { map_layer: null }], ["marker", { floor: null }],
  ["approval", { decision: "revoked" }], ["approval", { independent: false }],
  ["approval", { display_allowed: false }], ["approval", { display_allowed: "true" }],
  ["approval", { review_id: "" }], ["approval", { authorization_id: "unknown" }],
  ["approval", { dataset_id: "other" }], ["approval", { build_id: "old" }],
  ["approval", { x: 11 }], ["approval", { y: 11 }], ["approval", { map_id: "other" }],
  ["approval", { floor: -1 }], ["approval", { marker_id: "elsewhere" }],
  ["approval", { route_id: "a".repeat(64) }], ["approval", { member_id: "er:weapon:3" }],
  ["route", { dataset_id: "other" }], ["route", { build_id: "old" }],
  ["route", { evidence_scope: "article" }], ["route", { source_kind: "place_link" }],
  ["route", { member_id: null }], ["route", { method: "pickup" }],
  ["route", { entity_id: "er:weapon:2" }], ["route", { acquisition_id: "different" }],
];

it.each(invalid)("excludes a malformed or stale %s %j", (field, changes) => {
  const row = fixture(1);
  Object.assign(row[field], changes);
  expect(index(row).query(view)).toEqual(empty);
});

it("rejects invalid values even when every input agrees", () => {
  for (const changes of [
    { x: NaN }, { y: Infinity }, { y: 1000 }, { x: 1000 }, { x: -1 }, { y: -0.1 }, { x: "10" },
    { marker_id: "" }, { entity_id: "er:npc:34" }, { member_id: "" }, { acquisition_id: null },
    { method: "enemy_drop" }, { method: "crafting" }, { route_id: "bogus" },
  ]) {
    const row = fixture(1);
    for (const record of Object.values(row)) Object.assign(record, changes);
    expect(index(row).query(view)).toEqual(empty);
  }
});

it.each(["goods", "protector", "accessory", "gem", "weapon"])("accepts er:%s data keys for items", family => {
  const row = fixture(1);
  for (const part of Object.values(row)) {
    Object.assign(part, { entity_id: "er:" + family + ":17", member_id: "er:" + family + ":18" });
  }
  expect(index(row).query(view).item_ids).toEqual(["er:" + family + ":17"]);
});

it.each(["npc", "location", "place", "character", "boss", "skill", "armor", "spell", "item"])(
  "blocks non-item and display-type keys such as er:%s even with a matching approval", family => {
    for (const key of ["entity_id", "member_id"]) {
      const row = fixture(1);
      for (const part of Object.values(row)) Object.assign(part, { [key]: "er:" + family + ":1" });
      expect(index(row).query(view)).toEqual(empty);
    }
  },
);

it("applies a route restriction before counting items, selecting an anchor or clustering", () => {
  const rows = [fixture(1), fixture(2), fixture(3, 19), fixture(4, 28)];
  const idx = index(...rows);
  expect(idx.query(view, new Set())).toEqual(empty);
  const allowed = new Set([rows[1]!.route.route_id, rows[3]!.route.route_id]);
  const result = idx.query({ ...view, selected_marker_id: "m-3" }, allowed);
  expect(result.selected).toBeNull();
  expect(result.item_ids).toEqual(["er:weapon:2", "er:weapon:4"]);
  expect(result.clusters.map(c => c.anchor.marker_id)).toEqual(["m-2", "m-4"]);
  expect(idx.query(view).target_count).toBe(4);
});

it("deduplicates exact repeats and quarantines conflicting records independently of input order", () => {
  const row = fixture(1);
  expect(index(row, fixture(1)).query(view).target_count).toBe(1);
  for (const field of ["marker", "route", "approval"] as const) {
    const ambiguous = fixture(1);
    Object.assign(ambiguous[field], { member_id: "er:weapon:other" });
    expect(index(row, ambiguous, row).query(view)).toEqual(empty);
    expect(index(ambiguous, row).query(view)).toEqual(empty);
  }
});

it("isolates world, layer, floor, coordinate frame and catalog both at admission and query time", () => {
  const other: Partial<SpatialSpace>[] = [
    { dataset_id: "other" }, { build_id: "other" }, { map_id: "other" }, { frame_id: "other" },
    { map_layer: "underground" }, { map_layer: "realm_of_shadow" }, { floor: -1 },
  ];
  const rows = other.map((patch, i) => fixture(i + 2, 10, 10, 1, { ...space, ...patch }));
  const idx = index(fixture(1), ...rows);
  expect(idx.query(view).target_count).toBe(1);
  for (const patch of other) {
    expect(idx.query({ ...view, ...patch, selected_marker_id: "m-1" })).toEqual(empty);
    expect(idx.locate({ ...space, ...patch }, "m-1")).toBeNull();
  }
  const below = { ...space, map_layer: "underground" as const, floor: -2 };
  const layers = createSpatialIndex(below, source([fixture(1), fixture(2, 10, 10, 2, below)]));
  expect(layers.query({ ...view, ...below }).item_ids).toEqual(["er:weapon:2"]);
});

it("rejects unknown spaces and malformed viewports without widening the query", () => {
  for (const patch of [{ floor: NaN }, { floor: 1.5 }, { map_id: "" }, { frame_id: "unknown" }, { width: 0 }]) {
    expect(() => createSpatialIndex({ ...space, ...patch }, source([]))).toThrow(RangeError);
  }
  const idx = index(fixture(1));
  for (const patch of [
    { left: Infinity }, { right: 0 }, { top: NaN }, { bottom: -1 }, { width_px: -5 },
    { height_px: 0 }, { radius_px: -1 }, { radius_px: Infinity },
  ]) expect(idx.query({ ...view, ...patch })).toEqual(empty);
});

it("uses half-open boundaries and recenters authorized offscreen markers without adding them to counts", () => {
  const idx = index(fixture(1, 0, 0), fixture(2, 500, 25), fixture(3, 500, 500), fixture(4, 499.5, 499.5));
  const left = { ...view, right: 500, bottom: 500, selected_marker_id: "m-2" };
  const right = { ...left, left: 500, right: 1100 };
  expect(idx.query(left).item_ids).toEqual(["er:weapon:1", "er:weapon:4"]);
  expect(idx.query(left).selected).toBeNull();
  expect(idx.locate(space, "m-2")).toMatchObject({ x: 500, y: 25 });
  expect(idx.query(right).item_ids).toEqual(["er:weapon:2"]);
  expect(idx.query({ ...view, left: -100, right: 0 })).toEqual(empty);
  expect(idx.query({ ...view, left: 1000, right: 2000 })).toEqual(empty);
});

it("clusters across bucket boundaries using Euclidean screen distance and changes with zoom", () => {
  const idx = index(fixture(1, 9, 9), fixture(2, 15, 17), fixture(3, 18, 18));
  // (6, 8) is exactly ten pixels away. (9, 9) is outside despite being close to the second site.
  expect(idx.query(view).clusters.map(c => c.sites.length)).toEqual([2, 1]);
  expect(idx.query({ ...view, height_px: 2000 }).clusters.map(c => c.sites.length)).toEqual([1, 2]);
  expect(idx.query({ ...view, width_px: 500, height_px: 500 }).clusters).toHaveLength(1);
  expect(idx.query({ ...view, width_px: 499.5, height_px: 499.5, radius_px: 5.5 }).clusters).toHaveLength(2);
  expect(idx.query({ ...view, radius_px: 0 }).clusters).toHaveLength(3);
});

it("keeps every route at one point, deduplicates items and honors the selected target without moving it", () => {
  const rows = [fixture(4, 16, 10, 1), fixture(2, 10, 10, 2), fixture(3, 10, 10, 1), fixture(1, 10, 10, 1)];
  const idx = index(...rows);
  const noSelection = idx.query(view);
  expect(noSelection.clusters[0]!.anchor.marker_id).toBe("m-1");
  const selected = idx.query({ ...view, selected_marker_id: "m-2" });
  expect(selected.selected).toBe(selected.clusters[0]!.anchor);
  expect(selected.selected).toMatchObject({ x: 10, y: 10, marker_id: "m-2" });
  expect(selected.item_ids).toEqual(["er:weapon:2", "er:weapon:1"]);
  expect(selected.site_count).toBe(2);
  expect(selected.target_count).toBe(4);
  expect(selected.clusters[0]!.item_count).toBe(2);
  expect(selected.clusters[0]!.sites[0]!.targets.map(t => t.marker_id)).toEqual(["m-2", "m-1", "m-3"]);
  expect(idx.query({ ...view, radius_px: 0 }).clusters.map(c => c.item_count)).toEqual([2, 1]);
  expect(idx.query(view)).toEqual(noSelection);
  expect(index(...rows.reverse()).query({ ...view, selected_marker_id: "m-2" })).toEqual(selected);
});

it("seeds a selected site first, even when a neighboring anchor would otherwise consume it", () => {
  const idx = index(fixture(1, 0, 0), fixture(2, 9, 0), fixture(3, 18, 0));
  expect(idx.query(view).clusters.map(c => c.anchor.x)).toEqual([0, 18]);
  const focused = idx.query({ ...view, selected_marker_id: "m-2" });
  expect(focused.clusters.map(c => c.anchor.x)).toEqual([9]);
  expect(focused.clusters[0]!.sites.map(s => s.x)).toEqual([9, 0, 18]);
  expect(idx.query({ ...view, selected_marker_id: "m-3" }).clusters.map(c => c.anchor.x)).toEqual([18, 0]);
});

it("projects only safe binding fields and does not retain mutable input objects", () => {
  const row = fixture(1);
  Object.assign(row.marker, { private_notes: "withheld" });
  const idx = index(row);
  const before = idx.query(view);
  Object.assign(row.marker, { x: 120 });
  Object.assign(row.approval, { decision: "revoked" });
  expect(idx.query(view)).toEqual(before);
  expect(index(row).query(view)).toEqual(empty);
  expect(JSON.stringify(before)).not.toMatch(/withheld|review_id|authorization_id/);
  expect(Object.isFrozen(before.clusters[0]!.anchor)).toBe(true);
});

it("matches a direct scan over inset, clipped and panned viewports with uneven pixel scales", () => {
  const rows = Array.from({ length: 1500 }, (_, i) => fixture(i, (i * 317) % 997, (i * 257) % 991));
  const idx = createSpatialIndex(space, source(rows));
  for (let i = 0; i < 30; i++) {
    const left = i * 53 % 1100 - 100;
    const top = i * 97 % 1100 - 50;
    const right = left + 370;
    const bottom = top + 310;
    const expected = rows.filter(({ marker: m }) => left <= m.x && m.x < right && top <= m.y && m.y < bottom);
    const selected_marker_id = expected.at(-1)?.marker.marker_id;
    const result = idx.query({
      ...view, left, right, top, bottom, width_px: 240, height_px: 372, selected_marker_id,
    });
    const hits = result.clusters.flatMap(c => c.sites.flatMap(s => s.targets.map(t => t.marker_id)));
    expect(hits.sort()).toEqual(expected.map(r => r.marker.marker_id).sort());
    expect(result.clusters[0]?.anchor.marker_id).toBe(selected_marker_id);
    const withinRadius = result.clusters.every(c => c.sites.every(s =>
      Math.hypot((s.x - c.anchor.x) * 240 / 370, (s.y - c.anchor.y) * 372 / 310) <= view.radius_px + 1e-9));
    expect(withinRadius).toBe(true);
  }
});

it("keeps a dense 40,000-site sheet complete and filters a small subview exactly", () => {
  const rows = Array.from({ length: 40_000 }, (_, i) => fixture(i, i % 200, Math.floor(i / 200), i % 50));
  const idx = createSpatialIndex(space, source(rows));
  const dense = idx.query({ ...view, width_px: 32, height_px: 32, selected_marker_id: "m-39999" });
  expect(dense.target_count).toBe(40_000);
  expect(dense.clusters).toHaveLength(1);
  expect(dense.clusters[0]!.anchor.marker_id).toBe("m-39999");
  expect(dense.clusters[0]!.sites).toHaveLength(40_000);
  expect(dense.item_ids).toHaveLength(50);
  const zoom = idx.query({ ...view, left: 50, top: 50, right: 60, bottom: 60 });
  expect(zoom.site_count).toBe(100);
  expect(zoom.clusters).toHaveLength(100);
  expect(zoom.item_ids).toHaveLength(10);
});

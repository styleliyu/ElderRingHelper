import { describe, expect, it, vi } from "vitest";
import { graceForPlace } from "./grace-lookup";
import type { GraceGroup, MapGraces } from "./map-routes";
import type { EntryIdentity } from "./types";

const location: EntryIdentity = {
  entity_id: "er:place:1", entity_type: "location", subcategory: "grace", detail_kind: "location",
  name_zh: "女王闺阁", name_en: "Queen’s Bedchamber", aliases: [], is_dlc: false, availability: "available",
};
const reference: GraceGroup = {
  id: "a".repeat(64), name: "女王闺阁（灰城）", name_en: "Queen’s Bedchamber (Ashen Capital)",
  entity_id: location.entity_id, identity: "entity", total: 1, article_total: 1, methods: { pickup: 1 },
  entity_types: { weapon: 1 }, scopes: { base: 1 }, distance_min_m: 30, distance_max_m: 30, distance_total: 1,
};
const page: MapGraces = {
  dataset_id: "eldenring", build_id: "edition", availability: "available", marker_status: "no_verified_positions",
  next_cursor: null, total: 1, article_total: 1, route_total: 1, entity_types: { weapon: 1 },
  scopes: { base: 1 }, items: [reference],
};

function read(response: Partial<MapGraces> = {}, entry = location) {
  const controller = new AbortController();
  const request = vi.fn<Parameters<typeof graceForPlace>[0]>().mockResolvedValue({ ...page, ...response });
  return { controller, request, result: graceForPlace(request, entry, "edition", controller.signal) };
}

describe("the nearby link on a Site of Grace article", () => {
  it("uses only the exact same-edition entity even if the search also returns a namesake", async () => {
    const other = { ...reference, id: "b".repeat(64), name: location.name_zh!, entity_id: "er:place:2" };
    const { result, request } = read({ total: 2, items: [other, reference] });
    expect(await result).toBe(reference);
    expect(Object.fromEntries(request.mock.calls[0]![1])).toEqual({ q: "女王闺阁", limit: "50" });
  });

  it("rejects text references, multiple groups for one place, an incomplete page and version drift", async () => {
    const cases: Partial<MapGraces>[] = [
      { items: [{ ...reference, identity: "text", entity_id: null }] },
      { items: [reference, { ...reference, id: "f".repeat(64) }] },
      { next_cursor: "later" }, { dataset_id: "other" }, { build_id: "stale" }, { availability: "no_data" },
    ];
    for (const response of cases) expect(await read(response).result).toBeUndefined();
  });

  it("ignores late responses and never searches for non-location articles", async () => {
    const { controller, result } = read();
    controller.abort();
    expect(await result).toBeUndefined();
    const other = read({}, { ...location, entity_type: "weapon" });
    expect(await other.result).toBeUndefined();
    expect(other.request).not.toHaveBeenCalled();
  });
});

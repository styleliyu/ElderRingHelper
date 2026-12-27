import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { MapRoutes, RouteClue } from "../api/map-routes";
import { setLocale } from "../i18n";
import { testMap } from "../map/atlas-fixture.test-support";
import { acquisitionMapLink } from "./acquisition-map";

const id = "er:place:10000", item = "er:weapon:20", build = testMap.build_id;
const point = {
  entity_id: id, entity_type: "location", kind: "place", name: "测试城", name_en: null, scope: "base",
  region: null, layer: "M01", x: 100, y: 250, route_total: 0,
};
const sites = (...items: unknown[]) => ({
  dataset_id: "eldenring", build_id: build, availability: items.length ? "available" : "empty", total: items.length, items,
});
const empty: MapRoutes = {
  dataset_id: "eldenring", build_id: build, availability: "empty", marker_status: "no_verified_positions",
  total: 0, article_total: 0, next_cursor: null, regions: [], methods: {}, entity_types: {}, scopes: {}, items: [],
};

function setup(datasetId = "eldenring") {
  const api = new ApiClient({ datasetId, mode: "fixture" });
  const routes = vi.spyOn(api, "mapPage").mockResolvedValue({ ...empty, dataset_id: datasetId });
  const world = vi.spyOn(api, "worldData").mockImplementation(async endpoint => endpoint === "basemap" ? testMap : sites(point));
  const controller = new AbortController();
  const open = (target = id, place = true) =>
    acquisitionMapLink(api, build, target, place, place ? null : document.createElement("section"), controller.signal);
  return { api, routes, world, open, controller };
}
afterEach(() => {
  vi.restoreAllMocks();
  setLocale("zh", false);
});

it("links a same-edition landmark when the place has no structured items", async () => {
  const { open, world, routes, controller } = setup();
  const link = await open();
  expect(link?.textContent).toBe("在地图上查看");
  expect(link?.hash).toBe("#/map?place_id=er%3Aplace%3A10000");
  expect(link?.classList.contains("acquisition-map-link")).toBe(true);
  expect(String(routes.mock.calls[0]![1])).toBe("place_id=er%3Aplace%3A10000&limit=1");
  expect(world.mock.calls.map(([endpoint, params, signal]) => [endpoint, Object.fromEntries(params), signal])).toEqual([
    ["basemap", {}, controller.signal], ["landmarks", { place_id: id, entity_type: "location" }, controller.signal],
  ]);
  setLocale("en", false);
  expect((await open())?.textContent).toBe("View on map");
});

it("requires the requested place on an available sheet of the same library and edition", async () => {
  const { open, world } = setup();
  for (const response of [
    sites(), sites({ ...point, entity_id: "er:place:20" }), sites(point, { ...point, entity_id: "er:place:20" }),
    sites({ ...point, kind: "item_reference", entity_type: "weapon" }), sites({ ...point, entity_type: "npc" }),
    sites({ ...point, named_only: true, named_references: [
      { member_id: item, acquisition_id: "acq:1", route_id: "a".repeat(64), name: "剑", name_en: null },
    ] }),
    sites({ ...point, kind: "grace", grace_id: "f".repeat(64), route_total: 1 }),
    sites({ ...point, layer: "M02" }), sites({ ...point, x: testMap.layers[1]!.width }),
    { ...sites(point), dataset_id: "convergence" }, { ...sites(point), build_id: "other" },
  ]) {
    world.mockResolvedValueOnce(testMap).mockResolvedValueOnce(response);
    expect(await open(), JSON.stringify(response)).toBeUndefined();
  }
  world.mockResolvedValueOnce({ ...testMap, build_id: "other" });
  expect(await open()).toBeUndefined();
  world.mockRejectedValueOnce(new Error("unavailable"));
  expect(await open()).toBeUndefined();
});

it("does not probe landmarks without an eligible empty vanilla place result", async () => {
  const { api, routes, world, open, controller } = setup();
  routes.mockResolvedValueOnce({ ...empty, availability: "no_data" }).mockResolvedValueOnce({ ...empty, build_id: "old" });
  expect(await open()).toBeUndefined();
  expect(await open()).toBeUndefined();
  expect(await open("er:npc:1")).toBeUndefined();
  expect(await open(item, false)).toBeUndefined();
  expect(await acquisitionMapLink({ datasetId: api.datasetId, mapPage: api.mapPage }, build, id, true, null,
    controller.signal)).toBeUndefined();
  expect(world).not.toHaveBeenCalled();
});

it.each(["cancel", "switch"])("discards late landmarks after %s", async action => {
  const { api, controller, open, world } = setup();
  world.mockResolvedValueOnce(testMap).mockImplementationOnce(async () => {
    if (action === "cancel") controller.abort();
    else api.setDataset("convergence");
    return sites(point);
  });
  expect(await open()).toBeUndefined();
});

it.each(["eldenring", "convergence", "the-hollow-throne"])("keeps %s item navigation independent of tiles", async dataset => {
  const { open, routes, world } = setup(dataset);
  const mod = dataset !== "eldenring";
  const row: RouteClue = {
    route_id: "1".repeat(64), acquisition_id: "acq:1", entity_id: item, member_id: item, name: "剑", name_en: null,
    entity_type: "weapon", scope: "unknown", method: dataset === "the-hollow-throne" ? "author_guide" : "unknown",
    source_kind: "acquisition", evidence_scope: "member", has_conditions: null, region_status: "missing",
    region: null, region_id: null, region_zh: null, location: null, location_zh: null, source_entity_id: null,
    precision: mod ? "unknown" : "place", place_id: mod ? null : id,
  };
  routes.mockResolvedValue({ ...empty, dataset_id: dataset, availability: "available", total: 1, article_total: 1,
    items: [row], methods: { [row.method]: 1 }, scopes: { unknown: 1 }, entity_types: { weapon: 1 } });
  expect((await open())?.textContent).toBe(mod ? undefined : "此地的物品");
  const link = await open(item, false);
  expect(link?.textContent).toBe(mod ? "查看获取指引" : "按地点查看线索");
  expect(link?.hash).toBe("#/map?entity_id=er%3Aweapon%3A20");
  expect(world).not.toHaveBeenCalled();
});

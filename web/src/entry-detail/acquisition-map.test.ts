import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { GraceReference, MapRoutes, RouteClue } from "../api/map-routes";
import { setLocale } from "../i18n";
import { testMap } from "../map/atlas-fixture.test-support";
import { acquisitionMapLink } from "./acquisition-map";
import { renderPublicAcquisitionSection, revealAcquisition } from "./acquisition-view";
import { renderDetailSection } from "./registry";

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

const grace: GraceReference = {
  id: "a".repeat(64), name: "西门遗迹", name_en: "Gate - West", entity_id: id,
  identity: "entity", source: "nearest_grace", distances_m: [120],
};
const pickup: RouteClue = {
  route_id: "2".repeat(64), acquisition_id: "er-ap:13:24:er:weapon:20", entity_id: item, member_id: item,
  name: "剑", name_en: "Sword", entity_type: "weapon", scope: "base", method: "pickup",
  source_kind: "acquisition", evidence_scope: "member", has_conditions: null, region_status: "derived",
  region: "Test", region_id: null, region_zh: "测试区", location: "near Gate - West", location_zh: "西门遗迹附近",
  precision: "text", place_id: null, source_entity_id: null, grace_refs: [grace],
};
const record = {
  acquisition_id: pickup.acquisition_id!, acquisition_type: "pickup", region: "Test", region_zh: "测试区",
  location: "Test :: Sword - near Gate - West", location_zh: null,
};
function acquisitionCards(records: unknown[]) {
  return renderPublicAcquisitionSection({
    kind: "acquisition", availability: "available", context: { context: "shared" }, source_refs: [], data: { records },
  }, "eldenring");
}
function routePage(...items: RouteClue[]): MapRoutes {
  return { ...empty, availability: "available", total: items.length, article_total: 1, items };
}

const place: RouteClue = {
  ...pickup, acquisition_id: null, member_id: null, source_kind: "place_link", evidence_scope: "article",
  precision: "place", place_id: id, location: "Test Castle", location_zh: "测试城", grace_refs: [],
};

function relatedSection() {
  const section = acquisitionCards([record, { ...record, acquisition_id: "event:2", acquisition_type: "chest" }]);
  const geography = renderDetailSection({
    kind: "geography", availability: "partial", context: { context: "shared" }, source_refs: [],
    data: { links: [{ entity_id: id, relation: "location", name: "测试城" }] },
  }, { entity_id: item, entity_type: "weapon", subcategory: "weapon", detail_kind: "weapon",
    aliases: [], is_dlc: false, availability: "available" });
  section.append(geography.querySelector("details")!);
  return section;
}

it("uses the same article's matching place links without replacing the focused link or acquisition cards", async () => {
  setLocale("en", false);
  const { api, routes, controller } = setup();
  const section = relatedSection();
  document.body.append(section);
  const link = section.querySelector<HTMLAnchorElement>('[data-relation="location"] a')!;
  link.focus();
  routes.mockResolvedValueOnce(routePage(pickup, place, { ...place, method: "chest" }));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(link.textContent).toBe("Test Castle");
  expect(link.getAttribute("href")).toBe("#/entry/er%3Aplace%3A10000");
  expect(document.activeElement).toBe(link);
  expect([...section.querySelectorAll<HTMLElement>(".acquisition-card")].map(card => card.dataset.acquisitionId))
    .toEqual([record.acquisition_id, "event:2"]);
  expect(routes).toHaveBeenCalledTimes(1);
  controller.abort();
});

it("keeps the original location label without unambiguous, matching English place evidence", async () => {
  const { api, routes, controller } = setup();
  setLocale("en", false);
  const section = relatedSection();
  const link = section.querySelector('[data-relation="location"] a')!;
  for (const page of [
    routePage(pickup), routePage({ ...place, entity_id: "er:weapon:21" }),
    routePage({ ...place, place_id: "er:place:2" }), routePage({ ...place, location_zh: "另一座城" }),
    routePage(place, { ...place, location: "Other Castle" }), { ...routePage(place), build_id: "old" },
  ]) {
    routes.mockResolvedValueOnce(page);
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(link.textContent).toBe("测试城");
  }
  routes.mockResolvedValueOnce(routePage(place));
  const pending = acquisitionMapLink(api, build, item, false, section, controller.signal);
  setLocale("zh", false);
  await pending;
  expect(link.textContent).toBe("测试城");
  controller.abort();
});

it("uses the existing route translation on the matching card without replacing its English source", async () => {
  const { api, routes, world, controller } = setup();
  const section = acquisitionCards([record]);
  const line = section.querySelector(".acquisition-card > p")!;
  expect(line.textContent).toBe("测试区 · Gate - West 附近");
  routes.mockResolvedValueOnce(routePage(pickup));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(line.textContent).toBe("测试区 · 西门遗迹附近");
  expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · near Gate - West");
  expect(section.querySelector(".acquisition-location-links a")?.getAttribute("href")).toBe("#/map?grace_id=" + grace.id);
  expect(routes).toHaveBeenCalledTimes(1);
  expect(world).not.toHaveBeenCalled();
  controller.abort();
});

it.each(["zh", "en"] as const)("links each nearby grace from a plain disclosure (%s)", async locale => {
  setLocale(locale, false);
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  const refs = ["a", "b", "c"].map(letter => ({
    ...grace, id: letter.repeat(64), name: "西门" + letter, name_en: "Gate " + letter,
  }));
  routes.mockResolvedValueOnce(routePage({ ...pickup, grace_refs: refs }));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  const more = section.querySelector(".acquisition-location-links details")!;
  expect(more.querySelector("summary")?.textContent).toBe(
    locale === "zh" ? "按赐福查找附近物品" : "Find nearby items by Site of Grace",
  );
  expect([...more.querySelectorAll("a")].map(a => [a.textContent, a.hash])).toEqual(
    refs.map(ref => [locale === "zh" ? ref.name : ref.name_en, "#/map?grace_id=" + ref.id]),
  );
  controller.abort();
});

it("retains the original occurrence and vicinity on a lazily revealed chest", async () => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([
    ...Array.from({ length: 6 }, (_, n) => ({ acquisition_type: "pickup", location: `Other ${n}` })),
    { ...record, acquisition_type: "chest", location: "Test :: Sword - around Gate - West (3)" },
  ]);
  routes.mockResolvedValueOnce(routePage({
    ...pickup, method: "chest", location: "around Gate - West (3)", location_zh: "西门遗迹周边（第 3 处）",
  }));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  const card = revealAcquisition(section, record.acquisition_id)!;
  await Promise.resolve();
  expect(card.querySelector("p")?.textContent).toBe("测试区 · 西门遗迹周边（第 3 处）");
  expect(card.querySelector(".acquisition-original")?.textContent).toContain("around Gate - West (3)");
  controller.abort();
});

it("leaves existing translations, qualifiers, ambiguous matches and different evidence untouched", async () => {
  const { api, routes } = setup();
  const ref = pickup.grace_refs![0]!;
  const unsafe: Partial<RouteClue>[] = [
    { member_id: "er:weapon:21" }, { entity_id: "er:weapon:21" }, { method: "chest" }, { evidence_scope: "article" },
    { acquisition_id: "er-ap:14:24:er:weapon:20" }, { location: "near Other" }, { location_zh: null },
    { location_zh: "位于西门遗迹" }, { grace_refs: [] }, { grace_refs: [ref, { ...ref, id: "b".repeat(64) }] },
    { grace_refs: [{ ...ref, name_en: "Other" }] }, { grace_refs: [{ ...ref, identity: "text", entity_id: null }] },
  ];
  const cases: [unknown[], MapRoutes][] = [
    [[{ ...record, location_zh: "西门遗迹二楼的房间" }], routePage(pickup)],
    [[{ ...record, location: record.location + " - upper floor" }], routePage({ ...pickup, location: pickup.location + " - upper floor" })],
    [[{ ...record, location: record.location + " (3)" }], routePage({ ...pickup, location: pickup.location + " (3)" })],
    [[record, record], routePage(pickup)], [[record], routePage(pickup, pickup)],
    [[record], { ...routePage(pickup), build_id: "old" }], [[record], { ...routePage(pickup), dataset_id: "convergence" }],
  ];
  for (const change of unsafe) cases.push([[record], routePage({ ...pickup, ...change })]);
  for (const [records, data] of cases) {
    const section = acquisitionCards(records);
    const before = () => [...section.querySelectorAll(".acquisition-card > p")].map(p => p.textContent);
    const initial = before();
    routes.mockResolvedValueOnce(data);
    const controller = new AbortController();
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(before(), JSON.stringify(data.items)).toEqual(initial);
    controller.abort();
  }
});

it("does not inject a Chinese place after a switch to English", async () => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  routes.mockResolvedValue(routePage(pickup));
  const pending = acquisitionMapLink(api, build, item, false, section, controller.signal);
  setLocale("en", false);
  await pending;
  expect(section.querySelector(".acquisition-card > p")?.textContent).toBe("测试区 · Gate - West 附近");
  const english = acquisitionCards([record]);
  await acquisitionMapLink(api, build, item, false, english, controller.signal);
  expect(english.querySelector(".acquisition-card > p")?.textContent).toBe("Test · near Gate - West");
  controller.abort();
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

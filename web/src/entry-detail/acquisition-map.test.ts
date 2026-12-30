import { afterEach, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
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

function mapHash(control?: HTMLElement) {
  expect(control).toBeInstanceOf(HTMLAnchorElement);
  return (control as HTMLAnchorElement).hash;
}

it.each([true, false])("retries the first map request in place without overriding the player's focus (%s)", async keepFocus => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  document.body.append(section);
  const card = section.querySelector(".acquisition-card")!;
  const clue = section.querySelector("details")!;
  clue.open = true;
  routes.mockRejectedValueOnce(new ApiClientError("offline", "network"))
    .mockRejectedValueOnce(new ApiClientError("maintenance", "http", 503))
    .mockResolvedValueOnce(routePage(pickup));
  const retry = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(retry).toBeInstanceOf(HTMLButtonElement);
  section.prepend(retry!);
  expect(retry!.textContent).toBe("重试地点");
  expect(retry!.title).toBe("重试地点线索");
  retry!.focus();
  retry!.click();
  retry!.click();
  expect(routes).toHaveBeenCalledTimes(2);
  expect(retry!.getAttribute("aria-busy")).toBe("true");
  await vi.waitFor(() => expect(retry!.hasAttribute("aria-busy")).toBe(false));
  expect(retry!.textContent).toBe("重试地点");
  expect(retry!.title).toBe("重试地点线索");
  expect(document.activeElement).toBe(retry);
  retry!.click();
  const summary = clue.querySelector("summary")!;
  if (!keepFocus) summary.focus();
  await vi.waitFor(() => expect(section.querySelector(".acquisition-map-link")).not.toBeNull());
  const link = section.querySelector<HTMLAnchorElement>(".acquisition-map-link")!;
  expect(mapHash(link)).toContain("entity_id=");
  expect(link.textContent).toBe("地点线索");
  expect(link.title).toBe("按地点查看线索");
  expect(document.activeElement).toBe(keepFocus ? link : summary);
  expect(retry!.isConnected).toBe(false);
  expect(routes).toHaveBeenCalledTimes(3);
  expect(section.querySelector(".acquisition-card")).toBe(card);
  expect(clue.open).toBe(true);
  expect(card.textContent).toContain("西门遗迹附近");
  controller.abort();
  section.remove();
});

it("preserves the retry destination in a narrow English toolbar", async () => {
  setLocale("en", false);
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  document.body.append(section);
  routes.mockRejectedValueOnce(new ApiClientError("offline", "network")).mockResolvedValueOnce(routePage(pickup));
  const retry = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(retry).toBeInstanceOf(HTMLButtonElement);
  expect(retry?.textContent).toBe("Retry");
  expect(retry?.title).toBe("Retry locations");
  section.prepend(retry!);
  retry!.focus();
  retry!.click();
  expect(retry?.textContent).toBe("Retrying");
  expect(retry?.getAttribute("aria-busy")).toBe("true");
  await vi.waitFor(() => expect(retry!.isConnected).toBe(false));
  expect(document.activeElement?.textContent).toBe("Locations");
  controller.abort();
  section.remove();
});

it("offers no retry for a denied request, cancelled read or a new library", async () => {
  for (const reason of ["denied", "cancel", "switch"]) {
    const { api, open, routes, controller } = setup();
    routes.mockImplementationOnce(async () => {
      if (reason === "denied") throw new ApiClientError("denied", "http", 403);
      if (reason === "cancel") controller.abort();
      else api.setDataset("convergence");
      throw new ApiClientError("cancelled", "timeout");
    });
    expect(await open()).toBeUndefined();
    expect(routes).toHaveBeenCalledOnce();
  }
});

it("removes the map retry action on an empty result without inventing a link", async () => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  document.body.append(section);
  const card = section.querySelector(".acquisition-card");
  routes.mockRejectedValueOnce(new ApiClientError("slow", "timeout"));
  const retry = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(retry).toBeInstanceOf(HTMLButtonElement);
  section.prepend(retry!);
  retry!.click();
  await vi.waitFor(() => expect(retry!.isConnected).toBe(false));
  expect(section.querySelector(".acquisition-map-link, .acquisition-map-retry")).toBeNull();
  expect(section.querySelector(".acquisition-card")).toBe(card);
  controller.abort();
  section.remove();
});

it("stops paging when access changes while keeping the previously verified source", async () => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record, { ...record, acquisition_id: "er-ap:13:25:" + item }]);
  document.body.append(section);
  const details = section.querySelectorAll("details")[1]!;
  details.open = true;
  routes.mockResolvedValueOnce({ ...routePage(pickup), total: 2, next_cursor: "next" })
    .mockRejectedValueOnce(new ApiClientError("slow", "http", 429))
    .mockRejectedValueOnce(new ApiClientError("denied", "http", 403));
  const jump = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  section.prepend(jump!);
  const action = () => section.querySelector<HTMLButtonElement>(".acquisition-map-retry");
  await vi.waitFor(() => expect(action()).not.toBeNull());
  action()!.focus();
  action()!.click();
  await vi.waitFor(() => expect(action()).toBeNull());
  expect(document.activeElement).toBe(jump);
  details.dispatchEvent(new Event("toggle"));
  expect(routes).toHaveBeenCalledTimes(3);
  expect(section.querySelector(".acquisition-location-links a")?.getAttribute("href")).toContain(pickup.route_id);
  expect(details.open).toBe(true);
  expect(details.querySelector(".acquisition-location-links")).toBeNull();
  controller.abort();
  section.remove();
});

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
  const details = section.querySelector<HTMLDetailsElement>(".acquisition-details")!;
  details.open = true;
  expect(line.textContent).toBe("测试区 · Gate - West 附近");
  routes.mockResolvedValueOnce(routePage(pickup));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(line.textContent).toBe("测试区 · 西门遗迹附近");
  expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · near Gate - West");
  expect(section.querySelector(".acquisition-location-links a")?.getAttribute("href")).toBe("#/map?grace_id=" + grace.id);
  expect(section.querySelectorAll(".acquisition-card > details")).toHaveLength(1);
  expect(details.querySelector(".acquisition-location-links")).toBeTruthy();
  expect(details.open).toBe(true);
  expect(routes).toHaveBeenCalledTimes(1);
  expect(world).not.toHaveBeenCalled();
  controller.abort();
});

it.each(["Gate - West (Gate - West)", "Gate - West (Other area)"])(
  "uses a single place name only for the exact same area and grace (%s)", async name_en => {
    const { api, routes, controller } = setup();
    const section = acquisitionCards([{ ...record, region_zh: grace.name }]);
    routes.mockResolvedValueOnce(routePage({ ...pickup, region_zh: grace.name, grace_refs: [{ ...grace, name_en }] }));
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(section.querySelector(".acquisition-card > p")?.textContent).toBe(
      name_en.includes("Other area") ? "西门遗迹 · Gate - West 附近" : "西门遗迹附近",
    );
    expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · near Gate - West");
    controller.abort();
  },
);

it("retains the item's wider region when the landmark repeats its name in English", async () => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  routes.mockResolvedValueOnce(routePage({ ...pickup, grace_refs: [{ ...grace, name_en: "Gate - West (Gate - West)" }] }));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(section.querySelector(".acquisition-card > p")?.textContent).toBe("测试区 · 西门遗迹附近");
  controller.abort();
});

it.each(["Test", "Test Peninsula", "Test, Royal Capital", "Capital, Test"])(
  "uses a disambiguated Site of Grace only with matching names and area (%s)", async area => {
    const { api, routes, controller } = setup();
    const site = { ...grace, name: "西门遗迹（测试区）", name_en: `Gate - West (${area})` };
    const row = { ...pickup, location: "near Gate - West (3)", location_zh: "西门遗迹附近（第 3 处）", grace_refs: [site] };
    const section = acquisitionCards([{ ...record, location: record.location + " (3)" }]);
    routes.mockResolvedValueOnce(routePage(row));
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(section.querySelector(".acquisition-card > p")?.textContent).toBe("测试区 · 西门遗迹附近（第 3 处）");
    expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · near Gate - West (3)");
    expect(section.querySelector(".acquisition-location-links a")?.textContent).toContain("西门遗迹（测试区）");
    expect(routes).toHaveBeenCalledTimes(1);
    controller.abort();
  },
);

it.each(["derived", "unconfirmed", "missing"] as const)(
  "requires a trustworthy matching area when the original has no Chinese region (%s)", async region_status => {
    const { api, routes, controller } = setup();
    const site = { ...grace, name: "西门遗迹（测试区）", name_en: "Gate - West (Capital, Test)" };
    const section = acquisitionCards([{ ...record, region_zh: null }]);
    routes.mockResolvedValueOnce(routePage({ ...pickup, region_status, grace_refs: [site] }));
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(section.querySelector(".acquisition-card > p")?.textContent).toBe(
      region_status === "derived" ? "测试区 · 西门遗迹附近" : "Test · Gate - West 附近",
    );
    expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · near Gate - West");
    controller.abort();
  },
);

it("rejects qualifiers for a different area, marker, language or ordinal", async () => {
  const { api, routes, controller } = setup();
  const site = { ...grace, name: "西门遗迹（测试区）", name_en: "Gate - West (Test, Royal Capital)" };
  const section = acquisitionCards([record]);
  for (const change of [
    { region: "Other" }, { region_zh: "另一区" }, { location_zh: "西门遗迹附近（第 1 处）" },
    { grace_refs: [{ ...site, name: "西门遗迹（另一区）" }] },
    { grace_refs: [{ ...site, name_en: "Gate - West (Other)" }] },
    { grace_refs: [{ ...site, name_en: "Gate - West (Testing)" }] },
    { grace_refs: [{ ...site, name_en: "Gate - North (Test)" }] },
  ]) {
    const card = acquisitionCards([record]);
    routes.mockResolvedValueOnce(routePage({ ...pickup, grace_refs: [site], ...change }));
    await acquisitionMapLink(api, build, item, false, card, controller.signal);
    expect(card.querySelector(".acquisition-card > p")?.textContent).toBe(section.querySelector(".acquisition-card > p")?.textContent);
  }
  controller.abort();
});

it("keeps earlier clues interactive and resumes a failed map page once at the same cursor", async () => {
  const { api, routes, controller } = setup();
  const last = { ...pickup, route_id: "3".repeat(64), acquisition_id: "er-ap:13:25:" + item };
  const section = acquisitionCards([record, { ...record, acquisition_id: last.acquisition_id }]);
  section.querySelectorAll("details")[1]!.open = true;
  document.body.append(section);
  let finish!: (data: MapRoutes) => void;
  routes.mockResolvedValueOnce({ ...routePage(pickup), total: 3, next_cursor: "page2" })
    .mockResolvedValueOnce({ ...routePage(place), total: 3, next_cursor: "page3" })
    .mockRejectedValueOnce(new Error("offline"))
    .mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
  const jump = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  section.prepend(jump!);
  const first = section.querySelector(".acquisition-card")!;
  const details = first.querySelector("details")!;
  details.open = true;
  const link = first.querySelector(".acquisition-location-links a");
  expect(link?.getAttribute("href")).toContain(pickup.route_id);
  const retry = () => section.querySelector<HTMLButtonElement>(".acquisition-map-retry");
  await vi.waitFor(() => expect(retry()?.textContent).toContain("重试"));
  retry()!.focus();
  retry()!.click();
  retry()!.click();
  expect(retry()?.getAttribute("aria-busy")).toBe("true");
  expect(routes.mock.calls.map(([, q]) => q.get("cursor"))).toEqual([null, "page2", "page3", "page3"]);
  for (const [, query, signal] of routes.mock.calls) {
    expect(query.get("entity_id")).toBe(item);
    expect(query.get("limit")).toBe("50");
    expect(signal).toBe(controller.signal);
  }
  finish({ ...routePage(last), total: 3 });
  await vi.waitFor(() => expect(retry()).toBeNull());
  expect(document.activeElement).toBe(jump);
  expect(first.querySelector(".acquisition-location-links a")).toBe(link);
  expect(details.open).toBe(true);
  const links = [...section.querySelectorAll(".acquisition-location-links a")].map(a => a.getAttribute("href"));
  expect(links).toEqual([pickup, last].flatMap(row => ["#/map?route_id=" + row.route_id, "#/map?grace_id=" + grace.id]));
  expect(section.querySelectorAll(".acquisition-card > details")).toHaveLength(2);
  controller.abort();
  section.remove();
});

it.each(["build", "dataset", "cursor", "total", "abort"])("rejects a mismatched or interrupted map continuation (%s)", async reason => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record]);
  section.querySelector(".acquisition-card")!.classList.add("acquisition-card--target");
  let finish!: (data: MapRoutes) => void;
  routes.mockResolvedValueOnce({ ...routePage(place), total: 2, next_cursor: "later" })
    .mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
  const jump = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(mapHash(jump)).toContain("entity_id=");
  const next = { ...routePage(pickup), total: 2 };
  if (reason === "build") next.build_id = "other";
  if (reason === "dataset") next.dataset_id = "convergence";
  if (reason === "cursor") next.next_cursor = "later";
  if (reason === "total") next.total = 1;
  if (reason === "abort") controller.abort();
  finish(next);
  await Promise.resolve();
  await Promise.resolve();
  expect(section.querySelector(".acquisition-location-links")).toBeNull();
  expect(section.querySelector(".acquisition-card > p")?.textContent).toBe("测试区 · Gate - West 附近");
  if (reason === "abort") expect(section.querySelector(".acquisition-map-retry")).toBeNull();
  else await vi.waitFor(() => expect(section.querySelector(".acquisition-map-retry")).toBeTruthy());
  controller.abort();
});

it.each([false, true])("keeps a late-page retry reachable after filtering away its target (%s)", async filterAway => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([
    ...Array.from({ length: 6 }, (_, i) => ({ acquisition_type: "chest", location: "Chest " + i })),
    record,
  ]);
  document.body.append(section);
  const card = revealAcquisition(section, record.acquisition_id)!;
  card.classList.add("acquisition-card--target");
  routes.mockResolvedValueOnce({ ...routePage(place), total: 2, next_cursor: "later" })
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValueOnce({ ...routePage(pickup), total: 2 });
  const jump = await acquisitionMapLink(api, build, item, false, section, controller.signal);
  section.prepend(jump!);
  await vi.waitFor(() => expect(card.querySelector(".acquisition-map-retry")).toBeTruthy());
  const retry = card.querySelector<HTMLButtonElement>(".acquisition-map-retry")!;
  if (filterAway) {
    const select = section.querySelector("select")!;
    select.value = "chest";
    select.dispatchEvent(new Event("change"));
    await vi.waitFor(() => expect(retry.isConnected).toBe(true));
    expect(card.isConnected).toBe(false);
  }
  retry.focus();
  retry.click();
  await vi.waitFor(() => expect(retry.isConnected).toBe(false));
  expect(document.activeElement).toBe(filterAway ? jump : card.querySelector(".acquisition-details > summary"));
  expect(revealAcquisition(section, record.acquisition_id)).toBe(card);
  await vi.waitFor(() => expect(card.querySelector(".acquisition-location-links a")?.getAttribute("href")).toContain(pickup.route_id));
  controller.abort();
  section.remove();
});

it("withdraws an ambiguous location if a second page repeats the record with another route", async () => {
  const { api, routes, controller } = setup();
  const section = acquisitionCards([record, { ...record, acquisition_id: "er-ap:13:25:" + item }]);
  section.querySelectorAll("details")[1]!.open = true;
  routes.mockResolvedValueOnce({ ...routePage(pickup), total: 2, next_cursor: "later" })
    .mockResolvedValueOnce({ ...routePage({ ...pickup, route_id: "4".repeat(64) }), total: 2 });
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  await vi.waitFor(() => expect(section.querySelector(".acquisition-location-links")).toBeNull());
  expect(section.querySelector(".acquisition-card > p")?.textContent).toBe("测试区 · Gate - West 附近");
  expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · near Gate - West");
  controller.abort();
});

it("requests later pages only for a revealed source and stops as soon as that record is present", async () => {
  const { api, routes, controller } = setup();
  const last = { ...pickup, route_id: "3".repeat(64), acquisition_id: "er-ap:13:25:" + item };
  const section = acquisitionCards([record, { ...record, acquisition_id: last.acquisition_id }]);
  const [first, second] = section.querySelectorAll("details");
  routes.mockResolvedValueOnce({ ...routePage(place), total: 3, next_cursor: "second" })
    .mockResolvedValueOnce({ ...routePage(pickup), total: 3, next_cursor: "third" })
    .mockResolvedValueOnce({ ...routePage(last), total: 3 });
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  await Promise.resolve();
  expect(routes).toHaveBeenCalledOnce();
  first!.open = true;
  await vi.waitFor(() => expect(first!.querySelector("a")?.getAttribute("href")).toContain(pickup.route_id));
  expect(routes).toHaveBeenCalledTimes(2);
  first!.open = false;
  second!.open = true;
  await vi.waitFor(() => expect(second!.querySelector("a")?.getAttribute("href")).toContain(last.route_id));
  expect(routes.mock.calls.map(([, q]) => q.get("cursor"))).toEqual([null, "second", "third"]);
  expect(section.querySelectorAll(".acquisition-location-links")).toHaveLength(2);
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

it("uses a matching merchant translation and retains the uncertainty, ordinal and exact offer on a merged card", async () => {
  const { api, routes, controller } = setup();
  const offer = {
    ...record, acquisition_type: "merchant", location: "Test :: Sword - from Nomadic Merchant (2)",
    requirements: [{ currency: "runes", quantity: 200 }], game_version: "1.17",
  };
  const shop = {
    ...offer, acquisition_id: "p10-shop:24:er:weapon:20", location: null, region: null, region_zh: null,
  };
  const merchant: RouteClue = {
    ...pickup, method: "merchant", grace_refs: [], location: "from Nomadic Merchant (2)",
    location_zh: "从流浪商人处获得（第 2 处）（具体商人待确认）",
  };
  for (const change of [
    { region: "Elsewhere" }, { source_entity_id: "er:npc:1" }, { location: "from Isolated Merchant (2)" },
    { location_zh: "从流浪商人处获得（第 1 处）（具体商人待确认）" }, { location_zh: "从流浪商人处获得（第 2 处）" },
  ]) {
    const section = acquisitionCards([offer, shop]);
    const line = section.querySelector(".acquisition-card > p")!, before = line.textContent;
    routes.mockResolvedValueOnce(routePage({ ...merchant, ...change }));
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(line.textContent).toBe(before);
  }
  const section = acquisitionCards([offer, shop]);
  const card = section.querySelector(".acquisition-card")!;
  routes.mockResolvedValueOnce(routePage(merchant));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(section.querySelectorAll(".acquisition-card")).toHaveLength(1);
  expect(card.querySelector(":scope > p")?.textContent).toBe("测试区 · " + merchant.location_zh);
  expect(card.querySelector(".acquisition-price")?.textContent).toContain("200 卢恩");
  expect(card.querySelector(".acquisition-original p")?.textContent).toBe("Test · from Nomadic Merchant (2)");
  expect(revealAcquisition(section, shop.acquisition_id)).toBe(card);
  controller.abort();
});

it.each([
  ["from Moore or Thiollier", "从穆尔或休里耶处获得", true],
  ["from Sorceress Sellen", "从魔法师瑟濂处获得", true],
  ["from Sorcerer Rogier", "从魔法师罗杰尔处获得", false],
] as const)("uses the corroborated seller wording for %s without granting a confirmed location", async (raw, zh, uncertain) => {
  const { api, routes, controller } = setup();
  const location = raw + (uncertain ? " (region unconfirmed)" : "");
  const offer = { ...record, acquisition_type: "merchant", location: "Test :: Sword - " + location,
    requirements: [{ currency: "runes", quantity: 500 }] };
  const merchant: RouteClue = {
    ...pickup, method: "merchant", grace_refs: [], location, region_status: uncertain ? "unconfirmed" : "derived",
    location_zh: zh + (uncertain ? "（区域待确认）" : ""),
  };
  for (const change of [
    { region: "Other" }, { source_entity_id: "er:npc:99" }, { location: "from Unrelated" },
    { location_zh: "地点待确认" }, { location_zh: zh + "（第 2 处）" },
  ]) {
    const section = acquisitionCards([offer]);
    const line = section.querySelector(".acquisition-card > p")!, before = line.textContent;
    routes.mockResolvedValueOnce(routePage({ ...merchant, ...change }));
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(line.textContent).toBe(before);
  }
  const section = acquisitionCards([offer]);
  routes.mockResolvedValueOnce(routePage(merchant));
  await acquisitionMapLink(api, build, item, false, section, controller.signal);
  expect(section.querySelector(".acquisition-card > p")?.textContent).toBe((uncertain ? "测试区（区域待确认）" : "测试区") + " · " + zh);
  expect(section.querySelector(".acquisition-price")?.textContent).toContain("500 卢恩");
  expect(section.querySelector(".acquisition-original p")?.textContent).toBe("Test · " + raw);
  controller.abort();
});

it("never attaches route or grace actions to ambiguous cards or a conflicting acquisition", async () => {
  const { api, routes, controller } = setup();
  const cases: [unknown[], MapRoutes][] = [
    [[record, record], routePage(pickup, place)],
    [[record], routePage(pickup, pickup)],
    [[record], routePage({ ...pickup, method: "chest" }, place)],
    [[record], routePage({ ...pickup, member_id: "er:weapon:21" }, place)],
    [[record], routePage({ ...pickup, member_id: "er:weapon:21", entity_id: "er:weapon:21" }, place)],
  ];
  for (const [records, data] of cases) {
    const section = acquisitionCards(records);
    routes.mockResolvedValueOnce(data);
    await acquisitionMapLink(api, build, item, false, section, controller.signal);
    expect(section.querySelector(".acquisition-location-links")).toBeNull();
  }
  controller.abort();
});

it("links a same-edition landmark when the place has no structured items", async () => {
  const { open, world, routes, controller } = setup();
  const link = await open();
  expect(link?.textContent).toBe("地图定位");
  expect(link?.title).toBe("在地图上查看");
  expect(mapHash(link)).toBe("#/map?place_id=er%3Aplace%3A10000");
  expect(link?.classList.contains("acquisition-map-link")).toBe(true);
  expect(String(routes.mock.calls[0]![1])).toBe("place_id=er%3Aplace%3A10000&limit=1");
  expect(world.mock.calls.map(([endpoint, params, signal]) => [endpoint, Object.fromEntries(params), signal])).toEqual([
    ["basemap", {}, controller.signal], ["landmarks", { place_id: id, entity_type: "location" }, controller.signal],
  ]);
  setLocale("en", false);
  const translated = await open();
  expect(translated?.textContent).toBe("View on map");
  expect(translated?.title).toBe("View on map");
});

it.each(["basemap", "landmarks"])("retries a missing %s before linking an otherwise empty place", async endpoint => {
  const { open, world, controller } = setup();
  let attempts = 0;
  world.mockImplementation(async key => {
    if (key === endpoint && ++attempts < 3) throw new ApiClientError("unavailable", "http", 503);
    return key === "basemap" ? testMap : sites(point);
  });
  const retry = await open();
  expect(retry).toBeInstanceOf(HTMLButtonElement);
  const nav = document.createElement("nav");
  nav.append(retry!);
  document.body.append(nav);
  expect(retry!.textContent).toBe("重试地图");
  retry!.focus();
  retry!.click();
  retry!.click();
  expect(retry!.textContent).toBe("重试中…");
  await vi.waitFor(() => expect(retry!.ariaBusy).toBeNull());
  expect(attempts).toBe(2);
  expect(retry!.textContent).toBe("重试地图");
  expect(document.activeElement).toBe(retry);
  retry!.click();
  await vi.waitFor(() => expect(nav.querySelector("a")).not.toBeNull());
  const link = nav.querySelector("a")!;
  expect(link.hash).toBe("#/map?place_id=er%3Aplace%3A10000");
  expect(link.textContent).toBe("地图定位");
  expect(link.title).toBe("在地图上查看");
  expect(document.activeElement).toBe(link);
  expect(attempts).toBe(3);
  controller.abort();
  nav.remove();
});

it("hides denied landmarks and ignores delayed failures when the library changes", async () => {
  const { api, open, world } = setup();
  world.mockResolvedValueOnce(testMap).mockRejectedValueOnce(new ApiClientError("denied", "http", 403));
  expect(await open()).toBeUndefined();
  world.mockResolvedValueOnce(testMap).mockImplementationOnce(async () => {
    api.setDataset("convergence");
    throw new ApiClientError("offline", "network");
  });
  expect(await open()).toBeUndefined();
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
  const location = await open();
  expect(location?.textContent).toBe(mod ? undefined : "此地物品");
  expect(location?.title).toBe(mod ? undefined : "此地的物品");
  const link = await open(item, false);
  expect(link?.textContent).toBe(mod ? "获取指引" : "地点线索");
  expect(link?.title).toBe(mod ? "查看获取指引" : "按地点查看线索");
  expect(mapHash(link)).toBe("#/map?entity_id=er%3Aweapon%3A20");
  setLocale("en", false);
  const translated = await open(item, false);
  expect(translated?.textContent).toBe(mod ? "Guide" : "Locations");
  expect(translated?.title).toBe(mod ? "Acquisition guide" : "Browse locations");
  expect(mapHash(translated)).toBe(mapHash(link));
  expect(world).not.toHaveBeenCalled();
});

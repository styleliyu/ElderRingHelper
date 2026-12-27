import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { type MapGraces, type MapPlaces, type MapRoutes, type RouteClue, validMapPage } from "../api/map-routes";
import { testMap } from "./atlas-fixture.test-support";
import { acquisitionMapLink } from "../entry-detail/acquisition-map";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { mountMap, type MapOptions } from "./page";

const weapon = "er:weapon:20";
const placeId = "er:place:10";
const clue = (n: number): RouteClue => ({
  route_id: n.toString(16).padStart(64, "0"), acquisition_id: "er-ap:" + n,
  entity_id: weapon, name: "测试剑", name_en: "Test Sword", member_id: weapon, entity_type: "weapon",
  scope: "base", method: "merchant", source_kind: "acquisition", evidence_scope: "member",
  region: "Weeping", region_zh: "啜泣半岛", region_id: null, region_status: "derived",
  location: "Weeping :: Test Sword - from Nomadic Merchant", location_zh: null, place_id: null,
  has_conditions: true, source_entity_id: null, precision: "text",
});

function routes(count = 2, at = 0): MapRoutes {
  const size = Math.min(20, count - at);
  return {
    dataset_id: "eldenring", build_id: "version", marker_status: "no_verified_positions",
    availability: count ? "available" : "empty", total: count, article_total: count ? 1 : 0,
    next_cursor: at + size < count ? String(at + size) : null,
    items: Array.from({ length: size }, (_, i) => clue(i + at)),
    entity_types: { weapon: count }, scopes: { base: count }, methods: { merchant: count },
    regions: [{ id: "Weeping", name: "啜泣半岛", total: count }],
  };
}
const places: MapPlaces = {
  dataset_id: "eldenring", build_id: "version", availability: "available", next_cursor: null,
  total: 1, route_total: 3, marker_status: "no_verified_positions", entity_types: { weapon: 3 }, scopes: { base: 3 },
  items: [{
    id: placeId, name: "测试洞窟", name_en: "Test Cave", region_id: null, region: "Weeping", region_zh: "啜泣半岛",
    total: 3, article_total: 2, methods: { pickup: 3 }, entity_types: { weapon: 3 }, scopes: { base: 3 },
  }],
};
let dispose: (() => void) | undefined;
type Saved = ReturnType<MapOptions["read"]>;
function start(query = "", initial?: Saved) {
  let saved = initial;
  const api = new ApiClient({ mode: "fixture" });
  const mock = vi.spyOn(api, "mapPage").mockResolvedValue(routes());
  const navigate = vi.fn();
  const mount = () => {
    dispose?.();
    dispose = mountMap(document.body, {
      api, query: new URLSearchParams(query), navigate,
      read: () => saved, write: value => { saved = value; },
    });
  };
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  return { mock, navigate, mount, read: () => saved, api };
}

afterEach(() => {
  dispose?.();
  vi.restoreAllMocks();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/home");
  setLocale("zh", false);
});

const summary = () => document.querySelector(".map-results h2")?.textContent;
const nextPage = () => document.querySelector<HTMLButtonElement>(".map-pages button:last-child")!;
describe("acquisition and place navigation", () => {
  const ref = { id: "a".repeat(64), name: "海岸", name_en: "Coast", identity: "text" as const, entity_id: null };
  const grace: MapGraces = {
    dataset_id: "eldenring", build_id: "version", availability: "available", next_cursor: null,
    total: 1, route_total: 2, article_total: 1, marker_status: "no_verified_positions",
    entity_types: { weapon: 2 }, scopes: { base: 2 }, items: [{
      ...ref, total: 2, article_total: 1, methods: { merchant: 2 }, entity_types: { weapon: 2 },
      scopes: { base: 2 }, distance_min_m: 15, distance_max_m: 55, distance_total: 2,
    }],
  };
  const near = () => {
    const data = routes(1);
    data.items[0]!.grace_refs = [{ ...ref, source: "recorded_location", distances_m: [15] }];
    return data;
  };

  it("paginates by item and keeps the same clue set, radius and filters for the full list", async () => {
    const { mock, mount, navigate } = start(`grace_id=${ref.id}&within_m=50&method=merchant&scope=base`);
    const byItem = { ...routes(62), next_cursor: null, items: near().items, article_route_totals: { [weapon]: 62 } };
    mock.mockResolvedValueOnce(byItem);
    mount();
    await vi.waitFor(() => expect(summary()).toBe("1 篇词条 · 62 条获取线索"));
    const [endpoint, params] = mock.mock.calls[0]!;
    expect(params.get("group_by")).toBe("article");
    expect(validMapPage(byItem, endpoint, params, "eldenring")).toBe(true);
    expect(document.querySelector(".map-pages")).toBeNull();
    const all = document.querySelector<HTMLAnchorElement>(".map-item-all")!;
    const filters = { grace_id: ref.id, within_m: "50", method: "merchant", scope: "base" };
    const paramsOf = (hash: string) => Object.fromEntries(new URLSearchParams(hash.split("?")[1]));
    expect(paramsOf(all.hash)).toEqual({ ...filters, entity_id: weapon });
    expect(all.textContent).toContain("62");
    expect(paramsOf(document.querySelector<HTMLAnchorElement>('[data-route-key="by-clue"]')!.hash))
      .toEqual({ ...filters, list: "clues" });
    const radius = document.querySelector<HTMLSelectElement>(".map-distance")!;
    expect(radius.value).toBe("50");
    radius.value = "100";
    radius.dispatchEvent(new Event("change"));
    expect(paramsOf(navigate.mock.calls[0]![0])).toEqual({ ...filters, within_m: "100" });
  });

  it.each(["list=clues", "entity_id=" + weapon, "route_id=" + clue(0).route_id, "acquisition_id=er-ap:0"])(
    "keeps all records when the reader targets %s", async query => {
      const { mount, mock } = start(query);
      mock.mockResolvedValueOnce(routes(31));
      mount();
      await vi.waitFor(() => expect(summary()).toContain("31 条"));
      expect(mock.mock.calls[0]![1].has("group_by")).toBe(false);
      expect(document.querySelectorAll(".map-clue")).toHaveLength(20);
      expect(document.querySelector(".map-pages span")?.textContent).toBe("1 / 2");
    },
  );

  it("offers the nearest matching distance on an empty search without changing the user's filters", async () => {
    const { mock, mount, navigate } = start(`grace_id=${ref.id}&within_m=10&method=merchant&scope=base&list=clues`);
    mock.mockImplementation(async (_, params) => params.has("within_m") ? routes(0) : params.has("grace_id") ? near() : routes());
    mount();
    await vi.waitFor(() => expect(document.body.textContent).toContain("最近的匹配线索距赐福约 15 米"));
    expect(document.body.textContent).toContain("「海岸」附近");
    expect(document.querySelector<HTMLSelectElement>(".map-distance")!.value).toBe("10");
    expect(navigate).not.toHaveBeenCalled();
    const wider = document.querySelector<HTMLAnchorElement>('.map-results a[href*="within_m=15"]')!;
    expect(Object.fromEntries(new URLSearchParams(wider.hash.split("?")[1]))).toEqual({
      grace_id: ref.id, within_m: "15", method: "merchant", scope: "base", list: "clues",
    });
    const query = mock.mock.calls.find(([, params]) => params.has("grace_id") && !params.has("within_m"))![1];
    expect(Object.fromEntries(query)).toEqual({ grace_id: ref.id, limit: "1", method: "merchant", scope: "base" });
  });

  it("does not fill the missing name or distance from another edition", async () => {
    const { mock, mount } = start(`grace_id=${ref.id}&within_m=10`);
    mock.mockImplementation(async (_, params) => params.has("within_m") ? routes(0) : { ...near(), build_id: "old" });
    mount();
    await vi.waitFor(() => expect(document.body.textContent).toContain("没有匹配的线索"));
    expect(document.body.textContent).not.toContain("海岸");
    expect(document.body.textContent).not.toContain("最近的匹配线索");
  });

  it("applies a pending radius only after choosing a specific Site of Grace", async () => {
    const { mock, mount } = start("view=graces&q=海岸&within_m=25&scope=base");
    mock.mockResolvedValueOnce(grace);
    mount();
    await vi.waitFor(() => expect(document.body.textContent).toContain("按直线 25 米筛选"));
    expect(mock.mock.calls[0]![1].has("within_m")).toBe(false);
    const hash = document.querySelector<HTMLAnchorElement>(".map-graces a")!.hash;
    expect(Object.fromEntries(new URLSearchParams(hash.split("?")[1]))).toEqual({
      grace_id: ref.id, within_m: "25", scope: "base",
    });
  });

  it("rejects a server response with out-of-range distances or other grace references", () => {
    const q = new URLSearchParams({ grace_id: ref.id, within_m: "15" });
    expect(validMapPage(near(), "routes", q, "eldenring")).toBe(true);
    const mixed = near();
    mixed.items[0]!.grace_refs![0]!.distances_m.push(16);
    expect(validMapPage(mixed, "routes", q, "eldenring")).toBe(false);
    const wrong = near();
    wrong.items[0]!.grace_refs!.push({ ...ref, id: "b".repeat(64), source: "nearest_grace", distances_m: [1] });
    expect(validMapPage(wrong, "routes", q, "eldenring")).toBe(false);
    expect(validMapPage(near(), "routes", new URLSearchParams("within_m=15"), "eldenring")).toBe(false);
  });

  it("keeps item filters while drilling into a named reference and does not invent a place", async () => {
    const { mock, mount } = start("view=graces&q=海岸&scope=base&entity_type=weapon&region=Weeping&method=merchant");
    mock.mockResolvedValueOnce(grace);
    mount();
    await vi.waitFor(() => expect(summary()).toContain("1 处赐福参照"));
    const [endpoint, params] = mock.mock.calls[0]!;
    expect(endpoint).toBe("graces");
    expect(params.get("q")).toBe("海岸");
    expect(validMapPage(grace, endpoint, params, "eldenring")).toBe(true);
    const link = document.querySelector<HTMLAnchorElement>(".map-graces a")!;
    expect(link.textContent).toBe("海岸");
    expect(link.parentElement!.textContent).toContain("15–55 米");
    expect(Object.fromEntries(new URLSearchParams(link.hash.split("?")[1]))).toEqual({
      region: "Weeping", grace_id: ref.id, method: "merchant", scope: "base", entity_type: "weapon",
    });
  });

  it("keeps the reference filter for a new item query and restores the open route after navigating", async () => {
    const { api, mock, mount, read, navigate } = start("grace_id=" + ref.id);
    mock.mockResolvedValue(near());
    vi.spyOn(api, "entryDetail").mockRejectedValue(new Error("offline"));
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-grace-distance")?.textContent).toContain("15 米"));
    expect(document.querySelector(".map-scope")?.textContent).toContain("「海岸」附近");
    expect(document.querySelector('.map-scope a[href*="entry"]')).toBeNull();
    const form = document.querySelector("form")!;
    form.querySelector("input")!.value = "剑";
    form.requestSubmit();
    expect(new URLSearchParams(navigate.mock.calls[0]![0].split("?")[1]).get("grace_id")).toBe(ref.id);
    document.querySelector<HTMLDetailsElement>(".map-route-detail")!.open = true;
    await vi.waitFor(() => expect(read()?.openRoutes).toEqual([clue(0).route_id]));
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-route-detail[open]")).not.toBeNull());
  });

  it("rejects mismatched references, invalid distances and unsupported place links", () => {
    const params = new URLSearchParams({ grace_id: ref.id });
    expect(validMapPage(near(), "routes", params, "eldenring")).toBe(true);
    expect(validMapPage(routes(1), "routes", params, "eldenring")).toBe(false);
    const wrong = near();
    wrong.items[0]!.grace_refs![0]!.distances_m = [-5];
    expect(validMapPage(wrong, "routes", params, "eldenring")).toBe(false);
    const invalid = (changes: object) => validMapPage({ ...grace, items: [{ ...grace.items[0]!, ...changes }] },
      "graces", new URLSearchParams(), "eldenring");
    expect(invalid({ distance_min_m: 56 })).toBe(false);
    expect(invalid({ entity_id: placeId })).toBe(false);
    expect(invalid({ id: "unknown" })).toBe(false);
    expect(invalid({ identity: "entity", entity_id: placeId })).toBe(true);
  });

  it("links an exact visible record to the same reference even after changing acquisition filters", async () => {
    const { api, mock } = start();
    mock.mockResolvedValue(near());
    const section = document.createElement("section");
    const list = document.createElement("ul");
    list.className = "acquisition-list";
    section.append(list);
    const controller = new AbortController();
    const jump = await acquisitionMapLink(api, "version", weapon, false, section, controller.signal);
    expect(jump?.hash).toContain("entity_id=er%3Aweapon%3A20");
    const card = document.createElement("li");
    card.className = "acquisition-card";
    card.dataset.acquisitionId = "er-ap:0";
    list.append(card);
    await vi.waitFor(() => expect(card.querySelector("a")?.hash).toBe("#/map?grace_id=" + ref.id));
    list.replaceChildren(card);
    await Promise.resolve();
    expect(list.querySelectorAll("a")).toHaveLength(1);
    controller.abort();
    const stale = await acquisitionMapLink(api, "other", weapon, false, section, new AbortController().signal);
    expect(stale).toBeUndefined();
  });

  it("does not link a record without a matching clue to an empty map", async () => {
    const { api, mock } = start();
    mock.mockResolvedValueOnce(routes(0));
    const jump = await acquisitionMapLink(api, "version", weapon, false, document.createElement("section"), new AbortController().signal);
    expect(jump).toBeUndefined();
  });

  it("groups several clues for one article without turning inferred regions into coordinates", async () => {
    const { mount, navigate } = start();
    mount();
    await vi.waitFor(() => expect(summary()).toBe("1 篇词条 · 2 条获取线索"));
    expect(document.querySelectorAll(".map-clues > li")).toHaveLength(1);
    expect(document.querySelectorAll(".map-clue")).toHaveLength(2);
    expect(document.querySelector(".map-clue")?.textContent).toContain("流浪商人");
    expect(document.querySelector(".map-clue")?.textContent).toContain("地区推定");
    const link = document.querySelector<HTMLAnchorElement>(".map-clue > a")!;
    expect(link.hash).toBe("#/entry/er%3Aweapon%3A20?anchor=section-acquisition&record=er-ap%3A0&edition=version");
    expect(link.dataset.acquisitionId).toBe("er-ap:0");
    expect(link.dataset.build).toBe("version");
    const form = document.querySelector("form")!;
    form.querySelector("input")!.value = "  测试剑 ";
    form.querySelectorAll("select")[0]!.value = "Weeping";
    form.querySelectorAll("select")[1]!.value = "weapon";
    form.querySelectorAll("select")[2]!.value = "base";
    form.querySelectorAll("select")[3]!.value = "merchant";
    form.requestSubmit();
    const query = new URLSearchParams(navigate.mock.calls[0]![0].split("?")[1]);
    expect(Object.fromEntries(query)).toEqual({ q: "测试剑", region: "Weeping", method: "merchant", scope: "base", entity_type: "weapon" });
  });

  it("restores the exact route on a late page and discards cursors from a stale version", async () => {
    const { mount, mock, read } = start();
    mock.mockResolvedValueOnce(routes(21)).mockResolvedValueOnce(routes(21, 20))
      .mockResolvedValueOnce(routes(21, 20)).mockRejectedValueOnce(new ApiClientError("changed", "http", 409))
      .mockResolvedValueOnce(routes(21));
    mount();
    await vi.waitFor(() => expect(nextPage()).toBeTruthy());
    nextPage().click();
    await vi.waitFor(() => expect(nextPage().disabled).toBe(true));
    const link = document.querySelector<HTMLAnchorElement>(".map-clue > a")!;
    link.onclick = event => event.preventDefault();
    link.click();
    expect(read()?.focus).toBe(clue(20).route_id);
    expect(read()?.cursors).toEqual(["20"]);
    mount();
    await vi.waitFor(() => expect(document.activeElement?.getAttribute("data-route-key")).toBe(clue(20).route_id));
    mount();
    await vi.waitFor(() => expect(nextPage()?.disabled).toBe(false));
    expect(mock.mock.calls.map(call => call[1].get("cursor"))).toEqual([null, "20", "20", "20", null]);
    expect(read()?.cursors).toEqual([]);
  });

  it("uses only named place relations, keeping type and content scope but clearing the place-name search", async () => {
    setLocale("en", false);
    const { mount, mock } = start("view=places&region=Weeping&q=test&entity_type=weapon&scope=base&method=pickup&entity_id=stale");
    mock.mockResolvedValueOnce(places);
    mount();
    await vi.waitFor(() => expect(summary()).toBe("1 place · 3 clues"));
    expect(mock.mock.calls[0]![0]).toBe("places");
    expect(mock.mock.calls[0]![1].has("entity_id")).toBe(false);
    const link = document.querySelector<HTMLAnchorElement>(".map-places a")!;
    expect(link.textContent).toBe("Test Cave");
    expect(Object.fromEntries(new URLSearchParams(link.hash.split("?")[1]))).toEqual({
      place_id: placeId, region: "Weeping", entity_type: "weapon", scope: "base", method: "pickup",
    });
    expect(document.querySelector(".map-places li span")?.textContent).toContain("2 entries");
  });

  it("lets the reader zoom before cold routes finish and retains their camera for matching data", async () => {
    const { mount, api, read, mock } = start();
    let finish!: (routes: MapRoutes) => void;
    mock.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    mount();
    const get = (s: string) => document.querySelector<HTMLElement>(s);
    await vi.waitFor(() => expect(get(".world-atlas[aria-busy=true] .world-tiles")).not.toBeNull());
    expect(get(".world-empty")?.hidden).toBe(true);
    expect(get(".world-pin, .world-label, .world-total")).toBeNull();
    get('.world-layer[data-layer="underground"]')!.click();
    get(".world-zoom + button")!.click();
    get(".world-viewport")!.focus();
    const center = get(".world-tiles")!.dataset.center;
    finish(routes());
    await vi.waitFor(() => expect(get(".map-results h2")).not.toBeNull());
    expect(get(".world-atlas[aria-busy=true]")).toBeNull();
    expect(get(".world-tiles")?.dataset.layer).toBe("M01");
    expect(get(".world-tiles")?.dataset.center).toEqual(center);
    expect(read()?.world?.zoom).toBe(2);
    expect(document.activeElement).toBe(get(".world-viewport"));
  });

  it("discards the preview when the route edition differs", async () => {
    const { mount, api, mock } = start();
    let finish!: (routes: MapRoutes) => void;
    mock.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".world-tiles")).not.toBeNull());
    finish({ ...routes(), build_id: "other" });
    await vi.waitFor(() => expect(document.querySelector(".map-results h2")).not.toBeNull());
    expect(document.querySelector(".world-tiles, .world-pin")).toBeNull();
    expect(document.querySelector(".world-region")).not.toBeNull();
  });

  it("frames a new search after a distant pan and limits matching pins to the chosen view or kind", async () => {
    const { mount, api, read } = start("q=测试洞窟", {
      key: "", build: "version", cursors: [],
      world: { layer: "underground", zoom: 8, x: 7800, y: 6500, mode: "off", revision: testMap.revision },
    });
    const rows = [
      { entity_id: placeId, name: "测试洞窟", name_en: "Test Cave", kind: "place",
        layer: "M00", x: 5000, y: 5000, entity_type: "location", region: null, scope: "base", route_total: 0 },
      { entity_id: weapon, name: "测试剑", name_en: null, kind: "item_reference",
        layer: "M01", x: 2300, y: 2700, entity_type: "weapon", region: null, scope: "base", route_total: 2 },
    ];
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: rows, build_id: "version", dataset_id: "eldenring",
        availability: "available", total: rows.length } : undefined);
    mount();
    const get = (selector: string) => document.querySelector<HTMLElement>(selector)!;
    await vi.waitFor(() => expect(get(".world-card a")?.textContent).toBe("测试洞窟"));
    expect(get(".world-tiles").dataset.layer).toBe("M00");
    expect(get(".world-tiles").dataset.center).toMatch(/^5000,5000,/);
    expect(get(".map-matches h3").textContent).toContain("匹配标记 · 2");
    expect(get(".world-show-pins").hidden).toBe(false);
    get(".world-show-pins").click();
    expect(get(".map-matches h3").textContent).toContain("视野内 · 1");
    expect(get(".map-matches").textContent).not.toContain("测试剑");
    expect(read()?.onlyVisible).toBe(true);
    mount();
    await vi.waitFor(() => expect(get(".map-matches h3")?.textContent).toContain("视野内 · 1"));
    get(".map-matches h3 button").click();
    expect(get(".map-matches").textContent).toContain("测试剑");
    const kind = get(".world-kind") as HTMLSelectElement;
    kind.value = "item_reference";
    kind.dispatchEvent(new Event("change"));
    expect(get(".map-matches").textContent).not.toContain("测试洞窟");
    get('.map-matches button[data-kind="item_reference"]').click();
    expect(kind.value).toBe("item_reference");
    expect(get(".world-tiles").dataset.layer).toBe("M01");
    expect(get(".world-card a").textContent).toBe("测试剑");
  });

  it("distinguishes same-name places in one layer and only locates the exact place on a clue", async () => {
    const { mount, api, mock } = start("q=测试洞窟");
    const rows = [
      { entity_id: placeId, layer: "M00", y: 4000 },
      { entity_id: "er:place:11", layer: "M00", y: 6500 },
      { entity_id: "er:place:12", layer: "M10", y: 6000 },
    ].map(row => ({ ...row, name: "测试洞窟", name_en: null, kind: "place", x: 5000,
      entity_type: "location", region: null, scope: "base", route_total: 1 }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: rows, build_id: "version", dataset_id: "eldenring",
        availability: "available", total: rows.length } : undefined);
    const data = routes(1);
    data.items[0]!.place_id = "er:place:11";
    mock.mockResolvedValue(data);
    mount();
    await vi.waitFor(() => expect(document.querySelectorAll(".map-matches li small")).toHaveLength(3));
    expect([...document.querySelectorAll(".map-matches li small")].map(el => el.textContent))
      .toEqual(["地表 · 偏北", "地表 · 偏南", "幽影之地"]);
    const locate = document.querySelector<HTMLButtonElement>(".map-locate")!;
    expect(locate.textContent).toBe("定位地点");
    locate.click();
    expect(document.querySelector(".world-tiles")?.getAttribute("data-center")).toMatch(/^5000,6500,/);
    expect(document.querySelector(".world-card a")?.getAttribute("href")).toContain("er%3Aplace%3A11");
    data.items.push({ ...clue(2), place_id: placeId });
    mount();
    await vi.waitFor(() => expect(document.querySelectorAll(".map-clue")).toHaveLength(2));
    expect(document.querySelector(".map-locate")).toBeNull();
  });

  it.each([
    ["near Test Cave", "location", "Test Cave", "测试洞窟", "#/map?q=" + encodeURIComponent("测试洞窟")],
    ["Some Beast, Test Cave Boss", "location", "Test Cave", "测试洞窟", "#/map?q=" + encodeURIComponent("测试洞窟")],
    ["Some Beast", "creature", "Some Beast", "山兽", "#/entry/er%3Anpc%3A11"],
  ])("offers a separate lookup for an exact name in %s and never manufactures a pin", async (location, type, english, name, hash) => {
    const { mount, mock, api } = start("q=测试剑");
    const id = type === "location" ? placeId : "er:npc:11";
    const data = routes(1);
    data.items[0]!.location = location;
    mock.mockResolvedValue(data);
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    vi.spyOn(api, "suggestions").mockResolvedValue({
      items: [{ id, name, name_en: english, type, dataset: "eldenring" }], unavailable: [],
    });
    const summary = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([[id, {
      entity_id: id, name_zh: name, name_en: english, entity_type: type,
    }]]));
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-lookups a")?.getAttribute("href")).toEqual(hash));
    expect(summary).toHaveBeenCalledWith([id], expect.any(AbortSignal), "version");
    expect(document.querySelector(".world-pin, .map-locate")).toBeNull();
    expect(document.querySelector(".map-lookups")?.textContent).toContain(name);
  });

  it("keeps a selected entry reachable even when its current filters have no acquisitions", async () => {
    const { mount, mock, api } = start("entity_id=" + weapon + "&method=pickup&region=Weeping");
    mock.mockResolvedValue({ ...routes(0), availability: "empty" });
    vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([[weapon, {
      entity_id: weapon, name_zh: "测试剑", entity_type: "weapon",
    }]]));
    const suggestions = vi.spyOn(api, "suggestions");
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-lookups a")?.textContent).toContain("测试剑"));
    expect(suggestions).not.toHaveBeenCalled();
    expect(document.querySelector(".map-results > a")?.getAttribute("href")).toBe("#/map?entity_id=er%3Aweapon%3A20");
  });

  it("does not choose a same-name location from multiple matches or from another edition", async () => {
    const { mount, mock, api } = start("q=测试洞窟");
    mock.mockResolvedValue({ ...routes(0), availability: "empty" });
    const summary = vi.spyOn(api, "entrySummaries");
    const item = { id: placeId, name: "测试洞窟", name_en: "Test Cave", type: "location", dataset: "eldenring" };
    const suggestions = vi.spyOn(api, "suggestions")
      .mockResolvedValueOnce({ items: [item, { ...item, id: "er:place:11" }], unavailable: [] })
      .mockResolvedValueOnce({ items: [{ ...item, dataset: "convergence" }], unavailable: [] });
    for (const n of [1, 2]) {
      mount();
      await vi.waitFor(() => expect(suggestions).toHaveBeenCalledTimes(n));
      expect(summary).not.toHaveBeenCalled();
      expect(document.querySelector(".map-lookups a")).toBeNull();
    }
  });

  it("searches regions visible on the active layer only after an explicit click", async () => {
    const { mount, mock, navigate, api } = start("entity_type=weapon&q=测试&list=clues");
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    const data = routes(3);
    data.regions = [
      { id: "Weeping", name: "啜泣半岛", total: 1 }, { id: "Limgrave", name: "宁姆格福", total: 1 },
      { id: "Siofra River", name: "希芙拉河", total: 1 },
    ];
    mock.mockResolvedValueOnce(data);
    mount();
    await vi.waitFor(() => expect(document.querySelector<HTMLButtonElement>(".world-search-visible")?.disabled).toBe(false));
    expect(navigate).not.toHaveBeenCalled();
    document.querySelector<HTMLButtonElement>(".world-search-visible")!.click();
    const [url, jump] = navigate.mock.calls[0]!;
    expect(jump).toBe("region");
    expect(Object.fromEntries(new URLSearchParams(url.split("?")[1]))).toEqual({
      regions: "Limgrave|Weeping", entity_type: "weapon", q: "测试", list: "clues",
    });
  });

  it("preserves the selected group on filtering and supports narrowing to one region", async () => {
    const { mount, mock, navigate } = start("regions=Limgrave%7CWeeping&entity_type=weapon&scope=base");
    const data = routes(2);
    data.regions = [{ id: "Weeping", name: "啜泣半岛", total: 1 }, { id: "Limgrave", name: "宁姆格福", total: 1 }];
    mock.mockResolvedValue(data);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-selected summary")?.textContent).toBe("已选 2 个地区"));
    expect(mock.mock.calls[0]![1].get("regions")).toBe("Limgrave|Weeping");
    expect(Object.fromEntries(mock.mock.calls[1]![1])).toEqual({ limit: "1", entity_type: "weapon", scope: "base" });
    const method = document.querySelector<HTMLSelectElement>('select[aria-label="获取方式"]')!;
    method.value = "merchant";
    method.dispatchEvent(new Event("change"));
    const filters = (index: number) => Object.fromEntries(new URLSearchParams(navigate.mock.calls[index]![0].split("?")[1]));
    expect(filters(0)).toEqual({ regions: "Limgrave|Weeping", entity_type: "weapon", scope: "base", method: "merchant" });
    document.querySelector<HTMLButtonElement>('[aria-label="移除啜泣半岛"]')!.click();
    expect(filters(1)).toEqual({ region: "Limgrave", entity_type: "weapon", scope: "base" });
    document.querySelector<HTMLButtonElement>(".map-selected > button")!.click();
    expect(filters(2)).toEqual({ entity_type: "weapon", scope: "base" });
  });

  it.each(["region=Weeping&regions=A%7CB", "regions=A%7CA", "regions=", "regions=A%7CB&regions=C%7CD"])(
    "does not broaden an invalid region group %s", query => {
      const { mount, mock } = start(query);
      mount();
      expect(document.body.textContent).toContain("地区组合无效");
      expect(mock).not.toHaveBeenCalled();
    },
  );

  it("never sends unsupported region groups to the precise-marker endpoint", async () => {
    const api = new ApiClient({ mode: "fixture", datasetId: "eldenring" });
    const params = new URLSearchParams({ regions: "Limgrave|Weeping" });
    await expect(api.mapPoints(params, "build")).rejects.toMatchObject({ code: "invalid-region" });
    params.set("region", "Weeping");
    await expect(api.mapPage("routes", params)).rejects.toMatchObject({ code: "invalid-region" });
  });

  it("keeps region distribution independent of unknown clues and scoped to the search", async () => {
    const { mount, mock, navigate } = start("entity_type=weapon&scope=base");
    const page = routes(3);
    page.regions = [{ id: "A", name: "甲", total: 1 }, { id: "B", name: "乙", total: 1 }];
    mock.mockResolvedValueOnce(page);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".world-total")?.textContent).toContain("2 条线索"));
    document.querySelector<HTMLButtonElement>('.world-region[data-region="A"]')!.click();
    const query = new URLSearchParams(navigate.mock.calls[0]![0].split("?")[1]);
    expect(Object.fromEntries(query)).toEqual({ region: "A", scope: "base", entity_type: "weapon" });
  });

  it.each([404, 422])("allows an invalid place to be cleared after HTTP %s", async status => {
    const { mock, mount } = start("place_id=missing");
    mock.mockRejectedValueOnce(new ApiClientError("wrong", "http", status));
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-results a")?.getAttribute("href")).toBe("#/map"));
    expect(document.querySelector(".map-results button")).toBeNull();
  });

  it("aborts a pending lookup on navigation and never renders the late response", async () => {
    const { mock, mount } = start();
    let finish!: (value: MapRoutes) => void;
    mock.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    mount();
    dispose?.();
    expect(mock.mock.calls[0]![2]?.aborted).toBe(true);
    finish(routes());
    await Promise.resolve();
    expect(document.querySelector(".map-clues")).toBeNull();
  });

  it("does not request an index on an unsupported library", async () => {
    history.replaceState(null, "", "/ui/?dataset=convergence#/map");
    const api = new ApiClient({ mode: "fixture", datasetId: "convergence" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "convergence", datasets: [
      { id: "convergence", available: true, label: "Convergence", capabilities: { map_routes: false } },
    ] });
    const read = vi.spyOn(api, "mapPage");
    dispose = createApp(document.body, { api });
    await vi.waitFor(() => expect(document.body.textContent).toContain("暂未开放地点查询"));
    expect(read).not.toHaveBeenCalled();
    expect(document.querySelector(".nav-places")).toBeNull();
  });
});

describe("map response validation", () => {
  const valid = (data: MapRoutes, query = "") => validMapPage(data, "routes", new URLSearchParams(query), "eldenring");
  it("rejects a mismatched grouping mode, duplicate articles and unexpected counts", () => {
    const query = "group_by=article";
    const one = { ...routes(4), items: [clue(1)], article_route_totals: { [weapon]: 4 } };
    expect(valid(one, query)).toBe(true);
    expect(valid({ ...routes(0), article_route_totals: {} }, query)).toBe(true);
    expect(valid(one)).toBe(false);
    expect(valid(routes(), query)).toBe(false);
    expect(valid({ ...one, items: [clue(0), clue(1)] }, query)).toBe(false);
    expect(valid({ ...one, next_cursor: "next" }, query)).toBe(false);
    expect(valid({ ...one, article_route_totals: { [weapon]: 3 } }, query)).toBe(false);
    expect(valid({ ...one, article_route_totals: { unexpected: 4 } }, query)).toBe(false);
    expect(valid({ ...one, article_total: 2 }, query)).toBe(false);
  });
  it("accepts valid local routes, multiple named-place clues, and an empty response", () => {
    expect(valid(routes())).toBe(true);
    expect(valid(routes(0))).toBe(true);
    expect(validMapPage(places, "places", new URLSearchParams(), "eldenring")).toBe(true);
    expect(validMapPage({ ...places, route_total: 2 }, "places", new URLSearchParams(), "eldenring")).toBe(false);
  });
  it.each(["method=chest", "entity_id=wrong", "scope=dlc", "entity_type=armor", "place_id=wrong", "acquisition_id=wrong",
    "route_id=wrong", "limit=0", "limit=1"])("refuses inconsistent clues for %s", query => expect(valid(routes(), query)).toBe(false));
  it("rejects mixed ownership, unbound methods and an unsupported marker source", async () => {
    expect(valid({ ...routes(), items: [clue(1), clue(1)] })).toBe(false);
    expect(valid({ ...routes(), items: [{ ...clue(1), member_id: null }] })).toBe(false);
    expect(valid({ ...routes(), scopes: { base: 1 } })).toBe(false);
    expect(valid({ ...routes(), methods: { pickup: 3 } })).toBe(false);
    const api = new ApiClient({ fetcher: async () => Response.json({ ...routes(), marker_status: "published" }) });
    await expect(api.mapPage("routes", new URLSearchParams())).rejects.toMatchObject({ kind: "invalid-response" });
  });
});

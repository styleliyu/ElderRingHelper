import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { type MapGraces, type MapPlaces, type MapRoutes, type RouteClue, validMapPage } from "../api/map-routes";
import { testMap } from "./atlas-fixture.test-support";
import { acquisitionMapLink } from "../entry-detail/acquisition-map";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { SavedLibrary } from "../saved";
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
function start(query = "", initial?: Saved, library?: SavedLibrary) {
  let saved = initial;
  const api = new ApiClient({ mode: "fixture" });
  const mock = vi.spyOn(api, "mapPage").mockResolvedValue(routes());
  const navigate = vi.fn();
  const mount = () => {
    dispose?.();
    dispose = mountMap(document.body, {
      api, query: new URLSearchParams(query), navigate, library,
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

async function expectRows(n: number, places = false) {
  const results = () => document.querySelector(".map-results")!;
  await vi.waitFor(() => expect(results().querySelectorAll(places ? ".map-places > li" : ".map-clue")).toHaveLength(n));
  expect(results().querySelector("h2, .map-result-head:empty")).toBeNull();
  expect(results().textContent).not.toMatch(/\d+ (?:篇词条|条获取线索|entries\b|clues\b)/);
}
const nextPage = () => document.querySelector<HTMLButtonElement>(".map-pages button:last-child")!;
describe("map loot presets", () => {
  const type = () => document.querySelector<HTMLSelectElement>('select[aria-label="物品类型"]')!;
  it.each(["stones", "gloveworts", "growth", "fragments", "tears", "cookbooks", "bearings"])(
    "applies %s to all reads and preserves the selected area", async key => {
      const { mock, api, mount, navigate } = start("region=Weeping&loot=" + key);
      const world = vi.spyOn(api, "worldData").mockResolvedValue(undefined);
      mock.mockResolvedValueOnce(routes(1));
      mount();
      await expectRows(1);
      expect(type().value).toBe("loot:" + key);
      expect(mock.mock.calls[0]![1].get("loot")).toBe(key);
      expect(world.mock.calls.map(([endpoint, params]) => [endpoint, params?.get("loot")])).toEqual([
        ["basemap", null], ["landmarks", key], ["grace-pins", key],
      ]);
      type().dispatchEvent(new Event("change"));
      expect(navigate.mock.calls[0]![0]).toBe("#/map?loot=" + key + "&region=Weeping");
    },
  );
  it("uses the same compact view for regional totals, both pin requests and paging", async () => {
    const { mock, mount, api, navigate } = start("region=Weeping");
    const world = vi.spyOn(api, "worldData").mockResolvedValue(undefined);
    mock.mockResolvedValueOnce(routes(22));
    mount();
    await expectRows(20);
    expect(type().value).toBe("loot:compact");
    expect(mock.mock.calls.map(call => call[1].get("loot"))).toEqual(["compact", "compact"]);
    expect(world.mock.calls.map(([key, params]) => [key, params?.get("loot")])).toEqual([
      ["basemap", null], ["landmarks", "compact"], ["grace-pins", "compact"],
    ]);
    nextPage().click();
    expect(mock.mock.calls.at(-1)![1].get("loot")).toBe("compact");
    type().value = "loot:all";
    type().dispatchEvent(new Event("change"));
    expect(navigate.mock.calls[0]![0]).toBe("#/map?loot=all&region=Weeping");
  });

  it("drops the implicit exclusion for a typed search and lets material lookups include bones", () => {
    const { mount, navigate } = start();
    mount();
    document.querySelector("input")!.value = "细小兽骨";
    document.querySelector("form")!.requestSubmit();
    expect(decodeURIComponent(navigate.mock.calls[0]![0])).toBe("#/map?q=细小兽骨");
    type().value = "material";
    type().dispatchEvent(new Event("change"));
    expect(decodeURIComponent(navigate.mock.calls[1]![0])).toBe("#/map?q=细小兽骨&entity_type=material");
  });

  it.each(["entity_id=er:goods:15340", "q=细小兽骨", "entity_type=material", "view=places", "view=graces",
    "method=pickup", "acquisition_id=er-ap:9", "grace_id=" + "a".repeat(64)])("keeps %s complete", query => {
    const { mount, mock } = start(query);
    mount();
    expect(mock.mock.calls[0]![1].has("loot")).toBe(false);
  });

  it("retains an explicit category through linked views and listing modes", async () => {
    const { mount, mock } = start("loot=upgrades&scope=dlc");
    mount();
    await expectRows(2);
    expect(type().value).toBe("loot:upgrades");
    expect(mock.mock.calls[0]![1].get("loot")).toBe("upgrades");
    for (const link of document.querySelectorAll<HTMLAnchorElement>("nav a, .map-grouping a")) {
      expect(link.hash).toContain("loot=upgrades");
      expect(link.hash).toContain("scope=dlc");
    }
  });

  it.each(["close", "other build", "wrong place", "active"])("checks the selected marker before showing a preview (%s)", async scenario => {
    const { mount, mock, api } = start("loot=gear&scope=base");
    const place = { entity_id: placeId, name: "洞窟", name_en: null, kind: "place",
      layer: "M00", x: 5000, y: 5000, entity_type: "location", region: null, scope: "base", route_total: 1 };
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: [place], build_id: "version", dataset_id: "eldenring",
        availability: "available", total: 1 } : undefined);
    let finish!: (value: MapRoutes) => void;
    mock.mockResolvedValueOnce(routes()).mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
    mount();
    await vi.waitFor(() => expect(mock).toHaveBeenCalledTimes(2));
    const [, params, signal] = mock.mock.calls[1]!;
    expect(Object.fromEntries(params)).toEqual({
      loot: "gear", scope: "base", place_id: placeId, group_by: "article", limit: "3", offers: "distinct",
    });
    const link = document.querySelector<HTMLAnchorElement>(".world-card a:last-child")!;
    expect(Object.fromEntries(new URLSearchParams(link.hash.split("?")[1]))).toEqual({
      loot: "gear", scope: "base", place_id: placeId,
    });
    if (scenario === "close") document.querySelector<HTMLButtonElement>(".world-dismiss")!.click();
    expect(signal?.aborted).toBe(scenario === "close");
    const result = routes(1);
    if (scenario === "other build") result.build_id = "old";
    if (scenario !== "wrong place") result.items[0]!.place_id = placeId;
    finish(result);
    await new Promise(resolve => setTimeout(resolve, 0));
    const preview = document.querySelector<HTMLAnchorElement>(".world-preview a");
    if (scenario === "active") expect(preview?.hash).toBe("#/entry/er%3Aweapon%3A20");
    else expect(preview).toBeNull();
  });
});

describe("map bookmarks", () => {
  const pin = { entity_id: weapon, name: "测试剑", name_en: "Test Sword", kind: "item_reference",
    layer: "M00", x: 5000, y: 5000, entity_type: "weapon", region: null, scope: "base", route_total: 2 };
  const item = { kind: "entry" as const, id: weapon, label: pin.name, entryType: "weapon" };
  const other = { ...pin, name: "另一把剑", entity_id: "er:weapon:21" };
  const get = (query: string) => document.querySelector<HTMLElement>(query)!;
  const row = () => get(".map-item-heading .save-toggle");
  const card = () => get(".world-card .save-toggle");
  const mode = () => document.querySelector<HTMLSelectElement>(".world-kind")!;
  function select(value: string) {
    mode().value = value;
    mode().dispatchEvent(new Event("change"));
    expect(mode().value).toBe(value);
  }
  function setup(items = [pin], query = "q=剑") {
    const library = new SavedLibrary();
    const page = start(query, undefined, library);
    vi.spyOn(page.api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items, build_id: "version", dataset_id: "eldenring",
        availability: "available", total: items.length } : undefined);
    return { ...page, library };
  }
  afterEach(() => localStorage.clear());

  it.each(["all", "pending"])("retains open tools on the %s saved map when missing pins load", async view => {
    const { mount, mock, library, api } = setup([pin], "saved=" + view);
    library.set("eldenring", item, true);
    mock.mockResolvedValue(routes(1));
    let offline = true;
    vi.mocked(api.worldData).mockImplementation(async end => {
      if (end === "basemap") return testMap;
      if (end !== "landmarks") return;
      if (offline) throw new Error("offline");
      return { items: [pin], build_id: "version", dataset_id: "eldenring", availability: "available", total: 1 };
    });
    mount();
    await expectRows(1);
    await vi.waitFor(() => expect(get(".map-retry")).not.toBeNull());
    const viewport = get(".world-viewport");
    const tools = get(".world-controls summary");
    offline = false;
    get(".map-retry").click();
    tools.click();
    tools.focus();
    await vi.waitFor(() => expect(get(".map-retry")).toBeNull());
    expect(get(".world-viewport")).toBe(viewport);
    expect(get(".world-controls[open] summary")).toBe(tools);
    expect(document.activeElement).toBe(tools);
    expect(get(".map-locate")).not.toBeNull();
  });

  it("keeps the old page visible but inactive until a retry or an empty response replaces it", async () => {
    const { mount, mock, library } = setup([], "");
    mock.mockResolvedValueOnce(routes(21)).mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(routes(0));
    mount();
    await expectRows(20);
    const result = get(".map-results");
    const detail = get(".map-route-detail");
    detail.setAttribute("open", "");
    const next = nextPage();
    next.focus();
    next.click();
    expect(document.activeElement).toBe(result);
    expect(result.getAttribute("aria-busy")).toBe("true");
    expect(get(".map-route-detail[open]")).toBe(detail);
    expect(row().closest("[inert]")).not.toBeNull();
    row().click();
    next.click();
    expect(library.list("eldenring")).toHaveLength(0);
    expect(mock).toHaveBeenCalledTimes(2);
    await vi.waitFor(() => expect(result.textContent).toContain("暂时无法读取"));
    expect(result.querySelector("[inert], .map-clue")).toBeNull();
    get(".map-results button").click();
    await vi.waitFor(() => expect(result.textContent).toContain("没有匹配的线索"));
    expect(result.hasAttribute("aria-busy")).toBe(false);
  });

  it("keeps saved rows locked when another storage change supersedes their refresh", async () => {
    const { mount, mock, library } = setup([pin], "saved=all");
    library.set("eldenring", item, true);
    mock.mockResolvedValue(routes(1));
    mount();
    await expectRows(1);
    const old = row();
    let release!: (data: MapRoutes) => void;
    mock.mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { release = resolve; }));
    window.dispatchEvent(new StorageEvent("storage"));
    const pending = mock.mock.calls.at(-1)![2]!;
    localStorage.clear();
    window.dispatchEvent(new StorageEvent("storage"));
    expect(pending.aborted).toBe(true);
    expect(row()).toBe(old);
    expect(old.closest("[inert]")).not.toBeNull();
    release(routes(1));
    await vi.waitFor(() => expect(get(".map-results").textContent).toContain("暂无符合的收藏物品"));
    expect(get(".map-results [inert], .map-results[aria-busy], .map-clue")).toBeNull();
    expect(get(".map-scope button:not([hidden]), .map-group-hint")).toBeNull();
    library.set("eldenring", item, true);
    window.dispatchEvent(new StorageEvent("storage"));
    await expectRows(1);
    expect(get(".map-scope button").hidden).toBe(false);
  });

  it("checks wanted clues by saved id outside the first global page without converting a named place to a pin", async () => {
    const cave = { ...other, kind: "place", entity_id: placeId, entity_type: "location" };
    const { mount, library, mock, api } = setup([pin, cave], "saved=pending");
    library.set("convergence", item, true);
    library.set("eldenring", { ...item, completed: true }, true);
    library.set("eldenring", { ...item, id: other.entity_id, label: "旧名", note: "仅本地" }, true);
    library.set("eldenring", { ...item, id: placeId, entryType: "location" }, true);
    library.set("eldenring", { kind: "search", id: "#/search?q=剑", label: "剑" }, true);
    const before = JSON.stringify(localStorage);
    const page = routes(1);
    Object.assign(page.items[0]!, other, { member_id: other.entity_id, place_id: placeId, location: "洞窟" });
    page.total = 3;
    mock.mockResolvedValueOnce({ ...routes(1), marker_status: "verified_subset" }).mockResolvedValueOnce(page);
    const precise = vi.spyOn(api, "mapPoints");
    mount();
    await expectRows(1);
    expect(mock.mock.calls.map(call => Object.fromEntries(call[1]))).toEqual([
      { limit: "1", offers: "distinct" }, { entity_id: other.entity_id, limit: "1", group_by: "article", offers: "distinct" },
    ]);
    expect(vi.mocked(api.worldData).mock.calls.every(call => !call[1]?.size)).toBe(true);
    expect(get(".map-results").textContent).toContain(other.name);
    expect(get(".map-results").textContent).toContain("暂无地图参照");
    expect(get(".map-results").textContent).not.toMatch(/测试剑|旧名|仅本地/);
    expect(get(".world-pin, .map-locate, .map-matches li")).toBeNull();
    expect(get(".map-item-all[href]").getAttribute("href")).toBe("#/map?entity_id=er%3Aweapon%3A21");
    expect(precise).not.toHaveBeenCalled();
    get(".map-scope button").click();
    expect(document.activeElement).toBe(get(".map-results"));
    expect(JSON.stringify(localStorage)).toBe(before);
  });

  it("paginates saved items separately from the map and resumes the exact source after returning", async () => {
    const { mount, library, mock, read } = setup([pin, { ...other, layer: "M01" }], "saved=all");
    const ids = Array.from({ length: 6 }, (_, i) => "er:weapon:" + (i + 21));
    for (const id of ids) library.set("eldenring", { ...item, id, completed: true }, true);
    mock.mockImplementation(async (_, params) => {
      const data = routes(1);
      const id = params.get("entity_id");
      if (id) Object.assign(data.items[0]!, { entity_id: id, member_id: id, name: "收藏 " + id, route_id: id.slice(-2).padStart(64, "0") });
      return data;
    });
    mount();
    await expectRows(5);
    expect(get(".world-tiles").dataset.layer).toBe("M01");
    expect(get(".world-pin").dataset.point).toContain(other.entity_id);
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    expect(document.querySelectorAll(".map-locate")).toHaveLength(1);
    expect(mock).toHaveBeenCalledTimes(6);
    nextPage().click();
    await expectRows(1);
    expect(nextPage().disabled).toBe(true);
    expect(get(".map-results").textContent).toContain(ids[5]);
    const source = () => get(".map-clue > a");
    source().onclick = e => e.preventDefault();
    source().click();
    expect(read()?.savedPage).toBe(1);
    mount();
    await expectRows(1);
    expect(document.activeElement).toBe(source());
    expect(mock.mock.calls.every(call => !call[1].has("cursor"))).toBe(true);
    row().click();
    await expectRows(5);
    expect(get(".map-pages")).toBeNull();
    expect(get(".map-results").textContent).not.toContain(ids[5]);
    expect(document.activeElement).toBe(get(".map-results"));
  });

  it("keeps text sources when tiles are unavailable and never steals focus during a slow return", async () => {
    const { mount, api, mock, library } = setup([pin], "saved=all");
    library.set("eldenring", item, true);
    vi.mocked(api.worldData).mockResolvedValue(undefined);
    mock.mockResolvedValue(routes(1));
    mount();
    await expectRows(1);
    expect(get(".world-tiles, .map-locate")).toBeNull();
    expect(get(".map-results").textContent).toContain("暂无地图参照");
    const source = get(".map-clue > a");
    source.onclick = e => e.preventDefault();
    source.click();
    let finish!: (page: MapRoutes) => void;
    mock.mockResolvedValueOnce(routes(1)).mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
    mount();
    await vi.waitFor(() => expect(get(".map-scope button")).toBeTruthy());
    const jump = get(".map-scope button");
    jump.focus();
    finish(routes(1));
    await expectRows(1);
    expect(document.activeElement).toBe(jump);
  });

  it.each(["dataset", "build", "id", "unavailable"])("never mixes unverified saved clues into the map (%s)", async failure => {
    setLocale("en", false);
    const { mount, mock, library } = setup([pin], "saved=all");
    library.set("eldenring", item, true);
    const bad = routes(1);
    bad.items[0]!.name_en = "Other edition";
    if (failure === "dataset") bad.dataset_id = "convergence";
    if (failure === "build") bad.build_id += "-different";
    if (failure === "id") bad.items[0]!.entity_id = other.entity_id;
    if (failure === "unavailable") bad.availability = "no_data";
    mock.mockResolvedValueOnce(routes(1)).mockResolvedValueOnce(bad).mockResolvedValue(routes(1));
    mount();
    await vi.waitFor(() => expect(get(".map-results").textContent).toContain("Retry unverified sources"));
    expect(get(".map-clue")).toBeNull();
    expect(get(".map-scope button").hidden).toBe(true);
    expect(document.body.textContent).not.toContain("Other edition");
    get(".map-results button").click();
    await expectRows(1);
    expect(get(".map-results").textContent).toContain("Test Sword");
  });

  it.each(["all", "pending"])("only retries missing %s sources, keeping the open clue and keyboard focus", async view => {
    const { mount, mock, library, read } = setup([pin], "saved=" + view);
    library.set("eldenring", item, true);
    library.set("eldenring", { ...item, id: other.entity_id }, true);
    const calls: string[] = [];
    let attempts = 0;
    mock.mockImplementation(async (_, params) => {
      const id = params.get("entity_id");
      if (id) calls.push(id);
      if (id !== other.entity_id) return routes(1);
      if (++attempts <= 2) throw new ApiClientError("retry", "http", 503);
      const data = routes(1);
      Object.assign(data.items[0]!, { entity_id: id, member_id: id, route_id: "a".repeat(64) });
      return data;
    });
    mount();
    await expectRows(1);
    get(".map-route-detail > summary").click();
    await vi.waitFor(() => expect(read()?.openRoutes).toHaveLength(1));
    const retry = () => get(".map-results > button");
    retry().focus();
    retry().click();
    await vi.waitFor(() => expect(attempts).toBe(2));
    await vi.waitFor(() => expect(get(".map-results").ariaBusy).toBeNull());
    expect(get(".map-route-detail[open]")).toBeTruthy();
    expect(document.activeElement).toBe(retry());
    retry().click();
    await expectRows(2);
    expect(get(".map-route-detail[open]")).toBeTruthy();
    expect(retry()).toBeNull();
    expect(calls.filter(id => id === weapon)).toHaveLength(1);
    expect(calls.filter(id => id === other.entity_id)).toHaveLength(3);
  });

  it("does not offer to retry a denied saved source or hide other verified clues", async () => {
    const { mount, mock, library } = setup([pin], "saved=all");
    library.set("eldenring", item, true);
    library.set("eldenring", { ...item, id: other.entity_id }, true);
    mock.mockImplementation(async (_, params) => {
      if (params.get("entity_id") === other.entity_id) throw new ApiClientError("此资料未开放。", "http", 403);
      return routes(1);
    });
    mount();
    await expectRows(1);
    expect(get(".map-results").textContent).toContain("此资料未开放。");
    expect(get(".map-results > button")).toBeNull();
    expect(get(".map-clues__item").dataset.routeKey).toBe(weapon);
  });

  it("rereads saved sources after a version change during a retry", async () => {
    const { mount, mock, library } = setup([pin], "saved=all");
    library.set("eldenring", item, true);
    library.set("eldenring", { ...item, id: other.entity_id }, true);
    let changed = false;
    mock.mockImplementation(async (_, params) => {
      const id = params.get("entity_id");
      if (!changed && id === other.entity_id) throw new ApiClientError("offline", "network");
      const data = routes(1);
      if (changed) data.build_id = "updated";
      if (id) Object.assign(data.items[0]!, { entity_id: id, member_id: id, name: changed ? "新版" : "旧版" });
      return data;
    });
    mount();
    await expectRows(1);
    changed = true;
    get(".map-results > button").click();
    await expectRows(2);
    expect(get(".map-results").textContent).not.toContain("旧版");
    expect(mock.mock.calls.filter(([, params]) => params.get("entity_id") === weapon)).toHaveLength(2);
  });

  it("ignores late clue results after a removal and rejects an unsupported owner or a mixed filter", async () => {
    const { mount, mock, library, api } = setup([pin], "saved=all");
    library.set("eldenring", item, true);
    let finish!: (data: MapRoutes) => void;
    mock.mockResolvedValueOnce(routes(1)).mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
    mount();
    await vi.waitFor(() => expect(mock).toHaveBeenCalledTimes(2));
    get(".world-pin").click();
    card().click();
    expect(mock.mock.calls[1]![2]?.aborted).toBe(true);
    finish(routes(1));
    await vi.waitFor(() => expect(get(".map-results").textContent).toContain("暂无符合的收藏物品"));
    expect(get(".map-clue, .world-pin")).toBeNull();
    mock.mockClear();
    api.setDataset("convergence");
    mount();
    expect(mock).not.toHaveBeenCalled();
    const mixed = setup([pin], "saved=pending&q=剑");
    mixed.mount();
    expect(mixed.mock).not.toHaveBeenCalled();
  });

  it("saves the article once across duplicate clues and references without replacing notes or completion", async () => {
    const { library, mount, mock } = setup([pin, { ...pin, layer: "M01" }]);
    const original = { ...item, note: "山下", completed: true };
    library.set("eldenring", original, true);
    const data = routes();
    data.items[0]!.member_id = "er:weapon:22";
    mock.mockResolvedValue(data);
    mount();
    await expectRows(2);
    expect(document.querySelectorAll(".map-clues .save-toggle")).toHaveLength(1);
    expect(card().getAttribute("aria-pressed")).toBe("true");
    card().focus();
    card().click();
    expect(document.activeElement).toBe(card());
    expect(row().textContent).toBe("收藏");
    row().click();
    expect(card().textContent).toBe("已收藏");
    select("pending");
    expect(get(".world-pin")).toBeNull();
    expect(get(".map-matches").textContent).toBe("");
    select("saved");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(2);
    expect(library.list("eldenring")).toEqual([original]);
    expect(mock).toHaveBeenCalledTimes(1);
  });

  it("filters only saved entry ids in this library, including across layers, and restores the filtered card on Back", async () => {
    const { mount, library, read } = setup([pin, { ...other, layer: "M01" },
      { ...pin, kind: "place", entity_id: placeId, entity_type: "location", name: "洞窟" }]);
    library.set("convergence", item, true);
    library.set("eldenring", { ...item, id: "er:weapon:999" }, true);
    library.set("eldenring", { ...item, id: other.entity_id }, true);
    mount();
    await expectRows(2);
    select("saved");
    expect(get(".world-empty").textContent).toContain("切换地图层");
    expect(get(".world-pin")).toBeNull();
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    expect(get(".map-matches").textContent).toContain(other.name);
    row().click();
    expect(library.list("eldenring")).toContainEqual(item);
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(2);
    expect(get(".world-pin").dataset.kind).toBe("item_reference");
    get(".map-matches li:last-child button").click();
    expect(mode().value).toBe("saved");
    expect(get(".world-tiles").dataset.layer).toBe("M01");
    get(".world-expand").click();
    const link = get(".world-card a");
    link.onclick = event => event.preventDefault();
    link.click();
    expect(read()?.world?.mode).toBe("saved");
    mount();
    await expectRows(2);
    expect(document.activeElement).toBe(get(".world-full .world-card a"));
    const detached = card();
    detached.focus();
    detached.click();
    detached.click();
    expect(document.activeElement).toBe(get(".world-full .world-viewport"));
    expect(get(".world-card")).toBeNull();
    expect(get(".world-pin")).toBeNull();
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    expect(library.list("eldenring").map(entry => entry.id)).not.toContain(other.entity_id);
    expect(library.list("convergence")).toEqual([item]);
  });

  it("keeps the other card in a group, reacts to storage changes and leaves unrelated focus alone", async () => {
    setLocale("en", false);
    const { mount, library } = setup([pin, { ...other, name_en: "Other" }]);
    library.set("eldenring", item, true);
    library.set("eldenring", { ...item, id: other.entity_id }, true);
    mount();
    await expectRows(2);
    select("pending");
    get(".world-pin").click();
    expect(document.querySelectorAll(".world-card")).toHaveLength(2);
    expect(card().getAttribute("aria-label")).toBe("Save: Test Sword");
    card().focus();
    card().click();
    expect(document.querySelectorAll(".world-card")).toHaveLength(1);
    expect(document.activeElement).toBe(get(".world-card a"));
    expect(get(".world-card a").textContent).toBe("Other");
    row().focus();
    library.set("eldenring", { ...item, id: other.entity_id, completed: true }, true);
    window.dispatchEvent(new StorageEvent("storage", { key: localStorage.key(0) }));
    expect(document.activeElement).toBe(row());
    expect(get(".world-card")).toBeNull();
    expect(get(".world-empty").hidden).toBe(false);
    expect(get(".world-show-pins").hidden).toBe(true);
    expect(get(".map-matches").textContent).toBe("");
    row().click();
    expect(get(".world-empty").hidden).toBe(true);
    expect(get(".world-pin").dataset.point).toContain(weapon);
    expect(document.activeElement).toBe(row());
    expect(library.list("eldenring")).toContainEqual({ ...item, label: "Test Sword" });
  });

  it("retains session-only saves and discards a stale build's pins, filter and detached controls", async () => {
    const { mount, library, mock, api } = setup();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error(); });
    mount();
    await expectRows(2);
    const old = row();
    old.click();
    expect(get(".map-item-heading [role=status]").textContent).toContain("本次");
    select("saved");
    expect(get(".world-pin")).toBeTruthy();
    mock.mockResolvedValue({ ...routes(), build_id: "version-new" });
    mount();
    await expectRows(2);
    expect(mode()).toBeNull();
    expect(get(".world-pin")).toBeNull();
    expect(get(".map-matches").textContent).toBe("");
    old.click();
    api.setDataset("convergence");
    row().click();
    expect(library.list("eldenring")).toEqual([item]);
    expect(library.list("convergence")).toEqual([]);
  });

  it("keeps a focused list entry across live edits and never promotes a mentioned place to an item pin", async () => {
    const cave = { ...pin, kind: "place", name: "洞窟", entity_id: placeId, entity_type: "location",
      named_only: true, named_references: [clue(1)] };
    const { mount, library } = setup([pin, cave]);
    library.set("eldenring", item, true);
    mount();
    await expectRows(2);
    select("saved");
    const entry = () => get(".map-matches li a");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    entry().focus();
    library.set("eldenring", { ...item, id: placeId, entryType: "location" }, true);
    window.dispatchEvent(new StorageEvent("storage", { key: localStorage.key(1) }));
    expect(document.activeElement).toBe(entry());
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(2);
    select("pending");
    expect(get(".map-matches").textContent).not.toContain("洞窟");
    entry().focus();
    localStorage.clear();
    window.dispatchEvent(new StorageEvent("storage"));
    expect(document.activeElement).toBe(mode());
    expect(row().getAttribute("aria-pressed")).toBe("false");
    expect(get(".map-matches").childElementCount).toBe(0);
  });

  it("drops a filtered list when a paging retry replaces the edition with one without a matching sheet", async () => {
    const { mount, mock } = setup();
    const next = { ...routes(1), build_id: "version-2" };
    mock.mockResolvedValueOnce(routes(21)).mockResolvedValue(next);
    mount();
    await expectRows(20);
    row().click();
    select("saved");
    expect(get(".map-matches li")).toBeTruthy();
    nextPage().click();
    await expectRows(1);
    expect(get(".map-matches li")).toBeNull();
    expect(get(".world-card")).toBeNull();
    expect(mode()).toBeNull();
    expect(mock.mock.calls.map(call => call[1].get("cursor"))).toEqual([null, "20", null]);
  });
});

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

  it.each([
    ["region=Weeping", false, true],
    ["place_id=" + placeId, true, false],
    ["region=Weeping&method=merchant", true, true],
    ["place_id=" + placeId + "&list=clues", true, true],
  ] as const)("keeps location evidence and only links to a different scope for %s", async (query, region, place) => {
    const { mock, mount } = start(query);
    const data = routes(1);
    Object.assign(data.items[0]!, { source_kind: "place_link", place_id: placeId, location_zh: "测试洞窟" });
    mock.mockResolvedValue(data);
    mount();
    await expectRows(1);
    const where = document.querySelector(".map-clue__where")!;
    expect(where.textContent).toContain("啜泣半岛");
    expect(where.textContent).toContain("地区推定");
    expect(where.textContent).toContain("测试洞窟");
    expect(where.querySelector<HTMLAnchorElement>('a[data-route-key^="region/"]')?.hash)
      .toBe(region ? "#/map?region=Weeping" : undefined);
    expect(where.querySelector<HTMLAnchorElement>('a[data-route-key^="place/"]')?.hash)
      .toBe(place ? "#/map?place_id=er%3Aplace%3A10" : undefined);
  });

  it("restores a nearby grace list independently of its route, only for the same build", async () => {
    const { mock, mount, read } = start("scope=base");
    const data = near();
    data.items[0]!.grace_refs = ["a", "b", "c"].map((letter, index) => ({
      ...ref, id: letter.repeat(64), name: "海岸" + index, source: "recorded_location", distances_m: [15 + index],
    }));
    mock.mockResolvedValue(data);
    const group = () => document.querySelector<HTMLDetailsElement>(".map-other-graces")!;
    mount();
    await expectRows(1);
    group().open = true;
    await vi.waitFor(() => expect(read()?.openRoutes).toHaveLength(1));
    mount();
    await expectRows(1);
    expect(group().open).toBe(true);
    expect(group().querySelectorAll("a")).toHaveLength(3);
    expect(document.querySelector(".map-route-detail[open]")).toBeNull();
    mock.mockResolvedValue({ ...data, build_id: "new" });
    mount();
    await expectRows(1);
    expect(group().open).toBe(false);
  });

  it.each(["zh", "en"] as const)("keeps distant sites folded until opened and restores the chosen disclosure (%s)", async locale => {
    setLocale(locale, false);
    const { mock, api, mount, read } = start("list=clues");
    const data = routes(1);
    const row = data.items[0]!;
    row.method = "enemy_drop";
    row.grace_refs = ["a", "b", "c"].map((letter, i) => ({
      ...ref, id: letter.repeat(64), name: "海岸" + i, source: "recorded_location", distances_m: [15 + i],
    }));
    mock.mockResolvedValue(data);
    vi.spyOn(api, "entryDetail").mockResolvedValue({
      status: "found", build_id: data.build_id,
      entry: { availability: "available", entity_id: weapon, name_zh: row.name, name_en: row.name_en },
      sections: [{ kind: "acquisition", availability: "available", data: { records: [{
        acquisition_id: row.acquisition_id, acquisition_type: row.method,
        location: row.grace_refs.map(site => `距赐福「${site.name}」约 ${site.distances_m[0]} 米`).join("；"),
      }] } }],
    });
    const nested = () => document.querySelector<HTMLDetailsElement>(".map-route-detail .acquisition-details")!;
    mount();
    await expectRows(1);
    document.querySelector<HTMLDetailsElement>(".map-route-detail")!.open = true;
    await vi.waitFor(() => expect(nested()).not.toBeNull());
    expect(nested().open).toBe(false);
    expect(nested().querySelector(".acquisition-sites li")?.textContent).toContain("海岸2");
    expect(document.querySelector(".map-clue > strong")?.textContent).toBe(locale === "zh" ? "敌人掉落" : "Enemy Drop");
    expect(document.querySelector(".acquisition-card > strong")).toBeNull();
    const action = document.querySelector<HTMLAnchorElement>(".map-route-detail__item a")!;
    expect(action.hash).toBe(document.querySelector<HTMLAnchorElement>(".map-clues__item")!.hash);
    expect(action.textContent).toBe(locale === "zh" ? "查看词条" : "View entry");
    nested().open = true;
    await vi.waitFor(() => expect(read()?.openRoutes).toHaveLength(2));
    mount();
    await vi.waitFor(() => expect(nested()?.open).toBe(true));
    expect(document.querySelector(".map-other-graces[open]")).toBeNull();
    nested().open = false;
    await vi.waitFor(() => expect(read()?.openRoutes).toHaveLength(1));
    mount();
    await vi.waitFor(() => expect(nested()?.open).toBe(false));
  });

  it("respects a manually folded source without hiding new or previously unloaded sources", async () => {
    const { api, mount, read } = start("list=clues");
    const detail = {
      status: "found", build_id: "version", entry: { availability: "available", entity_id: weapon, name_zh: "测试剑" },
      sections: [{ kind: "acquisition", availability: "available", data: {
        records: routes().items.map(row => ({
          acquisition_id: row.acquisition_id, acquisition_type: row.method, location: "塔楼",
          source_refs: [{ url: "https://first.example/route" }],
        })),
      } }],
    };
    const request = vi.spyOn(api, "entryDetail").mockResolvedValue(detail);
    const panels = () => document.querySelectorAll<HTMLDetailsElement>(".map-route-detail");
    const nested = (i: number) => panels()[i]?.querySelector<HTMLDetailsElement>(".acquisition-details");
    mount();
    await expectRows(2);
    panels()[0]!.open = true;
    await vi.waitFor(() => expect(nested(0)?.open).toBe(true));
    nested(0)!.open = false;
    const action = panels()[0]!.querySelector<HTMLAnchorElement>(".map-route-detail__item a")!;
    action.onclick = event => event.preventDefault();
    action.click();
    const state = read()!.openRoutes;
    let finish!: () => void;
    request.mockReturnValueOnce(new Promise(resolve => { finish = () => resolve(detail); }));
    mount();
    await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    expect(read()!.openRoutes).toEqual(state);
    finish();
    await vi.waitFor(() => expect(nested(0)?.open).toBe(false));
    expect(nested(0)?.textContent).toContain("first.example");
    expect(document.activeElement).toBe(panels()[0]!.querySelector(".map-route-detail__item a"));
    read()!.openRoutes!.push(clue(1).route_id);
    mount();
    await vi.waitFor(() => expect(nested(1)?.open).toBe(true));
    expect(nested(0)?.open).toBe(false);
    expect(document.activeElement).toBe(panels()[0]!.querySelector(".map-route-detail__item a"));
  });

  it.each(["海岸附近", "海岸周边", "海岸附近（第 1 处）"])("links an exact grace caption once without losing qualifiers: %s", async location => {
    const { mock, mount } = start("scope=base");
    const data = near();
    data.items[0]!.location_zh = location;
    mock.mockResolvedValue(data);
    mount();
    await expectRows(1);
    const where = document.querySelector(".map-clue__where")!;
    const link = where.querySelector<HTMLAnchorElement>(".map-grace-link")!;
    expect(link.hash).toBe("#/map?scope=base&grace_id=" + ref.id);
    expect(where.textContent).toContain(location);
    if (location.endsWith("）")) expect(where.querySelector("span")?.textContent).toBe(location);
    else {
      expect(link.textContent).toBe(location);
      expect(where.textContent?.match(/海岸/g)).toHaveLength(1);
    }
  });

  it("paginates by item and keeps the same clue set, radius and filters for the full list", async () => {
    const { mock, mount, navigate } = start(`grace_id=${ref.id}&within_m=50&method=merchant&scope=base`);
    const byItem = { ...routes(62), next_cursor: null, items: near().items, article_route_totals: { [weapon]: 62 } };
    mock.mockResolvedValueOnce(byItem);
    mount();
    await expectRows(1);
    const [endpoint, params] = mock.mock.calls[0]!;
    expect(params.get("group_by")).toBe("article");
    expect(validMapPage(byItem, endpoint, params, "eldenring")).toBe(true);
    expect(document.querySelector(".map-pages")).toBeNull();
    const all = document.querySelector<HTMLAnchorElement>(".map-item-all")!;
    const filters = { grace_id: ref.id, within_m: "50", method: "merchant", scope: "base" };
    const paramsOf = (hash: string) => Object.fromEntries(new URLSearchParams(hash.split("?")[1]));
    expect(paramsOf(all.hash)).toEqual({ ...filters, entity_id: weapon });
    expect(all.textContent).toBe("查看全部线索");
    expect(paramsOf(document.querySelector<HTMLAnchorElement>('[data-route-key="by-clue"]')!.hash))
      .toEqual({ ...filters, list: "clues" });
    const radius = document.querySelector<HTMLSelectElement>(".map-distance")!;
    expect(radius.value).toBe("50");
    radius.value = "100";
    radius.dispatchEvent(new Event("change"));
    expect(paramsOf(navigate.mock.calls[0]![0])).toEqual({ ...filters, within_m: "100" });
  });

  it.each(["list=clues", "entity_id=" + weapon, "route_id=" + clue(0).route_id, "acquisition_id=er-ap:0"])(
    "lists each transaction once while preserving individual record lookups for %s", async query => {
      const { mount, mock } = start(query);
      mock.mockResolvedValueOnce(routes(31));
      mount();
      await expectRows(20);
      expect(mock.mock.calls[0]![1].has("group_by")).toBe(false);
      expect(mock.mock.calls[0]![1].get("offers")).toBe(/^(route|acquisition)_id=/.test(query) ? null : "distinct");
      expect(document.querySelectorAll(".map-clue")).toHaveLength(20);
      expect(document.querySelector(".map-pages span")?.textContent).toBe("1 / 2");
    },
  );

  it("puts located offers first and discloses unresolved menus without hiding priced rows", async () => {
    const pending = (i: number): RouteClue => ({
      ...clue(i), region: null, region_zh: null, region_status: "missing", location: null,
      has_conditions: null, precision: "unknown",
    });
    const { mock, mount } = start("entity_id=" + weapon);
    mock.mockResolvedValueOnce({ ...routes(4), items: [pending(1), clue(2), pending(3), { ...pending(4), has_conditions: true }] });
    mount();
    await expectRows(4);
    const first = document.querySelector(".map-clue")!;
    expect(first.textContent).toContain("啜泣半岛");
    expect(document.querySelectorAll(".map-clues > li > ul > .map-clue")).toHaveLength(2);
    const menus = document.querySelector<HTMLDetailsElement>(".map-pending-menus")!;
    expect(menus.open).toBe(false);
    expect(menus.querySelector("summary")?.textContent).toBe("商人与地点待确认");
    expect(menus.querySelectorAll(".map-clue")).toHaveLength(2);
    expect(menus.textContent).not.toContain("商人购买");
    expect([...menus.querySelectorAll<HTMLAnchorElement>("a[data-acquisition-id]")].map(a => a.dataset.acquisitionId))
      .toEqual(["er-ap:1", "er-ap:3"]);
  });

  it("respects the outer menu state even when the inner route is left open", async () => {
    const { mock, mount, read } = start("entity_id=" + weapon);
    const data = routes(2);
    for (const item of data.items) Object.assign(item, {
      region: null, region_zh: null, region_status: "missing", location: null, has_conditions: null, precision: "unknown",
    });
    mock.mockResolvedValue(data);
    const menus = () => document.querySelector<HTMLDetailsElement>(".map-pending-menus")!;
    const inner = () => menus().querySelector<HTMLDetailsElement>(".map-route-detail")!;
    mount();
    await expectRows(2);
    menus().open = true;
    await vi.waitFor(() => expect(read()?.openRoutes).toHaveLength(1));
    mount();
    await expectRows(2);
    expect(menus().open).toBe(true);
    expect(inner().open).toBe(false);
    inner().open = true;
    await vi.waitFor(() => expect(read()?.openRoutes).toHaveLength(2));
    menus().open = false;
    await vi.waitFor(() => expect(read()?.openRoutes).toEqual([clue(0).route_id]));
    mount();
    await expectRows(2);
    expect(menus().open).toBe(false);
    expect(inner().open).toBe(true);
  });

  it("requests verified shop grouping before article pagination without adding it to entry links", async () => {
    const { mount, mock } = start("method=merchant");
    mock.mockResolvedValueOnce({ ...routes(2), items: [clue(0)], article_route_totals: { [weapon]: 2 } });
    mount();
    await expectRows(1);
    const params = mock.mock.calls[0]![1];
    expect(params.get("group_by")).toBe("article");
    expect(params.get("offers")).toBe("distinct");
    const all = document.querySelector<HTMLAnchorElement>(".map-item-all")!;
    expect(all.hash).toContain("entity_id=");
    expect(all.hash).not.toContain("offers=");
  });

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
    expect(document.querySelector(".map-scope")?.textContent).toContain("当前列表不限距离");
    expect(mock.mock.calls[0]![1].has("within_m")).toBe(false);
    const hash = document.querySelector<HTMLAnchorElement>(".map-graces a")!.hash;
    expect(Object.fromEntries(new URLSearchParams(hash.split("?")[1]))).toEqual({
      grace_id: ref.id, within_m: "25", scope: "base",
    });
  });

  it.each(["25", "10001", ""])("uses the pending radius only for the chosen grace link and preview (%s)", async radius => {
    setLocale("en", false);
    const query = new URLSearchParams("view=graces&q=海岸&scope=base&method=merchant&region=Weeping");
    if (radius) query.set("within_m", radius);
    const { mock, mount, api } = start(query.toString());
    const pin = { entity_id: placeId, name: ref.name, name_en: ref.name_en, kind: "grace", grace_id: ref.id,
      entity_type: "location", layer: "M00", x: 4010, y: 8100, region: "Weeping", scope: "base", route_total: 2 };
    const world = vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "grace-pins" ? { items: [pin], build_id: "version", dataset_id: "eldenring",
        availability: "available", total: 1 } : undefined);
    const site = { ...ref, identity: "entity" as const, entity_id: placeId };
    const sites = { ...grace, items: [{ ...grace.items[0]!, ...site }] };
    const nearby = routes(1);
    nearby.items[0]!.grace_refs = [{ ...site, source: "recorded_location", distances_m: [15] }];
    mock.mockImplementation(async (mode, params) => mode === "graces" ? sites
      : params.has("grace_id") ? nearby : routes(1));
    mount();
    await vi.waitFor(() => expect(document.querySelector(".world-preview a")).not.toBeNull());
    const filters = { scope: "base", method: "merchant", region: "Weeping" };
    const chosen = { ...filters, grace_id: ref.id, ...(radius === "25" ? { within_m: radius } : {}) };
    const initial = world.mock.calls.find(([end]) => end === "grace-pins")![1]!;
    expect(Object.fromEntries(initial)).toEqual({ ...filters, q: "海岸" });
    expect(mock.mock.calls[0]![1].has("within_m")).toBe(false);
    for (const selector of [".map-graces a", ".world-card a:last-child"]) {
      const link = document.querySelector<HTMLAnchorElement>(selector)!;
      link.focus();
      expect(document.activeElement).toBe(link);
      expect(Object.fromEntries(new URLSearchParams(link.hash.split("?")[1]))).toEqual(chosen);
    }
    const preview = mock.mock.calls.find(([, params]) => params.has("grace_id"))![1];
    expect(Object.fromEntries(preview)).toEqual({ ...chosen, group_by: "article", limit: "3" });
    const hint = document.querySelector(".map-scope")!.textContent;
    if (radius === "25") expect(hint).toContain("The current list includes all distances.");
    else expect(hint).toBe("");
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
    await expectRows(1, true);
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
    expect(jump).toBeInstanceOf(HTMLAnchorElement);
    expect((jump as HTMLAnchorElement).hash).toContain("entity_id=er%3Aweapon%3A20");
    const card = document.createElement("li");
    card.className = "acquisition-card";
    card.dataset.acquisitionId = "er-ap:0";
    card.dataset.acquisitionMethod = "merchant";
    list.append(card);
    await vi.waitFor(() => expect(card.querySelector("a")?.hash).toBe("#/map?grace_id=" + ref.id));
    expect(card.querySelector(".acquisition-details:not([open]) .acquisition-location-links a")).toBe(card.querySelector("a"));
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
    await expectRows(2);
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

  it("keeps one map status when the page chunk arrives before its clues", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "原版", available: true, capabilities: { map_routes: true } },
    ] });
    let finish!: (value: MapRoutes) => void;
    const request = vi.spyOn(api, "mapPage").mockReturnValue(new Promise(resolve => { finish = resolve; }));
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    history.replaceState(null, "", "/ui/?dataset=eldenring&lang=zh#/home");
    dispose = createApp(document.body, { api });
    await vi.waitFor(() => expect(document.querySelector(".nav-places")).not.toBeNull());
    history.pushState(null, "", "#/map");
    window.dispatchEvent(new PopStateEvent("popstate"));
    const pending = document.querySelector(".content-panel > .map-loading");
    expect(pending?.getAttribute("role")).toBe("status");
    expect(pending?.textContent).toBe("正在载入地图…");
    await vi.waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(document.querySelector(".map-overview > .map-loading")).toBe(pending);
    expect(document.querySelector(".content-panel > .state-panel--loading")).toBeNull();
    finish(routes());
    await expectRows(2);
    expect(pending?.isConnected).toBe(false);
  });

  it.each(["", "view=places", "view=graces"])("clears an unsent map search on the current address %s", async query => {
    history.replaceState(null, "", "/ui/#/map" + (query ? "?" + query : ""));
    const { mount, navigate } = start(query);
    mount();
    const input = document.querySelector("input")!;
    input.value = "长剑";
    document.querySelector<HTMLAnchorElement>(".map-filter .text-link")!.click();
    expect(input.value).toBe("");
    expect(document.activeElement).toBe(input);
    expect(navigate).not.toHaveBeenCalled();
  });

  it.each([".map-clue > a", ".map-filter .text-link", "nav a:last-child", ".map-grouping a:last-child"])(
    "restores %s on successive Back and Forward visits to the same list", async selector => {
      const { mount, read, navigate } = start("method=merchant");
      const target = () => document.querySelector<HTMLAnchorElement>(selector)!;
      mount();
      await expectRows(2);
      const hash = target().hash;
      document.querySelector(".map-rail")!.scrollTop = 172;
      target().onclick = event => event.preventDefault();
      target().click();
      if (selector.includes("grouping")) expect(navigate).toHaveBeenCalledWith(hash, "region");
      const key = read()?.focus;
      expect(key).toBeTruthy();
      for (let visit = 0; visit < 2; visit++) {
        mount();
        await expectRows(2);
        expect(document.activeElement).toBe(target());
        expect(document.querySelector(".map-rail")!.scrollTop).toBe(172);
        expect(read()?.focus).toBe(key);
      }
    },
  );

  it.each(["editing", "wheel", "outside"])("does not take focus or scroll when a delayed ordinary return follows %s", async reason => {
    const { mount, mock, read } = start("q=测试剑");
    mount();
    await expectRows(2);
    Object.assign(read()!, { focus: weapon, y: 530, listY: 96 });
    let finish!: (data: MapRoutes) => void;
    mock.mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
    mount();
    if (reason === "editing") document.querySelector("input")!.focus();
    else if (reason === "outside") document.body.appendChild(document.createElement("button")).focus();
    else window.dispatchEvent(new Event("wheel"));
    const owner = document.activeElement;
    finish(routes());
    await expectRows(2);
    expect(document.activeElement).toBe(owner);
    expect(document.querySelector(".map-rail")!.scrollTop).toBe(0);
    expect(window.scrollTo).not.toHaveBeenCalled();
  });

  it("keeps the selected radius focused when its controls load after the filter navigation", async () => {
    const { mount, navigate, read } = start("grace_id=" + "a".repeat(64) + "&within_m=50");
    const radius = () => document.querySelector<HTMLSelectElement>(".map-distance")!;
    mount();
    await expectRows(2);
    radius().value = "25";
    radius().dispatchEvent(new Event("change"));
    expect(navigate).toHaveBeenCalledWith("#/map?grace_id=" + "a".repeat(64) + "&within_m=25", "filters");
    const next = start("grace_id=" + "a".repeat(64) + "&within_m=25", {
      key: "", cursors: [], filterIndex: read()?.filterIndex,
    });
    next.mount();
    await expectRows(2);
    expect(document.activeElement).toBe(radius());
    expect(radius().value).toBe("25");
    document.querySelector("input")!.value = "测试剑";
    radius().value = "";
    radius().dispatchEvent(new Event("change"));
    const params = new URLSearchParams(next.navigate.mock.calls[0]![0].split("?")[1]);
    expect(Object.fromEntries(params)).toEqual({ grace_id: "a".repeat(64), q: "测试剑" });
  });

  it.each(["input", "button[type=submit]"])("keeps the keyboard in the search form after submitting from %s", async selector => {
    const { mount, navigate, read } = start();
    const target = () => document.querySelector<HTMLElement>(".map-filter " + selector)!;
    const input = () => document.querySelector<HTMLInputElement>(".map-filter input")!;
    mount();
    await expectRows(2);
    input().value = "未找到";
    target().focus();
    document.querySelector("form")!.requestSubmit();
    const query = new URLSearchParams({ q: "未找到" }).toString();
    expect(navigate).toHaveBeenCalledWith("#/map?" + query, "filters");
    const next = start(query, { key: "", cursors: [], filterIndex: read()?.filterIndex });
    next.mock.mockResolvedValue(routes(0));
    next.mount();
    expect(document.activeElement).toBe(target());
    expect(input().value).toBe("未找到");
    await vi.waitFor(() => expect(document.querySelector(".map-empty")).toBeTruthy());
    expect(document.activeElement).toBe(target());
    next.mount();
    input().focus();
    input().value = "正在重新输入";
    await vi.waitFor(() => expect(document.querySelector(".map-empty")).toBeTruthy());
    expect(document.activeElement).toBe(input());
    expect(input().value).toBe("正在重新输入");
  });

  it.each([200, 403, 503])("resubmits the same search without adding history, retrying only temporary failures (%s)", async status => {
    const query = new URLSearchParams({ q: "夜与火" }).toString();
    history.replaceState(null, "", "/ui/#/map?" + query);
    const { mount, navigate, mock } = start(query);
    if (status !== 200) mock.mockRejectedValueOnce(new ApiClientError("错误", "http", status));
    mount();
    const input = document.querySelector("input")!;
    input.focus();
    input.value += " ";
    const submit = () => document.querySelector("form")!.requestSubmit();
    submit();
    expect(navigate).not.toHaveBeenCalled();
    expect(mock).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(document.querySelector(".map-results")?.hasAttribute("aria-busy")).toBe(false));
    expect(Boolean(document.querySelector(".map-results > button"))).toBe(status === 503);
    submit();
    submit();
    expect(navigate).not.toHaveBeenCalled();
    expect(mock).toHaveBeenCalledTimes(status === 503 ? 2 : 1);
    expect(input.value).toBe("夜与火");
    if (status !== 403) await expectRows(2);
    expect(document.activeElement).toBe(input);
  });

  it("leaves an edited search alone when the next results page finishes", async () => {
    const { mount, mock } = start("q=测试");
    mock.mockResolvedValueOnce(routes(21)).mockResolvedValueOnce(routes(21, 20));
    mount();
    await expectRows(20);
    nextPage().focus();
    nextPage().click();
    const input = document.querySelector("input")!;
    input.focus();
    input.value = "新搜索";
    await expectRows(1);
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("新搜索");
  });

  it("keeps filters available and focused through consecutive changes, back and Escape", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "原版", available: true, capabilities: { map_routes: true } },
    ] });
    const request = vi.spyOn(api, "mapPage").mockResolvedValue(routes());
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    history.replaceState(null, "", "/ui/?dataset=eldenring&lang=zh#/map");
    dispose = createApp(document.body, { api });
    const toggle = () => document.querySelector<HTMLButtonElement>(".map-filter-more")!;
    const field = (label: string) => document.querySelector<HTMLSelectElement>(`select[aria-label="${label}"]`)!;
    async function change(label: string, value: string) {
      const current = field(label);
      current.focus();
      current.value = value;
      current.dispatchEvent(new Event("change", { bubbles: true }));
      await expectRows(2);
      expect(field(label)).not.toBe(current);
      expect(document.activeElement).toBe(field(label));
      expect(toggle().getAttribute("aria-expanded")).toBe("true");
    }
    await expectRows(2);
    toggle().click();
    await change("物品类型", "loot:stones");
    const first = { state: history.state, url: location.href };
    await change("物品归属", "base");
    expect(location.hash).toBe("#/map?loot=stones&scope=base");
    expect(request).toHaveBeenCalledTimes(3);
    history.replaceState(first.state, "", first.url);
    window.dispatchEvent(new PopStateEvent("popstate"));
    await expectRows(2);
    expect(toggle().getAttribute("aria-expanded")).toBe("true");
    expect(field("物品类型").value).toBe("loot:stones");
    expect(document.activeElement).toBe(field("物品类型"));
    field("物品类型").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(toggle().getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(toggle());
    expect(history.state.mapView.filtersOpen).toBe(false);
  });

  it("returns focus to the filter trigger when revisiting a closed filter panel", async () => {
    const { mount } = start("loot=stones&scope=base");
    const toggle = () => document.querySelector<HTMLButtonElement>(".map-filter-more")!;
    mount();
    await expectRows(2);
    toggle().click();
    toggle().click();
    const closed = toggle();
    mount();
    await expectRows(2);
    expect(toggle()).not.toBe(closed);
    expect(document.activeElement).toBe(toggle());
    expect(toggle().getAttribute("aria-expanded")).toBe("false");
  });

  it("restores the search control and keeps the pending radius scoped across Back and Forward", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "原版", available: true, capabilities: { map_routes: true } },
    ] });
    vi.spyOn(api, "mapPage").mockImplementation(async mode => mode === "graces" ? grace : routes(1));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const query = { view: "graces", scope: "base", method: "merchant", within_m: "25" };
    history.replaceState(null, "", "/ui/?dataset=eldenring&lang=zh#/map?" + new URLSearchParams(query));
    dispose = createApp(document.body, { api });
    const search = () => document.querySelector<HTMLButtonElement>(".world-search-visible")!;
    const params = (hash: string) => Object.fromEntries(new URLSearchParams(hash.split("?")[1]));
    await expectRows(1, true);
    const first = search();
    first.focus();
    expect(document.activeElement).toBe(first);
    first.click();
    await vi.waitFor(() => expect(first.isConnected).toBe(false));
    await expectRows(1, true);
    expect(params(location.hash)).toEqual({ ...query, region: "Weeping" });
    history.back();
    await vi.waitFor(() => expect(document.activeElement).toBe(search()));
    expect(params(location.hash)).toEqual(query);
    history.forward();
    await vi.waitFor(() => expect(params(location.hash)).toEqual({ ...query, region: "Weeping" }));
    await expectRows(1, true);
    search().focus();
    search().click();
    expect(document.activeElement).toBe(document.querySelector(".map-results"));
    expect(params(document.querySelector<HTMLAnchorElement>(".map-graces a")!.hash)).toEqual({
      scope: "base", method: "merchant", region: "Weeping", within_m: "25", grace_id: ref.id,
    });
  });

  it("keeps a translated route in place on the same page without focusing its link", async () => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "原版", available: true, capabilities: { map_routes: true } },
    ] });
    vi.spyOn(api, "mapPage").mockImplementation(async (_, params) => routes(22, Number(params.get("cursor"))));
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    history.replaceState(null, "", "/ui/?dataset=eldenring&lang=zh#/map?method=merchant&list=clues");
    dispose = createApp(document.body, { api });
    await vi.waitFor(() => expect(nextPage()).toBeTruthy());
    nextPage().click();
    await vi.waitFor(() => expect(nextPage().disabled).toBe(true));
    const rail = () => document.querySelector<HTMLElement>(".map-rail")!;
    const old = rail();
    const row = old.querySelectorAll<HTMLElement>(".map-clue")[1]!;
    row.querySelector("details")!.open = true;
    await vi.waitFor(() => expect(history.state.mapView.openRoutes).toEqual([clue(21).route_id]));
    old.scrollTop = 420;
    vi.spyOn(old, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 120, 320, 480));
    vi.spyOn(old.querySelector(".map-clue")!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 100, 320, 90));
    vi.spyOn(row, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 200, 320, 280));
    vi.spyOn(HTMLAnchorElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.routeKey !== clue(21).route_id) return new DOMRect(0, 130, 60, 24);
      return new DOMRect(0, old.contains(this) ? 240 : 310, 60, 24);
    });
    const toggle = () => document.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
    toggle();
    await expectRows(2);
    expect(rail().querySelector(".map-results")?.getAttribute("aria-label")).toBe("How to obtain");
    expect(nextPage().disabled).toBe(true);
    expect(rail().querySelector(".map-route-detail[open]")?.getAttribute("data-route-id")).toBe(clue(21).route_id);
    await vi.waitFor(() => expect(rail().scrollTop).toBe(490));
    expect(document.activeElement).toBe(document.body);
    toggle();
    await expectRows(2);
    expect(rail().querySelector(".map-results")?.getAttribute("aria-label")).toBe("获取方式");
  });

  it("retains the route position without moving keyboard focus away from the language switch", async () => {
    const { mount, read } = start("method=merchant&list=clues");
    mount();
    await expectRows(2);
    Object.assign(read()!, { reading: clue(0).route_id, listY: 270 });
    mount();
    const toggle = document.body.appendChild(document.createElement("button"));
    toggle.className = "lang-toggle";
    toggle.focus();
    await expectRows(2);
    expect(document.querySelector(".map-rail")!.scrollTop).toBe(270);
    expect(document.activeElement).toBe(toggle);
  });

  it.each(["place", "wheel", "missing", "other history"])("guards the place reading position on locale change: %s", async scenario => {
    const { mount, mock, read } = start("view=places");
    mock.mockImplementation(async mode => mode === "places" ? places : routes());
    mount();
    await expectRows(1, true);
    const rail = () => document.querySelector<HTMLElement>(".map-rail")!;
    const link = rail().querySelector<HTMLAnchorElement>(".map-places li > a")!;
    rail().scrollTop = 350;
    vi.spyOn(rail(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 60, 350, 600));
    vi.spyOn(link.parentElement!, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 290, 350, 90));
    vi.spyOn(HTMLAnchorElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      return new DOMRect(0, this === link ? 300 : 280, 150, 32);
    });
    if (scenario === "other history") read()!.key = "different";
    if (scenario === "missing") mock.mockResolvedValueOnce({ ...places, items: [{ ...places.items[0]!, id: "er:place:80" }] });
    setLocale("en", false);
    mount();
    if (scenario === "wheel") window.dispatchEvent(new Event("wheel"));
    await expectRows(1, true);
    expect(document.activeElement).toBe(document.body);
    expect(rail().scrollTop).toBe(scenario === "place" ? 330 : 0);
    if (scenario !== "place") expect(window.scrollTo).not.toHaveBeenCalled();
  });

  async function returningClues(linkY?: number, maxTop = Infinity) {
    const { mount, mock, api, read, navigate } = start("list=clues");
    const data = routes();
    data.items[1]!.member_id = "er:weapon:21";
    mock.mockResolvedValue(data);
    mount();
    await expectRows(2);
    Object.assign(read()!, { focus: clue(1).route_id, y: 1200, listY: 276, linkY, openRoutes: data.items.map(r => r.route_id) });

    const finish: Array<() => void> = [];
    const request = vi.spyOn(api, "entryDetail").mockImplementation(member => new Promise(resolve => {
      const index = data.items.findIndex(r => r.member_id === member);
      finish[index] = () => resolve({
        status: "found", build_id: "version", entry: { entity_id: member, availability: "available", name_zh: "测试剑" },
        sections: [{ kind: "acquisition", availability: "available", data: {
          records: [{ acquisition_id: clue(index).acquisition_id, acquisition_type: "merchant", location: "测试地点" }],
        } }],
      });
    }));
    mount();
    const rail = document.querySelector<HTMLElement>(".map-rail")!;
    let top = 0;
    Object.defineProperty(rail, "scrollTop", {
      get: () => top,
      set: (value: number) => { top = rail.querySelector(".acquisition-card") ? Math.min(value, maxTop) : 0; },
    });
    await vi.waitFor(() => expect(request).toHaveBeenCalledTimes(2));
    const target = rail.querySelectorAll<HTMLAnchorElement>(".map-clue > a")[1]!;
    expect(document.activeElement).toBe(target);
    expect(window.scrollTo).toHaveBeenCalledTimes(1);
    finish[1]!();
    await vi.waitFor(() => expect(rail.querySelectorAll(".acquisition-card")).toHaveLength(1));
    expect(rail.scrollTop).toBe(0);
    expect(window.scrollTo).toHaveBeenCalledTimes(1);
    return { rail, target, navigate, read, finish: async () => {
      finish[0]!();
      await vi.waitFor(() => expect(rail.querySelectorAll(".acquisition-card")).toHaveLength(2));
    } };
  }

  it.each(["missing target", "early interaction"])("skips open-clue focus and scroll on %s", async reason => {
    const { mount, read } = start("list=clues");
    mount();
    await expectRows(2);
    Object.assign(read()!, {
      focus: clue(reason === "missing target" ? 9 : 1).route_id, y: 1200, listY: 276, openRoutes: [clue(0).route_id],
    });
    mount();
    if (reason === "early interaction") window.dispatchEvent(new Event("wheel"));
    await vi.waitFor(() => expect(document.querySelector(".map-route-detail[open]")).toBeTruthy());
    expect(document.activeElement).toBe(document.body);
    expect(window.scrollTo).not.toHaveBeenCalled();
  });

  it("returns to the clicked link inside the exact reopened clue", async () => {
    const { api, mount, read } = start("list=clues");
    vi.spyOn(api, "entryDetail").mockImplementation(async member => ({
      status: "found", build_id: "version", entry: { entity_id: member, availability: "available", name_zh: "测试剑" },
      sections: [{ kind: "acquisition", availability: "available", data: {
        records: routes().items.map(row => ({ acquisition_id: row.acquisition_id, acquisition_type: row.method, location: "测试地点" })),
      } }],
    }));
    mount();
    await expectRows(2);
    for (const panel of document.querySelectorAll<HTMLDetailsElement>(".map-route-detail")) panel.open = true;
    const links = () => document.querySelectorAll<HTMLAnchorElement>(".map-route-detail__item a");
    await vi.waitFor(() => expect(links()).toHaveLength(2));
    const clicked = links()[1]!;
    clicked.onclick = e => e.preventDefault();
    clicked.click();
    expect(read()?.focus).toBe(clue(1).route_id);
    expect(read()?.detailLink).toBe(clicked.hash);
    mount();
    await vi.waitFor(() => expect(links()).toHaveLength(2));
    expect(document.activeElement).toBe(links()[1]);
  });

  it("stops waiting for overdue reopened clues", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const { rail, finish } = await returningClues();
      await vi.advanceTimersByTimeAsync(3100);
      await finish();
      expect(rail.scrollTop).toBe(0);
      expect(window.scrollTo).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("anchors a second return to the link clicked while earlier clues were loading", async () => {
    const { rail, target, read, finish } = await returningClues(581, 176);
    const bounds = vi.spyOn(target, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 581, 60, 32));
    target.addEventListener("click", event => event.preventDefault());
    target.click();
    expect(read()?.linkY).toBe(581);
    bounds.mockReturnValue(new DOMRect(0, 794, 60, 32));
    await finish();
    expect(rail.scrollTop).toBe(176);
    expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 37, behavior: "instant" });
    expect(document.activeElement).toBe(target);
    target.click();
    expect(read()?.linkY).toBeUndefined();
  });

  it("restores the rail and page once after all reopened clues settle without refocusing", async () => {
    const { rail, target, finish } = await returningClues();
    const focus = vi.spyOn(target, "focus");
    await finish();
    expect(document.activeElement).toBe(target);
    expect(focus).not.toHaveBeenCalled();
    expect(rail.scrollTop).toBe(276);
    expect(window.scrollTo).toHaveBeenCalledTimes(2);
    expect(window.scrollTo).toHaveBeenLastCalledWith({ top: 1200, behavior: "instant" });
    rail.setAttribute("aria-busy", "true");
    await Promise.resolve();
    expect(window.scrollTo).toHaveBeenCalledTimes(2);
  });

  it.each(["viewport", "rail", "visible"])("checks the returned link against the new %s after details settle", async mode => {
    const { rail, target, finish } = await returningClues();
    const top = mode === "viewport" ? innerHeight + 24 : 380;
    vi.spyOn(target, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 80, 32));
    vi.spyOn(rail, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 390, mode === "rail" ? 310 : 1600));
    target.scrollIntoView = vi.fn();
    await finish();
    if (mode === "visible") expect(target.scrollIntoView).not.toHaveBeenCalled();
    else expect(target.scrollIntoView).toHaveBeenCalledWith({ block: "center", behavior: "instant" });
    expect(document.activeElement).toBe(target);
  });

  it.each(["wheel", "touchstart", "pointerdown", "keydown", "scroll", "filter", "blur", "removed"])(
    "yields the open-clue return to %s before the final response", async reason => {
      const { rail, target, finish, navigate } = await returningClues();
      if (reason === "scroll") rail.scrollTop = 30;
      else if (reason === "removed") target.remove();
      else if (reason === "blur") document.querySelector("input")!.focus();
      else if (reason === "filter") {
        const filter = document.querySelector("select")!;
        filter.value = "Weeping";
        filter.dispatchEvent(new Event("change", { bubbles: true }));
        expect(navigate).toHaveBeenCalled();
      } else window.dispatchEvent(new Event(reason));
      const owner = document.activeElement;
      await finish();
      expect(document.activeElement).toBe(owner);
      expect(rail.scrollTop).toBe(reason === "scroll" ? 30 : 0);
      expect(window.scrollTo).toHaveBeenCalledTimes(1);
    },
  );

  it("restores the exact route on a late page and discards cursors from a stale version", async () => {
    const { mount, mock, read } = start();
    mock.mockResolvedValueOnce(routes(21)).mockResolvedValueOnce(routes(21, 20))
      .mockResolvedValueOnce(routes(21, 20)).mockRejectedValueOnce(new ApiClientError("changed", "http", 409))
      .mockResolvedValueOnce(routes(21));
    mount();
    await vi.waitFor(() => expect(nextPage()).toBeTruthy());
    nextPage().click();
    await vi.waitFor(() => expect(nextPage().disabled).toBe(true));
    document.querySelector<HTMLButtonElement>(".map-filter-more")!.click();
    const link = document.querySelector<HTMLAnchorElement>(".map-clue > a")!;
    link.onclick = event => event.preventDefault();
    link.click();
    expect(read()?.focus).toBe(clue(20).route_id);
    expect(read()?.cursors).toEqual(["20"]);
    mount();
    await vi.waitFor(() => expect(document.activeElement?.getAttribute("data-route-key")).toBe(clue(20).route_id));
    expect(document.querySelector(".map-filter--open .map-filter-more")?.getAttribute("aria-expanded")).toBe("true");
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
    await expectRows(1, true);
    expect(mock.mock.calls[0]![0]).toBe("places");
    expect(mock.mock.calls[0]![1].has("entity_id")).toBe(false);
    const link = document.querySelector<HTMLAnchorElement>(".map-places a")!;
    expect(link.textContent).toBe("Test Cave");
    expect(Object.fromEntries(new URLSearchParams(link.hash.split("?")[1]))).toEqual({
      place_id: placeId, region: "Weeping", entity_type: "weapon", scope: "base", method: "pickup",
    });
    expect(link.parentElement!.querySelector("small")?.textContent).toContain("Weeping");
    expect(link.parentElement!.textContent).not.toMatch(/\d+ (entries|clues)/);
  });

  it.each(["tools", "zoom", "layer"])("keeps the live map and its %s in place when matching markers arrive", async action => {
    const { mount, api, mock } = start();
    let finish!: (routes: MapRoutes) => void;
    mock.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    mount();
    const get = (s: string) => document.querySelector<HTMLElement>(s)!;
    await vi.waitFor(() => expect(get(".world-atlas[aria-busy=true]")).not.toBeNull());
    const tiles = get(".world-tiles"), layer = get('.world-layer[data-layer="underground"]');
    const summary = get(".world-controls summary"), plus = get(".world-step + button");
    layer.click();
    if (action !== "layer") summary.click();
    if (action === "zoom") plus.click();
    const selected = action === "tools" ? summary : action === "zoom" ? plus : layer;
    selected.focus();
    const firstView = tiles.dataset.center;
    finish(routes());
    await vi.waitFor(() => expect(get(".world-expand")).not.toBeNull());
    expect(get(".world-tiles")).toBe(tiles);
    expect(tiles.dataset.center).toBe(firstView);
    expect(get(".world-controls").hasAttribute("open")).toBe(action !== "layer");
    expect(document.activeElement).toBe(selected);
    plus.click();
    expect(get(".world-zoom").textContent).toBe(action === "zoom" ? "4×" : "2×");
    expect(get(".world-atlas[aria-busy=true]")).toBeNull();
    expect(get(".world-region")).not.toBeNull();
  });

  it("starts the sheet and shows default clues before slow pins arrive, retaining focus", async () => {
    const { mount, api } = start();
    let finish!: () => void;
    const pending = new Promise<void>(resolve => { finish = resolve; });
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : pending);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      mount();
      await vi.advanceTimersByTimeAsync(0);
      const tiles = document.querySelector(".world-atlas[aria-busy=true] .world-tiles");
      expect(tiles).not.toBeNull();
      const link = document.querySelector<HTMLAnchorElement>(".map-clues__item")!;
      link.focus();
      expect(document.querySelector(".world-pin")).toBeNull();
      finish();
      await vi.advanceTimersByTimeAsync(0);
      expect(document.querySelector(".world-atlas[aria-busy=true]")).toBeNull();
      expect(document.querySelector(".world-tiles")).toBe(tiles);
      expect(document.activeElement).toBe(link);
    } finally {
      vi.useRealTimers();
    }
  });

  it.each(["basemap", "landmarks", "grace-pins"])("retries only missing %s after paging and keeps the live clues", async failed => {
    const { mount, api, mock } = start();
    mock.mockResolvedValueOnce(routes(21)).mockResolvedValueOnce(routes(21, 20));
    const pin = { entity_id: weapon, name: "测试剑", name_en: null, kind: "item_reference", layer: "M01",
      x: 2300, y: 2700, entity_type: "weapon", region: null, scope: "base", route_total: 2 };
    const landmarks = { items: [pin], build_id: "version", dataset_id: "eldenring", availability: "available", total: 1 };
    let resume!: () => void;
    let ready = false;
    const world = vi.spyOn(api, "worldData").mockImplementation(async end => {
      if (end === failed) {
        if (!ready) throw new Error("offline");
        await new Promise<void>(resolve => { resume = resolve; });
      }
      return end === "basemap" ? testMap : end === "landmarks" ? landmarks : undefined;
    });
    const get = (s: string) => document.querySelector<HTMLElement>(s)!;
    mount();
    await vi.waitFor(() => expect(get(".map-retry")).not.toBeNull());
    await expectRows(20);
    nextPage().click();
    await expectRows(1);
    const card = get(".map-route-detail");
    card.setAttribute("open", "");
    if (failed !== "basemap") {
      get('.world-layer[data-layer="realm_of_shadow"]').click();
      get(".world-step + button").click();
    }
    const center = get(".world-tiles")?.dataset.center;
    const retry = get(".map-retry");
    ready = true;
    retry.focus();
    retry.click();
    retry.click();
    expect(retry.getAttribute("aria-busy")).toBe("true");
    expect(get(".map-route-detail[open]")).toBe(card);
    expect(world.mock.calls.map(([end]) => end)).toEqual(["basemap", "landmarks", "grace-pins", failed]);
    resume();
    await vi.waitFor(() => expect(get(".map-retry")).toBeNull());
    if (center) {
      expect(get(".world-tiles").dataset.layer).toBe("M10");
      expect(get(".world-tiles").dataset.center).toBe(center);
    }
    expect(document.activeElement).toBe(get(".world-viewport"));
    expect(get(".map-route-detail[open]")).toBe(card);
    expect(document.querySelectorAll(".map-locate")).toHaveLength(1);
    expect(mock.mock.calls.map(([, params]) => params.get("cursor"))).toEqual([null, "20"]);
  });

  it("updates the empty list when a search finds pins only on retry", async () => {
    const { mount, api, mock } = start("q=测试洞窟");
    const pin = { entity_id: placeId, name: "测试洞窟", name_en: null, kind: "place", layer: "M00",
      x: 5000, y: 5000, entity_type: "location", region: null, scope: "base", route_total: 0 };
    let offline = true;
    mock.mockResolvedValue(routes(0));
    vi.spyOn(api, "worldData").mockImplementation(async end => {
      if (end === "basemap") return testMap;
      if (end !== "landmarks") return;
      if (offline) throw new Error("offline");
      return { items: [pin], build_id: "version", dataset_id: "eldenring", availability: "available", total: 1 };
    });
    const get = (s: string) => document.querySelector<HTMLElement>(s)!;
    mount();
    await vi.waitFor(() => expect(get(".map-retry")).not.toBeNull());
    get(".map-retry").focus();
    get(".map-retry").click();
    await vi.waitFor(() => expect(get(".map-retry").hasAttribute("aria-busy")).toBe(false));
    expect(document.activeElement).toBe(get(".map-retry"));
    offline = false;
    get(".map-retry").click();
    get(".map-filter input").focus();
    await vi.waitFor(() => expect(get(".map-retry")).toBeNull());
    expect(get(".map-results").textContent).toContain("仅有地图标记");
    expect(get(".map-empty")).toBeNull();
    expect(get(".map-matches")).toBeTruthy();
    expect(document.activeElement).toBe(get(".map-filter input"));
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
    get(".world-step + button")!.click();
    get(".world-viewport")!.focus();
    const center = get(".world-tiles")!.dataset.center;
    finish(routes());
    await expectRows(2);
    expect(get(".world-atlas[aria-busy=true]")).toBeNull();
    expect(get(".world-tiles")?.dataset.layer).toBe("M01");
    expect(get(".world-tiles")?.dataset.center).toEqual(center);
    expect(read()?.world?.zoom).toBe(2);
    expect(document.activeElement).toBe(get(".world-viewport"));
  });

  it("does not show an earlier basemap after a failed read is retried", async () => {
    const { mount, api, mock } = start();
    let fail!: (error: Error) => void;
    mock.mockReturnValueOnce(new Promise((_, reject) => { fail = reject; })).mockReturnValue(new Promise(() => {}));
    let oldSheet!: (sheet: typeof testMap) => void;
    let requested = 0;
    vi.spyOn(api, "worldData").mockImplementation(async end =>
      end === "basemap" && ++requested === 1 ? new Promise(resolve => { oldSheet = resolve; }) : undefined);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      mount();
      await vi.advanceTimersByTimeAsync(230);
      fail(new Error("offline"));
      await vi.advanceTimersByTimeAsync(1);
      document.querySelector<HTMLButtonElement>(".map-results button")!.click();
      expect(requested).toBe(2);
      oldSheet(testMap);
      await vi.advanceTimersByTimeAsync(250);
      expect(document.querySelector(".world-tiles")).toBeNull();
      expect(document.querySelector(".map-loading")).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("discards the preview when the route edition differs", async () => {
    const { mount, api, mock } = start();
    let finish!: (routes: MapRoutes) => void;
    mock.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".world-tiles")).not.toBeNull());
    finish({ ...routes(), build_id: "other" });
    await expectRows(2);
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
    expect(get(".map-matches h3").firstChild?.textContent).toBe("匹配标记");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(2);
    expect(get(".world-show-pins").hidden).toBe(false);
    get(".world-expand").click();
    get(".world-show-pins").focus();
    expect(document.activeElement).toBe(get(".world-show-pins"));
    get(".world-show-pins").click();
    expect(document.activeElement).toBe(get(".map-matches h3"));
    expect(get(".map-matches h3").firstChild?.textContent).toBe("展开时视野");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    get(".map-matches h3 button").click();
    expect(get(".map-matches h3").firstChild?.textContent).toBe("匹配标记");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(2);
    expect(get(".map-matches h3 button").textContent).toBe("展开时视野");
    get(".map-matches h3 button").click();
    expect(get(".map-matches h3").firstChild?.textContent).toBe("展开时视野");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    get(".world-show-pins").click();
    expect(get(".map-matches h3").firstChild?.textContent).toBe("视野内");
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
    expect(get(".map-matches").textContent).not.toContain("测试剑");
    expect(read()?.onlyVisible).toBe(true);
    mount();
    await vi.waitFor(() => expect(get(".map-matches h3")?.firstChild?.textContent).toBe("视野内"));
    expect(document.querySelectorAll(".map-matches li")).toHaveLength(1);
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

  it("highlights only the rendered row for a single pin, without moving the reader or selecting a match", async () => {
    const { mount, api, mock, read, navigate } = start("q=测试洞窟");
    const places = Array.from({ length: 12 }, (_, i) => ({
      entity_id: "er:place:" + i, name: "测试洞窟", name_en: null, kind: "place", layer: "M00",
      x: i ? 5000 + i : 4600, y: 5000, entity_type: "location", region: null, scope: "base", route_total: 0,
    }));
    const grace = { ...places[0]!, kind: "grace", grace_id: "a".repeat(64), x: 5400, route_total: 1 };
    const world = vi.spyOn(api, "worldData").mockImplementation(async end => {
      if (end === "basemap") return testMap;
      const items = end === "landmarks" ? places : [grace];
      return { items, build_id: "version", dataset_id: "eldenring", availability: "available", total: items.length };
    });
    mount();
    await vi.waitFor(() => expect(document.querySelectorAll(".map-matches li")).toHaveLength(12));
    const list = document.querySelector(".map-matches ul")!;
    const lit = () => [...list.querySelectorAll("li.world-highlight")];
    const pin = (kind: string) => document.querySelector<HTMLButtonElement>('.world-pin[data-kind="' + kind + '"]')!;
    const place = pin("place"), group = pin("group"), site = pin("grace");
    const saved = read(), requests = [mock.mock.calls.length, world.mock.calls.length];
    const active = document.activeElement;
    list.scrollTop = 95;
    const observer = new MutationObserver(() => {});
    observer.observe(list, { subtree: true, attributes: true, childList: true });
    place.dispatchEvent(new MouseEvent("pointerover", { bubbles: true }));
    place.dispatchEvent(new MouseEvent("pointermove", { bubbles: true }));
    expect(lit()).toEqual([list.firstElementChild]);
    expect(observer.takeRecords().map(record => record.target)).toEqual([list.firstElementChild]);
    observer.disconnect();
    place.dispatchEvent(new MouseEvent("pointerout", { bubbles: true }));
    expect(lit()).toHaveLength(0);
    site.dispatchEvent(new MouseEvent("pointerover", { bubbles: true }));
    expect(lit()).toHaveLength(0);
    expect(list.childElementCount).toBe(12);
    expect(list.scrollTop).toBe(95);
    expect(document.activeElement).toBe(active);
    place.focus();
    expect(lit()).toEqual([list.firstElementChild]);
    expect(document.activeElement).toBe(place);
    group.focus();
    expect(lit()).toHaveLength(0);
    expect(document.activeElement).toBe(group);
    expect(read()).toBe(saved);
    expect([mock.mock.calls.length, world.mock.calls.length]).toEqual(requests);
    expect(navigate).not.toHaveBeenCalled();
    document.querySelector<HTMLButtonElement>(".map-matches > button")!.click();
    const entry = list.children[12]!.querySelector("a")!;
    expect(entry.hash).toBe(list.querySelector("a")!.hash);
    entry.focus();
    expect(document.querySelector(".world-pin.world-highlight")).toBe(site);
    expect(document.activeElement).toBe(entry);
    entry.blur();
    expect(lit()).toHaveLength(0);
    site.focus();
    expect(lit()).toEqual([list.children[12]]);
    site.blur();
    expect(lit()).toHaveLength(0);
  });

  it("keeps keyboard access to the next batch of matching pins and its exact entry link on return", async () => {
    const { mount, api } = start("q=测试洞窟");
    const rows = Array.from({ length: 12 }, (_, i) => ({
      entity_id: "er:place:" + i, name: "测试洞窟", name_en: null, kind: "place", layer: "M00", x: 5000 + i, y: 5000,
      entity_type: "location", region: null, scope: "base", route_total: 0,
    }));
    const site = { ...rows[0]!, kind: "grace", grace_id: "a".repeat(64), route_total: 1 };
    vi.spyOn(api, "worldData").mockImplementation(async end => {
      if (end === "basemap") return testMap;
      const items = end === "landmarks" ? rows : [site];
      return { items, build_id: "version", dataset_id: "eldenring", availability: "available", total: items.length };
    });
    const list = () => document.querySelector<HTMLUListElement>(".map-matches ul")!;
    mount();
    await vi.waitFor(() => expect(list()?.childElementCount).toBe(12));
    const first = list().querySelector("button")!;
    first.focus();
    Object.defineProperties(list(), { clientHeight: { value: 220 }, scrollHeight: { value: 528 } });
    list().scrollTop = 50;
    list().dispatchEvent(new Event("scroll"));
    expect(list().childElementCount).toBe(12);
    list().scrollTop = 285;
    list().dispatchEvent(new Event("scroll"));
    expect(list().childElementCount).toBe(13);
    expect(document.activeElement).toBe(first);
    expect(list().scrollTop).toBe(285);
    mount();
    await vi.waitFor(() => expect(list()?.childElementCount).toBe(12));
    const more = document.querySelector<HTMLButtonElement>(".map-matches > button")!;
    more.focus();
    more.click();
    expect(document.activeElement).toBe(list().children[12]!.querySelector("button"));
    expect(document.activeElement?.getAttribute("aria-label")).toContain("赐福");
    expect(list().querySelector("button")?.getAttribute("aria-label")).toContain("地点");
    const link = list().children[12]!.querySelector("a")!;
    expect(link.hash).toBe(list().querySelector("a")!.hash);
    link.onclick = event => event.preventDefault();
    link.focus();
    list().scrollTop = 310;
    link.click();
    mount();
    await vi.waitFor(() => expect(list()?.childElementCount).toBe(13));
    expect(document.activeElement).toBe(list().children[12]!.querySelector("a"));
    expect(list().scrollTop).toBe(310);
    document.querySelector<HTMLButtonElement>(".map-matches h3 button")!.click();
    expect(list().childElementCount).toBe(12);
    const kind = document.querySelector<HTMLSelectElement>(".world-kind")!;
    kind.value = "grace";
    kind.dispatchEvent(new Event("change"));
    expect(list().childElementCount).toBe(1);
    expect(list().querySelector("button")?.dataset.kind).toBe("grace");
  });

  it("returns to the second source in a group of co-located pins on the expanded map", async () => {
    const { mount, api, read } = start("entity_id=" + weapon);
    const rows = [placeId, "er:place:11"].map((entity_id, i) => ({
      entity_id, name: "地点" + i, name_en: null, kind: "place", layer: "M00", x: 5000, y: 5000,
      entity_type: "location", region: null, scope: "base", route_total: 0,
      named_only: true, named_references: [clue(i)],
    }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: rows, build_id: "version", dataset_id: "eldenring",
        availability: "available", total: rows.length } : undefined);
    const source = () => document.querySelector<HTMLAnchorElement>('.world-card a[data-acquisition-id="er-ap:1"]');
    mount();
    await vi.waitFor(() => expect(source()).not.toBeNull());
    document.querySelector<HTMLButtonElement>(".world-expand")!.click();
    const kind = document.querySelector<HTMLSelectElement>(".world-kind")!;
    kind.value = "place";
    kind.dispatchEvent(new Event("change"));
    document.querySelector<HTMLButtonElement>(".world-step")!.click();
    document.querySelector<HTMLButtonElement>(".world-pin")!.click();
    const center = document.querySelector<HTMLElement>(".world-tiles")!.dataset.center;
    const link = source()!;
    link.closest(".world-panel")!.scrollTop = 18;
    link.onclick = event => event.preventDefault();
    link.click();
    expect(read()?.focus).toBe(link.dataset.routeKey);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".world-pin")).not.toBeNull());
    expect(document.querySelectorAll(".world-card")).toHaveLength(2);
    expect(document.activeElement).toBe(source());
    expect(source()!.closest(".world-panel")!.scrollTop).toBe(18);
    expect(document.querySelector<HTMLSelectElement>(".world-kind")!.value).toBe("place");
    expect(document.querySelector<HTMLElement>(".world-full .world-tiles")?.dataset.center).toBe(center);
  });

  it.each(["offscreen", "visible", "wheel", "withdrawn"])("keeps keyboard access while the expanded preview returns (%s)", async scenario => {
    const { mount, mock, api, read } = start("loot=gear&scope=base");
    const place = { entity_id: placeId, name: "洞窟", name_en: null, kind: "place",
      layer: "M00", x: 5000, y: 5000, entity_type: "location", region: null, scope: "base", route_total: 1 };
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: [place], build_id: "version", dataset_id: "eldenring",
        availability: "available", total: 1 } : undefined);
    const width = vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(390);
    const height = vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(758);
    const result = routes(1);
    result.items[0]!.place_id = placeId;
    let finish!: (value: MapRoutes) => void;
    mock.mockResolvedValueOnce(routes()).mockResolvedValueOnce(result)
      .mockResolvedValueOnce(routes()).mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
    mount();
    const entry = () => document.querySelector<HTMLAnchorElement>(".world-preview a");
    await vi.waitFor(() => expect(entry()).not.toBeNull());
    document.querySelector<HTMLButtonElement>(".world-expand")!.click();
    const viewport = () => document.querySelector<HTMLElement>(".world-full .world-viewport")!;
    if (scenario === "offscreen") {
      for (const [type, y] of [["pointerdown", 424], ["pointermove", 704], ["pointerup", 704]] as const) {
        viewport().dispatchEvent(Object.assign(new MouseEvent(type, { clientX: 195, clientY: y }), { pointerId: 1 }));
      }
    }
    entry()!.onclick = e => e.preventDefault();
    entry()!.click();
    expect(read()?.focus).toMatch(/^preview\//);
    width.mockReturnValue(844);
    height.mockReturnValue(304);
    mount();
    await vi.waitFor(() => expect(viewport()).not.toBeNull());
    expect(document.activeElement).toBe(viewport());
    if (scenario === "offscreen") {
      expect(document.querySelector(".world-card")).toBeNull();
      viewport().dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
      expect(viewport()).toBeNull();
      return;
    }
    if (scenario === "wheel") viewport().dispatchEvent(new WheelEvent("wheel", { bubbles: true }));
    finish(scenario === "withdrawn" ? routes(0) : result);
    await new Promise(resolve => setTimeout(resolve, 0));
    if (scenario === "visible") expect(entry()).not.toBeNull();
    expect(document.activeElement).toBe(scenario === "visible" ? entry() : viewport());
  });

  it.each(["offscreen", "visible", "outside focus"])("restores an expanded item pin after rotation (%s)", async scenario => {
    const { mount, api, read } = start("q=测试剑");
    const item = { entity_id: weapon, name: "测试剑", name_en: null, kind: "item_reference", layer: "M01",
      x: 2300, y: 2700, entity_type: "weapon", region: null, scope: "base", route_total: 2 };
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: [item], build_id: "version", dataset_id: "eldenring",
        availability: "available", total: 1 } : undefined);
    const width = vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(390);
    const height = vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(758);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".world-card a")).not.toBeNull());
    document.querySelector<HTMLButtonElement>(".world-expand")!.click();
    const viewport = document.querySelector(".world-viewport")!;
    if (scenario !== "visible") {
      for (const [type, y] of [["pointerdown", 424], ["pointermove", 704], ["pointerup", 704]] as const) {
        viewport.dispatchEvent(Object.assign(new MouseEvent(type, { clientX: 195, clientY: y }), { pointerId: 1 }));
      }
    }
    const link = document.querySelector<HTMLAnchorElement>(".world-card a")!;
    link.onclick = e => e.preventDefault();
    link.click();
    expect(read()?.focus).toBe(link.dataset.routeKey);
    width.mockReturnValue(844);
    height.mockReturnValue(304);
    mount();
    const outside = document.createElement("input");
    if (scenario === "outside focus") {
      document.body.append(outside);
      outside.focus();
    }
    await vi.waitFor(() => expect(document.querySelector(".world-full .world-viewport")).not.toBeNull());
    if (scenario === "visible") {
      expect(document.activeElement?.getAttribute("data-route-key")).toBe(link.dataset.routeKey);
      return;
    }
    expect(document.querySelector(".world-card, .world-pin")).toBeNull();
    if (scenario === "outside focus") return expect(document.activeElement).toBe(outside);
    expect(document.activeElement).toBe(document.querySelector(".world-viewport"));
    document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(document.querySelector(".world-full")).toBeNull();
    expect(document.activeElement).toBe(document.querySelector(".world-expand"));
  });

  it.each(["zh", "en"] as const)("keeps directory hints with same-name pins, links and cards in %s", async lang => {
    const { mount, api, mock } = start("q=洞窟");
    setLocale(lang, false);
    const rows = ["高原", "湖区", "雪原 · 近「高塔」"].map((hint, i) => ({
      entity_id: "er:place:" + (10 + i), layer: "M00", x: 4800 + 200 * i, y: 5000,
      name: "洞窟", name_en: "Cave", kind: "place", entity_type: "location", scope: "base",
      route_total: 0, region: null, disambiguation_hint: hint,
      disambiguation_hint_en: ["Plateau", "Lakes", "Snowfield · Near Tower"][i]!,
    }));
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap
      : end === "landmarks" ? { items: rows, build_id: "version", dataset_id: "eldenring",
        availability: "available", total: rows.length } : undefined);
    mock.mockResolvedValue(routes(1));
    mount();
    await vi.waitFor(() => expect(document.querySelectorAll(".map-matches li")).toHaveLength(3));
    const list = [...document.querySelectorAll(".map-matches li")];
    for (const [index, row] of rows.entries()) {
      const context = lang === "en" ? row.disambiguation_hint_en : row.disambiguation_hint;
      const li = list[index]!;
      expect(li.querySelector("small")?.textContent).toBe(context);
      for (const label of li.querySelectorAll("button,a")) expect(label.getAttribute("aria-label")).toContain(context);
    }
    list[2]!.querySelector("small")!.click();
    const expected = lang === "en" ? "Snowfield · Near Tower" : "雪原 · 近「高塔」";
    const card = document.querySelector(".world-card")!;
    expect(card.querySelector("a small")?.textContent).toBe(expected);
    expect(card.querySelector("a")?.getAttribute("href")).toContain("er%3Aplace%3A12");
    expect(card.querySelector("a:last-child")?.getAttribute("aria-label")).toContain(expected);
    expect(document.querySelector('.world-pin[aria-pressed="true"]')?.getAttribute("aria-label")).toContain(expected);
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

  it.each([
    ["region=Weeping", ".world-label[data-region=Weeping]", false],
    ["region=Weeping", ".world-search-visible", true],
    ["regions=Limgrave%7CWeeping", ".world-search-visible", true],
  ] as const)("reveals the current results on reselecting %s from %s", async (query, selector, full) => {
    const { mount, mock, navigate, api, read } = start(query);
    const data = routes();
    if (query.startsWith("regions=")) data.regions = [
      { id: "Weeping", name: "啜泣半岛", total: 1 }, { id: "Limgrave", name: "宁姆格福", total: 1 },
    ];
    mock.mockResolvedValue(data);
    vi.spyOn(api, "worldData").mockImplementation(async end => end === "basemap" ? testMap : undefined);
    mount();
    await expectRows(2);
    const expand = document.querySelector<HTMLButtonElement>(".world-expand")!;
    if (full) expand.click();
    expect(!!document.querySelector(".world-full")).toBe(full);
    const camera = read()?.world;
    const result = document.querySelector<HTMLElement>(".map-results")!;
    result.scrollIntoView = vi.fn();
    const calls = mock.mock.calls.length;
    const action = document.querySelector<HTMLButtonElement>(selector)!;
    expect(action.closest("[hidden]")).toBeNull();
    expect(action.disabled).toBe(false);
    action.focus();
    expect(document.activeElement).toBe(action);
    action.click();
    expect(document.querySelector(".world-full, .world-atlas[aria-modal=true]")).toBeNull();
    expect(expand.getAttribute("aria-pressed")).toBe("false");
    if (full) {
      expect(expand.closest(".world-atlas")?.getAttribute("role")).toBe("region");
      expect(camera).toBeDefined();
      expect(read()?.world).toEqual(camera);
    }
    expect(document.activeElement).toBe(result);
    expect(result.getAttribute("aria-label")).toBe("获取方式");
    expect(result.scrollIntoView).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
    expect(navigate).not.toHaveBeenCalled();
    expect(mock).toHaveBeenCalledTimes(calls);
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

  it.each([
    ["regions=Limgrave%7CWeeping", ".map-selected-list button"],
    ["region=Weeping", ".map-selected > button"],
  ])("returns to the exact control after changing the selected regions in %s", async (query, selector) => {
    const { mount } = start(query);
    const action = () => document.querySelector<HTMLButtonElement>(selector)!;
    mount();
    await expectRows(2);
    const group = document.querySelector<HTMLDetailsElement>(".map-selected details");
    if (group) group.open = true;
    const old = action();
    old.click();
    mount();
    await expectRows(2);
    expect(action()).not.toBe(old);
    expect(document.activeElement).toBe(action());
    if (group) expect(document.querySelector(".map-selected details[open]")).toBeTruthy();
  });

  it.each(["region", "world"] as const)("moves focus to the visible destination after a %s jump", async jump => {
    const { mount, api } = start(jump === "region" ? "region=Weeping" : "", { key: "", cursors: [], jump });
    vi.spyOn(api, "worldData").mockImplementation(async endpoint => endpoint === "basemap" ? testMap : undefined);
    mount();
    const result = document.querySelector<HTMLElement>(".map-results")!;
    result.scrollIntoView = vi.fn();
    await expectRows(2);
    const target = jump === "region" ? result : document.querySelector(".world-viewport");
    await vi.waitFor(() => expect(document.activeElement).toBe(target));
    if (jump === "region") expect(result.scrollIntoView).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
  });

  it.each(["input", "wheel"])("respects a new %s gesture while a region jump is pending", async action => {
    const { mount, mock } = start("region=Weeping", { key: "", cursors: [], jump: "region" });
    let finish!: (data: MapRoutes) => void;
    mock.mockImplementationOnce(() => new Promise<MapRoutes>(resolve => { finish = resolve; }));
    mount();
    const result = document.querySelector<HTMLElement>(".map-results")!;
    result.scrollIntoView = vi.fn();
    if (action === "input") document.querySelector("input")!.focus();
    else window.dispatchEvent(new Event("wheel"));
    const owner = document.activeElement;
    finish(routes());
    await expectRows(2);
    expect(document.activeElement).toBe(owner);
    expect(result.scrollIntoView).not.toHaveBeenCalled();
  });

  it.each(["region=Weeping&regions=A%7CB", "regions=A%7CA", "regions=", "regions=A%7CB&regions=C%7CD"])(
    "does not broaden an invalid region group %s", query => {
      const { mount, mock, navigate } = start(query);
      mount();
      expect(document.body.textContent).toContain("地区组合无效");
      expect(mock).not.toHaveBeenCalled();
      document.querySelector("form")!.requestSubmit();
      expect(document.activeElement).toBe(document.querySelector(".map-results a"));
      expect(navigate).not.toHaveBeenCalled();
      const region = document.querySelector<HTMLSelectElement>('select[aria-label="地区"]')!;
      region.value = "";
      region.dispatchEvent(new Event("change"));
      expect(navigate).toHaveBeenCalledWith("#/map", "filters");
    },
  );

  it.each(["method=pickup&method=chest", "method=missing", "entity_type=missing", "scope=missing", "view=missing",
    "within_m=800", "grace_id=" + "a".repeat(64) + "&within_m=0"])(
    "lets a reader clear an invalid filter before starting any map requests (%s)", query => {
      const { mount, mock, api } = start(query);
      const world = vi.spyOn(api, "worldData");
      mount();
      expect(document.querySelector(".map-results")?.textContent).toContain("筛选条件无效");
      expect(document.querySelector(".map-results a")?.getAttribute("href")).toBe("#/map");
      expect(mock).not.toHaveBeenCalled();
      expect(world).not.toHaveBeenCalled();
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
    await expectRows(3);
    expect(Array.from(document.querySelectorAll(".world-region"), node => node.textContent)).toEqual(["甲", "乙"]);
    expect(document.querySelector(".world-total")).toBeNull();
    document.querySelector<HTMLButtonElement>('.world-region[data-region="A"]')!.click();
    const query = new URLSearchParams(navigate.mock.calls[0]![0].split("?")[1]);
    expect(Object.fromEntries(query)).toEqual({ region: "A", scope: "base", entity_type: "weapon" });
  });

  it.each([401, 403])("does not retry a denied page or optional markers after HTTP %s", async status => {
    const error = new ApiClientError("当前无法访问", "http", status);
    const { mock, mount } = start("method=pickup");
    mock.mockRejectedValueOnce(error);
    mount();
    await vi.waitFor(() => expect(document.querySelector(".map-results")?.textContent).toBe(error.message));
    expect(document.querySelector(".map-results button")).toBeNull();
    const second = start("method=pickup");
    vi.spyOn(second.api, "worldData").mockImplementation(async endpoint => {
      if (endpoint === "landmarks") throw error;
      return endpoint === "basemap" ? testMap : undefined;
    });
    second.mock.mockResolvedValue(routes(1));
    second.mount();
    await expectRows(1);
    expect(document.querySelector(".world-viewport")).not.toBeNull();
    expect(document.querySelector(".map-retry")).toBeNull();
  });

  it("retains keyboard focus after a repeated route failure and restores the list on success", async () => {
    const { mock, mount } = start("method=pickup");
    const unavailable = new ApiClientError("unavailable", "http", 503);
    mock.mockRejectedValueOnce(unavailable).mockRejectedValueOnce(unavailable).mockResolvedValueOnce(routes(1));
    const retry = () => document.querySelector<HTMLButtonElement>(".map-results > button");
    mount();
    await vi.waitFor(() => expect(retry()).not.toBeNull());
    retry()!.focus();
    retry()!.click();
    await vi.waitFor(() => expect(retry()).not.toBeNull());
    expect(document.activeElement).toBe(retry());
    retry()!.click();
    await expectRows(1);
    expect(mock).toHaveBeenCalledTimes(3);
    expect(retry()).toBeNull();
    expect(document.activeElement).toBe(document.querySelector(".map-results"));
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

import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { validMapPage, type MapRoutes, type RouteClue } from "../api/map-routes";
import { setLocale } from "../i18n";
import { mountMap, type MapOptions } from "./page";

const game = "convergence", throne = "the-hollow-throne", place = "石桥 & 塔";
function guide(dataset = game, changes: Partial<RouteClue> = {}): MapRoutes {
  const caption = dataset === game;
  const id = caption ? "er:weapon:20" : "er:talisman:31";
  const row: RouteClue = {
    route_id: "b".repeat(64), acquisition_id: caption ? "convergence:entry:goods:21:GoodsCaption:line:2" : "tht:claim:acq:test",
    entity_id: id, member_id: id, entity_type: caption ? "weapon" : "talisman", name: "试炼", name_en: "Trial",
    method: caption ? "enemy_drop" : "author_guide", scope: "unknown", has_conditions: null,
    source_kind: "acquisition", evidence_scope: "member", source_entity_id: null, grace_refs: [],
    region: null, region_zh: null, region_id: null, region_status: "missing", place_id: null,
    location: caption ? place : null, location_zh: null, precision: caption ? "text" : "unknown",
    guide_source: caption ? "in_game_guide" : "author_guide", guide_hint_zh: caption ? "于" + place + "击败守卫" : "交给工匠后获得。",
    ...changes,
  };
  return {
    dataset_id: dataset, build_id: "mod-2026", marker_status: "no_verified_positions", availability: "available",
    total: 1, article_total: 1, next_cursor: null, items: [row], regions: [],
    methods: { [row.method]: 1 }, scopes: { [row.scope]: 1 }, entity_types: { [row.entity_type]: 1 },
    text_locations: row.location ? [{ name: row.location, total: 1, article_total: 1 }] : [],
  };
}

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  setLocale("zh", false);
});

const select = (label: string) => document.querySelector<HTMLSelectElement>('select[aria-label="' + label + '"]')!;
function start(page: MapRoutes) {
  let saved: ReturnType<MapOptions["read"]>;
  const requests: URL[] = [];
  const api = new ApiClient({ datasetId: page.dataset_id, fetcher: async input => {
    const url = new URL(String(input), location.origin);
    requests.push(url);
    const grouped = url.searchParams.has("group_by");
    return Response.json({ ...page, article_route_totals: grouped ? { [page.items[0]!.entity_id]: 1 } : null });
  } });
  vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map());
  const world = vi.spyOn(api, "worldData"), markers = vi.spyOn(api, "mapPoints");
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const navigate = vi.fn();
  const mount = (search = "") => {
    dispose?.();
    dispose = mountMap(document.body, {
      api, query: new URLSearchParams(search), navigate, markersAvailable: true, openItem: vi.fn(),
      read: () => saved, write: value => { saved = value; },
    });
  };
  return { mount, navigate, requests, world, markers };
}

const loaded = () => vi.waitFor(() => expect(document.querySelector(".map-guide-hint")).toBeTruthy());
describe("Mod text guides", () => {
  it.each([game, throne])("reads only %s instructions and restores the source link for this edition", async dataset => {
    const page = guide(dataset), row = page.items[0]!;
    const { mount, requests, world, markers } = start(page);
    mount();
    await loaded();
    expect(requests.map(url => url.pathname)).toEqual(["/datasets/" + dataset + "/v1/map/routes"]);
    expect(world).not.toHaveBeenCalled();
    expect(markers).not.toHaveBeenCalled();
    expect(document.querySelector(".map-guide-title")?.textContent).toBe(dataset === game ? "游戏内获取指引" : "作者获取指引");
    expect(document.querySelector(".map-guide-title + p, .map-group-hint")).toBeNull();
    expect(document.querySelector(".map-route-detail summary")?.textContent).toBe("词条原文");
    expect(document.querySelector(".map-guide-hint[lang=zh]")?.textContent).toBe(row.guide_hint_zh);
    expect(document.querySelector(".map-clue > strong")?.textContent).toBe(dataset === game ? "敌人掉落" : "作者说明");
    expect(document.body.textContent).not.toMatch(/本篇|DLC|赐福|归属待核实/);
    expect(document.querySelector(".wiki-map nav, .map-overview > *, .map-points > *")).toBeNull();
    if (dataset === throne) {
      expect(document.querySelector(".map-guide-hint a")).toBeNull();
      expect([...document.querySelectorAll("select")]).toEqual([select("物品类型")]);
    }
    const source = () => document.querySelector<HTMLAnchorElement>("a[data-acquisition-id]")!;
    expect(source().hash).toBe("#/entry/" + encodeURIComponent(row.entity_id) + "?" +
      new URLSearchParams({ anchor: "section-acquisition", record: row.acquisition_id!, edition: page.build_id }));
    source().addEventListener("click", event => event.preventDefault(), { once: true });
    source().click();
    mount();
    await loaded();
    expect(document.activeElement).toBe(source());
  });

  it("keeps the guide page and instructions without repeating the author label", async () => {
    const text = "表8（正文第35页） 完成支线后获得。";
    start(guide(throne, { guide_hint_zh: "作者说明 · " + text })).mount();
    await loaded();
    expect(document.querySelector(".map-clue > strong")?.textContent).toBe("作者说明");
    expect(document.querySelector(".map-guide-hint")?.textContent).toBe(text);
  });

  it.each([game, throne])("does not put a second title above the item in the %s guide", async dataset => {
    const data = guide(dataset);
    const row = data.items[0]!;
    const { mount } = start(data);
    for (const key of ["entity_id", "route_id"] as const) {
      mount(String(new URLSearchParams({ [key]: row[key] })));
      await loaded();
      expect(document.querySelector(".map-scope")?.textContent).not.toContain(row.name);
      expect(document.querySelector(".map-scope a")?.getAttribute("href")).toBe(
        key === "route_id" ? "#/map?" + new URLSearchParams({ entity_id: row.entity_id }) : "#/map",
      );
      const item = document.querySelector<HTMLAnchorElement>(".map-clues__item")!;
      expect(item.textContent).toContain(row.name);
      expect(item.hash).toBe("#/entry/" + encodeURIComponent(row.entity_id));
    }
  });

  it.each([game, throne])("releases a hidden item target on a fresh text search for %s", async dataset => {
    const page = guide(dataset);
    const { mount, navigate } = start(page);
    mount("entity_id=" + page.items[0]!.entity_id);
    await loaded();
    const form = document.querySelector("form")!;
    form.querySelector("input")!.value = "另一把剑";
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    expect(navigate).toHaveBeenCalledWith("#/map?" + new URLSearchParams({ q: "另一把剑" }));
  });

  it("links the exact label and combines it with item type, method and text filters", async () => {
    const { mount, requests, navigate } = start(guide());
    mount("list=clues&q=试炼");
    await loaded();
    const link = document.querySelector<HTMLAnchorElement>(".map-guide-hint a")!;
    expect(link.textContent).toBe(place);
    expect(link.hash).toBe("#/map?" + new URLSearchParams({ location: place }));
    const method = select("获取方式");
    expect([...method.options].map(option => option.value)).toEqual(["", "chest", "merchant", "enemy_drop", "unknown"]);
    select("物品类型").value = "weapon";
    method.value = "enemy_drop";
    const label = select("指引中的地名");
    label.value = place;
    label.dispatchEvent(new Event("change"));
    const search = navigate.mock.calls[0]![0].split("?")[1];
    const expected = { location: place, q: "试炼", method: "enemy_drop", entity_type: "weapon" };
    expect(Object.fromEntries(new URLSearchParams(search))).toEqual({ ...expected, list: "clues" });
    mount(search);
    await loaded();
    expect(Object.fromEntries(requests.at(-1)!.searchParams)).toEqual({ ...expected, limit: "20" });
    expect(select("指引中的地名").value).toBe(place);
    expect(document.querySelector(".map-guide-hint a")).toBeNull();
  });

  it.each(["zh", "en"] as const)("keeps a selected place through empty %s results until explicitly cleared", async locale => {
    setLocale(locale, false);
    const { mount, requests, navigate } = start({
      ...guide(), availability: "empty", total: 0, article_total: 0, items: [],
      scopes: {}, entity_types: {}, methods: {}, text_locations: [],
    });
    mount(String(new URLSearchParams({ list: "clues", location: place, q: "长剑" })));
    const menu = select(locale === "zh" ? "指引中的地名" : "Location label in the guide");
    expect(menu.value).toBe(place);
    await vi.waitFor(() => expect(document.querySelector(".map-empty")).toBeTruthy());
    expect(requests.at(-1)?.searchParams.get("location")).toBe(place);
    expect([...menu.options].map(row => row.value)).toEqual(["", place]);
    expect(menu.selectedOptions[0]?.textContent).toBe(place);
    menu.value = "";
    menu.dispatchEvent(new Event("change"));
    expect(Object.fromEntries(new URLSearchParams(navigate.mock.calls[0]![0].split("?")[1]))).toEqual({ q: "长剑", list: "clues" });
  });

  it("offers reset for unsupported geography without requesting a world map or a broader list", () => {
    for (const dataset of [game, throne]) {
      const { mount, requests } = start(guide(dataset));
      for (const search of ["view=places", "view=graces", "scope=base", "region=x", "regions=x|y", "grace_id=x",
        "place_id=x", "within_m=25", ...(dataset === throne ? ["location=石桥"] : [])]) {
        mount(search);
        expect(document.querySelector('.map-results a[href="#/map"]'), search).toBeTruthy();
      }
      expect(requests).toEqual([]);
    }
  });

  it("keeps Chinese instructions labelled in English and does not invent an acquisition method", async () => {
    setLocale("en", false);
    start(guide(game, { method: "unknown", location: null, precision: "unknown" })).mount();
    await loaded();
    expect(document.querySelector(".map-clue > strong")?.textContent).toBe("In-game guide");
    expect(document.querySelector(".map-guide-title + p")?.textContent).toBe("Instructions are in Chinese.");
    expect(document.querySelector(".map-guide-hint[lang=zh]")?.textContent).toContain(place);
    expect(document.querySelector(".map-guide-hint a")).toBeNull();
  });
});

const valid = (data: MapRoutes, query = "", dataset = data.dataset_id) =>
  validMapPage(data, "routes", new URLSearchParams(query), dataset);

describe("Mod route boundaries", () => {
  it("rejects wrong datasets, sources, members, methods, labels and geographic claims", () => {
    expect(valid(guide(), "", throne)).toBe(false);
    expect(valid(guide("onimusha-guide"))).toBe(false);
    expect(valid(guide(throne, { guide_source: "in_game_guide" }))).toBe(false);
    expect(valid(guide(throne, { location: place, precision: "text" }))).toBe(false);
    expect(valid(guide(), "location=石桥")).toBe(false);
    expect(valid(guide(), "entity_type=armor")).toBe(false);
    expect(valid(guide(), "method=merchant")).toBe(false);
    expect(valid({ ...guide(), marker_status: "verified_subset" })).toBe(false);
    const data = guide();
    for (const key of ["positions", "map_id", "source_refs", "source_tags", "x", "y"]) {
      expect(valid({ ...data, items: [{ ...data.items[0]!, [key]: 1 }] }), key).toBe(false);
    }
    for (const patch of [
      { guide_source: "author_guide" }, { guide_hint_zh: " " }, { guide_hint_zh: "文".repeat(161) },
      { member_id: "er:weapon:99" }, { has_conditions: false }, { method: "pickup" }, { scope: "base" }, { scope: "dlc" },
      { region: "Limgrave" }, { location_zh: "原版地名" }, { place_id: "er:place:3" }, { source_entity_id: "er:npc:1" },
      { grace_refs: [{ id: "a".repeat(64), name: "海岸", name_en: null, identity: "text", entity_id: null,
        source: "nearest_grace", distances_m: [20] }] },
    ] satisfies Partial<RouteClue>[]) expect(valid(guide(game, patch)), JSON.stringify(patch)).toBe(false);
  });

  it("binds exact label counts to the full filtered result across pages", () => {
    const data: MapRoutes = { ...guide(), total: 3, article_total: 2, next_cursor: "next",
      methods: { enemy_drop: 3 }, scopes: { unknown: 3 }, entity_types: { weapon: 3 },
      text_locations: [{ name: place, article_total: 2, total: 3 }] };
    const search = String(new URLSearchParams({ location: place, limit: "1" }));
    expect(valid(data, search)).toBe(true);
    data.text_locations![0]!.article_total = 1;
    expect(valid(data, search)).toBe(false);
  });

  it("accepts bounded empty replies without accepting a populated fallback", () => {
    const empty: MapRoutes = { ...guide(), availability: "empty", total: 0, article_total: 0, items: [],
      scopes: {}, entity_types: {}, methods: {}, text_locations: [] };
    for (const search of ["scope=base", "scope=dlc", "region=x", "regions=x|y", "location=石桥"]) {
      expect(valid(empty, search)).toBe(true);
      expect(valid(guide(), search)).toBe(false);
    }
    expect(valid({ ...empty, availability: "no_data" }, "place_id=x")).toBe(true);
    expect(valid({ ...empty, dataset_id: throne }, "location=石桥")).toBe(true);
  });
});

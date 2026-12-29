import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import {
  setMapRegions, validMapPage, validMapRegionQuery,
  type MapGraces, type MapPlaces, type MapRoutes, type RouteClue,
} from "./map-routes";

const first = "North Coast", second = "Stone & Ash", place = "er:place:9";
const selected = [first, second];
const known = new Set(selected);
const endpoints = ["routes", "places", "graces"] as const;
const article = "er:weapon:1";
const grace = { id: "f".repeat(64), name: "石桥", name_en: "Stone Bridge", identity: "text" as const, entity_id: null };
const counts = (n: number) => ({ entity_types: { weapon: n }, scopes: { dlc: n } });
const base = {
  dataset_id: "eldenring", build_id: "detail", availability: "available" as const,
  marker_status: "no_verified_positions" as const, next_cursor: null, ...counts(2),
};

function clue(region: string, n: number): RouteClue {
  return {
    route_id: String(n).padStart(64, "0"), acquisition_id: "row-" + n,
    entity_id: article, member_id: article, entity_type: "weapon", name: "剑", name_en: "Sword",
    scope: "dlc", source_kind: "acquisition", method: "pickup", evidence_scope: "member",
    region, region_zh: region === first ? "北岸" : "灰岩", region_id: null, region_status: "derived",
    location: "Stone", location_zh: null, place_id: null, source_entity_id: null, has_conditions: null,
    precision: "text", grace_refs: [{ ...grace, source: "recorded_location", distances_m: [n * 5] }],
  };
}

function routes(): MapRoutes {
  return {
    ...base, total: 2, article_total: 1, methods: { pickup: 2 }, items: [clue(first, 1), clue(second, 2)],
    regions: selected.map(id => ({ id, name: id, total: 1 })),
  };
}

function places(): MapPlaces {
  return {
    ...base, total: 1, route_total: 2,
    items: [{ ...counts(2), id: place, name: "石桥", name_en: "Stone Bridge", region: second, region_zh: "灰岩",
      region_id: "er:place:77", total: 2, article_total: 1, methods: { pickup: 2 } }],
  };
}

function graces(): MapGraces {
  return {
    ...base, total: 1, route_total: 2, article_total: 1,
    items: [{ ...grace, ...counts(2), total: 2, article_total: 1, methods: { pickup: 2 },
      distance_total: 2, distance_min_m: 5, distance_max_m: 10 }],
  };
}

const pages = { routes, places, graces };
function query(ids = selected) {
  const params = new URLSearchParams({ entity_type: "weapon", scope: "dlc", method: "pickup", q: "Stone" });
  setMapRegions(params, ids);
  return params;
}

describe("map region parameters", () => {
  it("validates the NPC source on vanilla drops without allowing it on other methods", () => {
    const data = routes();
    const row = data.items[0]!;
    const valid = () => validMapPage(data, "routes", new URLSearchParams(), "eldenring");
    row.via_npc = true;
    expect(valid()).toBe(false);
    row.method = "enemy_drop";
    data.methods = { enemy_drop: 1, pickup: 1 };
    expect(valid()).toBe(true);
    Object.assign(row, { via_npc: "true" });
    expect(valid()).toBe(false);
  });

  it("accepts a dialogue indication only on an original reward record", () => {
    const data = routes();
    const params = new URLSearchParams();
    data.items[0]!.via_dialogue = true;
    expect(validMapPage(data, "routes", params, "eldenring")).toBe(false);
    data.items[0]!.method = "quest_reward";
    data.methods = { quest_reward: 1, pickup: 1 };
    expect(validMapPage(data, "routes", params, "eldenring")).toBe(true);
    Object.assign(data.items[0]!, { via_dialogue: "true" });
    expect(validMapPage(data, "routes", params, "eldenring")).toBe(false);
  });

  it("changes only the selection and round-trips ids exactly through URLSearchParams", () => {
    const params = new URLSearchParams({ region: "北岸", q: "Stone", method: "pickup" });
    setMapRegions(params, selected, known);
    expect(String(params)).toBe("q=Stone&method=pickup&regions=North+Coast%7CStone+%26+Ash");
    expect(new URLSearchParams(String(params)).get("regions")).toBe(selected.join("|"));
    setMapRegions(params, [second], known);
    expect(Object.fromEntries(params)).toEqual({ q: "Stone", method: "pickup", region: second });
    expect(validMapRegionQuery(params, "markers")).toBe(true);
    expect(validMapRegionQuery(new URLSearchParams(), "markers")).toBe(true);
    expect(validMapPage(routes(), "routes", new URLSearchParams({ region: "北岸" }), "eldenring")).toBe(true);
  });

  it("keeps a previous filter intact on invalid input and never trims, deduplicates or truncates", () => {
    const params = query(), original = params.toString();
    const forty = Array.from({ length: 40 }, (_, i) => String(i).padStart(96, "a"));
    for (const ids of [[], [first, first], [first, ""], [" a", "b"], ["a ", "b"], ["a\tb"], ["a|b"],
      ["a".repeat(97)], ["𠮷".repeat(97)], [...forty, "extra"]]) {
      expect(() => setMapRegions(params, ids)).toThrow(RangeError);
      expect(params.toString()).toBe(original);
    }
    expect(() => setMapRegions(params, [first, "north coast"], known)).toThrow(RangeError);
    expect(params.toString()).toBe(original);
    setMapRegions(params, forty);
    expect(params.get("regions")?.split("|")).toEqual(forty);
    expect(validMapRegionQuery(params, "routes")).toBe(true);
    setMapRegions(params, ["𠮷".repeat(96), first]);
    expect(validMapRegionQuery(params, "routes")).toBe(true);
  });

  it("rejects ambiguous URL shapes for every endpoint, even with an empty result", () => {
    const invalid = ["region=A&region=A", "region=A&regions=A|B", "region=&regions=A|B", "regions=A|B&regions=C|D",
      "region=A|B", "regions=", "regions=A", "regions=|A", "regions=A|", "regions=A||B", "regions=A|A",
      "regions=+A|B", "regions=A|B+", "regions=A|+B", "regions=A%09B|C", "regions=A|%00",
      "regions=" + "a".repeat(97) + "|B", "regions=" + Array.from({ length: 41 }, (_, i) => i).join("|")];
    for (const raw of invalid) {
      const params = new URLSearchParams(raw);
      for (const endpoint of endpoints) {
        expect(validMapRegionQuery(params, endpoint), raw).toBe(false);
        expect(validMapPage(pages[endpoint](), endpoint, params, "eldenring"), raw).toBe(false);
      }
      expect(validMapRegionQuery(params, "markers"), raw).toBe(false);
    }
  });

  it.each(endpoints)("sends the combined filters for %s through the API without dropping a region", async endpoint => {
    const page = pages[endpoint]();
    const fetcher = vi.fn(async () => Response.json(page));
    const api = new ApiClient({ fetcher });
    const params = query();
    expect(validMapRegionQuery(params, endpoint, known)).toBe(true);
    await expect(api.mapPage(endpoint, params)).resolves.toEqual(page);
    expect(fetcher).toHaveBeenCalledWith("/v1/map/" + endpoint + "?" + params, expect.objectContaining({ cache: "no-store" }));
    expect(validMapRegionQuery(params, "markers")).toBe(false);
    expect(params.get("regions")).toBe(selected.join("|"));
    expect(validMapPage({ ...page, marker_status: "verified_subset" }, endpoint, params, "eldenring")).toBe(false);
    expect(validMapPage({ ...page, dataset_id: "other" }, endpoint, params, "other")).toBe(false);
    for (const [key, value] of [["entity_type", "item"], ["scope", "base"], ["method", "merchant"]] as const) {
      const other = new URLSearchParams(params);
      other.set(key, value);
      expect(validMapPage(page, endpoint, other, "eldenring")).toBe(false);
    }
  });

  it("blocks unsupported marker and mixed-region requests before fetch without removing the filter", async () => {
    const fetcher = vi.fn(async () => Response.json(routes()));
    const api = new ApiClient({ fetcher });
    const params = query(), original = params.toString();
    await expect(api.mapPoints(params, "detail")).rejects.toMatchObject({ kind: "invalid-response" });
    expect(String(params)).toBe(original);
    params.append("region", first);
    for (const endpoint of endpoints) {
      await expect(api.mapPage(endpoint, params)).rejects.toMatchObject({ kind: "invalid-response" });
    }
    expect(params.get("region")).toBe(first);
    expect(params.get("regions")).toBe(selected.join("|"));
    expect(fetcher).not.toHaveBeenCalled();
  });

  it("preserves unknown and case-distinct ids, accepting only matching regions or no hits", async () => {
    const mixed = query([first, first.toLowerCase()]);
    expect(validMapRegionQuery(mixed, "routes")).toBe(true);
    expect(validMapRegionQuery(mixed, "routes", known)).toBe(false);
    const some = routes();
    some.regions = [{ id: first, name: "北岸", total: 2 }];
    some.items[1] = clue(first, 2);
    expect(validMapPage(some, "routes", mixed, "eldenring")).toBe(true);
    const unknown = query(["Unknown", first.toLowerCase()]);
    const empty: MapRoutes = { ...base, ...counts(0), availability: "empty", total: 0, article_total: 0,
      items: [], methods: {}, regions: [] };
    const fetcher = vi.fn(async () => Response.json(empty));
    await expect(new ApiClient({ fetcher }).mapPage("routes", unknown)).resolves.toEqual(empty);
    expect(fetcher).toHaveBeenCalledWith(expect.stringContaining("regions=Unknown%7Cnorth+coast"), expect.anything());
    expect(validMapPage(some, "routes", unknown, "eldenring")).toBe(false);
    expect(validMapPage(empty, "routes", new URLSearchParams("regions=A|"), "eldenring")).toBe(false);
  });
});

describe("matching region facets and visible rows", () => {
  it("checks route keys and full counts without requiring every selected region on the current page", () => {
    const params = query();
    const valid = (data: MapRoutes) => validMapPage(data, "routes", params, "eldenring");
    const data = routes();
    expect(valid({ ...data, items: [data.items[0]!], next_cursor: "token" })).toBe(true);
    for (const region of [null, "north coast", "北岸", "Elsewhere", "er:place:77"]) {
      expect(valid({ ...data, items: [{ ...data.items[0]!, region, region_id: first, region_zh: first }] })).toBe(false);
    }
    expect(valid({ ...data, items: [clue(first, 1), clue(first, 2)] })).toBe(false);
    expect(valid({ ...data, regions: data.regions.slice(1) })).toBe(false);
    expect(valid({ ...data, regions: [{ id: first, name: "北岸", total: 2 }] })).toBe(false);
    expect(valid({ ...data, regions: [{ id: "Other", name: first, total: 2 }] })).toBe(false);
  });

  it("keeps article grouping and exact grace radius validation under multi-selection", () => {
    const params = query();
    params.set("grace_id", grace.id);
    params.set("within_m", "5");
    params.set("group_by", "article");
    const data = { ...routes(), items: [clue(first, 1)], article_route_totals: { [article]: 2 } };
    expect(validMapPage(data, "routes", params, "eldenring")).toBe(true);
    expect(validMapPage({ ...data, items: [clue(second, 2)] }, "routes", params, "eldenring")).toBe(false);
    expect(validMapPage({ ...data, article_route_totals: { [article]: 1 } }, "routes", params, "eldenring")).toBe(false);
  });

  it("matches place rows on region alone, never translated labels or a place parent link", async () => {
    const data = places();
    data.items[0]!.region_id = first;
    data.items[0]!.region_zh = second;
    data.items[0]!.region = null;
    const api = new ApiClient({ fetcher: async () => Response.json(data) });
    await expect(api.mapPage("places", query())).rejects.toMatchObject({ kind: "invalid-response" });
    data.items[0]!.region = "stone & ash";
    expect(validMapPage(data, "places", query(), "eldenring")).toBe(false);
  });
});

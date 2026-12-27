import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { validMapPoints, type MapPoints, type MapSheet } from "../api/map-points";
import type { MapRoutes } from "../api/map-routes";
import { mountMap, type MapOptions } from "./page";

const build = { dataset_id: "eldenring", build_id: "release" };
function sheet(floor: number): MapSheet {
  const space = { ...build, map_id: "sheet", floor, map_layer: "underground" as const, frame_id: "projection-1", width: 800, height: 600 };
  const route = {
    ...build, entity_id: "er:weapon:1", member_id: "er:weapon:2", route_id: String(floor).padStart(64, "0"),
    acquisition_id: "chest-" + floor, method: "chest" as const,
  };
  const marker = { ...route, ...space, marker_id: "pin-" + floor, x: 84, y: 210 };
  return {
    space,
    source: {
      markers: [{ ...marker, role: "target", precision: "exact", verification: "verified" }],
      approvals: [{ ...marker, independent: true, decision: "approved", display_allowed: true,
        review_id: "review-" + floor, authorization_id: "display-" + floor }],
      routes: [{ ...route, source_kind: "acquisition", evidence_scope: "member", name: "武器", name_en: "Sword",
        entity_type: "weapon", scope: "base" }],
    },
  };
}
function points(): MapPoints {
  return { ...build, availability: "available", sheets: [sheet(1), sheet(2)] };
}

function routes(): MapRoutes {
  return {
    ...build, availability: "available", marker_status: "verified_subset", total: 2, article_total: 1,
    next_cursor: null, regions: [], scopes: { base: 2 }, entity_types: { weapon: 2 }, methods: { chest: 2 },
    items: points().sheets.map(s => ({ ...s.source.routes[0]!, place_id: null, source_entity_id: null, region: null,
      region_zh: null, region_id: null, region_status: "missing", precision: "text", has_conditions: null,
      location: null, location_zh: "洞穴", })),
  };
}
const valid = (data: MapPoints, filter = "") => validMapPoints(data, "eldenring", "release", new URLSearchParams(filter));

describe("receiving a verified subset of locations", () => {
  it("requests a filtered, unpaged overlay and checks the local build", async () => {
    const fetcher = vi.fn(async () => Response.json(points()));
    const client = new ApiClient({ fetcher });
    const filter = new URLSearchParams("entity_id=er%3Aweapon%3A2&method=chest");
    await expect(client.mapPoints(filter, "release")).resolves.toEqual(points());
    expect(fetcher).toHaveBeenCalledWith("/v1/map/markers?" + filter, expect.objectContaining({ cache: "no-store" }));
    await expect(client.mapPoints(filter, "old")).rejects.toMatchObject({ kind: "invalid-response" });
    for (const availability of ["no_data", "empty"] as const) {
      expect(valid({ ...build, availability, sheets: [] })).toBe(true);
      expect(valid({ ...points(), availability })).toBe(false);
    }
  });
  it.each(["entity_id=other", "acquisition_id=other", "route_id=other", "scope=dlc", "method=pickup", "entity_type=item"])(
    "rejects a mismatched filter %s", value => expect(valid(points(), value)).toBe(false),
  );
  it.each([
    { dataset_id: "another" }, { build_id: "old" }, { floor: 3 }, { y: 211 }, { independent: false },
    { decision: "pending" }, { display_allowed: false }, { entity_id: "er:weapon:3" }, { authorization_id: "" },
  ])("rejects the whole response if one approval changes %o", patch => {
    const data = points();
    Object.assign(data.sheets[0]!.source.approvals[0]!, patch);
    expect(valid(data)).toBe(false);
  });
  it("rejects duplicate sheets, repeated marker identities and unrelated routes", () => {
    const repeated = points();
    repeated.sheets[1] = sheet(1);
    expect(valid(repeated)).toBe(false);
    const duplicate = points();
    for (const rows of [duplicate.sheets[1]!.source.markers, duplicate.sheets[1]!.source.approvals]) {
      Object.assign(rows[0]!, { marker_id: "pin-1" });
    }
    expect(valid(duplicate)).toBe(false);
    const extra = points();
    const first = extra.sheets[0]!.source;
    extra.sheets[0]!.source = { ...first, routes: [...first.routes, ...sheet(2).source.routes] };
    expect(valid(extra)).toBe(false);
  });
});

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

function setup() {
  const api = new ApiClient({ mode: "fixture" });
  const text = vi.spyOn(api, "mapPage").mockResolvedValue(routes());
  const overlay = vi.spyOn(api, "mapPoints").mockResolvedValue(points());
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  let saved: ReturnType<MapOptions["read"]>;
  const openItem = vi.fn();
  const mount = (enabled = true) => {
    dispose?.();
    dispose = mountMap(document.body, {
      api, query: new URLSearchParams("method=chest"), markersAvailable: enabled, openItem,
      read: () => saved, write: value => { saved = structuredClone(value); }, navigate: vi.fn(),
    });
  };
  return { mount, overlay, text, openItem };
}

const picker = () => document.querySelector<HTMLSelectElement>(".map-sheet-picker select");
const read = () => document.querySelector<HTMLButtonElement>(".spatial-read");

it("carries the selected member and source through a floor switch and restores keyboard focus", async () => {
  const { mount, openItem, overlay } = setup();
  mount();
  await vi.waitFor(() => expect(read()).not.toBeNull());
  expect(overlay.mock.calls[0]![0].toString()).toBe("method=chest");
  const select = picker()!;
  select.value = "1";
  select.dispatchEvent(new Event("change"));
  read()!.click();
  expect(openItem).toHaveBeenCalledWith("#/entry/er%3Aweapon%3A2?anchor=section-acquisition&record=chest-2&edition=release", "chest-2", "release");
  mount();
  await vi.waitFor(() => expect(picker()?.value).toBe("1"));
  expect(document.activeElement).toBe(read());
  expect(document.querySelector(".spatial-pick")?.getAttribute("aria-pressed")).toBe("true");
  dispose?.();
  expect(document.querySelector(".spatial-view")).toBeNull();
});

it("leaves all text clues available when either permission is missing or a delayed response is revoked", async () => {
  const { mount, text, overlay } = setup();
  mount(false);
  await vi.waitFor(() => expect(document.querySelectorAll(".map-clue")).toHaveLength(2));
  expect(overlay).not.toHaveBeenCalled();
  let finish!: (data: MapPoints) => void;
  overlay.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }));
  mount();
  await vi.waitFor(() => expect(overlay).toHaveBeenCalledTimes(1));
  text.mockResolvedValue({ ...routes(), marker_status: "no_verified_positions" });
  mount();
  finish(points());
  await vi.waitFor(() => expect(document.querySelectorAll(".map-clue")).toHaveLength(2));
  expect(overlay).toHaveBeenCalledTimes(1);
  expect(picker()).toBeNull();
  expect(read()).toBeNull();
});

it("shows a local retry on overlay failure with no extra text-page requests", async () => {
  const { mount, overlay, text } = setup();
  overlay.mockRejectedValueOnce(new Error("network"));
  mount();
  await vi.waitFor(() => expect(document.querySelector(".map-points button")).not.toBeNull());
  expect(document.querySelectorAll(".map-clue")).toHaveLength(2);
  expect(text.mock.calls.map(([, params]) => params.get("limit"))).toEqual(["20"]);
  text.mockClear();
  document.querySelector<HTMLButtonElement>(".map-points button")!.click();
  await vi.waitFor(() => expect(read()).not.toBeNull());
  expect(text).not.toHaveBeenCalled();
  expect(overlay).toHaveBeenCalledTimes(2);
});

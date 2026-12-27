import { afterEach, expect, it, vi } from "vitest";
import { testMap } from "./atlas-fixture.test-support";
import { cluster, key, markerLink, positions, type Landmark } from "./world-points";
import { mountWorldAtlas, type WorldAtlasOptions, type WorldAtlasState } from "./world-atlas";

const place: Landmark = {
  entity_id: "er:place:123", name: "山间小屋", name_en: "Hilltop hut", kind: "place", scope: "base",
  entity_type: "location", layer: "M00", x: 4980, y: 5000, region: null, route_total: 0,
};
const item: Landmark = {
  ...place, entity_id: "er:weapon:540", name: "山间剑", name_en: "Hill sword", kind: "item_reference",
  entity_type: "weapon", x: 5020, y: 5000, route_total: 3,
};
const grace: Landmark = {
  ...place, entity_id: "er:place:124", name: "山间赐福", name_en: "Hilltop Site of Grace",
  layer: "M01", kind: "grace", grace_id: "a".repeat(64), route_total: 7,
};
const data = (...items: unknown[]) => ({
  dataset_id: "eldenring", build_id: "version", total: items.length, availability: items.length ? "available" : "empty", items,
});

it("separates an empty projection from invalid or other-edition layers", () => {
  expect(positions(data(), testMap)).toEqual([]);
  expect(positions(data(place, item), testMap)).toEqual([place, item]);
  expect(positions(data(grace), testMap, true)).toEqual([grace]);
  expect(positions(data(grace), testMap)).toBeUndefined();
  expect(positions(data(place), testMap, true)).toBeUndefined();
  expect(positions(data(place, place), testMap)).toBeUndefined();
  expect(positions({ ...data(item), dataset_id: "convergence" }, testMap)).toBeUndefined();
  expect(positions({ ...data(item), build_id: "old" }, testMap)).toBeUndefined();
  expect(positions({ ...data(), total: 8 }, testMap)).toBeUndefined();
  expect(positions(data({ ...grace, grace_id: "xx" }), testMap, true)).toBeUndefined();
  expect(positions(data({ ...grace, route_total: 0 }), testMap, true)).toBeUndefined();
});

it.each([{ name: "" }, { name_en: [] }, { x: NaN }, { y: Infinity }, { x: -1 }, { layer: "M99" },
  { kind: "pickup" }, { kind: "item_reference" }, { entity_id: "no" }, { entity_type: "weapon" },
  { scope: "live" }, { region: [] }, { named_only: true }, { named_references: [{}] }, { route_total: -1 },
])("ignores corrupted references %j", patch => {
  expect(positions(data({ ...place, ...patch }), testMap)).toBeUndefined();
});

it("never clamps off-sheet positions or collapses same-name references across layers", () => {
  const cropped = { ...testMap, layers: testMap.layers.map(l => ({ ...l, origin_x: 5000, origin_y: 1, scale: 2 })) };
  const underground: Landmark = { ...place, layer: "M01" };
  expect(positions(data(place, underground, item), cropped)).toEqual([item]);
  expect(positions(data({ ...item, y: 5001 }), cropped)).toEqual([]);
  expect(positions(data(place, underground), testMap)).toEqual([place, underground]);
});

it("targets the actual reference, its group, or its cited acquisition record", () => {
  const link = (row: Landmark) => markerLink(row, "version").querySelectorAll("a")[1]!.hash;
  expect(link(place)).toBe("#/entry/er%3Aplace%3A123");
  expect(link(grace)).toBe("#/map?grace_id=" + grace.grace_id);
  expect(link(item)).toBe("#/map?entity_id=er%3Aweapon%3A540");
  const ref = { entity_id: "er:weapon:400", member_id: "er:weapon:420", route_id: "0".repeat(64),
    acquisition_id: "er-ac:1", name: "剑", name_en: null, method: "pickup", region: "Limgrave", evidence_scope: "member" } as const;
  expect(link({ ...grace, named_only: true, named_references: [ref] }))
    .toBe("#/entry/er%3Aweapon%3A420?anchor=section-acquisition&record=er-ac%3A1&edition=version");
  const article = { ...ref, member_id: ref.entity_id, evidence_scope: "article", acquisition_id: null } as const;
  const location = { ...grace, named_only: true, named_references: [article] };
  expect(link(location)).toBe("#/entry/er%3Aweapon%3A400");
  expect(positions(data(location), testMap, true)).toEqual([location]);
  expect(positions(data({ ...place, named_only: true, named_references: [ref] }), testMap)).toHaveLength(1);
  for (const invalid of [{ ...article, member_id: ref.member_id }, { ...article, acquisition_id: "abc" },
    { ...ref, evidence_scope: "article" }, { ...ref, acquisition_id: null }, { ...ref, method: "unknown-method" }]) {
    expect(positions(data({ ...location, named_references: [invalid] }), testMap, true)).toBeUndefined();
  }
});

it("clusters in screen space, keeping the active pin accurate across zoom levels", () => {
  const view = { x: 5000, y: 5000, scale: .5, width: 300, height: 220 };
  const all = [place, item, { ...item, x: 5330 }];
  expect(cluster(all, view, key(item))).toEqual([{ x: 160, y: 110, rows: [item, place] }]);
  expect(cluster(all, { ...view, scale: 2 })).toHaveLength(2);
});

const root = document.createElement("div");
const get = <E extends HTMLElement = HTMLButtonElement>(query: string) => root.querySelector<E>(query)!;
let last: WorldAtlasState;
let stop: (() => void) | undefined;
function start(options: Partial<WorldAtlasOptions> = {}) {
  stop?.();
  document.body.append(root);
  stop = mountWorldAtlas(root, {
    basemap: testMap, regions: [{ id: "Limgrave", name: "宁姆格福", total: 10 }], points: [place, item, grace],
    select: vi.fn(), save: state => { last = state; }, ...options,
  });
}
afterEach(() => { stop?.(); root.remove(); });

it("keeps the directory and no projected pins when the underlying map is unavailable", () => {
  const select = vi.fn();
  start({ basemap: undefined, select });
  expect(get(".world-tiles")).toBeNull();
  expect(get(".world-pin")).toBeNull();
  expect(get("svg")).toBeNull();
  get(".world-region").click();
  expect(select).toHaveBeenCalledWith("Limgrave");
});

it("starts with regions, then expands a tight cluster into two clickable entries", () => {
  start();
  expect(get(".world-label")).not.toBeNull();
  get(".world-step + output + button").click();
  get(".world-step + output + button").click();
  const group = get('.world-pin[data-kind="group"]');
  expect(group.textContent).toBe("2");
  group.click();
  expect(root.querySelectorAll(".world-pin")).toHaveLength(2);
  get('.world-pin[data-kind="item_reference"]').click();
  expect(get(".world-panel").textContent).toContain("物品参照");
  expect(get(".world-panel").textContent).toContain("获取方式");
  expect(last.point).toBe(key(item));
  start({ initial: last });
  expect(get(".world-panel").hidden).toBe(false);
  expect(get(".world-panel").textContent).toContain(item.name);
  get(".world-dismiss").click();
  expect(get(".world-panel").hidden).toBe(true);
});

it("separates on-screen reference browsing from an explicit region query", () => {
  const onView = vi.fn(), searchVisible = vi.fn();
  const pin = { ...item, x: 4020, y: 7170 };
  start({ points: [pin], filtered: true, onView, searchVisible });
  expect(get(".world-search-visible").hidden).toBe(false);
  expect(get(".world-show-pins").hidden).toBe(false);
  get(".world-show-pins").click();
  expect(onView).toHaveBeenLastCalledWith([pin], true, "all", true);
  expect(searchVisible).not.toHaveBeenCalled();
  get(".world-search-visible").click();
  expect(searchVisible).toHaveBeenCalledWith(["Limgrave"]);
});

it("reaches co-located objects without spreading them on the map", () => {
  start({ points: [place, { ...item, x: place.x }], filtered: true });
  get(".world-pin").click();
  expect(root.querySelectorAll(".world-card")).toHaveLength(2);
  expect(root.querySelectorAll(".world-pin")).toHaveLength(1);
});

it("opens both uses of one spot but keeps a separate nearby grace distinct", () => {
  const nearby = { ...place, kind: grace.kind, grace_id: grace.grace_id, route_total: 2 };
  start({ points: [place, nearby], query: place.name });
  expect(root.querySelectorAll(".world-card")).toHaveLength(2);
  start({ points: [place, { ...nearby, x: nearby.x + 75 }], query: place.name });
  expect(root.querySelectorAll(".world-card")).toHaveLength(1);
  expect(get(".world-card span").textContent).toBe("地点");
  expect(root.querySelectorAll(".world-pin")).toHaveLength(2);
});

it("describes a link from the article separately from a mention on an acquisition", () => {
  const article = {
    route_id: "a".repeat(64), entity_id: item.entity_id, member_id: item.entity_id, name: item.name,
    name_en: null, region: "Limgrave", method: "unknown" as const, evidence_scope: "article" as const, acquisition_id: null,
  };
  start({ points: [{ ...grace, named_only: true, named_references: [article] }], filtered: true });
  expect(get(".world-panel").textContent).toContain("词条关联此地");
  expect(get(".world-card a:last-child").getAttribute("href")).toContain("er%3Aweapon%3A540");
  start({ points: [{ ...grace, named_only: true,
    named_references: [{ ...article, evidence_scope: "member", acquisition_id: "drop" }] }], filtered: true });
  expect(get(".world-panel").textContent).toContain("获取说明提及此地");
});

it("switches to the exact grace, preserves its identity and filters markers in the viewport", () => {
  start({ query: "Hilltop Site of Grace", itemName: "长剑" });
  expect(get(".world-tiles").dataset.layer).toBe("M01");
  expect(get(".world-panel").textContent).toContain("附近赐福");
  expect(get(".world-card a:last-child").getAttribute("href")).toContain(grace.grace_id);
  const select = get<HTMLSelectElement>(".world-kind");
  expect(get(".world-total").textContent).toBe("3 个标记");
  select.value = "off";
  select.dispatchEvent(new Event("change"));
  expect(get(".world-layer span").hidden).toBe(true);
  expect(get(".world-total").textContent).toBe("已隐藏标记");
  expect(get(".world-pin")).toBeNull();
  expect(get(".world-panel").hidden).toBe(true);
  select.value = "item_reference";
  select.dispatchEvent(new Event("change"));
  expect(get(".world-total").textContent).toBe("1 个标记");
  expect(get(".world-layer span").hidden).toBe(false);
  expect(get('[data-layer="lands_between"] span').textContent).toBe("1");
  expect(get('[data-layer="underground"]').getAttribute("aria-label")).toBe("地下 · 0 个标记");
  get('[data-layer="lands_between"]').click();
  expect(get(".world-pin").dataset.kind).toBe("item_reference");
  get(".world-expand").click();
  expect(get(".world-full")).not.toBeNull();
  get(".world-viewport").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(get(".world-full")).toBeNull();
});

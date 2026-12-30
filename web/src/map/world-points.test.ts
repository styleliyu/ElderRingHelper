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
  { disambiguation_hint: "高原" }, { disambiguation_hint_en: "Plateau" },
  { disambiguation_hint: {}, disambiguation_hint_en: "Plateau" },
  { disambiguation_hint: "高原", disambiguation_hint_en: " " },
])("ignores corrupted references %j", patch => {
  expect(positions(data({ ...place, ...patch }), testMap)).toBeUndefined();
});

it("keeps verified place labels off graces and item references", () => {
  const hints = { disambiguation_hint: "高原", disambiguation_hint_en: "Plateau" };
  const labeled = { ...place, ...hints };
  expect(positions(data(labeled), testMap)).toEqual([labeled]);
  expect(positions(data({ ...item, ...hints }), testMap)).toBeUndefined();
  expect(positions(data({ ...grace, ...hints }), testMap, true)).toBeUndefined();
});

it("never clamps off-sheet positions or collapses same-name references across layers", () => {
  const cropped = { ...testMap, layers: testMap.layers.map(l => ({ ...l, origin_x: 5000, origin_y: 1, scale: 2 })) };
  const underground: Landmark = { ...place, layer: "M01" };
  expect(positions(data(place, underground, item), cropped)).toEqual([item]);
  expect(positions(data({ ...item, y: 5001 }), cropped)).toEqual([]);
  expect(positions(data(place, underground), testMap)).toEqual([place, underground]);
});

it("targets the actual reference, its group, or its cited acquisition record", () => {
  const action = (row: Landmark) => markerLink(row, "version").querySelector<HTMLAnchorElement>("a:last-of-type")!;
  const link = (row: Landmark) => action(row).hash;
  expect(markerLink(place).querySelectorAll("a")).toHaveLength(1);
  expect(markerLink(grace).querySelectorAll("a")).toHaveLength(2);
  expect(markerLink(item).querySelectorAll("a")).toHaveLength(2);
  expect(link(place)).toBe("#/entry/er%3Aplace%3A123");
  expect(link(grace)).toBe("#/map?grace_id=" + grace.grace_id);
  expect(link(item)).toBe("#/map?entity_id=er%3Aweapon%3A540");
  const ref = { entity_id: "er:weapon:400", member_id: "er:weapon:420", route_id: "0".repeat(64),
    acquisition_id: "er-ac:1", name: "剑", name_en: null, method: "pickup", region: "Limgrave", evidence_scope: "member" } as const;
  const source = action({ ...grace, named_only: true, named_references: [ref] });
  expect(source.hash)
    .toBe("#/entry/er%3Aweapon%3A420?anchor=section-acquisition&record=er-ac%3A1&edition=version");
  expect(source.dataset).toMatchObject({ acquisitionId: "er-ac:1", build: "version" });
  const invalid = action({ ...grace, named_only: true, named_references: [{ ...ref, acquisition_id: "bad id" }] });
  expect(invalid.hash).not.toContain("record=");
  expect(invalid.dataset.acquisitionId).toBeUndefined();
  const article = { ...ref, member_id: ref.entity_id, evidence_scope: "article", acquisition_id: null } as const;
  const location = { ...grace, named_only: true, named_references: [article] };
  expect(link(location)).toBe("#/entry/er%3Aweapon%3A400");
  expect(action(location).dataset.acquisitionId).toBeUndefined();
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
  get(".world-step + button").click();
  get(".world-step + button").click();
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

it("shows a single hover or focus label and dismisses the card on a blank tap", () => {
  start({ filtered: true });
  const hint = get(".world-pin-name");
  const pin = get('.world-pin[data-kind="place"]');
  pin.dispatchEvent(new MouseEvent("pointerover", { bubbles: true }));
  expect(hint.hidden).toBe(false);
  expect(hint.textContent).toContain(place.name);
  expect(get(".world-panel").hidden).toBe(true);
  const second = get('.world-pin[data-kind="item_reference"]');
  second.focus();
  expect(hint.textContent).toContain(item.name);
  expect(root.querySelectorAll(".world-pin-name")).toHaveLength(1);
  second.click();
  expect(get(".world-panel").hidden).toBe(false);
  const viewport = get(".world-viewport");
  for (const type of ["pointerdown", "pointerup"]) {
    viewport.dispatchEvent(new MouseEvent(type, { clientX: 10, clientY: 10 }));
  }
  expect(get(".world-panel").hidden).toBe(true);
  expect(last.point).toBeUndefined();
});

it("orders visible pins by distance to the center after a drag, without rebuilding the list mid-gesture", () => {
  const onView = vi.fn();
  const initial = { layer: "lands_between", x: place.x, y: place.y, zoom: 32 } as const;
  start({ initial, onView });
  expect(onView.mock.lastCall![0]).toEqual([place, item]);
  expect(get(".world-pin-name").textContent).toContain(place.name);
  onView.mockClear();
  const view = get(".world-viewport");
  for (const [type, x] of [["pointerdown", 400], ["pointermove", 330], ["pointerup", 330]] as const) {
    expect(onView).not.toHaveBeenCalled();
    view.dispatchEvent(new MouseEvent(type, { clientX: x, clientY: 300 }));
  }
  expect(onView.mock.lastCall![0]).toEqual([item, place]);
  expect(get(".world-pin-name").textContent).toContain(item.name);
});

it("keeps the search scale when returning to an expanded map without manual zoom", () => {
  vi.spyOn(Element.prototype, "clientWidth", "get").mockImplementation(function (this: Element) {
    return this.closest(".world-full") ? 390 : 361;
  });
  let saved: WorldAtlasState | undefined;
  const options = { points: [place], filtered: true, save: (view: WorldAtlasState) => { saved = view; } };
  start(options);
  const normal = get(".world-tiles").dataset.center;
  get(".world-expand").click();
  const expanded = get(".world-tiles").dataset.center;
  expect(expanded).not.toBe(normal);
  start({ ...options, initial: saved, full: true });
  expect(get(".world-tiles").dataset.center).toBe(expanded);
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
  const points = [place, { ...item, x: place.x }];
  start({ points, filtered: true });
  get(".world-pin").click();
  expect(root.querySelectorAll(".world-card")).toHaveLength(2);
  expect(get(".world-pin").textContent).toBe("2");
  expect(get(".world-pin-name").hidden).toBe(true);
  expect(root.querySelectorAll(".world-pin")).toHaveLength(1);
  const initial = last;
  start({ initial, points: [place] });
  expect(root.querySelectorAll(".world-card")).toHaveLength(1);
  start({ initial: { ...initial, mode: "place" }, points });
  expect(root.querySelectorAll(".world-card")).toHaveLength(1);
  start({ initial, points: points.slice(1) });
  expect(get(".world-panel").hidden).toBe(true);
});

it("distinguishes the open cards from newly grouped neighbors when zooming out", () => {
  const site = { ...grace, layer: place.layer };
  const initial = { layer: "lands_between", x: place.x, y: place.y, zoom: 20 } as const;
  start({ initial, points: [place, site, item] });
  get('.world-pin[data-kind="group"]').click();
  const zoom = (deltaY: number) => get(".world-viewport").dispatchEvent(new WheelEvent("wheel", {
    clientX: 400, clientY: 300, deltaY,
  }));
  zoom(100);
  const group = ".world-pin[aria-pressed=true]";
  expect(get(group + " .world-dot").textContent).toBe("2");
  expect(get(group + " .world-more").textContent).toBe("+1");
  expect(get(group).getAttribute("aria-label")).toBe("已选 2 个标记 · 山间小屋 / 山间赐福 · 同组另有 1 个标记");
  expect(root.querySelectorAll(".world-card")).toHaveLength(2);
  expect(get(".world-panel").textContent).not.toContain(item.name);
  zoom(-100);
  expect(get(group + " .world-more")).toBeNull();
  expect(root.querySelectorAll(".world-pin")).toHaveLength(2);
  expect(root.querySelectorAll(".world-card")).toHaveLength(2);
});

it("keeps the selected lower pin in place and puts the panel on the other side", () => {
  const initial = { layer: "lands_between", x: 5000, y: 5000, zoom: 4 } as const;
  const lower = { ...place, x: 3400, y: 6000 };
  start({ initial, points: [lower] });
  const center = get(".world-tiles").dataset.center;
  get(".world-pin").click();
  expect(get(".world-panel").classList.contains("world-above")).toBe(true);
  expect(get(".world-tiles").dataset.center).toBe(center);
  expect(last).toMatchObject({ ...initial, point: key(lower) });
});

it("insets edge counts, excludes offscreen points and opens inseparable neighbors in one tap", () => {
  const initial = { layer: "lands_between", x: 5000, y: 5000, zoom: 4 } as const;
  const edge = { ...place, x: 3334, y: 3751 };
  start({ initial, points: [edge, { ...item, x: 3336, y: 3752 }, { ...item, x: 3333, y: 3751 }] });
  const pin = get(".world-pin");
  expect(pin.textContent).toBe("2");
  expect([pin.style.left, pin.style.top]).toEqual(["12px", "12px"]);
  pin.click();
  expect(last.zoom).toBe(4);
  expect(root.querySelectorAll(".world-card")).toHaveLength(2);
});

it("reorders the visible list once after continuous wheel zoom and cancels pending work on disposal", () => {
  vi.useFakeTimers();
  try {
    const onView = vi.fn();
    start({ onView });
    onView.mockClear();
    const wheel = () => get(".world-viewport").dispatchEvent(new WheelEvent("wheel", {
      clientX: 400, clientY: 300, deltaY: -100,
    }));
    for (let i = 0; i < 4; i++) wheel();
    expect(onView).not.toHaveBeenCalled();
    vi.advanceTimersByTime(110);
    expect(onView).toHaveBeenCalledExactlyOnceWith([place, item], true, "all");
    wheel();
    stop?.();
    vi.advanceTimersByTime(110);
    expect(onView).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
});

it("finishes a wheel zoom without losing a pin pressed during the last wheel tick", () => {
  vi.useFakeTimers();
  try {
    const onView = vi.fn();
    start({ initial: { layer: "lands_between", x: place.x, y: place.y, zoom: 32 }, onView });
    onView.mockClear();
    const view = get(".world-viewport");
    const center = { clientX: 400, clientY: 300, bubbles: true };
    view.dispatchEvent(new WheelEvent("wheel", { ...center, deltaY: -42 }));
    const pin = get('.world-pin[data-kind="place"]');
    pin.dispatchEvent(new MouseEvent("pointerdown", center));
    vi.advanceTimersByTime(110);
    expect(onView).toHaveBeenCalledExactlyOnceWith([place, item], true, "all");
    expect(pin.isConnected).toBe(true);
    pin.dispatchEvent(new MouseEvent("pointerup", center));
    pin.click();
    expect(get(".world-panel").textContent).toContain(place.name);
  } finally {
    vi.useRealTimers();
  }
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
  expect(select.value).toBe("all");
  expect(get(".world-total, .world-layer span")).toBeNull();
  select.value = "off";
  select.dispatchEvent(new Event("change"));
  expect(select.selectedOptions[0]?.textContent).toBe("隐藏标记");
  expect(get(".world-pin")).toBeNull();
  expect(get(".world-panel").hidden).toBe(true);
  select.value = "item_reference";
  select.dispatchEvent(new Event("change"));
  expect(get(".world-pin")).toBeNull();
  expect(get(".world-empty").hidden).toBe(false);
  expect(get('[data-layer="underground"]').textContent).toBe("地下");
  expect(get('[data-layer="lands_between"]').textContent).toBe("交界地地表");
  get('[data-layer="lands_between"]').click();
  expect(get(".world-pin").dataset.kind).toBe("item_reference");
  get(".world-expand").click();
  expect(get(".world-full")).not.toBeNull();
  get(".world-viewport").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(get(".world-full")).toBeNull();
});

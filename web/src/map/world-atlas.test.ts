import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { mountWorldAtlas, type WorldAtlasOptions, type WorldAtlasState } from "./world-atlas";
import { worldLayout } from "./world-layout";
import { testMap } from "./atlas-fixture.test-support";
import type { Landmark } from "./world-points";

const host = document.createElement("div");
const layers = Object.keys(worldLayout) as (keyof typeof worldLayout)[];
const areas = layers.flatMap(layer => worldLayout[layer].anchors.map((anchor, i) =>
  ({ id: anchor.id, name: "地区 " + anchor.id, total: 11 + i * 3 })));
const special = { id: "Roundtable Hold", name: "圆桌厅堂", total: 12 };
const regions = [...areas, special];
const select = vi.fn();
const history: WorldAtlasState[] = [];
const last = () => history.at(-1)!;
const all = (query: string) => Array.from(host.querySelectorAll<HTMLButtonElement>(query));
const first = (query: string) => all(query)[0]!;
const viewport = () => first(".world-viewport");
const labels = () => all(".world-label");
const group = () => first(".world-cluster");
const searchButton = () => first(".world-search-visible");
const region = (id: string) => all(".world-region").find(row => row.dataset.region === id)!;
const key = (el: HTMLElement, key: string) => el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
let dispose: ReturnType<typeof mountWorldAtlas> | undefined;

function start(options: Partial<WorldAtlasOptions> = {}) {
  dispose?.();
  document.body.append(host);
  dispose = mountWorldAtlas(host, {
    basemap: testMap, regions, select, save: state => history.push(state), ...options,
  });
  return dispose;
}

function resize(width: number, height: number) {
  Object.defineProperties(viewport(), {
    clientWidth: { value: width, configurable: true }, clientHeight: { value: height, configurable: true },
  });
  window.dispatchEvent(new Event("resize"));
}

afterEach(() => {
  dispose?.();
  dispose = undefined;
  history.length = 0;
  select.mockClear();
  setLocale("zh", false);
  vi.unstubAllGlobals();
});

it("opens every map layer and exposes its regions without totals", () => {
  start();
  expect(all(".world-search-visible")).toHaveLength(0);
  expect(all("svg.world-land,iframe")).toHaveLength(0);
  expect(first(".world-tiles img").getAttribute("src")).toContain("/v1/map/basemap/" + testMap.revision + "/M00/");
  expect(all(".world-region")).toHaveLength(regions.length);
  expect(all(".world-layer")).toHaveLength(3);
  expect(first(".world-legend").textContent).toContain("不表示精确位置或通行路线");
  for (const button of all(".world-layer")) {
    button.click();
    const layer = button.dataset.layer as keyof typeof worldLayout;
    expect(last().layer).toBe(layer);
    expect(button.getAttribute("aria-pressed")).toBe("true");
    const expected = worldLayout[layer].anchors.map(anchor => regions.find(r => r.id === anchor.id)!);
    expect(button.textContent).not.toMatch(/\d/);
    expect(button.querySelector("span")).toBeNull();
    expect(all(".world-label strong, .world-region strong, .world-total")).toHaveLength(0);
    const names = labels().flatMap(marker => marker.title.split(" · "));
    expect(names.sort()).toEqual(expected.map(row => row.name).sort());
    for (const row of expected) {
      expect(region(row.id).textContent).toBe(row.name);
    }
    expect(viewport().textContent).not.toContain(special.name);
  }
  expect(select).not.toHaveBeenCalled();
});

it("queries every visible region once on demand, including labels inside a cluster, on every layer", () => {
  const searchVisible = vi.fn();
  start({ searchVisible, regions: [...regions, { ...areas[0]! }, { id: "Missing", name: "无", total: 0 }] });
  resize(250, 320);
  expect(group()).toBeDefined();
  expect(searchButton().dataset.routeKey).toBe("world-visible");
  expect(searchButton().title).toBe("按图中地区查找物品");
  expect(first(".world-legend").textContent).toContain("线索按地区汇总");
  expect(searchButton().getAttribute("aria-describedby")).toBe(first(".world-legend").id);
  for (const [index, layer] of layers.entries()) {
    first('.world-layer[data-layer="' + layer + '"]').click();
    const ids = worldLayout[layer].anchors.map(anchor => anchor.id).sort();
    expect(searchButton().textContent).toBe("查此范围");
    expect(searchVisible).toHaveBeenCalledTimes(index);
    searchButton().focus();
    searchButton().click();
    expect(searchVisible).toHaveBeenLastCalledWith(ids);
    expect(last().layer).toBe(layer);
    expect(document.activeElement).toBe(searchButton());
  }
  expect(select).not.toHaveBeenCalled();
});

it("applies a pointer drag only on search and saves the camera before navigation", () => {
  const initial: WorldAtlasState = { layer: "lands_between", zoom: 4, x: 4800, y: 6800, directory: false, revision: testMap.revision };
  const values = areas.filter(r => r.id === "Caelid" || r.id === "Limgrave");
  const observed: { ids: string[]; state: WorldAtlasState }[] = [];
  const searchVisible = (ids: string[]) => observed.push({ ids, state: last() });
  start({ regions: values, initial, searchVisible });
  resize(1000, 800);
  expect(labels().flatMap(el => el.title.split(" · ")).sort()).toEqual(values.map(r => r.name).sort());
  for (const [type, x] of [["pointerdown", 400], ["pointermove", 0], ["pointerup", 0]] as const) {
    const event = new MouseEvent(type, { clientX: x, clientY: 320 });
    Object.defineProperty(event, "pointerId", { value: 7 });
    viewport().dispatchEvent(event);
  }
  expect(observed).toHaveLength(0);
  expect(labels().map(el => el.dataset.region)).toEqual(["Caelid"]);
  searchButton().click();
  expect(observed).toEqual([{ ids: ["Caelid"], state: { ...initial, x: 6050 } }]);
  start({ regions: values, initial: observed[0]!.state, searchVisible });
  resize(1000, 800);
  expect(labels().map(el => el.dataset.region)).toEqual(["Caelid"]);
});

it("recovers the selected layer from the applied group and leaves unmapped regions in the directory", () => {
  const searchVisible = vi.fn();
  const chosen = ["Siofra River", "Mohgwyn"];
  const values = [...areas.filter(r => [...chosen, "Caelid"].includes(r.id)), special];
  start({ regions: values, selectedRegions: [...chosen, special.id], searchVisible });
  expect(first(".world-layer[aria-pressed=true]").dataset.layer).toBe("underground");
  expect(region(special.id).getAttribute("aria-pressed")).toBe("true");
  expect(first(".world-cluster[aria-pressed=true]").getAttribute("aria-label")).toContain("Mohgwyn");
  resize(1600, 1200);
  expect(all(".world-label[aria-pressed=true]")).toHaveLength(2);
  searchButton().click();
  expect(searchVisible).toHaveBeenCalledWith([...chosen].sort());
  start({ regions: values, selectedRegions: [special.id], searchVisible });
  expect(first(".world-directory").hidden).toBe(false);
  expect(all(".world-label[aria-pressed=true]")).toHaveLength(0);
});

it("uses the anchor at the exact edge, then excludes it even when the selected label had been moved inward", () => {
  const searchVisible = vi.fn();
  const selected = "Limgrave";
  const only = areas.filter(r => [selected, "Caelid", "Stormhill", "Siofra River"].includes(r.id));
  const initial: WorldAtlasState = { layer: "lands_between", x: 895, y: 4670, zoom: 2, selected };
  start({ regions: only, selected, initial, searchVisible });
  resize(1000, 800);
  const label = first(".world-label[aria-pressed=true]");
  expect(parseFloat(label.style.left)).toBeLessThan(1000);
  expect(parseFloat(label.style.top)).toBeLessThan(800);
  searchButton().click();
  expect(searchVisible).toHaveBeenLastCalledWith(["Limgrave", "Stormhill"]);
  expect(last()).toMatchObject(initial);
  for (const shift of [{ x: 894.99 }, { y: 4669.99 }]) {
    start({ regions: only, selected, initial: { ...initial, ...shift }, searchVisible });
    resize(1000, 800);
    expect(all(".world-label[aria-pressed=true]")).toHaveLength(0);
    expect(region(selected).getAttribute("aria-pressed")).toBe("true");
    searchButton().click();
    expect(searchVisible).toHaveBeenLastCalledWith(["Stormhill"]);
  }
});

it("updates the scope without searching on pan, zoom, fit, resize or layer change and blocks empty searches", () => {
  const searchVisible = vi.fn();
  const ctrl = new AbortController();
  const values = [{ id: "Limgrave", name: "宁姆格福", total: 1 }, special];
  setLocale("en", false);
  start({ regions: values, signal: ctrl.signal, searchVisible });
  resize(320, 340);
  expect(searchButton().title).toBe("Find items in the visible regions");
  expect(searchButton().textContent).toBe("Search here");
  key(viewport(), "+");
  key(viewport(), "ArrowRight");
  key(viewport(), "ArrowRight");
  expect(searchButton().disabled).toBe(true);
  expect(searchButton().textContent).toBe("Search here");
  searchButton().click();
  key(viewport(), "Home");
  expect(searchButton().disabled).toBe(false);
  first('.world-layer[data-layer="underground"]').click();
  expect(searchButton().disabled).toBe(true);
  searchButton().click();
  first('.world-layer[data-layer="lands_between"]').click();
  resize(390, 360);
  const stale = searchButton();
  ctrl.abort();
  stale.click();
  expect(searchVisible).not.toHaveBeenCalled();
  expect(select).not.toHaveBeenCalled();
});

it("keeps the applied group separate from the moving viewport and recovers single selection and focus", () => {
  const ids = ["Leyndell", "Ashen Capital"];
  const searchVisible = vi.fn();
  const values = areas.filter(r => [...ids, "Capital Outskirts", "Shadow Keep"].includes(r.id));
  start({ regions: values, selectedRegions: [...ids, ids[0]!, "Unassigned"], searchVisible });
  resize(260, 320);
  expect(first(".world-toggle").textContent).toBe("全部地区 · 已选 2");
  expect(first(".world-legend").textContent).toContain("虚线框表示组内部分地区已选");
  expect(group().getAttribute("aria-pressed")).toBe("mixed");
  expect(group().getAttribute("aria-label")).toContain("已选 2/3");
  expect(all(".world-region[aria-pressed=true]").map(r => r.dataset.region).sort()).toEqual([...ids].sort());
  group().click();
  key(viewport(), "ArrowUp");
  const initial = last();
  start({ regions: values, selectedRegions: ids, initial, searchVisible });
  resize(260, 320);
  expect(first(".world-zoom").textContent).toBe(initial.zoom + "×");
  first('.world-layer[data-layer="realm_of_shadow"]').click();
  expect(searchVisible).not.toHaveBeenCalled();
  searchButton().click();
  expect(searchVisible).toHaveBeenCalledWith(["Shadow Keep"]);
  expect(region("Leyndell").getAttribute("aria-pressed")).toBe("true");
  if (first(".world-directory").hidden) first(".world-toggle").click();
  region("Shadow Keep").focus();
  region("Shadow Keep").click();
  expect(select).toHaveBeenCalledWith("Shadow Keep");
  expect(all(".world-region[aria-pressed=true]")).toEqual([region("Shadow Keep")]);
  expect(document.activeElement).toBe(first(".world-label[aria-pressed=true]"));
});

it("opens a non-empty filtered layer and preserves unplaced regions without counts", () => {
  const only = { id: "Siofra River", name: "希芙拉河", total: 3 };
  const unknown = { id: "Unassigned", name: "未定位", total: 8 };
  start({ regions: [only, special, unknown, { ...areas[0]!, total: 0 }] });
  expect(first(".world-layer[aria-pressed=true]").dataset.layer).toBe("underground");
  expect(first(".world-label").textContent).toBe(only.name);
  expect(first(".world-total")).toBeUndefined();
  expect(region(unknown.id).textContent).toBe(unknown.name);
  expect(all(".world-region")).toHaveLength(3);
  expect(viewport().textContent).not.toContain("未定位");
  region(special.id).click();
  expect(select).toHaveBeenCalledWith(special.id);
  first(".world-layer").click();
  expect(labels()).toHaveLength(0);
  expect(first(".world-empty").hidden).toBe(false);
  start({ regions: [unknown] });
  expect(host.querySelector("svg")).toBeNull();
  expect(first(".world-directory").hidden).toBe(false);
  region(unknown.id).click();
  expect(select).toHaveBeenLastCalledWith(unknown.id);
  start({ basemap: undefined, regions: [] });
  expect(host.childElementCount).toBe(0);
});

it("selects a region by exact id, saves before navigation and restores the view and list", () => {
  start();
  const toggle = first(".world-toggle");
  if (toggle.getAttribute("aria-expanded") === "true") toggle.click();
  expect(first(".world-directory").hidden).toBe(true);
  toggle.click();
  const row = region("Shadow Keep");
  row.click();
  expect(last()).toMatchObject({ layer: "realm_of_shadow", selected: "Shadow Keep", directory: false });
  expect(first(".world-directory").hidden).toBe(true);
  expect(row.getAttribute("aria-pressed")).toBe("true");
  expect(select).toHaveBeenCalledWith("Shadow Keep");
  expect(first(".world-label[aria-pressed=true]").title).toContain("Shadow Keep");
  toggle.click();
  key(viewport(), "+");
  key(viewport(), "ArrowLeft");
  const initial = last();
  const before = labels().map(label => label.style.cssText);
  start({ initial, selected: "Shadow Keep" });
  expect(labels().map(label => label.style.cssText)).toEqual(before);
  expect(first(".world-zoom").textContent).toBe(initial.zoom + "×");
  expect(first(".world-directory").hidden).toBe(false);
  start({ initial, selected: "Ainsel River" });
  expect(first(".world-layer[aria-pressed=true]").dataset.layer).toBe("underground");
});

it("keeps Scadu Altus independent when a selected view becomes a narrow column", () => {
  const selected = "Scadu Altus";
  const values = regions.map(r => r.id === selected ? { ...r, name: "幽影亚坛", total: 349 } : r);
  start({ regions: values });
  const choice = region(selected);
  choice.focus();
  choice.click();
  expect(first(".world-directory").hidden).toBe(true);
  expect(document.activeElement?.getAttribute("data-region")).toBe(selected);
  first(".world-fit").click();
  start({ regions: values, initial: last(), selected });
  expect(first(".world-directory").hidden).toBe(true);
  for (const width of [1100, 730, 475, 290]) {
    resize(width, 600);
    const chosen = first(".world-label[aria-pressed=true]");
    expect(chosen.classList.contains("world-cluster")).toBe(false);
    expect(chosen.dataset.region).toBe(selected);
    expect(chosen.querySelector(".world-name")?.textContent).toBe("幽影亚坛");
    expect(chosen.getAttribute("aria-label")).toBe("幽影亚坛");
    expect(first(".world-layer[aria-pressed=true]").textContent).toBe("幽影之地");
  }
  first(".world-toggle").click();
  expect(first(".world-directory").hidden).toBe(false);
});

it("keeps adjacent touch targets separate, opens a group and fits the full layer again", () => {
  start();
  for (const [width, height] of [[288, 336], [740, 500], [1180, 640]] as const) {
    resize(width, height);
    const boxes = labels().map(label => ({
      x: parseFloat(label.style.left), y: parseFloat(label.style.top), w: parseFloat(label.style.width),
    }));
    for (const a of boxes) {
      expect(a.x - a.w / 2).toBeGreaterThanOrEqual(0);
      expect(a.x + a.w / 2).toBeLessThanOrEqual(width);
      expect(a.y).toBeGreaterThanOrEqual(22);
      expect(a.y).toBeLessThanOrEqual(height - 22);
      for (const b of boxes) {
        if (a === b) continue;
        expect(Math.abs(a.x - b.x) >= (a.w + b.w) / 2 || Math.abs(a.y - b.y) >= 44).toBe(true);
      }
    }
  }
  resize(288, 336);
  group().focus();
  group().click();
  expect(last().zoom).toBe(2);
  expect(select).not.toHaveBeenCalled();
  expect(document.activeElement?.classList.contains("world-label")).toBe(true);
  first(".world-fit").click();
  expect(last().zoom).toBe(1);
});

it("navigates markers from the keyboard without leaking focus or selecting the wrong region", () => {
  start({ regions: areas.filter(row => row.id === "Limgrave" || row.id === "Caelid") });
  const pin = labels()[0]!;
  pin.focus();
  key(pin, "ArrowRight");
  const next = labels()[1]!;
  expect(document.activeElement).toBe(next);
  next.click();
  expect(select).toHaveBeenCalledWith(next.dataset.region);
  expect(document.activeElement?.getAttribute("data-region")).toBe(next.dataset.region);
  viewport().focus();
  key(viewport(), "+");
  key(viewport(), "ArrowRight");
  expect(last().x).toBeGreaterThan(500);
  expect(document.activeElement).toBe(viewport());
  key(viewport(), "Home");
  expect(last()).toMatchObject({ x: 5000, y: 5000, zoom: 1 });
  expect(document.activeElement).toBe(viewport());
});

it("returns focus to the region toggle when Escape closes a focused directory", () => {
  start();
  const toggle = first(".world-toggle");
  toggle.click();
  const item = first(".world-region");
  item.focus();
  key(item, "Escape");
  expect(first(".world-directory").hidden).toBe(true);
  expect(document.activeElement).toBe(toggle);
  toggle.click();
  viewport().focus();
  key(viewport(), "Escape");
  expect(first(".world-directory").hidden).toBe(true);
  expect(document.activeElement).toBe(viewport());
});

it("wraps Tab within the expanded map and returns from Escape without closing the underlying directory", () => {
  start();
  first(".world-toggle").click();
  const expand = first(".world-expand");
  const layer = first(".world-layer");
  const tab = (from: HTMLElement, shiftKey = false) => from.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Tab", shiftKey, bubbles: true, cancelable: true }),
  );
  expand.focus();
  expand.click();
  expect(first(".world-full").getAttribute("aria-modal")).toBe("true");
  expect(tab(expand)).toBe(false);
  expect(document.activeElement).toBe(layer);
  expect(tab(layer, true)).toBe(false);
  expect(document.activeElement).toBe(expand);
  expect(tab(viewport())).toBe(true);
  const lookups = document.createElement("div");
  lookups.className = "map-lookups";
  const link = document.createElement("a");
  link.href = "#/map";
  lookups.append(link);
  first(".world-map").append(lookups);
  expect(tab(expand)).toBe(true);
  expect(tab(link)).toBe(false);
  expect(document.activeElement).toBe(layer);
  const box = first(".world-full");
  box.focus();
  expect(document.activeElement).toBe(box);
  expect(tab(box, true)).toBe(false);
  expect(document.activeElement).toBe(link);
  key(link, "Escape");
  expect(all(".world-full")).toHaveLength(0);
  expect(first(".world-directory").hidden).toBe(false);
  expect(document.activeElement).toBe(expand);
  expect(tab(expand)).toBe(true);
});

it("lists the expanded view's edge pins across collapse, resize and Back until the next map movement", () => {
  const place: Landmark = {
    entity_id: "er:place:10", name: "洞窟", name_en: "Cave", kind: "place", scope: "base",
    entity_type: "location", layer: "M00", x: 5000, y: 5800, region: null, route_total: 0,
  };
  const grace: Landmark = { ...place, kind: "grace", grace_id: "a".repeat(64) };
  const beyond = { ...place, entity_id: "er:place:11", y: 6000 };
  const onView = vi.fn(), searchVisible = vi.fn();
  const options = { points: [beyond, place, grace], onView, searchVisible };
  const initial = { layer: "lands_between", x: 5000, y: 5000, zoom: 10 } as const;
  vi.spyOn(Element.prototype, "clientWidth", "get").mockImplementation(function (this: Element) {
    return this.closest(".world-full") ? 390 : 361;
  });
  vi.spyOn(Element.prototype, "clientHeight", "get").mockImplementation(function (this: Element) {
    return this.closest(".world-full") ? 758 : 439;
  });
  start({ ...options, initial });
  expect(all(".world-pin")).toHaveLength(0);
  first(".world-expand").click();
  expect(first(".world-show-pins").textContent).toBe("标记清单");
  first(".world-show-pins").click();
  expect(all(".world-full, .world-pin")).toHaveLength(0);
  expect(onView).toHaveBeenLastCalledWith([place, grace], true, "all", true, true);
  const saved = last();
  resize(320, 330);
  expect(onView).toHaveBeenLastCalledWith([place, grace], true, "all", false, true);
  const kind = host.querySelector<HTMLSelectElement>(".world-kind")!;
  kind.value = "grace";
  kind.dispatchEvent(new Event("change"));
  expect(onView).toHaveBeenLastCalledWith([], true, "grace");
  expect(last().listView).toBeUndefined();
  start({ ...options, initial: saved });
  expect(onView).toHaveBeenLastCalledWith([place, grace], true, "all", false, true);
  key(viewport(), "ArrowUp");
  expect(onView).toHaveBeenLastCalledWith([], true, "all");
  expect(last().listView).toBeUndefined();
  expect(searchVisible).not.toHaveBeenCalled();
});

const cave: Landmark = {
  entity_id: "er:place:12", name: "洞窟", name_en: "Cave", kind: "place", scope: "base",
  entity_type: "location", layer: "M00", x: 5000, y: 5000, region: null, route_total: 0,
};

it("skips pin projection at region scale and clears the pin list when zooming back out", () => {
  const onView = vi.fn();
  const readX = vi.fn(() => cave.x);
  const point = { ...cave, get x() { return readX(); } };
  start({ points: [point], onView, searchVisible: vi.fn() });
  expect(readX).not.toHaveBeenCalled();
  expect(onView).toHaveBeenLastCalledWith([], false, "all");
  key(viewport(), "+");
  key(viewport(), "+");
  expect(onView).toHaveBeenLastCalledWith([point], true, "all");
  expect(first(".world-show-pins").hidden).toBe(false);
  key(viewport(), "-");
  expect(onView).toHaveBeenLastCalledWith([], false, "all");
  expect(first(".world-show-pins").hidden).toBe(true);
});

it("keeps the first labels on an unchanged observer notification and redraws a resized viewport", () => {
  let notify!: () => void;
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: () => void) { notify = callback; }
    observe() {}
    disconnect() {}
  });
  const onView = vi.fn();
  start({ onView });
  const label = first(".world-label");
  resize(800, 600);
  notify();
  expect(onView).toHaveBeenCalledTimes(1);
  expect(first(".world-label")).toBe(label);
  resize(390, 600);
  notify();
  expect(onView).toHaveBeenCalledTimes(2);
  expect(first(".world-label")).not.toBe(label);
});

it("keeps a moving pin and its keyboard focus alive while the group membership is unchanged", () => {
  start({ points: [cave, { ...cave, entity_id: "er:place:13", x: 5030 }],
    initial: { layer: "lands_between", x: 5000, y: 5000, zoom: 5 } });
  resize(800, 600);
  const pin = first(".world-pin");
  expect(pin.dataset.total).toBe("2");
  pin.focus();
  const blurred = vi.fn();
  pin.addEventListener("blur", blurred);
  const oldLeft = pin.style.left;
  const measure = vi.fn(() => 800);
  Object.defineProperty(viewport(), "clientWidth", { get: measure, configurable: true });
  viewport().dispatchEvent(new WheelEvent("wheel", { clientX: 440, clientY: 320, deltaY: -50 }));
  expect(measure).not.toHaveBeenCalled();
  expect(first(".world-pin")).toBe(pin);
  expect(pin.style.left).not.toBe(oldLeft);
  expect(blurred).not.toHaveBeenCalled();
  expect(document.activeElement).toBe(pin);
  window.dispatchEvent(new Event("resize"));
  expect(measure).toHaveBeenCalled();
});

it.each([[24, 1, 2], [31, 1, 1], [24, 0, 1]])("chooses the nearer visible pin at an inset edge (x=%i, clicks=%i)", (x, detail, cards) => {
  const grace: Landmark = { ...cave, kind: "grace", grace_id: "a".repeat(64) };
  const east = { ...cave, entity_id: "er:place:14", name: "东门", x: 5075 };
  start({ points: [cave, grace, east], initial: { layer: "lands_between", x: 5356, y: 5000, zoom: 14 } });
  resize(400, 500);
  const badge = first(".world-pin[data-kind=group]");
  const gate = first(".world-pin:not([data-kind=group])");
  expect(badge.style.left).toBe("12px");
  expect(parseFloat(gate.style.left)).toBeCloseTo(42.64);
  for (const pin of [badge, gate]) {
    pin.getBoundingClientRect = () => new DOMRect(parseFloat(pin.style.left) - 20, 230, 40, 40);
  }
  const original = Object.getOwnPropertyDescriptor(document, "elementsFromPoint");
  Object.defineProperty(document, "elementsFromPoint", { configurable: true, value: () => [gate, badge, viewport()] });
  try {
    if (detail) {
      gate.dispatchEvent(new MouseEvent("pointerover", { bubbles: true, clientX: 36, clientY: 250 }));
      expect(first(".world-pin-name").textContent).toBe(gate.getAttribute("aria-label"));
      gate.dispatchEvent(new MouseEvent("pointermove", { bubbles: true, clientX: x, clientY: 250 }));
      const nearest = cards === 1 ? gate : badge;
      expect(first(".world-pin-name").textContent).toBe(nearest.getAttribute("aria-label"));
      expect(all(".world-highlight")).toEqual([nearest]);
    }
    gate.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: x, clientY: 250, detail }));
    expect(all(".world-card")).toHaveLength(cards);
    expect(first(".world-panel").textContent?.includes("东门")).toBe(cards === 1);
  } finally {
    if (original) Object.defineProperty(document, "elementsFromPoint", original);
    else Reflect.deleteProperty(document, "elementsFromPoint");
  }
});

it("updates a cluster's action and label when the second member changes at the same count", () => {
  const west = { ...cave, entity_id: "er:place:13", name: "西门", x: 4925 };
  const east = { ...cave, entity_id: "er:place:14", name: "东门", x: 5075 };
  start({ points: [cave, west, east], initial: { layer: "lands_between", x: 4900, y: 5000, zoom: 40 } });
  resize(96, 160);
  const name = () => first(".world-pin").getAttribute("aria-label");
  expect(name()).toContain("西门");
  for (let i = 0; i < 3; i++) key(viewport(), "ArrowRight");
  expect(name()).toContain("东门");
  expect(name()).not.toContain("西门");
  first(".world-pin").click();
  expect(last().x).toBeGreaterThan(5000);
});

it("keeps focus in the expanded map when keyboard zoom swaps pins for regional labels and back", () => {
  start({ points: [cave], full: true, initial: { layer: "lands_between", x: 5000, y: 5000, zoom: 3 } });
  const pin = first(".world-pin");
  pin.focus();
  key(pin, "-");
  expect(document.activeElement).toBe(viewport());
  const label = labels()[0]!;
  label.focus();
  key(label, "+");
  expect(document.activeElement).toBe(viewport());
  key(viewport(), "Escape");
  expect(all(".world-full")).toHaveLength(0);
});

function openCave(y: number, zoom = 10, full = true) {
  const place = { ...cave, y };
  const grace: Landmark = { ...place, kind: "grace", grace_id: "b".repeat(64) };
  start({ points: [place, grace], full, initial: { layer: "lands_between", x: 5000, y: 5000, zoom } });
  resize(390, 758);
  first(".world-pin").click();
  expect(document.activeElement).toBe(first(".world-card a"));
}

it("lifts the zoom tray clear of a selected pin at the lower left without moving the map", () => {
  openCave(5200);
  const tools = host.querySelector<HTMLDetailsElement>(".world-controls")!;
  const tray = first(".world-controls > div");
  const pin = first(".world-pin[aria-pressed=true]");
  const center = first(".world-tiles").dataset.center;
  tray.getBoundingClientRect = () => new DOMRect(5, 758, 127, 42);
  pin.getBoundingClientRect = () => new DOMRect(50, 754, 40, 40);
  viewport().getBoundingClientRect = () => new DOMRect(0, 45, 390, 758);
  tools.open = true;
  tools.dispatchEvent(new Event("toggle"));
  expect(tray.style.translate).toBe("0px -50px");
  expect(first(".world-tiles").dataset.center).toBe(center);
  expect(first(".world-pin[aria-pressed=true]")).toBe(pin);
  tools.open = false;
  tools.dispatchEvent(new Event("toggle"));
  expect(tray.style.translate).toBe("");
});

it("moves zoom actions sideways if lifting them would cover the card, then resets after a resize", () => {
  openCave(5200);
  const tools = host.querySelector<HTMLDetailsElement>(".world-controls")!;
  const tray = first(".world-controls > div");
  const rect = () => new DOMRect(50, 205, 40, 40);
  tray.getBoundingClientRect = () => new DOMRect(5, 208, 127, 42);
  first(".world-pin").getBoundingClientRect = rect;
  viewport().getBoundingClientRect = () => new DOMRect(0, 45, 390, 208);
  first(".world-panel").classList.add("world-above");
  first(".world-panel").getBoundingClientRect = () => new DOMRect(8, 55, 374, 112);
  tools.open = true;
  tools.dispatchEvent(new Event("toggle"));
  expect(tray.style.translate).toBe("89px");
  first(".world-pin").getBoundingClientRect = () => new DOMRect(215, 205, 40, 40);
  resize(400, 758);
  expect(tray.style.translate).toBe("");
});

it("keeps the selected cave and its focused grace link through a rotation when both stay visible", () => {
  openCave(5200);
  const link = first(".world-card:last-child a");
  link.focus();
  for (const [width, height] of [[844, 304], [390, 758]] as const) {
    resize(width, height);
    expect(first(".world-pin[aria-pressed=true]").dataset.total).toBe("2");
    expect(document.activeElement).toBe(link);
  }
});

it("keeps Escape in the map when a focused card leaves the rotated viewport", () => {
  openCave(5800);
  const focus = vi.spyOn(viewport(), "focus");
  resize(844, 304);
  expect(first(".world-panel").hidden).toBe(true);
  expect(all(".world-card, .world-pin")).toHaveLength(0);
  expect(focus).toHaveBeenCalledExactlyOnceWith({ preventScroll: true });
  resize(390, 758);
  expect(document.activeElement).toBe(viewport());
  key(document.activeElement as HTMLElement, "Escape");
  expect(all(".world-full")).toHaveLength(0);
  expect(document.activeElement).toBe(first(".world-expand"));
});

it("does not move external focus when a resized map loses its selected pin", () => {
  openCave(5800, 10, false);
  const outside = document.createElement("input");
  document.body.append(outside);
  outside.focus();
  resize(844, 304);
  expect(first(".world-panel").hidden).toBe(true);
  expect(document.activeElement).toBe(outside);
});

it("returns focus only on the wheel tick that removes the marker, including after zoom settles", () => {
  vi.useFakeTimers();
  try {
    openCave(5000, 25);
    resize(1366, 682);
    const link = first(".world-card a");
    const wheel = () => viewport().dispatchEvent(new WheelEvent("wheel", { clientX: 155, clientY: 337, deltaY: -100 }));
    for (let i = 0; i < 2; i++) {
      wheel();
      vi.advanceTimersByTime(500);
      expect(document.activeElement).toBe(link);
    }
    wheel();
    expect(link.isConnected).toBe(false);
    expect(document.activeElement).toBe(viewport());
    vi.advanceTimersByTime(500);
    expect(last().point).toBeUndefined();
    key(document.activeElement as HTMLElement, "Escape");
    expect(all(".world-full")).toHaveLength(0);
  } finally {
    vi.useRealTimers();
  }
});

it("zooms at a wheel or pinch and remembers the result of a drag", () => {
  start();
  resize(800, 640);
  const send = (type: string, id: number, x: number) => {
    const event = new MouseEvent(type, { clientX: x, clientY: 320 });
    Object.defineProperty(event, "pointerId", { value: id });
    viewport().dispatchEvent(event);
  };
  send("pointerdown", 1, 300);
  send("pointerdown", 2, 500);
  send("pointermove", 2, 700);
  send("pointerup", 1, 300);
  send("pointerup", 2, 700);
  expect(last().zoom).toBe(2);
  const previous = last().x;
  send("pointerdown", 3, 400);
  send("pointermove", 3, 300);
  send("pointerup", 3, 300);
  expect(last().x).toBeGreaterThan(previous);
  viewport().dispatchEvent(new WheelEvent("wheel", { clientX: 400, clientY: 320, deltaY: -100 }));
  expect(last().zoom).toBe(3);
  viewport().dispatchEvent(new WheelEvent("wheel", { clientX: 400, clientY: 320, deltaY: -1 }));
  expect(last().zoom).toBeGreaterThan(3);
  expect(last().zoom).toBeLessThan(3.02);
});

it("keeps the live view when the markers arrive during an unfinished drag", () => {
  const control = start({ loading: true, regions: [], initial: { layer: "lands_between", zoom: 2, x: 5000, y: 5000 } });
  resize(800, 640);
  touch("down", 400);
  touch("move", 420);
  const prior = first(".world-tiles").dataset.center;
  expect(control.complete?.({
    basemap: testMap, regions, select, save: state => history.push(state),
    initial: { layer: "lands_between", zoom: 2, x: 5000, y: 5000 },
  })).toBe(true);
  expect(first(".world-tiles").dataset.center).toBe(prior);
  touch("move", 466);
  touch("up", 466);
  expect(last().x).toBeCloseTo(5000 - 66 / .128);
});

it("adds recovered marker options without closing zoom controls or duplicating regions", () => {
  const control = start({ points: [cave] });
  resize(800, 640);
  const mode = host.querySelector<HTMLSelectElement>(".world-kind")!;
  mode.value = "place";
  mode.dispatchEvent(new Event("change"));
  key(viewport(), "+");
  const before = first(".world-tiles");
  const handle = first(".world-controls summary");
  handle.click();
  handle.focus();
  const grace: Landmark = { ...cave, kind: "grace", grace_id: "a".repeat(64) };
  expect(control.complete?.({ basemap: testMap, regions, select, initial: last(), points: [cave, grace] })).toBe(true);
  expect(first(".world-tiles")).toBe(before);
  expect(first(".world-controls[open] summary")).toBe(handle);
  expect(document.activeElement).toBe(handle);
  expect(mode.value).toBe("place");
  expect(all(".world-kind option[value=grace]")).toHaveLength(1);
  expect(all(".world-kind option[value=place]")).toHaveLength(1);
  expect(all(".world-region")).toHaveLength(regions.length);
});

it("reveals incoming labels after the existing zoom finishes, without cancelling the movement", async () => {
  const control = start({ loading: true, regions: [] });
  let finish!: () => void;
  const finished = new Promise<void>(resolve => { finish = resolve; });
  const cancel = vi.fn();
  for (const node of all(".world-tiles, .world-objects, .world-pin-name")) {
    Object.defineProperty(node, "animate", { value: () => ({ finished, cancel }) });
  }
  key(viewport(), "+");
  expect(control.complete?.({ basemap: testMap, regions, select, initial: last() })).toBe(true);
  expect(cancel).not.toHaveBeenCalled();
  expect(labels()).toHaveLength(0);
  finish();
  await finished;
  expect(labels().length).toBeGreaterThan(0);
  expect(first(".world-zoom").textContent).toBe("2×");
});

function touch(type: string, x: number, y = 320, id = 1, target = viewport()) {
  const event = new MouseEvent("pointer" + type, { clientX: x, clientY: y, bubbles: true });
  Object.defineProperties(event, { pointerId: { value: id }, pointerType: { value: "touch" } });
  target.dispatchEvent(event);
}

function scanPins(onHighlight?: WorldAtlasOptions["onHighlight"]) {
  const east = { ...cave, entity_id: "er:place:14", name: "东门", x: 5300 };
  start({ points: [cave, east], onHighlight, initial: { layer: "lands_between", x: 5150, y: 5000, zoom: 15 } });
  resize(390, 640);
  return all(".world-pin").sort((a, b) => parseFloat(a.style.left) - parseFloat(b.style.left)) as [HTMLButtonElement, HTMLButtonElement];
}

it.each(["up", "cancel"])("scans pin names by touch without selecting or moving the map on %s", end => {
  const original = Object.getOwnPropertyDescriptor(document, "elementsFromPoint");
  vi.useFakeTimers();
  try {
    const onHighlight = vi.fn();
    const [west, east] = scanPins(onHighlight);
    const hint = first(".world-pin-name");
    const x = parseFloat(west.style.left), eastX = parseFloat(east.style.left);
    const before = history.length;
    Object.defineProperty(document, "elementsFromPoint", {
      configurable: true, value: (at: number) => at === x ? [west] : at === eastX ? [east] : [viewport()],
    });
    touch("down", x, 320, 1, west);
    vi.advanceTimersByTime(350);
    expect(onHighlight).not.toHaveBeenCalled();
    vi.advanceTimersByTime(50);
    expect(onHighlight).toHaveBeenCalledWith(west.dataset.point);
    expect(hint.hidden).toBe(false);
    expect(hint.textContent).toBe(west.getAttribute("aria-label"));
    expect(parseFloat(hint.style.top)).toBeLessThan(285);
    touch("move", 195, 320, 1, west);
    expect(hint.hidden).toBe(true);
    touch("move", eastX, 320, 1, west);
    touch("move", eastX, 330, 1, west);
    expect(hint.textContent).toBe(east.getAttribute("aria-label"));
    expect(all(".world-highlight")).toEqual([east]);
    touch(end, eastX, 320, 1, west);
    expect(onHighlight.mock.calls).toEqual([[west.dataset.point], [undefined], [east.dataset.point], [undefined]]);
    if (end === "up") west.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 }));
    expect(all(".world-highlight")).toHaveLength(0);
    expect(hint.hidden).toBe(true);
    expect(history).toHaveLength(before);
    expect(first(".world-panel").hidden).toBe(true);
    expect(parseFloat(west.style.left)).toBe(x);
    touch("down", x, 320, 1, west);
    touch("up", x, 320, 1, west);
    vi.advanceTimersByTime(450);
    west.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1, clientX: x }));
    expect(first(".world-panel").textContent).toContain("洞窟");
  } finally {
    if (original) Object.defineProperty(document, "elementsFromPoint", original);
    else Reflect.deleteProperty(document, "elementsFromPoint");
    vi.useRealTimers();
  }
});

it("places a tall touch preview below its pin when partly scrolled off the page", () => {
  vi.useFakeTimers();
  try {
    const [west] = scanPins();
    const hint = first(".world-pin-name");
    viewport().getBoundingClientRect = () => new DOMRect(0, -204, 390, 640);
    Object.defineProperty(hint, "offsetHeight", { value: 80 });
    touch("down", parseFloat(west.style.left), 116, 1, west);
    vi.advanceTimersByTime(400);
    expect(hint.style.top).toBe("368px");
    expect(hint.style.transform).toBe("translateX(-50%)");
  } finally {
    vi.useRealTimers();
  }
});

it("lets an early drag and a second finger take precedence over a pin preview", () => {
  vi.useFakeTimers();
  try {
    const [west] = scanPins();
    const x = parseFloat(west.style.left);
    touch("down", x, 320, 1, west);
    touch("move", x + 30);
    vi.advanceTimersByTime(400);
    expect(all(".world-highlight")).toHaveLength(0);
    touch("up", x + 30);
    expect(parseFloat(west.style.left)).toBeCloseTo(x + 30);
    touch("down", x + 30, 320, 1, west);
    vi.advanceTimersByTime(400);
    expect(all(".world-highlight")).toEqual([west]);
    touch("down", 240, 320, 2);
    touch("move", 290, 320, 2);
    touch("up", 290, 320, 2);
    touch("up", x + 30);
    expect(last().zoom).toBeGreaterThan(15);
    expect(all(".world-highlight")).toHaveLength(0);
  } finally {
    vi.useRealTimers();
  }
});

it.each([0, 12])("pans on a quick horizontal drag after dismissing a pin, even with %i px of vertical drift", dy => {
  openCave(5000, 20);
  touch("down", 128);
  touch("up", 128);
  expect(first(".world-panel").hidden).toBe(true);
  const left = parseFloat(first(".world-pin").style.left);
  touch("down", 130);
  touch("move", 238, 320 + dy);
  touch("up", 238, 320 + dy);
  expect(last().zoom).toBe(20);
  expect(parseFloat(first(".world-pin").style.left)).toBeCloseTo(left + 108);
});

it("uses a horizontal swipe only at overview and a blank double tap only once", () => {
  start();
  resize(800, 640);
  touch("down", 500);
  touch("up", 300);
  expect(last().layer).toBe("underground");
  touch("down", 500);
  touch("up", 400, 450);
  expect(last().layer).toBe("underground");
  touch("down", 400);
  touch("cancel", 400);
  touch("down", 400);
  touch("up", 400);
  expect(last().zoom).toBe(1);
  touch("down", 408);
  touch("up", 408);
  viewport().dispatchEvent(new MouseEvent("dblclick", { clientX: 408, clientY: 320 }));
  expect(last().zoom).toBe(2);
  touch("down", 400);
  touch("move", 250);
  touch("up", 250);
  expect(last().layer).toBe("underground");
  expect(last().zoom).toBe(2);
  expect(select).not.toHaveBeenCalled();
});

it("zooms around the first tap while dragging the second and releases scrolling after an isolated tap", () => {
  vi.useFakeTimers();
  try {
    start();
    resize(800, 640);
    const touch = (type: string, y: number) => {
      const event = new MouseEvent("pointer" + type, { clientX: 500, clientY: y, bubbles: true });
      Object.defineProperties(event, { pointerId: { value: 1 }, pointerType: { value: "touch" } });
      viewport().dispatchEvent(event);
    };
    touch("down", 320);
    touch("up", 320);
    vi.advanceTimersByTime(350);
    expect(viewport().style.touchAction).toBe("");
    touch("down", 320);
    touch("up", 320);
    touch("down", 320);
    touch("move", 430);
    touch("up", 430);
    expect(last().zoom).toBe(2);
    expect(last().x).toBeCloseTo(5000 + 50 / .064);
    expect(last().y).toBeCloseTo(5000);
    expect(select).not.toHaveBeenCalled();
  } finally {
    vi.useRealTimers();
  }
});

it.each([[-100, 3], [100, 1]] as const)("preserves the double-click target only when a wheel step continues in place (%i)", (deltaY, zoom) => {
  start();
  resize(800, 640);
  const animate = vi.fn(function (this: HTMLElement, _frames: PropertyIndexedKeyframes) {
    return { cancel: vi.fn(), finished: Promise.resolve(), effect: { getComputedTiming: () => ({ progress: .25 }) } };
  });
  const property = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "animate");
  Object.defineProperty(HTMLElement.prototype, "animate", { configurable: true, value: animate });
  try {
    const at = { clientX: 500, clientY: 280 };
    viewport().dispatchEvent(new MouseEvent("dblclick", at));
    const firstStep = animate.mock.calls.length;
    viewport().dispatchEvent(new WheelEvent("wheel", { ...at, deltaY }));
    expect(last().zoom).toBeCloseTo(zoom);
    if (deltaY < 0) {
      const index = animate.mock.contexts.indexOf(first(".world-tiles"), firstStep);
      const frames = animate.mock.calls[index]![0].transform as string[];
      const [dx, dy, scale] = frames[0]!.match(/-?[\d.]+/g)!.map(Number);
      expect(dx).toBeCloseTo(100 * (1 - 1.25 / 3));
      expect(dy).toBeCloseTo(-40 * (1 - 1.25 / 3));
      expect(scale).toBeCloseTo(1.25 / 3);
    }
  } finally {
    if (property) Object.defineProperty(HTMLElement.prototype, "animate", property);
    else Reflect.deleteProperty(HTMLElement.prototype, "animate");
  }
});

it.each(["pan", "pinch", "wheel"])("continues a %s from the visible frame of a zoom", action => {
  start({ initial: { layer: "lands_between", x: 5000, y: 5000, zoom: 20 } });
  resize(800, 640);
  const animate = () => ({ cancel() {}, finished: Promise.resolve(), effect: { getComputedTiming: () => ({ progress: .25 }) } });
  const property = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "animate");
  Object.defineProperty(HTMLElement.prototype, "animate", { configurable: true, value: animate });
  try {
    viewport().dispatchEvent(new MouseEvent("dblclick", { clientX: 500, clientY: 320 }));
    expect(last().zoom).toBe(40);
    const visibleX = 5000 + 100 / (20 * .064) - 100 / (25 * .064);
    if (action === "pan") {
      touch("down", 400);
      touch("move", 388);
      touch("up", 388);
      expect(last().zoom).toBeCloseTo(25);
      expect(last().x).toBeCloseTo(visibleX + 12 / (25 * .064));
    } else {
      if (action === "wheel") {
        viewport().dispatchEvent(new WheelEvent("wheel", { clientX: 400, clientY: 320, deltaY: -100 }));
      } else {
        touch("down", 300);
        touch("down", 500, 320, 2);
        touch("move", 600, 320, 2);
        touch("up", 600, 320, 2);
        touch("up", 300);
      }
      expect(last().zoom).toBeCloseTo(37.5);
      expect(last().x).toBeCloseTo(visibleX - (action === "wheel" ? 0 : 50) / (37.5 * .064));
    }
  } finally {
    if (property) Object.defineProperty(HTMLElement.prototype, "animate", property);
    else Reflect.deleteProperty(HTMLElement.prototype, "animate");
  }
});

it("moves the map under a discrete zoom without scaling the marker hit areas", () => {
  start();
  resize(800, 640);
  const mock = vi.fn(function (this: HTMLElement, _frames: PropertyIndexedKeyframes, _timing: KeyframeAnimationOptions) {
    return { cancel: vi.fn(), finished: Promise.resolve(), effect: { getComputedTiming: () => ({ progress: .25 }) } };
  });
  const property = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "animate");
  Object.defineProperty(HTMLElement.prototype, "animate", { configurable: true, value: mock });
  try {
    viewport().dispatchEvent(new MouseEvent("dblclick", { clientX: 500, clientY: 280 }));
    expect(last().zoom).toBe(2);
    const tiles = first(".world-tiles");
    const tile = mock.mock.contexts.indexOf(tiles);
    expect(tile).toBeGreaterThanOrEqual(0);
    expect(mock.mock.calls[tile]).toMatchObject([{ transform: expect.arrayContaining([
      "translate(50px, -20px) scale(0.5)",
    ]) }, expect.objectContaining({ duration: expect.any(Number) })]);
    const label = labels()[0]!;
    const pin = mock.mock.contexts.indexOf(label);
    expect(pin).toBeGreaterThanOrEqual(0);
    expect(mock.mock.calls[pin]?.[0]).toHaveProperty("translate");
    expect(mock.mock.calls[pin]?.[0]).not.toHaveProperty("transform");
    const group = mock.mock.contexts.indexOf(first(".world-objects"));
    expect(mock.mock.calls[group]?.[0]).toHaveProperty("opacity");
    // A second zoom starts from the visible 1.25× view, including its off-centre translation.
    const firstStep = mock.mock.calls.length;
    key(viewport(), "+");
    expect(last().zoom).toBe(4);
    const repeat = mock.mock.contexts.indexOf(tiles, firstStep);
    const initial = mock.mock.calls[repeat]?.[0]?.transform as string[];
    const [dx, dy, ratio] = initial[0]!.match(/-?[\d.]+/g)!.map(Number);
    expect(dx).toBeCloseTo(37.5);
    expect(dy).toBeCloseTo(-15);
    expect(ratio).toBeCloseTo(.3125);
    const count = mock.mock.calls.length;
    document.documentElement.dataset.reducedMotion = "true";
    key(viewport(), "-");
    expect(last().zoom).toBe(2);
    expect(mock).toHaveBeenCalledTimes(count);
    for (const result of mock.mock.results) expect(result.value.cancel).toHaveBeenCalledTimes(1);
    delete document.documentElement.dataset.reducedMotion;
    viewport().dispatchEvent(new WheelEvent("wheel", { deltaY: -100 }));
    expect(mock).toHaveBeenCalledTimes(count);
    expect(last().zoom).toBe(3);
  } finally {
    delete document.documentElement.dataset.reducedMotion;
    if (property) Object.defineProperty(HTMLElement.prototype, "animate", property);
    else Reflect.deleteProperty(HTMLElement.prototype, "animate");
  }
});

it("keeps the world coordinate under the pointer for zoom in and out", () => {
  start();
  resize(800, 640);
  function dbl(shiftKey: boolean) {
    viewport().dispatchEvent(new MouseEvent("dblclick", { clientX: 500, clientY: 280, shiftKey }));
  }
  const camera = () => first(".world-tiles").dataset.center!.split(",").map(Number);
  const [x, y, scale] = camera();
  dbl(false);
  expect(last().zoom).toBe(2);
  expect(last().x + 100 / camera()[2]!).toBeCloseTo(x! + 100 / scale!);
  expect(last().y - 40 / camera()[2]!).toBeCloseTo(y! - 40 / scale!);
  dbl(true);
  expect(camera()).toEqual([x, y, scale]);
});

it("provides accessible English names even when a label shortens or joins another", () => {
  setLocale("en", false);
  start();
  resize(300, 320);
  expect(host.textContent).toContain("World map");
  expect(first(".world-legend").textContent).toContain("exact locations");
  expect(region("Mt. Gelmir").textContent).toBe("Mt. Gelmir");
  expect(labels().some(label => label.getAttribute("aria-label")?.includes("Greyoll's Dragonbarrow"))).toBe(true);
  expect(group().getAttribute("aria-label")).toContain("Zoom in");
});

it("treats labels as plain text and releases the old map on cancellation", () => {
  const ctrl = new AbortController();
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect = disconnect; });
  start({ signal: ctrl.signal, regions: [{ id: "Altus", name: "<img src=x>", total: 19 }] });
  expect(host.querySelector("img[src=x]")).toBeNull();
  expect(first(".world-label").textContent).toContain("<img src=x>");
  const entry = region("Altus");
  ctrl.abort();
  expect(disconnect).toHaveBeenCalled();
  expect(host.childElementCount).toBe(0);
  entry.click();
  expect(select).not.toHaveBeenCalled();
  start({ signal: ctrl.signal });
  expect(host.childElementCount).toBe(0);
});

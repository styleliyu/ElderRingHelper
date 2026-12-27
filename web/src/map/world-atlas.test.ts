import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { mountWorldAtlas, type WorldAtlasOptions, type WorldAtlasState } from "./world-atlas";
import { worldLayout } from "./world-layout";
import { testMap } from "./atlas-fixture.test-support";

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
let dispose: (() => void) | undefined;

function start(options: Partial<WorldAtlasOptions> = {}) {
  dispose?.();
  document.body.append(host);
  dispose = mountWorldAtlas(host, {
    basemap: testMap, regions, select, save: state => history.push(state), ...options,
  });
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

it("loads the local tiles, all three layer totals and a full equivalent directory", () => {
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
    const byRow = expected.reduce((sum, row) => sum + row.total, 0);
    expect(Number(button.querySelector("span")!.textContent)).toBe(byRow);
    expect(all(".world-label strong").reduce((sum, el) => sum + Number(el.textContent), 0)).toBe(byRow);
    for (const row of expected) {
      const full = row.name + " · " + row.total + " 条线索";
      expect(labels().filter(marker => marker.getAttribute("aria-label")?.includes(full))).toHaveLength(1);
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
  expect(searchButton().textContent).toContain("查图中地区");
  expect(first(".world-legend").textContent).toContain("线索按地区汇总");
  expect(searchButton().getAttribute("aria-describedby")).toBe(first(".world-legend").id);
  for (const [index, layer] of layers.entries()) {
    first('.world-layer[data-layer="' + layer + '"]').click();
    const ids = worldLayout[layer].anchors.map(anchor => anchor.id).sort();
    const clues = areas.filter(row => ids.includes(row.id)).reduce((sum, row) => sum + row.total, 0);
    expect(searchButton().textContent).toContain(ids.length + " 个地区 · " + clues + " 条线索");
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
  expect(searchButton().textContent).toContain("2 个地区");
  for (const [type, x] of [["pointerdown", 400], ["pointermove", 0], ["pointerup", 0]] as const) {
    const event = new MouseEvent(type, { clientX: x, clientY: 320 });
    Object.defineProperty(event, "pointerId", { value: 7 });
    viewport().dispatchEvent(event);
  }
  expect(observed).toHaveLength(0);
  expect(searchButton().textContent).toContain("1 个地区");
  searchButton().click();
  expect(observed).toEqual([{ ids: ["Caelid"], state: { ...initial, x: 6050 } }]);
  start({ regions: values, initial: observed[0]!.state, searchVisible });
  resize(1000, 800);
  expect(searchButton().textContent).toContain("1 个地区");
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
  expect(searchButton().textContent).toContain("Search this view");
  expect(searchButton().textContent).toContain("1 region · 1 clue");
  key(viewport(), "+");
  key(viewport(), "ArrowRight");
  key(viewport(), "ArrowRight");
  expect(searchButton().disabled).toBe(true);
  expect(searchButton().textContent).toContain("0 regions · 0 clues");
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
  expect(first(".world-toggle").textContent).toContain("已选 2/4");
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

it("uses only current filtered counts, defaults to a non-empty sheet and preserves unplaced rows in text", () => {
  const only = { id: "Siofra River", name: "希芙拉河", total: 3 };
  const unknown = { id: "Unassigned", name: "未定位", total: 8 };
  start({ regions: [only, special, unknown, { ...areas[0]!, total: 0 }] });
  expect(first(".world-layer[aria-pressed=true]").dataset.layer).toBe("underground");
  expect(first(".world-label strong").textContent).toBe("3");
  expect(first(".world-total").textContent).toBe("23 条线索");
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

it("keeps Scadu Altus and its own count independent when a selected view becomes a narrow column", () => {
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
    expect(chosen.querySelector("strong")?.textContent).toBe("349");
    expect(chosen.querySelector(".world-name")?.textContent).toBe("幽影亚坛");
    const expected = Number(first(".world-layer[aria-pressed=true] span").textContent);
    expect(all(".world-label strong").reduce((sum, el) => sum + Number(el.textContent), 0)).toBe(expected);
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
  viewport().dispatchEvent(new WheelEvent("wheel", { clientX: 400, clientY: 320, deltaY: -1 }));
  expect(last().zoom).toBe(3);
});

it("provides accessible English names even when a label shortens or joins another", () => {
  setLocale("en", false);
  start();
  resize(300, 320);
  expect(host.textContent).toContain("World map");
  expect(first(".world-legend").textContent).toContain("exact locations");
  expect(region("Mt. Gelmir").getAttribute("aria-label")).toContain("Mt. Gelmir");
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

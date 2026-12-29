import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import type { PointApproval, PointMarker, SpatialSpace } from "./spatial";
import { mountSpatialView, type SpatialRoute, type SpatialViewOptions, type SpatialViewState } from "./spatial-view";

const space: SpatialSpace = {
  dataset_id: "test", build_id: "build-1", map_id: "sheet", frame_id: "frame-1",
  map_layer: "lands_between", floor: 0, width: 1000, height: 1000,
};

function row(id: number, x = 500, y = 500, layer = space) {
  const key = "er:" + (id % 2 ? "goods" : "protector") + ":" + id;
  const binding = {
    entity_id: key, member_id: key, route_id: id.toString(16).padStart(64, "0"),
    acquisition_id: "acq-" + id, method: id % 2 ? "pickup" as const : "chest" as const,
  };
  const route: SpatialRoute = {
    ...binding, dataset_id: layer.dataset_id, build_id: layer.build_id,
    evidence_scope: "member", source_kind: "acquisition", name: "物品 " + id, name_en: "Item " + id,
    entity_type: id % 2 ? "material" : "armor", scope: id % 2 ? "base" : "dlc",
  };
  const target = { ...layer, ...binding, marker_id: "m-" + id, x, y };
  const marker: PointMarker = { ...target, role: "target", precision: "exact", verification: "verified" };
  const approval: PointApproval = {
    ...target, independent: true, decision: "approved", display_allowed: true,
    review_id: "review-" + id, authorization_id: "display-" + id,
  };
  return { marker, approval, route };
}

type Row = ReturnType<typeof row>;
const host = document.createElement("div");
const onOpen = vi.fn();
const states: SpatialViewState[] = [];
const saved = () => states.at(-1)!;
const all = (selector: string) => Array.from(host.querySelectorAll<HTMLElement>(selector));
const first = (selector: string) => all(selector)[0]!;
const activeKey = () => (document.activeElement as HTMLElement).dataset.spatialKey;
const key = (el: HTMLElement, key: string) => el.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
const stage = () => first(".spatial-stage");
const pins = () => all(".spatial-pin");
const picks = () => all(".spatial-pick");
let dispose: (() => void) | undefined;

function mount(rows: Row[], overrides: Partial<SpatialViewOptions> = {}) {
  dispose?.();
  dispose = mountSpatialView(host, {
    space, source: {
      markers: rows.map(r => r.marker), approvals: rows.map(r => r.approval), routes: rows.map(r => r.route),
    },
    onOpen, onStateChange: state => states.push(state), ...overrides,
  });
}

function filter(index: number, value: string) {
  const menu = all(".spatial-filter")[index] as HTMLSelectElement;
  menu.focus();
  menu.value = value;
  menu.dispatchEvent(new Event("change"));
  expect(document.activeElement).toBe(menu);
}

beforeEach(() => {
  document.body.append(host);
  setLocale("zh", false);
  states.length = 0;
  onOpen.mockClear();
});
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.remove();
  setLocale("zh", false);
  vi.unstubAllGlobals();
});

it("mounts nothing without bound approved targets and removes a previous view after withdrawal", () => {
  const item = row(1);
  mount([item]);
  expect(pins()).toHaveLength(1);
  Object.assign(item.approval, { decision: "revoked" });
  mount([item]);
  expect(host.childElementCount).toBe(0);
  mount([], { space: { ...space, width: -1 } });
  expect(host.childElementCount).toBe(0);
  mount([row(1)], { source: { markers: [row(1).marker], routes: [row(1).route], approvals: [] } });
  expect(host.childElementCount).toBe(0);
  expect(onOpen).not.toHaveBeenCalled();
});

it("keeps other sheets, floors, layers, builds and unreviewed names out of the DOM and filter menus", () => {
  const pending = row(2);
  Object.assign(pending.marker, { verification: "pending" });
  const unapproved = row(4);
  Object.assign(unapproved.approval, { display_allowed: false });
  mount([row(1), pending, unapproved, row(6, 500, 500, { ...space, map_layer: "underground" }),
    row(8, 500, 500, { ...space, floor: -1 }), row(10, 500, 500, { ...space, build_id: "old" }),
    row(12, 500, 500, { ...space, map_id: "other" })], { selectedMarkerId: "m-2" });
  expect(picks()).toHaveLength(1);
  expect(host.innerHTML).not.toMatch(/物品 [2468]|物品 1[02]|宝箱|防具|DLC|review-|display-/);
  expect(pins()).toHaveLength(1);
  expect(host.querySelector(".spatial-summary")).toBeNull();
  expect(pins()[0]!.getAttribute("aria-pressed")).toBe("false");
});

it("does not reveal a route with ambiguous name or category even when its point is approved", () => {
  const bad = row(1);
  bad.route.name = "different";
  mount([row(1), bad]);
  expect(host.childElementCount).toBe(0);
  Object.assign(bad.route, { entity_type: "npc" });
  mount([bad]);
  expect(host.childElementCount).toBe(0);
});

it("lists every approved item at the same position, focuses the selected row and opens its bound acquisition", () => {
  mount([row(1), row(2), row(3, 950, 950)]);
  expect(pins()).toHaveLength(2);
  expect(picks()).toHaveLength(3);
  expect(first(".spatial-site small").textContent).toBe("地点 1");
  expect(first(".spatial-site").querySelectorAll(".spatial-read")).toHaveLength(2);
  const second = picks()[1]!;
  second.focus();
  second.click();
  expect(activeKey()).toBe("item/m-2");
  expect(picks()[0]!.getAttribute("aria-pressed")).toBe("true");
  expect(pins()[0]!.dataset.spatialKey).toBe("pin/m-2");
  const read = first(".spatial-read");
  read.focus();
  read.click();
  expect(activeKey()).toBe("read/m-2");
  expect(onOpen).toHaveBeenCalledWith(expect.objectContaining({
    entity_id: "er:protector:2", acquisition_id: "acq-2", route_id: row(2).route.route_id,
  }));
  expect(saved().selected_marker_id).toBe("m-2");
});

it("filters before pixel clustering and does not leave an ineligible selected marker", () => {
  mount([row(1, 400), row(2, 500), row(3, 600)]);
  expect(pins()).toHaveLength(2);
  picks()[1]!.click();
  expect(pins()).toHaveLength(1);
  filter(0, "material");
  expect(saved().selected_marker_id).toBeUndefined();
  expect(pins()).toHaveLength(2);
  expect(picks()).toHaveLength(2);
  filter(1, "chest");
  expect(pins()).toHaveLength(0);
  expect(first(".spatial-empty").hidden).toBe(false);
  filter(0, "");
  expect(picks()[0]!.textContent).toContain("物品 2");
  filter(1, "");
  filter(2, "base");
  expect(picks()).toHaveLength(2);
});

it("supports keyboard marker traversal, stage navigation and zoom without losing focus", () => {
  mount([row(1, 100), row(2, 900)]);
  const firstPin = pins()[0]!;
  firstPin.focus();
  key(firstPin, "ArrowRight");
  expect(activeKey()).toBe("pin/m-2");
  (document.activeElement as HTMLButtonElement).click();
  expect(activeKey()).toBe("pin/m-2");
  expect(saved().selected_marker_id).toBe("m-2");
  const surface = stage();
  surface.focus();
  key(surface, "+");
  key(surface, "ArrowLeft");
  expect(saved().zoom).toBe(2);
  expect(saved().center_x).toBeLessThan(500);
  expect(document.activeElement).toBe(surface);
  expect(pins().some(p => p.getAttribute("aria-pressed") === "true")).toBe(false);
  expect(first(".spatial-selection").textContent).toBe("已选 物品 2 · 视野外");
  all(".spatial-tool").find(b => b.textContent === "定位所选")!.click();
  expect(first(".spatial-selection").textContent).toBe("已选 物品 2");
  expect(first(".spatial-pin").getAttribute("aria-pressed")).toBe("true");
  key(surface, "Home");
  expect(saved().zoom).toBe(1);
  expect(saved().center_x).toBe(500);
});

it("uses mouse wheel only on a focused view and persists the end of a drag", () => {
  mount([row(1)]);
  const wheel = () => new WheelEvent("wheel", { deltaY: -1, clientX: 320, clientY: 210, cancelable: true });
  expect(stage().dispatchEvent(wheel())).toBe(true);
  stage().focus();
  expect(stage().dispatchEvent(new WheelEvent("wheel", { deltaY: 1, cancelable: true }))).toBe(true);
  expect(stage().dispatchEvent(wheel())).toBe(false);
  expect(saved().zoom).toBe(2);
  const before = saved().center_x;
  const send = (name: string, x: number) => stage().dispatchEvent(new MouseEvent(name, { clientX: x, clientY: 100 }));
  send("pointerdown", 220);
  send("pointermove", 130);
  send("pointerup", 130);
  expect(saved().center_x).toBeGreaterThan(before);
  expect(document.activeElement).toBe(stage());
});

it("restores in-sheet filters, pan and zoom but ignores stale state and an out-of-scope target", () => {
  const rows = [row(1, 100, 500), row(2, 950, 950)];
  mount(rows, { selectedMarkerId: "m-1" });
  expect(first(".spatial-pin").getAttribute("aria-pressed")).toBe("true");
  filter(0, "material");
  expect(saved().zoom).toBe(4);
  expect(saved().center_x).toBeLessThan(500);
  const old = saved();
  mount(rows, { initialState: old });
  expect(first(".spatial-level").textContent).toBe("4×");
  expect(pins()[0]!.dataset.spatialKey).toBe("pin/m-1");
  expect((all(".spatial-filter")[0] as HTMLSelectElement).value).toBe("material");
  mount(rows, { initialState: { ...old, floor: 3 }, selectedMarkerId: "invalid" });
  expect(first(".spatial-level").textContent).toBe("1×");
  expect(picks()).toHaveLength(2);
  expect((all(".spatial-filter")[0] as HTMLSelectElement).value).toBe("");
});

it("bounds list rendering for a crowded chest and preserves focus across pages and resize", () => {
  mount(Array.from({ length: 2000 }, (_, i) => row(i + 1)));
  expect(pins()).toHaveLength(1);
  expect(picks()).toHaveLength(8);
  expect(first(".spatial-pages span").textContent).toBe("1 / 250");
  expect(host.textContent).not.toContain("2000 件物品");
  const next = all(".spatial-pages button")[1]!;
  next.focus();
  next.click();
  expect(saved().page).toBe(1);
  expect(document.activeElement).toBe(next);
  const last = picks().at(-1)!;
  const targetKey = last.dataset.spatialKey;
  last.focus();
  last.click();
  expect(saved().page).toBe(0);
  expect(activeKey()).toBe(targetKey);
  window.dispatchEvent(new Event("resize"));
  expect(activeKey()).toBe(targetKey);
});

it("serves localized names via text nodes and disconnects the observer and callbacks", () => {
  const disconnect = vi.fn();
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect = disconnect; });
  setLocale("en", false);
  const item = row(1);
  item.route.name_en = "<img src=private>";
  mount([item]);
  expect(host.textContent).not.toMatch(/1 site|1 item/);
  expect(first(".spatial-panel").getAttribute("aria-label")).toBe("Items at these sites");
  expect(host.textContent).toContain("<img src=private>");
  expect(host.querySelector("img")).toBeNull();
  const read = first(".spatial-read");
  dispose?.();
  expect(host.childElementCount).toBe(0);
  expect(disconnect).toHaveBeenCalled();
  read.click();
  expect(onOpen).not.toHaveBeenCalled();
});

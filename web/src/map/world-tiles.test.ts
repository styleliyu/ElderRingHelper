import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { tileRenderer, validBasemap, type Basemap, type TileSheet, type WorldLayer } from "./world-tiles";

const revision = "0123456789abcdef".repeat(4);
const surface: TileSheet = {
  id: "M00", width: 2048, height: 1536, origin_x: -256, origin_y: 100, scale: 2, max_level: 2,
};
const below: TileSheet = {
  id: "M01", width: 1025, height: 513, origin_x: 300, origin_y: -600, scale: .5, max_level: 2,
};
const shadow: TileSheet = {
  id: "M10", width: 512, height: 310, origin_x: 0, origin_y: 0, scale: 1, max_level: 0,
};
const data: Basemap = {
  dataset_id: "eldenring", build_id: "stable", revision, tile_size: 512, layers: [surface, below, shadow],
};
const base = "/v1/map/basemap/" + revision + "/";
const host = document.createElement("div");
const failed = vi.fn();
let renderer: ReturnType<typeof tileRenderer>;
const images = () => [...host.querySelectorAll("img")];
const pending = () => images().filter(image => image.style.visibility === "hidden");
const get = (key: string, layer: WorldLayer = "M00") =>
  images().find(image => image.getAttribute("src") === base + layer + "/" + key + ".webp")!;
function event(image: HTMLImageElement, type = "load") {
  if (type === "load") {
    const [layer, level, x, y] = image.getAttribute("src")!.slice(base.length, -5).split("/");
    const sheet = data.layers.find(row => row.id === layer)!;
    const factor = 2 ** (sheet.max_level - Number(level));
    Object.defineProperties(image, {
      naturalWidth: { value: Math.min(512, Math.ceil(sheet.width / factor) - Number(x) * 512) },
      naturalHeight: { value: Math.min(512, Math.ceil(sheet.height / factor) - Number(y) * 512) },
    });
  }
  image.dispatchEvent(new Event(type));
}
const settle = () => {
  for (let n = 0; n < 300 && pending().length; n++) {
    expect(pending().length).toBeLessThanOrEqual(6);
    event(pending()[0]!);
  }
  expect(pending()).toHaveLength(0);
};
function at(x: number, y: number, width = 512, height = 512, scale = 1, sheet = surface) {
  return { x: sheet.origin_x + x / sheet.scale, y: sheet.origin_y + y / sheet.scale, width, height, scale: scale * sheet.scale };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("devicePixelRatio", 1);
  host.replaceChildren();
  failed.mockClear();
  renderer = tileRenderer(host, data, failed);
});

afterEach(() => {
  renderer.dispose();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("accepts three unique known layers in any order, including odd sizes and the exact pixel cap", () => {
  expect(validBasemap(data, "stable")).toBe(true);
  expect(validBasemap({ ...data, layers: [below, shadow, { ...surface, width: 32768, height: 16384, max_level: 6 }] }, "stable")).toBe(true);
  expect(validBasemap({ ...data, layers: [below, shadow, { ...surface, width: 1, height: 1, max_level: 0 }] }, "stable")).toBe(true);
});

it("rejects foreign editions, malformed revisions and missing or duplicated sheets", () => {
  for (const value of [null, false, {}, { ...data, dataset_id: "convergence" }, { ...data, build_id: "old" },
    { ...data, revision: revision.toUpperCase() }, { ...data, revision: revision.slice(1) }, { ...data, revision: "../" + revision },
    { ...data, revision: [revision] }, { ...data, tile_size: 256 }, { ...data, layers: [surface, shadow] },
    { ...data, layers: [surface, surface, below] }, { ...data, layers: [surface, below, null] },
    { ...data, layers: [surface, below, shadow, shadow] }]) expect(validBasemap(value, "stable")).toBe(false);
  expect(validBasemap({ ...data, build_id: "" }, "")).toBe(false);
});

it("refuses unsafe dimensions, unbounded coordinates and levels that do not match the largest dimension", () => {
  for (const invalid of [{ width: 0 }, { height: 1.5 }, { width: 32769 }, { height: "512" },
    { width: 32768, height: 16385, max_level: 6 }, { origin_x: Infinity }, { origin_y: null }, { scale: NaN },
    { scale: 0 }, { scale: -1 }, { max_level: 1 }, { max_level: 3 }, { id: "M02" }, { id: "../M00" }]) {
    expect(validBasemap({ ...data, layers: [{ ...surface, ...invalid }, below, shadow] }, "stable")).toBe(false);
  }
});

it("starts with just the overview, retaining it until the sharp tiles arrive", () => {
  const view = at(512, 256);
  renderer.draw("M00", view, true);
  const thumbnail = get("0/0/0");
  expect(images()).toEqual([thumbnail]);
  event(thumbnail);
  renderer.draw("M00", view);
  expect(pending()).toHaveLength(2);
  expect(thumbnail.hidden).toBe(false);
  settle();
  expect(thumbnail.hidden).toBe(true);
  expect(get("0/0/0")).toBe(thumbnail);
});

it("uses the layer's L0 origin and scale, and requests no neighbor at a shared tile edge", () => {
  renderer.draw("M00", { x: 128, y: 484, width: 512, height: 512, scale: 2 });
  expect(images().map(image => image.getAttribute("src"))).toEqual([base + "M00/0/0/0.webp", base + "M00/2/1/1.webp"]);
  const tile = get("2/1/1");
  expect(tile.style.left).toBe("0px");
  expect(tile.style.top).toBe("0px");
  expect(tile.style.width).toBe("512px");
  expect(tile.style.height).toBe("512px");
  expect(tile.draggable).toBe(false);
  expect(tile.alt).toBe("");
  event(tile);
  expect(tile.style.visibility).toBe("visible");
});

it("draws exactly the unpadded final row and column and places fractional zoom edges without gaps", () => {
  renderer.draw("M01", at(512.5, 256.5, 1025, 513, 1, below));
  settle();
  expect(images()).toHaveLength(7);
  const corner = get("2/2/1", "M01");
  expect([corner.style.left, corner.style.top, corner.style.width, corner.style.height])
    .toEqual(["1024px", "512px", "1px", "1px"]);
  renderer.draw("M01", at(511.13, 255.8, 1025, 513, .79, below));
  const first = get("2/0/0", "M01").style;
  const middle = get("2/1/0", "M01").style;
  expect(parseFloat(first.left) + parseFloat(first.width)).toBe(parseFloat(middle.left));
  expect(parseFloat(middle.left) + parseFloat(middle.width)).toBe(parseFloat(corner.style.left));
  expect(parseFloat(first.top) + parseFloat(first.height)).toBe(parseFloat(corner.style.top));
  expect(pending()).toHaveLength(0);
});

it("keeps the overview visible until the last new tile is decoded", async () => {
  renderer.draw("M00", at(256, 256));
  const overview = get("0/0/0");
  event(overview);
  const tile = get("2/0/0");
  let finish!: () => void;
  tile.decode = () => new Promise<void>(resolve => { finish = resolve; });
  event(tile);
  expect(tile.style.visibility).toBe("hidden");
  expect(overview.hidden).toBe(false);
  finish();
  await Promise.resolve();
  expect(tile.style.visibility).toBe("visible");
  expect(overview.hidden).toBe(true);
  expect(failed).not.toHaveBeenCalled();
});

it("leaves fallback pixels on a decoding error and retries the failed cell", async () => {
  const view = at(256, 256);
  renderer.draw("M00", view);
  const overview = get("0/0/0");
  event(overview);
  const tile = get("2/0/0");
  tile.decode = () => Promise.reject(new Error("decode failed"));
  event(tile);
  await Promise.resolve();
  expect(overview.hidden).toBe(false);
  expect(host.contains(tile)).toBe(false);
  expect(failed).toHaveBeenCalledTimes(1);
  renderer.draw("M00", view);
  vi.advanceTimersByTime(50);
  expect(pending()).toHaveLength(1);
  settle();
  expect(overview.hidden).toBe(true);
});

it("ignores an old decode settling after a different map is already sharp", async () => {
  renderer.draw("M00", at(256, 256));
  const tile = get("2/0/0");
  let reject!: () => void;
  tile.decode = () => new Promise<void>((_, fail) => { reject = fail; });
  event(tile);
  renderer.draw("M10", at(256, 155, 512, 310, 1, shadow));
  settle();
  reject();
  await Promise.resolve();
  expect(images()).toEqual([get("0/0/0", "M10")]);
  expect(failed).not.toHaveBeenCalled();
});

it("retains a coarse overview while sharpening, respects device density, and discards obsolete levels", () => {
  const overview = at(1024, 768, 512, 384, .25);
  renderer.draw("M00", overview);
  expect(images()).toHaveLength(1);
  const thumbnail = get("0/0/0");
  event(thumbnail);
  vi.stubGlobal("devicePixelRatio", 2);
  renderer.draw("M00", overview);
  vi.advanceTimersByTime(50);
  expect(get("0/0/0")).toBe(thumbnail);
  expect(thumbnail.style.visibility).toBe("visible");
  expect(pending()).toHaveLength(4);
  settle();
  expect(thumbnail.hidden).toBe(true);
  const prior = get("1/0/0");
  renderer.draw("M00", at(750, 530, 512, 384, .6));
  expect(thumbnail.hidden).toBe(false);
  vi.advanceTimersByTime(50);
  expect(host.contains(prior)).toBe(true);
  expect(pending().length).toBeGreaterThan(0);
  settle();
  expect(host.contains(prior)).toBe(false);
  expect(get("0/0/0")).toBe(thumbnail);
  expect(get("2/1/1")).toBeTruthy();
  renderer.draw("M00", at(750, 530, 512, 384, 20));
  vi.advanceTimersByTime(50);
  expect(images()).toHaveLength(2);
  expect(get("2/1/1")).toBeTruthy();
});

it("keeps the previous view covered during zoom even if all destination tiles are cached", async () => {
  renderer.draw("M00", at(1024, 768, 512, 384, .5));
  settle();
  const overview = get("0/0/0");
  const previous = get("1/0/0");
  expect(previous).toBeDefined();
  renderer.draw("M00", at(1536, 1230));
  let finish!: () => void;
  renderer.hold(new Promise<void>(resolve => { finish = resolve; }));
  vi.advanceTimersByTime(50);
  settle();
  expect(overview.hidden).toBe(false);
  expect(host.contains(previous)).toBe(true);
  finish();
  await Promise.resolve();
  expect(overview.hidden).toBe(true);
  expect(host.contains(previous)).toBe(false);
});

it("releases a cancelled motion without retiring the newer view", async () => {
  renderer.draw("M00", at(1024, 768, 512, 384, .25));
  settle();
  renderer.draw("M00", at(750, 530));
  renderer.hold(Promise.reject(new Error("interrupted")));
  let cancel!: () => void;
  renderer.hold(new Promise((_, reject) => { cancel = reject; }));
  vi.advanceTimersByTime(50);
  settle();
  await Promise.resolve();
  expect(get("0/0/0").hidden).toBe(false);
  cancel();
  await Promise.resolve();
  expect(get("0/0/0").hidden).toBe(true);
  expect(failed).not.toHaveBeenCalled();
});

it("starts at the center, limits parallel image requests and pumps the remainder as slots free", () => {
  renderer.draw("M00", at(1024, 768, 2048, 1536));
  expect(images()).toHaveLength(6);
  expect(images()[0]).toBe(get("0/0/0"));
  expect(images()[1]).toBe(get("2/1/1"));
  event(images()[0]!);
  expect(images()).toHaveLength(7);
  expect(pending()).toHaveLength(6);
  settle();
  expect(images()).toHaveLength(13);
  expect(failed).not.toHaveBeenCalled();
});

it("moves loaded pixels on every pan but only schedules the final visible cells of a burst", () => {
  renderer.draw("M00", at(256, 256));
  settle();
  const initial = get("2/0/0");
  for (let n = 1; n <= 384; n++) renderer.draw("M00", at(256 + n * 4, 256));
  expect(initial.style.left).toBe("-1536px");
  vi.advanceTimersByTime(49);
  expect(pending()).toHaveLength(0);
  vi.advanceTimersByTime(1);
  expect(images()).toHaveLength(2);
  expect(initial.hasAttribute("src")).toBe(false);
  const right = get("2/3/0");
  expect(pending()).toEqual([right]);
  renderer.draw("M00", at(1792, 256));
  vi.advanceTimersByTime(120);
  expect(get("2/3/0")).toBe(right);
});

it("drops the old queue when dragging to another viewport, even if an old image finishes mid-drag", () => {
  renderer.draw("M00", at(1024, 768, 2048, 1536));
  const stale = get("2/1/1");
  renderer.draw("M00", at(1792, 1280));
  event(stale, "error");
  expect(images()).toHaveLength(5);
  vi.advanceTimersByTime(50);
  expect(images()).toHaveLength(2);
  expect(get("2/3/2")).toBeTruthy();
  expect(failed).not.toHaveBeenCalled();
});

it("reports one error per attempt and retries missing cells without losing successful tiles", () => {
  const view = at(512, 256);
  renderer.draw("M00", view);
  const thumbnail = get("0/0/0");
  event(thumbnail);
  event(get("2/0/0"), "error");
  event(get("2/1/0"), "error");
  expect(failed).toHaveBeenCalledOnce();
  expect(images()).toEqual([thumbnail]);
  renderer.draw("M00", view);
  vi.advanceTimersByTime(50);
  expect(pending()).toHaveLength(2);
  settle();
  renderer.draw("M00", view);
  vi.advanceTimersByTime(100);
  expect(images()).toHaveLength(3);
  expect(pending()).toHaveLength(0);
  expect(failed).toHaveBeenCalledOnce();
});

it("cancels the previous layer and ignores late events or draws after disposal", () => {
  const external = document.createElement("span");
  host.append(external);
  renderer.draw("M00", at(256, 256));
  const stale = get("2/0/0");
  const late = stale.onerror;
  renderer.draw("M00", at(768, 256));
  renderer.draw("M10", at(256, 155, 512, 310, 1, shadow));
  expect(images()).toHaveLength(1);
  expect(get("0/0/0", "M10")).toBeTruthy();
  expect(stale.hasAttribute("src")).toBe(false);
  expect(stale.onload).toBeNull();
  late?.call(stale, new Event("error"));
  vi.advanceTimersByTime(100);
  expect(failed).not.toHaveBeenCalled();
  renderer.dispose();
  renderer.dispose();
  renderer.draw("M00", at(256, 256));
  expect([...host.children]).toEqual([external]);
  expect(vi.getTimerCount()).toBe(0);
});

it("requests nothing outside the sheet or for invalid and collapsed viewports, then resumes", () => {
  const view = at(256, 256);
  for (const invalid of [at(-256, 120), at(2304, 120), at(120, 1792), at(100, -256),
    { ...view, width: 0 }, { ...view, height: -1 }, { ...view, scale: Infinity }, { ...view, x: NaN }]) {
    renderer.draw("M00", invalid);
    expect(images()).toHaveLength(0);
  }
  renderer.draw("M00", view);
  expect(images()).toHaveLength(2);
  renderer.draw("M00", at(-999, 999));
  expect(images()).toHaveLength(0);
});

it("detects a padded edge at a reduced level and retries with its true one-pixel width", () => {
  const loaded = vi.fn();
  renderer.dispose();
  renderer = tileRenderer(host, data, failed, loaded);
  const view = at(512.5, 256.5, 513, 257, .5, below);
  renderer.draw("M01", view);
  const edge = get("1/1/0", "M01");
  Object.defineProperties(edge, { naturalWidth: { value: 512 }, naturalHeight: { value: 257 } });
  edge.dispatchEvent(new Event("load"));
  expect(failed).toHaveBeenCalledOnce();
  expect(loaded).not.toHaveBeenCalled();
  expect(host.contains(edge)).toBe(false);
  renderer.draw("M01", view);
  vi.advanceTimersByTime(50);
  settle();
  expect(get("1/1/0", "M01").naturalWidth).toBe(1);
  expect(get("1/1/0", "M01").naturalHeight).toBe(257);
  expect(loaded).toHaveBeenCalledOnce();
});

it("bounds exceptionally large display requests by lowering the sampled level", () => {
  const full = { ...surface, width: 32768, height: 16384, max_level: 6 };
  renderer.dispose();
  renderer = tileRenderer(host, { ...data, layers: [full, below, shadow] }, failed);
  renderer.draw("M00", at(16384, 8192, full.width, full.height, 1, full));
  expect(pending()).toHaveLength(6);
  expect(pending().slice(1).every(image => image.src.includes("/M00/4/"))).toBe(true);
});

it("frees stalled image slots and leaves no timeout or late failure after disposal", () => {
  renderer.draw("M00", at(1024, 768, 2048, 1536));
  const original = pending();
  vi.advanceTimersByTime(20000);
  expect(failed).toHaveBeenCalledOnce();
  expect(original.every(image => !image.hasAttribute("src"))).toBe(true);
  expect(pending()).toHaveLength(6);
  renderer.dispose();
  expect(vi.getTimerCount()).toBe(0);
  vi.advanceTimersByTime(20000);
  expect(failed).toHaveBeenCalledOnce();
});

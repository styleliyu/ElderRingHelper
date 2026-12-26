import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";
import type { EntryImage } from "../api/types";
import { entryHash } from "../router";
import { iconContourFit } from "./entry-icon-fit";
import { entryPicture, entryThumbnail } from "./entry-image";

const side = 96;
function rectangle(x: number, y: number, width: number, height: number, alpha = 255) {
  const data = new Uint8ClampedArray(4 * side * side);
  for (let row = y; row < y + height; row++) {
    for (let col = x; col < x + width; col++) data[4 * (row * side + col) + 3] = alpha;
  }
  return data;
}

describe("transparent icon contours", () => {
  it("centres a silhouette with a faint shadow without filling the entire slot", () => {
    const data = rectangle(21, 14, 27, 36);
    data[4 * (54 * side + 55) + 3] = 1;
    const fit = iconContourFit(data, side)!;
    const x = (u: number) => 0.5 + fit.x / 100 + (u / side - 0.5) * fit.scale;
    const y = (v: number) => 0.5 + fit.y / 100 + (v / side - 0.5) * fit.scale;
    expect(x(21) + x(56)).toBeCloseTo(1);
    expect(y(14) + y(55)).toBeCloseTo(1);
    expect(Math.min(x(21), y(14))).toBeGreaterThan(0.1);
    expect(fit.scale).toBeGreaterThan(1.5);
    expect(fit.scale).toBeLessThanOrEqual(1.85);
  });

  it("keeps different sizes distinguishable and caps magnification", () => {
    const small = iconContourFit(rectangle(30, 30, 25, 31), side)!;
    const larger = iconContourFit(rectangle(25, 23, 40, 50), side)!;
    expect(small.scale).toBe(1.85);
    expect(small.scale * 31).toBeLessThan(larger.scale * 50);
    expect(larger.scale * 50).toBeLessThan(side * 0.8);
  });

  it("leaves large, edge-touching, empty, noisy and malformed probes alone", () => {
    for (const data of [
      rectangle(0, 0, side, side), rectangle(23, 3, 30, 89), rectangle(1, 10, 37, 38),
      rectangle(28, 28, 34, 36, 0), rectangle(28, 28, 34, 36, 1), rectangle(40, 40, 2, 2),
      new Uint8ClampedArray(3),
    ]) expect(iconContourFit(data, side)).toBeNull();
  });
});

const dataset = "onimusha-guide";
const base = "/datasets/onimusha-guide/media/entry-images/ei-0123456789abcdef/";
const image: EntryImage = {
  thumbnail: { url: base + "thumb/00031.webp", width: 320, height: 320 },
  detail: { url: base + "detail/00031.webp", width: 1024, height: 1024 },
};

function mount(source = image, id = "er:talisman:onimusha-guide-example", compact = false) {
  const host = document.createElement("div");
  host.dataset.layout = "grid";
  host.innerHTML = '<ul class="catalog-results"><li><a class="result-link"></a></li></ul>';
  host.querySelector("a")!.href = entryHash(id);
  const frame = entryThumbnail(source, "示例", compact ? "compact" : "default", dataset)!;
  host.querySelector("li")!.prepend(frame);
  document.body.append(host);
  const img = frame.querySelector("img")!;
  const load = (height = 320) => {
    Object.defineProperties(img, { naturalWidth: { value: 320 }, naturalHeight: { value: height } });
    img.dispatchEvent(new Event("load"));
  };
  return { host, frame, img, load };
}

describe("catalog thumbnails", () => {
  it("skips maps, unrelated assets, compact icons, detached rows and other datasets", () => {
    const context = vi.spyOn(HTMLCanvasElement.prototype, "getContext");
    mount(image, "er:map:onimusha-guide-example").load();
    mount(image, "er:talisman:clever-guide-example").load();
    mount(image, undefined, true).load();
    mount().load(160);
    const detached = mount();
    detached.host.remove();
    detached.load();
    mount({ ...image, detail: { ...image.detail, url: base + "detail/00032.webp" } }).load();
    const notCatalog = mount();
    notCatalog.host.querySelector("ul")!.className = "other";
    notCatalog.load();
    expect(context).not.toHaveBeenCalled();
  });

  it("reuses the probe for grid and list, including negative results, and preserves originals on failure", () => {
    const styles = document.createElement("style");
    styles.textContent = readFileSync(resolve(process.cwd(), "src/components/entry-icon-fit.css"), "utf8");
    document.body.append(styles);
    const drawImage = vi.fn();
    const clearRect = vi.fn();
    const getImageData = vi.fn(() => ({ data: rectangle(32, 28, 32, 40) }));
    const context = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage, clearRect, getImageData,
    } as unknown as CanvasRenderingContext2D);
    const { host, img, frame, load } = mount();
    load();
    expect(getImageData).toHaveBeenCalledWith(0, 0, side, side);
    expect(drawImage).toHaveBeenCalledWith(img, 0, 0, side, side);
    expect(frame.style.getPropertyValue("--entry-icon-fit")).toContain("scale(");
    const grid = getComputedStyle(img).transform;
    expect(grid).toBeTruthy();
    host.dataset.layout = "list";
    expect(getComputedStyle(img).transform).not.toBe(grid);
    host.dataset.layout = "grid";
    expect(getComputedStyle(img).transform).toBe(grid);
    expect(img.getAttribute("src")).toBe(image.thumbnail.url);
    expect(img.loading).toBe("lazy");
    expect(entryPicture(image, "示例", dataset)!.querySelector("img")!.getAttribute("src")).toBe(image.detail.url);
    const again = mount();
    again.load();
    expect(again.frame.classList.contains("entry-thumbnail--fitted")).toBe(true);
    expect(getImageData).toHaveBeenCalledTimes(1);

    const version = (value: string) => ({
      thumbnail: { ...image.thumbnail, url: image.thumbnail.url.replace("0123456789abcdef", value) },
      detail: { ...image.detail, url: image.detail.url.replace("0123456789abcdef", value) },
    });
    const full = version("0000000000000001");
    getImageData.mockReturnValueOnce({ data: rectangle(0, 0, side, side) });
    for (let i = 0; i < 2; i++) {
      const large = mount(full);
      large.load();
      expect(large.frame.classList.contains("entry-thumbnail--fitted")).toBe(false);
    }
    expect(context).toHaveBeenCalledTimes(1);
    expect(clearRect).toHaveBeenCalledTimes(2);
    getImageData.mockImplementationOnce(() => { throw new Error("Read unavailable"); });
    const unavailable = mount(version("0000000000000002"));
    unavailable.load();
    expect(unavailable.img.isConnected).toBe(true);
    expect(unavailable.frame.classList.contains("entry-thumbnail--fitted")).toBe(false);
    const next = mount(version("0000000000000003"));
    next.load();
    expect(next.frame.classList.contains("entry-thumbnail--fitted")).toBe(true);
    expect(context).toHaveBeenCalledTimes(2);
  });
});

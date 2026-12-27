import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { detectCrops, findIconBoxes } from "./auto-crop";
import { mountCropControls } from "./icon-dialog";

function frame(width = 220, height = 120) {
  const data = new Uint8ClampedArray(width * height * 4);
  function pixel(x: number, y: number, gray: number) {
    const i = (y * width + x) * 4;
    data[i] = data[i + 1] = data[i + 2] = gray;
    data[i + 3] = 255;
  }
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) pixel(x, y, 26);
  function cell(left: number, top: number, size: number, edge = 100, ink = 165) {
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const distance = Math.hypot(x - size / 2, y - size / 2) / size;
        const border = Math.min(x, y, size - x - 1, size - y - 1) === 0;
        pixel(left + x, top + y, border ? edge : distance < .36 && distance > .16 ? ink : 26);
      }
    }
  }
  return { data, width, height, pixel, cell };
}

function pair() {
  const screen = frame();
  screen.cell(18, 26, 64);
  screen.cell(108, 26, 64);
  return screen;
}

afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  setLocale("zh", false);
});

describe("local screenshot proposals", () => {
  it.each([100, 33, 26])("finds one icon, including a dim or borderless slot (edge %i)", edge => {
    const screen = frame();
    screen.cell(65, 15, 90, edge);
    const boxes = findIconBoxes(screen);
    expect(boxes).toHaveLength(1);
    const box = boxes[0]!;
    expect(Math.abs(box.x + box.size / 2 - 110)).toBeLessThan(3);
    expect(Math.abs(box.y + box.size / 2 - 60)).toBeLessThan(3);
    expect(box.size).toBeGreaterThan(60);
    expect(box.size).toBeLessThanOrEqual(90);
  });

  it("returns populated grid cells once in reading order, excluding a blank slot and adjacent text", () => {
    const screen = frame(540, 360);
    const expected: [number, number][] = [];
    for (let i = 0; i < 15; i++) {
      const x = 24 + i % 5 * 70, y = 38 + Math.floor(i / 5) * 70;
      screen.cell(x, y, 66, i === 4 ? 175 : 67, i === 6 ? 26 : 165);
      if (i !== 6) expected.push([x + 33, y + 33]);
    }
    for (let row = 0; row < 8; row++) {
      for (let x = 385; x < 509; x++) screen.pixel(x, 96 + row * 12, 167);
    }
    const boxes = findIconBoxes(screen);
    expect(boxes).toHaveLength(expected.length);
    boxes.forEach(({ x, y, size }, i) => {
      const [cx, cy] = expected[i]!;
      expect(Math.hypot(x + size / 2 - cx, y + size / 2 - cy)).toBeLessThan(3);
      expect(size).toBeGreaterThanOrEqual(60);
      expect(size).toBeLessThanOrEqual(66);
    });
  });

  it("keeps close borderless silhouettes separate and caps large screenshot previews", () => {
    const plain = frame();
    for (let i = 0; i < 3; i++) plain.cell(8 + 66 * i, 25, 64, 26);
    const crops = findIconBoxes(plain);
    expect(crops).toHaveLength(3);
    expect(crops[0]!.x + crops[0]!.size).toBeLessThanOrEqual(crops[1]!.x);
    const large = frame(720, 640);
    for (let n = 0; n < 80; n++) large.cell(16 + n % 10 * 65, 14 + Math.floor(n / 10) * 65, 60);
    expect(findIconBoxes(large)).toHaveLength(25);
  });

  it("rejects empty, near-uniform and noisy frames and does not merge quadrants into a single tile", () => {
    const screen = frame();
    expect(findIconBoxes(screen)).toEqual([]);
    screen.cell(15, 27, 64, 140, 26);
    screen.cell(108, 27, 64, 76, 31);
    expect(findIconBoxes(screen)).toEqual([]);
    for (let y = 0; y < screen.height; y++) {
      for (let x = 0; x < screen.width; x++) screen.pixel(x, y, (33 * x + 73 * y + (x ^ y)) % 255);
    }
    expect(findIconBoxes(screen)).toEqual([]);
    const divided = frame();
    divided.cell(40, 12, 96);
    for (let i = 0; i < 96; i++) {
      divided.pixel(88, 12 + i, 126);
      divided.pixel(40 + i, 60, 126);
    }
    expect(findIconBoxes(divided).every(box => box.size < 53)).toBe(true);
  });

  it("bounds the pixel read, maps back to source coordinates, and clears the scratch canvas", () => {
    const reduced = frame(832, 416);
    reduced.cell(480, 212, 82);
    const scratch = document.createElement("canvas");
    const original = document.createElement.bind(document);
    vi.spyOn(document, "createElement").mockImplementation(tag => tag === "canvas" ? scratch : original(tag));
    const getImageData = vi.fn().mockReturnValue(reduced);
    vi.spyOn(scratch, "getContext").mockReturnValue({ fillRect: vi.fn(), drawImage: vi.fn(), getImageData } as unknown as CanvasRenderingContext2D);
    const image = { width: 3328, height: 1664 } as ImageBitmap;
    const boxes = detectCrops(image);
    expect(getImageData).toHaveBeenCalledWith(0, 0, 832, 416);
    expect(boxes).toHaveLength(1);
    expect(boxes[0]!.x).toBeGreaterThanOrEqual(1920);
    expect(boxes[0]!.x + boxes[0]!.size).toBeLessThanOrEqual(2248);
    expect(scratch.width + scratch.height).toBe(0);
    getImageData.mockImplementationOnce(() => { throw new Error("canvas unavailable"); });
    expect(() => detectCrops(image)).toThrow();
    expect(scratch.width + scratch.height).toBe(0);
  });
});

function setup(screen = pair()) {
  const image = () => ({ width: screen.width, height: screen.height, close: vi.fn() });
  const bitmap = image();
  vi.stubGlobal("createImageBitmap", vi.fn().mockResolvedValueOnce(bitmap).mockImplementation(async () => image()));
  const drawImage = vi.fn();
  const read = vi.fn((_x, _y, width) => width === 224 ? frame(224, 224) : screen);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    fillRect: vi.fn(), strokeRect: vi.fn(), drawImage, getImageData: read,
  } as unknown as CanvasRenderingContext2D);
  const dialog = document.createElement("dialog");
  document.body.append(dialog);
  const submit = vi.fn();
  const dispose = mountCropControls(dialog, submit, vi.fn());
  const input = dialog.querySelector("input")!;
  const header = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
  Object.defineProperty(input, "files", { value: [{ type: "image/png", size: 128, slice: () => ({ arrayBuffer: async () => header.buffer }) }] });
  const load = () => input.dispatchEvent(new Event("change"));
  const canvas = dialog.querySelector("canvas")!;
  const send = dialog.querySelector<HTMLButtonElement>("canvas + button")!;
  const auto = dialog.querySelector<HTMLButtonElement>(".icon-crop-detect")!;
  const candidates = dialog.querySelector<HTMLElement>(".icon-crop-auto")!;
  const saved = dialog.querySelector<HTMLElement>(".icon-crop-saved")!;
  load();
  return { dialog, submit, auto, drawImage, read, candidates, saved, load, canvas, send, bitmap, dispose };
}

it("preserves manual slots, supports each proposal and its adjustments, and sends only the confirmed crop", async () => {
  const ui = setup();
  await vi.waitFor(() => expect(ui.canvas.hidden).toBe(false));
  expect(ui.read).not.toHaveBeenCalled();
  const keep = ui.saved.querySelector("button")!;
  keep.click();
  ui.auto.click();
  const choices = ui.candidates.querySelectorAll("button");
  expect(ui.auto.getAttribute("aria-expanded")).toBe("true");
  expect(choices).toHaveLength(2);
  expect(choices[0]!.getAttribute("aria-pressed")).toBe("true");
  choices[1]!.click();
  expect(choices[1]!.getAttribute("aria-pressed")).toBe("true");
  keep.click();
  expect(ui.saved.querySelectorAll("canvas")).toHaveLength(2);
  ui.canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));
  expect(choices[1]!.getAttribute("aria-pressed")).toBe("false");
  expect(ui.submit).not.toHaveBeenCalled();
  ui.send.click();
  expect(ui.submit).toHaveBeenCalledOnce();
  const box = findIconBoxes(pair())[1]!;
  expect(ui.drawImage).toHaveBeenLastCalledWith(ui.bitmap, box.x - Math.round(box.size / 20), box.y, box.size, box.size, 0, 0, 224, 224);
  const previews = [...ui.candidates.querySelectorAll("canvas")];
  ui.auto.click();
  expect(ui.auto.getAttribute("aria-expanded")).toBe("false");
  expect(previews.every(c => !c.isConnected && !c.width && !c.height)).toBe(true);
  expect(ui.saved.querySelectorAll("canvas")).toHaveLength(2);
  ui.auto.click();
  ui.load();
  await vi.waitFor(() => expect(ui.bitmap.close).toHaveBeenCalledOnce());
  expect(ui.candidates.querySelector("canvas")).toBeNull();
  expect(ui.saved.querySelector("canvas")).toBeNull();
  ui.auto.click();
  const last = ui.candidates.querySelector("canvas")!;
  ui.dispose();
  expect(last.width + last.height).toBe(0);
  expect(ui.submit).toHaveBeenCalledOnce();
});

it("leaves the user's selection intact and explains manual recovery for a blank or unreadable image", async () => {
  setLocale("en", false);
  const ui = setup(frame());
  await vi.waitFor(() => expect(ui.canvas.hidden).toBe(false));
  ui.canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "-" }));
  const size = ui.dialog.querySelector("output")!.value;
  ui.auto.click();
  expect(ui.dialog.textContent).toContain("Drag to select");
  expect(ui.candidates.hidden).toBe(true);
  ui.read.mockImplementationOnce(() => { throw new Error(); });
  ui.auto.click();
  expect(ui.dialog.querySelector("output")!.value).toBe(size);
  expect(ui.send.disabled).toBe(false);
  expect(ui.submit).not.toHaveBeenCalled();
  ui.dispose();
});

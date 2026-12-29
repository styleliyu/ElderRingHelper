import { button } from "../dom";
import { t } from "../i18n";
import "./large-screenshot.css";

export const LARGE_SCREENSHOT_MAX_BYTES = 24 * 1024 * 1024;
const HEADER_BYTES = 512 * 1024;
const MAX_EDGE = 8192;
const MAX_PIXELS = 24_000_000;
const PREVIEW_EDGE = 3072;
const formats = ["image/png", "image/jpeg", "image/webp"];
type Size = { width: number; height: number };

class ScreenshotError extends Error {}

export function largeScreenshotError(error: unknown): string {
  return error instanceof ScreenshotError ? error.message : t(
    "无法载入这张大图，请截取局部后再试。", "Could not load this image. Try a smaller crop.",
  );
}

export function largeScreenshotAction(file: File, accept: () => void): HTMLButtonElement | undefined {
  if (!formats.includes(file.type) || !Number.isSafeInteger(file.size)
    || file.size <= 0 || file.size > LARGE_SCREENSHOT_MAX_BYTES) return;
  const action = button(t("在本机缩图并载入", "Resize and load locally"), undefined,
    "button button--secondary large-screenshot");
  action.onclick = () => {
    if (!action.isConnected || action.disabled) return;
    action.disabled = true;
    accept();
  };
  return action;
}

function rejectAnimation(): never {
  throw new ScreenshotError(t("请选择静态截图，暂不支持多帧图片。", "Choose a still screenshot. Multiple frames are unsupported."));
}

function tag(data: DataView, at: number): string {
  return String.fromCharCode(data.getUint8(at), data.getUint8(at + 1), data.getUint8(at + 2), data.getUint8(at + 3));
}

function pngSize(data: DataView, bytes: number): Size {
  if (data.getUint32(0) !== 0x89504e47 || data.getUint32(4) !== 0x0d0a1a0a
    || data.getUint32(8) !== 13 || tag(data, 12) !== "IHDR") throw new Error();
  // APNG declares animation before the first image data chunk.
  for (let at = 33; at + 8 <= data.byteLength;) {
    const kind = tag(data, at + 4);
    at += data.getUint32(at) + 12;
    if (at > bytes || kind === "IHDR" || kind === "IEND") throw new Error();
    if (kind === "acTL" || kind === "fcTL" || kind === "fdAT") rejectAnimation();
    if (kind === "IDAT") return { width: data.getUint32(16), height: data.getUint32(20) };
  }
  throw new Error();
}

function jpegSize(data: DataView): Size {
  if (data.getUint16(0) !== 0xffd8) throw new Error();
  let frame: Size | undefined;
  for (let at = 2; at < data.byteLength;) {
    if (data.getUint8(at++) !== 0xff) throw new Error();
    while (data.getUint8(at) === 0xff) at++;
    const marker = data.getUint8(at++);
    const length = data.getUint16(at);
    if (length < 2 || at + length > data.byteLength) throw new Error();
    if (marker === 0xda && frame) return frame;
    if (marker === 0xe2 && length >= 6 && tag(data, at + 2) === "MPF\0") rejectAnimation();
    if (marker >= 0xc0 && marker <= 0xc2) {
      if (frame) rejectAnimation();
      if (length < 11 || length !== 8 + 3 * data.getUint8(at + 7)) throw new Error();
      frame = { width: data.getUint16(at + 5), height: data.getUint16(at + 3) };
    } else if (!(marker >= 0xe0 && marker <= 0xef) && ![0xc4, 0xdb, 0xdd, 0xfe].includes(marker)) {
      throw new Error();
    }
    at += length;
  }
  throw new Error();
}

function webpSize(data: DataView, bytes: number): Size {
  if (tag(data, 0) !== "RIFF" || data.getUint32(4, true) + 8 !== bytes || tag(data, 8) !== "WEBP") throw new Error();
  const read24 = (at: number) => data.getUint16(at, true) + (data.getUint8(at + 2) << 16);
  let canvas: Size | undefined;
  for (let at = 12; at + 8 <= data.byteLength;) {
    const kind = tag(data, at);
    const length = data.getUint32(at + 4, true);
    const start = at + 8;
    at = start + length + (length & 1);
    if (at > bytes) throw new Error();
    if (kind === "ANIM" || kind === "ANMF") rejectAnimation();
    if (kind === "VP8X") {
      if (start !== 20 || length !== 10) throw new Error();
      if (data.getUint8(start) & 2) rejectAnimation();
      canvas = { width: read24(start + 4) + 1, height: read24(start + 7) + 1 };
      continue;
    }
    let frame: Size;
    if (kind === "VP8L" && length >= 5 && data.getUint8(start) === 0x2f) {
      const bits = data.getUint32(start + 1, true);
      frame = { width: (bits & 0x3fff) + 1, height: ((bits >>> 14) & 0x3fff) + 1 };
    } else if (kind === "VP8 " && length >= 10 && !(data.getUint8(start) & 1) && read24(start + 3) === 0x2a019d) {
      frame = { width: data.getUint16(start + 6, true) & 0x3fff, height: data.getUint16(start + 8, true) & 0x3fff };
    } else if (canvas && (kind === "ICCP" || kind === "ALPH")) continue;
    else throw new Error();
    if (canvas && (frame.width !== canvas.width || frame.height !== canvas.height)) throw new Error();
    return frame;
  }
  throw new Error();
}

async function decode(file: File, current: () => boolean): Promise<ImageBitmap> {
  if (!current() || !formats.includes(file.type) || !Number.isSafeInteger(file.size) || file.size <= 0) throw new Error();
  if (file.size > LARGE_SCREENSHOT_MAX_BYTES) {
    throw new ScreenshotError(t("截图超过 24 MiB，请先截取局部。", "Over 24 MiB. Crop the screenshot first."));
  }
  const data = new DataView(await file.slice(0, HEADER_BYTES).arrayBuffer());
  if (!current()) throw new Error();
  const { width, height } = file.type === "image/png" ? pngSize(data, file.size)
    : file.type === "image/jpeg" ? jpegSize(data) : webpSize(data, file.size);
  const longest = Math.max(width, height);
  if (longest > MAX_EDGE || width * height > MAX_PIXELS) throw new ScreenshotError(t(
    "截图长边最多 8192 像素，总计最多 2400 万像素。请先截取局部。",
    "Crop to at most 8192 pixels per side and 24 megapixels in total.",
  ));
  const scale = Math.min(1, PREVIEW_EDGE / longest);
  const resizeWidth = Math.round(width * scale), resizeHeight = Math.round(height * scale);
  if (Math.min(resizeWidth, resizeHeight) < 16) throw new ScreenshotError(t(
    "缩图后短边不足 16 像素，请重新截图。", "The shorter side would be under 16 pixels. Take a new screenshot.",
  ));
  const image = await createImageBitmap(file, { resizeWidth, resizeHeight, resizeQuality: "high" });
  if (!current() || image.width !== resizeWidth || image.height !== resizeHeight) {
    image.close();
    throw new Error();
  }
  return image;
}

// Bitmap decoding cannot be aborted. Skip superseded files before allocating another preview.
let decoding = Promise.resolve();
export function decodeLargeScreenshot(file: File, current: () => boolean): Promise<ImageBitmap> {
  const next = decoding.then(() => decode(file, current));
  decoding = next.then(() => {}, () => {});
  return next;
}

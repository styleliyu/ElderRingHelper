import { resolveRoute } from "../router";
import "./entry-icon-fit.css";

const PROBE_SIDE = 96;
const CACHE_LIMIT = 384;
const fits = new Map<string, string | null>();
let probe: CanvasRenderingContext2D | null | undefined;

export function iconContourFit(rgba: Uint8ClampedArray, side: number) {
  if (!Number.isInteger(side) || side <= 0 || rgba.length !== 4 * side * side) return null;
  let left = side, top = side, right = 0, bottom = 0, solid = 0;
  for (let y = 0, i = 3; y < side; y++) {
    for (let x = 0; x < side; x++, i += 4) {
      const alpha = rgba[i]!;
      if (!alpha) continue;
      // Even a faint shadow counts toward the bounds, but noise alone is not a subject.
      if (alpha >= 32) solid++;
      left = Math.min(left, x);
      top = Math.min(top, y);
      right = Math.max(right, x + 1);
      bottom = Math.max(bottom, y + 1);
    }
  }
  const span = Math.max(right - left, bottom - top) / side;
  if (solid < side || span < 0.18 || span > 0.60 || Math.min(left, top, side - right, side - bottom) < 2) return null;
  // Close half the gap toward a full square, leaving over 10% on each side.
  const scale = Math.min(1.85, 0.5 + 0.49 / span);
  return {
    scale,
    x: (side - left - right) * 50 * scale / side,
    y: (side - top - bottom) * 50 * scale / side,
  };
}

function measure(img: HTMLImageElement): string | null {
  try {
    if (probe === undefined) {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = PROBE_SIDE;
      probe = canvas.getContext("2d", { willReadFrequently: true });
    }
    if (!probe) return null;
    probe.clearRect(0, 0, PROBE_SIDE, PROBE_SIDE);
    probe.drawImage(img, 0, 0, PROBE_SIDE, PROBE_SIDE);
    const fit = iconContourFit(probe.getImageData(0, 0, PROBE_SIDE, PROBE_SIDE).data, PROBE_SIDE);
    return fit ? `translate(${fit.x.toFixed(3)}%, ${fit.y.toFixed(3)}%) scale(${fit.scale.toFixed(4)})` : null;
  } catch {
    // Discard an unreadable canvas. The original thumbnail remains usable.
    probe = undefined;
    return null;
  }
}

export function fitCatalogIcon(img: HTMLImageElement, dataset: string, detailUrl: string): void {
  const src = img.getAttribute("src") ?? "";
  const asset = /^\/datasets\/((?:onimusha|reforged|graceborne|clever)-guide)\/media\/entry-images\/ei-[0-9a-f]{16}\/thumb\/\d{5}\.webp$/.exec(src);
  if (!asset || asset[1] !== dataset || src.replace("/thumb/", "/detail/") !== detailUrl
    || img.src !== location.origin + src || (img.currentSrc && img.currentSrc !== img.src)
    || img.naturalWidth !== img.naturalHeight || img.naturalWidth < 192 || img.naturalWidth > 320 || !img.isConnected) return;

  const frame = img.parentElement;
  if (!frame?.matches(".catalog-results > li > .entry-thumbnail")) return;
  const link = frame.parentElement?.querySelector<HTMLAnchorElement>("a.result-link");
  if (!link || (link.dataset.datasetId && link.dataset.datasetId !== dataset)) return;
  const { route } = resolveRoute(link.hash);
  if (route.kind !== "entry") return;
  const owner = /^er:(?:talisman|weapon|shield|armor|spirit_ash|consumable):([a-z]+-guide)-[a-z0-9]+(?:-[a-z0-9]+)*$/.exec(route.entityId);
  if (!owner || owner[1] !== dataset) return;

  // The versioned path keys both positive and negative results. Keep no bitmap references.
  let value = fits.get(src);
  if (value === undefined) value = measure(img);
  else fits.delete(src);
  fits.set(src, value);
  if (fits.size > CACHE_LIMIT) fits.delete(fits.keys().next().value!);
  if (value) {
    frame.style.setProperty("--entry-icon-fit", value);
    frame.classList.add("entry-thumbnail--fitted");
  }
}

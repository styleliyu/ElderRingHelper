import { gridBoxes, MAX_CROP_CANDIDATES, suggestGrid, type GridBox as Box } from "./crop-grid";

export { MAX_CROP_CANDIDATES };

export function findIconBoxes({ data, width: w, height: h }: Pick<ImageData, "data" | "width" | "height">): Box[] {
  const cells: Box[] = [];
  const light = new Uint8Array(w * h);
  const across = new Uint16Array(w * h);
  const down = new Uint16Array(w * h);
  let sum = 0;
  for (let i = 0; i < light.length; i++) {
    const p = i * 4;
    const v = light[i] = (data[p]! + 2 * data[p + 1]! + data[p + 2]!) >> 2;
    sum += v;
    const dx = i % w ? Math.abs(v - light[i - 1]!) : 0;
    const dy = i >= w ? Math.abs(v - light[i - w]!) : 0;
    // Prefix counts of straight edges, so a proposed square costs four range checks.
    across[i] = (i % w ? across[i - 1]! : 0) + Number(dy >= 6 && dx < 6);
    down[i] = (down[i - w] ?? 0) + Number(dx >= 6 && dy < 6);
  }

  function propose(x: number, y: number, size: number) {
    if (size < 16 || cells.some(b => Math.max(Math.abs(b.x + b.size / 2 - x - size / 2),
      Math.abs(b.y + b.size / 2 - y - size / 2)) < (size + b.size) * .41)) return;
    // A faint or missing corner must not merge adjacent slots into the same crop.
    for (let i = Math.floor(size / 4); i < size * .75; i++) {
      const row = (y + i) * w + x, col = y * w + x + i;
      if (across[row + size - 1]! - across[row]! > size * .72
        || down[col + (size - 1) * w]! - down[col]! > size * .72) return;
    }
    let lo = 255, hi = 0, total = 0, squares = 0;
    for (let row = 4; row < 28; row++) {
      for (let col = 4; col < 28; col++) {
        const n = light[Math.floor(y + row * size / 32) * w + Math.floor(x + col * size / 32)]!;
        lo = Math.min(lo, n);
        hi = Math.max(hi, n);
        total += n;
        squares += n * n;
      }
    }
    if (hi - lo >= 36 && squares / 576 - (total / 576) ** 2 >= 55) cells.push({ x, y, size });
  }

  function fillGaps() {
    if (cells.length < 3) return cells;
    const grid = suggestGrid(cells, w, h);
    if (!grid || grid.matched !== cells.length || grid.rows * grid.columns === cells.length) return cells;
    // A missing border can hide an icon. The same content and divider checks still reject blank or merged slots.
    for (const box of gridBoxes(grid.area, grid.rows, grid.columns, grid.inset)) {
      propose(box.x, box.y, box.size);
      if (cells.length === MAX_CROP_CANDIDATES) break;
    }
    const row = (box: Box) => Math.floor((box.y + box.size / 2 - grid.area.y) * grid.rows / grid.area.height);
    return cells.sort((a, b) => row(a) - row(b) || a.x - b.x);
  }

  let attempts = 0;
  for (let y = 1; y < h - 18; y++) {
    for (let x = 1; x < w - 18; x++) {
      const a = y * w + x;
      if (across[a + 16]! - across[a]! < 14 || down[a + 16 * w]! - down[a]! < 14) continue;
      if (++attempts > 2048) return [];
      for (let d = 18; d < Math.min(w - x, h - y); d++) {
        const right = a + d, bottom = a + w * d;
        const min = d * .73;
        if (across[right]! - across[a]! < min || down[bottom]! - down[a]! < min) break;
        if (across[bottom + d]! - across[bottom]! < min || down[bottom + d]! - down[right]! < min) continue;
        propose(x + 1, y + 1, d - 2);
        if (cells.length === MAX_CROP_CANDIDATES) return cells;
        break;
      }
    }
  }
  if (cells.length) return fillGaps();

  // Borderless icons need quiet gutters around their silhouettes.
  const threshold = sum / light.length + 22;
  function bands(length: number, occupied: (i: number) => boolean) {
    const spans: [number, number][] = [];
    let start = -1, end = 0;
    for (let i = 0; i < length; i++) {
      if (!occupied(i)) continue;
      if (start < 0 || i - end > 3) {
        if (end - start >= 14) spans.push([start, end]);
        start = i;
      }
      end = i + 1;
    }
    if (end - start >= 14) spans.push([start, end]);
    return spans;
  }
  const rows = bands(h, y => {
    for (let x = 0; x < w; x++) if (light[y * w + x]! > threshold) return true;
    return false;
  });
  for (const [top, bottom] of rows) {
    const columns = bands(w, x => {
      for (let y = top; y < bottom; y++) if (light[y * w + x]! > threshold) return true;
      return false;
    });
    for (const [left, right] of columns) {
      const width = right - left, height = bottom - top;
      const size = Math.max(width, height);
      if (Math.min(width, height) < size * .62 || Math.min(left, w - right, top, h - bottom) < 2
        || (columns.length === 1 && rows.length === 1 && size < Math.min(w, h) * .32)) continue;
      const side = Math.min(w, h, Math.round(size * 1.08));
      const x = Math.max(0, Math.min(w - side, Math.round((left + right - side) / 2)));
      const y = Math.max(0, Math.min(h - side, Math.round((top + bottom - side) / 2)));
      if (columns.some(([a, b]) => a !== left && a < x + side && b > x)
        || rows.some(([a, b]) => a !== top && a < y + side && b > y)) continue;
      propose(x, y, side);
      if (cells.length === MAX_CROP_CANDIDATES) return cells;
    }
  }
  return fillGaps();
}

export function detectCrops(source: ImageBitmap): Box[] {
  const scale = Math.min(1, 832 / Math.max(source.width, source.height));
  const canvas = document.createElement("canvas");
  const width = canvas.width = Math.round(source.width * scale);
  const height = canvas.height = Math.round(source.height * scale);
  try {
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#222";
    ctx.fillRect(0, 0, width, height);
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(source, 0, 0, width, height);
    return findIconBoxes(ctx.getImageData(0, 0, width, height)).map(box => {
      const size = Math.min(source.width, source.height, Math.round(box.size / scale));
      return { x: Math.min(source.width - size, Math.round(box.x / scale)),
        y: Math.min(source.height - size, Math.round(box.y / scale)), size };
    });
  } finally {
    canvas.width = canvas.height = 0;
  }
}

export const MAX_CROP_CANDIDATES = 25;
export const MAX_GRID_INSET = 20;

export type GridArea = { x: number; y: number; width: number; height: number };
export type GridBox = { x: number; y: number; size: number };
export type GridPlan = { area: GridArea; rows: number; columns: number; inset: number };

export function gridBoxes(area: GridArea, rows: number, columns: number, inset = 0): GridBox[] {
  const { x, y, width, height } = area;
  if (![x, y, width, height, rows, columns, inset].every(Number.isSafeInteger) || x < 0 || y < 0
    || rows < 1 || columns < 1 || rows * columns < 2 || rows * columns > MAX_CROP_CANDIDATES
    || inset < 0 || inset > MAX_GRID_INSET) return [];
  const shortest = Math.floor(Math.min(width / columns, height / rows));
  const margin = Math.round(shortest * inset / 100);
  if (shortest - 2 * margin < 16) return [];
  const boxes: GridBox[] = [];
  // Shared integer edges distribute trailing pixels without borrowing from adjacent cells.
  const left = (col: number) => x + Math.floor(width * col / columns);
  const top = (row: number) => y + Math.floor(height * row / rows);
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < columns; col++) {
      const w = left(col + 1) - left(col), h = top(row + 1) - top(row);
      const size = Math.min(w, h) - 2 * margin;
      boxes.push({ x: left(col) + Math.floor((w - size) / 2), y: top(row) + Math.floor((h - size) / 2), size });
    }
  }
  return boxes;
}

function median(values: number[]) {
  values.sort((a, b) => a - b);
  return (values[Math.floor(values.length / 2)]! + values[Math.floor((values.length - 1) / 2)]!) / 2;
}

// Only span observed centres. Empty positions between them are possible cells, never evidence of an item.
function fitAxis(centres: number[], pitch: number, limit: number) {
  const first = Math.min(...centres), last = Math.max(...centres);
  const count = 1 + Math.round((last - first) / pitch);
  const step = count > 1 ? (last - first) / (count - 1) : pitch;
  // Clipping only one end would move every centre when the outer gutter runs off the screenshot.
  const length = Math.round(Math.min(count * step, first + last, 2 * limit - first - last));
  const start = Math.max(0, Math.min(limit - length, Math.round((first + last - length) / 2)));
  if (centres.some(value => {
    const index = Math.round((value - first) / pitch);
    return Math.abs(value - start - (index + .5) * length / count) > step * .16;
  })) return;
  return { count, start, length };
}

export function suggestGrid(boxes: readonly GridBox[], width: number, height: number) {
  if (boxes.length < 2 || boxes.length > MAX_CROP_CANDIDATES) return;
  const size = median(boxes.map(box => box.size));
  const points = boxes.filter(box => Math.abs(box.size - size) <= size * .22)
    .map(box => ({ x: box.x + box.size / 2, y: box.y + box.size / 2 }));
  const tolerance = size * .16;
  const horizontal: number[] = [], vertical: number[] = [];
  for (const a of points) {
    for (const b of points) {
      const dx = b.x - a.x, dy = b.y - a.y;
      if (Math.abs(dy) <= tolerance && dx >= size * .9 && dx <= size * 1.7) horizontal.push(dx);
      if (Math.abs(dx) <= tolerance && dy >= size * .9 && dy <= size * 1.7) vertical.push(dy);
    }
  }
  if (!horizontal.length && !vertical.length) return;
  const dx = median(horizontal.length ? horizontal : vertical);
  const dy = median(vertical.length ? vertical : horizontal);
  const aligned = (delta: number, step: number) => Math.abs(delta - Math.round(delta / step) * step) <= tolerance;
  let best: (GridPlan & { matched: number }) | undefined;
  for (const anchor of points) {
    const group = points.filter(p => aligned(p.x - anchor.x, dx) && aligned(p.y - anchor.y, dy));
    if (group.length <= (best?.matched ?? 0) || group.length < boxes.length * .6) continue;
    const x = fitAxis(group.map(p => p.x), dx, width);
    const y = fitAxis(group.map(p => p.y), dy, height);
    if (!x || !y) continue;
    const columns = x.count, rows = y.count;
    if (group.length > rows * columns || group.length < rows * columns * .6) continue;
    const area = { x: x.start, y: y.start, width: x.length, height: y.length };
    const side = Math.floor(Math.min(x.length / columns, y.length / rows));
    const inset = Math.max(0, Math.min(MAX_GRID_INSET, Math.floor(50 * (side - size) / side)));
    if (gridBoxes(area, rows, columns, inset).length) best = { area, rows, columns, inset, matched: group.length };
  }
  return best;
}

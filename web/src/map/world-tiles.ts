export type WorldLayer = "M00" | "M01" | "M10";

export interface TileSheet {
  id: WorldLayer;
  width: number;
  height: number;
  origin_x: number;
  origin_y: number;
  scale: number;
  max_level: number;
}

export interface Basemap {
  dataset_id: "eldenring";
  build_id: string;
  revision: string;
  tile_size: 512;
  layers: TileSheet[];
}

const SIZE = 512;
const MAX_REQUESTS = 6;
const dimension = (n: number) => Number.isInteger(n) && n > 0 && n <= 32768;

export function validBasemap(data: unknown, build: string): data is Basemap {
  return isMapSheetSet(data) && data.build_id === build;
}

export function isMapSheetSet(data: unknown): data is Basemap {
  const map = data as Partial<Basemap> | null;
  if (map?.dataset_id !== "eldenring" || typeof map.build_id !== "string" || !map.build_id.trim() || map.tile_size !== SIZE
    || typeof map.revision !== "string" || !/^[a-f0-9]{64}$/.test(map.revision)
    || !Array.isArray(map.layers) || map.layers.length !== 3) return false;
  const layers = new Set<WorldLayer>(["M00", "M01", "M10"]);
  for (const sheet of map.layers) {
    if (!sheet || !layers.delete(sheet.id) || !dimension(sheet.width) || !dimension(sheet.height)
      || sheet.width * sheet.height > 2 ** 29 || !Number.isFinite(sheet.origin_x) || !Number.isFinite(sheet.origin_y)
      || !Number.isFinite(sheet.scale) || sheet.scale <= 0
      || sheet.max_level !== Math.max(0, Math.ceil(Math.log2(Math.max(sheet.width, sheet.height) / SIZE)))) return false;
  }
  return true;
}

interface View { x: number; y: number; scale: number; width: number; height: number }
interface Cell { key: string; level: number; x: number; y: number; span: number }
interface Tile extends Cell { image: HTMLImageElement; ready: boolean; timeout?: number }

const levelSize = (pixels: number, span: number) => Math.ceil(pixels * SIZE / span);
const spacing = (pixels: number, span: number) => pixels * SIZE / levelSize(pixels, span);

function geometry(sheet: TileSheet, view: View, overviewOnly: boolean) {
  const { width, height } = view;
  const scale = view.scale / sheet.scale;
  const left = width / 2 - (view.x - sheet.origin_x) * view.scale;
  const top = height / 2 - (view.y - sheet.origin_y) * view.scale;
  if (![width, height, scale, left, top].every(Number.isFinite) || width <= 0 || height <= 0 || scale <= 0) return;
  const density = Math.max(1, window.devicePixelRatio || 1);
  const desired = sheet.max_level + Math.ceil(Math.log2(scale * density));
  let level = overviewOnly ? 0 : Math.min(sheet.max_level, Math.max(0, desired));
  for (;;) {
    const span = SIZE * 2 ** (sheet.max_level - level);
    const dx = spacing(sheet.width, span) * scale;
    const dy = spacing(sheet.height, span) * scale;
    const x0 = Math.max(0, Math.floor(-left / dx));
    const y0 = Math.max(0, Math.floor(-top / dy));
    const x1 = Math.min(Math.ceil(sheet.width / span), Math.ceil((width - left) / dx));
    const y1 = Math.min(Math.ceil(sheet.height / span), Math.ceil((height - top) / dy));
    if (x1 <= x0 || y1 <= y0 || left + sheet.width * scale <= 0 || top + sheet.height * scale <= 0) return;
    if (!level || (x1 - x0) * (y1 - y0) <= 256) {
      return { sheet, overviewOnly, scale, left, top, width, height, level, span, dx, dy, x0, y0, x1, y1,
        key: [sheet.id, level, x0, y0, x1, y1].join("/") };
    }
    level--;
  }
}

type Frame = NonNullable<ReturnType<typeof geometry>>;

function position(tile: Tile, frame: Frame) {
  const { scale, left, top, sheet } = frame;
  const { x, y, span, image } = tile;
  const dx = spacing(sheet.width, span);
  const dy = spacing(sheet.height, span);
  // Round shared edges, never individual widths. The final tile ends at the actual image edge.
  const l = Math.round(left + x * dx * scale);
  const t = Math.round(top + y * dy * scale);
  const r = Math.round(left + Math.min((x + 1) * dx, sheet.width) * scale);
  const b = Math.round(top + Math.min((y + 1) * dy, sheet.height) * scale);
  const style = image.style;
  style.left = l + "px";
  style.top = t + "px";
  style.width = r - l + "px";
  style.height = b - t + "px";
  style.zIndex = tile.level === frame.level ? "2" : tile.level ? "1" : "0";
  return r > 0 && b > 0 && l < frame.width && t < frame.height;
}

export function tileRenderer(host: HTMLElement, map: Basemap, failed: () => void, loaded?: () => void) {
  const tiles = new Map<string, Tile>();
  let frame: Frame | undefined;
  let queue: Cell[] = [];
  let pending = 0;
  let timer: number | undefined;
  let motion: Promise<unknown> | undefined;
  let reported = false;
  let disposed = false;

  function remove(tile: Tile) {
    tiles.delete(tile.key);
    const image = tile.image;
    window.clearTimeout(tile.timeout);
    image.onload = image.onerror = null;
    if (!tile.ready) pending--;
    image.removeAttribute("src");
    image.remove();
  }

  function clear() {
    window.clearTimeout(timer);
    timer = undefined;
    frame = undefined;
    motion = undefined;
    queue = [];
    for (const tile of tiles.values()) remove(tile);
    reported = false;
  }

  function pump() {
    if (!frame || timer !== undefined || disposed) return;
    while (pending < MAX_REQUESTS && queue.length) {
      const cell = queue.shift()!;
      const image = document.createElement("img");
      const tile: Tile = { ...cell, image, ready: false };
      tiles.set(cell.key, tile);
      pending++;
      image.alt = "";
      image.draggable = false;
      image.decoding = "async";
      if (!cell.level) image.fetchPriority = "high";
      image.style.cssText = "position:absolute;pointer-events:none;max-width:none;max-height:none;visibility:hidden";
      position(tile, frame);
      const finish = (ok: boolean) => {
        if (tiles.get(cell.key) !== tile || tile.ready) return;
        if (ok) {
          window.clearTimeout(tile.timeout);
          pending--;
          tile.ready = true;
          image.onload = image.onerror = null;
          image.style.visibility = "visible";
        } else {
          remove(tile);
          if (!reported && timer === undefined) {
            reported = true;
            failed();
          }
        }
        pump();
      };
      const { sheet } = frame;
      image.onload = () => {
        if (image.naturalWidth !== Math.min(SIZE, levelSize(sheet.width, cell.span) - cell.x * SIZE)
            || image.naturalHeight !== Math.min(SIZE, levelSize(sheet.height, cell.span) - cell.y * SIZE)) {
          return finish(false);
        }
        // A loaded image may still be transparent when the coarse layer is removed.
        if (image.decode) void image.decode().then(() => finish(true), () => finish(false));
        else finish(true);
      };
      image.onerror = () => finish(false);
      tile.timeout = window.setTimeout(() => finish(false), 20000);
      host.append(image);
      image.src = "/v1/map/basemap/" + map.revision + "/" + frame.sheet.id + "/" + cell.key + ".webp";
    }
    if (!pending && !reported && !motion) {
      for (const tile of tiles.values()) if (tile.level && tile.level !== frame.level) remove(tile);
      // Keep the overview decoded for the next move, without doubling translucent map pixels.
      const thumbnail = tiles.get("0/0/0");
      if (thumbnail) thumbnail.image.hidden = !!frame.level;
      loaded?.();
    }
  }

  function refresh() {
    timer = undefined;
    if (!frame || disposed) return;
    const { level, x0, y0, x1, y1, span, left, top, width, height, dx, dy, sheet } = frame;
    reported = false;
    const cells: Cell[] = [];
    for (let y = y0; y < y1; y++) {
      for (let x = x0; x < x1; x++) cells.push({ x, y, level, span, key: level + "/" + x + "/" + y });
    }
    const cx = (width / 2 - left) / dx - .5;
    const cy = (height / 2 - top) / dy - .5;
    const distance = (cell: Cell) => (cell.x - cx) ** 2 + (cell.y - cy) ** 2;
    cells.sort((a, b) => distance(a) - distance(b));
    if (level) cells.unshift({ x: 0, y: 0, level: 0, span: SIZE * 2 ** sheet.max_level, key: "0/0/0" });
    const visible = new Set(cells.map(cell => cell.key));
    for (const tile of tiles.values()) {
      if (!visible.has(tile.key) && (!tile.ready || (!motion && (tile.level === level || !position(tile, frame))))) remove(tile);
    }
    queue = cells.filter(cell => !tiles.has(cell.key));
    pump();
  }

  return {
    // The viewport still shows the edges of the old frame as the new one moves into place.
    hold(until: Promise<unknown>) {
      motion = until;
      const release = () => {
        if (motion !== until) return;
        motion = undefined;
        if (timer === undefined && !reported) refresh();
      };
      void until.then(release, release);
    },
    draw(layer: WorldLayer, view: View, overviewOnly = false) {
      if (disposed) return;
      const sheet = map.layers.find(item => item.id === layer);
      const next = sheet && geometry(sheet, view, overviewOnly);
      if (!next || frame?.sheet !== sheet) clear();
      if (!next) return;
      const previous = frame;
      frame = next;
      for (const tile of tiles.values()) position(tile, next);
      if (!previous || (previous.overviewOnly && !overviewOnly && timer === undefined)) refresh();
      else if ((next.key !== previous.key || reported) && timer === undefined) {
        // Move existing pixels immediately; coalesce rapid pans into one request set.
        const thumbnail = tiles.get("0/0/0");
        if (thumbnail) thumbnail.image.hidden = false;
        queue = [];
        timer = window.setTimeout(refresh, 50);
      }
    },
    dispose() {
      disposed = true;
      clear();
    },
  };
}

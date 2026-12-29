import { button, element as node } from "../dom";
import { isEn, t } from "../i18n";
import { worldLayout } from "./world-layout";
import { tileRenderer, type Basemap, type TileSheet, type WorldLayer } from "./world-tiles";
import { cluster, key, markerLink, title, typeName, type Landmark, type Spot } from "./world-points";
import "./world-atlas.css";

const layers = ["lands_between", "underground", "realm_of_shadow"] as const;
type Layer = typeof layers[number];
interface Region { id: string; name: string; total: number }
interface Anchor { id: string; x: number; y: number; label?: string; label_en?: string }
const id: Record<Layer, WorldLayer> = { lands_between: "M00", underground: "M01", realm_of_shadow: "M10" };
const layerOf = (row: Landmark) => layers.find(layer => id[layer] === row.layer)!;
interface Area { region: Region; anchor: Anchor; layer: Layer }
interface Label { x: number; y: number; areas: Area[]; width: number }
type View = Parameters<typeof cluster>[1];

export interface WorldAtlasState {
  layer: Layer;
  zoom: number;
  x: number;
  y: number;
  selected?: string;
  directory?: boolean;
  point?: string;
  otherPoints?: string[];
  listView?: View;
  mode?: "all" | "place" | "item_reference" | "grace" | "saved" | "pending" | "off";
  revision?: string;
}

export interface WorldAtlasOptions {
  regions: readonly Region[];
  full?: boolean;
  basemap?: Basemap;
  loading?: boolean;
  points?: readonly Landmark[];
  hints?: ReadonlyMap<Landmark, string>;
  pinFilters?: URLSearchParams;
  preview?: (panel: HTMLElement, point: Landmark, signal: AbortSignal) => void;
  itemName?: string;
  query?: string;
  filtered?: boolean;
  bookmarks?: { toggle: (point: Landmark) => HTMLElement; ids: (pending: boolean) => Set<string>; view?: "saved" | "pending" };
  bind?: (focus: (point: Landmark) => void, highlight: (point?: Landmark) => void, pins: () => readonly Landmark[]) => void;
  onHighlight?: (pointKey?: string) => void;
  onView?: (rows: Landmark[], detailed: boolean, mode: string, focus?: boolean, expanded?: boolean) => void;
  selected?: string | null;
  selectedRegions?: readonly string[];
  initial?: WorldAtlasState;
  select: (id: string) => void;
  searchVisible?: (ids: string[]) => void;
  save?: (state: WorldAtlasState, zooming?: boolean) => void;
  signal?: AbortSignal;
}

const MAX_ZOOM = 64;
const clamp = (n: number, low: number, high: number) => Math.min(high, Math.max(low, n));
const name = (row: Region) => isEn() ? row.id : row.name;
const count = (n: number) => t(n + " 个地区", n + (n === 1 ? " region" : " regions"));
const pinCount = (n: number) => t(n + " 个标记", n + (n === 1 ? " pin" : " pins"));
const layerName = (layer: Layer) => layer === "lands_between" ? t("交界地地表", "Lands Between")
  : layer === "underground" ? t("地下", "Underground") : t("幽影之地", "Realm of Shadow");
const priority = (a: Region, b: Region) => b.total - a.total || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

function control(text: string, cls: string, action: () => void) {
  return button(text, action, cls);
}


function catalogue(regions: readonly Region[]) {
  const rows = new Map<string, Region>();
  for (const row of regions) {
    if (Number.isSafeInteger(row.total) && row.total > 0 && !rows.has(row.id)) rows.set(row.id, row);
  }
  const all = [...rows.values()].sort(priority);
  const mapped = new Map<string, Area>();
  const byLayer = new Map<Layer, Area[]>();
  for (const layer of layers) {
    const areas: Area[] = [];
    for (const anchor of worldLayout[layer].anchors) {
      const region = rows.get(anchor.id);
      if (region) {
        const area = { anchor, region, layer };
        areas.push(area);
        mapped.set(region.id, area);
      }
    }
    byLayer.set(layer, areas.sort((a, b) => priority(a.region, b.region)));
  }
  return { byLayer, mapped, all, other: all.filter(row => !mapped.has(row.id)) };
}

function fit(layer: Layer, sheet: TileSheet) {
  return { layer, zoom: 1, x: sheet.origin_x + sheet.width / sheet.scale / 2, y: sheet.origin_y + sheet.height / sheet.scale / 2 };
}

function reusable(view: WorldAtlasState | undefined, revision: string, selected?: string): view is WorldAtlasState {
  return !!view && layers.includes(view.layer) && Number.isFinite(view.zoom)
    && view.zoom >= 1 && view.zoom <= MAX_ZOOM && Number.isFinite(view.x) && Number.isFinite(view.y)
    && (!view.revision || view.revision === revision) && (!selected || view.selected === selected);
}

/** Reserve a touch-sized rectangle first. Only expand labels into unoccupied screen space. */
function placeLabels(
  areas: readonly Area[], state: WorldAtlasState, width: number, height: number, scale: number,
): Label[] {
  const slot = isEn() ? 84 : 60;
  const gap = 4;
  const line = 44;
  const labels: Label[] = [];
  let chosen: Label | undefined;
  const order = [...areas].sort((a, b) =>
    Number(b.region.id === state.selected) - Number(a.region.id === state.selected));
  for (const area of order) {
    const px = width / 2 + (area.anchor.x - state.x) * scale;
    const py = height / 2 + (area.anchor.y - state.y) * scale;
    const active = area.region.id === state.selected;
    const size = active ? Math.min(width - 2 * gap,
      Math.max(slot, name(area.region).length * (isEn() ? 7 : 13) + 12)) : slot;
    let x = clamp(px, size / 2 + gap, width - size / 2 - gap);
    let y = clamp(py, line / 2 + gap, height - line / 2 - gap);
    if (active) {
      chosen = { x, y, areas: [area], width: size };
      labels.push(chosen);
      continue;
    }
    // Keep the selected count independent even when a sidebar narrows the map.
    if (chosen && Math.abs(y - chosen.y) < line + gap) {
      const offset = (chosen.width + slot) / 2 + gap;
      if (Math.abs(x - chosen.x) < offset) {
        const spots = [
          { x, y: chosen.y - line - gap }, { x, y: chosen.y + line + gap },
          { x: chosen.x - offset, y }, { x: chosen.x + offset, y },
        ].filter(p => p.x >= slot / 2 + gap && p.x <= width - slot / 2 - gap
          && p.y >= line / 2 + gap && p.y <= height - line / 2 - gap);
        spots.sort((a, b) => Math.hypot(a.x - px, a.y - py) - Math.hypot(b.x - px, b.y - py));
        if (spots.length) ({ x, y } = spots[0]!);
      }
    }
    const group = labels.find(l => l !== chosen && Math.abs(l.x - x) < slot + gap && Math.abs(l.y - y) < line + gap);
    if (group) group.areas.push(area);
    else labels.push({ x, y, areas: [area], width: slot });
  }
  for (const label of labels) {
    if (label === chosen) continue;
    let room = Math.min(label.x - gap, width - label.x - gap) * 2;
    for (const other of labels) {
      if (label !== other && Math.abs(label.y - other.y) < line + gap) {
        const distance = Math.abs(label.x - other.x) - gap;
        room = Math.min(room, other === chosen ? 2 * distance - other.width : distance);
      }
    }
    label.width = Math.floor(Math.min(room, label.areas.length > 1 ? 96 : 200));
  }
  return labels.sort((a, b) => a.y - b.y || a.x - b.x);
}

function caption(label: Label) {
  const { region, anchor } = label.areas[0]!;
  const full = name(region);
  const short = isEn() ? anchor.label_en : anchor.label;
  return short && full.length * (isEn() ? 7 : 13) + 8 >= label.width ? short : full;
}

function atlasData(options: WorldAtlasOptions) {
  const { all, mapped, byLayer, other } = catalogue(options.regions);
  const { basemap } = options;
  const points = options.points ?? [];
  const sheetFor = (layer: Layer) => basemap!.layers.find(s => s.id === id[layer])!;
  const exact = options.query?.trim().toLowerCase();
  const match = exact ? points.filter(p => [p.name, p.name_en].some(v => v?.toLowerCase() === exact)) : [];
  const direct = exact ? points.filter(p => p.kind !== "grace") : [];
  const hits = match.length ? match : direct.length ? direct : points;
  const group = new Set(all.filter(row => options.selectedRegions?.includes(row.id)).map(row => row.id));
  const groupLayer = layers.find(layer => byLayer.get(layer)!.some(area => group.has(area.region.id)));
  const selected = all.find(row => row.id === options.selected)?.id;
  const target = selected ? mapped.get(selected) : undefined;
  const lead = (options.filtered || exact) && hits[0];
  const approximate = !lead && options.filtered && all.length === 1 ? mapped.get(all[0]!.id) : undefined;
  const view = options.bookmarks?.view;
  const ids = view && options.bookmarks!.ids(view === "pending");
  const pin = ids && points.find(p => ids.has(p.entity_id) && (view === "saved" || p.kind === "item_reference"));
  const first = pin ? layerOf(pin) : lead ? layerOf(lead) : target?.layer ?? groupLayer ?? layers.find(l => byLayer.get(l)!.length) ?? layers[0];
  const initial = options.initial;
  const restored = basemap && reusable(initial, basemap.revision, selected) ? initial : null;
  const state: WorldAtlasState = restored ? { ...restored } : basemap ? fit(first, sheetFor(first))
    : { layer: first, x: 0, y: 0, zoom: 1 };
  state.selected = selected;
  if (view) state.mode = view;
  state.revision = basemap?.revision;
  const unmapped = selected ? !target : group.size > 0 && !groupLayer;
  state.directory = !basemap || !!unmapped || (!mapped.size && !!all.length) || !!restored?.directory;
  const area = target ?? approximate;
  if (!restored && area && !lead) {
    state.x = area.anchor.x;
    state.y = area.anchor.y;
    state.zoom = approximate ? 2.5 : 4;
  }
  return { all, mapped, byLayer, other, points, sheetFor, group, hits, match, exact, state, autoFit: !restored && !!lead };
}

let nextId = 0;

type AtlasController = (() => void) & { complete?: (data: WorldAtlasOptions) => boolean; refreshSaved?: () => void };

export function mountWorldAtlas(root: HTMLElement, options: WorldAtlasOptions): AtlasController {
  const { signal, basemap } = options;
  root.replaceChildren();
  if (signal?.aborted) return () => {};
  let { all, mapped, byLayer, other, points, sheetFor, group, hits, match, exact, state, autoFit } = atlasData(options);
  if (!all.length && !basemap) return () => {};
  const indexed = new Map<Layer, readonly Landmark[]>();
  const chosen = (value: string) => state.selected ? state.selected === value : group.has(value);

  const box = node("section", "world-atlas");
  box.tabIndex = -1;
  if (options.loading) box.setAttribute("aria-busy", "true");
  box.setAttribute("aria-label", t("世界地图", "World map"));
  const heading = node("header", "world-heading");
  const headingTitle = node("h3", "", t("世界地图", "World map"));
  const directory = node("div", "world-directory");
  const uid = ++nextId;
  directory.id = "world-directory-" + uid;
  const toggle = control("", "world-toggle", () => {
    state.directory = !state.directory;
    draw(true);
  });
  toggle.setAttribute("aria-controls", directory.id);
  heading.append(headingTitle, toggle);

  const body = node("div", "world-body");
  const map = node("div", "world-map");
  const tabs = node("div", "world-layers");
  tabs.setAttribute("role", "group");
  tabs.setAttribute("aria-label", t("地图层", "Map layer"));
  const viewport = node("div", "world-viewport");
  viewport.tabIndex = 0;
  viewport.setAttribute("role", "group");
  viewport.setAttribute("aria-keyshortcuts", "ArrowLeft ArrowRight ArrowUp ArrowDown - = Home");
  const objects = node("div", "world-objects");
  const hint = node("span", "world-pin-name");
  hint.setAttribute("aria-hidden", "true");
  const empty = node("span", "world-empty");
  empty.setAttribute("role", "status");
  const tools = node("div", "world-tools");
  const controls = node("details", "world-controls");
  const handle = node("summary", "");
  handle.title = t("缩放与定位", "Zoom and recenter");
  const steps = node("div", "");
  const less = control("−", "world-step", () => zoom(state.zoom / 2));
  less.setAttribute("aria-label", t("缩小地图", "Zoom map out"));
  const level = node("output", "world-zoom");
  const more = control("+", "world-step", () => zoom(state.zoom * 2));
  more.setAttribute("aria-label", t("放大地图", "Zoom map in"));
  const reset = control(t("全览", "Fit"), "world-fit", () => changeLayer(state.layer));
  const locate = control(t("定位所选", "Find selection"), "world-fit", () => {
    const area = state.selected && mapped.get(state.selected);
    if (area) reveal(area);
  });
  const mode = node("select", "world-kind");
  mode.setAttribute("aria-label", t("地图标记", "Map markers"));
  mode.onchange = () => {
    state.mode = mode.value as WorldAtlasState["mode"];
    dismiss();
    draw(true);
  };
  const legend = node("p", "world-legend");
  const layerButtons = new Map<Layer, HTMLButtonElement>();
  for (const layer of layers) {
    const tab = control(layerName(layer), "world-layer", () => changeLayer(layer));
    tab.dataset.layer = layer;
    layerButtons.set(layer, tab);
    tabs.append(tab);
  }
  let indexedMode: string | undefined;
  let filtered = points;
  const savedOnly = () => mode.value === "saved" || mode.value === "pending";
  function updateMarkers() {
    if (indexedMode === mode.value) return;
    indexedMode = mode.value;
    const ids = savedOnly() && options.bookmarks?.ids(mode.value === "pending");
    filtered = mode.value === "all" ? points : points.filter(p => ids
      ? ids.has(p.entity_id) && (mode.value !== "pending" || p.kind === "item_reference")
      : p.kind === mode.value);
    for (const layer of layers) indexed.set(layer, filtered.filter(p => p.layer === id[layer]));
  }
  function refreshSaved() {
    if (stopped || !savedOnly()) return;
    indexedMode = undefined;
    draw(false, "saved");
    persist();
  }
  const expandMap = control(t("展开", "Expand"), "world-expand", () => toggleFull());
  function toggleFull(showList = false) {
    const full = box.classList.toggle("world-full");
    expandMap.textContent = full ? t("收起", "Close") : t("展开", "Expand");
    expandMap.setAttribute("aria-pressed", String(full));
    box.role = full ? "dialog" : "region";
    box.ariaModal = full ? "true" : null;
    if (!full && !showList) expandMap.focus({ preventScroll: true });
    draw(true, showList ? "list" : undefined);
  }
  expandMap.setAttribute("aria-pressed", "false");
  handle.append(level);
  steps.append(less, more, reset, locate);
  controls.append(handle, steps);
  tools.append(controls);
  box.addEventListener("focusin", event => {
    if (!controls.contains(event.target as Node)) controls.open = false;
  });
  let visible: Area[] = [];
  let inView: Landmark[] = [];
  let detail = false;
  const local = control(t("标记清单", "Pin list"), "world-show-pins world-browse", () => {
    if (box.classList.contains("world-full")) {
      // Collapsing changes the aspect ratio. Keep the clicked bounds across resize and Back.
      state.listView = view;
      return toggleFull(true);
    }
    state.listView = undefined;
    persist();
    options.onView?.(inView, true, mode.value, true);
  });
  local.hidden = true;
  local.title = t("查看视野内标记清单", "List visible pins");
  const search = control(t("查此范围", "Search here"), "world-search-visible world-browse", () => {
    if (stopped || root !== box.parentElement || !visible.length) return;
    state.listView = undefined;
    persist();
    options.searchVisible?.(visible.map(area => area.region.id).sort());
  });
  tools.append(node("span", "world-guide", t("滚轮缩放 · 双击放大 · 拖动平移", "Scroll to zoom · Double-click to zoom in · Drag to pan")));
  const tiles = node("div", "world-tiles");
  const notice = node("div", "world-notice", t("底图暂未载入", "Map unavailable"));
  notice.hidden = true;
  const renderer = basemap && tileRenderer(tiles, basemap, () => { notice.hidden = false; }, () => { notice.hidden = true; });
  const panel = node("aside", "world-panel");
  panel.hidden = true;
  panel.setAttribute("aria-label", t("所选标记", "Selected markers"));
  viewport.append(tiles, objects, hint, empty, notice);
  map.append(tabs, viewport, panel, tools);
  if (basemap) body.append(map);
  body.append(directory);
  box.append(body);
  if (basemap) box.append(legend);
  else box.classList.add("world-directory-only");
  root.append(box);

  const regionButtons = new Map<string, HTMLButtonElement>();
  function section(label: string, rows: Region[]) {
    if (!rows.length) return;
    const block = node("section", "world-group");
    const list = node("ul", "world-rows");
    block.append(node("h4", "", label), list);
    for (const row of rows) {
      const item = node("li", "");
      const entry = control("", "world-region", () => choose(row));
      entry.dataset.region = row.id;
      entry.dataset.routeKey = "index/" + row.id;
      entry.textContent = name(row);
      regionButtons.set(row.id, entry);
      item.append(entry);
      list.append(item);
    }
    directory.append(block);
  }
  function addContent() {
    box.removeAttribute("aria-busy");
    toggle.hidden = !basemap || !all.length;
    box.prepend(heading);
    if (basemap) toggle.before(legend);
    legend.textContent = t(
      "圆点为地点，金焰为赐福，菱形为物品参照。线索按地区汇总，物品参照不表示精确位置或通行路线。",
      "Circles mark places, gold flames mark Sites of Grace. Diamonds are item references, not exact locations or routes.",
    );
    if (group.size && !state.selected) legend.append(t("虚线框表示组内部分地区已选。", " Dashed outlines mark partly selected groups."));
    if (points.length && navigator.maxTouchPoints) legend.append(t("长按标记，滑动查看名称。", " Hold a pin and slide to preview names."));
    mode.append(new Option(t("全部标记", "All pins"), "all"));
    const items = points.some(p => p.kind === "item_reference");
    if (options.bookmarks && (points.length || options.bookmarks.view)) mode.append(new Option(t("只看收藏", "Saved only"), "saved"));
    if (options.bookmarks && (items || options.bookmarks.view)) mode.append(new Option(t("待收集", "Wanted"), "pending"));
    if (points.some(p => p.kind === "place")) mode.append(new Option(t("只看地点", "Places"), "place"));
    if (items) mode.append(new Option(t("只看物品", "Items"), "item_reference"));
    if (points.some(p => p.kind === "grace")) mode.append(new Option(t("只看赐福", "Graces"), "grace"));
    mode.append(new Option(t("隐藏标记", "Hide pins"), "off"));
    mode.value = state.mode ?? "all";
    if (!mode.value) {
      mode.value = "all";
      state.mode = "all";
    }
    if (options.searchVisible) {
      search.hidden = true;
      search.dataset.routeKey = "world-visible";
      legend.id = "world-legend-" + uid;
      search.setAttribute("aria-describedby", legend.id);
      search.title = t("按图中地区查找物品", "Find items in the visible regions");
      controls.after(search, local);
    }
    if (points.length && !options.bookmarks?.view) tools.append(mode);
    tools.append(expandMap);
    for (const layer of layers) section(layerName(layer), byLayer.get(layer)!.map(area => area.region));
    section(t("特殊或未定位地区", "Special or unmapped areas"), other);
    options.bind?.(focusPoint, point => {
      const pin = point && current.get(key(point));
      highlight(pin);
      if (point && pin?.dataset.kind === "group") hint.textContent = pinName(point) + " · " + pinCount(Number(pin.dataset.total));
    }, () => filtered);
  }

  let stopped = false;
  let wheelTimer = 0;
  let scene: Layer | undefined;
  let view: View;
  let width = 0, height = 0, scale = 1;
  let lastState = "";
  function persist() {
    if (stopped || root !== box.parentElement || !options.save) return;
    const snapshot = JSON.stringify(state);
    if (snapshot !== lastState) {
      lastState = wheelTimer ? "" : snapshot;
      options.save({ ...state }, !!wheelTimer);
    }
  }
  let preview: AbortController | undefined;
  function dismiss() {
    preview?.abort();
    state.point = undefined;
    state.otherPoints = undefined;
    panel.hidden = true;
    panel.replaceChildren();
  }
  function changeLayer(layer: Layer) {
    dismiss();
    Object.assign(state, fit(layer, sheetFor(layer)));
    draw(true);
  }
  function reveal(area: Area) {
    dismiss();
    state.layer = area.layer;
    state.x = area.anchor.x;
    state.y = area.anchor.y;
    state.zoom = 4;
    draw(true);
  }
  function choose(row: Region) {
    if (stopped || root !== box.parentElement) return;
    state.selected = row.id;
    const area = mapped.get(row.id);
    const fromList = directory.contains(document.activeElement);
    if (area && basemap) {
      state.directory = false;
      reveal(area);
      if (fromList) (current.get(row.id) ?? viewport).focus({ preventScroll: true });
    } else draw(true);
    if (!stopped) options.select(row.id);
  }

  function zoom(value: number, dx = 0, dy = 0) {
    const target = clamp(value, 1, MAX_ZOOM);
    if (target === state.zoom) return;
    const factor = (1 - state.zoom / target) / scale;
    state.x += dx * factor;
    state.y += dy * factor;
    state.zoom = target;
    draw(!pointers.size, "move");
  }
  function expand(label: Label) {
    if (state.zoom === MAX_ZOOM) {
      state.directory = true;
      draw(true);
      const row = regionButtons.get(label.areas[0]!.region.id)!;
      row.focus();
      return;
    }
    dismiss();
    state.x = label.areas.reduce((sum, area) => sum + area.anchor.x, 0) / label.areas.length;
    state.y = label.areas.reduce((sum, area) => sum + area.anchor.y, 0) / label.areas.length;
    state.zoom = Math.min(MAX_ZOOM, 2 * state.zoom);
    draw(true);
  }

  let current = new Map<string, HTMLButtonElement>();
  const groups = new WeakMap<HTMLButtonElement, Landmark[]>();
  const pointers = new Map<number, { x: number; y: number }>();
  let nearest: HTMLButtonElement | undefined;
  let highlighted: HTMLButtonElement | undefined;
  let scanning = false;
  function orderVisible(focus = false) {
    const distance = (p: Landmark) => (p.x - state.x) ** 2 + (p.y - state.y) ** 2;
    const nearer = (a: Landmark, b: Landmark) => distance(a) - distance(b);
    if (detail) inView.sort(nearer);
    if (state.listView) {
      const rows = cluster(indexed.get(state.layer)!, state.listView, state.point).flatMap(p => p.rows);
      options.onView?.(rows.sort(nearer), true, mode.value, focus, true);
    } else options.onView?.(inView, detail, mode.value);
    const first = detail && inView[0];
    nearest = first && distance(first) * scale ** 2 < 52 ** 2 ? current.get(key(first)) : undefined;
    if (nearest?.dataset.kind === "group") nearest = undefined;
  }
  function showName(pin?: HTMLButtonElement) {
    const target = scanning ? pin : pin ?? nearest;
    hint.hidden = !target || !scanning && (!!pointers.size || !!state.point && (!pin || target === current.get(state.point)));
    if (!target || hint.hidden) return;
    hint.textContent = target.getAttribute("aria-label");
    const x = parseFloat(target.style.left), y = parseFloat(target.style.top);
    const margin = Math.min(width / 2, 118);
    hint.style.left = clamp(x, margin, width - margin) + "px";
    let below = y < height * .4, gap = 17;
    if (scanning) {
      const top = viewport.getBoundingClientRect().top;
      const up = y + Math.min(0, top), down = Math.min(height, innerHeight - top) - y;
      const space = hint.offsetHeight;
      below = up < space + 48 && down > up;
      gap = clamp((below ? down : up) - space, 0, 48);
    }
    hint.style.top = y + (below ? gap : -gap) + "px";
    hint.style.transform = below ? "translateX(-50%)" : "";
  }
  function highlight(pin?: HTMLButtonElement) {
    if (pin || highlighted) options.onHighlight?.(pin?.dataset.kind === "group" ? undefined : pin?.dataset.point);
    if (pin !== highlighted) {
      highlighted?.classList.remove("world-highlight");
      highlighted = pin;
      pin?.classList.add("world-highlight");
    }
    showName(pin);
  }
  function pinAt(event: Event) {
    const pin = (event.target as Element).closest<HTMLButtonElement>(".world-pin");
    if ((!pin && !scanning) || !(event instanceof MouseEvent) || !document.elementsFromPoint) return pin;
    // An inset count badge can overlap another pin's touch target at the edge.
    const hits = document.elementsFromPoint(event.clientX, event.clientY)
      .filter((el): el is HTMLButtonElement => el.parentElement === objects && el.classList.contains("world-pin"));
    if (hits.length < 2) return hits[0] ?? (scanning ? null : pin);
    const distance = (hit: HTMLElement) => {
      const r = hit.getBoundingClientRect();
      return Math.hypot(event.clientX - r.left - r.width / 2, event.clientY - r.top - r.height / 2);
    };
    return hits.sort((a, b) => distance(a) - distance(b))[0]!;
  }
  function identify(event: Event) {
    if (!scanning && (pointers.size || "pointerType" in event && event.pointerType === "touch")) return;
    const pin = pinAt(event) ?? undefined;
    if (pin !== highlighted) highlight(pin);
  }
  objects.onpointerover = objects.onpointermove = identify;
  objects.addEventListener("focusin", identify);
  objects.onpointerout = () => { if (!scanning) highlight(); };
  objects.addEventListener("focusout", () => highlight());
  function pins(labels: Label[]) {
    current.clear();
    for (const label of labels) {
      const rows = label.areas.map(area => area.region);
      const one = rows[0]!;
      const grouped = rows.length > 1;
      const marker = control("", "world-label", () => grouped ? expand(label) : choose(one));
      marker.classList.toggle("world-cluster", grouped);
      marker.dataset.region = one.id;
      marker.title = rows.map(name).join(" · ");
      const action = state.zoom === MAX_ZOOM ? t("查看清单", "Show list") : t("放大", "Zoom in");
      const picked = rows.filter(row => chosen(row.id)).length;
      if (grouped && picked) marker.title += t(" · 已选 ", " · Selected ") + picked + "/" + rows.length;
      marker.setAttribute("aria-label", grouped
        ? [action, count(rows.length), marker.title].join(" · ") : name(one));
      marker.setAttribute("aria-pressed", picked && picked < rows.length ? "mixed" : String(!!picked));
      marker.style.left = label.x + "px";
      marker.style.top = label.y + "px";
      marker.style.width = label.width + "px";
      marker.append(node("span", "world-name", caption(label)));
      if (grouped) marker.append(node("small", "world-more", "+" + (rows.length - 1)));
      for (const row of rows) current.set(row.id, marker);
    }
  }
  function commitPins() {
    const active = document.activeElement;
    const key = active instanceof HTMLElement && objects.contains(active)
      ? active.dataset.point ?? active.dataset.region : undefined;
    const focused = key ? current.get(key) : undefined;
    const buttons = new Set(current.values());
    const first = focused ?? buttons.values().next().value;
    for (const child of [...objects.children]) {
      if (!buttons.has(child as HTMLButtonElement)) child.remove();
    }
    let next = objects.firstElementChild;
    for (const pin of buttons) {
      const index = pin === first ? 0 : -1;
      if (pin.tabIndex !== index) pin.tabIndex = index;
      if (next === pin) next = pin.nextElementSibling;
      else objects.insertBefore(pin, next);
    }
    if (key && document.activeElement !== focused) (focused ?? viewport).focus({ preventScroll: true });
  }

  function focusBounds(rows: readonly Landmark[], minZoom = 1) {
    const sheet = sheetFor(state.layer);
    const xs = rows.map(p => p.x), ys = rows.map(p => p.y);
    const left = Math.min(...xs), top = Math.min(...ys);
    const right = Math.max(...xs), bottom = Math.max(...ys);
    const base = Math.min(width / sheet.width, height / sheet.height) * sheet.scale;
    const fit = Math.min(width * .72 / Math.max(1, right - left), height * .65 / Math.max(1, bottom - top)) / base;
    state.zoom = clamp(Math.min(1.25 / base, fit), minZoom, MAX_ZOOM);
    state.x = (left + right) / 2;
    state.y = (top + bottom) / 2;
  }
  function inspect(rows: Landmark[]) {
    preview?.abort();
    const point = rows[0]!;
    state.point = key(point);
    state.otherPoints = rows.slice(1).map(key);
    const close = control("×", "world-dismiss", () => {
      dismiss();
      draw(true);
      (current.get(key(point)) ?? viewport).focus({ preventScroll: true });
    });
    close.setAttribute("aria-label", t("关闭标记详情", "Close marker"));
    panel.replaceChildren(close);
    if (rows.some(row => row.named_only)) {
      const member = rows.some(row => row.named_only && row.named_references?.some(ref => ref.evidence_scope === "member"));
      panel.append(node("small", "", member
        ? t("获取说明提及此地，未核实距离。", "Mentioned in an acquisition clue. Distance unknown.")
        : t("词条关联此地，未核实距离。", "Linked by the entry. Distance unknown.")));
    } else if (options.itemName && rows.every(row => row.kind === "grace")) {
      panel.append(node("small", "", options.itemName + t(" · 附近赐福，物品位置请看获取线索。", " · Nearby grace. See the acquisition clues for the item.")));
    } else if (rows.some(row => row.kind === "item_reference")) {
      panel.append(node("small", "", t("菱形仅作位置参照，具体走法见获取方式。", "Diamonds mark reference locations. See sources for directions.")));
    }
    for (const row of rows) {
      const card = markerLink(row, basemap?.build_id, options.pinFilters, options.hints?.get(row));
      if (row.kind === "item_reference" && options.bookmarks) card.lastElementChild!.before(options.bookmarks.toggle(row));
      panel.append(card);
    }
    panel.hidden = false;
    panel.scrollTop = 0;
    if (options.preview && rows.length === 1 && point.kind !== "item_reference" && point.route_total && !point.named_only) {
      preview = new AbortController();
      options.preview(panel, point, preview.signal);
    }
  }
  function focusPoint(point: Landmark) {
    if (stopped || !basemap) return;
    state.layer = layerOf(point);
    if (!filtered.includes(point)) state.mode = mode.value = "all";
    state.directory = false;
    focusBounds([point], 5);
    inspect([point]);
    draw(true);
    const bounds = viewport.getBoundingClientRect();
    if (bounds.top < 60 || bounds.bottom > window.innerHeight) root.scrollIntoView?.({ block: "start" });
    viewport.focus({ preventScroll: true });
  }
  function openSpot(spot: Spot) {
    if (stopped) return;
    const { rows } = spot;
    const first = rows[0]!;
    // A cluster is anchored at its first reference, using the same square as cluster().
    const span = Math.max(...rows.map(r => Math.max(Math.abs(r.x - first.x), Math.abs(r.y - first.y))));
    const pixels = span * scale;
    if (pixels * MAX_ZOOM >= 40 * state.zoom && state.zoom < MAX_ZOOM) {
      dismiss();
      const zoom = state.zoom;
      focusBounds(rows, Math.min(zoom * 2, MAX_ZOOM));
      state.zoom = Math.min(state.zoom, zoom * Math.max(3, 48 / pixels));
    } else inspect(rows);
    draw(true);
    if (!panel.hidden) panel.querySelector("a")?.focus({ preventScroll: true });
  }
  function spotPins(spots: Spot[]) {
    const previous = current;
    current = new Map();
    for (const spot of spots) {
      const point = spot.rows[0]!;
      const selected = state.point === key(point);
      const old = previous.get(key(point));
      const rows = old && groups.get(old);
      // The action closes over the ordered members. A matching count alone is insufficient.
      const pin = old && !selected && rows?.length === spot.rows.length && rows.every((r, i) => r === spot.rows[i])
        ? old : makePin(spot, point, selected);
      const merged = pin.dataset.kind === "group";
      // Inset the count badge only. References always stay on their map coordinates.
      pin.style.left = (merged ? clamp(spot.x, 12, width - 12) : spot.x) + "px";
      pin.style.top = (merged ? clamp(spot.y, 12, height - 12) : spot.y) + "px";
      if (selected) panel.classList.toggle("world-above", spot.y > height / 2);
      for (const row of spot.rows) current.set(key(row), pin);
    }
  }

  function pinName(point: Landmark) {
    const context = options.hints?.get(point);
    return context ? title(point) + " · " + context : title(point);
  }

  function makePin(spot: Spot, point: Landmark, selected: boolean) {
    const rows = selected ? spot.rows.filter(row => row === point || state.otherPoints?.includes(key(row))) : spot.rows;
    const n = rows.length;
    const merged = n > 1;
    const extra = spot.rows.length - n;
    const pin = control("", "world-pin", () => openSpot(spot));
    if (!selected) groups.set(pin, rows);
    pin.dataset.point = key(point);
    pin.dataset.kind = merged ? "group" : point.kind;
    let label = typeName(point) + " · " + pinName(point);
    if (merged) {
      pin.dataset.total = String(spot.rows.length);
      const names = [...new Set(rows.slice(0, 3).map(title))];
      const kinds = n === 2 && names.length === 1 ? rows.map(typeName).join(" / ") + " · " : "";
      label = pinCount(n) + " · " + kinds + names.join(" / ");
    }
    if (extra) {
      const more = node("small", "world-more", "+" + extra);
      if (spot.y < 24) more.style.top = "30px";
      if (spot.x > width - 20) more.style.right = "20px";
      pin.append(more);
      label = t("已选 ", "Selected ") + label + t(" · 同组另有 " + pinCount(extra), " · " + extra + " more in this group");
    }
    pin.setAttribute("aria-label", label);
    pin.setAttribute("aria-pressed", String(selected));
    pin.append(node("span", "world-dot", merged ? String(n) : undefined));
    return pin;
  }

  function syncControls() {
    updateMarkers();
    toggle.textContent = t("全部地区", "All regions")
      + (!state.selected && group.size ? t(" · 已选 ", " · Selected ") + group.size : "");
    toggle.setAttribute("aria-expanded", String(state.directory));
    directory.hidden = !state.directory;
    box.classList.toggle("world-split", !!state.directory && !!basemap);
    locate.hidden = !state.selected || !mapped.has(state.selected);
    for (const [id, button] of regionButtons) button.setAttribute("aria-pressed", String(chosen(id)));
    for (const [layer, button] of layerButtons) button.setAttribute("aria-pressed", String(layer === state.layer));
  }

  const motion: Animation[] = [];
  let movingFrom: View | undefined;
  let pivot: { x: number; y: number } | undefined;
  function stopMotion() {
    let visibleView = view;
    const progress = motion[0]?.effect?.getComputedTiming().progress ?? 1;
    if (movingFrom && progress < 1) {
      // Interpolate in screen space so a second zoom starts at the frame the reader sees.
      const weight = movingFrom.scale * (1 - progress);
      const s = weight + view.scale * progress;
      visibleView = { ...view, scale: s,
        x: view.x + (movingFrom.x - view.x) * weight / s,
        y: view.y + (movingFrom.y - view.y) * weight / s };
    }
    for (const animation of motion) animation.cancel();
    motion.length = 0;
    movingFrom = undefined;
    pivot = undefined;
    return visibleView;
  }
  function takeOverZoom() {
    if (!movingFrom) return;
    const shown = stopMotion();
    if (shown === view) return;
    state.x = shown.x;
    state.y = shown.y;
    state.zoom = clamp(state.zoom * shown.scale / scale, 1, MAX_ZOOM);
    draw(false, "move");
  }
  function zoomMotion(from: View) {
    if (from.scale === scale || from.width !== width || from.height !== height || !tiles.animate
        || document.documentElement.dataset.reducedMotion === "true") return;
    const ratio = from.scale / scale;
    if (ratio < .25 || ratio > 4) return;
    const dx = (view.x - from.x) * from.scale, dy = (view.y - from.y) * from.scale;
    const timing = { duration: 170, easing: "ease-out" };
    const move = tiles.animate({ transform: [`translate(${dx}px, ${dy}px) scale(${ratio})`, "none"] }, timing);
    movingFrom = from;
    motion.push(move);
    renderer?.hold(move.finished);
    if (ratio < 1) motion.push(objects.animate({ opacity: [.08, .7, 1] }, timing));
    // Follow the same map projection without scaling the labels or their touch areas.
    for (const pin of new Set(current.values())) {
      const x = dx + (parseFloat(pin.style.left) - width / 2) * (ratio - 1);
      const y = dy + (parseFloat(pin.style.top) - height / 2) * (ratio - 1);
      motion.push(pin.animate({ translate: [`${x}px ${y}px`, "none"] }, timing));
    }
    motion.push(hint.animate({ opacity: [0, 0, 1] }, timing));
  }

  function draw(notify = false, action?: "list" | "move" | "saved") {
    if (stopped || root !== box.parentElement) return;
    const showList = action === "list";
    if (notify && !showList) state.listView = undefined;
    // Gestures change the camera only. ResizeObserver tracks changes to its viewport.
    if (action !== "move") syncControls();
    if (!basemap || !renderer) {
      if (notify) persist();
      return;
    }
    const previous = stopMotion();
    const before = notify && scene === state.layer && (!wheelTimer || previous !== view) && !pointers.size && !state.point && previous;
    const sheet = sheetFor(state.layer);
    if (scene !== state.layer) {
      scene = state.layer;
      notice.hidden = true;
      viewport.setAttribute("aria-label", layerName(scene) + t("，方向键平移，加减键缩放，Home 全览",
        ". Arrow keys pan, plus and minus zoom, Home resets"));
    }
    if (action !== "move") {
      width = viewport.clientWidth || 800;
      height = viewport.clientHeight || 600;
    }
    if (autoFit) {
      autoFit = false;
      const found = hits.filter(p => p.layer === sheet.id);
      focusBounds(found);
      const first = found[0]!;
      if (found.every(row => row.x === first.x && row.y === first.y)) inspect(found);
      else if (match.length && found.every(row => row.entity_id === first.entity_id)) {
        const place = found.find(row => row.kind === "place");
        if (place) inspect([place]);
      }
    }
    scale = Math.min(width / sheet.width, height / sheet.height) * state.zoom * sheet.scale;
    if (state.zoom === 1) Object.assign(state, fit(state.layer, sheet));
    state.x = clamp(state.x, sheet.origin_x, sheet.origin_x + sheet.width / sheet.scale);
    state.y = clamp(state.y, sheet.origin_y, sheet.origin_y + sheet.height / sheet.scale);
    view = { x: state.x, y: state.y, scale, width, height };
    tiles.dataset.layer = sheet.id;
    tiles.dataset.center = [state.x, state.y, scale].join(",");
    // While the world opens, a single overview tile covers the whole sheet.
    renderer.draw(sheet.id, view, options.loading && state.zoom === 1);
    const areas = byLayer.get(state.layer)!;

    const inside = new Map<string, Area>();
    for (const area of areas) {
      if (Math.abs(area.anchor.x - state.x) * scale <= width / 2
        && Math.abs(area.anchor.y - state.y) * scale <= height / 2) inside.set(area.region.id, area);
    }
    visible = [...inside.values()];
    if (options.searchVisible) search.disabled = !visible.length;
    const candidates = indexed.get(state.layer)!;
    if (state.point && (panel.hidden || action === "saved")) {
      const keys = new Set(Array.isArray(state.otherPoints) ? state.otherPoints : []);
      keys.add(state.point);
      const remaining = candidates.filter(p => keys.has(key(p)));
      if (panel.hidden || remaining.length !== keys.size) {
        const focused = panel.contains(document.activeElement);
        const first = remaining.findIndex(p => key(p) === state.point);
        if (first > 0) remaining.unshift(...remaining.splice(first, 1));
        if (first >= 0 || action === "saved" && remaining.length) inspect(remaining);
        else dismiss();
        if (focused) (panel.querySelector("a") ?? viewport).focus({ preventScroll: true });
      }
    }
    detail = !!options.bookmarks?.view || !!points.length && (state.zoom >= 2.5 || !!options.filtered || !!exact || !!state.point
      || (state.mode && state.mode !== "all") || !areas.length);
    if (detail) {
      const spots = cluster(candidates, view, state.point);
      spotPins(spots);
      inView = spots.flatMap(p => p.rows);
    } else {
      pins(placeLabels(visible, state, width, height, scale));
      inView = [];
    }
    commitPins();
    nearest = undefined;
    if (showList || !pointers.size && !wheelTimer) orderVisible(showList);
    local.hidden = !options.onView || !detail || !inView.length;
    search.hidden = !!points.length && !visible.length;
    if (state.point && !current.has(state.point)) {
      if (panel.contains(document.activeElement)) viewport.focus({ preventScroll: true });
      dismiss();
    }
    highlight(objects.querySelector<HTMLButtonElement>(".world-pin:focus-visible") ?? undefined);
    const regional = !!options.filtered && !points.length && areas.length;
    const shown = savedOnly() ? inView : detail ? candidates : areas;
    empty.hidden = !!options.loading || state.mode === "off" || (!regional && shown.length > 0);
    if (!empty.hidden) {
      const message = !savedOnly() ? regional ? t("地图仅定位到地区", "Region-level location only")
        : t("当前筛选在这层没有标记", "No matching markers on this layer")
        : candidates.length ? t("收藏标记在视野外，可点全览", "Saved pins outside view. Use Fit")
        : filtered.length ? t("本层没有匹配的收藏标记，请切换地图层", "Saved pins on another layer")
        : mode.value === "pending" ? t("当前筛选下没有待收集的物品参照", "No wanted items match these filters")
        : t("当前筛选下没有收藏标记", "No saved pins match these filters");
      if (empty.textContent !== message) empty.textContent = message;
    }
    level.textContent = +state.zoom.toFixed(1) + "×";
    handle.setAttribute("aria-label", handle.title + " · " + level.textContent);
    less.setAttribute("aria-disabled", String(state.zoom === 1));
    more.setAttribute("aria-disabled", String(state.zoom === MAX_ZOOM));
    viewport.classList.toggle("world-can-pan", state.zoom > 1);
    if (before) zoomMotion(before);
    if (notify) persist();
  }

  box.onkeydown = event => {
    const full = box.classList.contains("world-full");
    if (full && event.key === "Tab") {
      const first = layerButtons.get(layers[0])!;
      const last = map.querySelector<HTMLElement>(".map-lookups a:last-child") ?? expandMap;
      if (event.target === box || event.target === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    }
    if (event.key !== "Escape") return;
    if (controls.open) {
      controls.open = false;
      handle.focus({ preventScroll: true });
    } else if (!panel.hidden) {
      dismiss();
      draw(true);
      viewport.focus({ preventScroll: true });
    } else if (full) toggleFull();
    else if (state.directory && !toggle.hidden) toggle.click();
    else return;
    event.stopPropagation();
  };
  function zoomAt(event: MouseEvent, factor: number) {
    const rect = viewport.getBoundingClientRect();
    zoom(state.zoom * factor, event.clientX - rect.left - width / 2, event.clientY - rect.top - height / 2);
    if (movingFrom) pivot = { x: event.clientX, y: event.clientY };
  }
  let lastTap: PointerEvent | undefined;
  let tapTimer = 0;
  let lastTouch = -Infinity;
  viewport.ondblclick = event => {
    if (event.timeStamp - lastTouch < 450 || (event.target as Element).closest("button")) return;
    zoomAt(event, event.shiftKey ? .5 : 2);
  };
  viewport.onkeydown = event => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const key = event.key;
    const dx = Number(key === "ArrowRight") - Number(key === "ArrowLeft");
    const dy = Number(key === "ArrowDown") - Number(key === "ArrowUp");
    if (dx || dy) {
      if (event.target instanceof HTMLButtonElement) {
        const buttons = [...new Set(current.values())];
        const next = buttons[(buttons.indexOf(event.target) + dx + dy + buttons.length) % buttons.length]!;
        event.target.tabIndex = -1;
        next.tabIndex = 0;
        next.focus({ preventScroll: true });
      } else {
        state.x += dx * width / scale / 4;
        state.y += dy * height / scale / 4;
        draw(true);
      }
    } else if (key === "+" || key === "=") zoom(state.zoom * 2);
    else if (key === "-") zoom(state.zoom / 2);
    else if (key === "Home") changeLayer(state.layer);
    else return;
    event.preventDefault();
  };
  viewport.onwheel = event => {
    if (!event.deltaY || event.ctrlKey || event.metaKey || pointers.size) return;
    // Repeated zooms at the same point extend the target. A new focus or direction takes over the visible frame.
    if (!movingFrom || !pivot || (movingFrom.scale - scale) * event.deltaY <= 0
        || Math.hypot(event.clientX - pivot.x, event.clientY - pivot.y) > 4) takeOverZoom();
    if (event.deltaY > 0 ? state.zoom === 1 : state.zoom === MAX_ZOOM) return;
    event.preventDefault();
    // Keep the map responsive, sort the reading list once the wheel settles.
    window.clearTimeout(wheelTimer);
    wheelTimer = window.setTimeout(() => {
      wheelTimer = 0;
      // Keep the pin under the pointer alive between pointerdown and click.
      if (!pointers.size || !moved) {
        orderVisible();
        if (hint.hidden) showName();
      }
      persist();
    }, 100);
    const delta = event.deltaY * (event.deltaMode ? 40 : 1);
    zoomAt(event, 1.5 ** clamp(-delta / 100, -1, 1));
  };

  let moved = false;
  let single = true;
  function gesture() {
    const [a, b] = [...pointers.values()];
    if (!b) return { x: a!.x, y: a!.y, distance: 0 };
    return { x: (a!.x + b.x) / 2, y: (a!.y + b.y) / 2, distance: Math.hypot(a!.x - b.x, a!.y - b.y) };
  }
  viewport.onpointerdown = event => {
    if (event.button !== 0 || pointers.size >= 2) return;
    single = !pointers.size;
    if (single || scanning) moved = false;
    window.clearTimeout(tapTimer);
    viewport.style.touchAction = "";
    const target = event.target as HTMLElement;
    // A fast pan can consume the next tap as a fling stop. Its original pin may leave the DOM mid-pan.
    if (event.pointerType === "touch") target.ontouchmove = e => {
      if (moved && e.cancelable) e.preventDefault();
    };
    const button = target.closest("button");
    if (scanning) {
      scanning = false;
      highlight();
    }
    if (single && event.pointerType === "touch" && button?.classList.contains("world-pin")) {
      tapTimer = window.setTimeout(() => {
        if (!button.isConnected) return;
        scanning = moved = true;
        viewport.setPointerCapture?.(event.pointerId);
        highlight(pinAt(event) ?? undefined);
      }, 360);
    }
    if (lastTap && (!single || event.pointerType !== "touch" || button || event.timeStamp - lastTap.timeStamp >= 330
      || Math.hypot(event.clientX - lastTap.clientX, event.clientY - lastTap.clientY) >= 26)) lastTap = undefined;
    controls.open = false;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (button) button.setPointerCapture?.(event.pointerId);
    else {
      viewport.focus({ preventScroll: true });
      viewport.setPointerCapture?.(event.pointerId);
    }
  };
  viewport.onpointermove = event => {
    const old = pointers.get(event.pointerId);
    if (!old || (!moved && Math.hypot(old.x - event.clientX, old.y - event.clientY) < 4)) return;
    if (scanning) {
      pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      return identify(event);
    }
    if (!moved) {
      window.clearTimeout(tapTimer);
      takeOverZoom();
    }
    if (state.zoom === 1 && pointers.size === 1 && !lastTap) return;
    const before = gesture();
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const after = gesture();
    if (!moved) {
      if (lastTap && state.zoom > 1 && Math.abs(after.x - before.x) > Math.abs(after.y - before.y)) lastTap = undefined;
      for (const pointer of pointers.keys()) viewport.setPointerCapture?.(pointer);
      viewport.classList.add("world-drag");
      moved = true;
    }
    if (lastTap) {
      zoomAt(lastTap, 2 ** ((after.y - before.y) / 110));
      return;
    }
    const rect = viewport.getBoundingClientRect();
    const next = before.distance ? clamp(state.zoom * after.distance / before.distance, 1, MAX_ZOOM) : state.zoom;
    const factor = 1 - state.zoom / next;
    state.x += (before.x - after.x + (after.x - rect.left - width / 2) * factor) / scale;
    state.y += (before.y - after.y + (after.y - rect.top - height / 2) * factor) / scale;
    state.zoom = next;
    draw(false, "move");
  };
  viewport.onpointerup = viewport.onpointercancel = viewport.onlostpointercapture = event => {
    if (event.type === "lostpointercapture" && event.target !== viewport) return;
    const start = pointers.get(event.pointerId);
    if (!start || !pointers.delete(event.pointerId) || pointers.size) return;
    window.clearTimeout(tapTimer);
    if (scanning) {
      scanning = false;
      return highlight();
    }
    viewport.classList.remove("world-drag");
    const previous = lastTap;
    lastTap = undefined;
    if (moved || !single) {
      moved = true;
      draw(true);
      return;
    }
    if (event.type !== "pointerup") return;
    const dx = event.clientX - start.x, dy = event.clientY - start.y;
    const touch = event.pointerType === "touch";
    if (touch) lastTouch = event.timeStamp;
    if (Math.hypot(dx, dy) > 10) {
      moved = true;
      const layer = layers[layers.indexOf(state.layer) - Math.sign(dx)];
      if (touch && state.zoom === 1 && layer && Math.abs(dx) > Math.max(60, 2 * Math.abs(dy))) changeLayer(layer);
      return;
    }
    if ((event.target as Element).closest("button")) return;
    if (!panel.hidden) {
      dismiss();
      draw(true);
    }
    if (!touch) return showName();
    if (previous) zoomAt(event, 2);
    else {
      // Browsers decide whether to scroll at touch start, before the next drag.
      lastTap = event;
      viewport.style.touchAction = "none";
      tapTimer = window.setTimeout(() => {
        viewport.style.touchAction = "";
        lastTap = undefined;
      }, 330);
    }
  };
  viewport.addEventListener("click", event => {
    if (!event.detail) return;
    if (moved) return event.stopPropagation();
    const pin = pinAt(event);
    if (pin && !pin.contains(event.target as Node)) {
      event.stopPropagation();
      pin.click();
    }
  }, true);

  function placeTools() {
    steps.style.translate = "";
    const selected = controls.open && state.point && current.get(state.point);
    if (!selected) return;
    const pin = selected.getBoundingClientRect();
    const tray = steps.getBoundingClientRect();
    if (tray.right <= pin.left || tray.left >= pin.right || tray.bottom <= pin.top || tray.top >= pin.bottom) return;
    const view = viewport.getBoundingClientRect();
    const top = panel.classList.contains("world-above") ? panel.getBoundingClientRect().bottom : view.top;
    const lift = tray.bottom - pin.top + 4;
    if (tray.top - lift >= top) steps.style.translate = "0px -" + lift + "px";
    else if (pin.right + 4 + tray.width <= view.right) steps.style.translate = pin.right + 4 - tray.left + "px";
  }
  controls.ontoggle = placeTools;
  const resize = () => {
    if (!observer || width !== viewport.clientWidth || height !== viewport.clientHeight) draw();
    if (controls.open) placeTools();
  };
  const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resize);
  if (observer) observer.observe(viewport);
  else window.addEventListener("resize", resize);
  function display() {
    if (options.loading) legend.textContent = t("正在载入标记，可先浏览地图。", "Loading pins. You can explore the map now.");
    else addContent();
    const zoom = motion[0];
    if (options.full && basemap) expandMap.click();
    else if (zoom) {
      syncControls();
      void zoom.finished.then(() => { if (motion[0] === zoom) draw(); }, () => {});
    } else draw();
  }
  display();
  function complete(next: WorldAtlasOptions) {
    // Attach verified pins to the same live map. A remount interrupts pointer capture and closes the tools.
    if (stopped || !options.loading || !basemap || next.basemap !== basemap || signal !== next.signal) return false;
    options = pointers.size ? { ...next, initial: { ...state, selected: next.selected ?? undefined } } : next;
    ({ all, mapped, byLayer, other, points, sheetFor, group, hits, match, exact, state, autoFit } = atlasData(options));
    indexedMode = undefined;
    display();
    return true;
  }
  function dispose() {
    if (stopped) return;
    stopped = true;
    if (highlighted) options.onHighlight?.();
    window.clearTimeout(tapTimer);
    window.clearTimeout(wheelTimer);
    preview?.abort();
    stopMotion();
    renderer?.dispose();
    observer?.disconnect();
    window.removeEventListener("resize", resize);
    signal?.removeEventListener("abort", dispose);
    box.remove();
  }
  signal?.addEventListener("abort", dispose, { once: true });
  return Object.assign(dispose, { complete, refreshSaved });
}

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

export interface WorldAtlasState {
  layer: Layer;
  zoom: number;
  x: number;
  y: number;
  selected?: string;
  directory?: boolean;
  point?: string;
  mode?: "all" | "place" | "item_reference" | "grace" | "off";
  revision?: string;
}

export interface WorldAtlasOptions {
  regions: readonly Region[];
  basemap?: Basemap;
  loading?: boolean;
  points?: readonly Landmark[];
  itemName?: string;
  query?: string;
  filtered?: boolean;
  bind?: (focus: (point: Landmark) => void) => void;
  onView?: (rows: Landmark[], detailed: boolean, mode: string, focus?: boolean) => void;
  selected?: string | null;
  selectedRegions?: readonly string[];
  initial?: WorldAtlasState;
  select: (id: string) => void;
  searchVisible?: (ids: string[]) => void;
  save?: (state: WorldAtlasState) => void;
  signal?: AbortSignal;
}

const MAX_ZOOM = 64;
const clamp = (n: number, low: number, high: number) => Math.min(high, Math.max(low, n));
const total = (rows: readonly Region[]) => rows.reduce((sum, row) => sum + row.total, 0);
const name = (row: Region) => isEn() ? row.id : row.name;
const clues = (n: number) => t(n + " 条线索", n + (n === 1 ? " clue" : " clues"));
const count = (n: number) => t(n + " 个地区", n + (n === 1 ? " region" : " regions"));
const pinCount = (n: number) => t(n + " 个标记", n + (n === 1 ? " pin" : " pins"));
const describe = (row: Region) => name(row) + " · " + clues(row.total);
const layerName = (layer: Layer) => layer === "lands_between" ? t("交界地地表", "Lands Between")
  : layer === "underground" ? t("地下", "Underground") : t("幽影之地", "Realm of Shadow");
const priority = (a: Region, b: Region) => b.total - a.total || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

function node<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text?: string) {
  const element = document.createElement(tag);
  element.className = cls;
  if (text) element.textContent = text;
  return element;
}

function control(text: string, cls: string, action: () => void) {
  const button = node("button", cls, text);
  button.type = "button";
  button.onclick = action;
  return button;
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
  const slot = 68;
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
      Math.max(slot, name(area.region).length * (isEn() ? 9 : 15) + 20)) : slot;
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
  return short && full.length * (isEn() ? 8 : 16) + 12 >= label.width ? short : full;
}

let nextId = 0;

export function mountWorldAtlas(root: HTMLElement, options: WorldAtlasOptions): () => void {
  const { signal, select, searchVisible, save } = options;
  root.replaceChildren();
  if (signal?.aborted) return () => {};
  const { all, mapped, byLayer, other } = catalogue(options.regions);
  const { basemap } = options;
  if (!all.length && !basemap) return () => {};
  const points = options.points ?? [];
  const sheetFor = (layer: Layer) => basemap!.layers.find(s => s.id === id[layer])!;
  const indexed = new Map<Layer, readonly Landmark[]>();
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
  const first = lead ? layerOf(lead) : target?.layer ?? groupLayer ?? layers.find(l => byLayer.get(l)!.length) ?? layers[0];
  const initial = options.initial;
  const restored = basemap && reusable(initial, basemap.revision, selected) ? initial : null;
  const state: WorldAtlasState = restored ? { ...restored } : basemap ? fit(first, sheetFor(first))
    : { layer: first, x: 0, y: 0, zoom: 1 };
  state.selected = selected;
  state.revision = basemap?.revision;
  const chosen = (value: string) => state.selected ? state.selected === value : group.has(value);
  const unmapped = selected ? !target : group.size > 0 && !groupLayer;
  state.directory = !basemap || !!unmapped || (!mapped.size && !!all.length) || !!restored?.directory;
  const area = target ?? approximate;
  if (!restored && area && !lead) {
    state.x = area.anchor.x;
    state.y = area.anchor.y;
    state.zoom = approximate ? 2.5 : 4;
  }
  let autoFit = !restored && !!lead;

  const box = node("section", "world-atlas");
  if (options.loading) box.setAttribute("aria-busy", "true");
  box.setAttribute("aria-label", t("世界地图", "World map"));
  const heading = node("header", "world-heading");
  const headingTitle = node("h3", "", t("世界地图", "World map"));
  const headline = node("span", "world-total");
  const directory = node("div", "world-directory");
  directory.id = "world-directory-" + ++nextId;
  const toggle = control("", "world-toggle", () => {
    state.directory = !state.directory;
    draw(true);
  });
  toggle.setAttribute("aria-controls", directory.id);
  toggle.hidden = !basemap || !all.length;
  heading.append(headingTitle, headline, toggle);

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
  const empty = node("span", "world-empty");
  const tools = node("div", "world-tools");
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
  mode.append(new Option(t("全部标记", "All pins"), "all"));
  if (points.some(p => p.kind === "place")) mode.append(new Option(t("只看地点", "Places"), "place"));
  if (points.some(p => p.kind === "item_reference")) mode.append(new Option(t("只看物品", "Items"), "item_reference"));
  if (points.some(p => p.kind === "grace")) mode.append(new Option(t("只看赐福", "Graces"), "grace"));
  mode.append(new Option(t("隐藏标记", "Hide pins"), "off"));
  mode.value = state.mode ?? "all";
  if (!mode.value) {
    mode.value = "all";
    state.mode = "all";
  }
  mode.onchange = () => {
    state.mode = mode.value as WorldAtlasState["mode"];
    dismiss();
    draw(true);
  };
  const legend = node("p", "world-legend", t(
    "圆点为地点，金焰为赐福，菱形为物品参照。线索按地区汇总，物品参照不表示精确位置或通行路线。",
    "Circles mark places, gold flames mark Sites of Grace. Diamonds are item references, not exact locations or routes.",
  ));
  if (group.size && !selected) legend.append(t("虚线框表示组内部分地区已选。", " Dashed outlines mark partly selected groups."));
  const layerButtons = new Map<Layer, HTMLButtonElement>();
  for (const layer of layers) {
    const tab = control(layerName(layer), "world-layer", () => changeLayer(layer));
    tab.dataset.layer = layer;
    tab.append(node("span", ""));
    layerButtons.set(layer, tab);
    tabs.append(tab);
  }
  let indexedMode: string | undefined;
  function updateMarkers() {
    if (indexedMode === mode.value) return;
    indexedMode = mode.value;
    const hidden = mode.value === "off";
    const rows = mode.value === "all" ? points : points.filter(p => p.kind === mode.value);
    headline.textContent = hidden ? t("已隐藏标记", "Pins hidden")
      : points.length ? pinCount(rows.length) : clues(total(all));
    for (const [layer, tab] of layerButtons) {
      const matches = rows.filter(p => p.layer === id[layer]);
      indexed.set(layer, matches);
      const n = points.length ? matches.length : total(byLayer.get(layer)!.map(area => area.region));
      const badge = tab.querySelector("span")!;
      badge.textContent = String(n);
      badge.hidden = hidden || !points.length;
      tab.setAttribute("aria-label", layerName(layer) + (hidden || options.loading ? "" : " · " + (points.length ? pinCount(n) : clues(n))));
    }
  }
  const expandMap = control(t("展开", "Expand"), "world-expand", () => {
    const full = box.classList.toggle("world-full");
    expandMap.textContent = full ? t("收起", "Close") : t("展开", "Expand");
    expandMap.setAttribute("aria-pressed", String(full));
    draw();
  });
  expandMap.setAttribute("aria-pressed", "false");
  tools.append(less, level, more, reset, locate);
  if (points.length) tools.append(mode);
  if (!options.loading) tools.append(expandMap);
  let visible: Area[] = [];
  let inView: Landmark[] = [];
  const local = control("", "world-show-pins world-browse", () => {
    if (box.classList.contains("world-full")) expandMap.click();
    options.onView?.(inView, true, mode.value, true);
  });
  local.hidden = true;
  const summary = node("span", "");
  const search = control(t("查图中地区", "Search this view"), "world-search-visible world-browse", () => {
    if (stopped || root !== box.parentElement || !visible.length) return;
    persist();
    searchVisible?.(visible.map(area => area.region.id).sort());
  });
  if (searchVisible) {
    search.dataset.routeKey = "world-visible";
    legend.id = "world-legend-" + nextId;
    search.setAttribute("aria-describedby", legend.id);
    search.append(summary);
    tools.append(search, local);
  }
  const tiles = node("div", "world-tiles");
  const notice = node("div", "world-notice", t("底图暂未载入", "Map unavailable"));
  notice.hidden = true;
  const renderer = basemap && tileRenderer(tiles, basemap, () => { notice.hidden = false; }, () => { notice.hidden = true; });
  const panel = node("aside", "world-panel");
  panel.hidden = true;
  panel.setAttribute("aria-label", t("所选标记", "Selected markers"));
  viewport.append(tiles, objects, empty, notice);
  map.append(tabs, viewport, panel, tools);
  if (basemap) body.append(map);
  body.append(directory);
  if (!options.loading) box.append(heading);
  box.append(body);
  if (options.loading) box.append(node("p", "world-legend", t("正在载入标记，可先浏览地图。", "Loading pins. You can explore the map now.")));
  else if (basemap) box.append(legend);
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
      entry.setAttribute("aria-label", describe(row));
      entry.append(node("span", "", name(row)), node("strong", "", String(row.total)));
      regionButtons.set(row.id, entry);
      item.append(entry);
      list.append(item);
    }
    directory.append(block);
  }
  for (const layer of layers) section(layerName(layer), byLayer.get(layer)!.map(area => area.region));
  section(t("特殊或未定位地区", "Special or unmapped areas"), other);

  let stopped = false;
  let scene: Layer | undefined;
  let width = 0, height = 0, scale = 1;
  let lastState = "";
  function persist() {
    if (stopped || root !== box.parentElement || !save) return;
    const snapshot = JSON.stringify(state);
    if (snapshot !== lastState) {
      lastState = snapshot;
      save({ ...state });
    }
  }
  function dismiss() {
    state.point = undefined;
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
    if (!stopped) select(row.id);
  }

  function zoom(value: number, dx = 0, dy = 0) {
    const target = clamp(value, 1, MAX_ZOOM);
    if (target === state.zoom) return;
    const factor = (1 - state.zoom / target) / scale;
    state.x += dx * factor;
    state.y += dy * factor;
    state.zoom = target;
    draw(true);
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

  const current = new Map<string, HTMLButtonElement>();
  function pins(labels: Label[]) {
    const active = document.activeElement;
    const focusedKey = active instanceof HTMLElement && objects.contains(active) ? active.dataset.region : undefined;
    const fragment = document.createDocumentFragment();
    current.clear();
    for (const label of labels) {
      const rows = label.areas.map(area => area.region);
      const one = rows[0]!;
      const grouped = rows.length > 1;
      const marker = control("", "world-label", () => grouped ? expand(label) : choose(one));
      marker.classList.toggle("world-cluster", grouped);
      marker.dataset.region = one.id;
      marker.title = rows.map(describe).join(" · ");
      const action = state.zoom === MAX_ZOOM ? t("查看清单", "Show list") : t("放大", "Zoom in");
      const picked = rows.filter(row => chosen(row.id)).length;
      if (grouped && picked) marker.title += t(" · 已选 ", " · Selected ") + picked + "/" + rows.length;
      marker.setAttribute("aria-label", grouped
        ? [action, count(rows.length), clues(total(rows)), marker.title].join(" · ") : describe(one));
      marker.setAttribute("aria-pressed", picked && picked < rows.length ? "mixed" : String(!!picked));
      marker.tabIndex = !fragment.childElementCount ? 0 : -1;
      marker.style.left = label.x + "px";
      marker.style.top = label.y + "px";
      marker.style.width = label.width + "px";
      marker.append(node("span", "world-name", caption(label)), node("strong", "", String(total(rows))));
      if (grouped) marker.append(node("small", "world-more", "+" + (rows.length - 1)));
      for (const row of rows) current.set(row.id, marker);
      fragment.append(marker);
    }
    commitPins(fragment, focusedKey);
  }
  function commitPins(fragment: DocumentFragment, focusedKey?: string) {
    objects.replaceChildren(fragment);
    if (focusedKey) {
      const focused = current.get(focusedKey);
      if (focused) {
        for (const button of current.values()) button.tabIndex = button === focused ? 0 : -1;
      }
      (focused ?? viewport).focus({ preventScroll: true });
    }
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
    const point = rows[0]!;
    state.point = key(point);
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
    panel.append(...rows.map(row => markerLink(row, basemap?.build_id)));
    panel.hidden = false;
  }
  function focusPoint(point: Landmark) {
    if (stopped || !basemap) return;
    state.layer = layerOf(point);
    if (mode.value !== point.kind) state.mode = mode.value = "all";
    state.directory = false;
    focusBounds([point], 5);
    inspect([point]);
    draw(true);
    const bounds = viewport.getBoundingClientRect();
    if (bounds.top < 60 || bounds.bottom > window.innerHeight) root.scrollIntoView?.({ block: "start" });
    viewport.focus({ preventScroll: true });
  }
  options.bind?.(focusPoint);
  function openSpot(spot: Spot) {
    if (stopped) return;
    const { rows } = spot;
    const first = rows[0]!;
    const separate = rows.some(r => r.x !== first.x || r.y !== first.y);
    if (separate && state.zoom < MAX_ZOOM) {
      dismiss();
      focusBounds(rows, Math.min(state.zoom * 2, MAX_ZOOM));
    } else {
      inspect(rows);
      if (spot.y > height * .65 || spot.x < 30 || spot.x > width - 30) {
        state.x = first.x;
        state.y = first.y;
        state.zoom = Math.max(state.zoom, 2);
      }
    }
    draw(true);
    if (!panel.hidden) panel.querySelector("a")?.focus({ preventScroll: true });
  }
  function spotPins(spots: Spot[]) {
    const active = document.activeElement;
    const focusedKey = active instanceof HTMLElement && objects.contains(active) ? active.dataset.point : undefined;
    const fragment = document.createDocumentFragment();
    current.clear();
    const names: {x: number; y: number}[] = [];
    for (const spot of spots) {
      const point = spot.rows[0]!;
      const selected = state.point === key(point);
      const n = spot.rows.length;
      const merged = n > 1 && !selected;
      const pin = control("", "world-pin", () => openSpot(spot));
      pin.dataset.point = key(point);
      pin.dataset.kind = merged ? "group" : point.kind;
      pin.style.left = spot.x + "px";
      pin.style.top = spot.y + "px";
      pin.tabIndex = !fragment.childElementCount ? 0 : -1;
      pin.title = merged ? t(n + " 个标记", n + " markers") + " · " + spot.rows.slice(0, 3).map(title).join(" / ")
        : typeName(point) + " · " + title(point);
      pin.setAttribute("aria-label", pin.title);
      pin.setAttribute("aria-pressed", String(selected));
      pin.append(node("span", "world-dot", merged ? String(n) : undefined));
      if (!merged && (selected || names.length < 7 || state.zoom >= 6) && (selected ||
        (spot.y > 46 && spot.x > 56 && spot.x < width - 56
          && !names.some(p => Math.abs(p.y - spot.y) < 54 && Math.abs(p.x - spot.x) < 128)
          && !spots.some(p => p !== spot && Math.abs(p.y - spot.y + 29) < 25 && Math.abs(p.x - spot.x) < 80)))) {
        pin.append(node("span", "world-pin-name", title(point)));
        names.push(spot);
      }
      for (const row of spot.rows) current.set(key(row), pin);
      fragment.append(pin);
    }
    commitPins(fragment, focusedKey);
  }

  function draw(notify = false) {
    if (stopped || root !== box.parentElement) return;
    updateMarkers();
    toggle.textContent = t("全部地区", "All regions") + " · "
      + (!state.selected && group.size ? t("已选 ", "Selected ") + group.size + "/" : "") + all.length;
    toggle.setAttribute("aria-expanded", String(state.directory));
    directory.hidden = !state.directory;
    box.classList.toggle("world-split", !!state.directory && !!basemap);
    locate.hidden = !state.selected || !mapped.has(state.selected);
    for (const [id, button] of regionButtons) button.setAttribute("aria-pressed", String(chosen(id)));
    for (const [layer, button] of layerButtons) button.setAttribute("aria-pressed", String(layer === state.layer));
    if (!basemap || !renderer) {
      if (notify) persist();
      return;
    }
    const sheet = sheetFor(state.layer);
    if (scene !== state.layer) {
      scene = state.layer;
      notice.hidden = true;
      viewport.setAttribute("aria-label", layerName(scene) + t("，方向键平移，加减键缩放，Home 全览",
        ". Arrow keys pan, plus and minus zoom, Home resets"));
    }
    width = viewport.clientWidth || 800;
    height = viewport.clientHeight || 600;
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
    const view = { x: state.x, y: state.y, scale, width, height };
    tiles.dataset.layer = sheet.id;
    tiles.dataset.center = [state.x, state.y, scale].join(",");
    renderer.draw(sheet.id, view);
    const areas = byLayer.get(state.layer)!;

    const inside = new Map<string, Area>();
    for (const area of areas) {
      if (Math.abs(area.anchor.x - state.x) * scale <= width / 2
        && Math.abs(area.anchor.y - state.y) * scale <= height / 2) inside.set(area.region.id, area);
    }
    visible = [...inside.values()];
    if (searchVisible) {
      search.disabled = !visible.length;
      summary.textContent = count(visible.length) + " · " + clues(total(visible.map(area => area.region)));
    }
    const candidates = indexed.get(state.layer)!;
    const detail = !!points.length && (state.zoom >= 2.5 || !!options.filtered || !!exact || !!state.point
      || (state.mode && state.mode !== "all") || !areas.length);
    const spots = cluster(candidates, view, state.point);
    if (detail) spotPins(spots);
    else pins(placeLabels(visible, state, width, height, scale));
    inView = spots.flatMap(p => p.rows);
    options.onView?.(inView, detail, mode.value);
    local.hidden = !options.onView || !detail || !inView.length;
    if (!local.hidden) local.textContent = t("图内标记", "View pins") + " · " + inView.length;
    search.hidden = !!points.length && !visible.length;
    if (state.point && !current.has(state.point)) dismiss();
    const regional = !!options.filtered && !points.length && areas.length;
    empty.hidden = !!options.loading || state.mode === "off" || (!regional && (detail ? candidates.length > 0 : areas.length > 0));
    empty.textContent = regional ? t("地图仅定位到地区", "Region-level location only")
      : t("当前筛选在这层没有标记", "No matching markers on this layer");
    level.textContent = +state.zoom.toFixed(1) + "×";
    less.setAttribute("aria-disabled", String(state.zoom === 1));
    more.setAttribute("aria-disabled", String(state.zoom === MAX_ZOOM));
    viewport.classList.toggle("world-can-pan", state.zoom > 1);
    if (notify) persist();
  }

  box.onkeydown = event => {
    if (event.key !== "Escape") return;
    if (!panel.hidden) {
      dismiss();
      draw(true);
      viewport.focus({ preventScroll: true });
    } else if (state.directory && !toggle.hidden) toggle.click();
    else if (box.classList.contains("world-full")) expandMap.click();
    else return;
    event.stopPropagation();
  };
  viewport.ondblclick = event => {
    if ((event.target as Element).closest("button")) return;
    const rect = viewport.getBoundingClientRect();
    zoom(state.zoom * 2, event.clientX - rect.left - width / 2, event.clientY - rect.top - height / 2);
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
    if (!event.deltaY || event.ctrlKey || event.metaKey) return;
    if (event.deltaY > 0 ? state.zoom === 1 : state.zoom === MAX_ZOOM) return;
    const rect = viewport.getBoundingClientRect();
    event.preventDefault();
    zoom(state.zoom * (event.deltaY < 0 ? 1.5 : 1 / 1.5),
      event.clientX - rect.left - width / 2, event.clientY - rect.top - height / 2);
  };

  const pointers = new Map<number, { x: number; y: number }>();
  let moved = false;
  function gesture() {
    const [a, b] = [...pointers.values()];
    if (!b) return { x: a!.x, y: a!.y, distance: 0 };
    return { x: (a!.x + b.x) / 2, y: (a!.y + b.y) / 2, distance: Math.hypot(a!.x - b.x, a!.y - b.y) };
  }
  viewport.onpointerdown = event => {
    if (event.button !== 0 || pointers.size >= 2) return;
    if (!pointers.size) moved = false;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const button = (event.target as Element).closest("button");
    if (button) button.setPointerCapture?.(event.pointerId);
    else {
      viewport.focus({ preventScroll: true });
      viewport.setPointerCapture?.(event.pointerId);
    }
  };
  viewport.onpointermove = event => {
    const old = pointers.get(event.pointerId);
    if (!old || (!moved && Math.hypot(old.x - event.clientX, old.y - event.clientY) < 4)) return;
    if (state.zoom === 1 && pointers.size === 1) return;
    const before = gesture();
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    const after = gesture();
    if (!moved) {
      for (const pointer of pointers.keys()) viewport.setPointerCapture?.(pointer);
      viewport.classList.add("world-drag");
      moved = true;
    }
    const rect = viewport.getBoundingClientRect();
    const next = before.distance ? clamp(state.zoom * after.distance / before.distance, 1, MAX_ZOOM) : state.zoom;
    const factor = 1 - state.zoom / next;
    state.x += (before.x - after.x + (after.x - rect.left - width / 2) * factor) / scale;
    state.y += (before.y - after.y + (after.y - rect.top - height / 2) * factor) / scale;
    state.zoom = next;
    draw();
  };
  viewport.onpointerup = viewport.onpointercancel = viewport.onlostpointercapture = event => {
    if (event.type === "lostpointercapture" && event.target !== viewport) return;
    if (!pointers.delete(event.pointerId) || pointers.size) return;
    viewport.classList.remove("world-drag");
    if (moved) persist();
  };
  viewport.addEventListener("click", event => {
    if (moved && event.detail) event.stopPropagation();
  }, true);

  const resize = () => draw();
  const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(resize);
  if (observer) observer.observe(viewport);
  else window.addEventListener("resize", resize);
  if (state.point) {
    const point = points.find(p => key(p) === state.point);
    if (point) inspect([point]);
    else dismiss();
  }
  draw();
  function dispose() {
    if (stopped) return;
    stopped = true;
    renderer?.dispose();
    observer?.disconnect();
    window.removeEventListener("resize", resize);
    signal?.removeEventListener("abort", dispose);
    box.remove();
  }
  signal?.addEventListener("abort", dispose, { once: true });
  return dispose;
}

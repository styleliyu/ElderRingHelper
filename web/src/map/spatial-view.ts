import { itemScopes, itemTypes, type RouteClue } from "../api/map-routes";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, t } from "../i18n";
import {
  createSpatialIndex, type ItemRoute, type SpatialIndex, type SpatialResult, type SpatialScope,
  type SpatialSource, type SpatialSpace, type SpatialTarget, type SpatialViewport,
} from "./spatial";

export type SpatialRoute = ItemRoute & Pick<RouteClue, "name" | "name_en" | "entity_type" | "scope">;

export interface SpatialViewState extends SpatialScope {
  center_x: number;
  center_y: number;
  zoom: number;
  page: number;
  selected_marker_id?: string;
  entity_type?: SpatialRoute["entity_type"];
  method?: SpatialRoute["method"];
  scope?: SpatialRoute["scope"];
}

export interface SpatialViewOptions {
  space: SpatialSpace;
  source: Omit<SpatialSource, "routes"> & { readonly routes: readonly SpatialRoute[] };
  selectedMarkerId?: string;
  initialState?: SpatialViewState;
  onStateChange?: (state: SpatialViewState) => void;
  onOpen: (target: SpatialTarget) => void;
}

const PAGE = 8;
const MAX_ZOOM = 128;
const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value));
const methodLabel = (method: SpatialRoute["method"]) => method === "pickup" ? t("拾取", "Pickup") : t("宝箱", "Chest");
const scopeLabel = (scope: SpatialRoute["scope"]) =>
  scope === "base" ? t("本篇", "Base game") : scope === "dlc" ? "DLC" : t("归属待核实", "Scope unknown");
const itemCount = (count: number) => t(count + " 件物品", count + (count === 1 ? " item" : " items"));
const siteCount = (count: number) => t(count + " 个地点", count + (count === 1 ? " site" : " sites"));
const title = (route: SpatialRoute) => displayEntryNames(route.name, route.name_en).primary;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls: string, text?: string) {
  const element = document.createElement(tag);
  element.className = cls;
  if (text) element.textContent = text;
  return element;
}

function button(label: string, action: () => void, cls = "spatial-tool") {
  const control = el("button", cls, label);
  control.type = "button";
  control.onclick = action;
  return control;
}

function filter<T extends string>(
  label: string, values: readonly T[], name: (key: T) => string, initial: T | undefined, update: (value?: T) => void,
) {
  const menu = el("select", "spatial-filter");
  menu.setAttribute("aria-label", label);
  menu.add(new Option(label, ""));
  for (const value of values) menu.add(new Option(name(value), value));
  if (initial && values.includes(initial)) menu.value = initial;
  menu.onchange = () => update(values.find(value => value === menu.value));
  return menu;
}

/** A rejected route cannot contribute its name, type or scope even to a filter option. */
function approvedRoutes(index: SpatialIndex, space: SpatialSpace, source: SpatialViewOptions["source"]) {
  const ids = new Set<string>();
  for (const marker of source.markers) {
    const target = index.locate(space, marker?.marker_id);
    if (target) ids.add(target.route_id);
  }
  const routes = new Map<string, SpatialRoute>();
  const ambiguous = new Set<string>();
  for (const row of source.routes) {
    if (row?.dataset_id !== space.dataset_id || row.build_id !== space.build_id || !ids.has(row.route_id)) continue;
    const old = routes.get(row.route_id);
    if (!itemScopes.includes(row.scope) || !itemTypes.includes(row.entity_type)
      || typeof row.name !== "string" || !row.name.trim() || (row.name_en !== null && typeof row.name_en !== "string")
      || (old && (old.name !== row.name || old.name_en !== row.name_en
        || old.entity_type !== row.entity_type || old.scope !== row.scope))) {
      ambiguous.add(row.route_id);
    } else routes.set(row.route_id, { ...row });
  }
  for (const key of ambiguous) routes.delete(key);
  return routes;
}

function initial(space: SpatialSpace, old: SpatialViewState | undefined): SpatialViewState {
  const { dataset_id, build_id, map_id, frame_id, map_layer, floor } = space;
  const scope = { dataset_id, build_id, map_id, frame_id, map_layer, floor };
  const reset = { ...scope, zoom: 1, center_x: space.width / 2, center_y: space.height / 2, page: 0 };
  if (!old || Object.entries(scope).some(([key, value]) => old[key as keyof SpatialScope] !== value)
    || !Number.isFinite(old.center_x) || !Number.isFinite(old.center_y)
    || !Number.isFinite(old.zoom) || old.zoom < 1 || old.zoom > MAX_ZOOM) return reset;
  return {
    ...scope, center_x: old.center_x, center_y: old.center_y, zoom: old.zoom,
    page: Number.isSafeInteger(old.page) && old.page >= 0 ? old.page : 0,
    selected_marker_id: old.selected_marker_id, entity_type: old.entity_type, method: old.method, scope: old.scope,
  };
}

/** Preserve projection aspect ratio and allow edge targets a full touch area. */
function viewport(space: SpatialSpace, state: SpatialViewState, stage: HTMLElement): SpatialViewport {
  const width_px = Math.max(1, (stage.clientWidth || 640) - 48);
  const height_px = Math.max(1, (stage.clientHeight || 420) - 48);
  const scale = Math.min(width_px / space.width, height_px / space.height) * state.zoom;
  const halfX = width_px / scale / 2, halfY = height_px / scale / 2;
  const center = (n: number, half: number, max: number) => half * 2 >= max ? max / 2 : clamp(n, half, max - half);
  state.center_x = center(state.center_x, halfX, space.width);
  state.center_y = center(state.center_y, halfY, space.height);
  return {
    ...space, width_px, height_px, selected_marker_id: state.selected_marker_id, radius_px: 48,
    left: state.center_x - halfX, right: state.center_x + halfX,
    top: state.center_y - halfY, bottom: state.center_y + halfY,
  };
}

function renderList(
  list: HTMLElement, result: SpatialResult, routes: ReadonlyMap<string, SpatialRoute>,
  page: number, act: (target: SpatialTarget, open: boolean) => void,
) {
  const fragment = document.createDocumentFragment();
  let siteNumber = 0, offset = page * PAGE, remaining = PAGE;
  for (const cluster of result.clusters) {
    for (const site of cluster.sites) {
      siteNumber++;
      if (offset >= site.targets.length) {
        offset -= site.targets.length;
        continue;
      }
      const group = el("li", "spatial-site");
      const count = new Set(site.targets.map(target => target.entity_id)).size;
      group.append(el("small", "", t("地点 ", "Site ") + siteNumber + " · " + itemCount(count)));
      for (const target of site.targets.slice(offset, offset + remaining)) {
        const route = routes.get(target.route_id)!;
        const row = el("div", "spatial-item");
        const choose = button(title(route), () => act(target, false), "spatial-pick");
        choose.dataset.spatialKey = "item/" + target.marker_id;
        choose.setAttribute("aria-pressed", String(target === result.selected));
        choose.append(el("small", "", methodLabel(target.method) + " · " + entryTypeLabel(route.entity_type)));
        const read = button(t("词条", "Read"), () => act(target, true), "spatial-read");
        read.setAttribute("aria-label", t("查看词条 ", "Read entry for ") + title(route));
        read.dataset.spatialKey = "read/" + target.marker_id;
        row.append(choose, read);
        group.append(row);
        remaining--;
      }
      fragment.append(group);
      offset = 0;
      if (!remaining) break;
    }
    if (!remaining) break;
  }
  list.replaceChildren(fragment);
}

/** Mount into a dedicated host. Re-mount whenever the sheet or its approvals change. */
export function mountSpatialView(host: HTMLElement, options: SpatialViewOptions): () => void {
  host.replaceChildren();
  const { source, onOpen, onStateChange } = options;
  const space = { ...options.space };
  if (!Array.isArray(source?.markers) || !Array.isArray(source.routes) || !Array.isArray(source.approvals)) {
    return () => {};
  }
  let index: SpatialIndex;
  try {
    index = createSpatialIndex(space, source);
  } catch (error) {
    if (error instanceof RangeError) return () => {};
    throw error;
  }
  const routes = approvedRoutes(index, space, source);
  if (!routes.size) return () => {};
  const state = initial(space, options.initialState);
  const root = el("section", "spatial-view");
  const heading = el("header", "spatial-heading");
  const layer = space.map_layer === "underground" ? t("地下", "Underground")
    : space.map_layer === "realm_of_shadow" ? t("幽影之地", "Realm of Shadow") : t("交界地地表", "Lands Between");
  const name = t("位置示意", "Location diagram");
  root.setAttribute("aria-label", name);
  heading.append(el("h2", "", name), el("span", "", layer + t(" · 楼层 ", " · Floor ") + space.floor));
  const layout = el("div", "spatial-layout");
  const map = el("div", "spatial-map");
  const stage = el("div", "spatial-stage");
  stage.tabIndex = 0;
  stage.setAttribute("role", "group");
  stage.setAttribute("aria-label", t("方向键平移，加减键缩放，Home 键全览",
    "Arrow keys pan, plus and minus zoom, Home resets"));
  stage.setAttribute("aria-keyshortcuts", "ArrowLeft ArrowRight ArrowUp ArrowDown - = Home");
  const paper = el("div", "spatial-paper");
  paper.setAttribute("aria-hidden", "true");
  const pins = el("div", "spatial-pins");
  const empty = el("span", "spatial-empty", t("此范围没有符合筛选的目标", "No matching targets in this area"));
  stage.append(paper, pins, empty);

  const tools = el("div", "spatial-tools");
  const level = el("span", "spatial-level");
  const out = button("−", () => zoom(state.zoom / 2));
  const more = button("+", () => zoom(state.zoom * 2));
  out.setAttribute("aria-label", t("缩小", "Zoom out"));
  more.setAttribute("aria-label", t("放大", "Zoom in"));
  const home = button(t("全览", "Overview"), () => zoom(1));
  const center = button(t("定位所选", "Find selection"), () => {
    const target = selected();
    if (!target) return;
    state.center_x = target.x;
    state.center_y = target.y;
    state.page = 0;
    draw(true);
  });
  tools.append(out, level, more, home, center);
  map.append(tools, stage, el("p", "spatial-hint", t(
    "圆圈数字是地点数。可拖动或用方向键平移，选中标记后查看同点物品。",
    "Numbers count sites. Drag or use arrow keys to pan. Select a marker to see items at the same site.",
  )));

  const panel = el("section", "spatial-panel");
  const summary = el("h3", "spatial-summary");
  summary.setAttribute("aria-live", "polite");
  const selection = el("p", "spatial-selection");
  selection.setAttribute("aria-live", "polite");
  const list = el("ol", "spatial-sites");
  const pager = el("div", "spatial-pages");
  const pageLabel = el("span", "");
  const previous = button(t("上一页", "Previous"), () => turn(-1));
  const next = button(t("下一页", "Next"), () => turn(1));
  pager.append(previous, pageLabel, next);
  panel.append(summary, selection, list, pager);
  layout.append(map, panel);

  const choices = Array.from(routes.values());
  const filters = el("div", "spatial-filters");
  const types = itemTypes.filter(type => choices.some(row => row.entity_type === type));
  const methods = (["pickup", "chest"] as const).filter(method => choices.some(row => row.method === method));
  const scopes = itemScopes.filter(scope => choices.some(row => row.scope === scope));
  state.entity_type = types.find(type => type === state.entity_type);
  state.method = methods.find(method => method === state.method);
  state.scope = scopes.find(scope => scope === state.scope);
  let allowed = new Set<string>();
  function filterRoutes() {
    allowed = new Set(choices.filter(row => (!state.entity_type || row.entity_type === state.entity_type)
      && (!state.method || row.method === state.method) && (!state.scope || row.scope === state.scope))
      .map(row => row.route_id));
  }
  function selected() {
    const target = state.selected_marker_id && index.locate(space, state.selected_marker_id);
    return target && allowed.has(target.route_id) ? target : null;
  }
  function refilter() {
    filterRoutes();
    if (!selected()) state.selected_marker_id = undefined;
    state.page = 0;
    draw(true);
  }
  const incoming = options.selectedMarkerId && index.locate(space, options.selectedMarkerId);
  if (incoming && routes.has(incoming.route_id) && incoming.marker_id !== state.selected_marker_id) {
    state.selected_marker_id = incoming.marker_id;
    state.center_x = incoming.x;
    state.center_y = incoming.y;
    state.zoom = Math.max(4, state.zoom);
    state.page = 0;
    state.entity_type = state.method = state.scope = undefined;
  }
  filterRoutes();
  if (!selected()) state.selected_marker_id = undefined;
  filters.append(
    filter(t("所有物品类型", "All item types"), types, entryTypeLabel, state.entity_type, value => {
      state.entity_type = value;
      refilter();
    }),
    filter(t("所有获取方式", "All methods"), methods, methodLabel, state.method, value => {
      state.method = value;
      refilter();
    }),
    filter(t("本篇与扩展", "All editions"), scopes, scopeLabel, state.scope, value => {
      state.scope = value;
      refilter();
    }),
  );
  root.append(heading, filters, layout);
  host.append(root);

  let disposed = false;
  let pages = 1;
  let view: SpatialViewport;
  function turn(delta: number) {
    const page = clamp(state.page + delta, 0, pages - 1);
    if (page === state.page) return;
    state.page = page;
    draw(true);
    list.scrollTop = 0;
  }
  function choose(target: SpatialTarget, read: boolean) {
    if (disposed || root.parentElement !== host) return;
    state.selected_marker_id = target.marker_id;
    state.page = 0;
    draw(true);
    list.scrollTop = 0;
    if (read && !disposed) onOpen(target);
  }
  function zoom(value: number, horizontal = .5, vertical = .5) {
    const nextZoom = clamp(value, 1, MAX_ZOOM);
    const change = 1 - state.zoom / nextZoom;
    if (!change) return;
    state.center_x += (horizontal - .5) * (view.right - view.left) * change;
    state.center_y += (vertical - .5) * (view.bottom - view.top) * change;
    state.zoom = nextZoom;
    state.page = 0;
    draw(true);
  }
  function draw(notify = false) {
    if (disposed || root.parentElement !== host) return;
    const focus = document.activeElement;
    const focusKey = focus instanceof HTMLElement && root.contains(focus) ? focus.dataset.spatialKey : undefined;
    view = viewport(space, state, stage);
    const result = index.query(view, allowed);
    const px = view.width_px / (view.right - view.left), py = view.height_px / (view.bottom - view.top);
    paper.style.left = 24 - view.left * px + "px";
    paper.style.top = 24 - view.top * py + "px";
    paper.style.width = space.width * px + "px";
    paper.style.height = space.height * py + "px";
    const fragment = document.createDocumentFragment();
    for (const cluster of result.clusters) {
      const target = cluster.anchor;
      const sites = cluster.sites.length;
      const text = sites > 1 ? String(Math.min(99, sites)) + (sites > 99 ? "+" : "") : "◆";
      const pin = button(text, () => choose(target, false), "spatial-pin");
      const label = [title(routes.get(target.route_id)!), siteCount(sites), itemCount(cluster.item_count)].join(" · ");
      pin.title = label;
      pin.setAttribute("aria-label", label);
      pin.setAttribute("aria-pressed", String(target === result.selected));
      pin.dataset.spatialKey = "pin/" + target.marker_id;
      pin.style.left = 24 + (target.x - view.left) * px + "px";
      pin.style.top = 24 + (target.y - view.top) * py + "px";
      pin.tabIndex = fragment.childElementCount ? -1 : 0;
      fragment.append(pin);
    }
    pins.replaceChildren(fragment);
    empty.hidden = result.target_count > 0;
    stage.classList.toggle("can-pan", state.zoom > 1);
    level.textContent = state.zoom + "×";
    out.setAttribute("aria-disabled", String(state.zoom === 1));
    more.setAttribute("aria-disabled", String(state.zoom === MAX_ZOOM));
    center.setAttribute("aria-disabled", String(!state.selected_marker_id));
    pages = Math.max(1, Math.ceil(result.target_count / PAGE));
    state.page = Math.min(pages - 1, state.page);
    summary.textContent = siteCount(result.site_count) + " · " + itemCount(result.item_ids.length);
    const chosen = selected();
    selection.hidden = !chosen;
    selection.textContent = chosen ? t("已选 ", "Selected ") + title(routes.get(chosen.route_id)!)
      + (result.selected ? "" : t(" · 视野外", " · Outside view")) : "";
    renderList(list, result, routes, state.page, choose);
    pager.hidden = pages === 1;
    previous.setAttribute("aria-disabled", String(!state.page));
    next.setAttribute("aria-disabled", String(state.page === pages - 1));
    pageLabel.textContent = state.page + 1 + " / " + pages;
    if (focusKey) {
      const current = Array.from(root.querySelectorAll<HTMLElement>("[data-spatial-key]"))
        .find(button => button.dataset.spatialKey === focusKey);
      (current ?? stage).focus({ preventScroll: true });
    } else if (pager.hidden && pager.contains(focus)) stage.focus({ preventScroll: true });
    if (notify) onStateChange?.({ ...state });
  }

  stage.onkeydown = event => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const key = event.key;
    const dx = Number(key === "ArrowRight") - Number(key === "ArrowLeft");
    const dy = Number(key === "ArrowDown") - Number(key === "ArrowUp");
    if (dx || dy) {
      if (pins.contains(event.target as Node)) {
        const buttons = Array.from(pins.querySelectorAll("button"));
        const i = buttons.indexOf(event.target as HTMLButtonElement);
        const next = buttons[(i + dx + dy + buttons.length) % buttons.length]!;
        buttons[i]!.tabIndex = -1;
        next.tabIndex = 0;
        next.focus({ preventScroll: true });
      } else {
        state.center_x += dx * (view.right - view.left) / 4;
        state.center_y += dy * (view.bottom - view.top) / 4;
        state.page = 0;
        draw(true);
      }
    } else if (key === "=" || key === "+") zoom(state.zoom * 2);
    else if (key === "-") zoom(state.zoom / 2);
    else if (key === "Home") zoom(1);
    else return;
    event.preventDefault();
  };
  stage.onwheel = event => {
    if (event.ctrlKey || event.metaKey || !stage.contains(document.activeElement) || !event.deltaY) return;
    if (event.deltaY > 0 ? state.zoom === 1 : state.zoom === MAX_ZOOM) return;
    const rect = stage.getBoundingClientRect();
    event.preventDefault();
    zoom(state.zoom * (event.deltaY < 0 ? 2 : .5),
      clamp((event.clientX - rect.left - 24) / view.width_px, 0, 1),
      clamp((event.clientY - rect.top - 24) / view.height_px, 0, 1));
  };
  let drag: { id: number; x: number; y: number; centerX: number; centerY: number } | undefined;
  stage.onpointerdown = event => {
    if (event.button !== 0 || drag || pins.contains(event.target as Node)) return;
    stage.focus({ preventScroll: true });
    if (state.zoom === 1) return;
    stage.setPointerCapture?.(event.pointerId);
    drag = {
      id: event.pointerId, x: event.clientX, y: event.clientY, centerX: state.center_x, centerY: state.center_y,
    };
    stage.classList.add("is-dragging");
  };
  stage.onpointermove = event => {
    if (!drag || drag.id !== event.pointerId) return;
    state.center_x = drag.centerX + (drag.x - event.clientX) * (view.right - view.left) / view.width_px;
    state.center_y = drag.centerY + (drag.y - event.clientY) * (view.bottom - view.top) / view.height_px;
    state.page = 0;
    draw();
  };
  stage.onlostpointercapture = stage.onpointerup = stage.onpointercancel = event => {
    if (!drag || drag.id !== event.pointerId) return;
    drag = undefined;
    stage.classList.remove("is-dragging");
    if (!disposed && root.parentElement === host) onStateChange?.({ ...state });
  };
  const resize = () => draw();
  const observer = typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : undefined;
  if (observer) observer.observe(stage);
  else window.addEventListener("resize", resize);
  draw();
  return () => {
    disposed = true;
    observer?.disconnect();
    window.removeEventListener("resize", resize);
    root.remove();
  };
}

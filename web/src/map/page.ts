import { ApiClientError, permanentError, type ApiClient } from "../api/client";
import {
  itemScopes, itemTypes, mapMethods, methods, setMapRegions, validMapRegionQuery,
  type MapGraces, type MapPlaces, type MapRoutes, type Method, type RouteClue,
} from "../api/map-routes";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { button, element, textLink as link } from "../dom";
import { acquisitionLocationLabel, methodLabel } from "../entry-detail/acquisition-view";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, isEn, t } from "../i18n";
import { acquisitionHash, entryHash } from "../router";
import { savedToggle, type SavedItem, type SavedLibrary } from "../saved";
import { dropCategory } from "../search/catalog";
import { attachSuggestions } from "../search/suggestions";
import { mountWorldAtlas, type WorldAtlasOptions, type WorldAtlasState } from "./world-atlas";
import { mapLoading } from "./loading";
import { isMapSheetSet, validBasemap } from "./world-tiles";
import { key as pointKey, locateEntry, pinQuery, pointHints, positions, title as pointTitle, typeName, type Landmark } from "./world-points";
import { scopeLabel } from "./labels";
import { showPoints } from "./points";
import { mountRouteDetail } from "./route-detail";
import { clueLookups } from "./clue-lookups";
import type { SpatialViewState } from "./spatial-view";
import "./page.css";
import "./spatial-view.css";

function label(method: Method) {
  if (method === "enemy_drop") return dropCategory();
  if (!isEn() && method === "quest_reward") return "支线奖励";
  if (!isEn() && method === "unknown") return "方式待核实";
  return methodLabel(method);
}
const PAGE_SIZE = 20;
const sharedFilters = ["region", "regions", "entity_type", "scope", "method", "loot"];
const targets = ["place_id", "entity_id", "location", "route_id", "acquisition_id", "grace_id"];
function lootOptions() {
  return {
    compact: t("隐藏常见素材", "Hide common mats"),
    all: t("全部物品类型", "All item types"),
    gear: t("装备与战灰", "Gear & Ashes of War"),
    magic: t("法术与骨灰", "Spells & Spirit Ashes"),
    growth: t("圣杯、槽位与幽影庇佑", "Flasks, slots & blessings"),
    upgrades: t("强化材料", "Upgrades"),
    stones: t("锻造石与失色锻造石", "Smithing stones"),
    gloveworts: t("墓地与灵依铃兰", "Gloveworts"),
    tears: t("灵药露滴", "Crystal tears"),
    fragments: t("地图碎片", "Map fragments"),
    cookbooks: t("制作笔记", "Cookbooks"),
    bearings: t("铃珠", "Bell bearings"),
    common: t("常见制作素材", "Common materials"),
  };
}

interface State {
  key: string;
  build?: string;
  cursors: string[];
  focus?: string;
  detailLink?: string;
  reading?: string;
  y?: number;
  world?: WorldAtlasState;
  jump?: "region" | "world";
  spatial?: SpatialViewState;
  openRoutes?: string[];
  filtersOpen?: boolean;
  filterIndex?: number;
  full?: boolean;
  panelY?: number;
  matchCount?: number;
  savedPage?: number;
  onlyVisible?: boolean;
  listY?: number;
  linkY?: number;
}
export interface MapOptions {
  api: ApiClient;
  library?: SavedLibrary;
  query: URLSearchParams;
  navigate: (hash: string, jump?: "region" | "world" | "filters") => void;
  markersAvailable?: boolean;
  openItem?: (hash: string, acquisitionId: string, buildId: string) => void;
  read: () => State | undefined;
  write: (state: State) => void;
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, css?: string) {
  return element(tag, css, text);
}
function filterMenu(label: string, all?: string) {
  const menu = element("select", "text-select");
  menu.ariaLabel = label;
  if (all) menu.add(new Option(all, ""));
  return menu;
}
function mapHash(params: URLSearchParams) {
  return "#/map" + (params.size ? "?" + params : "");
}
function primary(item: { name: string; name_en?: string | null }) {
  return displayEntryNames(item.name, item.name_en).primary;
}
function keep(query: URLSearchParams, ...fields: string[]) {
  const params = new URLSearchParams();
  for (const key of fields) {
    const value = query.get(key)?.trim();
    if (value) params.set(key, value);
  }
  return params;
}

function placeName(row: Pick<RouteClue, "location" | "location_zh" | "region" | "region_zh">) {
  const location = (isEn() ? row.location || row.location_zh : row.location_zh || row.location)?.trim();
  const region = (isEn() ? row.region || row.region_zh : row.region_zh || row.region)?.trim();
  return { region, location };
}
function locationText(row: RouteClue) {
  if (row.source_kind === "acquisition") return acquisitionLocationLabel(row);
  let { location } = placeName(row);
  if (!location) return "";
  for (const prefix of [row.region, row.region_zh]) {
    if (prefix && location.startsWith(prefix + " :: ")) location = location.slice(prefix.length + 4);
  }
  for (const prefix of [row.name, row.name_en]) {
    if (prefix && location.startsWith(prefix + " - ")) location = location.slice(prefix.length + 3);
  }
  return location;
}

function clueLink(row: RouteClue, build: string, text: string) {
  const member = row.member_id ?? row.entity_id;
  const el = link(row.acquisition_id ? acquisitionHash(member, row.acquisition_id, build) : entryHash(member), text);
  el.dataset.build = build;
  if (row.acquisition_id) el.dataset.acquisitionId = row.acquisition_id;
  el.dataset.routeKey = row.route_id;
  return el;
}

function distanceLabel(min: number, max = min) {
  const range = min === max ? String(min) : min + "–" + max;
  return t(`直线约 ${range} 米`, `≈ ${range} m in a straight line`);
}

async function previewPin(
  api: ApiClient, panel: HTMLElement, point: Landmark, filters: URLSearchParams, build: string,
  signal: AbortSignal, saved?: State, returning?: AbortSignal,
) {
  const params = pinQuery(point, filters);
  params.set("group_by", "article");
  params.set("limit", "3");
  if (!point.grace_id) params.set("offers", "distinct");
  let page: MapRoutes;
  try {
    page = await api.mapPage("routes", params, signal);
  } catch {
    // The marker's explicit link remains available if its preview fails.
    return;
  }
  if (signal.aborted || !panel.isConnected || api.datasetId !== "eldenring"
    || page.dataset_id !== "eldenring" || page.build_id !== build || !page.items.length) return;
  const list = node("ul", undefined, "world-preview");
  list.ariaLabel = point.grace_id ? t("附近物品", "Nearby items") : t("相关物品", "Related items");
  let restore: HTMLAnchorElement | undefined;
  for (const row of page.items) {
    const ref = row.grace_refs?.find(site => site.id === point.grace_id);
    if (point.grace_id ? !ref : row.place_id !== point.entity_id) return;
    const item = node("li");
    const entry = link(entryHash(row.entity_id), primary(row));
    entry.dataset.routeKey = "preview/" + pointKey(point) + "/" + row.entity_id;
    if (entry.dataset.routeKey === saved?.focus && saved.build === build) restore = entry;
    item.append(entry, node("small", ref ? distanceLabel(Math.min(...ref.distances_m)) : entryTypeLabel(row.entity_type)));
    list.append(item);
  }
  panel.append(list);
  if (restore && !returning?.aborted && (document.activeElement === document.body
    || returning && saved?.full && panel.parentElement?.querySelector(".world-viewport") === document.activeElement)) {
    panel.scrollTop = saved?.panelY ?? 0;
    restore.focus({ preventScroll: true });
  }
}

function graceLink(id: string, name: string, query: URLSearchParams) {
  const next = keep(query, ...sharedFilters, "within_m");
  next.set("grace_id", id);
  const nearby = link(mapHash(next), name, "text-link map-grace-link");
  nearby.dataset.routeKey = "grace/" + id;
  return nearby;
}

function guideText(row: RouteClue, query: URLSearchParams) {
  const text = node("span", undefined, "map-guide-hint");
  text.lang = "zh";
  const hint = row.method === "author_guide" ? row.guide_hint_zh!.replace(/^作者说明 · /, "") : row.guide_hint_zh!;
  const name = row.location;
  if (!name || query.get("location") === name || !hint.includes(name)) {
    text.textContent = hint;
    return text;
  }
  const at = hint.indexOf(name);
  const near = link(mapHash(new URLSearchParams({ location: name })), name);
  near.dataset.routeKey = "location/" + row.route_id;
  near.ariaLabel = t(`查看指引中地名为「${name}」的物品`, `Items with the location label “${name}”`);
  text.append(hint.slice(0, at), near, hint.slice(at + name.length));
  return text;
}

function pendingMenu(row: RouteClue) {
  return row.method === "merchant" && row.acquisition_id?.startsWith("er-ap:") && row.precision === "unknown"
    && !row.region && !row.location && !row.has_conditions && !row.source_entity_id && !row.grace_refs?.length;
}

function clueRow(row: RouteClue, build: string, options: MapOptions, signal: AbortSignal, restored?: string[]) {
  const info = node("li", undefined, "map-clue");
  info.append(node("strong", pendingMenu(row) ? t("待核菜单", "Unverified menu") : row.guide_source && row.method === "unknown"
    ? t("游戏内指引", "In-game guide") : row.via_dialogue || row.method === "enemy_drop" ? methodLabel(row.method, row) : label(row.method)));
  const { region } = placeName(row);
  const place = locationText(row);
  const selectedGrace = options.query.get("grace_id");
  const references = row.grace_refs ?? [];
  const selected = references.find(ref => ref.id === selectedGrace);
  const where = node("div", undefined, "map-clue__where");
  function scope(field: "region" | "place_id", value: string, text: string) {
    if (options.query.size === 1 && options.query.get(field) === value) return node("span", text, "map-current");
    const target = link(mapHash(new URLSearchParams({ [field]: value })), text);
    target.dataset.routeKey = (field === "region" ? "region/" : "place/") + row.route_id;
    return target;
  }
  let locationTextNode: HTMLElement | undefined;
  if (region && row.region) {
    where.append(scope("region", row.region, region));
    if (row.region_status === "derived") where.append(node("small", t("地区推定", "Inferred region")));
    if (row.region_status === "unconfirmed") where.append(node("small", t("地区待核实", "Unconfirmed region")));
  }
  if (row.guide_hint_zh) {
    where.append(guideText(row, options.query));
  } else if (row.place_id && place) {
    where.append(scope("place_id", row.place_id, place));
  } else if (!selected && references.length < 3 && place && place !== region) {
    locationTextNode = node("span", place);
    where.append(locationTextNode);
  }
  if (selected) {
    const distance = distanceLabel(Math.min(...selected.distances_m), Math.max(...selected.distances_m));
    where.append(node("small", distance, "map-grace-distance"));
  } else if (references.length) {
    const folded = references.length > 2;
    const refs = folded ? node("details", undefined, "map-other-graces") : where;
    if (folded) {
      refs.dataset.routeId = "graces/" + row.route_id;
      refs.append(node("summary", t("赐福参照", "Nearby Sites of Grace")));
      where.append(refs);
    }
    for (const ref of references) {
      const name = primary(ref);
      const title = folded ? name + " · " + distanceLabel(Math.min(...ref.distances_m), Math.max(...ref.distances_m))
        : t(`查看「${name}」附近`, `Near ${name}`);
      const nearby = graceLink(ref.id, title, options.query);
      nearby.dataset.routeKey += "/" + row.route_id;
      if (locationTextNode && references.length === 1 && (place === name + "附近" || place === name + "周边"
        || place === "Near " + name || place === "Around " + name)) {
        nearby.ariaLabel = title;
        nearby.textContent = place;
        locationTextNode.replaceWith(nearby);
      } else refs.append(nearby);
    }
  }
  if (!where.childElementCount) where.append(node("span", t("未标注地点", "Location unknown"), "muted"));
  info.append(where);
  const detail = row.source_kind === "place_link" ? t("地点关联", "Place reference") : t("来源", "Source");
  const source = clueLink(row, build, detail);
  source.ariaLabel = detail + " · " + primary(row);
  info.append(source);
  if (row.acquisition_id) {
    const host = node("div", undefined, "map-clue__detail");
    info.append(host);
    mountRouteDetail(host, row, build, options.api, signal, restored);
    const panel = host.querySelector("details");
    if (panel) panel.dataset.routeId = row.route_id;
  }
  return info;
}

function routeList(data: Pick<MapRoutes, "items" | "build_id" | "article_route_totals">, filter: URLSearchParams, options: MapOptions, signal: AbortSignal,
  restored?: string[], saveItem?: (row: RouteClue) => HTMLElement) {
  const list = node("ul", undefined, "map-clues");
  const groups = new Map<string, RouteClue[]>();
  for (const row of data.items) {
    if (!groups.has(row.entity_id)) groups.set(row.entity_id, []);
    groups.get(row.entity_id)!.push(row);
  }
  const thumbnails = [];
  for (const [id, rows] of groups) {
    const first = rows[0]!;
    const title = primary(first);
    const item = node("li");
    const entry = link(entryHash(id), title, "map-clues__item");
    entry.dataset.routeKey = id;
    const caption = node("span", title);
    caption.append(node("small", entryTypeLabel(first.entity_type) + (first.guide_source ? "" : " · " + scopeLabel(first.scope))));
    entry.replaceChildren(caption);
    thumbnails.push({ entityId: id, host: entry, label: title });
    const more = node("ul");
    const pending = [];
    for (const clue of rows) {
      const card = clueRow(clue, data.build_id, options, signal, restored);
      if (pendingMenu(clue)) pending.push(card);
      else more.append(card);
    }
    if (pending.length > 1) {
      const host = node("li");
      const disclosure = node("details", undefined, "map-pending-menus");
      disclosure.dataset.routeId = "menus/" + id;
      const records = node("ul");
      records.append(...pending);
      disclosure.append(node("summary", t("商人与地点待确认", "Merchant and location unconfirmed")), records);
      host.append(disclosure);
      more.append(host);
    } else more.append(...pending);
    const titleCell = node("div", undefined, "map-item-heading");
    titleCell.append(entry);
    const total = data.article_route_totals?.[id] ?? 0;
    if (total > 1) {
      const itemQuery = new URLSearchParams(filter);
      itemQuery.set("entity_id", id);
      const all = link(mapHash(itemQuery), t("查看全部线索", "View all clues"), "text-link map-item-all");
      all.dataset.routeKey = "all/" + id;
      all.ariaLabel = title + " · " + all.textContent;
      titleCell.append(all);
    }
    if (saveItem) {
      const control = saveItem(first);
      const toggle = control.querySelector("button");
      if (toggle) toggle.title = toggle.getAttribute("aria-label") ?? "";
      titleCell.append(control);
    }
    item.append(titleCell, more);
    list.append(item);
  }
  hydrateEntryThumbnails(thumbnails, options.api, signal, data.build_id);
  return list;
}

function graceList(data: MapGraces, query: URLSearchParams) {
  const list = node("ul", undefined, "map-places map-graces");
  for (const group of data.items) {
    const row = node("li");
    const nearby = graceLink(group.id, primary(group), query);
    const summary = methods.filter(method => group.methods[method]).map(label);
    row.append(nearby,
      node("small", [distanceLabel(group.distance_min_m, group.distance_max_m), ...summary].join(" · ")));
    if (group.identity === "text") row.append(node("small", t("按赐福名称归组，位置待核实", "Grouped by name. Site unconfirmed.")));
    list.append(row);
  }
  return list;
}

function placesList(data: MapPlaces, query: URLSearchParams) {
  const list = node("ul", undefined, "map-places");
  for (const place of data.items) {
    const row = node("li");
    const name = primary(place);
    const params = keep(query, ...sharedFilters);
    params.set("place_id", place.id);
    const target = link(mapHash(params), name);
    target.dataset.routeKey = place.id;
    const region = isEn() ? place.region : place.region_zh || place.region;
    const summary = methods.filter(method => place.methods[method]).map(label);
    row.append(target, node("small", [region, ...summary].filter(Boolean).join(" · ")));
    list.append(row);
  }
  return list;
}

export function mountMap(host: HTMLElement, options: MapOptions) {
  const { api, query, navigate, read, write, library } = options;
  const owner = api.datasetId;
  const shelf = owner === "eldenring" && library && query.size === 1 ? query.get("saved") : null;
  const savedMode = shelf === "all" ? "saved" : shelf === "pending" ? "pending" : undefined;
  const english = isEn();
  const guide = owner === "convergence" || owner === "the-hollow-throne";
  const byName = owner === "convergence";
  const mode = query.get("view") === "places" ? "places" : query.get("view") === "graces" ? "graces" : "routes";
  const places = mode === "places";
  const graces = mode === "graces";
  const filter = keep(query, "q", ...sharedFilters, ...(mode === "routes" ? targets : []));
  const graceId = filter.get("grace_id");
  if (graceId && query.has("within_m")) filter.set("within_m", query.get("within_m")!);
  // Only broad exploration is compact by default. A direct lookup must never
  // inherit a hidden exclusion from the previous view.
  const compact = !savedMode && owner === "eldenring" && mode === "routes"
    && !["loot", "q", "entity_type", "method", ...targets].some(field => filter.has(field));
  const overviewFirst = compact && !filter.size;
  const apiFilter = new URLSearchParams(filter);
  if (compact) apiFilter.set("loot", "compact");
  const selectedRegions = filter.get("regions")?.split("|") ?? [];
  const validRegions = validMapRegionQuery(query, mode);
  const multiRegion = selectedRegions.length > 1;
  const regionCount = t(`已选 ${selectedRegions.length} 个地区`, `${selectedRegions.length} regions selected`);
  const radius = /^(?:[1-9]\d{0,3}|10000)$/.test(query.get("within_m") ?? "") ? query.get("within_m") : null;
  const pendingDistance = graces ? radius : null;
  const canGroup = !savedMode && mode === "routes" && !["entity_id", "route_id", "acquisition_id"].some(field => filter.has(field));
  const grouped = canGroup && query.get("list") !== "clues";
  const key = [owner, savedMode ?? mode, String(filter), grouped ? "article" : "all", pendingDistance].join("/");
  const retainView = (params: URLSearchParams) => {
    if (canGroup && !grouped) params.set("list", "clues");
    return mapHash(params);
  };
  const pendingRoute = ".map-route-detail[open] .map-route-detail__body:is(:empty,[aria-busy])";
  const previous = read();
  const saved = previous?.key === key && Array.isArray(previous.cursors)
    && previous.cursors.every(item => typeof item === "string" && item.length <= 2048) ? previous : undefined;
  // A new search should frame its results, even after exploring a distant part of the map.
  const carry = previous?.key === "" && previous.jump ? previous : undefined;
  const editing = saved ?? (previous?.key === "" ? previous : undefined);
  let active: State = {
    key, cursors: saved?.cursors ?? [], build: saved?.build ?? carry?.build,
    world: saved?.world ?? carry?.world, spatial: saved?.spatial, onlyVisible: saved?.onlyVisible,
    filtersOpen: editing?.filtersOpen, filterIndex: editing?.filterIndex,
  };
  const session = new AbortController();
  let request: AbortController | undefined;
  const shell = node("div", undefined, "wiki-map");
  const nav = node("nav");
  nav.ariaLabel = t("地点查询方式", "Location lookup");
  const other = keep(filter, ...sharedFilters);
  const routes = link(mapHash(other), t("世界地图", "World map"));
  other.set("view", "places");
  const locations = link(mapHash(other), t("按地点浏览", "Browse places"));
  other.set("view", "graces");
  if (filter.has("within_m")) other.set("within_m", filter.get("within_m")!);
  const nearby = link(mapHash(other), t("赐福附近", "Near a Site of Grace"));
  (graces || graceId ? nearby : places ? locations : routes).ariaCurrent = "page";
  nav.append(routes, locations, nearby);
  const form = node("form", undefined, "map-filter");
  form.role = "search";
  const text = node("input");
  text.type = "search";
  text.maxLength = 120;
  text.autocomplete = "off";
  text.ariaLabel = text.placeholder = guide ? t("物品或获取说明", "Items or instructions")
    : graces ? t("赐福名称", "Grace name")
    : places ? t("地点名称", "Place name") : t("物品或地名", "Item or place");
  text.value = filter.get("q") ?? "";
  const method = filterMenu(t("获取方式", "Acquisition method"), t("全部获取方式", "All methods"));
  for (const key of mapMethods(owner)) method.append(new Option(label(key), key));
  method.value = filter.get("method") ?? "";
  const type = filterMenu(t("物品类型", "Item type"), owner === "eldenring" ? undefined : t("全部物品类型", "All item types"));
  if (owner === "eldenring") {
    for (const [key, label] of Object.entries(lootOptions())) type.append(new Option(label, "loot:" + key));
  }
  for (const key of itemTypes) type.append(new Option(entryTypeLabel(key), key));
  type.value = filter.get("entity_type") ?? (owner === "eldenring" ? "loot:" + (apiFilter.get("loot") ?? "all") : "");
  const edition = filterMenu(t("物品归属", "Item scope"), t("本篇与 DLC", "All content"));
  for (const key of itemScopes) edition.append(new Option(scopeLabel(key), key));
  edition.value = filter.get("scope") === "all" ? "" : filter.get("scope") ?? "";
  const region = filterMenu(t("地区", "Region"));
  const location = filterMenu(t("指引中的地名", "Location label in the guide"));
  const distance = filterMenu(t("距赐福的直线距离", "Straight-line distance to the Site of Grace"));
  distance.classList.add("map-distance");
  const menus = [region, type, edition, method, location, distance];
  const groupOption = "|selected|";
  const fillPlaces = (key: "region" | "location", rows: MapRoutes["regions"] | MapRoutes["text_locations"] = []) => {
    const selected = filter.get(key) ?? "";
    const grouped = key === "region" && multiRegion;
    const menu = key === "region" ? region : location;
    const all = key === "region" ? t("全部地区", "All regions") : t("全部指引地名", "All location labels");
    menu.replaceChildren(new Option(all, ""));
    if (grouped) menu.add(new Option(regionCount, groupOption));
    for (const row of rows) {
      const value = key === "region" && "id" in row ? row.id : row.name;
      menu.add(new Option(isEn() ? value : row.name, value));
    }
    menu.value = selected;
    if (selected && menu.selectedIndex < 0) menu.add(new Option(selected, selected, false, true));
    if (grouped) menu.value = groupOption;
  };
  fillPlaces("region");
  const submit = node("button", t("查找", "Search"), "button button--primary");
  submit.type = "submit";
  const fields = [...menus, text, submit];
  const reset = link(mode === "routes" ? "#/map" : "#/map?view=" + mode, t("重置", "Reset"));
  reset.dataset.routeKey = "reset";
  if (savedMode) {
    const all = link("#/map?saved=all", t("全部收藏", "All saved"));
    const pending = link("#/map?saved=pending", t("待收集", "Wanted"));
    routes.removeAttribute("aria-current");
    (savedMode === "pending" ? pending : all).ariaCurrent = "page";
    nav.replaceChildren(routes, all, pending);
  }
  for (const target of nav.querySelectorAll("a")) target.dataset.routeKey = target.hash;
  if (guide) {
    form.classList.add("map-filter--guide");
    form.append(text);
    if (byName) {
      fillPlaces("location");
      form.append(location);
    }
    form.append(type);
    if (byName) form.append(method);
    form.append(submit, reset);
  } else {
    const count = [region, edition, method].filter(select => select.value).length
      + Number(!compact && !!type.value && type.value !== "loot:all");
    const filters = button(t("筛选", "Filters") + (count ? " " + count : ""), () => {
      const open = form.classList.toggle("map-filter--open");
      filters.ariaExpanded = String(open);
      active = { ...active, filtersOpen: open, filterIndex: undefined, focus: filters.dataset.routeKey };
      write(active);
    }, "map-filter-more button button--quiet");
    form.onkeydown = e => {
      if (e.key !== "Escape" || e.defaultPrevented || !active.filtersOpen || e.target === text) return;
      e.preventDefault();
      filters.click();
      filters.focus({ preventScroll: true });
    };
    filters.dataset.routeKey = "filters";
    const expanded = !!active.filtersOpen;
    form.classList.toggle("map-filter--open", expanded);
    filters.ariaExpanded = String(expanded);
    const search = node("div", undefined, "map-search");
    text.name = "query";
    search.append(text);
    form.append(search, region, type, edition, method, submit, filters, reset);
  }
  const apply = (event?: Event) => {
    if (!validRegions && (event?.currentTarget !== region || region.value === groupOption)) {
      result.querySelector("a")?.focus();
      return;
    }
    const next = keep(filter, ...targets, "within_m");
    const term = text.value.trim();
    const newSearch = term !== (filter.get("q") ?? "");
    if (!graceId && newSearch) {
      for (const target of targets) next.delete(target);
    }
    if (byName) {
      if (location.value) next.set("location", location.value);
      else next.delete("location");
    }
    if (pendingDistance) next.set("within_m", pendingDistance);
    if (mode !== "routes") next.set("view", mode);
    if (term) next.set("q", term);
    if (method.value) next.set("method", method.value);
    if (type.value.startsWith("loot:")) {
      const view = type.value.slice(5);
      const chosen = event?.currentTarget === type || filter.has("loot");
      if (chosen && !(view === "compact" && newSearch)) next.set("loot", view);
    } else if (type.value) next.set("entity_type", type.value);
    if (edition.value) next.set("scope", edition.value);
    if (region.value === groupOption) setMapRegions(next, selectedRegions);
    else if (region.value) next.set("region", region.value);
    if (event?.currentTarget === distance) {
      if (distance.value) next.set("within_m", distance.value);
      else next.delete("within_m");
    }
    const href = retainView(next);
    if (!event && href === window.location.hash && !active.cursors.length) {
      text.value = term;
      if (!result.ariaBusy && result.querySelector(":scope > button")) void load([], false, true);
      return;
    }
    const control = event?.currentTarget ?? document.activeElement;
    const filterIndex = fields.findIndex(field => field === control);
    if (filterIndex >= 0) {
      write({ ...active, filterIndex, focus: undefined });
      navigate(href, "filters");
    } else navigate(href);
  };
  form.onsubmit = e => { e.preventDefault(); apply(); };
  for (const menu of menus) menu.onchange = apply;
  const scope = node("div", undefined, "map-scope");
  const points = node("div", undefined, "map-points");
  const result = node("section", undefined, "map-results");
  result.tabIndex = -1;
  result.ariaLabel = places ? t("地点", "Places")
    : graces ? t("赐福参照", "Sites of Grace") : t("获取方式", "How to obtain");
  const world = node("div", undefined, "map-overview");
  const rail = node("div", undefined, "map-rail");
  const resultsOnMap = node("section", undefined, "map-matches");
  const drawWorld = !guide;
  const loadingStatus = drawWorld ? mapLoading(host) : undefined;
  const browse = node("div", undefined, "map-browse");
  if (drawWorld) {
    shell.classList.add("has-atlas");
    rail.append(resultsOnMap, result);
    browse.append(world, rail);
  } else browse.append(world, result);
  if (guide) {
    const title = byName ? t("游戏内获取指引", "In-game acquisition guide") : t("作者获取指引", "Author’s acquisition guide");
    shell.append(node("h1", title, "map-guide-title"));
    if (isEn()) shell.append(node("p", "Instructions are in Chinese.", "muted"));
  } else {
    shell.append(nav);
    if (graceId || graces) shell.append(node("p", t("赐福仅供定位。直线距离不计绕路、楼层和高低差。",
      "Sites of Grace are reference points. Straight-line distances may differ from walking routes or cross floors."), "muted"));
  }
  if (!savedMode) shell.append(form);
  shell.append(scope, points, browse);
  host.replaceChildren(shell);
  function restoreFilter() {
    if (document.activeElement === document.body && Number.isInteger(active.filterIndex) && !saved?.focus && !saved?.reading) {
      fields[active.filterIndex!]?.focus({ preventScroll: true });
    }
  }
  restoreFilter();

  // Aborting a rendered route removes its expanded details. Retire it only at replacement.
  let rows: AbortController | undefined;
  let refreshLocations: (() => void) | undefined;
  const clearResults = () => {
    rows?.abort();
    rows = undefined;
    refreshLocations = undefined;
    result.replaceChildren();
  };
  const offerRetry = (label: string, retry: () => void) => {
    const action = button(label, retry);
    result.append(action);
    if (document.activeElement === result) action.focus({ preventScroll: true });
  };
  const state = (message: string, retry?: () => void) => {
    clearResults();
    result.append(node("p", message));
    if (retry) offerRetry(t("重试", "Retry"), retry);
  };
  const showResults = (collapseMap = false) => {
    if (collapseMap) world.querySelector<HTMLButtonElement>(".world-full .world-expand")?.click();
    result.focus({ preventScroll: true });
    if (!collapseMap && rail.scrollHeight > rail.clientHeight) {
      // Paging inside the rail must not move the map or the page above it.
      rail.scrollTop += result.getBoundingClientRect().top - rail.getBoundingClientRect().top;
    } else result.scrollIntoView?.({ block: "start", behavior: "instant" });
  };
  const shown = (data: MapRoutes | MapPlaces | MapGraces, signal: AbortSignal) => {
    scope.replaceChildren();
    if (savedMode) {
      const jump = button(t("查看收藏获取线索", "View saved clues"), () => showResults(true), "text-link map-item-all");
      const back = link("#/saved", t("我的收藏", "My saves"));
      back.dataset.routeKey = "saved";
      scope.append(jump, back);
      return;
    }
    if (pendingDistance) scope.append(node("p", t(
      `当前列表不限距离。选择赐福后，按直线 ${pendingDistance} 米筛选。`,
      `The current list includes all distances. Choose a Site of Grace to filter within ${pendingDistance} m.`,
    )));
    if ("regions" in data && graceId) {
      const ref = data.items[0]?.grace_refs?.find(item => item.id === graceId);
      const title = node("strong", t("当前赐福附近", "Near the selected Site of Grace"));
      scope.append(title);
      const identify = (site: NonNullable<typeof ref>) => {
        const name = primary(site);
        title.textContent = t(`「${name}」附近`, `Near ${name}`);
        if (site.identity === "entity" && site.entity_id) title.after(link(entryHash(site.entity_id), t("赐福词条", "Site entry")));
        if (site.identity === "text") title.after(node("small", t("按名称归组", "Grouped by name")));
      };
      if (ref) identify(ref);
      distance.replaceChildren(new Option(t("不限距离", "Any distance"), ""));
      const current = filter.get("within_m") ?? "";
      const steps = new Set([25, 50, 100, 250, 500, 1000]);
      if (current && Number.isSafeInteger(+current) && +current >= 1 && +current <= 10000) steps.add(+current);
      for (const m of [...steps].sort((a, b) => a - b)) {
        distance.append(new Option(t(`直线 ${m} 米内`, `Within ${m} m`), String(m)));
      }
      distance.value = current;
      scope.append(distance);
      restoreFilter();
      scope.append(link(nearby.hash, t("换一处赐福", "Change Site of Grace")));
      if (!data.total && current) {
        const wider = new URLSearchParams(filter);
        wider.delete("within_m");
        wider.set("limit", "1");
        void api.mapPage("routes", wider, signal).then(unbounded => {
          if (signal.aborted || api.datasetId !== owner || unbounded.dataset_id !== owner
            || unbounded.build_id !== data.build_id || !scope.contains(title)) return;
          const closest = unbounded.items[0]?.grace_refs?.find(item => item.id === graceId);
          if (!closest) return;
          identify(closest);
          const meters = Math.min(...closest.distances_m);
          if (!(meters > Number(current) && meters <= 10000)) return;
          const next = new URLSearchParams(filter);
          next.set("within_m", String(meters));
          result.append(link(retainView(next), t(
            `最近的匹配线索距赐福约 ${meters} 米，扩大到该距离`,
            `Nearest match is about ${meters} m away. Expand to this distance`,
          )));
        }).catch(() => { /* The manual radius selector remains available. */ });
      }
    } else if ("regions" in data && (filter.has("route_id") || filter.has("acquisition_id"))) {
      const item = data.items[0];
      if (item) {
        if (!guide) scope.append(node("strong", primary(item)));
        scope.append(link(mapHash(new URLSearchParams({ entity_id: item.entity_id })), t("该物品的全部线索", "All clues for this item")));
      }
    } else if ("regions" in data && filter.has("place_id")) {
      const location = data.items[0] && placeName(data.items[0]).location;
      if (location) scope.append(link(entryHash(filter.get("place_id")!), location));
      scope.append(link("#/map?view=places", t("选择其他地点", "Change place")));
    }
    if ("regions" in data && filter.has("entity_id") && !filter.has("acquisition_id") && !filter.has("route_id")) {
      const entry = data.items[0];
      if (!guide && entry) scope.append(link(entryHash(entry.entity_id), primary(entry)));
      const all = new URLSearchParams(filter);
      all.delete("entity_id");
      scope.append(link(mapHash(all), t("查看全部物品", "All items")));
    }
  };
  const selectRegions = (ids: string[]) => {
    const next = new URLSearchParams(filter);
    next.delete("region");
    next.delete("regions");
    if (ids.length) setMapRegions(next, ids);
    if (mode !== "routes") next.set("view", mode);
    if (pendingDistance) next.set("within_m", pendingDistance);
    navigate(retainView(next), ids.length ? "region" : "world");
  };
  const selectionBar = () => {
    const bar = node("div", undefined, "map-selected");
    const clear = button(t("清除地区", "Clear region"), () => selectRegions([]));
    clear.dataset.routeKey = "clear-region";
    if (!multiRegion) {
      bar.append(node("strong", region.selectedOptions[0]?.textContent || filter.get("region")!), clear);
      return bar;
    }
    const group = node("details");
    const list = node("div", undefined, "map-selected-list");
    for (const id of selectedRegions) {
      const name = [...region.options].find(option => option.value === id)?.textContent || id;
      const remove = button(name + " ×", () => selectRegions(selectedRegions.filter(other => other !== id)));
      remove.ariaLabel = t(`移除${name}`, `Remove ${name}`);
      remove.dataset.routeKey = "remove-region/" + id;
      list.append(remove);
    }
    group.append(node("summary", regionCount), list);
    bar.append(group, clear);
    return bar;
  };
  let worldBuild: string | undefined;
  let disposeWorld: ReturnType<typeof mountWorldAtlas> | undefined;
  const removed = new Map<string, SavedItem>();
  const saveItem = library && ((row: RouteClue | Landmark) => {
    const id = row.entity_id, build = active.build;
    const item: SavedItem = { kind: "entry", id, label: primary(row), entryType: row.entity_type };
    const control = savedToggle(library, owner, () => ({ ...removed.get(id), ...item }));
    control.addEventListener("click", event => {
      if (session.signal.aborted || !control.isConnected || api.datasetId !== owner || active.build !== build) {
        return event.stopPropagation();
      }
      // Re-saving from another card on this map must keep the note and progress.
      if (library.has(owner, item)) {
        const current = library.list(owner).find(entry => entry.kind === "entry" && entry.id === id);
        if (current) removed.set(id, current);
      }
    }, true);
    return control;
  });
  if (library) {
    const refresh = () => {
      if (api.datasetId !== owner) return;
      const held = document.activeElement;
      const match = resultsOnMap.contains(held) && held?.closest("li")?.querySelector("a")?.dataset.routeKey;
      for (const control of shell.querySelectorAll(".save-control")) control.dispatchEvent(new Event("refreshsaved"));
      disposeWorld?.refreshSaved?.();
      if (match && held && !held.isConnected) {
        const same = matchRows.get(match.slice("match/".length))?.querySelector<HTMLElement>(held.tagName);
        (same ?? resultsOnMap.querySelector("button") ?? world.querySelector<HTMLElement>(savedMode ? ".world-viewport" : ".world-kind"))?.focus();
      }
      if (savedMode && active.build) void load([], false, true);
    };
    shell.addEventListener("savedchange", refresh, { signal: session.signal });
    window.addEventListener("storage", event => {
      const prefix = ":" + encodeURIComponent(owner) + ":entry:";
      if (!event.key) removed.clear();
      else if (event.key.includes(prefix)) removed.delete(event.key.split(prefix)[1]!);
      else return;
      refresh();
    }, { signal: session.signal });
  }
  let matches: Landmark[] = [];
  let filteredPins: () => readonly Landmark[] = () => matches;
  if (!savedMode && drawWorld && mode === "routes" && !graceId) {
    const close = attachSuggestions(form, api, [owner], () => [], item => {
      const params = keep(filter, ...sharedFilters);
      if (params.get("loot") === "compact") params.delete("loot");
      if (item.type === "location") {
        const site = matches.find(row => row.entity_id === item.id);
        if (site?.grace_id) params.set("grace_id", site.grace_id);
        else if (site) params.set("place_id", site.entity_id);
        else params.set("q", primary(item));
      } else {
        if (!itemTypes.some(type => type === item.type)) return;
        params.set("entity_id", item.id);
      }
      return mapHash(params);
    });
    session.signal.addEventListener("abort", close, { once: true });
  }
  let focusPoint: ((point: Landmark) => void) | undefined;
  let highlight: ((point?: Landmark) => void) | undefined;
  const matchRows = new Map<string, HTMLLIElement>();
  let highlightedRow: HTMLLIElement | undefined;
  let lastMatches: string | undefined;
  let hints = new Map<Landmark, string>();
  function limitView(value: boolean) {
    active = { ...active, onlyVisible: value };
    write(active);
  }
  let latestRows: Landmark[] = [];
  function displayMatches(rows: Landmark[], detailed: boolean, kind: string, focus = false, expanded = false) {
    latestRows = rows;
    const pins = filteredPins();
    const search = !!savedMode || filter.has("q") || filter.has("entity_id") || filter.has("place_id");
    const multiple = (savedMode ? pins : matches).length > 1;
    if (focus && search && multiple) limitView(true);
    const all = search && (!active.onlyVisible || !multiple);
    const visible = all ? pins : detailed ? rows : [];
    const empty = !visible.length && (!search || !pins.length);
    const state = empty ? "" : kind + (all ? "*" : "") + (expanded ? "+" : "") + visible.map(pointKey).join("|");
    if (state === lastMatches && !focus) return;
    let limit = (!lastMatches && saved?.build === worldBuild && saved?.matchCount) || 12;
    lastMatches = state;
    matchRows.clear();
    highlightedRow = undefined;
    resultsOnMap.replaceChildren();
    if (empty) return;
    const view = expanded ? t("展开时视野", "Expanded view") : t("视野内", "In view");
    const heading = node("h3", all ? t("匹配标记", "Matching pins") : view);
    if (search && multiple) {
      heading.append(button(all ? view : t("所有匹配", "All matches"), () => {
        limitView(all);
        displayMatches(latestRows, detailed, kind, false, expanded);
        resultsOnMap.querySelector("button")?.focus({ preventScroll: true });
      }, "text-link"));
    }
    const list = node("ul");
    const more = button(t("显示更多标记", "More pins"), () => append(true));
    function append(moveFocus = false) {
      const i = list.childElementCount;
      for (const point of visible.slice(i, limit)) {
        const row = node("li");
        const key = pointKey(point);
        matchRows.set(key, row);
        const name = pointTitle(point);
        const locate = button("", () => focusPoint?.(point));
        locate.dataset.kind = point.kind;
        const entry = link(entryHash(point.entity_id), t("词条", "Entry"));
        entry.dataset.routeKey = "match/" + key;
        entry.onfocus = locate.onfocus = row.onmouseenter = () => highlight?.(point);
        entry.onblur = locate.onblur = row.onmouseleave = () => highlight?.();
        const area = point.layer === "M10" ? t("幽影之地", "Shadow") : point.layer === "M01" ? t("地下", "Underground") : t("地表", "Surface");
        const regionName = [...region.options].find(o => o.value === point.region)?.textContent;
        const context = hints.get(point);
        const source = point.named_only ? (point.named_references?.every(ref => ref.evidence_scope === "article")
          ? t("地点关联", "Linked") : t("文字提及", "Mention"))
          : point.disambiguation_hint ? "" : regionName || area;
        const hint = [source, context].filter(Boolean).join(" · ");
        const label = node("span", name);
        label.append(node("small", hint));
        locate.append(label);
        const caption = [typeName(point), name, hint].join(" · ");
        entry.ariaLabel = entry.textContent + " · " + caption;
        locate.ariaLabel = t("定位", "Locate ") + caption;
        row.append(locate, entry);
        row.title = typeName(point) + " · " + area;
        list.append(row);
      }
      more.hidden = limit >= visible.length;
      limit += 12;
      if (moveFocus) list.children[i]?.querySelector("button")?.focus();
    }
    list.onscroll = () => {
      if (!more.hidden && list.scrollTop > 0 && list.scrollTop + list.clientHeight >= list.scrollHeight - 48) append();
    };
    append();
    resultsOnMap.append(heading, list, more);
    if (focus) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
      resultsOnMap.scrollIntoView?.({ block: "center" });
    }
  }
  function worldRequest(endpoint: "basemap" | "landmarks" | "grace-pins", params = new URLSearchParams()) {
    let pending: Promise<unknown> | undefined;
    return () => pending ??= api.worldData(endpoint, params, session.signal).catch(error => {
      if (permanentError(error)) return;
      pending = undefined;
      return false;
    });
  }
  let previewView: WorldAtlasState | undefined;
  function clearLoading() {
    if (world.querySelector(".world-atlas[aria-busy=true]")) disposeWorld?.();
    world.querySelector(".map-loading")?.remove();
    if (!worldBuild) assets = undefined;
    previewView = undefined;
  }
  function readWorld(signal: AbortSignal) {
    const pins = new URLSearchParams(apiFilter);
    const itemSearch = !places && !graces && filter.has("q");
    if (itemSearch) {
      pins.set("item_q", filter.get("q")!);
      pins.delete("q");
    }
    const sites = new URLSearchParams(apiFilter);
    if (places && !sites.has("entity_type")) sites.set("entity_type", "location");
    const loading = world.querySelector(".map-loading");
    // Start tiles as soon as the sheet is valid. Only showWorld may attach the matching pins.
    const sheet = worldRequest("basemap");
    const first = sheet();
    void first.then(basemap => {
      if (signal.aborted || api.datasetId !== owner || loading?.parentElement !== world
        || !isMapSheetSet(basemap) || (active.build && active.build !== basemap.build_id)) return;
      disposeWorld = mountWorldAtlas(world, {
        regions: [], basemap, loading: true, signal: session.signal, initial: active.world,
        select: () => {}, save: view => { previewView = { ...view, selected: filter.get("region") ?? undefined }; },
      });
    });
    const sources = [
      sheet,
      graces || graceId ? undefined : worldRequest("landmarks", sites),
      places ? undefined : worldRequest("grace-pins", pins),
      itemSearch && !graceId ? worldRequest("grace-pins", filter) : undefined,
    ];
    // On the overview give the sheet and first page priority over both full pin lists.
    const early = sources.map((read, i) => !i ? first : overviewFirst ? undefined : read?.());
    return (retry: boolean) => Promise.all(sources.map((read, i) => (!retry && early[i]) || read?.()));
  }
  let assets: ReturnType<typeof readWorld> | undefined;
  async function showWorld(data: MapRoutes | MapGraces | MapPlaces, signal: AbortSignal, returning?: AbortSignal, retry?: Pick<MapRoutes, "regions">) {
    if (!retry && worldBuild === data.build_id) return;
    let overview: Pick<MapRoutes, "regions"> = retry ?? (!savedMode && "regions" in data ? data : { regions: [] });
    if (!retry && (!("regions" in data) || filter.has("region") || multiRegion)) {
      const params = "regions" in data ? new URLSearchParams(apiFilter) : new URLSearchParams();
      params.delete("region");
      params.delete("regions");
      params.set("limit", "1");
      // The regional facet is independent of the currently selected region.
      try {
        const all = await api.mapPage("routes", params, signal);
        if (all.build_id === data.build_id && all.dataset_id === data.dataset_id && all.regions) overview = all;
      } catch { /* The selected region still has its own clues. */ }
    }
    if (signal.aborted || api.datasetId !== owner) return;
    const sources: unknown[] = await (assets?.(!!retry) ?? []);
    const [sheet, landmarks, pins, named] = sources;
    if (signal.aborted || api.datasetId !== owner || (retry && worldBuild !== data.build_id)) return;
    const basemap = validBasemap(sheet, data.build_id) ? sheet : undefined;
    const refs = basemap && positions(landmarks, basemap);
    const near = basemap && positions(pins, basemap, true);
    const names = basemap && positions(named, basemap, true);
    const combined = [...(refs ?? []), ...(names ?? []), ...(near ?? [])];
    matches = [...new Map(combined.filter(row => !places || row.kind === "place").map(row => [pointKey(row), row])).values()];
    hints = pointHints(matches);
    fillPlaces("region", overview.regions);
    worldBuild = data.build_id;
    if (basemap && previewView?.revision === basemap.revision) {
      active = { ...active, world: previewView };
      write(active);
    }
    previewView = undefined;
    const pinFilters = keep(apiFilter, ...sharedFilters);
    if (pendingDistance) pinFilters.set("within_m", pendingDistance);
    const standalone = !targets.some(field => filter.has(field)) && (!filter.has("q") || places || graces);
    const atlas: WorldAtlasOptions = {
      regions: overview.regions, selected: filter.get("region"), selectedRegions, initial: active.world, signal: session.signal,
      full: !retry && saved?.build === data.build_id && saved.full,
      basemap, points: matches, hints, query: filter.get("q") ?? undefined,
      pinFilters,
      preview: standalone ? (panel, point, signal) => {
        void previewPin(api, panel, point, pinFilters, data.build_id, signal, saved, returning);
      } : undefined,
      itemName: !savedMode && "regions" in data && !graceId && data.article_total === 1 && data.items[0]
        ? primary(data.items[0]) : undefined,
      filtered: graces || places || [...filter.keys()].some(key => key !== "region" && key !== "regions"
        && (key !== "loot" || !["all", "compact"].includes(filter.get(key)!))),
      bookmarks: library && saveItem ? {
        toggle: saveItem, view: savedMode,
        ids: pending => new Set(library.list(owner).filter(item => item.kind === "entry" && !(pending && item.completed)).map(item => item.id)),
      } : undefined,
      bind: (focus, show, pins) => { focusPoint = focus; highlight = show; filteredPins = pins; }, onView: displayMatches,
      onHighlight: key => {
        const row = key ? matchRows.get(key) : undefined;
        if (row === highlightedRow) return;
        highlightedRow?.classList.remove("world-highlight");
        highlightedRow = row;
        row?.classList.add("world-highlight");
      },
      save: (state, zooming) => {
        active = { ...active, world: state };
        if (!zooming) write(active);
      },
      select: id => {
        if (filter.get("region") === id) return showResults(true);
        write({ ...active, focus: "index/" + id, y: window.scrollY });
        selectRegions([id]);
      },
      searchVisible: ids => {
        if (!ids.length || session.signal.aborted || api.datasetId !== owner) return;
        if ((selectedRegions.length && [...selectedRegions].sort().join("|") === ids.join("|"))
          || (ids.length === 1 && filter.get("region") === ids[0])) return showResults(true);
        const world = active.world && ids.length === 1 ? { ...active.world, selected: ids[0] } : active.world;
        write({ ...active, world, focus: "world-visible", y: window.scrollY });
        selectRegions(ids);
      },
    };
    const hadFocus = world.contains(document.activeElement);
    world.querySelector(".map-retry")?.remove();
    if (!disposeWorld?.complete?.(atlas)) {
      disposeWorld?.();
      disposeWorld = mountWorldAtlas(world, atlas);
    }
    if (sources.includes(false)) {
      const label = sheet === false ? t("底图未载入，重试", "Retry missing map") : t("标记未载全，重试", "Retry missing pins");
      const reload = button(label, async () => {
        if (!reload.isConnected || reload.ariaBusy || result.hasAttribute("aria-busy")) return;
        reload.ariaBusy = "true";
        reload.textContent = t("正在重试…", "Retrying…");
        await showWorld(data, session.signal, undefined, overview);
        reload.removeAttribute("aria-busy");
        reload.textContent = label;
      }, "text-link map-retry");
      const expand = savedMode && world.querySelector(".world-expand");
      if (expand) expand.before(reload);
      else (world.querySelector(".world-heading") ?? world).append(reload);
    }
    if (retry) {
      if (matches.length) shell.querySelector(".map-lookups")?.remove();
      refreshLocations?.();
    }
    if (hadFocus && document.activeElement === document.body) {
      (world.querySelector<HTMLElement>(".map-retry") ?? world.querySelector<HTMLElement>(".world-viewport"))?.focus({ preventScroll: !retry });
    }
  }
  async function showMarkers(build: string, signal: AbortSignal, restore: boolean) {
    const openItem = options.openItem;
    if (!openItem || !options.markersAvailable || mode !== "routes" || graceId || multiRegion) return;
    try {
      const data = await api.mapPoints(apiFilter, build, signal);
      if (signal.aborted || api.datasetId !== owner || data.build_id !== build || data.availability !== "available") return;
      let timer: ReturnType<typeof setTimeout> | undefined;
      signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
      showPoints(points, data, active.spatial, state => {
        if (signal.aborted) return;
        active.spatial = state;
        clearTimeout(timer);
        timer = setTimeout(() => write(active), 160);
      }, target => {
        if (signal.aborted) return;
        clearTimeout(timer);
        write({ ...active, y: window.scrollY, focus: "read/" + target.marker_id });
        openItem(acquisitionHash(target.member_id, target.acquisition_id, build), target.acquisition_id, build);
      }, signal);
      if (restore && saved?.build === build && saved.focus?.startsWith("read/")) {
        const focus = [...points.querySelectorAll<HTMLElement>("[data-spatial-key]")]
          .find(el => el.dataset.spatialKey === saved.focus);
        focus?.focus({ preventScroll: true });
        if (focus && typeof saved.y === "number" && Number.isFinite(saved.y)) window.scrollTo({ top: saved.y, behavior: "instant" });
      }
    } catch {
      if (!signal.aborted) points.replaceChildren(
        node("p", t("点位暂不可用，仍可查看文字线索。", "Markers unavailable. The text clues are still available."), "muted"),
        button(t("重试点位", "Retry markers"), () => {
          points.replaceChildren();
          void showMarkers(build, signal, false);
        }),
      );
    }
  }
  // The route API accepts one entity at a time. Page the local ids, never the global clue list.
  const savedSize = 5;
  async function savedClues(build_id: string, signal: AbortSignal, checked = new Map<string, MapRoutes | string>()) {
    const entries = library!.list(owner).filter(item => item.kind === "entry" && (savedMode !== "pending" || !item.completed)
      && (!item.entryType || itemTypes.some(type => type === item.entryType))
      && item.id.length <= 256 && /^er:[a-z0-9_]+:[a-z0-9._:-]+$/i.test(item.id));
    const page = Math.max(0, Math.min(Number.isSafeInteger(active.savedPage) ? active.savedPage! : 0, Math.ceil(entries.length / savedSize) - 1));
    const batch = entries.slice(page * savedSize, (page + 1) * savedSize);
    let failed = false;
    let denied: string | undefined;
    const article_route_totals: Record<string, number> = {};
    const rows = await Promise.all(batch.map(async ({ id }) => {
      const params = new URLSearchParams({ entity_id: id, limit: "1", group_by: "article", offers: "distinct" });
      const data = checked.get(id) ?? await api.mapPage("routes", params, signal).catch(permanentError);
      if (typeof data === "string") {
        checked.set(id, data);
        denied = data;
        return;
      }
      if (!data || data.dataset_id !== owner || data.build_id !== build_id || data.availability === "no_data"
        || data.items[0] && data.items[0].entity_id !== id) {
        failed = true;
        return;
      }
      checked.set(id, data);
      article_route_totals[id] = data.total;
      return data.items[0];
    }));
    return { build_id, page, total: entries.length, failed, denied, checked, article_route_totals, items: rows.filter(row => !!row) };
  }
  async function load(cursors: string[], restore = false, quiet = false, checked?: Map<string, MapRoutes | string>) {
    if (query.has("saved") && !savedMode) {
      state(t("此处无法查看收藏地图。", "Saved map unavailable here."));
      result.append(link("#/saved", t("我的收藏", "My saves")));
      return;
    }
    if (guide && (mode !== "routes" || ["regions", "region", "place_id", "grace_id", "within_m", "scope", "loot"].some(k => query.has(k))
      || (!byName && query.has("location")))) {
      state(t("这份指引没有对应的地点或范围。", "This guide does not cover the selected area or location."));
      result.append(link("#/map", t("查看全部获取指引", "View all instructions")));
      return;
    }
    if (!validRegions || new Set(query.keys()).size !== query.size
      || [type, method, edition].some(field => field.selectedIndex < 0)
      || (query.has("loot") && (query.has("entity_type") || !Object.hasOwn(lootOptions(), query.get("loot")!)))
      || (query.has("view") && query.get("view") !== mode)
      || (query.has("within_m") && !graces && (!graceId || !radius))) {
      state(validRegions ? t("筛选条件无效，请重新选取。", "Invalid filter. Choose again.")
        : t("地区组合无效，请重新选取。", "Invalid region selection. Choose again."));
      result.append(link(reset.hash, t("清除筛选", "Clear filters")));
      return;
    }
    request?.abort();
    world.querySelector(".map-lookups")?.remove();
    points.replaceChildren();
    const current = request = new AbortController();
    const { signal } = current;
    const preview = saved?.focus?.startsWith("preview/");
    const lookup = saved?.focus?.startsWith("lookup/");
    const returning = restore && (saved?.reading || saved?.focus || carry?.jump)
      ? new AbortController() : null;
    const stop = () => returning?.abort();
    let timer = 0;
    if (returning) {
      signal.addEventListener("abort", stop, { once: true });
      for (const type of ["pointerdown", "wheel", "touchstart", "keydown", "change", "submit"]) {
        window.addEventListener(type, stop, { capture: true, passive: true, signal: returning.signal });
      }
    }
    const params = new URLSearchParams(apiFilter);
    params.set("limit", savedMode ? "1" : String(PAGE_SIZE));
    if (grouped) params.set("group_by", "article");
    if (owner === "eldenring" && mode === "routes" && !graceId && !filter.has("route_id") && !filter.has("acquisition_id")) {
      params.set("offers", "distinct");
    }
    if (!savedMode && cursors.length) params.set("cursor", cursors.at(-1)!);
    if (result.contains(document.activeElement)) result.focus({ preventScroll: true });
    result.ariaBusy = "true";
    if (result.querySelector(".map-clues, .map-places")) {
      for (const child of result.children) child.setAttribute("inert", "");
    } else state(t("正在整理地点线索…", "Loading locations…"));
    if (loadingStatus && !assets) {
      world.replaceChildren(loadingStatus);
      assets = readWorld(signal);
    }
    try {
      const data = await api.mapPage(mode, params, signal);
      if (signal.aborted || api.datasetId !== owner) return;
      if (data.dataset_id !== owner) throw new Error();
      if (worldBuild && (worldBuild !== data.build_id || data.availability === "no_data")) {
        disposeWorld?.();
        worldBuild = lastMatches = undefined;
        resultsOnMap.replaceChildren();
        matchRows.clear();
        matches = [];
        filteredPins = () => matches;
        focusPoint = undefined;
        assets = cursors.length || data.availability === "no_data" ? undefined : readWorld(signal);
      }
      if (active.build && active.build !== data.build_id && cursors.length) return void load([]);
      const same = active.build === data.build_id;
      if (!same) removed.clear();
      // A second Back after Forward still needs the link from this history entry.
      active = { ...(same && restore && saved?.focus && !saved.reading ? saved : {}), key, cursors, build: data.build_id, spatial: same ? active.spatial : undefined,
        savedPage: same && savedMode ? restore ? saved?.savedPage : active.savedPage : undefined,
        filtersOpen: active.filtersOpen, filterIndex: active.filterIndex,
        openRoutes: same && checked ? active.openRoutes : same && restore && Array.isArray(saved?.openRoutes) ? saved.openRoutes : [],
        world: same ? active.world : undefined, onlyVisible: same && active.onlyVisible };
      write(active);
      if (data.availability === "no_data") {
        clearLoading();
        world.replaceChildren();
        state(t("当前版本暂时无法按地点查找。", "No location index for this edition."));
        return;
      }
      const clues = savedMode ? savedClues(data.build_id, signal, same ? checked : undefined) : undefined;
      // Default browsing needs no pin selection or restored scroll position to display the list.
      const listFirst = overviewFirst && !saved && data.total > 0 && !worldBuild;
      if (guide) {
        if (byName && "regions" in data) fillPlaces("location", data.text_locations);
      } else if (drawWorld && !listFirst) await showWorld(data, signal, returning?.signal);
      if (signal.aborted || api.datasetId !== owner) return;
      if (!savedMode || !scope.childElementCount) shown(data, signal);
      if (!savedMode && !guide && data.total && data.marker_status === "verified_subset") void showMarkers(data.build_id, signal, restore);
      const collection = clues && await clues;
      if (signal.aborted || api.datasetId !== owner) return;
      if (collection) {
        active.savedPage = collection.page;
        write(active);
      }
      const pageTotal = collection?.total ?? ("article_route_totals" in data && data.article_route_totals ? data.article_total : data.total);
      const page = collection?.page ?? cursors.length;
      const pages = Math.ceil(pageTotal / (savedMode ? savedSize : PAGE_SIZE));
      const turn = (next: boolean) => {
        if (!collection) return void load(next ? [...cursors, data.next_cursor!] : cursors.slice(0, -1));
        active.savedPage = page + (next ? 1 : -1);
        void load([]);
      };
      const paging = () => {
        const actions = node("div", undefined, "map-pages");
        const prev = button(t("上一页", "Previous"), () => turn(false));
        prev.disabled = !page;
        const next = button(t("下一页", "Next"), () => turn(true));
        next.disabled = collection ? page + 1 >= pages : !data.next_cursor;
        for (const action of [prev, next]) action.title = action.textContent!;
        actions.append(prev, node("span", `${page + 1} / ${pages}`), next);
        return actions;
      };
      const top = node("div", undefined, "map-result-head");
      if (canGroup && "regions" in data && (data.total > data.article_total || !grouped)) {
        const toggles = node("div", undefined, "map-grouping");
        const all = new URLSearchParams(filter);
        all.set("list", "clues");
        const items = link(mapHash(filter), t("按物品", "By item"));
        const clues = link(mapHash(all), t("按线索", "By clue"));
        (grouped ? items : clues).ariaCurrent = "page";
        items.dataset.routeKey = "by-item";
        clues.dataset.routeKey = "by-clue";
        toggles.append(items, clues);
        top.append(toggles);
      }
      const many = pages > 1;
      if (many) top.append(paging());
      clearResults();
      if (top.childElementCount) result.append(top);
      if (multiRegion || ("regions" in data && filter.has("region"))) result.prepend(selectionBar());
      if (collection) {
        scope.querySelector<HTMLButtonElement>("button")!.hidden = !collection.items.length;
        if (collection.items.length) result.prepend(node("p", t("仅列有来源的收藏，每件先显示一条线索。",
          "One clue per saved item with a known source."), "map-group-hint"));
        if (collection.denied) result.append(node("p", collection.denied));
        if (collection.failed) offerRetry(t("部分来源未核实，重试", "Retry unverified sources"), () => void load([], false, true, collection.checked));
      }
      if (collection ? collection.items.length : data.total) {
        rows = new AbortController();
        result.append("regions" in data ? routeList(collection ?? data, filter, options, rows.signal, active.openRoutes, saveItem)
          : "article_total" in data ? graceList(data, pendingDistance ? query : filter) : placesList(data, filter));
        if (many) result.append(paging());
        if (listFirst) {
          await showWorld(data, signal);
          if (signal.aborted || api.datasetId !== owner) return;
        }
        refreshLocations = () => {
          if (!collection && (!matches.length || !focusPoint)) return;
          for (const entry of result.querySelectorAll<HTMLElement>(".map-clues__item, .map-places > li > a")) {
            const id = entry.dataset.routeKey!;
            const point = locateEntry(collection ? filteredPins() : matches, id, !collection && "regions" in data ? data.items : []);
            const next = entry.nextElementSibling;
            if (next?.matches(".map-locate")) continue;
            if (next?.matches(".map-missing")) next.remove();
            if (collection && !point && !matches.some(p => p.entity_id === id)) {
              entry.after(node("small", t("暂无地图参照", "No map reference"), "muted map-missing"));
            }
            if (!point) continue;
            const caption = point.kind === "grace" ? t("定位赐福", "Locate grace")
              : point.kind === "place" ? t("定位地点", "Locate place") : t("定位参照", "Locate reference");
            const locate = button(caption, () => focusPoint?.(point), "text-link map-locate");
            locate.ariaLabel = locate.title = caption + " · " + pointTitle(point);
            entry.after(locate);
          }
        };
        refreshLocations();
        const showOnly = restore && !saved && (filter.has("route_id") || filter.has("acquisition_id"));
        for (const panel of result.querySelectorAll<HTMLDetailsElement>("details[data-route-id]")) {
          if ((showOnly && panel.matches(".map-route-detail")) || active.openRoutes?.includes(panel.dataset.routeId!)) panel.open = true;
        }
      } else if (collection) {
        result.append(node("p", pageTotal ? t("本页暂无已核实的获取线索。", "No verified clues on this page.")
          : t("暂无符合的收藏物品。", "No matching saved items."), "map-empty"));
      } else {
        refreshLocations = () => {
          if (matches.length) result.replaceChildren(node("p", t("仅有地图标记，暂无关联的获取线索。", "Map markers only. No linked acquisition clues."), "muted"));
        };
        if (matches.length) refreshLocations();
        else {
          result.append(node("p", t("没有匹配的线索。试试其他名称或放宽筛选。", "No clues found. Try another name or remove a filter."), "map-empty"));
          if (sharedFilters.some(field => filter.has(field))) {
            result.append(link(mapHash(keep(query, "q", "entity_id", "place_id", "grace_id", "view")),
              t("清除筛选后再查", "Search without filters")));
          }
        }
      }
      if (drawWorld && !matches.length && "regions" in data && data.article_total <= 1
          && ["q", "entity_id", "route_id", "acquisition_id"].some(field => filter.has(field))) {
        const extra = node("div", undefined, "map-lookups");
        (world.querySelector(".world-map") ?? result).append(extra);
        void clueLookups(api, data, filter, signal).then(links => {
          if (signal.aborted || !extra.isConnected || !links.length) return;
          extra.append(node("small", data.total
            ? t("按线索中的名称继续查找", "Explore names in the clue")
            : t("当前条件下暂无获取线索", "No acquisition clues match these filters")));
          for (const lookup of links) {
            const jump = link(lookup.hash, lookup.label);
            jump.dataset.routeKey = "lookup/" + lookup.id;
            extra.append(jump);
            if (restore && !returning?.signal.aborted && saved?.focus === jump.dataset.routeKey && document.activeElement === document.body) {
              jump.focus({ preventScroll: true });
            }
          }
        }).catch(() => {});
      }
      if (restore && saved?.build === data.build_id) {
        const translating = saved.reading && document.activeElement?.matches(".lang-toggle");
        if (returning?.signal.aborted || (!translating && document.activeElement !== document.body)) return;
        const reveal = () => {
          const current = document.activeElement;
          if (!current || !result.contains(current)) return;
          const rect = current.getBoundingClientRect(), view = rail.getBoundingClientRect();
          if (rect.top < Math.max(0, view.top) || rect.bottom > Math.min(innerHeight, view.bottom)) {
            current.scrollIntoView?.({ block: "center", behavior: "instant" });
          }
        };
        const position = () => {
          rail.scrollTop = saved.listY ?? 0;
          if (typeof saved.y === "number" && Number.isFinite(saved.y)) window.scrollTo({ top: saved.y, behavior: "instant" });
          if (!result.querySelector(pendingRoute)) reveal();
        };
        const target = saved.reading ?? saved.focus;
        const link = target ? [...shell.querySelectorAll<HTMLElement>("[data-route-key]")]
          .find(el => el.dataset.routeKey === target) : undefined;
        const focus = link ?? (saved.full && (target?.startsWith("pin") || preview) && document.activeElement === document.body
          ? world.querySelector<HTMLElement>(".world-full .world-viewport") : null);
        if (!focus && (saved.reading || saved.openRoutes?.length)) return;
        const group = focus?.closest<HTMLDetailsElement>(".map-other-graces, .map-pending-menus, .map-selected details");
        if (group) group.open = true;
        const panel = focus?.closest(".world-panel, .map-matches ul");
        if (panel) panel.scrollTop = saved.panelY ?? 0;
        if (!saved.reading) focus?.focus({ preventScroll: true });
        position();
        if (returning && focus && result.contains(focus) && (saved.reading || result.querySelector(pendingRoute))) {
          const top = rail.scrollTop, y = window.scrollY;
          const held = saved.reading ? document.activeElement : focus;
          // Open panels gain height after the initial scroll.
          const observer = new MutationObserver(() => {
            if (result.querySelector(pendingRoute)) return;
            stop();
            if (api.datasetId !== owner || !focus.isConnected || document.activeElement !== held || rail.scrollTop !== top || window.scrollY !== y) return;
            const nested = !saved.reading && saved.detailLink && [...focus.parentElement!.querySelectorAll<HTMLAnchorElement>(".map-route-detail a")]
              .find(anchor => anchor.hash === saved.detailLink);
            if (nested) nested.focus({ preventScroll: true });
            if (typeof saved.linkY !== "number" || !Number.isFinite(saved.linkY)) return position();
            // A quick revisit can outgrow the rail. Keep the link at its previous screen position.
            const delta = (nested || focus).getBoundingClientRect().top - saved.linkY;
            rail.scrollTop += delta;
            window.scrollTo({ top: y + delta - (rail.scrollTop - top), behavior: "instant" });
            reveal();
          });
          observer.observe(result, { subtree: true, attributeFilter: ["aria-busy"] });
          timer = window.setTimeout(stop, 3000);
          returning.signal.addEventListener("abort", () => {
            observer.disconnect();
            window.clearTimeout(timer);
          }, { once: true });
        }
      } else if (restore && carry?.jump && !returning?.signal.aborted && document.activeElement === document.body) {
        const viewport = world.querySelector<HTMLElement>(".world-viewport");
        if (carry.jump === "region" || !viewport) showResults();
        else {
          if (world.getBoundingClientRect().top < 0) world.scrollIntoView?.({ block: "start", behavior: "instant" });
          viewport.focus({ preventScroll: true });
        }
      } else if (!restore && !quiet && (document.activeElement === result || document.activeElement === document.body)) showResults();
    } catch (error) {
      if (signal.aborted) return;
      clearLoading();
      if (cursors.length && error instanceof ApiClientError && error.status === 409) return void load([]);
      if (error instanceof ApiClientError && (error.status === 404 || error.status === 422)) {
        state(error.status === 404 ? t("当前版本未收录这个地点或物品。", "Place or item missing in this edition.")
          : t("这个筛选条件无法使用。", "Invalid location filter."));
        result.append(link("#/map", t("清除筛选，查看全部线索", "Clear filters and browse all clues")));
        return;
      }
      const message = permanentError(error);
      if (message) return state(message);
      state(t("暂时无法读取这些线索。", "These clues could not be loaded."), () => void load(cursors));
    } finally {
      // A pin preview can finish after the rest of the map. Keep listening for manual input.
      if (!timer && !preview && !lookup) stop();
      if (!signal.aborted) result.removeAttribute("aria-busy");
    }
  }
  const openRoutes = () => {
    // A restored route can open before its sources arrive. Keep unseen panels' choices.
    const changes = new Set(active.openRoutes);
    for (const panel of result.querySelectorAll<HTMLDetailsElement>("details[data-route-id]")) {
      const id = panel.dataset.routeId!;
      if (panel.open !== panel.hasAttribute("data-default-open")) changes.add(id);
      else changes.delete(id);
    }
    return [...changes];
  };
  shell.addEventListener("toggle", e => {
    if (!(e.target instanceof HTMLDetailsElement) || !e.target.dataset.routeId || !result.contains(e.target)) return;
    active = { ...active, openRoutes: openRoutes() };
    write(active);
  }, { capture: true, signal: session.signal });
  shell.addEventListener("click", e => {
    if (!(e.target instanceof Element)) return;
    if (result.contains(e.target) && e.target.closest("[inert]")) {
      e.preventDefault();
      return e.stopPropagation();
    }
    const target = e.target.closest<HTMLAnchorElement | HTMLButtonElement>("a[href], .map-selected button[data-route-key]");
    if (target && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && e.button === 0) {
      if (target === reset && reset.hash === window.location.hash) {
        e.preventDefault();
        text.value = "";
        text.dispatchEvent(new Event("input", { bubbles: true }));
        text.focus();
        return;
      }
      const detail = target.closest<HTMLElement>(".map-route-detail");
      const focus = target.dataset.routeKey ?? detail?.dataset.routeId;
      const panel = target.closest(".world-panel, .map-matches ul");
      active = { ...active, focus, filterIndex: undefined, y: window.scrollY, listY: rail.scrollTop, openRoutes: openRoutes(),
        detailLink: detail && target instanceof HTMLAnchorElement ? target.hash : undefined,
        linkY: focus && result.querySelector(pendingRoute) ? target.getBoundingClientRect().top : undefined,
        filtersOpen: form.classList.contains("map-filter--open"), full: !!target.closest(".world-full"),
        panelY: panel?.scrollTop, matchCount: panel?.matches("ul") ? panel.childElementCount : undefined };
      write(active);
      if (target instanceof HTMLAnchorElement && target.closest(".map-grouping") && target.hash !== window.location.hash) {
        e.preventDefault();
        navigate(target.hash, "region");
      }
    }
  }, { capture: true, signal: session.signal });
  void load(active.cursors, true);
  return () => {
    // The language switch remounts the same history entry. Row heights can change.
    if (english !== isEn() && read()?.key === key && (rail.scrollTop || window.scrollY)) {
      const bounds = rail.getBoundingClientRect();
      const top = Math.max(0, bounds.top), bottom = Math.min(innerHeight, bounds.bottom);
      const routes = openRoutes();
      const visible = [...result.querySelectorAll<HTMLElement>(".map-clue > a, .map-places > li > a")].filter(el => {
        const row = el.parentElement!.getBoundingClientRect();
        return row.bottom > top && row.top < bottom;
      }).map(el => ({ reading: el.dataset.routeKey!, linkY: el.getBoundingClientRect().top }));
      const expanded = visible.filter(row => routes.includes(row.reading));
      const middle = (top + bottom) / 2;
      const link = (expanded.length ? expanded : visible).sort((a, b) => Math.abs(a.linkY - middle) - Math.abs(b.linkY - middle))[0];
      if (link) write({ ...active, ...link, y: window.scrollY, listY: rail.scrollTop,
        openRoutes: routes, filtersOpen: form.classList.contains("map-filter--open") });
    }
    request?.abort();
    rows?.abort();
    session.abort();
  };
}

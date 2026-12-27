import { ApiClientError, type ApiClient } from "../api/client";
import {
  itemScopes, itemTypes, mapMethods, methods, setMapRegions, validMapRegionQuery,
  type MapGraces, type MapPlaces, type MapRoutes, type Method, type RouteClue,
} from "../api/map-routes";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { acquisitionLocationLabel } from "../entry-detail/acquisition-view";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { ACQUISITION_LABELS_EN, displayEntryNames, isEn, t } from "../i18n";
import { acquisitionHash, entryHash } from "../router";
import { attachSuggestions } from "../search/suggestions";
import { mountWorldAtlas, type WorldAtlasState } from "./world-atlas";
import { isMapSheetSet, validBasemap } from "./world-tiles";
import { directions, key as pointKey, locateEntry, positions, title as pointTitle, typeName, type Landmark } from "./world-points";
import { mountRouteDetail } from "./route-detail";
import { clueLookups } from "./clue-lookups";
import type { SpatialViewState } from "./spatial-view";
import "./page.css";
import "./spatial-view.css";

const names: Record<Method, string> = {
  pickup: "拾取", chest: "宝箱", merchant: "商人购买", enemy_drop: "敌人掉落", boss_reward: "首领奖励",
  author_guide: "作者说明",
  quest_reward: "支线奖励", crafting: "制作", remembrance_exchange: "追忆兑换", starting_equipment: "初始装备", unknown: "方式待核实",
};
const label = (method: Method) => isEn() ? ACQUISITION_LABELS_EN[method] ?? "Unconfirmed" : names[method];
const PAGE_SIZE = 20;
const enCount = (n: number, one: string, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const sharedFilters = ["region", "regions", "entity_type", "scope", "method"];
const targets = ["place_id", "entity_id", "location", "route_id", "acquisition_id", "grace_id"];
function scopeLabel(key: typeof itemScopes[number]) {
  return key === "base" ? t("本篇", "Base game") : key === "dlc" ? "DLC" : t("归属待核实", "Scope unknown");
}

interface State {
  key: string;
  build?: string;
  cursors: string[];
  focus?: string;
  y?: number;
  world?: WorldAtlasState;
  jump?: "region" | "world";
  spatial?: SpatialViewState;
  openRoutes?: string[];
  onlyVisible?: boolean;
  listY?: number;
}
export interface MapOptions {
  api: ApiClient;
  query: URLSearchParams;
  navigate: (hash: string, jump?: "region" | "world") => void;
  markersAvailable?: boolean;
  openItem?: (hash: string, acquisitionId: string, buildId: string) => void;
  read: () => State | undefined;
  write: (state: State) => void;
}

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, css?: string) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (css) el.className = css;
  return el;
}
function link(href: string, text: string, cls = "text-link") {
  const item = node("a", text, cls);
  item.href = href;
  return item;
}
function button(text: string, action: () => void) {
  const el = node("button", text, "button button--quiet");
  el.type = "button";
  el.onclick = action;
  return el;
}
function mapHash(params: URLSearchParams) {
  return "#/map" + (params.size ? "?" + params : "");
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
  const hint = row.guide_hint_zh!;
  const name = row.location;
  if (!name || query.get("location") === name || !hint.includes(name)) {
    text.textContent = hint;
    return text;
  }
  const at = hint.indexOf(name);
  const near = link(mapHash(new URLSearchParams({ location: name })), name);
  near.dataset.routeKey = "location/" + row.route_id;
  near.setAttribute("aria-label", t(`查看指引中地名为「${name}」的物品`, `Items with the location label “${name}”`));
  text.append(hint.slice(0, at), near, hint.slice(at + name.length));
  return text;
}

function clueRow(row: RouteClue, build: string, options: MapOptions, signal: AbortSignal) {
  const info = node("li", undefined, "map-clue");
  info.append(node("strong", row.guide_source && row.method === "unknown"
    ? t("游戏内指引", "In-game guide") : label(row.method)));
  const { region } = placeName(row);
  const place = locationText(row);
  const selectedGrace = options.query.get("grace_id");
  const references = row.grace_refs ?? [];
  const selected = references.find(ref => ref.id === selectedGrace);
  const where = node("div", undefined, "map-clue__where");
  if (region && row.region) {
    const regionLink = link(mapHash(new URLSearchParams({ region: row.region })), region);
    regionLink.dataset.routeKey = "region/" + row.route_id;
    where.append(regionLink);
    if (row.region_status === "derived") where.append(node("small", t("地区推定", "Inferred region")));
    if (row.region_status === "unconfirmed") where.append(node("small", t("地区待核实", "Unconfirmed region")));
  }
  if (row.guide_hint_zh) {
    where.append(guideText(row, options.query));
  } else if (row.place_id && place) {
    const location = link(mapHash(new URLSearchParams({ place_id: row.place_id })), place);
    location.dataset.routeKey = "place/" + row.route_id;
    where.append(location);
  } else if (!selected && references.length < 3 && place && place !== region) {
    where.append(node("span", place));
  }
  if (selected) {
    const distance = distanceLabel(Math.min(...selected.distances_m), Math.max(...selected.distances_m));
    where.append(node("small", distance, "map-grace-distance"));
  } else if (references.length) {
    const folded = references.length > 2;
    const refs = folded ? node("details", undefined, "map-other-graces") : where;
    if (folded) {
      refs.append(node("summary", t(`${references.length} 处赐福参照`, enCount(references.length, "grace reference"))));
      where.append(refs);
    }
    for (const ref of references) {
      const name = displayEntryNames(ref.name, ref.name_en).primary;
      const title = folded ? name + " · " + distanceLabel(Math.min(...ref.distances_m), Math.max(...ref.distances_m))
        : t(`查看「${name}」附近`, `Near ${name}`);
      const nearby = graceLink(ref.id, title, options.query);
      nearby.dataset.routeKey += "/" + row.route_id;
      refs.append(nearby);
    }
  }
  if (!where.childElementCount) where.append(node("span", t("未标注地点", "Location unknown"), "muted"));
  info.append(where);
  const detail = row.source_kind === "place_link" ? t("地点关联", "Place reference") : t("查看来源", "View source");
  info.append(clueLink(row, build, detail));
  if (row.acquisition_id) {
    const host = node("div", undefined, "map-clue__detail");
    info.append(host);
    mountRouteDetail(host, row, build, options.api, signal);
    const panel = host.querySelector("details");
    if (panel) panel.dataset.routeId = row.route_id;
  }
  return info;
}

function routeList(data: MapRoutes, filter: URLSearchParams, options: MapOptions, signal: AbortSignal) {
  const list = node("ul", undefined, "map-clues");
  const groups = new Map<string, RouteClue[]>();
  for (const row of data.items) {
    if (!groups.has(row.entity_id)) groups.set(row.entity_id, []);
    groups.get(row.entity_id)!.push(row);
  }
  const thumbnails = [];
  for (const [id, rows] of groups) {
    const first = rows[0]!;
    const title = displayEntryNames(first.name, first.name_en).primary;
    const item = node("li");
    const entry = link(entryHash(id), title, "map-clues__item");
    entry.dataset.routeKey = id;
    const caption = node("span", title);
    caption.append(node("small", entryTypeLabel(first.entity_type) + (first.guide_source ? "" : " · " + scopeLabel(first.scope))));
    entry.replaceChildren(caption);
    thumbnails.push({ entityId: id, host: entry, label: title });
    const more = node("ul");
    for (const clue of rows) more.append(clueRow(clue, data.build_id, options, signal));
    const titleCell = node("div", undefined, "map-item-heading");
    titleCell.append(entry);
    const total = data.article_route_totals?.[id] ?? 0;
    if (total > 1) {
      const itemQuery = new URLSearchParams(filter);
      itemQuery.set("entity_id", id);
      const all = link(mapHash(itemQuery), t(`查看全部 ${total} 条线索`, `View all ${total} clues`), "text-link map-item-all");
      all.dataset.routeKey = "all/" + id;
      all.setAttribute("aria-label", title + " · " + all.textContent);
      titleCell.append(all);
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
    const names = displayEntryNames(group.name, group.name_en);
    const nearby = graceLink(group.id, names.primary, query);
    const meta = t(`${group.article_total} 篇词条 · ${group.total} 条线索`,
      enCount(group.article_total, "entry", "entries") + " · " + enCount(group.total, "clue"));
    const summary = methods.filter(method => group.methods[method]).map(label);
    row.append(nearby, node("span", meta),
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
    const name = displayEntryNames(place.name, place.name_en).primary;
    const params = keep(query, ...sharedFilters);
    params.set("place_id", place.id);
    const target = link(mapHash(params), name);
    target.dataset.routeKey = place.id;
    const meta = node("span", t(`${place.article_total} 篇词条 · ${place.total} 条线索`,
      enCount(place.article_total, "entry", "entries") + " · " + enCount(place.total, "clue")));
    const region = isEn() ? place.region : place.region_zh || place.region;
    const summary = methods.filter(method => place.methods[method]).map(label);
    row.append(target, meta, node("small", [region, ...summary].filter(Boolean).join(" · ")));
    list.append(row);
  }
  return list;
}

export function mountMap(host: HTMLElement, options: MapOptions) {
  const { api, query, navigate, read, write } = options;
  const owner = api.datasetId;
  const guide = owner === "convergence" || owner === "the-hollow-throne";
  const byName = owner === "convergence";
  const mode = query.get("view") === "places" ? "places" : query.get("view") === "graces" ? "graces" : "routes";
  const places = mode === "places";
  const graces = mode === "graces";
  const filter = keep(query, "q", ...sharedFilters, ...(mode === "routes" ? targets : []));
  const selectedRegions = filter.get("regions")?.split("|") ?? [];
  const multiRegion = selectedRegions.length > 1;
  const regionCount = t(`已选 ${selectedRegions.length} 个地区`, `${selectedRegions.length} regions selected`);
  const graceId = filter.get("grace_id");
  if (graceId && query.has("within_m")) filter.set("within_m", query.get("within_m")!);
  const pendingDistance = graces && /^(?:[1-9]\d{0,3}|10000)$/.test(query.get("within_m") ?? "") ? query.get("within_m") : null;
  const canGroup = mode === "routes" && !["entity_id", "route_id", "acquisition_id"].some(field => filter.has(field));
  const grouped = canGroup && query.get("list") !== "clues";
  const key = [owner, mode, String(filter), grouped ? "article" : "all", pendingDistance].join("/");
  const retainView = (params: URLSearchParams) => {
    if (canGroup && !grouped) params.set("list", "clues");
    return mapHash(params);
  };
  const previous = read();
  const saved = previous?.key === key && Array.isArray(previous.cursors)
    && previous.cursors.every(item => typeof item === "string" && item.length <= 2048) ? previous : undefined;
  // A new search should frame its results, even after exploring a distant part of the map.
  const carry = previous?.key === "" && previous.jump ? previous : undefined;
  let active: State = {
    key, cursors: saved?.cursors ?? [], build: saved?.build ?? carry?.build,
    world: saved?.world ?? carry?.world, spatial: saved?.spatial, onlyVisible: saved?.onlyVisible,
  };
  const session = new AbortController();
  let request: AbortController | undefined;
  const shell = node("div", undefined, "wiki-map");
  const intro = node("p", graces || graceId
    ? t("赐福是定位参照。直线距离不含绕路、楼层和高低差影响，实际走法请展开物品线索查看。",
      "Sites of Grace are reference points. Straight-line distances may differ from walking routes or cross floors. Expand a clue for details.")
    : t("线索可来自不同来源，同一物品可能有多条记录。推定地区仅供参考。",
    "An item may have more than one source. Inferred regions are approximate."), "muted");
  const nav = node("nav");
  nav.setAttribute("aria-label", t("地点查询方式", "Location lookup"));
  const other = keep(filter, ...sharedFilters);
  const routes = link(mapHash(other), t("世界地图", "World map"));
  other.set("view", "places");
  const locations = link(mapHash(other), t("按地点浏览", "Browse places"));
  other.set("view", "graces");
  if (filter.has("within_m")) other.set("within_m", filter.get("within_m")!);
  const nearby = link(mapHash(other), t("赐福附近", "Near a Site of Grace"));
  (graces || graceId ? nearby : places ? locations : routes).setAttribute("aria-current", "page");
  nav.append(routes, locations, nearby);
  const form = node("form", undefined, "map-filter");
  form.setAttribute("role", "search");
  const text = node("input");
  text.type = "search";
  text.maxLength = 120;
  text.autocomplete = "off";
  text.placeholder = guide ? t("搜索物品或获取说明", "Search items or instructions")
    : graces ? t("输入赐福名称", "Site of Grace name")
    : places ? t("输入地点名称", "Place name") : t("搜索物品、地区或地点", "Item, region or place");
  text.setAttribute("aria-label", text.placeholder);
  text.value = filter.get("q") ?? "";
  const method = node("select");
  method.setAttribute("aria-label", t("获取方式", "Acquisition method"));
  method.append(new Option(t("全部获取方式", "All methods"), ""));
  for (const key of mapMethods(owner)) method.append(new Option(label(key), key));
  method.value = filter.get("method") ?? "";
  const type = node("select");
  type.setAttribute("aria-label", t("物品类型", "Item type"));
  type.append(new Option(t("全部物品类型", "All item types"), ""));
  for (const key of itemTypes) type.append(new Option(entryTypeLabel(key), key));
  type.value = filter.get("entity_type") ?? "";
  const edition = node("select");
  edition.setAttribute("aria-label", t("物品归属", "Item scope"));
  edition.append(new Option(t("本篇与 DLC", "All content"), ""));
  for (const key of itemScopes) edition.append(new Option(scopeLabel(key), key));
  edition.value = filter.get("scope") ?? "";
  const region = node("select");
  region.setAttribute("aria-label", t("地区", "Region"));
  const groupOption = "|selected|";
  const fillRegions = (values: MapRoutes["regions"]) => {
    const selected = filter.get("region") ?? "";
    region.replaceChildren(new Option(t("全部地区", "All regions"), ""));
    if (multiRegion) region.append(new Option(regionCount, groupOption));
    for (const item of values) region.append(new Option(isEn() ? item.id : item.name, item.id));
    if (selected && !values.some(v => v.id === selected)) region.append(new Option(selected, selected));
    region.value = multiRegion ? groupOption : selected;
  };
  fillRegions([]);
  const submit = node("button", t("查找", "Search"), "button button--primary");
  submit.type = "submit";
  const reset = link(mode === "routes" ? "#/map" : "#/map?view=" + mode, t("重置", "Reset"));
  const location = node("select");
  const fillLabels = (items: MapRoutes["text_locations"] = []) => {
    const selected = filter.get("location") ?? "";
    location.replaceChildren(new Option(t("全部指引地名", "All location labels"), ""));
    for (const item of items) location.append(new Option(`${item.name} (${item.article_total})`, item.name));
    if (selected && !items.some(v => v.name === selected)) location.append(new Option(selected, selected));
    location.value = selected;
  };
  if (guide) {
    form.classList.add("map-filter--guide");
    form.append(text);
    if (byName) {
      location.setAttribute("aria-label", t("指引中的地名", "Location label in the guide"));
      fillLabels();
      form.append(location);
    }
    form.append(type);
    if (byName) form.append(method);
    form.append(submit, reset);
  } else {
    const count = [region, type, edition, method].filter(select => select.value).length;
    const filters = button(t("筛选", "Filters") + (count ? " · " + count : ""), () => {
      filters.setAttribute("aria-expanded", String(form.classList.toggle("map-filter--open")));
    });
    filters.className = "map-filter-more button button--quiet";
    filters.setAttribute("aria-expanded", "false");
    const search = node("div", undefined, "map-search");
    text.name = "query";
    search.append(text);
    form.append(search, region, type, edition, method, submit, filters, reset);
  }
  const apply = () => {
    const next = keep(filter, ...targets, "within_m");
    if (!guide && !graceId && text.value.trim() !== (filter.get("q") ?? "")) {
      for (const target of targets) next.delete(target);
    }
    if (byName) {
      if (location.value) next.set("location", location.value);
      else next.delete("location");
    }
    if (pendingDistance) next.set("within_m", pendingDistance);
    if (mode !== "routes") next.set("view", mode);
    if (text.value.trim()) next.set("q", text.value.trim());
    if (method.value) next.set("method", method.value);
    if (type.value) next.set("entity_type", type.value);
    if (edition.value) next.set("scope", edition.value);
    if (region.value === groupOption) setMapRegions(next, selectedRegions);
    else if (region.value) next.set("region", region.value);
    navigate(retainView(next));
  };
  form.onsubmit = e => { e.preventDefault(); apply(); };
  location.onchange = method.onchange = region.onchange = type.onchange = edition.onchange = apply;
  const scope = node("div", undefined, "map-scope");
  const points = node("div", undefined, "map-points");
  const result = node("div", undefined, "map-results");
  const world = node("div", undefined, "map-overview");
  const rail = node("div", undefined, "map-rail");
  const resultsOnMap = node("section", undefined, "map-matches");
  const drawWorld = !guide;
  const browse = node("div", undefined, "map-browse");
  browse.classList.toggle("has-region", mode === "routes" && !graceId && (filter.has("region") || multiRegion));
  if (drawWorld) {
    shell.classList.add("has-atlas");
    rail.append(resultsOnMap, result);
    browse.append(world, rail);
  } else browse.append(world, result);
  if (guide) {
    const title = byName ? t("游戏内获取指引", "In-game acquisition guide") : t("作者获取指引", "Author’s acquisition guide");
    intro.textContent = byName
      ? t("按游戏内指引查找物品。点地名可看标注同一地名的其他物品。", "Select a location label to find other items with the same label. Instructions are in Chinese.")
      : t("仅列出作者明确说明获取方式的物品。", "Only items with acquisition instructions from the author are listed. Instructions are in Chinese.");
    shell.append(node("h1", title, "map-guide-title"), intro);
  } else {
    shell.append(nav);
    if (graceId || graces) shell.append(intro);
  }
  shell.append(form, scope, points, browse);
  host.replaceChildren(shell);

  const state = (message: string, retry?: () => void) => {
    result.replaceChildren(node("p", message));
    if (retry) result.append(button(t("重试", "Retry"), retry));
  };
  const shown = (data: MapRoutes | MapPlaces | MapGraces, signal: AbortSignal) => {
    scope.replaceChildren();
    if (pendingDistance) scope.append(node("p", t(
      `选择赐福后，按直线 ${pendingDistance} 米筛选。下方数量含所有距离。`,
      `Choose a Site of Grace to filter within ${pendingDistance} m. Counts include all distances.`,
    )));
    if ("regions" in data && graceId) {
      const ref = data.items[0]?.grace_refs?.find(item => item.id === graceId);
      const title = node("strong", t("当前赐福附近", "Near the selected Site of Grace"));
      scope.append(title);
      const identify = (site: NonNullable<typeof ref>) => {
        const name = displayEntryNames(site.name, site.name_en).primary;
        title.textContent = t(`「${name}」附近`, `Near ${name}`);
        if (site.identity === "entity" && site.entity_id) title.after(link(entryHash(site.entity_id), t("赐福词条", "Site entry")));
        if (site.identity === "text") title.after(node("small", t("按名称归组", "Grouped by name")));
      };
      if (ref) identify(ref);
      const distance = node("select", undefined, "map-distance");
      distance.setAttribute("aria-label", t("距赐福的直线距离", "Straight-line distance to the Site of Grace"));
      distance.append(new Option(t("不限距离", "Any distance"), ""));
      const current = filter.get("within_m") ?? "";
      const steps = new Set([25, 50, 100, 250, 500, 1000]);
      if (current && Number.isSafeInteger(+current) && +current >= 1 && +current <= 10000) steps.add(+current);
      for (const m of [...steps].sort((a, b) => a - b)) {
        distance.append(new Option(t(`直线 ${m} 米内`, `Within ${m} m`), String(m)));
      }
      distance.value = current;
      distance.onchange = () => {
        const next = new URLSearchParams(filter);
        if (distance.value) next.set("within_m", distance.value);
        else next.delete("within_m");
        navigate(retainView(next));
      };
      scope.append(distance);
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
        scope.append(node("strong", displayEntryNames(item.name, item.name_en).primary));
        scope.append(link(mapHash(new URLSearchParams({ entity_id: item.entity_id })), t("该物品的全部线索", "All clues for this item")));
      }
    } else if ("regions" in data && filter.has("place_id")) {
      const { location } = placeName(data.items[0] ?? { region: null, region_zh: null, location: null, location_zh: null });
      if (location) scope.append(link(entryHash(filter.get("place_id")!), location));
      scope.append(link("#/map?view=places", t("选择其他地点", "Change place")));
    }
    if ("regions" in data && filter.has("entity_id") && !filter.has("acquisition_id") && !filter.has("route_id")) {
      const entry = data.items[0];
      if (entry) scope.append(link(entryHash(entry.entity_id), displayEntryNames(entry.name, entry.name_en).primary));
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
    if (!multiRegion) {
      bar.append(node("strong", region.selectedOptions[0]?.textContent || filter.get("region")!), clear);
      return bar;
    }
    const group = node("details");
    const list = node("div", undefined, "map-selected-list");
    for (const id of selectedRegions) {
      const name = [...region.options].find(option => option.value === id)?.textContent || id;
      const remove = button(name + " ×", () => selectRegions(selectedRegions.filter(other => other !== id)));
      remove.setAttribute("aria-label", t(`移除${name}`, `Remove ${name}`));
      list.append(remove);
    }
    group.append(node("summary", regionCount), list);
    bar.append(group, clear);
    return bar;
  };
  let worldBuild: string | undefined;
  let disposeWorld: (() => void) | undefined;
  let matches: Landmark[] = [];
  if (drawWorld && mode === "routes" && !graceId) {
    const close = attachSuggestions(form, api, [owner], () => [], item => {
      const params = keep(filter, ...sharedFilters);
      if (item.type === "location") {
        const site = matches.find(row => row.entity_id === item.id);
        if (site?.grace_id) params.set("grace_id", site.grace_id);
        else if (site) params.set("place_id", site.entity_id);
        else params.set("q", displayEntryNames(item.name, item.name_en).primary);
      } else {
        if (!itemTypes.some(type => type === item.type)) return;
        params.set("entity_id", item.id);
      }
      return mapHash(params);
    });
    session.signal.addEventListener("abort", close, { once: true });
  }
  let focusPoint: ((point: Landmark) => void) | undefined;
  let lastMatches: string | undefined;
  let direction = new Map<Landmark, string>();
  function limitView(value: boolean) {
    active = { ...active, onlyVisible: value };
    write(active);
  }
  let latestRows: Landmark[] = [];
  function displayMatches(rows: Landmark[], detailed: boolean, kind: string, focus = false) {
    latestRows = rows;
    const search = filter.has("q") || filter.has("entity_id") || filter.has("place_id");
    if (focus && search && matches.length > 1) limitView(true);
    const all = search && (!active.onlyVisible || matches.length === 1);
    const visible = all ? (kind === "all" ? matches : matches.filter(row => row.kind === kind)) : detailed ? rows : [];
    const state = kind + (all ? "*" : "") + visible.map(pointKey).join("|");
    if (state === lastMatches && !focus) return;
    lastMatches = state;
    resultsOnMap.replaceChildren();
    if (!visible.length && (!search || !matches.length || kind === "off")) return;
    const heading = node("h3", (all ? t("匹配标记", "Matching pins") : t("视野内", "In view")) + " · " + visible.length);
    if (search && matches.length > 1) {
      const toggle = button(all ? t("只看图内", "In view") : t("所有匹配", "All matches"), () => {
        limitView(all);
        displayMatches(latestRows, detailed, kind);
        resultsOnMap.querySelector("button")?.focus({ preventScroll: true });
      });
      toggle.className = "text-link";
      heading.append(toggle);
    }
    const list = node("ul");
    const more = button(t("显示更多标记", "More pins"), append);
    function append() {
      const i = list.childElementCount;
      for (const point of visible.slice(i, i + 12)) {
        const row = node("li");
        const locate = button(pointTitle(point), () => focusPoint?.(point));
        locate.dataset.kind = point.kind;
        locate.dataset.routeKey = "focus/" + pointKey(point);
        const area = point.layer === "M10" ? t("幽影之地", "Shadow") : point.layer === "M01" ? t("地下", "Underground") : t("地表", "Surface");
        const regionName = [...region.options].find(o => o.value === point.region)?.textContent;
        const hint = point.named_only ? (point.named_references?.every(ref => ref.evidence_scope === "article")
          ? t("地点关联", "Linked") : t("文字提及", "Mention"))
          : regionName || [area, direction.get(point)].filter(Boolean).join(" · ");
        locate.setAttribute("aria-label", t("定位", "Locate ") + pointTitle(point) + " · " + hint);
        row.append(locate, node("small", hint),
          link(entryHash(point.entity_id), t("词条", "Entry")));
        row.title = typeName(point) + " · " + area;
        list.append(row);
      }
      more.hidden = list.childElementCount >= visible.length;
      if (i) list.scrollTop = (list.children[i] as HTMLElement).offsetTop - (list.firstElementChild as HTMLElement).offsetTop;
    }
    append();
    resultsOnMap.append(heading, list, more);
    if (focus) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
      resultsOnMap.scrollIntoView?.({ block: "center" });
    }
  }
  const worldRequest = (endpoint: "basemap" | "landmarks" | "grace-pins", params = new URLSearchParams()) =>
    api.worldData(endpoint, params, session.signal).catch(() => undefined);
  let previewView: WorldAtlasState | undefined;
  function clearLoading() {
    if (world.querySelector(".world-atlas[aria-busy=true]")) disposeWorld?.();
    world.querySelector(".map-loading")?.remove();
    if (!worldBuild) assets = undefined;
    previewView = undefined;
  }
  function readWorld() {
    const pins = new URLSearchParams(filter);
    const itemSearch = !places && !graces && filter.has("q");
    if (itemSearch) {
      pins.set("item_q", filter.get("q")!);
      pins.delete("q");
    }
    const sites = new URLSearchParams(filter);
    if (places && !sites.has("entity_type")) sites.set("entity_type", "location");
    const sheet = worldRequest("basemap");
    const loading = world.querySelector(".map-loading");
    // Cold route assembly can take seconds. Keep the map usable without joining any unverified pins.
    const timer = window.setTimeout(async () => {
      const basemap = await sheet;
      if (session.signal.aborted || api.datasetId !== owner || loading?.parentElement !== world
        || !isMapSheetSet(basemap) || (active.build && active.build !== basemap.build_id)) return;
      disposeWorld = mountWorldAtlas(world, {
        regions: [], basemap, loading: true, signal: session.signal, initial: active.world,
        select: () => {}, save: view => { previewView = { ...view, selected: filter.get("region") ?? undefined }; },
      });
    }, 220);
    session.signal.addEventListener("abort", () => window.clearTimeout(timer), { once: true });
    return Promise.all([
      sheet,
      graces || graceId ? undefined : worldRequest("landmarks", sites),
      places ? undefined : worldRequest("grace-pins", pins),
      itemSearch && !graceId ? worldRequest("grace-pins", filter) : undefined,
    ]);
  }
  let assets: ReturnType<typeof readWorld> | undefined;
  async function showWorld(data: MapRoutes | MapGraces | MapPlaces, signal: AbortSignal) {
    if (worldBuild === data.build_id) return;
    let overview: Pick<MapRoutes, "regions"> = "regions" in data ? data : { regions: [] };
    if (!("regions" in data) || filter.has("region") || multiRegion) {
      const params = "regions" in data ? new URLSearchParams(filter) : new URLSearchParams();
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
    const [sheet, landmarks, pins, named] = await (assets ?? []);
    if (signal.aborted || api.datasetId !== owner) return;
    const basemap = validBasemap(sheet, data.build_id) ? sheet : undefined;
    const refs = basemap && positions(landmarks, basemap);
    const near = basemap && positions(pins, basemap, true);
    const names = basemap && positions(named, basemap, true);
    const combined = [...(refs ?? []), ...(names ?? []), ...(near ?? [])];
    matches = [...new Map(combined.filter(row => !places || row.kind === "place").map(row => [pointKey(row), row])).values()];
    direction = directions(matches);
    fillRegions(overview.regions);
    worldBuild = data.build_id;
    const hadFocus = world.contains(document.activeElement);
    disposeWorld?.();
    world.replaceChildren();
    if (!overview.regions.length && !basemap) return;
    if (basemap && previewView?.revision === basemap.revision) {
      active = { ...active, world: previewView };
      write(active);
    }
    previewView = undefined;
    disposeWorld = mountWorldAtlas(world, {
      regions: overview.regions, selected: filter.get("region"), selectedRegions, initial: active.world, signal: session.signal,
      basemap, points: matches, query: filter.get("q") ?? undefined,
      itemName: "regions" in data && !graceId && data.article_total === 1 && data.items[0]
        ? displayEntryNames(data.items[0].name, data.items[0].name_en).primary : undefined,
      filtered: graces || places || [...filter.keys()].some(key => key !== "region" && key !== "regions"),
      bind: fn => { focusPoint = fn; }, onView: displayMatches,
      save: state => {
        active = { ...active, world: state };
        write(active);
      },
      select: id => {
        if (filter.get("region") === id) {
          result.querySelector("h2")?.focus();
          return;
        }
        write({ ...active, focus: "index/" + id, y: window.scrollY });
        selectRegions([id]);
      },
      searchVisible: ids => {
        if (!ids.length || session.signal.aborted || api.datasetId !== owner) return;
        if ((selectedRegions.length && [...selectedRegions].sort().join("|") === ids.join("|"))
          || (ids.length === 1 && filter.get("region") === ids[0])) {
          result.querySelector("h2")?.focus();
          return;
        }
        const world = active.world && ids.length === 1 ? { ...active.world, selected: ids[0] } : active.world;
        write({ ...active, world, focus: "world-visible", y: window.scrollY });
        selectRegions(ids);
      },
    });
    if (hadFocus) world.querySelector<HTMLElement>(".world-viewport")?.focus({ preventScroll: true });
  }
  async function showMarkers(build: string, signal: AbortSignal, restore: boolean) {
    const openItem = options.openItem;
    if (!openItem || !options.markersAvailable || mode !== "routes" || graceId || multiRegion) return;
    try {
      const [module, data] = await Promise.all([import("./points"), api.mapPoints(filter, build, signal)]);
      if (signal.aborted || api.datasetId !== owner || data.build_id !== build || data.availability !== "available") return;
      let timer: ReturnType<typeof setTimeout> | undefined;
      signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
      module.showPoints(points, data, active.spatial, state => {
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
  async function load(cursors: string[], restore = false) {
    if (guide && (mode !== "routes" || ["regions", "region", "place_id", "grace_id", "within_m", "scope"].some(k => query.has(k))
      || (!byName && query.has("location")))) {
      state(t("这份指引没有对应的地点或范围。", "This guide does not cover the selected area or location."));
      result.append(link("#/map", t("查看全部获取指引", "View all instructions")));
      return;
    }
    if (!validMapRegionQuery(query, mode)) {
      state(t("地区组合无效，请重新选取。", "Invalid region selection. Choose again."));
      result.append(link(reset.hash, t("清除筛选", "Clear filters")));
      return;
    }
    request?.abort();
    world.querySelector(".map-lookups")?.remove();
    points.replaceChildren();
    const current = request = new AbortController();
    const { signal } = current;
    const params = new URLSearchParams(filter);
    params.set("limit", String(PAGE_SIZE));
    if (grouped) params.set("group_by", "article");
    if (cursors.length) params.set("cursor", cursors.at(-1)!);
    result.setAttribute("aria-busy", "true");
    state(t("正在整理地点线索…", "Loading locations…"));
    if (drawWorld && !assets) {
      world.replaceChildren(node("div", t("正在载入地图…", "Loading map…"), "map-loading"));
      assets = readWorld();
    }
    try {
      const data = await api.mapPage(mode, params, signal);
      if (signal.aborted || api.datasetId !== owner) return;
      if (active.build && active.build !== data.build_id && cursors.length) return void load([]);
      const same = active.build === data.build_id;
      active = { key, cursors, build: data.build_id, spatial: same ? active.spatial : undefined,
        openRoutes: same && restore && Array.isArray(saved?.openRoutes) ? saved.openRoutes : [],
        world: same ? active.world : undefined, onlyVisible: same && active.onlyVisible };
      write(active);
      if (data.availability === "no_data") {
        clearLoading();
        world.replaceChildren();
        state(t("此版没有可用的地点索引。", "No location index for this edition."));
        return;
      }
      if (guide) {
        if (byName && "regions" in data) fillLabels(data.text_locations);
      } else if (drawWorld) await showWorld(data, signal);
      if (signal.aborted || api.datasetId !== owner) return;
      shown(data, signal);
      if (!guide && data.total && data.marker_status === "verified_subset") void showMarkers(data.build_id, signal, restore);
      const status = "regions" in data
        ? t(`${data.article_total} 篇词条 · ${data.total} 条获取线索`, enCount(data.article_total, "entry", "entries") + " · " + enCount(data.total, "clue"))
        : "article_total" in data
        ? t(`${data.total} 处赐福参照 · ${data.article_total} 篇词条 · ${data.route_total} 条线索`,
          enCount(data.total, "grace reference") + " · " + enCount(data.article_total, "entry", "entries") + " · " + enCount(data.route_total, "clue"))
        : t(`${data.total} 个地点 · ${data.route_total} 条线索`, enCount(data.total, "place") + " · " + enCount(data.route_total, "clue"));
      const heading = node("h2", status);
      heading.tabIndex = -1;
      heading.setAttribute("role", "status");
      const pageTotal = "article_route_totals" in data && data.article_route_totals ? data.article_total : data.total;
      const paging = () => {
        const actions = node("div", undefined, "map-pages");
        const prev = button(t("上一页", "Previous"), () => void load(cursors.slice(0, -1)));
        prev.disabled = !cursors.length;
        const next = button(t("下一页", "Next"), () => void load([...cursors, data.next_cursor!]));
        next.disabled = !data.next_cursor;
        actions.append(prev, node("span", `${cursors.length + 1} / ${Math.ceil(pageTotal / PAGE_SIZE)}`), next);
        return actions;
      };
      const top = node("div", undefined, "map-result-head");
      top.append(heading);
      if (canGroup && "regions" in data && (data.total > data.article_total || !grouped)) {
        const toggles = node("div", undefined, "map-grouping");
        const all = new URLSearchParams(filter);
        all.set("list", "clues");
        const items = link(mapHash(filter), t("按物品", "By item"));
        const clues = link(mapHash(all), t("按线索", "By clue"));
        (grouped ? items : clues).setAttribute("aria-current", "page");
        items.dataset.routeKey = "by-item";
        clues.dataset.routeKey = "by-clue";
        toggles.append(items, clues);
        top.append(toggles);
      }
      const many = pageTotal > PAGE_SIZE;
      if (many) top.append(paging());
      result.replaceChildren(top);
      if (multiRegion || ("regions" in data && filter.has("region"))) result.prepend(selectionBar());
      if (data.total) {
        if (!drawWorld && "article_route_totals" in data && data.article_route_totals && data.total > data.article_total) {
          result.append(node("p", graceId
            ? t("每件物品先列最近的一条线索，可查看该物品的其余来源。", "One nearest clue per item. Open all its clues to see other sources.")
            : t("每件物品先列一条线索，可查看该物品在当前筛选下的全部来源。", "One clue per item. Open all its clues to see every source matching the filters."),
          "map-group-hint"));
        }
        result.append("regions" in data ? routeList(data, filter, options, signal)
          : "article_total" in data ? graceList(data, pendingDistance ? query : filter) : placesList(data, filter));
        if (matches.length && focusPoint) {
          for (const entry of result.querySelectorAll<HTMLElement>(".map-clues__item, .map-places > li > a")) {
            const point = locateEntry(matches, entry.dataset.routeKey!, "regions" in data ? data.items : []);
            if (!point) continue;
            const caption = point.kind === "grace" ? t("定位赐福", "Locate grace")
              : point.kind === "place" ? t("定位地点", "Locate place") : t("图上定位", "Locate");
            const locate = button(caption, () => focusPoint?.(point));
            locate.setAttribute("aria-label", caption + " · " + pointTitle(point));
            locate.className = "text-link map-locate";
            entry.after(locate);
          }
        }
        const showOnly = restore && !saved && (filter.has("route_id") || filter.has("acquisition_id"));
        for (const panel of result.querySelectorAll<HTMLDetailsElement>(".map-route-detail[data-route-id]")) {
          if (showOnly || active.openRoutes?.includes(panel.dataset.routeId!)) panel.open = true;
        }
        if (many) result.append(paging());
      } else if (matches.length) {
        result.replaceChildren(node("p", t("仅有地图标记，暂无关联的获取线索。", "Map markers only. No linked acquisition clues."), "muted"));
      } else {
        result.append(node("p", t("没有匹配的线索。试试其他名称或放宽筛选。", "No clues found. Try another name or remove a filter.")));
        if (sharedFilters.some(field => filter.has(field))) {
          result.append(link(mapHash(keep(query, "q", "entity_id", "place_id", "grace_id", "view")),
            t("清除筛选后再查", "Search without filters")));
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
            if (restore && saved?.focus === jump.dataset.routeKey && document.activeElement === document.body) {
              jump.focus({ preventScroll: true });
            }
          }
        }).catch(() => {});
      }
      if (restore && saved?.build === data.build_id) {
        if (saved.focus) {
          const focus = [...shell.querySelectorAll<HTMLElement>("[data-route-key]")].find(el => el.dataset.routeKey === saved.focus);
          const group = focus?.closest<HTMLDetailsElement>(".map-other-graces");
          if (group) group.open = true;
          focus?.focus({ preventScroll: true });
        }
        rail.scrollTop = saved.listY ?? 0;
        if (typeof saved.y === "number" && Number.isFinite(saved.y)) window.scrollTo({ top: saved.y, behavior: "instant" });
      } else if (restore && carry?.jump) {
        if (world.getBoundingClientRect().top < 0) world.scrollIntoView?.({ block: "start", behavior: "instant" });
        if (carry.jump === "region") heading.focus({ preventScroll: true });
      } else if (!restore) {
        heading.focus({ preventScroll: true });
        top.scrollIntoView?.({ block: "start", behavior: "instant" });
      }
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
      state(t("暂时无法读取这些线索。", "These clues could not be loaded."), () => void load(cursors));
    } finally {
      if (!signal.aborted) result.removeAttribute("aria-busy");
    }
  }
  const openRoutes = () => [...result.querySelectorAll<HTMLElement>(".map-route-detail[open][data-route-id]")]
    .map(panel => panel.dataset.routeId!);
  shell.addEventListener("toggle", e => {
    if (!(e.target instanceof HTMLDetailsElement) || !e.target.matches(".map-route-detail") || !result.contains(e.target)) return;
    active = { ...active, openRoutes: openRoutes() };
    write(active);
  }, { capture: true, signal: session.signal });
  shell.addEventListener("click", e => {
    if (!(e.target instanceof Element)) return;
    const target = e.target.closest<HTMLElement>("a[href]");
    if (target && !e.ctrlKey && !e.metaKey && !e.shiftKey && !e.altKey && e.button === 0) {
      const focus = target.dataset.routeKey ?? target.closest<HTMLElement>(".map-route-detail")?.dataset.routeId;
      active = { ...active, focus, y: window.scrollY, listY: rail.scrollTop, openRoutes: openRoutes() };
      write(active);
    }
  }, { capture: true, signal: session.signal });
  void load(active.cursors, true);
  return () => { request?.abort(); session.abort(); };
}

import { element, textLink } from "../dom";
import type { ApiClient } from "../api/client";
import type { MapRoutes, RouteClue } from "../api/map-routes";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import { applyMapLocation } from "./acquisition-view";

function mapLink(query: URLSearchParams, title: string) {
  const anchor = textLink("#/map?" + query, title);
  return anchor;
}

function decorateRecords(
  section: HTMLElement, data: MapRoutes, entityId: string, signal: AbortSignal,
) {
  const list = section.querySelector(".acquisition-list");
  if (!list) return;
  if (data.dataset_id === "eldenring" && isEn()) {
    for (const link of section.querySelectorAll<HTMLAnchorElement>('[data-relation="location"] a')) {
      const names = new Set(data.items.filter(row => row.entity_id === entityId && row.source_kind === "place_link"
        && row.evidence_scope === "article" && row.precision === "place" && row.place_id
        && entryHash(row.place_id) === link.hash && row.location_zh === link.textContent).map(row => row.location?.trim()));
      const [name] = names;
      if (name && names.size === 1) link.textContent = name;
    }
  }
  const rows = new Map<string, RouteClue | null>();
  for (const row of data.items) {
    if (!row.acquisition_id || row.evidence_scope !== "member" || row.source_kind !== "acquisition") continue;
    rows.set(row.acquisition_id, rows.has(row.acquisition_id) ? null : row);
  }
  function update() {
    const cards = list!.querySelectorAll<HTMLElement>(".acquisition-card[data-acquisition-id]:not(.acquisition-card--aggregated)");
    for (const card of cards) {
      const row = rows.get(card.dataset.acquisitionId!);
      if (!row || card.querySelector(".acquisition-location-links")) continue;
      if (data.dataset_id === "eldenring" && row.entity_id === entityId) applyMapLocation(card, row);
      const links = element("div", "acquisition-location-links");
      if (row.guide_source && row.location) {
        links.append(mapLink(new URLSearchParams({ location: row.location }),
          t(`同样标注「${row.location}」的物品`, `Items labelled “${row.location}”`)));
      }
      if (data.total > 1 && (row.region || row.location || row.grace_refs?.length)) {
        links.append(mapLink(new URLSearchParams({ route_id: row.route_id }), t("单独查看这条线索", "View this clue")));
      }
      const refs = row.grace_refs ?? [];
      const more = element("details");
      if (refs.length > 2) {
        const caption = element(
          "summary",
          undefined,
          t("按赐福查找附近物品", "Find nearby items by Site of Grace"),
        );
        more.append(caption);
        links.append(more);
      }
      for (const grace of refs) {
        const name = displayEntryNames(grace.name, grace.name_en).primary;
        const title = refs.length > 2 ? name : t(`查看「${name}」附近的物品`, `Items near ${name}`);
        (refs.length > 2 ? more : links).append(mapLink(new URLSearchParams({ grace_id: grace.id }), title));
      }
      if (links.childElementCount) card.append(links);
    }
  }
  update();
  const observer = new MutationObserver(update);
  observer.observe(list, { childList: true });
  signal.addEventListener("abort", () => observer.disconnect(), { once: true });
}

export async function acquisitionMapLink(
  api: Pick<ApiClient, "mapPage" | "datasetId"> & Partial<Pick<ApiClient, "worldData">>,
  build: string, id: string, isPlace: boolean,
  acquisition: HTMLElement | null, signal: AbortSignal,
) {
  const dataset = api.datasetId;
  const guide = dataset === "convergence" || dataset === "the-hollow-throne";
  if ((dataset !== "eldenring" && (!guide || isPlace)) || signal.aborted || (!isPlace && !acquisition)) return;
  const field = isPlace ? "place_id" : "entity_id";
  const jump = new URLSearchParams({ [field]: id });
  const query = new URLSearchParams(jump);
  query.set("limit", isPlace ? "1" : "50");
  const data = await api.mapPage("routes", query, signal);
  if (signal.aborted || api.datasetId !== dataset || data.dataset_id !== dataset || data.build_id !== build) return;
  let title: string;
  if (data.availability === "available" && data.total && data.items.length) {
    if (!isPlace && acquisition) decorateRecords(acquisition, data, id, signal);
    title = guide ? t("查看获取指引", "Acquisition guide")
      : isPlace ? t("此地的物品", "Items here") : t("按地点查看线索", "Browse locations");
  } else {
    if (!isPlace || data.availability !== "empty" || data.total || data.items.length
      || !api.worldData || !/^er:place:[0-9]{1,20}$/.test(id)) return;
    const result = await Promise.all([
      api.worldData("basemap", new URLSearchParams(), signal),
      api.worldData("landmarks", new URLSearchParams({ place_id: id, entity_type: "location" }), signal),
      import("../map/world-tiles"), import("../map/world-points"),
    ]).catch(() => null);
    if (!result || signal.aborted || api.datasetId !== dataset) return;
    const [map, sites, { validBasemap }, { positions }] = result;
    const points = validBasemap(map, build) && positions(sites, map);
    if (!points || !points.length || points.some(p => p.kind !== "place" || p.entity_id !== id || p.named_only)) return;
    title = t("在地图上查看", "View on map");
  }
  const anchor = mapLink(jump, title);
  anchor.classList.add("acquisition-map-link");
  return anchor;
}

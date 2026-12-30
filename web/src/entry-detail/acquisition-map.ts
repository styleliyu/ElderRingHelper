import { button, element, textLink } from "../dom";
import { permanentError, temporaryFailure, type ApiClient } from "../api/client";
import type { MapRoutes, RouteClue } from "../api/map-routes";
import { displayEntryNames, isEn, t } from "../i18n";
import { entryHash } from "../router";
import { acquisitionDetails, applyMapLocation } from "./acquisition-view";

const retryClass = "text-link acquisition-map-retry";

function startRetry(action: HTMLButtonElement) {
  if (action.ariaBusy) return false;
  action.ariaBusy = "true";
  action.textContent = t("重试中…", "Retrying");
  return true;
}

function mapLink(query: URLSearchParams, title: string) {
  return textLink("#/map?" + query, title);
}

function failedRead(error: unknown) {
  return permanentError(error) ? undefined : null;
}

function decorateRecords(
  api: Pick<ApiClient, "mapPage" | "datasetId">, section: HTMLElement, data: MapRoutes, entityId: string, signal: AbortSignal,
) {
  const list = section.querySelector(".acquisition-list");
  if (!list) return;
  const rows = new Map<string, RouteClue | null>();
  const items: RouteClue[] = [];
  const retry = data.next_cursor ? button("", undefined, retryClass) : null;
  const cards = () => list.querySelectorAll<HTMLElement>(".acquisition-card[data-acquisition-method]:not(.acquisition-card--aggregated)");
  function append(page: MapRoutes) {
    items.push(...page.items);
    for (const row of page.items) {
      if (!row.acquisition_id || row.evidence_scope !== "member" || row.source_kind !== "acquisition") continue;
      rows.set(row.acquisition_id, rows.has(row.acquisition_id) ? null : row);
    }
    update();
    if (page.next_cursor || data.dataset_id !== "eldenring" || !isEn()) return;
    for (const link of section.querySelectorAll<HTMLAnchorElement>('[data-relation="location"] a')) {
      const names = new Set(items.filter(row => row.entity_id === entityId && row.source_kind === "place_link"
        && row.evidence_scope === "article" && row.precision === "place" && row.place_id
        && entryHash(row.place_id) === link.hash && row.location_zh === link.textContent).map(row => row.location?.trim()));
      const [name] = names;
      if (name && names.size === 1) link.textContent = name;
    }
  }
  function update() {
    if (retry?.parentNode && !section.contains(retry)) list!.before(retry);
    for (const card of cards()) {
      const row = rows.get(card.dataset.acquisitionId!);
      if (row === null) {
        const links = card.querySelector(".acquisition-location-links");
        if (links) {
          const details = links.parentElement!;
          links.remove();
          if (details.childElementCount === 1) details.remove();
        }
        applyMapLocation(card, null);
      }
      if (!row || row.method !== card.dataset.acquisitionMethod || !row.member_id
        || (row.entity_id !== entityId && row.member_id !== entityId)
        || card.querySelector(".acquisition-location-links")) continue;
      const member = /^er-ap:\d+:\d+:(er:[a-z_]+:\d+)$/.exec(row.acquisition_id!)?.[1];
      if (member && member !== row.member_id) continue;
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
      if (links.childElementCount) acquisitionDetails(card).append(links);
    }
  }
  append(data);
  const observer = new MutationObserver(() => {
    update();
    if (retry) request();
  });
  observer.observe(list, { childList: true });
  signal.addEventListener("abort", () => observer.disconnect(), { once: true });
  if (!retry) return;

  // Keep confirmed clues usable while later pages load. Retry only the interrupted page.
  const seen = new Set<string>();
  let cursor: string | null = data.next_cursor;
  const missing = () => {
    const target = list.querySelector(".acquisition-card--target");
    const browsing = !target && (section.querySelector('.acquisition-more-toggle[aria-expanded="true"]')
      || section.querySelector<HTMLSelectElement>(".acquisition-filter select")?.value);
    return [...cards()].some(card => card.dataset.acquisitionId && !rows.has(card.dataset.acquisitionId)
      && (browsing || card === target || card.querySelector(".acquisition-details[open]")));
  };
  const more = async () => {
    if (signal.aborted || !startRetry(retry)) return;
    while (cursor && items.length < data.total) {
      const query = new URLSearchParams({ entity_id: entityId, limit: "50", cursor });
      const page = await api.mapPage("routes", query, signal).catch(failedRead);
      if (signal.aborted || api.datasetId !== data.dataset_id) return;
      if (page === undefined) {
        cursor = null;
        break;
      }
      if (!page || page.dataset_id !== data.dataset_id || page.build_id !== data.build_id || page.total !== data.total
        || !page.items.length || items.length + page.items.length > data.total
        || !!page.next_cursor !== (items.length + page.items.length < data.total)
        || (page.next_cursor && (page.next_cursor === cursor || seen.has(page.next_cursor)))) {
        retry.removeAttribute("aria-busy");
        retry.textContent = t("部分地点线索未载入，重试", "Retry missing location clues");
        if (!retry.parentNode) {
          const target = list.querySelector<HTMLElement>(".acquisition-card--target");
          if (target && !rows.has(target.dataset.acquisitionId!)) target.append(retry);
          else list.before(retry);
        }
        return;
      }
      seen.add(cursor);
      cursor = page.next_cursor;
      append(page);
      if (!missing()) break;
    }
    if (document.activeElement === retry) {
      const card = retry.closest(".acquisition-card");
      (card?.querySelector<HTMLElement>(".acquisition-details > summary")
        ?? section.querySelector<HTMLElement>(".acquisition-map-link"))?.focus({ preventScroll: true });
    }
    retry.removeAttribute("aria-busy");
    retry.remove();
  };
  const request = () => {
    if (cursor && !retry.parentNode && missing()) void more();
  };
  retry.onclick = more;
  list.addEventListener("toggle", request, { capture: true, signal });
  request();
}

export async function acquisitionMapLink(
  api: Pick<ApiClient, "mapPage" | "datasetId"> & Partial<Pick<ApiClient, "worldData">>,
  build: string, id: string, isPlace: boolean,
  acquisition: HTMLElement | null, signal: AbortSignal,
): Promise<HTMLAnchorElement | HTMLButtonElement | undefined> {
  const dataset = api.datasetId;
  const guide = dataset === "convergence" || dataset === "the-hollow-throne";
  if ((dataset !== "eldenring" && (!guide || isPlace)) || signal.aborted || (!isPlace && !acquisition)) return;
  const field = isPlace ? "place_id" : "entity_id";
  const jump = new URLSearchParams({ [field]: id });
  const query = new URLSearchParams(jump);
  query.set("limit", isPlace ? "1" : "50");
  const active = () => !signal.aborted && api.datasetId === dataset;
  function retryButton() {
    const retry = button(isPlace ? t("重试地图", "Retry map") : t("重试地点", "Retry"), async () => {
      if (!active() || !retry.isConnected || !startRetry(retry)) return;
      const next = await acquisitionMapLink(api, build, id, isPlace, acquisition, signal);
      if (!active() || !retry.isConnected) return;
      if (next instanceof HTMLButtonElement) {
        retry.textContent = next.textContent;
        retry.removeAttribute("aria-busy");
        return;
      }
      const focus = document.activeElement === retry && (next ?? retry.parentElement?.querySelector<HTMLElement>("a, .section-collapse-toggle"));
      if (next) retry.replaceWith(next);
      else retry.remove();
      if (focus) focus.focus({ preventScroll: true });
    }, retryClass);
    if (!isPlace) retry.title = t("重试地点线索", "Retry locations");
    return retry;
  }
  const data = await api.mapPage("routes", query, signal).catch(failedRead);
  if (!active()) return;
  if (data === null) return retryButton();
  if (!data || data.dataset_id !== dataset || data.build_id !== build) return;
  let title: string;
  if (data.availability === "available" && data.total && data.items.length) {
    if (!isPlace && acquisition) decorateRecords(api, acquisition, data, id, signal);
    title = guide ? t("查看获取指引", "Acquisition guide")
      : isPlace ? t("此地的物品", "Items here") : t("按地点查看线索", "Browse locations");
  } else {
    if (!isPlace || data.availability !== "empty" || data.total || data.items.length
      || !api.worldData || !/^er:place:[0-9]{1,20}$/.test(id)) return;
    const result = await Promise.all([
      api.worldData("basemap", new URLSearchParams(), signal),
      api.worldData("landmarks", new URLSearchParams({ place_id: id, entity_type: "location" }), signal),
      import("../map/world-tiles"), import("../map/world-points"),
    ]).catch(error => temporaryFailure(error) ? null : undefined);
    if (!active()) return;
    if (result === null) return retryButton();
    if (!result) return;
    const [map, sites, { validBasemap }, { positions }] = result;
    const points = validBasemap(map, build) && positions(sites, map);
    if (!points || !points.length || points.some(p => p.kind !== "place" || p.entity_id !== id || p.named_only)) return;
    title = t("在地图上查看", "View on map");
  }
  const label = isPlace ? isEn() ? title : data.total ? "此地物品" : "地图定位"
    : guide ? t("获取指引", "Guide") : t("地点线索", "Locations");
  const anchor = mapLink(jump, label);
  anchor.title = title;
  anchor.classList.add("acquisition-map-link");
  return anchor;
}

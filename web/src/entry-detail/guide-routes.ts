import type { EntryDetailResponse } from "../api/types";
import { datasetIds } from "../dataset-selection";
import { ACQUISITION_LABELS_EN, t } from "../i18n";
import { selectionHref } from "../router";
import { LABELS } from "../search/catalog";
import "./guide-routes.css";

const METHODS = new Set([
  "pickup", "map_lot", "chest", "merchant", "enemy_drop", "boss_reward", "remembrance_exchange",
  "dragon_communion_exchange", "ash_duplication", "quest_reward", "crafting", "starting_equipment",
]);

export function guideRoutes(detail: EntryDetailResponse, dataset: string, ids: readonly string[]): HTMLElement | undefined {
  if (!Array.isArray(detail.mod_routes) || !detail.mod_routes.length || typeof dataset !== "string"
    || datasetIds([dataset])[0] !== dataset || !dataset.endsWith("-guide")) return;
  const entry = detail.entry;
  if (typeof entry?.entity_id !== "string") return;
  const prefix = `er:${entry.entity_type}:${dataset}-`;
  if (!entry.entity_id.startsWith(prefix) || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(entry.entity_id.slice(prefix.length))) return;
  const selected = datasetIds(ids);
  if (!selected.includes(dataset)) selected.unshift(dataset);
  const seen = new Set<string>();
  const nav = document.createElement("nav");
  nav.className = "guide-routes";
  const title = document.createElement("span");
  title.textContent = t("同地区获取", "More in this region");
  title.setAttribute("aria-hidden", "true");
  nav.setAttribute("aria-label", title.textContent);
  nav.append(title);
  for (const route of detail.mod_routes) {
    if (!route || !METHODS.has(route.method)) continue;
    const { region, method } = route;
    // Region facet keys are English proper names. The other catalog keys are lowercase identifiers.
    if (typeof region !== "string" || !/^[A-Z]/.test(region) || !Object.hasOwn(LABELS, region)) continue;
    const query = new URLSearchParams({ regions: region, acquisition_types: method });
    if (selected.length > 1) query.set("show", dataset);
    const hash = "#/search?" + query.toString();
    if (seen.has(hash)) continue;
    seen.add(hash);
    const link = document.createElement("a");
    link.className = "text-link guide-route";
    link.href = selectionHref(dataset, selected, hash);
    link.textContent = t(`${LABELS[region]} · ${LABELS[method]}`, `${region} · ${ACQUISITION_LABELS_EN[method]}`);
    link.title = t("筛选同地区、同途径获取的物品", "Find items in this region with the same acquisition method");
    nav.append(link);
  }
  return seen.size ? nav : undefined;
}

import type { DatasetChoice } from "../api/types";
import { isGuideDataset } from "../datasets";
import { t } from "../i18n";
import type { CatalogResponse } from "./catalog";
import { CATEGORIES, categoryCoverage } from "./categories";
import { CATALOG_FILTER_KEYS, parseSearchState, serializeSearchState, type SearchState } from "./state";

export const GROUP_SIZE = 6;
export const GROUP_SIZES = [GROUP_SIZE, 12, 24] as const;
export type GroupSize = typeof GROUP_SIZES[number];

export function groupSize(query: URLSearchParams): GroupSize {
  const values = query.getAll("per");
  if (values.length !== 1 || (query.get("mode") === "visual" && query.get("q")?.trim())) return GROUP_SIZE;
  return GROUP_SIZES.find(value => String(value) === values[0]) ?? GROUP_SIZE;
}

export function iconCount(choice: DatasetChoice, inventory?: CatalogResponse): number | undefined {
  const number = choice.catalog_summary?.illustrated ?? inventory?.illustrated ?? choice.mod_collection?.illustrated;
  return number != null && Number.isSafeInteger(number) && number >= 0 ? number : undefined;
}

export interface MultiView {
  state: SearchState;
  pages: Map<string, number>;
  per: GroupSize;
  show?: string;
}

export function readMultiView(query: URLSearchParams, ids: string[]): MultiView {
  const state = parseSearchState(query);
  // Legacy offsets and retained cursors belong to just one dataset.
  delete state.offset;
  delete state.cursor;
  if (state.query && !state.nameOnly) delete state.sort;
  const per = groupSize(query);
  const pages = new Map<string, number>();
  if (!state.visual || !state.query) {
    for (const id of ids) {
      const value = query.get(`page.${id}`);
      if (!value || !/^\d+$/.test(value)) continue;
      const page = Number(value);
      if (page > 1 && (page - 1) * per <= 1_000_000) pages.set(id, page);
    }
  }
  const show = query.get("show");
  return { state, pages, per, show: show && ids.includes(show) ? show : undefined };
}

export function multiSearchHash(view: MultiView, ids: string[]): string {
  const query = serializeSearchState(view.state);
  if (view.show && ids.includes(view.show)) query.set("show", view.show);
  if (view.per !== GROUP_SIZE && !(view.state.query && view.state.visual)) query.set("per", String(view.per));
  for (const id of ids) {
    const page = view.pages.get(id);
    if (page && page > 1) query.set(`page.${id}`, String(page));
  }
  return query.size ? `#/search?${query}` : "#/search";
}

export function supportsScope(choice: DatasetChoice, scope: SearchState["contentScope"]): boolean {
  if (scope === "all") return true;
  const cap = choice.capabilities?.content_scope;
  return cap ? cap.supported && cap.supported_scopes.includes(scope) : choice.id === "eldenring";
}

export function canFilterDiff(choice: DatasetChoice, inventory?: CatalogResponse): boolean {
  if (choice.id === "eldenring" || isGuideDataset(choice)) return false;
  if (inventory?.facets.mod_diff) return inventory.facets.mod_diff.some(row => row.count > 0);
  return inventory?.mod_diff_applicable !== false;
}

export function unsupportedFilter(
  choice: DatasetChoice, state: SearchState, inventory?: CatalogResponse,
): string | undefined {
  if (state.visual && state.query && !choice.capabilities?.visual_search) {
    return t("本库不支持按外观搜索", "Appearance search unavailable");
  }
  if (choice.capabilities?.catalog === false && (!state.query || state.entityTypes.length
      || state.requireAllTerms || state.catalogFilters || state.visual || state.nameOnly)) {
    return t("本库不支持图鉴筛选", "Gallery filters unavailable");
  }
  if (!supportsScope(choice, state.contentScope)) {
    return t("无法区分本体与 DLC", "Base game and DLC cannot be separated");
  }
  const filters = state.catalogFilters;
  if (filters?.illustrated && iconCount(choice, inventory) === 0) {
    return t("暂无已核实图标", "No verified icons");
  }
  const types = inventory?.type_counts ?? choice.catalog_summary?.type_counts;
  const selectedTypes = state.entityTypes.length ? state.entityTypes
    : filters?.weapon_types?.length || filters?.effects?.length ? ["weapon"]
    : filters?.factions?.length ? ["character", "boss", "creature", "other_npc"] : [];
  // The legacy "npc" selector can also match the backend's raw NPC bucket.
  if (selectedTypes.length && types && Object.keys(types).length &&
      !selectedTypes.some(type => type === "npc" || (types[type] ?? 0) > 0)) {
    return t("未收录所选词条类型", "Selected entry types unavailable");
  }
  if (filters?.mod_diff && filters.mod_diff !== "all" && !canFilterDiff(choice, inventory)) {
    return t("没有与原版的差异对照", "No base-game comparison data");
  }
  const nativeStats = state.statContext !== "any" || state.filters.stat_field
    || state.filters.stat_min != null || state.filters.stat_max != null;
  const hasStats = nativeStats || filters?.numeric_conditions?.length;
  if (hasStats && isGuideDataset(choice) && (nativeStats || !choice.mod_collection?.with_stats)) {
    return t("没有可筛选的装备数值", "No filterable equipment stats");
  }
  const fields = inventory?.numeric_fields ?? choice.catalog_summary?.numeric_fields;
  if (hasStats && fields) {
    if (!Object.entries(fields).some(([type, values]) =>
      values.length && (!selectedTypes.length || selectedTypes.includes(type))
      && (!state.filters.stat_field || values.includes(state.filters.stat_field))
      && !filters?.numeric_conditions?.some(row => !values.includes(row.field)))) {
      return t("未收录所选属性的数值", "Selected stats unavailable");
    }
  }
  if (!inventory || !filters) return;
  if (filters.mod_diff && filters.mod_diff !== "all" && inventory.facets.mod_diff) {
    const selected: string[] = filters.mod_diff === "changed" ? ["added", "modified"] : [filters.mod_diff];
    if (!inventory.facets.mod_diff.some(row => row.count > 0 && selected.includes(row.value))) {
      return t("未收录所选差异类型", "Selected comparison type unavailable");
    }
  }
  const labels = {
    weapon_types: t("武器类型", "Weapon types"),
    effects: t("固有效果", "Passive effects"),
    factions: t("阵营", "Factions"),
    armor_slots: t("防具部位", "Armor slots"),
    place_regions: t("所在区域", "Place regions"),
    subcategories: t("物品类别", "Item categories"),
    regions: t("获取地区", "Acquisition areas"),
    acquisition_types: t("获取途径", "Acquisition methods"),
    guide_roles: t("攻略内容与用途", "Guide topics and uses"),
  };
  for (const key of CATALOG_FILTER_KEYS) {
    const selected = filters[key];
    if (!selected?.length || key === "regions") continue;
    const available = inventory.facets[key] ?? [];
    const includes = (value: string) => available.some(row => row.count > 0 &&
      (row.value === value || (key === "subcategories" && row.value.startsWith(value + "."))));
    const matches = key === "effects" && filters.effect_match === "all"
      ? selected.every(includes) : selected.some(includes);
    if (!matches) {
      return t(`未收录所选「${labels[key]}」`, `${labels[key]} · Selected options unavailable`);
    }
  }
  if (filters.regions?.length && !selectedRegions(filters.regions, inventory).length) {
    return t("未收录所选获取地区", "Selected acquisition areas unavailable");
  }
}

export function selectedRegions(regions: string[], inventory: CatalogResponse): string[] {
  const normalize = (name: string) => name.normalize("NFKC").trim().toLowerCase();
  const names = new Set(inventory.facets.regions?.filter(row => row.count > 0).flatMap(row => row.label
    ? [normalize(row.value), normalize(row.label)] : [normalize(row.value)]));
  return regions.filter(region => names.has(normalize(region)));
}

export interface FilterSource {
  catalog?: CatalogResponse;
  facets?: CatalogResponse["facets"];
}

// Category labels describe published coverage. Facets describe the current matches.
export function combineFilters(sources: FilterSource[]): CatalogResponse {
  const catalogs = sources.flatMap(source => source.catalog ? [source.catalog] : []);
  const counts = catalogs.map(categoryCoverage).filter(value => value !== undefined);
  const canSum = catalogs.length > 0 && catalogs.length === sources.length;
  const types: Record<string, number> = {};
  if (canSum && catalogs.every(data => data.type_counts)) {
    for (const data of catalogs) {
      for (const [type, count] of Object.entries(data.type_counts!)) {
        types[type] = (types[type] ?? 0) + count;
      }
    }
  }
  const categories: Record<string, number> = {};
  for (const [id] of CATEGORIES) {
    if (counts.length && counts.every(row => row[id] !== undefined)) {
      categories[id] = counts.reduce((total, row) => total + row[id]!, 0);
    }
  }
  const fields: Record<string, string[]> = {};
  const labels: Record<string, string> = {};
  for (const catalog of catalogs) {
    Object.assign(labels, catalog.category_labels);
    for (const [type, names] of Object.entries(catalog.numeric_fields ?? {})) {
      fields[type] = [...new Set([...(fields[type] ?? []), ...names])];
    }
  }
  type Option = CatalogResponse["facets"][string][number];
  const byFacet = new Map<string, Map<string, Option>>();
  for (const source of sources) {
    for (const [key, options] of Object.entries(source.facets ?? {})) {
      const values = byFacet.get(key) ?? new Map<string, Option>();
      for (const row of options) {
        const previous = values.get(row.value);
        values.set(row.value, {
          value: row.value, count: row.count + (previous?.count ?? 0), label: previous?.label ?? row.label,
        });
      }
      byFacet.set(key, values);
    }
  }
  return {
    total: categories.all ?? 0, offset: 0, limit: GROUP_SIZE, items: [],
    category_labels: labels, numeric_fields: fields,
    category_counts: canSum && counts.length === sources.length ? categories : undefined,
    type_counts: Object.keys(types).length ? types : undefined,
    facets: Object.fromEntries([...byFacet].map(([key, values]) => [key, [...values.values()]])),
  };
}

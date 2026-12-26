import type { SearchRequest, NumericCondition } from "../api/types";
import { t } from "../i18n";
import { CATEGORIES } from "./categories";

export const ENTITY_TYPES = [
  ["weapon", "武器"],
  ["ammo", "箭与弩箭"],
  ["shield", "盾牌"],
  ["armor", "防具"],
  ["talisman", "护符"],
  ["sorcery", "魔法"],
  ["incantation", "祷告"],
  ["character", "人物"],
  ["other_npc", "其他 NPC"],
  ["npc", "其他 NPC"],
  ["creature", "生物"],
  ["boss", "首领"],
  ["location", "地点"],
  ["material", "材料"],
  ["consumable", "消耗品"],
  ["item", "一般物品"],
  ["ash_of_war", "战灰"],
  ["spirit_ash", "骨灰"],
  ["skill", "战技"],
  ["class", "职业"],
  ["mechanic", "机制"],
] as const;

export type ContentScope = "all" | "base" | "dlc";
export type StatContext = "any" | "default_pve" | "shared" | "pve" | "pvp";
export const CATALOG_SORTS = ["name_asc", "name_desc", "name_en_asc", "name_en_desc"] as const;
export type CatalogSort = typeof CATALOG_SORTS[number];

export const CATALOG_FILTER_KEYS = ["weapon_types", "effects", "regions", "acquisition_types", "factions", "subcategories", "armor_slots", "place_regions", "guide_roles"] as const;

export interface StructuredSearchFilters {
  theme?: string;
  subtype?: string;
  relation?: string;
  region?: string;
  location?: string;
  acquisition_type?: string;
  stat_field?: string;
  stat_min?: number;
  stat_max?: number;
}

export interface SearchState {
  visual?: boolean;
  nameOnly?: boolean;
  query: string;
  entityTypes: string[];
  contentScope: ContentScope;
  statContext: StatContext;
  requireAllTerms: boolean;
  filters: StructuredSearchFilters;
  cursor?: string;
  catalogFilters?: NonNullable<SearchRequest["catalog_filters"]>;
  sort?: CatalogSort;
  offset?: number;
  category?: string;
  automaticConditions?: boolean;
  ignoredConditions?: string[];
}

const FILTER_TEXT_KEYS = [
  "theme",
  "subtype",
  "relation",
  "region",
  "location",
  "acquisition_type",
  "stat_field",
] as const;

function oneOf<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return value !== null && allowed.includes(value as T) ? value as T : fallback;
}

function finiteNumber(value: string | null): number | undefined {
  if (value === null || !value.trim()) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

export function parseSearchState(params: URLSearchParams): SearchState {
  const knownTypes = new Set(ENTITY_TYPES.map(([value]) => value));
  const entityTypes = [...new Set([...params.getAll("type"), ...params.getAll("types")].filter((value) => knownTypes.has(value as never)))].sort();
  const category = CATEGORIES.find(([id]) => id === params.get("category"));
  if (category && !entityTypes.length) entityTypes.push(...[...category[2]].sort());
  const filters: StructuredSearchFilters = {};
  for (const key of FILTER_TEXT_KEYS) {
    const value = params.get(key)?.trim();
    if (value) filters[key] = value;
  }
  const statMin = finiteNumber(params.get("stat_min"));
  const statMax = finiteNumber(params.get("stat_max"));
  if (statMin !== undefined) filters.stat_min = statMin;
  if (statMax !== undefined) filters.stat_max = statMax;

  const catalogFilters: NonNullable<SearchState["catalogFilters"]> = {};
  const offset = finiteNumber(params.get("offset"));
  const query = params.get("q")?.trim() ?? "";
  const nameOnly = params.get("mode") === "name";
  const sort = (!query || nameOnly) && CATALOG_SORTS.find(value => value === params.get("sort"));
  const conditions: NumericCondition[] = [];
  for (const encoded of params.getAll("numeric")) {
    try {
      const row = JSON.parse(encoded) as NumericCondition;
      if (typeof row.field === "string" && ["gt", "lt", "eq", "between"].includes(row.operator)
        && typeof row.value === "number" && Number.isFinite(row.value)
        && (row.operator !== "between" || (typeof row.upper === "number" && Number.isFinite(row.upper)))) conditions.push(row);
    } catch { /* An incomplete shared condition is not submitted. */ }
  }
  if (conditions.length) catalogFilters.numeric_conditions = conditions;
  if (params.get("illustrated") === "1") catalogFilters.illustrated = true;
  for (const key of CATALOG_FILTER_KEYS) {
    const values = [...new Set(params.getAll(key).filter(Boolean))].sort();
    if (values.length) catalogFilters[key] = values;
  }
  if (params.get("effect_match") === "all") catalogFilters.effect_match = "all";
  const modDiff = params.get("mod_diff");
  if (modDiff && ["changed", "added", "modified", "unchanged", "partial"].includes(modDiff)) {
    catalogFilters.mod_diff = modDiff as NonNullable<SearchState["catalogFilters"]>["mod_diff"];
  }
  return {
    query,
    ...(sort ? { sort } : {}),
    ...(params.get("mode") === "visual" ? { visual: true } : {}),
    ...(nameOnly ? { nameOnly: true } : {}),
    entityTypes,
    contentScope: oneOf(params.get("scope"), ["all", "base", "dlc"], "all"),
    statContext: oneOf(
      params.get("context"),
      ["any", "default_pve", "shared", "pve", "pvp"],
      "any",
    ),
    requireAllTerms: !nameOnly && params.get("all") === "1",
    filters,
    category: params.get("category") || undefined,
    cursor: nameOnly ? undefined : params.get("cursor")?.trim() || undefined,
    ...(!nameOnly && params.get("auto") === "0" ? { automaticConditions: false } : {}),
    ...(!nameOnly && params.has("ignore") ? { ignoredConditions: params.getAll("ignore") } : {}),
    ...(Object.keys(catalogFilters).length ? { catalogFilters } : {}),
    ...(offset !== undefined && offset > 0 && (!query || nameOnly)
      ? { offset: Math.min(1_000_000, Math.floor(offset)) } : {}),
  };
}

export function serializeSearchState(state: SearchState): URLSearchParams {
  const params = new URLSearchParams();
  const query = state.query.trim();
  if (query) params.set("q", query);
  if (state.visual) params.set("mode", "visual");
  else if (state.nameOnly) params.set("mode", "name");
  for (const entityType of [...new Set(state.entityTypes)].sort()) params.append("type", entityType);
  if (state.contentScope !== "all") params.set("scope", state.contentScope);
  if (state.statContext !== "any") params.set("context", state.statContext);
  if (state.requireAllTerms && !state.nameOnly) params.set("all", "1");
  if (state.catalogFilters?.illustrated) params.set("illustrated", "1");
  if (state.category && state.category !== "all") params.set("category", state.category);
  for (const condition of state.catalogFilters?.numeric_conditions ?? []) params.append("numeric", JSON.stringify(condition));
  for (const key of FILTER_TEXT_KEYS) {
    const value = state.filters[key]?.trim();
    if (value) params.set(key, value);
  }
  if (state.filters.stat_min !== undefined) params.set("stat_min", String(state.filters.stat_min));
  if (state.filters.stat_max !== undefined) params.set("stat_max", String(state.filters.stat_max));
  if (!state.nameOnly) {
    if (state.cursor) params.set("cursor", state.cursor);
    if (state.automaticConditions === false) params.set("auto", "0");
    for (const value of state.ignoredConditions ?? []) params.append("ignore", value);
  }
  for (const key of CATALOG_FILTER_KEYS) for (const value of [...new Set(state.catalogFilters?.[key] ?? [])].sort()) params.append(key, value);
  if (state.catalogFilters?.effect_match === "all") params.set("effect_match", "all");
  if (state.catalogFilters?.mod_diff && state.catalogFilters.mod_diff !== "all") {
    params.set("mod_diff", state.catalogFilters.mod_diff);
  }
  if (!query || state.nameOnly) {
    if (state.sort) params.set("sort", state.sort);
    if (state.offset) params.set("offset", String(state.offset));
  }
  return params;
}

export function searchHash(state: SearchState): string {
  const query = serializeSearchState(state).toString();
  return query ? `#/search?${query}` : "#/search";
}

export function toSearchRequest(state: SearchState, includeFacets?: boolean): SearchRequest {
  return {
    query: state.query.trim(),
    // Keep the retrieval budget independent of the number of results shown per page.
    limit: 80,
    retain_results: true,
    entity_types: state.entityTypes,
    content_scope: state.contentScope,
    stat_context: state.statContext,
    require_all_terms: state.requireAllTerms,
    filters: { ...state.filters },
    cursor: state.cursor ?? null,
    ...(includeFacets !== undefined ? { include_facets: includeFacets } : {}),
    ...(state.automaticConditions === false ? { automatic_conditions: false } : {}),
    ...(state.ignoredConditions?.length ? { ignored_conditions: state.ignoredConditions } : {}),
    ...(state.catalogFilters ? { catalog_filters: state.catalogFilters } : {}),
  };
}

export function validateSearchState(state: SearchState): string | null {
  if (state.nameOnly) {
    if (Array.from(state.query.trim()).length > 200) {
      return t("按名称检索最多输入 200 个字符。", "A name search can contain up to 200 characters.");
    }
    if (state.statContext !== "any" || Object.values(state.filters).some(value => value !== undefined && value !== "")) {
      return t("高级匹配仅适用于综合搜索。请切换模式或清除高级条件。",
        "Advanced matching requires text search. Switch modes or clear the advanced filters.");
    }
  }
  if (!state.query.trim() && Object.values(state.filters).some(value => value !== undefined && value !== "")) {
    return t(
      "高级匹配需要填写关键词；只按分类、武器类型、效果、阵营或获取范围浏览时，可留空关键词。",
      "Advanced filters require a search keyword; leave the box blank only when browsing by category, weapon type, effect, faction, or scope.",
    );
  }
  const { stat_min: minimum, stat_max: maximum } = state.filters;
  if (minimum !== undefined && maximum !== undefined && minimum > maximum) {
    return t("数值下限不能大于上限。", "Minimum value cannot be greater than maximum value.");
  }
  return null;
}

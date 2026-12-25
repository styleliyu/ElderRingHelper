import type { SearchRequest, NumericCondition } from "../api/types";
import { t } from "../i18n";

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

export const CATALOG_FILTER_KEYS = ["weapon_types", "effects", "regions", "acquisition_types", "factions", "subcategories", "armor_slots", "place_regions"] as const;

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
  query: string;
  entityTypes: string[];
  contentScope: ContentScope;
  statContext: StatContext;
  requireAllTerms: boolean;
  filters: StructuredSearchFilters;
  cursor?: string;
  catalogFilters?: NonNullable<SearchRequest["catalog_filters"]>;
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
    query: params.get("q")?.trim() ?? "",
    ...(params.get("mode") === "visual" ? { visual: true } : {}),
    entityTypes,
    contentScope: oneOf(params.get("scope"), ["all", "base", "dlc"], "all"),
    statContext: oneOf(
      params.get("context"),
      ["any", "default_pve", "shared", "pve", "pvp"],
      "any",
    ),
    requireAllTerms: params.get("all") === "1",
    filters,
    category: params.get("category") || undefined,
    cursor: params.get("cursor")?.trim() || undefined,
    ...(params.get("auto") === "0" ? { automaticConditions: false } : {}),
    ...(params.has("ignore") ? { ignoredConditions: params.getAll("ignore") } : {}),
    ...(Object.keys(catalogFilters).length ? { catalogFilters } : {}),
    ...(offset !== undefined && offset > 0 && !params.get("q")?.trim()
      ? { offset: Math.min(1_000_000, Math.floor(offset)) } : {}),
  };
}

export function serializeSearchState(state: SearchState): URLSearchParams {
  const params = new URLSearchParams();
  const query = state.query.trim();
  if (query) params.set("q", query);
  if (state.visual) params.set("mode", "visual");
  for (const entityType of [...new Set(state.entityTypes)].sort()) params.append("type", entityType);
  if (state.contentScope !== "all") params.set("scope", state.contentScope);
  if (state.statContext !== "any") params.set("context", state.statContext);
  if (state.requireAllTerms) params.set("all", "1");
  if (state.category && state.category !== "all") params.set("category", state.category);
  for (const condition of state.catalogFilters?.numeric_conditions ?? []) params.append("numeric", JSON.stringify(condition));
  for (const key of FILTER_TEXT_KEYS) {
    const value = state.filters[key]?.trim();
    if (value) params.set(key, value);
  }
  if (state.filters.stat_min !== undefined) params.set("stat_min", String(state.filters.stat_min));
  if (state.filters.stat_max !== undefined) params.set("stat_max", String(state.filters.stat_max));
  if (state.cursor) params.set("cursor", state.cursor);
  if (state.automaticConditions === false) params.set("auto", "0");
  for (const value of state.ignoredConditions ?? []) params.append("ignore", value);
  for (const key of CATALOG_FILTER_KEYS) for (const value of [...new Set(state.catalogFilters?.[key] ?? [])].sort()) params.append(key, value);
  if (state.catalogFilters?.effect_match === "all") params.set("effect_match", "all");
  if (state.catalogFilters?.mod_diff && state.catalogFilters.mod_diff !== "all") {
    params.set("mod_diff", state.catalogFilters.mod_diff);
  }
  if (state.offset) params.set("offset", String(state.offset));
  return params;
}

export function searchHash(state: SearchState): string {
  const query = serializeSearchState(state).toString();
  return query ? `#/search?${query}` : "#/search";
}

export function toSearchRequest(state: SearchState, includeFacets?: boolean): SearchRequest {
  return {
    query: state.query.trim(),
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

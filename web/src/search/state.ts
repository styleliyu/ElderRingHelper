import type { SearchRequest } from "../api/types";

export const ENTITY_TYPES = [
  ["weapon", "武器"],
  ["shield", "盾牌"],
  ["armor", "防具"],
  ["talisman", "护符"],
  ["sorcery", "魔法"],
  ["incantation", "祷告"],
  ["character", "人物"],
  ["creature", "生物"],
  ["boss", "首领"],
  ["location", "地点"],
  ["material", "材料"],
  ["consumable", "消耗品"],
  ["item", "一般物品"],
  ["ash_of_war", "战灰"],
  ["spirit_ash", "骨灰"],
] as const;

export type ContentScope = "all" | "base" | "dlc";
export type StatContext = "any" | "default_pve" | "shared" | "pve" | "pvp";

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
  query: string;
  entityTypes: string[];
  contentScope: ContentScope;
  statContext: StatContext;
  requireAllTerms: boolean;
  filters: StructuredSearchFilters;
  cursor?: string;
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
  const entityTypes = [...new Set(params.getAll("type").filter((value) => knownTypes.has(value as never)))].sort();
  const filters: StructuredSearchFilters = {};
  for (const key of FILTER_TEXT_KEYS) {
    const value = params.get(key)?.trim();
    if (value) filters[key] = value;
  }
  const statMin = finiteNumber(params.get("stat_min"));
  const statMax = finiteNumber(params.get("stat_max"));
  if (statMin !== undefined) filters.stat_min = statMin;
  if (statMax !== undefined) filters.stat_max = statMax;

  return {
    query: params.get("q")?.trim() ?? "",
    entityTypes,
    contentScope: oneOf(params.get("scope"), ["all", "base", "dlc"], "all"),
    statContext: oneOf(
      params.get("context"),
      ["any", "default_pve", "shared", "pve", "pvp"],
      "any",
    ),
    requireAllTerms: params.get("all") === "1",
    filters,
    cursor: params.get("cursor")?.trim() || undefined,
  };
}

export function serializeSearchState(state: SearchState): URLSearchParams {
  const params = new URLSearchParams();
  const query = state.query.trim();
  if (query) params.set("q", query);
  for (const entityType of [...new Set(state.entityTypes)].sort()) params.append("type", entityType);
  if (state.contentScope !== "all") params.set("scope", state.contentScope);
  if (state.statContext !== "any") params.set("context", state.statContext);
  if (state.requireAllTerms) params.set("all", "1");
  for (const key of FILTER_TEXT_KEYS) {
    const value = state.filters[key]?.trim();
    if (value) params.set(key, value);
  }
  if (state.filters.stat_min !== undefined) params.set("stat_min", String(state.filters.stat_min));
  if (state.filters.stat_max !== undefined) params.set("stat_max", String(state.filters.stat_max));
  if (state.cursor) params.set("cursor", state.cursor);
  return params;
}

export function searchHash(state: SearchState): string {
  const query = serializeSearchState(state).toString();
  return query ? `#/search?${query}` : "#/search";
}

export function toSearchRequest(state: SearchState): SearchRequest {
  return {
    query: state.query.trim(),
    entity_types: state.entityTypes,
    content_scope: state.contentScope,
    stat_context: state.statContext,
    require_all_terms: state.requireAllTerms,
    filters: { ...state.filters },
    cursor: state.cursor ?? null,
  };
}

export function validateSearchState(state: SearchState): string | null {
  if (!state.query.trim()) return "请输入要检索的名称、地点、主题或关系。";
  const { stat_min: minimum, stat_max: maximum } = state.filters;
  if (minimum !== undefined && maximum !== undefined && minimum > maximum) {
    return "数值下限不能大于上限。";
  }
  return null;
}

import { datasetIds, linkedDatasets } from "./dataset-selection";
import {
  ACQUISITION_LABELS_EN, ENTITY_TYPE_LABELS_EN, SEARCH_TYPE_LABELS_ZH, FACET_LABELS_EN, FACTION_LABELS_EN, ITEM_CATEGORY_LABELS_EN,
  MOD_DIFF_BADGE_LABELS_EN, STAT_FILTER_LABELS_EN, isEn, t,
} from "./i18n";
import { entryHash, selectionHref } from "./router";
import type { SavedItem } from "./saved";
import { entryLabel } from "./saved-label";
import type { SavedPageOptions } from "./saved-context";
import { filterLabel, LABELS, MOD_DIFF_LABELS, weaponTypeLabel } from "./search/catalog";
import { STAT_LABELS } from "./search/filters";
import { GROUP_SIZE, groupSize } from "./search/multi-state";
import { CATALOG_FILTER_KEYS, ENTITY_TYPES, parseSearchState, serializeSearchState, type SearchState } from "./search/state";

const TYPE_LABELS: Record<string, string> = {
  ...SEARCH_TYPE_LABELS_ZH,
  npc: "人物与生物", spell: "法术",
};

export function savedTypeLabel(type: string, english = isEn()): string {
  const labels = english ? ENTITY_TYPE_LABELS_EN : TYPE_LABELS;
  return Object.hasOwn(labels, type) ? labels[type]! : english ? "Unclassified" : "未分类";
}

function searchLabel(state: SearchState, filtered: boolean, english = isEn()): string {
  const types = ENTITY_TYPES.filter(([type]) => state.entityTypes.includes(type)).map(([type]) => savedTypeLabel(type, english));
  const scope = state.contentScope === "base" ? (english ? "Base Game Only" : "仅本体")
    : state.contentScope === "dlc" ? (english ? "DLC Only" : "仅 DLC") : "";
  const label = [state.query, ...types, scope].filter(Boolean).join(" · ");
  if (label) return label;
  return filtered ? (english ? "Filtered Browse" : "筛选浏览") : (english ? "All Entries" : "全部词条");
}

function filterTerm(value: string, labels: Record<string, string>): string {
  if (Object.hasOwn(labels, value)) return labels[value]!;
  return /^[a-z\d]+(?:[_:.][a-z\d]+)+$/iu.test(value) ? t("其他条件", "Other filter") : value;
}

function acquisitionTerm(value: string): string {
  const labels = isEn() ? ACQUISITION_LABELS_EN : LABELS;
  return Object.hasOwn(labels, value) ? filterLabel("acquisition_types", { value, count: 1 }) : filterTerm(value, labels);
}

function describeFilters(state: SearchState): string {
  const parts: string[] = [];
  const catalog = state.catalogFilters;
  for (const key of CATALOG_FILTER_KEYS) {
    const selected = catalog?.[key];
    if (!selected?.length) continue;
    const terms = selected.map(value => {
      if (key === "weapon_types") return weaponTypeLabel(Number(value)) ?? t("其他武器", "Other weapon");
      if (key === "acquisition_types") return acquisitionTerm(value);
      if (!isEn()) return filterTerm(value, LABELS);
      if (key === "factions") return filterTerm(value, FACTION_LABELS_EN);
      if (key === "subcategories") return filterTerm(value, ITEM_CATEGORY_LABELS_EN);
      return filterTerm(value, FACET_LABELS_EN);
    });
    parts.push(terms.join(key === "effects" && catalog?.effect_match === "all" ? " + " : " / "));
  }
  if (catalog?.mod_diff && catalog.mod_diff !== "all") {
    const diff = catalog.mod_diff;
    parts.push(diff === "changed" ? t("新增或修改", "Added or modified")
      : (isEn() ? MOD_DIFF_BADGE_LABELS_EN : MOD_DIFF_LABELS)[diff] ?? diff);
  }
  const stat = (field: string) => {
    const labels = isEn() ? STAT_FILTER_LABELS_EN : STAT_LABELS;
    return Object.hasOwn(labels, field) ? labels[field]! : t("数值条件", "Stat filter");
  };
  for (const condition of catalog?.numeric_conditions ?? []) {
    const value = condition.operator === "between" ? `${condition.value}–${condition.upper}`
      : `${{ gt: ">", lt: "<", eq: "=" }[condition.operator]} ${condition.value}`;
    parts.push(`${stat(condition.field)} ${value}`);
  }
  const { stat_field: field, stat_min: min, stat_max: max, ...filters } = state.filters;
  if (field) parts.push([stat(field), min !== undefined && `≥ ${min}`, max !== undefined && `≤ ${max}`].filter(Boolean).join(" "));
  for (const [key, value] of Object.entries(filters)) {
    if (typeof value !== "string" || !value) continue;
    parts.push(key === "acquisition_type" ? acquisitionTerm(value) : filterTerm(value, isEn() ? FACET_LABELS_EN : LABELS));
  }
  if (state.nameOnly) parts.push(t("按名称", "Name only"));
  else if (state.visual) parts.push(t("按外观", "Appearance"));
  if (state.catalogFilters?.illustrated) parts.push(t("仅带图", "With icons"));
  if (state.requireAllTerms) parts.push(t("匹配全部检索词", "All terms"));
  if (state.sort) {
    const name = state.sort.startsWith("name_en_") ? t("英文名", "English name") : t("中文名", "Chinese name");
    parts.push(`${name} ${state.sort.endsWith("asc") ? "↑" : "↓"}`);
  }
  return parts.join(" · ");
}

export function savedPosition(query: URLSearchParams, ids: readonly string[], filters = query): string | undefined {
  const params = new URLSearchParams();
  const keyword = filters.get("q")?.trim();
  if (ids.length > 1) {
    const show = query.get("show");
    if (show && ids.includes(show)) params.set("show", show);
    if (!(filters.get("mode") === "visual" && keyword)) {
      const per = groupSize(query);
      if (per !== GROUP_SIZE) params.set("per", String(per));
      for (const id of ids) {
        const page = query.get(`page.${id}`);
        if (page && /^\d+$/.test(page) && Number(page) > 1 && (Number(page) - 1) * per <= 1_000_000) {
          params.set(`page.${id}`, String(Number(page)));
        }
      }
    }
  } else if (!keyword || filters.get("mode") === "name") {
    const offset = query.get("offset");
    if (offset && /^\d+$/.test(offset) && Number(offset) > 0 && Number(offset) <= 1_000_000) {
      params.set("offset", String(Number(offset)));
    }
  }
  return params.size ? params.toString() : undefined;
}

export function savedSearch(query: URLSearchParams, datasets: readonly string[] = []): SavedItem {
  const state = parseSearchState(query);
  const params = serializeSearchState({ ...state, offset: 0, cursor: undefined });
  const selected = datasetIds(datasets);
  const filtered = params.size > 0;
  if (selected.length > 1) params.set("datasets", selected.join(","));
  const id = params.size ? `#/search?${params}` : "#/search";
  const position = savedPosition(query, selected);
  return { kind: "search", id, label: searchLabel(state, filtered), ...(position ? { position } : {}) };
}

export function savedTarget(
  item: SavedItem, owner: string, selected: string[], entryHref?: SavedPageOptions["entryHref"],
): { href: string; sources: string[]; label: string; caption?: string; resume?: string } {
  if (item.kind === "entry") {
    const hash = entryHash(item.id);
    const href = selected.length > 1 ? entryHref?.(owner, item.id) ?? selectionHref(owner, selected, hash) : hash;
    return { href, sources: [owner], label: entryLabel(item.id, item.label) };
  }
  const query = new URLSearchParams(item.id.slice("#/search".length));
  const ids = linkedDatasets(query);
  const sources = ids.length > 1 && ids[0] === owner ? ids : [owner];
  const { id: hash, label } = savedSearch(query);
  const state = parseSearchState(query);
  // A single-library filter opened from a multi-library shelf must clear the current selection.
  const open = (target: string) => selected.length === 1 && sources.length === 1 ? target : selectionHref(owner, sources, target);
  const position = savedPosition(item.position ? new URLSearchParams(item.position) : query, sources, query);
  const resume = position ? open(`${hash}${hash.includes("?") ? "&" : "?"}${position}`) : undefined;
  const autoLabel = searchLabel(state, hash !== "#/search", !isEn());
  return { href: open(hash), resume, sources, label: item.label === autoLabel ? label : item.label, caption: describeFilters(state) };
}

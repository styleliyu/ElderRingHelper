import { element as node, button as makeButton, statusElement } from "../dom";
import type { NumericCondition } from "../api/types";
import { selectedCatalogNamesOnly } from "../datasets";
import {
  ENTITY_TYPE_LABELS_EN, SEARCH_TYPE_LABELS_ZH,
  STAT_FILTER_LABELS_EN, STAT_FILTER_LABELS_ZH as STAT_LABELS, isEn, t,
} from "../i18n";
import { catalogFiltersFromForm, renderCatalogFilters, type CatalogResponse } from "./catalog";
import { CATEGORIES, coveredCategoryLabel, createCategories } from "./categories";
import { configureNumericRow, MAX_NUMERIC_CONDITIONS, numericCaption, numericCondition, validateNumbers } from "./numeric-editor";
import { playerStatFilters, type PlayerFilterAccess } from "./player-stat-filters";
import { CATALOG_FILTER_KEYS, parseSearchState, validateSearchState, type SearchState } from "./state";
import "./stat-filters.css";

export { CATEGORIES } from "./categories";
export { withPlayerFilters } from "./player-stat-filters";

export { STAT_LABELS };

export function hasExtraActiveFilters(state: SearchState): boolean {
  const filters = state.catalogFilters;
  return state.contentScope !== "all" || !!(filters && (
    (filters.mod_diff && filters.mod_diff !== "all") || filters.illustrated || filters.numeric_conditions?.length
    || CATALOG_FILTER_KEYS.some(key => filters[key]?.length)));
}

export function resetSearchForm(form: HTMLFormElement, keep?: SearchState): SearchState {
  form.dispatchEvent(new CustomEvent("clearfilters", { detail: keep }));
  const clean = parseSearchState(new URLSearchParams());
  if (!keep) return clean;
  return { ...clean, query: keep.query, nameOnly: keep.nameOnly, visual: keep.visual, sort: keep.sort };
}

export function textSearchButton(form: HTMLFormElement): HTMLButtonElement {
  const button = makeButton(t("用综合搜索查找", "Search all text"), () => {
    const mode = form.querySelector<HTMLSelectElement>("select[name=mode]")!;
    mode.value = "text";
    mode.dispatchEvent(new Event("change", { bubbles: true }));
  });
  button.id = button.dataset.action = "switch-to-text";
  return button;
}

export function validateSearchForm(form: HTMLFormElement, state: SearchState, initial = false): boolean {
  const numeric = initial && form.querySelector(".numeric-message")?.textContent;
  const error = numeric || validateSearchState(state);
  const alert = form.querySelector<HTMLElement>(".form-error")!;
  alert.hidden = !error;
  if (!error) return true;
  alert.textContent = error;
  if (!numeric) form.querySelector<HTMLInputElement>("[name=query]")!.focus();
  return false;
}

function syncFilterActions(form: HTMLFormElement) {
  const disabled = form.dataset.numericComplete === "false";
  for (const action of form.querySelectorAll<HTMLButtonElement>(
    ".search-bar button.icon-trigger, .search-actions .save-toggle, [data-action=copy-url]",
  )) {
    action.disabled = disabled;
    if (disabled) action.setAttribute("aria-describedby", "numeric-message");
    else action.removeAttribute("aria-describedby");
  }
}

export function bindSearchCopy(
  form: HTMLFormElement, options: { currentUrl: () => string; copyText?: (value: string) => Promise<void> },
): () => void {
  syncFilterActions(form);
  const status = form.querySelector<HTMLElement>(".copy-status")!;
  let attempt = 0;
  const clear = () => { attempt++; status.textContent = ""; };
  form.addEventListener("filterschange", clear);
  form.querySelector<HTMLButtonElement>("[data-action=copy-url]")!.onclick = async () => {
    const id = ++attempt;
    const url = options.currentUrl();
    let message: string;
    try {
      if (options.copyText) await options.copyText(url);
      else await navigator.clipboard.writeText(url);
      message = t("链接已复制", "Link copied");
    } catch {
      message = t("复制失败，请从地址栏复制", "Copy failed. Copy the address from the address bar.");
    }
    if (id === attempt && url === options.currentUrl()) {
      status.textContent = message;
      setTimeout(() => { if (id === attempt) clear(); }, 4000);
    }
  };
  return clear;
}

const OPERATORS = { gt: "大于", lt: "小于", eq: "等于", between: "介于" };
function select(name: string, choices: Record<string, string>, value: string, label: string): HTMLSelectElement {
  const result = node("select"); result.name = name; result.setAttribute("aria-label", label);
  for (const [key, text] of Object.entries(choices)) {
    const option = node("option", "", text); option.value = key; result.append(option);
  }
  result.value = value; return result;
}

function isCrossCategoryTypes(types: readonly string[]): boolean {
  if (types.length <= 1) return false;
  return !CATEGORIES.some(([, , members]) => members.length > 0 && types.every(type => (members as readonly string[]).includes(type)));
}

function categoryFor(state: SearchState): string {
  if (isCrossCategoryTypes(state.entityTypes)) return "all";
  if (CATEGORIES.some(([id]) => id === state.category)) return state.category!;
  if (!state.entityTypes.length) return "all";
  return CATEGORIES.find(([, , types]) => state.entityTypes.every(type => (types as readonly string[]).includes(type)))?.[0] ?? "all";
}
function typesFromForm(form: HTMLFormElement): string[] {
  const children = [...form.querySelectorAll<HTMLInputElement>("[name=entity_type]:checked")].map(input => input.value);
  if (children.length) return children;
  const custom = (form.dataset.customTypes ?? "").split(",").filter(Boolean);
  if (custom.length) return custom;
  return [...(CATEGORIES.find(([id]) => id === form.dataset.category)?.[2] ?? [])];
}

// Preserve advanced conditions from shared links until name-mode validation or an explicit reset.
const advancedMatch = new WeakMap<HTMLFormElement, Pick<SearchState, "filters" | "statContext">>();

export function stateFromForm(form: HTMLFormElement): SearchState {
  const data = new FormData(form);
  const mode = data.get("mode");
  const advanced = mode === "name" ? advancedMatch.get(form) : undefined;
  const filters = catalogFiltersFromForm(form) ?? {};
  // Local character rows are applied at the request boundary, never in a shared URL or saved search.
  const numeric = [...form.querySelectorAll<HTMLElement>(".numeric-row:not([data-player-stat])")]
    .flatMap(row => numericCondition(row) ?? []);
  if (numeric.length) filters.numeric_conditions = numeric;
  return { query: String(data.get("query") ?? "").trim(), entityTypes: typesFromForm(form),
    ...(mode === "visual" ? { visual: true } : mode === "name" ? { nameOnly: true } : {}),
    category: form.dataset.category, contentScope: (data.get("content_scope") ?? "all") as SearchState["contentScope"],
    statContext: advanced?.statContext ?? "any", requireAllTerms: mode === "text" && data.get("require_all_terms") === "on",
    filters: { ...advanced?.filters },
    ...(Object.keys(filters).length ? { catalogFilters: filters } : {}) };
}

function categoryPlaceholder(id: string, counts?: Record<string, number>) {
  const category = CATEGORIES.find(([key]) => key === id && key !== "all");
  if (!category) return t("名称或描述，例如：月、腐败、恢复专注值", "Name or description, e.g. Moonveil");
  const label = coveredCategoryLabel(category, counts);
  return t(label + "名称或描述", label + " · Name or description");
}

function statLabel(key: string): string {
  if (!Object.hasOwn(STAT_LABELS, key)) return t("未标明的属性", "Unknown stat");
  return (isEn() && STAT_FILTER_LABELS_EN[key]) || STAT_LABELS[key]!;
}
function operatorLabels(): Record<string, string> {
  return isEn()
    ? { gt: ">", lt: "<", eq: "=", between: "Between" }
    : OPERATORS;
}
const VALID_MOD_DIFF_VALUES = new Set(["changed", "added", "modified", "unchanged"]);
const OPTIONAL_SEARCH_FACETS = new Set(["effects", "weapon_types", "armor_slots", "subcategories"]);
const suspendedModDiffMemory = new Map<string, string>();
const knownModDiffSupportByDataset = new Map<string, Map<string, boolean>>();

function suspendedStorageKey(datasetId: string): string {
  return `elden-rag:suspended-mod-diff:${datasetId}`;
}

function readSuspendedModDiff(datasetId: string): string | null {
  if (datasetId === "eldenring") return null;
  try {
    const raw = window.sessionStorage?.getItem(suspendedStorageKey(datasetId));
    if (raw && VALID_MOD_DIFF_VALUES.has(raw)) {
      suspendedModDiffMemory.set(datasetId, raw);
      return raw;
    }
  } catch {
    /* ignore storage errors */
  }
  const mem = suspendedModDiffMemory.get(datasetId);
  return mem && VALID_MOD_DIFF_VALUES.has(mem) ? mem : null;
}

function writeSuspendedModDiff(datasetId: string, value: string | null): void {
  if (datasetId === "eldenring") return;
  if (value && VALID_MOD_DIFF_VALUES.has(value)) {
    suspendedModDiffMemory.set(datasetId, value);
    try { window.sessionStorage?.setItem(suspendedStorageKey(datasetId), value); } catch { /* ignore */ }
  } else {
    suspendedModDiffMemory.delete(datasetId);
    try { window.sessionStorage?.removeItem(suspendedStorageKey(datasetId)); } catch { /* ignore */ }
  }
}

export function resetModDiffSessionState(datasetId?: string): void {
  if (datasetId) {
    writeSuspendedModDiff(datasetId, null);
    knownModDiffSupportByDataset.delete(datasetId);
  } else {
    for (const key of [...suspendedModDiffMemory.keys()]) writeSuspendedModDiff(key, null);
    suspendedModDiffMemory.clear();
    knownModDiffSupportByDataset.clear();
  }
}

function scopeKeyForForm(form: HTMLFormElement): string {
  const types = typesFromForm(form);
  return types.length ? [...new Set(types)].sort().join(",") : "all";
}

function isModDiffApplicableFromResponse(data: CatalogResponse): boolean {
  if (typeof data.mod_diff_applicable === "boolean") return data.mod_diff_applicable;
  return (data.facets.mod_diff ?? []).some(
    opt => ["added", "modified", "unchanged"].includes(opt.value) && opt.count > 0,
  );
}

export function createSearchForm(
  state: SearchState,
  datasetId = "eldenring",
  guide = false,
  multi = false,
  catalogNamesOnly = selectedCatalogNamesOnly(datasetId),
  playerAccess?: PlayerFilterAccess,
): HTMLFormElement {
  const titlesOnly = guide && !multi && catalogNamesOnly;
  if (titlesOnly) state = { ...state, visual: false, statContext: "any", filters: {}, catalogFilters: undefined };
  const form = node("form", "search-form"); form.noValidate = true; form.dataset.category = categoryFor(state);
  if (state.statContext !== "any" || Object.keys(state.filters).length) {
    advancedMatch.set(form, { filters: { ...state.filters }, statContext: state.statContext });
  }
  form.setAttribute("role", "search");
  form.setAttribute("aria-label", t("搜索图鉴", "Search the catalog"));
  if (isCrossCategoryTypes(state.entityTypes)) {
    form.dataset.customTypes = [...new Set(state.entityTypes)].sort().join(",");
  } else {
    delete form.dataset.customTypes;
  }
  const primary = node("div", "search-primary");
  const bar = node("div", "search-bar");
  const options = node("div", "search-options");
  const queryLabel = node("label", "search-query");
  queryLabel.append(node("span", "field__label", t("检索词", "Search")));
  const query = node("input"); query.type = "search"; query.name = "query"; query.value = state.query;
  query.autocomplete = "off";
  query.setAttribute("aria-keyshortcuts", "/");
  const key = node("kbd", "search-shortcut", "/");
  key.setAttribute("aria-hidden", "true");
  queryLabel.append(query, key);
  const submit = node("button", "button button--primary", t("搜索", "Search")); submit.type = "submit";
  const all = node("label", "check-field search-all-terms");
  const allInput = node("input"); allInput.type = "checkbox"; allInput.name = "require_all_terms"; allInput.checked = state.requireAllTerms;
  all.append(allInput, node("span", "", t("匹配全部关键词", "Match all terms")));
  const hint = node("p", "muted search-query-hint", t("用空格分隔关键词，留空浏览所选范围", "Separate terms with spaces. Leave blank to browse your selection."));
  hint.id = "search-query-hint"; query.setAttribute("aria-describedby", hint.id);
  bar.append(queryLabel, submit);
  options.append(all, hint);
  const validation = node("p", "form-error");
  validation.id = "search-form-error";
  validation.setAttribute("role", "alert");
  validation.hidden = true;
  query.setAttribute("aria-errormessage", validation.id);
  primary.append(bar, validation, options);
  const defaultHint = hint.textContent;
  let restoreVisual = !!state.visual;
  const mode = select("mode", { text: titlesOnly ? t("关键词", "Keywords") : t("综合搜索", "Text"), name: t("按名称", "Name") },
    state.nameOnly && !restoreVisual ? "name" : "text", t("搜索模式", "Search mode"));
  mode.classList.add("search-mode");
  bar.prepend(mode);
  const nameHint = titlesOnly ? t(
    "匹配完整短语，忽略大小写。最多 200 字，留空可浏览。",
    "Match a phrase regardless of case. Up to 200 characters. Leave blank to browse.",
  ) : t(
    "在中英文名称与别名中匹配完整短语，不查正文。忽略大小写，最多 200 字，留空可浏览。",
    "Match a phrase in Chinese or English names and aliases. Case-insensitive, up to 200 characters. Leave blank to browse.",
  );
  function markNameLength(): void {
    if (mode.value === "name" && Array.from(query.value.trim()).length > 200) query.setAttribute("aria-invalid", "true");
    else query.removeAttribute("aria-invalid");
  }
  query.addEventListener("input", () => {
    const tooLong = query.hasAttribute("aria-invalid");
    markNameLength();
    if (tooLong && !query.hasAttribute("aria-invalid")) validation.hidden = true;
  });
  let room = Infinity;
  function refreshPlaceholder() {
    const visual = mode.value === "visual", nameOnly = mode.value === "name";
    const full = titlesOnly ? t("中文或英文名称", "Chinese or English name")
      : nameOnly ? t("名称或别名", "Name or alias")
      : visual ? t("例如，金色弯曲的长剑、石像鬼大剑", "Try a curved golden sword, or Gargoyle’s Greatsword")
      : multi ? t("名称或描述", "Name or description")
      : guide ? t("名称、别名或玩法", "Name, alias or gameplay")
      : datasetId === "eldenring" && form.dataset.category === "locations"
        ? t("地点名称或描述，如小黄金树", "Location, e.g. Minor Erdtree")
      : categoryPlaceholder(form.dataset.category!, data.type_counts);
    query.placeholder = full.length <= room ? full
      : titlesOnly ? t("中英文名", "Name")
      : nameOnly ? t("名称或别名", "Name")
      : visual ? t("颜色或形状", "Appearance")
      : guide && !multi ? t("名称或玩法", "Name or topic")
      : t("名称或描述", "Name or text");
  }
  if (typeof ResizeObserver !== "undefined") {
    const observer = new ResizeObserver(([entry]) => {
      if (!query.isConnected) return observer.disconnect();
      if (!entry?.contentRect.width) return;
      // Reserve the native search field's clear affordance.
      room = (entry.contentRect.width / parseFloat(getComputedStyle(query).fontSize) - 1.5) / (isEn() ? .6 : 1);
      refreshPlaceholder();
    });
    observer.observe(query);
  }
  function refreshMode(): void {
    const visual = mode.value === "visual", nameOnly = mode.value === "name";
    all.hidden = allInput.disabled = visual || nameOnly;
    if (allInput.disabled) allInput.checked = false;
    hint.textContent = nameOnly ? nameHint : visual
      ? t("描述颜色、轮廓或材质，仅查有图标的词条。", "Describe colour, shape or material. Entries with icons only.")
      : defaultHint;
    refreshPlaceholder();
    markNameLength();
  }
  form.addEventListener("enablevisual", () => {
    if (titlesOnly) return;
    if (!mode.querySelector("[value=visual]")) mode.add(new Option(t("按外观", "Visual"), "visual"));
    if (restoreVisual && mode.value === "text") mode.value = "visual";
    restoreVisual = false;
    refreshMode();
    refreshSelected();
  });
  form.addEventListener("disablevisual", () => {
    restoreVisual = false;
    if (mode.value === "visual") mode.value = "text";
    mode.querySelector("[value=visual]")?.remove();
    refreshMode();
    refreshSelected();
  });

  const aside = node("aside", "search-filters"); aside.id = "search-filter-panel"; aside.setAttribute("aria-label", t("筛选词条", "Filters"));
  const art = node("label", "check-field illustrated-filter");
  const artInput = node("input");
  artInput.type = "checkbox";
  artInput.name = "illustrated";
  artInput.checked = state.catalogFilters?.illustrated === true;
  const artTitle = t("仅带图标", "With icons only");
  art.append(artInput, node("span", "", artTitle));
  let showIconFilter = !guide || artInput.checked;
  const heading = node("div", "filter-heading"); heading.append(node("h2", "", t("筛选", "Filters")));
  const close = makeButton(t("完成", "Done"), undefined, "button button--quiet filter-close"); heading.append(close);
  const scopeLabel = node("label", "field"); scopeLabel.append(node("span", "field__label", t("内容范围", "Scope")), select("content_scope", { all: t("本体 + DLC", "Base + DLC"), base: t("仅本体", "Base Game Only"), dlc: t("仅 DLC", "DLC Only") }, state.contentScope, t("内容范围", "Scope")));
  let modDiffSelect: HTMLSelectElement | null = null;
  let modDiffField: HTMLLabelElement | null = null;
  if (datasetId !== "eldenring" && !guide) {
    modDiffField = node("label", "field mod-diff-filter");
    modDiffSelect = select(
      "mod_diff",
      {
        all: t("全部词条", "All Entries"),
        changed: t("仅新增及修改", "Added & Modified"),
        added: t("仅 Mod 新增", "Mod Added Only"),
        modified: t("仅 Mod 修改", "Mod Modified Only"),
        unchanged: t("仅确认沿用", "Confirmed Unchanged"),
      },
      state.catalogFilters?.mod_diff && ["changed", "added", "modified", "unchanged"].includes(state.catalogFilters.mod_diff)
        ? state.catalogFilters.mod_diff
        : "all",
      t("与原版差异", "Diff vs. Base Game"),
    );
    modDiffField.append(node("span", "field__label", t("与原版差异", "Diff vs. Base Game")), modDiffSelect);
  }
  const categories = createCategories(form.dataset.category!, multi);
  primary.append(categories.quick);
  const subtypes = node("div", "category-subtypes");
  const facets = node("div", "catalog-facets");
  const numeric = node("section", "numeric-filters");
  const numericTitle = node("h3");
  numeric.append(numericTitle);
  if (guide || multi) numeric.append(node("p", "stat-source muted", t(
    "未标注项不参加匹配。",
    "Only documented values are matched. Entries missing a requested stat are excluded.",
  )));
  const shortcuts = node("div", "numeric-shortcuts"), rows = node("div", "numeric-rows");
  const numericMessage = statusElement("p", "numeric-message");
  numericMessage.id = "numeric-message";
  numericMessage.hidden = true;
  const add = makeButton(t("＋ 添加条件", "+ Add condition"));
  numeric.append(shortcuts, rows, numericMessage, add);
  const selected = node("div", "selected-filters"); selected.setAttribute("aria-label", t("已选筛选条件", "Active filters"));
  const notice = statusElement("p", "filter-notice muted"); notice.hidden = true;
  const actions = node("div", "search-actions");
  const reset = node("button", "button button--quiet filter-reset", t("全部重置", "Reset all")); reset.type = "reset";
  reset.title = t("清除关键词和全部筛选条件", "Clear the query and all filters");
  const copy = makeButton(t("复制链接", "Copy link")); copy.dataset.action = "copy-url";
  const copyStatus = statusElement("span", "copy-status");
  actions.append(copy, copyStatus);
  options.append(actions);
  close.before(reset);
  aside.append(heading, selected, notice);
  if (!titlesOnly) aside.append(art);
  if (!guide) aside.append(scopeLabel);
  if (modDiffField) aside.append(modDiffField);
  aside.append(categories.field, subtypes);
  if (!titlesOnly) aside.append(facets);
  form.append(primary, aside);
  let data: CatalogResponse = { total: 0, offset: 0, limit: 30, items: [], facets: {} };
  let fields: Record<string, string> = {};
  let restoreSubtype = true;
  const modDiffSupportMap = (() => {
    if (multi) return new Map<string, boolean>();
    let existing = knownModDiffSupportByDataset.get(datasetId);
    if (!existing) {
      existing = new Map<string, boolean>();
      knownModDiffSupportByDataset.set(datasetId, existing);
    }
    return existing;
  })();

  function setModDiffDisabled(disabled: boolean): void {
    if (!modDiffSelect || !modDiffField) return;
    modDiffSelect.disabled = disabled;
    if (disabled) modDiffField.dataset.unavailable = "true";
    else delete modDiffField.dataset.unavailable;
  }

  function showModDiffNotice(kind: "suspended" | "restored" | "unavailable"): void {
    notice.hidden = false;
    if (kind === "suspended") {
      notice.textContent = t(
        "此分类暂无原版对照，暂时停用差异筛选。切回后自动恢复。",
        "This category has no base-game comparison. Your filter will resume when you switch back.",
      );
    } else if (kind === "restored") {
      notice.textContent = t(
        "已恢复差异筛选。",
        "Restored your base-game comparison filter.",
      );
    } else {
      notice.textContent = t(
        "当前分类暂无原版对照，无法按差异筛选。",
        "This category has no base-game comparison.",
      );
    }
  }

  function suspendModDiff(showUnavailable: boolean) {
    if (!modDiffSelect) return false;
    const active = modDiffSelect.value !== "all";
    if (active) {
      writeSuspendedModDiff(datasetId, modDiffSelect.value);
      modDiffSelect.value = "all";
    }
    setModDiffDisabled(true);
    if (active || readSuspendedModDiff(datasetId)) showModDiffNotice("suspended");
    else if (showUnavailable) showModDiffNotice("unavailable");
    return active;
  }

  function selectedFilter(label: string, clear: () => void, image = true): void {
    const chip = makeButton(label + " ×", clear, "filter-chip");
    chip.setAttribute("aria-label", t(`移除筛选：${label}`, `Remove filter: ${label}`));
    if (image) chip.dataset.imageFilter = label;
    selected.append(chip);
  }

  function refreshSelected(): void {
    player?.sync();
    const focusIndex = [...selected.children].findIndex(child => child === document.activeElement);
    selected.replaceChildren();
    const category = CATEGORIES.find(([id]) => id === form.dataset.category);
    if (category && category[0] !== "all") {
      selectedFilter(coveredCategoryLabel(category, data.type_counts), () => form.querySelector<HTMLInputElement>('[name=category][value=all]')!.click());
    }
    const customTypes = (form.dataset.customTypes ?? "").split(",").filter(Boolean);
    for (const type of customTypes) {
      const label = (isEn() ? ENTITY_TYPE_LABELS_EN[type] : SEARCH_TYPE_LABELS_ZH[type]) ?? t("其他类型", "Other type");
      selectedFilter(label, () => {
        const remaining = customTypes.filter((item) => item !== type);
        if (isCrossCategoryTypes(remaining)) {
          form.dataset.customTypes = remaining.join(",");
        } else {
          delete form.dataset.customTypes;
          if (remaining.length) {
            const matchedCat = CATEGORIES.find(([, , members]) => members.length > 0 && remaining.every((tItem) => (members as readonly string[]).includes(tItem)));
            if (matchedCat && remaining.length === matchedCat[2].length) {
              form.dataset.category = matchedCat[0];
              const radio = form.querySelector<HTMLInputElement>(`[name=category][value="${matchedCat[0]}"]`);
              if (radio) radio.checked = true;
            } else {
              form.dataset.customTypes = remaining.join(",");
            }
          }
        }
        refreshCategory();
        changed();
      });
    }
    const scope = form.querySelector<HTMLSelectElement>('[name=content_scope]');
    if (scope && scope.value !== 'all') {
      selectedFilter(scope.selectedOptions[0]?.textContent ?? scope.value, () => { scope.value = 'all'; scope.dispatchEvent(new Event('change', { bubbles: true })); });
    }
    if (modDiffSelect && !modDiffSelect.disabled && modDiffSelect.value !== "all") {
      selectedFilter(modDiffSelect.selectedOptions[0]?.textContent ?? modDiffSelect.value, () => {
        if (!multi) writeSuspendedModDiff(datasetId, null);
        modDiffSelect!.value = "all";
        modDiffSelect!.dispatchEvent(new Event("change", { bubbles: true }));
      });
    }
    if (!multi) {
      if (data.illustrated != null) showIconFilter = data.illustrated > 0;
      art.hidden = !showIconFilter && !artInput.checked;
    }
    if (artInput.checked) selectedFilter(artTitle, () => artInput.click());
    if (allInput.checked) {
      selectedFilter(all.textContent!, () => { allInput.checked = false; allInput.dispatchEvent(new Event('change', { bubbles: true })); }, false);
    }
    for (const input of form.querySelectorAll<HTMLInputElement>(".catalog-facets input:checked, [name=entity_type]:checked")) {
      if (category && input.name === "entity_type" && input.closest("label")?.textContent === coveredCategoryLabel(category, data.type_counts)) continue;
      selectedFilter(input.dataset.label || input.closest("label")?.textContent || t("其他条件", "Other filter"), () => { input.checked = false; input.dispatchEvent(new Event("change", { bubbles: true })); });
    }
    for (const row of rows.querySelectorAll<HTMLElement>(".numeric-row")) {
      const caption = row.hasAttribute("data-player-stat") ? player?.applied(row) : numericCaption(row);
      if (caption) selectedFilter(caption, () => removeCondition(row), !row.hasAttribute("data-player-stat"));
    }
    selected.hidden = !selected.childElementCount;
    if (focusIndex >= 0) {
      const remaining = selected.querySelectorAll("button");
      const fallback = selected.parentElement === primary ? primary.querySelector<HTMLButtonElement>(".filter-orb")
        : aside.hasAttribute("aria-modal") ? close : reset;
      (remaining[focusIndex] ?? remaining[remaining.length - 1] ?? fallback)?.focus({ preventScroll: true });
    }
  }
  function checkNumbers(): boolean {
    numericTitle.textContent = rows.childElementCount > 1 ? t("数值条件 · 同时满足", "Match all stats") : t("数值条件", "Stat Filters");
    const complete = validateNumbers(rows, numericMessage);
    const full = rows.childElementCount >= MAX_NUMERIC_CONDITIONS;
    add.disabled = full || !Object.keys(fields).length;
    for (const shortcut of shortcuts.querySelectorAll("button")) shortcut.disabled = full;
    form.dataset.numericComplete = String(complete);
    syncFilterActions(form);
    return complete;
  }
  let numericPending = false;
  actions.addEventListener("click", event => {
    if (!numericPending || !(event.target instanceof Element && event.target.closest("[data-action=copy-url],.save-toggle"))) return;
    // A delayed response from another library need not reflect the latest edit.
    const linked = new URLSearchParams(location.hash.split("?")[1]).getAll("numeric");
    const draft = stateFromForm(form).catalogFilters?.numeric_conditions ?? [];
    if (linked.length !== draft.length || draft.some((value, i) => JSON.stringify(value) !== linked[i])) changed();
    numericPending = false;
  }, { capture: true });
  function changed(debounce = false, replace = false): void {
    restoreVisual = false;
    refreshSelected();
    const complete = checkNumbers();
    numericPending = debounce && complete;
    debounce ||= !complete;
    form.dispatchEvent(new CustomEvent("filterschange", { detail: { debounce, replace } }));
  }
  function showNumericFields(): void {
    numeric.hidden = !Object.keys(fields).length && !rows.childElementCount;
    if (guide && numeric.hidden) numeric.remove();
    else if (!numeric.parentNode) aside.append(numeric);
  }
  function removeCondition(row: HTMLElement): void {
    const draftOnly = row.hasAttribute("data-player-stat") && !player?.applied(row);
    row.remove();
    showNumericFields();
    if (draftOnly) {
      refreshSelected();
      checkNumbers();
      return;
    }
    changed(false, row.hasAttribute("data-player-stat"));
  }
  function addRow(condition?: NumericCondition, field = Object.keys(fields)[0] ?? ""): HTMLElement {
    const row = node("div", "numeric-row");
    const fieldInput = select("numeric_field", { "": t("选择属性", "Select stat"), ...fields }, condition?.field ?? field, t("属性", "Stat"));
    const operator = select("numeric_operator", operatorLabels(), condition?.operator ?? "gt", t("比较方式", "Operator"));
    const value = node("input"), upper = node("input");
    for (const input of [value, upper]) {
      input.type = "number";
      input.step = "any";
      input.inputMode = "decimal";
      input.setAttribute("aria-errormessage", numericMessage.id);
    }
    value.name = "numeric_value";
    value.value = condition ? String(condition.value) : "";
    upper.name = "numeric_upper";
    upper.value = condition?.upper === undefined ? "" : String(condition.upper);
    upper.placeholder = t("上限", "Max");
    upper.setAttribute("aria-label", t("上限（包含）", "Upper bound, inclusive"));
    fieldInput.setAttribute("aria-errormessage", numericMessage.id);
    const remove = makeButton("×", undefined, "numeric-remove"); remove.setAttribute("aria-label", t("删除此数值条件", "Remove condition"));
    remove.onclick = () => {
      const next = row.nextElementSibling ?? row.previousElementSibling;
      removeCondition(row);
      (next?.querySelector<HTMLInputElement>("[name=numeric_value]") ?? add).focus({ preventScroll: true });
    };
    row.append(fieldInput, operator, value, upper, remove); rows.append(row);
    configureNumericRow(row, condition);
    if (!condition) { value.focus(); changed(true); }
    return row;
  }
  const player = datasetId === "eldenring" && !guide && !multi && !catalogNamesOnly && playerAccess
    ? playerStatFilters(form, rows, playerAccess, {
      fields: (types = typesFromForm(form)) => {
        if (form.dataset.category !== "weapons" || mode.value === "visual" || selectedCatalogNamesOnly(datasetId)) return [];
        return types.flatMap(type => {
          const values = data.numeric_fields?.[type];
          return (type === "weapon" || type === "shield") && Array.isArray(values)
            ? values.filter(key => Object.hasOwn(fields, key)) : [];
        });
      },
      reserved: () => advancedMatch.get(form)?.filters.stat_field,
      add: addRow, validate: checkNumbers, apply: () => changed(false, true), refresh: refreshSelected,
    }) : undefined;
  function refreshCategory(clear = false, metadataOnly = false): void {
    const editing = rows.querySelector<HTMLElement>(":focus");
    const top = editing?.getBoundingClientRect().top;
    const category = CATEGORIES.find(([id]) => id === form.dataset.category)!;
    categories.sync(data.category_counts, data.type_counts);
    refreshMode();
    const previous = [...subtypes.querySelectorAll<HTMLInputElement>("input:checked")].map(input => input.value);
    const focusType = document.activeElement instanceof HTMLInputElement && subtypes.contains(document.activeElement)
      ? document.activeElement.value : undefined;
    subtypes.replaceChildren();
    const labels = isEn() ? ENTITY_TYPE_LABELS_EN : SEARCH_TYPE_LABELS_ZH;
    const members = category[2] as readonly string[];
    const selectedTypes = clear ? [] : restoreSubtype && state.entityTypes.length < members.length
      ? state.entityTypes : previous;
    const availableTypes = members.filter(type => !data.type_counts || (data.type_counts[type] ?? 0) > 0 || selectedTypes.includes(type));
    // A linked subtype must already be checked if the player submits before counts arrive.
    const supportsSubtypes = data.type_counts || multi || state.category || selectedTypes.length > 0
      || ["spells", "arts", "creatures"].includes(category[0]);
    if (supportsSubtypes || clear) restoreSubtype = false;
    if (supportsSubtypes && members.length > 1 && (availableTypes.length > 1 || selectedTypes.length)) {
      for (const type of availableTypes) {
        const label = node("label", "check-field");
        const input = node("input");
        input.type = "checkbox";
        input.name = "entity_type";
        input.value = type;
        input.checked = selectedTypes.includes(type);
        label.append(input, node("span", "", labels[type] ?? t("其他类型", "Other type")));
        subtypes.append(label);
        if (focusType === type) input.focus({ preventScroll: true });
      }
    }
    if (titlesOnly) {
      refreshSelected();
      checkNumbers();
      return;
    }
    const activeTypes = typesFromForm(form);
    const numericTypes = activeTypes.length ? activeTypes : Object.keys(data.numeric_fields ?? {});
    fields = Object.fromEntries(Object.keys(STAT_LABELS)
      .filter(key => numericTypes.some(type => data.numeric_fields?.[type]?.includes(key)))
      .map(key => [key, statLabel(key)]));
    const dropped: string[] = [];
    for (const row of rows.querySelectorAll<HTMLElement>(".numeric-row")) {
      const input = row.querySelector<HTMLSelectElement>("[name=numeric_field]")!;
      const saved = input.value;
      if (saved && !fields[saved] && data.numeric_fields && !multi && !metadataOnly && (mode.value !== "name" || clear)) {
        dropped.push(statLabel(saved)); row.remove();
      }
      else if (data.numeric_fields) {
        input.replaceChildren(new Option(t("选择属性", "Select stat"), ""),
          ...Object.entries(fields).map(([id, label]) => new Option(label, id)));
        if (saved && !fields[saved]) input.append(new Option(statLabel(saved), saved));
        input.value = saved;
      }
    }
    showNumericFields();
    shortcuts.replaceChildren();
    for (const [key, label] of Object.entries(fields).slice(0, guide ? 7 : 6)) {
      shortcuts.append(makeButton(label, () => addRow(undefined, key), "filter-chip"));
    }
    if (dropped.length) {
      notice.hidden = false;
      notice.textContent = isEn()
        ? `Removed filters not applicable to this scope: ${dropped.join(", ")}`
        : `已移除当前范围不适用的条件：${dropped.join("、")}`;
    }
    const draft = stateFromForm(form);
    if (clear && draft.catalogFilters) {
      if (category[0] !== "weapons") { delete draft.catalogFilters.weapon_types; delete draft.catalogFilters.effects; }
      if (!["characters", "creatures"].includes(category[0])) delete draft.catalogFilters.factions;
      if (category[0] !== "armor") delete draft.catalogFilters.armor_slots;
      if (category[0] !== "locations") delete draft.catalogFilters.place_regions;
      delete draft.catalogFilters.subcategories;
    }
    renderCatalogFilters(facets, data, draft);
    refreshSelected();
    checkNumbers();
    if (editing && top !== undefined) queueMicrotask(() => {
      if (document.activeElement === editing) aside.scrollTop += editing.getBoundingClientRect().top - top;
    });
  }
  for (const condition of state.catalogFilters?.numeric_conditions ?? []) {
    fields[condition.field] = statLabel(condition.field); addRow(condition);
  }
  // Preserve saved facets until the actual dataset options arrive.
  if (!titlesOnly) renderCatalogFilters(facets, data, state);
  refreshCategory();
  add.onclick = () => addRow();
  form.addEventListener("change", event => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)) return;
    if (player?.edit(target)) return;
    if (target.name === "query" || target.classList.contains("facet-search-input") ||
        target.closest("dialog.icon-dialog")) return;
    if (target.name === "mode") {
      if (mode.value === "name" && restoreSubtype) refreshCategory(false, true);
      else refreshMode();
    }
    if (target.name === "mod_diff") {
      if (!multi) writeSuspendedModDiff(datasetId, null);
      notice.hidden = true;
    }
    if (target.name === "entity_type") refreshCategory();
    if (target.name === "category") {
      delete form.dataset.customTypes;
      form.dataset.category = target.value;
      if (modDiffSelect && !multi) {
        const nextKey = scopeKeyForForm(form);
        const knownSupport = modDiffSupportMap.get(nextKey);
        if (knownSupport === false) {
          suspendModDiff(true);
        } else {
          const suspended = readSuspendedModDiff(datasetId);
          setModDiffDisabled(false);
          if (suspended && modDiffSelect.value === "all") {
            modDiffSelect.value = suspended;
            writeSuspendedModDiff(datasetId, null);
            showModDiffNotice("restored");
          } else {
            notice.hidden = true;
          }
        }
      }
      refreshCategory(true);
    }
    changed(target.name.startsWith("numeric_"));
  });
  form.addEventListener("input", event => {
    const target = event.target;
    if (target instanceof HTMLInputElement && target.name.startsWith("numeric_") && !player?.edit(target)) changed(true);
  });
  form.addEventListener("refreshselected", refreshSelected);
  form.addEventListener("facetmeta", event => {
    data = (event as CustomEvent<CatalogResponse>).detail;
    refreshCategory(false, true);
  });
  form.addEventListener("facetdata", event => {
    data = (event as CustomEvent<CatalogResponse>).detail;
    delete form.dataset.modDiffAutoAdjusted;
    // A filtered name result or partial multi-library response can omit valid facets.
    if (multi || mode.value === "name") {
      refreshCategory();
      return;
    }
    const removed: string[] = [];
    for (const input of facets.querySelectorAll<HTMLInputElement>("input:checked")) {
      if (input.name === "effect_match" || input.name === "subcategory_parent") continue;
      // Omitted dynamic counts do not revoke an explicitly selected catalog filter.
      if (data.dynamicCounts === true && OPTIONAL_SEARCH_FACETS.has(input.name)) continue;
      const available = data.facets[input.name] ?? [];
      if (!available.some(option => option.value === input.value || option.value.startsWith(input.value + "."))) {
        input.checked = false; removed.push(input.dataset.label || t("其他条件", "Other filter"));
      }
    }
    if (removed.length) {
      notice.hidden = false;
      notice.textContent = isEn()
        ? `This library does not support these filters. Removed ${removed.join(", ")}.`
        : `当前资料库不支持这些条件，已移除${removed.join("、")}。`;
    }
    if (modDiffSelect) {
      const currentKey = scopeKeyForForm(form);
      const hasAnyFacetPayload =
        typeof data.mod_diff_applicable === "boolean"
        || Object.keys(data.facets).length > 0;
      if (hasAnyFacetPayload) {
        const applicable = isModDiffApplicableFromResponse(data);
        modDiffSupportMap.set(currentKey, applicable);
        if (!applicable) {
          if (suspendModDiff(currentKey !== "all")) form.dataset.modDiffAutoAdjusted = "suspended";
        } else {
          setModDiffDisabled(false);
        }
      }
    }
    refreshCategory();
  });
  form.addEventListener("submit", () => {
    restoreVisual = false;
    if (mode.value === "text") advancedMatch.delete(form);
  });
  form.addEventListener("clearfilters", event => {
    numericPending = false;
    restoreVisual = false;
    advancedMatch.delete(form);
    const keep = (event as CustomEvent<SearchState>).detail;
    mode.value = keep?.nameOnly ? "name" : keep?.visual ? "visual" : "text";
    delete form.dataset.customTypes;
    delete form.dataset.modDiffAutoAdjusted;
    if (!multi) writeSuspendedModDiff(datasetId, null);
    form.dataset.category = "all"; rows.replaceChildren();
    for (const input of form.querySelectorAll<HTMLInputElement>("input")) {
      if (input === query && keep?.query !== undefined) continue;
      if (input.type === "radio") input.checked = input.value === "all";
      else if (input.type === "checkbox") input.checked = false;
      else input.value = "";
    }
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]");
    if (scope) scope.value = "all";
    if (modDiffSelect) {
      modDiffSelect.value = "all";
      setModDiffDisabled(false);
    }
    notice.hidden = true; state = { ...state, entityTypes: [], catalogFilters: undefined, offset: undefined, cursor: undefined };
    refreshCategory(true);
  });
  return form;
}

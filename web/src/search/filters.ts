import { element as node, button as makeButton } from "../dom";
import type { NumericCondition } from "../api/types";
import { selectedCatalogNamesOnly } from "../datasets";
import {
  ENTITY_TYPE_LABELS_EN, SEARCH_TYPE_LABELS_ZH,
  STAT_FILTER_LABELS_EN, STAT_FILTER_LABELS_ZH as STAT_LABELS, isEn, t,
} from "../i18n";
import { catalogFiltersFromForm, renderCatalogFilters, type CatalogResponse } from "./catalog";
import { CATEGORIES, coveredCategoryLabel, createCategories } from "./categories";
import { configureNumericRow, numericCaption, numericCondition, validateNumbers } from "./numeric-editor";
import { playerStatFilters, type PlayerFilterAccess } from "./player-stat-filters";
import type { SearchState } from "./state";
import "./stat-filters.css";

export { CATEGORIES } from "./categories";
export { withPlayerFilters } from "./player-stat-filters";

export { STAT_LABELS };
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

const CATEGORY_PLACEHOLDERS_ZH: Record<string, string> = {
  all: "名称或描述，例如：月、腐败、恢复专注值",
  classes: "搜索职业名称或初始装备，例如：流浪骑士、观星者",
  weapons: "搜索武器或盾牌，例如：打刀、名刀月隐、黄铜盾",
  armor: "搜索防具名称或套装，例如：拉塔恩、孤牢、辉石头罩",
  talismans: "搜索护符名称或效果，例如：拉达冈、亚历山大、恢复精力",
  arts: "搜索战灰或战技，例如：居合、狮子斩、猎犬步法",
  spells: "搜索魔法或祷告，例如：彗星亚兹勒、黄金树立誓",
  spirits: "搜索骨灰名称，例如：仿身泪滴、黑刀狄希",
  characters: "搜索人物名称，例如：菈妮、梅琳娜、魔法师瑟濂",
  creatures: "搜索首领或生物，例如：拉塔恩、玛莲妮亚、熔炉骑士",
  locations: "搜索地点名称，例如：小黄金树、史东薇尔城、幽影城",
  items: "搜索物品、材料或消耗品，例如：失色锻造石、制作笔记、灵药",
  mechanics: "搜索机制规则，例如：出血、韧性、异常、强化",
};

const CATEGORY_PLACEHOLDERS_EN: Record<string, string> = {
  all: "Name or description, e.g. Moonveil, Scarlet Rot, FP",
  classes: "Search classes or starting gear, e.g. Vagabond, Astrologer",
  weapons: "Search weapons or shields, e.g. Uchigatana, Moonveil, Brass Shield",
  armor: "Search armor sets or pieces, e.g. Radahn, Solitude, Glintstone",
  talismans: "Search talismans or effects, e.g. Radagon, Alexander, stamina",
  arts: "Search Ashes of War or skills, e.g. Unsheathe, Lion's Claw",
  spells: "Search sorceries or incantations, e.g. Comet Azur, Golden Vow",
  spirits: "Search Spirit Ashes, e.g. Mimic Tear, Black Knife Tiche",
  characters: "Search characters, e.g. Ranni, Melina, Sorceress Sellen",
  creatures: "Search bosses or enemies, e.g. Radahn, Malenia, Crucible Knight",
  locations: "Search locations, e.g. Minor Erdtree, Stormveil, Shadow Keep",
  items: "Search items or materials, e.g. Somber Smithing Stone, Cookbook",
  mechanics: "Search game mechanics, e.g. Bleed, Poise, Scaling",
};

function placeholderForCategory(categoryId: string): string {
  return isEn()
    ? (CATEGORY_PLACEHOLDERS_EN[categoryId] ?? CATEGORY_PLACEHOLDERS_EN.all!)
    : (CATEGORY_PLACEHOLDERS_ZH[categoryId] ?? CATEGORY_PLACEHOLDERS_ZH.all!);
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
  const placeholder = () => multi ? t("名称或描述", "Name or description")
    : guide ? t("名称、别名或玩法", "Name, alias or gameplay")
      : placeholderForCategory(form.dataset.category!);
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
  primary.append(bar, options);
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
  query.addEventListener("input", markNameLength);
  function refreshMode(): void {
    const visual = mode.value === "visual", nameOnly = mode.value === "name";
    all.hidden = allInput.disabled = visual || nameOnly;
    if (allInput.disabled) allInput.checked = false;
    hint.textContent = nameOnly ? nameHint : visual
      ? t("描述颜色、轮廓或材质，仅查有图标的词条。", "Describe colour, shape or material. Entries with icons only.")
      : defaultHint;
    query.placeholder = titlesOnly ? t("中文或英文名称", "Chinese or English name")
      : nameOnly ? t("名称或别名", "Name or alias")
      : visual ? t("例如，金色弯曲的长剑、石像鬼大剑", "Try a curved golden sword, or Gargoyle’s Greatsword")
      : placeholder();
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
  let showIconFilter = artInput.checked;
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
  numeric.append(node("h3", "", t("数值条件", "Stat Filters")), node("p", "muted", t("同时满足以下条件", "Must satisfy all conditions")));
  if (guide || multi) numeric.append(node("p", "stat-source muted", t(
    "未标注项不参加匹配。",
    "Only documented values are matched. Entries missing a requested stat are excluded.",
  )));
  const shortcuts = node("div", "numeric-shortcuts"), rows = node("div", "numeric-rows");
  const numericMessage = node("p", "numeric-message");
  numericMessage.id = "numeric-message";
  numericMessage.hidden = true;
  numericMessage.setAttribute("role", "status");
  const add = makeButton(t("＋ 添加条件", "+ Add condition"));
  numeric.append(shortcuts, rows, numericMessage, add);
  const selected = node("div", "selected-filters"); selected.setAttribute("aria-label", t("已选筛选条件", "Active filters"));
  const notice = node("p", "filter-notice muted"); notice.setAttribute("role", "status"); notice.hidden = true;
  const validation = node("p", "form-error"); validation.id = "search-form-error"; validation.setAttribute("role", "alert"); validation.hidden = true;
  const actions = node("div", "search-actions");
  const reset = node("button", "button button--quiet filter-reset", t("全部重置", "Reset all")); reset.type = "reset";
  reset.title = t("清除关键词和全部筛选条件", "Clear the query and all filters");
  const copy = makeButton(t("复制链接", "Copy link")); copy.dataset.action = "copy-url";
  const copyStatus = node("span", "copy-status"); copyStatus.setAttribute("role", "status");
  actions.append(copy, copyStatus);
  options.append(actions);
  close.before(reset);
  aside.append(heading, selected, notice, validation);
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
    const complete = validateNumbers(rows, numericMessage);
    form.dataset.numericComplete = String(complete);
    const image = form.querySelector<HTMLButtonElement>(".icon-trigger");
    if (image) image.disabled = !complete;
    copy.disabled = !complete;
    if (copy.disabled) copy.setAttribute("aria-describedby", numericMessage.id);
    else copy.removeAttribute("aria-describedby");
    return complete;
  }
  let numericPending = false;
  copy.addEventListener("click", () => {
    if (!numericPending) return;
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
    if (debounce || numericPending) copyStatus.textContent = "";
    numericPending = debounce && complete;
    debounce ||= !complete;
    form.dispatchEvent(new CustomEvent("filterschange", { detail: { debounce, replace } }));
  }
  function showNumericFields(): void {
    numeric.hidden = !Object.keys(fields).length && !rows.childElementCount;
    if (guide && numeric.hidden) numeric.remove();
    else if (!numeric.parentNode) aside.append(numeric);
    add.disabled = !Object.keys(fields).length;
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
        const suspended = readSuspendedModDiff(datasetId);
        if (knownSupport === false) {
          if (modDiffSelect.value !== "all") {
            writeSuspendedModDiff(datasetId, modDiffSelect.value);
            modDiffSelect.value = "all";
            setModDiffDisabled(true);
            showModDiffNotice("suspended");
          } else {
            setModDiffDisabled(true);
            showModDiffNotice(suspended ? "suspended" : "unavailable");
          }
        } else {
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
          if (modDiffSelect.value !== "all") {
            writeSuspendedModDiff(datasetId, modDiffSelect.value);
            modDiffSelect.value = "all";
            setModDiffDisabled(true);
            showModDiffNotice("suspended");
            form.dataset.modDiffAutoAdjusted = "suspended";
          } else {
            setModDiffDisabled(true);
            if (readSuspendedModDiff(datasetId)) {
              showModDiffNotice("suspended");
            } else if (currentKey !== "all") {
              showModDiffNotice("unavailable");
            }
          }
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
    mode.value = (event as CustomEvent<{ nameOnly?: boolean }>).detail?.nameOnly ? "name" : "text";
    delete form.dataset.customTypes;
    delete form.dataset.modDiffAutoAdjusted;
    if (!multi) writeSuspendedModDiff(datasetId, null);
    form.dataset.category = "all"; rows.replaceChildren();
    for (const input of form.querySelectorAll<HTMLInputElement>("input")) {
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

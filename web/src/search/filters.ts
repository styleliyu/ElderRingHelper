import type { NumericCondition } from "../api/types";
import { CATEGORY_LABELS_EN, ENTITY_TYPE_LABELS_EN, STAT_FILTER_LABELS_EN, isEn, t } from "../i18n";
import { catalogFiltersFromForm, renderCatalogFilters, type CatalogResponse } from "./catalog";
import type { SearchState } from "./state";

export const CATEGORIES = [
  ["all", "全部", []], ["classes", "职业", ["class"]], ["weapons", "武器", ["weapon", "shield", "ammo"]],
  ["armor", "防具", ["armor"]], ["talismans", "护符", ["talisman"]],
  ["arts", "战灰／战技", ["ash_of_war", "skill"]], ["spells", "法术", ["sorcery", "incantation"]],
  ["spirits", "骨灰", ["spirit_ash"]], ["characters", "人物", ["character"]],
  ["creatures", "生物／首领", ["creature", "boss"]], ["locations", "地点", ["location"]],
  ["items", "物品", ["material", "consumable", "item"]],
] as const;

export const STAT_LABELS: Record<string, string> = {
  "requirements.strength": "力量需求", "requirements.dexterity": "灵巧需求", "requirements.intelligence": "智力需求",
  "requirements.faith": "信仰需求", "requirements.arcane": "感应需求", weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗",
  "status_buildup.bleed": "出血累积", "status_buildup.frost": "冻伤累积", "status_buildup.poison": "中毒累积",
  "status_buildup.scarlet_rot": "猩红腐败累积", "status_buildup.sleep": "睡眠累积", "status_buildup.madness": "发狂累积",
  "status_buildup.death_blight": "死亡累积",
};
const OPERATORS = { gt: "大于", lt: "小于", eq: "等于", between: "介于" };
function node<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", text?: string): HTMLElementTagNameMap[K] {
  const result = document.createElement(tag); result.className = className;
  if (text !== undefined) result.textContent = text;
  return result;
}
function select(name: string, choices: Record<string, string>, value: string, label: string): HTMLSelectElement {
  const result = node("select"); result.name = name; result.setAttribute("aria-label", label);
  for (const [key, text] of Object.entries(choices)) {
    const option = node("option", "", text); option.value = key; result.append(option);
  }
  result.value = value; return result;
}
function categoryFor(state: SearchState): string {
  if (CATEGORIES.some(([id]) => id === state.category)) return state.category!;
  if (!state.entityTypes.length) return "all";
  return CATEGORIES.find(([, , types]) => state.entityTypes.every(type => (types as readonly string[]).includes(type)))?.[0] ?? "all";
}
function typesFromForm(form: HTMLFormElement): string[] {
  const children = [...form.querySelectorAll<HTMLInputElement>("[name=entity_type]:checked")].map(input => input.value);
  return children.length ? children : [...(CATEGORIES.find(([id]) => id === form.dataset.category)?.[2] ?? [])];
}
function conditionsFromForm(form: HTMLFormElement, onlyComplete = false): NumericCondition[] | null {
  const result: NumericCondition[] = [];
  for (const row of form.querySelectorAll<HTMLElement>(".numeric-row")) {
    const field = row.querySelector<HTMLSelectElement>("[name=numeric_field]")!.value;
    const operator = row.querySelector<HTMLSelectElement>("[name=numeric_operator]")!.value as NumericCondition["operator"];
    const lower = row.querySelector<HTMLInputElement>("[name=numeric_value]")!.value;
    const upper = row.querySelector<HTMLInputElement>("[name=numeric_upper]")!.value;
    if (!field || !lower.trim() || (operator === "between" && !upper.trim())) { if (onlyComplete) continue; return null; }
    const value = Number(lower), end = Number(upper);
    if (!Number.isFinite(value) || (operator === "between" && (!Number.isFinite(end) || value > end))) { if (onlyComplete) continue; return null; }
    result.push({ field, operator, value, ...(operator === "between" ? { upper: end } : {}) });
  }
  return result;
}

export function stateFromForm(form: HTMLFormElement): SearchState {
  const data = new FormData(form);
  const filters = catalogFiltersFromForm(form) ?? {};
  const numeric = conditionsFromForm(form, true);
  if (numeric?.length) filters.numeric_conditions = numeric;
  return { query: String(data.get("query") ?? "").trim(), entityTypes: typesFromForm(form),
    category: form.dataset.category, contentScope: (data.get("content_scope") ?? "all") as SearchState["contentScope"],
    statContext: "any", requireAllTerms: data.get("require_all_terms") === "on", filters: {},
    ...(Object.keys(filters).length ? { catalogFilters: filters } : {}) };
}

function categoryLabel(id: string, zh: string): string {
  return isEn() ? (CATEGORY_LABELS_EN[id] ?? zh) : zh;
}
function statLabel(key: string): string {
  return isEn() ? (STAT_FILTER_LABELS_EN[key] ?? STAT_LABELS[key] ?? key) : (STAT_LABELS[key] ?? key);
}
function operatorLabels(): Record<string, string> {
  return isEn()
    ? { gt: ">", lt: "<", eq: "=", between: "Between" }
    : OPERATORS;
}
export function createSearchForm(state: SearchState, datasetId = "eldenring"): HTMLFormElement {
  const form = node("form", "search-form"); form.noValidate = true; form.dataset.category = categoryFor(state);
  const primary = node("div", "search-primary");
  const queryLabel = node("label", "search-query");
  queryLabel.append(node("span", "field__label", t("检索词", "Search")));
  const query = node("input"); query.type = "search"; query.name = "query"; query.value = state.query;
  query.placeholder = t("名称或描述，例如：月、腐败、恢复专注值", "Name or description, e.g. Moonveil, Scarlet Rot, FP"); query.autocomplete = "off";
  queryLabel.append(query);
  const submit = node("button", "button button--primary", t("搜索", "Search")); submit.type = "submit";
  const all = node("label", "check-field search-all-terms");
  const allInput = node("input"); allInput.type = "checkbox"; allInput.name = "require_all_terms"; allInput.checked = state.requireAllTerms;
  all.append(allInput, node("span", "", t("要求全部检索词命中", "Match all terms")));
  const hint = node("p", "muted search-query-hint", t("留空浏览所选范围；多个关键词用空格分开", "Leave blank to browse; separate keywords with spaces"));
  hint.id = "search-query-hint"; query.setAttribute("aria-describedby", hint.id);
  primary.append(queryLabel, submit, all, hint);

  const aside = node("aside", "search-filters"); aside.id = "search-filter-panel"; aside.setAttribute("aria-label", t("筛选词条", "Filters"));
  const heading = node("div", "filter-heading"); heading.append(node("h2", "", t("筛选词条", "Filters")));
  const close = node("button", "button button--quiet filter-close", t("完成", "Done")); close.type = "button"; heading.append(close);
  const scopeLabel = node("label", "field"); scopeLabel.append(node("span", "field__label", t("内容范围", "Scope")), select("content_scope", { all: t("本体 + DLC", "Base + DLC"), base: t("仅本体", "Base Game Only"), dlc: t("仅 DLC", "DLC Only") }, state.contentScope, t("内容范围", "Scope")));
  let modDiffSelect: HTMLSelectElement | null = null;
  let modDiffField: HTMLLabelElement | null = null;
  if (datasetId !== "eldenring") {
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
  const categories = node("fieldset", "filter-fieldset category-fieldset"); categories.append(node("legend", "", t("分类", "Category")));
  const grid = node("div", "category-grid");
  for (const [id, label] of CATEGORIES) {
    const choice = node("label", "category-chip"); const input = node("input");
    input.type = "radio"; input.name = "category"; input.value = id; input.checked = id === form.dataset.category;
    choice.append(input, node("span", "", categoryLabel(id, label))); grid.append(choice);
  }
  categories.append(grid);
  const subtypes = node("div", "category-subtypes");
  const facets = node("div", "catalog-facets");
  const numeric = node("section", "numeric-filters");
  numeric.append(node("h3", "", t("数值条件", "Stat Filters")), node("p", "muted", t("同时满足以下条件", "Must satisfy all conditions")));
  const shortcuts = node("div", "numeric-shortcuts"), rows = node("div", "numeric-rows");
  const add = node("button", "button button--quiet", t("＋ 添加条件", "+ Add condition")); add.type = "button";
  numeric.append(shortcuts, rows, add);
  const selected = node("div", "selected-filters"); selected.setAttribute("aria-label", t("已选筛选条件", "Active filters"));
  const notice = node("p", "filter-notice muted"); notice.setAttribute("role", "status"); notice.hidden = true;
  const validation = node("p", "form-error"); validation.id = "search-form-error"; validation.setAttribute("role", "alert"); validation.hidden = true;
  const actions = node("div", "search-actions");
  const reset = node("button", "button button--quiet", t("清除筛选", "Clear filters")); reset.type = "reset";
  const copy = node("button", "button button--quiet", t("复制当前链接", "Copy link")); copy.type = "button"; copy.dataset.action = "copy-url";
  const copyStatus = node("span", "copy-status"); copyStatus.setAttribute("role", "status");
  actions.append(reset, copy, copyStatus);
  aside.append(heading, scopeLabel, ...(modDiffField ? [modDiffField] : []), categories, subtypes, facets, numeric, selected, notice, validation, actions);
  form.append(primary, aside);
  let data: CatalogResponse = { total: 0, offset: 0, limit: 30, items: [], facets: {} };
  let fields: Record<string, string> = {};
  let initialCategory = true;

  function refreshSelected(): void {
    selected.replaceChildren();
    const category = CATEGORIES.find(([id]) => id === form.dataset.category);
    if (category && category[0] !== "all") {
      const chip = node("button", "filter-chip", `${categoryLabel(category[0], category[1])} ×`); chip.type = "button";
      chip.onclick = () => form.querySelector<HTMLInputElement>('[name=category][value=all]')!.click();
      selected.append(chip);
    }
    const scope = form.querySelector<HTMLSelectElement>('[name=content_scope]');
    if (scope && scope.value !== 'all') {
      const chip = node('button', 'filter-chip', `${scope.selectedOptions[0]?.textContent} ×`); chip.type = 'button';
      chip.onclick = () => { scope.value = 'all'; scope.dispatchEvent(new Event('change', { bubbles: true })); };
      selected.append(chip);
    }
    if (modDiffSelect && modDiffSelect.value !== "all") {
      const chip = node("button", "filter-chip", `${modDiffSelect.selectedOptions[0]?.textContent ?? modDiffSelect.value} ×`); chip.type = "button";
      chip.onclick = () => { modDiffSelect!.value = "all"; modDiffSelect!.dispatchEvent(new Event("change", { bubbles: true })); };
      selected.append(chip);
    }
    if (allInput.checked) {
      const chip = node('button', 'filter-chip', `${t('全部检索词命中', 'Match all terms')} ×`); chip.type = 'button';
      chip.onclick = () => { allInput.checked = false; allInput.dispatchEvent(new Event('change', { bubbles: true })); };
      selected.append(chip);
    }
    for (const input of form.querySelectorAll<HTMLInputElement>(".catalog-facets input:checked, [name=entity_type]:checked")) {
      const chip = node("button", "filter-chip", `${input.dataset.label ?? input.closest("label")?.textContent ?? input.value} ×`); chip.type = "button";
      chip.onclick = () => { input.checked = false; input.dispatchEvent(new Event("change", { bubbles: true })); };
      selected.append(chip);
    }
    for (const row of rows.querySelectorAll<HTMLElement>(".numeric-row")) {
      const caption = row.querySelector<HTMLSelectElement>("select")!.selectedOptions[0]?.textContent;
      if (!caption) continue;
      const operator = row.querySelector<HTMLSelectElement>("[name=numeric_operator]")!;
      const value = row.querySelector<HTMLInputElement>("[name=numeric_value]")!.value;
      const upper = row.querySelector<HTMLInputElement>("[name=numeric_upper]")!.value;
      const chip = node("button", "filter-chip", `${caption} ${operator.selectedOptions[0]?.textContent ?? ""} ${value}${operator.value === "between" ? (isEn() ? `–${upper}` : `～${upper}`) : ""} ×`); chip.type = "button";
      chip.onclick = () => { row.remove(); changed(); }; selected.append(chip);
    }
    selected.hidden = !selected.childElementCount;
  }
  function changed(debounce = false): void {
    refreshSelected();
    form.dataset.numericComplete = String(conditionsFromForm(form) !== null);
    form.dispatchEvent(new CustomEvent("filterschange", { detail: { debounce } }));
  }
  function addRow(condition?: NumericCondition, field = Object.keys(fields)[0] ?? ""): void {
    const row = node("div", "numeric-row");
    const fieldInput = select("numeric_field", { "": t("选择字段", "Select stat"), ...fields }, condition?.field ?? field, t("数值字段", "Stat field"));
    const operator = select("numeric_operator", operatorLabels(), condition?.operator ?? "gt", t("比较方式", "Operator"));
    const value = node("input"); value.type = "number"; value.name = "numeric_value"; value.step = "any"; value.setAttribute("aria-label", t("数值", "Value")); value.value = condition ? String(condition.value) : "";
    const upper = node("input"); upper.type = "number"; upper.name = "numeric_upper"; upper.step = "any"; upper.setAttribute("aria-label", t("上限（包含）", "Upper bound")); upper.value = condition?.upper === undefined ? "" : String(condition.upper);
    upper.hidden = operator.value !== "between"; upper.disabled = upper.hidden;
    const remove = node("button", "numeric-remove", "×"); remove.type = "button"; remove.setAttribute("aria-label", t("删除此数值条件", "Remove condition"));
    remove.onclick = () => { row.remove(); changed(); };
    operator.addEventListener("change", () => { upper.hidden = operator.value !== "between"; upper.disabled = upper.hidden; });
    row.append(fieldInput, operator, value, upper, remove); rows.append(row);
    if (!condition) { value.focus(); changed(true); }
  }
  function refreshCategory(clear = false): void {
    const category = CATEGORIES.find(([id]) => id === form.dataset.category)!;
    const previous = [...subtypes.querySelectorAll<HTMLInputElement>("input:checked")].map(input => input.value);
    subtypes.replaceChildren();
    const labels: Record<string, string> = isEn()
      ? ENTITY_TYPE_LABELS_EN
      : { sorcery: "魔法", incantation: "祷告", ash_of_war: "战灰", skill: "战技", creature: "生物", boss: "首领" };
    if (["spells", "arts", "creatures"].includes(category[0])) for (const type of category[2]) {
      const label = node("label", "check-field"); const input = node("input"); input.type = "checkbox"; input.name = "entity_type"; input.value = type;
      input.checked = !clear && (initialCategory ? state.entityTypes.length === 1 && state.entityTypes.includes(type) : previous.includes(type));
      label.append(input, node("span", "", labels[type] ?? type)); subtypes.append(label);
    }
    const activeTypes = [...category[2]] as string[];
    fields = Object.fromEntries(Object.keys(STAT_LABELS).filter(key => activeTypes.some(type => data.numeric_fields?.[type]?.includes(key))).map(key => [key, statLabel(key)]));
    const dropped: string[] = [];
    for (const row of rows.querySelectorAll<HTMLElement>(".numeric-row")) {
      const input = row.querySelector<HTMLSelectElement>("[name=numeric_field]")!;
      const saved = input.value;
      if (saved && !fields[saved] && data.numeric_fields) { dropped.push(statLabel(saved)); row.remove(); }
      else if (fields[saved]) input.replaceWith(select("numeric_field", { "": t("选择字段", "Select stat"), ...fields }, saved, t("数值字段", "Stat field")));
    }
    numeric.hidden = !Object.keys(fields).length && !rows.childElementCount;
    add.disabled = !Object.keys(fields).length;
    shortcuts.replaceChildren();
    for (const [key, label] of Object.entries(fields).slice(0, 6)) {
      const button = node("button", "filter-chip", label); button.type = "button";
      button.onclick = () => addRow(undefined, key); shortcuts.append(button);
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
    form.dataset.numericComplete = String(conditionsFromForm(form) !== null);
    initialCategory = false;
  }
  for (const condition of state.catalogFilters?.numeric_conditions ?? []) {
    fields[condition.field] = statLabel(condition.field); addRow(condition);
  }
  // Preserve saved facets until the actual dataset options arrive.
  renderCatalogFilters(facets, data, state);
  refreshCategory();
  add.onclick = () => addRow();
  form.addEventListener("change", event => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement || target instanceof HTMLSelectElement)) return;
    if (target.name === "query") return;
    if (target.name === "category") { form.dataset.category = target.value; refreshCategory(true); }
    changed(target.name.startsWith("numeric_"));
  });
  form.addEventListener("input", event => {
    const target = event.target;
    if (target instanceof HTMLInputElement && target.name.startsWith("numeric_")) changed(true);
  });
  form.addEventListener("facetdata", event => {
    data = (event as CustomEvent<CatalogResponse>).detail;
    const removed: string[] = [];
    for (const input of facets.querySelectorAll<HTMLInputElement>("input:checked")) {
      if (input.name === "effect_match" || input.name === "subcategory_parent") continue;
      const available = data.facets[input.name] ?? [];
      if (!available.some(option => option.value === input.value || option.value.startsWith(input.value + "."))) {
        input.checked = false; removed.push(input.dataset.label ?? input.value);
      }
    }
    if (removed.length) {
      notice.hidden = false;
      notice.textContent = isEn()
        ? `Removed filters unsupported by this dataset: ${removed.join(", ")}`
        : `当前数据集不支持这些条件，已移除：${removed.join("、")}`;
    }
    refreshCategory();
  });
  form.addEventListener("clearfilters", () => {
    form.dataset.category = "all"; rows.replaceChildren();
    for (const input of form.querySelectorAll<HTMLInputElement>("input")) {
      if (input.type === "radio") input.checked = input.value === "all";
      else if (input.type === "checkbox") input.checked = false;
      else input.value = "";
    }
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]");
    if (scope) scope.value = "all";
    notice.hidden = true; state = { ...state, entityTypes: [], catalogFilters: undefined };
    refreshCategory(true);
  });
  return form;
}

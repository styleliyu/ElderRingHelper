import type { NumericCondition } from "../api/types";
import { CATEGORY_LABELS_EN, ENTITY_TYPE_LABELS_EN, STAT_FILTER_LABELS_EN, isEn, t } from "../i18n";
import { catalogFiltersFromForm, renderCatalogFilters, type CatalogResponse } from "./catalog";
import { ENTITY_TYPES, type SearchState } from "./state";

export const CATEGORIES = [
  ["all", "全部", []], ["classes", "职业", ["class"]], ["weapons", "武器", ["weapon", "shield", "ammo"]],
  ["armor", "防具", ["armor"]], ["talismans", "护符", ["talisman"]],
  ["arts", "战灰／战技", ["ash_of_war", "skill"]], ["spells", "法术", ["sorcery", "incantation"]],
  ["spirits", "骨灰", ["spirit_ash"]], ["characters", "人物", ["character", "other_npc"]],
  ["creatures", "生物／首领", ["creature", "boss"]], ["locations", "地点", ["location"]],
  ["items", "物品", ["material", "consumable", "item"]], ["mechanics", "机制", ["mechanic"]],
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
const ENTITY_TYPE_LABELS_ZH: Record<string, string> = Object.fromEntries(ENTITY_TYPES);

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
    ...(data.get("mode") === "visual" ? { visual: true } : {}),
    category: form.dataset.category, contentScope: (data.get("content_scope") ?? "all") as SearchState["contentScope"],
    statContext: "any", requireAllTerms: data.get("require_all_terms") === "on", filters: {},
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
const VALID_MOD_DIFF_VALUES = new Set(["changed", "added", "modified", "unchanged"]);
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

export function createSearchForm(state: SearchState, datasetId = "eldenring", guide = false): HTMLFormElement {
  const form = node("form", "search-form"); form.noValidate = true; form.dataset.category = categoryFor(state);
  if (isCrossCategoryTypes(state.entityTypes)) {
    form.dataset.customTypes = [...new Set(state.entityTypes)].sort().join(",");
  } else {
    delete form.dataset.customTypes;
  }
  const primary = node("div", "search-primary");
  const queryLabel = node("label", "search-query");
  queryLabel.append(node("span", "field__label", t("检索词", "Search")));
  const query = node("input"); query.type = "search"; query.name = "query"; query.value = state.query;
  const placeholder = () => guide ? t("搜索指南", "Search guide")
    : placeholderForCategory(form.dataset.category!);
  query.placeholder = placeholder(); query.autocomplete = "off";
  queryLabel.append(query);
  const submit = node("button", "button button--primary", t("搜索", "Search")); submit.type = "submit";
  const all = node("label", "check-field search-all-terms");
  const allInput = node("input"); allInput.type = "checkbox"; allInput.name = "require_all_terms"; allInput.checked = state.requireAllTerms;
  all.append(allInput, node("span", "", t("要求全部检索词命中", "Match all terms")));
  const hint = node("p", "muted search-query-hint", t("留空浏览所选范围；多个关键词用空格分开", "Leave blank to browse; separate keywords with spaces"));
  hint.id = "search-query-hint"; query.setAttribute("aria-describedby", hint.id);
  primary.append(queryLabel, submit, all, hint);
  const defaultHint = hint.textContent;
  const mode = select("mode", { text: t("综合搜索", "Search"), visual: t("按外观找图", "Find by appearance") },
    state.visual ? "visual" : "text", t("搜索模式", "Search mode"));
  mode.classList.add("search-mode");
  function refreshMode(): void {
    const visual = primary.contains(mode) && mode.value === "visual";
    all.hidden = allInput.disabled = visual;
    if (visual) allInput.checked = false;
    hint.textContent = visual
      ? t("可描述颜色、轮廓或材质，也可以加上系列名。仅搜索有图标的词条。", "Describe the colour, shape or material, or add a family name. Only entries with icons are included.")
      : defaultHint;
    query.placeholder = visual ? t("例如，金色弯曲的长剑、石像鬼大剑", "Try a curved golden sword, or Gargoyle’s Greatsword")
      : placeholder();
  }
  form.addEventListener("enablevisual", () => { primary.prepend(mode); refreshMode(); refreshSelected(); });

  const aside = node("aside", "search-filters"); aside.id = "search-filter-panel"; aside.setAttribute("aria-label", t("筛选词条", "Filters"));
  const heading = node("div", "filter-heading"); heading.append(node("h2", "", t("筛选词条", "Filters")));
  const close = node("button", "button button--quiet filter-close", t("完成", "Done")); close.type = "button"; heading.append(close);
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
  aside.append(heading);
  if (!guide) aside.append(scopeLabel);
  if (modDiffField) aside.append(modDiffField);
  aside.append(categories, subtypes, facets);
  if (!guide) aside.append(numeric);
  aside.append(selected, notice, validation, actions);
  form.append(primary, aside);
  let data: CatalogResponse = { total: 0, offset: 0, limit: 30, items: [], facets: {} };
  let fields: Record<string, string> = {};
  let initialCategory = true;
  const modDiffSupportMap = (() => {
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
        "当前分类暂无与原版差异对照数据，已暂时停用差异筛选；切回支持的分类后将自动恢复。",
        "Base-game diff filtering is unavailable for this category and has been paused; it will restore when switching back.",
      );
    } else if (kind === "restored") {
      notice.textContent = t(
        "已恢复此前的差异筛选条件。",
        "Restored your previous diff filter.",
      );
    } else {
      notice.textContent = t(
        "当前分类暂无与原版差异对照数据，差异筛选不适用。",
        "Base-game diff filtering is not applicable to this category.",
      );
    }
  }

  function refreshSelected(): void {
    selected.replaceChildren();
    const category = CATEGORIES.find(([id]) => id === form.dataset.category);
    if (category && category[0] !== "all") {
      const chip = node("button", "filter-chip", `${categoryLabel(category[0], category[1])} ×`); chip.type = "button";
      chip.onclick = () => form.querySelector<HTMLInputElement>('[name=category][value=all]')!.click();
      selected.append(chip);
    }
    const customTypes = (form.dataset.customTypes ?? "").split(",").filter(Boolean);
    for (const type of customTypes) {
      const label = isEn() ? (ENTITY_TYPE_LABELS_EN[type] ?? type) : (ENTITY_TYPE_LABELS_ZH[type] ?? type);
      const chip = node("button", "filter-chip", `${label} ×`); chip.type = "button";
      chip.onclick = () => {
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
      };
      selected.append(chip);
    }
    const scope = form.querySelector<HTMLSelectElement>('[name=content_scope]');
    if (scope && scope.value !== 'all') {
      const chip = node('button', 'filter-chip', `${scope.selectedOptions[0]?.textContent} ×`); chip.type = 'button';
      chip.onclick = () => { scope.value = 'all'; scope.dispatchEvent(new Event('change', { bubbles: true })); };
      selected.append(chip);
    }
    if (modDiffSelect && !modDiffSelect.disabled && modDiffSelect.value !== "all") {
      const chip = node("button", "filter-chip", `${modDiffSelect.selectedOptions[0]?.textContent ?? modDiffSelect.value} ×`); chip.type = "button";
      chip.onclick = () => {
        writeSuspendedModDiff(datasetId, null);
        modDiffSelect!.value = "all";
        modDiffSelect!.dispatchEvent(new Event("change", { bubbles: true }));
      };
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
    refreshMode();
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
    if (target.name === "mode") refreshMode();
    if (target.name === "mod_diff") {
      writeSuspendedModDiff(datasetId, null);
      notice.hidden = true;
    }
    if (target.name === "category") {
      delete form.dataset.customTypes;
      form.dataset.category = target.value;
      if (modDiffSelect) {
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
    if (target instanceof HTMLInputElement && target.name.startsWith("numeric_")) changed(true);
  });
  form.addEventListener("refreshselected", refreshSelected);
  form.addEventListener("facetdata", event => {
    data = (event as CustomEvent<CatalogResponse>).detail;
    delete form.dataset.modDiffAutoAdjusted;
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
  form.addEventListener("clearfilters", () => {
    mode.value = "text";
    delete form.dataset.customTypes;
    delete form.dataset.modDiffAutoAdjusted;
    writeSuspendedModDiff(datasetId, null);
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

import { ApiClientError, type ApiClient } from "../api/client";
import type { SearchEvidence, SearchResponse, SearchResult } from "../api/types";
import { createStatePanel } from "../components/state-panel";
import { entryThumbnail } from "../components/entry-image";
import { entryHash } from "../router";
import { SearchCache, type SearchPosition } from "./cache";
import { catalogFiltersFromForm, renderCatalogFilters, renderCatalogResults, syncCatalogFilterVisibility, toCatalogRequest, equipmentHintLabel, type CatalogResponse } from "./catalog";
import {
  ENTITY_TYPES,
  parseSearchState,
  searchHash,
  type SearchState,
  toSearchRequest,
  validateSearchState,
} from "./state";

interface SearchPageOptions {
  api: Pick<ApiClient, "search"> & Partial<Pick<ApiClient, "diagnostics" | "catalog" | "datasetId">>;
  query: URLSearchParams;
  navigate: (hash: string) => void;
  currentUrl: () => string;
  copyText?: (value: string) => Promise<void>;
  cache?: SearchCache;
  readPosition?: () => SearchPosition | null;
  writePosition?: (position: SearchPosition) => void;
}

const PLAYER_CATEGORIES = [
  ["武器", ["weapon"]],
  ["盾牌", ["shield"]],
  ["防具", ["armor"]],
  ["护符", ["talisman"]],
  ["战灰", ["ash_of_war"]],
  ["法术", ["sorcery", "incantation"]],
  ["人物", ["character"]],
  ["生物 / 首领", ["creature", "boss"]],
  ["地点", ["location"]],
  ["材料 / 物品", ["material", "consumable", "item", "spirit_ash"]],
] as const;
const STAT_FIELDS = [
  ["", "选择数值"], ["weight", "重量"], ["fp_cost", "专注值消耗"], ["stamina_cost", "精力消耗"],
  ["damage_types.physical", "物理攻击力"], ["damage_types.magic", "魔力攻击力"],
  ["damage_types.fire", "火属性攻击力"], ["damage_types.lightning", "雷属性攻击力"], ["damage_types.holy", "圣属性攻击力"],
  ["status_buildup.bleed", "出血累积"], ["status_buildup.frost", "冻伤累积"], ["status_buildup.poison", "中毒累积"],
] as const;

function entityTypeLabel(value: string): string {
  return ENTITY_TYPES.find(([entityType]) => entityType === value)?.[1] ?? value;
}

function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  className?: string,
  text?: string,
): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function inputField(
  labelText: string,
  name: string,
  value = "",
  options: { type?: string; placeholder?: string; step?: string } = {},
): HTMLLabelElement {
  const label = element("label", "field");
  const caption = element("span", "field__label", labelText);
  const input = element("input");
  input.name = name;
  input.type = options.type ?? "text";
  input.value = value;
  if (options.placeholder) input.placeholder = options.placeholder;
  if (options.step) input.step = options.step;
  label.append(caption, input);
  return label;
}

function selectField(
  labelText: string,
  name: string,
  value: string,
  choices: readonly (readonly [string, string])[],
): HTMLLabelElement {
  const label = element("label", "field");
  const caption = element("span", "field__label", labelText);
  const select = element("select");
  select.name = name;
  for (const [optionValue, optionLabel] of choices) {
    const option = element("option", undefined, optionLabel);
    option.value = optionValue;
    option.selected = optionValue === value;
    select.append(option);
  }
  label.append(caption, select);
  return label;
}

function createSearchForm(state: SearchState): HTMLFormElement {
  const form = element("form", "search-form");
  form.noValidate = true;

  const primary = element("div", "search-primary");
  const queryLabel = element("label", "search-query");
  queryLabel.append(element("span", "field__label", "检索词"));
  const queryInput = element("input");
  queryInput.type = "search";
  queryInput.name = "query";
  queryInput.autocomplete = "off";
  queryInput.placeholder = "名称或描述";
  queryInput.setAttribute("aria-describedby", "search-query-hint");
  queryInput.value = state.query;
  queryLabel.append(queryInput);
  const submit = element("button", "button button--primary", "查找词条");
  submit.type = "submit";
  primary.append(queryLabel, submit);
  const queryHint = element("p", "muted search-query-hint", "留空可浏览当前范围的词条");
  queryHint.id = "search-query-hint";
  primary.append(queryHint);

  const quickFilters = element("div", "quick-filters");
  quickFilters.append(
    selectField("内容范围", "content_scope", state.contentScope, [
      ["all", "本体 + DLC"],
      ["base", "仅本体"],
      ["dlc", "仅 DLC"],
    ]),
  );

  const categories = element("fieldset", "filter-fieldset category-fieldset");
  categories.append(element("legend", undefined, "常用分类"));
  const categoryGrid = element("div", "category-grid");
  for (const [labelText, types] of PLAYER_CATEGORIES) {
    const label = element("label", "category-chip");
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.dataset.entityTypes = types.join(",");
    checkbox.checked = types.some((value) => state.entityTypes.includes(value));
    label.append(checkbox, element("span", undefined, labelText));
    categoryGrid.append(label);
  }
  categories.append(categoryGrid);
  quickFilters.append(categories);
  const catalogFilters = element("div", "catalog-facets");
  renderCatalogFilters(catalogFilters, { total: 0, offset: 0, limit: 30, items: [], facets: {} }, state);
  quickFilters.append(catalogFilters);

  const advanced = element("details", "advanced-filters");
  const summary = element("summary", undefined, "更多筛选");
  const hasExtraTypes = state.entityTypes.some(type => !PLAYER_CATEGORIES.some(([, types]) => (types as readonly string[]).includes(type)));
  const hasAdvanced = hasExtraTypes || Object.values(state.filters).some(value => value !== undefined) || state.requireAllTerms;
  advanced.open = hasAdvanced;

  const typeFieldset = element("fieldset", "filter-fieldset");
  typeFieldset.append(element("legend", undefined, "精确实体类型（可选）"));
  const typeGrid = element("div", "type-grid");
  for (const [value, labelText] of ENTITY_TYPES) {
    const label = element("label", "check-field");
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.name = "entity_type";
    checkbox.value = value;
    checkbox.checked = state.entityTypes.includes(value);
    label.append(checkbox, element("span", undefined, labelText));
    typeGrid.append(label);
  }
  typeFieldset.append(typeGrid);

  const acquisitionGroup = element("section", "filter-task-group");
  acquisitionGroup.append(element("h3", undefined, "在哪里 / 如何获得"));
  const acquisitionFields = element("div", "structured-grid");
  acquisitionFields.append(
    inputField("区域", "region", state.filters.region),
    inputField("地点", "location", state.filters.location),
    inputField("获取类型", "acquisition_type", state.filters.acquisition_type),
  );
  acquisitionGroup.append(acquisitionFields);

  const statGroup = element("details", "filter-task-group filter-task-group--nested");
  statGroup.open = state.filters.stat_field !== undefined || state.filters.stat_min !== undefined || state.filters.stat_max !== undefined;
  statGroup.append(element("summary", undefined, "按数值筛选"));
  const statFields = element("div", "structured-grid");
  statFields.append(
    selectField("数值项目", "stat_field", state.filters.stat_field ?? "", [
      ...STAT_FIELDS,
      ...(state.filters.stat_field && !STAT_FIELDS.some(([value]) => value === state.filters.stat_field)
        ? [[state.filters.stat_field, "已保存的其他数值条件"] as const] : []),
    ]),
    inputField("数值下限", "stat_min", state.filters.stat_min?.toString(), { type: "number", step: "any" }),
    inputField("数值上限", "stat_max", state.filters.stat_max?.toString(), { type: "number", step: "any" }),
  );
  statGroup.append(statFields);

  const expertGroup = element("details", "filter-task-group filter-task-group--nested");
  expertGroup.open = hasExtraTypes || Boolean(state.filters.theme || state.filters.subtype || state.filters.relation) || state.requireAllTerms;
  expertGroup.append(element("summary", undefined, "高级匹配"));
  const expertFields = element("div", "structured-grid");
  expertFields.append(
    inputField("主题", "theme", state.filters.theme, { placeholder: "如：月、腐败" }),
    inputField("细分类别", "subtype", state.filters.subtype),
    inputField("关联条件", "relation", state.filters.relation),
  );

  const allTerms = element("label", "check-field check-field--standalone");
  const allTermsInput = element("input");
  allTermsInput.type = "checkbox";
  allTermsInput.name = "require_all_terms";
  allTermsInput.checked = state.requireAllTerms;
  allTerms.append(allTermsInput, element("span", undefined, "要求全部检索词命中"));

  expertGroup.append(typeFieldset, expertFields, allTerms);
  advanced.append(summary, acquisitionGroup, statGroup, expertGroup);

  const selected = element("div", "selected-filters");
  selected.setAttribute("aria-label", "已选筛选条件");
  const refreshSelected = (): void => {
    selected.replaceChildren(element("span", "field__label", "已选条件"));
    const controls: Array<{ label: string; input: HTMLInputElement | HTMLSelectElement }> = [...form.querySelectorAll<HTMLInputElement>("input[name=entity_type]:checked")]
      .map((input) => ({ label: ENTITY_TYPES.find(([value]) => value === input.value)?.[1] ?? input.value, input }));
    const named = [...form.querySelectorAll<HTMLInputElement>("input[name]:not([name=query]):not([name=entity_type])")]
      .filter((input) => input.type !== "checkbox" && input.value.trim())
      .map((input) => ({ label: `${input.closest("label")?.querySelector(".field__label")?.textContent ?? input.name}：${input.value}`, input }));
    for (const input of form.querySelectorAll<HTMLInputElement>(".catalog-facets input:checked")) {
      controls.push({ label: input.dataset.label ?? input.closest("label")?.textContent ?? input.value, input });
    }
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]");
    if (scope && scope.value !== "all") controls.push({ label: scope.selectedOptions[0]?.textContent ?? scope.value, input: scope });
    const stat = form.querySelector<HTMLSelectElement>("[name=stat_field]");
    if (stat?.value) controls.push({ label: `数值项目：${stat.selectedOptions[0]?.textContent ?? "其他数值条件"}`, input: stat });
    const requireAll = form.querySelector<HTMLInputElement>("[name=require_all_terms]");
    if (requireAll?.checked) controls.push({ label: "全部检索词命中", input: requireAll });
    for (const item of [...controls, ...named]) {
      const chip = element("button", "filter-chip", `${item.label} ×`);
      chip.type = "button";
      chip.addEventListener("click", () => {
        if (item.input instanceof HTMLInputElement && item.input.type === "checkbox") item.input.checked = false;
        else item.input.value = item.input.name === "content_scope" ? "all" : "";
        refreshCategories(item.input.name === "entity_type");
        refreshSelected();
      });
      selected.append(chip);
    }
    selected.hidden = selected.childElementCount === 1;
  };
  const exactTypeInputs = [...typeGrid.querySelectorAll<HTMLInputElement>("input[name=entity_type]")];
  const categoryInputs = [...categoryGrid.querySelectorAll<HTMLInputElement>("input[data-entity-types]")];
  const refreshCategories = (clearInapplicable = false): void => {
    for (const input of categoryInputs) {
      const types = input.dataset.entityTypes?.split(",") ?? [];
      input.checked = types.some((type) => exactTypeInputs.some((exact) => exact.value === type && exact.checked));
    }
    syncCatalogFilterVisibility(catalogFilters, exactTypeInputs.filter(input => input.checked).map(input => input.value), clearInapplicable);
  };
  for (const input of categoryInputs) {
    input.addEventListener("change", () => {
      const types = input.dataset.entityTypes?.split(",") ?? [];
      for (const exact of exactTypeInputs) if (types.includes(exact.value)) exact.checked = input.checked;
      refreshCategories(true);
      refreshSelected();
    });
  }
  for (const input of exactTypeInputs) input.addEventListener("change", () => {
    refreshCategories(true);
    refreshSelected();
  });
  form.addEventListener("input", (event) => {
    if (event.target instanceof HTMLInputElement && event.target.name !== "query") refreshSelected();
  });
  form.addEventListener("change", refreshSelected);
  const validation = element("p", "form-error");
  validation.id = "search-form-error";
  validation.setAttribute("role", "alert");
  validation.hidden = true;
  form.setAttribute("aria-describedby", validation.id);

  const actions = element("div", "search-actions");
  const reset = element("button", "button button--quiet", "清除筛选");
  reset.type = "reset";
  const copy = element("button", "button button--quiet", "复制当前链接");
  copy.type = "button";
  copy.dataset.action = "copy-url";
  const copyStatus = element("span", "copy-status");
  copyStatus.setAttribute("role", "status");
  copyStatus.setAttribute("aria-live", "polite");
  actions.append(reset, copy, copyStatus);

  const filters = element("aside", "search-filters");
  filters.setAttribute("aria-label", "缩小搜索范围");
  filters.append(element("h2", undefined, "缩小范围"), quickFilters, selected, advanced, validation, actions);
  form.append(primary, filters);
  refreshSelected();
  return form;
}

function optionalText(data: FormData, key: string): string | undefined {
  const value = String(data.get(key) ?? "").trim();
  return value || undefined;
}

function optionalNumber(data: FormData, key: string): number | undefined {
  const value = optionalText(data, key);
  if (value === undefined) return undefined;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function stateFromForm(form: HTMLFormElement): SearchState {
  const data = new FormData(form);
  return {
    query: String(data.get("query") ?? "").trim(),
    entityTypes: data.getAll("entity_type").map(String),
    contentScope: String(data.get("content_scope") ?? "all") as SearchState["contentScope"],
    statContext: "any",
    requireAllTerms: data.get("require_all_terms") === "on",
    filters: {
      theme: optionalText(data, "theme"),
      subtype: optionalText(data, "subtype"),
      relation: optionalText(data, "relation"),
      region: optionalText(data, "region"),
      location: optionalText(data, "location"),
      acquisition_type: optionalText(data, "acquisition_type"),
      stat_field: optionalText(data, "stat_field"),
      stat_min: optionalNumber(data, "stat_min"),
      stat_max: optionalNumber(data, "stat_max"),
    },
    ...(catalogFiltersFromForm(form) ? { catalogFilters: catalogFiltersFromForm(form) } : {}),
  };
}

function sourceLabel(evidence: SearchEvidence): string {
  const source = evidence.source_refs.find((item) => typeof item.table === "string")
    ?? evidence.source_refs[0];
  if (source) {
    const table = typeof source.table === "string" ? source.table : "";
    const file = typeof source.file === "string" ? source.file : "";
    const language = /zhocn/i.test(file) ? "简体中文" : /engus|english/i.test(file) ? "英文" : "";
    let kind = "";
    if (/TalkMsg/i.test(table)) kind = `游戏内${language}对话 · 角色台词`;
    else if (/WeaponName/i.test(table)) kind = `游戏内${language}文本 · 武器名称与说明`;
    else if (/GoodsName/i.test(table)) kind = `游戏内${language}文本 · 道具名称与说明`;
    else if (/AccessoryName/i.test(table)) kind = `游戏内${language}文本 · 护符名称与说明`;
    else if (/ProtectorName/i.test(table)) kind = `游戏内${language}文本 · 防具名称与说明`;
    else if (/MagicName/i.test(table)) kind = `游戏内${language}文本 · 法术名称与说明`;
    const recordIds = Array.isArray(source.record_ids)
      ? source.record_ids.filter((value) => typeof value === "string" || typeof value === "number")
      : [];
    if (kind && recordIds.length === 1) return kind;
    if (kind && recordIds.length > 1) {
      return `${kind} · ${recordIds.length} ${/TalkMsg/i.test(table) ? "条连续记录" : "条记录"}`;
    }
    if (kind) return kind;
  }
  const releasable = evidence.publicly_releasable
    ?? evidence.source_refs.find((source) => typeof source.publicly_releasable === "boolean")?.publicly_releasable;
  if (releasable === true) return "公开来源";
  if (releasable === false) return "游戏资料";
  return evidence.source_refs.length ? "游戏资料" : "来源尚未确认";
}

function evidenceSummary(evidence: SearchEvidence): string {
  const text = evidence.text?.trim();
  if (text) return text.length > 260 ? `${text.slice(0, 257)}…` : text;
  if (evidence.structured_fact) {
    const labels: Record<string, string> = { weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗", region: "区域", location: "地点" };
    const entries = Object.entries(evidence.structured_fact)
      .filter(([key, value]) => key in labels && (typeof value === "string" || typeof value === "number"))
      .slice(0, 3)
      .map(([key, value]) => `${labels[key]}：${String(value)}`);
    if (entries.length) return entries.join(" · ");
  }
  return "查看词条了解详细数值与获取方式。";
}

function renderEvidence(evidence: SearchEvidence): HTMLElement {
  const item = element("li", "evidence-snippet");
  const meta = element("div", "evidence-meta");
  meta.append(
    element("span", "evidence-kind", ({ chunk: "原文", stat: "数值", acquisition: "获取方式", fact: "资料", relation: "关联资料" } as Record<string, string>)[evidence.evidence_type] ?? "资料"),
    element("span", "source-label", sourceLabel(evidence)),
  );
  item.append(meta, element("p", undefined, evidenceSummary(evidence)));
  return item;
}

function renderResultCard(result: SearchResult, weak = false): HTMLElement {
  const card = element("article", weak ? "result-card result-card--weak" : "result-card");
  const heading = element("div", "result-card__heading");
  const title = element("h3");
  const link = element("a", "result-link", result.display_name || "未命名词条");
  link.id = `search-result-${result.entity_id}`;
  link.href = entryHash(result.entity_id);
  title.append(link);
  const thumbnail = entryThumbnail(result.image, result.display_name);
  const type = element("span", "entity-type", entityTypeLabel(result.entity_type || "unknown"));
  const hint = equipmentHintLabel(result.equipment_hint);
  if (hint) type.textContent += ` · ${hint}`;
  if (thumbnail) {
    heading.classList.add("result-card__heading--illustrated");
    const text = element("div", "result-card__title");
    text.append(title, type);
    heading.append(thumbnail, text);
  } else heading.append(title, type);
  card.append(heading);
  const details = element("details", "result-evidence");
  details.append(element("summary", undefined, "依据与匹配详情"));

  if (result.reasons.length) {
    const reasons = element("ul", "reason-list");
    for (const reason of result.reasons.slice(0, 3)) reasons.append(element("li", undefined, reason));
    details.append(reasons);
  }

  const evidence = result.evidence.slice(0, 2);
  if (evidence.length) {
    const list = element("ul", "evidence-list");
    list.setAttribute("aria-label", "证据摘要");
    for (const item of evidence) list.append(renderEvidence(item));
    details.append(list);
  } else {
    details.append(element("p", "muted result-card__notice", "暂无可展示的依据。"));
  }
  card.append(details);
  return card;
}

function statusNotice(kind: "ambiguous" | "degraded", title: string, message: string): HTMLElement {
  const notice = element("section", `search-notice search-notice--${kind}`);
  notice.setAttribute("role", "status");
  notice.append(element("strong", undefined, title), element("p", undefined, message));
  return notice;
}

function renderResponse(
  target: HTMLElement,
  response: SearchResponse,
  state: SearchState,
  nextPage: (cursor: string) => void,
): void {
  target.replaceChildren();
  target.setAttribute("aria-busy", "false");
  const corrections = response.weak_results.length > 0 && response.weak_results.every((result) => result.hit_channels?.includes("fuzzy"));

  const meta = element("div", "result-meta");
  const summary = element("div");
  summary.append(
    element("p", "eyebrow", "相关词条"),
    element("h2", undefined, `${response.total} 条结果`),
    element("p", "muted", state.cursor ? "后续结果 · 名称匹配优先" : "名称匹配优先"),
  );
  const stateTag = element("span", "result-status", response.status === "ok" ? "检索完成" : response.status === "ambiguous" ? "存在歧义" : "未找到");
  meta.append(summary, stateTag);
  target.append(meta);

  if (response.status === "ambiguous") {
    target.append(statusNotice("ambiguous", "查询存在多个合理解释", "请选择要查找的词条，或增加类型和地点筛选。"));
  }
  if (response.degraded_reason) {
    target.append(statusNotice("degraded", "服务已降级但仍返回结果", "部分检索方式暂不可用，当前显示可用资料。"));
  }

  if (response.groups.length === 0) {
    target.append(createStatePanel({
      kind: "empty",
      title: response.status === "no_results" ? (corrections ? "没有找到完全匹配的名称" : "未找到匹配词条") : "没有可展示的主要结果",
      message: "尝试减少结构化筛选、切换本体/DLC 范围，或使用实体的中英文名称。",
    }));
  } else {
    const groups = element("div", "result-groups");
    const byId = new Map(response.groups.flatMap((group) => group.results).map((result) => [result.entity_id, result]));
    const ordered = response.ordered_result_ids;
    if (ordered && ordered.length === byId.size && new Set(ordered).size === ordered.length && ordered.every((id) => byId.has(id))) {
      const grid = element("div", "result-grid result-grid--ordered");
      for (const id of ordered) grid.append(renderResultCard(byId.get(id)!));
      groups.append(grid);
    } else for (const group of response.groups) {
      const section = element("section", "result-group");
      const heading = element("div", "result-group__heading");
      heading.append(element("h2", undefined, entityTypeLabel(group.name)), element("span", "count-badge", String(group.total)));
      const grid = element("div", "result-grid");
      for (const result of group.results) grid.append(renderResultCard(result));
      section.append(heading, grid);
      groups.append(section);
    }
    target.append(groups);
  }

  if (response.weak_results.length || response.weak_total > 0) {
    const weak = element("section", "weak-results");
    const heading = element("div", "result-group__heading");
    heading.append(element("h2", undefined, corrections ? "你是否想找" : "可能相关"), element("span", "count-badge", String(response.weak_total)));
    weak.append(heading, element("p", "muted", corrections ? "名称可能输入有误，以下是接近的现有名称，请确认后查看。" : "这些候选依据较弱，可能并非你要找的词条，请结合原文确认。"));
    const grid = element("div", "result-grid");
    for (const result of response.weak_results) grid.append(renderResultCard(result, true));
    weak.append(grid);
    target.append(weak);
  }

  if (response.next_cursor) {
    const pagination = element("nav", "pagination");
    pagination.setAttribute("aria-label", "搜索结果分页");
    const hint = element("p", "muted", state.cursor ? "当前为后续结果页；可使用浏览器返回上一页。" : "还有更多由服务排序的结果。" );
    const next = element("button", "button button--secondary", "加载下一页");
    next.type = "button";
    next.addEventListener("click", () => nextPage(response.next_cursor as string));
    pagination.append(hint, next);
    target.append(pagination);
  }
}

function errorState(error: unknown): { title: string; message: string } {
  if (error instanceof ApiClientError) {
    if (error.kind === "timeout") return { title: "检索超时", message: "请稍后重试，当前检索条件已保留。" };
    if (error.kind === "network") return { title: "无法连接资料库", message: "请检查网络后重试，当前检索条件已保留。" };
    if (error.code === "cursor_mismatch" || error.code === "invalid_cursor") {
      return { title: "下一页暂不可用", message: "资料或筛选条件可能已变化，请返回第一页重新检索。" };
    }
    return { title: "检索请求失败", message: error.message };
  }
  return { title: "检索请求失败", message: "发生未知错误；当前 URL 状态已保留。" };
}

export function mountSearchPage(container: HTMLElement, options: SearchPageOptions): () => void {
  let state = parseSearchState(options.query);
  if (options.api.datasetId && options.api.datasetId !== "eldenring") state = { ...state, contentScope: "all" };
  let requestController: AbortController | null = null;
  let requestSequence = 0;
  let disposed = false;

  const workspace = element("div", "search-workspace");
  const form = createSearchForm(state);
  if (options.api.datasetId && options.api.datasetId !== "eldenring") {
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]");
    if (scope) {
      scope.value = "all";
      scope.closest("label")?.remove();
    }
  }
  let facetData: CatalogResponse | undefined;
  let facetsPending = false;
  const facetController = new AbortController();
  const updateFacets = (data: CatalogResponse): void => {
    facetData = data;
    const draft = stateFromForm(form);
    renderCatalogFilters(form.querySelector<HTMLElement>(".catalog-facets")!, data, draft);
    form.dispatchEvent(new Event("change"));
  };
  const results = element("section", "search-results");
  results.setAttribute("aria-label", "检索结果");
  results.setAttribute("aria-live", "polite");
  workspace.append(form, results);
  container.replaceChildren(workspace);

  const validation = form.querySelector<HTMLElement>("#search-form-error");
  const copyButton = form.querySelector<HTMLButtonElement>("[data-action=copy-url]");
  const copyStatus = form.querySelector<HTMLElement>(".copy-status");
  const restored = options.readPosition?.();
  const savePosition = (): void => {
    const active = document.activeElement;
    options.writePosition?.({
      hash: searchHash(state), scrollY: window.scrollY,
      focus: active instanceof HTMLElement && workspace.contains(active) ? active.id || null : null,
    });
  };
  // Stable focus identifiers cover filters, pagination and action buttons too.
  const assignFocusIds = (): void => {
    const assigned = new Set([...workspace.querySelectorAll<HTMLElement>("[id]")].map(node => node.id));
    workspace.querySelectorAll<HTMLElement>("a,button,input,select,summary").forEach((node, index) => {
      if (node.id) return;
      const base = node instanceof HTMLInputElement && node.name
        ? `search-input-${node.name}-${encodeURIComponent(node.type === "checkbox" ? node.value : "")}`
        : `search-control-${index}`;
      let id = base;
      for (let suffix = 1; assigned.has(id); suffix++) id = `${base}-${suffix}`;
      node.id = id;
      assigned.add(id);
    });
  };
  assignFocusIds();
  const loadFacets = (): void => {
    if (facetData || facetsPending || !options.api.catalog) return;
    facetsPending = true;
    void options.api.catalog<CatalogResponse>(toCatalogRequest({ ...state, offset: 0 }), facetController.signal)
      .then((data) => { if (!disposed) { updateFacets(data); assignFocusIds(); } })
      .catch(() => {
        if (disposed) return;
        form.querySelector(".catalog-facets")?.append(element("p", "muted", "详细筛选暂时无法加载，已选条件仍保留。"));
      }).finally(() => { facetsPending = false; });
  };
  window.addEventListener("scroll", savePosition, { passive: true });
  workspace.addEventListener("focusin", savePosition);
  workspace.addEventListener("click", savePosition, { capture: true });

  const navigate = (nextState: SearchState): void => {
    savePosition();
    state = nextState;
    options.navigate(searchHash(nextState));
  };

  const run = async (nextState: SearchState, refresh = false, restore = false): Promise<void> => {
    const invalid = validateSearchState(nextState);
    if (invalid) {
      if (validation) {
        validation.textContent = invalid;
        validation.hidden = false;
      }
      form.querySelector<HTMLInputElement>("[name=query]")?.focus();
      return;
    }
    if (validation) validation.hidden = true;
    requestController?.abort();
    const controller = new AbortController();
    requestController = controller;
    const sequence = ++requestSequence;
    results.setAttribute("aria-busy", "true");
    results.replaceChildren(createStatePanel({ kind: "loading", title: "正在检索", message: "正在查询实体、结构化事实与可用证据。" }));
    try {
      if (!nextState.query) {
        if (!options.api.catalog) {
          results.replaceChildren(createStatePanel({ kind: "empty", title: "浏览所选范围", message: "输入关键词搜索，或按分类浏览词条。" }));
          results.setAttribute("aria-busy", "false");
          return;
        }
        const response = await options.api.catalog<CatalogResponse>(toCatalogRequest(nextState), controller.signal);
        if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
        updateFacets(response);
        renderCatalogResults(results, response, (offset) => {
          const pageState = { ...nextState, offset };
          navigate(pageState);
          void run(pageState);
        });
        results.setAttribute("aria-busy", "false");
        assignFocusIds();
        if (restore && restored?.hash === searchHash(nextState)) {
          if (restored.focus) document.getElementById(restored.focus)?.focus({ preventScroll: true });
          window.scrollTo({ top: restored.scrollY, behavior: "instant" });
        }
        return;
      }
      loadFacets();
      const response = options.cache && options.api.diagnostics
        ? await options.cache.search(options.api as Pick<ApiClient, "search" | "diagnostics">, toSearchRequest(nextState), controller.signal, refresh)
        : await options.api.search<SearchResponse>(toSearchRequest(nextState), controller.signal);
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      renderResponse(results, response, nextState, (cursor) => {
        const pageState = { ...nextState, cursor };
        navigate(pageState);
        void run(pageState);
      });
      const refreshButton = element("button", "button button--quiet", "重新搜索");
      refreshButton.type = "button";
      refreshButton.addEventListener("click", () => void run(nextState, true));
      results.append(refreshButton);
      assignFocusIds();
      if (restore && restored?.hash === searchHash(nextState)) {
        if (restored.focus) document.getElementById(restored.focus)?.focus({ preventScroll: true });
        window.scrollTo({ top: restored.scrollY, behavior: "instant" });
      }
    } catch (error) {
      if (disposed || controller.signal.aborted || sequence !== requestSequence) return;
      results.setAttribute("aria-busy", "false");
      const details = errorState(error);
      const panel = createStatePanel({ kind: "error", title: details.title, message: details.message });
      const retry = element("button", "button button--secondary", "重试");
      retry.type = "button";
      retry.addEventListener("click", () => void run(nextState, true));
      panel.querySelector("div")?.append(retry);
      results.replaceChildren(panel);
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const nextState = stateFromForm(form);
    const invalid = validateSearchState(nextState);
    if (invalid) {
      if (validation) {
        validation.textContent = invalid;
        validation.hidden = false;
      }
      return;
    }
    navigate(nextState);
    void run(nextState, true);
  });

  form.addEventListener("reset", (event) => {
    event.preventDefault();
    requestController?.abort();
    const emptyState = parseSearchState(new URLSearchParams());
    navigate(emptyState);
    for (const input of form.querySelectorAll<HTMLInputElement>("input")) {
      if (input.type === "checkbox") input.checked = false;
      else input.value = "";
    }
    const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]");
    if (scope) scope.value = "all";
    const advanced = form.querySelector<HTMLDetailsElement>("details");
    if (advanced) advanced.open = false;
    if (validation) validation.hidden = true;
    if (facetData) renderCatalogFilters(form.querySelector<HTMLElement>(".catalog-facets")!, facetData, emptyState);
    form.dispatchEvent(new Event("change"));
    void run(emptyState);
  });

  copyButton?.addEventListener("click", async () => {
    if (!copyStatus) return;
    try {
      if (options.copyText) await options.copyText(options.currentUrl());
      else await navigator.clipboard.writeText(options.currentUrl());
      copyStatus.textContent = "链接已复制";
    } catch {
      copyStatus.textContent = "复制失败，请从地址栏复制";
    }
  });

  void run(state, false, true);

  return () => {
    disposed = true;
    requestController?.abort();
    facetController.abort();
    window.removeEventListener("scroll", savePosition);
  };
}

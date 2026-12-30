import { componentElement, element } from "./dom";
import { onSearchInput } from "./search/interaction";
import type { DatasetChoice } from "./api/types";
import { entrySigil } from "./components/sigil";
import { createDatasetPresets } from "./dataset-presets";
import { t } from "./i18n";
import {
  datasetFilter, datasetFullName, datasetIds, datasetReferenceLabel, datasetScopeLabel, datasetSearchTerms, datasetShortName, datasetVersion,
  isGuideDataset, isNameOnlyCatalog, rememberDatasets,
} from "./dataset-selection";
import "./dataset-selection.css";

export {
  datasetScopeLabel, datasetShortName, datasetVersion, isGuideDataset, isNameOnlyCatalog, rememberDatasets, selectedDatasets,
} from "./dataset-selection";

export function guideScope(choice?: DatasetChoice): string {
  if (!choice) return t("可按名称查找或按分类浏览。", "Search by name or browse by category.");
  if (isNameOnlyCatalog(choice)) return t(
    "仅支持中英文名称搜索和分类浏览。",
    "This catalog only supports searches by Chinese or English name and browsing by category.",
  );
  if (choice.mod_collection) return t(
    "装备、物品和玩法以词条所列版本为准，装备数值和战灰兼容信息尚不完整。",
    "Curated equipment, items and mechanics. Check each entry for its version. Full stats and Ash of War compatibility tables are unavailable.",
  );
  return t(
    "可查名称、别名和有出处的玩法说明。战技只列已确认的关联，装备数值和战灰兼容信息不全。",
    "Search names, aliases and sourced guides. Skill links are verified individually. Full item stats and Ash of War compatibility tables are unavailable.",
  );
}

export function guideQuery(query: URLSearchParams, choice?: DatasetChoice): URLSearchParams {
  const namesOnly = isNameOnlyCatalog(choice);
  const unsupported = namesOnly
    ? [...query.keys()].filter(key => !["q", "type", "types", "category", "mode", "all", "sort", "cursor", "offset"].includes(key))
    : ["scope", "mod_diff", "context", "stat_field", "stat_min", "stat_max"];
  const modes = query.getAll("mode");
  const visual = !namesOnly && choice?.mod_collection?.illustrated && choice.capabilities?.visual_search;
  if (modes.length > 1 || modes.some(mode => mode !== "name" && !(mode === "visual" && visual))) {
    unsupported.push("mode");
  }
  if (!choice?.mod_collection?.with_stats) unsupported.push("numeric");
  if (!unsupported.some(key => query.has(key))) return query;
  const params = new URLSearchParams(query);
  for (const key of [...unsupported, "cursor", "offset"]) params.delete(key);
  return params;
}

export function renderDatasetSelector(
  host: HTMLElement, choices: DatasetChoice[], current: string, change: (dataset: string) => void,
): void {
  host.replaceChildren();
  const active = choices.find(choice => choice.id === current);
  const name = active ? datasetFullName(active) : datasetReferenceLabel(current);
  if (!choices.length || (choices.length === 1 && active?.available)) {
    const label = element("span", "dataset-label");
    label.title = label.textContent = name;
    host.append(label);
    return;
  }

  const label = element("label", "dataset-selector");
  const select = element("select");
  select.setAttribute("aria-label", t("选择资料集", "Select dataset"));
  select.title = name;
  if (!active) {
    const unknown = new Option(name, current, false, true);
    unknown.disabled = true;
    select.append(unknown);
  }
  const ordinary = element("optgroup");
  ordinary.label = t("游戏与 Mod", "Game and mods");
  const guides = element("optgroup");
  guides.label = t("Mod 图鉴与指南", "Mod collections & guides");
  const grouped = choices.some(isGuideDataset);
  for (const choice of choices) {
    const full = datasetFullName(choice);
    const option = new Option(full, choice.id, false, choice.id === current);
    if (isGuideDataset(choice)) {
      option.label = datasetShortName(choice) + (isNameOnlyCatalog(choice) ? " · " + datasetScopeLabel(choice) : "");
      option.title = full;
    }
    option.disabled = !choice.available;
    const parent = !grouped ? select : isGuideDataset(choice) ? guides : ordinary;
    parent.append(option);
  }
  if (ordinary.childElementCount) select.append(ordinary);
  if (guides.childElementCount) select.append(guides);
  select.value = current;
  select.addEventListener("change", () => change(select.value));
  label.append(select);
  host.append(label);
}

const node = componentElement("dataset-picker");

function button(part: string, label: string): HTMLButtonElement {
  const control = node("button", part, label);
  control.type = "button";
  return control;
}

function supportsImageSearch(choice: DatasetChoice): boolean {
  return choice.available === true && !isNameOnlyCatalog(choice) && choice.capabilities?.icon_search === true;
}

function imageSearchStatus(choice: DatasetChoice): string {
  const support = choice.capabilities?.icon_search;
  if (support === true) return t("可搜图", "Image search on");
  if (support === false) return t("未启用搜图", "Image search off");
  const summary = choice.catalog_summary;
  const total = summary ? summary.total : choice.mod_collection?.items;
  const illustrated = summary ? summary.illustrated : choice.mod_collection?.illustrated;
  if (support === undefined && total !== undefined && Number.isSafeInteger(total) && total >= 0 && illustrated === 0) {
    return summary ? t("暂无图", "No icons yet") : t("资料卡暂无图", "No card icons");
  }
  return t("搜图未标注", "Image search unknown");
}

function pickerRow(choice: DatasetChoice, missing: boolean): HTMLLabelElement {
  const row = node("label", "row");
  row.dataset.dataset = choice.id;
  const input = node("input", "check");
  input.type = "checkbox";
  input.name = "datasets";
  input.value = choice.id;
  input.disabled = !choice.available;
  const name = datasetShortName(choice);
  const details = node("span", "details");
  const title = node("strong", "name", name);
  title.title = datasetFullName(choice);
  details.append(title);
  const version = datasetVersion(choice);
  if (!choice.available) {
    details.append(node("small", "version", missing
      ? t("链接中的资料库未加载", "Linked dataset is not loaded")
      : t("暂时无法打开，请稍后重试", "Try this library again later")));
  } else if (version) {
    const edition = node("small", "version", version);
    edition.title = version;
    details.append(edition);
  }
  const coverage = node("span", "coverage");
  coverage.append(node("span", "scope", datasetScopeLabel(choice)));
  if (choice.available && !isNameOnlyCatalog(choice)) {
    const imageStatus = node("span", "image-status", imageSearchStatus(choice));
    imageStatus.classList.toggle("is-enabled", supportsImageSearch(choice));
    coverage.append(imageStatus);
  }
  row.append(input, entrySigil(choice.id), details, coverage);
  return row;
}

let nextPickerId = 0;
// The picker mounts before the search form. Keep only the restricted ID for this picker’s lifetime.
let nameOnlyPicker: { id: string } | undefined;

export function selectedCatalogNamesOnly(id: string): boolean {
  return nameOnlyPicker?.id === id;
}

export function renderDatasetPicker(
  host: HTMLElement, choices: DatasetChoice[], selected: string[], change: (ids: string[]) => boolean | void,
  articleOwner?: string,
): () => void {
  const current = datasetIds(selected);
  if (!current.length) current.push("eldenring");
  const primary = current[0]!;
  if (!choices.length) {
    nameOnlyPicker = undefined;
    renderDatasetSelector(host, choices, primary, () => {});
    return () => host.replaceChildren();
  }
  const byId = new Map(choices.map(choice => [choice.id, choice]));
  const available = choices.filter(choice => choice.available).map(choice => choice.id);
  const searchable = choices.filter(supportsImageSearch).map(choice => choice.id);
  const missing = current.filter(id => !byId.has(id));
  const rows: DatasetChoice[] = [...choices, ...missing.map(id => ({
    id, label: datasetReferenceLabel(id, current.indexOf(id) + 1), available: false,
  }))];
  const names = current.map((id, index) => {
    const choice = byId.get(id);
    return choice ? datasetShortName(choice) : datasetReferenceLabel(id, index + 1);
  });
  const title = t("选择资料库", "Choose datasets");
  const trigger = button("trigger", "");
  const one = current.length === 1;
  const selection = one && isNameOnlyCatalog(byId.get(primary)) ? { id: primary } : undefined;
  nameOnlyPicker = selection;
  const label = one ? names[0]! : t("资料库", "Datasets");
  trigger.append(entrySigil(one ? primary : "mechanic"), node("span", "label", label));
  if (!one) trigger.append(node("span", "badge", String(current.length)));
  trigger.title = names.join(" · ");
  trigger.setAttribute("aria-label", one ? `${title} · ${label}` : t(
    `${title}，已选 ${current.length} 个，${names.join("、")}`,
    `${title}, ${current.length} selected, ${names.join(", ")}`,
  ));
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  const dialog = node("dialog", "dialog");
  dialog.id = `dataset-picker-${++nextPickerId}`;
  trigger.setAttribute("aria-controls", dialog.id);
  dialog.setAttribute("aria-label", title);
  const panel = node("div", "panel");
  const header = node("div", "header");
  const close = button("close", "×");
  close.setAttribute("aria-label", t("关闭资料库选择", "Close dataset picker"));
  const count = node("span", "count");
  count.setAttribute("role", "status");
  const find = button("find", "");
  const icon = entrySigil("search");
  find.setAttribute("aria-keyshortcuts", "/");
  header.append(node("h2", "heading", t("选择资料库", "Datasets")), count, find, close);

  const tools = node("div", "tools");
  const quick = node("div", "single");
  const all = button("all", t("全选", "All"));
  all.setAttribute("aria-label", t("全选", "Select all"));
  const byImage = button("by-image", t("仅可搜图", "Image search"));
  byImage.disabled = !searchable.length;
  byImage.title = searchable.length
    ? t(`仅勾选支持以图搜图的 ${searchable.length} 个资料库`, `Select only datasets with image search (${searchable.length})`)
    : t("没有已确认支持以图搜图的资料库", "No datasets with confirmed image search support");
  byImage.setAttribute("aria-label", byImage.title);
  const clear = button("clear", t("清空", "Clear"));
  const filters = node("div", "filters");
  filters.id = dialog.id + "-filters";
  find.setAttribute("aria-controls", filters.id);
  const query = node("input", "query");
  query.type = "search";
  query.autocomplete = "off";
  query.spellcheck = false;
  query.placeholder = t("库名或缩写", "Name or initials");
  query.setAttribute("aria-label", t("查找资料库，多个名称用逗号分隔", "Find datasets. Separate names with commas."));
  const only = button("only", t("仅已选", "Selected"));
  only.title = t("仅显示已勾选的资料库", "Show selected datasets only");
  const matches = button("matches", "");
  filters.append(query, only, matches);
  const list = node("div", "list");
  list.setAttribute("role", "group");
  list.setAttribute("aria-label", t("可多选", "Select one or more"));
  const entries = rows.map(choice => {
    const row = pickerRow(choice, !byId.has(choice.id));
    list.append(row);
    return { row, input: row.querySelector("input")!, terms: datasetSearchTerms(choice) };
  });
  const inputs = entries.map(entry => entry.input).filter(input => !input.disabled);
  let visible = inputs;
  let selectedOnly = false;
  const empty = node("div", "empty");
  const resetSearch = button("reset-search", t("查看全部", "Show all"));
  empty.append(node("span", "empty-text", t("没有匹配的资料库", "No matching datasets")), resetSearch);
  list.append(empty);
  const footer = node("div", "footer");
  const notice = node("small", "notice");
  notice.setAttribute("role", "status");
  const cancel = button("cancel", t("取消", "Cancel"));
  const apply = button("apply", t("应用", "Apply"));
  footer.append(notice, cancel, apply);

  const draft = new Set<string>();
  const article = articleOwner && byId.get(articleOwner);
  const articleHint = () => {
    if (!article || !draft.size) return "";
    if (!draft.has(article.id)) return t("无可靠对应时留在原文", "Keep this entry if there is no verified match");
    if (draft.size > 1) return t(`保留${datasetShortName(article)}词条，可跨库并读`, "Keep this entry and read side by side");
    return "";
  };
  function focusSelection(): void {
    const [first] = draft;
    (inputs.find(input => input.value === first) ?? inputs[0] ?? close).focus();
  }
  const presets = createDatasetPresets(dialog.id, byId, () => [...draft], (ids, name) => {
    reset(ids);
    notice.textContent = [articleHint() || t(`已勾选「${name}」，点应用切换`, `“${name}” selected. Choose Apply to switch.`), warning]
      .filter(Boolean).join(" · ");
    focusSelection();
  });
  list.prepend(presets.panel);
  const dismiss = (restoreFocus = true): void => {
    presets.collapse();
    if (!filters.hidden) setFiltering(false);
    if (dialog.open && typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus({ preventScroll: true });
  };
  const commit = (ids: string[]): void => {
    if (!ids.length || ids.some(id => !byId.get(id)?.available)) return;
    dismiss();
    if (change(ids) !== false) rememberDatasets(ids);
    else reset(current);
  };
  renderDatasetSelector(quick, choices, primary, id => {
    if (!byId.get(id)?.available) return;
    if (dialog.open) reset([id]);
    else commit([id]);
  });
  const single = quick.querySelector("select");
  if (single) {
    quick.prepend(node("span", "single-label", t("切换单库", "Single")));
    tools.append(quick);
  }
  const batch = node("div", "batch");
  batch.append(all, byImage, clear);
  tools.append(presets.toggle, batch);
  const unavailable = current.length - current.filter(id => byId.get(id)?.available).length;
  const warning = unavailable ? t("应用时会移除不可用的资料库", "Applying removes unavailable datasets") : "";

  function refreshFilter(): void {
    const match = datasetFilter(query.value);
    let shown = 0;
    visible = [];
    for (const { row, input, terms } of entries) {
      row.hidden = (selectedOnly && !input.checked) || !match(terms);
      if (row.hidden) continue;
      shown++;
      if (!input.disabled) visible.push(input);
    }
    empty.hidden = shown > 0;
    const checked = visible.filter(input => input.checked).length;
    const outside = draft.size - checked;
    only.setAttribute("aria-pressed", String(selectedOnly));
    matches.textContent = selectedOnly ? t("取消所示", "Uncheck") : t("加选结果", "Add shown");
    matches.disabled = !visible.length || (!selectedOnly && checked === visible.length);
    const summary = selectedOnly || query.value.trim() ? t(`显示 ${shown} 个`, `${shown} shown`) : "";
    const kept = outside ? t(`另已选 ${outside} 个`, `${outside} more selected`) : "";
    notice.textContent = [summary, kept, warning].filter(Boolean).join(" · ");
  }

  function setFiltering(open: boolean): void {
    // Keep the search field still when a long list shrinks to a single match.
    if (open && filters.hidden) {
      const height = panel.getBoundingClientRect().height;
      if (height) panel.style.height = height + "px";
    } else if (!open) panel.style.removeProperty("height");
    if (open) presets.collapse();
    tools.hidden = open;
    filters.hidden = !open;
    query.value = "";
    selectedOnly = false;
    find.setAttribute("aria-expanded", String(open));
    find.title = open ? t("返回全部资料库", "Back to all datasets") : t("查找资料库 (/)", "Find datasets (/)");
    find.setAttribute("aria-label", find.title);
    find.replaceChildren(open ? t("返回", "Back") : icon);
    list.scrollTop = 0;
    if (open) {
      refreshFilter();
      query.focus();
    } else {
      for (const { row } of entries) row.hidden = false;
      empty.hidden = true;
      visible = inputs;
      if (dialog.open) sync();
    }
  }

  function sync(): void {
    for (const input of inputs) input.checked = draft.has(input.value);
    if (single) single.value = draft.size === 1 ? [...draft][0]! : "";
    count.textContent = t(`已选 ${draft.size} / ${available.length}`, `${draft.size} / ${available.length} selected`);
    apply.disabled = clear.disabled = !draft.size;
    all.disabled = draft.size === available.length;
    byImage.disabled = !searchable.length || (draft.size === searchable.length && searchable.every(id => draft.has(id)));
    presets.sync();
    if (!filters.hidden) return refreshFilter();
    notice.textContent = !draft.size ? t("请至少选择一个可用资料库", "Choose at least one available dataset")
      : warning || articleHint() || (!searchable.length ? t("暂无可搜图库", "Image search unavailable")
        : t("勾选多库可跨库搜索", "Search across datasets"));
  }
  function reset(ids: string[]): void {
    draft.clear();
    for (const id of ids) if (byId.get(id)?.available) draft.add(id);
    sync();
  }
  for (const input of inputs) {
    input.onchange = () => {
      const index = visible.indexOf(input);
      if (input.checked) draft.add(input.value);
      else draft.delete(input.value);
      sync();
      if (selectedOnly && !input.checked) (visible[index] ?? visible.at(-1) ?? only).focus();
    };
  }
  setFiltering(false);
  find.onclick = () => setFiltering(Boolean(filters.hidden));
  onSearchInput(query, () => {
    if (filters.hidden) return;
    refreshFilter();
    list.scrollTop = 0;
  });
  resetSearch.onclick = () => setFiltering(true);
  only.onclick = () => {
    selectedOnly = !selectedOnly;
    refreshFilter();
    list.scrollTop = 0;
  };
  matches.onclick = () => {
    for (const input of visible) {
      if (selectedOnly) draft.delete(input.value);
      else draft.add(input.value);
    }
    sync();
    (visible[0] ?? only).focus();
  };
  trigger.onclick = () => {
    reset(current);
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    trigger.setAttribute("aria-expanded", "true");
    focusSelection();
  };
  close.onclick = cancel.onclick = () => dismiss();
  all.onclick = () => reset(available);
  byImage.onclick = () => {
    reset(searchable);
    if (!unavailable && !articleHint()) notice.textContent = t("已勾选支持搜图的库，点应用切换", "Choose Apply to use these datasets.");
    focusSelection();
  };
  clear.onclick = () => reset([]);
  apply.onclick = () => commit([...draft]);
  dialog.onclick = event => { if (event.target === dialog) dismiss(); };
  const escape = (): void => {
    if (!filters.hidden) {
      setFiltering(false);
      find.focus();
    } else if (!presets.collapse(true)) dismiss();
  };
  dialog.oncancel = event => { event.preventDefault(); escape(); };
  dialog.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      escape();
      return;
    }
    if (event.altKey || event.metaKey || event.ctrlKey) return;
    const target = event.target;
    if (event.key === "/" && !(target instanceof HTMLInputElement && target.type !== "checkbox")) {
      event.preventDefault();
      event.stopPropagation();
      if (presets.focusFilter()) return;
      if (filters.hidden) setFiltering(true);
      else { query.focus(); query.select(); }
      return;
    }
    if (target === query && ["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) {
      event.preventDefault();
      const first = visible[0];
      if (first && event.key === "Enter" && visible.length === 1 && !first.checked) first.click();
      (event.key === "ArrowUp" ? visible.at(-1) : first)?.focus();
      return;
    }
    if (!(target instanceof HTMLInputElement)) return;
    const index = visible.indexOf(target);
    const length = visible.length;
    if (index < 0) return;
    const keys: Record<string, number> = {
      ArrowDown: (index + 1) % length, ArrowUp: (index + length - 1) % length, Home: 0, End: length - 1,
    };
    const next = keys[event.key];
    if (next !== undefined) {
      event.preventDefault();
      visible[next]?.focus();
    } else if (event.key === "Enter") {
      event.preventDefault();
      apply.click();
    }
  };
  panel.append(header, tools, filters, list, footer);
  dialog.append(panel);
  host.replaceChildren(trigger, dialog);
  return () => {
    if (nameOnlyPicker === selection) nameOnlyPicker = undefined;
    dismiss(false);
    dialog.remove();
    trigger.remove();
  };
}

import type { DatasetChoice } from "../api/types";
import { datasetShortName, isGuideDataset } from "../datasets";
import { t } from "../i18n";
import type { CatalogResponse } from "./catalog";
import { canFilterDiff, combineFilters, iconCount, supportsScope, unsupportedFilter, type FilterSource } from "./multi-state";
import { CATALOG_FILTER_KEYS, type SearchState } from "./state";

interface GroupSource extends FilterSource {
  choice: DatasetChoice;
  inventory?: CatalogResponse;
  section?: HTMLElement;
}

function selectedCoverage(state: SearchState, groups: GroupSource[]): string {
  const filters = state.catalogFilters;
  const facets = CATALOG_FILTER_KEYS.some(key => filters?.[key]?.length);
  const stats = state.statContext !== "any" || Boolean(state.filters.stat_field || filters?.numeric_conditions?.length)
    || state.filters.stat_min != null || state.filters.stat_max != null;
  const diff = filters?.mod_diff && filters.mod_diff !== "all";
  if (!(facets || stats || diff || filters?.illustrated || state.entityTypes.length || state.requireAllTerms
      || state.contentScope !== "all" || (state.query && state.visual))) return "";

  const supported: string[] = [], excluded: string[] = [], pending: string[] = [], offline: string[] = [];
  for (const { choice, inventory, catalog, section } of groups) {
    const name = datasetShortName(choice);
    if (!choice.available) { offline.push(name); continue; }
    const status = section?.dataset.status;
    // Filtered result counts cannot establish whether an option exists in the full library.
    const source = inventory ?? (facets || diff ? undefined : catalog);
    if (status === "skipped" || status === "missing-icons" || unsupportedFilter(choice, state, source)) {
      excluded.push(name);
      continue;
    }
    if ((facets && !inventory) || (stats && !source?.numeric_fields)
        || (diff && !inventory?.facets.mod_diff && inventory?.mod_diff_applicable == null)
        || (state.entityTypes.length && !Object.keys(source?.type_counts ?? {}).length)
        || (filters?.illustrated && iconCount(choice, source) === undefined)) {
      pending.push(name);
      continue;
    }
    supported.push(name);
  }
  if (supported.length === groups.length) return "";
  if (offline.length === groups.length) return t("所选资料库暂不可用", "All selected datasets are offline");
  const ratio = `${supported.length}/${groups.length}`;
  const exceptions = supported.length > 3 && supported.length > groups.length / 2;
  const names = (list: string[]) => list.join(t("、", ", "));
  const parts: string[] = [];
  if (supported.length) {
    parts.push(t(`所选条件适用 ${ratio} 库`, `Selected filters supported by ${ratio} datasets`));
    if (!exceptions) parts.push(names(supported));
    else if (excluded.length) parts.push(t(`${names(excluded)} 不适用`, `Unsupported in ${names(excluded)}`));
  } else if (!pending.length) {
    parts.push(t("没有资料库同时支持所选条件", "No dataset supports all selected filters"));
  }
  if (pending.length) parts.push(exceptions ? t(`${names(pending)} 待确认`, `${names(pending)} pending`)
    : t(`${pending.length} 库待确认`, `${pending.length} pending`));
  if (offline.length) parts.push(exceptions ? t(`${names(offline)} 不可用`, `${names(offline)} offline`)
    : t(`${offline.length} 库不可用`, `${offline.length} offline`));
  return parts.join(" · ");
}

function applicability(host: Element, choices: DatasetChoice[], count: number): void {
  const existing = host.querySelector(":scope > .multi-applies");
  if (!choices.length || choices.length === count) {
    existing?.remove();
    return;
  }
  const notice = existing ?? document.createElement("small");
  const names = choices.map(datasetShortName).join(t("、", ", "));
  notice.className = "multi-applies";
  notice.textContent = t(`适用范围 · ${names}`, `Applies to ${names}`);
  if (!existing) host.append(notice);
}

function identifyControls(form: HTMLFormElement): void {
  const counts = new Map<string, number>();
  for (const control of form.querySelectorAll<HTMLElement>("button, input, select, summary")) {
    const group = control.closest("details")?.querySelector<HTMLInputElement>("input[name]")?.name;
    const name = control.getAttribute("name") || control.classList[0] || control.localName;
    const value = control.matches("[type=radio], [type=checkbox]") ? (control as HTMLInputElement).value : "";
    const base = `multi-filter-${group ?? ""}:${name}:${encodeURIComponent(value)}`;
    const index = counts.get(base) ?? 0;
    counts.set(base, index + 1);
    if (!control.id) control.id = `${base}:${index}`;
  }
}

function updateForm(form: HTMLFormElement, data: CatalogResponse): void {
  const active = document.activeElement;
  const focus = active instanceof HTMLElement && form.contains(active) ? active.id : undefined;
  const saved = new Map<string, { open: boolean; query?: string; scroll: number }>();
  for (const group of form.querySelectorAll("details")) {
    const key = group.querySelector<HTMLInputElement>("input[name]")?.name;
    if (key) saved.set(key, {
      open: group.open, query: group.querySelector<HTMLInputElement>(".facet-search-input")?.value,
      scroll: group.querySelector(".catalog-options")?.scrollTop ?? 0,
    });
  }
  form.dispatchEvent(new CustomEvent("facetdata", { detail: data }));
  for (const group of form.querySelectorAll("details")) {
    const previous = saved.get(group.querySelector<HTMLInputElement>("input[name]")?.name ?? "");
    if (!previous) continue;
    group.open = previous.open;
    const search = group.querySelector<HTMLInputElement>(".facet-search-input");
    if (search && previous.query) {
      search.value = previous.query;
      search.dispatchEvent(new Event("input"));
    }
    const options = group.querySelector(".catalog-options");
    if (options) options.scrollTop = previous.scroll;
  }
  identifyControls(form);
  if (focus && !active?.isConnected) document.getElementById(focus)?.focus({ preventScroll: true });
}

export function multiFilters(form: HTMLFormElement, choices: DatasetChoice[], initial: SearchState) {
  const available = choices.filter(choice => choice.available);
  const count = available.length;
  const notice = form.querySelector<HTMLElement>(".filter-notice")!;
  notice.classList.add("multi-applies");
  notice.setAttribute("aria-atomic", "true");
  const scope = form.querySelector<HTMLSelectElement>("[name=content_scope]")!;
  const illustrated = form.querySelector<HTMLElement>(".illustrated-filter small.muted")!;
  illustrated.title = t("所选可用库中带独立图标的词条总数", "Entries with verified icons across available datasets");
  const diff = form.querySelector<HTMLSelectElement>("[name=mod_diff]")!;
  const visual = available.filter(choice => choice.capabilities?.visual_search);
  if (visual.length) form.dispatchEvent(new Event("enablevisual"));
  const all = scope.querySelector("option[value=all]");
  if (all) all.textContent = t("全部内容", "All content");
  if (initial.catalogFilters?.mod_diff === "partial") {
    diff.append(new Option(t("部分对照", "Partial comparison"), "partial", true, true));
    form.dispatchEvent(new Event("refreshselected"));
  }
  function syncScopeOptions(): void {
    for (const value of ["base", "dlc"] as const) {
      const option = scope.querySelector<HTMLOptionElement>(`option[value=${value}]`)!;
      option.disabled = scope.value !== value && !available.some(choice => supportsScope(choice, value));
    }
  }
  syncScopeOptions();
  const legend = form.querySelector(".category-fieldset legend small");
  if (legend) legend.textContent = t("可查库收录", "Indexed entries");
  identifyControls(form);
  let signature = "";

  return (state: SearchState, groups: GroupSource[]): void => {
    syncScopeOptions();
    const eligible = groups.filter(group => group.choice.available);
    const counts = eligible.map(group => iconCount(group.choice, group.inventory));
    illustrated.textContent = counts.length && counts.every(n => n !== undefined)
      ? String(counts.reduce<number>((total, n) => total + n!, 0)) : "";
    const metadata = combineFilters(eligible.filter(group => {
      const status = group.section?.dataset.status;
      return status !== "skipped" && status !== "missing-icons";
    }));
    const fingerprint = JSON.stringify(metadata);
    if (fingerprint !== signature) {
      updateForm(form, metadata);
      signature = fingerprint;
    }
    const scopeChoices = available.filter(choice => state.contentScope === "all"
      ? supportsScope(choice, "base") || supportsScope(choice, "dlc")
      : supportsScope(choice, state.contentScope));
    const compared = eligible.filter(row => canFilterDiff(row.choice, row.inventory)).map(row => row.choice);
    const scopeLabel = scope.closest("label")!;
    const diffLabel = diff.closest("label")!;
    scopeLabel.hidden = !scopeChoices.length && scope.value === "all";
    diffLabel.hidden = !compared.length && diff.value === "all";
    const coverage = selectedCoverage(state, groups);
    if (notice.textContent !== coverage) notice.textContent = coverage;
    notice.hidden = !coverage;
    if (coverage) {
      for (const hint of form.querySelectorAll(".multi-applies:not(.filter-notice)")) hint.remove();
      return;
    }
    applicability(scopeLabel, scopeChoices, count);
    applicability(diffLabel, compared, count);
    const stats = form.querySelector(".numeric-filters")!;
    const statsChoices = eligible.filter(row => {
      if (isGuideDataset(row.choice) && !row.choice.mod_collection?.with_stats) return false;
      const fields = row.inventory?.numeric_fields ?? row.catalog?.numeric_fields ?? {};
      return Object.entries(fields).some(([type, names]) => names.length
        && (!state.entityTypes.length || state.entityTypes.includes(type))
        && !state.catalogFilters?.numeric_conditions?.some(condition => !names.includes(condition.field)));
    });
    applicability(stats, statsChoices.map(row => row.choice), count);
    for (const group of form.querySelectorAll(".catalog-facets details")) {
      const key = group.querySelector<HTMLInputElement>("input[name]")?.name;
      if (!key) continue;
      const supported = eligible.filter(row => (row.inventory?.facets[key] ?? row.facets?.[key])?.some(option => option.count > 0));
      applicability(group, supported.map(row => row.choice), count);
    }
    applicability(form.querySelector(".search-options")!, state.visual ? visual : [], count);
  };
}

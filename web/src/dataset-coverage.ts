import { componentElement } from "./dom";
import type { CatalogSummary, DatasetChoice } from "./api/types";
import { entrySigil } from "./components/sigil";
import { GUIDE_TOPICS } from "./guide-topics";
import { datasetScopeLabel, datasetShortName, datasetTitle, datasetVersion, isNameOnlyCatalog } from "./dataset-selection";
import { ACQUISITION_LABELS_EN, t } from "./i18n";
import { resolveRoute, selectionHref } from "./router";
import { CATEGORIES, coveredCategoryLabel } from "./search/categories";
import { filterLabel, LABELS } from "./search/catalog";
import "./dataset-coverage.css";

const ROLES = [
  ...GUIDE_TOPICS,
  ["craftable", "制作配方", "Recipes"], ["recipe_book", "制作笔记", "Cookbooks"],
  ["ingredient", "制作材料", "Ingredients"], ["needs_book", "需解锁笔记", "Cookbook required"],
  ["fixed_art", "固定战技装备", "Fixed-skill gear"], ["default_art", "自带战技装备", "Default-skill gear"],
  ["custom_art", "可装战灰的装备", "Gear with compatible Ashes"], ["bound_art", "关联装备的战技与战灰", "Skills & Ashes linked to gear"],
] as const;

const node = componentElement("dataset-coverage");

function positive(value?: number): value is number {
  return value !== undefined && Number.isSafeInteger(value) && value > 0;
}

function acquisitionOptions(catalog: CatalogSummary, cards: DatasetChoice["mod_collection"]) {
  const raw = catalog.facets?.acquisition_types ?? [];
  const methods = raw.filter(({ value, count: n }, index) =>
    positive(n) && n <= catalog.total && value !== "unknown" && value !== "author_guide"
    && Object.hasOwn(LABELS, value) && Object.hasOwn(ACQUISITION_LABELS_EN, value)
    && raw.findIndex(row => row.value === value) === index
    && !raw.some(row => row.value === value && row.count !== n));
  const n = cards?.with_acquisition;
  // The methods may overlap. Use their sum only as a consistency bound, never as the number of items.
  const complete = positive(n) && n <= catalog.total && cards?.items === catalog.total && methods.length === raw.length
    && methods.every(method => method.count <= n) && n <= methods.reduce((bound, method) => bound + method.count, 0);
  const anyMethod = new URLSearchParams();
  if (complete) for (const { value } of methods) anyMethod.append("acquisition_types", value);
  return { methods, anyMethod };
}

function datasetRow(choice: DatasetChoice, owner: string, ids: string[], expanded: boolean): HTMLElement {
  const row = node("section", "row");
  row.dataset.dataset = choice.id;
  const heading = node("div", "heading");
  const name = datasetShortName(choice);
  const scope = datasetScopeLabel(choice);
  const edition = [datasetVersion(choice), choice.available && scope].filter(Boolean).join(" · ");
  const restricted = isNameOnlyCatalog(choice);
  const status = node("span", "status", !choice.available ? scope : !restricted && choice.capabilities?.icon_search === true
    ? t("可搜图", "Icon search") : t("可用", "Available"));
  if (!choice.available) {
    status.classList.add("is-offline");
    status.title = t("请稍后重试，或取消勾选此资料库。", "Try again later or deselect this library.");
  }
  heading.append(entrySigil(choice.id), node("h3", "name", datasetTitle(choice)));
  if (edition) heading.append(node("span", "edition", edition));
  heading.append(status);
  row.append(heading);
  const summary = choice.catalog_summary;
  if (!choice.available || choice.capabilities?.catalog === false || !summary || !positive(summary.total)) return row;

  function shortcut(title: string, query = ""): HTMLAnchorElement {
    const control = node("a", "link", title);
    const params = new URLSearchParams(query);
    if (ids.length > 1) params.set("show", choice.id);
    control.href = selectionHref(owner, ids, params.size ? `#/search?${params}` : "#/search");
    control.setAttribute("aria-label", `${name} · ${title}`);
    return control;
  }

  const actions = node("div", "totals");
  actions.append(shortcut(t("全部词条", "All entries")));
  const roles = node("div", "roles");
  const routes = node("div", "routes");
  if (!restricted) {
    if (positive(summary.illustrated) && summary.illustrated <= summary.total) {
      actions.append(shortcut(t("带图词条", "Browse with icons"), "illustrated=1"));
    }
    const { methods, anyMethod } = acquisitionOptions(summary, choice.mod_collection);
    if (anyMethod.size) actions.append(shortcut(t("含获取说明", "Acquisition notes"), anyMethod.toString()));
    for (const { value, count } of methods) {
      const label = filterLabel("acquisition_types", { value, count });
      routes.append(shortcut(label, `acquisition_types=${value}`));
    }
    for (const [key, zh, en] of ROLES) {
      const n = summary.facets?.guide_roles?.find(item => item.value === key)?.count;
      if (positive(n)) roles.append(shortcut(t(zh, en), `guide_roles=${key}`));
    }
  }
  row.append(actions);
  const categories = node("div", "categories");
  for (const category of CATEGORIES) {
    const [key] = category;
    const n = summary.category_counts?.[key];
    if (key !== "all" && positive(n)) {
      categories.append(shortcut(coveredCategoryLabel(category, summary.type_counts), `category=${key}`));
    }
  }
  if (roles.childElementCount || categories.childElementCount || routes.childElementCount) {
    const browse = node("details", "browse");
    browse.open = expanded;
    const parts = [[roles, t("用途", "Use")], [categories, t("分类", "Category")],
      [routes, t("获取途径", "Acquisition")]] as const;
    const visible = parts.filter(([part]) => part.childElementCount);
    browse.append(node("summary", "expand", t(
      "按" + visible.map(([, label]) => label).join("、") + "浏览",
      "Browse by " + visible.map(([, label]) => label.toLowerCase()).join(", "),
    )));
    for (const [part, title] of visible) {
      if (visible.length > 1) part.prepend(node("span", "group", title));
      browse.append(part);
    }
    row.append(browse);
  }
  return row;
}

function datasetLocator(choices: DatasetChoice[], body: HTMLElement): HTMLSelectElement {
  const select = node("select", "jump");
  select.setAttribute("aria-label", t("定位到资料库", "Jump to dataset"));
  select.append(new Option(t("定位资料库", "Jump to…"), ""));
  for (const choice of choices) select.append(new Option(datasetShortName(choice), choice.id));
  select.onchange = () => {
    const row = [...body.children].find(item => item instanceof HTMLElement && item.dataset.dataset === select.value);
    const target = row?.querySelector<HTMLElement>("h3");
    if (!row || !target) return;
    select.selectedIndex = 0;
    body.scrollTop += row.getBoundingClientRect().top - body.getBoundingClientRect().top;
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
  };
  return select;
}

export function datasetCoverageButton(selected: DatasetChoice[]): HTMLButtonElement {
  const choices = [...new Map(selected.map(choice => [choice.id, choice])).values()];
  const title = t("收录范围", "Coverage");
  const trigger = node("button", "trigger", title);
  trigger.type = "button";
  trigger.disabled = !choices.length;
  trigger.setAttribute("aria-label", title);
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  trigger.onclick = () => {
    if (trigger.getAttribute("aria-expanded") === "true") return;
    const dialog = node("dialog", "dialog");
    dialog.setAttribute("aria-label", title);
    const header = node("div", "header");
    const close = node("button", "close", "×");
    close.type = "button";
    close.setAttribute("aria-label", t("关闭收录范围", "Close coverage"));
    header.append(node("h2", "title", title), close);
    const body = node("div", "body");
    if (choices.length >= 5) close.before(datasetLocator(choices, body));
    const ids = choices.map(choice => choice.id);
    const active = new URLSearchParams(location.search).get("dataset");
    const owner = active && ids.includes(active) ? active : ids[0]!;
    const show = resolveRoute(location.hash).route.query.get("show");
    const featured = choices.find(choice => choice.id === show && choice.available)
      ?? choices.find(choice => choice.available && choice.catalog_summary?.total);
    for (const choice of choices) body.append(datasetRow(choice, owner, ids, choice === featured));
    dialog.append(header, body);
    trigger.after(dialog);
    const dismiss = (): void => {
      if (dialog.open && typeof dialog.close === "function") dialog.close();
      else dialog.removeAttribute("open");
      dialog.remove();
      trigger.setAttribute("aria-expanded", "false");
      if (trigger.isConnected) trigger.focus({ preventScroll: true });
    };
    close.onclick = dismiss;
    dialog.oncancel = event => { event.preventDefault(); dismiss(); };
    dialog.onkeydown = event => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    };
    dialog.onclick = event => {
      if (event.target === dialog || (event.target instanceof Element && event.target.closest("a[href]"))) dismiss();
    };
    trigger.setAttribute("aria-expanded", "true");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
    close.focus();
  };
  return trigger;
}

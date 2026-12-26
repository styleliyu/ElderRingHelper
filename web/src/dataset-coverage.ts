import type { DatasetChoice } from "./api/types";
import { entrySigil } from "./components/sigil";
import { GUIDE_TOPICS } from "./guide-topics";
import { datasetScopeLabel, datasetShortName, datasetTitle, datasetVersion } from "./dataset-selection";
import { ACQUISITION_LABELS_EN, t } from "./i18n";
import { resolveRoute, selectionHref } from "./router";
import { CATEGORIES, coveredCategoryLabel } from "./search/categories";
import { LABELS } from "./search/catalog";
import "./dataset-coverage.css";

const ROLES = [
  ...GUIDE_TOPICS,
  ["craftable", "制作配方", "Recipes"], ["recipe_book", "制作笔记", "Cookbooks"],
  ["ingredient", "制作材料", "Ingredients"], ["needs_book", "需解锁笔记", "Cookbook required"],
  ["fixed_art", "固定战技装备", "Fixed-skill gear"], ["default_art", "自带战技装备", "Default-skill gear"],
  ["custom_art", "有兼容战灰的装备", "Gear with compatible Ashes"], ["bound_art", "有对应装备的战技与战灰", "Skills & Ashes linked to gear"],
] as const;

function node<K extends keyof HTMLElementTagNameMap>(tag: K, part: string, text?: string): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  el.className = `dataset-coverage__${part}`;
  if (text) el.textContent = text;
  return el;
}

function count(value?: number): value is number {
  return value !== undefined && Number.isSafeInteger(value) && value >= 0;
}

function illustrated(choice: DatasetChoice): number | undefined {
  const summary = choice.catalog_summary;
  if (count(summary?.illustrated) && (!count(summary.total) || summary.illustrated <= summary.total)) {
    return summary.illustrated;
  }
}

function coverageSummary(choices: DatasetChoice[]): HTMLElement {
  const line = node("div", "summary");
  const available = choices.filter(choice => choice.available);
  const enabled = available.filter(choice => choice.capabilities?.icon_search === true).length;
  const unspecified = t("未提供", "Unknown");
  const metric = (label: string, value: string, reported = available.length): void => {
    const item = node("span", "metric", label);
    item.append(node("strong", "value", value));
    if (reported > 0 && reported < available.length) {
      item.append(node("small", "partial", t(`已统计 ${reported} 库`, `from ${reported} of ${available.length}`)));
    }
    line.append(item);
  };
  const sum = (label: string, read: (choice: DatasetChoice) => number | undefined): void => {
    const values = available.map(read).filter(count);
    const total = values.reduce((a, b) => a + b, 0);
    metric(label, values.length && count(total) ? total.toLocaleString("en-US") : unspecified, values.length);
  };
  sum(t("词条", "Entries"), choice => choice.catalog_summary?.total);
  sum(t("带图", "With icons"), illustrated);
  metric(t("可用库", "Available"), `${available.length}/${choices.length}`);
  const allKnown = available.length && available.every(choice => typeof choice.capabilities?.icon_search === "boolean");
  metric(t("已启用搜图", "Icon search enabled"), enabled || allKnown ? String(enabled) : unspecified);
  return line;
}

function acquisitionOptions(choice: DatasetChoice) {
  const catalog = choice.catalog_summary;
  const raw = catalog?.facets?.acquisition_types ?? [];
  const methods = raw.filter(({ value, count: n }, index) =>
    count(n) && n && catalog && n <= catalog.total && value !== "unknown" && value !== "author_guide"
    && Object.hasOwn(LABELS, value) && Object.hasOwn(ACQUISITION_LABELS_EN, value)
    && raw.findIndex(row => row.value === value) === index
    && !raw.some(row => row.value === value && row.count !== n));
  const cards = choice.mod_collection;
  const n = cards?.with_acquisition;
  // The methods may overlap. Use their sum only as a consistency bound, never as the number of items.
  const complete = count(n) && n > 0 && cards?.items === catalog?.total && methods.length === raw.length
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
  const version = datasetVersion(choice) || t("版本未标注", "Version unspecified");
  const status = node("span", "status", !choice.available ? scope : choice.capabilities?.icon_search === true
    ? t("可搜图", "Icon search") : t("可用", "Available"));
  if (!choice.available) {
    status.classList.add("is-offline");
    status.title = t("请稍后重试，或在资料库选择中取消勾选。", "Try again later or deselect this library.");
  }
  heading.append(entrySigil(choice.id), node("h3", "name", datasetTitle(choice)),
    node("span", "edition", choice.available ? `${version} · ${scope}` : version), status);
  row.append(heading);
  if (!choice.available) return row;

  const summary = choice.catalog_summary;
  const canBrowse = choice.capabilities?.catalog !== false && count(summary?.total) && summary.total > 0;
  function shortcut(title: string, amount: number, query = ""): HTMLElement {
    const control = canBrowse && amount ? node("a", "link") : node("span", "number");
    control.append(title, node("strong", "value", String(amount)));
    if (control instanceof HTMLAnchorElement) {
      const params = new URLSearchParams(query);
      if (ids.length > 1) params.set("show", choice.id);
      control.href = selectionHref(owner, ids, params.size ? `#/search?${params}` : "#/search");
      control.setAttribute("aria-label", `${name} · ${title} ${amount}`);
    }
    return control;
  }

  const totals = node("div", "totals");
  if (summary && count(summary.total)) {
    totals.append(shortcut(t("全部词条", "All entries"), summary.total));
    const images = illustrated(choice);
    totals.append(count(images) ? shortcut(
      canBrowse && images ? t("浏览带图", "Browse with icons") : t("带图词条", "With icons"),
      images, "illustrated=1",
    ) : node("span", "number", t("带图数未提供", "Icon count unknown")));
  } else {
    totals.append(node("span", "number", t("暂时无法统计词条数", "Entry count unavailable")));
  }
  const { methods, anyMethod } = acquisitionOptions(choice);
  const cards = choice.mod_collection;
  if (cards && count(cards.items)) {
    const n = cards.with_acquisition;
    if (cards.items !== summary?.total) {
      const notes = count(n) && n <= cards.items ? t(`，其中 ${n} 张含获取说明`, ` · ${n} with acquisition notes`) : "";
      totals.append(node("span", "cards", t(`已整理 ${cards.items} 张资料卡`, `${cards.items} curated cards`) + notes));
    } else if (count(n) && n <= cards.items) {
      const label = t("含获取说明", "Acquisition notes");
      if (anyMethod.size) {
        totals.append(shortcut(label, n, anyMethod.toString()));
      } else {
        const notes = node("span", "number", label);
        notes.append(node("strong", "value", String(n)));
        totals.append(notes);
      }
    }
  }
  row.append(totals);
  if (!canBrowse || !summary) return row;

  const roles = node("div", "roles");
  for (const [key, zh, en] of ROLES) {
    const n = summary.facets?.guide_roles?.find(item => item.value === key)?.count;
    if (count(n) && n > 0) roles.append(shortcut(t(zh, en), n, `guide_roles=${key}`));
  }
  const categories = node("div", "categories");
  for (const category of CATEGORIES) {
    const [key] = category;
    const n = summary.category_counts?.[key];
    if (key !== "all" && count(n) && n > 0) {
      categories.append(shortcut(coveredCategoryLabel(category, summary.type_counts), n, `category=${key}`));
    }
  }
  const routes = node("div", "routes");
  for (const { value: method, count: n } of methods) {
    routes.append(shortcut(t(LABELS[method]!, ACQUISITION_LABELS_EN[method]!), n, `acquisition_types=${method}`));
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
    if (choices.length > 1) header.append(coverageSummary(choices));
    header.append(node("p", "note", (choices.length > 1 ? t(
      "合计按可用库分别计数，同名词条不合并。", "Totals count entries separately in each available library. ",
    ) : "") + t("分类、用途和获取途径可能重叠。", "Categories, uses and acquisition methods may overlap.")));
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

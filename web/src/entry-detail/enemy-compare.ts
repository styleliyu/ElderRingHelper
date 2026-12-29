import { element } from "../dom";
import { t } from "../i18n";

export interface EnemyColumn {
  title: string;
  scope: string;
  notes: string[];
  sources: HTMLElement;
}

export interface EnemyComparison {
  baseline: EnemyColumn;
  current: EnemyColumn;
  reasons: string[];
  groups: {
    title: string;
    rows: { key: string; label: string; baseline: string; current: string; delta?: string }[];
    notes: string[];
  }[];
}

type Side = "baseline" | "current";

function sideLabel(side: Side) {
  return side === "baseline" ? t("基准", "Baseline") : t("当前", "Current");
}

function column(side: Side, data: EnemyColumn) {
  const box = element("div");
  const heading = element("h3", "enemy-comparison__" + side);
  heading.append(element("span", undefined, sideLabel(side)), " ", data.title);
  box.append(heading);
  if (data.scope) box.append(element("p", undefined, data.scope));
  for (const note of data.notes) box.append(element("p", undefined, note));
  const sources = element("div");
  sources.dataset.sources = side;
  sources.setAttribute("role", "group");
  sources.setAttribute("aria-label", [sideLabel(side), data.title, t("依据", "Sources")].join(" · "));
  sources.append(data.sources);
  box.append(sources);
  return box;
}

function metricGroup(model: EnemyComparison, group: EnemyComparison["groups"][number]) {
  const block = element("div", "enemy-comparison__group");
  const withDelta = !model.reasons.length && group.rows.some(row => row.delta?.trim());
  const table = element("table");
  // Narrow layouts use grid rows. Keep table navigation explicit for assistive technology.
  table.setAttribute("role", "table");
  table.dataset.delta = String(withDelta);
  table.createCaption().textContent = group.title;
  const head = table.createTHead();
  head.setAttribute("role", "rowgroup");
  const header = head.insertRow();
  header.setAttribute("role", "row");
  function addHeader(text: string, title?: string) {
    const th = element("th");
    th.scope = "col";
    th.setAttribute("role", "columnheader");
    if (title) th.append(element("span", undefined, text), " ", element("small", undefined, title));
    else th.textContent = text;
    header.append(th);
  }
  addHeader(t("指标", "Stat"));
  addHeader(sideLabel("baseline"), model.baseline.title);
  addHeader(sideLabel("current"), model.current.title);
  if (withDelta) addHeader(t("差值", "Change"));

  const body = table.createTBody();
  body.setAttribute("role", "rowgroup");
  for (const row of group.rows) {
    const tr = body.insertRow();
    tr.setAttribute("role", "row");
    tr.dataset.metric = row.key;
    const label = element("th", undefined, row.label);
    label.scope = "row";
    label.setAttribute("role", "rowheader");
    tr.append(label);
    for (const side of ["baseline", "current", "delta"] as const) {
      if (side === "delta" && !withDelta) continue;
      const cell = tr.insertCell();
      cell.setAttribute("role", "cell");
      cell.dataset.side = side;
      const value = row[side];
      if (value?.trim()) cell.textContent = value;
      else {
        cell.textContent = "—";
        cell.setAttribute("aria-label", side === "delta" ? t("未计算差值", "Change not calculated") : t("暂无数据", "N/A"));
      }
    }
  }
  block.append(table);
  for (const note of group.notes) block.append(element("p", undefined, note));
  return block;
}

export function renderEnemyComparison(model: EnemyComparison): HTMLElement {
  const root = element("section", "enemy-comparison");
  root.setAttribute("aria-label", t("敌人数值对照", "Enemy stat comparison"));
  const columns = element("div", "enemy-comparison__columns");
  columns.append(column("baseline", model.baseline), column("current", model.current));
  root.append(columns);
  if (model.reasons.length) {
    const reasons = element("div", "enemy-comparison__reasons");
    const list = element("ul");
    for (const reason of model.reasons) list.append(element("li", undefined, reason));
    reasons.append(element("strong", undefined, t("仅并排显示，不计算差值", "Side by side only. Changes are not calculated.")), list);
    root.append(reasons);
  }
  for (const group of model.groups) {
    if (group.rows.length) root.append(metricGroup(model, group));
  }
  return root;
}

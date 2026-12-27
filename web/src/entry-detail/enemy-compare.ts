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

function node<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, className?: string) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (className) el.className = className;
  return el;
}

function sideLabel(side: Side) {
  return side === "baseline" ? t("基准", "Baseline") : t("当前", "Current");
}

function column(side: Side, data: EnemyColumn) {
  const box = node("div");
  const heading = node("h3", undefined, "enemy-comparison__" + side);
  heading.append(node("span", sideLabel(side)), " ", data.title);
  box.append(heading);
  if (data.scope) box.append(node("p", data.scope));
  for (const note of data.notes) box.append(node("p", note));
  const sources = node("div");
  sources.dataset.sources = side;
  sources.setAttribute("role", "group");
  sources.setAttribute("aria-label", [sideLabel(side), data.title, t("依据", "Sources")].join(" · "));
  sources.append(data.sources);
  box.append(sources);
  return box;
}

function metricGroup(model: EnemyComparison, group: EnemyComparison["groups"][number]) {
  const block = node("div", undefined, "enemy-comparison__group");
  const withDelta = !model.reasons.length && group.rows.some(row => row.delta?.trim());
  const table = node("table");
  // Narrow layouts use grid rows. Keep table navigation explicit for assistive technology.
  table.setAttribute("role", "table");
  table.dataset.delta = String(withDelta);
  table.createCaption().textContent = group.title;
  const head = table.createTHead();
  head.setAttribute("role", "rowgroup");
  const header = head.insertRow();
  header.setAttribute("role", "row");
  function addHeader(text: string, title?: string) {
    const th = node("th", text);
    th.scope = "col";
    th.setAttribute("role", "columnheader");
    if (title) th.append(" ", node("small", title));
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
    const label = node("th", row.label);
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
  for (const note of group.notes) block.append(node("p", note));
  return block;
}

export function renderEnemyComparison(model: EnemyComparison): HTMLElement {
  const root = node("section", undefined, "enemy-comparison");
  root.setAttribute("aria-label", t("敌人数值对照", "Enemy stat comparison"));
  const columns = node("div", undefined, "enemy-comparison__columns");
  columns.append(column("baseline", model.baseline), column("current", model.current));
  root.append(columns);
  if (model.reasons.length) {
    const reasons = node("div", undefined, "enemy-comparison__reasons");
    const list = node("ul");
    for (const reason of model.reasons) list.append(node("li", reason));
    reasons.append(node("strong", t("仅并排显示，不计算差值", "Side by side only. Changes are not calculated.")), list);
    root.append(reasons);
  }
  for (const group of model.groups) {
    if (group.rows.length) root.append(metricGroup(model, group));
  }
  return root;
}

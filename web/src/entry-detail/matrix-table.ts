import { attributes, guardFields, matrixFields, type Attribute, type MatrixRow, type Measure, type WeaponMatrix } from "../api/weapon-matrix";
import { button, element as createElement } from "../dom";
import { isEn, localizeAffinity, MECHANIC_LABELS_EN, t } from "../i18n";
import { scalingDifference } from "../stat-display";
import { MECHANIC_LABELS } from "./entry-summary";

export interface Coordinate { affinity: string; level: number }
export interface MatrixView {
  axis: "affinity" | "level" | "growth";
  metric: Measure;
  attribute: Attribute;
  target?: string;
  pinned?: string;
  position?: [fact: string, fraction: number, left: number];
}
export type MatrixCell = Coordinate & { row?: MatrixRow; label: string; key: string };
const labels: Record<string, string> = {
  ...MECHANIC_LABELS, strength: "力量", fire: "火焰", lightning: "雷电", sleep: "睡眠", death_blight: "死诞",
};

export function fieldName(key: string) {
  return (isEn() ? MECHANIC_LABELS_EN[key] : labels[key]) ?? key;
}
export function element<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string) {
  return createElement(tag, cls, text);
}

export function affinityTitle(key: string, scale?: MatrixRow["scaling_coefficients"] | null) {
  const label = localizeAffinity(key);
  if (!scale || isEn() || (key !== "flame_art" && key !== "fire")) return label;
  const best = Math.max(...attributes.map(stat => scale[stat] ?? 0));
  if (best > 0 && key === "flame_art" && scale.faith === best) return label + "（信仰）";
  if (best > 0 && key === "fire" && scale.strength === best) return label + "（力气）";
  return label;
}

export function matrixCells(data: WeaponMatrix, current: Coordinate, view: MatrixView): MatrixCell[] {
  const cells: MatrixCell[] = [];
  const rows = new Map(data.rows.map(row => [row.affinity + "/" + row.upgrade_level, row]));
  if (view.axis === "affinity") {
    const selected = rows.get(current.affinity + "/" + current.level);
    const member = selected?.applicability === "recorded" ? selected.member_id : data.entity_id;
    for (const key of data.affinities) {
      const row = rows.get(key + "/" + current.level);
      if (view.target && row?.applicability === "recorded" && row.member_id !== member) continue;
      const label = affinityTitle(key, row?.applicability === "recorded" ? row.scaling_coefficients : null);
      cells.push({ affinity: key, level: current.level, key, label, row });
    }
  } else {
    for (const level of data.upgrade_levels) {
      cells.push({ affinity: current.affinity, level, key: String(level), label: "+" + level,
        row: rows.get(current.affinity + "/" + level) });
    }
  }
  return cells;
}

function display(value: number) {
  return String(Number(value.toFixed(5)) || (value === 0 ? 0 : value.toPrecision(3)));
}

function valueCell(row: MatrixRow, group: Measure | "guard_absorption", field: string, pinned?: MatrixRow) {
  const cell = element("td");
  const boost = field === "guard_boost";
  const read = (item?: MatrixRow) => boost ? item?.guard_boost : item?.[group]?.[field];
  const n = read(row);
  const grade = group === "scaling_coefficients" && row.scaling_grades[field];
  if (grade) cell.append(element("strong", grade), "\u2002");
  if (n == null) {
    const skipped = row.not_applicable_fields.includes(boost ? field : group)
      || (!boost && row.not_applicable_fields.includes(group + "." + field));
    cell.append(element("span", skipped ? t("不适用", "N/A") : t("未收录", "Unknown"), "muted"));
    return cell;
  }
  const unit = boost ? t(" 点", " pts") : group === "guard_absorption" ? "%" : "";
  const shown = display(n) + unit;
  cell.append(element("span", shown));
  cell.title = shown;
  if (unit === "%") return cell;
  const fixed = read(pinned);
  if (fixed && pinned !== row && pinned?.applicability === "recorded") {
    const diff = scalingDifference(n, fixed);
    if (diff) {
      const delta = element("small", (diff > 0 ? "+" : "−") + display(Math.abs(diff)) + unit);
      delta.className = diff > 0 ? "matrix-up" : "matrix-down";
      cell.append(delta);
    }
  }
  return cell;
}

function affinityComparison(cells: MatrixCell[], metric: Measure, field: string) {
  const known = cells.flatMap(cell => {
    const value = cell.row?.applicability === "recorded" && cell.row[metric][field];
    return typeof value === "number" ? [{ cell, value }] : [];
  });
  const max = Math.max(...known.map(item => item.value));
  const leaders = known.filter(item => !scalingDifference(item.value, max)).map(item => item.cell);
  const note = !known.length ? t("暂无已知值", "No known values")
    : known.length === 1 ? t("仅一项有记录", "Only one known value")
    : leaders.length === known.length ? t("已知值均为 ", "All known values equal ") + display(max) : "";
  return { leaders: note ? [] : leaders, note };
}

interface TableOptions {
  current: Coordinate;
  view: MatrixView;
  cells: MatrixCell[];
  shield?: boolean;
  choose: (key: MatrixCell) => void;
  pin: (key: string) => void;
}

export function matrixTable({ current, view, cells, choose, pin, shield }: TableOptions) {
  const scroll = element("div", undefined, "matrix-scroll");
  scroll.tabIndex = 0;
  const table = element("table");
  const byAffinity = view.axis === "affinity";
  const target = byAffinity && !shield && view.target;
  const fields = shield ? [...guardFields, "guard_boost"] : view.axis === "growth" ? [view.attribute]
    : target ? [target] : matrixFields[view.metric];
  const group = shield ? "guard_absorption" : view.axis === "growth" ? "scaling_coefficients" : view.metric;
  const fixed = cells.find(cell => cell.key === view.pinned);
  const reference = fixed ?? (target ? cells.find(cell => cell.key === current.affinity) : undefined);
  const base = target && reference?.row?.applicability === "recorded" ? reference.row[view.metric][target] : null;
  const { leaders, note } = target ? affinityComparison(cells, view.metric, target) : { leaders: [], note: "" };
  const title = byAffinity ? t("质变", "Affinity") : t("强化", "Upgrade");
  const heading = table.createTHead().insertRow();
  const columns = fields.map(field => field === "guard_boost" ? t("防御强度", "Guard Boost") : fieldName(field));
  for (const label of [title, ...columns]) {
    const head = element("th", label);
    head.scope = "col";
    heading.append(head);
  }
  const body = table.createTBody();
  const ordered = leaders.length ? [...leaders, ...cells.filter(cell => !leaders.includes(cell))] : cells;
  for (const cell of ordered) {
    const { row, key, label } = cell;
    const tr = body.insertRow();
    const same = current.level === cell.level && current.affinity === cell.affinity;
    if (same) tr.classList.add("matrix-selected");
    if (fixed === cell) tr.classList.add("matrix-reference");
    const name = element("th");
    name.scope = "row";
    tr.append(name);
    if (row?.applicability !== "recorded") {
      name.textContent = label;
      const unavailable = tr.insertCell();
      unavailable.colSpan = fields.length;
      unavailable.textContent = row?.applicability === "ambiguous" ? t("无法确定对应装备", "Ambiguous variant")
        : row ? t("暂无可用数据", "Data unavailable") : t("未收录此组合", "Not recorded");
      continue;
    }
    tr.dataset.fact = row.fact_id!;
    tr.dataset.member = row.member_id;
    // The confirmed row can cancel a pending choice.
    const action = button(label, () => choose(cell), "matrix-select");
    action.dataset.key = key;
    action.setAttribute("aria-pressed", String(same));
    const peak = !leaders.includes(cell) ? "" : leaders.length > 1
      ? t("已知并列最高", "Tied for highest known") : t("已知最高", "Highest known");
    action.setAttribute("aria-label", t("查看", "View ") + (byAffinity ? label : localizeAffinity(cell.affinity)) + " +" + cell.level
      + (peak && " · " + peak));
    name.append(action);
    if (cells.length > 1) {
      const pinned = fixed === cell;
      const toggle = button(pinned ? t("取消", "Unpin") : t("固定", "Pin"), () => pin(key), "matrix-pin");
      toggle.dataset.key = key;
      toggle.setAttribute("aria-label", pinned ? t("取消固定" + label, "Unpin " + label) : t("固定" + label, "Pin " + label));
      toggle.setAttribute("aria-pressed", String(pinned));
      name.append(toggle);
    }
    if (peak) name.append(element("small", peak, "matrix-peak"));
    for (const field of fields) tr.append(valueCell(row, group, field, reference?.row));
  }
  const caption = table.createCaption();
  const scope = byAffinity ? "+" + current.level : localizeAffinity(current.affinity);
  caption.textContent = [shield && t("防御减伤率与防御强度", "Guarded damage negation and Guard Boost"), scope,
    reference && (!target || !!base) && t("相对 ", "Relative to ") + reference.label
      + (base != null ? " " + display(base) : ""), note].filter(Boolean).join(" · ");
  scroll.setAttribute("aria-label", caption.textContent);
  caption.hidden = caption.textContent === scope;
  scroll.setAttribute("role", "region");
  scroll.append(table);
  return scroll;
}

function svgNode<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number>) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}

export function growthChart(cells: MatrixCell[], field: Attribute, level: number) {
  const figure = element("figure", undefined, "matrix-chart");
  const member = cells.find(cell => cell.level === level)?.row?.member_id;
  const data = cells.map(c => ({
    x: c.level, y: c.row?.applicability === "recorded" && c.row.member_id === member ? c.row.scaling_coefficients[field] : null,
  }));
  const values = data.flatMap(p => p.y == null ? [] : [p.y]);
  const first = cells[0]!.level;
  const last = cells.at(-1)!.level;
  const label = t(`${fieldName(field)}补正系数随强化等级的变化`, `${fieldName(field)} scaling coefficient by upgrade level`);
  if (values.length < 2) {
    figure.append(element("figcaption", t("已知系数不足，请查看下表的补正档位。", "Too few coefficients. See the recorded grades below.")));
    return figure;
  }
  const min = Math.min(...values);
  const max = Math.max(...values);
  const top = max === min ? max + .1 : max;
  const bottom = max === min ? Math.max(0, min - .1) : min;
  const x = (n: number) => 100 + (n - first) * 444 / Math.max(1, last - first);
  const y = (n: number) => 166 - 146 * (n - bottom) / (top - bottom);
  const svg = svgNode("svg", { viewBox: "0 0 570 224", role: "img", "aria-label": label });
  for (const n of [bottom, (bottom + top) / 2, top]) {
    const line = svgNode("line", { x1: x(first), x2: x(last), y1: y(n), y2: y(n) });
    const text = svgNode("text", { x: x(first) - 10, y: y(n) + 5, "text-anchor": "end" });
    text.textContent = display(n);
    svg.append(line, text);
  }
  let path = "";
  let previous: number | undefined;
  for (const point of data) {
    const { x: n, y: value } = point;
    if (n === first || n === last || (n % 5 === 0 && last - n >= 2 && n - first >= 2)) {
      const tick = svgNode("text", { x: x(n), y: 210, "text-anchor": "middle" });
      tick.textContent = "+" + n;
      svg.append(tick);
    }
    if (value == null) { previous = undefined; continue; }
    path += (previous !== undefined && n === previous + 1 ? "L" : "M") + x(n) + " " + y(value);
    const mark = svgNode("circle", { cx: x(n), cy: y(value), r: n === level ? 6 : 3 });
    const desc = svgNode("title", {});
    desc.textContent = "+" + n + " · " + display(value);
    mark.append(desc);
    if (n === level) mark.classList.add("is-current");
    svg.append(mark);
    previous = n;
  }
  svg.prepend(svgNode("path", { d: path, fill: "none" }));
  const selected = data.find(item => item.x === level)?.y;
  const caption = element("figcaption", `${fieldName(field)} · +${level} · ${selected == null ? t("未收录", "Unknown") : display(selected)}`);
  figure.append(svg, caption);
  return figure;
}

export function initialAttribute(data: WeaponMatrix, current: Coordinate): Attribute {
  const row = data.rows.find(r => r.affinity === current.affinity && r.upgrade_level === current.level);
  return attributes.find(key => (row?.scaling_coefficients[key] ?? 0) > 0) ?? "strength";
}

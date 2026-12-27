import { attributes, guardFields, matrixFields, type Attribute, type MatrixRow, type Measure, type WeaponMatrix } from "../api/weapon-matrix";
import { isEn, localizeAffinity, MECHANIC_LABELS_EN, t } from "../i18n";

export interface Coordinate { affinity: string; level: number }
export interface MatrixView {
  axis: "affinity" | "level" | "growth";
  metric: Measure;
  attribute: Attribute;
  pinned?: string;
}
export type MatrixCell = Coordinate & { row?: MatrixRow; label: string; key: string };
const labels: Record<string, string> = {
  strength: "力量", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
  physical: "物理", magic: "魔力", fire: "火焰", lightning: "雷电", holy: "圣",
  bleed: "出血", frost: "冻伤", poison: "中毒", scarlet_rot: "猩红腐败", sleep: "睡眠", madness: "发狂", death_blight: "死诞",
};

export function fieldName(key: string) {
  return (isEn() ? MECHANIC_LABELS_EN[key] : labels[key]) ?? key;
}
export function element<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

export function matrixCells(data: WeaponMatrix, current: Coordinate, view: MatrixView): MatrixCell[] {
  const cells: MatrixCell[] = [];
  const rows = new Map(data.rows.map(row => [row.affinity + "/" + row.upgrade_level, row]));
  if (view.axis === "affinity") {
    for (const key of data.affinities) {
      cells.push({ affinity: key, level: current.level, key, label: localizeAffinity(key), row: rows.get(key + "/" + current.level) });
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
  cell.append(element("span", display(n) + unit));
  cell.title = unit ? display(n) + unit : String(n);
  if (unit === "%") return cell;
  const fixed = read(pinned);
  if (fixed != null && pinned !== row && pinned?.applicability === "recorded") {
    const diff = n - fixed;
    if (diff) {
      const delta = element("small", (diff > 0 ? "+" : "−") + display(Math.abs(diff)) + unit);
      delta.className = diff > 0 ? "matrix-up" : "matrix-down";
      cell.append(delta);
    }
  }
  return cell;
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
  const fields = shield ? [...guardFields, "guard_boost"] : view.axis === "growth" ? [view.attribute] : matrixFields[view.metric];
  const group = shield ? "guard_absorption" : view.axis === "growth" ? "scaling_coefficients" : view.metric;
  const fixed = cells.find(cell => cell.key === view.pinned);
  const title = byAffinity ? t("质变", "Affinity") : t("强化", "Upgrade");
  const heading = table.createTHead().insertRow();
  const columns = fields.map(field => field === "guard_boost" ? t("防御强度", "Guard Boost") : fieldName(field));
  for (const label of [title, ...columns]) {
    const head = element("th", label);
    head.scope = "col";
    heading.append(head);
  }
  const body = table.createTBody();
  for (const cell of cells) {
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
      unavailable.textContent = row?.applicability === "ambiguous" ? t("成员待核对", "Ambiguous variant")
        : row ? t("暂无可用数据", "Data unavailable") : t("未收录此组合", "Not recorded");
      continue;
    }
    tr.dataset.fact = row.fact_id!;
    tr.dataset.member = row.member_id;
    const action = element("button", label, "matrix-select");
    action.type = "button";
    action.dataset.key = key;
    action.setAttribute("aria-pressed", String(same));
    action.setAttribute("aria-label", t(`查看${localizeAffinity(cell.affinity)} +${cell.level}`,
      `View ${localizeAffinity(cell.affinity)} +${cell.level}`));
    action.onclick = () => { if (!same) choose(cell); };
    name.append(action);
    if (cells.length > 1) {
      const button = element("button", fixed === cell ? t("取消", "Unpin") : t("固定", "Pin"), "matrix-pin");
      button.type = "button";
      button.dataset.key = key;
      button.setAttribute("aria-label", fixed === cell ? t("取消固定" + label, "Unpin " + label) : t("固定" + label, "Pin " + label));
      button.setAttribute("aria-pressed", String(fixed === cell));
      button.onclick = () => pin(key);
      name.append(button);
    }
    for (const field of fields) tr.append(valueCell(row, group, field, fixed?.row));
  }
  const caption = table.createCaption();
  const scope = byAffinity ? "+" + current.level : localizeAffinity(current.affinity);
  caption.textContent = [shield && t("防御减伤率与防御强度", "Guarded damage negation and Guard Boost"), scope,
    fixed && t("相对 " + fixed.label, "Relative to " + fixed.label)].filter(Boolean).join(" · ");
  scroll.setAttribute("aria-label", caption.textContent);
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
  const x = (n: number) => 68 + (n - first) * 476 / Math.max(1, last - first);
  const y = (n: number) => 166 - 146 * (n - bottom) / (top - bottom);
  const svg = svgNode("svg", { viewBox: "0 0 570 205", role: "img", "aria-label": label });
  for (const n of [bottom, (bottom + top) / 2, top]) {
    const line = svgNode("line", { x1: 68, x2: 544, y1: y(n), y2: y(n) });
    const text = svgNode("text", { x: 58, y: y(n) + 5, "text-anchor": "end" });
    text.textContent = display(n);
    svg.append(line, text);
  }
  let path = "";
  let previous: number | undefined;
  for (const point of data) {
    const { x: n, y: value } = point;
    if (n === first || n === last || (n % 5 === 0 && last - n >= 2 && n - first >= 2)) {
      const tick = svgNode("text", { x: x(n), y: 194, "text-anchor": "middle" });
      tick.textContent = "+" + n;
      svg.append(tick);
    }
    if (value == null) { previous = undefined; continue; }
    path += (previous !== undefined && n === previous + 1 ? "L" : "M") + x(n) + " " + y(value);
    const mark = svgNode("circle", { cx: x(n), cy: y(value), r: n === level ? 6 : 3 });
    const desc = svgNode("title", {});
    desc.textContent = "+" + n + " · " + value;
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

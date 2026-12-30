import type { DetailStat } from "../api/types";
import { matrixFields, type Measure } from "../api/weapon-matrix";
import { button, element, textLink } from "../dom";
import { localizeAffinity } from "../i18n";
import { entryHash } from "../router";
import { mechanicLabel } from "./entry-summary";
import { affinityTitle } from "./matrix-table";
import { modPoints } from "./mod-equipment-points";

type Group = Measure | "guard_absorption";
type Fields = Record<string, number>;
type Skill = { entity_id: string; name: string };
type Slot = { default: Skill; alternatives: { skill: Skill; ash: Skill }[] };
type Row = Record<Group, Fields> & {
  affinity: string | null;
  upgrade_level: number;
  guard_boost: number | null;
  slot_member: string | null;
};

export interface ModEquipmentData {
  dataset_id: string;
  entity_id: string;
  equipment_type: string;
  context: string;
  build_id: string;
  game_version: string;
  rows: Row[];
  slots: Record<string, Slot>;
}

export type Choose = (affinity: string, level: number) => void;
export interface ModView {
  open?: boolean;
  points?: boolean;
  related?: string;
  axis?: string;
  metric?: number;
  preview?: { member: string; affinity: string | null; ash: string };
}

export function modPanel(panel: HTMLDetailsElement, state: ModView, key: "open" | "points", remember?: () => void) {
  panel.open = state[key] === true;
  const save = (open: boolean) => {
    state[key] = open;
    remember?.();
  };
  const heading = panel.querySelector("summary")!;
  heading.onclick = () => save(!panel.open);
  panel.addEventListener("toggle", () => save(panel.open));
  return heading;
}

const fields = { ...matrixFields, guard_absorption: matrixFields.attack_power };
const groups = Object.keys(fields) as Group[];
const validSkill = (item: Skill) => item && /^er:skill:\d+$/.test(item.entity_id)
  && typeof item.name === "string" && !!item.name.trim() && item.name !== item.entity_id;

export function validRows(data: ModEquipmentData, levels: number[], affinities: string[]) {
  if (!Array.isArray(data.rows) || !data.rows.length || !data.slots) return false;
  const keys = new Set<string>();
  const members = new Set<string>();
  for (const row of data.rows) {
    if (!row || !levels.includes(row.upgrade_level)
      || (affinities.length ? !row.affinity || !affinities.includes(row.affinity) : row.affinity !== null)
      || (row.guard_boost !== null && !Number.isFinite(row.guard_boost))) return false;
    const key = JSON.stringify([row.affinity, row.upgrade_level]);
    if (keys.has(key)) return false;
    keys.add(key);
    if (row.slot_member !== null) {
      if (!/^er:weapon:\d+$/.test(row.slot_member)) return false;
      members.add(row.slot_member);
    }
    for (const group of groups) {
      if (!row[group] || typeof row[group] !== "object" || Array.isArray(row[group])) return false;
      for (const [name, value] of Object.entries(row[group])) {
        if (!fields[group].some(key => key === name) || !Number.isFinite(value)
          || (group === "requirements" && (!Number.isSafeInteger(value) || value < 0))) return false;
      }
    }
  }
  return Object.entries(data.slots).every(([id, slot]) => members.has(id) && validSkill(slot?.default)
    && Array.isArray(slot.alternatives) && slot.alternatives.every(item => validSkill(item?.skill)
      && /^er:gem:\d+$/.test(item.ash?.entity_id) && typeof item.ash.name === "string" && !!item.ash.name.trim())
    && new Set(slot.alternatives.map(item => item.ash.entity_id)).size === slot.alternatives.length);
}

function match(data: ModEquipmentData, stat: DetailStat) {
  const row = data.rows.find(row => row.upgrade_level === stat.upgrade_level && row.affinity === (stat.affinity ?? null));
  if (!row || (row.guard_boost !== null && row.guard_boost !== stat.guard_boost)) return;
  for (const group of groups) {
    const values = stat[group];
    for (const [name, value] of Object.entries(row[group])) {
      if (!values || Array.isArray(values) || values[name] !== value) return;
    }
  }
  return row;
}

interface Metric {
  label: string;
  read: (row: Row) => number | null | undefined;
  fractionalAttack?: boolean;
  unit?: string;
  lower?: boolean;
}

function hasValues(metric: Metric, rows: Row[]) {
  return rows.some(row => (metric.read(row) ?? 0) !== 0);
}

function metrics(data: ModEquipmentData) {
  const list: Metric[] = [];
  const groupNames = {
    attack_power: "基础攻击", requirements: "需求", scaling_coefficients: "补正系数",
    guard_absorption: "防御减伤", status_buildup: "累积",
  };
  if (data.equipment_type === "shield") list.push({ label: "防御强度", read: row => row.guard_boost });
  for (const group of groups) {
    for (const key of fields[group]) {
      list.push({
        label: (mechanicLabel(key) ?? key) + groupNames[group],
        fractionalAttack: group === "attack_power" && data.rows.some(row => !Number.isInteger(row[group][key] ?? 0)),
        read: row => row[group][key], lower: group === "requirements", unit: group === "guard_absorption" ? "%" : "",
      });
    }
  }
  return list.filter(metric => hasValues(metric, data.rows));
}

function link(skill: Skill) {
  return textLink(entryHash(skill.entity_id), skill.name);
}

export function modTable(
  host: HTMLElement, data: ModEquipmentData, scope: string, choose: Choose,
  state: ModView = {}, remember?: () => void,
) {
  const root = element("div", "mod-table");
  const controls = element("div", "mod-table__controls");
  const axis = element("select", "text-select");
  const byAffinity = new Set(data.rows.map(row => row.affinity)).size > 1;
  const byLevel = new Set(data.rows.map(row => row.upgrade_level)).size > 1;
  if (byAffinity) axis.add(new Option("同级看质变", "affinity"));
  if (byLevel) axis.add(new Option("同质变看强化", "level"));
  axis.setAttribute("aria-label", "对照方式");
  if (byLevel && state.axis === "level") axis.value = "level";
  if (byAffinity && byLevel) controls.append(axis);
  const target = element("select", "text-select");
  target.setAttribute("aria-label", "对照项目");
  const options = metrics(data);
  options.forEach((metric, i) => target.add(new Option(metric.label, String(i))));
  if (state.metric !== undefined && Number.isInteger(state.metric) && options[state.metric]) target.selectedIndex = state.metric;
  else delete state.metric;
  controls.append(target);
  const slot = element("div", "mod-table__slot");
  const scroll = element("div", "mod-table__scroll");
  const notice = element("small", "muted");
  const points = modPoints(scope, data.rows.map(row => row.requirements), render);
  if (points) {
    modPanel(points.root, state, "points", remember);
    root.append(points.root);
  }
  root.append(slot, controls, scroll, notice);
  host.replaceChildren(root);
  let current: Row | undefined;
  const slotOf = (row: Row) => row.slot_member ? data.slots[row.slot_member] : undefined;
  const label = (row: Row) => [row.affinity && affinityTitle(row.affinity, row.scaling_coefficients),
    "+" + row.upgrade_level].filter(Boolean).join(" ");

  function renderSlot(row: Row) {
    slot.replaceChildren();
    const active = slotOf(row);
    const preview = state.preview;
    if (preview && (preview.member !== row.slot_member || preview.affinity !== row.affinity
      || !active?.alternatives.some(item => item.ash.entity_id === preview.ash))) {
      delete state.preview;
      remember?.();
    }
    if (!active || !row.slot_member) {
      if (Object.keys(data.slots).length) slot.append(element("small", "muted", "当前质变的战技未收录"));
      return;
    }
    const member = row.slot_member;
    slot.append("自带 ", link(active.default));
    if (!active.alternatives.length) return;
    const choices = element("select");
    choices.setAttribute("aria-label", "查看可换战灰");
    choices.add(new Option("可换战灰", ""));
    for (const { ash } of active.alternatives) choices.add(new Option(ash.name, ash.entity_id));
    const view = element("span");
    function reveal() {
      const picked = active?.alternatives.find(item => item.ash.entity_id === choices.value);
      view.replaceChildren();
      state.preview = picked ? { member, affinity: row.affinity, ash: picked.ash.entity_id } : undefined;
      if (picked) view.append(textLink(entryHash(picked.ash.entity_id), "战灰详情"), " · 战技 ", link(picked.skill),
        element("small", "muted", "质变兼容性未知"));
    }
    if (state.preview) choices.value = state.preview.ash;
    choices.onchange = () => { reveal(); remember?.(); };
    reveal();
    slot.append(choices, view);
  }

  function render(align = false, keepFocus = false) {
    if (!current) return;
    const selected = current;
    const affinity = axis.value === "affinity";
    const subset = data.rows.filter(row => affinity ? row.upgrade_level === selected.upgrade_level
      : row.affinity === selected.affinity);
    if (state.metric === undefined) target.selectedIndex = Math.max(0, options.findIndex(item => hasValues(item, subset)));
    const metric = options[target.selectedIndex];
    const atEnd = scroll.scrollTop > 0 && Math.abs(scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight) < 1;
    points?.update(selected.requirements);
    scroll.replaceChildren();
    controls.hidden = notice.hidden = scroll.hidden = !metric || (!byLevel && !byAffinity);
    if (!metric || controls.hidden) return;
    const score = points?.score(selected.requirements);
    const varyingSkill = affinity && new Set(subset.map(row => slotOf(row)?.default.entity_id).filter(Boolean)).size > 1;
    const table = element("table");
    const heading = table.createTHead().insertRow();
    const baseline = metric.read(selected);
    const headingLabels = [affinity ? "质变" : "强化", metric.label, "变化"];
    if (score?.entered) headingLabels.push("需求");
    if (varyingSkill) headingLabels.push("自带战技");
    for (const text of headingLabels) {
      const th = element("th", undefined, text);
      if (text === "变化" && metric.unit) th.append(element("small", "", "百分点"));
      th.scope = "col";
      heading.append(th);
    }
    const body = table.createTBody();
    const display = (n: number) => String(Number(n.toFixed(5)));
    if (affinity) subset.sort((a, b) => {
      const x = metric.read(a), y = metric.read(b);
      if (x == null || y == null) return Number(x == null) - Number(y == null);
      return metric.lower ? x - y : y - x;
    });
    for (const row of subset) {
      const tr = body.insertRow();
      const th = element("th");
      th.scope = "row";
      const name = affinity && row.affinity ? localizeAffinity(row.affinity) : "+" + row.upgrade_level;
      const pick = button(name, () => choose(row.affinity ?? "", row.upgrade_level), "text-link");
      pick.setAttribute("aria-pressed", String(row === selected));
      pick.setAttribute("aria-label", "查看" + label(row));
      th.append(pick);
      tr.append(th);
      const value = metric.read(row);
      const unit = metric.unit ?? "";
      tr.insertCell().textContent = value == null ? "—" : display(value) + unit;
      const diff = value == null || baseline == null ? null : Number((value - baseline).toFixed(5));
      const delta = tr.insertCell();
      delta.textContent = row === selected ? "当前" : diff === null ? "—" : (diff > 0 ? "+" : "") + display(diff);
      if (score?.entered && points) {
        const { gap, complete } = points.score(row.requirements);
        tr.insertCell().textContent = gap ? (complete ? "差 " : "至少差 ") + gap : complete ? "满足" : "待补";
      }
      if (varyingSkill) {
        const skill = slotOf(row);
        const cell = tr.insertCell();
        if (skill) cell.append(link(skill.default));
        else cell.textContent = "—";
      }
    }
    scroll.append(table);
    if (atEnd) scroll.scrollTop = scroll.scrollHeight;
    const pick = align && scroll.querySelector<HTMLElement>('button[aria-pressed="true"]');
    if (pick) {
      const dy = pick.getBoundingClientRect().top - scroll.getBoundingClientRect().top;
      const inset = table.tHead!.offsetHeight + 4;
      if (dy < inset || dy + pick.offsetHeight > scroll.clientHeight) scroll.scrollTop += dy - inset;
      if (keepFocus) pick.focus({ preventScroll: true });
    }
    notice.textContent = "与 " + label(selected) + " 相比 · 不含角色加成"
      + (metric.fractionalAttack ? "。表中保留小数，详情向下取整。" : "");
  }

  axis.onchange = target.onchange = event => {
    if (event.target === target) state.metric = target.selectedIndex;
    else state.axis = axis.value;
    remember?.();
    render(true);
  };
  return (stat: DetailStat) => {
    const keepFocus = scroll.contains(document.activeElement);
    const previous = current;
    current = match(data, stat);
    if (!current) return;
    if (!previous || previous.slot_member !== current.slot_member || previous.affinity !== current.affinity) renderSlot(current);
    render(true, keepFocus);
    return { slot: slotOf(current) };
  };
}

import type { DetailStat } from "../api/types";
import { matrixFields, type Measure } from "../api/weapon-matrix";
import { button, element, textLink } from "../dom";
import { localizeAffinity } from "../i18n";
import { entryHash } from "../router";
import { mechanicLabel } from "./entry-summary";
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
  unit?: string;
  lower?: boolean;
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
        read: row => row[group][key], lower: group === "requirements", unit: group === "guard_absorption" ? "%" : "",
      });
    }
  }
  return list.filter(metric => data.rows.some(row => {
    const value = metric.read(row);
    return value != null && value !== 0;
  }));
}

function link(skill: Skill) {
  return textLink(entryHash(skill.entity_id), skill.name);
}

export function modTable(host: HTMLElement, data: ModEquipmentData, scope: string, choose: Choose) {
  const root = element("div", "mod-table");
  const controls = element("div", "mod-table__controls");
  const axis = element("select");
  const byAffinity = new Set(data.rows.map(row => row.affinity)).size > 1;
  const byLevel = new Set(data.rows.map(row => row.upgrade_level)).size > 1;
  if (byAffinity) axis.add(new Option("同级看质变", "affinity"));
  if (byLevel) axis.add(new Option("同质变看强化", "level"));
  axis.setAttribute("aria-label", "对照方式");
  if (byAffinity && byLevel) controls.append(axis);
  const target = element("select");
  target.setAttribute("aria-label", "对照项目");
  const options = metrics(data);
  options.forEach((metric, i) => target.add(new Option(metric.label, String(i))));
  controls.append(target);
  const slot = element("div", "mod-table__slot");
  const scroll = element("div", "mod-table__scroll");
  const notice = element("small", "muted");
  const points = modPoints(scope, data.rows.map(row => row.requirements), render);
  if (points) root.append(points.root);
  root.append(slot, controls, scroll, notice);
  host.replaceChildren(root);
  let current: Row | undefined;
  let preview: { member: string; affinity: string | null; ash: string } | undefined;
  const slotOf = (row: Row) => row.slot_member ? data.slots[row.slot_member] : undefined;
  const label = (row: Row) => [row.affinity && localizeAffinity(row.affinity), "+" + row.upgrade_level].filter(Boolean).join(" ");

  function renderSlot(row: Row) {
    slot.replaceChildren();
    const active = slotOf(row);
    if (!active || !row.slot_member) {
      preview = undefined;
      return;
    }
    const member = row.slot_member;
    if (!preview || preview.member !== member || preview.affinity !== row.affinity) preview = undefined;
    slot.append("自带 ", link(active.default));
    if (!active.alternatives.length) return;
    const choices = element("select");
    choices.setAttribute("aria-label", "查看可换战灰");
    choices.add(new Option("可换战灰 · " + active.alternatives.length, ""));
    for (const { ash } of active.alternatives) choices.add(new Option(ash.name, ash.entity_id));
    const view = element("span");
    function reveal() {
      const picked = active?.alternatives.find(item => item.ash.entity_id === choices.value);
      view.replaceChildren();
      preview = picked ? { member, affinity: row.affinity, ash: picked.ash.entity_id } : undefined;
      if (picked) view.append(link(picked.ash), " → ", link(picked.skill), " · 保留质变的条件须另查");
    }
    if (preview) choices.value = preview.ash;
    choices.onchange = reveal;
    reveal();
    slot.append(choices, view);
  }

  function render() {
    if (!current) return;
    const selected = current;
    const affinity = axis.value === "affinity";
    const metric = options[target.selectedIndex];
    const subset = data.rows.filter(row => affinity ? row.upgrade_level === selected.upgrade_level
      : row.affinity === selected.affinity);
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
    if (score?.entered) headingLabels.push("属性");
    if (varyingSkill) headingLabels.push("自带战技");
    for (const text of headingLabels) {
      const th = element("th", undefined, text);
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
      delta.textContent = row === selected ? "当前" : diff === null ? "—"
        : (diff > 0 ? "+" : "") + display(diff) + (unit ? " 个百分点" : "");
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
    notice.textContent = "与 " + label(selected) + " 相比 · 保留原始小数，不计角色加成";
  }

  axis.onchange = target.onchange = () => { render(); scroll.scrollTop = 0; };
  return (stat: DetailStat) => {
    const keepFocus = scroll.contains(document.activeElement);
    current = match(data, stat);
    if (!current) return;
    renderSlot(current);
    render();
    const selected = scroll.querySelector<HTMLElement>('button[aria-pressed="true"]');
    if (selected && keepFocus) selected.focus({ preventScroll: true });
    if (selected) {
      const dy = selected.getBoundingClientRect().top - scroll.getBoundingClientRect().top;
      if (dy < 38 || dy + selected.offsetHeight > scroll.clientHeight) scroll.scrollTop += dy - 40;
    }
    return { slot: slotOf(current) };
  };
}

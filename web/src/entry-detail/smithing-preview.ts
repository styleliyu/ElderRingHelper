import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { guardFields, matchesMatrix, type MatrixRow, type WeaponMatrix } from "../api/weapon-matrix";
import { element as el } from "../dom";
import { affinityTitle, fieldName } from "./matrix-table";
import { currentConfig } from "./mechanic-configuration";
import "./smithing-preview.css";

function section(title: string, from: MatrixRow, to: MatrixRow) {
  const body = el("tbody");
  const heading = body.insertRow();
  for (const label of [title, "+" + from.upgrade_level, "+" + to.upgrade_level, "变化"]) {
    const header = el("th", "", label);
    header.scope = "col";
    heading.append(header);
  }
  return body;
}

function change(body: HTMLTableSectionElement, name: string, start: number, end: number, unit = "") {
  const row = body.insertRow();
  const label = el("th", "", name);
  label.scope = "row";
  row.append(label);
  row.insertCell().textContent = String(start) + unit;
  row.insertCell().textContent = String(end) + unit;
  const difference = Number((end - start).toFixed(5));
  const delta = row.insertCell();
  delta.textContent = (difference > 0 ? "+" : "") + difference;
  if (difference > 0) delta.className = "matrix-up";
  if (difference < 0) delta.className = "matrix-down";
  if (!difference) row.className = "muted";
  return row;
}

const defenses = ["guard_boost", ...guardFields] as const;
type Defense = typeof defenses[number];

function guardValue(row: MatrixRow | DetailStat, field: Defense) {
  const group = field === "guard_boost" ? "guard_boost" : "guard_absorption";
  const value = field === "guard_boost" ? row.guard_boost : row.guard_absorption?.[field];
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0
      || row.not_applicable_fields?.some(key => key === group || key === group + "." + field)) return;
  return value;
}

function shieldComparison(
  stat: DetailStat, current: MatrixRow, from: MatrixRow, to: MatrixRow, at: (level: number) => MatrixRow | undefined,
) {
  const fields = defenses.filter(key => guardValue(current, key) != null);
  if (!fields.length || fields.some(key => {
    const shown = guardValue(stat, key);
    return shown == null || Math.abs(shown - guardValue(current, key)!) > 1e-7;
  })) return;
  const table = el("table", "smithing-preview");
  table.createCaption().textContent = affinityTitle(from.affinity) + " · 减伤率变化按百分点计";
  const body = section("格挡", from, to);
  const between = (before: MatrixRow, after: MatrixRow) => fields.flatMap(field => {
    const a = guardValue(before, field), b = guardValue(after, field);
    if (a == null || b == null) return [];
    const label = field === "guard_boost" ? "防御强度" : fieldName(field);
    return [{ field, label, start: Number(a.toFixed(5)), end: Number(b.toFixed(5)) }];
  });
  for (const { field, label, start, end } of between(from, to)) {
    change(body, label, start, end, field === "guard_boost" ? "" : "%");
  }
  if (body.rows.length === 1) return;
  table.append(body);
  const content = document.createDocumentFragment();
  content.append(table);
  if (to.upgrade_level - from.upgrade_level <= 1) return content;
  const steps = el("ol");
  steps.setAttribute("aria-label", "格挡数值有变化的等级");
  for (let level = from.upgrade_level + 1; level <= to.upgrade_level; level++) {
    const before = at(level - 1), after = at(level);
    if (!before || !after) continue;
    const values = between(before, after);
    const lines = values.flatMap(({ field, label, start, end }) => {
      if (start === end) return [];
      const diff = Number((end - start).toFixed(5));
      return [label + (diff > 0 ? " +" : " ") + diff + (field === "guard_boost" ? " 点" : " 个百分点")];
    });
    if (!lines.length) continue;
    const row = el("li");
    row.append(el("span", "", "+" + level), el("span", "", lines.join("、")));
    steps.append(row);
  }
  if (steps.childElementCount) content.append(steps);
  return content;
}

export function smithingPreview(api: ApiClient, id: string, build: string) {
  let matrix: WeaponMatrix | undefined;
  return async (stat: DetailStat, start: number, end: number, signal: AbortSignal) => {
    const config = currentConfig(id, stat);
    const active = () => !signal.aborted && api.datasetId === "eldenring";
    if (!active() || !build || !config || stat.projection_version !== "p10-equipment-v1") return;
    if (!matrix) {
      const data = await api.weaponMatrix(id, build, "1.17.1", signal);
      if (!active() || !matchesMatrix(data, "eldenring", id, build, "1.17.1")
        || data.equipment_type !== "shield" || !data.rows.length) return;
      matrix = data;
    }
    const { rows } = matrix;
    const at = (level: number) => rows.find(row => row.affinity === config.affinity
      && row.upgrade_level === level && row.member_id === id && row.applicability === "recorded");
    const from = at(start), to = at(end), current = at(config.level);
    if (current && from && to) return shieldComparison(stat, current, from, to, at);
  };
}

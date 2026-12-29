import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { guardFields, matchesMatrix, matrixFields, type MatrixRow, type WeaponMatrix } from "../api/weapon-matrix";
import { element as el } from "../dom";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";
import { affinityTitle, fieldName } from "./matrix-table";
import { currentConfig } from "./mechanic-configuration";
import { smithingAttack } from "./smithing-attack";
import "./smithing-preview.css";

type Measure = "attack_power" | "status_buildup";

function displayed(row: MatrixRow, stat: DetailStat, group: Measure, field: string) {
  const value = row[group][field];
  if (value == null) return;
  if (row.upgrade_level === stat.upgrade_level) {
    const article = stat[group]?.[field];
    if (stat.not_applicable_fields?.some(key => key === group || key === group + "." + field)
      || (article != null && (typeof article !== "number" || !Number.isFinite(article)
        || Math.abs(article - value) > 1e-7))) return;
  }
  return group === "attack_power" ? floorDisplayedStat(value) : Number(value.toFixed(3));
}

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

function comparison(stat: DetailStat, from: MatrixRow, to: MatrixRow) {
  const table = el("table", "smithing-preview");
  table.createCaption().textContent = affinityTitle(from.affinity) + " · 不含属性补正和附魔";
  for (const group of ["attack_power", "status_buildup"] as const) {
    const body = section(group === "attack_power" ? "基础攻击力" : "异常累积", from, to);
    for (const field of matrixFields[group]) {
      const start = displayed(from, stat, group, field);
      const end = displayed(to, stat, group, field);
      if (start == null || end == null || (group === "status_buildup" && !start && !end)) continue;
      change(body, fieldName(field), start, end);
    }
    if (body.rows.length > 1) table.append(body);
  }
  return table.tBodies.length ? table : undefined;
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
  showSteps?: (changes: ReadonlyMap<number, string>) => void,
) {
  const fields = defenses.filter(key => guardValue(current, key) != null);
  if (!fields.length || fields.some(key => {
    const shown = guardValue(stat, key);
    return shown == null || Math.abs(shown - guardValue(current, key)!) > 1e-7;
  })) return;
  const table = el("table", "smithing-preview");
  table.createCaption().textContent = affinityTitle(from.affinity) + " · 减伤率变化按百分点计";
  const body = section("格挡", from, to);
  const changes = new Map<number, string>();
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
  if (!showSteps) return table;
  for (let level = from.upgrade_level + 1; level <= to.upgrade_level; level++) {
    const before = at(level - 1), after = at(level);
    if (!before || !after) continue;
    const values = between(before, after);
    const lines = values.flatMap(({ field, label, start, end }) => {
      if (start === end) return [];
      const diff = Number((end - start).toFixed(5));
      return [label + (diff > 0 ? " +" : " ") + diff + (field === "guard_boost" ? " 点" : " 个百分点")];
    });
    if (lines.length) changes.set(level, lines.join("、"));
    else if (values.length === defenses.length) changes.set(level, "格挡数值不变");
  }
  if (changes.size) showSteps(changes);
  return table;
}

export function smithingPreview(api: ApiClient, id: string, build: string, shield = false) {
  let matrix: WeaponMatrix | undefined;
  let points: PlayerStats | null = null;
  let useBothHands = false;
  let redraw: (() => void) | undefined;
  function setPlayer(values?: PlayerStats | null, twoHanded = false) {
    if (shield) return;
    points = values && Object.keys(values).length ? values : null;
    useBothHands = twoHanded;
    redraw?.();
  }
  async function preview(stat: DetailStat, start: number, end: number, signal: AbortSignal,
    showSteps?: (changes: ReadonlyMap<number, string>) => void) {
    const config = currentConfig(id, stat);
    const active = () => !signal.aborted && api.datasetId === "eldenring";
    if (!active() || !build || !config || stat.projection_version !== "p10-equipment-v1") return;
    if (!matrix) {
      const data = await api.weaponMatrix(id, build, "1.17.1", signal);
      if (!active() || !matchesMatrix(data, "eldenring", id, build, "1.17.1")
        || data.equipment_type !== (shield ? "shield" : "weapon") || !data.rows.length) return;
      matrix = data;
    }
    const { rows } = matrix;
    const at = (level: number) => rows.find(row => row.affinity === config.affinity
      && row.upgrade_level === level && row.member_id === id && row.applicability === "recorded");
    const from = at(start), to = at(end), current = at(config.level);
    if (!from || !to) return;
    if (shield) return current && shieldComparison(stat, current, from, to, at, showSteps);
    const table = comparison(stat, from, to);
    if (!table || !current) return table;

    const caption = table.createCaption();
    const original = caption.textContent;
    let adjusted: HTMLTableSectionElement | undefined;
    let estimate: Awaited<ReturnType<typeof smithingAttack>>;
    let requested = false;
    const render = () => {
      if (!active()) return;
      adjusted?.remove();
      caption.textContent = original;
      if (!points) return;
      if (!requested) {
        requested = true;
        void smithingAttack(api, build, stat, current, from, to, signal).then(calculate => {
          if (!calculate || !active()) return;
          estimate = calculate;
          render();
        }).catch(() => undefined);
        return;
      }
      const attack = estimate?.(points, useBothHands);
      if (!attack) return;
      const grip = useBothHands ? "双手共持" : "单手";
      adjusted = section(grip + "攻击力", from, to);
      change(adjusted, "合计", attack.before, attack.after).classList.add("smithing-preview__total");
      for (const row of attack.rows) {
        if (row.start || row.end) change(adjusted, fieldName(row.field), row.start, row.end);
      }
      caption.textContent = affinityTitle(from.affinity) + " · " + grip + "估算含属性补正，未计附魔和敌方防御";
      caption.after(adjusted);
    };
    redraw = render;
    signal.addEventListener("abort", () => { if (redraw === render) redraw = undefined; }, { once: true });
    render();
    return table;
  }
  return Object.assign(preview, { setPlayer });
}

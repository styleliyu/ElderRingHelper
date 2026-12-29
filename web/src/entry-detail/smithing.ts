import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { button, element as el, textLink } from "../dom";
import type { PlayerStats } from "../player-stats";
import { entryHash } from "../router";
import { currentConfig } from "./mechanic-configuration";
import { smithingPreview } from "./smithing-preview";
import { smithingStock } from "./smithing-stock";

export interface Smithing {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  context?: string;
  equipment_type?: "weapon" | "shield" | null;
  game_version: string | null;
  availability: string;
  affinity: string;
  from_level: number;
  to_level: number | null;
  max_level: number | null;
  runes: number | null;
  materials: { id: string; name: string; quantity: number }[];
  steps: { level: number; material_id: string; quantity: number; runes: number | null }[];
}

function cost(value: number | null) {
  return value == null ? "费用待确认" : value.toLocaleString("zh-CN") + " 卢恩";
}

function showCosts(data: Smithing, host: HTMLElement) {
  const materials = el("ul");
  for (const item of data.materials) {
    const row = el("li");
    row.append(textLink(entryHash(item.id), item.name), el("strong", "", "× " + item.quantity));
    materials.append(row);
  }
  host.replaceChildren(materials, el("strong", "", "强化费　" + cost(data.runes)));
}

function showSteps(steps: HTMLDetailsElement, data?: Smithing, changes?: ReadonlyMap<number, string>) {
  const heading = changes ? data ? "逐级用料与格挡变化" : "逐级格挡变化" : "逐级用料";
  const rows = el("ol");
  if (data && Array.isArray(data.steps)) {
    for (const step of data.steps) {
      const material = data.materials.find(item => item.id === step?.material_id);
      if (!material) continue;
      const row = el("li");
      const label = el("span", "", "+" + step.level + "　" + material.name + " × " + step.quantity);
      const guard = changes?.get(step.level);
      if (guard) label.append(el("br"), el("small", "muted", guard));
      row.append(label, el("span", "muted", cost(step.runes)));
      rows.append(row);
    }
  } else if (changes) {
    for (const [level, guard] of changes) {
      const row = el("li");
      row.append(el("span", "", "+" + level), el("span", "", guard));
      rows.append(row);
    }
  }
  const label = steps.querySelector("summary") ?? el("summary", "text-link");
  label.textContent = heading;
  if (!label.parentNode) steps.append(label);
  const previous = steps.querySelector("ol");
  if (previous) previous.replaceWith(rows);
  else steps.append(rows);
  steps.hidden = !rows.childElementCount;
}

export function smithingPlanner(panel: HTMLElement, api: ApiClient, id: string, build: string, levels: number[],
    initial: DetailStat, signal: AbortSignal, readPoints?: () => PlayerStats | null | undefined, shield = false) {
  const max = Math.max(...levels);
  const preview = smithingPreview(api, id, build, shield);
  if (!shield) preview.setPlayer(readPoints?.());
  const stock = smithingStock(signal);
  const area = el("details", "workshop-extra smithing");
  const summary = el("summary", "", shield ? "强化用料与格挡变化" : "强化用料");
  const range = el("div", "smithing__range");
  const result = el("div");
  result.setAttribute("aria-live", "polite");
  function level(label: string) {
    const input = el("input");
    input.type = "number";
    input.inputMode = "numeric";
    input.min = "0";
    input.max = String(max);
    input.setAttribute("aria-label", label);
    input.oninput = refresh;
    return input;
  }
  const from = level("起始强化等级");
  const to = level("目标强化等级");
  const full = button("升满", () => { to.value = String(max); refresh(); }, "text-link");
  range.append("从 +", from, "到 +", to, full);
  area.append(summary, range, result);
  (panel.querySelector(".workshop-plans") ?? panel.querySelector(".workshop-attributes")
    ?? panel.querySelector(".stat-toolbar"))!.after(area);
  let pending: AbortController | undefined;
  let current = initial;
  function reset(stat: DetailStat) {
    current = stat;
    const value = stat.upgrade_level ?? 0;
    from.value = String(value < max ? value : 0);
    to.value = String(max);
    refresh();
  }
  function refresh() {
    pending?.abort();
    result.replaceChildren();
    if (!area.open || signal.aborted || api.datasetId !== "eldenring") return;
    const start = from.valueAsNumber, end = to.valueAsNumber;
    const stat = current;
    const affinity = stat.affinity;
    if (shield && (!build || stat.projection_version !== "p10-equipment-v1" || !currentConfig(id, stat))) {
      result.textContent = "当前盾牌的强化档位尚未确认。";
      return;
    }
    if (!affinity || !levels.includes(start) || !levels.includes(end) || end <= start) {
      result.textContent = end <= start ? "目标等级要高于起始等级。" : "可选等级为 +0 至 +" + max;
      return;
    }
    const controller = pending = new AbortController();
    const active = () => area.open && !controller.signal.aborted && !signal.aborted && api.datasetId === "eldenring";
    result.textContent = "正在读取用料…";
    void api.smithing(id, affinity, start, end, controller.signal).then(data => {
      if (!active()) return;
      const noSchedule = shield && data.availability === "no_data" && data.game_version === null;
      if (data.dataset_id !== "eldenring" || data.entity_id !== id || data.build_id !== build
        || (shield ? data.equipment_type !== "shield" || data.context !== "shared" : data.equipment_type === "shield")
        || data.affinity !== affinity || data.from_level !== start || data.to_level !== end
        || (!noSchedule && (data.availability !== "available" || data.game_version !== stat.game_version
          || data.max_level !== max || !data.materials.length))) {
        result.textContent = "当前配置暂无强化用料。";
        return;
      }
      if (noSchedule) result.textContent = "当前质变的强化用料尚未确认。";
      else showCosts(data, result);
      const steps = end - start > 1 ? el("details") : undefined;
      if (steps) {
        steps.hidden = true;
        if (!noSchedule) showSteps(steps, data);
        result.append(steps);
      }
      if (!noSchedule) result.append(stock(data, controller.signal));
      const showChanges = shield && steps ? (changes: ReadonlyMap<number, string>) => {
        if (active()) showSteps(steps, noSchedule ? undefined : data, changes);
      } : undefined;
      // A missing matrix must leave the verified material list and fees intact.
      void preview(stat, start, end, controller.signal, showChanges).then(table => {
        if (table && active()) result.append(table);
      }, () => undefined);
    }).catch(() => {
      if (active()) result.replaceChildren("读取用料失败。", button("重试", refresh, "text-link"));
    });
  }
  reset(initial);
  area.ontoggle = refresh;
  signal.addEventListener("abort", () => pending?.abort(), { once: true });
  function update(stat: DetailStat) {
    if (stat.upgrade_level !== current.upgrade_level) reset(stat);
    else { current = stat; refresh(); }
  }
  return Object.assign(update, { setPlayer: preview.setPlayer });
}

import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { button, element as el } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { smithingPreview } from "./smithing-preview";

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

export function smithingPlanner(panel: HTMLElement, api: ApiClient, id: string, build: string, levels: number[],
    initial: DetailStat, signal: AbortSignal, views?: PanelHistory) {
  const max = Math.max(...levels);
  const preview = smithingPreview(api, id, build);
  const area = el("details", "workshop-extra smithing");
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
  range.append("从 +", from, "到 +", to, button("升满", () => { to.value = String(max); refresh(); }, "text-link"));
  area.append(el("summary", "", "逐级格挡变化"), range, result);
  (panel.querySelector(".workshop-attributes") ?? panel.querySelector(".stat-toolbar"))!.after(area);
  let pending: AbortController | undefined;
  let current: DetailStat;
  async function refresh() {
    pending?.abort();
    if (signal.aborted || api.datasetId !== "eldenring") return;
    if (area.open || views?.read("workshopGuard")) {
      views?.write("workshopGuard", { level: current.upgrade_level ?? 0, open: area.open, from: from.value, to: to.value });
    }
    if (!area.open) return;
    const start = from.valueAsNumber, end = to.valueAsNumber;
    if (!levels.includes(start) || !levels.includes(end) || end <= start) {
      result.textContent = end <= start ? "目标等级要高于起始等级。" : "可选等级为 +0 至 +" + max;
      return;
    }
    const controller = pending = new AbortController();
    const active = () => area.open && !controller.signal.aborted && !signal.aborted && api.datasetId === "eldenring";
    result.textContent = "正在读取格挡数据…";
    try {
      const content = await preview(current, start, end, controller.signal);
      if (active()) result.replaceChildren(content ?? "暂无这段等级的格挡数据。");
    } catch {
      if (active()) result.replaceChildren("读取失败。", button("重试", () => {
        to.focus();
        void refresh();
      }, "text-link"));
    }
  }
  function update(stat: DetailStat) {
    if (!current || stat.upgrade_level !== current.upgrade_level) {
      const value = stat.upgrade_level ?? 0;
      from.value = String(value < max ? value : 0);
      to.value = String(max);
    }
    current = stat;
    void refresh();
  }
  const prior = views?.read("workshopGuard");
  if (prior && prior.level === initial.upgrade_level) {
    current = initial;
    from.value = prior.from;
    to.value = prior.to;
    area.open = prior.open === true;
  } else update(initial);
  area.ontoggle = refresh;
  signal.addEventListener("abort", () => pending?.abort(), { once: true });
  return update;
}

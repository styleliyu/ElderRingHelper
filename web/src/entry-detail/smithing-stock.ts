import { element as el } from "../dom";
import type { Smithing } from "./smithing";
import "./smithing-stock.css";

const format = (amount: number) => amount.toLocaleString("zh-CN");
const positive = (amount: number) => Number.isSafeInteger(amount) && amount > 0;

function schedule(data: Smithing) {
  const start = data.from_level, end = data.to_level;
  if (end == null || !Number.isSafeInteger(start) || start < 0 || !positive(end) || start >= end) return;
  const materials = new Map(data.materials.map(item => [item.id, item]));
  if (materials.size !== data.materials.length || data.materials.some(item =>
    typeof item.id !== "string" || !item.id.trim() || typeof item.name !== "string"
    || !item.name.trim() || !positive(item.quantity))) return;

  const byLevel = new Map<number, Smithing["steps"][number]>();
  const totals = new Map<string, number>();
  for (const step of Array.isArray(data.steps) ? data.steps : []) {
    if (!step || !positive(step.level) || step.level <= start || step.level > end || byLevel.has(step.level)
        || !materials.has(step.material_id) || !positive(step.quantity)) return;
    const total = (totals.get(step.material_id) ?? 0) + step.quantity;
    if (total > materials.get(step.material_id)!.quantity) return;
    totals.set(step.material_id, total);
    byLevel.set(step.level, step);
  }
  const complete = byLevel.size === end - start;
  if (complete && data.materials.some(item => totals.get(item.id) !== item.quantity)) return;

  const steps: Smithing["steps"] = [];
  let fees = 0;
  let unknown: number | undefined;
  for (let level = start + 1; level <= end; level++) {
    const step = byLevel.get(level);
    if (!step) break;
    const cost = step.runes;
    const runes = cost != null && Number.isSafeInteger(cost) && cost >= 0 ? cost : null;
    if (runes == null) unknown ??= level;
    else fees += runes;
    steps.push({ ...step, runes });
  }
  const conflict = complete && unknown === undefined && (!Number.isSafeInteger(fees) || data.runes !== fees);
  const totalFee = complete && unknown === undefined && !conflict ? fees : undefined;
  return { start, end, materials, steps, unknown, conflict, totalFee };
}

type Schedule = NonNullable<ReturnType<typeof schedule>>;

function reach(plan: Schedule, stock: Map<string, number>, budget?: number) {
  let level = plan.start;
  for (const step of plan.steps) {
    const item = plan.materials.get(step.material_id)!;
    const left = stock.get(item.id)! - step.quantity;
    const missing = [];
    if (left < 0) missing.push(item.name + " × " + format(-left));
    const unpriced = budget !== undefined && step.runes == null;
    if (budget !== undefined && step.runes != null && budget < step.runes) {
      missing.push(format(step.runes - budget) + " 卢恩");
    }
    if (missing.length || unpriced) {
      const reason = missing.length ? "还缺 " + missing.join("、") : "材料已够";
      return {
        level, uncertain: unpriced && !missing.length,
        next: `升至 +${step.level} ${reason}${unpriced ? "，强化费待确认" : ""}。`,
      };
    }
    stock.set(item.id, left);
    if (budget !== undefined && step.runes != null) budget -= step.runes;
    level = step.level;
  }
  const uncertain = level < plan.end;
  return { level, uncertain, next: uncertain ? `缺少 +${level + 1} 的逐级用料，无法继续推算。` : "" };
}

interface Draft {
  stones: Map<string, string>;
  runes: string;
}

function inputRow(body: HTMLTableSectionElement, name: string, value: string, optional = false) {
  const row = body.insertRow();
  const title = el("th", "", name);
  title.scope = "row";
  row.append(title);
  const input = el("input");
  input.type = "number";
  input.inputMode = "numeric";
  input.autocomplete = "off";
  input.min = "0";
  input.step = "1";
  input.placeholder = optional ? "只看材料" : "0";
  input.ariaLabel = "已有" + name + (optional ? "" : "数量");
  input.value = value;
  row.insertCell().append(input);
  return { input, gap: row.insertCell() };
}

function fill(host: HTMLElement, data: Smithing, draft: Draft, signal: AbortSignal) {
  const plan = schedule(data);
  if (!plan) {
    host.append(el("p", "muted", "逐级材料缺失或与合计不符，暂时无法核对库存。"));
    return;
  }
  const table = el("table");
  const header = table.createTHead().insertRow();
  for (const name of ["材料与费用", "已有", `到 +${plan.end} 还缺`]) {
    const title = el("th", "", name);
    title.scope = "col";
    header.append(title);
  }
  const body = table.createTBody();
  const rows = data.materials.map(item => ({
    item, ...inputRow(body, item.name, draft.stones.get(item.id) ?? ""),
  }));
  const wallet = inputRow(body, "卢恩", draft.runes, true);
  wallet.input.disabled = plan.conflict;
  const status = el("div", "smithing-stock__status");
  status.role = "status";
  status.setAttribute("aria-atomic", "true");
  host.append(el("p", "muted", "锻造石留空按 0 块算，卢恩留空只看材料。仅计强化费，输入仅本页有效。"), table, status);
  if (plan.conflict) host.append(el("p", "muted", "逐级费用与合计不符，仅按材料试算。"));
  else if (plan.unknown != null) {
    host.append(el("p", "muted", `+${plan.unknown} 强化费待确认，计入卢恩时只能核对到前一级。`));
  }
  if (plan.steps.length < plan.end - plan.start) {
    host.append(el("p", "muted", "逐级用料不全，目标材料缺口仅按合计计算。"));
  }

  const update = () => {
    const stock = new Map<string, number>();
    let invalid = false;
    for (const { input, gap } of [...rows, wallet]) {
      const valid = input.disabled || (!input.validity.badInput && /^\d*$/.test(input.value)
        && Number.isSafeInteger(Number(input.value)));
      input.setAttribute("aria-invalid", String(!valid));
      if (!valid) invalid = true;
      gap.textContent = "—";
    }
    for (const { item, input } of rows) draft.stones.set(item.id, input.value);
    if (!plan.conflict) draft.runes = wallet.input.value;
    if (invalid) {
      status.textContent = "已有数量和卢恩请填 0 或正整数，也可以留空。";
      return;
    }
    for (const { item, input, gap } of rows) {
      const owned = Number(input.value);
      stock.set(item.id, owned);
      gap.textContent = owned >= item.quantity ? "已备齐" : format(item.quantity - owned) + " 块";
    }
    const budget = !plan.conflict && draft.runes !== "" ? Number(draft.runes) : undefined;
    if (plan.totalFee == null) wallet.gap.textContent = "待确认";
    else if (budget == null) wallet.gap.textContent = "未计入";
    else wallet.gap.textContent = budget >= plan.totalFee ? "已备齐" : format(plan.totalFee - budget);

    const { level, next, uncertain } = reach(plan, stock, budget);
    const mode = budget == null ? "只看材料" : "材料和卢恩";
    const result = uncertain ? `仅能确认到 +${level}` : level === plan.start ? `停在 +${level}` : `可升至 +${level}`;
    status.replaceChildren(el("strong", "", mode + " · " + result));
    if (next) status.append(el("span", "", next));
  };
  table.addEventListener("input", update, { signal });
  update();
}

export function smithingStock(signal: AbortSignal) {
  const panel = el("details", "smithing-stock");
  panel.setAttribute("aria-live", "off");
  const draft: Draft = { stones: new Map(), runes: "" };
  let owner = "";
  function clear() {
    draft.stones.clear();
    draft.runes = "";
    panel.open = false;
    panel.replaceChildren();
  }
  signal.addEventListener("abort", () => { clear(); panel.remove(); }, { once: true });
  return (data: Smithing, request: AbortSignal) => {
    const identity = JSON.stringify([data.dataset_id, data.build_id, data.game_version, data.entity_id]);
    if (identity !== owner) clear();
    owner = identity;
    const body = el("div");
    panel.replaceChildren(el("summary", "text-link", "按已有材料和卢恩试算"), body);
    const open = () => {
      if (panel.open && !body.childElementCount && !request.aborted && !signal.aborted) {
        fill(body, data, draft, request);
      }
    };
    panel.addEventListener("toggle", open, { signal: request });
    open();
    return panel;
  };
}

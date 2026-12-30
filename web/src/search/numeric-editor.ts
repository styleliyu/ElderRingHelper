import type { NumericCondition } from "../api/types";
import { isEn, t } from "../i18n";

export const MAX_NUMERIC_CONDITIONS = 20;

// Only absolute, nonnegative equipment stats can express ≤ N as [0, N].
const CAPPED_STATS = new Set([
  "weight", "requirements.strength", "requirements.dexterity",
  "requirements.intelligence", "requirements.faith", "requirements.arcane",
]);

function controls(row: HTMLElement) {
  return {
    field: row.querySelector<HTMLSelectElement>("[name=numeric_field]")!,
    operator: row.querySelector<HTMLSelectElement>("[name=numeric_operator]")!,
    lower: row.querySelector<HTMLInputElement>("[name=numeric_value]")!,
    upper: row.querySelector<HTMLInputElement>("[name=numeric_upper]")!,
  };
}

export function configureNumericRow(row: HTMLElement, condition?: NumericCondition): void {
  const { field, operator, lower, upper } = controls(row);
  const cap = new Option(t("至多", "At most"), "lte");
  cap.title = t("不超过此数值，包含 0 和上限", "From zero through this limit, inclusive");
  const canCap = () => CAPPED_STATS.has(field.value);
  if (canCap()) operator.add(cap, 1);
  if (canCap() && condition?.operator === "between" && condition.value === 0 && (condition.upper ?? -1) >= 0) {
    operator.value = "lte";
    lower.value = upper.value;
  }
  let previous = operator.value;
  function update(): void {
    const range = operator.value === "between", capped = operator.value === "lte";
    if (previous === "lte" && range) {
      upper.value = lower.value;
      lower.value = "0";
    } else if (previous === "between" && capped) {
      lower.value = upper.value;
    }
    previous = operator.value;
    upper.hidden = upper.disabled = !range;
    lower.placeholder = range ? t("下限", "Min") : capped ? t("上限", "Max") : t("数值", "Value");
    lower.setAttribute("aria-label", range ? t("下限（包含）", "Lower bound, inclusive")
      : capped ? cap.title : lower.placeholder);
    operator.title = capped ? cap.title : operator.selectedOptions[0]?.textContent ?? "";
  }
  field.addEventListener("change", () => {
    if (canCap() && !cap.parentNode) operator.add(cap, 1);
    if (!canCap()) {
      if (operator.value === "lte") operator.value = "between";
      cap.remove();
    }
    update();
  });
  operator.addEventListener("change", update);
  update();
}

export function numericCondition(row: HTMLElement): NumericCondition | undefined {
  const { field, operator, lower, upper } = controls(row);
  const value = lower.valueAsNumber, end = upper.valueAsNumber;
  if (!field.value || !Number.isFinite(value)) return;
  switch (operator.value) {
    case "lte":
      if (value < 0 || !CAPPED_STATS.has(field.value)) return;
      return { field: field.value, operator: "between", value: 0, upper: value };
    case "between":
      if (!Number.isFinite(end) || value > end) return;
      return { field: field.value, operator: "between", value, upper: end };
    case "gt": case "lt": case "eq":
      return { field: field.value, operator: operator.value, value };
  }
}

export function numericCaption(row: HTMLElement): string | undefined {
  if (!numericCondition(row)) return;
  const { field, operator, lower, upper } = controls(row);
  const label = field.selectedOptions[0]?.textContent;
  if (!label) return;
  const end = operator.value === "between" ? (isEn() ? "–" : "～") + upper.value : "";
  return label + " " + (operator.selectedOptions[0]?.textContent ?? "") + " " + lower.value + end;
}

interface Bound { value: number; open: boolean; input: HTMLInputElement }
interface Bounds { min?: Bound; max?: Bound }

export function validateNumbers(rows: HTMLElement, message: HTMLElement): boolean {
  const fields = new Map<string, Bounds>();
  let feedback = rows.childElementCount > MAX_NUMERIC_CONDITIONS
    ? t("数值条件最多 20 条，请移除部分条件。", "Remove some stat filters to stay within the limit of 20.") : "";
  let count = 0;
  for (const row of rows.querySelectorAll<HTMLElement>(".numeric-row")) {
    const { field, operator, lower, upper } = controls(row);
    for (const input of [field, lower, upper]) input.setAttribute("aria-invalid", "false");
    if (++count > MAX_NUMERIC_CONDITIONS) {
      field.setAttribute("aria-invalid", "true");
      continue;
    }
    const condition = numericCondition(row);
    if (!condition) {
      const reversed = lower.valueAsNumber > upper.valueAsNumber && operator.value === "between";
      const badUpper = operator.value === "between" && (reversed || !Number.isFinite(upper.valueAsNumber));
      const badLower = !Number.isFinite(lower.valueAsNumber) || (operator.value === "lte" && lower.valueAsNumber < 0);
      field.setAttribute("aria-invalid", String(!field.value));
      lower.setAttribute("aria-invalid", String(badLower));
      upper.setAttribute("aria-invalid", String(badUpper));
      if (!field.value) feedback ||= t("请选择属性。", "Select a stat.");
      else if (reversed) feedback ||= t("下限不能大于上限。", "The minimum cannot exceed the maximum.");
      else if (operator.value === "lte") feedback ||= t("请输入不小于 0 的上限。", "Enter a limit of zero or more.");
      else feedback ||= t("请补全数值条件。", "Complete each condition.");
      continue;
    }
    const bounds = fields.get(condition.field) ?? {};
    const { value, operator: op } = condition;
    if (op !== "lt" && (!bounds.min || value > bounds.min.value || (value === bounds.min.value && op === "gt"))) {
      bounds.min = { value, open: op === "gt", input: lower };
    }
    const end = condition.upper ?? value;
    if (op !== "gt" && (!bounds.max || end < bounds.max.value || (end === bounds.max.value && op === "lt"))) {
      bounds.max = { value: end, open: op === "lt", input: operator.value === "between" ? upper : lower };
    }
    fields.set(condition.field, bounds);
  }
  for (const { min, max } of fields.values()) {
    if (!min || !max || min.value < max.value || (min.value === max.value && !min.open && !max.open)) continue;
    for (const input of [min.input, max.input]) input.setAttribute("aria-invalid", "true");
    const label = controls(min.input.parentElement!).field.selectedOptions[0]!.textContent;
    feedback ||= t(label + "的条件互相冲突，请调整或删除其中一条。", "Conflicting limits for " + label + ". Change or remove one.");
  }
  const row = rows.querySelector("[aria-invalid=true]")?.parentElement;
  if (row && message.parentElement !== row) row.append(message);
  else if (!row && message.parentElement !== rows.parentElement) rows.after(message);
  if (message.textContent !== feedback) message.textContent = feedback;
  message.hidden = !feedback;
  return !feedback;
}

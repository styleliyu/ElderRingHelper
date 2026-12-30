import { button, element } from "../dom";
import { t } from "../i18n";
import "./upgrade-control.css";

export function upgradeControl(levels: readonly number[], selected: number, change: () => void) {
  const steps = [...new Set(levels.filter(n => Number.isSafeInteger(n) && n >= 0))].sort((a, b) => a - b);
  const last = steps.length - 1;
  let index = Math.max(0, steps.indexOf(selected));
  const current = () => String(steps[index] ?? "");
  const group = element("span", "upgrade-control");
  const input = element("input");
  input.inputMode = "numeric";
  input.autocomplete = "off";
  input.setAttribute("aria-label", t("强化等级", "Upgrade Level"));
  input.setAttribute("role", "spinbutton");
  input.disabled = !steps.length;
  if (steps.length) {
    input.setAttribute("aria-valuemin", String(steps[0]));
    input.setAttribute("aria-valuemax", String(steps[last]));
  }
  const first = button(steps[0] === 0 ? t("归零", "Reset") : t("最低", "Min"), () => apply(0));
  const down = button("−", () => step(-1));
  const up = button("+", () => step(1));
  const max = button(t("满级", "Max"), () => apply(last));
  down.setAttribute("aria-label", t("降低强化等级", "Decrease upgrade level"));
  up.setAttribute("aria-label", t("提高强化等级", "Increase upgrade level"));
  group.append(first, down, input, up, max);
  // Avoid a separate blur commit before a step or shortcut click.
  group.onpointerdown = event => {
    if (event.target instanceof HTMLButtonElement && document.activeElement === input) event.preventDefault();
  };
  group.onclick = event => {
    if (!event.detail && event.target instanceof HTMLButtonElement && event.target.disabled) input.focus();
  };

  function parse(value: string) {
    return /^\d+$/.test(value) ? steps.indexOf(Number(value)) : -1;
  }

  function limits() {
    const settled = input.value === current();
    first.disabled = down.disabled = settled && index === 0;
    max.disabled = up.disabled = settled && index >= last;
  }

  function apply(next: number, notify = true) {
    const changed = next >= 0 && next <= last && next !== index;
    if (changed) index = next;
    input.value = current();
    if (steps.length) input.setAttribute("aria-valuenow", input.value);
    limits();
    if (changed && notify) change();
  }

  function step(delta: number) {
    const draft = parse(input.value);
    apply(Math.max(0, Math.min(last, (draft < 0 ? index : draft) + delta)));
  }

  input.onfocus = () => input.select();
  input.oninput = limits;
  input.onchange = input.onblur = () => apply(parse(input.value));
  input.onkeydown = event => {
    if (event.isComposing || event.ctrlKey || event.metaKey || event.altKey) return;
    switch (event.key) {
      case "ArrowUp": case "ArrowRight": step(1); break;
      case "ArrowDown": case "ArrowLeft": step(-1); break;
      case "Home": apply(0); break;
      case "End": apply(last); break;
      case "Enter": apply(parse(input.value)); break;
      case "Escape": apply(index); break;
      default: return;
    }
    event.preventDefault();
    event.stopPropagation();
    input.select();
  };
  apply(index);
  return {
    element: group, input,
    get value() { return current(); },
    set value(next: string) { apply(parse(next), false); },
  };
}

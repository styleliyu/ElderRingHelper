import { t } from "../i18n";
import { renderEnemyComparison } from "./enemy-compare";
import { compareEnemyValues, type EnemyRecord } from "./enemy-values";

// Keep the exact selected row local to this section. Two rows can have the
// same translated name, phase or variant without referring to the same body.
export function enemyPin<T extends EnemyRecord>(initial: T, panel: HTMLElement, single: (record: T) => HTMLElement) {
  let current = initial;
  let baseline: T | null = null;
  const bar = document.createElement("div");
  bar.className = "enemy-pin-bar";
  const status = document.createElement("p");
  status.className = "enemy-pin-state";
  status.setAttribute("role", "status");
  status.setAttribute("aria-atomic", "true");
  function action(key: string) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "enemy-pin-action";
    button.dataset.enemyAction = key;
    return button;
  }
  const pin = action("pin");
  const clear = action("clear");
  clear.textContent = t("取消基准", "Unpin");
  bar.append(status, pin, clear);

  function show(record: T) {
    current = record;
    clear.hidden = !baseline;
    bar.dataset.comparing = String(baseline !== null && baseline !== current);
    pin.setAttribute("aria-disabled", String(baseline === current));
    if (!baseline) {
      pin.textContent = t("设为基准", "Pin as baseline");
      status.textContent = t("固定当前记录，再切换上方选项进行对照。",
        "Pin this record, then change the selection above to compare.");
    } else if (baseline === current) {
      pin.textContent = t("已固定", "Pinned");
      status.textContent = t("基准 · ", "Baseline · ") + baseline.column.title
        + t("。切换记录开始对照。", ". Choose another record to compare.");
    } else {
      pin.textContent = t("改用当前记录为基准", "Pin current instead");
      status.textContent = t("基准 · ", "Baseline · ") + baseline.column.title
        + t("　当前 · ", " / Current · ") + current.column.title;
    }
    panel.replaceChildren(baseline && baseline !== current
      ? renderEnemyComparison(compareEnemyValues(baseline, current))
      : single(current));
  }
  pin.addEventListener("click", () => {
    if (baseline === current) return;
    baseline = current;
    show(current);
  });
  clear.addEventListener("click", () => {
    baseline = null;
    show(current);
    pin.focus({ preventScroll: true });
  });
  return { bar, show };
}

import { enemyChoices, enemyViews, type EnemyView } from "../entry-reading";
import { t } from "../i18n";
import { renderEnemyComparison } from "./enemy-compare";
import { compareEnemyValues, type EnemyRecord } from "./enemy-values";

function recordKey({ encounter, variant_id, phase, cycle, multiplayer }: EnemyRecord["stat"]) {
  return encounter ? JSON.stringify([encounter.member_id, encounter.game_version, variant_id, phase, cycle, multiplayer]) : "";
}

const currentStats = new WeakMap<HTMLElement, EnemyRecord["stat"]>();

export function enemyLocation(section: HTMLElement, build: string) {
  const panel = section.querySelector<HTMLElement>(".enemy-selection");
  const stat = panel && currentStats.get(panel);
  if (!stat?.encounter || !build) return;
  return { enemy: stat.encounter.member_id, variant: stat.variant_id, edition: build };
}

export function enemyDirectoryLink(section: HTMLElement, build: string, signal: AbortSignal) {
  const panel = section.querySelector<HTMLElement>(".enemy-selection");
  if (!panel) return;
  const link = document.createElement("a");
  link.className = "text-link";
  const update = () => {
    const stat = currentStats.get(panel);
    const proof = stat?.encounter;
    link.hidden = !proof;
    if (!proof || !stat) {
      link.removeAttribute("href");
      return;
    }
    const params = new URLSearchParams({ forms: proof.member_id, edition: build });
    if (proof.member_type === "creature") {
      params.set("member_type", "creature");
      params.set("variant", stat.variant_id);
    }
    link.href = "#/boss-resistances?" + params;
    link.textContent = proof.member_type === "boss" ? "首领抗性表" : "敌人抗性表";
  };
  panel.addEventListener("enemy-selection", update, { signal });
  update();
  return link;
}

export function singleEnemyView(panel: HTMLElement, stat: EnemyRecord["stat"]) {
  currentStats.set(panel, stat);
  enemyViews.set(panel, { key: recordKey(stat) });
}

// Keep the exact selected row local to this section. Two rows can have the
// same translated name, phase or variant without referring to the same body.
export function enemyPin<T extends EnemyRecord>(initial: T, panel: HTMLElement, single: (record: T) => HTMLElement) {
  let current = initial;
  let baseline: T | null = null;
  const bar = document.createElement("div");
  bar.className = "enemy-pin-bar";
  const view: EnemyView = { key: "" };
  enemyViews.set(bar, view);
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
    currentStats.set(panel, current.stat);
    panel.dispatchEvent(new Event("enemy-selection"));
    view.key = recordKey(record.stat);
    clear.hidden = !baseline;
    bar.dataset.comparing = String(baseline !== null && baseline !== current);
    pin.setAttribute("aria-disabled", String(baseline === current));
    if (!baseline) {
      pin.textContent = t("设为基准", "Pin as baseline");
      status.textContent = t("固定后可切换记录对照。",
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
    view.baseline = view.key && bar.parentElement ? { key: view.key, choices: enemyChoices(bar.parentElement) } : undefined;
    show(current);
  });
  clear.addEventListener("click", () => {
    baseline = null;
    view.baseline = undefined;
    show(current);
    pin.focus({ preventScroll: true });
  });
  return { bar, show };
}

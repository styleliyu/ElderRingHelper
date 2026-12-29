import type { DetailStat } from "../api/types";
import { t } from "../i18n";

interface StatCell {
  value: number;
  unit: string;
}

const measures = new WeakMap<HTMLElement, StatCell>();

export function markMeasure(cell: HTMLElement, value: unknown, unit: string): void {
  if (typeof value === "number" && Number.isFinite(value)) measures.set(cell, { value, unit });
}

interface Reference {
  context: string;
  label: string;
  attack?: number;
  values: Map<string, StatCell & { row: HTMLElement }>;
}

function readReference(section: HTMLElement, stats: DetailStat[]): Reference | null {
  const stat = stats[0];
  if (stats.length !== 1 || !stat || (stat.upgrade_level == null && !stat.affinity)) return null;
  const card = section.querySelector(".mechanic-card");
  const attackGroup = card?.querySelector<HTMLElement>(".workshop-estimate");
  const label = [card?.querySelector("h3")?.textContent, section.querySelector(".workshop-ash")?.textContent,
    section.querySelector(".workshop-coating")?.textContent, attackGroup && (attackGroup.dataset.grip === "two" ? "双手" : "单手"),
    attackGroup?.querySelector("strong")?.textContent]
    .filter(Boolean).join(" · ");
  if (!card || !label) return null;
  const values: Reference["values"] = new Map();
  for (const row of card.querySelectorAll<HTMLElement>(".detail-stat")) {
    const metric = measures.get(row);
    if (!metric) continue;
    const group = row.closest(".mechanic-group") === attackGroup ? "attack-estimate"
      : row.closest(".mechanic-group")?.querySelector("h4")?.firstChild?.textContent;
    const key = JSON.stringify([group, row.querySelector("dt")?.textContent, metric.unit]);
    if (values.has(key)) return null;
    values.set(key, { ...metric, row });
  }
  const context = JSON.stringify([stat.game_version, stat.projection_version, stat.context]);
  const attack = Number(card.querySelector<HTMLElement>(".workshop-estimate")?.dataset.attackTotal);
  return values.size ? { context, label, values, attack: Number.isSafeInteger(attack) ? attack : undefined } : null;
}

export function weaponReference(section: HTMLElement, stats: DetailStat[]) {
  let current = readReference(section, stats);
  if (!current) return null;
  let base: Reference | null = null;
  const toggle = document.createElement("button");
  toggle.className = "button button--quiet stat-reference-toggle";
  toggle.type = "button";
  const note = document.createElement("p");
  note.className = "stat-reference-note";
  note.setAttribute("role", "status");

  const paint = (): void => {
    for (const delta of section.querySelectorAll(".stat-delta")) delta.remove();
    toggle.textContent = base ? t("取消基准", "Unpin") : t("设为基准", "Pin stats");
    toggle.setAttribute("aria-pressed", String(Boolean(base)));
    toggle.disabled = !current && !base;
    note.textContent = "";
    if (!base) return;
    const prefix = t("基准 ", "Pinned ") + base.label + " · ";
    if (base === current) {
      note.textContent = prefix + t("调整配置或属性查看差值。", "Change the affinity or upgrade level to see differences.");
      return;
    }
    if (!current || current.context !== base.context) {
      note.textContent = prefix + t("数值条件不同，无法对照。", "These stat records have different contexts.");
      return;
    }
    let changed = 0;
    let compared = 0;
    for (const [key, item] of current.values) {
      const before = base.values.get(key);
      if (!before) continue;
      compared++;
      const difference = Number((item.value - before.value).toFixed(3));
      if (!difference) continue;
      changed++;
      const delta = document.createElement("small");
      delta.className = "stat-delta";
      const unit = item.unit === "%" ? t(" 百分点", " pp") : item.unit;
      delta.textContent = (difference > 0 ? "+" : "−") + Math.abs(difference) + unit;
      delta.title = t("基准值 ", "Pinned value ") + before.value + before.unit;
      item.row.querySelector("dd")?.append(delta);
    }
    const attack = base.attack !== undefined && current.attack !== undefined ? current.attack - base.attack : undefined;
    note.textContent = prefix + (attack !== undefined
      ? "攻击力合计 " + (attack > 0 ? "+" : "") + attack
      : (base.attack !== undefined) !== (current.attack !== undefined) ? "仅一组计入属性补正，无法比较攻击力。" : compared
      ? t(`已对照 ${compared} 项，${changed} 项变化。`, `${changed} of ${compared} compared values changed.`)
      : t("没有可对照的数值。", "No matching values to compare."));
  };
  toggle.addEventListener("click", () => {
    base = base ? null : current;
    paint();
  });
  paint();
  return {
    toggle, note,
    update(next: DetailStat[]) {
      current = readReference(section, next);
      paint();
    },
  };
}

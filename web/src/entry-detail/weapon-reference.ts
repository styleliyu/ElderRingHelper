import type { DetailStat } from "../api/types";
import { statusElement } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { t } from "../i18n";

interface StatCell {
  value: number;
  unit: string;
}

const measures = new WeakMap<HTMLElement, StatCell>();

export function markMeasure(cell: HTMLElement, value: unknown, unit: string): void {
  if (typeof value === "number" && Number.isFinite(value)) measures.set(cell, { value, unit });
}

interface Reference<T extends StatCell = StatCell> {
  context: string;
  label: string;
  attack?: number;
  values: Map<string, T>;
}

type LiveReference = Reference<StatCell & { row: HTMLElement }>;
const pins = new Map<number, Reference>();
let nextPin = Date.now();

function readReference(section: HTMLElement, stats: DetailStat[]): LiveReference | null {
  const stat = stats[0];
  if (stats.length !== 1 || !stat || (stat.upgrade_level == null && !stat.affinity)) return null;
  const card = section.querySelector(".mechanic-card");
  const attackGroup = card?.querySelector<HTMLElement>(".workshop-estimate");
  const label = [card?.querySelector("h3")?.textContent, section.querySelector(".workshop-ash")?.textContent,
    section.querySelector(".workshop-coating")?.textContent, attackGroup && (attackGroup.dataset.grip === "two" ? "双手" : "单手"),
    attackGroup?.querySelector("strong")?.textContent]
    .filter(Boolean).join(" · ");
  if (!card || !label) return null;
  const values: LiveReference["values"] = new Map();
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

export function resetWorkshopHeader(section: HTMLElement, pending: boolean) {
  for (const part of section.querySelectorAll<HTMLElement>(".stat-reference-toggle, .workshop-ash, .workshop-coating")) {
    part.inert = pending;
    if (!pending && !(part instanceof HTMLButtonElement)) part.textContent = "";
  }
}

export function weaponReference(section: HTMLElement, stats: DetailStat[], views?: PanelHistory) {
  let current = readReference(section, stats);
  if (!current) return null;
  let base: Reference | null = pins.get(views?.read("workshopPin") ?? 0) ?? null;
  const toggle = document.createElement("button");
  toggle.className = "button button--quiet stat-reference-toggle";
  toggle.type = "button";
  const note = statusElement("p", "stat-reference-note");

  const paint = (): void => {
    for (const delta of section.querySelectorAll(".stat-delta")) delta.remove();
    toggle.textContent = base ? t("取消基准", "Unpin") : t("设为基准", "Pin stats");
    toggle.setAttribute("aria-pressed", String(Boolean(base)));
    toggle.disabled = !current && !base;
    note.textContent = "";
    if (!base) return;
    const prefix = t("基准 ", "Pinned ") + base.label + " · ";
    if (section.querySelector(".weapon-effects[data-enchant=pending]")) {
      note.textContent = prefix + t("正在核对武器配置…", "Checking setup…");
      return;
    }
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
    note.textContent = prefix + (attack === 0 ? "攻击力合计未变" : attack !== undefined
      ? "攻击力合计 " + (attack > 0 ? "+" : "") + attack
      : (base.attack !== undefined) !== (current.attack !== undefined) ? "仅一组计入属性补正，无法比较攻击力。" : changed
      ? t(`已对照 ${compared} 项，${changed} 项变化。`, `${changed} of ${compared} compared values changed.`)
      : compared ? t("可对照数值未变。", "Compared values are unchanged.")
      : t("没有可对照的数值。", "No matching values to compare."));
  };
  toggle.addEventListener("click", () => {
    if (toggle.inert) return;
    if (!base) current = readReference(section, stats);
    base = base ? null : current;
    if (views) {
      const marker = base ? ++nextPin : 0;
      if (base) {
        const values = new Map<string, StatCell>();
        for (const [key, { value, unit }] of base.values) values.set(key, { value, unit });
        pins.set(marker, { ...base, values });
        if (pins.size > 24) pins.delete(pins.keys().next().value!);
      } else pins.delete(views.read("workshopPin") ?? 0);
      views.write("workshopPin", marker);
    }
    paint();
  });
  paint();
  return {
    toggle, note,
    update(next: DetailStat[]) {
      stats = next;
      current = readReference(section, next);
      paint();
    },
  };
}

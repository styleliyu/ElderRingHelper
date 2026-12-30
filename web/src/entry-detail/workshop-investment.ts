import type { DetailStat } from "../api/types";
import { attributes, matrixFields, type Attribute } from "../api/weapon-matrix";
import { button, element, preserveTriggerPosition, statusElement } from "../dom";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";
import { fieldName } from "./matrix-table";
import { projectCoating, type EffectLink } from "./weapon-coating";
import { attackEstimate, strengthLimit, type AttackEstimate, type AttackScaling } from "./workshop-attack";

export interface InvestmentSource {
  stat: DetailStat;
  scaling: AttackScaling;
  estimate: AttackEstimate;
  points: PlayerStats;
  coating?: EffectLink;
  spellAttack?: number;
  twoHanded?: boolean;
}

export interface InvestmentDraft {
  open: boolean;
  budget: string;
  first: string;
  second: string;
  choice: number;
  undo?: { key: string; previous: PlayerStats; applied: PlayerStats };
}

function identity({ stat, coating, twoHanded }: InvestmentSource) {
  return JSON.stringify([stat.affinity, stat.upgrade_level, coating?.id, !!twoHanded]);
}

function totals(state: InvestmentSource, result: AttackEstimate) {
  const coated = projectCoating({ ...state.stat, attack_power: result.attack }, state.coating);
  const attack = coated?.adjusted.attack_power ?? result.attack;
  const values = matrixFields.attack_power.map(key => floorDisplayedStat(attack[key]!));
  return { values, total: values.reduce((a, b) => a + b, 0) };
}

export function estimatedAttackTotal(state: InvestmentSource) {
  return totals(state, state.estimate).total + (state.spellAttack ?? 0);
}

function room(state: InvestmentSource, key: Attribute) {
  const value = state.points[key];
  const limit = state.twoHanded && key === "strength" ? strengthLimit(state.stat, state.scaling, true) : 99;
  return value && state.estimate.nextPoint[key] != null ? limit - value : 0;
}

function allocations(state: InvestmentSource, budget: number, left: Attribute, right?: Attribute) {
  const options = [];
  const start = Math.max(0, budget - (right ? room(state, right) : 0));
  const end = Math.min(budget, room(state, left));
  for (let n = start; n <= end; n++) {
    const points = { ...state.points, [left]: state.points[left]! + n };
    if (right) points[right] = state.points[right]! + budget - n;
    const estimate = attackEstimate(state.stat, state.scaling, points, !!state.twoHanded);
    if (!estimate) return [];
    const label = [fieldName(left) + " " + points[left], right && fieldName(right) + " " + points[right]]
      .filter(Boolean).join(" · ");
    options.push({ points, label, ...totals(state, estimate) });
  }
  return options.sort((a, b) => b.total - a.total);
}

export function workshopInvestment(editor: HTMLElement, apply: (points: PlayerStats) => void,
  restored: InvestmentDraft | undefined, remember: () => void) {
  const panel = element("details", "workshop-investment");
  const line = element("div", "workshop-investment__controls");
  const first = element("select"), second = element("select");
  first.ariaLabel = "第一项补正属性";
  second.ariaLabel = "第二项补正属性";
  const points = element("input");
  points.type = "number";
  points.inputMode = "numeric";
  points.min = "1";
  points.step = "1";
  points.ariaLabel = "可分配的属性点数";
  const budget = element("label");
  budget.append("再加 ", points, " 点");
  line.append(budget, first, second);
  const choices = element("select");
  choices.ariaLabel = "按面板攻击力查看分配";
  const result = statusElement("p");
  const hint = element("small", "muted");
  let state: InvestmentSource | undefined;
  let trials: ReturnType<typeof allocations> = [];
  let undo: InvestmentDraft["undo"];
  const tryPoints = button("试填点数", () => {
    if (!state || !panel.open || !panel.isConnected) return;
    const restore = preserveTriggerPosition(tryPoints);
    if (undo) {
      const previous = undo.previous;
      undo = undefined;
      apply(previous);
    } else {
      const trial = trials[choices.selectedIndex];
      if (!trial) return;
      undo = { key: identity(state), previous: state.points, applied: trial.points };
      apply(trial.points);
    }
    restore?.();
    tryPoints.focus({ preventScroll: true });
  }, "text-link");
  panel.append(element("summary", "text-link", "分配加点"), line, choices, result, tryPoints, hint);
  panel.hidden = true;
  editor.append(panel);

  function describe() {
    const trial = trials[choices.selectedIndex];
    if (!trial || !state) return;
    const baseline = totals(state, state.estimate);
    const gains = matrixFields.attack_power.flatMap((key, i) => {
      const change = trial.values[i]! - baseline.values[i]!;
      return change ? [fieldName(key) + " +" + change] : [];
    });
    const ties = trials.filter(item => item.total === trial.total).length;
    const details = gains.length ? gains.join("、") : "取整后不变";
    result.textContent = "面板合计 " + baseline.total + " → " + trial.total + " · " + details
      + (ties > 1 ? " · " + ties + " 种分配同值" : "");
  }

  function refresh(selected = 0) {
    trials = [];
    choices.replaceChildren();
    choices.hidden = true;
    tryPoints.hidden = true;
    if (!panel.open || !state) return;
    const source = state;
    line.hidden = !!undo;
    tryPoints.textContent = undo ? "撤回试填" : "试填点数";
    if (undo) {
      result.textContent = "当前试填 · 面板合计 " + totals(source, source.estimate).total;
      tryPoints.hidden = false;
      return;
    }
    const left = attributes.find(key => key === first.value);
    const right = attributes.find(key => key === second.value);
    if (!left || left === right) return;
    const max = room(source, left) + (right ? room(source, right) : 0);
    points.max = String(max);
    const count = points.valueAsNumber;
    if (!Number.isInteger(count) || count < 1 || count > max) {
      result.textContent = "可再分配 1 至 " + max + " 点。";
      return;
    }
    trials = allocations(source, count, left, right);
    if (!trials.length) {
      result.textContent = "这组点数的攻击力暂时无法核对。";
      return;
    }
    trials.forEach((trial, i) => choices.append(new Option(trial.label + "　合计 " + trial.total, String(i))));
    if (trials[selected]) choices.selectedIndex = selected;
    choices.hidden = tryPoints.hidden = false;
    describe();
  }

  function selectFields(preferred?: string) {
    if (!state) return;
    const source = state;
    const available = attributes.filter(attr => room(source, attr) > 0);
    function populate(select: HTMLSelectElement, keys: Attribute[], next = select.value) {
      select.replaceChildren(...keys.map(attr => new Option(fieldName(attr) + " " + source.points[attr], attr)));
      if (keys.some(key => key === next)) select.value = next;
    }
    populate(first, available, restored?.first);
    populate(second, available.filter(key => key !== first.value), preferred ?? restored?.second);
    second.hidden = available.length < 2;
    if (restored) {
      points.value = restored.budget;
      panel.open = restored.open;
    } else if (!points.value && available.length) {
      const capacity = available.filter(key => key === first.value || key === second.value)
        .reduce((total, key) => total + room(source, key), 0);
      points.value = String(Math.min(5, capacity));
    }
    refresh(restored?.choice);
    restored = undefined;
  }
  panel.ontoggle = () => { refresh(choices.selectedIndex); remember(); };
  first.onchange = () => selectFields(second.value);
  second.onchange = points.oninput = () => refresh();
  choices.onchange = describe;
  panel.oninput = remember;
  panel.onchange = remember;
  function update(next?: InvestmentSource) {
    if (next && restored) undo = restored.undo;
    if (undo && (!next || identity(next) !== undo.key
      || !attributes.every(key => next.points[key] === undo?.applied[key]))) undo = undefined;
    state = next;
    hint.textContent = "按" + (state?.twoHanded ? "双手" : "单手") + "面板攻击力排序，不计法术附魔和敌方防御。试填不会自动保存。";
    panel.hidden = !state || (!undo && !attributes.some(key => room(next!, key) > 0));
    if (panel.hidden) {
      panel.open = false;
      refresh();
    } else selectFields();
  }
  return {
    update,
    capture(): InvestmentDraft | undefined {
      return restored ?? (panel.hidden ? undefined : {
        open: panel.open, budget: points.value, first: first.value, second: second.value, choice: choices.selectedIndex, undo,
      });
    },
  };
}

import { attributes, type Attribute } from "./api/weapon-matrix";
import { button, element, statusElement } from "./dom";
import { mechanicLabel } from "./entry-detail/entry-summary";
import { validScore } from "./entry-detail/workshop-attack";
import { validPlanPoints } from "./entry-detail/workshop-plans";
import { readPlayerStats, type PlayerStats } from "./player-stats";
import "./loadout-attributes.css";

export interface AttributeEffects {
  attributes: PlayerStats;
  partial?: boolean;
  pending?: boolean;
}

export function trialPoints(points: PlayerStats): PlayerStats | undefined {
  if (validPlanPoints(points)) return { ...points };
}

export function equippedAttribute(key: Attribute, player: PlayerStats | null, effects?: AttributeEffects) {
  const raw = player?.[key];
  const base = validScore(raw) ? raw : undefined;
  const delta = effects?.attributes[key];
  const invalid = delta !== undefined && !Number.isSafeInteger(delta);
  const bonus = invalid || effects?.pending ? undefined : delta ?? 0;
  const sum = base != null && bonus != null ? base + bonus : undefined;
  // Requirements stop at 99. A higher sum cannot establish a usable score for other calculations.
  const over = sum != null && sum > 99;
  const score = sum != null && Number.isSafeInteger(sum) && sum >= 1 ? Math.min(99, sum) : undefined;
  const uncertain = !!effects?.partial || !!effects?.pending || invalid || (sum != null && score == null);
  return { bonus, score, over, uncertain };
}

export function attributeValue(score: number, over: boolean) {
  return (over ? "≥" : "") + score;
}

export function signedBonus(bonus: number) {
  return (bonus > 0 ? "+" : "") + bonus;
}

export interface AttributeDraft {
  source: "trial" | "draft";
  fields: string[];
}

export function loadoutAttributes(changed: () => void, active: () => boolean, initial?: AttributeDraft) {
  const editor = element("div", "loadout-attributes");
  const bar = element("div", "loadout-attributes__header");
  const fields = element("div", "loadout-attributes__fields");
  const reset = button("清空试填", () => {
    if (!active()) return;
    reload(true);
    changed();
    inputs[0]?.input.focus();
  }, "text-link");
  const caption = element("span", "muted");
  bar.append(caption, reset);
  const warning = statusElement("p", "muted");
  editor.append(bar, fields, warning);

  let source: "workshop" | "trial" | "draft" = initial?.source ?? "workshop";
  let hasStored = false;
  const inputs = attributes.map((key, index) => {
    const name = mechanicLabel(key) ?? key;
    const label = element("label", undefined, name);
    const input = element("input");
    input.autocomplete = "off";
    input.inputMode = "numeric";
    input.placeholder = "—";
    input.value = initial?.fields[index] ?? "";
    input.setAttribute("aria-label", "基础" + name);
    input.oninput = () => {
      if (!active()) return;
      source = "draft";
      changed();
    };
    const gain = element("span", "loadout-attributes__gain");
    label.append(input, gain);
    fields.append(label);
    return { key, input, gain };
  });

  function fill(points: PlayerStats | null) {
    let updated = false;
    for (const { key, input } of inputs) {
      const value = points?.[key];
      const text = validScore(value) ? String(value) : "";
      if (input.value === text) continue;
      input.value = text;
      updated = true;
    }
    return updated;
  }

  function reload(force = false) {
    if (!active()) return false;
    const stored = readPlayerStats();
    hasStored = attributes.some(key => validScore(stored?.[key]));
    if (source !== "workshop" && !force) return false;
    source = "workshop";
    return fill(stored);
  }

  function previewStats(points: PlayerStats) {
    if (!active() || source !== "workshop") return;
    source = "trial";
    fill(points);
  }

  function dispose() {
    hasStored = false;
    fill(null);
    reset.onclick = null;
    for (const { input, gain } of inputs) {
      input.oninput = null;
      gain.textContent = "";
    }
  }

  function read() {
    const points: PlayerStats = {};
    for (const { key, input } of inputs) {
      const text = input.value.trim();
      const value = Number(text);
      if (/^\d+$/.test(text) && validScore(value)) points[key] = value;
    }
    return Object.keys(points).length ? points : null;
  }

  function update(effects?: AttributeEffects) {
    const points = read();
    let invalid = false;
    let capped = false;
    for (const { key, input, gain } of inputs) {
      const bad = input.value.trim() !== "" && points?.[key] == null;
      invalid ||= bad;
      if (bad) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
      const { bonus, score, over, uncertain } = equippedAttribute(key, points, effects);
      capped ||= over && !uncertain;
      gain.textContent = !bonus ? "" : signedBonus(bonus)
        + (score == null || uncertain ? "" : " → " + attributeValue(score, over));
      gain.classList.toggle("is-loss", !!bonus && bonus < 0);
    }
    caption.textContent = source === "trial" ? "基础属性 · 来自试装"
      : hasStored && source === "workshop" ? "基础属性 · 来自工坊" : "基础属性 · 仅本页试填";
    reset.hidden = source === "workshop";
    reset.textContent = hasStored ? "恢复工坊点数" : "清空试填";
    warning.textContent = invalid ? "请填写 1 至 99 的整数，留空表示未知。"
      : effects?.partial ? "部分加成未知，暂不判断是否达标。"
      : capped ? "各项属性最高按 99 点计算。" : "";
    warning.hidden = !warning.textContent;
  }
  return {
    editor, read, reload, update, previewStats, dispose,
    get fromTrial() { return source === "trial"; },
    get draft(): AttributeDraft | undefined {
      if (source !== "workshop" && inputs.every(({ input }) => input.value.length < 256)) {
        return { source, fields: inputs.map(({ input }) => input.value) };
      }
    },
  };
}

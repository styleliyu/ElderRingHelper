import { element, textLink } from "./dom";
import "./loadout-weight.css";

export interface LoadState {
  weight: number;
  unknown: boolean;
  pending: boolean;
  versions: ReadonlySet<string>;
  rate: number;
  partial: boolean;
  endurance: number;
  curve?: readonly number[];
}

function validCurve(curve?: readonly number[]) {
  if (curve?.length !== 99) return;
  let last = 0;
  for (const value of curve) {
    if (!Number.isFinite(value) || value <= 0 || value < last) return;
    last = value;
  }
  return curve;
}

function decimal(value: number) {
  return Number(value.toFixed(2)).toString();
}

function signed(value: number) {
  return (value > 0 ? "+" : "") + decimal(value);
}

// Compare the unrounded values, removing only floating point noise from sums and multipliers.
function snap(value: number, scale = Math.abs(value)) {
  const integer = Math.round(value);
  return Math.abs(value - integer) <= Number.EPSILON * 16 * Math.max(1, scale) ? integer : value;
}

// The 1.17.1 menu (MenuValueTableParam 50–53) supplies the labels only.
// Bandai Namco's "Your Weight Ratio and Rolling" gives the inclusive lower bounds.
export function loadBand(weight: number, capacity: number) {
  const percent = snap(weight / capacity * 1000) / 10;
  if (percent < 30) return { label: "轻", percent, ceiling: 30 };
  if (percent < 70) return { label: "中", percent, ceiling: 70 };
  if (percent < 100) return { label: "重", percent, ceiling: 100 };
  return { label: "过重", percent, ceiling: undefined };
}

export function loadBandGuide() {
  const guide = element("small", "loadout-weight__guide muted");
  const source = textLink("https://www.bandainamcoent.com/news/elden-ring-introduction-part-2-advanced-stats", "官方攻略");
  source.target = "_blank";
  source.rel = "noopener noreferrer";
  guide.append("按", source, "估算，低于 30% 为轻，达到 30%、70%、100% 分别为中、重、过重。临界处以游戏为准。");
  return guide;
}

// Tenths available below a strict threshold. Landing exactly on it costs one more tenth.
function headroom(weight: number, capacity: number, target: number) {
  const maximum = capacity * target / 100;
  const tenths = snap((maximum - weight) * 10, Math.max(maximum, weight) * 10);
  return Math.ceil(tenths) - 1;
}

function capacityAt(curve: readonly number[], base: number, state: LoadState) {
  const score = Math.min(99, base + state.endurance);
  const value = curve[score - 1];
  if (!value) return;
  return { score, capacity: value * state.rate };
}

function budgetHint(state: LoadState, capacity: number, target: number, curve?: readonly number[]) {
  const balance = headroom(state.weight, capacity, target);
  if (balance > 0) return "还可加 " + decimal(balance / 10);
  if (balance === 0) return "无余量";
  const remove = "需减 " + decimal(-balance / 10);
  if (curve) {
    const index = curve.findIndex((_, i) => {
      const result = capacityAt(curve, i + 1, state);
      return result && headroom(state.weight, result.capacity, target) >= 0;
    });
    if (index >= 0) return remove + "，或把基础耐力加到 " + (index + 1);
  }
  return remove;
}

function displayRatio(percent: number, target: number) {
  const text = decimal(percent);
  const mark = Number(text);
  if (![30, 70, 100, target].includes(mark) || percent === mark) return text + "%";
  return (percent > mark ? ">" : "<") + text + "%";
}

function hasWeight(state: LoadState) {
  return !state.unknown && !state.pending && Number.isFinite(state.weight) && state.weight >= 0;
}

function numericField(title: string, input: HTMLInputElement, max?: number) {
  const label = element("label", undefined, title);
  if (max) {
    input.type = "number";
    input.inputMode = max === 99 ? "numeric" : "decimal";
    input.min = input.step = max === 99 ? "1" : "0.1";
    input.max = String(max);
    input.placeholder = "选填";
  }
  label.append(input);
  return label;
}

// Keep the trial inputs across an in-tab trip to an equipment page. They never
// become saved character stats or part of the loadout URL.
let lastTrial: { build: string; base: string; target: string; mode: string } | undefined;

export function loadoutWeight(limit: HTMLInputElement, initialEndurance?: number | null, build?: string) {
  const panel = element("section", "loadout-weight");
  panel.setAttribute("aria-label", "装备负重");
  const controls = element("div", "loadout-weight__controls");
  const base = element("input");
  const target = element("input");
  const mode = element("select");
  const basis = element("label", undefined, "计算方式");
  basis.append(mode);
  mode.setAttribute("aria-label", "负重上限计算方式");
  mode.append(new Option("填上限", "manual"), new Option("按耐力", "stat"));
  const manual = numericField("负重上限", limit);
  const endurance = numericField("基础耐力", base, 99);
  const goal = numericField("占比低于 (%)", target, 100);
  target.placeholder = "100";
  const hint = element("small", "muted");
  const comparison = element("div", "loadout-weight__comparison");
  const guide = loadBandGuide();
  guide.hidden = true;
  comparison.setAttribute("role", "status");
  controls.append(basis, manual, endurance, goal);
  panel.append(controls, hint, comparison, guide);
  let current: LoadState | undefined;
  let next: LoadState | undefined;
  let manualEndurance = typeof initialEndurance === "number" && Number.isSafeInteger(initialEndurance)
    ? initialEndurance : null;
  let modeChosen = Boolean(limit.value);
  if (build && lastTrial?.build === build) {
    base.value = lastTrial.base;
    target.value = lastTrial.target;
    mode.value = lastTrial.mode;
    modeChosen = true;
  }

  function rememberTrial() {
    if (build) lastTrial = { build, base: base.validity.valid ? base.value : "",
      target: target.validity.valid ? target.value : "", mode: mode.value };
  }

  function settings() {
    const useStat = mode.value === "stat";
    const input = useStat ? base : limit;
    const entered = input.valueAsNumber;
    const threshold = target.value ? target.valueAsNumber : 100;
    const validInput = input.validity.valid && (!input.value || (entered > 0 && Number.isSafeInteger(entered * 10)));
    const validGoal = target.validity.valid && threshold > 0 && threshold <= 100;
    const error = !validInput ? (useStat ? "基础耐力限 1 至 99 的整数" : "上限须大于零，最多一位小数")
      : !validGoal ? "目标占比限 0.1 至 100，最多一位小数" : "";
    const unconfirmed = !useStat && !!limit.value && manualEndurance === null;
    return { useStat, input, entered, threshold, validInput, validGoal, error, unconfirmed };
  }

  function estimate(state: LoadState, options: ReturnType<typeof settings>) {
    const { error, input, unconfirmed, useStat, entered } = options;
    if (error || !input.value || unconfirmed || !hasWeight(state) || state.partial || state.versions.size > 1
        || !Number.isFinite(state.rate) || state.rate <= 0 || !Number.isSafeInteger(state.endurance)) return;
    const curve = useStat ? validCurve(state.curve) : undefined;
    const derived = curve && capacityAt(curve, entered, state);
    if (useStat ? !derived : manualEndurance !== state.endurance) return;
    const capacity = derived?.capacity ?? entered * state.rate;
    if (!Number.isFinite(capacity) || capacity <= 0 || !Number.isSafeInteger(Math.ceil(capacity * 10))) return;
    return { capacity, curve, score: derived?.score };
  }

  function maxPiece(state: LoadState): number | undefined {
    if (current && new Set([...current.versions, ...state.versions]).size > 1) return;
    const options = settings();
    const result = estimate(state, options);
    if (!result) return;
    const room = headroom(state.weight, result.capacity, options.threshold);
    return room >= 0 ? room / 10 : undefined;
  }

  function draw() {
    if (!current) return;
    const curve = validCurve(current.curve);
    if (!modeChosen && curve && !limit.value && document.activeElement !== limit) {
      mode.value = "stat";
      modeChosen = true;
    }
    const options = settings();
    const { useStat, input, threshold, validInput, validGoal, error, unconfirmed } = options;
    basis.hidden = mode.hidden = !curve && !useStat;
    manual.hidden = useStat;
    endurance.hidden = !useStat;
    guide.hidden = true;
    comparison.replaceChildren();
    input.setAttribute("aria-invalid", String(!validInput));
    target.setAttribute("aria-invalid", String(!validGoal));
    hint.textContent = error || (useStat ? "" : unconfirmed
      ? "请按当前耐力重填上限，不计负重上限加成" : "按装备后的耐力填上限，不计负重上限加成");
    hint.hidden = !hint.textContent;
    if (new Set([...current.versions, ...(next?.versions ?? [])]).size > 1) {
      comparison.append(element("span", "muted", "装备版本不同，暂不合计"));
      return;
    }
    const states = next ? [current, next] : [current];
    const complete = states.every(hasWeight);
    for (const [index, state] of states.entries()) {
      const row = element("div", "loadout-weight__row");
      const after = index > 0;
      row.append(element("span", "muted", next ? (after ? "换装后" : "当前") : "总重量"));
      comparison.append(row);
      if (!hasWeight(state)) {
        row.append(element("span", "muted", state.pending ? "读取中…" : "重量不全"));
        continue;
      }
      const delta = state.weight - current.weight;
      const difference = after && complete && Math.abs(delta) > 1e-9 ? "（" + signed(delta) + "）" : "";
      const weight = element("strong", undefined, decimal(state.weight) + difference);
      row.append(weight);
      if (error || !input.value || unconfirmed) continue;
      const result = estimate(state, options);
      if (!result) {
        const message = state.partial ? "装备加成不全，暂不分档"
          : !useStat && manualEndurance !== state.endurance
            ? (after ? "耐力变化，暂不换算" : "耐力已变，请重新填上限")
            : "暂无负重换算";
        row.append(element("span", "muted", message));
        continue;
      }
      guide.hidden = false;
      const { capacity, curve: activeCurve, score } = result;
      const { label, percent, ceiling } = loadBand(state.weight, capacity);
      weight.append(" / " + decimal(capacity));
      const percentText = displayRatio(percent, threshold) + " · " + label;
      row.append(element("span", ceiling ? "" : "is-over", percentText));
      const boost = score && state.endurance ? "耐力 " + score : "";
      const rate = state.rate !== 1 ? "上限 ×" + Number(state.rate.toFixed(5)) : "";
      const goalText = "低于 " + threshold + "% " + budgetHint(state, capacity, threshold, activeCurve);
      const roll = threshold <= 70 ? ""
        : ceiling && ceiling <= 70 ? "保持" + label + "档" + budgetHint(state, capacity, ceiling)
        : "降至中档" + budgetHint(state, capacity, 70);
      const detail = [boost, rate, goalText, roll].filter(Boolean);
      row.append(element("span", "loadout-weight__room", detail.join(" · ")));
    }
  }
  mode.onchange = () => {
    modeChosen = true;
    rememberTrial();
    draw();
  };
  target.oninput = base.oninput = () => {
    rememberTrial();
    draw();
  };
  // Capture before the loadout's input handler persists this value alongside the currently equipped gear.
  limit.addEventListener("input", () => {
    modeChosen = true;
    rememberTrial();
    manualEndurance = current && hasWeight(current) && !current.partial && current.versions.size <= 1
      && Number.isSafeInteger(current.endurance) ? current.endurance : null;
    draw();
  }, { capture: true });
  return {
    panel,
    maxPiece,
    get manualEndurance() { return limit.value ? manualEndurance : undefined; },
    update(state: LoadState, preview?: LoadState) {
      current = state;
      next = preview;
      draw();
    },
  };
}

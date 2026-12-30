import { attributes as ATTRIBUTES, type Attribute } from "./api/weapon-matrix";
import type { ApiClient } from "./api/client";
import type { DetailStat, EntryDetailResponse } from "./api/types";
import { readComparisonAttack } from "./compare-attack";
import { isGuideDetail, matchesSettings } from "./compare-basis";
import { firstStat, node, sectionByKind, type CompareGroup } from "./compare-fields";
import type { CompareSlot } from "./compare-state";
import { button, statusElement } from "./dom";
import { mechanicLabel } from "./entry-detail/entry-summary";
import { t } from "./i18n";
import { clearPlayerStats, readPlayerStats, savePlayerStats, type PlayerStats } from "./player-stats";
import "./compare-requirements.css";

interface Thresholds {
  attribute: Attribute;
  left?: number;
  right?: number;
  leftGuide: boolean;
  rightGuide: boolean;
}
type Goal = "left" | "right" | "both";

function label(attribute: Attribute): string {
  return mechanicLabel(attribute) ?? attribute;
}

function points(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function readThreshold(stat: DetailStat, attribute: Attribute): number | undefined {
  const requirements = stat?.requirements;
  if (!requirements || Array.isArray(requirements) || typeof requirements !== "object") return;
  if (stat.not_applicable_fields?.includes("requirements") ||
      stat.not_applicable_fields?.includes("requirements." + attribute)) return;
  const value = requirements[attribute];
  return points(value) ? value : undefined;
}

function thresholds(detail: EntryDetailResponse, slot: CompareSlot, kind: string, guide: boolean): PlayerStats {
  const scores: PlayerStats = {};
  if (guide) {
    if (kind !== "weapon" && kind !== "spell") return scores;
    for (const key of ATTRIBUTES) {
      const value = detail.mod_stats?.["requirements." + key];
      if (points(value) && value > 0) scores[key] = value;
    }
    return scores;
  }
  const section = sectionByKind(detail, kind);
  if (!section || (section.availability && !["available", "partial"].includes(section.availability))) return scores;
  const stats = section.data?.stats;
  if (!Array.isArray(stats) || !stats.length) return scores;
  const displayed = stats[0] as DetailStat;
  if (!displayed || !matchesSettings(slot, displayed)) return scores;
  for (const key of ATTRIBUTES) {
    const value = readThreshold(displayed, key);
    // Multiple variants may be returned together. Use only the thresholds they agree on.
    if (value !== undefined && stats.every(row => readThreshold(row, key) === value)) scores[key] = value;
  }
  return scores;
}

export function comparisonThresholds(
  group: CompareGroup, slots: [CompareSlot, CompareSlot], details: [EntryDetailResponse, EntryDetailResponse],
): Thresholds[] {
  if (!["weapon", "spell", "armor", "talisman"].includes(group)) return [];
  const kind = group === "talisman" ? "equipment" : group;
  const leftGuide = isGuideDetail(details[0], slots[0]);
  const rightGuide = isGuideDetail(details[1], slots[1]);
  const left = thresholds(details[0], slots[0], kind, leftGuide);
  const right = thresholds(details[1], slots[1], kind, rightGuide);
  // MagicParam records Int/Faith/Arcane. Include other attributes only when explicitly returned.
  return ATTRIBUTES.filter(key => group !== "spell" || (key !== "strength" && key !== "dexterity")
    || left[key] !== undefined || right[key] !== undefined)
    .map(attribute => ({ attribute, left: left[attribute], right: right[attribute], leftGuide, rightGuide }));
}

export function checkRequirements(rows: Thresholds[], scores: PlayerStats, goal: Goal) {
  const missing: Attribute[] = [];
  const unanswered: Attribute[] = [];
  const gaps: { attribute: Attribute; amount: number; lowerBound: boolean }[] = [];
  const guide = rows.some(row => (goal !== "right" && row.leftGuide && row.left !== undefined)
    || (goal !== "left" && row.rightGuide && row.right !== undefined));
  for (const row of rows) {
    const { attribute } = row;
    const required = goal === "both" ? [row.left, row.right] : [row[goal]];
    const known = required.filter(points);
    const lowerBound = known.length < required.length;
    if (lowerBound) missing.push(attribute);
    if (!known.length) continue;
    const target = Math.max(...known);
    if (target === 0) continue;
    const current = scores[attribute];
    if (!points(current)) unanswered.push(attribute);
    else if (target > current) gaps.push({ attribute, amount: target - current, lowerBound });
  }
  const minimum = gaps.reduce((sum, gap) => sum + gap.amount, 0);
  return { gaps, missing, unanswered, minimum, guide, exact: !guide && !missing.length && !unanswered.length };
}

function score(value: string): number | undefined {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return;
  const amount = Number(trimmed);
  return points(amount) ? amount : undefined;
}

function verdict(title: string, goal: Goal, result: ReturnType<typeof checkRequirements>) {
  const card = node("article", "requirement-verdict");
  card.dataset.goal = goal;
  const { minimum, exact, gaps, missing, unanswered, guide } = result;
  card.dataset.result = !exact ? "unknown" : minimum ? "short" : "met";
  const count = minimum === 1 ? "1 point" : minimum + " points";
  const text = exact
    ? minimum ? t((goal === "both" ? "合计" : "") + "还需 " + minimum + " 点", count + " needed") : t("已达标", "Requirements met")
    : minimum ? t("至少还需 " + minimum + " 点", "At least " + count + " needed")
      : guide && !unanswered.length ? t("已满足已知需求", "Listed requirements met") : t("总数未知", "Total unknown");
  if (goal === "both" && exact && !minimum) card.append(node("strong", undefined, t("两侧均已达标", "Both requirements met")));
  else card.append(node("h3", undefined, title), node("strong", undefined, text));
  if (gaps.length) {
    const items = gaps.map(gap => label(gap.attribute)
      + (gap.lowerBound ? t(" 至少 +", " at least +") : " +") + gap.amount);
    card.append(node("p", "requirement-gaps", items.join(" · ")));
  }
  const labels = (fields: Attribute[]) => fields.map(label).join(t("、", ", "));
  if (!exact && (minimum || (guide && !unanswered.length))) card.append(node("small", undefined, t("完整总数未知", "Exact total unknown")));
  if (missing.length) card.append(node("small", undefined, t("需求未知 · ", "Unknown requirements · ") + labels(missing)));
  if (unanswered.length) card.append(node("small", undefined, t("待填写 · ", "Enter your stats · ") + labels(unanswered)));
  return card;
}

function playerPanel(inputs: ReadonlyMap<Attribute, HTMLInputElement>, apply: (value: PlayerStats) => void) {
  const panel = node("details", "requirement-player");
  const summary = node("summary", undefined, t("原版角色属性（本机）", "Base game · Local attributes"));
  const preview = node("small");
  const status = statusElement("small");
  let scores: PlayerStats = {};
  const relevant = (saved: PlayerStats) => ATTRIBUTES.some(key => inputs.has(key) && saved[key] !== undefined);
  const load = button(t("载入属性", "Load stats"), () => {
    const saved = readPlayerStats();
    if (saved && relevant(saved)) {
      apply(saved);
      show(saved, t("已载入本机属性", "Loaded"));
    } else show(saved, t("未找到对应属性", "No matching stats"));
  });
  const save = button(t("保存已填属性", "Save entered stats"), () => {
    const saved = readPlayerStats();
    const next = { ...saved, ...scores };
    if (savePlayerStats(next)) show(next, t("已保存到本机", "Saved on this device"));
    else status.textContent = t("无法保存到本机", "Could not save");
  });
  const remove = button(t("清除本机属性", "Delete saved stats"), () => {
    if (clearPlayerStats()) {
      summary.focus({ preventScroll: true });
      show(null, t("已清除本机属性，保留当前输入。", "Saved stats deleted. Inputs kept."));
    } else status.textContent = t("无法清除本机记录", "Could not delete saved stats");
  });
  function show(saved: PlayerStats | null, message = "") {
    const focused = document.activeElement;
    preview.textContent = saved ? ATTRIBUTES.filter(key => saved[key] !== undefined)
      .map(key => label(key) + " " + saved[key]).join(" · ") : "";
    load.hidden = !saved || !relevant(saved);
    remove.hidden = !saved;
    if ((load.hidden && focused === load) || (remove.hidden && focused === remove)) summary.focus({ preventScroll: true });
    status.textContent = message;
  }
  show(null);
  panel.ontoggle = () => { if (panel.open) show(readPlayerStats()); };
  panel.append(summary, preview, load, save, remove, status);
  return {
    panel,
    refresh() { if (panel.open) show(readPlayerStats(), status.textContent ?? ""); },
    update(current: PlayerStats, invalid: boolean, edited: boolean) {
      scores = current;
      save.disabled = invalid || !Object.keys(current).length;
      if (edited) status.textContent = "";
    },
  };
}

let sequence = 0;

type ComparisonDraft = ReadonlyMap<Attribute, string>;

export function trialPoints(draft: ComparisonDraft): PlayerStats | undefined {
  const result: PlayerStats = {};
  for (const [key, input] of draft) {
    if (!input.trim()) continue;
    const value = score(input);
    if (value === undefined || value < 1 || value > 99) return;
    result[key] = value;
  }
  return Object.keys(result).length ? result : undefined;
}

export function attributeChecker() {
  const values = new Map<Attribute, string>();
  let scope = "";
  const panel = node("details", "compare-requirements");
  const id = "compare-requirements-" + ++sequence;
  let request: AbortController | undefined;
  let visible: ReadonlyMap<Attribute, HTMLInputElement> | undefined;

  function capture(): ComparisonDraft | undefined {
    if (!panel.open || !panel.isConnected || !visible) return;
    const draft = new Map<Attribute, string>();
    for (const [key, input] of visible) {
      if (panel.contains(input)) draft.set(key, input.value);
    }
    return draft;
  }

  function suspend(): void {
    visible = undefined;
    panel.ontoggle = null;
    request?.abort();
    request = undefined;
    panel.replaceChildren();
  }

  function reset(): void {
    suspend();
    values.clear();
    panel.open = false;
  }

  function render(
    group: CompareGroup, pair: [CompareSlot, CompareSlot],
    responses: [EntryDetailResponse, EntryDetailResponse], names: [string, string],
    attackApi?: ApiClient, draft?: ComparisonDraft,
  ): HTMLDetailsElement | null {
    if (panel.hasChildNodes()) suspend();
    const rows = comparisonThresholds(group, pair, responses);
    const active = rows.filter(row => [row.left, row.right].some(value => points(value) && value > 0));
    if (!active.length) return null;

    const summary = node("summary", undefined, t("属性需求与加点", "Check my attributes"));
    const guide = active.some(row => row.leftGuide || row.rightGuide);
    const editions = responses.map((detail, index) => JSON.stringify([
      pair[index]!.dataset, detail.build_id, detail.data_version, Boolean(detail.mod_item),
      firstStat(detail, group === "talisman" ? "equipment" : group)?.game_version,
    ])).sort();
    const nextScope = editions.join("\n");
    if (scope !== nextScope) values.clear();
    scope = nextScope;
    const original = !guide && pair.every(slot => slot.dataset === "eldenring") && editions[0] === editions[1];
    if (original && draft) {
      values.clear();
      for (const [key, value] of draft) values.set(key, value);
      panel.open = true;
    }
    const intro = node("p", "muted", (guide
      ? t("图鉴只计已确认的非零需求，所需点数为下限。", "Guide entries include only verified nonzero requirements. Their totals are lower bounds. ")
      : "") + t(
      "每项取两侧较高的需求，不计双持或增益。",
      "For both entries, use the higher value per attribute. Two-handing and buffs are excluded.",
    ));
    const fields = node("fieldset", "requirement-fields");
    const legend = node("legend", undefined, t("当前属性", "My current attributes"));
    const grid = node("div", "requirement-inputs");
    fields.append(legend, grid);
    const inputs = new Map<Attribute, HTMLInputElement>();
    if (original) visible = inputs;
    const player = original ? playerPanel(inputs, fill) : null;
    const estimate = node("div", "compare-attack-result");
    let attack: Awaited<ReturnType<typeof readComparisonAttack>>;
    const output = node("div", "requirement-verdicts");
    output.setAttribute("aria-live", "polite");
    const common = !guide && rows.every(row => points(row.left) && row.left === row.right);
    const error = node("p", "requirement-error", original
      ? t("请填写 1 至 99 的整数，留空表示未知。", "Enter whole numbers from 1 to 99. Blank entries remain unknown.")
      : t("请填 0 或正整数。留空或填错时按未知处理。",
      "Use whole numbers of zero or more. Blank or invalid entries remain unknown."));
    error.id = id + "-error";

    function fill(saved: PlayerStats) {
      values.clear();
      for (const key of ATTRIBUTES) {
        if (saved[key] !== undefined) values.set(key, String(saved[key]));
      }
      for (const [key, input] of inputs) input.value = values.get(key) ?? "";
      update(true);
    }

    function update(edited = false): void {
      const scores: PlayerStats = {};
      error.hidden = true;
      for (const [key, input] of inputs) {
        const parsed = score(input.value);
        const invalid = Boolean(input.value.trim()) && (parsed === undefined || (original && (parsed < 1 || parsed > 99)));
        input.setAttribute("aria-invalid", String(invalid));
        input.setAttribute("aria-describedby", id + "-" + key + (invalid ? " " + error.id : ""));
        if (invalid) error.hidden = false;
        if (!invalid && parsed !== undefined) scores[key] = parsed;
      }
      player?.update(scores, !error.hidden, edited);
      const both = checkRequirements(rows, scores, "both");
      const met = both.exact && !both.minimum;
      output.replaceChildren(verdict(t("两侧共同需求", "Both entries"), "both", both));
      if (!common && !met) output.append(
        verdict(t("左侧 · ", "Left · ") + names[0], "left", checkRequirements(rows, scores, "left")),
        verdict(t("右侧 · ", "Right · ") + names[1], "right", checkRequirements(rows, scores, "right")),
      );
      estimate.replaceChildren();
      const table = error.hidden && attack?.render(scores, names);
      if (table) estimate.append(table);
      else if (error.hidden && attack && [...inputs.keys()].some(key => !scores[key])) {
        estimate.append(node("small", undefined, "填入 1 至 99 的属性值并满足两侧需求后，可看单手攻击力和加点收益。"));
      }
    }

    function addInput({ attribute, left, right }: Thresholds) {
      const field = node("label");
      const input = node("input");
      input.type = "text";
      input.inputMode = "numeric";
      input.autocomplete = "off";
      input.dataset.attribute = attribute;
      input.value = values.get(attribute) ?? "";
      input.placeholder = t("未填", "Not set");
      input.setAttribute("aria-label", label(attribute));
      const text = (value?: number) => value === undefined ? t("未知", "unknown") : String(value);
      const hint = node("small", undefined, left === 0 && right === 0 ? "仅用于补正"
        : common ? t("两侧均需 ", "Both require ") + text(left)
        : t("左 ", "L ") + text(left) + t(" · 右 ", " · R ") + text(right));
      hint.id = id + "-" + attribute;
      input.oninput = () => {
        values.set(attribute, input.value);
        update(true);
      };
      inputs.set(attribute, input);
      field.append(node("span", undefined, label(attribute)), input, hint);
      const following = ATTRIBUTES.slice(ATTRIBUTES.indexOf(attribute) + 1).find(key => inputs.has(key));
      grid.insertBefore(field, following ? inputs.get(following)!.parentElement : null);
    }
    active.forEach(addInput);
    const clear = button(t("清空输入", "Clear attributes"), () => {
      fill({});
      grid.querySelector("input")?.focus();
    });
    if (player) fields.append(player.panel);
    panel.replaceChildren(summary, intro, fields, error, output, estimate, clear);
    if (original && group === "weapon" && attackApi && rows.every(row => points(row.left) && points(row.right))) {
      const retry = button("估算读取失败，重试", () => {
        if (!retry.isConnected || !panel.open) return;
        retry.remove();
        request = undefined;
        summary.focus({ preventScroll: true });
        toggle();
      }, "text-link");
      const toggle = () => {
        if (!panel.open) {
          retry.remove();
          request?.abort();
          request = undefined;
          attack = undefined;
          for (const [key, input] of inputs) {
            if (active.some(row => row.attribute === key)) continue;
            input.parentElement?.remove();
            inputs.delete(key);
          }
          player?.refresh();
          update();
          return;
        }
        if (request) return;
        request = new AbortController();
        const { signal } = request;
        void readComparisonAttack(attackApi, pair, responses, signal).then(result => {
          if (signal.aborted || !panel.open || !result) return;
          attack = result;
          for (const row of rows) {
            if (!inputs.has(row.attribute) && result.fields.includes(row.attribute)) addInput(row);
          }
          player?.refresh();
          update();
        }).catch(() => {
          if (!signal.aborted && panel.open) clear.before(retry);
        });
      };
      panel.ontoggle = toggle;
      if (panel.open) toggle();
    }
    update();
    return panel;
  }

  return { render, reset, suspend, capture };
}

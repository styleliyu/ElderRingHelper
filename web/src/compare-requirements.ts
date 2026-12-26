import type { DetailStat, EntryDetailResponse } from "./api/types";
import { canonicalAffinity, node, sectionByKind, type CompareGroup } from "./compare-fields";
import type { CompareSlot } from "./compare-state";
import { MECHANIC_LABELS } from "./entry-detail/registry";
import { isEn, MECHANIC_LABELS_EN, t } from "./i18n";
import "./compare-requirements.css";

const ATTRIBUTES = ["strength", "dexterity", "intelligence", "faith", "arcane"] as const;
type Attribute = typeof ATTRIBUTES[number];
type Scores = Partial<Record<Attribute, number>>;
interface Thresholds {
  attribute: Attribute;
  left?: number;
  right?: number;
  leftGuide: boolean;
  rightGuide: boolean;
}
type Goal = "left" | "right" | "both";

function label(attribute: Attribute): string {
  return (isEn() ? MECHANIC_LABELS_EN : MECHANIC_LABELS)[attribute] ?? attribute;
}

function points(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function isGuideDetail(response: EntryDetailResponse, slot: CompareSlot): boolean {
  return Boolean(response.mod_item || slot.dataset.endsWith("-guide"));
}

function readThreshold(stat: DetailStat, attribute: Attribute): number | undefined {
  const requirements = stat?.requirements;
  if (!requirements || Array.isArray(requirements) || typeof requirements !== "object") return;
  if (stat.not_applicable_fields?.includes("requirements") ||
      stat.not_applicable_fields?.includes("requirements." + attribute)) return;
  const value = requirements[attribute];
  return points(value) ? value : undefined;
}

function thresholds(detail: EntryDetailResponse, slot: CompareSlot, kind: string, guide: boolean): Scores {
  const scores: Scores = {};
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
  if (!displayed || (displayed.context && displayed.context !== "shared" && displayed.context !== (slot.context ?? "pve"))
      || (slot.upgrade !== undefined && displayed.upgrade_level !== slot.upgrade)
      || (slot.affinity && (!displayed.affinity || canonicalAffinity(displayed.affinity) !== canonicalAffinity(slot.affinity)))) return scores;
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

export function checkRequirements(rows: Thresholds[], scores: Scores, goal: Goal) {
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
    ? minimum ? t("还需 " + minimum + " 点", count + " needed") : t("已满足门槛", "Requirements met")
    : minimum ? t("至少还需 " + minimum + " 点", "At least " + count + " needed")
      : guide && !unanswered.length ? t("已满足列出的门槛", "Listed requirements met") : t("总数未知", "Total unknown");
  card.append(node("h3", undefined, title), node("strong", undefined, text));
  if (gaps.length) {
    const items = gaps.map(gap => label(gap.attribute)
      + (gap.lowerBound ? t(" 至少 +", " at least +") : " +") + gap.amount);
    card.append(node("p", "requirement-gaps", items.join(" · ")));
  }
  const labels = (fields: Attribute[]) => fields.map(label).join(t("、", ", "));
  if (!exact && (minimum || (guide && !unanswered.length))) card.append(node("small", undefined, t("完整总数未知", "Exact total unknown")));
  if (missing.length) card.append(node("small", undefined, t("门槛未知 · ", "Unknown requirements · ") + labels(missing)));
  if (unanswered.length) card.append(node("small", undefined, t("待填写 · ", "Enter your stats · ") + labels(unanswered)));
  return card;
}

let sequence = 0;

export function attributeChecker() {
  const values = new Map<Attribute, string>();
  const panel = node("details", "compare-requirements");
  const id = "compare-requirements-" + ++sequence;

  function reset(): void {
    values.clear();
    panel.open = false;
    panel.replaceChildren();
  }

  function render(
    group: CompareGroup, pair: [CompareSlot, CompareSlot],
    responses: [EntryDetailResponse, EntryDetailResponse], names: [string, string],
  ): HTMLDetailsElement | null {
    const rows = comparisonThresholds(group, pair, responses);
    const active = rows.filter(row => [row.left, row.right].some(value => points(value) && value > 0));
    if (!active.length) return null;

    const summary = node("summary", undefined, t("按我的属性检查需求", "Check my attributes"));
    const guide = active.some(row => row.leftGuide || row.rightGuide);
    const intro = node("p", "muted", (guide
      ? t("图鉴只计已核实的非零门槛，所需点数为下限。", "Guide entries include only verified nonzero requirements. Their totals are lower bounds. ")
      : t("只核对面板门槛。", "Only panel requirements count. ")) + t(
      "同时满足时逐项取较高值，不计双持或增益。输入仅在本页使用。",
      "For both entries, use the higher value per attribute. Two-handing and buffs are excluded. Inputs stay on this page.",
    ));
    const fields = node("fieldset", "requirement-fields");
    const legend = node("legend", undefined, t("我的当前属性", "My current attributes"));
    const grid = node("div", "requirement-inputs");
    fields.append(legend, grid);
    const inputs = new Map<Attribute, HTMLInputElement>();
    const output = node("div", "requirement-verdicts");
    output.setAttribute("aria-live", "polite");
    const error = node("p", "requirement-error", t("请填写非负整数。无效或空白的属性不会按零计算。",
      "Use whole numbers of zero or more. Blank or invalid entries remain unknown."));
    error.id = id + "-error";

    function update(): void {
      const scores: Scores = {};
      error.hidden = true;
      for (const [key, input] of inputs) {
        const parsed = score(input.value);
        const invalid = parsed === undefined && Boolean(input.value.trim());
        input.setAttribute("aria-invalid", String(invalid));
        input.setAttribute("aria-describedby", id + "-" + key + (invalid ? " " + error.id : ""));
        if (invalid) error.hidden = false;
        if (parsed !== undefined) scores[key] = parsed;
      }
      output.replaceChildren(
        verdict(t("同时满足", "Both entries"), "both", checkRequirements(rows, scores, "both")),
        verdict(t("左侧 · ", "Left · ") + names[0], "left", checkRequirements(rows, scores, "left")),
        verdict(t("右侧 · ", "Right · ") + names[1], "right", checkRequirements(rows, scores, "right")),
      );
    }

    for (const { attribute, left, right } of active) {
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
      const hint = node("small", undefined, t("左 ", "L ") + text(left) + t(" · 右 ", " · R ") + text(right));
      hint.id = id + "-" + attribute;
      input.oninput = () => {
        values.set(attribute, input.value);
        update();
      };
      inputs.set(attribute, input);
      field.append(node("span", undefined, label(attribute)), input, hint);
      grid.append(field);
    }
    const clear = node("button", "button button--quiet", t("清空属性", "Clear attributes"));
    clear.type = "button";
    clear.onclick = () => {
      values.clear();
      for (const input of inputs.values()) input.value = "";
      update();
      grid.querySelector("input")?.focus();
    };
    panel.replaceChildren(summary, intro, fields, error, output, clear);
    update();
    return panel;
  }

  return { render, reset };
}

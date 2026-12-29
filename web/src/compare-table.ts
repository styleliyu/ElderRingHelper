import type { DetailStat, EnemyStat, EntryDetailResponse, SkillData } from "./api/types";
import { comparisonBlocker, isGuideDetail, profileAmount } from "./compare-basis";
import {
  enemyStats, entryType, firstStat, isTextGroup, node, sectionByKind, typeDisplayLabel, weaponStat,
  type CompareGroup,
} from "./compare-fields";
import type { CompareSlot } from "./compare-state";
import type { WearableComparison } from "./compare-wearables";
import { comparisonSetup } from "./compare-workshop";
import { enemyStatusDisabled } from "./entry-detail/enemy-values";
import { comparisonThresholds } from "./compare-requirements";
import { datasetVersion } from "./dataset-selection";
import { attributes, matrixFields } from "./api/weapon-matrix";
import { DAMAGE_TYPES, guideExcerpt, MECHANIC_LABELS, mechanicLabel } from "./entry-detail/entry-summary";
import { isEn, MECHANIC_LABELS_EN, SKILL_CLASSIFICATION_LABELS_EN, SKILL_CLASSIFICATION_LABELS_ZH, t } from "./i18n";
import { entryLabel, readableEntryText } from "./saved-label";
import { floorDisplayedStat } from "./stat-display";

type MetricPolarity = "higher" | "lower" | "neutral";
type Pair = [EntryDetailResponse, EntryDetailResponse];
const NOT_APPLICABLE = Symbol("not-applicable");

function statValue(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function applicable(stat?: DetailStat): DetailStat {
  if (!stat?.not_applicable_fields?.length) return stat ?? {};
  const fields = { ...stat };
  for (const key of stat.not_applicable_fields) {
    if (Object.hasOwn(fields, key)) delete fields[key as keyof DetailStat];
  }
  return fields;
}

function amount(stat: DetailStat, field: keyof DetailStat, key?: string): unknown {
  const excluded = stat.not_applicable_fields;
  if (excluded?.includes(field) || (key && excluded?.includes(field + "." + key))) return NOT_APPLICABLE;
  return key ? (stat[field] as Record<string, unknown> | null)?.[key] : stat[field];
}

function sameProjection(
  host: HTMLElement, basis: ComparisonFilterState | false, left?: DetailStat, right?: DetailStat,
): ComparisonFilterState | false {
  if (!basis || !left || !right) return false;
  if ((left.projection_version ?? null) === (right.projection_version ?? null)) return basis;
  host.append(node("p", "comparison-scope", t(
    "两侧的数值计算方式未能核对一致，已隐藏差值。",
    "The stat calculation versions do not match. Differences are hidden.",
  )));
  return false;
}

interface FieldLabel {
  label: string;
  keywords: string;
}

function field(zh: string, en: string, ...aliases: string[]): FieldLabel {
  return { label: t(zh, en), keywords: [zh, en, ...aliases].join(" ") };
}

function statField(key: string, suffix: [string, string], metric = ""): FieldLabel {
  const k = key.toLowerCase();
  return field((MECHANIC_LABELS[k] ?? key) + suffix[0], (MECHANIC_LABELS_EN[k] ?? MECHANIC_LABELS[k] ?? key) + suffix[1],
    key, metric, k === "faith" ? "FTH" : "");
}

export interface NumericRowSpec extends FieldLabel {
  left: unknown;
  right: unknown;
  polarity: MetricPolarity;
  unit?: string;
  floor?: boolean;
  signed?: boolean;
}

export interface TextRowSpec extends FieldLabel {
  left: string;
  right: string;
  links?: [HTMLAnchorElement[], HTMLAnchorElement[]];
  identical?: boolean;
}

const numbers = new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 });

function formatNum(value: number | null, unit = "", signed = false, raw = false): string {
  if (value === null) return t("暂无数据", "N/A");
  const shown = raw ? String(Number(value.toFixed(5)) || (value === 0 ? 0 : value.toPrecision(3)))
    : numbers.format(value === 0 ? 0 : value);
  return (signed && value > 0 ? "+" : "") + shown + unit;
}

function diffCssClass(diff: number | null, polarity: MetricPolarity): string {
  if (diff === null) return "cell-missing";
  if (diff === 0 || polarity === "neutral") return "diff-neutral";
  const favorable = polarity === "lower" ? diff < 0 : diff > 0;
  return favorable ? "diff-positive" : "diff-negative";
}

export interface ComparisonFilterState {
  raw?: boolean;
  mode?: string;
  query?: string;
  factsQuery?: string;
  baseline?: 0 | 1;
}

interface Delta {
  cell: HTMLTableCellElement;
  value: number;
  unit: string;
  polarity: MetricPolarity;
  raw: boolean;
}

function baselineControls(
  header: HTMLTableRowElement, values: Delta[], state: ComparisonFilterState,
): void {
  const heading = header.cells[3]!;
  const buttons = ([0, 1] as const).map(side => {
    const col = header.cells[side + 1]!;
    const name = col.textContent;
    const action = node("button", "comparison-baseline");
    action.type = "button";
    action.dataset.compareBaseline = side ? "right" : "left";
    action.setAttribute("aria-label", (side ? t("以右侧为基准", "Use right as baseline") :
      t("以左侧为基准", "Use left as baseline")) + " · " + name);
    action.onclick = () => {
      state.baseline = side;
      refresh();
    };
    col.append(action);
    return action;
  });
  function refresh() {
    const base = state.baseline ?? 0;
    buttons.forEach((button, side) => {
      button.setAttribute("aria-pressed", String(base === side));
      button.textContent = base === side ? t("基准", "Baseline") : t("设为基准", "Set baseline");
    });
    heading.textContent = base ? t("左 − 右", "Left − Right") : t("右 − 左", "Right − Left");
    for (const { cell, value, unit, polarity, raw } of values) {
      const signed = base ? -value : value;
      cell.className = diffCssClass(signed, polarity);
      cell.textContent = formatNum(signed, unit, true, raw);
      if (raw) cell.title = String(signed);
    }
  }
  refresh();
}

function createComparisonTable(
  captionText: string,
  columnHeaders: [string, string],
  rows: NumericRowSpec[],
  comparison: ComparisonFilterState | false,
  textRows: TextRowSpec[] = [],
  raw = false,
): HTMLTableElement {
  const showDiff = Boolean(comparison);
  const deltas: Delta[] = [];
  const table = node("table", "comparison-table");
  table.dataset.delta = String(showDiff);
  table.append(node("caption", undefined, captionText));
  const thead = table.createTHead();
  const header = node("tr");
  for (const label of [t("指标", "Stat"), ...columnHeaders, ...(showDiff ? [t("右 − 左", "Right − Left")] : [])]) {
    const th = node("th", undefined, label);
    th.scope = "col";
    header.append(th);
  }
  thead.append(header);
  const body = table.createTBody();

  function addRow(field: FieldLabel, left: boolean, right: boolean, result: "same" | "different" | "text") {
    const tr = body.insertRow();
    tr.dataset.keywords = field.keywords;
    tr.dataset.result = !left && !right ? "unavailable" : left && right ? result : "missing";
    const th = node("th", undefined, field.label);
    th.scope = "row";
    if (showDiff && left !== right) {
      th.append(node("small", "comparison-only", left ? t("仅左侧", "Left only") : t("仅右侧", "Right only")));
    }
    tr.append(th);
    return tr;
  }

  for (const spec of rows) {
    const numeric = (val: unknown): number | null => {
      const amount = statValue(val);
      if (amount === null) return null;
      if (raw) return amount;
      return spec.floor ? floorDisplayedStat(amount) : Number(amount.toFixed(3));
    };
    const a = numeric(spec.left);
    const b = numeric(spec.right);
    const unit = spec.unit ?? "";
    const tr = addRow(spec, a !== null, b !== null, a === b ? "same" : "different");

    for (const [val, input] of [[a, spec.left], [b, spec.right]] as const) {
      const td = node("td", undefined, input === NOT_APPLICABLE
        ? t("不适用", "Not applicable") : formatNum(val, unit, spec.signed, raw));
      if (raw && val !== null) td.title = String(val);
      if (val === null) td.className = "cell-missing";
      else if (val === 0) td.className = "cell-zero";
      tr.append(td);
    }

    if (showDiff) {
      const diff = a === null || b === null ? null : raw ? b - a : Number((b - a).toFixed(3));
      const deltaUnit = unit === "%" ? t(" 个百分点", " pp") : unit;
      const td = node("td", "cell-missing", formatNum(null));
      if (diff !== null) deltas.push({ cell: td, value: diff, unit: deltaUnit, polarity: spec.polarity, raw });
      tr.append(td);
    }
  }

  for (const trow of textRows) {
    const links = trow.links;
    const same = trow.identical ?? (links ? links[0].length === links[1].length
      && links[0].every(link => links[1].some(other => link.href === other.href)) : trow.left === trow.right);
    const tr = addRow(trow, Boolean(trow.left), Boolean(trow.right), same ? "same" : "text");
    const tdL = node("td", trow.left ? "cell-text" : "cell-missing", trow.left || t("暂无数据", "N/A"));
    const tdR = node("td", trow.right ? "cell-text" : "cell-missing", trow.right || t("暂无数据", "N/A"));
    if (links?.[0].length) tdL.replaceChildren(...links[0]);
    if (links?.[1].length) tdR.replaceChildren(...links[1]);
    tr.append(tdL, tdR);
    if (showDiff) {
      const tdD = node("td", "diff-neutral", !trow.left || !trow.right ? "—" : same ? t("一致", "Same") : t("不同", "Differs"));
      tr.append(tdD);
    }
  }

  if (comparison && deltas.length) baselineControls(header, deltas, comparison);
  return table;
}

const STAT_ORDER: readonly string[] = [...DAMAGE_TYPES, ...attributes, ...matrixFields.status_buildup];

function collectMapRows(
  stats: [DetailStat, DetailStat],
  field: keyof DetailStat,
  suffix: [string, string],
  polarity: MetricPolarity,
  options: { unit?: string; floor?: boolean; skipAllZero?: boolean } = {},
): NumericRowSpec[] {
  const left = (stats[0][field] ?? null) as Record<string, unknown> | null;
  const right = (stats[1][field] ?? null) as Record<string, unknown> | null;
  const keySet = new Set([...Object.keys(left ?? {}), ...Object.keys(right ?? {})]);
  const keys = [...keySet].sort((a, b) => {
    const ia = STAT_ORDER.indexOf(a.toLowerCase());
    const ib = STAT_ORDER.indexOf(b.toLowerCase());
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  });

  const rows: NumericRowSpec[] = [];
  for (const key of keys) {
    const normalized = key.toLowerCase();
    if (!Object.hasOwn(MECHANIC_LABELS, normalized)) continue;
    const a = amount(stats[0], field, key);
    const b = amount(stats[1], field, key);
    const av = statValue(a);
    const bv = statValue(b);
    if (av === null && bv === null) continue;
    rows.push({
      ...statField(key, suffix, String(field)),
      left: a,
      right: b,
      polarity,
      unit: options.unit,
      floor: options.floor,
    });
  }
  if (options.skipAllZero && rows.every(r => r.left === 0 && r.right === 0)) {
    return [];
  }
  return rows;
}

function renderDescriptionCompare(
  host: HTMLElement,
  names: [string, string],
  descs: [string, string],
  collapsed = false,
): void {
  if (!descs[0] && !descs[1]) return;
  const wrap = node(collapsed ? "details" : "section", "compare-text-panel");
  wrap.append(collapsed ? node("summary", undefined, t("查看完整说明", "Full descriptions"))
    : node("h3", undefined, t("效果与说明对照", "Description & Effect Comparison")));
  const grid = node("div", "compare-text-grid");
  for (let i = 0; i < 2; i++) {
    const col = node("article", "compare-text-col");
    col.append(
      node("h4", undefined, names[i]!),
      node("p", descs[i] ? "detail-description" : "muted", descs[i] || t("暂无说明文本。", "No description text.")),
    );
    grid.append(col);
  }
  wrap.append(grid);
  host.append(wrap);
}

function defaultSkillText(response: EntryDetailResponse): string {
  const sec = sectionByKind(response, "skill");
  const data = sec?.data as SkillData | undefined;
  const slot = data?.active_slot;
  const active = slot?.active_skill ?? data?.records?.[0];
  if (!active) return "";
  const name = entryLabel("", active.name_zh, active.name_en);
  if (!slot) return name;
  const repTag = slot.is_replaceable ? t("可替换战灰", "Ash Compatible") : t("不可替换", "Fixed");
  return [name, repTag].join(" · ");
}

function renderWeaponComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  slots: [CompareSlot, CompareSlot],
  names: [string, string],
  stats: [DetailStat | undefined, DetailStat | undefined],
  basis: ComparisonFilterState | false,
  raw: boolean,
): void {
  const a = applicable(stats[0]);
  const b = applicable(stats[1]);
  const showDiff = sameProjection(host, basis, ...stats);
  if (!stats[0] || !stats[1]) {
    const missing = !stats[0] && !stats[1] ? t("两侧", "Both entries")
      : !stats[0] ? t("左侧", "The left entry") : t("右侧", "The right entry");
    host.append(node("p", "comparison-scope", t(
      missing + "缺少当前配置的数值。未收录的数值不计为零。",
      missing + " · No stats for these settings. Missing stats are excluded.",
    )));
    if (!stats[0] && !stats[1]) {
      renderDescriptionCompare(host, names, [description(responses[0]), description(responses[1])]);
      return;
    }
  }
  const rows: NumericRowSpec[] = [
    { ...field("重量", "Weight", "负重"), left: amount(a, "weight"), right: amount(b, "weight"), polarity: "lower" },
    ...collectMapRows([a, b], "requirements", ["需求", " Req"], "lower"),
    ...collectMapRows([a, b], "attack_power", ["基础攻击", " Attack"], "higher", { floor: true }),
    ...collectMapRows([a, b], "scaling_coefficients", ["补正系数", " Scaling"], "higher"),
    ...collectMapRows([a, b], "guard_absorption", ["防御减伤", " Guard"], "higher", { unit: "%" }),
    ...(statValue(a.guard_boost) !== null || statValue(b.guard_boost) !== null
      ? [{ ...field("防御强度", "Guard Boost"), left: amount(a, "guard_boost"), right: amount(b, "guard_boost"),
        polarity: "higher" as const, floor: !responses.some(response => response.entry.entity_type === "shield") }]
      : []),
    ...collectMapRows([a, b], "status_buildup", ["异常累积", " Buildup"], "higher"),
  ];
  const textRows: TextRowSpec[] = [];
  const skL = defaultSkillText(responses[0]);
  const skR = defaultSkillText(responses[1]);
  if (skL || skR) {
    textRows.push({ ...field("默认战技", "Default Skill"), left: skL, right: skR });
  }
  const selected = slots.map((slot, side) => comparisonSetup(slot, responses[side]!));
  for (const [key, label, en] of [["ash", "所选战灰", "Selected ash"], ["coating", "所选附魔", "Selected coating"]] as const) {
    if (!selected.some(item => item?.[key])) continue;
    const value = (side: 0 | 1) => {
      if (selected[side]?.[key]) return selected[side]![key];
      if (key === "coating" && responses[side].entry.entity_type === "shield") return t("不适用", "Not applicable");
      return slots[side].dataset === "eldenring" && stats[side] && !slots[side].setup?.[key] ? t("未选", "None") : "";
    };
    const left = value(0), right = value(1);
    textRows.push({ ...field(label, en, left, right), left, right,
      identical: slots[0].setup?.[key] === slots[1].setup?.[key] });
  }
  const heading = raw ? t("武器与盾牌原始参数", "Weapon & Shield Parameters") : t("武器与盾牌数值对比", "Weapon & Shield Stats");
  host.append(createComparisonTable(heading, names, rows, showDiff, textRows, raw));
}

function armorResistances(a: DetailStat, b: DetailStat, paired: boolean) {
  const individual = () => collectMapRows([a, b], "resistances", ["抗性", " Resistance"], "higher");
  if (!paired) return individual();
  const rows: NumericRowSpec[] = [];
  for (const [label, en, alias, first, second] of [
    ["免疫力", "Immunity", "中毒 猩红腐败", "poison", "scarlet_rot"],
    ["健壮度", "Robustness", "出血 冻伤", "bleed", "frost"],
    ["理智度", "Focus", "催眠 发狂", "sleep", "madness"],
    ["抗死度", "Vitality", "咒死 死亡", "death_blight", undefined],
  ] as const) {
    const left = amount(a, "resistances", first), right = amount(b, "resistances", first);
    if (statValue(left) === null || statValue(right) === null || (second &&
        (left !== amount(a, "resistances", second) || right !== amount(b, "resistances", second)))) return individual();
    rows.push({ ...field(label, en, "抗性", alias, first, second ?? ""), left, right, polarity: "higher" });
  }
  return rows;
}

function renderArmorComparison(
  host: HTMLElement,
  names: [string, string],
  stats: [DetailStat | undefined, DetailStat | undefined],
  basis: ComparisonFilterState | false,
  gear?: WearableComparison,
): void {
  const a = applicable(stats[0]);
  const b = applicable(stats[1]);
  const showDiff = sameProjection(host, basis, ...stats);
  const rows: NumericRowSpec[] = [
    { ...field("重量", "Weight", "负重"), left: amount(a, "weight"), right: amount(b, "weight"), polarity: "lower" },
    { ...field("强韧度", "Poise"), left: amount(a, "poise"), right: amount(b, "poise"), polarity: "higher" },
    ...collectMapRows([a, b], "damage_negation", ["减伤率", " Negation"], "higher", { unit: "%" }),
    ...armorResistances(a, b, !!gear),
    ...collectMapRows([a, b], "defense", ["防御力", " Defense"], "higher", { skipAllZero: true }),
    ...(gear?.numbers ?? []),
  ];
  host.append(createComparisonTable(t("防具数值对比", "Armor Stats"), names, rows, showDiff, gear?.text));
}

function renderTalismanComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
  basis: ComparisonFilterState | false,
  gear?: WearableComparison,
): void {
  const a = applicable(firstStat(responses[0], "equipment"));
  const b = applicable(firstStat(responses[1], "equipment"));
  const rows: NumericRowSpec[] = [
    { ...field("重量", "Weight", "负重"), left: amount(a, "weight"), right: amount(b, "weight"), polarity: "lower" },
    ...(gear?.numbers ?? []),
  ];
  const showDiff = statValue(a.weight) !== null && statValue(b.weight) !== null && sameProjection(host, basis, a, b);
  const title = gear ? t("护符效果对比", "Talisman effects") : t("护符基础属性", "Talisman Stats");
  const table = createComparisonTable(title, names, rows, showDiff, gear?.text);
  if (gear?.note) table.caption!.append(node("span", "comparison-wearables-note", gear.note));
  host.append(table);
  renderDescriptionCompare(host, names, [
    description(responses[0]),
    description(responses[1]),
  ], gear?.preview);
}

function renderSpellComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
  basis: ComparisonFilterState | false,
): void {
  const a = applicable(firstStat(responses[0], "spell"));
  const b = applicable(firstStat(responses[1], "spell"));
  const showDiff = sameProjection(host, basis, firstStat(responses[0], "spell"), firstStat(responses[1], "spell"));
  const rows: NumericRowSpec[] = [
    { ...field("专注消耗", "FP Cost", "消耗 FP"), left: amount(a, "fp_cost"), right: amount(b, "fp_cost"), polarity: "lower" },
    ...(statValue(a.stamina_cost) !== null || statValue(b.stamina_cost) !== null
      ? [{ ...field("精力消耗", "Stamina Cost"), left: amount(a, "stamina_cost"), right: amount(b, "stamina_cost"),
        polarity: "lower" as const }]
      : []),
    ...collectMapRows([a, b], "requirements", ["需求", " Req"], "lower"),
  ];
  const textRows: TextRowSpec[] = [
    {
      ...field("法术类别", "Spell Type"),
      left: typeDisplayLabel(responses[0].entry.detail_kind),
      right: typeDisplayLabel(responses[1].entry.detail_kind),
    },
  ];
  host.append(createComparisonTable(t("法术消耗与需求", "Spell Costs & Requirements"), names, rows, showDiff, textRows));
  renderDescriptionCompare(host, names, [
    description(responses[0]),
    description(responses[1]),
  ]);
}

function renderSkillComparison(
  host: HTMLElement,
  responses: [EntryDetailResponse, EntryDetailResponse],
  names: [string, string],
): void {
  const skillRecord = (resp: EntryDetailResponse) => {
    const data = sectionByKind(resp, "skill")?.data as SkillData | undefined;
    return data?.records?.[0] ?? data?.active_slot?.active_skill ?? null;
  };
  const sL = skillRecord(responses[0]);
  const sR = skillRecord(responses[1]);
  const clsLabel = (cls: string | undefined): string => {
    if (!cls) return "";
    const labels = isEn() ? SKILL_CLASSIFICATION_LABELS_EN : SKILL_CLASSIFICATION_LABELS_ZH;
    return Object.hasOwn(labels, cls) ? labels[cls]! : t("待确认", "Unconfirmed");
  };
  const refSummary = (rec: ReturnType<typeof skillRecord>): string => {
    const refs = rec?.reference_values ?? [];
    if (!refs.length) return "";
    return refs.slice(0, 3).map((r) => [
      r.action_label,
      r.fp_cost_display ? `FP ${r.fp_cost_display}` : "",
      r.stance_damage_display ? `${t("削韧", "Stance")} ${r.stance_damage_display}` : "",
      r.attack_display ? `${t("倍率", "MV")} ${r.attack_display}` : "",
    ].filter(Boolean).join(" · ")).join("\n");
  };
  const textRows: TextRowSpec[] = [
    { ...field("类型", "Type"), left: typeDisplayLabel(responses[0].entry.detail_kind), right: typeDisplayLabel(responses[1].entry.detail_kind) },
    ...(sL?.classification || sR?.classification
      ? [{ ...field("战技分类", "Classification"), left: clsLabel(sL?.classification), right: clsLabel(sR?.classification) }]
      : []),
    ...(refSummary(sL) || refSummary(sR)
      ? [{ ...field("参考战斗数值", "Reference Combat Values"), left: refSummary(sL), right: refSummary(sR) }]
      : []),
  ];
  host.append(createComparisonTable(t("战技与战灰对比", "Skill & Ash of War Comparison"), names, [], false, textRows));
  renderDescriptionCompare(host, names, [
    (isEn() && sL?.description_en) || sL?.description || description(responses[0]),
    (isEn() && sR?.description_en) || sR?.description || description(responses[1]),
  ]);
}

function renderEnemyComparison(
  host: HTMLElement,
  names: [string, string],
  selected: [EnemyStat | undefined, EnemyStat | undefined],
  basis: ComparisonFilterState | false,
): void {
  const a = selected[0];
  const b = selected[1];
  const showDiff = Boolean(a && b) && basis;
  const rows: NumericRowSpec[] = [
    { ...field("血量", "Base HP"), left: a?.hp, right: b?.hp, polarity: "neutral", floor: true },
    { ...field("韧性", "Base Stance"), left: a?.stance, right: b?.stance, polarity: "neutral" },
  ];
  for (const key of DAMAGE_TYPES) {
    const av = a?.damage_negation?.[key];
    const bv = b?.damage_negation?.[key];
    if (statValue(av) !== null || statValue(bv) !== null) {
      rows.push({
        ...statField(key, ["减伤率", " Negation"]),
        left: av,
        right: bv,
        polarity: "neutral",
        unit: "%",
      });
    }
  }
  const resKeys = ["poison", "scarlet_rot", "bleed", "frost", "sleep", "madness", "death_blight"];
  const textRows: TextRowSpec[] = [];
  for (const key of resKeys) {
    const ra = a?.resistances?.[key];
    const rb = b?.resistances?.[key];
    if (!ra && !rb) continue;
    const leftDisabled = !!a && enemyStatusDisabled(a, key);
    const rightDisabled = !!b && enemyStatusDisabled(b, key);
    if (ra?.state === "known" && rb?.state === "known" && !leftDisabled && !rightDisabled) {
      rows.push({
        ...statField(key, ["抗性阈值", " Resistance"]),
        left: ra.threshold,
        right: rb.threshold,
        polarity: "neutral",
      });
    } else {
      const fmtRes = (r: EnemyStat["resistances"][string] | undefined, disabled: boolean): string => {
        if (!r) return "";
        if (disabled) return (r.state === "known" && r.threshold != null ? formatNum(r.threshold) + " · " : "") + "停用";
        if (r.state === "immune") return t("免疫待核实", "Immunity unverified");
        const threshold = statValue(r.threshold);
        if (r.state === "known" && threshold !== null) return formatNum(threshold);
        return "";
      };
      textRows.push({
        ...statField(key, ["抗性", " Resistance"]),
        left: fmtRes(ra, leftDisabled),
        right: fmtRes(rb, rightDisabled),
      });
    }
  }
  host.append(createComparisonTable(t("生物与首领数值", "Creature & Boss Base Stats"), names, rows, showDiff, textRows));
}

function description(response: EntryDetailResponse): string {
  const item = response.mod_item;
  return (item && t(item.summary_zh, item.summary_en)?.trim())
    || guideExcerpt(response.entry, response.sections)?.textContent || "";
}

function guideNumbers(responses: Pair, slots: [CompareSlot, CompareSlot], group: CompareGroup): NumericRowSpec[] {
  if (!["weapon", "spell", "armor", "talisman"].includes(group)) return [];
  if (responses.some((item, side) => isGuideDetail(item, slots[side]!) && (!item.mod_item || !item.mod_stats))) return [];
  const rows: NumericRowSpec[] = [];
  const key = group === "spell" ? "fp_cost" : "weight";
  const left = profileAmount(responses[0], slots[0], group, key);
  const right = profileAmount(responses[1], slots[1], group, key);
  if (left !== undefined || right !== undefined) {
    rows.push({ ...(key === "weight" ? field("重量", "Weight") : field("消耗 FP", "FP cost")), left, right, polarity: "lower" });
  }
  for (const row of comparisonThresholds(group, slots, responses)) {
    if (row.left === undefined && row.right === undefined) continue;
    rows.push({
      ...statField(row.attribute, ["需求", " Req"], "requirements"),
      left: row.left, right: row.right, polarity: "lower",
    });
  }
  return rows.some(row => row.left !== undefined && row.right !== undefined) ? rows : [];
}

function technicalLabel(text: string): boolean {
  return /^(?:[\w.-]+_\w+|(?:(?:[a-z]+[ -])+|(?:icon|entity|item|row|asset|build|dataset))?(?:id|uuid|hash)|build|serial number|(?:internal |source |database )?(?:key|identifier|row number))$/iu.test(text)
    || /^(?:内部|参数表?|物品|道具|骨灰|图标|实体|菜单|记录|词条|资料|武器|防具|饰品|行)?\s*(?:编号|行号|标识符|ID)$/iu.test(text)
    || /^(?:构建号|数据版本号|内部名称|参数表名|文件路径|(?:EquipParam|FMG)\w*)$/iu.test(text);
}

function profileRows(responses: Pair, slots: [CompareSlot, CompareSlot], group: CompareGroup): TextRowSpec[] {
  const rows = new Map<string, TextRowSpec>();
  const requirements = field("能力需求", "Requirements", "属性需求");
  const weight = field("重量", "Weight", "负重");
  const cost = field("消耗 FP", "FP cost");
  const skill = field("战技", "Skill");
  const acquisition = field("获取方式", "How to obtain", "Acquisition");
  const headings = new Map([
    ["属性需求", requirements], ["能力需求", requirements], ["重量", weight], ["消耗 FP", cost],
    ["战技", skill], ["获取方式", acquisition], ["获取", acquisition],
  ]);
  const thresholds = comparisonThresholds(group, slots, responses);
  const add = (index: 0 | 1, heading: FieldLabel, value: string): void => {
    if (!heading.label || !value) return;
    const row = rows.get(heading.label) ?? { ...heading, left: "", right: "" };
    if (row.keywords !== heading.keywords) row.keywords += " " + heading.keywords;
    const key = index ? "right" : "left";
    if (!row[key].split("\n").includes(value)) row[key] = [row[key], value].filter(Boolean).join("\n");
    rows.set(heading.label, row);
  };
  for (const index of [0, 1] as const) {
    const response = responses[index];
    add(index, field("类型", "Type"), typeDisplayLabel(entryType(response)));
    add(index, field("说明", "Description"), description(response));
  }
  for (const index of [0, 1] as const) {
    const response = responses[index];
    for (const fact of response.mod_item?.facts ?? []) {
      if (technicalLabel(fact.label_zh.trim()) || technicalLabel(fact.label_en.trim())) continue;
      const raw = field(fact.label_zh.trim(), fact.label_en.trim());
      const canonical = headings.get(fact.label_zh.trim());
      const heading = canonical ? { ...canonical, keywords: canonical.keywords + " " + raw.keywords } : raw;
      const value = readableEntryText(t(fact.value_zh, fact.value_en), slots[index].id);
      const tag = /(?:\b(?:guide|notes)-\d{4}-\d\d-\d\d|\/regulation-\d+$)/iu.test(value);
      add(index, heading, tag ? datasetVersion({ id: slots[index].dataset, label: "", available: true, version: value }) : value);
    }
    if (group !== "weapon" && group !== "spell") continue;
    const column = index ? "right" : "left";
    const guide = isGuideDetail(response, slots[index]);
    if (!rows.get(requirements.label)?.[column]) {
      const listed = thresholds.filter(row => row[column] !== undefined)
        .map(row => (mechanicLabel(row.attribute) ?? row.attribute) + " " + row[column]);
      add(index, requirements, listed.join(" · "));
    }
    const key = group === "spell" ? "fp_cost" : "weight";
    const heading = group === "spell" ? cost : weight;
    const amount = profileAmount(response, slots[index], group, key);
    if (!rows.get(heading.label)?.[column] && amount !== undefined) {
      add(index, heading, String(amount));
    }
    if (!guide && group === "weapon") add(index, skill, defaultSkillText(response));
  }
  const values = [...rows.values()];
  const paired = (row: TextRowSpec) => Boolean(row.left && row.right);
  return [...values.filter(paired), ...values.filter(row => !paired(row))];
}

const LONG_TABLE = 10;
let searchPanelNumber = 0;

function fieldMatcher(rows: HTMLTableRowElement[]) {
  const normalize = (text: string) => text.normalize("NFKC").toLowerCase().replace(/[._/-]/g, " ").trim();
  const index = rows.map(row => ({ row, name: normalize(row.dataset.keywords ?? "") }));
  return (query: string, accept?: (row: HTMLTableRowElement) => boolean) => {
    const terms = normalize(query).split(/\s+/);
    let visible = 0;
    for (const { row, name } of index) {
      row.hidden = (accept && !accept(row)) || !terms.every(word => name.includes(word));
      if (!row.hidden) visible++;
    }
    return visible;
  };
}

function fieldInput(initial: string, apply: () => void, close?: () => void): HTMLInputElement {
  const input = node("input", "comparison-filter__search");
  input.type = "search";
  input.autocomplete = "off";
  input.value = initial;
  input.placeholder = t("查找对比项，如重量、Guard", "Find a row, e.g. Weight or 力气");
  input.setAttribute("aria-label", t("按中英文名称查找对比项", "Find rows by Chinese or English name"));
  input.oninput = apply;
  input.onkeydown = event => {
    if (event.key !== "Escape" || event.isComposing || (!input.value && !close)) return;
    event.preventDefault();
    event.stopPropagation();
    if (!input.value) close?.();
    else { input.value = ""; apply(); }
  };
  return input;
}

function captionSearch(table: HTMLTableElement, state: ComparisonFilterState): void {
  const rows = [...table.tBodies[0]!.rows];
  if (rows.length < LONG_TABLE) return;
  const key = table.classList.contains("comparison-table--facts") ? "factsQuery" : "query";
  const filter = fieldMatcher(rows);
  const toggle = node("button", "button button--quiet comparison-field-toggle");
  toggle.type = "button";
  const panel = node("div", "comparison-field-panel");
  panel.id = "compare-fields-" + ++searchPanelNumber;
  toggle.setAttribute("aria-controls", panel.id);
  const status = node("span", "muted");
  status.setAttribute("role", "status");
  const input = fieldInput(state[key] ?? "", apply, () => show(false));
  const title = t("查找对比项", "Find rows");
  function apply() {
    state[key] = input.value;
    const count = filter(input.value);
    status.textContent = count ? t("显示 " + count + " / " + rows.length + " 项", "Showing " + count + " of " + rows.length)
      : t("没有匹配的对比项，清空可恢复全部。", "No matching rows. Clear the search to show all.");
  }
  function show(open: boolean, focus = true) {
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    toggle.textContent = open ? t("清空并收起", "Clear and close") : title;
    if (!open) input.value = "";
    apply();
    if (focus) {
      const target = open ? input : toggle;
      target.focus({ preventScroll: true });
      target.scrollIntoView?.({ block: "nearest", behavior: "instant" });
    }
  }
  toggle.onclick = () => show(Boolean(panel.hidden));
  panel.append(input, status);
  table.caption!.append(toggle, panel);
  show(Boolean(input.value), false);
}

function differencesToolbar(table: HTMLTableElement, state: ComparisonFilterState): HTMLElement | null {
  const rows = [...table.tBodies[0]!.rows];
  if (rows.length < 2 || table.dataset.delta !== "true") return null;
  if (table.classList.contains("comparison-wearables") && rows.length <= 4) return null;
  const toolbar = node("div", "comparison-filter");
  toolbar.setAttribute("role", "group");
  toolbar.setAttribute("aria-label", t("指标筛选", "Filter stats"));
  const buttons = node("div", "comparison-filter__buttons");
  const status = node("span", "muted comparison-filter__status");
  status.setAttribute("role", "status");
  const filterRows = fieldMatcher(rows);
  const search = rows.length >= LONG_TABLE ? fieldInput(state.query ?? "", apply) : null;
  const matches = (row: HTMLTableRowElement, mode?: string) =>
    mode === "all" || row.dataset.result === mode
    || (mode === "changes" && (row.dataset.result === "different" || row.dataset.result === "text"));
  function apply() {
    state.query = search?.value ?? "";
    const visible = filterRows(state.query, row => matches(row, state.mode));
    for (const button of buttons.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.dataset.compareFilter === state.mode));
    }
    status.textContent = !visible ? t("没有匹配项。清空搜索或切换筛选。", "No matches. Clear the search or change the filter.")
      : state.query || state.mode !== "all" ? t(`显示 ${visible} / ${rows.length} 项`, `Showing ${visible} of ${rows.length}`)
      : state.raw ? t("差值按原始参数计算，显示至小数点后五位。", "Differences use raw parameters, displayed to five decimal places.")
      : t("差值按显示值计算，正负只代表增减。", "Differences use displayed values. Signs indicate direction only.");
  }
  let selected = "all";
  for (const [filter, label] of [
    ["all", t("全部", "All")], ["changes", t("只看不同", "All changes")], ["different", t("数值变化", "Stat changes")],
    ["text", t("文字变化", "Text changes")], ["missing", t("仅单侧", "One side only")],
  ] as const) {
    if (filter === "changes" && !["different", "text"].every(mode => rows.some(row => matches(row, mode)))) continue;
    const count = rows.filter(row => matches(row, filter)).length;
    if (!count && filter !== "different") continue;
    const button = node("button", "button button--quiet", label + " " + count);
    button.type = "button";
    button.dataset.compareFilter = filter;
    button.disabled = count === 0;
    if (count && state.mode === filter) selected = filter;
    button.onclick = () => { state.mode = filter; apply(); };
    buttons.append(button);
  }
  toolbar.append(buttons);
  if (search) toolbar.append(search);
  toolbar.append(status);
  state.mode = selected;
  apply();
  return toolbar;
}

export function renderComparisonData(
  host: HTMLElement, responses: Pair, slots: [CompareSlot, CompareSlot],
  names: [string, string], group: CompareGroup, guide: boolean,
  filter: ComparisonFilterState = {},
  resetSettings?: () => void,
  gear?: WearableComparison,
): void {
  const issue = isTextGroup(group) || group === "skill" ? undefined : comparisonBlocker(group, slots, responses);
  const basis = issue ? false : filter;
  if (issue) {
    const notice = node("p", "comparison-scope comparison-notice", issue.message);
    const differentMode = (group === "armor" || group === "talisman")
      && (slots[0].context ?? "pve") !== (slots[1].context ?? "pve");
    if ((issue.reset || differentMode) && resetSettings) {
      const reset = node("button", "button button--quiet", t("用基础档对比", "Use base settings"));
      reset.type = "button";
      reset.dataset.action = "compare-base-settings";
      reset.onclick = resetSettings;
      notice.append(" ", reset);
    }
    host.append(notice);
  }
  if (guide || isTextGroup(group)) {
    if (guide) host.append(node("p", "comparison-scope", t(
      "含 Mod 图鉴资料，优先展示两侧共有的项目。未收录的数值保留为未知。",
      "Shared fields appear first. Missing values in mod guides remain unknown.",
    )));
    const numbers = guide && basis ? guideNumbers(responses, slots, group) : [];
    if (numbers.length) {
      const stats = createComparisonTable(t("已收录的基础数值", "Recorded base values"), names, numbers, basis);
      const toolbar = differencesToolbar(stats, filter);
      if (toolbar) host.append(toolbar);
      host.append(stats);
    }
    const table = createComparisonTable(t("词条资料对照", "Entry details"), names, [], false, profileRows(responses, slots, group));
    table.classList.add("comparison-table--facts");
    captionSearch(table, filter);
    host.append(table);
    return;
  }
  const [left, right] = responses;
  if (group === "weapon") {
    renderWeaponComparison(host, responses, slots, names, [weaponStat(left), weaponStat(right)], basis, Boolean(filter.raw));
  } else if (group === "armor") {
    renderArmorComparison(host, names, [firstStat(left, "armor"), firstStat(right, "armor")], basis, gear);
  } else if (group === "talisman") {
    renderTalismanComparison(host, responses, names, basis, gear);
  } else if (group === "spell") {
    renderSpellComparison(host, responses, names, basis);
  } else if (group === "skill") {
    renderSkillComparison(host, responses, names);
  } else if (group === "enemy") {
    renderEnemyComparison(host, names, [enemyStats(left)[slots[0].phase ?? 0], enemyStats(right)[slots[1].phase ?? 0]], basis);
  }
  const table = host.querySelector<HTMLTableElement>("table.comparison-table");
  if (table) {
    if (gear) table.classList.add("comparison-wearables");
    const toolbar = differencesToolbar(table, filter);
    if (toolbar) table.before(toolbar);
    else captionSearch(table, filter);
  }
}

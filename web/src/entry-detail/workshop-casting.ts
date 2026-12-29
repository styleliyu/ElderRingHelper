import { enchantmentGroup } from "../api/enchantment-medium";
import type { DetailStat } from "../api/types";
import { attributes, type Attribute } from "../api/weapon-matrix";
import { element, textLink } from "../dom";
import { AFFINITY_LABELS_ZH, displayEntryNames } from "../i18n";
import type { PlayerStats } from "../player-stats";
import { entryHash } from "../router";
import { floorDisplayedStat } from "../stat-display";
import { mechanicLabel, statContext } from "./entry-summary";
import { spellCost, type EffectLink } from "./weapon-coating";
import "./workshop-casting.css";

export interface CastingConditions {
  sorcery: boolean;
  incantation: boolean;
  spell_scaling?: { curve: number[]; attributes: Attribute[] } | null;
  casting_spells?: EffectLink[] | null;
}

interface Catalyst {
  stat: DetailStat;
  row: CastingConditions;
}

const spellFields = ["intelligence", "faith", "arcane"] as const;

function validScore(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 1 && value <= 99;
}

function castingData(stat: DetailStat, row?: CastingConditions) {
  const scaling = row?.spell_scaling;
  const { requirements, scaling_coefficients: coefficients, not_applicable_fields: omitted } = stat;
  if (!row || typeof row.sorcery !== "boolean" || typeof row.incantation !== "boolean"
    || (!row.sorcery && !row.incantation) || !scaling || !Array.isArray(scaling.curve)
    || scaling.curve.length !== 99 || scaling.curve[0] !== 0 || scaling.curve[98] !== 1
    || !Array.isArray(scaling.attributes) || !scaling.attributes.length
    || stat.context !== "shared" || stat.game_version !== "1.17.1" || stat.projection_version !== "p10-equipment-v1"
    || !stat.affinity || !Object.hasOwn(AFFINITY_LABELS_ZH, stat.affinity)
    || stat.upgrade_level == null || !Number.isSafeInteger(stat.upgrade_level)
    || stat.upgrade_level < 0 || stat.upgrade_level > 25
    || !requirements || Array.isArray(requirements) || !coefficients || Array.isArray(coefficients)
    || (omitted != null && !Array.isArray(omitted))) return;
  const fields = attributes.filter(key => scaling.attributes.includes(key));
  if (fields.length !== scaling.attributes.length) return;
  let previous = 0;
  for (const value of scaling.curve) {
    if (!Number.isFinite(value) || value < previous) return;
    previous = value;
  }
  const needs: PlayerStats = {};
  for (const key of attributes) {
    const need = requirements[key];
    if ((need !== 0 && !validScore(need)) || omitted?.includes("requirements")
      || omitted?.includes("requirements." + key)) return;
    if (need > 0) needs[key] = need;
    if (!fields.includes(key)) continue;
    const coefficient = coefficients[key];
    if (!coefficient || !Number.isFinite(coefficient) || coefficient <= 0 || omitted?.includes("scaling_coefficients")
      || omitted?.includes("scaling_coefficients." + key)) return;
  }
  return { fields, needs, coefficients, curve: scaling.curve };
}

type CastingData = NonNullable<ReturnType<typeof castingData>>;

export function castingAttributes(stat: DetailStat, row?: CastingConditions): Attribute[] {
  return castingData(stat, row)?.fields ?? [];
}

function meetsRequirements(needs: PlayerStats, points: PlayerStats) {
  return attributes.every(key => {
    const score = points[key];
    return score === undefined ? !needs[key] : validScore(score) && score >= (needs[key] ?? 0);
  });
}

function singleHandCasting(data: CastingData, points: PlayerStats | null) {
  const { needs, fields, coefficients, curve } = data;
  if (!points || !meetsRequirements(needs, points) || fields.some(key => !points[key])) return;
  const rawAt = (change?: Attribute, target?: number) => 100 * (1 + fields.reduce((sum, key) => {
    const score = key === change ? target! : points[key]!;
    return sum + coefficients[key]! * curve[score - 1]!;
  }, 0));
  const raw = rawAt();
  if (!Number.isFinite(raw) || raw > Number.MAX_SAFE_INTEGER) return;
  const value = floorDisplayedStat(raw);
  const gains: PlayerStats = {};
  const increases: PlayerStats = {};
  for (const key of fields) {
    const score = points[key]!;
    for (let next = score + 1; next <= 99; next++) {
      const future = rawAt(key, next);
      if (!Number.isFinite(future) || future > Number.MAX_SAFE_INTEGER) return;
      const gain = floorDisplayedStat(future) - value;
      if (next === score + 1) gains[key] = gain;
      if (gain > 0) {
        increases[key] = next;
        break;
      }
    }
  }
  return { raw, value, gains, increases };
}

type Estimate = NonNullable<ReturnType<typeof singleHandCasting>>;

export function castingEstimate(
  stat: DetailStat, row?: CastingConditions, points: PlayerStats | null = null, twoHanded = false,
) {
  const data = castingData(stat, row);
  if (!data || twoHanded) return;
  const estimate = singleHandCasting(data, points);
  if (estimate) return { value: estimate.value, gains: estimate.gains, increases: estimate.increases };
}

function verifiedSpell(row: CastingConditions, spell: EffectLink) {
  const group = enchantmentGroup(spell?.id);
  if ((group !== "sorcery" && group !== "incantation") || !row[group] || typeof spell.name !== "string"
    || !spell.name.trim() || (spell.name_en !== null && typeof spell.name_en !== "string")) return;
  const cost = spellCost(spell);
  const bonus = spell.spell_bonus;
  if (!cost || !bonus || !Number.isSafeInteger(bonus.amount) || bonus.amount <= 0) return;
  const { attribute, field } = bonus;
  if (attribute === undefined) {
    if (field !== (group === "sorcery" ? "frost" : "poison")) return;
  } else if (group === "sorcery" ? attribute !== "intelligence" || field !== "magic"
    : attribute !== "faith" || !["fire", "holy", "lightning"].includes(field)) return;
  return { spell, cost, bonus };
}

type Spell = NonNullable<ReturnType<typeof verifiedSpell>>;

function knownSpells(row: CastingConditions): Spell[] {
  const spells = row.casting_spells;
  if (!Array.isArray(spells) || spells.length > 9) return [];
  const seen = new Set<string>();
  const result: Spell[] = [];
  for (const spell of spells) {
    const checked = verifiedSpell(row, spell);
    if (!checked || seen.has(spell.id)) return [];
    seen.add(spell.id);
    result.push(checked);
  }
  return result;
}

function bonusFor(data: CastingData, estimate: Estimate | undefined, points: PlayerStats, { cost, bonus }: Spell) {
  if (!meetsRequirements(data.needs, points) || !meetsRequirements(cost.requirements, points)) return;
  const { attribute, field, amount } = bonus;
  if (!attribute) return { key: "status_buildup", field, amount } as const;
  if (!estimate || data.fields.length !== 1 || data.fields[0] !== attribute) return;
  // Elemental buffs use the catalyst's unrounded scaling, before the display truncation.
  const increase = floorDisplayedStat(amount * estimate.raw / 100);
  if (Number.isSafeInteger(increase)) return { key: "attack_power", field, amount: increase } as const;
}

export function castingBonus(stat: DetailStat, row: CastingConditions, points: PlayerStats | null, spell: EffectLink) {
  const data = castingData(stat, row);
  const target = verifiedSpell(row, spell);
  if (!data || !target || !points) return;
  const source = knownSpells(row).find(record => record.spell.id === spell.id);
  if (!source || source.spell.name !== spell.name || source.spell.name_en !== spell.name_en
    || target.cost.fp !== source.cost.fp || target.cost.slots !== source.cost.slots
    || spellFields.some(key => source.cost.requirements[key] !== target.cost.requirements[key])
    || target.bonus.field !== source.bonus.field || target.bonus.attribute !== source.bonus.attribute
    || target.bonus.amount !== source.bonus.amount) return;
  return bonusFor(data, singleHandCasting(data, points), points, source);
}

function kind(row: CastingConditions) {
  return row.sorcery && row.incantation ? "魔法与祷告" : row.sorcery ? "魔法" : "祷告";
}

function spellList(spells: Spell[], data: CastingData, points: PlayerStats | null, estimate?: Estimate) {
  const details = element("details", "casting-spells");
  const limited = spells.some(({ bonus }) => bonus.attribute
    && (data.fields.length !== 1 || data.fields[0] !== bonus.attribute));
  details.append(element("summary", undefined, "给右手武器附魔 · " + spells.length),
    element("small", "muted", limited ? "需持可附魔的武器。元素增量仅估算与法术相符的单属性触媒。"
      : "需持可附魔的武器。仅估算攻击力增量和基础异常累积。"));
  const list = element("ul");
  for (const record of spells) {
    const { spell, cost } = record;
    const entry = element("li");
    const link = textLink(entryHash(spell.id), displayEntryNames(spell.name, spell.name_en).primary);
    const needs = spellFields.filter(key => cost.requirements[key] > 0);
    const requirement = needs.map(key => mechanicLabel(key) + " " + cost.requirements[key]);
    const costText = [...requirement, cost.fp + " FP", cost.slots + " 个记忆格"].join(" · ");
    const bonus = points && bonusFor(data, estimate, points, record);
    entry.append(link);
    if (bonus) {
      const label = mechanicLabel(bonus.field) + (bonus.key === "attack_power" ? "攻击力" : "基础累积");
      entry.append(element("strong", undefined, label + " +" + bonus.amount));
    } else if (points && meetsRequirements(data.needs, points)) {
      const missing = needs.filter(key => (points[key] ?? 0) < cost.requirements[key]);
      if (missing.length) entry.append(element("span", "muted", missing.map(key =>
        points[key] ? mechanicLabel(key) + "差 " + (cost.requirements[key] - points[key]!) + " 点"
          : "待填" + mechanicLabel(key)).join("、")));
    }
    entry.append(element("small", "muted", costText));
    list.append(entry);
  }
  details.append(list);
  return details;
}

export function castingPanel(
  stat: DetailStat, row: CastingConditions | undefined, points: PlayerStats | null,
  twoHanded = false, previous?: HTMLElement,
): HTMLElement | undefined {
  if (!row || (!row.sorcery && !row.incantation)) return;
  const data = castingData(stat, row);
  const panel = element("div", "workshop-casting");
  const label = "单手" + kind(row) + "补正";
  if (!data || twoHanded) {
    panel.append(element("span", "muted", twoHanded ? "切换至单手查看施法补正" : label + "暂无法估算"));
    return panel;
  }
  const estimate = singleHandCasting(data, points);
  const summary = element("div", "casting-summary");
  summary.append(element("span", undefined, label + "估算"));
  if (estimate) {
    summary.append(element("strong", undefined, String(estimate.value)));
    for (const key of data.fields) {
      const gain = estimate.gains[key], next = estimate.increases[key];
      const text = gain == null ? "已满" : gain > 0 ? "+1 → 补正 +" + gain
        : next ? "到 " + next + " 时提升" : "至 99 不变";
      summary.append(element("span", "muted", mechanicLabel(key) + " " + text));
    }
  } else {
    const missing = attributes.filter(key => (data.needs[key] || data.fields.includes(key)) && !validScore(points?.[key]));
    summary.append(element("span", "muted", missing.length
      ? "在「我的属性」填写" + missing.map(key => mechanicLabel(key)).join("、") : "需满足触媒的单手属性需求"));
  }
  panel.append(summary);
  const spells = knownSpells(row);
  if (spells.length) {
    const details = spellList(spells, data, points, estimate);
    details.open = !!previous?.querySelector(".casting-spells[open]");
    panel.append(details);
  }
  return panel;
}

export function comparisonCasting(left: Catalyst, right: Catalyst) {
  const a = castingData(left.stat, left.row), b = castingData(right.stat, right.row);
  if (!a || !b || left.stat.affinity !== right.stat.affinity || left.stat.upgrade_level !== right.stat.upgrade_level) return;
  const fields = attributes.filter(key => a.fields.includes(key) || b.fields.includes(key));
  return {
    fields,
    render(scores: PlayerStats, names: [string, string]): HTMLElement {
      const first = singleHandCasting(a, scores), second = singleHandCasting(b, scores);
      if (!first || !second) return element("small", "muted", "填好属性并满足两侧的单手需求后，可对比施法补正。");
      const table = element("table", "compare-attack compare-casting");
      table.createCaption().textContent = "单手施法补正估算";
      const head = table.createTHead().insertRow();
      for (const name of [statContext(left.stat), ...names]) {
        const cell = element("th", undefined, name);
        cell.scope = "col";
        head.append(cell);
      }
      const body = table.createTBody();
      function add(label: string, valueA: string, valueB: string) {
        const header = element("th", undefined, label);
        header.scope = "row";
        body.insertRow().append(header, element("td", undefined, valueA), element("td", undefined, valueB));
      }
      add("施法补正", String(first.value), String(second.value));
      add("可施放", kind(left.row), kind(right.row));
      for (const key of fields) {
        if (scores[key] === 99) continue;
        const change = (estimate: Estimate) => estimate.gains[key] == null ? "—" : "+" + estimate.gains[key];
        add(mechanicLabel(key) + " +1", change(first), change(second));
      }
      const note = table.createTFoot().insertRow().insertCell();
      note.colSpan = 3;
      note.textContent = "仅比较触媒补正，实际伤害随法术而变。— 表示该属性不参与补正。";
      return table;
    },
  };
}

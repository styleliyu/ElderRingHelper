import type { DetailStat } from "../api/types";
import { attributes, matrixFields, type Attribute } from "../api/weapon-matrix";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";

type Damage = typeof matrixFields.attack_power[number];
type Channel = Partial<Record<Attribute, number>>;

export interface AttackScaling {
  curves: number[][];
  strength_curves?: Record<string, number[]>;
  channels: Partial<Record<Damage, Channel>>;
}

export interface AttackEstimate {
  attack: Record<Damage, number>;
  bonus: Partial<Record<Damage, number>>;
  nextPoint: PlayerStats;
  nextIncrease: PlayerStats;
}

function amount(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= Number.MAX_SAFE_INTEGER;
}

function validCurve(values: unknown, length: number, previous = 0): values is number[] {
  if (!Array.isArray(values) || values.length !== length) return false;
  for (const ratio of values) {
    if (!amount(ratio) || ratio < previous) return false;
    previous = ratio;
  }
  return true;
}

export function attackAttributes(stat: DetailStat, scaling?: AttackScaling | null): Attribute[] | undefined {
  const needs = stat.requirements;
  if (!scaling || !Array.isArray(scaling.curves) || !scaling.channels
    || typeof scaling.channels !== "object" || Array.isArray(scaling.channels)
    || stat.game_version !== "1.17.1" || stat.context !== "shared" || stat.projection_version !== "p10-equipment-v1"
    || !needs || Array.isArray(needs) || (stat.not_applicable_fields != null && !Array.isArray(stat.not_applicable_fields))) return;
  const omitted = (group: string, field: string) => stat.not_applicable_fields?.some(
    key => key === group || key === group + "." + field);
  const participating = new Set<Attribute>();
  for (const key of attributes) {
    const need = needs[key];
    if (omitted("requirements", key) || !amount(need) || !Number.isInteger(need) || need > 99) return;
  }
  for (const field of matrixFields.attack_power) {
    const base = stat.attack_power?.[field];
    if (!amount(base) || omitted("attack_power", field)) return;
    if (!base) continue;
    const channel = scaling.channels[field];
    if (!channel || typeof channel !== "object" || Array.isArray(channel)) return;
    for (const [name, index] of Object.entries(channel)) {
      const key = attributes.find(attr => attr === name);
      if (!key || !amount(index) || !Number.isInteger(index) || index >= scaling.curves.length) return;
      const curve = scaling.curves[index], coefficient = stat.scaling_coefficients?.[key];
      if (!validCurve(curve, 99) || !amount(coefficient)
        || omitted("scaling_coefficients", key)) return;
      if (coefficient) participating.add(key);
    }
  }
  return attributes.filter(key => participating.has(key));
}

// Without a verified extension, effective strength 99 corresponds to 66 actual points.
export const twoHandedStrengthLimit = 66;

// An empty map needs no extension. A missing map means at least one required tail is unverified.
function extendedStrengthCurves(stat: DetailStat, scaling: AttackScaling, twoHanded: boolean) {
  const curves = new Map<number, number[]>();
  if (!twoHanded || !stat.scaling_coefficients?.strength) return curves;
  const extensions = scaling.strength_curves;
  for (const field of matrixFields.attack_power) {
    if (!stat.attack_power?.[field]) continue;
    const index = scaling.channels[field]?.strength;
    if (index === undefined || curves.has(index)) continue;
    if (!extensions || typeof extensions !== "object" || Array.isArray(extensions)
      || !Object.hasOwn(extensions, String(index))) return;
    const tail = extensions[String(index)], curve = scaling.curves[index]!;
    if (!validCurve(tail, 49, curve[98])) return;
    curves.set(index, curve.concat(tail));
  }
  return curves;
}

export function strengthLimit(
  stat: DetailStat, scaling: AttackScaling | null | undefined, twoHanded: boolean,
): number {
  if (!twoHanded) return 99;
  return scaling && attackAttributes(stat, scaling) && extendedStrengthCurves(stat, scaling, twoHanded)
    ? 99 : twoHandedStrengthLimit;
}

export function strengthRequirement(need: number, twoHanded: boolean): number {
  return twoHanded ? Math.ceil(need * 2 / 3) : need;
}

export function singleHandAttack(
  stat: DetailStat, scaling: AttackScaling | null | undefined, points: PlayerStats | null,
): AttackEstimate | undefined {
  return attackEstimate(stat, scaling, points, false);
}

export function attackEstimate(
  stat: DetailStat, scaling: AttackScaling | null | undefined, points: PlayerStats | null, twoHanded: boolean,
): AttackEstimate | undefined {
  const needs = stat.requirements;
  if (!points || !scaling || !needs || Array.isArray(needs) || !attackAttributes(stat, scaling)) return;
  const strengthCurves = extendedStrengthCurves(stat, scaling, twoHanded);
  const strengthCap = strengthCurves ? 99 : twoHandedStrengthLimit;
  for (const key of attributes) {
    const need = needs[key], value = points[key];
    const limit = key === "strength" ? strengthCap : 99;
    if (!amount(need) || (value !== undefined && (!Number.isInteger(value) || value < 1 || value > limit))) return;
    const minimum = key === "strength" ? strengthRequirement(need, twoHanded) : need;
    if (minimum > 0 && (value == null || value < minimum)) return;
  }
  const curveIndex = (key: Attribute, level: number) =>
    (twoHanded && key === "strength" ? Math.floor(level * 1.5) : level) - 1;
  const attack = {} as Record<Damage, number>;
  const bonus: AttackEstimate["bonus"] = {};
  const nextPoint: PlayerStats = {};
  const nextIncrease: PlayerStats = {};
  for (const field of matrixFields.attack_power) {
    const base = stat.attack_power![field]!;
    attack[field] = base;
    if (!base) continue;
    const channel = scaling.channels[field]!;
    const growth: { key: Attribute; coefficient: number; level: number; curve: number[] }[] = [];
    for (const key of attributes) {
      const index = channel[key], coefficient = stat.scaling_coefficients?.[key];
      if (index === undefined || !coefficient) continue;
      const curve = (key === "strength" ? strengthCurves?.get(index) : undefined) ?? scaling.curves[index]!;
      const level = points[key];
      if (!level) return;
      const ratio = curve[curveIndex(key, level)];
      if (!amount(ratio)) return;
      growth.push({ key, coefficient, level, curve });
    }
    const rateAt = (change?: Attribute, target?: number) => growth.reduce((sum, { key, coefficient, level, curve }) => {
      const value = key === change && target !== undefined ? target : level;
      return sum + coefficient * curve[curveIndex(key, value)]!;
    }, 0);
    const rate = rateAt();
    const total = base + base * rate;
    if (!amount(total)) return;
    attack[field] = total;
    bonus[field] = base * rate;
    for (const { key, level } of growth) {
      const limit = key === "strength" ? strengthCap : 99;
      for (let target = level + 1; target <= limit; target++) {
        const future = base + base * rateAt(key, target);
        if (!amount(future)) return;
        const gain = floorDisplayedStat(future) - floorDisplayedStat(total);
        if (target === level + 1) nextPoint[key] = (nextPoint[key] ?? 0) + gain;
        if (gain > 0) {
          nextIncrease[key] = Math.min(nextIncrease[key] ?? target, target);
          break;
        }
      }
    }
  }
  return { attack, bonus, nextPoint, nextIncrease };
}

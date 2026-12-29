import type { DetailStat } from "../api/types";
import { attributes } from "../api/weapon-matrix";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";
import { strengthRequirement } from "./workshop-attack";

const channels = ["bleed", "poison", "sleep", "madness"] as const;
export type StatusChannel = typeof channels[number];

export interface StatusScaling {
  curves: number[][];
  channels: Partial<Record<StatusChannel, number>>;
}

export type StatusEstimate = Partial<Record<StatusChannel, { base: number; value: number; bonus: number }>>;

function amount(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= Number.MAX_SAFE_INTEGER;
}

function growthAt(curve: number[] | undefined, arcane: number) {
  if (!Array.isArray(curve) || curve.length !== 99) return;
  let previous = 0;
  for (const ratio of curve) {
    if (!amount(ratio) || ratio < previous) return;
    previous = ratio;
  }
  return curve[arcane - 1];
}

// The selected uncoated row already includes reinforcement in both buildup and Arcane scaling.
export function estimateStatus(
  stat: DetailStat, scaling: StatusScaling | null | undefined, points: PlayerStats | null, twoHanded: boolean,
): StatusEstimate | undefined {
  const { requirements, status_buildup: buildup, not_applicable_fields: omitted } = stat;
  if (!points || !scaling || !Array.isArray(scaling.curves) || !scaling.channels
    || typeof scaling.channels !== "object" || Array.isArray(scaling.channels) || typeof twoHanded !== "boolean"
    || stat.game_version !== "1.17.1" || stat.context !== "shared" || stat.projection_version !== "p10-equipment-v1"
    || !requirements || Array.isArray(requirements) || !buildup || Array.isArray(buildup)
    || (omitted != null && (!Array.isArray(omitted) || omitted.some(key => typeof key !== "string")))) return;
  const missing = (group: string, key: string) => omitted?.includes(group) || omitted?.includes(group + "." + key);
  for (const key of attributes) {
    const need = requirements[key], score = points[key];
    if (missing("requirements", key) || !amount(need) || !Number.isInteger(need) || need > 99
      || (score !== undefined && (!Number.isInteger(score) || score < 1 || score > 99))) return;
    const minimum = key === "strength" ? strengthRequirement(need, twoHanded) : need;
    if (minimum > 0 && (score === undefined || score < minimum)) return;
  }
  const arcane = points.arcane, coefficient = stat.scaling_coefficients?.arcane;
  if (!arcane || missing("scaling_coefficients", "arcane") || !amount(coefficient) || !coefficient) return;

  const result: StatusEstimate = {};
  for (const channel of channels) {
    const index = scaling.channels[channel], base = buildup[channel];
    if (!Object.hasOwn(scaling.channels, channel) || index === undefined || !Number.isSafeInteger(index)
      || index < 0 || index >= scaling.curves.length || missing("status_buildup", channel)
      || !amount(base) || !base) continue;
    const ratio = growthAt(scaling.curves[index], arcane);
    if (ratio === undefined) continue;
    const total = base * (1 + coefficient * ratio);
    if (!amount(total)) continue;
    const value = floorDisplayedStat(total);
    result[channel] = { base, value, bonus: value - floorDisplayedStat(base) };
  }
  return Object.keys(result).length ? result : undefined;
}

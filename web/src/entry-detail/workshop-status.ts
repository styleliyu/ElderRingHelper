import type { DetailStat } from "../api/types";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";
import { amount, meetsRequirements, validCurve, validScaling, weaponRequirements } from "./workshop-attack";

const channels = ["bleed", "poison", "sleep", "madness"] as const;
export type StatusChannel = typeof channels[number];

export interface StatusScaling {
  curves: number[][];
  channels: Partial<Record<StatusChannel, number>>;
}

export type StatusEstimate = Partial<Record<StatusChannel, { base: number; value: number; bonus: number }>>;

// The selected uncoated row already includes reinforcement in both buildup and Arcane scaling.
export function estimateStatus(
  stat: DetailStat, scaling: StatusScaling | null | undefined, points: PlayerStats | null, twoHanded: boolean,
): StatusEstimate | undefined {
  const buildup = stat.status_buildup;
  if (!points || !scaling || !validScaling(scaling) || typeof twoHanded !== "boolean"
    || !buildup || Array.isArray(buildup)) return;
  const checked = weaponRequirements(stat);
  if (!checked || !meetsRequirements(checked.needs, points, twoHanded)) return;
  const { omitted: missing } = checked;
  const arcane = points.arcane, coefficient = stat.scaling_coefficients?.arcane;
  if (!arcane || missing("scaling_coefficients", "arcane") || !amount(coefficient) || !coefficient) return;

  const result: StatusEstimate = {};
  for (const channel of channels) {
    const index = scaling.channels[channel], base = buildup[channel];
    if (!Object.hasOwn(scaling.channels, channel) || index === undefined || !Number.isSafeInteger(index)
      || index < 0 || index >= scaling.curves.length || missing("status_buildup", channel)
      || !amount(base) || !base) continue;
    const curve = scaling.curves[index];
    if (!validCurve(curve)) continue;
    const total = base * (1 + coefficient * curve[arcane - 1]!);
    if (!amount(total)) continue;
    const value = floorDisplayedStat(total);
    result[channel] = { base, value, bonus: value - floorDisplayedStat(base) };
  }
  return Object.keys(result).length ? result : undefined;
}

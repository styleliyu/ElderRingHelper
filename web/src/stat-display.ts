export function floorDisplayedStat(value: number): number {
  // A decimal product can land one representable step below an integer (100 × 1.13).
  const upper = Math.ceil(value);
  return upper - value <= Math.abs(value) * Number.EPSILON ? upper : Math.floor(value);
}

export function scalingDifference(current: number, reference: number): number {
  // Each coefficient comes from a multiplication and a division with their own rounding.
  const difference = current - reference;
  const tolerance = 2 * Number.EPSILON * Math.max(Math.abs(current), Math.abs(reference));
  return Math.abs(difference) <= tolerance ? 0 : difference;
}

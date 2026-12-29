// These guide regions refer to an earlier stop, not the location of the action.
// Suppress only the disputed pair, so a corrected mapping can be shown as-is.
const conflictingRegions = new Map([
  ["er:quest:alexander:stage:s7", "er:place:65000"],
  ["er:quest:boggart:stage:s3", "er:place:62000"],
  ["er:quest:latenna:stage:s3", "er:place:62000"],
  ["er:quest:latenna:stage:s4", "er:place:62000"],
]);

export function showTrackerRegion(stage: string, location: string) {
  return conflictingRegions.get(stage) !== location;
}

import type { MapGraces } from "./map-routes";
import type { EntryIdentity } from "./types";

type ReadGraces = (endpoint: "graces", query: URLSearchParams, signal: AbortSignal) => Promise<MapGraces>;

export async function graceForPlace(
  mapPage: ReadGraces, entry: EntryIdentity, build: string, signal: AbortSignal,
) {
  const name = entry.name_zh?.trim() || entry.name_en?.trim();
  if (entry.entity_type !== "location" || !name || name.length > 120 || signal.aborted) return;
  const result = await mapPage("graces", new URLSearchParams({ q: name, limit: "50" }), signal);
  if (signal.aborted || result.dataset_id !== "eldenring" || result.build_id !== build
    || result.availability !== "available" || result.next_cursor) return;
  const matches = result.items.filter(item => item.identity === "entity" && item.entity_id === entry.entity_id);
  if (matches.length === 1) return matches[0];
}

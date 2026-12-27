import type { DatasetChoice, DatasetComparisonResponse } from "../api/types";

export function matchesQuery(
  response: DatasetComparisonResponse, dataset: string, entityId: string, active: Map<string, DatasetChoice>,
): boolean {
  const current = (id: string, revision: string): boolean => {
    const release = active.get(id)?.release;
    return release?.game === "eldenring" && release.dataset === id && release.release === revision;
  };
  return response.dataset_id === dataset && response.entity_id === entityId && Array.isArray(response.items)
    && response.items.every(({ original, target, status, fields }) => {
      if (!current(original.dataset_id, original.release) || !current(target.dataset_id, target.release)
        || original.dataset_id !== "eldenring" || target.dataset_id === "eldenring"
        || !original.entity_id || !original.release || !target.release || !Array.isArray(fields)) return false;
      const origin = dataset === "eldenring" ? original : target;
      if (origin.dataset_id !== dataset || origin.entity_id !== entityId) return false;
      return status === "matched" ? Boolean(target.entity_id) : status === "removed" && target.entity_id === null;
    });
}

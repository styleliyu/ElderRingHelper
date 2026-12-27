import type { Basemap } from "./world-tiles";

export const testMap: Basemap = {
  dataset_id: "eldenring", build_id: "version", revision: "b".repeat(64), tile_size: 512,
  layers: (["M00", "M01", "M10"] as const).map(id => ({
    id, width: 10000, height: 10000, origin_x: 0, origin_y: 0, scale: 1, max_level: 5,
  })),
};

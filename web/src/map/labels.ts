import { t } from "../i18n";
import type { SpatialScope } from "./spatial";
import type { Landmark } from "./world-points";

export const layerName = (layer: SpatialScope["map_layer"]) => layer === "lands_between" ? t("交界地地表", "Lands Between")
  : layer === "underground" ? t("地下", "Underground") : t("幽影之地", "Realm of Shadow");
export const sheetName = (space: SpatialScope) => layerName(space.map_layer) + t(" · 楼层 ", " · Floor ") + space.floor;
export const scopeLabel = (scope: Landmark["scope"]) =>
  scope === "base" ? t("本篇", "Base game") : scope === "dlc" ? "DLC" : t("归属待核实", "Scope unknown");

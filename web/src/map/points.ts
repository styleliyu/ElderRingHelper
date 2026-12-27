import { sheetKey, type MapPoints, type MapSheet } from "../api/map-points";
import { t } from "../i18n";
import { mountSpatialView, type SpatialViewOptions, type SpatialViewState } from "./spatial-view";

function layerName(sheet: MapSheet, ordinal: number) {
  const { space, source } = sheet;
  const layer = space.map_layer === "underground" ? t("地下", "Underground")
    : space.map_layer === "realm_of_shadow" ? t("幽影之地", "Realm of Shadow") : t("交界地地表", "Lands Between");
  const entry = source.routes[0]!;
  const name = t(entry.name, entry.name_en || entry.name);
  const floor = t("楼层 " + space.floor, "Floor " + space.floor);
  return [ordinal + ". " + layer, floor, name + (source.routes.length > 1 ? " …" : "")].join(" · ");
}

export function showPoints(
  host: HTMLElement, data: MapPoints, initial: SpatialViewState | undefined,
  onStateChange: (state: SpatialViewState) => void, onOpen: SpatialViewOptions["onOpen"], signal: AbortSignal,
) {
  if (signal.aborted || !data.sheets.length) return;
  const label = document.createElement("label");
  label.className = "map-sheet-picker";
  const title = document.createElement("span");
  title.textContent = t("已核验的相对位置", "Verified relative positions");
  const note = document.createElement("small");
  note.textContent = t("仅标出已核验的拾取点与宝箱。下方文字列表保留全部线索。",
    "Only verified pickups and chests are marked. The list below includes all clues.");
  const select = document.createElement("select");
  select.setAttribute("aria-label", t("选择位置图与楼层", "Select a map and floor"));
  for (const [i, sheet] of data.sheets.entries()) select.add(new Option(layerName(sheet, i + 1), String(i)));
  select.selectedIndex = Math.max(0, initial ? data.sheets.findIndex(s => sheetKey(s.space) === sheetKey(initial)) : 0);
  label.append(title);
  if (data.sheets.length > 1) label.append(select);
  label.append(note);
  const panel = document.createElement("div");
  host.replaceChildren(label, panel);
  let dispose: (() => void) | undefined;
  const draw = (restore?: SpatialViewState) => {
    dispose?.();
    const sheet = data.sheets[select.selectedIndex];
    if (!sheet || signal.aborted) return;
    dispose = mountSpatialView(panel, { ...sheet, initialState: restore, onOpen, onStateChange });
    if (!restore) onStateChange({ ...sheet.space, center_x: sheet.space.width / 2, center_y: sheet.space.height / 2,
      zoom: 1, page: 0 });
  };
  select.onchange = () => draw();
  signal.addEventListener("abort", () => {
    select.onchange = null;
    dispose?.();
    host.replaceChildren();
  }, { once: true });
  draw(initial);
}

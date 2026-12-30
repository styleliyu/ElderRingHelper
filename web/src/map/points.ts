import { element } from "../dom";
import { sheetKey, type MapPoints, type MapSheet } from "../api/map-points";
import { t } from "../i18n";
import { mountSpatialView, type SpatialViewOptions, type SpatialViewState } from "./spatial-view";
import { sheetName } from "./labels";

function sheetOption(sheet: MapSheet, ordinal: number) {
  const { space, source } = sheet;
  const entry = source.routes[0]!;
  const name = t(entry.name, entry.name_en || entry.name);
  return ordinal + ". " + sheetName(space) + " · " + name + (source.routes.length > 1 ? " …" : "");
}

export function showPoints(
  host: HTMLElement, data: MapPoints, initial: SpatialViewState | undefined,
  onStateChange: (state: SpatialViewState) => void, onOpen: SpatialViewOptions["onOpen"], signal: AbortSignal,
) {
  if (signal.aborted || !data.sheets.length) return;
  const label = element("label", "map-sheet-picker");
  const title = element("span", undefined, t("已核验的相对位置", "Verified relative positions"));
  const note = element("small", undefined, t("仅标出已核验的拾取点与宝箱。", "Only verified pickups and chests are marked."));
  const select = element("select");
  select.ariaLabel = t("选择位置图与楼层", "Select a map and floor");
  for (const [i, sheet] of data.sheets.entries()) select.add(new Option(sheetOption(sheet, i + 1), String(i)));
  select.selectedIndex = Math.max(0, initial ? data.sheets.findIndex(s => sheetKey(s.space) === sheetKey(initial)) : 0);
  label.append(title);
  if (data.sheets.length > 1) label.append(select);
  label.append(note);
  const panel = element("div");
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

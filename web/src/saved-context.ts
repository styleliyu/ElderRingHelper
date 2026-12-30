import { element } from "./dom";
import type { DatasetChoice } from "./api/types";
import { datasetFullName, datasetIds, datasetReferenceLabel, datasetShortName, datasetVersion } from "./dataset-selection";
import { isEn, t } from "./i18n";
import { datasetHref } from "./router";

type SavedDataset = Pick<DatasetChoice, "id"> & Partial<DatasetChoice>;
export type SavedDatasets = readonly SavedDataset[] | null;
export type SavedCompare = (id: string, label: string, entryType?: string) => HTMLElement;

export interface SavedPageOptions {
  replace?: (hash: string) => void;
  workshopBuild?: Promise<string | undefined>;
  openLoadout?: boolean;
  tryOn?: { id: string; build: string; mode?: "pve" | "pvp" };
  onSwitchDataset?: (datasetId: string) => void;
  localTools?: (host: HTMLElement, signal: AbortSignal) => void;
  datasets?: SavedDatasets | Promise<SavedDatasets>;
  selected?: readonly string[];
  compareForDataset?: (datasetId: string) => SavedCompare | undefined;
  entryHref?: (datasetId: string, entityId: string) => string;
}

export function savedSource(id: string, choices?: SavedDatasets, position?: number) {
  const choice = choices?.find(item => item.id === id);
  const source = { ...choice, id, label: choice?.label || choice?.label_en || datasetReferenceLabel(id, position),
    available: choice?.available ?? Boolean(choice) };
  const name = datasetFullName(source);
  const short = datasetShortName(source);
  return {
    name: choice?.mod_collection ? short : name,
    short,
    version: datasetVersion(source),
    available: !choices || Boolean(choice && choice.available !== false),
    comparable: !id.endsWith("-guide") || Boolean(choice?.mod_collection),
  };
}

export function renderSavedContext(
  banner: HTMLElement,
  dataset: string,
  counts: ReadonlyMap<string, number>,
  choices?: SavedDatasets,
  onSwitch?: (datasetId: string) => void,
  selected: readonly string[] = [dataset],
): boolean {
  const byId = new Map(choices?.map(choice => [choice.id, choice]));
  const label = (id: string): string => savedSource(id, choices).name;
  const isAvailable = (id: string): boolean => choices === undefined ||
    (byId.has(id) && byId.get(id)?.available !== false);
  const active = choices === null || selected.some(isAvailable);
  const current = element("p", "saved-context-banner__current");
  current.textContent = selected.length > 1
    ? t(`已选 ${selected.length} 个资料库`, `${selected.length} libraries selected`)
    : isEn() ? `Showing saved items for: ${label(dataset)}` : `当前显示：${label(dataset)} 的收藏`;
  if (!active) current.append(t(" · 资料库暂不可用，收藏已保留", " · Dataset unavailable, saved items retained"));
  banner.replaceChildren(current);

  const others = element("div", "saved-context-banner__others");
  for (const [id, count] of counts) {
    if (selected.includes(id) || count <= 0) continue;
    const item = element("span", "saved-other-dataset");
    item.append(isEn() ? `Saved in ${label(id)} · ` : `${label(id)}的收藏 · `);
    if (!isAvailable(id) || !datasetIds([id]).length) {
      item.classList.add("saved-other-dataset--unavailable");
      item.append(t("暂不可用，收藏已保留", "Unavailable, saved items retained"));
    } else {
      const control = document.createElement(onSwitch ? "button" : "a");
      control.className = "text-link saved-switch-dataset";
      control.dataset.targetDataset = id;
      control.textContent = t("切换查看", "Switch");
      control.setAttribute("aria-label", isEn() ? `Switch to ${label(id)}` : `切换查看${label(id)}`);
      if (control instanceof HTMLButtonElement) {
        control.type = "button";
        control.onclick = () => onSwitch?.(id);
      } else {
        control.href = datasetHref(id, "#/saved");
      }
      item.append(control);
    }
    others.append(item);
  }
  if (others.childElementCount) banner.append(others);
  banner.hidden = active && selected.length === 1 && selected[0] === dataset && !others.childElementCount;
  return active;
}

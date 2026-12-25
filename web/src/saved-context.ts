import type { DatasetChoice } from "./api/types";
import { datasetDisplayLabel, isEn, t } from "./i18n";
import { datasetHref } from "./router";

type SavedDataset = Pick<DatasetChoice, "id"> & Partial<Pick<DatasetChoice, "available" | "label" | "label_en">>;
export type SavedDatasets = readonly SavedDataset[] | null;

export interface SavedPageOptions {
  onSwitchDataset?: (datasetId: string) => void;
  datasets?: SavedDatasets | Promise<SavedDatasets>;
}

export function renderSavedContext(
  banner: HTMLElement,
  dataset: string,
  counts: ReadonlyMap<string, number>,
  choices?: SavedDatasets,
  onSwitch?: (datasetId: string) => void,
): boolean {
  const byId = new Map(choices?.map(choice => [choice.id, choice]));
  const label = (id: string): string => {
    const choice = byId.get(id);
    return datasetDisplayLabel(id, choice?.label, choice?.label_en);
  };
  const isAvailable = (id: string): boolean => choices === undefined ||
    (byId.has(id) && byId.get(id)?.available !== false);
  const active = choices === null || isAvailable(dataset);
  const current = document.createElement("p");
  current.className = "saved-context-banner__current";
  current.textContent = isEn() ? `Showing saved items for: ${label(dataset)}` : `当前显示：${label(dataset)} 的收藏`;
  if (!active) current.append(t(" · 资料库暂不可用，收藏已保留", " · Dataset unavailable, saved items retained"));
  banner.replaceChildren(current);

  const others = document.createElement("div");
  others.className = "saved-context-banner__others";
  for (const [id, count] of counts) {
    if (id === dataset || count <= 0) continue;
    const item = document.createElement("span");
    item.className = "saved-other-dataset";
    item.append(isEn() ? `${count} saved in ${label(id)} · ` : `${label(id)}中还有 ${count} 条收藏 · `);
    if (!isAvailable(id)) {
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
  return active;
}

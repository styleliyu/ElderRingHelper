import { compareGroupForType } from "../compare-fields";
import { compareSlotsHash, normalizeDatasetParam } from "../compare-state";
import { button, statusElement } from "../dom";
import { displayEntryNames, t } from "../i18n";
import { resolveRoute } from "../router";
import type { SavedItem, SavedLibrary, SavedRecord } from "../saved";
import type { CropPick, CropReview } from "./icon-query";
import { ownsEntry } from "./multi-icon-source";
import type { VisualResponse } from "./visual";

export interface IconSaveScope {
  library?: SavedLibrary;
  current: (owner: string) => boolean;
  canCompare?: (owner: string) => boolean;
}

// A shared picture has several links. Only the link the reader chose identifies an entry.
export function pickedEntry(data: VisualResponse, hash: string): SavedItem | undefined {
  const { route } = resolveRoute(hash);
  if (route.kind !== "entry") return;
  let item: SavedItem | undefined;
  for (const card of data.cards) {
    if (!Array.isArray(card?.entries)) continue;
    for (const entry of card.entries) {
      if (entry?.id !== route.entityId) continue;
      if (!ownsEntry(data.dataset_id, entry.id, entry.type) || typeof entry.name !== "string"
        || (entry.name_en != null && typeof entry.name_en !== "string")) return;
      const label = displayEntryNames(entry.name, entry.name_en).primary;
      if ((!entry.name.trim() && !entry.name_en?.trim()) || /[\r\n\u001e]/.test(label)) return;
      if (item && (item.label !== label || item.entryType !== entry.type)) return;
      item = { kind: "entry", id: entry.id, entryType: entry.type, label };
    }
  }
  return item;
}

export function verifiedCropItem(review: CropReview, key: string, pick: CropPick, scope: IconSaveScope) {
  const result = review.records.get(key);
  const { owner, item, build, href } = pick;
  if (!result || result.pick !== pick || !owner || !build?.trim() || !scope.current(owner)
    || item?.kind !== "entry" || !item.entryType) return;
  const hit = result.hits.get(owner)?.data;
  if (!hit || hit.dataset_id !== owner || hit.build_id !== build) return;
  const verified = pickedEntry(hit, href.slice(href.indexOf("#")));
  if (!verified || verified.id !== item.id || verified.entryType !== item.entryType || verified.label !== item.label) return;
  return { owner, build, id: item.id, type: item.entryType, name: item.label };
}

export function mountIconSave(dialog: HTMLDialogElement, bar: HTMLElement, review: CropReview, scope: IconSaveScope) {
  const { library } = scope;
  const address = location.href;
  const save = button(t("收藏已选词条", "Save picked entries"));
  save.classList.add("icon-crop-save");
  save.hidden = true;
  const status = statusElement("small");
  status.tabIndex = -1;
  status.hidden = true;
  if (library) bar.append(save, status);
  const compare = button("对比所选");
  compare.classList.add("icon-crop-compare");
  compare.hidden = true;
  bar.append(compare);
  let picks = new Map<string, CropPick>();
  let unverified = false;
  function selected(forComparison = false) {
    const entries = new Map<string, SavedRecord>();
    for (const [key, pick] of picks) {
      if (!pick.item || !verifiedCropItem(review, key, pick, scope)) return [];
      const { owner, item } = pick;
      if (forComparison && (normalizeDatasetParam(owner, "") !== owner || scope.canCompare?.(owner) === false)) return [];
      const id = owner + ":" + item.id;
      const prior = entries.get(id)?.item;
      if (prior && (prior.entryType !== item.entryType || prior.label !== item.label)) return [];
      entries.set(id, { dataset: owner, item });
    }
    return [...entries.values()];
  }
  function comparison() {
    if (unverified || picks.size !== 2 || location.href !== address) return;
    const [a, b] = picks.values();
    if (!a || !b || (a.owner === b.owner && a.build !== b.build)) return;
    const [left, right] = selected(true);
    if (!left || !right) return;
    const group = compareGroupForType(left.item.entryType);
    if ((group !== "weapon" && group !== "armor" && group !== "talisman")
      || group !== compareGroupForType(right.item.entryType)) return;
    return compareSlotsHash([{ dataset: left.dataset, id: left.item.id }, { dataset: right.dataset, id: right.item.id }]);
  }
  function active(control: HTMLButtonElement) {
    return dialog.isConnected && dialog.open && !bar.inert && !bar.hidden && !control.hidden && !control.disabled
      && control.parentElement === bar && location.href === address;
  }
  compare.onclick = () => {
    if (!active(compare)) return;
    const hash = comparison();
    if (!hash) { compare.hidden = true; return; }
    location.hash = hash;
    dialog.close?.();
  };
  function reset() {
    status.hidden = true;
    status.textContent = "";
    save.disabled = false;
  }
  dialog.addEventListener("savedchange", reset);
  save.onclick = () => {
    if (!library || !active(save)) return;
    const entries = selected();
    if (!entries.length) {
      status.textContent = t("请重新确认选区结果。", "Check your picks again.");
      status.hidden = false;
      return;
    }
    const { added, failed } = library.mergeNew(entries);
    if (added) {
      save.dispatchEvent(new CustomEvent("savedchange", { bubbles: true }));
      if (!dialog.closest(".search-workspace")) {
        for (const control of dialog.querySelectorAll(".save-control")) control.dispatchEvent(new Event("refreshsaved"));
      }
    }
    save.disabled = !failed && entries.every(({ dataset, item }) => library.has(dataset, item));
    status.textContent = !save.disabled ? t("收藏未完成，请重试。", "Could not save all picks. Try again.")
      : added ? t("已加入收藏", "Saved") : t("已在收藏中", "Already saved");
    status.hidden = false;
    if (save.disabled) status.focus({ preventScroll: true });
  };
  return (kept: (key: string) => boolean) => {
    const next = new Map<string, CropPick>();
    unverified = false;
    for (const [key, result] of review.records) {
      if (!result.pick || !kept(key)) continue;
      if (result.pick.item) next.set(key, result.pick);
      else unverified = true;
    }
    if (next.size !== picks.size || [...next].some(([key, pick]) => picks.get(key) !== pick)) {
      reset();
      picks = next;
      save.hidden = !picks.size;
      save.title = [...picks.values()].map(pick => pick.name).join("、");
    }
    compare.hidden = !comparison();
    compare.title = compare.hidden ? "" : save.title;
    return (!!library && !!picks.size) || !compare.hidden;
  };
}

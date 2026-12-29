import { datasetReferenceLabel } from "../dataset-selection";
import { button, element } from "../dom";
import { entryTypeLabel } from "../entry-detail/entry-controls";
import { t } from "../i18n";
import type { CropPick, CropReview } from "./icon-query";
import type { IconSaveScope, verifiedCropItem } from "./icon-saved";

export type Choice = {
  key: string; crop: string; label: string; pick: CropPick; target: NonNullable<ReturnType<typeof verifiedCropItem>>;
};

type Actions = {
  active: () => boolean;
  valid: (choice: Choice) => boolean;
  revisit: (key: string) => void;
  accepts?: (owner: string, type: string) => boolean;
  inspect: (choice: Choice, trigger: HTMLButtonElement) => void;
};

function pendingLabel(review: CropReview, key: string, scope: IconSaveScope) {
  const result = review.records.get(key);
  if (!result || result.pick) return;
  const hits = [...result.hits].filter(([owner, { data }]) => data.dataset_id === owner && scope.current(owner)
    && data.cards.some(card => Array.isArray(card?.entries) && card.entries.length));
  if (!hits.length) return;
  const shared = hits.some(([, hit]) => hit.shared);
  return [shared && t("同图多项", "Shared icon"), result.query && t("已筛选", "Filtered"),
    result.hits.size < review.total && t("部分库已查", "Some libraries searched")].filter(Boolean).join(" · ");
}

function section(name: string) {
  const area = element("details", "screenshot-review__" + name);
  const title = element("summary");
  const list = element("ul");
  area.append(title, list);
  area.hidden = true;
  return { area, title, list };
}

export function mountSelectedCrops(
  host: HTMLElement, dialog: HTMLDialogElement, review: CropReview, scope: IconSaveScope, actions: Actions,
) {
  const pending = section("pending"), picked = section("picked");
  host.append(pending.area, picked.area);
  let previous: readonly Choice[] | undefined;
  let pendingKey = "";

  function undo(choice: Choice) {
    const record = review.records.get(choice.key);
    if (record?.pick !== choice.pick) return;
    const index = previous?.indexOf(choice) ?? 0;
    // Clearing a different crop via forget() would discard its cached search, too.
    if (review.key === choice.key) review.forget(choice.key, dialog);
    else record.pick = undefined;
    review.refresh();
    const row = picked.list.children[index] ?? picked.list.lastElementChild;
    const focus = row?.querySelector("button") ?? pending.title;
    focus.focus({ preventScroll: true });
    focus.scrollIntoView?.({ block: "nearest" });
  }

  function selectedRow(choice: Choice) {
    const { key, crop, label, target } = choice;
    const row = element("li");
    row.dataset.crop = key;
    const name = element("div");
    name.append(element("strong", "", target.name),
      element("span", "", [crop, datasetReferenceLabel(target.owner), entryTypeLabel(target.type)].join(" · ")));
    const tools = element("div", "screenshot-review__actions");
    function action(text: string, run: (trigger: HTMLButtonElement) => void) {
      const control = button(text);
      control.setAttribute("aria-label", text + " · " + label);
      control.onclick = () => {
        if (picked.area.open && control.isConnected && actions.valid(choice)) run(control);
      };
      tools.append(control);
    }
    action(t("改选", "Change pick"), () => actions.revisit(key));
    action(t("取消选中", "Unpick"), () => undo(choice));
    if (actions.accepts?.(target.owner, target.type)) {
      action(t("查关联", "Check links"), trigger => actions.inspect(choice, trigger));
    }
    row.append(name, tools);
    return row;
  }

  function refresh(choices: readonly Choice[], cropName: (key: string) => string | undefined) {
    const rows: { key: string; crop: string; hint: string }[] = [];
    for (const key of review.records.keys()) {
      const crop = cropName(key);
      const hint = crop && pendingLabel(review, key, scope);
      if (crop && hint !== undefined) rows.push({ key, crop, hint });
    }
    const signature = JSON.stringify(rows);
    if (signature !== pendingKey) {
      pendingKey = signature;
      rows.sort((a, b) => a.crop.localeCompare(b.crop, undefined, { numeric: true }));
      pending.area.hidden = !rows.length;
      if (!rows.length) pending.area.open = false;
      pending.title.textContent = t(`待确认 ${rows.length} 框`, `${rows.length} to review`);
      pending.list.replaceChildren(...rows.map(({ key, crop, hint }) => {
        const row = element("li");
        row.dataset.crop = key;
        const view = button(crop);
        if (hint) view.append(element("span", "", hint));
        view.onclick = () => {
          if (actions.active() && pending.area.open && view.isConnected
            && pendingLabel(review, key, scope) !== undefined) actions.revisit(key);
        };
        row.append(view);
        return row;
      }));
    }
    if (choices !== previous) {
      previous = choices;
      picked.area.hidden = !choices.length;
      if (!choices.length) picked.area.open = false;
      const canInspect = choices.some(({ target }) => actions.accepts?.(target.owner, target.type));
      picked.title.textContent = t(`已选 ${choices.length} 框`, `${choices.length} picked`)
        + (canInspect ? t(" · 改选与反查", " · Edit and check links") : t(" · 修改", " · Edit"));
      picked.list.replaceChildren(...choices.map(selectedRow));
    }
    for (const item of [...pending.list.children, ...picked.list.children]) {
      if (item.getAttribute("data-crop") === review.key) item.setAttribute("aria-current", "true");
      else item.removeAttribute("aria-current");
    }
    return !!rows.length || !!choices.length;
  }
  return { refresh };
}

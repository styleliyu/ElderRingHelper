import { matchesRecipe, readList, setProduct, setStock, stockFor, writeList, type CheckedRecipe } from "../crafting-list-store";
import { t } from "../i18n";
import { batchTotals } from "./guide-recipes-math";

export function recipeListButton(
  recipe: CheckedRecipe, target: HTMLInputElement, toggle: HTMLInputElement, amounts: HTMLInputElement[],
) {
  const { dataset, build_id: build, entry, rows } = recipe;
  let list = readList(dataset);
  const current = () => list?.products.find(item => item.entity_id === entry.entity_id);
  const saved = current();
  if (saved && matchesRecipe(saved, recipe) && batchTotals(rows, String(saved.target))) target.value = String(saved.target);
  const owned = (index: number) => list ? stockFor(list, build, rows[index]!.link.entity_id) : 0;
  amounts.forEach((input, index) => { input.value = String(owned(index) || ""); });

  const host = document.createElement("div");
  host.className = "guide-recipe__list";
  const add = document.createElement("button");
  add.type = "button";
  add.className = "button button--secondary guide-recipe__add";
  const view = document.createElement("a");
  view.className = "text-link";
  view.href = "#/saved?section=crafting";
  view.textContent = t("查看清单", "View list");
  const status = document.createElement("small");
  status.setAttribute("role", "status");
  host.append(add, view, status);

  const update = (invalid: boolean) => {
    const item = current();
    const stale = item && !matchesRecipe(item, recipe);
    const changeStock = toggle.checked && amounts.some((input, index) => Number(input.value) !== owned(index));
    const same = item && !stale && item.target === Number(target.value) && !changeStock;
    add.disabled = invalid || !list || Boolean(same || stale);
    add.textContent = same ? t("已加入制作清单", "In crafting list") : item
      ? t("更新制作清单", "Update crafting list") : t("加入制作清单", "Add to crafting list");
    view.hidden = !list?.products.length;
    status.textContent = !list ? t("本机清单不可用。", "Local list unavailable.")
      : stale ? t("配方已变化，请在清单中确认更新。", "Review the changed recipe in your list.")
      : changeStock && !invalid ? t("保存时会同步本库共用的已有数量。", "Saving updates the shared stock for this library.") : "";
  };
  add.onclick = () => {
    if (!list || add.disabled) return;
    let next = setProduct(list, recipe, Number(target.value));
    if (!next) return;
    if (toggle.checked) {
      for (const [index, amount] of amounts.entries()) {
        next = setStock(next, build, rows[index]!.link.entity_id, Number(amount.value));
      }
    }
    const error = writeList(list, next);
    if (error) {
      status.textContent = error;
      return;
    }
    list = next;
    update(false);
    status.textContent = t("已保存至本机。", "Saved on this device.");
    view.focus({ preventScroll: true });
  };
  return { host, update };
}

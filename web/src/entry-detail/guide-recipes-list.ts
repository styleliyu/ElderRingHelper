import { button, element, statusElement, textLink } from "../dom";
import { matchesRecipe, readList, setProduct, setStock, stockFor, writeList, type CheckedRecipe } from "../crafting-list-store";
import { t } from "../i18n";
import { batchTotals } from "./guide-recipes-math";

const choices = new Set<string>();

export function rememberRecipeChoice(recipe: CheckedRecipe, control: HTMLInputElement | HTMLDetailsElement) {
  const visit = window.navigation?.currentEntry?.key ?? history.state?.p10Navigation;
  if (visit == null) return;
  const panel = control instanceof HTMLDetailsElement;
  const key = JSON.stringify([visit, recipe.dataset, recipe.build_id, recipe.entry.entity_id, "recipeId" in recipe && recipe.recipeId, panel]);
  if (panel) control.open = choices.has(key);
  else control.checked = choices.has(key);
  control.addEventListener(panel ? "toggle" : "change", () => {
    if (!control.isConnected) return;
    if (panel ? control.open : control.checked) choices.add(key);
    else choices.delete(key);
    if (choices.size > 24) choices.delete(choices.values().next().value!);
  });
}

export function recipeListButton(
  recipe: CheckedRecipe, target: HTMLInputElement, toggle: HTMLInputElement, amounts: HTMLInputElement[],
) {
  const { dataset, build_id: build, entry, rows } = recipe;
  rememberRecipeChoice(recipe, toggle);
  let list = readList(dataset);
  const current = () => list?.products.find(item => item.entity_id === entry.entity_id);
  const saved = current();
  if (saved && matchesRecipe(saved, recipe) && batchTotals(rows, String(saved.target))) target.value = String(saved.target);
  const owned = (index: number) => list ? stockFor(list, build, rows[index]!.link.entity_id) : 0;
  amounts.forEach((input, index) => { input.value = String(owned(index) || ""); });

  const host = element("div", "guide-recipe__list");
  const add = button("", undefined, "button button--secondary guide-recipe__add");
  const view = textLink("#/saved?section=crafting", t("查看清单", "View list"));
  const status = statusElement("small");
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
      : stale ? t("配方有变，请到清单确认。", "Review the changed recipe in your list.")
      : changeStock && !invalid ? t("保存后，本库其他配方也会使用这些材料数量。", "Saving updates the shared stock for this library.") : "";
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
    view.focus();
  };
  return { host, update };
}

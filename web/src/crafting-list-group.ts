import { combinedMaterials, matchesRecipe, setProduct, setStock, stockFor, writeList,
  type CheckedRecipe, type CraftingList } from "./crafting-list-store";
import { craftingOrder } from "./crafting-order";
import { batchTotals, stockQuantity } from "./entry-detail/guide-recipes-math";
import { merchantButton, type MarketContext } from "./components/merchant-button";
import { button as makeButton, statusElement } from "./dom";
import { displayEntryNames, t } from "./i18n";
import { datasetHref, entryHash } from "./router";
import { element } from "./saved-row";

function button(label: string, name: string, click: () => void): HTMLButtonElement {
  return makeButton(label, click, "button button--quiet crafting-list__" + name);
}

function confirmation(label: string, name: string, question: string, apply: () => void) {
  const wrapper = element("div", "crafting-list__actions");
  const cancel = () => {
    wrapper.replaceChildren(trigger);
    trigger.focus({ preventScroll: true });
  };
  const trigger = button(label, name, () => {
    wrapper.closest(".crafting-list-panel")?.querySelector<HTMLButtonElement>(".crafting-list__cancel")?.click();
    const back = button(t("取消", "Cancel"), "cancel", cancel);
    wrapper.replaceChildren(element("small", "", question), back, button(t("确认", "Confirm"), "confirm", apply));
    back.focus();
  });
  wrapper.onkeydown = event => {
    if (event.key === "Escape" && !trigger.isConnected) {
      event.preventDefault();
      cancel();
    }
  };
  wrapper.append(trigger);
  return wrapper;
}

function quantity(label: string, value: number, minimum: 0 | 1) {
  const input = element("input", minimum ? "crafting-product__target" : "crafting-material__stock");
  input.type = "number";
  input.inputMode = "numeric";
  input.min = String(minimum);
  input.step = "1";
  input.placeholder = "0";
  input.required = minimum === 1;
  input.value = value ? String(value) : "";
  input.setAttribute("aria-label", label);
  return input;
}

function linkTo(dataset: string, id: string, label: string, recipe = false) {
  const link = element("a", "text-link", label);
  const anchor = dataset === "eldenring" ? "?anchor=section-crafting" : "?anchor=section-guide-links";
  link.href = datasetHref(dataset, entryHash(id) + (recipe ? anchor : ""));
  link.dataset.saved = "craft:" + dataset + ":" + link.hash;
  return link;
}

function materialTable(list: CraftingList, recipes: Map<string, CheckedRecipe>) {
  const table = element("table", "crafting-list__materials");
  const header = table.createTHead().insertRow();
  for (const label of [t("材料", "Ingredient"), t("共需", "Total"), t("已有", "On hand"), t("尚缺", "Need")]) {
    const cell = element("th", "", label);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  const cells = new Map<string, { total: HTMLTableCellElement; input: HTMLInputElement; missing: HTMLTableCellElement }>();
  for (const product of list.products) {
    const recipe = recipes.get(product.entity_id)!;
    for (const { link } of recipe.rows) {
      const id = link.entity_id;
      if (cells.has(id)) continue;
      const title = t(link.name_zh, link.name_en);
      const row = body.insertRow();
      row.dataset.entityId = id;
      const name = element("th", "");
      name.scope = "row";
      name.append(linkTo(list.dataset, id, title));
      row.append(name);
      const total = row.insertCell();
      total.className = "crafting-material__total";
      const input = quantity(t("已有" + title, title + " on hand"), stockFor(list, product.build_id, id), 0);
      row.insertCell().append(input);
      const missing = row.insertCell();
      missing.className = "crafting-material__missing";
      cells.set(id, { total, input, missing });
    }
  }
  return { table, cells };
}

export function renderCraftingGroup(
  group: HTMLElement, host: HTMLElement, label: string, initial: CraftingList,
  recipes: Map<string, CheckedRecipe>, conflict: boolean, refresh: () => void,
  market?: MarketContext & { idsForSale: ReadonlySet<string> },
) {
  let list = initial;
  const { dataset } = list;
  const heading = element("div", "crafting-list__heading");
  const title = element("h3", "", label);
  title.tabIndex = -1;
  const message = statusElement("p", "crafting-list__status");
  function commit(next: CraftingList) {
    const error = writeList(list, next, host);
    if (error) {
      message.textContent = error;
      return false;
    }
    list = next;
    return true;
  }
  function replace(next: CraftingList) {
    if (!commit(next)) return;
    if (!next.products.length) {
      refresh();
      return;
    }
    renderCraftingGroup(group, host, label, next, recipes, conflict, refresh, market);
    group.querySelector("h3")?.focus({ preventScroll: true });
  }
  const clear = confirmation(t("清空本库", "Clear list"), "clear",
    t("清空本库的目标和库存？", "Clear targets and stock for this library?"),
    () => replace({ dataset, products: [], stock: [] }));
  heading.append(title, button(t("重新核对", "Recheck"), "refresh", refresh), clear);
  const grid = element("div", "crafting-list__grid");
  const products = element("div", "crafting-list__products");
  const targets = new Map<string, { input: HTMLInputElement; result: HTMLElement }>();
  for (const item of list.products) {
    const id = item.entity_id;
    const recipe = recipes.get(id);
    const name = recipe ? displayEntryNames(recipe.entry.name_zh, recipe.entry.name_en).primary
      : t("待核对成品 ", "Unverified item ") + (products.childElementCount + 1);
    const row = element("div", "crafting-product");
    row.dataset.entityId = id;
    const summary = element("div", "crafting-product__summary");
    const result = element("small", "crafting-product__result");
    if (!recipe && dataset === "eldenring") summary.append(element("span", "", name), result);
    else summary.append(linkTo(dataset, id, name, true), result);
    const target = element("label", "crafting-product__label", t("目标", "Target"));
    const input = quantity(t(name + "目标数量", name + " target quantity"), item.target, 1);
    target.append(input);
    const remove = confirmation(t("移除", "Remove"), "remove", t(`移除「${name}」？`, `Remove “${name}”?`),
      () => replace({ ...list, products: list.products.filter(product => product.entity_id !== id) }));
    remove.querySelector("button")!.setAttribute("aria-label", t("移除" + name, "Remove " + name));
    row.append(summary, target, remove);
    products.append(row);
    if (!recipe) {
      input.disabled = true;
      result.textContent = t("当前无法核实配方", "Recipe unavailable");
    } else if (matchesRecipe(item, recipe)) {
      targets.set(id, { input, result });
    } else {
      result.textContent = t("版本或配方已变化", "Version or recipe changed");
      const notice = element("div", "crafting-product__notice");
      const quote = recipe.rows[0]!.link;
      const apply = button(t("使用当前配方", "Use current recipe"), "apply", () => {
        if (!batchTotals(recipe.rows, input.value)) {
          input.setAttribute("aria-invalid", "true");
          message.textContent = t("请调整目标数量。", "Adjust the target quantity.");
          input.focus();
          return;
        }
        const next = setProduct(list, recipe, Number(input.value));
        if (next) replace(next);
      });
      const formula = "evidence_zh" in quote ? t(quote.evidence_zh, quote.evidence_en)
        : recipe.rows.map(row => t(row.link.name_zh, row.link.name_en) + " ×" + row.input).join(" + ")
          + " → " + name + " ×" + recipe.rows[0]!.output;
      notice.append(element("span", "", formula), apply);
      row.append(notice);
    }
  }
  grid.append(products);
  group.replaceChildren(heading, grid, message);
  if (targets.size !== list.products.length) {
    for (const { input } of targets.values()) input.disabled = true;
    message.textContent = conflict ? t(
      "读取过程中资料库版本发生变化。请重新核对。", "The library changed while loading. Recheck your recipes.",
    ) : t(
      "请核对或移除待确认的配方后再合计。旧版库存不会自动沿用。",
      "Review or remove pending recipes before totaling. Stock from older builds is excluded.",
    );
    return;
  }

  const materials = element("div", "crafting-list__requirements");
  const { table, cells } = materialTable(list, recipes);
  const manual = element("textarea", "crafting-list__manual");
  manual.readOnly = true;
  manual.hidden = true;
  manual.setAttribute("aria-label", t("缺料清单", "Missing ingredients"));
  let clipboard = "";
  let request = 0;
  const copy = button(t("复制缺料清单", "Copy missing items"), "copy", async () => {
    const value = clipboard;
    if (!value) return;
    const id = ++request;
    const focused = document.activeElement;
    manual.hidden = true;
    try {
      await navigator.clipboard.writeText(value);
      if (id === request) message.textContent = t("已复制缺料清单。", "Copied missing ingredients.");
    } catch {
      if (id !== request) return;
      manual.hidden = false;
      manual.value = value;
      if (focused === document.activeElement) manual.select();
      message.textContent = t("请手动复制下方文字。", "Copy the text below manually.");
    }
  });
  const actions = element("div", "crafting-list__actions");
  actions.append(message, copy);
  let needs: MarketContext["needs"] = [];
  const compare = market && merchantButton({
    ...market, detailBuild: list.products[0]!.build_id,
    get needs() { return needs; },
  });
  if (compare) {
    compare.classList.add("crafting-list__market");
    actions.append(compare);
  }
  materials.append(table, actions, manual);
  grid.append(materials);
  const order = craftingOrder(list, recipes);
  group.append(order.panel);
  const update = (changed?: HTMLInputElement) => {
    let invalid = false;
    const products = list.products.map(product => {
      const { input, result } = targets.get(product.entity_id)!;
      const plan = batchTotals(recipes.get(product.entity_id)!.rows, input.value);
      input.setAttribute("aria-invalid", String(!plan));
      invalid ||= !plan;
      result.textContent = plan ? t(
        `${plan.batches} 批 · 产出 ${plan.produced}`,
        `${plan.batches} ${plan.batches === 1 ? "batch" : "batches"} · Makes ${plan.produced}`,
      ) : "—";
      return plan ? { ...product, target: Number(input.value) } : product;
    });
    let next = { ...list, products };
    for (const [id, { input, total, missing }] of cells) {
      const stock = input.validity.badInput ? null : stockQuantity(input.value);
      input.setAttribute("aria-invalid", String(stock === null));
      invalid ||= stock === null;
      if (stock !== null) next = setStock(next, products[0]!.build_id, id, stock);
      total.textContent = missing.textContent = "—";
    }
    request++;
    clipboard = "";
    manual.hidden = true;
    manual.value = "";
    copy.disabled = true;
    needs = [];
    if (compare) compare.hidden = true;
    // Keep the last valid value for unfinished fields so other edits survive removing a row.
    const totals = combinedMaterials(next, recipes);
    if (totals && changed?.getAttribute("aria-invalid") === "false" && !commit(next)) {
      order.update(next, null);
      return;
    }
    if (invalid || !totals) {
      order.update(next, null);
      message.textContent = invalid ? t("目标需为正整数，已有数量不能为负数或小数。",
        "Use positive whole targets and non-negative whole stock counts.")
        : t("合计数量过大或材料不一致，请调整后重试。", "Check the ingredient data or reduce the targets.");
      return;
    }
    const needed: string[] = [];
    for (const row of totals) {
      const cellsForRow = cells.get(row.id)!;
      cellsForRow.total.textContent = String(row.total);
      cellsForRow.missing.textContent = String(row.missing);
      if (row.missing) needed.push(row.name + " ×" + row.missing);
    }
    order.update(next, totals);
    message.textContent = needed.length ? t(`尚缺 ${needed.length} 种材料`,
      `${needed.length} ${needed.length === 1 ? "ingredient" : "ingredients"} missing`)
      : t("材料已备齐", "All ingredients ready");
    if (needed.length) {
      clipboard = [label + t(" · 尚缺材料", " · Still needed"), ...needed].join("\n");
      copy.disabled = false;
      if (market && compare && totals.some(row => row.missing && market.idsForSale.has(row.id))) {
        needs = totals.filter(row => row.missing > 0);
        compare.hidden = false;
      }
    }
  };
  grid.addEventListener("input", event => {
    if (event.target instanceof HTMLInputElement) update(event.target);
  });
  update();
}

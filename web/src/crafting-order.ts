import { craftingPriority, rememberCraftingPriority, type CheckedRecipe, type CraftingList,
  type combinedMaterials } from "./crafting-list-store";
import { button, element } from "./dom";
import { batchTotals } from "./entry-detail/guide-recipes-math";
import { displayEntryNames, t } from "./i18n";

type Materials = NonNullable<ReturnType<typeof combinedMaterials>>;

const expanded = new Set<string>();

function allocate(list: CraftingList, recipes: Map<string, CheckedRecipe>, priority: string[], materials: Materials) {
  const pending = new Map(list.products.map(product => [product.entity_id, product]));
  const remaining = new Map(materials.map(row => [row.id, row.owned]));
  const result = [];
  for (const id of priority) {
    const product = pending.get(id);
    const recipe = recipes.get(id);
    if (!product || !recipe || recipe.dataset !== list.dataset || recipe.build_id !== product.build_id) return null;
    pending.delete(id);
    const { rows, entry } = recipe;
    const plan = batchTotals(rows, String(product.target));
    if (!plan || new Set(rows.map(row => row.link.entity_id)).size !== rows.length) return null;
    let runs = plan.batches;
    for (const row of rows) {
      const { link, input } = row;
      const available = remaining.get(link.entity_id);
      if (available === undefined || !Number.isSafeInteger(available) || available < 0
        || ("count" in row && row.count !== rows.length) || !Number.isSafeInteger(input) || input < 1) return null;
      runs = Math.min(runs, Math.floor(available / input));
    }
    const blockers: string[] = [];
    for (const { link, input } of rows) {
      const left = remaining.get(link.entity_id)! - runs * input;
      remaining.set(link.entity_id, left);
      if (runs < plan.batches && left < input) {
        blockers.push(t(link.name_zh, link.name_en) + " ×" + (input - left));
      }
    }
    result.push({ id, name: displayEntryNames(entry.name_zh, entry.name_en).primary, target: product.target,
      runs, produced: runs * rows[0]!.output, blockers });
  }
  return pending.size ? null : result;
}

export function craftingOrder(initial: CraftingList, recipes: Map<string, CheckedRecipe>) {
  const panel = element("details", "crafting-order");
  const visit = window.navigation?.currentEntry?.key ?? history.state?.p10Navigation;
  if (visit != null) {
    const key = visit + "/" + initial.dataset;
    panel.open = expanded.has(key);
    panel.ontoggle = () => {
      if (!panel.isConnected) return;
      if (panel.open) expanded.add(key);
      else expanded.delete(key);
      if (expanded.size > 24) expanded.delete(expanded.values().next().value!);
    };
  }
  const priority = craftingPriority(initial);
  const rows = element("ol");
  const hint = element("p", "crafting-list__hint");
  panel.append(element("summary", undefined, t("按库存安排制作", "Plan with available stock")), hint, rows);
  let current: { list: CraftingList; materials: Materials } | undefined;

  function move(index: number, step: number) {
    if (!current) return;
    const next = index + step;
    if (!priority[next]) return;
    [priority[index], priority[next]] = [priority[next]!, priority[index]!];
    rememberCraftingPriority(current.list, priority);
    paint();
    const item = rows.children[next];
    const controls = item?.querySelectorAll("button");
    const same = controls?.[step < 0 ? 0 : 1];
    (same?.disabled ? item?.querySelector<HTMLButtonElement>("button:enabled") : same)?.focus();
  }

  function paint() {
    const plan = current && allocate(current.list, recipes, priority, current.materials);
    rows.replaceChildren();
    hint.textContent = plan
      ? t("从上到下按整批试算，不扣库存。", "Stock is allocated in order up to each target. Your stock stays unchanged.")
      : t("请核对配方和数量后再安排。", "Check recipes and quantities before planning.");
    if (!plan) return;
    for (const [index, { id, name, target, runs, produced, blockers }] of plan.entries()) {
      const row = element("li");
      row.dataset.entityId = id;
      const line = element("div", "crafting-order__line");
      const text = element("div");
      text.append(element("strong", undefined, name), element("span", "crafting-order__result", t(
        "可做 " + runs + " 次 · 产出 " + produced + " · 目标 " + target,
        "Batches: " + runs + " · Makes " + produced + " · Target " + target,
      )));
      if (blockers.length) text.append(element("small", "crafting-order__missing",
        t("再做一次还缺 ", "Next batch needs ") + blockers.join(t("、", ", "))));
      line.append(text);
      if (plan.length > 1) {
        const up = button(t("上移", "Move up"), () => move(index, -1));
        const down = button(t("下移", "Move down"), () => move(index, 1));
        up.setAttribute("aria-label", t("上移" + name, "Move " + name + " up"));
        down.setAttribute("aria-label", t("下移" + name, "Move " + name + " down"));
        up.disabled = index === 0;
        down.disabled = index === plan.length - 1;
        line.append(up, down);
      }
      row.append(line);
      rows.append(row);
    }
  }

  return {
    panel,
    update(list: CraftingList, materials: Materials | null) {
      current = materials ? { list, materials } : undefined;
      paint();
    },
  };
}

import { button, element as node, preserveTriggerPosition, statusElement, textLink } from "../dom";
import type { EntryIdentity, GuideLink } from "../api/types";
import type { CheckedRecipe } from "../crafting-list-store";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import { onSearchInput } from "../search/interaction";
import { batchTotals, ingredient, stillNeeded } from "./guide-recipes-math";
import { recipeListButton } from "./guide-recipes-list";
import "./guide-recipes.css";

export type Citation = (link: GuideLink) => HTMLDetailsElement;
export interface GuideListView { query: string; open: boolean; before?: boolean }
export interface GuideReading {
  list(read: () => GuideListView): GuideListView | undefined;
  remember(): void;
}

function target(link: CheckedRecipe["rows"][number]["link"]): HTMLAnchorElement {
  const hash = entryHash(link.entity_id) + ("direction" in link && link.direction === "incoming" ? "?anchor=section-guide-links" : "");
  return textLink(hash, t(link.name_zh, link.name_en), "text-link guide-recipe__link");
}

function materialRow(body: HTMLTableSectionElement, row: CheckedRecipe["rows"][number]) {
  const tr = body.insertRow();
  const name = node("th");
  name.scope = "row";
  name.append(target(row.link));
  tr.append(name);
  tr.insertCell().textContent = "×" + row.input;
  const total = tr.insertCell();
  total.className = "guide-recipe__total";

  const inventory = body.insertRow();
  inventory.className = "guide-recipe__inventory";
  const stock = inventory.insertCell();
  stock.colSpan = 3;
  const label = node("label", undefined, t("已有", "On hand"));
  const amount = node("input");
  amount.type = "number";
  amount.min = "0";
  amount.step = "1";
  amount.placeholder = "0";
  amount.inputMode = "numeric";
  amount.setAttribute("aria-label", t("已有" + row.link.name_zh, row.link.name_en + " on hand"));
  label.append(amount);
  const remaining = node("span");
  const group = node("div");
  group.append(label, remaining);
  stock.append(group);
  return { total, inventory, amount, remaining, name: t(row.link.name_zh, row.link.name_en) };
}

export function recipeCalculator(checked: CheckedRecipe): HTMLElement {
  const { entry, rows } = checked;
  const recipe = node("div", "guide-recipe");
  const output = rows[0]!.output;
  const toolbar = node("div", "guide-recipe__toolbar");
  const perBatch = node("div", "guide-recipe__yield");
  perBatch.append(node("span", undefined, t("每批产量", "Per batch")), node("strong", undefined, "×" + output));
  const label = node("label", "guide-recipe__target", t("目标数量", "Target quantity"));
  const input = node("input");
  input.type = "number";
  input.inputMode = "numeric";
  input.min = "1";
  input.step = "1";
  input.required = true;
  input.value = String(output);
  label.append(input);
  const reset = button(t("重置为一批", "One batch"));
  toolbar.append(perBatch, label, reset);
  const status = statusElement("p", "guide-recipe__result");
  const subtract = node("label", "guide-recipe__subtract");
  const toggle = node("input");
  toggle.type = "checkbox";
  subtract.append(toggle, t("扣除已有材料", "Subtract ingredients on hand"));
  const table = node("table", "guide-recipe__materials");
  table.setAttribute("aria-label", t("材料用量", "Ingredient quantities"));
  const heading = table.createTHead().insertRow();
  for (const title of [t("材料", "Ingredient"), t("每批", "Per batch"), t("共需", "Total")]) {
    const cell = node("th", undefined, title);
    cell.scope = "col";
    heading.append(cell);
  }
  const body = table.createTBody();
  const materials = rows.map(row => materialRow(body, row));
  const footer = node("div", "guide-recipe__footer");
  const copy = button("");
  const copied = statusElement("small");
  footer.append(copy, copied);
  const list = recipeListButton(checked, input, toggle, materials.map(material => material.amount));
  let checklist = "";
  let revision = 0;
  const update = (): void => {
    revision++;
    const plan = batchTotals(rows, input.value);
    input.setAttribute("aria-invalid", String(!plan));
    copy.textContent = toggle.checked ? t("复制缺料清单", "Copy missing items") : t("复制材料清单", "Copy ingredients");
    copied.textContent = "";
    const needed: string[] = [];
    let invalid = false;
    for (const [index, material] of materials.entries()) {
      const { total, inventory, amount, remaining, name } = material;
      inventory.hidden = !toggle.checked;
      amount.disabled = !toggle.checked;
      total.textContent = plan ? "×" + plan.required[index] : "—";
      if (!plan) {
        remaining.textContent = "—";
        amount.removeAttribute("aria-invalid");
        continue;
      }
      const count = toggle.checked && amount.validity.badInput ? null :
        stillNeeded(plan.required[index]!, toggle.checked ? amount.value : "");
      amount.setAttribute("aria-invalid", String(count === null));
      if (count === null) {
        invalid = true;
        remaining.textContent = t("请输入 0 或正整数。", "Enter zero or a positive whole number.");
      } else if (count) {
        remaining.textContent = t(`尚缺 ×${count}`, `Need ×${count}`);
        needed.push(name + " ×" + count);
      } else remaining.textContent = t("已备齐", "Enough");
    }
    copy.disabled = invalid || !needed.length;
    list.update(!plan || invalid);
    checklist = "";
    if (!plan) {
      status.textContent = Number(input.value) > 0 && /^\d+$/.test(input.value)
        ? t("请调低目标数量。", "Target too large. Enter a smaller quantity.")
        : t("请输入大于零的整数。", "Enter a positive whole number.");
      return;
    }
    const { batches, produced, surplus } = plan;
    const batchLabel = t(`需要 ${batches} 批`, batches === 1 ? "1 batch" : `${batches} batches`);
    const yieldLabel = t(`实际产出 ${produced}`, `Makes ${produced}`);
    const extraLabel = surplus ? t(`多出 ${surplus}`, `${surplus} extra`) : "";
    status.textContent = [batchLabel, yieldLabel, extraLabel].filter(Boolean).join(" · ");
    if (invalid) {
      copied.textContent = t("请检查已有材料数量。", "Check the quantities on hand.");
      return;
    }
    if (!needed.length) {
      copied.textContent = t("材料已备齐", "All ingredients ready");
      return;
    }
    const name = displayEntryNames(entry.name_zh, entry.name_en).primary;
    const missing = toggle.checked ? t(" · 尚缺材料", " · Still needed") : "";
    checklist = [`${name} ×${produced} · ${batchLabel}${missing}`, ...needed].join("\n");
  };
  input.addEventListener("input", update);
  toggle.addEventListener("change", update);
  for (const { amount } of materials) amount.addEventListener("input", update);
  reset.onclick = () => {
    input.value = String(output);
    update();
    input.focus();
  };
  copy.onclick = async () => {
    if (!checklist) return;
    const version = ++revision;
    try {
      await navigator.clipboard.writeText(checklist);
      if (version === revision) copied.textContent = t("材料清单已复制", "Ingredients copied");
    } catch {
      if (version === revision) copied.textContent = t("请选中表格手动复制。", "Select the table to copy manually.");
    }
  };
  update();
  footer.append(list.host);
  recipe.append(toolbar, status, subtract, table, footer);
  return recipe;
}

function uniqueTargets(links: GuideLink[]): GuideLink[][] {
  const groups = new Map<string, GuideLink[]>();
  for (const link of links) {
    const group = groups.get(link.entity_id) ?? [];
    group.push(link);
    groups.set(link.entity_id, group);
  }
  return [...groups.values()];
}

function citations(links: GuideLink[], cite: Citation): HTMLDetailsElement[] {
  const seen = new Set<string>();
  return links.filter(link => {
    const key = JSON.stringify([link.evidence_id, link.evidence_zh, link.evidence_en]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).map(cite);
}

function reverseRecipes(entry: EntryIdentity, links: GuideLink[], title: string, cite: Citation, reading: GuideReading): HTMLElement {
  const group = node("div", "guide-recipes__reverse");
  const groups = uniqueTargets(links);
  if (title) group.append(node("h3", "guide-recipes__heading", title));
  const list = node("ul", "guide-recipes__products");
  const products = groups.map(edges => {
    const link = edges[0]!;
    const row = node("li", "guide-recipes__product");
    row.append(target(link));
    const amounts = edges.length === 1 ? ingredient(entry, link) : null;
    if (amounts) {
      row.append(node("span", "guide-recipes__ratio", t(
        `每批用 ×${amounts.input} · 产出 ×${amounts.output}`,
        `Uses ×${amounts.input} · Makes ×${amounts.output} per batch`,
      )));
    }
    row.append(...citations(edges, cite));
    list.append(row);
    return { row, key: [link.name_zh, link.name_en].join(" ").normalize("NFKC").toLowerCase() };
  });
  const limit = 6;
  if (products.length <= limit) {
    group.append(list);
    return group;
  }
  const search = node("input", "guide-recipes__filter");
  search.type = "search";
  search.placeholder = t("按成品名称筛选", "Filter by crafted item");
  search.setAttribute("aria-label", search.placeholder);
  const count = statusElement("small", "guide-recipes__count");
  const more = button("", undefined, "button button--quiet guide-recipes__more");
  let expanded = false;
  const saved = reading.list(() => ({ query: search.value, open: expanded }));
  search.value = saved?.query ?? "";
  expanded = !!saved?.open;
  const refresh = (): void => {
    const query = search.value.trim().normalize("NFKC").toLowerCase();
    let matched = 0;
    for (const { row, key } of products) {
      const found = key.includes(query);
      if (found) matched++;
      row.hidden = !found || (!expanded && matched > limit);
    }
    count.hidden = !!matched;
    count.textContent = matched ? "" : t("未找到相关成品。", "No matching items.");
    more.hidden = matched <= limit;
    more.setAttribute("aria-expanded", String(expanded));
    more.textContent = more.hidden ? "" : expanded ? t("收起列表", "Show fewer")
      : t("展开更多成品", "Show more items");
    reading.remember();
  };
  onSearchInput(search, () => { expanded = false; refresh(); });
  more.onclick = () => {
    const restore = expanded && preserveTriggerPosition(more);
    expanded = !expanded;
    refresh();
    if (expanded) products.filter(({ row }) => !row.hidden)[limit]?.row.querySelector("a")?.focus();
    else if (restore) restore();
    else more.scrollIntoView?.({ block: "center", behavior: "instant" });
  };
  refresh();
  group.append(search, count, list, more);
  return group;
}

export function guideRecipes(
  entry: EntryIdentity, links: GuideLink[], checked: CheckedRecipe | null, cite: Citation, reading: GuideReading,
): { title: string; content: HTMLElement } | null {
  if (!links.length) return null;
  const ingredients = links.filter(link => link.direction === "outgoing" && link.kind === "crafting_ingredient");
  const books = links.filter(link => link.direction === "outgoing" && link.kind === "recipe_unlock");
  const products = links.filter(link => link.direction === "incoming" && link.kind === "crafting_ingredient");
  const unlocked = links.filter(link => link.direction === "incoming" && link.kind === "recipe_unlock");
  const content = node("div", "guide-recipes");
  let title = "";
  if (ingredients.length) {
    title = t("制作配方", "Crafting recipe");
    if (checked) content.append(recipeCalculator(checked));
    else {
      content.append(node("p", "guide-recipes__incomplete", t(
        "材料或数量待确认，暂不估算。", "Ingredients or quantities are unconfirmed. Totals are unavailable.",
      )));
      for (const edges of uniqueTargets(ingredients)) content.append(target(edges[0]!));
    }
    content.append(...citations(ingredients, cite));
  }
  if (books.length) {
    const label = t("解锁所需笔记", "Required cookbook");
    if (!title) title = label;
    else content.append(node("h3", "guide-recipes__heading", label));
    for (const edges of uniqueTargets(books)) content.append(target(edges[0]!), ...citations(edges, cite));
  }
  for (const [items, label] of [[products, t("制作用途", "Used to craft")], [unlocked, t("解锁配方", "Recipes unlocked")]] as const) {
    if (!items.length) continue;
    content.append(reverseRecipes(entry, items, title ? label : "", cite, reading));
    if (!title) title = label;
  }
  return { title, content };
}

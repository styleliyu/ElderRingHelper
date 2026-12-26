import type { EntryIdentity } from "./api/types";
import { t } from "./i18n";
import { batchTotals, type RecipeRows } from "./entry-detail/guide-recipes-math";

export const CRAFTING_PREFIX = "elden-rag:crafting-list:v1:";
export const CRAFTING_CHANGE = "crafting-list-change";

export interface CheckedRecipe {
  dataset: string;
  build_id: string;
  entry: EntryIdentity;
  rows: RecipeRows;
}

interface Binding {
  entity_id: string;
  build_id: string;
}

export interface Product extends Binding {
  target: number;
  formula: string;
}

export interface CraftingList {
  dataset: string;
  products: Product[];
  stock: (Binding & { quantity: number })[];
}

function text(value: unknown): value is string {
  return typeof value === "string" && Boolean(value.trim()) && !/[\u0000-\u001f]/.test(value);
}

export function validGuideId(value: string): boolean {
  return /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*-guide$/.test(value) && value.length <= 48;
}

function validBinding(dataset: string, row: Binding): boolean {
  if (!row || !text(row.build_id) || !text(row.entity_id)) return false;
  const id = /^er:(?:consumable|material|item):(.+)$/.exec(row.entity_id)?.[1];
  return !!id && id.startsWith(dataset + "-") && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(id.slice(dataset.length + 1));
}

function validList(list: CraftingList, dataset: string): boolean {
  const count = (value: number) => Number.isSafeInteger(value) && value > 0;
  return !!list && list.dataset === dataset && validGuideId(dataset)
    && Array.isArray(list.products) && Array.isArray(list.stock)
    && list.products.every(row => validBinding(dataset, row) && count(row.target) && text(row.formula))
    && list.stock.every(row => validBinding(dataset, row) && count(row.quantity))
    && new Set(list.products.map(p => p.entity_id)).size === list.products.length
    && new Set(list.stock.map(p => p.entity_id)).size === list.stock.length;
}

export function readList(dataset: string): CraftingList | null {
  try {
    const raw = localStorage.getItem(CRAFTING_PREFIX + dataset);
    const list = raw === null ? { dataset, products: [], stock: [] } : JSON.parse(raw);
    return validList(list, dataset) ? list : null;
  } catch {
    return null;
  }
}

export function writeList(before: CraftingList, next: CraftingList, source?: HTMLElement): string {
  const dataset = before.dataset;
  if (!validList(next, dataset)) return t("请检查清单数量。", "Check the quantities in the list.");
  if (JSON.stringify(readList(dataset)) !== JSON.stringify(before)) {
    return t("本机清单已更改，请刷新后再试。", "The local list changed. Refresh and try again.");
  }
  try {
    if (next.products.length) localStorage.setItem(CRAFTING_PREFIX + dataset, JSON.stringify(next));
    else localStorage.removeItem(CRAFTING_PREFIX + dataset);
  } catch {
    return t("无法保存，请检查本机存储权限或空间。", "Check browser storage permissions or free space.");
  }
  window.dispatchEvent(new CustomEvent(CRAFTING_CHANGE, { detail: { dataset, source } }));
  return "";
}

// This snapshot detects changes. Every total is computed from freshly checked API rows.
function fingerprint(rows: RecipeRows): string {
  return JSON.stringify([rows[0]!.output, ...rows.map(row => [row.link.entity_id, row.input])]);
}

export function matchesRecipe(product: Product, recipe: CheckedRecipe): boolean {
  return product.entity_id === recipe.entry.entity_id && product.build_id === recipe.build_id
    && product.formula === fingerprint(recipe.rows);
}

export function setProduct(list: CraftingList, recipe: CheckedRecipe, target: number): CraftingList | null {
  if (list.dataset !== recipe.dataset || !batchTotals(recipe.rows, String(target))) return null;
  const row = {
    entity_id: recipe.entry.entity_id, build_id: recipe.build_id, target, formula: fingerprint(recipe.rows),
  };
  const products = list.products.slice();
  const index = products.findIndex(item => item.entity_id === row.entity_id);
  if (index < 0) products.push(row);
  else products[index] = row;
  const builds = new Set(products.map(product => product.build_id));
  return { ...list, products, stock: list.stock.filter(item => builds.has(item.build_id)) };
}

export function stockFor(list: CraftingList, build: string, id: string): number {
  return list.stock.find(item => item.build_id === build && item.entity_id === id)?.quantity ?? 0;
}

export function setStock(list: CraftingList, build: string, id: string, quantity: number): CraftingList {
  const stock = list.stock.filter(item => item.entity_id !== id);
  if (quantity) stock.push({ build_id: build, entity_id: id, quantity });
  return { ...list, stock };
}

export function combinedMaterials(list: CraftingList, recipes: Map<string, CheckedRecipe>) {
  const totals = new Map<string, { name: string; nameZh: string; nameEn: string; total: number; owned: number }>();
  let build: string | undefined;
  for (const product of list.products) {
    const recipe = recipes.get(product.entity_id);
    if (!recipe || recipe.dataset !== list.dataset || !matchesRecipe(product, recipe)) return null;
    build ??= recipe.build_id;
    if (build !== recipe.build_id) return null;
    const result = batchTotals(recipe.rows, String(product.target));
    if (!result) return null;
    for (const [index, row] of recipe.rows.entries()) {
      const id = row.link.entity_id;
      const { name_zh: nameZh, name_en: nameEn } = row.link;
      const value = totals.get(id) ?? {
        name: t(nameZh, nameEn), nameZh, nameEn, total: 0, owned: stockFor(list, build, id),
      };
      value.total += result.required[index]!;
      if (!Number.isSafeInteger(value.total) || value.nameZh !== nameZh || value.nameEn !== nameEn) return null;
      totals.set(id, value);
    }
  }
  return [...totals].map(([id, row]) => ({ id, ...row, missing: Math.max(0, row.total - row.owned) }));
}

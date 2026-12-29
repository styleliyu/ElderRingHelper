import type { ApiClient } from "../api/client";
import { vanillaCraftingClient } from "../api/local-crafting";
import type { EntryDetailResponse } from "../api/types";
import { fields, text } from "../api/wiki-validation";
import { hydrateEntryThumbnails } from "../components/entry-image";
import { element } from "../dom";
import type { PanelHistory } from "../entry-reading";
import { ingredientLine, mountRecipeRows, recipeLink, recipePreview, type RecipeContext, type RecipeRow } from "./recipe-reading";
import { loadVanillaRecipe } from "./vanilla-recipe";

export interface RecipeNote {
  recipe_id: string;
  product_id: string;
  product_name: string;
  book_id: string;
  book_name: string;
  output_quantity: number;
}

const rowKeys = ["recipe_id", "product_id", "product_name", "book_id", "book_name", "output_quantity"];
function validNote(row: unknown): row is RecipeNote {
  return fields(row, rowKeys) && text(row.recipe_id) && /^er:recipe:[1-9]\d{0,9}$/.test(row.recipe_id)
    && text(row.product_id) && /^er:(?:goods|weapon):[1-9]\d{0,9}$/.test(row.product_id)
    && text(row.book_id) && /^er:goods:[1-9]\d{0,9}$/.test(row.book_id) && row.product_id !== row.book_id
    && text(row.product_name) && text(row.book_name)
    && typeof row.output_quantity === "number" && Number.isSafeInteger(row.output_quantity) && row.output_quantity > 0;
}

export async function readRecipeNotes(api: ApiClient, id: string, build: string, signal: AbortSignal): Promise<RecipeNote[]> {
  if (api.datasetId !== "eldenring" || !build || signal.aborted) return [];
  const data = await api.cookbookRecipes(id, signal);
  if (signal.aborted || api.datasetId !== "eldenring"
    || !fields(data, ["dataset_id", "build_id", "entity_id", "game_version", "items"])
    || data.dataset_id !== api.datasetId || data.build_id !== build || data.entity_id !== id
    || data.game_version !== "1.17.1" || !Array.isArray(data.items) || !data.items.every(validNote)) return [];
  const items: RecipeNote[] = data.items;
  if (new Set(items.map(row => row.recipe_id)).size !== items.length
    || new Set(items.map(row => row.product_id)).size !== items.length) return [];
  return items;
}

export async function recipeNote(
  api: ApiClient, build: string, signal: AbortSignal,
  product: { id: string; name?: string | null; recipeId: string; output: number },
  context?: RecipeContext,
) {
  if (!product.name) return;
  const [note, other] = await readRecipeNotes(api, product.id, build, signal);
  if (!note || other || note.recipe_id !== product.recipeId || note.product_id !== product.id
    || note.product_name !== product.name || note.output_quantity !== product.output) return;
  const recipe: RecipeContext = context ?? {
    build, source: product.id, product: product.id, name: product.name, output: product.output,
  };
  recipe.book = note.book_name;
  return recipeLink("book", note.book_id, note.book_name, recipe);
}

export async function cookbookSection(
  api: ApiClient, detail: EntryDetailResponse, signal: AbortSignal, history?: PanelHistory,
) {
  if (detail.profile !== "local-full" || detail.entry.subcategory !== "items.cookbooks"
    || detail.entry.entity_type !== "item" || detail.mod_item || detail.entry.availability !== "available") return;
  const client = await vanillaCraftingClient(api, detail.build_id, signal);
  if (!client) return;
  const id = detail.entry.entity_id;
  const rows = await readRecipeNotes(client, id, detail.build_id, signal);
  if (signal.aborted || api.datasetId !== "eldenring" || !rows.length
    || rows.some(row => row.book_id !== id || row.book_name !== detail.entry.name_zh)) return;
  const section = element("section", "detail-section");
  section.dataset.sectionKind = "cookbook";
  const list = element("ul", "cookbook-products recipe-list");
  section.append(element("h2", "", "笔记记载的配方"), list);
  const targets: { entityId: string; host: HTMLElement; label: string }[] = [];
  const products = rows.map((row): RecipeRow => {
    const item = element("li");
    const heading = element("div", "cookbook-product");
    const context: RecipeContext = {
      build: detail.build_id, source: id, product: row.product_id, name: row.product_name,
      output: row.output_quantity, book: row.book_name,
    };
    const product = recipeLink("product", row.product_id, row.product_name, context);
    const amount = element("span", "muted", "每批 ×" + row.output_quantity);
    const status = element("p", "muted recipe-ingredients", "正在读取用量…");
    heading.append(product, amount, recipePreview(row.product_id, product, row.product_name));
    item.append(heading, status);
    targets.push({ entityId: row.product_id, host: product, label: row.product_name });
    const load = async () => {
      const recipe = await loadVanillaRecipe(client, row.product_id, detail.build_id, signal);
      if (signal.aborted || api.datasetId !== "eldenring") return;
      if (!recipe || recipe.entry.name_zh !== row.product_name || recipe.recipeId !== row.recipe_id
        || !recipe.requiresNote || (recipe.unlock && recipe.unlock.id !== id)
        || !recipe.rows.length || recipe.rows.some(material => material.output !== row.output_quantity)) {
        status.textContent = "材料用量暂不可用";
        return;
      }
      status.replaceWith(ingredientLine(recipe, context));
    };
    return { id: row.recipe_id, item, names: [row.product_name], load };
  });
  mountRecipeRows(list, products, "cookbook", signal, history);
  hydrateEntryThumbnails(targets, client, signal, detail.build_id);
  return section;
}

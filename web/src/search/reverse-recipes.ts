import { vanillaCraftingClient } from "../api/local-crafting";
import type { CraftingLink, CraftingResponse } from "../api/types";
import { text } from "../api/wiki-validation";
import type { RecipeNote } from "../entry-detail/cookbook-recipes";
import type { VanillaRecipe } from "../entry-detail/vanilla-recipe";
import { displayEntryNames, t } from "../i18n";
import type { ReverseContext, ReverseGroup, ReverseLink, ReverseRecipe } from "./reverse-links";
import { localEdition } from "./reverse-reading";

type Source = Pick<ReverseContext, "api" | "book" | "detail">;
const goods = /^er:goods:[1-9]\d{0,9}$/;
const weapon = /^er:weapon:[1-9]\d{0,9}$/;

function readable(ctx: Source) {
  return localEdition(ctx) && ctx.book.capabilities?.entry_links === true
    && ctx.detail.entry.availability === "available" && text(ctx.detail.entry.name_zh)
    && ctx.api.localReader?.()?.datasetId === ctx.book.id;
}

export function canReadCookbook(ctx: Source) {
  const entry = ctx.detail.entry;
  return entry.entity_type === "item" && entry.detail_kind === "item" && entry.subcategory === "items.cookbooks"
    && goods.test(entry.entity_id) && readable(ctx);
}

export function canReadRecipeNote(ctx: Source) {
  const { entity_type: type, detail_kind: kind, entity_id: id } = ctx.detail.entry;
  return ((type === "consumable" && kind === type && goods.test(id))
    || (type === "weapon" && kind === "ammo" && weapon.test(id))) && readable(ctx);
}

function material(ctx: Source) {
  const entry = ctx.detail.entry;
  return ["material", "consumable"].includes(entry.entity_type) && entry.detail_kind === entry.entity_type
    && goods.test(entry.entity_id) && /^items\.crafting(?:\.(?:animals|minerals|plants))?$/.test(entry.subcategory)
    && ctx.detail.links?.crafting === "/v1/entries/" + encodeURIComponent(entry.entity_id) + "/crafting"
    && readable(ctx);
}

async function recipeReader(ctx: ReverseContext) {
  const { api, detail, signal } = ctx;
  if (!ctx.current() || !readable(ctx)) return;
  const [client, { readRecipeNotes }, { loadVanillaRecipe }] = await Promise.all([
    vanillaCraftingClient(api, detail.build_id, signal),
    import("../entry-detail/cookbook-recipes"), import("../entry-detail/vanilla-recipe"),
  ]);
  if (!client || !ctx.current() || !readable(ctx)) return;
  return {
    notes: (id: string) => readRecipeNotes(client, id, detail.build_id, signal),
    ingredients: (id: string) => loadVanillaRecipe(client, id, detail.build_id, signal, { throwOnError: true }),
  };
}

function matches(recipe: VanillaRecipe, row: RecipeNote) {
  return recipe.recipeId === row.recipe_id && recipe.entry.entity_id === row.product_id
    && recipe.entry.name_zh === row.product_name && recipe.requiresNote
    && (!recipe.unlock || recipe.unlock.id === row.book_id) && recipe.rows.length > 0
    && recipe.rows.every(item => item.link.entity_id !== row.book_id && item.output === row.output_quantity);
}

function ingredients(ctx: ReverseContext, recipe: VanillaRecipe): ReverseLink[] {
  return recipe.rows.filter(row => row.link.entity_id !== ctx.detail.entry.entity_id).map(({ link, input }) => ({
    label: displayEntryNames(link.name_zh, link.name_en).primary + " ×" + input,
    href: ctx.href(link.entity_id, "section-crafting") + "&crafting_direction=outputs",
  }));
}

export async function readCookbook(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { detail, href } = ctx;
  const reader = await recipeReader(ctx);
  if (!reader || !canReadCookbook(ctx)) return [];
  const notes = await reader.notes(detail.entry.entity_id);
  if (!ctx.current() || !canReadCookbook(ctx) || !notes.length
    || notes.some(row => row.book_id !== detail.entry.entity_id || row.book_name !== detail.entry.name_zh)) return [];
  return [{ title: t("笔记记载的配方", "Recipes in this cookbook"), rows: notes.map(row => ({
    label: row.product_name, href: href(row.product_id, "section-crafting") + "&crafting_direction=inputs",
    note: t("每批制得 ×", "Per batch ×") + row.output_quantity,
    recipe: {
      id: row.recipe_id, label: t("查看每批用料", "Ingredients per batch"),
      async load() {
        if (!ctx.current() || !canReadCookbook(ctx)) return;
        const recipe = await reader.ingredients(row.product_id);
        if (!ctx.current() || !canReadCookbook(ctx) || !recipe || !matches(recipe, row)) return;
        return { links: ingredients(ctx, recipe) };
      },
    },
  })) }];
}

function revision(link: CraftingLink) {
  const ref = link.source_refs?.[0];
  if (link.game_version !== "1.17.1" || !/^er:recipe:[1-9]\d{0,9}$/.test(link.recipe_id)
    || !link.relation_id?.startsWith(link.recipe_id + ":ingredient:")
    || !/^er:recipe:[1-9]\d{0,9}:ingredient:[1-9]\d{0,9}$/.test(link.relation_id)
    || !ref || link.source_refs.length !== 1 || ref.source_id !== "detail-recipes"
    || ref.game_version !== link.game_version || (ref.kind != null && ref.kind !== "fact")
    || !/^sha256:[a-f0-9]{64}$/.test(ref.revision ?? "")) return;
  return ref.revision;
}

function noteLink(ctx: ReverseContext, link: CraftingLink, notes: RecipeNote[]) {
  const [note, other] = notes;
  if (!note || other || note.product_id !== link.product_entity_id || note.product_name !== link.product_name_zh
    || note.recipe_id !== link.recipe_id || note.output_quantity !== link.output_quantity
    || note.book_id === link.material_entity_id) return;
  return { label: note.book_name, href: ctx.href(note.book_id, "section-cookbook") };
}

export async function readRecipeNote(ctx: ReverseContext, data: CraftingResponse): Promise<ReverseGroup[]> {
  if (data.is_truncated || !canReadRecipeNote(ctx)) return [];
  const { entity_id: id, name_zh: name } = ctx.detail.entry;
  const inputs = data.links.filter(link => link.direction === "inputs");
  const first = inputs[0];
  const source = first && revision(first);
  if (!first || !source || new Set(inputs.map(link => link.material_entity_id)).size !== inputs.length
    || new Set(inputs.map(link => link.relation_id)).size !== inputs.length
    || inputs.some(link => revision(link) !== source || link.product_entity_id !== id
    || link.product_name_zh !== name || link.unlock_status !== "unmapped" || link.unlock_entity_id != null
    || link.recipe_id !== first.recipe_id || link.output_quantity !== first.output_quantity)) return [];
  const reader = await recipeReader(ctx);
  if (!reader) return [];
  const notes = await reader.notes(id);
  if (!ctx.current() || !canReadRecipeNote(ctx) || inputs.some(link => link.material_entity_id === notes[0]?.book_id)) return [];
  const note = noteLink(ctx, first, notes);
  return note ? [{ title: t("记载此配方的笔记", "Cookbook listing this recipe"), rows: [note] }] : [];
}

// A material can lead to dozens of products. Read only the recipe the player expands.
export function materialRecipes(ctx: ReverseContext, data: CraftingResponse) {
  if (data.is_truncated || !material(ctx)) return;
  const outputs = data.links.filter(link => link.direction === "outputs");
  if (new Set(outputs.map(link => link.recipe_id)).size !== outputs.length
    || new Set(outputs.map(link => link.product_entity_id)).size !== outputs.length) return;
  const { entry } = ctx.detail;
  return (link: CraftingLink): ReverseRecipe | undefined => {
    if (link.direction !== "outputs" || link.unlock_status !== "unmapped" || link.unlock_entity_id != null
      || !revision(link) || link.material_entity_id !== entry.entity_id || link.material_name_zh !== entry.name_zh
      || link.material_name_en !== entry.name_en || !text(link.product_name_zh) || !text(link.product_name_en)
      || link.material_game_id !== "Goods:" + entry.entity_id.split(":")[2]
      || link.product_game_id !== (weapon.test(link.product_entity_id) ? "Weapon:" : "Goods:") + link.product_entity_id.split(":")[2]
      || (!goods.test(link.product_entity_id) && !weapon.test(link.product_entity_id))) return;
    return {
      id: link.recipe_id, label: t("查看其他材料与笔记", "Other ingredients and cookbook"),
      async load() {
        if (!ctx.current() || !material(ctx)) return;
        const reader = await recipeReader(ctx);
        if (!reader || !material(ctx)) return;
        const id = link.product_entity_id;
        const [recipe, notes] = await Promise.all([reader.ingredients(id), reader.notes(id)]);
        const row = recipe?.rows.find(row => row.link.entity_id === entry.entity_id);
        if (!ctx.current() || !material(ctx) || !recipe || !recipe.requiresNote || recipe.unlock
          || recipe.recipeId !== link.recipe_id || recipe.entry.name_zh !== link.product_name_zh
          || recipe.entry.name_en !== link.product_name_en || !row || row.input !== link.quantity
          || row.output !== link.output_quantity || row.link.name_zh !== entry.name_zh
          || row.link.name_en !== entry.name_en) return;
        const links = ingredients(ctx, recipe);
        const note = noteLink(ctx, link, notes);
        if (!note || !notes[0] || !matches(recipe, notes[0])) {
          return { links, note: t("暂未核实对应的制作笔记。", "Cookbook unverified.") };
        }
        return { links: [...links, note] };
      },
    };
  };
}

import type { ApiClient } from "../api/client";
import type { CraftingLink } from "../api/types";
import { vanillaCraftingClient } from "../api/local-crafting";
import { element, textLink } from "../dom";
import { entryHash } from "../router";
import { recipeNote } from "./cookbook-recipes";
import type { RecipeContext } from "./recipe-reading";
import { recipeCalculator } from "./guide-recipes";
import { rememberRecipeChoice } from "./guide-recipes-list";
import { loadVanillaRecipe } from "./vanilla-recipe";

export async function mountVanillaPlanner(
  host: HTMLElement, api: ApiClient, id: string, build: string, signal: AbortSignal,
  source?: CraftingLink | "grease", context?: RecipeContext,
) {
  if (api.datasetId !== "eldenring" || signal.aborted || !build || !/^er:(?:goods|weapon):[0-9]{1,10}$/.test(id)) return;
  const client = await vanillaCraftingClient(api, build, signal);
  if (!client) return;
  const active = () => !signal.aborted && host.isConnected && api.datasetId === client.datasetId;
  const grease = source === "grease";
  const linkNote = async (root: HTMLElement, recipeId: string, name: string | null | undefined, output: number) => {
    const target = root.querySelector<HTMLElement>(".crafting-unlock");
    if (!target) return;
    const link = await recipeNote(client, build, signal, { id, name, recipeId, output }, context);
    if (active() && target.isConnected && link) target.replaceChildren("笔记记载　", link);
  };
  if (source && source !== "grease" && source.product_entity_id === id && source.unlock_status === "unmapped"
    && source.game_version === "1.17.1" && source.direction === "inputs") {
    void linkNote(host, source.recipe_id, source.product_name_zh, source.output_quantity).catch(() => undefined);
  }
  const recipe = await loadVanillaRecipe(client, id, build, signal);
  if (!active() || !recipe || recipe.dataset !== "eldenring" || recipe.build_id !== build
    || recipe.entry.entity_id !== id || !recipe.rows.length) return;
  const panel = element("details", "vanilla-recipe");
  const title = grease ? "制作所选油脂" : "计算用量与缺料";
  panel.append(element("summary", "text-link", title));
  rememberRecipeChoice(recipe, panel);
  panel.ontoggle = () => {
    if (!panel.open || !active() || panel.childElementCount > 1) return;
    if (grease && recipe.unlock) {
      const note = element("p", "muted", "制作笔记　");
      note.append(textLink(entryHash(recipe.unlock.id), recipe.unlock.name));
      panel.append(note);
    } else if (grease && recipe.requiresNote) panel.append(element("p", "muted crafting-unlock", "需要制作笔记，名称待核。"));
    panel.append(recipeCalculator(recipe));
    if (grease && recipe.requiresNote && !recipe.unlock) {
      void linkNote(panel, recipe.recipeId, recipe.entry.name_zh, recipe.rows[0]!.output).catch(() => undefined);
    }
  };
  host.append(panel);
  signal.addEventListener("abort", () => panel.remove(), { once: true });
}

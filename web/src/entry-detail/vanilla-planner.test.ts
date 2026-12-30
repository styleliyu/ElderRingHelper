import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import * as crafting from "../api/local-crafting";
import { mountVanillaPlanner } from "./vanilla-planner";
import * as recipes from "./vanilla-recipe";

afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
  history.replaceState(null, "", "/ui/#/search");
});

it.each([false, true])("restores the planner and inventory independently for each recipe and visit (grease %s)", async grease => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(crafting, "vanillaCraftingClient").mockResolvedValue(api);
  const item = fixtureEntryDetail("er:weapon:dark-moon-greatsword").entry;
  vi.spyOn(recipes, "loadVanillaRecipe").mockImplementation(async (_, id, build) => ({
    dataset: "eldenring", build_id: build, recipeId: "recipe", requiresNote: false,
    entry: { ...item, entity_id: id, entity_type: "goods" },
    rows: [{ link: { entity_id: "er:goods:60", name_zh: "蘑菇", name_en: "Mushroom" }, input: 1, output: 1 }],
  }));
  const mount = async (id = grease ? "er:goods:6000" : "er:goods:1100", build = "v1") => {
    const parent = document.createElement("div");
    document.body.replaceChildren(parent);
    await mountVanillaPlanner(parent, api, id, build, new AbortController().signal, grease ? "grease" : undefined);
    return parent.querySelector<HTMLDetailsElement>(".vanilla-recipe")!;
  };
  const input = () => document.querySelector<HTMLInputElement>(".guide-recipe__subtract input");
  history.replaceState({ p10Navigation: 807 }, "");
  const first = await mount();
  expect(first.open).toBe(false);
  expect(input()).toBeNull();
  first.open = true;
  await vi.waitFor(() => expect(input()).not.toBeNull());
  input()!.click();
  expect(history.state).toEqual({ p10Navigation: 807 });
  expect((await mount("er:goods:1110")).open).toBe(false);
  expect((await mount(undefined, "v2")).open).toBe(false);
  history.replaceState({ p10Navigation: 808 }, "");
  expect((await mount()).open).toBe(false);
  history.replaceState({ p10Navigation: 807 }, "");
  const returned = await mount();
  expect(returned.open).toBe(true);
  await vi.waitFor(() => expect(input()?.checked).toBe(true));
  input()!.click();
  const closed = new Promise<void>(done => returned.addEventListener("toggle", () => done(), { once: true }));
  returned.open = false;
  await closed;
  const final = await mount();
  expect(final.open).toBe(false);
  final.open = true;
  await vi.waitFor(() => expect(input()?.checked).toBe(false));
  expect(final.querySelectorAll(".guide-recipe")).toHaveLength(1);
});

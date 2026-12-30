import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { WearableModifiers } from "./api/wearable-effects";
import { armorMeasures, loadoutCatalog, wearableBenefits } from "./loadout-catalog";
import { wearableValues } from "./loadout-effects";

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

it("keeps armor sorting and passive resistance filters aligned without grouping unequal pairs", () => {
  const modifiers: WearableModifiers = {
    scope: "passive", traits: [], attributes: {}, equip_load_rate: null, damage_rates_pve: {}, damage_rates_pvp: {},
    resistances: { poison: 20, scarlet_rot: 20, bleed: 18, frost: 16, sleep: 9, madness: 9, death_blight: 8 },
    poise_damage_rate: null, hp_rate: null, fp_rate: null, stamina_rate: null,
  };
  expect(wearableValues({ modifiers }).map(x => x.text)).toEqual([
    "免疫力 +20", "出血抗性 +18", "冻伤抗性 +16", "理智度 +9", "抗死度 +8",
  ]);
  for (const [key, effect, label, bonus] of [
    ["immunity", "poison", "免疫力", 20], ["robustness", "bleed", "健壮度", undefined],
    ["focus", "sleep", "理智度", 9], ["vitality", "death_blight", "抗死度", 8],
  ] as const) {
    expect(armorMeasures.get("resistance." + key)).toBe(label);
    const benefit = wearableBenefits.get("resistances." + effect)!;
    expect(benefit.describe(modifiers)).toBe(bonus && label + " +" + bonus);
    expect(benefit.describe({ ...modifiers, scope: "conditional" })).toBeUndefined();
  }
});

const page = (name: string, total = 1, offset = 0) => ({
  build_id: "test", offset, limit: 8, total,
  items: Array.from({ length: Math.min(8, total - offset) }, (_, index) => ({
    id: "er:weapon:" + (offset + index + 1), type: "weapon", types: ["weapon"], name,
  })),
});

async function setup(total = 1, context?: Parameters<typeof loadoutCatalog>[5], wearableOptions?: unknown,
  updateLayout?: Parameters<typeof loadoutCatalog>[6]) {
  const book = {
    id: "eldenring", version: "1.17.1", available: true, api_prefix: "",
    capabilities: { detail: true, entry_links: true, catalog: true, weapon_matrix: true },
  };
  const choose = vi.fn();
  const catalog = vi.fn(async ({ query, offset }: { query: string; offset: number }) => page(query || "短剑", total, offset));
  const client = {
    datasetId: book.id, catalog, wearableOptions,
    entrySummaries: async (ids: string[]) => new Map(ids.map(id => [id, {
      entity_id: id, entity_type: "weapon", name_zh: catalog.mock.lastCall![0].query || "短剑",
    }])),
  };
  const controller = new AbortController();
  const panel = loadoutCatalog({ datasetId: book.id, localReader: () => client as unknown as ApiClient },
    () => [book], "test", controller.signal, choose, context, updateLayout)!;
  document.body.append(panel);
  panel.open = true;
  const results = panel.querySelector<HTMLElement>(".loadout-catalog__results")!;
  await vi.waitFor(() => expect(results.textContent).toContain("短剑"));
  const input = panel.querySelector<HTMLInputElement>('input[type="search"]')!;
  vi.useFakeTimers();
  return { panel, results, input, catalog, choose, book };
}

it("follows the current weight allowance only until the player enters a different cap", async () => {
  let maxWeight = 44;
  const read = vi.fn(async (params: { max_weight?: number }) => ({
    ...params, dataset_id: "eldenring", game_version: "1.17.1", total: 0, items: [], max_weight: params.max_weight ?? null,
  }));
  const { panel } = await setup(1, slot => ({ slot, maxWeight }), read);
  const type = panel.querySelector("select")!;
  type.value = "head";
  type.dispatchEvent(new Event("change"));
  await vi.advanceTimersByTimeAsync(0);
  const weight = panel.querySelector<HTMLInputElement>(".loadout-catalog__weight input")!;
  panel.querySelector<HTMLButtonElement>(".loadout-catalog__cap button")!.click();
  expect(weight.value).toBe("44");
  maxWeight = 34;
  panel.refreshBudget();
  expect(weight.value).toBe("34");
  await vi.advanceTimersByTimeAsync(220);
  expect(read.mock.lastCall?.[0].max_weight).toBe(34);
  weight.value = "2";
  weight.dispatchEvent(new InputEvent("input"));
  maxWeight = 30;
  panel.refreshBudget();
  expect(weight.value).toBe("2");
  await vi.advanceTimersByTimeAsync(220);
  expect(read.mock.lastCall?.[0].max_weight).toBe(2);
});

it("keeps a freshly chosen category if the native open event arrives after the filter change", async () => {
  let slot: "head" | undefined;
  const { panel, catalog } = await setup(1, () => ({ slot }));
  const filter = panel.querySelector("select")!;
  slot = "head";
  filter.value = "talisman";
  filter.dispatchEvent(new Event("change"));
  panel.dispatchEvent(new Event("toggle"));
  expect(filter.value).toBe("talisman");
  expect(catalog.mock.lastCall?.[0]).toMatchObject({ types: ["talisman"], armor_slots: [] });
});

it("keeps paging and retry accessible without pulling focus back from a new search", async () => {
  const { panel, results, catalog, input } = await setup(9);
  const [previous, next] = panel.querySelectorAll<HTMLButtonElement>(".loadout-catalog__footer > button");
  next!.focus();
  next!.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(results.childElementCount).toBe(1);
  expect(document.activeElement).toBe(results.firstElementChild);
  catalog.mockRejectedValueOnce(new Error("offline"));
  previous!.focus();
  previous!.click();
  await vi.advanceTimersByTimeAsync(0);
  const retry = panel.querySelector<HTMLButtonElement>('[role="status"] button')!;
  expect(document.activeElement).toBe(retry);
  retry.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(document.activeElement).toBe(results.firstElementChild);
  next!.focus();
  next!.click();
  input.focus();
  await vi.advanceTimersByTimeAsync(0);
  expect(document.activeElement).toBe(input);
});

it.each(["paging", "retry", "closed"])("defers a catalog replacement under a held pointer (%s)", async mode => {
  let held = false;
  const waiting: (() => void)[] = [];
  const { panel, results, catalog, input, choose } = await setup(9, undefined, undefined,
    render => held ? waiting.push(render) : render());
  const next = panel.querySelector<HTMLButtonElement>(".loadout-catalog__footer > button:last-child")!;
  if (mode === "retry") catalog.mockRejectedValueOnce(new Error("offline"));
  held = true;
  next.focus();
  next.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(catalog).toHaveBeenCalledTimes(2);
  expect(results.childElementCount).toBe(8);
  expect(results.inert).toBe(true);
  expect(waiting).toHaveLength(1);
  input.focus();
  if (mode === "closed") panel.open = false;
  waiting.shift()!();
  expect(results.childElementCount).toBe(mode === "paging" ? 1 : 0);
  expect(panel.textContent?.includes("重试")).toBe(mode === "retry");
  expect(document.activeElement).toBe(input);
  expect(choose).not.toHaveBeenCalled();
});

it("keeps the old rows inert through IME and replaces them only after the committed search resolves", async () => {
  const { input, results, catalog, choose } = await setup();
  const row = results.querySelector("button")!;
  let finish!: (result: ReturnType<typeof page>) => void;
  catalog.mockImplementationOnce(() => new Promise<ReturnType<typeof page>>(resolve => { finish = resolve; }));
  input.value = "j";
  input.dispatchEvent(new InputEvent("input"));
  input.dispatchEvent(new CompositionEvent("compositionstart"));
  input.dispatchEvent(new InputEvent("input", { isComposing: true }));
  input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true }));
  await vi.advanceTimersByTimeAsync(300);
  expect(catalog).toHaveBeenCalledTimes(1);
  expect(results.inert).toBe(true);
  expect(results.firstElementChild).toBe(row);
  row.click();
  expect(choose).not.toHaveBeenCalled();
  input.value = "剑";
  input.dispatchEvent(new CompositionEvent("compositionend"));
  input.dispatchEvent(new InputEvent("input"));
  await vi.advanceTimersByTimeAsync(300);
  expect(catalog).toHaveBeenCalledTimes(2);
  expect(catalog.mock.lastCall![0]).toMatchObject({ query: "剑", offset: 0 });
  expect(results.firstElementChild).toBe(row);
  finish(page("剑"));
  await vi.advanceTimersByTimeAsync(0);
  expect(results.inert).toBe(false);
  expect(results.firstElementChild).not.toBe(row);
  results.querySelector("button")!.click();
  expect(choose).toHaveBeenCalledWith(expect.objectContaining({ label: "剑" }), undefined);
});

it("ignores a late response and clears stale items when the catalog fails or becomes unavailable", async () => {
  const { input, panel, results, book, catalog } = await setup();
  let finish!: (result: ReturnType<typeof page>) => void;
  catalog.mockImplementationOnce(() => new Promise<ReturnType<typeof page>>(resolve => { finish = resolve; }));
  input.value = "剑";
  input.dispatchEvent(new InputEvent("input"));
  await vi.advanceTimersByTimeAsync(250);
  input.value = "长剑";
  input.dispatchEvent(new InputEvent("input"));
  input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
  await vi.advanceTimersByTimeAsync(300);
  finish(page("剑"));
  await vi.advanceTimersByTimeAsync(0);
  expect(catalog).toHaveBeenCalledTimes(3);
  expect(results.textContent).toContain("长剑");
  catalog.mockRejectedValueOnce(new Error("unavailable"));
  input.dispatchEvent(new InputEvent("input"));
  await vi.advanceTimersByTimeAsync(250);
  expect(results.childElementCount).toBe(0);
  panel.querySelector<HTMLButtonElement>('[role="status"] button')!.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(results.textContent).toContain("长剑");
  book.available = false;
  input.dispatchEvent(new InputEvent("input"));
  expect(results.childElementCount).toBe(0);
});

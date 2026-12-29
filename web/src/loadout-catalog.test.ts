import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import { loadoutCatalog } from "./loadout-catalog";

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

const page = (name: string) => ({
  build_id: "test", offset: 0, limit: 8, total: 1,
  items: [{ id: "er:weapon:1", type: "weapon", types: ["weapon"], name }],
});

async function setup() {
  const book = {
    id: "eldenring", version: "1.17.1", available: true, api_prefix: "",
    capabilities: { detail: true, entry_links: true, catalog: true, weapon_matrix: true },
  };
  const choose = vi.fn();
  const catalog = vi.fn(async ({ query }: { query: string }) => page(query || "短剑"));
  const client = {
    datasetId: book.id, catalog,
    entrySummaries: async () => new Map([["er:weapon:1", {
      entity_id: "er:weapon:1", entity_type: "weapon", name_zh: catalog.mock.lastCall![0].query || "短剑",
    }]]),
  };
  const controller = new AbortController();
  const panel = loadoutCatalog({ datasetId: book.id, localReader: () => client as unknown as ApiClient },
    () => [book], "test", controller.signal, choose)!;
  document.body.append(panel);
  panel.open = true;
  const results = panel.querySelector<HTMLElement>(".loadout-catalog__results")!;
  await vi.waitFor(() => expect(results.textContent).toContain("短剑"));
  const input = panel.querySelector<HTMLInputElement>('input[type="search"]')!;
  vi.useFakeTimers();
  return { panel, results, input, catalog, choose, book };
}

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

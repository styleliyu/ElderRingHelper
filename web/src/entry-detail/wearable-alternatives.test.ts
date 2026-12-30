import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { WearableItem } from "../api/wearable-effects";
import type { PanelHistory } from "../entry-reading";
import { wearableAlternatives } from "./wearable-alternatives";

const item: WearableItem = {
  entity_type: "armor", entity_id: "er:protector:13", source_revision: "sha256:" + "a".repeat(64),
  armor_slot: "head", conflicts: [], conflict_group: null, description: null,
  modifiers: {
    scope: "none", traits: [], attributes: {}, equip_load_rate: null, damage_rates_pve: {}, damage_rates_pvp: {},
    resistances: {}, poise_damage_rate: null, hp_rate: null, fp_rate: null, stamina_rate: null,
  },
};

const restored = { open: true, metric: "poise", cap: true, offset: 5 };
const query = (offset: number, sort: string, max_weight?: number) => ({
  dataset_id: "eldenring", build_id: "release", game_version: "1.17.1",
  effect: "", max_weight: max_weight ?? null, total: 6, limit: 5, offset, sort,
  facets: { armor_slots: [{ value: "head", count: 6 }] },
  items: Array.from({ length: Math.min(5, 6 - offset) }, (_, i) => ({
    type: "armor", types: ["armor"], armor_slot: "head", weight: 3,
    name: "头盔", id: "er:protector:" + (offset + i + 1), modifiers: item.modifiers,
    defense: { poise: 8, negation: { physical: 8 } },
  })),
});

function mount(saved = restored, updateLayout?: (run: () => void) => void) {
  const wearableOptions = vi.fn(async (p: { offset: number; sort: string; max_weight?: number }) =>
    query(p.offset, p.sort, p.max_weight));
  const write = vi.fn();
  const api = {
    datasetId: "eldenring", wearableOptions,
    entrySummaries: async (ids: string[]) => new Map(ids.map(id => [id, {
      entity_id: id, entity_type: item.entity_type, name_zh: "头盔",
    }])),
  } as unknown as ApiClient;
  const tryOn = vi.fn();
  const panel = wearableAlternatives({
    api, item, build: "release", signal: new AbortController().signal, active: () => true, tryOn, updateLayout,
    views: { read: () => saved, write } as PanelHistory, selected: ["eldenring"], stat: { weight: 5.1, poise: 6 },
  })!;
  document.body.append(panel);
  return { panel, wearableOptions, write, tryOn };
}

afterEach(() => document.body.replaceChildren());

it("re-reads the same filtered page and retains the identity of an alternative when trying it on", async () => {
  const { panel, wearableOptions, tryOn, write } = mount();
  await vi.waitFor(() => expect(panel.querySelector("li")).toBeTruthy());
  expect(panel.open).toBe(true);
  expect(wearableOptions.mock.calls[0]?.[0]).toMatchObject({ offset: 5, sort: "poise", max_weight: 5.1 });
  const button = panel.querySelector("li button") as HTMLButtonElement;
  expect(button.dataset.trialReturn).toBe("alternative-er:protector:6");
  button.click();
  expect(tryOn).toHaveBeenCalledWith("er:protector:6", undefined);
  const box = panel.querySelector("input")!;
  box.click();
  await vi.waitFor(() => expect(panel.querySelectorAll("li")).toHaveLength(5));
  expect(write).toHaveBeenLastCalledWith("wearable", { ...restored, offset: 0, cap: false });
  expect(wearableOptions.mock.lastCall?.[0]).toMatchObject({ max_weight: undefined, offset: 0 });
});

it("keeps the first failed page reachable by keyboard and respects focus changes while paging", async () => {
  const { panel, wearableOptions } = mount();
  await vi.waitFor(() => expect(panel.querySelector("li")).toBeTruthy());
  wearableOptions.mockRejectedValueOnce(new Error("offline"));
  const previous = panel.querySelector<HTMLButtonElement>(".wearable-paging > button")!;
  previous.focus();
  previous.click();
  await vi.waitFor(() => expect(panel.querySelector("[role=status] button")).toBeTruthy());
  const retry = panel.querySelector<HTMLButtonElement>("[role=status] button")!;
  expect(document.activeElement).toBe(retry);
  retry.click();
  await vi.waitFor(() => expect(panel.querySelectorAll("li")).toHaveLength(5));
  expect(document.activeElement).toBe(panel.querySelector("li a"));
  const next = panel.querySelector<HTMLButtonElement>(".wearable-paging > button:last-child")!;
  next.focus();
  next.click();
  const list = panel.querySelector("select")!;
  list.focus();
  await vi.waitFor(() => expect(panel.querySelectorAll("li")).toHaveLength(1));
  expect(document.activeElement).toBe(list);
});

it.each([false, true])("defers a page response under a held pointer and leaves a scrolled-away footer alone (%s)", async failed => {
  const updates: (() => void)[] = [];
  const { panel, wearableOptions } = mount(restored, run => updates.push(run));
  await vi.waitFor(() => expect(updates).toHaveLength(1));
  expect(panel.querySelector("li")).toBeNull();
  updates.shift()!();
  expect(panel.querySelectorAll("li")).toHaveLength(1);
  const footer = panel.querySelector<HTMLElement>(".wearable-paging")!;
  vi.spyOn(footer, "getBoundingClientRect").mockReturnValue(new DOMRect(0, -220, 50, 40));
  const previous = footer.querySelector("button")!;
  if (failed) wearableOptions.mockRejectedValueOnce(new Error("offline"));
  previous.focus();
  previous.click();
  await vi.waitFor(() => expect(updates).toHaveLength(1));
  expect(panel.querySelectorAll("li")).toHaveLength(1);
  expect(footer.textContent).toContain("正在查找");
  expect(document.activeElement).toBe(footer);
  updates.shift()!();
  expect(panel.querySelectorAll("li")).toHaveLength(failed ? 0 : 5);
  expect(footer.textContent).toContain(failed ? "重试" : "1 / 2");
  expect(document.activeElement).toBe(footer);
});

it("does not apply a held response after collapsing the candidate list", async () => {
  const updates: (() => void)[] = [];
  const { panel } = mount(restored, run => updates.push(run));
  await vi.waitFor(() => expect(updates).toHaveLength(1));
  panel.open = false;
  updates.shift()!();
  expect(panel.querySelector("li")).toBeNull();
  expect(panel.querySelector(".wearable-paging [role=status]")?.textContent).toBe("");
});

it("ignores a stored filter that does not belong to this piece of armor", async () => {
  const { panel, wearableOptions } = mount({ ...restored, metric: "unknown" });
  expect(panel.open).toBe(false);
  panel.open = true;
  await vi.waitFor(() => expect(panel.querySelectorAll("li")).toHaveLength(5));
  expect(wearableOptions.mock.calls[0]?.[0]).toMatchObject({ offset: 0, sort: "negation.physical" });
});

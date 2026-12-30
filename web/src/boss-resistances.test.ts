import { expect, it, vi } from "vitest";
import type { DatasetChoice } from "./api/types";
import { bossRows, matchesMinimum } from "./boss-forms";
import { mountBossResistances, type BossResistanceResponse } from "./boss-resistances";
import { bossWeaponLookup } from "./boss-weapons";

function resistanceData(): BossResistanceResponse {
  return {
    dataset_id: "eldenring", build_id: "test", rows: [{
      entry_id: "er:npc:1", name: "守门人", stat: {
        variant_id: "npc:1", value_scope: "npc_base", phase: null, cycle: null, multiplayer: null,
        regions: [], hp: 10, stance: 20, damage_negation: {}, limitations: [],
        encounter: { member_id: "er:npc:1", member_type: "boss", game_version: "1.17.1", basis: "healthbar",
          instance_count: 1, name_zh: "守门人", name_en: null, is_dlc: false },
        source_refs: ["local_regulation", "local_original_game"].map(source_id => ({ source_id, game_version: "1.17.1" })),
        disabled_statuses: ["madness", "bleed", "death_blight"],
        resistances: {
          madness: { state: "known", threshold: 999 }, bleed: { state: "known", threshold: 0 },
          death_blight: { state: "unknown", threshold: null }, poison: { state: "known", threshold: 40 },
          scarlet_rot: { state: "known", threshold: 50 }, sleep: { state: "known", threshold: 60 },
          frost: { state: "known", threshold: 20 },
        },
      },
    }],
  };
}

it("keeps disabled values in the list and form view without ranking them as a weakness", () => {
  const data = resistanceData();
  const row = bossRows(data)[0]!;
  expect(matchesMinimum(row, "bleed", "lowest")).toBe(false);
  expect(matchesMinimum(row, "frost", "lowest")).toBe(true);
  const host = document.createElement("div");
  mountBossResistances(host, data, new URLSearchParams({ field: "madness" }), () => {});
  expect(host.querySelector(".boss-resistances__value")?.textContent).toBe("999");
  host.querySelector<HTMLButtonElement>(".boss-resistances__toggle")!.click();
  const readings = [...host.querySelectorAll(".boss-forms tbody tr")].map(tr =>
    [tr.querySelector("th")?.textContent, tr.querySelector("td")?.textContent]);
  expect(readings).toContainEqual(["发狂阈值", "999"]);
  expect(readings).toContainEqual(["出血阈值", "0"]);
  expect(readings).toContainEqual(["死亡咒死阈值", "—"]);
  expect(host.textContent).not.toMatch(/停用|免疫|999 点仍是阈值/);
});

it("offers existing weapon links for a verified original-game excerpt only with matching capabilities", () => {
  const data = resistanceData();
  data.rows[0]!.stat.damage_negation.fire = 0;
  const row = bossRows(data)[0]!;
  const choice: DatasetChoice = {
    id: "eldenring", api_prefix: "", scope: "excerpt", available: true, label: "原版",
    release: { game: "eldenring", dataset: "eldenring", release: "1.17.1" },
    capabilities: { catalog: true, detail: true, entry_links: true, weapon_matrix: true },
    catalog_summary: {
      total: 1, illustrated: 1, category_counts: { weapons: 1 }, category_labels: { weapons: "武器" },
      type_counts: { weapon: 1 }, mod_diff_applicable: false, numeric_fields: { weapon: ["status_buildup.frost"] },
      facets: { effects: [{ value: "frost", count: 1 }] },
    },
  };
  const api = { datasetId: "eldenring", elementalWeapons: vi.fn() };
  const lookup = (key: string, changes: Partial<DatasetChoice> = {}) =>
    bossWeaponLookup({ ...choice, ...changes }, row, key, { api, build: data.build_id, signal: new AbortController().signal });
  expect(lookup("fire")?.querySelector("summary")?.textContent).toContain("火攻击力");
  expect(lookup("frost")?.querySelector("a")?.href).toContain("status_buildup.frost");
  expect(lookup("frost")?.querySelector("a")?.textContent).toMatch(/冻伤.*大于零的武器/);
  expect(lookup("fire", { capabilities: { ...choice.capabilities, weapon_matrix: false } })).toBeUndefined();
  expect(lookup("madness")).toBeUndefined();
  expect(lookup("sleep")).toBeUndefined();
  for (const changes of [
    { id: "other" }, { available: false }, { api_prefix: "/datasets/other" },
    { release: undefined }, { release: { ...choice.release!, release: "1.17" } },
    { capabilities: { ...choice.capabilities, catalog_names_only: true } },
    { capabilities: { ...choice.capabilities, entry_links: false } },
    { mod_collection: { items: 1, illustrated: 1, with_facts: 1 } },
  ]) {
    expect(lookup("fire", changes)).toBeUndefined();
    expect(lookup("frost", changes)).toBeUndefined();
  }
  expect(api.elementalWeapons).not.toHaveBeenCalled();
});

it("shows a match count only while filtering and names the record action", () => {
  const data = resistanceData();
  const { stat } = data.rows[0]!;
  data.rows.push({
    entry_id: "er:npc:1", name: "守门人", stat: { ...stat, variant_id: "npc:2",
      encounter: { ...stat.encounter!, member_id: "er:npc:2" } },
  });
  const host = document.createElement("div");
  mountBossResistances(host, data, new URLSearchParams(), () => {});
  const heading = host.querySelector(".boss-resistances__list > thead th")!;
  expect(heading.textContent).toBe("首领与形态");
  const toggle = host.querySelector<HTMLButtonElement>(".boss-resistances__toggle")!;
  expect(toggle.textContent).toBe("看记录");
  toggle.click();
  expect(host.querySelectorAll(".boss-forms thead a")).toHaveLength(2);
  const search = host.querySelector<HTMLInputElement>(".boss-resistances__filters input")!;
  search.value = "守门人";
  search.dispatchEvent(new Event("input"));
  expect(heading.textContent).toBe("首领与形态 · 2");
  search.value = " ";
  search.dispatchEvent(new Event("input"));
  expect(heading.textContent).toBe("首领与形态");
});

it("keeps an open form while composing, narrowing or sorting, then retires it on a different metric", () => {
  const data = resistanceData();
  const host = document.createElement("div");
  const change = vi.fn();
  mountBossResistances(host, data, new URLSearchParams({ field: "magic" }), change);
  host.querySelector<HTMLButtonElement>(".boss-resistances__toggle")!.click();
  const opened = host.querySelector(".boss-forms")!;
  const search = host.querySelector<HTMLInputElement>(".boss-resistances__filters input")!;
  change.mockClear();
  search.dispatchEvent(new Event("compositionstart"));
  search.value = "shou";
  search.dispatchEvent(new InputEvent("input", { isComposing: true }));
  expect(change).not.toHaveBeenCalled();
  expect(host.contains(opened)).toBe(true);
  search.value = "守门";
  search.dispatchEvent(new Event("compositionend"));
  expect(change.mock.lastCall![0].get("q")).toBe("守门");
  host.querySelector<HTMLButtonElement>(".boss-resistances__list thead button")!.click();
  expect(host.querySelector(".boss-forms")).toBe(opened);
  const metric = host.querySelector<HTMLSelectElement>(".boss-resistances__filters select")!;
  metric.value = "frost";
  metric.dispatchEvent(new Event("change"));
  expect(host.contains(opened)).toBe(false);
  expect(host.querySelector(".boss-forms")).not.toBeNull();
  search.value = "白狼";
  search.dispatchEvent(new Event("input"));
  expect(host.querySelector(".boss-forms")).toBeNull();
  expect(change.mock.lastCall![0].has("forms")).toBe(false);
});

it("keeps the trigger in place when replacing a tall open record above it", () => {
  const data = resistanceData();
  const { stat } = data.rows[0]!;
  data.rows.push({
    entry_id: "er:npc:2", name: "城门卫兵", stat: { ...stat, variant_id: "npc:2",
      encounter: { ...stat.encounter!, member_id: "er:npc:2", name_zh: "城门卫兵" } },
  });
  const host = document.createElement("div");
  mountBossResistances(host, data, new URLSearchParams(), () => {});
  const toggles = host.querySelectorAll<HTMLButtonElement>(".boss-resistances__toggle");
  document.body.append(host);
  const first = toggles[0]!, second = toggles[1]!;
  vi.spyOn(second, "getBoundingClientRect").mockImplementation(() =>
    new DOMRect(0, first.getAttribute("aria-expanded") === "true" ? 420 : -190, 50, 40));
  const scroll = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
  try {
    first.click();
    expect(scroll).not.toHaveBeenCalled();
    second.click();
    expect(first.getAttribute("aria-expanded")).toBe("false");
    expect(second.getAttribute("aria-expanded")).toBe("true");
    expect(scroll).toHaveBeenCalledWith({ top: -610, behavior: "instant" });
    second.click();
    expect(host.querySelector(".boss-forms")).toBeNull();
    expect(scroll).toHaveBeenCalledTimes(1);
  } finally { host.remove(); scroll.mockRestore(); }
});

import { expect, it } from "vitest";
import { bossRows, matchesMinimum } from "./boss-forms";
import { mountBossResistances, type BossResistanceResponse } from "./boss-resistances";

it("keeps disabled values in the list and form view without ranking them as a weakness", () => {
  const data: BossResistanceResponse = {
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

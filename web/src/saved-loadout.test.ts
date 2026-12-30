import { afterEach, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import { loadoutGear } from "./loadout-gear";
import { loadoutWeight, type LoadState } from "./loadout-weight";
import { readPlayerStats, savePlayerStats } from "./player-stats";
import { loadoutRequirements, type EquippedHand } from "./saved-loadout-requirements";

const hands: EquippedHand[] = [{
  slot: "右手 1", name: "名刀月隐",
  hand: {
    config: { id: "er:weapon:9060000", affinity: "standard", level: 0 },
    needs: { strength: 12, dexterity: 18, intelligence: 23, faith: 0, arcane: 0 },
  },
}];

afterEach(() => { localStorage.clear(); });

it("keeps failed lookups scoped to their items and retries only unavailable effects", async () => {
  const head = "er:protector:830000";
  const charm = "er:accessory:4003";
  const wearableBatch = vi.fn().mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue({ items: new Map([[charm, { entity_id: charm }], [head, { entity_id: head }]]) });
  const api = { wearableBatch, datasetId: "eldenring" } as unknown as ApiClient;
  const gear = loadoutGear(api, "build", new AbortController().signal, vi.fn());
  await gear.inspect([head]);
  await gear.inspect([charm]);
  expect(gear.failed).toEqual(new Set([head]));
  expect(gear.effects.get(charm)?.entity_id).toBe(charm);
  gear.retry();
  await gear.inspect([head, charm]);
  expect(wearableBatch.mock.lastCall?.[0]).toEqual([head]);
  expect(gear.effects.get(head)?.entity_id).toBe(head);
  expect(gear.failed.size).toBe(0);
});

it("restores trial edits including blank and invalid fields without changing stored points", () => {
  const controller = new AbortController();
  const mount = () => loadoutRequirements(controller.signal, () => true);
  const effects = { attributes: { intelligence: 6 } };
  savePlayerStats({ strength: 25 });
  const first = mount();
  first.previewStats({ strength: 14, dexterity: 20, intelligence: 17 });
  first.update(hands, effects);
  expect(first.draft?.source).toBe("trial");
  const inputs = first.panel.querySelectorAll("input");
  inputs[0]!.value = "";
  inputs[1]!.value = "101";
  inputs[1]!.dispatchEvent(new Event("input"));
  const draft = first.draft;
  expect(draft?.source).toBe("draft");
  const second = mount();
  second.draft = draft;
  second.panel.open = true;
  second.update(hands, effects);
  const restored = second.panel.querySelectorAll("input");
  expect(restored[0]!.value).toBe("");
  expect(restored[1]!.value).toBe("101");
  expect(restored[1]!.getAttribute("aria-invalid")).toBe("true");
  expect(second.read()).toEqual({ intelligence: 17 });
  expect([...second.panel.querySelectorAll("a")].map(link => link.dataset.saved)).toEqual(
    ["strength", "dexterity", "intelligence"].map(key => "gear:" + key + ":er:weapon:9060000"),
  );
  expect(readPlayerStats()).toEqual({ strength: 25 });
  second.panel.querySelector("button")!.click();
  expect(second.read()).toEqual({ strength: 25 });
  expect(second.draft).toBeUndefined();
  controller.abort();
  expect(first.draft).toBeUndefined();
});

it("keeps current and proposed weights together with their limit when the trial is resumed", () => {
  const state: LoadState = {
    weight: 12.4, unknown: false, pending: false, versions: new Set(["build"]),
    rate: 1, partial: false, endurance: 0, curve: Array(99).fill(64.06),
  };
  const first = loadoutWeight(document.createElement("input"), null, { base: "20", target: "70", mode: "stat" });
  const second = loadoutWeight(document.createElement("input"), null, first.draft);
  second.update(state, { ...state, weight: 5.1 });
  expect([...second.panel.querySelectorAll("strong")].map(item => item.textContent)).toEqual(["12.4 / 64.06", "5.1 / 64.06"]);
  expect(second.panel.textContent).toContain("重量 -7.3");
  expect(second.panel.textContent).toContain("低于 70% 还可加 39.7");
  expect(loadoutWeight(document.createElement("input")).draft).toEqual({ base: "", target: "", mode: "manual" });
});

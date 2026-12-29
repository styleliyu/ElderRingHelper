import { expect, it, onTestFinished, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { attributes, matrixFields, type WeaponMatrix } from "../api/weapon-matrix";
import { smithingPlanner } from "./smithing";

const id = "er:weapon:30030000";
const levels = [0, 1, 2];
const guard = { physical: 100, magic: 48, fire: 50, lightning: 45, holy: 40 };
const initial: DetailStat = {
  projection_version: "p10-equipment-v1", affinity: "standard", upgrade_level: 0, guard_absorption: guard,
  context: "shared", game_version: "1.17.1", guard_boost: 60,
  source_refs: [{ source_id: "local_regulation", game_version: "1.17.1", revision: "sha256:" + "a".repeat(64) }],
};

function matrix(): WeaponMatrix {
  const missing = (keys: readonly string[]) => Object.fromEntries(keys.map(key => [key, null]));
  return {
    dataset_id: "eldenring", entity_id: id, build_id: "test", context: "shared", game_version: "1.17.1",
    equipment_type: "shield", availability: "available", affinities: ["standard"], upgrade_levels: levels,
    rows: levels.map(level => ({
      member_id: id, fact_id: "matrix:" + String(level).repeat(64), applicability: "recorded", affinity: "standard",
      upgrade_level: level, guard_absorption: guard, guard_boost: level < 2 ? 60 : 60.5,
      scaling_coefficients: missing(attributes), scaling_grades: missing(attributes), requirements: missing(attributes),
      attack_power: missing(matrixFields.attack_power), status_buildup: missing(matrixFields.status_buildup),
      not_applicable_fields: [],
    })),
  };
}

function mount() {
  const host = document.createElement("div");
  host.innerHTML = '<div class="stat-toolbar"></div>';
  document.body.append(host);
  const abort = new AbortController();
  onTestFinished(() => { abort.abort(); host.remove(); });
  const api = new ApiClient();
  const materials = vi.spyOn(api, "smithing").mockRejectedValue(new Error("unexpected request"));
  const read = vi.spyOn(api, "weaponMatrix").mockResolvedValue(matrix());
  const update = smithingPlanner(host, api, id, "test", levels, initial, abort.signal);
  return { panel: host.querySelector("details")!, update, materials, read };
}

it("盾牌仅按已核实的矩阵比较格挡，不查询材料或列出未变化的等级", async () => {
  const { panel, read, materials, update } = mount();
  expect(panel.querySelector("summary")?.textContent).toBe("逐级格挡变化");
  expect(read).not.toHaveBeenCalled();
  panel.open = true;
  await vi.waitFor(() => expect(panel.querySelector("table")).not.toBeNull());
  expect(panel.querySelectorAll("li")).toHaveLength(1);
  expect(panel.querySelector("li")?.textContent).toBe("+2防御强度 +0.5 点");
  expect(panel.textContent).not.toMatch(/用料|卢恩|库存|不变/);
  update({ ...initial, upgrade_level: 1 });
  await vi.waitFor(() => expect(panel.querySelector("table")).not.toBeNull());
  expect(panel.querySelector("li")).toBeNull();
  expect(panel.querySelector("input")?.value).toBe("1");
  expect(read).toHaveBeenCalledOnce();
  expect(materials).not.toHaveBeenCalled();
  update({ ...initial, guard_boost: 90 });
  await vi.waitFor(() => expect(panel.textContent).toContain("暂无"));
  expect(panel.querySelector("table, li")).toBeNull();
});

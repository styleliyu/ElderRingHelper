import { expect, it, vi } from "vitest";
import { mountComparison } from "./compare";
import type { ApiClient } from "./api/client";

it("shows a difference only when both weapon projections have comparable conditions", async () => {
  const host = document.createElement("div");
  const detail = vi.fn(async (id: string, query: URLSearchParams) => ({
    build_id: "detail",
    entry: { detail_kind: "weapon", entity_id: id, name_zh: id },
    sections: [{ kind: "weapon", data: {
      available_upgrade_levels: [0, 1], available_affinities: ["standard"],
      stats: [{ game_version: "base", projection_version: "p10-equipment-v1", affinity: "standard", context: "pve",
        source_refs: [{ source_id: "fixture", revision: "r1" }],
        upgrade_level: query.get("context") === "pvp" && id === "右" ? 1 : 0, weight: id === "左" ? 3 : 5,
        status_buildup: { bleed: id === "左" ? 0 : null } }],
    } }],
  }));
  const dispose = mountComparison(host, { entryDetail: detail } as unknown as ApiClient, ["左", "右"]);
  await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
  const values = () => [...host.querySelectorAll("tbody tr")].map(row => [...row.querySelectorAll("td")].map(cell => cell.textContent));
  expect(values()).toEqual([["3", "5", "+2"], ["0", "暂无数据", "暂无数据"]]);
  const context = host.querySelector("select")!;
  context.value = "pvp";
  context.dispatchEvent(new Event("change", { bubbles: true }));
  await vi.waitFor(() => expect(values()[0]).toEqual(["3", "5"]));
  dispose();
});

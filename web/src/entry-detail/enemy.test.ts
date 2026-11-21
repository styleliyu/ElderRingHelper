import { describe, expect, it } from "vitest";
import type { EnemyStat, EntryIdentity } from "../api/types";
import { renderDetailSection } from "./registry";

const entry = { entity_id: "er:npc:1", entity_type: "boss", subcategory: "boss", detail_kind: "boss", aliases: [], is_dlc: false, availability: "available" } satisfies EntryIdentity;
const stat: EnemyStat = {
  variant_id: "npc:123", value_scope: "npc_base", phase: "boss_phase_1", cycle: null, multiplayer: null,
  regions: ["m15_00_00_00"], hp: 0, stance: 80, damage_negation: { physical: 0, fire: null, holy: -20 },
  resistances: { poison: { state: "known", threshold: 999 }, bleed: { state: "known", threshold: 0 },
    sleep: { state: "immune", threshold: null }, madness: { state: "unknown", threshold: null } },
  limitations: ["immunity_unverified"], source_refs: [],
};
function render(stats = [stat], version = "p10-enemy-v1") {
  return renderDetailSection({ kind: "enemy", availability: "partial", context: { game_version: "1.17.1", context: "pve" },
    source_refs: [], data: { projection_version: version, stats } }, entry);
}
describe("enemy details", () => {
  it("distinguishes zero, immunity, unknown and numeric 999 without claiming final combat values", () => {
    const node = render();
    expect(node.textContent).toContain("0 HP");
    expect(node.textContent).toContain("80 点");
    expect(node.textContent).toContain("999 点");
    expect(node.textContent).toContain("免疫");
    expect(node.textContent).toContain("火暂无数据");
    expect(node.textContent).toContain("发狂暂无数据");
    expect(node.textContent).toContain("基础异常抗性阈值");
    expect(node.textContent).toContain("数值 999 保留为阈值");
    expect(node.textContent).not.toMatch(/npc:123|m15_00|boss_phase_1/);
    const labels = [...node.querySelectorAll("dt")].map(label => label.textContent);
    for (const removed of ["词条形态", "周目", "联机", "区域"]) expect(labels).not.toContain(removed);
    expect(node.querySelector(".mechanic-card dt")?.textContent).toBe("基础血量");
  });
  it("switches one variant at a time using a labelled keyboard control", () => {
    const node = render([stat, { ...stat, variant_id: "npc:124", hp: 321 }]);
    expect(node.querySelectorAll(".mechanic-card")).toHaveLength(1);
    const select = node.querySelector("select")!;
    expect(select.closest("label")?.textContent).toContain("阶段与形态");
    select.value = "1";
    select.dispatchEvent(new Event("change"));
    expect(node.textContent).toContain("321 HP");
    expect(node.textContent).not.toContain("0 HP");
    expect(node.querySelectorAll(".mechanic-card")).toHaveLength(1);
  });
  it("keeps Godfrey and Hoarah Loux as phases of one boss with a shared health bar", () => {
    const node = render([{ ...stat, phase: "first_elden_lord_phase_1", hp_shared: true, hp: 3186 },
      { ...stat, phase: "hoarah_loux", hp_shared: true, hp: 3186 }]);
    const select = node.querySelector("select")!;
    expect([...select.options].map(option => option.textContent)).toEqual(["第一阶段 · 葛孚雷", "第二阶段 · 荷莱·露"]);
    expect(node.textContent).toContain("共用血量基础值");
    expect(node.textContent).toContain("不是进入该阶段时的剩余血量");
    select.value = "1";
    select.dispatchEvent(new Event("change"));
    expect(select.selectedOptions[0]?.textContent).toBe("第二阶段 · 荷莱·露");
    expect(node.textContent).not.toContain("版本 1.17.1");
  });
  it("omits removed context strings and rejects unknown projections", () => {
    const node = render([{ ...stat, multiplayer: "<img src=x onerror=alert(1)>" }]);
    expect(node.querySelector("img")).toBeNull();
    expect(node.textContent).not.toContain("<img src=x onerror=alert(1)>");
    expect(render([stat], "future").textContent).not.toContain("0 HP");
  });
});

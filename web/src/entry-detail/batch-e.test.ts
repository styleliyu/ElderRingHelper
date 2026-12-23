// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { DetailSection, EntryIdentity } from "../api/types";
import { CATEGORIES } from "../search/filters";
import { ENTITY_TYPES } from "../search/state";
import { hasDetailContent, renderDetailSection } from "./registry";

describe("Batch E: mechanic category & structured mechanic detail renderer", () => {
  it("places mechanics category right after items on the last grid row", () => {
    const ids = CATEGORIES.map(([id]) => id);
    expect(ids[ids.length - 2]).toBe("items");
    expect(ids[ids.length - 1]).toBe("mechanics");
    expect(ENTITY_TYPES.some(([id]) => id === "mechanic")).toBe(true);
  });

  it("renders structured mechanic rules, thresholds table, limitations, and related links without image", () => {
    const entry: EntryIdentity = {
      entity_id: "er:mechanic:tht-scaling-20",
      entity_type: "mechanic",
      subcategory: "system_mechanic",
      detail_kind: "mechanic",
      name_zh: "武器 20 档精细补正分界",
      name_en: "20-Tier Weapon Scaling Thresholds",
      aliases: ["补正分界", "U补正"],
      is_dlc: false,
      description: "重回巅峰将武器能力加成展示细分为 20 档。",
      availability: "available",
    };
    const section: DetailSection = {
      kind: "mechanic",
      availability: "available",
      context: { game_version: "1.17.1", context: "shared" },
      source_refs: [{ source_id: "tht:MenuValueTableParam:100..119" }],
      data: {
        dataset_id: "the-hollow-throne",
        mode: "standard",
        summary: "武器能力加成细化为 20 档。",
        applies_to: ["武器补正展示"],
        rules: [
          {
            title: "最高档位 U",
            trigger: "原始补正系数 >= 256",
            description: "原版最高仅 S (>=175)，重回巅峰新增 U 与 +/- 细分档。",
            effect: "便于精准区分高强化武器成长差距。",
          },
        ],
        thresholds: [
          { label: "U", range_display: ">= 256", value_display: null, note: "最高档" },
          { label: "S+", range_display: "216 – 255", value_display: null, note: "" },
        ],
        limitations: ["仅影响界面档位展示与分界查询，不篡改基础攻击公式。"],
        vanilla_comparison: "原版仅 7 档（S/A/B/C/D/E/-）。",
        global_impacts: ["覆盖所有武器与法杖圣印记的面板能力加成显示"],
        related_entities: [
          { entity_id: "er:weapon:33280000", name_zh: "丧失杖", name_en: "Staff of Loss", role: "示例武器" },
        ],
        evidence_level: "game_param",
        coverage_note: "由 MenuValueTableParam 100..119 实证。",
      },
    };

    expect(hasDetailContent(section, entry, [section])).toBe(true);
    const rendered = renderDetailSection(section, entry, [section], "the-hollow-throne");
    expect(rendered.dataset.sectionKind).toBe("mechanic");
    expect(rendered.textContent).toContain("机制规则");
    expect(rendered.textContent).toContain("游戏数值");
    expect(rendered.textContent).not.toContain("MenuValueTableParam");
    expect(rendered.textContent).toContain("最高档位 U");
    expect(rendered.textContent).toContain(">= 256");
    expect(rendered.textContent).toContain("丧失杖");
    expect(rendered.querySelector("table.mechanic-threshold-table tbody tr")).not.toBeNull();
    expect(rendered.querySelector("a.text-link")?.getAttribute("href")).toContain("er%3Aweapon%3A33280000");
  });
});

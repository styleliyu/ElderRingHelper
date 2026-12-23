// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { mountEntryDetailPage } from "./page";
import { hasDetailContent, renderDetailSection } from "./registry";

function baseDetail(overrides: Partial<EntryDetailResponse>): EntryDetailResponse {
  return {
    schema_version: "entry-detail-v1",
    build_id: "p5-test-v2",
    status: "found",
    profile: "local-full",
    entry: {
      entity_id: "er:weapon:7510000",
      entity_type: "weapon",
      subcategory: "curved_sword",
      detail_kind: "weapon",
      name_zh: "镰型刀",
      name_en: "Falx",
      aliases: [],
      is_dlc: true,
      description: "角人为了复仇而锻造此刀：\n火焰害我们承受伤痛，我要让他受到报应。",
      availability: "available",
    },
    sections: [],
    links: {
      self: "/v1/entries/er%3Aweapon%3A7510000/detail",
      legacy_entity: "/v1/entities/er%3Aweapon%3A7510000",
    },
    ...overrides,
  };
}

describe("Player Repair Round 2: Acquisition & Diff public views", () => {
  it("renders Falx unconfirmed acquisition once, hides audit boilerplate, and keeps feedback shortcut", async () => {
    setLocale("zh", false);
    const detail = baseDetail({
      sections: [
        {
          kind: "overview",
          availability: "available",
          context: {},
          source_refs: [],
          data: { description: "角人为了复仇而锻造此刀：\n火焰害我们承受伤痛，我要让他受到报应。" },
        },
        {
          kind: "acquisition",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            records: [
              {
                acquisition_id: "p10-placement:unknown:116100:116100:1:er:weapon:7510000",
                acquisition_type: "unknown",
                region: null,
                location: null,
                source_entity_id: null,
                requirements: null,
                prerequisites: [
                  {
                    mapping_status: "unmapped",
                    summary_zh: "已核对发放根与连续奖励行；完整触发条件、通行路线与可重复性尚未核验",
                  },
                ],
              },
            ],
          },
        },
      ],
    });
    const api = {
      datasetId: "eldenring",
      entryDetail: vi.fn().mockResolvedValue(detail),
      diagnostics: vi.fn().mockResolvedValue({ capabilities: { entry_feedback: true } }),
    } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:7510000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/#/entry/er%3Aweapon%3A7510000",
      entryFeedbackEnabled: true,
    });

    await vi.waitFor(() => expect(container.querySelector('[data-section-kind="acquisition"]')).not.toBeNull());
    const acq = container.querySelector<HTMLElement>('[data-section-kind="acquisition"]')!;
    expect(acq.textContent).toContain("暂未确认获取方式。");
    expect(acq.textContent?.match(/暂未确认获取方式。/g)).toHaveLength(1);
    expect(acq.textContent).not.toContain("已核对发放根");
    expect(acq.textContent).not.toContain("地点待核实");
    expect(acq.textContent).not.toContain("前置条件");
    expect(acq.querySelector(".acquisition-card")).toBeNull();
    // Correction entry shortcut must remain attached to the acquisition section
    expect(acq.querySelector(".correction-shortcut")?.textContent).toContain("纠正如何获得");
    // Item quote remains verbatim
    expect(container.textContent).toContain("火焰害我们承受伤痛，我要让他受到报应。");
    dispose();
  });

  it("projects Envoy's Greathorn diff to 2 clean player rows even from legacy raw 18-row payload", async () => {
    setLocale("zh", false);
    const detail = baseDetail({
      entry: {
        entity_id: "er:weapon:23030000",
        entity_type: "weapon",
        subcategory: "colossal_weapon",
        detail_kind: "weapon",
        name_zh: "众使者的扇形笛子",
        name_en: "Envoy's Greathorn",
        aliases: [],
        is_dlc: false,
        description: "大笛子。",
        availability: "available",
      },
      sections: [
        {
          kind: "dataset_diff",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            dataset_id: "the-hollow-throne",
            paired_dataset_id: "eldenring",
            paired_entity_id: "er:weapon:23030000",
            status: "modified",
            diff_items: [
              { field: "EquipParamWeapon.correctFaith", label: "信仰补正系数", vanilla_value: 30, mod_value: 36, delta: "+6", unit: null, category: "other" },
              { field: "EquipParamWeapon.residentSpEffectId", label: "附加效果引用", vanilla_value: -1, mod_value: 5011100, delta: "变更", category: "status" },
              { field: "EquipParamWeapon.spEffectMsgId0", label: "武器被动特效说明(spEffectMsgId0)", vanilla_value: -1, mod_value: "神谕: 能提升圣杯瓶的恢复量", delta: "变更", category: "text" },
              { field: "AtkParam_Pc#2311105", label: "专属武器攻击判定 (AtkParam_Pc#2311105)", vanilla_value: "原版 (3项不同)", mod_value: "hitStopTime: 0.08→0.04", delta: "3 字段改动", category: "other" },
              { field: "Bullet#2695", label: "专属武器弹体参数 (Bullet#2695)", vanilla_value: "原版 (2项不同)", mod_value: "spEffectId3: 0→1665", delta: "2 字段改动", category: "other" },
            ],
            coverage_note: "已核验 7 项维度，检出 18 处差异",
          },
        },
      ],
    });
    const api = { datasetId: "the-hollow-throne", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:23030000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=the-hollow-throne#/entry/er%3Aweapon%3A23030000",
    });

    await vi.waitFor(() => expect(container.querySelector('[data-section-kind="dataset_diff"]')).not.toBeNull());
    const diff = container.querySelector<HTMLElement>('[data-section-kind="dataset_diff"]')!;
    const rows = diff.querySelectorAll("tbody tr");
    expect(rows).toHaveLength(2);
    expect(diff.textContent).toContain("信仰补正系数");
    expect(diff.textContent).toContain("0.3");
    expect(diff.textContent).toContain("0.36");
    expect(diff.textContent).toContain("+0.06");
    expect(diff.textContent).toContain("神谕：能提升圣杯瓶的恢复量");
    expect(diff.textContent).not.toMatch(/AtkParam_Pc#|Bullet#|residentSpEffectId|spEffectId|hitStopTime|检出 18 处|-1/);
    dispose();
  });

  it("omits Firespark Perfume Bottle table and TOC anchor when all 492 rows are Bullet#, while keeping Mod badge", async () => {
    setLocale("zh", false);
    const rawBullets = Array.from({ length: 492 }, (_, idx) => ({
      field: `Bullet#${200010000 + idx}`,
      label: `专属武器弹体参数 (Bullet#${200010000 + idx})`,
      vanilla_value: "原版 (2项不同)",
      mod_value: "spEffectId3: 0→1665, spEffectId4: 0→1667",
      delta: "2 字段改动",
      category: "other",
    }));
    const detail = baseDetail({
      entry: {
        entity_id: "er:weapon:61500000",
        entity_type: "weapon",
        subcategory: "perfume_bottle",
        detail_kind: "weapon",
        name_zh: "火花调香瓶",
        name_en: "Firespark Perfume Bottle",
        aliases: [],
        is_dlc: true,
        description: "调香瓶。",
        availability: "available",
      },
      sections: [
        {
          kind: "overview",
          availability: "available",
          context: {},
          source_refs: [],
          data: { description: "调香瓶。" },
        },
        {
          kind: "dataset_diff",
          availability: "available",
          context: {},
          source_refs: [],
          data: {
            dataset_id: "the-hollow-throne",
            paired_dataset_id: "eldenring",
            paired_entity_id: "er:weapon:61500000",
            status: "modified",
            diff_items: rawBullets,
            coverage_note: "检出 492 处差异",
          },
        },
      ],
    });
    const api = { datasetId: "the-hollow-throne", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const container = document.createElement("main");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: "er:weapon:61500000",
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=the-hollow-throne#/entry/er%3Aweapon%3A61500000",
    });

    await vi.waitFor(() => expect(container.querySelector(".detail-tag--mod-diff")).not.toBeNull());
    expect(container.querySelector(".detail-tag--mod-diff")?.textContent).toBe("Mod 改动");
    expect(container.querySelector('[data-section-kind="dataset_diff"]')).toBeNull();
    expect(container.querySelector("table")).toBeNull();
    expect(container.textContent).not.toContain("Bullet#");
    expect(container.textContent).not.toContain("差异对照");
    dispose();
  });

  it("shows top 6 priority diff rows first and expands remaining valid rows on demand in English without internal keys", () => {
    setLocale("en", false);
    const section = {
      kind: "dataset_diff",
      availability: "available",
      context: {},
      source_refs: [],
      data: {
        dataset_id: "convergence",
        paired_dataset_id: "eldenring",
        status: "modified",
        diff_items: [
          { field: "properStrength", label: "力气需求", vanilla_value: 16, mod_value: 18, delta: "+2" },
          { field: "attackBasePhysics", label: "基础物理攻击", vanilla_value: 138, mod_value: 159, delta: "+21" },
          { field: "correctStrength", label: "力气补正系数", vanilla_value: 50, mod_value: 60, delta: "+10" },
          { field: "weight", label: "重量", vanilla_value: 9, mod_value: 8.5, delta: "-0.5" },
          { field: "poise", label: "强韧度", vanilla_value: 10, mod_value: 12, delta: "+2" },
          { field: "staminaGuardDef", label: "防御强度", vanilla_value: 45, mod_value: 50, delta: "+5" },
          { field: "negation.physical", label: "物理减伤率", vanilla_value: 10, mod_value: 12, delta: "+2%" },
          { field: "isEnhance", label: "可附魔", vanilla_value: 0, mod_value: 1, delta: "+1" },
        ],
      },
    } as const;
    const entry = baseDetail({}).entry;
    expect(hasDetailContent(section as any, entry)).toBe(true);
    const node = renderDetailSection(section as any, entry, [section as any], "convergence");
    expect(node.querySelectorAll("tbody tr")).toHaveLength(6);
    const moreBtn = node.querySelector<HTMLButtonElement>(".dataset-diff-more")!;
    expect(moreBtn.textContent).toContain("Show 2 more changes");
    moreBtn.click();
    expect(node.querySelectorAll("tbody tr")).toHaveLength(8);
    expect(node.textContent).toContain("Physical Negation");
    expect(node.textContent).toContain("Buffable / Enchantable");
    expect(node.textContent).not.toMatch(/properStrength|attackBasePhysics|isEnhance/);
    setLocale("zh", false);
  });
});

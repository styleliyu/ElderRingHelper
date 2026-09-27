import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
import { mountEntryDetailPage } from "./page";

function mount(
  api: ApiClient,
  entityId = "er:weapon:dark-moon-greatsword",
  query = new URLSearchParams(),
) {
  const container = document.createElement("main");
  document.body.append(container);
  const navigate = vi.fn();
  const dispose = mountEntryDetailPage(container, {
    api,
    entityId,
    query,
    navigate,
    currentUrl: () => "http://localhost/ui/#/entry/example",
  });
  return { container, navigate, dispose };
}

async function rendered(container: HTMLElement): Promise<void> {
  await vi.waitFor(() => expect(container.querySelector(".entry-heading h1")).not.toBeNull());
}

describe("entry detail page", () => {
  it("omits quest titles and placeholders when the API omits the section", async () => {
    const detail = fixtureEntryDetail("er:character:ranni")!;
    detail.sections = detail.sections.filter((section) => section.kind !== "questline");
    const api = { entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    expect(container.querySelector('[data-section-kind="questline"]')).toBeNull();
    expect(container.textContent).not.toContain("支线流程");
    expect(container.textContent).toContain("菈妮");
    dispose();
  });

  it.each([
    ["er:weapon:dark-moon-greatsword", "暗月大剑", "武器数值"],
    ["demo:armor:carian-knight", "卡利亚骑士铠甲", "防具数值"],
    ["er:sorcery:rannis-dark-moon", "菈妮的暗月", "法术消耗与需求"],
    ["er:character:ranni", "菈妮", "相关记录"],
    ["demo:creature:black-knife-assassin", "黑刀刺客", "相关记录"],
    ["er:location:moonlight-altar", "月光祭坛", "地点说明"],
    ["demo:material:smithing-stone", "锻造石", "物品用途"],
    ["demo:consumable:flask", "红露滴圣杯瓶", "基本资料"],
    ["demo:item:map", "地图：宁姆格福", "基本资料"],
  ])("renders the player-facing fixture for %s", async (entityId, name, sectionTitle) => {
    const { container, dispose } = mount(new ApiClient({ mode: "fixture" }), entityId);
    await rendered(container);
    expect(container.textContent).toContain(name);
    expect(container.textContent).toContain(sectionTitle);
    expect(container.textContent).not.toContain("build_id");
    expect(container.textContent).not.toContain("schema_version");
    dispose();
  });

  it("restores shareable controls and sends the matching REST query", async () => {
    const entryDetail = vi.fn().mockResolvedValue(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const api = { entryDetail } as unknown as ApiClient;
    const query = new URLSearchParams("version=1.16&context=pve&upgrade=10&affinity=keen");
    const { container, navigate, dispose } = mount(api, undefined, query);
    await rendered(container);
    expect(entryDetail).toHaveBeenCalledWith(
      "er:weapon:dark-moon-greatsword",
      expect.objectContaining({}),
      expect.any(AbortSignal),
    );
    expect((entryDetail.mock.calls[0]?.[1] as URLSearchParams).toString()).toBe(
      "game_version=1.16&context=pve&upgrade_level=10&affinity=keen",
    );
    const form = container.querySelector("form") as HTMLFormElement;
    (form.elements.namedItem("upgrade") as HTMLInputElement).value = "0";
    form.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
    expect(navigate).toHaveBeenCalledWith(expect.stringContaining("upgrade=0"));
    await vi.waitFor(() => expect(entryDetail).toHaveBeenCalledTimes(2));
    dispose();
  });

  it("shows only player-facing contexts and only data-backed affinities", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const weapon = response.sections.find((section) => section.kind === "weapon")!;
    weapon.data!.supports_affinity = true;
    weapon.data!.available_affinities = ["standard", "keen"];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);

    const contexts = container.querySelector<HTMLSelectElement>("[name=context]")!;
    expect([...contexts.options].map((option) => [option.value, option.textContent])).toEqual([
      ["", "全部"], ["pve", "PVE"], ["pvp", "PVP"],
    ]);
    const affinity = container.querySelector<HTMLSelectElement>("[name=affinity]")!;
    expect(affinity.closest<HTMLElement>("[data-mechanic-control=affinity]")?.hidden).toBe(false);
    expect([...affinity.options].map((option) => option.textContent)).toEqual(["全部质变", "普通", "锋利"]);
    dispose();
  });

  it("hides affinity for weapons without affinity data", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const weapon = response.sections.find((section) => section.kind === "weapon")!;
    weapon.data!.supports_affinity = false;
    weapon.data!.available_affinities = [];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.querySelector<HTMLElement>("[data-mechanic-control=affinity]")?.hidden).toBe(true);
    dispose();
  });

  it("keeps zero values, folds evidence, and hides internal source identifiers", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const weapon = response.sections.find((section) => section.kind === "weapon")!;
    const stats = weapon.data?.stats as Record<string, unknown>[];
    stats[0]!.weight = 0;
    stats[0]!.fp_cost = 0;
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.textContent).toContain("0 FP");
    expect(container.querySelector("details:not([open])")).not.toBeNull();
    expect(container.textContent).not.toContain("fixture-game-data");
    dispose();
  });

  it("shows item descriptions without mixing fact summaries into the text", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const overview = response.sections.find((section) => section.kind === "overview")!;
    overview.data!.facts = [{ evidence: "不应混入物品说明的事实摘要" }];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.querySelector("[data-section-kind=overview] h2")?.textContent).toBe("物品说明");
    expect(container.textContent).toContain("侍奉卡利亚女王的月之大剑");
    expect(container.textContent).not.toContain("不应混入物品说明的事实摘要");
    dispose();
  });

  it("shows Chinese acquisition guidance first and keeps English provenance folded", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const acquisition = response.sections.find((section) => section.kind === "acquisition")!;
    const record = (acquisition.data!.records as Record<string, unknown>[])[0]!;
    record.region = "Liurnia";
    record.location = "Liurnia :: Dark Moon Greatsword - near Cathedral of Manus Celes";
    record.region_zh = "湖之利耶尼亚";
    record.location_zh = "玛努斯·瑟利斯大教堂附近";
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);

    const card = container.querySelector<HTMLElement>(".acquisition-card")!;
    expect(card.querySelector(":scope > p")?.textContent).toBe("湖之利耶尼亚 · 玛努斯·瑟利斯大教堂附近");
    const original = card.querySelector<HTMLDetailsElement>(".acquisition-original")!;
    expect(original.open).toBe(false);
    expect(original.textContent).toContain("Cathedral of Manus Celes");
    dispose();
  });

  it("deduplicates formal aliases and groups English evidence under Chinese evidence", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    response.entry.aliases = ["暗月大剑", "Dark Moon Greatsword", "月之大剑"];
    const evidence = response.sections.find((section) => section.kind === "evidence")!;
    evidence.data!.items = [
      {
        evidence_id: "zh",
        evidence_type: "chunk",
        text: "暗月大剑\n中文说明",
        context_excerpt: "暗月大剑\n中文说明",
        title: "暗月大剑 · 物品说明（简体中文）",
        language: "zh",
        evidence_kind: "物品说明",
        source_summary: "游戏内文本",
        related_entities: [{ entity_id: response.entry.entity_id, name_zh: "暗月大剑", name_en: "Dark Moon Greatsword", role: "当前词条" }],
        source_refs: [],
      },
      {
        evidence_id: "en",
        evidence_type: "chunk",
        text: "Dark Moon Greatsword\nEnglish description",
        context_excerpt: "Dark Moon Greatsword\nEnglish description",
        title: "Dark Moon Greatsword · 物品说明（英文）",
        language: "en",
        evidence_kind: "物品说明",
        source_summary: "游戏内文本",
        related_entities: [{ entity_id: response.entry.entity_id, name_zh: "暗月大剑", name_en: "Dark Moon Greatsword", role: "当前词条" }],
        source_refs: [],
      },
    ];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);

    expect(container.textContent).toContain("也称：月之大剑");
    expect(container.textContent).not.toContain("也称：暗月大剑");
    expect(container.querySelectorAll(".detail-evidence")).toHaveLength(1);
    expect(container.textContent).toContain("查看英文原文");
    expect(container.querySelector<HTMLAnchorElement>(".detail-evidence__entity")?.getAttribute("href"))
      .toBe("#/entry/er%3Aweapon%3Adark-moon-greatsword");
    dispose();
  });

  it("shows merged variants and expands the complete dialogue text", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    const evidence = response.sections.find((section) => section.kind === "evidence")!;
    evidence.data!.items = [
      {
        evidence_id: "dialogue",
        evidence_type: "chunk",
        text: "第一句。\n第二句。\n第三句。",
        context_excerpt: "第一句。",
        title: "说话者待确认 · 对话片段 · 与魔女菈妮相关（简体中文）",
        language: "zh",
        evidence_kind: "对话片段",
        source_summary: "游戏内简体中文对话 · 角色台词 · 3 条连续记录",
        complete_text: true,
        merged_evidence_count: 3,
        variant_labels: ["锋利", "雷电"],
        related_entities: [{ entity_id: response.entry.entity_id, name_zh: "魔女菈妮", role: "文本关联词条" }],
        source_refs: [],
      },
    ];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);

    expect(container.textContent).toContain("完整对话");
    expect(container.textContent).toContain("已合并 3 个同文版本");
    expect(container.textContent).toContain("版本：锋利");
    expect(container.querySelector(".detail-evidence__dialogue")?.textContent)
      .toBe("第一句。\n第二句。\n第三句。");
    dispose();
  });

  it("keeps overview facts for characters", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    const overview = response.sections.find((section) => section.kind === "overview")!;
    overview.data!.facts = [{ evidence: "人物事实摘要" }];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    expect(container.querySelector("[data-section-kind=overview] h2")?.textContent).toBe("概览");
    expect(container.textContent).toContain("人物事实摘要");
    dispose();
  });

  it("renders ordered quest stages, evidence states, and safe entity links", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    response.sections.splice(response.sections.length - 1, 0, {
      kind: "questline",
      availability: "partial",
      context: { game_version: "1.16", context: "shared", upgrade_level: null, affinity: null },
      source_refs: [{ source_id: "questpath_lang_zh_cn", kind: "fact", revision: "fixture-quest-v1" }],
      reason: "部分阶段尚未有脚本证据",
      data: {
        quest_id: "er:quest:ranni",
        name_zh: "菈妮的旅程",
        name_en: "Ranni's Journey",
        scope: "base_game",
        characters: [{ entity_id: "er:character:ranni", role: "character", name_zh: "菈妮", name_en: "Ranni" }],
        field_evidence: [{ evidence_id: "quest-evidence-1", field_path: "name_zh", level: "guide", source_refs: [] }],
        stages: [{
          stage_id: "er:quest:ranni:stage:s1",
          display_order: 1,
          title_zh: "与菈妮相会",
          title_en: "Meet Ranni",
          recap_zh: "在高塔与她交谈。",
          recap_en: null,
          next_zh: "前往月光祭坛。",
          next_en: null,
          hint_zh: "先完成必要的会面。",
          hint_en: null,
          warning_zh: "部分后续条件尚未验证。",
          warning_en: null,
          script_verification_status: "unverified",
          conditions: [{ condition_id: "condition-1", condition_type: "guide_instruction", summary_zh: "在夜晚与她交谈。", summary_en: null, operator: "unknown", expected_value: null, field_evidence: [] }],
          state_changes: [{ state_change_id: "state-1", state_type: "guide_outcome", operation: "unknown", summary_zh: "旅程继续。", summary_en: null, resulting_value: null, field_evidence: [] }],
          locations: [{ entity_id: "er:location:moonlight-altar", role: "location", name_zh: "月光祭坛", name_en: "Moonlight Altar" }],
          dialogue_links: [{ dialogue_link_id: "dialogue-1", document_id: "talk-internal-001", speaker_attribution: "unknown", speaker: null, field_evidence: [] }],
          rewards: [{ reward_ref_id: "reward-1", name_zh: "奖励待确认", name_en: null, amount: 1, mapping_status: "unmapped", entity: null, field_evidence: [] }],
          transitions: [{ transition_id: "transition-1", from_stage_id: "er:quest:ranni:stage:s1", to_stage_id: "er:quest:ranni:stage:s2", transition_type: "optional", condition_ids: [], branch_group: null, label_zh: "选择分支", label_en: null, field_evidence: [] }],
          field_evidence: [{ evidence_id: "stage-evidence-1", field_path: "title_zh", level: "unknown", source_refs: [] }],
        }],
      },
    });
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);

    const section = container.querySelector<HTMLElement>('[data-section-kind="questline"]')!;
    expect(section.tagName).toBe("DETAILS");
    expect((section as HTMLDetailsElement).open).toBe(false);
    section.querySelector<HTMLElement>("summary")!.click();
    expect((section as HTMLDetailsElement).open).toBe(true);
    expect(section.textContent).toContain("角色支线");
    expect(section.textContent).toContain("部分验证");
    expect(section.textContent).toContain("与菈妮相会");
    expect(section.textContent).toContain("攻略提示");
    expect(section.textContent).toContain("触发条件");
    expect(section.textContent).toContain("月光祭坛");
    expect(section.querySelector<HTMLAnchorElement>("a.questline-link[href='#/entry/er%3Alocation%3Amoonlight-altar']")?.getAttribute("href"))
      .toBe("#/entry/er%3Alocation%3Amoonlight-altar");
    expect(section.textContent).not.toContain("talk-internal-001");
    expect(section.textContent).not.toContain("er:quest:ranni:stage:s1");
    expect(section.querySelector("ol[aria-label='支线阶段顺序']")).not.toBeNull();
    expect(section.querySelector("[role=status]")?.getAttribute("aria-live")).toBe("polite");
    dispose();
  });

  it.each([
    ["empty", "暂无支线资料"],
    ["restricted", "当前资料范围未开放"],
    ["unavailable", "支线资料不可用"],
    ["error", "支线资料读取失败"],
  ] as const)("keeps the questline %s state explicit", async (availability, copy) => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    response.sections.push({
      kind: "questline",
      availability,
      context: {},
      source_refs: [],
      reason: "fixture questline state",
      data: null,
    });
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    expect(container.querySelector('[data-section-kind="questline"]')?.textContent).toContain(copy);
    dispose();
  });

  it("survives restricted and unknown sections without exposing raw payloads", async () => {
    const response = structuredClone(fixtureEntryDetail("demo:item:map"));
    response.sections[0] = {
      ...response.sections[0]!,
      availability: "restricted_by_profile",
      source_refs: [],
      data: null,
      reason: "private/internal/path.json",
    };
    response.sections.push({
      kind: "future_param_dump",
      availability: "available",
      context: {},
      source_refs: [{ source_id: "private-row-99" }],
      data: { secret_raw_param: "do-not-render" },
    });
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "demo:item:map");
    await rendered(container);
    expect(container.textContent).toContain("当前资料范围未开放");
    expect(container.textContent).toContain("其他资料");
    expect(container.textContent).not.toContain("private/internal/path.json");
    expect(container.textContent).not.toContain("do-not-render");
    expect(container.textContent).not.toContain("private-row-99");
    dispose();
  });

  it("shows safe states for missing entries, timeouts, and unsupported schemas", async () => {
    const missing = { entryDetail: vi.fn().mockRejectedValue(new ApiClientError("raw", "http", 404, "not_found")) } as unknown as ApiClient;
    const missingView = mount(missing);
    await vi.waitFor(() => expect(missingView.container.textContent).toContain("没有找到这个词条"));
    expect(missingView.container.textContent).not.toContain("raw");
    missingView.dispose();

    const timeout = { entryDetail: vi.fn().mockRejectedValue(new ApiClientError("raw timeout", "timeout")) } as unknown as ApiClient;
    const timeoutView = mount(timeout);
    await vi.waitFor(() => expect(timeoutView.container.textContent).toContain("加载时间过长"));
    timeoutView.dispose();

    const unsupported = fixtureEntryDetail("demo:item:map");
    unsupported.schema_version = "entry-detail-v99";
    const schemaView = mount({ entryDetail: vi.fn().mockResolvedValue(unsupported) } as unknown as ApiClient);
    await vi.waitFor(() => expect(schemaView.container.textContent).toContain("详情格式与当前页面不兼容"));
    schemaView.dispose();
  });

  it("aborts an in-flight request when the route is disposed", () => {
    const entryDetail = vi.fn((_entityId: string, _query: URLSearchParams, _signal?: AbortSignal) =>
      new Promise<EntryDetailResponse>(() => undefined));
    const { dispose } = mount({ entryDetail } as unknown as ApiClient);
    const signal = entryDetail.mock.calls[0]?.[2];
    expect(signal).toBeDefined();
    if (!signal) throw new Error("request signal missing");
    expect(signal.aborted).toBe(false);
    dispose();
    expect(signal.aborted).toBe(true);
  });
});

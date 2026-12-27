import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, QuestStageData } from "../api/types";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { renderDetailSection } from "./registry";
import { questStageAnchor, questTextFragment } from "./quest-text";
import { restoreQuestPosition, type QuestPosition } from "./quest-navigation";
import { mountEntryDetailPage } from "./page";

const text = "  🐺前往测试地点。<img src=x onerror=alert(1)>  ";
const evidence = { evidence_id: "guide-text", field_path: "next_zh", level: "guide" as const, source_refs: [{ source_id: "guide", url: "javascript:alert(1)" }] };
function stage(): QuestStageData {
  return {
    stage_id: "er:quest:test:stage:s1", display_order: 1, title_zh: "准备", next_zh: text,
    recap_zh: "回顾", hint_zh: text, warning_zh: text, script_verification_status: "unverified",
    conditions: [
      { condition_id: "instruction", condition_type: "guide_instruction", operator: "unknown", summary_zh: text, field_evidence: [] },
      { condition_id: "required", condition_type: "item_state", operator: "is_true", summary_zh: text, field_evidence: [] },
    ],
    state_changes: [{ state_change_id: "outcome", state_type: "guide_outcome", operation: "unknown", summary_zh: "回顾", field_evidence: [] }],
    locations: [], dialogue_links: [], rewards: [],
    transitions: [{ transition_id: "branch", from_stage_id: "er:quest:test:stage:s1", to_stage_id: "er:quest:test:stage:s2", transition_type: "exclusive", condition_ids: ["required"], label_zh: "选择帮助", field_evidence: [] }],
    field_evidence: [evidence],
    mentions: [{ field_path: "next_zh", start: 5, end: 9, label: "测试地点", entity_id: "er:place:1", mapping_status: "mapped", evidence_ids: ["guide-text"] }],
  };
}

function response(): EntryDetailResponse {
  const result = structuredClone(fixtureEntryDetail("er:character:ranni")!);
  result.profile = "local-full";
  const first = stage();
  result.sections = [{ kind: "questline", availability: "partial", context: {}, source_refs: [{ source_id: "guide" }], data: {
    quest_id: "er:quest:test", name_zh: "测试旅程", scope: "base_game", characters: [],
    stages: [first, { ...stage(), stage_id: "er:quest:test:stage:s2", display_order: 2, title_zh: "结局", transitions: [] }], field_evidence: [],
  } }];
  result.links.relations = null;
  result.links.crafting = null;
  return result;
}

describe("Wiki quest reading", () => {
  it("preserves exact emoji/HTML text, creates safe links and rejects unresolved/stale spans", () => {
    const item = stage().mentions![0]!;
    const node = document.createElement("p");
    node.append(questTextFragment(text, "next_zh", [item]));
    expect(node.textContent).toBe(text);
    expect(node.querySelector("a")?.textContent).toBe("测试地点");
    expect(node.querySelector("a")?.getAttribute("href")).toBe("#/entry/er%3Aplace%3A1");
    expect(node.querySelector("img")).toBeNull();
    node.replaceChildren(questTextFragment(text, "next_zh", [item, { ...item, entity_id: "er:place:2" }]));
    expect(node.querySelector("a")).toBeNull();
    for (const invalid of [{ ...item, mapping_status: "ambiguous" as const }, { ...item, start: 6, end: 10 }, { ...item, evidence_ids: [] }, { ...item, entity_id: "javascript:alert(1)" }]) {
      node.replaceChildren(questTextFragment(text, "next_zh", [invalid]));
      expect(node.textContent).toBe(text);
      expect(node.querySelector("a")).toBeNull();
    }
  });

  it("keeps predicates, warnings and branches while suppressing duplicate guide copies", () => {
    const data = response();
    const node = renderDetailSection(data.sections[0]!, data.entry);
    expect((node as HTMLDetailsElement).open).toBe(false);
    expect(node.querySelectorAll(".questline-directory a")).toHaveLength(2);
    const first = node.querySelector(".questline-stage")!;
    expect(first.textContent).toContain("触发条件");
    expect(first.textContent).toContain("互斥分支");
    expect(first.textContent).toContain("选择帮助");
    expect(first.querySelectorAll(".questline-block > h4")).toHaveLength(5);
    expect(first.textContent?.split("回顾")).toHaveLength(3); // heading + one recap, no guide outcome copy
    expect(first.querySelector(".questline-evidence")).toBeNull();
    expect(first.querySelector("a[href^='javascript']")).toBeNull();
    expect(first.querySelector(".questline-stage-link")?.getAttribute("href")).toContain("anchor=");
  });

  it("old responses without mentions remain readable and directory targets have stable ids", () => {
    const data = response();
    (data.sections[0]!.data!.stages as QuestStageData[]).forEach((value) => delete value.mentions);
    const node = renderDetailSection(data.sections[0]!, data.entry);
    expect(node.querySelector(".questline-stage p")?.textContent).toBe(text);
    expect(node.querySelectorAll(".questline-link")).toHaveLength(0);
    expect(node.querySelector(".questline-stage")?.id).toBe(questStageAnchor(stage().stage_id));
  });

  it("removes unavailable destinations, unrelated origins and their sources without linking over a hidden step", () => {
    const data = response();
    const steps = data.sections[0]!.data!.stages as QuestStageData[];
    const first = steps[0]!;
    const edge = {
      ...first.transitions[0]!, label_zh: "仅本地分支",
      field_evidence: [{ ...evidence, source_refs: [{ source_id: "test", url: "https://hidden.example/edge" }] }],
    };
    first.transitions = [
      { ...edge, to_stage_id: "hidden" },
      { ...edge, from_stage_id: "hidden" },
      { ...edge, to_stage_id: null },
      { ...edge, to_stage_id: "hidden", transition_type: "terminal" },
    ];
    steps[1]!.display_order = 3;
    const node = renderDetailSection(data.sections[0]!, data.entry);
    expect(node.querySelectorAll(".questline-directory a")).toHaveLength(2);
    expect(node.querySelector(".quest-step[open] .questline-stage-link")).toBeNull();
    expect(node.querySelector(".quest-branch, .quest-step__risk, .quest-step__choices")).toBeNull();
    expect(node.outerHTML).not.toMatch(/hidden\.example|仅本地分支|支线结束/);
    expect(node.textContent).toContain("后续走向尚无记录");
  });

  it("warns before choices, distinguishes optional loops and explicit endings, and never invents missing predicates", () => {
    const data = response();
    const first = (data.sections[0]!.data!.stages as QuestStageData[])[0]!;
    const edge = first.transitions[0]!;
    first.transitions = [
      { ...edge, field_evidence: [{ ...evidence, level: "reviewed_derivation", field_path: "transition_type" }] },
      { ...edge, transition_type: "failure", label_zh: null, condition_ids: ["missing-condition"] },
      { ...edge, transition_type: "optional", label_zh: "再次交谈", to_stage_id: first.stage_id, condition_ids: [] },
      { ...edge, transition_type: "terminal", label_zh: null, to_stage_id: null, condition_ids: [] },
    ];
    const node = renderDetailSection(data.sections[0]!, data.entry);
    const notice = node.querySelector(".quest-branches__notice")!;
    expect(notice.nextElementSibling?.classList.contains("questline-list")).toBe(true);
    expect(notice.textContent).toContain("分支关系含推断");
    expect(notice.textContent).toContain("可能错过");
    expect(notice.textContent).toContain("补救方式未单独核实");
    expect(node.querySelector("summary .quest-step__risk")?.textContent).toBe("留意选择");
    expect(node.querySelector("[data-kind=failure]")?.textContent).toContain("暂无分支条件说明");
    expect(node.querySelector("[data-kind=failure]")?.textContent).toContain("具体选择尚无记录");
    expect(node.querySelector("[data-kind=optional]")?.textContent).toContain("仍在当前步骤");
    expect(node.querySelector("[data-kind=terminal]")?.textContent).toBe("支线结束");
    expect(node.querySelector("[data-kind=optional] a, [data-kind=terminal] a")).toBeNull();
    expect(node.querySelectorAll(".quest-branch a")).toHaveLength(2);
    expect(node.querySelectorAll(".quest-step__choices a")).toHaveLength(1);
    expect(node.querySelector(".quest-step__choices a")?.textContent).toContain("查看第 1 步的选择");
  });

  it("opens one step at a time, showing only that step's locations and confirmed reward links", () => {
    const data = response();
    const steps = data.sections[0]!.data!.stages as QuestStageData[];
    steps[0]!.locations = [{ entity_id: "er:place:4", role: "location", name_zh: "旧地点" }];
    steps[1]!.locations = [{ entity_id: "er:place:2", role: "location", name_zh: "新地点" }];
    const reward = {
      reward_ref_id: "one", mapping_status: "mapped" as const, amount: 2, field_evidence: [],
      entity: { entity_id: "er:goods:1", role: "reward" as const, name_zh: "已核实物品" },
    };
    steps[1]!.rewards = [
      reward,
      { ...reward, mapping_status: "ambiguous", name_zh: "同名物品" },
      { ...reward, entity: steps[0]!.locations[0], name_zh: "误标物品" },
    ];
    const node = renderDetailSection(data.sections[0]!, data.entry);
    const active = () => node.querySelector(".quest-step[open]")!;
    expect(active().textContent).toContain("旧地点");
    expect(active().textContent).not.toContain("已核实物品");
    const heading = node.querySelectorAll<HTMLElement>(".quest-step > summary")[1]!;
    heading.click();
    expect(node.querySelectorAll(".quest-step[open]")).toHaveLength(1);
    expect(active().textContent).toContain("新地点");
    expect(active().textContent).not.toContain("旧地点");
    expect(active().textContent).toContain("同名物品待确认");
    expect(active().textContent).toContain("已核实物品 × 2");
    expect(active().querySelectorAll("a[href*=goods]")).toHaveLength(1);
    expect(active().querySelector("a[href$='%3Aplace%3A4']")).toBeNull();
    expect(node.querySelector(".questline-directory [aria-current=step]")?.textContent).toBe("2. 结局");
    heading.click();
    expect(node.querySelector(".quest-step[open]")).toBeNull();
    heading.click();
    expect(active().textContent).toContain("新地点");
  });

  it("keeps guide advice, conflicting sources and verified scripts distinct in English", () => {
    setLocale("en", false);
    try {
      const data = response();
      const item = (data.sections[0]!.data!.stages as QuestStageData[])[0]!;
      item.title_en = "Prepare";
      item.next_en = "Look at the sign.";
      item.transitions[0]!.label_en = "Assist";
      const render = () => renderDetailSection(data.sections[0]!, data.entry).querySelector(".quest-step[open]")!;
      const node = render();
      expect(node.textContent).toContain("Look at the sign.");
      expect(node.textContent).toContain("Guide-based instructions");
      expect(node.textContent).toContain("Exclusive Branch");
      expect(node.textContent).toContain("Recovery options have not been independently verified.");
      expect(node.textContent).toContain("Assist");
      item.script_verification_status = "verified";
      item.field_evidence = [];
      expect(render().textContent).toContain("Sources are incomplete");
      item.field_evidence = [{ ...evidence, level: "game_script", source_refs: [{ source_id: "source", kind: "fact" }] }];
      expect(render().textContent).toContain("Script evidence is available");
      item.script_verification_status = "conflicted";
      expect(render().textContent).toContain("Sources disagree");
    } finally {
      setLocale("zh", false);
    }
  });

  it("opens a direct stage anchor and keyboard directory navigation focuses the stage", async () => {
    const data = response();
    const diagnostics = vi.fn(() => new Promise(() => {}));
    const api = { entryDetail: vi.fn().mockResolvedValue(data), diagnostics } as unknown as ApiClient;
    const container = document.createElement("div"); document.body.append(container);
    const oldScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    const scroll = vi.fn();
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: scroll });
    const dispose = mountEntryDetailPage(container, { api, entityId: data.entry.entity_id,
      query: new URLSearchParams({ anchor: questStageAnchor(stage().stage_id) }), navigate: vi.fn(), currentUrl: () => "http://localhost/" });
    await vi.waitFor(() => expect(container.querySelector<HTMLDetailsElement>("details")?.open).toBe(true));
    expect(container.querySelector(".questline-directory")).not.toBeNull();
    expect(container.querySelector("select")).toBeNull();
    const second = container.querySelectorAll<HTMLAnchorElement>(".questline-directory a")[1]!;
    container.querySelector<HTMLAnchorElement>(".quest-branch a")!.click();
    expect(second.getAttribute("aria-current")).toBe("step");
    expect(container.querySelectorAll(".quest-step[open]")).toHaveLength(1);
    expect(container.querySelector(".quest-step[open] .quest-step__title")?.textContent).toBe("结局");
    container.querySelector<HTMLAnchorElement>(".quest-step[open] .quest-step__choices a")!.click();
    expect(container.querySelector(".quest-step[open] .quest-step__title")?.textContent).toBe("准备");
    second.click();
    expect(document.activeElement?.id).toBe(questStageAnchor("er:quest:test:stage:s2"));
    expect(scroll).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
    dispose();
    if (oldScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", oldScroll);
    else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  });

  it("restores only the matching profile/build/data version history item", () => {
    const data = response();
    const container = document.createElement("div");
    container.append(renderDetailSection(data.sections[0]!, data.entry)); document.body.append(container);
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const position: QuestPosition = { entityId: data.entry.entity_id, buildId: data.build_id, dataVersion: data.data_version ?? null,
      profile: data.profile, open: true, stage: questStageAnchor("er:quest:test:stage:s2"), focusId: null, scrollY: 320 };
    expect(restoreQuestPosition(container, data, position)).toBe(true);
    expect(document.activeElement?.id).toBe(position.stage);
    expect(container.querySelector(".quest-step[open] .quest-step__title")?.textContent).toBe("结局");
    for (const changed of [{ ...data, build_id: "new" }, { ...data, data_version: "other-source" }, { ...data, data_version: "new" }]) {
      container.querySelector<HTMLDetailsElement>("details")!.open = false;
      expect(restoreQuestPosition(container, changed, position)).toBe(false);
      expect(container.querySelector<HTMLDetailsElement>("details")!.open).toBe(false);
    }
    scroll.mockRestore();
  });

  it("bounds scroll history writes and flushes the latest position before a link jump", async () => {
    const data = response();
    const api = { entryDetail: vi.fn().mockResolvedValue(data) } as unknown as ApiClient;
    const container = document.createElement("div"); document.body.append(container);
    const write = vi.fn();
    const dispose = mountEntryDetailPage(container, { api, entityId: data.entry.entity_id,
      query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "http://localhost/", writeQuestPosition: write, openQuestEntry: vi.fn() });
    await vi.waitFor(() => expect(container.querySelector(".questline-stage")).not.toBeNull());
    vi.useFakeTimers();
    const before = write.mock.calls.length;
    for (let i = 0; i < 60; i++) window.dispatchEvent(new Event("scroll"));
    expect(write).toHaveBeenCalledTimes(before);
    vi.advanceTimersByTime(200);
    expect(write).toHaveBeenCalledTimes(before + 1);
    container.querySelector<HTMLAnchorElement>(".questline-stage p a")!.click();
    expect(write).toHaveBeenCalledTimes(before + 2);
    dispose(); vi.useRealTimers();
  });

  it("directory navigation keeps its anchor without the removed conditions panel", async () => {
    const data = response();
    window.history.replaceState(null, "", "#/entry/" + encodeURIComponent(data.entry.entity_id));
    const api = new ApiClient({ mode: "fixture" });
    const detail = vi.spyOn(api, "entryDetail").mockResolvedValue(data);
    const oldScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".questline-directory")).not.toBeNull());
    expect(root.querySelector(".detail-controls")).toBeNull();
    expect(detail).toHaveBeenCalledTimes(1);
    root.querySelector<HTMLAnchorElement>(".questline-directory a")!.click();
    expect(window.location.hash).not.toContain("context=");
    expect(window.location.hash).not.toContain("version=");
    expect(window.location.hash).toContain("anchor=");
    expect(window.history.state.p10Quest.open).toBe(true);
    dispose();
    if (oldScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", oldScroll);
    else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  });

  it.each([false, true])("entry jump and explicit return restore quest expansion, stage and link focus (self=%s)", async (self) => {
    const data = response();
    if (self) (data.sections[0]!.data!.stages as QuestStageData[])[0]!.mentions![0]!.entity_id = data.entry.entity_id;
    window.history.replaceState(null, "", "#/entry/" + encodeURIComponent(data.entry.entity_id));
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "entryDetail").mockImplementation(async (id) => {
      const result = id === data.entry.entity_id ? data : { ...data, entry: { ...data.entry, entity_id: id, name_zh: "测试地点" }, sections: [] };
      return structuredClone(result) as never;
    });
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".questline-stage")).not.toBeNull());
    root.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]")!.open = true;
    const link = root.querySelector<HTMLAnchorElement>(".questline-stage p a")!;
    link.focus(); link.click();
    await vi.waitFor(() => expect(root.querySelector(".quest-return")).not.toBeNull());
    root.querySelector<HTMLButtonElement>(".quest-return")!.click();
    await vi.waitFor(() => expect(root.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]")?.open).toBe(true));
    expect(document.activeElement?.id).toBe(link.id);
    dispose(); scroll.mockRestore();
  });
});

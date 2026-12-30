import { describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, QuestStageData } from "../api/types";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { mountQuestJournal } from "../quest-journal";
import { renderDetailSection } from "./registry";
import { questStageAnchor, questTextFragment } from "./quest-text";
import { questPanels, restoreQuestPosition, restoreQuestStops, type QuestPosition } from "./quest-navigation";
import { mountQuestProgress, questProgressKey, questProgressPrefix } from "./quest-progress";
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

function journal() {
  const data = response();
  const source = data.sections[0]!;
  source.data!.characters = [{ entity_id: data.entry.entity_id, role: "character" }];
  const steps = source.data!.stages as QuestStageData[];
  steps[0]!.transitions[0]!.transition_type = "normal";
  steps[1]!.warning_zh = "";
  const dataset = { id: "eldenring", available: true, capabilities: { quest_rewards: true } };
  const key = questProgressKey(questProgressPrefix(dataset)!, data, source)!;
  const entryDetail = vi.fn().mockResolvedValue(data);
  const api = { datasetId: dataset.id, entryDetail, diagnostics: vi.fn().mockResolvedValue({
    profile: "local-full", status: "ready", capabilities: { quest_player_enabled: true },
    detail: { status: "ready", build_id: data.build_id },
  }) } as unknown as ApiClient;
  return { data, dataset, key, api, entryDetail };
}

describe("Wiki quest reading", () => {
  it("restores story notes, closed warnings and late itineraries independently of the return link", () => {
    const detail = response();
    (detail.sections[0]!.data!.stages as QuestStageData[])[0]!.warning_zh = "对话前确认条件。";
    const root = document.createElement("div");
    const render = () => renderDetailSection(detail.sections[0]!, detail.entry) as HTMLDetailsElement;
    const source = render();
    source.querySelector<HTMLInputElement>(".quest-notes-toggle")!.checked = true;
    source.querySelector<HTMLDetailsElement>(".quest-caution")!.open = false;
    source.querySelector<HTMLDetailsElement>(".quest-conditions")!.open = true;
    const stop = document.createElement("details");
    stop.className = "quest-itinerary";
    stop.innerHTML = '<summary id="first-stop"></summary>';
    stop.open = true;
    source.prepend(stop);
    const panels = questPanels(source);
    const target = render();
    root.append(target);
    const saved = { entityId: detail.entry.entity_id, buildId: detail.build_id, dataVersion: detail.data_version ?? null,
      profile: detail.profile, open: true, stage: null, focusId: null, scrollY: 0, panels };
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    try {
      expect(restoreQuestPosition(root, detail, { ...saved, buildId: "stale" })).toBe(false);
      expect(target.querySelector<HTMLInputElement>(".quest-notes-toggle")!.checked).toBe(false);
      expect(restoreQuestPosition(root, detail, saved)).toBe(true);
      expect(target.querySelector<HTMLInputElement>(".quest-notes-toggle")!.checked).toBe(true);
      expect(target.querySelector<HTMLDetailsElement>(".quest-conditions")!.open).toBe(true);
      expect(target.querySelector<HTMLDetailsElement>(".quest-caution")!.open).toBe(false);
      stop.open = false;
      target.prepend(stop);
      restoreQuestStops(target, saved.panels);
      expect(stop.open).toBe(true);
      expect(JSON.stringify(panels)).not.toContain("回顾");
    } finally {
      scroll.mockRestore();
    }
  });

  it.each([false, true])("keeps the same journal checklist link unless a new interaction intervenes (%s)", async interrupted => {
    const { data, dataset, key, api } = journal();
    const id = questStageAnchor("er:quest:test:stage:s1");
    localStorage.setItem(key, JSON.stringify({ entry: data.entry.entity_id, done: [[id, 1]] }));
    const historyState = history.state;
    const scroll = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
    const root = document.createElement("div");
    root.addEventListener("click", event => event.preventDefault());
    document.body.append(root);
    const panel = () => root.querySelector<HTMLDetailsElement>(".quest-journal__review")!;
    const first = () => panel().querySelector<HTMLAnchorElement>(".quest-journal__steps a")!;
    let dispose = mountQuestJournal(root, api, dataset);
    try {
      await vi.waitFor(() => expect(panel()).not.toBeNull());
      expect(panel().querySelector("summary")?.textContent).toBe("回看步骤 · 未勾 1 步");
      expect(panel().querySelector('option[value="all"]')?.textContent).toBe("全部记录");
      panel().open = true;
      const filter = panel().querySelector("select")!;
      filter.value = "all";
      filter.dispatchEvent(new Event("change"));
      vi.spyOn(first(), "getBoundingClientRect").mockReturnValue(new DOMRect(0, 117, 180, 60));
      first().click();
      expect(history.state.questJournal).toMatchObject({ open: true, filter: "all", top: 117 });
      expect(JSON.stringify(history.state.questJournal)).not.toContain("测试旅程");
      dispose();
      dispose = mountQuestJournal(root, api, dataset);
      if (interrupted) window.dispatchEvent(new Event("wheel"));
      await vi.waitFor(() => expect(panel()).not.toBeNull());
      expect(panel().open).toBe(!interrupted);
      if (interrupted) expect(scroll).not.toHaveBeenCalled();
      else {
        expect(panel().querySelector("select")?.value).toBe("all");
        expect(document.activeElement).toBe(first());
        expect(scroll).toHaveBeenLastCalledWith({ top: -117, behavior: "instant" });
      }
    } finally {
      dispose();
      root.remove();
      localStorage.removeItem(key);
      history.replaceState(historyState, "");
      scroll.mockRestore();
    }
  });

  it("replaces stale journal progress and announces the update instead of deleting the newer bookmark", async () => {
    const { data, dataset, key, api } = journal();
    const save = (n: number) => localStorage.setItem(key, JSON.stringify({
      entry: data.entry.entity_id, done: [], bookmark: [questStageAnchor("er:quest:test:stage:s" + n), n],
    }));
    const root = document.createElement("div");
    document.body.append(root);
    save(1);
    const dispose = mountQuestJournal(root, api, dataset);
    try {
      const first = () => root.querySelector<HTMLButtonElement>(".quest-journal__actions button")!;
      await vi.waitFor(() => expect(first()).not.toBeNull());
      first().click();
      save(2);
      first().click();
      expect(document.activeElement?.textContent).toBe("进度已更新，未清除。");
      expect(root.querySelector(".quest-journal__links a")?.textContent).toContain("第 2 步");
      expect(localStorage.getItem(key)).toContain("stage:s2");
      expect(first().textContent).toBe("清除进度");
      first().click();
      first().click();
      expect(localStorage.getItem(key)).toBeNull();
      expect(root.querySelector(".quest-journal")).toBeNull();
    } finally {
      dispose();
      root.remove();
      localStorage.removeItem(key);
    }
  });

  it("retries interrupted journal reads once and never substitutes saved labels for restricted data", async () => {
    const { data, dataset, key, api, entryDetail } = journal();
    const root = document.createElement("div");
    document.body.append(root);
    const saved = JSON.stringify({ entry: data.entry.entity_id, done: [[questStageAnchor("er:quest:test:stage:s1"), 1]] });
    localStorage.setItem(key, saved);
    entryDetail.mockRejectedValueOnce(new ApiClientError("private", "network"));
    let dispose = mountQuestJournal(root, api, dataset);
    try {
      await vi.waitFor(() => expect(root.querySelector("[role=status]")).not.toBeNull());
      expect(root.textContent).not.toMatch(/private|测试旅程/);
      const retry = root.querySelector("button")!;
      retry.focus();
      retry.click();
      retry.click();
      await vi.waitFor(() => expect(root.querySelector(".quest-journal__links a")).not.toBeNull());
      expect(document.activeElement).toBe(root.querySelector(".quest-journal__links a"));
      expect(root.querySelector("[role=status]")).toBeNull();
      expect(entryDetail).toHaveBeenCalledTimes(2);
      dispose();
      entryDetail.mockRejectedValueOnce(new ApiClientError("private", "http", 403));
      dispose = mountQuestJournal(root, api, dataset);
      await vi.waitFor(() => expect(entryDetail).toHaveBeenCalledTimes(3));
      expect(root.childElementCount).toBe(0);
      expect(localStorage.getItem(key)).toBe(saved);
    } finally {
      dispose();
      root.remove();
      localStorage.removeItem(key);
    }
  });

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
    expect(node.querySelectorAll(".questline-stages > .questline-stage")).toHaveLength(2);
    const first = node.querySelector(".questline-stage")!;
    expect(first.textContent).toContain("触发条件");
    expect(first.querySelector(".quest-step__risk")?.textContent).toBe("分歧");
    expect(first.querySelector(".quest-branch[data-kind=exclusive] a")?.textContent).toBe("选择帮助 → 第 2 步");
    expect(first.querySelectorAll(".questline-block > h4")).toHaveLength(1);
    expect([...first.querySelectorAll(".questline-list__text")].map(item => item.textContent)).toEqual([text]);
    expect(first.querySelector(".quest-step__warning")?.textContent).toBe(text);
    expect(first.querySelector(".quest-step__warning a")?.getAttribute("href")).toBe("#/entry/er%3Aplace%3A1");
    expect(first.querySelector(".quest-step__next, .quest-step__hint, img")).toBeNull();
    expect(first.querySelector(".quest-step__notes")?.textContent).toBe("回顾");
    expect(first.textContent?.split("回顾")).toHaveLength(2);
    expect(first.querySelector(".questline-evidence")).toBeNull();
    expect(first.querySelector("a[href^='javascript']")).toBeNull();
    expect(first.querySelector(".questline-stage-link")?.getAttribute("href")).toContain("anchor=");
  });

  it("old responses without mentions remain readable and timeline targets have stable ids", () => {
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
      { ...edge, transition_type: "terminal" },
    ];
    steps[1]!.display_order = 3;
    const node = renderDetailSection(data.sections[0]!, data.entry);
    expect(node.querySelectorAll(".questline-stages > .questline-stage")).toHaveLength(2);
    expect(node.querySelector(".questline-stage .questline-stage-link")).toBeNull();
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
    const risk = node.querySelector(".questline-stage__heading .quest-step__risk[data-missable]")!;
    expect(risk.textContent).toBe("可能错过");
    expect(risk.compareDocumentPosition(node.querySelector(".quest-branches")!)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(node.querySelector("[data-kind=exclusive] a")?.textContent).toBe("选择帮助 → 第 2 步");
    expect(node.querySelector("[data-kind=failure] .quest-branch__kind")?.textContent).toBe("风险");
    expect(node.querySelector("[data-kind=failure]")?.textContent).toContain("暂无分支条件说明");
    expect(node.querySelector("[data-kind=failure]")?.textContent).toContain("具体选择尚无记录");
    expect(node.querySelector("[data-kind=optional]")?.textContent).toBe("再次交谈");
    expect(node.querySelector("[data-kind=terminal] .quest-branch__kind")?.textContent).toBe("支线结束");
    expect(node.querySelector("[data-kind=optional] a, [data-kind=terminal] a")).toBeNull();
    expect(node.querySelectorAll(".quest-branch a")).toHaveLength(2);
    expect([...node.querySelectorAll<HTMLAnchorElement>(".quest-branch a")].map(link => link.dataset.questAnchor))
      .toEqual(Array(2).fill(questStageAnchor("er:quest:test:stage:s2")));
    expect(node.querySelectorAll(".quest-branch")).toHaveLength(4);
  });

  it("keeps each step's locations and confirmed rewards separate", () => {
    const data = response();
    const steps = data.sections[0]!.data!.stages as QuestStageData[];
    steps[0]!.locations = [{ entity_id: "er:place:4", role: "location", name_zh: "旧地点" }];
    steps[1]!.locations = [{ entity_id: "er:place:2", role: "location", name_zh: "新地点" }];
    const reward = {
      reward_ref_id: "one", mapping_status: "mapped" as const, amount: 2,
      field_evidence: [{ ...evidence, field_path: "entity_id", source_refs: [{ source_id: "review", kind: "fact" as const }] }],
      entity: { entity_id: "er:goods:1", role: "reward" as const, name_zh: "已核实物品" },
    };
    steps[1]!.rewards = [
      reward,
      { ...reward, mapping_status: "ambiguous", name_zh: "同名物品" },
      { ...reward, entity: steps[0]!.locations[0], name_zh: "误标物品" },
    ];
    const node = renderDetailSection(data.sections[0]!, data.entry);
    const [first, second] = node.querySelectorAll<HTMLElement>(".questline-stages > .questline-stage");
    expect(first!.textContent).toContain("旧地点");
    expect(first!.textContent).not.toContain("已核实物品");
    expect(second!.textContent).toContain("新地点");
    expect(second!.textContent).not.toContain("旧地点");
    expect(second!.textContent).toContain("同名物品 · 同名物品待确认");
    expect(second!.textContent).toContain("已核实物品 × 2");
    expect(second!.querySelectorAll("a[href*=goods]")).toHaveLength(1);
    expect(second!.querySelector("a[href$='%3Aplace%3A4']")).toBeNull();
    expect([...second!.querySelectorAll("h4")].map(title => title.textContent))
      .toEqual(["触发条件", "本步地点", "奖励", "物品待确认"]);
    const unconfirmed = [...second!.querySelectorAll("h4")].at(-1)!.parentElement!;
    expect(unconfirmed.textContent).toContain("误标物品");
    expect(unconfirmed.querySelector("a")).toBeNull();
    expect(node.querySelectorAll(".quest-step__body")).toHaveLength(2);
    expect(node.querySelector(".questline-stage > details")).toBeNull();
  });

  it("keeps guide advice, conflicting sources and verified scripts distinct in English", () => {
    setLocale("en", false);
    try {
      const data = response();
      const item = (data.sections[0]!.data!.stages as QuestStageData[])[0]!;
      item.title_en = "Prepare";
      item.next_en = "Look at the sign.";
      item.transitions[0]!.label_en = "Assist";
      item.field_evidence = [{ ...evidence, source_refs: [{ source_id: "guide", url: "https://guide.example/step" }] }];
      item.transitions[0]!.field_evidence = [{ ...evidence, field_path: "transition_type", level: "reviewed_derivation" }];
      const render = () => renderDetailSection(data.sections[0]!, data.entry).querySelector(".questline-stage")!;
      const node = render();
      expect(node.textContent).toContain("Look at the sign.");
      expect(node.querySelector(".questline-evidence a")?.textContent).toBe("guide.example");
      expect(node.textContent).toContain("Exclusive Branch");
      expect(node.textContent).toContain("Inferred branches. Recovery is unverified.");
      expect(node.textContent).toContain("Assist");
      item.script_verification_status = "verified";
      item.field_evidence = [];
      expect(render().textContent).toContain("Other conditions may apply.");
      item.field_evidence = [{ ...evidence, level: "game_script", source_refs: [{ source_id: "source", kind: "fact", url: "https://script.example/step" }] }];
      expect(render().querySelector(".questline-evidence a")?.textContent).toBe("script.example");
      expect(render().textContent).not.toContain("Other conditions may apply.");
      item.script_verification_status = "conflicted";
      expect(render().querySelector(".quest-step__conflict")?.textContent).toBe("Sources disagree about this step.");
    } finally {
      setLocale("zh", false);
    }
  });

  it("resumes at a bookmarked step and follows its branch back without saving the story text", async () => {
    const data = response();
    const steps = data.sections[0]!.data!.stages as QuestStageData[];
    const last = { ...stage(), stage_id: "er:quest:test:stage:s8", display_order: 8, transitions: [] };
    steps.push(last);
    for (const step of [steps[0]!, last]) step.hint_zh = "第三座塔";
    data.sections[0]!.data!.characters = [{ entity_id: data.entry.entity_id, role: "character", name_zh: "向导" }];
    const dataset = { id: "eldenring", label: "本篇", available: true, capabilities: { quest_rewards: true } };
    const api = { entryDetail: vi.fn().mockResolvedValue(data) } as unknown as ApiClient;
    const root = document.createElement("div");
    document.body.append(root);
    const write = vi.fn<(position: QuestPosition) => void>();
    const anchor = vi.fn();
    const scroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
    const dispose = mountEntryDetailPage(root, { api, entityId: data.entry.entity_id, query: new URLSearchParams(),
      navigate: vi.fn(), currentUrl: () => "http://localhost/", writeQuestPosition: write, updateQuestAnchor: anchor });
    try {
      await vi.waitFor(() => expect(root.querySelector("details[data-section-kind=questline]")).not.toBeNull());
      const section = root.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]")!;
      const summary = section.querySelector<HTMLElement>(":scope > summary")!;
      const title = summary.textContent;
      expect(summary.dataset.start).toBe("阅读支线");
      section.open = true;
      mountQuestProgress(section, dataset.id, data, dataset);
      const pins = section.querySelectorAll<HTMLButtonElement>(".quest-resume-here");
      expect(pins).toHaveLength(3);
      const resume = () => section.querySelector<HTMLAnchorElement>("a.quest-resume")!;
      const current = (step: QuestStageData) => {
        const id = questStageAnchor(step.stage_id);
        expect(anchor).toHaveBeenLastCalledWith(id, undefined);
        expect(document.activeElement?.id).toBe(id);
        expect(root.querySelector(".questline-stage--current[aria-current=step]")?.id).toBe(id);
        expect(root.querySelectorAll("[aria-current=step]")).toHaveLength(1);
        expect(write.mock.lastCall?.[0]).toMatchObject({ stage: id, focusId: id, open: true });
      };
      pins[2]!.click();
      expect(pins[2]!.getAttribute("aria-pressed")).toBe("true");
      expect(resume().dataset.questAnchor).toBe(questStageAnchor(last.stage_id));
      expect(summary.dataset.start).toBe("续读位置 · 第 8 步");
      expect(summary.textContent).toBe(title);
      resume().click();
      current(last);
      pins[0]!.click();
      expect(pins[2]!.getAttribute("aria-pressed")).toBe("false");
      resume().click();
      current(steps[0]!);
      root.querySelector<HTMLAnchorElement>(".quest-branch a")!.click();
      current(steps[1]!);
      const origin = root.querySelector<HTMLAnchorElement>(".quest-origin")!;
      expect(origin.textContent).toBe("↖ 返回第 1 步");
      origin.click();
      current(steps[0]!);
      expect(root.querySelector(".quest-origin")).toBeNull();
      const check = root.querySelector<HTMLInputElement>(".quest-done input")!;
      check.click();
      expect(pins[0]!.hidden).toBe(true);
      expect(pins[0]!.getAttribute("aria-pressed")).toBe("false");
      check.click();
      expect(pins[0]!.hidden).toBe(false);
      expect(summary.dataset.start).toBe("阅读支线");
      expect(JSON.stringify(write.mock.calls)).not.toMatch(/第三座塔|测试地点/);
      expect(api.entryDetail).toHaveBeenCalledTimes(1);
    } finally {
      dispose();
      root.remove();
      if (scroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", scroll);
      else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
    }
  });

  it("opens a direct stage anchor and preserves keyboard focus through a branch and its return link", async () => {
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
    expect(container.querySelector(".questline-directory, .quest-flow, select")).toBeNull();
    const stages = container.querySelectorAll<HTMLElement>(".questline-stage");
    expect(document.activeElement).toBe(stages[0]);
    const branch = container.querySelector<HTMLAnchorElement>(".quest-branch a")!;
    branch.focus();
    branch.click();
    expect(stages[1]!.getAttribute("aria-current")).toBe("step");
    expect(container.querySelectorAll("[aria-current=step]")).toHaveLength(1);
    expect(container.querySelector("[aria-current=step] .quest-step__title")?.textContent).toBe("结局");
    container.querySelector<HTMLAnchorElement>("[aria-current=step] .quest-origin")!.click();
    expect(container.querySelector("[aria-current=step] .quest-step__title")?.textContent).toBe("准备");
    branch.click();
    expect(document.activeElement?.id).toBe(questStageAnchor("er:quest:test:stage:s2"));
    expect(scroll).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
    dispose();
    if (oldScroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", oldScroll);
    else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  });

  it.each(["route", "stops", "flow", "heading"])("restores %s focus to the matching step even if the viewport tracked another", mode => {
    const data = response();
    const steps = data.sections[0]!.data!.stages as QuestStageData[];
    const root = document.createElement("div");
    const section = renderDetailSection(data.sections[0]!, data.entry) as HTMLDetailsElement;
    root.append(section);
    document.body.append(root);
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const second = questStageAnchor(steps[1]!.stage_id);
    const focusId = mode === "heading" ? second + "-heading" : mode + "-" + second + (mode === "flow" ? ":place-0" : "");
    const saved = { entityId: data.entry.entity_id, buildId: data.build_id, profile: data.profile,
      dataVersion: data.data_version ?? null, open: true, stage: questStageAnchor(steps[0]!.stage_id), scrollY: 250, focusId };
    try {
      expect(restoreQuestPosition(root, data, saved)).toBe(true);
      expect(section.open).toBe(true);
      expect(root.querySelector(".questline-stage--current")?.id).toBe(second);
      expect(document.activeElement?.id).toBe(second);
      expect(scroll).toHaveBeenCalledWith({ top: 250, behavior: "instant" });
      expect(root.querySelector(".quest-flow")).toBeNull();
    } finally {
      scroll.mockRestore();
      root.remove();
    }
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
    expect(container.querySelector("[aria-current=step] .quest-step__title")?.textContent).toBe("结局");
    for (const changed of [{ ...data, build_id: "new" }, { ...data, data_version: "other-source" }, { ...data, data_version: "new" }]) {
      container.querySelector<HTMLDetailsElement>("details")!.open = false;
      expect(restoreQuestPosition(container, changed, position)).toBe(false);
      expect(container.querySelector<HTMLDetailsElement>("details")!.open).toBe(false);
    }
    for (const change of [{ profile: "other" }, { entityId: "other" }, { scrollY: Infinity }]) {
      expect(restoreQuestPosition(container, data, { ...position, ...change })).toBe(false);
    }
    expect(scroll).toHaveBeenCalledOnce();
    scroll.mockRestore();
    container.remove();
  });

  it("keeps a direct relationship link open on refresh with a passive closed quest snapshot", async () => {
    const data = response();
    const character = fixtureEntryDetail("er:character:ranni");
    data.links.relations = character.links.relations;
    data.sections.push(character.sections.find(section => section.kind === "relationship_summary")!);
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "entryDetail").mockResolvedValue(data);
    const container = document.createElement("div");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api, entityId: data.entry.entity_id, query: new URLSearchParams({ anchor: "section-relations" }),
      navigate: vi.fn(), currentUrl: () => "http://localhost/",
      readQuestPosition: () => ({
        entityId: data.entry.entity_id, buildId: data.build_id, dataVersion: data.data_version ?? null,
        profile: data.profile, open: false, stage: null, focusId: null, scrollY: 160,
      }),
    });
    try {
      await vi.waitFor(() => expect(container.querySelector("#section-relations[open]")).not.toBeNull());
      expect(container.querySelector("details[data-section-kind=questline][open]")).toBeNull();
    } finally { dispose(); container.remove(); }
  });

  it("bounds scroll history writes and flushes the latest position before a link jump", async () => {
    const data = response();
    const api = { entryDetail: vi.fn().mockResolvedValue(data) } as unknown as ApiClient;
    const container = document.createElement("div"); document.body.append(container);
    const write = vi.fn();
    const dispose = mountEntryDetailPage(container, { api, entityId: data.entry.entity_id,
      query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "http://localhost/", writeQuestPosition: write, openQuestEntry: vi.fn() });
    await vi.waitFor(() => expect(container.querySelector(".questline-stage")).not.toBeNull());
    container.querySelector<HTMLDetailsElement>("details[data-section-kind=questline]")!.open = true;
    const jump = container.querySelector<HTMLAnchorElement>(".questline-stage p a")!;
    jump.focus();
    vi.useFakeTimers();
    const before = write.mock.calls.length;
    for (let i = 0; i < 60; i++) window.dispatchEvent(new Event("scroll"));
    expect(write).toHaveBeenCalledTimes(before);
    vi.advanceTimersByTime(200);
    expect(write).toHaveBeenCalledTimes(before + 1);
    jump.click();
    expect(write).toHaveBeenCalledTimes(before + 2);
    expect(write.mock.lastCall![0]).toMatchObject({ focusId: jump.id, stage: questStageAnchor(stage().stage_id) });
    dispose(); container.remove(); vi.useRealTimers();
  });

  it("timeline navigation keeps its anchor without the removed conditions panel", async () => {
    const data = response();
    window.history.replaceState(null, "", "#/entry/" + encodeURIComponent(data.entry.entity_id));
    const api = new ApiClient({ mode: "fixture" });
    const detail = vi.spyOn(api, "entryDetail").mockResolvedValue(data);
    const oldScroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".quest-branch a")).not.toBeNull());
    expect(root.querySelector(".detail-controls")).toBeNull();
    expect(detail).toHaveBeenCalledTimes(1);
    root.querySelector<HTMLAnchorElement>(".quest-branch a")!.click();
    expect(window.location.hash).not.toContain("context=");
    expect(window.location.hash).not.toContain("version=");
    expect(decodeURIComponent(window.location.hash)).toContain("anchor=" + questStageAnchor("er:quest:test:stage:s2"));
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

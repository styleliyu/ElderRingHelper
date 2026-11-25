import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, QuestStageData } from "../api/types";
import { createApp } from "../app";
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
      profile: data.profile, open: true, stage: questStageAnchor(stage().stage_id), focusId: null, scrollY: 320 };
    expect(restoreQuestPosition(container, data, position)).toBe(true);
    expect(document.activeElement?.id).toBe(position.stage);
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

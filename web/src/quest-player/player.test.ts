import { beforeEach, describe, expect, it, vi } from "vitest";
import { webcrypto } from "node:crypto";
import type { ApiClient } from "../api/client";
import type { DetailSection, QuestlineData, QuestStageData } from "../api/types";
import { fixtureEntryDetail } from "../api/fixtures";
import { mountEntryDetailPage } from "../entry-detail/page";
import { candidates, conditionKey, conflicts, emptyProgress, semanticFingerprint } from "./state";
import { PREFIX, ProgressStore } from "./storage";
import { mountQuestPlayer } from "./view";

function stage(id: string): QuestStageData {
  return { stage_id: id, display_order: Number(id.slice(-1)), title_zh: `秘密标题${id}`, next_zh: `未分级正文${id}`,
    script_verification_status: "unverified", conditions: [{ condition_id: "c", condition_type: "item_state", operator: "unknown", summary_zh: "秘密条件", field_evidence: [] }],
    state_changes: [], locations: [{ entity_id: "er:place:secret", role: "location", name_zh: `秘密地点${id}` }], dialogue_links: [],
    rewards: [{ reward_ref_id: "r", name_zh: `秘密奖励${id}`, mapping_status: "unmapped", field_evidence: [] }], transitions: [], field_evidence: [] };
}
function quest(): QuestlineData {
  const first = stage("s1"), second = stage("s2"), third = stage("s3");
  first.transitions = ["s2", "s3"].map((id, index) => ({ transition_id: `edge${index}`, from_stage_id: "s1", to_stage_id: id,
    transition_type: "exclusive", branch_group: "choice", condition_ids: ["c"], label_zh: `未来分支${id}`, field_evidence: [] }));
  second.transitions = [{ transition_id: "terminal", from_stage_id: "s2", to_stage_id: null, transition_type: "terminal", condition_ids: [], field_evidence: [] }];
  return { quest_id: "er:quest:test", scope: "base_game", name_zh: "真实结构测试", stages: [first, second, third], characters: [], field_evidence: [] };
}
const context = { profile: "local-full", quest: "er:quest:test", version: "v1", fingerprint: "hash", slot: "1" };
it("keeps identical task IDs and versions in separate dataset progress stores", () => {
  const vanilla = new ProgressStore(context, quest());
  const convergence = new ProgressStore({ ...context, dataset: "convergence" }, quest());
  expect(vanilla.key).not.toBe(convergence.key);
  expect(vanilla.key).toBe(PREFIX + JSON.stringify([context.profile, context.quest, context.slot, context.version]));
});
function response() {
  const response = structuredClone(fixtureEntryDetail("er:character:ranni")!);
  response.profile = "local-full"; response.data_version = "v1";
  response.sections = [{ kind: "questline", availability: "partial", context: {}, source_refs: [], data: quest() as unknown as Record<string, unknown> }];
  response.links.crafting = null; response.links.relations = null; return response;
}
function change(root: HTMLElement, name: string, value: string) {
  const select = root.querySelector<HTMLSelectElement>(`[name=${name}]`)!; select.value = value; select.dispatchEvent(new Event("change"));
}
function clickText(root: HTMLElement, text: string) {
  const button = [...root.querySelectorAll<HTMLButtonElement>("button")].find(button => button.textContent?.includes(text));
  expect(button, text).toBeDefined(); button!.click();
}
beforeEach(() => { window.localStorage.clear(); });

describe("manual progress and explicit edges", () => {
  it("unknown does not pass; false remains blocked; exclusive conflict suspends candidates and undo recomputes", () => {
    const q = quest(), store = new ProgressStore(context, q);
    expect(store.state).toEqual(emptyProgress());
    store.update(s => { s.current = "s1"; });
    expect(candidates(q, store.state).every(c => c.status === "unknown")).toBe(true);
    store.update(s => { s.stages.s1 = "completed"; s.conditions[conditionKey("s1", "c")] = "not_met"; });
    expect(candidates(q, store.state).every(c => c.status === "blocked")).toBe(true);
    store.update(s => { s.conditions[conditionKey("s1", "c")] = "met"; s.branches.edge0 = true; });
    expect(candidates(q, store.state).map(c => c.status)).toEqual(["ready", "unknown"]);
    store.update(s => { s.branches.edge1 = true; });
    expect(conflicts(q, store.state)).toHaveLength(1); expect(candidates(q, store.state)).toEqual([]);
    store.undo(); expect(candidates(q, store.state)[0]?.status).toBe("ready");
  });
  it.each(["optional", "failure", "terminal"] as const)("%s requires explicit knowledge and never infers a neighbor", type => {
    const q = quest(); q.stages[0]!.transitions = [{ transition_id: "e", from_stage_id: "s1", to_stage_id: type === "terminal" ? null : "s3", transition_type: type, condition_ids: [], field_evidence: [] }];
    const state = emptyProgress(); state.current = "s1"; state.stages.s1 = "completed";
    expect(candidates(q, state)).toHaveLength(1);
    expect(candidates(q, state)[0]?.status).toBe(type === "terminal" ? "ready" : "unknown");
    state.branches.e = true; expect(candidates(q, state)[0]?.status).toBe("ready");
    state.current = "s3"; expect(candidates(q, state)).toEqual([]);
  });
  it("missing conditions/targets stay unknown and completed alternative targets conflict", () => {
    const q = quest(), state = emptyProgress(); state.current = "s1"; state.stages.s1 = "completed"; state.branches.edge0 = true;
    q.stages[0]!.transitions[0]!.condition_ids = ["missing"];
    expect(candidates(q, state)[0]?.status).toBe("unknown");
    state.stages.s2 = "completed"; state.stages.s3 = "completed";
    expect(conflicts(q, state)).toHaveLength(1);
  });
  it("roundtrips only IDs and choices, isolates profile/version/slot, resets only current key", () => {
    const q = quest(), store = new ProgressStore(context, q);
    store.update(s => { s.current = "s1"; s.stages.s1 = "completed"; });
    const original = localStorage.getItem(store.key)!;
    expect(original).not.toMatch(/秘密|未分级|真实结构/);
    expect(new ProgressStore(context, q).state.stages.s1).toBe("completed");
    for (const changed of [{ ...context, profile: "another-source" }, { ...context, version: "v2" }, { ...context, slot: "2" }]) {
      const other = new ProgressStore(changed, q); expect(other.state.current).toBeNull();
      other.update(s => { s.current = "s2"; }); other.reset();
      expect(localStorage.getItem(store.key)).toBe(original);
    }
  });
  it("corrupt and semantic conflicts freeze writes until explicit scoped reset", () => {
    const q = quest(), first = new ProgressStore(context, q); first.update(s => { s.current = "s1"; });
    const raw = localStorage.getItem(first.key)!;
    const changed = new ProgressStore({ ...context, fingerprint: "changed" }, q);
    expect(changed.blocked).toBe(true); changed.update(s => { s.current = "s3"; });
    expect(localStorage.getItem(first.key)).toBe(raw);
    for (const corrupt of ["{", JSON.stringify({ schema_version: 1, context, progress: { ...emptyProgress(), current: "fake" } })]) {
      localStorage.setItem(first.key, corrupt); const bad = new ProgressStore(context, q);
      bad.update(s => { s.current = "s1"; }); expect(localStorage.getItem(first.key)).toBe(corrupt);
      bad.reset(); expect(localStorage.getItem(first.key)).toBeNull();
    }
  });
  it("unavailable storage/version uses explicit temporary mode; quota failure preserves prior record", () => {
    const q = quest();
    for (const store of [new ProgressStore(context, q, () => { throw new Error("denied"); }), new ProgressStore({ ...context, version: null }, q)]) {
      expect(store.temporary).toBe(true); store.update(s => { s.current = "s1"; }); expect(store.state.current).toBe("s1");
    }
    const store = new ProgressStore(context, q); store.update(s => { s.current = "s1"; });
    const raw = localStorage.getItem(store.key); const write = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    store.update(s => { s.current = "s2"; }); expect(store.temporary).toBe(true); expect(store.state.current).toBe("s2");
    expect(localStorage.getItem(store.key)).toBe(raw); write.mockRestore();
  });
  it("stale tab writes do not overwrite newer records", () => {
    const q = quest(), a = new ProgressStore(context, q), b = new ProgressStore(context, q);
    a.update(s => { s.current = "s1"; }); const raw = localStorage.getItem(a.key);
    b.update(s => { s.current = "s2"; }); expect(b.blocked).toBe(true); expect(localStorage.getItem(a.key)).toBe(raw);
  });
  it("SHA256 semantic fingerprint catches unchanged-ID wording and edge changes", async () => {
    vi.stubGlobal("crypto", webcrypto);
    const q = quest(), hash = await semanticFingerprint(q);
    expect(hash).toMatch(/^[a-f0-9]{64}$/);
    expect(await semanticFingerprint(Object.fromEntries(Object.entries(q).reverse()) as unknown as QuestlineData)).toBe(hash);
    q.stages[0]!.next_zh = "changed"; expect(await semanticFingerprint(q)).not.toBe(hash);
    vi.unstubAllGlobals();
  });
});

describe("spoiler DOM and actual page boundary", () => {
  it("low hides original text; stage requires explicit reveal; future names/links/branch labels never mount", () => {
    const r = response(), root = document.createElement("div"); document.body.append(root);
    const dispose = mountQuestPlayer(root, r.sections[0]!, r, "hash");
    change(root, "current", "s1");
    expect(root.textContent).not.toMatch(/秘密|未分级|未来分支/); expect(root.querySelector("a")).toBeNull();
    change(root, "spoiler", "stage"); expect(root.textContent).not.toContain("秘密标题s1");
    clickText(root, "主动揭示阶段 1 原文"); expect(root.textContent).toContain("秘密标题s1");
    expect(root.outerHTML).not.toMatch(/秘密标题s[23]|秘密奖励s[23]|未来分支/);
    expect(root.querySelector("a")?.textContent).toBe("秘密地点s1");
    change(root, "spoiler", "full"); expect(root.textContent).toContain("秘密标题s3");
    change(root, "spoiler", "low"); expect(root.outerHTML).not.toMatch(/秘密|未分级|未来分支/);
    expect(root.querySelectorAll("[hidden]")).toHaveLength(0); dispose();
  });
  it("refresh/slots/undo/two-step reset retain scope and keyboard focus", () => {
    const r = response(), root = document.createElement("div"); document.body.append(root);
    let dispose = mountQuestPlayer(root, r.sections[0]!, r, "hash");
    change(root, "current", "s1"); change(root, "stage-status", "completed");
    expect(document.activeElement?.getAttribute("name")).toBe("stage-status");
    dispose(); dispose = mountQuestPlayer(root, r.sections[0]!, r, "hash");
    expect(root.querySelector<HTMLSelectElement>("[name=stage-status]")?.value).toBe("completed");
    change(root, "slot", "2"); expect(root.querySelector<HTMLSelectElement>("[name=current]")?.value).toBe("");
    change(root, "current", "s2"); clickText(root, "撤销"); expect(root.querySelector<HTMLSelectElement>("[name=current]")?.value).toBe("");
    change(root, "slot", "1"); const before = localStorage.length;
    clickText(root, "重置当前记录"); expect(localStorage.length).toBe(before);
    clickText(root, "确认重置"); expect(root.querySelector<HTMLSelectElement>("[name=current]")?.value).toBe("");
    expect(localStorage.length).toBe(before - 1); dispose();
  });
  it.each([false, true])("page capability %s obeys toggle and never reads player storage while off", async enabled => {
    vi.stubGlobal("crypto", webcrypto);
    const r = response(); r.sections.push({ kind: "evidence", availability: "available", context: {}, source_refs: [], data: { items: [{ evidence_id: "future", text: "未来剧情依据", evidence_kind: "对话片段", source_refs: [] }] } } as DetailSection);
    const api = { entryDetail: vi.fn().mockResolvedValue(r), diagnostics: vi.fn().mockResolvedValue({ capabilities: { quest_player_enabled: enabled } }) } as unknown as ApiClient;
    const reads = vi.spyOn(Storage.prototype, "getItem"), writes = vi.spyOn(Storage.prototype, "setItem");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = mountEntryDetailPage(root, { api, entityId: r.entry.entity_id, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "http://localhost" });
    await vi.waitFor(() => expect(root.querySelector("[data-section-kind=questline]")).not.toBeNull());
    if (enabled) { expect(root.querySelector(".quest-player")).not.toBeNull(); expect(root.outerHTML).not.toContain("未来剧情依据"); }
    else { expect(root.querySelector(".quest-player")).toBeNull(); expect(root.textContent).toContain("秘密标题s3");
      expect(reads.mock.calls.filter(call => String(call[0]).startsWith(PREFIX))).toHaveLength(0); expect(writes).not.toHaveBeenCalled(); }
    dispose(); vi.unstubAllGlobals();
  });
  it("configuration fetch failure hides original quest and evidence rather than leaking them", async () => {
    const r = response(), api = { entryDetail: vi.fn().mockResolvedValue(r), diagnostics: vi.fn().mockRejectedValue(new Error("offline")) } as unknown as ApiClient;
    const root = document.createElement("div"), reads = vi.spyOn(Storage.prototype, "getItem");
    const dispose = mountEntryDetailPage(root, { api, entityId: r.entry.entity_id, query: new URLSearchParams(), navigate: vi.fn(), currentUrl: () => "http://localhost" });
    await vi.waitFor(() => expect(root.textContent).toContain("支线提示保护暂不可用"));
    expect(root.outerHTML).not.toMatch(/秘密|未分级/); expect(reads).not.toHaveBeenCalled(); dispose();
  });
  it("cross-tab change freezes UI; disposal removes storage listeners", () => {
    const r = response(), root = document.createElement("div"), dispose = mountQuestPlayer(root, r.sections[0]!, r, "hash");
    window.dispatchEvent(new StorageEvent("storage", { key: null }));
    expect(root.textContent).toContain("其他页面已更改"); expect(root.querySelector<HTMLSelectElement>("[name=current]")?.disabled).toBe(true);
    const html = root.outerHTML; dispose(); window.dispatchEvent(new StorageEvent("storage", { key: null })); expect(root.outerHTML).toBe(html);
  });
});

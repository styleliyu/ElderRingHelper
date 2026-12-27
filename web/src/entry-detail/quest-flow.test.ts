import { afterEach, describe, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { QuestEvidence, QuestlineData, QuestStageData, QuestTransitionData } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountQuestFlow } from "./quest-flow";
import { activateQuestStage, restoreQuestPosition } from "./quest-navigation";
import { questStageAnchor } from "./quest-text";
import { renderDetailSection } from "./registry";

const id = (n: number) => "er:quest:test:stage:s" + n;
const anchor = (n: number) => questStageAnchor(id(n));
function basis(field_path: string, level: QuestEvidence["level"] = "reviewed_derivation"): QuestEvidence[] {
  return [{ evidence_id: "source", field_path, level, source_refs: [{ source_id: "guide", kind: "fact" }] }];
}

function edge(from: number, to: number | null, kind: QuestTransitionData["transition_type"] = "normal"): QuestTransitionData {
  return {
    transition_id: `from-${from}-${to}`, from_stage_id: id(from), to_stage_id: to === null ? null : id(to),
    transition_type: kind, condition_ids: [], branch_group: kind === "exclusive" ? "choose" : null,
    field_evidence: basis("transition_type"),
  };
}

function stage(n: number, ...transitions: QuestTransitionData[]): QuestStageData {
  return {
    stage_id: id(n), display_order: n, title_zh: `第 ${n} 段`, title_en: `Stage ${n}`,
    next_zh: "只在原步骤显示完整攻略", script_verification_status: "unverified",
    conditions: [], rewards: [], dialogue_links: [], locations: [], state_changes: [], transitions,
    field_evidence: basis("title_zh", "guide"),
  };
}

function show(stages: QuestStageData[]) {
  const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
  const data: QuestlineData = { quest_id: "er:quest:test", scope: "base_game", characters: [], stages, field_evidence: [] };
  response.sections = [{ kind: "questline", availability: "available", data: { ...data }, context: {}, source_refs: [] }];
  const shell = renderDetailSection(response.sections[0]!, response.entry) as HTMLDetailsElement;
  const root = document.createElement("div");
  root.append(shell);
  document.body.append(root);
  shell.open = true;
  const panel = shell.querySelector<HTMLElement>(".quest-flow")!;
  const inspector = () => panel.querySelector<HTMLElement>(".quest-flow__inspector")!;
  const choose = (n: number, mode = "route") =>
    panel.querySelector<HTMLButtonElement>(`.quest-flow__${mode} [data-flow-step="${anchor(n)}"]`)!;
  const step = (n: number) => shell.querySelector<HTMLElement>(`.questline-stage[id="${anchor(n)}"]`)!;
  return { root, shell, panel, data, response, inspector, choose, step };
}

afterEach(() => {
  setLocale("zh", false);
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

describe("quest flow", () => {
  it("renders each stage once, splits exclusive choices and connects both paths at a shared destination", () => {
    const first = stage(1, edge(1, 2, "exclusive"), edge(1, 3, "exclusive"));
    Object.assign(first.transitions[0]!, { label_zh: "交给她", condition_ids: ["item", "missing"] });
    first.conditions.push({ condition_id: "item", condition_type: "item", operator: "is_true",
      summary_zh: "拿到钥匙", field_evidence: basis("summary_zh", "guide") });
    const { panel, shell, inspector, choose, step, data, response } = show([
      stage(4, edge(4, null, "terminal")), stage(3, edge(3, 4)), first, stage(2, edge(2, 4)),
    ]);
    mountQuestFlow(shell, response.entry, data);
    expect(panel.querySelectorAll("[data-flow-step]")).toHaveLength(4);
    expect(panel.querySelectorAll(".quest-flow__row")).toHaveLength(3);
    expect(panel.querySelectorAll(".quest-flow__wires path")).toHaveLength(4);
    expect(choose(4).textContent).toContain("合流");
    expect(choose(4).textContent).toContain("终点");
    expect(inspector().querySelectorAll("[data-flow-kind=exclusive]")).toHaveLength(2);
    expect(inspector().querySelector(".quest-flow__condition")?.textContent).toContain("条件 · 拿到钥匙 · 攻略记录");
    for (const text of ["交给她", "拿到钥匙", "分支条件尚未核实", "审核推断", "补救办法尚未核实"]) {
      expect(inspector().textContent).toContain(text);
    }
    expect(panel.textContent).not.toContain("只在原步骤显示完整攻略");
    inspector().querySelector<HTMLButtonElement>(`[data-flow-target="${anchor(3)}"]`)!.click();
    expect(choose(3).getAttribute("aria-current")).toBe("step");
    expect(document.activeElement).toBe(choose(3));
    expect(shell.querySelectorAll(".quest-step[open]")).toHaveLength(1);
    expect(step(3).querySelector(".quest-step[open]")).not.toBeNull();
    expect(inspector().querySelector(".quest-flow__jump")?.getAttribute("href"))
      .toBe(entryHash(response.entry.entity_id) + "?anchor=" + encodeURIComponent(anchor(3)));
    choose(4).click();
    expect(inspector().querySelectorAll(".quest-flow__line button")).toHaveLength(2);
    step(2).querySelector<HTMLElement>(".quest-step > summary")!.click();
    expect(choose(2).getAttribute("aria-current")).toBe("step");
    expect(inspector().querySelector(".quest-flow__heading")?.textContent).toContain("第 2 段");
    step(2).querySelector<HTMLButtonElement>(".quest-flow__return")!.click();
    expect(document.activeElement).toBe(choose(2));
  });

  it("keeps exclusive groups distinct on both views and separates guide notes from requirements", () => {
    const split = stage(1, ...[2, 3, 4, 5].map(n => ({
      ...edge(1, n, "exclusive"), branch_group: n < 4 ? "review-group-a" : "review-group-b",
    })));
    split.locations.push({ entity_id: "er:place:1", role: "location", name_zh: "地点" });
    split.transitions[0]!.condition_ids = ["note"];
    split.conditions.push({ condition_id: "note", condition_type: "guide_instruction", operator: "is_true",
      summary_zh: "先交谈", field_evidence: basis("summary_zh", "guide") });
    const { panel, inspector, choose } = show([split, stage(2), stage(3), stage(4), stage(5)]);
    expect(panel.textContent).not.toContain("review-group");
    expect(inspector().querySelector(".quest-flow__condition")?.textContent).toContain("攻略提示 · 先交谈 · 攻略记录");
    expect([...inspector().querySelectorAll(".quest-flow__kind")].map(item => item.textContent))
      .toEqual(["互斥 · 第 1 组", "互斥 · 第 1 组", "互斥 · 第 2 组", "互斥 · 第 2 组"]);
    for (const mode of ["route", "stops"]) {
      expect(choose(1, mode).textContent).toContain("第 1 组");
      expect(choose(1, mode).textContent).toContain("第 2 组");
    }
  });

  it("separates unmatched stages without copying hidden edges or inventing endings from sort order", () => {
    const excluded = [edge(1, 2), edge(2, 3), edge(1, null), edge(1, 3, "terminal")];
    for (const record of excluded) record.label_zh = "隐去的连接";
    const first = stage(1, ...excluded);
    first.warning_zh = "仅有文字提示";
    const { panel, choose, inspector } = show([first, stage(3, edge(3, null, "terminal"))]);
    expect(panel.querySelectorAll(".quest-flow__component")).toHaveLength(2);
    expect(panel.querySelector(".quest-flow__wires")).toBeNull();
    expect(panel.textContent).not.toContain("隐去的连接");
    expect(panel.textContent).not.toContain("互斥");
    expect(choose(1).textContent).toContain("后续未知");
    expect(inspector().textContent).toContain("仅有文字提示");
    expect(choose(3).textContent).toContain("终点");
    expect(panel.querySelector("[data-flow-view=decisions]")).toBeNull();
  });

  it("keeps optional loops, backward paths and failure outcomes in a finite graph", () => {
    const { panel, choose, inspector } = show([stage(1, edge(1, 2)), stage(2, edge(2, 2, "optional"),
      edge(2, 1), edge(2, 3, "failure")), stage(3)]);
    panel.querySelector<HTMLButtonElement>("[data-flow-view=decisions]")!.click();
    expect(choose(2).getAttribute("aria-current")).toBe("step");
    expect(choose(2).textContent).toContain("↩ 1");
    expect(inspector().textContent).toContain("仍在本步");
    expect(inspector().querySelector("[data-flow-kind=optional] button")).toBeNull();
    expect(inspector().querySelector("[data-flow-kind=failure]")?.textContent).toContain("触发动作未记录");
    expect(choose(3).textContent).not.toContain("终点");
    expect(panel.querySelectorAll(".quest-flow__row")).toHaveLength(3);
  });

  it("uses structured step locations and mapped rewards only, with adjacent stops and original links", () => {
    const a = stage(1, edge(1, 2));
    const b = stage(2, edge(2, 3));
    const c = stage(3);
    for (const [index, step] of [a, b, c].entries()) {
      step.locations.push({ entity_id: "er:place:" + index, role: "location", name_zh: "路线地点" + index });
      step.field_evidence.push(...basis("location_entity_ids"));
    }
    b.locations.push({ entity_id: "er:weapon:1", role: "location", name_zh: "错误类别" });
    const entity = { entity_id: "er:goods:87", name_zh: "可核对奖励", role: "reward" as const };
    b.rewards.push(
      { reward_ref_id: "mapped", mapping_status: "mapped", entity, amount: 2, field_evidence: basis("entity_id") },
      { reward_ref_id: "ambiguous", mapping_status: "ambiguous", name_zh: "未确认物品", entity, field_evidence: [] },
      { reward_ref_id: "wrong", mapping_status: "mapped", entity: a.locations[0], field_evidence: [] },
    );
    const { panel, step, inspector, choose } = show([a, b, c]);
    expect(inspector().querySelector(".quest-flow__preview")?.textContent).toBe("下一步记录的奖励 · 可核对奖励");
    panel.querySelector<HTMLButtonElement>("[data-flow-view=stops]")!.click();
    expect(panel.querySelector<HTMLElement>(".quest-flow__route")?.hidden).toBe(true);
    choose(2, "stops").click();
    expect(choose(2).getAttribute("aria-current")).toBe("step");
    expect(choose(2, "stops").textContent).toContain("路线地点1");
    expect(panel.textContent).not.toContain("错误类别");
    expect(inspector().textContent).toContain("路线地点0");
    expect(inspector().textContent).toContain("路线地点2");
    expect(inspector().textContent).toContain("可核对奖励 × 2");
    expect(inspector().textContent).toContain("未确认物品");
    expect(inspector().querySelectorAll(".questline-link")).toHaveLength(2);
    expect(inspector().querySelector("a[href*=goods]")?.getAttribute("href")).toBe(entryHash(entity.entity_id));
    activateQuestStage(step(3));
    expect(choose(3, "stops").getAttribute("aria-current")).toBe("step");
    expect(inspector().querySelector("a[href*=goods]")).toBeNull();
  });

  it("restores a dynamically mounted reward link and switches to the saved stop list on return", () => {
    vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
    const b = stage(2);
    b.rewards.push({ reward_ref_id: "mapped", mapping_status: "mapped",
      entity: { entity_id: "er:goods:2", role: "reward", name_zh: "奖励" }, field_evidence: basis("entity_id") });
    const { root, response, choose, inspector, panel } = show([stage(1, edge(1, 2)), b]);
    choose(2).click();
    const focusId = inspector().querySelector("a.questline-link")!.id;
    choose(1).click();
    expect(inspector().querySelector("a.questline-link")).toBeNull();
    const saved = { entityId: response.entry.entity_id, buildId: response.build_id, profile: response.profile,
      dataVersion: response.data_version ?? null, open: true, stage: anchor(1), scrollY: 100, focusId };
    expect(restoreQuestPosition(root, response, saved)).toBe(true);
    expect(document.activeElement?.id).toBe(focusId);
    expect(choose(2).getAttribute("aria-current")).toBe("step");
    expect(restoreQuestPosition(root, response, { ...saved, focusId: choose(2, "stops").id })).toBe(true);
    expect(panel.querySelector<HTMLElement>(".quest-flow__stops")?.hidden).toBe(false);
    expect(document.activeElement).toBe(choose(2, "stops"));
    const stopReward = inspector().querySelector("a.questline-link")!.id;
    panel.querySelector<HTMLButtonElement>("[data-flow-view=route]")!.click();
    choose(1).click();
    expect(restoreQuestPosition(root, response, { ...saved, focusId: stopReward })).toBe(true);
    expect(document.activeElement).toBe(inspector().querySelector("a.questline-link"));
    expect(panel.querySelector<HTMLElement>(".quest-flow__stops")?.hidden).toBe(false);
  });

  it("keeps guide, script, reviewed and conflicting evidence separate from free-form mentions", () => {
    setLocale("en", false);
    const next = edge(1, 2);
    next.field_evidence = basis("transition_type", "guide");
    const a = stage(1, next);
    a.mentions = [{ field_path: "next_zh", start: 0, end: 2, label: "只在", entity_id: "er:place:1",
      mapping_status: "mapped", evidence_ids: ["text"] }];
    const b = stage(2, { ...edge(2, 3), label_en: "<script>go</script>", field_evidence: basis("transition_type", "game_script") });
    b.script_verification_status = "verified";
    const c = stage(3, edge(3, 4));
    const d = stage(4, edge(4, null, "terminal"));
    d.script_verification_status = "conflicted";
    const { panel, inspector, choose } = show([a, b, c, d]);
    expect(panel.querySelector("[data-flow-view=stops]")).toBeNull();
    expect(inspector().textContent).toContain("Guide");
    choose(2).click();
    expect(inspector().textContent).toContain("Script evidence");
    expect(inspector().querySelector("script")).toBeNull();
    choose(3).click();
    expect(inspector().textContent).toContain("Reviewed inference");
    choose(4).click();
    expect(inspector().textContent).toContain("Sources disagree");
    expect(inspector().textContent).not.toContain("Script evidence");
  });
});

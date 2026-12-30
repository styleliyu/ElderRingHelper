import { afterEach, describe, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { QuestEvidence, QuestlineData, QuestStageData, QuestTransitionData } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountQuestFlow, questLocationHeading, questRewardHeading } from "./quest-flow";
import { observeQuestLines } from "./quest-lines";
import { activateQuestStage, restoreQuestPosition, revealQuestStage } from "./quest-navigation";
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
  const step = (n: number) => shell.querySelector<HTMLElement>(`.questline-stage[id="${anchor(n)}"]`)!;
  return { root, shell, data, response, step };
}

afterEach(() => {
  setLocale("zh", false);
  document.body.replaceChildren();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("quest flow", () => {
  it("keeps the current character's own mentions in the prose without linking the reader back to the same article", () => {
    const self = fixtureEntryDetail("er:character:ranni")!.entry.entity_id;
    const first = stage(1, edge(1, 2, "exclusive"));
    first.next_zh = "菈妮让你找菈妮，并问布莱泽。布莱泽会提到城门。";
    first.mentions = [
      { start: 0, end: 2, label: "菈妮", entity_id: self },
      { start: 5, end: 7, label: "菈妮", entity_id: self },
      { start: 10, end: 13, label: "布莱泽", entity_id: "er:npc:2" },
      { start: 14, end: 17, label: "布莱泽", entity_id: "er:npc:2" },
      { start: 20, end: 22, label: "城门", entity_id: "er:place:8" },
    ].map(item => ({ ...item, field_path: "next_zh", mapping_status: "mapped" as const, evidence_ids: ["text"] }));
    const { step } = show([first, stage(2)]);
    const action = step(1).querySelector(".quest-step__next")!;
    expect(action.textContent).toBe(first.next_zh);
    expect([...action.querySelectorAll("a")].map(link => link.hash)).toEqual([entryHash("er:npc:2"), entryHash("er:place:8")]);
    expect(action.querySelector("a")?.id).toBe(anchor(1) + "-link-2");
    expect(step(1).querySelector<HTMLAnchorElement>(".quest-branch a")?.hash)
      .toBe(entryHash(self) + "?anchor=" + encodeURIComponent(anchor(2)));
  });

  it("keeps the main action outside the fold and opens reminders before a decision", () => {
    const first = stage(1, edge(1, 2, "exclusive"), edge(1, 3, "exclusive"));
    first.warning_zh = "交出后无法取回。";
    first.conditions.push({ condition_id: "ring", condition_type: "item", operator: "is_true",
      summary_zh: "带着戒指", field_evidence: basis("summary_zh") });
    const { shell, step } = show([first, stage(2, edge(2, 4)), stage(3, edge(3, 4)),
      stage(4, edge(4, 5)), stage(5, edge(5, null, "terminal"))]);
    const jump = shell.querySelector<HTMLAnchorElement>(".quest-decisions-nav a")!;
    expect(jump.dataset.questAnchor).toBe(anchor(1));
    expect(jump.getAttribute("aria-label")).toContain(first.title_zh);
    expect(shell.querySelectorAll(".quest-decisions-nav a")).toHaveLength(1);
    expect(step(1).querySelector<HTMLDetailsElement>(".quest-conditions")?.open).toBe(false);
    expect(step(1).querySelector(".quest-conditions .questline-list")?.textContent).toBe("带着戒指");
    const note = step(1).querySelector<HTMLDetailsElement>(".quest-step__next + .quest-caution")!;
    expect(note.open).toBe(true);
    expect(note.querySelector(".quest-step__warning")?.textContent).toBe(first.warning_zh);
    note.querySelector("summary")!.click();
    expect(note.open).toBe(false);
    expect(step(1).querySelector(".quest-step__content > .quest-step__next")?.textContent).toBe(first.next_zh);
    expect(step(4).querySelector(".quest-step__landmark")?.textContent).toBe("汇合");
    expect(step(5).querySelector(".quest-step__landmark")?.textContent).toBe("结束");
  });

  it.each(["zh", "en"] as const)("shows the localized instructions and choices beside their own steps (%s)", locale => {
    setLocale(locale, false);
    const zh = locale === "zh";
    const choice = stage(3, edge(3, 8, "exclusive"));
    choice.next_zh = "到山顶找商人";
    choice.next_en = "Meet the merchant at the summit";
    choice.conditions.push({ condition_id: "gate", condition_type: "item", operator: "is_true",
      summary_zh: "持有银钥匙", summary_en: "Carry the silver key", field_evidence: basis("summary_en") });
    choice.locations.push({ entity_id: "er:place:1", role: "location", name_zh: "月湖", name_en: "Moon Lake" });
    choice.rewards.push({ reward_ref_id: "reward", mapping_status: "mapped", field_evidence: basis("entity_id"),
      entity: { entity_id: "er:goods:1", role: "reward", name_zh: "青色石", name_en: "Blue stone" } });
    choice.dialogue_links.push({ dialogue_link_id: "scene", document_id: "hidden-doc", speaker_attribution: "manual_review",
      speaker: { entity_id: "er:npc:41", role: "character", name_zh: "女巫", name_en: "Sorceress" },
      field_evidence: [] });
    choice.transitions[0]!.label_zh = "交给骑士";
    choice.transitions[0]!.label_en = "Give it to the knight";
    const last = stage(8);
    last.title_zh = "交还戒指";
    last.title_en = "Return the ring";
    last.warning_zh = "此后会错过商人";
    last.warning_en = "You may miss the merchant";
    const { shell, step } = show([last, choice, stage(1)]);
    expect(shell.querySelector(".questline-directory, .quest-flow, .quest-find")).toBeNull();
    expect([...shell.querySelectorAll(".questline-stage")].map(item => item.id)).toEqual([1, 3, 8].map(anchor));
    const middle = step(3);
    expect(middle.querySelector(".quest-step__next")?.textContent).toBe(zh ? choice.next_zh : choice.next_en);
    expect(middle.querySelector(".quest-step__risk")?.textContent).toBe(zh ? "分歧" : "Decision");
    expect(middle.querySelector(".questline-list__text")?.textContent).toBe(zh ? "持有银钥匙" : "Carry the silver key");
    expect([...middle.querySelectorAll("a.questline-link")].map(link => link.textContent))
      .toEqual(zh ? ["月湖", "青色石", "女巫"] : ["Moon Lake", "Blue stone", "Sorceress"]);
    expect(middle.querySelector(".quest-branch a")?.textContent)
      .toBe(zh ? "交给骑士 → 第 8 步" : "Give it to the knight → Step 8");
    expect(step(8).querySelector(".quest-step__title")?.textContent).toBe(zh ? last.title_zh : last.title_en);
    expect(step(8).querySelector(".quest-step__warning")?.textContent).toBe(zh ? last.warning_zh : last.warning_en);
    expect(middle.querySelector(".quest-step__warning")).toBeNull();
    expect(step(8).querySelector(".quest-step__risk")).toBeNull();
    expect(middle.textContent).not.toMatch(zh ? /silver key|hidden-doc/ : /银钥匙|hidden-doc/);
  });

  it("keeps visible copy local to each timeline and out of inaccessible versions", () => {
    const local = show([stage(1), { ...stage(2), next_zh: "私人线索" }]);
    const other = show([stage(1), stage(2)]);
    activateQuestStage(local.step(2));
    expect(local.shell.querySelector("[aria-current=step] .quest-step__next")?.textContent).toBe("私人线索");
    expect(other.shell.querySelector("[aria-current=step]")).toBeNull();
    expect(other.shell.textContent).not.toContain("私人线索");
    for (const availability of ["restricted", "restricted_by_profile", "unsupported_version"] as const) {
      const hidden = renderDetailSection({ ...local.response.sections[0]!, availability }, local.response.entry);
      expect(hidden.querySelector(".questline-stage, .quest-notes, [data-quest-id]")).toBeNull();
      expect(hidden.outerHTML).not.toContain("私人线索");
    }
  });

  it("shows and hides optional story notes independently on two copies of the same timeline", () => {
    const data = [stage(1), { ...stage(6), hint_zh: "可选线索", recap_zh: "上次在湖边见过" }];
    const a = show(data), b = show(data);
    const toggle = a.shell.querySelector<HTMLInputElement>(".quest-notes-toggle")!;
    expect(toggle.checked).toBe(false);
    expect(toggle.parentElement?.textContent).toBe("显示剧情补充");
    toggle.click();
    expect(toggle.checked).toBe(true);
    expect(b.shell.querySelector<HTMLInputElement>(".quest-notes-toggle")?.checked).toBe(false);
    expect(a.step(6).querySelector(".quest-step__notes")?.textContent).toBe("可选线索上次在湖边见过");
    expect(a.step(1).querySelector(".quest-step__notes")).toBeNull();
    toggle.click();
    expect(toggle.checked).toBe(false);
    expect(a.step(6).querySelector(".quest-step__next")?.textContent).toBe(data[1]!.next_zh);
    expect(show([stage(1)]).shell.querySelector(".quest-notes-toggle")).toBeNull();
  });

  it("omits hidden destinations, stale mentions and raw metadata from the instructions", () => {
    const first = stage(1, { ...edge(1, 2, "failure"), label_zh: "隐去的选择" });
    first.mentions = [{ field_path: "next_zh", label: "私有别名", mapping_status: "mapped", start: 0, end: 2,
      evidence_ids: ["internal"], entity_id: "er:place:1" }];
    first.field_evidence[0]!.source_refs![0]!.url = "https://metadata.example/ref";
    first.hint_zh = "请核对 <img src=x> 提示";
    const { shell } = show([first, stage(3)]);
    const content = shell.querySelector(".quest-step__content")!;
    expect(content.textContent).not.toMatch(/隐去的选择|私有别名|metadata.example|er:quest|错过|分歧/);
    expect(shell.querySelector(".quest-step__risk, .quest-branch, .questline-link, img")).toBeNull();
    expect(content.querySelector(".quest-step__hint")?.textContent).toBe(first.hint_zh);
    const reference = shell.querySelector<HTMLDetailsElement>("details.questline-evidence")!;
    expect(reference.open).toBe(false);
    expect(reference.querySelector("a")?.href).toBe("https://metadata.example/ref");
    expect(reference.querySelector("a")?.rel).toBe("noopener noreferrer");
  });

  it.each(["zh", "en"] as const)("keeps tracker regions distinct from where a guide says to buy an item (%s)", locale => {
    setLocale(locale, false);
    const visit = stage(2, edge(2, 3));
    const mapped = (field_path: string): QuestEvidence => ({
      field_path, evidence_id: "mapping", level: "reviewed_derivation",
      source_refs: [{ source_id: "er_quest_tracker", kind: "fact" }, { source_id: "p9_full_mapping", kind: "fact" }],
    });
    visit.locations.push({ entity_id: "er:place:1", role: "location", name_zh: "湖畔", name_en: "Lake" });
    visit.rewards.push({
      reward_ref_id: "linked", mapping_status: "mapped", amount: 2, field_evidence: [mapped("entity_id")],
      entity: { entity_id: "er:goods:18", role: "reward", name_zh: "果实", name_en: "Fruit" },
    });
    visit.next_zh = "到北门找商人购买果实。";
    visit.next_en = "Travel west and speak to the merchant at the north gate after crossing the river. Once the shop opens, buy fruit.";
    visit.field_evidence.push(mapped("location_entity_ids"), {
      field_path: "next_zh", level: "guide", evidence_id: "zh", source_refs: [{ source_id: "questpath_lang_zh_cn", kind: "fact" }],
    }, {
      field_path: "next_en", level: "guide", evidence_id: "en", source_refs: [{ source_id: "questpath_lang_en", kind: "fact" }],
    });
    const { step } = show([stage(1, edge(1, 2)), visit, stage(3)]);
    const zh = locale === "zh";
    const area = zh ? "攻略关联地区" : "Guide region";
    const item = zh ? "关联物品" : "Related items";
    expect(questLocationHeading(visit)).toBe(area);
    expect(questRewardHeading(visit)).toBe(item);
    expect([...step(2).querySelectorAll("h4")].map(el => el.textContent)).toEqual([area, item]);
    expect(step(2).querySelector(".quest-step__next")?.textContent).toBe(zh ? visit.next_zh : visit.next_en);
    expect(step(2).textContent).not.toMatch(/奖励|reward|×/i);
    expect([...step(2).querySelectorAll<HTMLAnchorElement>("a.questline-link")].map(el => [el.textContent, el.hash]))
      .toEqual([[zh ? "湖畔" : "Lake", entryHash("er:place:1")], [zh ? "果实" : "Fruit", entryHash("er:goods:18")]]);
    expect(step(1).querySelector(".questline-link")).toBeNull();
    expect(step(3).querySelector(".questline-link")).toBeNull();
  });

  it("only attributes the matching guide field and keeps unrelated reviewed places and awards intact", () => {
    const visit = stage(1);
    visit.locations.push({ entity_id: "er:place:1", role: "location", name_zh: "湖畔" });
    visit.rewards.push({ reward_ref_id: "award", mapping_status: "mapped", field_evidence: basis("entity_id"),
      entity: { entity_id: "er:goods:18", role: "reward", name_zh: "果实" } });
    const location: QuestEvidence = {
      field_path: "location_entity_ids", evidence_id: "review", level: "reviewed_derivation",
      source_refs: [{ source_id: "er_quest_tracker", kind: "fact" }, { source_id: "p9_full_mapping", kind: "opinion" }],
    };
    visit.field_evidence.push(location);
    expect(questLocationHeading(visit)).toBe("本步地点");
    expect(questRewardHeading(visit)).toBe("奖励");
    location.source_refs![1]!.kind = "fact";
    const { step } = show([visit]);
    expect([...step(1).querySelectorAll("h4")].map(h => h.textContent)).toEqual(["攻略关联地区", "奖励"]);
    expect(step(1).querySelector(".quest-step__next")?.textContent).toBe(visit.next_zh);
    expect(step(1).querySelector("a[href*=goods]")?.textContent).toBe("果实");
  });

  it("renders each stage once, splits exclusive choices and connects both paths at a shared destination", () => {
    const first = stage(1, edge(1, 2, "exclusive"), edge(1, 3, "exclusive"));
    Object.assign(first.transitions[0]!, { label_zh: "交给她", condition_ids: ["item", "missing"] });
    first.conditions.push({ condition_id: "item", condition_type: "item", operator: "is_true",
      summary_zh: "拿到钥匙", field_evidence: basis("summary_zh", "guide") });
    const { shell, step, data, response } = show([
      stage(4, edge(4, null, "terminal")), stage(3, edge(3, 4)), first, stage(2, edge(2, 4)),
    ]);
    const reading = shell.querySelector<HTMLElement>(".quest-reading")!;
    mountQuestFlow(reading, response.entry, data);
    expect([...shell.querySelectorAll(".questline-stage")].map(row => row.id)).toEqual([1, 2, 3, 4].map(anchor));
    expect(shell.querySelectorAll(".quest-step__next")).toHaveLength(4);
    expect(shell.querySelector(".questline-heading > span")?.textContent).toBe("本篇");
    expect([1, 2, 3, 4].map(n => step(n).style.getPropertyValue("--quest-depth"))).toEqual(["", "1", "1", ""]);
    expect(step(1).querySelector(".questline-list--exclusive")?.getAttribute("aria-label")).toBe("互斥分支");
    const choices = [...step(1).querySelectorAll(".quest-branch[data-kind=exclusive]")];
    expect(choices).toHaveLength(2);
    expect(choices[0]!.querySelector("a")?.textContent).toBe("交给她 → 第 2 步");
    expect([...choices[0]!.querySelectorAll("small.muted")].map(el => el.textContent))
      .toEqual(["拿到钥匙", "暂无分支条件说明"]);
    expect(choices[1]!.querySelector("a")?.getAttribute("href"))
      .toBe(entryHash(response.entry.entity_id) + "?anchor=" + encodeURIComponent(anchor(3)));
    expect(step(2).querySelector<HTMLAnchorElement>(".quest-branch a")?.dataset.questAnchor).toBe(anchor(4));
    expect(step(4).querySelector(".quest-branches, .quest-step__separate")).toBeNull();
    expect(step(4).textContent).not.toContain("后续走向尚无记录");
  });

  it("redraws two exclusive paths and their join without crossing a sibling on resize", () => {
    const { root, shell } = show([stage(1, edge(1, 2, "exclusive"), edge(1, 3, "exclusive")),
      stage(2, edge(2, 4)), stage(3, edge(3, 4)), stage(4, edge(4, 5)), stage(5)]);
    let redraw!: () => void;
    const observe = vi.fn(), disconnect = vi.fn();
    vi.stubGlobal("ResizeObserver", class {
      constructor(callback: () => void) { redraw = callback; }
      observe = observe;
      disconnect = disconnect;
    });
    const abort = new AbortController();
    observeQuestLines(root, abort.signal);
    expect(observe).toHaveBeenCalledTimes(10);
    const svg = shell.querySelector<SVGElement>(".quest-track > svg.quest-lines")!;
    expect(svg.getAttribute("aria-hidden")).toBe("true");
    vi.spyOn(svg, "getBoundingClientRect").mockReturnValue(new DOMRect(30, 100, 350, 800));
    let spacing = 100;
    for (const [i, dot] of [...shell.querySelectorAll(".quest-step__index")].entries()) {
      vi.spyOn(dot, "getBoundingClientRect").mockImplementation(() =>
        new DOMRect(i === 1 || i === 2 ? 60 : 30, 100 + i * spacing, 20, 20));
    }
    redraw();
    const [main, side] = svg.querySelectorAll("path");
    expect(main!.getAttribute("d")).toBe("M10 310V410");
    expect(side!.getAttribute("d")).toBe("M10 10V110 H40 M10 10V210 H40 M10 210 V310");
    spacing = 150;
    redraw();
    expect(main!.getAttribute("d")).toBe("M10 460V610");
    expect(side!.getAttribute("d")).toBe("M10 10V160 H40 M10 10V310 H40 M10 310 V460");
    abort.abort();
    expect(disconnect).toHaveBeenCalledOnce();
  });

  it("keeps separate exclusive groups legible even when the choices have labels", () => {
    const split = stage(1, ...[2, 3, 4, 5].map(n => ({
      ...edge(1, n, "exclusive"), branch_group: n < 4 ? "review-group-a" : "review-group-b",
    })));
    split.locations.push({ entity_id: "er:place:1", role: "location", name_zh: "地点" });
    split.transitions[0]!.condition_ids = ["note"];
    split.conditions.push({ condition_id: "note", condition_type: "guide_instruction", operator: "is_true",
      summary_zh: "先交谈", field_evidence: basis("summary_zh", "guide") });
    split.transitions[0]!.label_zh = "左侧";
    split.transitions[3]!.label_zh = "右侧";
    const { shell, step } = show([split, stage(2), stage(3), stage(4), stage(5)]);
    expect(shell.textContent).not.toContain("review-group");
    expect(step(1).querySelector(".quest-branch small.muted")?.textContent).toBe("先交谈");
    expect(step(1).querySelector(".questline-list--exclusive")).toBeNull();
    expect([...step(1).querySelectorAll(".quest-branch__kind")].map(item => item.textContent))
      .toEqual(["互斥分支 1", "互斥分支 1", "互斥分支 2", "互斥分支 2"]);
    expect(step(1).querySelector(".quest-branch:first-child a")?.textContent).toBe("左侧 → 第 2 步");
    expect(step(1).querySelector(".quest-branch:last-child a")?.textContent).toBe("右侧 → 第 5 步");
  });

  it("separates unmatched stages without copying hidden edges or inventing endings from sort order", () => {
    const excluded = [edge(1, 2), edge(2, 3), edge(1, null), edge(1, 3, "terminal")];
    for (const record of excluded) record.label_zh = "隐去的连接";
    const first = stage(1, ...excluded);
    first.warning_zh = "仅有文字提示";
    for (const record of excluded) record.field_evidence[0]!.source_refs![0]!.url = "https://hidden.example/edge";
    const { shell, step } = show([first, stage(3, edge(3, null, "terminal"))]);
    expect(shell.querySelector(".quest-branch, .questline-stage-link, .quest-step__risk, .questline-stage--continues")).toBeNull();
    expect(shell.outerHTML).not.toMatch(/隐去的连接|互斥|hidden\.example/);
    expect(step(1).textContent).toContain("后续走向尚无记录");
    expect(step(1).querySelector(".quest-step__warning")?.textContent).toBe("仅有文字提示");
    expect(step(3).querySelector(".quest-step__separate")?.textContent).toBe("补充");
    expect(step(3).textContent).not.toContain("后续走向尚无记录");
    expect(shell.querySelector(".questline-heading > span")?.textContent).toBe("本篇");
    expect([...shell.querySelectorAll(".questline-stage")].map(row => row.id)).toEqual([1, 3].map(anchor));
  });

  it("keeps optional loops, backward paths and failure outcomes in a finite graph", () => {
    const { shell, step } = show([stage(1, edge(1, 2)), stage(2, edge(2, 2, "optional"),
      edge(2, 1), edge(2, 3, "failure")), stage(3)]);
    expect(step(2).querySelector(".quest-step__risk")?.textContent).toBe("可能错过");
    expect(step(2).querySelector("[data-kind=optional]")?.textContent).toContain("仍在当前步骤");
    expect(step(2).querySelector("[data-kind=optional] a")).toBeNull();
    expect(step(2).querySelector("[data-kind=failure]")?.textContent).toContain("具体选择尚无记录");
    expect(step(2).querySelector<HTMLAnchorElement>("[data-kind=normal] a")?.dataset.questAnchor).toBe(anchor(1));
    expect(step(1).querySelector<HTMLAnchorElement>(".questline-stage__heading a")?.dataset.questAnchor).toBe(anchor(2));
    expect(step(3).textContent).toContain("后续走向尚无记录");
    expect(shell.querySelectorAll(".questline-stage")).toHaveLength(3);
  });

  it.each(["normal", "optional"] as const)("focuses both ends of a %s route and avoids duplicate return links", kind => {
    const { root, shell, response, step } = show([stage(1, edge(1, 2, kind)), stage(2, edge(2, 1))]);
    shell.open = false;
    const reveal = vi.fn();
    for (const n of [2, 1]) {
      step(n).scrollIntoView = reveal;
      const source = step(n === 2 ? 1 : 2);
      expect(revealQuestStage(root, anchor(n), { source, entry: response.entry })).toBe(true);
      expect(shell.open).toBe(true);
      expect(document.activeElement).toBe(step(n));
      expect([...shell.querySelectorAll("[aria-current=step]")]).toEqual([step(n)]);
      expect(reveal).toHaveBeenCalledExactlyOnceWith({ block: "start", behavior: "instant" });
      expect(shell.querySelector(".quest-origin")).toBeNull();
      reveal.mockClear();
    }
    expect(revealQuestStage(root, anchor(5))).toBe(false);
    expect(document.activeElement).toBe(step(1));
    expect(reveal).not.toHaveBeenCalled();
  });

  it.each(["location", "notes", "dialogue"])("restores the saved %s link after scrolling the page", mode => {
    const last = stage(2);
    last.locations.push({ entity_id: "er:place:2", role: "location", name_zh: "湖畔" });
    last.hint_zh = "检查纸条";
    last.mentions = [{ field_path: "hint_zh", start: 2, end: 4, label: "纸条", entity_id: "er:goods:1",
      mapping_status: "mapped", evidence_ids: ["hint"] }];
    last.dialogue_links.push({ dialogue_link_id: "dialogue", document_id: "dialogue", speaker_attribution: "manual_review",
      speaker: { entity_id: "er:npc:4", role: "character", name_zh: "旅人" }, field_evidence: [] });
    const { root, shell, response, step } = show([stage(1, edge(1, 2)), last]);
    const selector = mode === "notes" ? ".quest-step__notes a" : mode === "dialogue" ? ".dialogue-text a" : "a[href*=place]";
    const link = step(2).querySelector<HTMLAnchorElement>(selector)!;
    const toggle = shell.querySelector<HTMLInputElement>(".quest-notes-toggle")!;
    const dialogue = step(2).querySelector<HTMLDetailsElement>(".dialogue-text")!;
    shell.open = false;
    shell.style.scrollMarginTop = "120px";
    const reveal = vi.fn();
    const focus = vi.spyOn(link, "focus");
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {
      const top = mode === "location" ? -390 : 450;
      vi.spyOn(link, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 45, 22));
      link.scrollIntoView = reveal;
    });
    expect(restoreQuestPosition(root, response, { entityId: response.entry.entity_id, buildId: response.build_id,
      profile: response.profile, dataVersion: response.data_version ?? null, open: true, stage: anchor(1), scrollY: 500,
      focusId: link.id })).toBe(true);
    expect(shell.open).toBe(true);
    expect(toggle.checked).toBe(mode === "notes");
    expect(dialogue.open).toBe(mode === "dialogue");
    expect(document.activeElement).toBe(link);
    expect(step(2).getAttribute("aria-current")).toBe("step");
    expect(scroll).toHaveBeenCalledWith({ top: 500, behavior: "instant" });
    expect(scroll).toHaveBeenCalledBefore(focus);
    expect(focus).toHaveBeenCalledWith({ preventScroll: true });
    expect(focus).toHaveBeenCalledBefore(reveal);
    expect(reveal).toHaveBeenCalledExactlyOnceWith({ block: mode === "location" ? "center" : "nearest", behavior: "instant" });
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
    const { shell, step } = show([a, b, c]);
    expect(shell.querySelector(".questline-heading > span")?.textContent).toBe("本篇");
    expect([...shell.querySelectorAll(".questline-stage")].map(row => row.id)).toEqual([1, 2, 3].map(anchor));
    expect([...shell.querySelectorAll(".questline-stage--continues")].map(row => row.id)).toEqual([anchor(1), anchor(2)]);
    expect(shell.querySelector(".quest-branches")).toBeNull();
    expect(shell.textContent).not.toContain("错误类别");
    expect([...shell.querySelectorAll(".questline-link[href*=place]")].map(link => link.textContent))
      .toEqual(["路线地点0", "路线地点1", "路线地点2"]);
    expect(step(2).textContent).toContain("可核对奖励 × 2");
    expect(step(2).textContent).toContain("未确认物品");
    expect(step(2).querySelectorAll(".questline-link")).toHaveLength(2);
    expect(step(2).querySelector("a[href*=goods]")?.getAttribute("href")).toBe(entryHash(entity.entity_id));
    activateQuestStage(step(3));
    expect(step(3).getAttribute("aria-current")).toBe("step");
    expect(step(3).querySelector("a[href*=goods]")).toBeNull();
    expect(step(3).querySelector("a[href*=place]")?.textContent).toBe("路线地点2");
  });

  it("restores the original reward link after remounting with a different active step", () => {
    vi.spyOn(window, "scrollTo").mockImplementation(() => undefined);
    const b = stage(2);
    b.rewards.push({ reward_ref_id: "mapped", mapping_status: "mapped",
      entity: { entity_id: "er:goods:2", role: "reward", name_zh: "奖励" }, field_evidence: basis("entity_id") });
    const stages = [stage(1, edge(1, 2)), b];
    const before = show(stages);
    const link = before.step(2).querySelector<HTMLAnchorElement>("a.questline-link")!;
    const focusId = link.id;
    expect(focusId).toBe(anchor(2) + "-link-0");
    before.root.remove();
    const { root, response, step } = show(stages);
    activateQuestStage(step(1));
    const saved = { entityId: response.entry.entity_id, buildId: response.build_id, profile: response.profile,
      dataVersion: response.data_version ?? null, open: true, stage: anchor(1), scrollY: 100, focusId };
    expect(restoreQuestPosition(root, response, saved)).toBe(true);
    expect(document.activeElement).toBe(step(2).querySelector("a.questline-link"));
    expect(document.activeElement?.id).toBe(focusId);
    expect(document.activeElement?.getAttribute("href")).toBe(entryHash("er:goods:2"));
    expect(step(2).getAttribute("aria-current")).toBe("step");
    expect(step(1).hasAttribute("aria-current")).toBe(false);
  });

  it.each([true, false])("links a confirmed reward to the earlier choice only if its conditions are known (%s)", known => {
    const gate = stage(1, { ...edge(1, 2), condition_ids: ["gate"] }, edge(1, 4, "failure"));
    if (known) gate.conditions.push({ condition_id: "gate", condition_type: "item", operator: "is_true",
      summary_zh: "持有通行证", field_evidence: basis("summary_zh") });
    const reward = stage(3);
    reward.rewards.push({ reward_ref_id: "mapped", mapping_status: "mapped",
      entity: { entity_id: "er:goods:2", role: "reward", name_zh: "徽章" }, field_evidence: basis("entity_id") });
    const { step, response } = show([gate, stage(2, edge(2, 3)), reward, stage(4)]);
    const checks = step(3).querySelector(".quest-step__checks");
    if (known) {
      expect(checks?.getAttribute("aria-label")).toBe("回看前序");
      expect(checks?.querySelector("a")?.textContent).toBe("回看第 1 步的提醒");
      expect(checks?.querySelector("a")?.getAttribute("href"))
        .toBe(entryHash(response.entry.entity_id) + "?anchor=" + encodeURIComponent(anchor(1)));
    } else {
      expect(checks).toBeNull();
      expect(step(1).textContent).toContain("暂无分支条件说明");
    }
    expect(step(2).querySelector(".quest-step__checks")).toBeNull();
  });

  it.each([true, false])("shares repeated branch warnings only for identical destinations (same=%s)", same => {
    const warning = (n: number, place: number) => ({
      ...stage(n), warning_zh: "避开湖畔",
      mentions: [{ field_path: "warning_zh", start: 2, end: 4, label: "湖畔", entity_id: "er:place:" + place,
        mapping_status: "mapped" as const, evidence_ids: ["warning"] }],
    });
    const { shell, step } = show([stage(1, edge(1, 2, "exclusive"), edge(1, 3, "exclusive")),
      warning(2, 1), warning(3, same ? 1 : 2)]);
    const urls = [...shell.querySelectorAll<HTMLAnchorElement>(".quest-step__warning a")].map(link => link.hash);
    expect(urls).toEqual((same ? [1] : [1, 2]).map(place => entryHash("er:place:" + place)));
    expect(step(1).querySelector(".quest-branches > .quest-step__warning")?.textContent)
      .toBe(same ? "避开湖畔" : undefined);
    for (const n of [2, 3]) expect(step(n).querySelectorAll(".quest-step__warning")).toHaveLength(same ? 0 : 1);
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
    for (const [step, source] of [[a, "guide"], [b, "script"], [c, "review"]] as const) {
      step.transitions[0]!.field_evidence[0]!.source_refs![0]!.url = "https://" + source + ".example/step";
    }
    b.field_evidence = [];
    c.field_evidence = [];
    const { shell, step } = show([a, b, c, d]);
    expect(shell.querySelector("h4, script")).toBeNull();
    expect(step(1).querySelector(".quest-step__next .questline-link")?.textContent).toBe("只在");
    expect(step(2).querySelector(".quest-branch a")?.textContent).toBe("<script>go</script> → Step 3");
    expect([1, 2, 3].map(n => step(n).querySelector(".questline-evidence a")?.textContent))
      .toEqual(["guide.example", "script.example", "review.example"]);
    expect(step(2).textContent).not.toContain("Other conditions may apply.");
    expect(step(3).textContent).toContain("Other conditions may apply.");
    expect(step(4).querySelector(".quest-step__conflict")?.textContent).toBe("Sources disagree about this step.");
    expect(step(4).querySelector(".questline-evidence")).toBeNull();
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { QuestRewards, RewardStep } from "../api/types";
import { setLocale } from "../i18n";
import { resolveRoute } from "../router";
import { mountEntryDetailPage } from "./page";
import { questStageAnchor } from "./quest-text";
import { mountQuestRewards } from "./quest-rewards";

const id = "er:weapon:1";
const quest = "er:quest:test";
const actor = "er:npc:2";
const award: RewardStep = {
  character_id: actor, character_name: "人物", character_name_en: "Character",
  quest_id: quest, quest_name: "支线名", quest_name_en: "Quest title",
  stage_id: quest + ":stage:s2", display_order: 2, title_zh: "收取奖励", title_en: "Collect the reward",
  script_verification_status: "conflicted", evidence_level: "reviewed_derivation",
  reward_id: id, relation: "reward", amount: 5, has_warning: true,
  branches: [{
    stage_id: quest + ":stage:s1", kind: "exclusive", label_zh: "伸出援手", label_en: "Help",
    evidence_level: "guide",
  }],
};
const response: QuestRewards = {
  mentions: [],
  dataset_id: "eldenring", build_id: "test", entity_id: id, availability: "available",
  total: 1, items: [award],
};

function start(data: QuestRewards = response) {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  detail.entry.entity_id = id;
  detail.entry.entity_type = "weapon";
  detail.build_id = response.build_id;
  const abort = new AbortController();
  const attach = vi.fn((section: HTMLElement) => document.body.append(section));
  const api = { datasetId: "eldenring", questRewards: vi.fn(async () => data) };
  const mount = () => mountQuestRewards({ api, detail, attach, attachMentions: attach, signal: abort.signal });
  return { detail, api, abort, mount, attach };
}

afterEach(() => {
  setLocale("zh", false);
  document.body.replaceChildren();
});

describe("quest rewards from an item", () => {
  it.each([true, false])("honours the reader's current position when the reward source arrives (jump=%s)", async allowed => {
    const { api, detail } = start();
    const container = document.createElement("main");
    document.body.append(container);
    const canReveal = vi.fn(() => allowed).mockReturnValueOnce(!allowed);
    const dispose = mountEntryDetailPage(container, {
      api: { ...api, entryDetail: async () => detail } as unknown as ApiClient,
      navigate: vi.fn(), currentUrl: () => "http://localhost/", entityId: id,
      query: new URLSearchParams("anchor=section-quest-rewards"),
      canReveal, questRewardsAvailable: Promise.resolve(true),
    });
    try {
      await vi.waitFor(() => expect(container.querySelector(".quest-rewards__step")).not.toBeNull());
      expect(canReveal).toHaveBeenCalledTimes(2);
      expect(document.activeElement === container.querySelector("#section-quest-rewards")).toBe(allowed);
    } finally { dispose(); }
  });

  it("links a mention-only item to the actual member and never labels it a reward", async () => {
    const { mount } = start({
      ...response, total: 0, availability: "empty", items: [], mentions: [{
        item_id: id, quest_id: quest, quest_name: "相逢", quest_name_en: null, scope: "base_game",
        stage_id: quest + ":stage:s99", display_order: 7, title_zh: "最后的约定", title_en: null, has_warning: true,
        evidence_level: "guide", relation: "text_mention", mention_languages: ["zh"], mention_fields: ["next", "warning"],
        script_verification_status: "unverified",
        characters: [{ entity_id: actor, member_id: "er:npc:3", name: "旅人", name_en: null }],
      }],
    });
    mount();
    await vi.waitFor(() => expect(document.querySelector(".quest-item-mentions")).not.toBeNull());
    expect(document.querySelector(".quest-rewards")).toBeNull();
    expect(document.body.textContent).toContain("第 7 步");
    expect(document.body.textContent).toContain("下一步 / 注意事项 · 中文");
    const link = document.querySelector<HTMLAnchorElement>(".quest-places__step")!;
    expect(decodeURIComponent(link.hash)).toBe("#/entry/er:npc:3?anchor=" + questStageAnchor(quest + ":stage:s99"));
  });

  it("registers the item section only when enabled and opens the exact granting step in the character page", async () => {
    const { api, detail } = start();
    const character = structuredClone(fixtureEntryDetail("er:character:ranni"));
    character.entry.entity_id = actor;
    character.build_id = response.build_id;
    character.sections = [{
      kind: "questline", availability: "partial", context: {}, source_refs: [{ source_id: "guide" }],
      data: {
        quest_id: quest, name_zh: award.quest_name, scope: "base_game", characters: [], field_evidence: [],
        stages: [award.branches[0]!.stage_id, award.stage_id].map((stage_id, index) => ({
          stage_id, display_order: index + 1, title_zh: index ? award.title_zh : "选择",
          script_verification_status: "conflicted", conditions: [], state_changes: [], locations: [],
          dialogue_links: [], rewards: [], transitions: [], field_evidence: [],
        })),
      },
    }];
    const container = document.createElement("main");
    document.body.append(container);
    const options = {
      api: { ...api, entryDetail: vi.fn(async (entry: string) => entry === actor ? character : detail) } as unknown as ApiClient,
      navigate: vi.fn(), currentUrl: () => "http://localhost/", query: new URLSearchParams(), entityId: id,
    };
    const scroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
    let dispose = mountEntryDetailPage(container, { ...options, questRewardsAvailable: Promise.resolve(false) });
    try {
      await vi.waitFor(() => expect(container.querySelector(".entry-heading h1")).not.toBeNull());
      expect(api.questRewards).not.toHaveBeenCalled();
      dispose();
      dispose = mountEntryDetailPage(container, { ...options, questRewardsAvailable: Promise.resolve(true) });
      await vi.waitFor(() => expect(container.querySelector(".quest-rewards__step")).not.toBeNull());
      expect(container.querySelector(".quest-rewards")?.id).toBeTruthy();
      const { route } = resolveRoute(container.querySelector<HTMLAnchorElement>(".quest-rewards__step")!.hash);
      if (route.kind !== "entry") throw new Error("Expected a character entry");
      expect(route.entityId).toBe(actor);
      dispose();
      dispose = mountEntryDetailPage(container, { ...options, entityId: route.entityId, query: route.query });
      await vi.waitFor(() => expect(container.querySelector(".questline-stage--current[aria-current=step] .quest-step__title")?.textContent)
        .toBe(award.title_zh));
      expect(container.querySelector("details[data-section-kind=questline][open] [aria-current=step]")?.id)
        .toBe(questStageAnchor(award.stage_id));
      expect(api.questRewards).toHaveBeenCalledOnce();
    } finally {
      dispose();
      if (scroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", scroll);
      else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
    }
  });

  it("links directly to the granting stage and to the supporting choice with distinct evidence", async () => {
    const { mount, api, attach, abort } = start();
    mount();
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    expect(api.questRewards).toHaveBeenCalledWith(id, response.build_id, abort.signal);
    const section = document.querySelector('[data-section-kind="quest_rewards"]')!;
    expect(section.querySelector("h2")?.textContent).toBe("支线获取线索");
    expect(section.querySelector("h3")?.textContent).toBe("支线名");
    expect(section.querySelector(".quest-rewards__amount")?.textContent).toBe("可获得 5 件");
    expect(section.querySelector(".quest-rewards__basis")?.textContent).toBe("支线奖励 · 人物 · 据线索推测 · 触发条件说法不一");
    expect(section.querySelector(".quest-rewards__branch")?.textContent).toBe("互斥选择 · 攻略提及 伸出援手");
    expect(section.querySelector("h3 + .quest-rewards__step > .quest-rewards__warning")?.textContent).toBe("查看注意事项");
    const notes = section.querySelector<HTMLDetailsElement>("article > details:last-child")!;
    expect(notes.open).toBe(false);
    expect(notes.querySelector("summary")?.textContent).toBe("分支选择与线索");
    expect(notes.lastElementChild).toBe(section.querySelector(".quest-rewards__basis"));
    expect(section.querySelector(".quest-rewards__step")?.firstChild?.textContent).toBe("第 2 步 · 收取奖励 →");
    const prefix = "#/entry/" + encodeURIComponent(actor) + "?anchor=";
    expect(section.querySelector(".quest-rewards__step")?.getAttribute("href")).toBe(
      prefix + encodeURIComponent(questStageAnchor(award.stage_id)),
    );
    expect(section.querySelector(".quest-rewards__branch a")?.getAttribute("href")).toBe(
      prefix + encodeURIComponent(questStageAnchor(award.branches[0]!.stage_id)),
    );
    expect(section.querySelector("[data-quest-anchor]")).toBeNull();
  });

  it("puts a reviewed route before the only primary link and keeps earlier checks in the disclosure", async () => {
    const directions = { zh: "在熔岩池交谈，决斗获胜后拾取遗物。", en: "Speak in the lava pool, then win the duel." };
    const { mount, attach } = start({ ...response, items: [{ ...award, directions, amount: 1,
      checks: [{ stage_id: quest + ":stage:s1", display_order: 1, has_warning: true, alternatives: [] }] }] });
    mount();
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    expect(document.querySelector("h3 + p.quest-rewards__directions")?.textContent).toBe(directions.zh);
    expect(document.querySelectorAll("article > a")).toHaveLength(1);
    expect(document.querySelector(".quest-rewards__step")?.textContent).toBe("第 2 步 · 收取奖励 →");
    expect(document.querySelector(".quest-rewards__amount")).toBeNull();
    expect(document.querySelector("details:not([open]) .quest-rewards__checks a")?.textContent).toBe("第 1 步");
  });

  it.each(["guide_item", undefined] as const)("keeps a %s relation out of the counted rewards", async relation => {
    const { mount, attach } = start({ ...response, items: [{ ...award, relation }] });
    mount();
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    const basis = document.querySelector(".quest-rewards__basis")!.textContent;
    expect(basis).toBe((relation ? "关联物品 · " : "") + "人物 · 据线索推测 · 触发条件说法不一");
    expect(document.querySelector(".quest-rewards__amount")).toBeNull();
    expect(document.querySelector("article h3")?.textContent).toBe("支线名");
  });

  it("uses English labels and preserves an unspecified amount, variant and unverified guide status", async () => {
    setLocale("en", false);
    const { mount, attach } = start({ ...response, items: [{
      ...award, script_verification_status: "unverified", amount: null, reward_id: "er:weapon:4",
      evidence_level: "guide", branches: [], has_warning: false,
    }] });
    mount();
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    expect(document.querySelector("h2")?.textContent).toBe("Quest clues");
    expect(document.querySelector("a")?.textContent).toBe("Step 2 · Collect the reward →");
    const variant = document.querySelector("article > a:not(.quest-rewards__step)");
    expect(variant?.textContent).toBe("View the linked variant");
    expect(document.body.textContent).toContain("Character · Guide record · Script triggers unverified");
    expect(document.body.textContent).toContain("Step 2 · Collect the reward");
    expect(document.body.textContent).not.toMatch(/×|[\u4e00-\u9fff]/);
    expect(variant?.getAttribute("href")).toBe("#/entry/er%3Aweapon%3A4");
    expect(document.querySelector(".quest-rewards__warning")).toBeNull();
  });

  it("never mounts unavailable, stale or interrupted data and does not query non-item or other libraries", async () => {
    for (const change of [
      { availability: "empty" as const, total: 0, items: [] },
      { availability: "no_data" as const, total: 0, items: [] },
      { availability: "not_applicable" as const, total: 0, items: [] },
      { dataset_id: "convergence" }, { entity_id: actor }, { build_id: "old" },
    ]) {
      const { mount, attach } = start({ ...response, ...change });
      mount();
      await Promise.resolve();
      expect(attach).not.toHaveBeenCalled();
    }
    const before = start();
    before.detail.entry.entity_type = "character";
    before.mount();
    before.detail.entry.entity_type = "item";
    before.api.datasetId = "another";
    before.mount();
    expect(before.api.questRewards).not.toHaveBeenCalled();
    const aborted = start();
    aborted.mount();
    aborted.abort.abort();
    const switched = start();
    switched.mount();
    switched.api.datasetId = "another";
    await Promise.resolve();
    expect(aborted.attach).not.toHaveBeenCalled();
    expect(switched.attach).not.toHaveBeenCalled();
  });

  it("keeps the registered header across retry and never turns hostile labels into markup", async () => {
    const view = start({ ...response, items: [{ ...award, title_zh: "<img src=x onerror=alert(1)>" }] });
    view.api.questRewards.mockRejectedValueOnce(new Error("private source detail"));
    view.mount();
    await vi.waitFor(() => expect(view.attach).toHaveBeenCalledOnce());
    expect(document.querySelector("[role=status]")?.textContent).toBe("支线获取线索加载失败。");
    expect(document.body.textContent).not.toContain("private source detail");
    const heading = document.querySelector("h2")!;
    const header = document.createElement("header");
    heading.before(header);
    header.append(heading);
    const retry = document.querySelector("button")!;
    retry.focus();
    retry.click();
    retry.click();
    await vi.waitFor(() => expect(document.querySelector(".quest-rewards__step")).not.toBeNull());
    expect(document.activeElement).toBe(document.querySelector(".quest-rewards__body a"));
    expect(view.api.questRewards).toHaveBeenCalledTimes(2);
    expect(view.attach).toHaveBeenCalledOnce();
    expect(document.querySelector("header h2")).toBe(heading);
    expect(document.querySelector("img")).toBeNull();
  });

  it.each([true, false])("reuses one clue section and restores the actual step on retry (combined=%s)", async combined => {
    const { api, abort, detail, attach } = start({ ...response, items: [{ ...award, amount: null, relation: "guide_item",
      character_name: "“战士壶”亚历山大", quest_name: "亚历山大（铁拳）的任务",
      branches: [], checks: [{ stage_id: quest + ":stage:s1", display_order: 1, has_warning: true, alternatives: [] }],
    }] });
    api.questRewards.mockRejectedValueOnce(new Error());
    const acquisition = document.createElement("div");
    document.body.append(acquisition);
    const combine = vi.fn((section: HTMLElement) => {
      if (!combined && !section.querySelector("button")) return false;
      acquisition.append(section);
      return true;
    });
    mountQuestRewards({ api, detail, signal: abort.signal, attach, combine });
    await vi.waitFor(() => expect(combine).toHaveBeenCalledOnce());
    expect(attach).not.toHaveBeenCalled();
    const retry = acquisition.querySelector("button")!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(combine).toHaveBeenCalledTimes(2));
    expect(combine.mock.calls[1]![0]).toBe(combine.mock.calls[0]![0]);
    expect(attach).toHaveBeenCalledTimes(combined ? 0 : 1);
    expect(document.querySelectorAll(".quest-rewards")).toHaveLength(1);
    expect(document.activeElement).toBe(document.querySelector("h3 + a.quest-rewards__step"));
    expect(document.activeElement?.ariaDescription).toBe("“战士壶”亚历山大");
    expect(document.querySelector(".quest-rewards__basis")?.textContent).toBe("关联物品 · 据线索推测 · 触发条件说法不一");
    expect(document.querySelector(".quest-rewards__step > .quest-rewards__warning")?.textContent).toBe("查看注意事项");
    expect(document.querySelector(".quest-rewards__checks a")?.getAttribute("href")).toBe(
      "#/entry/" + encodeURIComponent(actor) + "?anchor=" + encodeURIComponent(questStageAnchor(quest + ":stage:s1")),
    );
  });

  it("keeps the neutral title if a retry returns no quest steps", async () => {
    const view = start({ ...response, availability: "empty", total: 0, items: [] });
    view.api.questRewards.mockRejectedValueOnce(new Error());
    view.mount();
    await vi.waitFor(() => expect(view.attach).toHaveBeenCalledOnce());
    const retry = document.querySelector("button")!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(document.body.textContent).toContain("暂未找到支线获取线索。"));
    expect(document.activeElement).toBe(document.querySelector(".quest-rewards__body"));
    expect(document.body.textContent).not.toMatch(/奖励|授予/);
    expect(document.querySelector("a")).toBeNull();
  });

  it("rejects branch targets from a different quest", async () => {
    const view = start({ ...response, items: [{ ...award,
      branches: [{ ...award.branches[0]!, stage_id: "er:quest:other:stage:s3" }],
    }] });
    view.mount();
    await vi.waitFor(() => expect(view.attach).toHaveBeenCalledOnce());
    expect(document.querySelector("a")).toBeNull();
    expect(document.querySelector("[role=status]")).not.toBeNull();
  });

  it("requests the one-hop path through the real client and rejects a different build", async () => {
    const fetcher = vi.fn<typeof fetch>(async () =>
      new Response(JSON.stringify(response), { status: 200 }));
    const api = new ApiClient({ fetcher });
    const { detail, attach, abort } = start();
    mountQuestRewards({ api, detail, attach, signal: abort.signal });
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/entries/er%3Aweapon%3A1/quest-rewards");
    await expect(api.questRewards(id, "other-build")).rejects.toMatchObject({ kind: "invalid-response" });
  });
});

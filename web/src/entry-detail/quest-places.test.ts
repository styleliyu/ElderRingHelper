import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { QuestPlaces, QuestPlaceStep } from "../api/quest-places";
import { setLocale } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { mountEntryDetailPage } from "./page";
import { mountQuestPlaces } from "./quest-places";
import { questStageAnchor } from "./quest-text";

const id = "er:place:42", quest = "er:quest:watch";
const actor = { entity_id: "er:npc:5", member_id: "er:npc:50", name: "守卫", name_en: "Guard" };
const twin = { ...actor, entity_id: "er:npc:6", member_id: "er:npc:60" };
const step: QuestPlaceStep = {
  location_id: id, relation: "stage_location", evidence_level: "reviewed_derivation", mention_languages: [],
  characters: [actor, twin], quest_id: quest, quest_name: "值守", quest_name_en: "The Watch", scope: "base_game",
  stage_id: quest + ":stage:s2", display_order: 2, title_zh: "取回信物", title_en: "Recover the token",
  script_verification_status: "conflicted", has_warning: true,
};
const mention: QuestPlaceStep = {
  ...step, relation: "text_mention", evidence_level: "guide", mention_languages: ["en"], characters: [actor],
  stage_id: quest + ":stage:s1", display_order: 1, title_zh: "读信", title_en: "Read the letter",
  script_verification_status: "unverified", has_warning: false,
};
const page: QuestPlaces = {
  dataset_id: "eldenring", build_id: "current", entity_id: id, availability: "available", total: 2, items: [mention, step],
};

function setup(result = page) {
  const detail = structuredClone(fixtureEntryDetail("er:location:moonlight-altar"));
  detail.entry.entity_id = id;
  detail.build_id = page.build_id;
  const controller = new AbortController();
  const api = { datasetId: "eldenring", questPlaces: vi.fn(async () => result) };
  const attach = vi.fn((section: HTMLElement) => document.body.append(section));
  const mount = () => mountQuestPlaces({ api, detail, signal: controller.signal, attach });
  return { detail, controller, api, attach, mount };
}

afterEach(() => {
  setLocale("zh", false);
  document.body.replaceChildren();
});

describe("related quests on a location article", () => {
  it("separates structured steps from guide mentions and keeps both same-name member destinations", async () => {
    const { mount, attach, api, controller } = setup();
    mount();
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    expect(api.questPlaces).toHaveBeenCalledWith(id, page.build_id, controller.signal);
    const section = document.querySelector('[data-section-kind="quest_places"]')!;
    const groups = [...section.querySelectorAll<HTMLElement>(".quest-places__group")];
    expect(groups.map(group => group.dataset.relation)).toEqual(["stage_location", "text_mention"]);
    expect(groups.map(group => group.querySelector("h3")?.textContent)).toEqual(["地点关联步骤", "步骤中提到此地"]);
    expect(groups.map(group => group.querySelectorAll("article").length)).toEqual([1, 1]);
    const location = groups[0]!, reference = groups[1]!;
    expect(location.querySelectorAll("article")).toHaveLength(1);
    expect(location.querySelector(".quest-places__note")?.textContent).toBe("人物未必会在这里出现。");
    expect(location.textContent).toContain("本篇 · 值守");
    expect(location.textContent).toContain("第 2 步 · 取回信物");
    expect(location.querySelector(".quest-places__basis")?.textContent).toBe("推测地点 · 触发条件说法不一");
    expect(location.querySelector(".quest-places__warning")?.textContent).toBe("有提醒");
    const links = [...location.querySelectorAll<HTMLAnchorElement>("a")];
    expect(links.map(link => link.hash)).toEqual([actor, twin].map(character =>
      entryHash(character.member_id) + "?anchor=" + encodeURIComponent(questStageAnchor(step.stage_id))));
    expect(new Set(links.map(link => link.getAttribute("aria-label"))).size).toBe(2);
    expect(reference.querySelector(".quest-places__note")?.textContent).toBe("仅凭地名无法确定人物位置。");
    expect(reference.querySelector(".quest-places__basis")?.textContent).toBe("下一步 · 英文 · 攻略提及 · 触发条件不明");
    expect(reference.querySelector(".quest-places__warning")).toBeNull();
    expect(reference.querySelector("a")?.hash).toBe(entryHash(actor.member_id) + "?anchor=" +
      encodeURIComponent(questStageAnchor(mention.stage_id)));
    expect(section.querySelector("[data-quest-anchor]")).toBeNull();
  });

  it("keeps a mention-only DLC article in English and names the languages of the next-step text", async () => {
    setLocale("en", false);
    const { mount, attach } = setup({ ...page, items: [
      { ...mention, scope: "dlc", mention_languages: ["zh"] },
      { ...mention, scope: "dlc", stage_id: quest + ":stage:s3", display_order: 3, mention_languages: ["en", "zh"] },
    ] });
    mount();
    await vi.waitFor(() => expect(attach).toHaveBeenCalledOnce());
    expect(document.querySelectorAll(".quest-places__group")).toHaveLength(1);
    expect(document.querySelector(".quest-places__group h3")?.textContent).toBe("Steps mentioning this place");
    expect([...document.querySelectorAll(".quest-places__group article a")].map(a => a.getAttribute("href"))).toEqual(
      [mention.stage_id, quest + ":stage:s3"].map(id => entryHash(actor.member_id) + "?anchor=" + encodeURIComponent(questStageAnchor(id))),
    );
    expect(document.body.textContent).toContain("Next step · Chinese · Guide mention");
    expect(document.body.textContent).toContain("Next step · Chinese and English");
    expect(document.body.textContent).toContain("DLC · The Watch");
    expect(document.body.textContent).toContain("Step 1 · Read the letter");
    expect(document.body.textContent).not.toMatch(/Steps linked|[\u4e00-\u9fff]/);
  });

  it("opens the selected member's exact step and preserves its forward link to this location", async () => {
    const { detail, api } = setup();
    const character = structuredClone(fixtureEntryDetail("er:character:ranni"));
    character.entry.entity_id = twin.member_id;
    character.build_id = page.build_id;
    character.sections = [{
      kind: "questline", availability: "partial", context: {}, source_refs: [{ source_id: "guide" }],
      data: {
        quest_id: quest, name_zh: step.quest_name, scope: step.scope, characters: [], field_evidence: [],
        stages: [mention, step].map(row => ({
          stage_id: row.stage_id, display_order: row.display_order, title_zh: row.title_zh,
          script_verification_status: row.script_verification_status, conditions: [], state_changes: [],
          locations: row === step ? [{ entity_id: id, role: "location", name_zh: "港口" }] : [],
          dialogue_links: [], rewards: [], transitions: [], field_evidence: [],
        })),
      },
    }];
    const container = document.createElement("main");
    document.body.append(container);
    const options = {
      api: { ...api, entryDetail: vi.fn(async (key: string) => key === twin.member_id ? character : detail) } as unknown as ApiClient,
      entityId: id, currentUrl: () => "http://localhost/", query: new URLSearchParams(), navigate: vi.fn(),
    };
    const scroll = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
    let dispose = mountEntryDetailPage(container, { ...options, questPlacesAvailable: Promise.resolve(false) });
    try {
      await vi.waitFor(() => expect(container.querySelector(".entry-heading h1")).not.toBeNull());
      expect(api.questPlaces).not.toHaveBeenCalled();
      dispose();
      dispose = mountEntryDetailPage(container, { ...options, questPlacesAvailable: Promise.resolve(true) });
      const selector = '[data-relation="stage_location"] .quest-places__step';
      await vi.waitFor(() => expect(container.querySelectorAll(selector)).toHaveLength(2));
      const link = container.querySelectorAll<HTMLAnchorElement>(selector)[1]!;
      const { route } = resolveRoute(link.hash);
      if (route.kind !== "entry") throw new Error("Expected a character link");
      expect(route.entityId).toBe(twin.member_id);
      expect(route.query.get("anchor")).toBe(questStageAnchor(step.stage_id));
      dispose();
      dispose = mountEntryDetailPage(container, { ...options, entityId: route.entityId, query: route.query });
      await vi.waitFor(() => expect(container.querySelector(".questline-stage--current[aria-current=step] .quest-step__title")?.textContent)
        .toBe(step.title_zh));
      const selected = container.querySelector("details[data-section-kind=questline][open] [aria-current=step]")!;
      expect(selected.id).toBe(questStageAnchor(step.stage_id));
      expect(selected.querySelector<HTMLAnchorElement>("a.questline-link")?.hash).toBe(entryHash(id));
      expect(api.questPlaces).toHaveBeenCalledOnce();
    } finally {
      dispose();
      if (scroll) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", scroll);
      else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
    }
  });

  it("skips unsupported articles and drops old, empty or interrupted responses", async () => {
    for (const change of [
      { availability: "empty" as const, total: 0, items: [] },
      { availability: "no_data" as const, total: 0, items: [] },
      { availability: "not_applicable" as const, total: 0, items: [] },
      { dataset_id: "convergence" }, { build_id: "old" }, { entity_id: "er:place:2" },
      { items: [mention, { ...step, title_zh: "<img src=x>" }] },
    ]) {
      const view = setup({ ...page, ...change });
      view.mount();
      await Promise.resolve();
      expect(view.attach).not.toHaveBeenCalled();
    }
    for (const change of [
      ({ api }: ReturnType<typeof setup>) => { api.datasetId = "other"; },
      ({ detail }: ReturnType<typeof setup>) => { detail.build_id = ""; },
      ({ detail }: ReturnType<typeof setup>) => { detail.entry.entity_type = "character"; },
      ({ detail }: ReturnType<typeof setup>) => { detail.entry.entity_id = "er:place:2"; },
      ({ detail }: ReturnType<typeof setup>) => { Reflect.set(detail, "profile", "public"); },
      ({ controller }: ReturnType<typeof setup>) => controller.abort(),
    ]) {
      const view = setup();
      view.mount();
      change(view);
      await Promise.resolve();
      expect(view.attach).not.toHaveBeenCalled();
      if (view.detail.entry.entity_id === id) {
        view.mount();
        expect(view.api.questPlaces).toHaveBeenCalledOnce();
      }
    }
  });

  it("retries transient errors without duplicating the registered section or leaking the error", async () => {
    const view = setup();
    view.api.questPlaces.mockRejectedValueOnce(new Error("never-return"));
    view.mount();
    await vi.waitFor(() => expect(view.attach).toHaveBeenCalledOnce());
    expect(document.querySelector('[role="status"]')?.textContent).not.toContain("never-return");
    const retry = document.querySelector("button")!;
    retry.focus();
    retry.click();
    expect(retry.ariaDisabled).toBe("true");
    retry.click();
    await vi.waitFor(() => expect(document.querySelectorAll(".quest-places__group")).toHaveLength(2));
    expect(document.activeElement).toBe(document.querySelector(".quest-places__body a"));
    expect(view.api.questPlaces).toHaveBeenCalledTimes(2);
    expect(view.attach).toHaveBeenCalledOnce();
    expect(document.querySelector(".quest-places")?.hasAttribute("aria-busy")).toBe(false);
  });

  it("keeps a second failure actionable and respects focus moved during a retry", async () => {
    const view = setup();
    view.api.questPlaces.mockRejectedValueOnce(new Error()).mockRejectedValueOnce(new Error());
    view.mount();
    await vi.waitFor(() => expect(view.attach).toHaveBeenCalledOnce());
    const first = document.querySelector("button")!;
    first.focus();
    first.click();
    await vi.waitFor(() => expect(first.isConnected).toBe(false));
    const retry = document.querySelector("button")!;
    expect(document.activeElement).toBe(retry);
    const other = document.createElement("button");
    document.body.append(other);
    retry.click();
    other.focus();
    await vi.waitFor(() => expect(document.querySelectorAll(".quest-places__group")).toHaveLength(2));
    expect(document.activeElement).toBe(other);
  });
});

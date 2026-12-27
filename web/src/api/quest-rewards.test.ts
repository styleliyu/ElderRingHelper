import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import type { QuestItemMention, QuestRewards, RewardStep } from "./types";

const entity = "er:weapon:23";
const step: RewardStep = {
  reward_id: entity, character_id: "er:npc:1", character_name: "人物", character_name_en: null,
  amount: null, quest_id: "er:quest:1", quest_name: "支线", quest_name_en: null,
  stage_id: "er:quest:1:stage:s1", display_order: 1, title_zh: "领取", title_en: null,
  script_verification_status: "unverified", evidence_level: "reviewed_derivation", has_warning: false,
  branches: [{ stage_id: "er:quest:1:stage:s2", kind: "exclusive", label_zh: null, label_en: null, evidence_level: "guide" }],
};
const page: QuestRewards = {
  mentions: [],
  dataset_id: "eldenring", build_id: "version", entity_id: entity, availability: "available", total: 1, items: [step],
};
const api = (value: unknown) => new ApiClient({ fetcher: async () => Response.json(value) });

describe("reward reverse lookup", () => {
  it("distinguishes item references from rewards and rejects wrong, duplicated or unbound steps", async () => {
    const mention: QuestItemMention = {
      item_id: entity, quest_id: step.quest_id, quest_name: step.quest_name, quest_name_en: null, scope: "base_game",
      stage_id: "er:quest:1:stage:s7", display_order: 7, title_zh: "约定", title_en: null, has_warning: false,
      evidence_level: "guide", relation: "text_mention", mention_languages: ["zh"], mention_fields: ["next"],
      script_verification_status: "unverified",
      characters: [{ entity_id: "er:npc:1", member_id: "er:npc:2", name: "人物", name_en: null }],
    };
    const onlyText = { ...page, availability: "empty", total: 0, items: [], mentions: [mention] };
    await expect(api(onlyText).questRewards(entity, "version")).resolves.toEqual(onlyText);
    for (const patch of [
      { item_id: "er:goods:4" }, { stage_id: step.stage_id }, { relation: "stage_location" },
      { mention_languages: [] }, { mention_fields: [] }, { mention_fields: ["next", "next"] },
      { mention_fields: ["reward"] }, { evidence_level: "reviewed_derivation" }, { characters: [] },
    ]) {
      const invalid = { ...page, mentions: [{ ...mention, ...patch }] };
      await expect(api(invalid).questRewards(entity, "version")).rejects.toMatchObject({ kind: "invalid-response" });
    }
    for (const patch of [{ availability: "no_data" }, { mentions: [mention, mention] }]) {
      await expect(api({ ...onlyText, ...patch }).questRewards(entity, "version")).rejects.toMatchObject({ kind: "invalid-response" });
    }
  });

  it("uses the requested item, keeps unknown quantities and separates unsupported requests from empty results", async () => {
    const fetcher = vi.fn(async () => Response.json(page));
    const client = new ApiClient({ fetcher });
    await expect(client.questRewards(entity, "version")).resolves.toEqual(page);
    expect(fetcher).toHaveBeenCalledWith("/v1/entries/er%3Aweapon%3A23/quest-rewards", expect.anything());
    for (const availability of ["not_applicable", "no_data", "empty"]) {
      const result = { ...page, availability, items: [], total: 0 };
      await expect(api(result).questRewards(entity, "version")).resolves.toEqual(result);
    }
  });

  it.each([
    { build_id: "old" }, { dataset_id: "other" }, { entity_id: "er:weapon:2" },
    { total: 2 }, { availability: "empty" }, { items: null }, { items: [null] },
  ])("rejects a conflicting envelope %o", async patch => {
    await expect(api({ ...page, ...patch }).questRewards(entity, "version")).rejects.toMatchObject({ kind: "invalid-response" });
  });

  it.each([
    { amount: 0 }, { amount: -1 }, { stage_id: "" }, { reward_id: null }, { display_order: -1 },
    { title_zh: null }, { title_en: {} }, { script_verification_status: "yes" }, { evidence_level: "probable" },
    { has_warning: "false" }, { branches: [null] }, { branches: [{ ...step.branches[0], kind: "normal" }] },
  ])("rejects an invalid step or transition %o", async patch => {
    await expect(api({ ...page, items: [{ ...step, ...patch }] }).questRewards(entity, "version"))
      .rejects.toMatchObject({ kind: "invalid-response" });
  });
});

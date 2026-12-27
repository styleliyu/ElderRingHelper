import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { isQuestPlaces, type QuestPlaces, type QuestPlaceStep } from "./quest-places";

const place = "er:place:100", build = "current", quest = "er:quest:watch";
const actor = { entity_id: "er:npc:42", member_id: "er:npc:43", name: "守卫", name_en: "Guard" };
const step: QuestPlaceStep = {
  location_id: "er:place:101", relation: "stage_location", mention_languages: [], characters: [actor], scope: "base_game",
  quest_id: quest, quest_name: "值守", quest_name_en: null, stage_id: quest + ":stage:s2", display_order: 2,
  title_zh: "取回信物", title_en: null, has_warning: false, evidence_level: "reviewed_derivation", script_verification_status: "partial",
};
const page: QuestPlaces = {
  dataset_id: "eldenring", entity_id: place, build_id: build, availability: "available", total: 1, items: [step],
};
const valid = (value: unknown) => isQuestPlaces(value, "eldenring", place, build);
const two = (other: Partial<QuestPlaceStep>) => ({
  ...page, total: 2, items: [step, { ...step, stage_id: quest + ":stage:s3", display_order: 3, ...other }],
});

describe("quest steps at one location", () => {
  it("binds the request to the original location and requested edition", async () => {
    const fetcher = vi.fn(async () => Response.json(page));
    const api = new ApiClient({ fetcher });
    await expect(api.questPlaces(place, build)).resolves.toEqual(page);
    expect(fetcher).toHaveBeenCalledWith("/v1/entries/er%3Aplace%3A100/quest-places", expect.anything());
    await expect(api.questPlaces(place, "old")).rejects.toMatchObject({ kind: "invalid-response" });
    await expect(api.questPlaces("er:place:101", build)).rejects.toMatchObject({ kind: "invalid-response" });
    expect(isQuestPlaces({ ...page, dataset_id: "other" }, "other", place, build)).toBe(false);
    expect(isQuestPlaces({ ...page, entity_id: "er:npc:1" }, "eldenring", "er:npc:1", build)).toBe(false);
    expect(isQuestPlaces({ ...page, entity_id: "er:location:1" }, "eldenring", "er:location:1", build)).toBe(true);
  });

  it("retains empty states and distinct location members or stage links", () => {
    for (const availability of ["empty", "not_applicable", "no_data"]) {
      expect(valid({ ...page, availability, total: 0, items: [] })).toBe(true);
      expect(valid({ ...page, availability })).toBe(false);
    }
    const mention = { relation: "text_mention", evidence_level: "guide" } as const;
    expect(valid(two({ title_zh: null, title_en: "Return", ...mention, mention_languages: ["en"] }))).toBe(true);
    expect(valid(two({ ...mention, mention_languages: ["en", "zh"] }))).toBe(true);
    expect(valid(two({ ...step, ...mention, mention_languages: ["zh"] }))).toBe(false);
    expect(valid(two({ ...step, location_id: "er:location:102" }))).toBe(true);
    expect(valid(two(step))).toBe(false);
    expect(valid(two({ scope: "dlc" }))).toBe(false);
    expect(valid(two({ quest_name: "另一支线" }))).toBe(false);
    expect(valid(two({ ...step, location_id: "er:place:102", display_order: 4 }))).toBe(false);
  });

  it("rejects malformed pages and private fields", () => {
    for (const patch of [
      { total: -1 }, { total: 2 }, { total: 0, items: [] }, { items: null }, { items: [null] },
      { dataset_id: "other" }, { entity_id: "er:place:2" }, { build_id: "old" }, { source_refs: [] },
    ]) expect(valid({ ...page, ...patch })).toBe(false);
  });

  it.each([
    { location_id: "er:npc:2" }, { location_id: "er:place:3?anchor=bad" },
    { relation: "character_location" }, { relation: "mention" }, { relation: "nearest_grace" },
    { scope: "base" }, { scope: "unknown" }, { quest_id: "er:quest:other" },
    { stage_id: quest + ":stage:" }, { stage_id: quest + ":stage:s2#bad" }, { stage_id: "er:quest:other:stage:s2" },
    { display_order: -1 }, { display_order: 2.5 }, { has_warning: 1 }, { title_zh: null },
    { quest_name: " " }, { title_en: "<script>bad</script>" }, { title_en: "token=private" },
    { evidence_level: "unknown" }, { evidence_level: "game_script" }, { evidence_level: "guide" },
    { relation: "text_mention" }, { script_verification_status: "certain" }, { raw_source: "private" },
    { mention_languages: ["zh"] }, { mention_languages: null }, { relation: "text_mention", evidence_level: "guide" },
    { relation: "text_mention", evidence_level: "guide", mention_languages: ["zh", "zh"] },
    { relation: "text_mention", evidence_level: "guide", mention_languages: ["fr"] },
    { characters: [null] }, { characters: [] }, { characters: [actor, actor] },
    { characters: [{ ...actor, entity_id: "er:place:2" }] }, { characters: [{ ...actor, member_id: "er:npc:3/4" }] },
  ])("does not infer a quest or character from invalid evidence %o", patch => {
    expect(valid({ ...page, items: [{ ...step, ...patch }] })).toBe(false);
  });

  it("keeps multiple members but never assigns one member to conflicting character articles", () => {
    expect(valid(two({ characters: [actor, { ...actor, member_id: "er:npc:44" }] }))).toBe(true);
    expect(valid(two({ characters: [{ ...actor, entity_id: "er:npc:44" }] }))).toBe(false);
    expect(valid(two({ characters: [{ ...actor, name: "不同人物" }] }))).toBe(false);
  });
});

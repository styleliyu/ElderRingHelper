import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { relatedShortcut, type LinkCapabilities } from "./related-shortcut";
import { showTopicShortcut } from "./topic-shortcut";

const capabilities = { weapon_matrix: true, quest_rewards: true, quest_places: true };
const fire = { id: "er:goods:1400", type: "consumable", name: "火油脂", name_en: "Fire Grease" };
const magic = { id: "er:goods:4460", type: "sorcery", name: "魔力武器", name_en: "Scholar's Armament" };
const lightning = { id: "er:goods:6960", type: "incantation", name: "雷武器", name_en: "Electrify Armament" };
const shard = { id: "er:accessory:1231", type: "talisman", name: "亚历山大的碎片", name_en: "Shard of Alexander" };
const grace = { id: "er:place:61000", type: "location", name: "宁姆格福", name_en: "Limgrave" };
const subject = "火油脂能涂什么武器";
const reward = "亚历山大的碎片是哪条支线奖励";
const place = "宁姆格福有哪些支线";
type Query = Parameters<typeof relatedShortcut>[0];

function fixture(item = fire) {
  const controller = new AbortController();
  const catalog = { build_id: "current", total: 1, items: [{ ...item, dlc: 0 }] };
  const detail = {
    schema_version: "entry-detail-v1", build_id: "current", profile: "local-full", status: "found",
    entry: { entity_id: item.id, entity_type: item.type, detail_kind: item.type, availability: "available",
      name_zh: item.name, name_en: item.name_en, is_dlc: false },
  };
  const page = { dataset_id: "eldenring", build_id: "current", entity_id: item.id, availability: "available", total: 1 };
  const weapons = { ...page, source_revision: "sha256:" + "a".repeat(64), items: [{ affinities: ["standard"] }] };
  const step = { quest_id: "er:quest:sample", stage_id: "er:quest:sample:stage:s1", evidence_level: "reviewed_derivation" };
  const award = { ...step, reward_id: item.id, character_id: "er:npc:123" };
  const visit = { ...step, location_id: item.id, scope: "base_game", relation: "stage_location", mention_languages: [] };
  const api = {
    datasetId: "eldenring", catalog: vi.fn().mockResolvedValue(catalog), entryDetail: vi.fn().mockResolvedValue(detail),
    enchantableWeapons: vi.fn().mockResolvedValue(weapons), questRewards: vi.fn().mockResolvedValue({ ...page, items: [award] }),
    questPlaces: vi.fn().mockResolvedValue({ ...page, items: [visit] }),
  };
  const run = (query: string, state: Partial<Query> = {}, caps: LinkCapabilities = capabilities) =>
    relatedShortcut({ query, entityTypes: [], contentScope: "all", ...state }, api, Promise.resolve(caps), controller.signal);
  return { run, api, controller, catalog, detail, page, weapons, award, visit };
}

afterEach(() => setLocale("zh", false));

it.each([
  [fire, subject, "What weapons can I apply Fire Grease to?"],
  [magic, "魔力武器能附魔哪些武器", "Which weapons can I use Scholar’s Armament on?"],
  [lightning, "哪些武器可以用雷武器", "Which weapons can Electrify Armament enchant?"],
] as const)("opens an attested enchanting medium only after confirming its version and weapon list", async (item, zh, en) => {
  const { api, controller, run } = fixture(item);
  const href = "#/entry/" + encodeURIComponent(item.id) + "?anchor=section-enchantable-weapons";
  expect(await run(zh)).toEqual({ href, label: item.name + " · 可附魔武器" });
  expect(api.catalog).toHaveBeenCalledWith({ exact_names: [item.name], scope: "all", limit: 2 }, controller.signal);
  expect(api.entryDetail).toHaveBeenCalledWith(item.id, undefined, controller.signal);
  expect(api.enchantableWeapons).toHaveBeenCalledWith(item.id, "current", { limit: 1 }, controller.signal);
  setLocale("en", false);
  expect(await run(en, { entityTypes: ["weapon"] })).toEqual({ href, label: item.name_en + " · Enchantable weapons" });
  expect(api.catalog).toHaveBeenCalledTimes(2);
  expect(api.questRewards).not.toHaveBeenCalled();
  expect(api.questPlaces).not.toHaveBeenCalled();
});

it("requires the specific reward and an evidenced stage, with no additional detail request", async () => {
  const { api, page, award, run } = fixture(shard);
  for (const q of [reward, "哪条支线奖励亚历山大的碎片", "Which quest rewards Shard of Alexander?"]) {
    const en = q.startsWith("Which");
    setLocale(en ? "en" : "zh", false);
    expect(await run(q)).toEqual({
      href: "#/entry/er%3Aaccessory%3A1231?anchor=section-quest-rewards",
      label: en ? shard.name_en + " · Quest clues" : shard.name + " · 支线获取线索",
    });
  }
  expect(api.entryDetail).not.toHaveBeenCalled();
  for (const patch of [{ reward_id: "er:accessory:1250" }, { stage_id: "er:quest:other:stage:s1" }, { evidence_level: "unknown" }]) {
    api.questRewards.mockResolvedValueOnce({ ...page, items: [{ ...award, ...patch }] });
    expect(await run(reward)).toBeUndefined();
  }
  const missing = fixture({ ...shard, id: "er:accessory:1250", name: "米莉森的义手", name_en: "Millicent's Prosthesis" });
  missing.api.questRewards.mockResolvedValue({ ...missing.page, availability: "empty", total: 0, items: [] });
  expect(await missing.run("米莉森的义手是哪条支线奖励")).toBeUndefined();
  expect(await missing.run("Which quest rewards Millicent's Prosthesis?")).toBeUndefined();
  expect(missing.api.questRewards).toHaveBeenCalledTimes(2);
});

it("links only explicit stage locations, independent of matching prose", async () => {
  const { api, page, visit, run } = fixture(grace);
  for (const q of [place, "Which quests are in Limgrave?", "Quests in Limgrave"]) {
    expect((await run(q))?.href).toBe("#/entry/er%3Aplace%3A61000?anchor=section-quest-places");
  }
  expect(api.entryDetail).not.toHaveBeenCalled();
  for (const patch of [
    { relation: "text_mention", evidence_level: "guide", mention_languages: ["zh"] },
    { relation: "text_mention" }, { evidence_level: "unknown" }, { location_id: "er:place:6400601" }, { scope: "dlc" },
  ]) {
    api.questPlaces.mockResolvedValueOnce({ ...page, items: [{ ...visit, ...patch }] });
    expect(await run(place, { contentScope: "base" })).toBeUndefined();
  }
});

it("never guesses from a partial, duplicate, missing, out-of-scope or renamed article", async () => {
  const { api, catalog, run } = fixture();
  for (const patch of [
    { total: 2 }, { items: [] }, { items: [fire, fire] }, { build_id: "" }, { scope_adjusted: true },
    { items: [{ ...fire, name: "附绳火油脂" }] }, { items: [{ ...fire, id: "invalid" }] },
  ]) {
    api.catalog.mockResolvedValueOnce({ ...catalog, ...patch });
    expect(await run(subject)).toBeUndefined();
  }
  expect(await run(subject, { contentScope: "dlc" })).toBeUndefined();
  expect(await run(subject, { entityTypes: ["armor"] })).toBeUndefined();
  expect(api.entryDetail).not.toHaveBeenCalled();
});

it("rejects an unrecognized medium, a changed edition, empty lists and missing sources", async () => {
  const { api, detail, weapons, run } = fixture();
  for (const patch of [
    { build_id: "previous" }, { entry: { ...detail.entry, entity_id: "er:goods:1500" } },
    { entry: { ...detail.entry, name_zh: "附绳火油脂" } }, { profile: "restricted" }, { mod_item: {} },
  ]) {
    api.entryDetail.mockResolvedValueOnce({ ...detail, ...patch });
    expect(await run(subject)).toBeUndefined();
  }
  expect(api.enchantableWeapons).not.toHaveBeenCalled();
  for (const patch of [
    { build_id: "previous" }, { dataset_id: "convergence" }, { entity_id: magic.id },
    { availability: "no_data" }, { source_revision: null }, { total: 0 }, { items: [] },
  ]) {
    api.enchantableWeapons.mockResolvedValueOnce({ ...weapons, ...patch });
    expect(await run(subject)).toBeUndefined();
  }
});

it("skips optional requests for unrelated searches, hidden capabilities and other datasets", async () => {
  const { api, run } = fixture();
  for (const q of ["黑刀在哪里", "火油脂", "米莉森支线第6步", "雷武器支线分歧", "艾雷教堂附近有哪些支线", "近战武器"]) {
    expect(await run(q)).toBeUndefined();
  }
  for (const q of [subject, reward, place]) expect(await run(q, {}, {})).toBeUndefined();
  api.datasetId = "convergence";
  expect(await run(subject)).toBeUndefined();
  expect(api.catalog).not.toHaveBeenCalled();
});

it("preserves the search form and ignores stale, failed or aborted lookups", async () => {
  const { api, run, page, visit, controller } = fixture(grace);
  const form = document.createElement("form");
  form.innerHTML = '<div class="search-primary"><input value="keep"></div>';
  const launch = async () => {
    showTopicShortcut(form, { query: place, contentScope: "all", entityTypes: [] }, api, undefined,
      controller.signal, undefined, Promise.resolve(capabilities));
    await new Promise(resolve => setTimeout(resolve, 0));
    return form.querySelector<HTMLAnchorElement>(".search-topic");
  };
  expect((await launch())?.textContent).toBe("宁姆格福 · 相关支线步骤 →");
  api.questPlaces.mockRejectedValueOnce(new Error("offline"));
  expect(await launch()).toBeNull();
  expect(form.querySelector("input")?.value).toBe("keep");
  api.questPlaces.mockImplementationOnce(async () => {
    api.datasetId = "convergence";
    return { ...page, items: [visit] };
  });
  expect(await launch()).toBeNull();
  api.datasetId = "eldenring";
  const pending = run(place);
  controller.abort();
  expect(await pending).toBeUndefined();
  expect(api.questPlaces).toHaveBeenCalledTimes(3);
});

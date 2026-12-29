import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import {
  matchesCollectionAcquisitions, matchesCollections, matchesQuestChoiceTopic, matchesRemembranceTopic, matchesWikiTopics,
  type QuestChoiceStage, type QuestChoiceTopic, type RemembranceTopic, type WikiTopics,
} from "./wiki-topics";

const dataset = "eldenring", build = "detail-test";
const edition = { dataset_id: dataset, build_id: build } as const;
const active = { availability: "available", total: 1, article_total: 1, relation_total: 1 } as const;
const unavailable = { availability: "no_data", total: 0, article_total: 0, relation_total: 0 };
const material = { entity_id: "er:goods:11", currency: null, quantity: 1 };
const runes = { entity_id: null, currency: "runes", quantity: 100 } as const;
const offer = {
  member_id: "er:weapon:42", acquisition_id: "p10-shop:101900:er:weapon:42", requirements: [material, runes],
};
const reward = {
  entity_id: "er:weapon:40", name: "奖励", name_en: "Reward", scope: "unknown" as const,
  entity_type: "weapon" as const, acquisitions: [offer],
};
const group = {
  entity_id: material.entity_id, name: "材料", name_en: null, scope: "dlc" as const,
  pending_custom_rewards: 1, rewards: [reward],
};
const remembrances = { ...active, id: "remembrances" } as const;
const trades = { ...edition, ...remembrances, items: [group] } satisfies RemembranceTopic;
const actor = { entity_id: "er:npc:1", member_id: "er:npc:2", name: "角色", name_en: null };
const stage = (order: number): QuestChoiceStage => ({
  stage_id: "er:quest:test:stage:" + order, display_order: order, title_zh: "步骤", title_en: null,
  recap_zh: "说明", recap_en: null, next_zh: null, next_en: null, warning_zh: "预警", warning_en: null,
  evidence_level: "guide", script_verification_status: "unverified",
});
const edge = {
  transition_id: "er:quest-transition:test:1", kind: "failure" as const, label_zh: "错过", label_en: null,
  evidence_level: "reviewed_derivation" as const, target: stage(2),
};
const fork = {
  quest_id: "er:quest:test", quest_name: "支线", quest_name_en: null, scope: "base_game" as const,
  characters: [actor], source: stage(1), choices: [edge],
};
const questChoices = { ...active, id: "quest-choices" } as const;
const choices = { ...edition, ...questChoices, items: [fork] } satisfies QuestChoiceTopic;
const overview = { ...edition, items: [remembrances, questChoices] } satisfies WikiTopics;

it("reads public collections only from the editorial route and rejects other editions or private fields", async () => {
  const ch = { label: "分组", label_en: "Group", blurb: "引读", blurb_en: "Intro", entries: ["er:goods:5"] };
  const card = { slug: "stars", title: "星", title_en: "Stars", lead: "夜", lead_en: "Night", target: 0, chapters: [ch] };
  const library = { ...edition, items: [card] };
  const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json(library));
  const api = new ApiClient({ fetcher });
  const read = () => api.wikiCollections(undefined, build, true);
  expect(await read()).toEqual(library);
  for (const data of [
    { ...library, build_id: "old" }, { ...library, dataset_id: "convergence" }, { ...library, items: [] },
    { ...library, items: [{ ...card, records: [] }] },
    { ...library, items: [{ ...card, chapters: [{ ...ch, source_refs: [] }] }] },
  ]) {
    fetcher.mockResolvedValueOnce(Response.json(data));
    await expect(read()).rejects.toMatchObject({ kind: "invalid-response" });
  }
  fetcher.mockResolvedValueOnce(new Response(null, { status: 404 }));
  await expect(read()).rejects.toMatchObject({ status: 404 });
  const pending = read();
  api.setDataset("convergence");
  await expect(pending).rejects.toMatchObject({ kind: "timeout" });
  expect(fetcher.mock.calls.at(-1)?.[1]?.signal?.reason).toBe("dataset_changed");
  for (const [url, init] of fetcher.mock.calls) {
    expect(url).toBe("/v1/reading/collections");
    expect(init?.cache).toBe("no-store");
  }
});

describe("local topic responses", () => {
  it("validates the bilingual reading order, article identity and precise collection count", async () => {
    const ch = { label: "星", label_en: "Stars", blurb: "群星", blurb_en: "The stars", entries: ["er:goods:5"] };
    const item = { slug: "night-sky", title: "夜", title_en: "Night", lead: "夜空", lead_en: "Night sky", target: 1, chapters: [ch] };
    const library = { ...edition, items: [item] };
    const fetcher = vi.fn().mockImplementation(() => Promise.resolve(Response.json(library)));
    const api = new ApiClient({ fetcher });
    expect(await api.wikiCollections(undefined, build)).toEqual(library);
    expect(fetcher).toHaveBeenCalledWith("/v1/topics/collections", expect.objectContaining({ cache: "no-store" }));
    await expect(api.wikiCollections(undefined, "new")).rejects.toMatchObject({ kind: "invalid-response" });
    expect(matchesCollections(library, "convergence")).toBe(false);
    expect(matchesCollections({ ...edition, items: [item, item] }, dataset)).toBe(false);
    expect(matchesCollections({ ...edition, items: [] }, dataset)).toBe(true);
    for (const patch of [
      { slug: "../sets" }, { target: 2 }, { target: -1 }, { target: "0" }, { title_en: "" },
      { chapters: [] }, { chapters: [ch, ch], target: 0 }, { path: "ignored" }, { lead: "<a>" },
      { chapters: [{ ...ch, entries: ["unknown"] }] }, { chapters: [{ ...ch, source: "private" }] },
    ]) expect(matchesCollections({ ...edition, items: [{ ...item, ...patch }] }, dataset)).toBe(false);
  });

  it.each(["reading", "topics"])("asks for matching article backlinks in %s, including an empty result", async endpoint => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({ ...edition, items: [] }));
    const api = new ApiClient({ fetcher });
    expect((await api.wikiCollections(undefined, build, endpoint === "reading", "er:goods:7")).items).toEqual([]);
    expect(fetcher).toHaveBeenCalledWith(`/v1/${endpoint}/collections?article=er%3Agoods%3A7`,
      expect.objectContaining({ cache: "no-store" }));
  });

  it("limits a collection's batch of acquisition clues to its ordered members and current edition", async () => {
    const entries = ["er:weapon:1", "er:weapon:2"];
    const ch = { label: "龙", label_en: "Dragon", blurb: "龙剑", blurb_en: "Dragon swords", entries };
    const series = { slug: "dragon-swords", title: "剑", title_en: "Swords", lead: "龙", lead_en: "Dragon", target: 2, chapters: [ch] };
    const record = { acquisition_type: "boss_reward", acquisition_id: "er-ap:7:9:er:weapon:1", region: "Altus", region_zh: "亚坛高原" };
    const item = { entity_id: entries[0], records: [record] };
    const missing = { entity_id: entries[1], records: [] };
    const page = { ...edition, slug: series.slug, items: [item, missing] };
    const fetcher = vi.fn().mockImplementation(() => Promise.resolve(Response.json(page)));
    const api = new ApiClient({ fetcher });
    expect(await api.collectionAcquisitions(series, build)).toEqual(page);
    expect(fetcher).toHaveBeenCalledWith("/v1/topics/collections/dragon-swords/acquisitions",
      expect.objectContaining({ cache: "no-store" }));
    await expect(api.collectionAcquisitions({ ...series, target: 0 }, build)).rejects.toMatchObject({ kind: "invalid-response" });
    const style = { ...series, target: 0, slug: "shield-offense" };
    const routes = { ...page, slug: style.slug };
    expect(matchesCollectionAcquisitions(routes, dataset, build, style)).toBe(true);
    expect(matchesCollectionAcquisitions({ ...routes, items: [item] }, dataset, build, style)).toBe(false);
    expect(matchesCollectionAcquisitions({ ...routes, items: [missing, item] }, dataset, build, style)).toBe(false);
    expect(matchesCollectionAcquisitions(routes, dataset, build, { ...style, target: 1 })).toBe(false);
    expect(matchesCollectionAcquisitions(routes, dataset, build + "a", style)).toBe(false);
    const recipe = { ...record, acquisition_type: "crafting", acquisition_id: "p10-crafting:er:recipe:123" };
    for (const slug of [style.slug, "godskin-black-flame"]) {
      const valid = (records: typeof recipe[]) => matchesCollectionAcquisitions({
        ...routes, slug, items: [{ ...item, records }, missing],
      }, dataset, build, { ...style, slug });
      expect(valid([recipe])).toBe(true);
      expect(valid([recipe, recipe])).toBe(false);
      expect(valid([{ ...recipe, acquisition_type: "pickup" }])).toBe(false);
      expect(valid([{ ...recipe, acquisition_id: recipe.acquisition_id + "a" }])).toBe(false);
    }
    expect(matchesCollectionAcquisitions({ ...page, items: [{ ...item, records: [recipe] }, missing] },
      dataset, build, series)).toBe(false);
    await expect(api.collectionAcquisitions({ ...series, slug: "../other" }, build)).rejects.toMatchObject({ kind: "invalid-response" });
    expect(fetcher).toHaveBeenCalledTimes(1);
    for (const patch of [
      { build_id: "older" }, { dataset_id: "convergence" }, { slug: "other" }, { items: [item] },
      { items: [missing, item] }, { items: [item, item] }, { items: [{ ...item, records: [record, record] }, missing] },
      ...[{ acquisition_id: "er-ap:7:9:er:weapon:2" }, { acquisition_id: "../er:weapon:1" },
        { acquisition_type: "raw/record" }, { region: 4 }, { raw: "private" }].map(value =>
        ({ items: [{ ...item, records: [{ ...record, ...value }] }, missing] })),
    ]) expect(matchesCollectionAcquisitions({ ...page, ...patch }, dataset, build, series)).toBe(false);
  });

  it("reads each full topic in a single request and carries the index edition into validation", async () => {
    const fetcher = vi.fn().mockResolvedValueOnce(Response.json(overview))
      .mockResolvedValueOnce(Response.json(trades)).mockResolvedValueOnce(Response.json(choices))
      .mockResolvedValueOnce(Response.json(choices));
    const client = new ApiClient({ fetcher });
    const signal = new AbortController().signal;
    const index = await client.wikiTopics(signal);
    expect(index).toEqual(overview);
    await expect(client.readTopic("remembrances", index.build_id, signal)).resolves.toEqual(trades);
    await expect(client.readTopic("quest-choices", index.build_id, signal)).resolves.toEqual(choices);
    expect(fetcher.mock.calls.map(call => call[0])).toEqual([
      "/v1/topics", "/v1/topics/remembrances", "/v1/topics/quest-choices",
    ]);
    expect(fetcher.mock.calls.every(call => call[1].cache === "no-store")).toBe(true);
    await expect(client.readTopic("quest-choices", "other-build")).rejects.toMatchObject({ kind: "invalid-response" });
  });

  it("rejects missing, duplicated, miscounted, cross-library or expanded index cards", () => {
    const match = (value: unknown) => matchesWikiTopics(value, dataset);
    expect(match(overview)).toBe(true);
    expect(matchesWikiTopics(overview, "convergence")).toBe(false);
    expect(matchesWikiTopics(overview, dataset, "other")).toBe(false);
    for (const patch of [
      { dataset_id: "other" }, { build_id: "" }, { items: [remembrances] }, { items: [remembrances, remembrances] },
      { items: [trades, questChoices] }, { items: [{ ...remembrances, article_total: 2 }, questChoices] },
      { items: [remembrances, { ...questChoices, availability: "empty" }] }, { source_refs: [] },
    ]) expect(match({ ...overview, ...patch })).toBe(false);
    for (const availability of ["empty", "no_data"]) {
      const state = { ...unavailable, availability };
      expect(match({ ...overview, items: [remembrances, { ...questChoices, ...state }] })).toBe(true);
      expect(matchesQuestChoiceTopic({ ...choices, ...state, items: [] }, dataset, build)).toBe(true);
      expect(matchesRemembranceTopic({ ...trades, ...state, items: [] }, dataset, build)).toBe(true);
    }
  });

  it("keeps every acquisition under one folded reward and counts pending combinations separately", () => {
    const second = { member_id: "er:weapon:43", acquisition_id: "p10-shop:101901:er:weapon:43", requirements: [material] };
    const folded = { ...reward, acquisitions: [offer, second] };
    const match = (data: unknown) => matchesRemembranceTopic(data, dataset, build);
    expect(match({ ...trades, items: [{ ...group, rewards: [folded] }] })).toBe(true);
    const reusedSlot = { ...second, acquisition_id: "p10-shop:101900:er:weapon:43" };
    const duplicate = { ...reward, acquisitions: [offer, reusedSlot] };
    expect(match({ ...trades, items: [{ ...group, rewards: [duplicate] }] })).toBe(false);
    const extra = { ...material, entity_id: "er:goods:12" };
    const shared = { ...reward, acquisitions: [{ ...second, requirements: [extra] }] };
    const another = { ...group, entity_id: extra.entity_id, rewards: [shared], pending_custom_rewards: 0 };
    const two = { ...trades, total: 2, relation_total: 2, items: [group, another] };
    expect(match(two)).toBe(true);
    expect(match({ ...two, items: [group, { ...another, rewards: [{ ...shared, scope: "base" }] }] })).toBe(false);
    for (const patch of [
      { build_id: "other" }, { relation_total: 2 }, { article_total: 2 }, { availability: "no_data" },
      { items: [{ ...group, pending_custom_rewards: -1 }] }, { items: [{ ...group, pending_custom_rewards: null }] },
      { items: [{ ...group, scope: "base_game" }] }, { items: [{ ...group, rewards: [reward, reward] }] },
      { items: [{ ...group, rewards: [{ ...reward, entity_type: "sorcery" }] }] },
      { items: [{ ...group, rewards: [{ ...reward, name: "file:///local" }] }] },
      { total: 2, relation_total: 2, items: [group, group] },
    ]) expect(match({ ...trades, ...patch })).toBe(false);
    for (const patch of [
      { member_id: "er:weapon:41" }, { acquisition_id: "p10-shop:9000000:er:weapon:42" }, { requirements: [] },
      { requirements: [runes] }, { requirements: [material, material] }, { requirements: [material, runes, runes] },
      { requirements: [{ ...material, quantity: 0 }] }, { requirements: [material, { ...runes, quantity: 2.5 }] },
      { requirements: [{ ...material, currency: "runes" }] }, { requirements: [{ ...material, entity_id: "er:goods:12" }] },
      { requirements: [material, { ...runes, currency: "gold" }] }, { source_record_id: "raw" },
    ]) {
      const invalid = { ...reward, acquisitions: [{ ...offer, ...patch }] };
      expect(match({ ...trades, items: [{ ...group, rewards: [invalid] }] })).toBe(false);
    }
  });

  it("distinguishes exact character members from main articles and keeps consistent shared steps", () => {
    const next = { ...edge, transition_id: "er:quest-transition:test:2", kind: "exclusive", target: stage(3) };
    const later = { ...fork, source: stage(2), choices: [next] };
    const match = (value: unknown) => matchesQuestChoiceTopic(value, dataset, build);
    const two = { ...choices, total: 2, relation_total: 2, items: [fork, later] };
    expect(match(two)).toBe(true);
    for (const patch of [
      { source: stage(1) }, { source: { ...stage(2), title_zh: "冲突" } }, { scope: "dlc" },
      { choices: [{ ...next, transition_id: edge.transition_id }] }, { characters: [{ ...actor, name: "冲突" }] },
      { characters: [{ ...actor, entity_id: "er:npc:3" }] },
    ]) expect(match({ ...two, items: [fork, { ...later, ...patch }] })).toBe(false);
    for (const patch of [
      { characters: [] }, { characters: [{ ...actor, member_id: null }] }, { characters: [actor, actor] },
      { characters: [{ ...actor, member_id: "er:goods:11" }] }, { source: { ...stage(1), title_zh: null } },
      { source: { ...stage(1), stage_id: "er:quest:other:stage:1" } }, { source: { ...stage(1), warning_en: "/private" } },
      { source: { ...stage(1), script_verification_status: "assumed" } }, { choices: [] },
    ]) expect(match({ ...choices, items: [{ ...fork, ...patch }] })).toBe(false);
    for (const patch of [
      { kind: "normal" }, { label_en: "<img>" }, { evidence_level: "unknown" }, { target: stage(1) },
      { target: { ...stage(2), stage_id: "er:quest:other:stage:2" } }, { target: { ...stage(2), field_evidence: [] } },
    ]) expect(match({ ...choices, items: [{ ...fork, choices: [{ ...edge, ...patch }] }] })).toBe(false);
  });
});

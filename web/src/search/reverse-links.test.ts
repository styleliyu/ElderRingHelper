import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { EnchantableWeapons } from "../api/enchantable-weapons";
import { fixtureEntryDetail } from "../api/fixtures";
import { itemTypes, type MapRoutes, type RouteClue } from "../api/map-routes";
import type { ProvidedItem, ProvidedItems } from "../api/provided-items";
import type { CraftingResponse, DatasetCapabilities, DatasetChoice, EntryDetailResponse, QuestRewards } from "../api/types";
import type { RemembranceTopic } from "../api/wiki-topics";
import { rememberMention } from "../entry-detail/mounted-mentions";
import { questStageAnchor } from "../entry-detail/quest-text";
import { setLocale } from "../i18n";
import { entryHash, topicHash } from "../router";
import { canLookupInLibrary, confirmObject, createIconLookup, entryLookupButton, objectLookupButton } from "./icon-lookup";
import { canLookupTarget } from "./reverse-links";

const owner = "eldenring", build = "detail-test";
const material = "er:goods:1234", product = "er:goods:5678", place = "er:place:100", actor = "er:npc:202";
const base = { dataset_id: owner, build_id: build, availability: "available" } as const;
const controllers: AbortController[] = [];

function detail(id = material, type = "material") {
  const data = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  data.entry = { ...data.entry, entity_id: id, entity_type: type, name_zh: "测试", name_en: "Example" };
  data.build_id = build;
  data.sections = [];
  data.links.crafting = null;
  return data;
}

function setup(caps: DatasetCapabilities, datasetId = owner) {
  const book: DatasetChoice = { id: datasetId, label: "样例", available: true, capabilities: caps };
  const api = new ApiClient({ datasetId, mode: "fixture" });
  const controller = new AbortController();
  controllers.push(controller);
  const open = (data: EntryDetailResponse) => {
    const button = entryLookupButton(api, book, data, controller.signal)!;
    document.body.append(button);
    button.click();
    return document.querySelector<HTMLElement>(".icon-lookup__result")!;
  };
  return { api, book, open, controller };
}

function map(row: Partial<RouteClue> = {}): MapRoutes {
  return {
    ...base, total: 1, article_total: 1, methods: { pickup: 1 }, regions: [], next_cursor: null,
    marker_status: "no_verified_positions", entity_types: { material: 1 }, scopes: { base: 1 },
    items: [{ route_id: "a".repeat(64), entity_id: material, member_id: null, evidence_scope: "article",
      name: "测试果实", name_en: "Test fruit", method: "pickup", entity_type: "material", scope: "base",
      source_kind: "place_link", acquisition_id: null, location: "Cave", location_zh: "洞窟", place_id: place,
      region_id: null, region: null, region_zh: null, region_status: "missing", source_entity_id: null,
      precision: "place", has_conditions: null, ...row }],
  };
}

function rewards(): QuestRewards {
  return { ...base, entity_id: material, total: 1, mentions: [], items: [{
    character_id: actor, character_name: "药师", character_name_en: "Herbalist",
    quest_id: "er:quest:sample", quest_name: "采集", quest_name_en: "Gathering",
    stage_id: "er:quest:sample:stage:s2", display_order: 2, title_zh: "领取", title_en: "Collect",
    script_verification_status: "conflicted", evidence_level: "guide", reward_id: material, amount: 2, has_warning: true,
    branches: [{ stage_id: "er:quest:sample:stage:s1", kind: "exclusive", label_zh: "帮助", label_en: "Help", evidence_level: "guide" }],
  }] };
}

function provided(start: number, size: number): ProvidedItems {
  const items = Array.from({ length: size }, (_, offset): ProvidedItem => {
    const i = start + offset;
    return { entity_id: "er:goods:" + i, entity_type: "material", name: "物品 " + i, name_en: "Item " + i,
      acquisitions: [{ acquisition_id: "lot:" + i, source_member_id: actor, member_id: "er:goods:" + (i + 10),
        method: "enemy_drop", location: null, location_zh: null, has_conditions: true }] };
  });
  return { ...base, entity_id: actor, total: 5, record_total: 5, methods: { enemy_drop: 5 }, next_cursor: start ? null : "next", items };
}

function crafting(): CraftingResponse {
  return { ...base, schema_version: "crafting-links-v1", profile: "local-full", entity_id: material, direction: "both",
    status: "ok", relationship_state: "available", links: [{
      relation_id: "relation", recipe_id: "recipe", relation_type: "crafts_into", direction: "outputs",
      source_entity_id: material, target_entity_id: product, material_entity_id: material, product_entity_id: product,
      product_name_zh: "干果", product_name_en: "Dried fruit", quantity: 2, output_quantity: 1, game_version: "test",
      unlock_status: "mapped", unlock_entity_id: "er:goods:900", source_refs: [],
    }], total_links: 1, limit: 4, is_truncated: false, note: "" };
}

function topic(): RemembranceTopic {
  const reward = (id: string, name: string) => ({
    entity_id: id, name, name_en: null, entity_type: "item" as const, scope: "base" as const,
    acquisitions: [{ member_id: id, acquisition_id: "lot:" + id, requirements: [
      { entity_id: "er:goods:900", quantity: 1, currency: null },
      { entity_id: null, quantity: 500, currency: "runes" as const },
    ] }],
  });
  return { ...base, id: "remembrances", total: 1, article_total: 3, relation_total: 2,
    items: [{ entity_id: "er:goods:900", name: "例子追忆", name_en: "Test", pending_custom_rewards: 0, scope: "base",
      rewards: [reward(material, "奖品一"), reward(product, "奖品二")] }] };
}

function hashes(root: HTMLElement) {
  return [...root.querySelectorAll<HTMLAnchorElement>("a")].map(a => a.hash);
}

function relatedRows(root: HTMLElement, title: string, coverage?: string) {
  const group = [...root.querySelectorAll<HTMLElement>(".icon-lookup__related")]
    .find(section => section.dataset.relation === title);
  expect(group?.querySelector("strong")?.textContent).toBe(coverage ? title + " · " + coverage : title);
  return group?.querySelectorAll("ul > li");
}

afterEach(() => {
  for (const controller of controllers.splice(0)) controller.abort();
  document.body.replaceChildren();
  setLocale("zh", false);
  vi.restoreAllMocks();
});

describe("reverse references across entry types", () => {
  it.each(["mounted", "wrong build", "dismissed"])("waits for the actual article links without replaying their request (%s)", async state => {
    const { api, book, controller } = setup({ detail: true, entry_links: true });
    vi.spyOn(api, "localReader").mockReturnValue(api);
    const outgoing = { id: product, text: "制作物", language: "zh", start: 0 } as const;
    const read = vi.spyOn(api, "readingMentions").mockResolvedValue({
      ...base, entity_id: material, outgoing: [outgoing], incoming: { items: [], next_cursor: null, total: 0 },
    });
    let release!: () => void;
    const pending = new Promise<void>(done => { release = done; });
    const article = document.createElement("article");
    const open = entryLookupButton(api, book, detail(), controller.signal, article, pending)!;
    const body = document.createElement("p");
    article.append(open, body);
    document.body.append(article);
    open.click();
    const result = document.querySelector<HTMLElement>(".icon-lookup__result")!;
    await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
    expect(result.textContent).toContain("正在核对关联");
    expect(result.querySelector(".icon-lookup__header a")).toBeNull();
    if (state === "dismissed") document.querySelector("dialog")!.dispatchEvent(new Event("cancel"));
    const pair = document.createElement("span");
    const link = document.createElement("a");
    link.textContent = outgoing.text;
    link.className = "reading-mention";
    link.href = entryHash(product);
    pair.append(link);
    body.append(pair);
    rememberMention(link, pair, {
      article, dataset: owner, build: state === "wrong build" ? "old" : build, entityId: material,
      locale: "zh", signal: controller.signal,
    }, body, outgoing.text, outgoing);
    release();
    if (state === "dismissed") {
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(document.querySelector("dialog")).toBeNull();
      expect(document.activeElement).toBe(open);
    } else {
      await vi.waitFor(() => expect(result.textContent).not.toContain("正在核对关联"));
    }
    expect(result.querySelector(".icon-lookup__group a")?.getAttribute("href")).toBe(state === "mounted" ? entryHash(product) : undefined);
    expect(read).toHaveBeenCalledOnce();
  });

  it.each(itemTypes)("allows a known %s and a confirmed screenshot without requiring skill links", type => {
    const { api, book, controller } = setup({ map_routes: true });
    expect(canLookupInLibrary(book)).toBe(true);
    expect(entryLookupButton(api, book, detail(material, type), controller.signal)).not.toBeNull();
    const choose = vi.fn();
    const check = confirmObject({ owner, id: material, type, name: "样例", build }, choose)!;
    expect(choose).not.toHaveBeenCalled();
    check.click();
    expect(choose).toHaveBeenCalledOnce();
  });

  it("limits optional endpoints to a matching library, edition, visible detail and supported type", () => {
    const { book, api, controller } = setup({ map_routes: true, provided_items: true });
    for (const type of ["character", "npc", "boss", "creature", "location"]) expect(canLookupTarget(book, type)).toBe(true);
    expect(canLookupInLibrary({ ...book, available: false })).toBe(false);
    expect(canLookupInLibrary({ ...book, capabilities: { detail: false, entry_links: true } })).toBe(false);
    expect(canLookupTarget({ ...book, id: "convergence" }, "location")).toBe(false);
    expect(canLookupTarget({ ...book, capabilities: { quest_rewards: true } }, "ammo")).toBe(false);
    const hidden = detail();
    hidden.entry.availability = "restricted";
    expect(entryLookupButton(api, book, hidden, controller.signal)).toBeNull();
  });

  it.each([
    ["er:weapon:3150000", "weapon", "acquisition", "no_data"],
    ["er:weapon:9060000", "weapon", "overview", "restricted_by_profile"],
    ["er:npc:121600", "character", "questline", "restricted"],
  ] as const)("does not offer an empty lookup on a catalog page for %s", (id, type, kind, availability) => {
    const { api, book, controller } = setup({ detail: true, reading_collections: true });
    const data = detail(id, type);
    data.catalog_navigation = { filters: [{ facet: "types", value: type }], peers: [] };
    data.sections = [{ ...fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!, kind, availability,
      data: { records: [{ acquisition_type: "merchant", source_entity_id: actor }] } }];
    const reload = vi.spyOn(api, "entryDetail"), summaries = vi.spyOn(api, "entrySummaries");
    expect(canLookupTarget(book, type)).toBe(true);
    expect(entryLookupButton(api, book, data, controller.signal)).toBeNull();
    expect(reload).not.toHaveBeenCalled();
    expect(summaries).not.toHaveBeenCalled();
  });

  it("enables the entry action for an acquisition, drop or recipe alone and defers reads until clicked", async () => {
    const { api, book, controller } = setup({ detail: true });
    const input = detail();
    const names = vi.spyOn(api, "entrySummaries"), recipes = vi.spyOn(api, "crafting").mockResolvedValue(crafting());
    const button = () => entryLookupButton(api, book, input, controller.signal);
    const common = fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!;
    input.sections = [{ ...common, kind: "acquisition", data: { records: [{ acquisition_type: "unknown" }] } }];
    expect(button()).toBeNull();
    input.sections = [{ ...common, kind: "acquisition", availability: "partial",
      data: { records: [{ acquisition_type: "merchant", source_entity_id: actor }] } }];
    expect(button()).not.toBeNull();
    input.sections = [{ ...common, kind: "drops", data: { direction: "item_to_creatures",
      entities: [{ entity_id: actor, entity_type: "creature", name_zh: "怪物" }] } }];
    expect(button()).not.toBeNull();
    input.sections = [];
    input.links.crafting = "/v1/entries/example/crafting";
    const trigger = button()!;
    document.body.append(trigger);
    expect(names).not.toHaveBeenCalled();
    expect(recipes).not.toHaveBeenCalled();
    trigger.click();
    await vi.waitFor(() => expect(document.body.textContent).toContain("干果"));
    expect(recipes).toHaveBeenCalledOnce();
  });

  it.each(["age-of-night-guide", "golden-age-guide", "erte-guide"])(
    "allows reverse lookup for %s only when its full guide is readable", dataset => {
      const { book, api, controller } = setup({ detail: true, entry_links: true, icon_search: true }, dataset);
      const data = detail(`er:weapon:${dataset}-example`, "weapon");
      expect(entryLookupButton(api, book, data, controller.signal)).toBeNull();
      data.mod_item = { facts: [], sources: [], summary_zh: "林中拾取", summary_en: "Found in the woods",
        acquisition_types: ["pickup"], acquisition_evidence: [
          { method: "pickup", evidence_zh: "林中拾取", evidence_en: "Found in the woods" },
        ] };
      const catalog = { ...book, capabilities: { ...book.capabilities, catalog_names_only: true } };
      expect(canLookupInLibrary(catalog)).toBe(false);
      expect(canLookupTarget(catalog, "weapon")).toBe(false);
      expect(entryLookupButton(api, catalog, data, controller.signal)).toBeNull();
      expect(canLookupInLibrary(book)).toBe(true);
      expect(canLookupTarget(book, "weapon")).toBe(true);
      expect(entryLookupButton(api, book, data, controller.signal)).not.toBeNull();
    },
  );

  it("uses the selected home candidate and links directly to the place, route, step and risky branch in English", async () => {
    setLocale("en", false);
    const { api, book, controller } = setup({ map_routes: true, quest_rewards: true, provided_items: true, wiki_topics: true });
    const names = vi.spyOn(api, "suggestions").mockResolvedValue({
      items: [{ dataset: owner, id: material, name: "果实", name_en: "Fruit", type: "material" }], unavailable: [],
    });
    const load = vi.spyOn(api, "entryDetail").mockResolvedValue(detail());
    const routes = vi.spyOn(api, "mapPage").mockResolvedValue(map());
    const steps = vi.spyOn(api, "questRewards").mockResolvedValue(rewards());
    const providers = vi.spyOn(api, "providedItems"), topics = vi.spyOn(api, "readTopic");
    const home = objectLookupButton(api, [book, { ...book, id: "convergence" }], controller.signal);
    document.body.append(home);
    home.click();
    const input = document.querySelector("input")!;
    input.value = "fruit";
    document.querySelector<HTMLButtonElement>(".icon-lookup__line button")!.click();
    await vi.waitFor(() => expect(document.querySelector(".icon-lookup__option button")).not.toBeNull());
    expect(names).toHaveBeenCalledOnce();
    expect(load).not.toHaveBeenCalled();
    document.querySelector<HTMLButtonElement>(".icon-lookup__option button")!.click();
    const result = document.querySelector<HTMLElement>(".icon-lookup__result")!;
    await vi.waitFor(() => expect(result.textContent).toContain("Gathering · Step 2 · Collect"));
    expect(relatedRows(result, "Quest clues")).toHaveLength(1);
    expect(result.textContent).toContain("Exclusive choice");
    expect(result.textContent).toContain("Sources disagree");
    expect(result.textContent).toContain("Cave");
    expect(steps).toHaveBeenCalledWith(material, build, expect.any(AbortSignal));
    expect(providers).not.toHaveBeenCalled();
    expect(topics).not.toHaveBeenCalled();
    expect(routes.mock.calls[0]?.[1].toString()).toBe(new URLSearchParams({ entity_id: material, limit: "4" }).toString());
    expect(hashes(result)).toEqual(expect.arrayContaining([
      entryHash(place), "#/map?route_id=" + "a".repeat(64), "#/map?" + new URLSearchParams({ entity_id: material }),
      ...["s1", "s2"].map(step => entryHash(actor) + "?anchor=" + encodeURIComponent(questStageAnchor("er:quest:sample:stage:" + step))),
    ]));
    for (const link of result.querySelectorAll("a")) {
      expect(new URL(link.href).searchParams.get("datasets")).toBe("eldenring,convergence");
      expect(new URL(link.href).searchParams.get("lang")).toBe("en");
    }
  });

  it("keeps direct place links separate from the grace index when both are available", async () => {
    const { api, open } = setup({ map_routes: true, quest_rewards: true });
    const routes = vi.spyOn(api, "mapPage").mockResolvedValue({ ...map(), article_total: 9, total: 27, next_cursor: "next" });
    const steps = vi.spyOn(api, "questRewards");
    const result = open(detail(place, "location"));
    await vi.waitFor(() => expect(result.textContent).toContain("测试果实"));
    expect(relatedRows(result, "此地物品", "列出 1 / 9")).toHaveLength(1);
    expect(hashes(result)).toContain(entryHash(material));
    expect(hashes(result)).toContain("#/map?route_id=" + "a".repeat(64));
    expect(hashes(result)).toContain("#/map?" + new URLSearchParams({ place_id: place }));
    expect(routes.mock.calls.map(([type]) => type)).toEqual(["routes", "graces"]);
    expect(routes.mock.calls[0]?.[1].get("place_id")).toBe(place);
    expect(routes.mock.calls[0]?.[1].get("group_by")).toBe("article");
    expect(steps).not.toHaveBeenCalled();
  });

  it("shows nearest distinct items at a verified grace and links to the matching acquisition", async () => {
    const { api, open } = setup({ map_routes: true });
    const ref = { id: "a".repeat(64), name: "测试", name_en: null, identity: "entity", entity_id: place } as const;
    const nearby = map({
      member_id: material, source_kind: "acquisition", acquisition_id: "reward:2", evidence_scope: "member",
      grace_refs: [{ ...ref, source: "nearest_grace", distances_m: [53, 12] }],
    });
    const mapPage = vi.spyOn(api, "mapPage").mockResolvedValueOnce({ ...map(), availability: "empty", items: [], total: 0 })
      .mockResolvedValueOnce({
        ...map(), route_total: 3, items: [{
          ...ref, total: 3, article_total: 1, distance_min_m: 12, distance_max_m: 53, distance_total: 3,
          methods: { pickup: 3 }, scopes: { base: 3 }, entity_types: { material: 3 },
        }],
      })
      .mockResolvedValueOnce({ ...nearby, total: 3, article_route_totals: { [material]: 3 } });
    const result = open(detail(place, "location"));
    await vi.waitFor(() => expect(relatedRows(result, "赐福附近的物品")).toHaveLength(1));
    expect(result.textContent).toContain("最近直线约 12 米");
    expect(mapPage.mock.calls[2]?.[1].get("group_by")).toBe("article");
    expect(hashes(result)).toContain("#/map?grace_id=" + ref.id);
    expect(hashes(result)).toContain(entryHash(material) + "?anchor=section-acquisition&record=reward%3A2&edition=detail-test");
  });

  it("keeps evidenced quest locations separate from mentions and links to the actual character member", async () => {
    const { api, open } = setup({ quest_places: true });
    const stage = {
      location_id: place, quest_id: "er:quest:coast", quest_name: "海岸", quest_name_en: "Coast",
      scope: "base_game", stage_id: "er:quest:coast:stage:s99", display_order: 3,
      title_zh: "交付", title_en: "Delivery", script_verification_status: "unverified", has_warning: true,
      characters: [{ entity_id: actor, member_id: "er:npc:207", name: "药师", name_en: "Healer" }],
    } as const;
    const query = vi.spyOn(api, "questPlaces").mockResolvedValue({
      ...base, entity_id: place, total: 2, items: [
        { ...stage, characters: [...stage.characters], relation: "stage_location", evidence_level: "reviewed_derivation", mention_languages: [] },
        { ...stage, characters: [...stage.characters], relation: "text_mention", evidence_level: "guide", mention_languages: ["zh"],
          stage_id: "er:quest:coast:stage:s1", display_order: 1, title_zh: "远眺" },
      ],
    });
    const result = open(detail(place, "location"));
    await vi.waitFor(() => expect(relatedRows(result, "地点关联步骤")).toHaveLength(1));
    expect(relatedRows(result, "支线中提到此地")).toHaveLength(1);
    expect(result.textContent).toContain("中文正文");
    expect(result.textContent).toContain("第 3 步 · 交付");
    expect(result.textContent).toContain("有注意事项");
    expect(hashes(result)).toContain(entryHash("er:npc:207") + "?anchor=" + encodeURIComponent(questStageAnchor(stage.stage_id)));
    expect(query).toHaveBeenCalledWith(place, build, expect.any(AbortSignal));
  });

  it("keeps item mentions navigable when no award has been verified", async () => {
    const { api, open } = setup({ quest_rewards: true });
    const stage = "er:quest:coast:stage:s7";
    vi.spyOn(api, "questRewards").mockResolvedValue({
      ...base, entity_id: material, availability: "empty", total: 0, items: [], mentions: [{
        item_id: material, quest_id: "er:quest:coast", quest_name: "海岸", quest_name_en: "Coast",
        scope: "base_game", stage_id: stage, display_order: 7, title_zh: "交付", title_en: "Delivery",
        script_verification_status: "unverified", has_warning: false, evidence_level: "guide",
        relation: "text_mention", mention_languages: ["en"], mention_fields: ["recap"],
        characters: [{ entity_id: actor, member_id: "er:npc:207", name: "药师", name_en: "Healer" }],
      }],
    });
    const result = open(detail());
    await vi.waitFor(() => expect(relatedRows(result, "提到此物品的支线")).toHaveLength(1));
    expect(result.textContent).toContain("英文正文");
    expect(result.textContent).not.toMatch(/支线获取线索|支线奖励来源/);
    expect(hashes(result)).toContain(entryHash("er:npc:207") + "?anchor=" + encodeURIComponent(questStageAnchor(stage)));
  });

  it("opens a matching weapon configuration from a spell and offers the full list on that spell", async () => {
    const { api, open } = setup({ detail: true, weapon_matrix: true });
    const id = "er:goods:4460";
    const input = detail(id, "sorcery");
    Object.assign(input, { profile: "local-full", status: "found", schema_version: "entry-detail-v1" });
    Object.assign(input.entry, { detail_kind: "sorcery", availability: "available", is_dlc: false });
    const page: EnchantableWeapons = {
      ...base, entity_id: id, game_version: "1.17.1", context: "shared", upgrade_level: 0, hand: "right",
      source_revision: "sha256:" + "a".repeat(64), total: 1, affinities: ["heavy"], weapon_types: [5], next_cursor: null,
      items: [{ entity_id: "er:weapon:3000100", member_id: "er:weapon:3000100", entity_type: "weapon",
        name: "混种大剑", name_en: "Bastard Sword", weapon_type: 5, affinities: ["heavy"] }],
    };
    const query = vi.spyOn(api, "enchantableWeapons").mockResolvedValue(page);
    const result = open(input);
    await vi.waitFor(() => expect(relatedRows(result, "可附魔武器")).toHaveLength(1));
    expect(result.textContent).toContain("厚重 +0 · 右手武器");
    expect(hashes(result)).toContain(entryHash(id) + "?anchor=section-enchantable-weapons");
    const match = hashes(result).find(hash => hash.startsWith(entryHash("er:weapon:3000100")));
    expect(Object.fromEntries(new URLSearchParams(match?.split("?")[1]))).toEqual({
      context: "shared", affinity: "heavy", upgrade: "0", anchor: "section-weapon",
    });
    expect(query).toHaveBeenCalledWith(id, build, { limit: 50 }, expect.any(AbortSignal));
    result.closest("dialog")!.dispatchEvent(new Event("cancel"));
    query.mockResolvedValueOnce({ ...page, items: [{ ...page.items[0]!, entity_id: "er:weapon:3000000" }] });
    const mismatch = open(input);
    await vi.waitFor(() => expect(mismatch.textContent).toContain("未能核对全部关联"));
    expect(mismatch.querySelector(".icon-lookup__related")).toBeNull();
    expect(hashes(mismatch)).toEqual([entryHash(id)]);
  });

  it("pages through a provider's items, preserves the first page on edition drift and opens the exact variant", async () => {
    const { api, open } = setup({ provided_items: true });
    const read = vi.spyOn(api, "providedItems").mockResolvedValueOnce(provided(0, 4))
      .mockResolvedValueOnce({ ...provided(4, 1), build_id: "stale" }).mockResolvedValueOnce(provided(4, 1));
    const result = open(detail(actor, "creature"));
    await vi.waitFor(() => expect(relatedRows(result, "可获得的物品")).toHaveLength(4));
    expect(read).toHaveBeenCalledOnce();
    expect(result.querySelectorAll("li")).toHaveLength(4);
    const more = result.querySelector<HTMLButtonElement>(".icon-lookup__more button")!;
    more.click();
    await vi.waitFor(() => expect(more.textContent).toContain("重试"));
    expect(result.querySelectorAll("li")).toHaveLength(4);
    more.click();
    await vi.waitFor(() => expect(result.querySelectorAll("li")).toHaveLength(5));
    expect(relatedRows(result, "可获得的物品")).toHaveLength(5);
    expect(document.activeElement).toBe(relatedRows(result, "可获得的物品")?.[4]?.querySelector("a"));
    expect(hashes(result)).toContain(entryHash("er:goods:14") + "?anchor=section-acquisition&record=lot%3A4&edition=detail-test");
    expect(read.mock.calls[2]?.[2]).toEqual({ limit: 4, cursor: "next" });
    expect(more.hidden).toBe(true);
  });

  it("uses visible drops and actor summaries, ignores restricted sections, and keeps crafting visible during a failed map request", async () => {
    const { api, open } = setup({ detail: true, map_routes: true });
    const data = detail();
    data.links.crafting = "/v1/entries/example/crafting";
    const common = fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!;
    data.sections = [
      { ...common, kind: "drops", data: { direction: "item_to_creatures", entities: [
        { entity_id: "er:npc:20", entity_type: "creature", name_zh: "怪物" },
        { entity_id: "er:npc:other-guide-other", entity_type: "creature", name_zh: "跨库" },
      ] } },
      { ...common, kind: "acquisition", data: { records: [
        { acquisition_type: "merchant", source_entity_id: actor, location_zh: "林中" },
        { acquisition_type: "merchant", source_entity_id: actor, location_zh: "林中" },
      ] } },
      { ...common, kind: "acquisition", availability: "restricted", data: { records: [
        { acquisition_type: "merchant", source_entity_id: "er:npc:999", location_zh: "不可见" },
      ] } },
    ];
    const names = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([[actor,
      { entity_id: actor, entity_type: "npc", name_zh: "药师" }]]));
    const recipe = vi.spyOn(api, "crafting").mockResolvedValue(crafting());
    vi.spyOn(api, "mapPage").mockResolvedValue({ ...map(), build_id: "stale" });
    const result = open(data);
    await vi.waitFor(() => expect(result.textContent).toContain("未能核对全部关联"));
    expect(names).toHaveBeenCalledWith([actor], expect.any(AbortSignal), build);
    expect(result.textContent).toContain("怪物");
    expect(result.textContent).toContain("药师");
    expect(result.textContent).toContain("干果");
    expect(result.textContent).not.toMatch(/洞窟|不可见|跨库/);
    expect(hashes(result)).toEqual(expect.arrayContaining([entryHash(actor),
      entryHash(product) + "?anchor=section-crafting&crafting_direction=inputs",
      entryHash("er:goods:900"), entryHash(material) + "?anchor=section-crafting"]));
    expect(recipe.mock.calls[0]?.[1]?.toString()).toBe("direction=both&limit=200");
  });

  it("shows a provider only once and falls back to its drop chapter if the optional list is unavailable", async () => {
    const { api, open } = setup({ detail: true, provided_items: true });
    const data = detail(actor, "creature");
    data.sections = [{ ...fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!,
      kind: "drops", data: { direction: "creature_to_items", entities: [
        { entity_id: "er:goods:0", entity_type: "material", name_zh: "物品 0" },
      ] } }];
    vi.spyOn(api, "providedItems").mockResolvedValueOnce(provided(0, 4)).mockRejectedValueOnce(new Error());
    const result = open(data);
    await vi.waitFor(() => expect(result.textContent).toContain("可获得的物品"));
    expect(result.textContent?.match(/物品 0/g)).toHaveLength(1);
    expect(hashes(result)).toContain(entryHash(actor) + "?anchor=section-drops");
    result.closest("dialog")!.dispatchEvent(new Event("cancel"));
    const fallback = open(data);
    await vi.waitFor(() => expect(fallback.textContent).toContain("未能核对"));
    expect(hashes(fallback)).toContain(entryHash("er:goods:0"));
  });

  it.each(["directions", "retry", "region"] as const)("shows one actionable quest route and keeps the fallback for %s", async mode => {
    const { api, open } = setup({ detail: true, quest_rewards: true });
    const data = detail();
    const step = {
      ...rewards().items[0]!, relation: "guide_item" as const, amount: null, stage_id: "er:quest:sample:stage:s8", display_order: 8,
      directions: mode === "region" ? null : { zh: "在熔岩池交谈，决斗后拾取遗物。", en: "Talk at the lava pool. Win the duel." },
      checks: [3, 4].map(order => ({
        stage_id: "er:quest:sample:stage:s" + order, display_order: order, has_warning: true, alternatives: [],
      })),
    };
    const row = {
      acquisition_type: "quest_reward", acquisition_id: "er:quest-acquisition:sample.s8.a1",
      source_entity_id: actor, earliest_stage: step.stage_id, region: "湖之利耶尼亚",
      source_refs: [{ source_id: "er_quest_tracker", kind: "fact" }, { source_id: "p9_full_mapping", kind: "fact" }],
    };
    data.sections = [{ ...fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!,
      kind: "acquisition", availability: "available", data: { records: [row] } }];
    vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([[actor,
      { entity_id: actor, entity_type: "npc", name_zh: "药师", name_en: "Herbalist" }]]));
    const load = vi.spyOn(api, "questRewards").mockResolvedValue({ ...rewards(), items: [step] });
    if (mode === "retry") load.mockRejectedValueOnce(new Error());
    const result = open(data);
    const hash = entryHash(actor) + "?anchor=" + encodeURIComponent(questStageAnchor(step.stage_id));
    if (mode === "retry") {
      await vi.waitFor(() => expect(result.textContent).toContain("未能核对全部关联"));
      expect(result.textContent).toContain("攻略关联地区 · 湖之利耶尼亚");
      expect(hashes(result)).toContain(hash);
      [...result.querySelectorAll("button")].find(btn => btn.textContent === "重试")!.click();
    }
    await vi.waitFor(() => expect(result.textContent).toContain("第 8 步"));
    expect(result.textContent).not.toMatch(/请查看步骤说明|未能核对全部关联/);
    if (mode === "region") {
      expect(result.textContent).toContain("攻略关联地区 · 湖之利耶尼亚");
      expect(result.textContent).not.toContain("线索详情");
      return;
    }
    expect(hashes(result).filter(href => href === hash)).toHaveLength(1);
    expect(result.textContent).not.toContain("攻略关联地区");
    const fold = result.querySelector("li details")!;
    expect(fold.hasAttribute("open")).toBe(false);
    expect(fold.previousElementSibling?.textContent).toBe(step.directions?.zh);
    expect(fold.textContent).toContain("资料有分歧");
    expect(fold.textContent).toContain("互斥选择 · 帮助");
    expect(fold.textContent).toContain("前序提醒 · 第 4 步");
  });

  it.each([
    ["zh", true, true], ["en", false, true], ["zh", false, false], ["en", true, false],
  ] as const)("keeps quest direction caveats in %s with region=%s and actor lookup=%s", async (locale, region, known) => {
    setLocale(locale, false);
    const { api, open } = setup({ detail: true, map_routes: true });
    const data = detail();
    const stage = "er:quest:sample:stage:s99";
    const row = {
      acquisition_type: "quest_reward", acquisition_id: "er:quest-acquisition:sample.s99.a1",
      source_entity_id: actor, earliest_stage: stage, region: region ? "湖之利耶尼亚" : null,
      source_refs: [{ source_id: "er_quest_tracker", kind: "fact" }, { source_id: "p9_full_mapping", kind: "fact" }],
    };
    data.sections = [{ ...fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!,
      kind: "acquisition", availability: "available", data: { records: [row] } }];
    vi.spyOn(api, "entrySummaries").mockResolvedValue(known ? new Map([[actor,
      { entity_id: actor, entity_type: "npc", name_zh: "药师", name_en: "Herbalist" }]]) : new Map());
    vi.spyOn(api, "mapPage").mockResolvedValue(map());
    const result = open(data);
    const zh = locale === "zh";
    await vi.waitFor(() => expect(result.textContent).toContain(zh ? "支线获取线索" : "Quest clues"));
    expect(result.textContent).toContain(region
      ? zh ? "攻略关联地区 · 湖之利耶尼亚" : "Guide region · Liurnia of the Lakes"
      : zh ? "地点待核实" : "Location unconfirmed");
    expect(result.textContent).not.toMatch(/请查看步骤说明|Check the quest step/i);
    expect(result.textContent).not.toMatch(/奖励|reward|99/i);
    expect(hashes(result)).toContain(known ? entryHash(actor) + "?anchor=" + encodeURIComponent(questStageAnchor(stage))
      : entryHash(material) + "?anchor=section-acquisition");
  });

  it.each([true, false])("links mapped quest items and ignores ambiguous names (guide=%s)", async tracked => {
    const { open } = setup({ detail: true });
    const data = detail(actor, "character");
    const field_evidence = [{
      field_path: "entity_id", level: "reviewed_derivation",
      source_refs: [
        ...(tracked ? [{ source_id: "er_quest_tracker", kind: "fact" }] : []),
        { source_id: "p9_full_mapping", kind: "fact" },
      ],
    }];
    data.sections = [{ ...fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!,
      kind: "questline", availability: "partial", data: {
        characters: [{ role: "character", entity_id: actor }], quest_id: "er:quest:sample", name_zh: "采集",
        stages: [{ stage_id: "er:quest:sample:stage:s1", display_order: 1, script_verification_status: "partial", rewards: [
          { mapping_status: "mapped", entity: { role: "reward", entity_id: product, name_zh: "物品一" }, field_evidence },
          { mapping_status: "ambiguous", entity: { role: "reward", entity_id: material, name_zh: "物品二" }, field_evidence },
          { mapping_status: "mapped", entity: { role: "reward", entity_id: material, name_zh: "缺少证据" }, field_evidence: [] },
        ] }],
      } }];
    const result = open(data);
    await vi.waitFor(() => expect(result.textContent).toContain(tracked ? "支线关联物品" : "相关支线奖励"));
    expect(result.textContent).not.toContain(tracked ? "相关支线奖励" : "支线关联物品");
    expect(result.textContent).toContain("条件待核实");
    expect(result.textContent).not.toContain("物品二");
    expect(result.textContent).not.toContain("缺少证据");
    expect(hashes(result)).not.toContain(entryHash(material));
    expect(hashes(result)).toContain(entryHash(product));
    expect(hashes(result)).toContain(entryHash(actor) + "?anchor=" + encodeURIComponent(questStageAnchor("er:quest:sample:stage:s1")));
  });

  it("requires exact exchange record evidence and links both the cost and alternate reward", async () => {
    const { api, open } = setup({ wiki_topics: true });
    const data = detail(material, "item");
    const row = { acquisition_type: "remembrance_exchange", acquisition_id: "lot:" + material };
    data.sections = [{ ...fixtureEntryDetail("er:weapon:dark-moon-greatsword").sections[0]!,
      kind: "acquisition", data: { records: [row] } }];
    const load = vi.spyOn(api, "readTopic").mockResolvedValue(topic());
    const result = open(data);
    await vi.waitFor(() => expect(result.textContent).toContain("奖品二"));
    expect(result.textContent).toContain("500 卢恩");
    expect(result.textContent).toContain("例子追忆");
    expect(load).toHaveBeenCalledWith("remembrances", build, expect.any(AbortSignal));
    expect(hashes(result)).toContain(entryHash("er:goods:900"));
    expect(hashes(result)).toContain(topicHash("remembrances", new URLSearchParams({ pick: "er:goods:900" })));
    result.closest("dialog")!.dispatchEvent(new Event("cancel"));
    row.acquisition_id = "other";
    const other = open(data);
    await vi.waitFor(() => expect(other.textContent).toContain("暂无可核对的关联"));
    expect(other.textContent).not.toContain("可打开词条查看详情");
    expect(other.textContent).not.toContain("奖品二");
  });

  it("uses approved guide edges and matching bilingual acquisition evidence without requesting base-game links", async () => {
    const { api, open } = setup({ detail: true, entry_links: true, map_routes: true }, "autumn-guide");
    const id = "er:weapon:autumn-guide-branch";
    const data = detail(id, "weapon");
    data.guide_links = [{
      entity_id: "er:skill:autumn-guide-wind", entity_type: "skill", name_zh: "秋风", name_en: "Wind",
      direction: "outgoing", kind: "default_skill", source_type: "mod_guide", evidence_id: id,
      evidence_zh: "自带秋风", evidence_en: "Comes with Wind", qualifier_zh: null, qualifier_en: null,
    }];
    data.guide_links.push({ ...data.guide_links[0]!, entity_id: "er:skill:other-guide-wind", name_zh: "其他库" });
    data.mod_item = { facts: [], sources: [], summary_zh: "林中拾取", summary_en: "Found in the woods",
      acquisition_types: ["pickup", "chest"], acquisition_evidence: [
        { method: "pickup", evidence_zh: "林中拾取", evidence_en: "Found in the woods" },
        { method: "chest", evidence_zh: "未列出", evidence_en: "Not included" },
      ] };
    const skills = vi.spyOn(api, "entryLinks"), routes = vi.spyOn(api, "mapPage");
    const result = open(data);
    await vi.waitFor(() => expect(result.textContent).toContain("秋风"));
    expect(result.textContent).toContain("林中拾取");
    expect(result.textContent).not.toMatch(/其他库|未列出/);
    expect(hashes(result)).toContain(entryHash("er:skill:autumn-guide-wind"));
    expect(skills).not.toHaveBeenCalled();
    expect(routes).not.toHaveBeenCalled();
  });

  it("keeps the first completed chapter interactive and drops stale responses after a different choice", async () => {
    const { api, book, controller } = setup({ map_routes: true, quest_rewards: true });
    const routes = vi.spyOn(api, "mapPage").mockResolvedValue(map());
    let finish!: (value: QuestRewards) => void;
    const pending = vi.spyOn(api, "questRewards").mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    vi.spyOn(api, "entryDetail").mockResolvedValueOnce(detail()).mockResolvedValueOnce(detail(place, "location"));
    const lookup = createIconLookup({ root: api, ids: [owner], choices: [book], client: () => api, href: (_, id) => entryHash(id) });
    controller.signal.addEventListener("abort", lookup.dispose);
    document.body.append(lookup.panel);
    const target = { owner, id: material, type: "material", name: "材料", build };
    lookup.choose(target, lookup.panel);
    await vi.waitFor(() => expect(lookup.panel.textContent).toContain("洞窟"));
    expect(hashes(lookup.panel)).toContain(entryHash(place));
    lookup.choose({ ...target, id: place, type: "location" }, lookup.panel);
    await vi.waitFor(() => expect(relatedRows(lookup.panel, "此地物品")).toHaveLength(1));
    expect(hashes(lookup.panel)).toContain(entryHash(material));
    expect(pending.mock.calls[0]?.[2]?.aborted).toBe(true);
    finish(rewards());
    await Promise.resolve();
    expect(routes.mock.calls.map(([type]) => type)).toEqual(["routes", "routes", "graces"]);
    expect(lookup.panel.textContent).not.toMatch(/支线获取线索|支线奖励/);
  });
});

import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { showTopicShortcut } from "./topic-shortcut";

const edition = { dataset_id: "eldenring", build_id: "b" };
const remembrances = { id: "remembrances", availability: "available", total: 2 };
const quests = { id: "quest-choices", availability: "available", total: 2 };
const topic = {
  ...edition, ...remembrances, items: [
    { entity_id: "g1", scope: "dlc", name: "山猪骑士的追忆", name_en: "Remembrance of the Wild Boar Rider" },
    { entity_id: "g2", scope: "base", name: "碎星的追忆", name_en: "Remembrance of the Starscourge" },
  ],
};
const choices = {
  ...edition, ...quests, items: [1, 2].map(i => ({
    scope: "base_game", source: { stage_id: "s" + i },
    characters: [{ entity_id: "a", name: "米莉森", name_en: "Millicent" }],
  })),
};
const grace = {
  id: "0".repeat(64), name: "关卡前方", name_en: "Gatefront", identity: "entity", article_total: 25,
};
const map = { ...edition, availability: "available", items: [grace], next_cursor: null };
const api = {
  datasetId: "eldenring", wikiTopics: vi.fn().mockResolvedValue({ ...edition, items: [remembrances, quests] }),
  readTopic: vi.fn().mockImplementation(async (key: string) => key === quests.id ? choices : topic),
  mapPage: vi.fn().mockResolvedValue(map),
  wikiCollections: vi.fn().mockResolvedValue({ ...edition, items: [
    { slug: "legendary-armaments", title: "传说武器", title_en: "Legendary Armaments" },
    { slug: "legendary-spells", title: "传说魔法与祷告", title_en: "Legendary Sorceries and Incantations" },
    { slug: "carian-glintblades", title: "卡利亚辉剑的出手时机", title_en: "When Carian Glintblades Strike" },
    { slug: "ancient-dragon-lightning", title: "古龙的雷，王城的祷告", title_en: "Ancient Dragons and the Lightning of Leyndell" },
  ] }),
};

type State = Parameters<typeof showTopicShortcut>[1];
function render(query: string, options: Partial<State> = {}, enabled = true) {
  const form = document.createElement("form");
  form.innerHTML = '<div class="search-primary"></div>';
  const controller = new AbortController();
  const access = Promise.resolve(enabled);
  showTopicShortcut(form, { query, contentScope: "all", entityTypes: [], ...options }, api, access, controller.signal, access);
  return { form, controller };
}
async function link(form: HTMLElement) {
  await new Promise(resolve => setTimeout(resolve, 0));
  return form.querySelector<HTMLAnchorElement>(".search-topic");
}
async function target(form: HTMLElement) {
  const anchor = await link(form);
  expect(anchor).not.toBeNull();
  return new URL(anchor!.hash.slice(1), "http://localhost/");
}
afterEach(() => {
  api.datasetId = "eldenring";
  setLocale("zh");
  vi.clearAllMocks();
});

it("links unambiguous themes and complete lists without taking over ordinary article searches", async () => {
  for (const [query, slug] of [["全传说武器", "legendary-armaments"], ["龙专题", "ancient-dragon-lightning"],
    ["辉剑专题", "carian-glintblades"], ["all legendary armaments", "legendary-armaments"]] as const) {
    const result = await target(render(query).form);
    expect(result.pathname).toBe("/topic/collections");
    expect(result.searchParams.get("set")).toBe(slug);
  }
  expect((await target(render("全追忆").form)).pathname).toBe("/topic/remembrances");
  expect(await link(render("传说").form)).toBeNull();
  expect(await link(render("可质变武器").form)).toBeNull();
  expect(await link(render("辉剑").form)).toBeNull();
  expect(await link(render("全传说武器", { contentScope: "dlc" }).form)).toBeNull();
  expect(await link(render("辉剑专题", { entityTypes: ["weapon"] }).form)).toBeNull();
  expect(await link(render("辉剑专题", {}, false).form)).toBeNull();
  api.wikiCollections.mockResolvedValueOnce({ ...edition, dataset_id: "convergence", items: [
    { title: "辉剑", title_en: "Glintblade", slug: "mod" },
  ] });
  expect(await link(render("辉剑专题").form)).toBeNull();
});

const styles = [
  { slug: "storm-skills", title: "乘着史东薇尔的风", title_en: "Riding the Winds of Stormveil" },
  { slug: "shield-offense", title: "当盾牌飞出手", title_en: "When the Shield Takes Flight" },
  { slug: "whip-tricks", title: "鞭梢上的剑尖与锤头", title_en: "A Blade or a Hammer at the End of a Lash" },
  { slug: "scarlet-rot", title: "针尖与花心的猩红腐败", title_en: "The Sting and Bloom of Scarlet Rot" },
  { slug: "saint-trinas-sleep", title: "托莉娜的梦有多深？", title_en: "How Deep Is St. Trina’s Sleep?" },
  { slug: "perfume-bottles", title: "调香瓶里的火花", title_en: "Sparks in a Perfume Bottle" },
  { slug: "frostbite", title: "冻伤，从斧刃到杖尖", title_en: "Frostbite from Axe to Staff" },
  { slug: "dragon-communion", title: "龙飨的吐息与爪牙", title_en: "Dragon Communion in Tooth and Claw" },
  { slug: "lightning-ram", title: "雷电羊球与翻滚攻击", title_en: "Lightning Ram" },
  { slug: "guard-counters", title: "防御反击与盾刺", title_en: "Guard Counters" },
  { slug: "blood-loss", title: "出血武器与切腹战灰", title_en: "Blood Loss" },
  { slug: "mohgwyn-bloodboon", title: "蒙格温王朝的出血武器与祷告", title_en: "Mohgwyn" },
  { slug: "bows-and-crossbows", title: "弓弩与箭矢制作", title_en: "Bows and Crossbows" },
  { slug: "jump-attacks", title: "跳跃攻击与跳劈", title_en: "Jump Attacks" },
  { slug: "backhand-blades", title: "反手剑与死角一击", title_en: "Backhand Blades" },
  { slug: "greatswords-lions-claw", title: "大剑与狮子斩", title_en: "Greatswords and Lion’s Claw" },
];

it.each([
  ["风暴流", "storm-skills"], ["只用盾牌通关", "shield-offense"], ["如何用鞭子通关艾尔登法环？", "whip-tricks"],
  ["猩红腐败玩法", "scarlet-rot"], ["催眠流", "saint-trinas-sleep"], ["调香瓶流派", "perfume-bottles"],
  ["Storm build", "storm-skills"], ["whip build", "whip-tricks"], ["scarlet rot build", "scarlet-rot"],
  ["sleep build", "saint-trinas-sleep"], ["perfume bottle build", "perfume-bottles"],
  ["冻伤流", "frostbite"], ["dragon communion build", "dragon-communion"],
  ["跳攻流", "jump-attacks"], ["只用弓弩通关", "bows-and-crossbows"], ["雷电羊球玩法", "lightning-ram"],
  ["出血流", "blood-loss"], ["防反流", "guard-counters"], ["如何用反手剑通关", "backhand-blades"],
  ["大剑流派", "greatswords-lions-claw"],
])("offers the unique current collection and its real title for %s", async (query, slug) => {
  const en = /build/i.test(query);
  if (en) setLocale("en");
  api.wikiCollections.mockResolvedValueOnce({ ...edition, items: styles });
  const { form } = render(query);
  const result = await target(form);
  expect(result.pathname).toBe("/topic/collections");
  expect(Object.fromEntries(result.searchParams)).toEqual({ set: slug });
  const item = styles.find(row => row.slug === slug)!;
  expect(form.querySelector(".search-topic")?.textContent)
    .toBe(en ? "Related topic · " + item.title_en : "相关专题 · " + item.title);
  expect(api.wikiCollections).toHaveBeenCalledOnce();
  expect(api.mapPage).not.toHaveBeenCalled();
});

it("leaves equipment, acquisition, mixed themes and nearby queries on their original paths", async () => {
  for (const query of ["风暴", "鞭子", "盾牌怎么配装", "风暴刃流", "大剑", "大剑流派怎么配装", "调香瓶在哪里", "风暴流怎么获取",
    "风暴和催眠流", "如何用盾牌通关后拿武器", "weapon build", "storm blade build", "best shield build", "storm build guide"]) {
    expect(await link(render(query).form)).toBeNull();
  }
  expect((await target(render("关卡前方附近的盾牌").form)).searchParams.get("entity_type")).toBe("shield");
  expect(api.wikiCollections).not.toHaveBeenCalled();
});

it("requires a unique available theme even for a known playstyle alias", async () => {
  const other = { slug: "other", title: "史东薇尔", title_en: "Stormveil" };
  api.wikiCollections.mockResolvedValueOnce({ ...edition, items: [other] });
  expect(await link(render("storm build").form)).toBeNull();
  api.wikiCollections.mockResolvedValueOnce({ ...edition, items: [...styles, { ...other, title: "风暴的另一面" }] });
  expect(await link(render("风暴流").form)).toBeNull();
  api.wikiCollections.mockResolvedValueOnce({ ...edition, items: [...styles, { ...other, title_en: "Storm Spells" }] });
  expect(await link(render("storm build").form)).toBeNull();
  api.wikiCollections.mockResolvedValueOnce({ ...edition, items: [{ ...other, title: "风暴的另一面" }] });
  expect(await link(render("风暴流").form)).toBeNull();
  api.wikiCollections.mockResolvedValueOnce({ ...edition, items: styles, dataset_id: "convergence" });
  expect(await link(render("催眠流").form)).toBeNull();
});

it("respects scope, capabilities and cancellation before looking up a playstyle", async () => {
  const filters: Partial<State>[] = [{ contentScope: "base" }, { contentScope: "dlc" }, { entityTypes: ["weapon"] },
    { nameOnly: true }, { visual: true }];
  for (const filter of filters) {
    expect(await link(render("风暴流", filter).form)).toBeNull();
  }
  expect(await link(render("风暴流", {}, false).form)).toBeNull();
  const early = render("风暴流");
  early.controller.abort();
  expect(await link(early.form)).toBeNull();
  const switching = render("催眠流");
  api.datasetId = "convergence";
  expect(await link(switching.form)).toBeNull();
  expect(await link(render("风暴流").form)).toBeNull();
  expect(api.wikiCollections).not.toHaveBeenCalled();
});

it("opens the one named exchange and keeps the selected scope", async () => {
  const url = await target(render("山猪骑士的追忆能换什么？", { contentScope: "dlc" }).form);
  expect(url.pathname).toBe("/topic/remembrances");
  expect(Object.fromEntries(url.searchParams)).toEqual({ q: "山猪骑士的追忆", pick: "g1", scope: "dlc" });
  expect(api.readTopic).toHaveBeenCalledWith("remembrances", "b", expect.any(AbortSignal));
});

it("opens the first step for the named person while keeping every choice for that person", async () => {
  const url = await target(render("米莉森支线会错过什么").form);
  expect(url.pathname).toBe("/topic/quest-choices");
  expect(Object.fromEntries(url.searchParams)).toEqual({ view: "choices", q: "米莉森", pick: "s1" });
  setLocale("en");
  const second = await target(render("Millicent's quest choices").form);
  expect(Object.fromEntries(second.searchParams)).toEqual({ view: "choices", q: "Millicent", pick: "s1" });
});

it("keeps the whole table for a generic query or two possible subjects", async () => {
  expect((await target(render("追忆").form)).search).toBe("");
  expect(api.readTopic).not.toHaveBeenCalled();
  expect((await target(render("山猪骑士的追忆和碎星的追忆可以换什么").form)).search).toBe("");
  expect((await target(render("未知任务会错过什么").form)).pathname).toBe("/topic/quest-choices");
});

it("uses the exact grace id for the item list instead of searching for the place as an item", async () => {
  const { form } = render("关卡前方赐福附近有哪些武器？", { contentScope: "base" });
  const url = await target(form);
  expect(form.querySelector(".search-topic")?.textContent).toBe("关卡前方附近的武器 →");
  expect(url.pathname).toBe("/map");
  expect(Object.fromEntries(url.searchParams)).toEqual({ scope: "base", entity_type: "weapon", grace_id: grace.id });
  expect(Object.fromEntries(api.mapPage.mock.calls[0]![1])).toEqual({
    q: "关卡前方", limit: "50", scope: "base", entity_type: "weapon",
  });
  expect(api.wikiTopics).not.toHaveBeenCalled();
  expect((await target(render("Items near Gatefront").form)).searchParams.get("grace_id")).toBe(grace.id);
});

it("preserves an explicit distance without reporting unfiltered item totals", async () => {
  for (const query of ["关卡前方赐福５０米内有哪些武器", "关卡前方 50 米以内的武器", "weapons within 50 m of Gatefront"]) {
    const { form } = render(query);
    const url = await target(form);
    expect(Object.fromEntries(url.searchParams)).toEqual({ grace_id: grace.id, within_m: "50", entity_type: "weapon" });
    expect(form.querySelector(".search-topic")?.textContent).not.toContain("25");
    expect(api.mapPage.mock.calls.at(-1)![1].has("within_m")).toBe(false);
  }
  api.mapPage.mockResolvedValueOnce({ ...map, next_cursor: "more" });
  const ambiguous = await target(render("关卡前方 100 米内的物品").form);
  expect(Object.fromEntries(ambiguous.searchParams)).toEqual({ view: "graces", q: "关卡前方", within_m: "100" });
});

it("rejects out-of-range, fractional and ambiguous distances", async () => {
  for (const query of ["关卡前方0米内", "关卡前方10001米内", "关卡前方 12.5 米内", "items within 12500 metres of Gatefront"]) {
    expect(await link(render(query).form)).toBeNull();
  }
  expect(api.mapPage).not.toHaveBeenCalled();
});

it("keeps a list for ambiguous, partial, text-only or incomplete grace results", async () => {
  for (const result of [
    { ...map, items: [grace, { ...grace, id: "b".repeat(64) }] },
    { ...map, items: [{ ...grace, name: "关卡前方东" }] },
    { ...map, items: [{ ...grace, identity: "text" }] },
    { ...map, next_cursor: "more" },
  ]) {
    api.mapPage.mockResolvedValueOnce(result);
    const url = await target(render("关卡前方附近有什么").form);
    expect(Object.fromEntries(url.searchParams)).toEqual({ view: "graces", q: "关卡前方" });
  }
});

it("leaves ordinary searches and conflicting filters alone", async () => {
  for (const query of ["黑刀在哪里", "关卡前方", "艾雷教堂附近有哪些支线", "米莉森支线第6步"]) {
    expect(await link(render(query).form)).toBeNull();
  }
  expect(await link(render("关卡前方附近的武器", { entityTypes: ["armor"] }).form)).toBeNull();
  expect(await link(render("关卡前方附近的物品", { entityTypes: ["weapon", "ammo"] }).form)).toBeNull();
  expect(api.mapPage).not.toHaveBeenCalled();
  expect(api.wikiTopics).not.toHaveBeenCalled();
});

it("never requests optional data for hidden capabilities or visual, name-only and other datasets", async () => {
  for (const query of ["追忆", "关卡前方附近的物品"]) {
    render(query, {}, false);
    render(query, { visual: true });
    render(query, { nameOnly: true });
  }
  await Promise.resolve();
  api.datasetId = "convergence";
  expect(await link(render("支线错过").form)).toBeNull();
  expect(await link(render("关卡前方附近").form)).toBeNull();
  expect(api.mapPage).not.toHaveBeenCalled();
  expect(api.wikiTopics).not.toHaveBeenCalled();
});

it("ignores cancellations, wrong editions, empty results and an optional API failure", async () => {
  const early = render("关卡前方周边");
  early.controller.abort();
  expect(await link(early.form)).toBeNull();
  api.readTopic.mockResolvedValueOnce({ ...topic, build_id: "old" });
  expect(await link(render("碎星的追忆可以换什么").form)).toBeNull();
  expect(await link(render("米莉森支线分歧", { contentScope: "dlc" }).form)).toBeNull();
  api.mapPage.mockResolvedValueOnce({ ...map, items: [] });
  expect(await link(render("关卡前方附近").form)).toBeNull();
  api.mapPage.mockRejectedValueOnce(new Error("offline"));
  expect(await link(render("关卡前方附近").form)).toBeNull();
});

import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { Collection, CollectionAcquisitions } from "../api/wiki-topics";
import { setLocale } from "../i18n";
import { mountTopic, type TopicOptions, type TopicView } from "./page";
import { mountCollectionJournal } from "./collection-journal";

const edition = { dataset_id: "eldenring", build_id: "build-1" } as const;
const first = "er:weapon:3", second = "er:weapon:5";
const chapter = {
  label: "城堡", label_en: "Castle", blurb: "从这里开始", blurb_en: "Start here", entries: [first, second],
};
const series: Collection = {
  title: "传说武器", title_en: "Legendary Armaments", lead: "两件武器", lead_en: "Two weapons",
  slug: "legendary-armaments", target: 2, chapters: [chapter],
};
const theme = { ...series, title: "群星", title_en: "Stars", slug: "stars", target: 0 };
const shield = { ...theme, title: "用盾牌进攻", title_en: "Attack with a Shield", slug: "shield-offense" };
const whip = { ...theme, title: "鞭子", title_en: "Whips", slug: "whip-tricks" };
const storm = { ...theme, title: "风暴", title_en: "Storms", slug: "storm-skills",
  chapters: [{ ...chapter, label: "风暴足", label_en: "Storm Stomp" }] };
const shelves = { ...edition, items: [series, theme, shield, whip, storm] };
const acquisition_id = "er-ap:1:9:" + first;
const clues: CollectionAcquisitions = {
  ...edition, slug: series.slug, items: [
    { entity_id: first, records: [
      { acquisition_id, region: "Altus", region_zh: "亚坛高原", acquisition_type: "boss_reward" },
      { acquisition_id: "er-ap:2:9:" + first, region: null, region_zh: null, acquisition_type: "quest_reward" },
    ] },
    { entity_id: second, records: [] },
  ],
};

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.replaceChildren();
  setLocale("zh", false);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function setup(query: string, overrides: Partial<TopicOptions> = {}) {
  const api = new ApiClient({ mode: "fixture" });
  const library = vi.spyOn(api, "wikiCollections").mockResolvedValue({ ...edition, items: [series, theme] });
  const index = vi.spyOn(api, "wikiTopics").mockResolvedValue({ ...edition, items: [
    { id: "remembrances", availability: "available", total: 25, article_total: 50, relation_total: 50 },
    { id: "quest-choices", availability: "available", total: 2, article_total: 2, relation_total: 4 },
  ] });
  const routes = vi.spyOn(api, "collectionAcquisitions").mockResolvedValue(clues);
  const cards = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([first, second].map((id, i) =>
    [id, { entity_id: id, entity_type: "weapon", name_zh: ["剑", "刀"][i], name_en: ["Sword", "Blade"][i] }])));
  const write = vi.fn<TopicOptions["write"]>();
  const start = (host = document.body) => {
    dispose = mountTopic(host, {
      api, topic: "collections", query: new URLSearchParams(query), read: () => undefined, write,
      feedback: Promise.resolve(false), openItem: vi.fn(), ...overrides,
    });
  };
  return { start, api, routes, library, index, cards, write };
}

const titles = () => Array.from(document.querySelectorAll("h2"), node => node.textContent);
const ready = () => vi.waitFor(() => expect(document.querySelector(".collection-content")).toBeTruthy());

it("uses the article width immediately and shows its title and lead before the route lookup finishes", async () => {
  const { start, routes } = setup("set=legendary-armaments");
  let finish!: (data: CollectionAcquisitions) => void;
  routes.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  start();
  const page = document.querySelector(".topic-collection")!;
  expect(page.getAttribute("aria-busy")).toBe("true");
  expect(page.querySelector("h1")?.textContent).not.toContain("专题目录");
  await vi.waitFor(() => expect(routes).toHaveBeenCalledOnce());
  expect(page.querySelector("h1")?.textContent).toBe(series.title);
  const lead = page.querySelector(".collection-lead");
  expect(lead?.textContent).toBe(series.lead);
  expect(page.querySelector(".collection-item")).toBeNull();
  finish(clues);
  await ready();
  expect(page.hasAttribute("aria-busy")).toBe(false);
  expect(page.querySelector(".collection-lead")).toBe(lead);
  expect(page.querySelectorAll(".collection-item")).toHaveLength(2);
});

it.each(["resume", "edit", "leave"])("keeps a slow acquisition lookup separate from reading (%s)", async action => {
  const key = "elden-rag:collection-progress:v1:" + JSON.stringify(["eldenring", edition.build_id, series.slug, first]);
  vi.useFakeTimers();
  try {
    const { start, routes, library } = setup("set=" + series.slug, {
      read: () => ({
        id: "collections", selected: series.slug, build: edition.build_id, focus: first + "/get", y: 0, offset: 0,
        filter: { group: "", term: "", uncheckedOnly: false },
      }),
    });
    library.mockResolvedValue({ ...edition, items: [{ ...series, chapters: [
      { ...chapter, entries: [first] }, { ...chapter, label: "村庄", entries: [second] },
    ] }] });
    let release!: (value: CollectionAcquisitions) => void;
    routes.mockImplementation(() => new Promise(resolve => { release = resolve; }));
    start();
    await vi.advanceTimersByTimeAsync(800);
    const article = document.querySelector(".topic-article")!;
    expect(document.activeElement).toBe(article);
    expect(document.querySelectorAll(".collection-item")).toHaveLength(2);
    expect(document.body.textContent).not.toContain("获取方式未知");
    expect(document.querySelector("[data-acquisition-id]")).toBeNull();
    const input = document.querySelector<HTMLInputElement>(".chapter-filter input")!;
    const check = document.querySelector<HTMLInputElement>(".collection-progress__check input")!;
    if (action === "edit") {
      check.click();
      input.focus();
      input.value = "亚坛高原";
      input.dispatchEvent(new Event("input"));
      expect(document.body.textContent).not.toContain("没有匹配的词条");
    }
    if (action === "leave") dispose?.();
    release(clues);
    await vi.advanceTimersByTimeAsync(0);
    const route = document.querySelector("[data-acquisition-id]");
    if (action === "leave") {
      expect(route).toBeNull();
      return;
    }
    expect(document.querySelector(".topic-article")).toBe(article);
    expect(route?.textContent).toBe("获取");
    expect(document.activeElement).toBe(action === "edit" ? input : route);
    if (action === "edit") {
      expect(input.value).toBe("亚坛高原");
      expect(document.querySelector(".collection-progress__check input")).toBe(check);
      expect(check.checked).toBe(true);
      expect(document.querySelectorAll(".collection-item:not([hidden])")).toHaveLength(1);
    }
  } finally {
    vi.useRealTimers();
    localStorage.removeItem(key);
  }
});

it("uses the preceding home page for the return arrow and keeps independent links navigable", async () => {
  const from = "#/home";
  const state = history.state;
  const back = vi.spyOn(history, "back").mockImplementation(() => {});
  try {
    history.replaceState({ topicFrom: from }, "");
    setup("", { from }).start();
    await ready();
    const link = document.querySelector<HTMLAnchorElement>(".topic-home")!;
    expect(link.hash).toBe(from);
    const click = (ctrlKey = false) => {
      let handled = false;
      link.addEventListener("click", event => {
        handled = event.defaultPrevented;
        event.preventDefault();
      }, { once: true });
      link.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ctrlKey }));
      return handled;
    };
    expect(click(true)).toBe(false);
    expect(click()).toBe(true);
    history.replaceState({}, "");
    expect(click()).toBe(false);
    expect(back).toHaveBeenCalledOnce();
  } finally {
    history.replaceState(state, "");
  }
});

it("keeps open themes, complete sets and quest reference distinct", async () => {
  const { start, routes } = setup("");
  start();
  await ready();
  expect(titles()).toEqual(["主题阅读", "收集一览", "支线查阅"]);
  expect([...document.querySelectorAll("h3")].map(el => el.textContent))
    .toEqual(["群星", "追忆兑换表", "传说武器", "人物支线"]);
  expect([...document.querySelectorAll(".home-topic small")].map(el => el.textContent)).toEqual([theme.lead, "本篇"]);
  expect(document.querySelector(".topic-title [role=status]")).toBeNull();
  expect(document.querySelector(".collection-content")?.textContent).not.toMatch(/\d/);
  expect(routes).not.toHaveBeenCalled();
});

it("narrows visible topics in both languages and restores the same card on return", async () => {
  const { start, library, write, routes } = setup("");
  library.mockResolvedValue(shelves);
  start();
  await ready();
  const links = () => [...document.querySelectorAll(".collection-group:not([hidden]) .home-topic:not([hidden]) h3")].map(n => n.textContent);
  const term = () => document.querySelector<HTMLInputElement>(".collection-filter input")!;
  const search = (q: string) => {
    term().value = q;
    term().dispatchEvent(new Event("input"));
  };
  const tab = (id: string) => document.querySelector<HTMLButtonElement>(`.collection-filter button[value="${id}"]`)!;
  expect(titles()).toEqual(["近战兵器", "战技与身法", "主题阅读", "收集一览", "支线查阅"]);
  expect(document.querySelector('button[value="ranged"]')).toBeNull();
  const picker = document.querySelector<HTMLSelectElement>(".collection-filter select")!;
  picker.value = "arts";
  picker.dispatchEvent(new Event("change"));
  expect(links()).toEqual(["风暴"]);
  expect(tab("arts").ariaPressed).toBe("true");
  tab("").click();
  expect(picker.value).toBe("");
  search("STORM Stomp");
  expect(links()).toEqual(["风暴"]);
  tab("melee").click();
  expect(links()).toEqual([]);
  expect(document.querySelector(".collection-content [role=status]")?.textContent).toBe("没有匹配的专题。");
  tab("").click();
  expect(term().value).toBe("");
  tab("melee").click();
  expect(links()).toEqual(["用盾牌进攻", "鞭子"]);
  search("盾牌");
  const link = () => document.querySelector<HTMLAnchorElement>('a[href$="set=shield-offense"]')!;
  link().dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const [saved, hash] = write.mock.lastCall!;
  expect(hash).toBe("#/topic/collections");
  expect(saved.filter).toEqual({ group: "melee", term: "盾牌" });
  expect(routes).not.toHaveBeenCalled();
  dispose?.();
  setLocale("en", false);
  const restore = setup("", { read: () => saved });
  restore.library.mockResolvedValue(shelves);
  restore.start();
  await ready();
  expect(tab("melee").ariaPressed).toBe("true");
  expect(links()).toEqual(["Attack with a Shield"]);
  expect(document.activeElement).toBe(link());
  dispose?.();
  const changed = setup("", { read: () => ({ ...saved, build: "older" }) });
  changed.library.mockResolvedValue(shelves);
  changed.start();
  await ready();
  expect(term().value).toBe("");
  expect(links()).toHaveLength(7);
});

it.each([true, false])("continues to a sibling playstyle, keeping acquisition routes local (public %s)", async readingOnly => {
  const { start, library, routes, write } = setup("set=shield-offense&pick=" + first, {
    from: "#/topic/collections", readingOnly,
  });
  library.mockResolvedValue(shelves);
  routes.mockResolvedValue({ ...clues, slug: shield.slug });
  start();
  await ready();
  expect(document.querySelectorAll(".topic-home")).toHaveLength(1);
  expect(document.querySelector(".topic-home")?.textContent).toContain("专题目录");
  expect(document.querySelectorAll(".collection-group a")).toHaveLength(1);
  expect(document.querySelectorAll("[data-acquisition-id]")).toHaveLength(readingOnly ? 0 : 1);
  expect(routes).toHaveBeenCalledTimes(readingOnly ? 0 : 1);
  expect(document.body.textContent).not.toMatch(/本篇|获取方式待补|获取方式未知/);
  const link = document.querySelector<HTMLAnchorElement>(".collection-group a")!;
  expect(link.hash).toBe("#/topic/collections?set=whip-tricks");
  link.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  expect(write.mock.lastCall![0].focus).toBe(link.hash);
  expect(new URLSearchParams(write.mock.lastCall![1].split("?")[1]).get("pick")).toBe(first);
});

it.each(["zh", "en"] as const)("keeps chapter, item and DLC filters on return and resets the full list (%s)", async locale => {
  setLocale(locale, false);
  const slug = "godskin-black-flame";
  const item = { ...theme, slug, chapters: [
    { ...chapter, entries: [first] },
    { ...chapter, label: "教堂", label_en: "Chapel", blurb: "对比短弓", entries: [second] },
  ] };
  const mount = async (prior?: TopicView) => {
    const { start, library, routes, cards, write } = setup("set=" + slug, { read: () => prior });
    library.mockResolvedValue({ ...edition, items: [item] });
    routes.mockResolvedValue({ ...clues, slug, items: [
      { entity_id: first, records: [{ acquisition_id: "p10-crafting:er:recipe:123", acquisition_type: "crafting", region: null, region_zh: null }] },
      { entity_id: second, records: [] },
    ] });
    cards.mockResolvedValue(new Map([
      [first, { entity_id: first, entity_type: "weapon", subcategory: "arrow", name_zh: "短弓箭", name_en: "Shortbow arrow", is_dlc: false }],
      [second, { entity_id: second, entity_type: "weapon", name_zh: "连射弩", name_en: "Repeater", is_dlc: true }],
    ]));
    start();
    await ready();
    expect(routes).toHaveBeenCalledTimes(1);
    return write;
  };
  const write = await mount();
  const find = () => document.querySelector<HTMLInputElement>(".chapter-filter input")!;
  const scope = () => document.querySelector<HTMLSelectElement>(".chapter-filter .topic-scope")!;
  const kind = () => document.querySelector<HTMLSelectElement>(".chapter-filter .topic-type")!;
  const chapters = () => document.querySelectorAll(".collection-chapter:not([hidden])");
  const recipe = document.querySelector<HTMLAnchorElement>("[data-acquisition-id]")!;
  expect(recipe.textContent).toBe(locale === "zh" ? "制作" : "Craft");
  expect(new URLSearchParams(recipe.hash.split("?")[1]).get("record")).toBe("p10-crafting:er:recipe:123");
  find().value = "duan gong";
  find().dispatchEvent(new InputEvent("input", { isComposing: true }));
  expect(chapters()).toHaveLength(2);
  find().value = "短弓";
  find().dispatchEvent(new CompositionEvent("compositionend"));
  expect(chapters()).toHaveLength(1);
  find().value = "";
  find().dispatchEvent(new Event("input"));
  kind().value = "ammo";
  kind().dispatchEvent(new Event("change"));
  expect(chapters()).toHaveLength(1);
  expect(chapters()[0]?.querySelector<HTMLElement>(".topic-article")?.dataset.topicKey).toBe(first);
  kind().value = "";
  find().value = "短弓";
  find().dispatchEvent(new Event("input"));
  expect(chapters()).toHaveLength(1);
  expect(chapters()[0]?.textContent).toContain(locale === "zh" ? "短弓" : "Shortbow");
  scope().value = "dlc";
  scope().dispatchEvent(new Event("change"));
  expect(chapters()).toHaveLength(0);
  expect(document.querySelector(".collection-content > [role=status]")?.textContent).toBe(
    locale === "zh" ? "没有匹配的词条。" : "No matches. Try another term or filter.",
  );
  find().value = "Chapel";
  find().dispatchEvent(new Event("input"));
  expect(chapters()).toHaveLength(1);
  chapters()[0]!.querySelector("a")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const view = write.mock.lastCall![0];
  expect(view.filter).toEqual({ term: "Chapel", group: "", scope: "dlc", kind: "", method: "" });
  dispose?.();
  document.body.replaceChildren();
  await mount(view);
  expect(chapters()).toHaveLength(1);
  expect(scope().value).toBe("dlc");
  expect(find().value).toBe("Chapel");
  document.querySelector<HTMLButtonElement>(".chapter-filter button")!.click();
  expect(chapters()).toHaveLength(2);
  expect(document.activeElement).toBe(find());
});

it("keeps English topic actions, reading leads and scope without numeric captions", async () => {
  setLocale("en", false);
  setup("").start();
  await ready();
  const cards = [...document.querySelectorAll<HTMLAnchorElement>(".home-topic")];
  expect(cards.map(card => card.querySelector("small")?.textContent)).toEqual([theme.lead_en, undefined, "Base game", undefined]);
  expect(cards.map(card => card.hash)).toEqual([
    "#/topic/collections?set=stars", "#/topic/remembrances", "#/topic/collections?set=legendary-armaments", "#/topic/quest-choices",
  ]);
  expect(document.querySelector(".collection-content")?.textContent).not.toMatch(/\d/);
});

it.each([false, true])("resumes the local checklist and its unchecked filter on article return (%s)", async only => {
  const query = "set=legendary-armaments";
  const { start, write } = setup(query);
  const panel = () => document.querySelector<HTMLDetailsElement>(".collection-progress")!;
  const filter = () => document.querySelector<HTMLInputElement>(".collection-progress__filter input")!;
  const checks = () => document.querySelectorAll<HTMLInputElement>(".collection-progress__check input");
  const list = () => document.querySelectorAll(".collection-item:not([hidden])");
  const key = "elden-rag:collection-progress:v1:" + JSON.stringify(["eldenring", edition.build_id, series.slug, first]);
  try {
    start();
    await ready();
    panel().open = true;
    await vi.waitFor(() => expect(checks()).toHaveLength(2));
    checks()[0]!.click();
    if (only) filter().click();
    expect(list()).toHaveLength(only ? 1 : 2);
    list()[list().length - 1]!.querySelector("a")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    const [view, hash] = write.mock.lastCall!;
    expect(hash).toBe("#/topic/collections?" + query);
    dispose?.();
    setup(query, { read: () => view }).start();
    await ready();
    expect(panel().open).toBe(true);
    expect(filter().checked).toBe(only);
    expect(checks()[0]!.checked).toBe(true);
    expect(list()).toHaveLength(only ? 1 : 2);
    expect(document.activeElement).toBe(document.querySelectorAll(".topic-article")[1]);
    panel().open = false;
    await vi.waitFor(() => expect(checks()).toHaveLength(0));
    expect(list()).toHaveLength(2);
    dispose?.();
    setup(query, { read: () => ({ ...view, build: "previous" }) }).start();
    await ready();
    expect(panel().open).toBe(false);
    expect(list()).toHaveLength(2);
    dispose?.();
    setup(query, { readingOnly: true, read: () => view }).start();
    await ready();
    expect(panel()).toBeNull();
    expect(list()).toHaveLength(2);
  } finally {
    localStorage.removeItem(key);
  }
});

it.each(["#/saved", "#/home"])("exposes the next checkbox on a resume link from %s", async from => {
  const key = "elden-rag:collection-progress:v1:" + JSON.stringify(["eldenring", edition.build_id, series.slug, first]);
  localStorage.setItem(key, "1");
  try {
    const { start } = setup("set=" + series.slug + "&pick=" + second, { from });
    start();
    await ready();
    expect(document.querySelector<HTMLDetailsElement>(".collection-progress")?.open).toBe(true);
    expect(document.querySelectorAll(".collection-progress__check input")).toHaveLength(2);
    expect(document.activeElement).toBe(document.querySelectorAll(".topic-article")[1]);
    expect(document.querySelector<HTMLAnchorElement>(".topic-home")?.hash).toBe(from);
  } finally {
    localStorage.removeItem(key);
  }
});

it("returns to a checklist in Saved even if checking another item changed its next entry", async () => {
  const key = (id: string) => "elden-rag:collection-progress:v1:" + JSON.stringify(["eldenring", edition.build_id, series.slug, id]);
  const old = history.state;
  const { api } = setup("");
  const book = { id: "eldenring", available: true, label: "原版", capabilities: { wiki_topics: true } };
  vi.spyOn(api, "wikiDirectory").mockResolvedValue({ ...edition, items: [series], names: { [second]: "刀" } });
  const scroll = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
  const mount = async () => {
    const controller = new AbortController();
    dispose = () => controller.abort();
    await mountCollectionJournal(document.body, api, book, edition.build_id, controller.signal);
  };
  try {
    history.replaceState({ savedView: { key: "old", keyword: "保留" } }, "");
    localStorage.setItem(key(first), "1");
    await mount();
    const panel = () => document.querySelector<HTMLDetailsElement>(".collection-journal")!;
    const link = () => document.querySelector<HTMLAnchorElement>(".collection-journal__link")!;
    panel().open = true;
    expect(link().textContent).toContain("首个未勾 · 刀");
    link().querySelector("strong")!.dispatchEvent(new MouseEvent("click", { bubbles: true, ctrlKey: true }));
    expect(history.state.savedView.key).toBe("old");
    link().querySelector("strong")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(history.state.savedView.keyword).toBe("保留");
    expect(history.state.savedView.key).toBeUndefined();
    dispose?.();
    localStorage.setItem(key(second), "1");
    await mount();
    await vi.waitFor(() => expect(document.activeElement).toBe(link()));
    expect(panel().open).toBe(true);
    expect(link().textContent).toContain("已全部勾选");
    expect(scroll).toHaveBeenCalledTimes(1);
  } finally {
    localStorage.removeItem(key(first));
    localStorage.removeItem(key(second));
    history.replaceState(old, "");
  }
});

it.each(["wheel", "missing", "edition"])("leaves the Saved checklist closed after a stale return (%s)", async reason => {
  const key = "elden-rag:collection-progress:v1:" + JSON.stringify(["eldenring", edition.build_id, series.slug, first]);
  const old = history.state;
  const { api } = setup("");
  const book = { id: "eldenring", available: true, label: "原版", capabilities: { wiki_topics: true } };
  vi.spyOn(api, "wikiDirectory").mockResolvedValue({ ...edition, items: [series], names: {} });
  const controller = new AbortController();
  try {
    localStorage.setItem(key, "1");
    const build = reason === "edition" ? "old" : edition.build_id;
    const slug = reason === "missing" ? theme.slug : series.slug;
    history.replaceState({ collectionJournal: { build, slug, top: 80 } }, "");
    const mount = mountCollectionJournal(document.body, api, book, edition.build_id, controller.signal);
    if (reason === "wheel") window.dispatchEvent(new Event("wheel"));
    await mount;
    expect(document.querySelector<HTMLDetailsElement>(".collection-journal")?.open).toBe(false);
    expect(document.activeElement).toBe(document.body);
    expect(history.state.collectionJournal).toBeUndefined();
  } finally {
    controller.abort();
    localStorage.removeItem(key);
    history.replaceState(old, "");
  }
});

it("shows both public reading groups without private indexes or tools", async () => {
  const { start, library, index, routes, cards } = setup("", { readingOnly: true });
  const cover = "er:weapon:3090000";
  library.mockResolvedValue({ ...edition, items: [
    { ...series, chapters: [{ ...chapter, entries: [second, cover] }] }, theme,
  ] });
  start();
  await ready();
  expect(library).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, true);
  expect(index).not.toHaveBeenCalled();
  expect(routes).not.toHaveBeenCalled();
  expect(titles()).toEqual(["主题阅读", "收集一览"]);
  expect([...document.querySelectorAll("h3")].map(el => el.textContent)).toEqual(["群星", "传说武器"]);
  expect(cards).toHaveBeenCalledWith([cover], expect.any(AbortSignal), edition.build_id);
  expect(document.querySelector('a[href$="set=stars"] .topic-emblem')).toBeNull();
  expect(document.querySelector(".home-topic .entry-sigil")).toBeNull();
});

it("uses each topic’s own representative entry even if the opening chapter starts with another item", async () => {
  const { start, library, cards } = setup("", { readingOnly: true });
  const picks = [
    [shield, "er:weapon:30510000"], [storm, "er:gem:12300"], [whip, "er:weapon:20060000"],
    [{ ...theme, slug: "kicks-and-fists" }, "er:gem:200000"],
  ] as const;
  library.mockResolvedValue({ ...edition, items: picks.map(([item, id]) => ({
    ...item, chapters: [chapter, { ...chapter, entries: [id] }],
  })) });
  start();
  await ready();
  expect(cards).toHaveBeenCalledTimes(1);
  for (const [item, id] of picks) {
    const link = document.querySelector(`a[href$="set=${item.slug}"]`)!;
    expect(link.querySelector<HTMLElement>("[data-cover]")?.dataset.cover).toBe(id);
    expect(link.textContent).not.toContain("→");
  }
});

it("keeps the link as text when a known topic no longer lists its cover", async () => {
  const { start, library, cards } = setup("", { readingOnly: true });
  library.mockResolvedValue({ ...edition, items: [shield] });
  start();
  await ready();
  expect(cards).not.toHaveBeenCalled();
  expect(document.querySelector(".home-topic h3")?.textContent).toBe(shield.title);
  expect(document.querySelector(".home-topic .topic-emblem")).toBeNull();
});

it("keeps a public collection's article links, selection and return without acquisition requests", async () => {
  const from = "#/entry/" + encodeURIComponent(second);
  const { start, library, index, routes, cards, write } = setup("set=legendary-armaments&pick=" + second,
    { readingOnly: true, from });
  start();
  await ready();
  expect(library).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, true);
  expect(cards).toHaveBeenCalledWith([first, second], expect.any(AbortSignal), edition.build_id);
  expect(index).not.toHaveBeenCalled();
  expect(routes).not.toHaveBeenCalled();
  expect(document.querySelector<HTMLAnchorElement>(".topic-home")?.hash).toBe(from);
  const selected = document.querySelector<HTMLAnchorElement>(".topic-article[aria-current]")!;
  expect(selected.hash).toBe(from);
  expect(document.querySelector("[data-acquisition-id]")).toBeNull();
  expect(document.body.textContent).not.toMatch(/获取方式待补|获取|追忆|支线/);
  selected.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  expect(write).toHaveBeenCalledWith(expect.objectContaining({ focus: second, build: edition.build_id }),
    expect.stringContaining("set=legendary-armaments"));
});

it("returns to the newly opened article with its highlight, shareable pick and actual reading position", async () => {
  const query = new URLSearchParams({ set: series.slug, pick: first, extra: "keep" });
  const { start, write } = setup("", { readingOnly: true, query });
  start();
  await ready();
  vi.stubGlobal("scrollY", 641);
  const target = document.querySelectorAll(".topic-article small")[1]!;
  target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const [view, hash] = write.mock.calls[0]!;
  expect(view).toMatchObject({ selected: series.slug, focus: second, build: edition.build_id, y: 641 });
  expect(hash).toBe("#/topic/collections?set=legendary-armaments&pick=er%3Aweapon%3A5&extra=keep");
  expect(query.get("pick")).toBe(first);
  dispose?.();

  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  setup(hash.split("?")[1]!, { readingOnly: true, read: () => view }).start();
  await ready();
  const selected = document.querySelectorAll<HTMLElement>(".topic-article[aria-current]");
  expect(selected).toHaveLength(1);
  expect(selected[0]?.dataset.topicKey).toBe(second);
  expect(document.activeElement).toBe(selected[0]);
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 641 }));
});

it.each(["", "set=legendary-armaments"])("keeps the unpicked history address for %s", async query => {
  const { start, write } = setup(query, { readingOnly: true });
  start();
  await ready();
  const link = document.querySelector<HTMLAnchorElement>(query ? ".topic-article" : ".home-topic")!;
  link.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  expect(write).toHaveBeenCalledWith(expect.objectContaining({ focus: link.dataset.topicKey }),
    "#/topic/collections" + (query ? "?" + query : ""));
});

it.each([false, true])("returns to the mobile preview button after reading another article, picked=%s", async picked => {
  vi.stubGlobal("innerWidth", 390);
  const push = vi.spyOn(history, "pushState").mockImplementation(() => {});
  const query = new URLSearchParams({ set: series.slug });
  if (picked) query.set("pick", first);
  const { start, write } = setup("", { query, readingOnly: true });
  start();
  await ready();
  document.querySelector(".topic-article")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  write.mockClear();
  vi.stubGlobal("scrollY", 690);
  const selector = `button[data-preview-id="${second}"]`;
  document.querySelector<HTMLButtonElement>(selector)!.click();
  expect(write).toHaveBeenCalledOnce();
  expect(write).toHaveBeenCalledBefore(push);
  const [view, hash] = write.mock.calls[0]!;
  expect(view).toMatchObject({ selected: series.slug, y: 690, build: edition.build_id });
  expect(hash).toBe("#/topic/collections?set=" + series.slug + (picked ? "&pick=" + encodeURIComponent(second) : ""));
  expect(query.get("pick")).toBe(picked ? first : null);
  dispose?.();

  vi.stubGlobal("scrollY", 0);
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  setup(hash.split("?")[1]!, { readingOnly: true, read: () => view }).start();
  await ready();
  expect(document.activeElement).toBe(document.querySelector(selector));
  expect(document.querySelector<HTMLElement>(".topic-article[aria-current]")?.dataset.topicKey).toBe(picked ? second : undefined);
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 690 }));
});

it.each([["language", 0], ["language", 420], ["library", 420]] as const)(
  "keeps the current viewport on a %s change at %i without changing the shared pick", async (action, y) => {
    const query = "set=" + series.slug + "&pick=" + encodeURIComponent(second) + "&extra=keep";
    const hash = "#/topic/collections?" + query;
    const shell = document.createElement("div");
    shell.className = "app-shell";
    shell.innerHTML = '<button class="lang-toggle"></button><button class="dataset-picker__trigger"></button>';
    const host = shell.appendChild(document.createElement("main"));
    document.body.append(shell);
    const language = action === "language";
    let view: TopicView | undefined = language ? {
      id: "collections", selected: series.slug, build: edition.build_id, focus: second, y: 960, offset: 0,
    } : undefined;
    let save: ((locale?: boolean) => void) | undefined;
    const { start, write } = setup(query, {
      read: () => view, onPosition: fn => { save = fn; }, readingOnly: true,
    });
    write.mockImplementation(value => { view = value; });
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    start(host);
    await ready();
    if (language) expect(document.activeElement).toBe(host.querySelector("[aria-current]"));
    scroll.mockClear();
    vi.stubGlobal("scrollY", y);
    let top = 210;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      return new DOMRect(0, this.dataset.topicKey === first ? top : -100, 100, 48);
    });
    window.dispatchEvent(new Event("scroll"));
    expect(write).not.toHaveBeenCalled();
    history.replaceState({}, "", hash);
    save?.(language);
    expect(write).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ y, selected: series.slug }), hash);
    expect(host.querySelector<HTMLElement>("[aria-current]")?.dataset.topicKey).toBe(second);
    dispose?.();
    if (language) setLocale("en", false);
    const moved = language ? 84 : 0;
    vi.stubGlobal("scrollY", 32);
    top += y + moved - 32;
    start(host);
    await ready();
    expect(document.activeElement).toBe(shell.querySelector(language ? ".lang-toggle" : ".dataset-picker__trigger"));
    expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: y ? y + moved : 0, behavior: "instant" });
    expect(host.querySelector<HTMLElement>("[aria-current]")?.dataset.topicKey).toBe(second);
    host.addEventListener("click", event => event.preventDefault(), { once: true });
    host.querySelector<HTMLAnchorElement>(".topic-article")!.click();
    expect(view?.focus).toBe(first);
    expect(view?.toolbar).toBeUndefined();
  },
);

it("uses the desktop preview position at promotion and accounts for the disappearing column", async () => {
  vi.stubGlobal("innerWidth", 1440);
  const { start, write } = setup("set=legendary-armaments");
  start();
  await ready();
  const trigger = document.querySelector<HTMLButtonElement>(".topic-preview")!;
  trigger.click();
  expect(write).not.toHaveBeenCalled();
  vi.stubGlobal("scrollY", 450);
  vi.spyOn(trigger, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 260, 50, 40));
  document.body.addEventListener("click", event => event.preventDefault(), { once: true });
  document.querySelector<HTMLAnchorElement>(".wiki-reader [data-promote]")!.click();
  expect(write).toHaveBeenCalledOnce();
  const [view] = write.mock.calls[0]!;
  dispose?.();

  vi.stubGlobal("scrollY", 0);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 610, 50, 40));
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  setup("set=legendary-armaments", { read: () => view }).start();
  await ready();
  expect(document.activeElement).toBe(document.querySelector(".topic-preview"));
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 350 }));
});

it.each([[theme.slug, edition.build_id], [series.slug, "old-build"]])(
  "honours the direct pick over another collection or edition (%s, %s)", async (selected, build) => {
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const { start, write } = setup("set=legendary-armaments&pick=" + second, {
      readingOnly: true, read: () => ({ id: "collections", selected, build, focus: first, y: 123, offset: 0 }),
    });
    start();
    await ready();
    expect(document.querySelector<HTMLElement>(".topic-article[aria-current]")?.dataset.topicKey).toBe(second);
    expect(scroll).not.toHaveBeenCalled();
    expect(write).not.toHaveBeenCalled();
  },
);

it.each(["remembrances", "quest-choices"] as const)("blocks a private %s deep link in reading mode", topic => {
  const { start, api, library, index, cards, routes } = setup("", { readingOnly: true, topic });
  const read = vi.spyOn(api, "readTopic");
  start();
  expect(document.querySelector<HTMLAnchorElement>(".topic-home")?.hash).toBe("#/topic/collections");
  expect(document.body.textContent).not.toMatch(/追忆|支线/);
  for (const call of [library, index, cards, routes, read]) expect(call).not.toHaveBeenCalled();
});

it("rejects stale public summaries without retrying private routes", async () => {
  const fetcher = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json({ ...edition, items: [series] }))
    .mockResolvedValueOnce(Response.json({
      ...edition, schema_version: "entry-summary-v1", build_id: "other", missing_ids: [],
      items: [first, second].map(entity_id => ({ entity_id, name_zh: "旧版", entity_type: "weapon" })),
    }));
  dispose = mountTopic(document.body, {
    api: new ApiClient({ fetcher }), topic: "collections", readingOnly: true,
    query: new URLSearchParams("set=legendary-armaments"), read: () => undefined,
    write: vi.fn(), feedback: Promise.resolve(false), openItem: vi.fn(),
  });
  await vi.waitFor(() => expect(document.querySelector(".topic-page button")?.textContent).toBe("重试"));
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/v1/reading/collections", "/v1/entries/summary"]);
  expect(document.querySelector(".collection-item")).toBeNull();
  expect(document.body.textContent).not.toContain("旧版");
});

it("hides indexes from a different edition without dropping the editorial articles", async () => {
  const { start, index } = setup("");
  index.mockResolvedValueOnce({ ...edition, build_id: "other", items: [
    { id: "remembrances", availability: "available", total: 25, article_total: 50, relation_total: 50 },
  ] });
  start();
  await ready();
  expect(titles()).toEqual(["主题阅读", "收集一览"]);
  expect(document.body.textContent).not.toContain("追忆");
});

it.each(["zh", "en"] as const)("keeps the first acquisition and its return link without clue totals (%s)", async locale => {
  setLocale(locale, false);
  const en = locale === "en";
  const { start, cards, index, routes, write } = setup("set=legendary-armaments&pick=" + second);
  start();
  await ready();
  expect(index).not.toHaveBeenCalled();
  expect(cards).toHaveBeenCalledWith([first, second], expect.any(AbortSignal), edition.build_id);
  expect(routes).toHaveBeenCalledWith(series, edition.build_id, expect.any(AbortSignal));
  expect(document.querySelector(".topic-title h1")?.textContent).toBe(en ? series.title_en : series.title);
  expect(document.querySelector(".topic-title .topic-note")?.textContent).toBe(en ? "Base game" : "本篇");
  expect(document.querySelector(".collection-lead")?.textContent).toBe(en ? series.lead_en : series.lead);
  expect(document.querySelector("[aria-current]")?.textContent).toContain(en ? "Blade" : "刀");
  const [a, b] = document.querySelectorAll(".collection-item");
  expect(a?.querySelector(".topic-note")?.textContent).toBe(en ? "Altus · Boss Reward" : "亚坛高原 · 首领奖励");
  expect(b?.textContent).toContain(en ? "Acquisition unknown" : "获取方式未知");
  expect(b?.querySelector("a.text-link")).toBeNull();
  const anchor = a!.querySelector<HTMLAnchorElement>("a.text-link")!;
  expect(new URLSearchParams(anchor.hash.split("?")[1]).get("record")).toBe(acquisition_id);
  anchor.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  expect(write).toHaveBeenCalledWith(expect.objectContaining({ focus: first + "/get", build: edition.build_id }),
    "#/topic/collections?set=legendary-armaments&pick=er%3Aweapon%3A3");
});

it("restores the obtained item focus only within its own edition and series", async () => {
  const restore = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const { start } = setup("set=legendary-armaments", {
    read: () => ({ id: "collections", selected: series.slug, focus: first + "/get", build: edition.build_id, y: 250, offset: 0 }),
  });
  start();
  await ready();
  expect((document.activeElement as HTMLElement).dataset.topicKey).toBe(first + "/get");
  expect(restore).toHaveBeenCalledWith(expect.objectContaining({ top: 250 }));
});

it("returns to the same article when its acquisition link is no longer available", async () => {
  const query = "set=" + series.slug;
  const { start, write } = setup(query);
  start();
  await ready();
  vi.stubGlobal("scrollY", 418);
  document.querySelector("[data-acquisition-id]")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  const [view] = write.mock.calls[0]!;
  dispose?.();

  vi.stubGlobal("scrollY", 0);
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const next = setup(query, { read: () => view });
  next.routes.mockRejectedValueOnce(new Error("unavailable"));
  next.start();
  await ready();
  expect(document.querySelector("[data-acquisition-id]")).toBeNull();
  expect(document.activeElement).toBe(document.querySelector(".topic-article"));
  expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 418 }));
  expect(next.write).not.toHaveBeenCalled();
});

it.each([[591, 0, 420], [-140, 0, 0], [28, 64, 64]])(
  "keeps a preview at old top %i visible with a %i px sticky header", async (top, header, expected) => {
    vi.stubGlobal("innerHeight", 460);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 840, 70, 40));
    const style = document.createElement("div").style;
    style.setProperty("--atlas-header-height", header + "px");
    vi.spyOn(window, "getComputedStyle").mockReturnValue(style);
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    setup("set=stars", { read: () => ({
      id: "collections", selected: theme.slug, focus: first + "/preview", build: edition.build_id, top, y: 390, offset: 0,
    }) }).start();
    await ready();
    expect(document.activeElement).toBe(document.querySelector(".topic-preview"));
    expect(scroll).toHaveBeenCalledWith(expect.objectContaining({ top: 840 - expected }));
  },
);

it("starts keyboard navigation at the linked article on a fresh pick", async () => {
  setup("set=stars&pick=" + second, { readingOnly: true }).start();
  await ready();
  expect(document.activeElement).toBe(document.querySelector(".topic-article[aria-current]"));
});

it("leaves keyboard focus and scroll alone if the user has already moved on while loading", async () => {
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  setup("set=stars&pick=" + first, { read: () => ({
    id: "collections", selected: theme.slug, focus: first, build: edition.build_id, y: 300, offset: 0,
  }) }).start();
  const home = document.querySelector<HTMLAnchorElement>(".topic-home")!;
  home.focus();
  await ready();
  expect(document.activeElement).toBe(home);
  expect(scroll).not.toHaveBeenCalled();
});

it("reads bilingual editorial chapters without claiming completeness or fetching item routes", async () => {
  setLocale("en", false);
  const { start, routes } = setup("set=stars");
  start();
  await ready();
  expect(titles()).toEqual(["Castle"]);
  expect(document.body.textContent).toContain("Start here");
  expect(document.body.textContent).toContain("Sword");
  expect(document.querySelector(".topic-title")?.textContent).toBe("Stars");
  expect(document.querySelector(".topic-title [role=status]")).toBeNull();
  expect(routes).not.toHaveBeenCalled();
});

it("keeps the list readable when only the acquisition projection is unavailable", async () => {
  const { start, routes } = setup("set=legendary-armaments");
  routes.mockRejectedValueOnce(new Error("unavailable"));
  start();
  await ready();
  expect(document.querySelectorAll(".collection-item")).toHaveLength(2);
  expect(document.querySelector("[data-acquisition-id]")).toBeNull();
  expect(document.body.textContent).not.toMatch(/获取方式待补|获取方式未知/);
  const row = document.querySelector(".collection-item");
  const retry = document.querySelector<HTMLButtonElement>(".topic-retry")!;
  expect(retry.textContent).toBe("重试获取方式");
  retry.focus();
  retry.click();
  retry.click();
  await vi.waitFor(() => expect(document.querySelector("[data-acquisition-id]")).toBeTruthy());
  expect(routes).toHaveBeenCalledTimes(2);
  expect(document.querySelector(".collection-item")).toBe(row);
  expect(document.activeElement).toBe(row?.querySelector(".topic-article"));
});

it("does not render incomplete card sets as a complete collection", async () => {
  const { start, cards } = setup("set=legendary-armaments");
  cards.mockResolvedValueOnce(new Map());
  start();
  await vi.waitFor(() => expect(document.querySelector(".topic-page button")?.textContent).toBe("重试"));
  expect(document.querySelector(".collection-item")).toBeNull();
  expect(document.querySelector(".topic-title [role=status]")?.textContent).toBe("专题暂时无法打开。");
  expect(document.body.textContent).not.toContain("全 2 件");
});

it("does not issue batch requests for unknown or cancelled topics", async () => {
  const opts = setup("set=unavailable");
  opts.start();
  await vi.waitFor(() => expect(document.body.textContent).toContain("未收录"));
  expect(opts.cards).not.toHaveBeenCalled();
  dispose?.();
  const next = setup("set=stars");
  next.start();
  dispose?.();
  await Promise.resolve();
  await Promise.resolve();
  expect(next.cards).not.toHaveBeenCalled();
  expect(document.querySelector(".collection-content")).toBeNull();
});

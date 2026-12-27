import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { Collection, CollectionAcquisitions } from "../api/wiki-topics";
import { setLocale } from "../i18n";
import { mountTopic, type TopicOptions } from "./page";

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
const acquisition_id = "er-ap:1:9:" + first;
const clues: CollectionAcquisitions = {
  ...edition, slug: series.slug, items: [
    { entity_id: first, records: [{ acquisition_id, region: "Altus", region_zh: "亚坛高原", acquisition_type: "boss_reward" }] },
    { entity_id: second, records: [] },
  ],
};

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  document.body.replaceChildren();
  setLocale("zh", false);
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
  const start = () => {
    dispose = mountTopic(document.body, {
      api, topic: "collections", query: new URLSearchParams(query), read: () => undefined, write,
      feedback: Promise.resolve(false), openItem: vi.fn(), ...overrides,
    });
  };
  return { start, api, routes, library, index, cards, write };
}

const titles = () => Array.from(document.querySelectorAll("h2"), node => node.textContent);
const ready = () => vi.waitFor(() => expect(document.querySelector(".collection-content")).toBeTruthy());

it("keeps open themes, complete sets and quest reference distinct", async () => {
  const { start, routes } = setup("");
  start();
  await ready();
  expect(titles()).toEqual(["主题阅读", "收集一览", "支线查阅"]);
  expect([...document.querySelectorAll("h3")].map(el => el.textContent))
    .toEqual(["群星", "全追忆", "传说武器", "支线分歧与错过"]);
  expect(routes).not.toHaveBeenCalled();
});

it("shows both public reading groups without private indexes or tools", async () => {
  const { start, library, index, routes, cards } = setup("", { readingOnly: true });
  start();
  await ready();
  expect(library).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, true);
  expect(index).not.toHaveBeenCalled();
  expect(routes).not.toHaveBeenCalled();
  expect(titles()).toEqual(["主题阅读", "收集一览"]);
  expect([...document.querySelectorAll("h3")].map(el => el.textContent)).toEqual(["群星", "传说武器"]);
  expect(cards).toHaveBeenCalledWith(expect.arrayContaining([first]), expect.any(AbortSignal), edition.build_id);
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

it("shows only recorded clues for the selected edition and saves the precise link for return", async () => {
  const { start, cards, index, routes, write } = setup("set=legendary-armaments&pick=" + second);
  start();
  await ready();
  expect(index).not.toHaveBeenCalled();
  expect(cards).toHaveBeenCalledWith([first, second], expect.any(AbortSignal), edition.build_id);
  expect(routes).toHaveBeenCalledWith(series, edition.build_id, expect.any(AbortSignal));
  expect(document.querySelector("[aria-current]")?.textContent).toContain("刀");
  const [a, b] = document.querySelectorAll(".collection-item");
  expect(a?.textContent).toContain("亚坛高原");
  expect(b?.textContent).toContain("获取方式待补");
  expect(b?.querySelector("a.text-link")).toBeNull();
  const anchor = a!.querySelector<HTMLAnchorElement>("a.text-link")!;
  expect(new URLSearchParams(anchor.hash.split("?")[1]).get("record")).toBe(acquisition_id);
  anchor.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  expect(write).toHaveBeenCalledWith(expect.objectContaining({ focus: first + "/get", build: edition.build_id }),
    expect.stringContaining("set=legendary-armaments"));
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

it("reads bilingual editorial chapters without claiming completeness or fetching item routes", async () => {
  setLocale("en", false);
  const { start, routes } = setup("set=stars");
  start();
  await ready();
  expect(titles()).toEqual(["Castle"]);
  expect(document.body.textContent).toContain("Start here");
  expect(document.body.textContent).toContain("Sword");
  expect(document.querySelector(".topic-title")?.textContent).not.toContain("Base game");
  expect(routes).not.toHaveBeenCalled();
});

it("keeps the list readable when only the acquisition projection is unavailable", async () => {
  const { start, routes } = setup("set=legendary-armaments");
  routes.mockRejectedValueOnce(new Error("unavailable"));
  start();
  await ready();
  expect(document.querySelectorAll(".collection-item")).toHaveLength(2);
  expect(document.querySelector("[data-acquisition-id]")).toBeNull();
  expect(document.body.textContent).not.toContain("获取方式待补");
});

it("does not render incomplete card sets as a complete collection", async () => {
  const { start, cards } = setup("set=legendary-armaments");
  cards.mockResolvedValueOnce(new Map());
  start();
  await vi.waitFor(() => expect(document.querySelector(".topic-page button")?.textContent).toBe("重试"));
  expect(document.querySelector(".collection-item")).toBeNull();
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

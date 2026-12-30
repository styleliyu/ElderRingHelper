import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntrySummaryItem } from "../api/types";
import { rememberReading } from "../entry-reading";
import { collectionHash } from "../home/topics";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { attachTopicLinks } from "./topic-links";

const actor = "er:npc:141300", spirit = "er:goods:2218000", current = "er:goods:2203000";
const title = { name_zh: "“火焰骑士”昆兰", name_en: "Fire Knight Queelign" };
const chapter = {
  label: "再遇昆兰", label_en: "Meeting Queelign Twice", blurb: "导读", blurb_en: "Passage",
  entries: [actor, current, spirit],
};
const theme = {
  slug: "fire-knights", title: "火焰骑士", title_en: "Fire Knights", lead: "导言", lead_en: "Lead",
  target: 0, chapters: [chapter, { ...chapter, entries: ["er:weapon:3"] }],
};

function setup() {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  detail.entry.entity_id = current;
  detail.entry.description = null;
  detail.sections = [];
  detail.catalog_navigation = { filters: [{ facet: "types", value: "spirit_ash" }], peers: [] };
  const root = document.createElement("section");
  root.innerHTML = '<div data-section-kind="overview"><a href="#/search">All entries</a></div>';
  const api = new ApiClient({ mode: "fixture" });
  const edition = { dataset_id: "eldenring" as const, build_id: detail.build_id, items: [theme] };
  const library = vi.spyOn(api, "wikiCollections").mockResolvedValue(edition);
  const values = new Map<string, EntrySummaryItem>([
    [spirit, { ...title, entity_id: spirit, entity_type: "spirit_ash" }],
    [actor, { ...title, entity_id: actor, entity_type: "character" }],
  ]);
  const summaries = vi.spyOn(api, "entrySummaries").mockResolvedValue(values);
  const controller = new AbortController();
  const start = (reading = true) => attachTopicLinks(root, api, detail, controller.signal, reading);
  return { root, start, summaries, controller, detail, values, library, edition };
}

afterEach(() => {
  setLocale("zh", false);
  vi.restoreAllMocks();
});

it.each([true, false])("keeps skill topics outside collapsed source evidence (with skill section %s)", async skill => {
  const { start, root, library, edition } = setup();
  root.innerHTML = (skill ? '<section data-section-kind="skill"></section>' : "")
    + '<details data-section-kind="evidence"><summary>Sources</summary></details>';
  const slugs = ["first", "second", "third", "fourth"];
  library.mockResolvedValueOnce({ ...edition, items: slugs.map(slug => ({ ...theme, slug })) });
  await start(false);
  expect(root.querySelector('[data-section-kind="evidence"] a')).toBeNull();
  const host = root.querySelector("section") ?? root;
  expect(host.querySelectorAll(":scope > a")).toHaveLength(0);
  expect(host.querySelectorAll(".more-topics")).toHaveLength(1);
  const panel = host.querySelector<HTMLDetailsElement>(":scope > .entry-topics")!;
  expect(panel.open).toBe(false);
  const summary = panel.querySelector("summary")!;
  expect(summary.textContent).toBe("相关专题");
  summary.click();
  expect(panel.open).toBe(true);
  const links = [...panel.querySelectorAll("a")];
  expect(links.map(link => link.hash)).toEqual(slugs.map(slug => collectionHash(slug, current)));
  summary.click();
  expect(panel.open).toBe(false);
});

it.each([true, false])("prioritizes a named chapter before deduplicating its companions (summaries %s)", async available => {
  const { root, detail, start, library, summaries, edition } = setup();
  delete detail.catalog_navigation;
  Object.assign(detail.entry, { availability: "available", name_zh: "昆兰的骨灰" });
  const items = ["other", "lead", "named", "also", "another", "last"].map(slug => ({
    ...theme, slug, chapters: [{
      ...chapter, label: slug === "named" ? "怎样获得昆兰的骨灰" : chapter.label,
      entries: slug === "lead" ? [current, actor] : chapter.entries,
    }],
  }));
  library.mockResolvedValueOnce({ ...edition, items });
  if (!available) summaries.mockRejectedValueOnce(new Error("unavailable"));
  await start(false);
  await vi.waitFor(() => expect(root.querySelector(".entry-topics")).not.toBeNull());
  const primary = root.querySelectorAll<HTMLAnchorElement>(".entry-topics > div > a");
  expect([...primary].map(a => a.dataset.passage)).toEqual(["named", "lead", "other", "also"]);
  expect(primary[0]!.title).toBe("怎样获得昆兰的骨灰");
  const more = root.querySelector<HTMLDetailsElement>(".entry-topics > details")!;
  expect(more.open).toBe(false);
  more.querySelector("summary")!.click();
  expect([...more.querySelectorAll("div > a")].map(a => a.getAttribute("data-passage"))).toEqual(["another", "last"]);
  expect(root.querySelectorAll(".topic-related")).toHaveLength(available ? 1 : 0);
  if (available) expect(primary[0]!.parentElement!.querySelectorAll(".topic-siblings a")).toHaveLength(2);
});

it("prefers the main subject when several chapters name the same item", async () => {
  const { root, detail, start, library, edition } = setup();
  delete detail.catalog_navigation;
  Object.assign(detail.entry, { availability: "available", name_zh: "昆兰的骨灰" });
  const items = ["旁支与昆兰的骨灰", "昆兰的骨灰与分支"].map((label, index) => ({
    ...theme, slug: index ? "main" : "aside",
    chapters: [{ ...chapter, label, entries: index ? [current, actor] : [actor, current] }],
  }));
  library.mockResolvedValueOnce({ ...edition, items });
  await start(false);
  await vi.waitFor(() => expect(root.querySelector(".topic-related")?.getAttribute("data-passage")).toBe("main"));
  expect(root.querySelector(".entry-topic-link")?.getAttribute("title")).toBe("昆兰的骨灰与分支");
  expect(root.querySelectorAll(".topic-siblings a")).toHaveLength(1);
});

it("inserts late recommendations below a character's quest without changing the intro or its open steps", async () => {
  const { root, start, detail, summaries } = setup();
  delete detail.catalog_navigation;
  detail.entry.availability = "available";
  root.innerHTML = '<section data-section-kind="biography"><p>人物介绍</p></section>'
    + '<details open data-section-kind="questline"><summary>人物支线</summary><a>任务步骤</a></details>'
    + '<details data-section-kind="evidence"><summary>资料来源</summary></details>';
  let finish!: () => void;
  summaries.mockReturnValueOnce(new Promise(resolve => { finish = () => resolve(new Map()); }));
  await start(false);
  expect(root.querySelector(".entry-topics")).toBeNull();
  finish();
  await vi.waitFor(() => expect(root.querySelector(".entry-topics")).not.toBeNull());
  expect(root.querySelector("section")?.textContent).toBe("人物介绍");
  expect(root.querySelector<HTMLAnchorElement>("details[open] + .entry-topics a")?.hash)
    .toBe(collectionHash(theme.slug, current));
  expect(root.querySelector('.entry-topics + [data-section-kind="evidence"]')).not.toBeNull();
});

it("keeps the first two passages readable when the public catalog has no description", async () => {
  const { start, root, library, edition } = setup();
  library.mockResolvedValueOnce({ ...edition, items: ["first", "second", "third", "fourth"].map(slug => ({ ...theme, slug })) });
  await start();
  expect(root.querySelectorAll(".catalog-reading > a")).toHaveLength(2);
  expect(root.querySelectorAll(".catalog-reading > p")).toHaveLength(2);
  expect(root.querySelectorAll(".catalog-reading > .more-topics > a")).toHaveLength(2);
  expect(root.querySelector(".more-topics summary")?.textContent).toBe("更多相关专题");
});

it.each(["new", "topic", "sibling", "preview", "old", "moved"])("restores the relevant topic and same-section links (%s)", async mode => {
  const { start, root, detail } = setup();
  delete detail.catalog_navigation;
  detail.entry.availability = "available";
  root.className = "detail-sections";
  root.innerHTML = '<section id="section-biography" data-section-kind="biography"><p>人物介绍</p></section>';
  document.body.append(root);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const old = history.state;
  const href = location.href;
  const reading = {
    owner: "eldenring", entity: current, build: mode === "old" ? "older" : detail.build_id, y: 40,
    passage: theme.slug, preview: mode === "preview",
    focus: mode === "topic" ? collectionHash(theme.slug, current) : mode === "preview" ? spirit : entryHash(spirit),
  };
  history.replaceState(mode === "new" ? {} : { reading }, "", "/ui/?dataset=eldenring" + entryHash(current));
  const restore = rememberReading(root, "eldenring", detail, history, location);
  try {
    if (mode === "moved") window.dispatchEvent(new Event("wheel"));
    await start(false);
    await vi.waitFor(() => expect(root.querySelector(".topic-related")).not.toBeNull());
    expect(root.querySelector("section > p + .entry-topics > summary")?.textContent).toBe("相关专题");
    const panel = root.querySelector<HTMLDetailsElement>(".entry-topics")!;
    const siblings = panel.querySelector<HTMLDetailsElement>(".topic-related")!;
    expect(siblings.querySelector("summary")?.textContent).toBe("同节词条");
    expect(panel.open).toBe(["topic", "sibling", "preview"].includes(mode));
    expect(siblings.open).toBe(["sibling", "preview"].includes(mode));
    expect(panel.querySelector("a")?.hash).toBe(collectionHash(theme.slug, current));
    expect([...siblings.querySelectorAll("a")].map(a => a.hash)).toEqual([entryHash(actor), entryHash(spirit)]);
    expect([...siblings.querySelectorAll("button")].map(b => b.dataset.previewId)).toEqual([actor, spirit]);
    const target = mode === "topic" ? panel.querySelector("a")
      : mode === "preview" ? siblings.querySelectorAll("button")[1]
      : mode === "sibling" ? siblings.querySelectorAll("a")[1] : document.body;
    expect(document.activeElement).toBe(target);
  } finally {
    restore.dispose();
    history.replaceState(old, "", href);
  }
});

it.each(["zh", "en"] as const)("offers only same-section neighbours in editorial order (%s)", async lang => {
  setLocale(lang, false);
  const { start, root, summaries, detail, controller } = setup();
  await start();
  await vi.waitFor(() => expect(root.querySelectorAll(".topic-siblings a")).toHaveLength(2));
  expect(summaries).toHaveBeenCalledExactlyOnceWith([actor, spirit], controller.signal, detail.build_id);
  expect(root.querySelector(".catalog-reading + a")?.getAttribute("href")).toBe("#/search");
  expect(root.querySelector(".catalog-reading > p")?.textContent).toBe(lang === "en" ? "Passage" : "导读");
  const links = [...root.querySelectorAll<HTMLAnchorElement>(".topic-siblings a")];
  expect(links.map(a => a.hash)).toEqual([entryHash(actor), entryHash(spirit)]);
  const kinds = lang === "en" ? ["Character", "Spirit Ash"] : ["人物", "骨灰"];
  const names = kinds.map(kind => kind + " " + (lang === "en" ? title.name_en : title.name_zh));
  expect(links.map(a => a.textContent)).toEqual(names);
  const previews = [...root.querySelectorAll<HTMLButtonElement>(".topic-siblings button")];
  expect(previews.map(p => p.dataset.previewId)).toEqual([actor, spirit]);
  expect(previews.map(p => p.getAttribute("aria-label"))).toEqual(names.map(name => (lang === "en" ? "Preview " : "预览") + name));
});

it.each(["missing", "foreign", "untitled", "untranslated", "aborted", "error"])("preserves the passage without partial links (%s)", async mode => {
  const { start, root, values, summaries, controller } = setup();
  if (mode === "missing") values.delete(spirit);
  if (mode === "foreign") values.get(spirit)!.entity_id = current;
  if (mode === "untitled") Object.assign(values.get(spirit)!, { name_zh: " ", name_en: "" });
  if (mode === "untranslated") {
    setLocale("en", false);
    values.get(spirit)!.name_en = null;
  }
  if (mode === "aborted") summaries.mockImplementationOnce(async () => { controller.abort(); return values; });
  if (mode === "error") summaries.mockRejectedValueOnce(new Error("unavailable"));
  await start();
  await Promise.resolve();
  expect(summaries).toHaveBeenCalledOnce();
  expect(root.querySelector(".catalog-reading > p")?.textContent).toBe(mode === "untranslated" ? "Passage" : "导读");
  expect(root.querySelector(".topic-siblings")).toBeNull();
});

it.each(["local", "other-build", "other-dataset", "outside-topic"])("avoids extra lookups for %s", async mode => {
  const { start, root, library, summaries, edition, detail } = setup();
  if (mode === "other-build") library.mockResolvedValueOnce({ ...edition, build_id: "previous" });
  if (mode === "other-dataset") Object.assign(edition, { dataset_id: "another" });
  if (mode === "outside-topic") detail.entry.entity_id = "er:goods:1";
  await start(mode !== "local");
  expect(summaries).not.toHaveBeenCalled();
  expect(root.querySelectorAll(".entry-topic-link")).toHaveLength(mode === "local" ? 1 : 0);
});

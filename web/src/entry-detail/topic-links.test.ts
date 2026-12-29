import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntrySummaryItem } from "../api/types";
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
  library.mockResolvedValueOnce({ ...edition, items: ["first", "second", "third", "fourth"].map(slug => ({ ...theme, slug })) });
  await start(false);
  expect(root.querySelector('[data-section-kind="evidence"] a')).toBeNull();
  expect((root.querySelector("section") ?? root).querySelectorAll(":scope > a")).toHaveLength(2);
  expect(root.querySelectorAll(".more-topics a")).toHaveLength(2);
  expect(root.querySelector(".more-topics summary")?.textContent).toBe("更多相关专题");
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

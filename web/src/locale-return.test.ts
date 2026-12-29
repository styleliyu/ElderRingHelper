import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "./api/client";
import { createApp } from "./app";
import { setLocale, type Locale } from "./i18n";
import { entryHash } from "./router";

const id = "er:weapon:dark-moon-greatsword";
const topic = "#/topic/collections?set=sky";
const root = document.createElement("div");
let dispose: (() => void) | undefined;

function openTopic(query: string) {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
    { id: "eldenring", label: "原版", available: true, capabilities: { reading_collections: true } },
  ] });
  vi.spyOn(api, "wikiCollections").mockResolvedValue({
    dataset_id: "eldenring", build_id: "edition", items: [{
      slug: "sky", title: "夜空", title_en: "Night sky", lead: "群星", lead_en: "Stars", target: 0,
      chapters: [{ label: "月", label_en: "Moon", blurb: "月光", blurb_en: "Moonlight", entries: [id] }],
    }],
  });
  vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map([
    [id, { entity_id: id, entity_type: "weapon", name_zh: "暗月大剑", name_en: "Dark Moon Greatsword" }],
  ]));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  history.replaceState({ topicFrom: "#/search?q=moon" }, "", "/ui/" + query + topic);
  document.body.append(root);
  dispose = createApp(root, { api });
}

afterEach(() => {
  dispose?.();
  root.replaceChildren();
  root.remove();
  localStorage.removeItem("elden-rag:locale:v1");
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

const click = (selector: string) => root.querySelector<HTMLElement>(selector)!.click();
const heading = (selector: string, title: string) => vi.waitFor(() => {
  expect(root.querySelector(selector)?.textContent).toBe(title);
});

it.each([
  ["&lang=en", "en", "zh"],
  ["&lang=zh", "zh", "en"],
  ["", "zh", "en"],
] as const)("keeps a manual locale across topic and entry history from ?dataset=eldenring%s", async (suffix, initial, next) => {
  const titles = { zh: "夜空", en: "Night sky" };
  const names = { zh: "暗月大剑", en: "Dark Moon Greatsword" };
  const query = "?dataset=eldenring&ref=sky";
  const search = (lang: Locale) => query + (lang === "en" ? "&lang=en" : "");
  setLocale(suffix ? next : initial);
  openTopic(query + suffix);
  await heading(".topic-title h1", titles[initial]);
  expect(location.search).toBe(query + suffix);
  click(".topic-article");
  expect(location.hash).toBe(entryHash(id));
  expect(root.querySelector(".content-panel [data-state=loading]")).not.toBeNull();
  await vi.dynamicImportSettled();
  await heading(".entry-heading h1", names[initial]);
  const length = history.length;
  click(".lang-toggle");
  await heading(".entry-heading h1", names[next]);
  expect(root.querySelector(".entry-back")?.getAttribute("href")).toBe(topic);
  click(".entry-back");
  await heading(".topic-title h1", titles[next]);
  expect(location.search + location.hash).toBe(search(next) + topic);
  expect(history.state).toMatchObject({ topicFrom: "#/search?q=moon", topicView: { focus: id } });
  expect(document.activeElement).toBe(root.querySelector(".topic-article"));

  click(".lang-toggle");
  await heading(".topic-title h1", titles[initial]);
  history.forward();
  await heading(".entry-heading h1", names[initial]);
  expect(location.search + location.hash).toBe(search(initial) + entryHash(id));
  expect(history.state.acquisitionOrigin).toMatchObject({ owner: "eldenring", hash: topic });
  history.back();
  await heading(".topic-title h1", titles[initial]);
  expect(history.length).toBe(length);
});

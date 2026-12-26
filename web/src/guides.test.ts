import { afterEach, expect, it, vi } from "vitest";
import { createApp } from "./app";
import { ApiClient } from "./api/client";
import { fixtureEntryDetail } from "./api/fixtures";
import type { DatasetChoice } from "./api/types";
import { setLocale } from "./i18n";
import { appendGuideSources } from "./entry-detail/source-links";

const guide = {
  id: "reforged-guide", label: "法环重铸 · 玩法指南", label_en: "Elden Ring Reforged · Gameplay Guide",
  available: true, scope: "excerpt" as const,
};
const datasets: DatasetChoice[] = [
  { id: "eldenring", label: "游戏原版", scope: "excerpt", available: true },
  { id: "convergence", label: "法魂 Mod", scope: "excerpt", available: true },
  { id: "the-hollow-throne", label: "重回巅峰 Mod", scope: "overlay", available: true },
  guide,
  { ...guide, id: "graceborne-guide", label: "赐福之裔 · 玩法指南", label_en: "Graceborne · Gameplay Guide" },
  { ...guide, id: "clever-guide", label: "武技 · 玩法指南", label_en: "Clever · Gameplay Guide", available: false },
  { ...guide, id: "legacy-guide", label: "旧资料", label_en: "Legacy", scope: "snapshot" },
];
const response = { default: "eldenring", datasets };
const entity = "er:weapon:dark-moon-greatsword";
const entryPath = "#/entry/" + encodeURIComponent(entity);
const root = document.createElement("div");
let dispose: (() => void) | undefined;

function createFixture(kind = "weapon", withWidgets = false) {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue(response);
  const detail = structuredClone(fixtureEntryDetail(entity)!);
  Object.assign(detail.entry, { detail_kind: kind, entity_type: kind, name_zh: "秋叶", name_en: "Autumn",
    description: "以树叶判断风向。", aliases: [] });
  detail.image = null;
  detail.links = { self: "#", legacy_entity: "#" };
  const source = { url: "https://docs.example.org/guide#autumn", revision: "1.2.3", source_id: "internal_private_id" };
  detail.sections = [
    { kind: "overview", availability: "available", context: {}, data: {}, source_refs: [
      source, source, { ...source, url: "javascript:void(0)" }, { ...source, url: "https://private@domain.example/doc" },
      { ...source, url: "http://insecure.example/" }, { ...source, url: "file:///secret" },
      { ...source, url: "https://docs.example.org/errata", revision: "D:/private/path" },
    ] },
    { kind: "evidence", availability: "available", context: {}, source_refs: [], data: { items: [
      { language: "en", owner_entity_id: "other", text: "Do not borrow this." },
      { language: "en", owner_entity_id: null, text: "No owner." },
      { language: "en", owner_entity_id: entity, text: "Autumn\n\nWatch the leaves to find the wind." },
    ] } },
  ];
  if (withWidgets) {
    detail.links.crafting = "#crafting";
    detail.links.relations = "#relations";
    detail.sections.push({ kind: "relationship_summary", availability: "available", context: {}, data: {}, source_refs: [] });
  }
  vi.spyOn(api, "entryDetail").mockResolvedValue(detail);
  return api;
}

function mount(api: ApiClient, dataset: string, hash: string, locale = "zh") {
  history.replaceState(null, "", "/ui/?dataset=" + dataset + "&lang=" + locale + hash);
  document.body.append(root);
  dispose = createApp(root, { api });
}

function switchTo(id: string) {
  const select = root.querySelector<HTMLSelectElement>(".dataset-selector select")!;
  select.value = id;
  select.dispatchEvent(new Event("change"));
}

afterEach(() => {
  dispose?.();
  root.remove();
  root.replaceChildren();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("limits guide sources to public hosts and published page parameters, retaining version names", () => {
  const urls = [
    "https://example.org/mod?tab=files&file_id=1#notes", "https://manual.example.org/wiki",
    "https://localhost/", "https://test.localhost/", "https://test.local/", "https://test.internal/",
    "https://127.0.0.1/", "https://example.org:443/", "https://example.org:8443/",
    "https://example.org/?secret=test", "https://example.org/?v=", "https://example.org/?t=one&&t=two",
    "https://example.org/?tab=foo%2Fbar", "https://example.org/?" + "v=1&".repeat(8) + "v=1",
    "https://example.org/space here", "https://example.org/" + "q".repeat(1024),
  ];
  const revision = "Clever's Moveset Modpack 26.2 (2026-08-29)";
  appendGuideSources(root, urls.map((url, i) => ({ source_id: "hidden", url, revision: i ? "a".repeat(32) : revision })));
  const links = [...root.querySelectorAll("a")];
  expect(links.map(link => link.href)).toEqual(urls.slice(0, 2));
  expect(links[0]?.textContent).toContain(revision);
  expect(links[1]?.textContent).not.toContain("a".repeat(32));
});

it("groups guide excerpts, keeps the full localized name visible and omits unavailable actions", async () => {
  const api = createFixture();
  const search = vi.spyOn(api, "search");
  const visual = vi.spyOn(api, "visualSearch");
  mount(api, guide.id, "#/search?q=blade&mode=visual&scope=dlc&mod_diff=changed&type=weapon&numeric=%7B%7D", "en");
  await vi.waitFor(() => expect(root.querySelector(".search-results .result-link")).not.toBeNull());
  const select = root.querySelector<HTMLSelectElement>(".dataset-selector select")!;
  expect(select.options).toHaveLength(7);
  expect(select.title).toBe(guide.label_en);
  expect(select.selectedOptions[0]?.label).toBe("Reforged");
  expect(select.selectedOptions[0]?.parentElement?.tagName).toBe("OPTGROUP");
  expect(select.querySelector<HTMLOptionElement>('[value="clever-guide"]')?.disabled).toBe(true);
  expect(root.querySelector(".guide-scope")?.textContent).toContain(guide.label_en);
  expect(root.querySelector(".auxiliary-about__body")?.textContent).toContain(guide.label_en);
  expect(root.querySelector(".auxiliary-about__body")?.textContent).not.toContain("game params");
  expect(root.querySelector('.compare-toggle, a[href^="#/compare"], .icon-trigger, .mod-diff-filter, .numeric-filters')).toBeNull();
  const modes = root.querySelector<HTMLSelectElement>(".search-mode")!;
  expect([...modes.options].map(o => o.value)).toEqual(["text", "name"]);
  expect(modes.value).toBe("text");
  expect(search).toHaveBeenCalledOnce();
  expect(visual).not.toHaveBeenCalled();
  expect(location.hash).toBe("#/search?q=blade&type=weapon");
  expect(api.datasets).toHaveBeenCalledOnce();
});

it("keeps ordinary excerpt mods and non-excerpt suffixes distinct from guide excerpts when switching", async () => {
  const api = createFixture();
  mount(api, "eldenring", "#/search");
  await vi.waitFor(() => expect(root.querySelector(".dataset-selector select")).not.toBeNull());
  switchTo(guide.id);
  expect(location.hash).toBe("#/search");
  expect(root.querySelector(".mod-diff-filter")).toBeNull();
  expect(root.querySelector(".guide-scope")?.textContent).toContain(guide.label);
  for (const id of ["convergence", "legacy-guide"]) {
    switchTo(id);
    expect(location.hash).toContain("mod_diff=changed");
    expect(root.querySelector(".mod-diff-filter")).not.toBeNull();
    expect(root.querySelector(".guide-scope")).toBeNull();
    expect(root.querySelector('.site-nav a[href^="#/compare"]')).not.toBeNull();
  }
});

it.each(["mechanic", "weapon", "skill"])("keeps %s guide text, language and public attribution together", async kind => {
  const api = createFixture(kind);
  mount(api, guide.id, entryPath);
  await vi.dynamicImportSettled();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("秋叶"));
  expect(root.querySelector(".detail-tag--dataset")?.textContent).toBe(guide.label);
  expect(root.querySelector(".detail-description")?.textContent).toBe("以树叶判断风向。");
  expect(root.querySelector(".compare-toggle, .dataset-comparison-link, .entry-picture, .icon-trigger")).toBeNull();
  root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("Autumn"));
  expect(root.querySelector(".detail-tag--dataset")?.textContent).toBe(guide.label_en);
  expect(root.querySelector(".detail-description")?.textContent).toBe("Watch the leaves to find the wind.");
  const links = [...root.querySelectorAll<HTMLAnchorElement>(".guide-sources a")];
  expect(links.map(link => link.href)).toEqual(["https://docs.example.org/guide#autumn", "https://docs.example.org/errata"]);
  expect(links.every(link => link.rel.includes("noreferrer"))).toBe(true);
  expect(root.querySelector(".guide-sources")?.textContent).toContain("1.2.3");
  expect(root.textContent).not.toMatch(/D:\/private|Do not borrow|No owner|internal_private_id/);
  expect(location.hash).toBe(entryPath);
  expect(api.datasets).toHaveBeenCalledOnce();
});

it.each([
  [guide.id, 0], ["eldenring", 1], ["convergence", 1], ["legacy-guide", 1],
] as const)("loads linked crafting and relationship data only for regular entries in %s", async (dataset, requests) => {
  const api = createFixture("npc", true);
  const crafting = vi.spyOn(api, "crafting");
  const relations = vi.spyOn(api, "relations");
  mount(api, dataset, entryPath);
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(crafting).toHaveBeenCalledTimes(requests);
  expect(relations).toHaveBeenCalledTimes(requests);
  if (!requests) expect(root.querySelector('[data-widget="crafting"], [data-widget="relations"]')).toBeNull();
});

it("does not infer guide source visibility from an excerpt scope alone", async () => {
  const api = createFixture();
  mount(api, "convergence", entryPath);
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(root.querySelector(".compare-toggle")).not.toBeNull();
  expect(root.querySelector(".guide-sources")).toBeNull();
  expect(root.querySelector('a[href^="https://docs.example.org/"]')).toBeNull();
});

it("does not mount a stale guide while a direct link is waiting for publication metadata", async () => {
  const api = createFixture("mechanic");
  let ready!: () => void;
  vi.mocked(api.datasets).mockImplementation(() => new Promise(resolve => { ready = () => resolve(response); }));
  mount(api, guide.id, entryPath);
  await Promise.resolve();
  expect(root.querySelector('[data-state="loading"]')).not.toBeNull();
  expect(api.entryDetail).not.toHaveBeenCalled();
  history.pushState(null, "", "/ui/?lang=en#/saved");
  window.dispatchEvent(new PopStateEvent("popstate"));
  ready();
  await vi.waitFor(() => expect(root.querySelector(".dataset-selector select")).not.toBeNull());
  expect(root.querySelector(".guide-excerpt")).toBeNull();
  expect(api.entryDetail).not.toHaveBeenCalled();
  expect(api.datasets).toHaveBeenCalledOnce();
});

it("does not mount guide entries via direct comparison links or the base comparison picker", async () => {
  const api = createFixture();
  const foreign = vi.spyOn(api, "forDataset");
  mount(api, guide.id, "#/compare?l=" + encodeURIComponent(entity));
  await vi.waitFor(() => expect(root.querySelector('.content-panel [data-state="restricted"]')).not.toBeNull());
  expect(api.entryDetail).not.toHaveBeenCalled();
  history.pushState(null, "", "/ui/#/compare?l_ds=" + guide.id + "&l=" + encodeURIComponent(entity));
  window.dispatchEvent(new PopStateEvent("popstate"));
  await vi.waitFor(() => expect(root.querySelector(".compare-slot-card__dataset")).not.toBeNull(), { timeout: 4000 });
  expect(root.querySelector('.compare-slot-card__dataset [value="reforged-guide"]')).toBeNull();
  expect(foreign).not.toHaveBeenCalled();
});

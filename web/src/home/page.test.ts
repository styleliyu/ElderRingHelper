import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, EntrySummaryItem } from "../api/types";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { mountHome } from "./page";
import { forgetVisits, readingLink, recentVisits, recordVisit } from "./reading";

const choice: DatasetChoice = {
  id: "eldenring", label: "游戏原版", available: true, scope: "snapshot", capabilities: { detail: true },
  release: { game: "eldenring", dataset: "eldenring", release: "1.17.1" },
  catalog_summary: {
    total: 9, illustrated: 3, category_counts: { weapons: 4, armor: 0 }, type_counts: { weapon: 4 },
    facets: {}, numeric_fields: {}, category_labels: {}, mod_diff_applicable: false,
  },
};
let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  localStorage.clear();
  history.replaceState(null, "", "/ui/#/search");
  setLocale("zh", false);
});

it("routes a bare visit through the Wiki home, then mounts search on submit", async () => {
  history.replaceState(null, "", "/ui/");
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: choice.id, datasets: [choice] });
  dispose = createApp(document.body, { api });
  await vi.waitFor(() => expect(document.querySelector(".wiki-home")).not.toBeNull());
  expect(location.hash).toBe("#/home");
  expect(document.querySelector(".brand")?.getAttribute("href")).toBe("#/home");
  expect(document.querySelector("h1")?.textContent).toBe("艾尔登法环");
  expect(document.querySelector<HTMLAnchorElement>('.wiki-home a[href*="category=weapons"]')?.textContent).toContain("4");
  expect(document.querySelector('.wiki-home a[href*="category=armor"]')).toBeNull();
  const input = document.querySelector<HTMLInputElement>(".wiki-home input")!;
  document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "/", bubbles: true }));
  expect(document.activeElement).toBe(input);
  input.value = "Moon +12";
  input.form!.requestSubmit();
  expect(location.hash).toBe("#/search?q=Moon+%2B12");
  expect(document.querySelector(".wiki-home")).toBeNull();
  await vi.waitFor(() => expect(document.querySelector(".result-link")).not.toBeNull());
});

it("shows only available topic indexes and keeps history scoped to the exact edition", async () => {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  recordVisit(choice.id, detail, new URLSearchParams("upgrade=12&affinity=heavy&q=private"));
  const api = new ApiClient();
  const read = vi.spyOn(api, "entrySummaries").mockImplementation(async ids => {
    const found = new Map<string, EntrySummaryItem>();
    for (const id of ids) {
      if (id.includes(":npc:")) continue;
      const type = id.includes(":skill:") ? "skill" : id.includes(":gem:") ? "ash_of_war" : "weapon";
      found.set(id, { entity_id: id, entity_type: type, name_zh: "题名" + id });
    }
    return found;
  });
  vi.spyOn(api, "wikiTopics").mockResolvedValue({
    dataset_id: "eldenring", build_id: detail.build_id,
    items: [
      { id: "remembrances", availability: "available", total: 2, article_total: 4, relation_total: 4 },
      { id: "quest-choices", availability: "empty", total: 0, article_total: 0, relation_total: 0 },
    ],
  });
  const library = vi.spyOn(api, "wikiCollections").mockResolvedValue({
    dataset_id: "eldenring", build_id: detail.build_id, items: [],
  });
  const enabled = { ...choice, capabilities: { ...choice.capabilities, wiki_topics: true, reading_collections: true } };
  dispose = mountHome(document.body, api, [enabled], [choice.id], vi.fn());
  await vi.waitFor(() => expect(document.querySelector(".wiki-home__recent a")).not.toBeNull());
  expect(read).toHaveBeenCalledWith([detail.entry.entity_id], expect.any(AbortSignal), detail.build_id);
  expect(library).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, false);
  expect(document.querySelector<HTMLAnchorElement>(".wiki-home__recent a")?.hash).toContain("upgrade=12&affinity=heavy");
  expect(document.querySelectorAll(".wiki-home__topics a")).toHaveLength(1);
  expect(document.querySelector<HTMLAnchorElement>(".home-topic")?.hash).toBe("#/topic/remembrances");
  expect(document.querySelector(".home-topic")?.textContent).toContain("2 份追忆 · 4 件奖励");
  expect(document.querySelector(".wiki-home__topics")?.textContent).not.toMatch(/战灰适用与质变|米莉森/);
  expect(localStorage.getItem("atlas.recent")).not.toContain("private");
  document.querySelector<HTMLButtonElement>(".wiki-home__recent button")!.click();
  expect(recentVisits()).toHaveLength(0);
});

it("loads only public collections and binds their covers to the reading edition", async () => {
  const id = "er:weapon:3";
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({
    dataset_id: "eldenring", build_id: "detail-1", items: [{
      slug: "stars", title: "群星", title_en: "Stars", lead: "阅读", lead_en: "Read", target: 0,
      chapters: [{ label: "起点", label_en: "Start", blurb: "入口", blurb_en: "Intro", entries: [id] }],
    }],
  }));
  const api = new ApiClient({ fetcher });
  const covers = vi.spyOn(api, "entrySummaries").mockResolvedValue(new Map());
  const reading = { ...choice, capabilities: { reading_collections: true } };
  dispose = mountHome(document.body, api, [reading], [choice.id], vi.fn());
  await vi.waitFor(() => expect(covers).toHaveBeenCalledWith([id], expect.any(AbortSignal), "detail-1"));
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/v1/reading/collections"]);
  expect([...document.querySelectorAll<HTMLAnchorElement>(".wiki-home__topics a")].map(a => a.hash))
    .toEqual(["#/topic/collections", "#/topic/collections?set=stars"]);
});

it("does not fall back to private indexes when the public edition is empty", async () => {
  const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json({
    dataset_id: "eldenring", build_id: "detail-1", items: [],
  }));
  const api = new ApiClient({ fetcher });
  const library = vi.spyOn(api, "wikiCollections");
  const reading = { ...choice, capabilities: { reading_collections: true, wiki_topics: false } };
  dispose = mountHome(document.body, api, [reading], [choice.id], vi.fn());
  await expect(library.mock.results[0]?.value).rejects.toMatchObject({ kind: "invalid-response" });
  expect(fetcher.mock.calls.map(([path]) => path)).toEqual(["/v1/reading/collections"]);
  expect(document.querySelector<HTMLElement>(".wiki-home__topics")!.hidden).toBe(true);
});

it("does not import vanilla topics into a guide, or show an unavailable edition in history", async () => {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  const guide: DatasetChoice = {
    id: "onimusha-guide", label: "鬼武者", available: true, scope: "excerpt", capabilities: { reading_collections: true },
  };
  recordVisit(choice.id, detail, new URLSearchParams());
  recordVisit(guide.id, detail, new URLSearchParams());
  const api = new ApiClient({ datasetId: guide.id });
  const library = vi.spyOn(api, "wikiCollections");
  const read = vi.spyOn(api, "entrySummaries").mockRejectedValue(new Error("edition unavailable"));
  dispose = mountHome(document.body, api, [guide], [guide.id], vi.fn());
  await vi.waitFor(() => expect(read).toHaveBeenCalledOnce());
  expect(document.querySelector<HTMLElement>(".wiki-home__recent")!.hidden).toBe(true);
  expect(document.querySelector<HTMLElement>(".wiki-home__topics")!.hidden).toBe(true);
  expect(library).not.toHaveBeenCalled();
  forgetVisits([guide.id]);
  expect(recentVisits().map(v => v.owner)).toEqual([choice.id]);
});

it("deduplicates by library, drops replaced builds and ignores malformed browser data", () => {
  localStorage.setItem("atlas.recent", "{}");
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  recordVisit(choice.id, detail, new URLSearchParams("upgrade=4"));
  recordVisit(choice.id, detail, new URLSearchParams("upgrade=5"));
  expect(recentVisits()).toHaveLength(1);
  expect(readingLink(recentVisits()[0]!)).toMatch(/\?upgrade=5$/);
  recordVisit(choice.id, { ...detail, build_id: "new", entry: { ...detail.entry, entity_id: "other" } }, new URLSearchParams());
  expect(recentVisits()).toEqual([{ owner: choice.id, build: "new", id: "other", config: "" }]);
});

const indexed = { ...choice, capabilities: { detail: true, icon_search: true } };
const overlay = { ...indexed, id: "convergence", label: "法魂", label_en: "Convergence" };
const nameOnly = { ...choice, id: "onimusha-guide", label: "鬼武者", capabilities: {
  detail: true, similar_icons: true, visual_search: true, indexed_icon_sources: ["eldenring"],
} };

function imageHome(books: DatasetChoice[], ids = books.map(book => book.id)) {
  const api = new ApiClient({ mode: "fixture", datasetId: ids[0] });
  const upload = vi.spyOn(api, "iconSearch").mockResolvedValue(matches(api.datasetId));
  const navigate = vi.fn();
  const actions = vi.fn((_owner: string) => () => document.createElement("span"));
  dispose = mountHome(document.body, api, books, ids, navigate, {
    entryHref: (owner, id) => selectionHref(owner, ids, entryHash(id)), resultActions: actions,
  });
  return { api, navigate, actions, upload, input: document.querySelector<HTMLInputElement>(".wiki-home [name=query]")!,
    trigger: document.querySelector<HTMLButtonElement>(".wiki-home .icon-trigger") };
}

async function crop(trigger: HTMLButtonElement) {
  const bitmap = { width: 128, height: 128, close: vi.fn() };
  vi.stubGlobal("createImageBitmap", vi.fn().mockResolvedValue(bitmap));
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(), fillRect: vi.fn(), strokeRect: vi.fn(),
    getImageData: () => ({ data: new Uint8ClampedArray(224 * 224 * 4) }),
  } as unknown as CanvasRenderingContext2D);
  trigger.click();
  await vi.waitFor(() => expect(document.querySelector("dialog.icon-dialog[open]")).not.toBeNull());
  const dialog = document.querySelector<HTMLDialogElement>("dialog.icon-dialog[open]")!;
  const input = dialog.querySelector<HTMLInputElement>("input[type=file]")!;
  expect(input.form).toBeNull();
  const header = Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10);
  const image = { type: "image/png", size: 128, slice: () => ({ arrayBuffer: async () => header.buffer }) };
  Object.defineProperty(input, "files", { value: [image] });
  input.dispatchEvent(new Event("change", { bubbles: true }));
  const send = dialog.querySelector<HTMLButtonElement>("canvas + button")!;
  await vi.waitFor(() => expect(send.disabled).toBe(false));
  return { dialog, send, bitmap };
}

function matches(dataset_id: string) {
  return { dataset_id, build_id: "sample", cards: [{
    match: "possible", thumbnail: `/datasets/${dataset_id}/media/entry-images/asset/thumb/1.webp`,
    entries: [
      { id: "er:goods:1", type: "material", name: "果实", name_en: "Fruit" },
      { id: "er:goods:2", type: "item", name: "饰品", name_en: "Trinket" },
    ],
  }] };
}

it("does not offer screenshot search for an offline, unselected, empty or reference-only index", () => {
  const empty = { ...indexed, id: "empty", catalog_summary: { ...choice.catalog_summary!, illustrated: 0 } };
  const offline = { ...overlay, available: false };
  const { trigger, navigate } = imageHome([indexed, empty, offline, nameOnly], [empty.id, overlay.id, nameOnly.id]);
  expect(trigger).toBeNull();
  const lookup = document.querySelector<HTMLButtonElement>(".icon-lookup-trigger")!;
  lookup.click();
  expect(document.querySelector(".icon-lookup-dialog input[type=search]")).not.toBeNull();
  expect(navigate).not.toHaveBeenCalled();
});

it("sends only a confirmed crop from the single-library home and checks the chosen object before opening links", async () => {
  const { api, navigate, trigger, input, upload } = imageHome([indexed]);
  expect(trigger?.textContent).toBe("以图搜图");
  expect(trigger?.form).toBeNull();
  expect(document.querySelectorAll(".wiki-home .icon-trigger")).toHaveLength(1);
  expect(document.querySelector(".icon-lookup-trigger")?.textContent).toBe("以物查关联");
  vi.spyOn(api, "datasets").mockResolvedValue({ default: choice.id, datasets: [indexed] });
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  detail.entry = { ...detail.entry, entity_id: "er:goods:2", entity_type: "item" };
  detail.build_id = "sample";
  detail.links.crafting = null;
  const read = vi.spyOn(api, "entryDetail").mockResolvedValue(detail);
  input.value = "保留输入";
  const { dialog, send, bitmap } = await crop(trigger!);
  expect(upload).not.toHaveBeenCalled();
  send.click();
  await vi.waitFor(() => expect(dialog.querySelectorAll(".icon-lookup-confirm")).toHaveLength(2));
  expect(upload).toHaveBeenCalledOnce();
  expect(upload.mock.calls[0]?.[0]).toMatchObject({ rgb: expect.any(String), query: "", types: [], scope: "all" });
  expect(read).not.toHaveBeenCalled();
  dialog.querySelectorAll<HTMLButtonElement>(".icon-lookup-confirm")[1]!.click();
  await vi.waitFor(() => expect(dialog.querySelector(".icon-lookup__related")).not.toBeNull());
  expect(read.mock.calls[0]?.[0]).toBe("er:goods:2");
  expect(navigate).not.toHaveBeenCalled();
  dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
  expect(document.activeElement).toBe(trigger);
  expect(bitmap.close).toHaveBeenCalledOnce();
  expect(input.value).toBe("保留输入");
  input.form!.requestSubmit();
  expect(navigate).toHaveBeenCalledWith("#/search?" + new URLSearchParams({ q: "保留输入" }));
});

it("keeps the multi-library home scope and actions in English, skips unsupported indexes and cleans up when leaving", async () => {
  setLocale("en", false);
  const { api, navigate, trigger, actions, input, upload } = imageHome([indexed, overlay, nameOnly]);
  expect(trigger?.textContent).toBe("Search by image");
  expect(trigger?.classList.contains("multi-icon-trigger")).toBe(true);
  expect(document.querySelectorAll(".wiki-home .icon-trigger")).toHaveLength(1);
  const mod = api.forDataset(overlay.id);
  const unsupported = api.forDataset(nameOnly.id);
  vi.spyOn(api, "forDataset").mockImplementation(id => id === overlay.id ? mod : id === nameOnly.id ? unsupported : api);
  const second = vi.spyOn(mod, "iconSearch").mockResolvedValue(matches(overlay.id));
  const skipped = vi.spyOn(unsupported, "iconSearch");
  input.value = "ignore this text";
  const { dialog, send, bitmap } = await crop(trigger!);
  expect(upload).not.toHaveBeenCalled();
  expect(second).not.toHaveBeenCalled();
  send.click();
  await vi.waitFor(() => expect(dialog.querySelectorAll(".icon-lookup-confirm")).toHaveLength(4));
  expect(skipped).not.toHaveBeenCalled();
  expect(upload).toHaveBeenCalledOnce();
  expect(second).toHaveBeenCalledOnce();
  expect(second.mock.calls[0]?.[0]).toMatchObject({ query: "", rgb: expect.any(String) });
  expect(second.mock.calls[0]?.[0]).toEqual(upload.mock.calls[0]?.[0]);
  expect(actions.mock.calls.map(call => call[0])).toEqual([choice.id, overlay.id]);
  const link = dialog.querySelector<HTMLAnchorElement>('[data-dataset-id="convergence"] .result-link')!;
  expect(new URL(link.href).searchParams.get("dataset")).toBe(overlay.id);
  expect(new URL(link.href).searchParams.get("datasets")).toBe("eldenring,convergence,onimusha-guide");
  expect(link.hash).toBe(entryHash("er:goods:1"));
  expect(navigate).not.toHaveBeenCalled();
  dispose!();
  expect(bitmap.close).toHaveBeenCalledOnce();
  expect(dialog.isConnected).toBe(false);
  expect(input.value).toBe("ignore this text");
});

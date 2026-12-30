import { afterEach, beforeAll, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail, fixtureSearchResponse } from "../api/fixtures";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import type { SearchPosition } from "./cache";
import { mountSearchPage } from "./page";
import { renderVisualResults, type VisualResponse } from "./visual";

const thumb = "/media/entry-images/ei-0ba187785621cc83/thumb/11210.webp";
beforeAll(async () => { await import("../entry-detail/page"); });
afterEach(() => setLocale("zh", false));
const response = {
  dataset_id: "eldenring", build_id: "detail",
  cards: [{ thumbnail: thumb, match: "possible", entries: [
    { id: "one", name: "石像鬼大剑", type: "weapon" },
    { id: "two", name: "石像鬼剑", type: "weapon" },
  ] }],
};

function mount(available: boolean, query = "mode=visual&q=石像鬼&type=weapon", previous?: SearchPosition) {
  const container = document.createElement("main");
  document.body.append(container);
  const visualSearch = vi.fn().mockResolvedValue(response);
  const search = vi.fn(async body => fixtureSearchResponse(body));
  const navigate = vi.fn();
  const replaceNavigate = vi.fn();
  const writePosition = vi.fn<(value: SearchPosition) => void>();
  const cleanup = mountSearchPage(container, {
    api: { search, visualSearch } as unknown as ApiClient, visualAvailable: Promise.resolve(available),
    navigate, replaceNavigate, currentUrl: () => "", query: new URLSearchParams(query),
    readPosition: () => previous ?? null, writePosition,
  });
  return { container, visualSearch, search, navigate, replaceNavigate, writePosition,
    dispose() { cleanup(); container.remove(); } };
}

it("restores a filtered shared icon by entry after the result order changes", async () => {
  const from = mount(true);
  await vi.waitFor(() => expect(from.container.querySelector(".visual-shared")).not.toBeNull());
  const group = from.container.querySelector<HTMLDetailsElement>(".visual-shared")!;
  group.open = true;
  const name = group.querySelector("input")!;
  name.value = "大剑";
  name.dispatchEvent(new Event("input"));
  group.querySelector("ul")!.scrollTop = 13;
  const entry = group.querySelector<HTMLAnchorElement>("li:not([hidden]) a")!;
  entry.focus();
  const position = from.writePosition.mock.calls.at(-1)![0];
  expect(position.focus).toBe(entry.id);
  expect(position.shared?.name).toBe("大剑");
  from.dispose();
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const back = mount(true, undefined, position);
  back.visualSearch.mockResolvedValue({ ...response, cards: [{ ...response.cards[0], entries: [...response.cards[0]!.entries].reverse() }] });
  try {
    await vi.waitFor(() => expect(back.container.querySelector(".visual-shared[open]")).not.toBeNull());
    expect(back.container.querySelector<HTMLInputElement>(".visual-shared input")?.value).toBe("大剑");
    expect(back.container.querySelector(".visual-shared ul")?.scrollTop).toBe(13);
    expect(document.activeElement?.getAttribute("href")).toBe("#/entry/one");
    expect(scroll).toHaveBeenCalledWith({ top: position.scrollY, behavior: "instant" });
  } finally { back.dispose(); scroll.mockRestore(); }
});

it("uses filtered icon cards with expandable siblings and an accessible mode switch", async () => {
  const view = mount(true);
  try {
    await vi.waitFor(() => expect(view.container.querySelectorAll(".visual-grid img")).toHaveLength(1));
    expect(view.container.querySelector(".search-results h2")?.textContent).toBe("相似图标");
    expect(view.search).not.toHaveBeenCalled();
    expect(view.visualSearch.mock.calls[0]![0]).toMatchObject({ query: "石像鬼", types: ["weapon"], offset: 0 });
    const shared = view.container.querySelector<HTMLDetailsElement>(".visual-grid .visual-shared")!;
    expect(shared.open).toBe(false);
    expect([...shared.querySelectorAll(".result-link")].map(link => link.getAttribute("href")))
      .toEqual(["#/entry/one", "#/entry/two"]);
    expect(view.container.querySelector(".visual-card > .result-link")).toBeNull();
    const mode = view.container.querySelector<HTMLSelectElement>("[name=mode]")!;
    expect(mode.value).toBe("visual");
    expect(view.container.querySelector<HTMLInputElement>("[name=require_all_terms]")?.disabled).toBe(true);
    mode.value = "text";
    mode.dispatchEvent(new Event("change", { bubbles: true }));
    expect(view.search).toHaveBeenCalledOnce();
    expect(view.navigate.mock.calls.at(-1)![0]).not.toContain("mode=visual");
    mode.value = "visual";
    mode.dispatchEvent(new Event("change", { bubbles: true }));
    expect(view.navigate.mock.calls.at(-1)![0]).toContain("mode=visual");
  } finally { view.dispose(); }
});

it("keeps the appearance query while clearing restrictions and switches to text only when requested", async () => {
  const view = mount(true);
  view.visualSearch.mockResolvedValue({ ...response, cards: [] });
  try {
    const action = (key: string) => view.container.querySelector<HTMLButtonElement>(`[data-action="${key}"]`);
    await vi.waitFor(() => expect(action("clear-empty-filters")).not.toBeNull());
    expect(view.search).not.toHaveBeenCalled();
    action("clear-empty-filters")!.click();
    await vi.waitFor(() => expect(view.visualSearch).toHaveBeenCalledTimes(2));
    expect(view.visualSearch.mock.calls[1]![0]).toMatchObject({ query: "石像鬼", types: [] });
    expect(action("clear-empty-filters")).toBeNull();
    expect(view.search).not.toHaveBeenCalled();
    action("switch-to-text")!.click();
    await vi.waitFor(() => expect(view.search).toHaveBeenCalledOnce());
    expect(view.search.mock.calls[0]![0]).toMatchObject({ query: "石像鬼" });
    expect(view.navigate.mock.calls.at(-1)?.[0]).not.toContain("mode=visual");
    expect(view.container.querySelector<HTMLSelectElement>("[name=mode]")?.value).toBe("text");
  } finally { view.dispose(); }
});

it("falls back to text for a bookmarked visual query without an active package", async () => {
  const view = mount(false);
  try {
    await vi.waitFor(() => expect(view.search).toHaveBeenCalledOnce());
    expect(view.visualSearch).not.toHaveBeenCalled();
    const mode = view.container.querySelector<HTMLSelectElement>("[name=mode]")!;
    expect(mode.value).toBe("text");
    expect([...mode.options].map(option => option.value)).toEqual(["text", "name"]);
    expect(view.container.textContent).toContain("当前库未启用外观检索");
    expect(view.replaceNavigate.mock.calls[0]![0]).not.toContain("mode=visual");
  } finally { view.dispose(); }
});

it("does not display cards from a different dataset", async () => {
  const view = mount(true);
  view.visualSearch.mockResolvedValue({ ...response, dataset_id: "other" });
  try {
    await vi.waitFor(() => expect(view.container.textContent).toContain("重试"));
    expect(view.container.querySelector(".visual-grid")).toBeNull();
  } finally { view.dispose(); }
});

it.each([
  { build_id: undefined }, { build_id: "" }, { build_id: "  " }, { build_id: 1 },
  { cards: null }, { cards: {} }, { cards: [], build_id: undefined },
])("retries a malformed appearance response before showing cards or an empty result %j", async patch => {
  const view = mount(true);
  view.visualSearch.mockResolvedValueOnce({ ...response, ...patch });
  try {
    await vi.waitFor(() => expect(view.visualSearch).toHaveBeenCalledOnce());
    expect(view.container.querySelector(".visual-grid")).toBeNull();
    const retry = view.container.querySelector<HTMLButtonElement>(".search-results .button--secondary");
    expect(retry?.textContent).toBe("重试");
    retry!.click();
    await vi.waitFor(() => expect(view.container.querySelectorAll(".visual-grid .result-link")).toHaveLength(2));
    expect(view.visualSearch).toHaveBeenCalledTimes(2);
    expect(view.search).not.toHaveBeenCalled();
  } finally { view.dispose(); }
});

it.each([false, true])("ignores a late appearance failure after a library switch (return=%s)", async back => {
  const container = document.createElement("main");
  document.body.append(container);
  let finish!: () => void;
  const fetcher = vi.fn(async () => {
    const pending = new Response(JSON.stringify(response));
    pending.json = () => new Promise(resolve => { finish = () => resolve(response); });
    return pending;
  });
  const api = new ApiClient({ fetcher });
  const cleanup = mountSearchPage(container, {
    api: { get datasetId() { return api.datasetId; }, search: api.search.bind(api),
      visualSearch: api.visualSearch.bind(api) },
    visualAvailable: Promise.resolve(true), navigate: vi.fn(), currentUrl: () => "",
    query: new URLSearchParams("mode=visual&q=剑"),
  });
  try {
    await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
    const before = container.innerHTML;
    api.setDataset("convergence");
    if (back) api.setDataset("eldenring");
    finish();
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(container.textContent).not.toContain("重试");
    expect(container.innerHTML).toBe(before);
  } finally { cleanup(); container.remove(); }
});

it.each([true, false])("checks upload and similar icons independently of the text encoder (available=%s)", async available => {
  history.replaceState(null, "", "/ui/#/search?mode=visual&q=blade");
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [{
    id: "eldenring", label: "游戏原版", available,
    capabilities: { visual_search: false, similar_icons: true, icon_search: true },
  }] });
  const visual = vi.spyOn(api, "visualSearch");
  const icon = vi.spyOn(api, "iconSearch").mockReturnValue(new Promise(() => {}));
  const id = "er:weapon:dark-moon-greatsword";
  const image = { url: "/media/entry-images/ei-1234567890abcdef/detail/10000.webp", width: 160, height: 160 };
  vi.spyOn(api, "entryDetail").mockResolvedValue({
    ...fixtureEntryDetail(id)!, image: { thumbnail: image, detail: image },
  });
  const root = document.createElement("div"); document.body.append(root);
  const dispose = createApp(root, { api });
  try {
    await vi.waitFor(() => expect(root.querySelector(".search-results .result-link")).not.toBeNull());
    expect(visual).not.toHaveBeenCalled();
    expect(root.querySelector("[name=mode] option[value=visual]")).toBeNull();
    expect(root.querySelector("[name=mode] option[value=name]")).not.toBeNull();
    const upload = root.querySelector<HTMLButtonElement>(".search-primary .icon-trigger");
    expect(Boolean(upload)).toBe(available);
    if (upload) {
      upload.click();
      expect(root.querySelector(".icon-dialog input[type=file]")).not.toBeNull();
      expect(icon).not.toHaveBeenCalled();
      root.querySelector(".icon-dialog")!.dispatchEvent(new Event("close"));
    }
    history.pushState(null, "", "/ui/#/entry/" + encodeURIComponent(id));
    window.dispatchEvent(new PopStateEvent("popstate"));
    await vi.dynamicImportSettled();
    await vi.waitFor(() => expect(root.querySelector(".entry-picture")).not.toBeNull());
    const tools = root.querySelector<HTMLElement>(".entry-tools")!;
    const more = root.querySelector<HTMLButtonElement>(".entry-more")!;
    expect(tools.hidden).toBe(true);
    expect(root.querySelector(".entry-picture .icon-trigger")).toBeNull();
    more.click();
    expect(tools.hidden).toBe(false);
    expect(more.getAttribute("aria-expanded")).toBe("true");
    const similar = tools.querySelector<HTMLButtonElement>(".icon-trigger");
    expect(Boolean(similar)).toBe(available);
    if (similar) {
      similar.click();
      expect(icon.mock.calls[0]?.[0]).toEqual({ entity_id: id });
      history.pushState(null, "", "/ui/#/saved");
      window.dispatchEvent(new PopStateEvent("popstate"));
      expect(icon.mock.calls[0]?.[1]?.aborted).toBe(true);
    }
  } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
});

const guide = "onimusha-guide";
const guideThumb = `/datasets/${guide}/media/entry-images/ei-75194da9437dc8d0/thumb/00197.webp`;
const sword = { id: "er:weapon:onimusha-guide-miike-tenta", type: "weapon", name: "三池典太", name_en: "Miike Tenta" };

function renderIcons(dataset: string, thumbnails: string[], entry = sword): HTMLElement {
  const host = document.createElement("section");
  renderVisualResults(host, {
    dataset_id: dataset, build_id: "detail",
    cards: thumbnails.map(thumbnail => ({ thumbnail, match: "strong", entries: [entry] })),
  });
  return host;
}

it.each(["eldenring", "convergence", "the-hollow-throne"])("loads only global and same-dataset entry icons for %s", dataset => {
  const scoped = "/datasets/" + dataset + thumb;
  const host = renderIcons(dataset, [
    thumb, scoped, guideThumb, "/datasets/other" + thumb, "//example.org" + thumb, "https://example.org" + thumb,
    "data:image/png;base64,aGVsbG8=", "/media/entry-images/../other.png", "/media/icon.webp", thumb + "?external=1",
  ], { ...sword, id: "er:weapon:33190000" });
  expect([...host.querySelectorAll("img")].map(icon => icon.getAttribute("src"))).toEqual([thumb, scoped]);
  expect(renderIcons(dataset, [thumb]).querySelector(".result-link")).toBeNull();
});

it("requires the guide owner in both the media path and the matched entry", () => {
  const bad = renderIcons(guide, [
    thumb, "/datasets/eldenring" + thumb, "/datasets/other-guide" + thumb, "//example.org" + guideThumb,
    "https://example.org" + guideThumb, guideThumb + "#fragment", guideThumb.replace("thumb", "%2e%2e"),
    guideThumb.replace("entry-images", "video"), guideThumb.replace(".webp", ".jpg"),
  ]);
  expect(bad.querySelector(".visual-grid")).toBeNull();
  expect(bad.querySelector("h2")?.textContent).toBe("没有找到足够相似的图标");
  expect(bad.querySelector("p")?.textContent).toContain("切回综合搜索");
  for (const id of ["er:weapon:33190000", "er:weapon:other-guide-sword", "er:armor:onimusha-guide-sword", "er:weapon:onimusha-guide-"]) {
    expect(renderIcons(guide, [guideThumb], { ...sword, id }).querySelector(".result-link")).toBeNull();
  }
});

it.each(["zh", "en"] as const)("binds the correct names, links and controls for every distinct local sibling before expanding (%s)", lang => {
  setLocale(lang, false);
  const host = document.createElement("section");
  const second = { ...sword, id: "er:weapon:onimusha-guide-another", name: "另一把刀", name_en: "Another sword" };
  const data: VisualResponse = {
    dataset_id: guide, build_id: "detail",
    cards: [{ thumbnail: guideThumb, match: "strong", entries: [
      sword, sword, { ...sword, id: "er:weapon:other-guide-item" }, second, second,
    ] }],
  };
  const actions = vi.fn((_id: string, _name: string, _type: string) => document.createElement("button"));
  renderVisualResults(host, data, actions, true);
  expect(host.querySelector("img")?.getAttribute("src")).toBe(guideThumb);
  expect(host.querySelector("h2")?.textContent).toBe(lang === "zh" ? "相似图标" : "Similar icons");
  const summary = host.querySelector("summary")!;
  const title = lang === "zh" ? "同图候选 · 2 项" : "Shared entries · 2";
  expect(summary.textContent).toBe(title);
  expect(host.querySelector("details")?.open).toBe(false);
  expect([...host.querySelectorAll<HTMLAnchorElement>(".result-link")].map(link => link.hash))
    .toEqual([sword, second].map(entry => "#/entry/" + encodeURIComponent(entry.id)));
  expect(actions.mock.calls).toEqual([sword, second].map(entry => [entry.id, lang === "zh" ? entry.name : entry.name_en, "weapon"]));
  summary.click();
  expect(host.querySelector("details")?.open).toBe(true);
  const rows = host.querySelectorAll<HTMLLIElement>(".visual-shared__entries > li");
  expect(rows).toHaveLength(2);
  expect([...rows].map(row => row.querySelector("button"))).toEqual(actions.mock.results.map(result => result.value));
  const sibling = rows[1]!.querySelector(".visual-entry__name")!;
  expect(sibling.querySelector(".visual-entry__type")?.textContent).toBe(lang === "zh" ? "武器" : "Weapon");
  expect((lang === "zh" ? sibling.querySelector("[lang=en]") : sibling.lastChild)?.textContent).toBe(second.name_en);
  const filter = host.querySelector<HTMLInputElement>(".visual-shared__filters input")!;
  filter.value = lang === "zh" ? second.name : second.name_en;
  filter.dispatchEvent(new Event("input"));
  expect([...rows].map(row => row.hidden)).toEqual([true, false]);
  expect(summary.textContent).toBe(lang === "zh" ? "同图候选 · 1/2" : "Shared entries · 1/2");
  expect(rows[1]!.querySelector("button")).toBe(actions.mock.results[1]!.value);
  filter.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(filter.value).toBe("");
  expect([...rows].map(row => row.hidden)).toEqual([false, false]);
  expect(summary.textContent).toBe(title);
  filter.value = "no-match-999";
  filter.dispatchEvent(new Event("input"));
  expect([...rows].every(row => row.hidden)).toBe(true);
  host.querySelector<HTMLButtonElement>(".visual-shared > button")!.click();
  expect(filter.value).toBe("");
  expect([...rows].every(row => !row.hidden)).toBe(true);
  expect(host.querySelector(".visual-shared > button")).toBeNull();
  renderVisualResults(host, { ...data, cards: [] }, actions, true);
  expect(host.querySelector(".visual-grid, summary")).toBeNull();
  expect(host.querySelector("h2")?.textContent).toBe(lang === "zh" ? "没有找到足够相似的图标" : "No close matches");
  expect(host.querySelector("p")?.textContent).toContain(lang === "zh" ? "框选" : "Crop");
});

it("keeps the English entry link when an approved thumbnail fails without loading another image", () => {
  setLocale("en", false);
  try {
    const host = renderIcons(guide, [guideThumb]);
    host.querySelector("img")!.dispatchEvent(new Event("error"));
    expect(host.querySelector("img")).toBeNull();
    expect(host.textContent).toContain("Icon unavailable");
    expect(host.querySelector(".result-link")?.textContent).toContain(sword.name_en);
    expect(host.textContent).toContain("Weapon");
  } finally { setLocale("zh", false); }
});

import { expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail, fixtureSearchResponse } from "../api/fixtures";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { mountSearchPage } from "./page";
import { renderVisualResults, type VisualResponse } from "./visual";

const thumb = "/media/entry-images/ei-0ba187785621cc83/thumb/11210.webp";
const response = {
  dataset_id: "eldenring", build_id: "detail",
  cards: [{ thumbnail: thumb, match: "possible", entries: [
    { id: "one", name: "石像鬼大剑", type: "weapon" },
    { id: "two", name: "石像鬼剑", type: "weapon" },
  ] }],
};

function mount(available: boolean, query = "mode=visual&q=石像鬼&type=weapon") {
  const container = document.createElement("main");
  document.body.append(container);
  const visualSearch = vi.fn().mockResolvedValue(response);
  const search = vi.fn(async body => fixtureSearchResponse(body));
  const navigate = vi.fn();
  const replaceNavigate = vi.fn();
  const cleanup = mountSearchPage(container, {
    api: { search, visualSearch } as unknown as ApiClient, visualAvailable: Promise.resolve(available),
    navigate, replaceNavigate, currentUrl: () => "", query: new URLSearchParams(query),
  });
  return { container, visualSearch, search, navigate, replaceNavigate,
    dispose() { cleanup(); container.remove(); } };
}

it("uses filtered icon cards with expandable siblings and an accessible mode switch", async () => {
  const view = mount(true);
  try {
    await vi.waitFor(() => expect(view.container.querySelectorAll(".visual-grid img")).toHaveLength(1));
    expect(view.search).not.toHaveBeenCalled();
    expect(view.visualSearch.mock.calls[0]![0]).toMatchObject({ query: "石像鬼", types: ["weapon"], offset: 0 });
    expect(view.container.querySelector("details a")?.getAttribute("href")).toBe("#/entry/two");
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
    const similar = root.querySelector<HTMLButtonElement>(".entry-picture .icon-trigger");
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
  for (const id of ["er:weapon:33190000", "er:weapon:other-guide-sword", "er:armor:onimusha-guide-sword", "er:weapon:onimusha-guide-"]) {
    expect(renderIcons(guide, [guideThumb], { ...sword, id }).querySelector(".result-link")).toBeNull();
  }
});

it("binds the correct names, links and controls for every distinct local sibling before expanding", () => {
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
  expect(host.querySelector("summary")?.textContent).toContain("另有 1 个词条");
  expect(host.querySelector("details")?.open).toBe(false);
  expect([...host.querySelectorAll<HTMLAnchorElement>(".result-link")].map(link => link.hash))
    .toEqual([sword, second].map(entry => "#/entry/" + encodeURIComponent(entry.id)));
  expect(actions.mock.calls).toEqual([[sword.id, sword.name, "weapon"], [second.id, second.name, "weapon"]]);
  host.querySelector("summary")!.click();
  expect(host.querySelector("details")?.open).toBe(true);
  expect(host.querySelector("details button")).not.toBeNull();
  expect(host.querySelector("details [lang=en]")?.textContent).toBe(second.name_en);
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

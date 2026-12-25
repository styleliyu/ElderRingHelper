import { expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail, fixtureSearchResponse } from "../api/fixtures";
import { createApp } from "../app";
import { mountSearchPage } from "./page";

const response = {
  dataset_id: "eldenring", build_id: "detail",
  cards: [{ thumbnail: "/media/icon.webp", match: "possible", entries: [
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
    expect(view.container.querySelector("[name=mode]")).toBeNull();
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
  const image = { url: "/ui/favicon.svg", width: 160, height: 160 };
  vi.spyOn(api, "entryDetail").mockResolvedValue({
    ...fixtureEntryDetail(id)!, image: { thumbnail: image, detail: image },
  });
  const root = document.createElement("div"); document.body.append(root);
  const dispose = createApp(root, { api });
  try {
    await vi.waitFor(() => expect(root.querySelector(".search-results .result-link")).not.toBeNull());
    expect(visual).not.toHaveBeenCalled();
    expect(root.querySelector("[name=mode]")).toBeNull();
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

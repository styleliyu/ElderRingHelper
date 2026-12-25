import { expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureSearchResponse } from "../api/fixtures";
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

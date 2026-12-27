import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "./api/client";
import { createApp } from "./app";
import * as entries from "./entry-detail/page";

const entry = "#/entry/er%3Aweapon%3Adark-moon-greatsword";
const root = document.createElement("div");
let dispose: (() => void) | undefined;

function start(api: ApiClient, url: string) {
  history.replaceState(null, "", url);
  document.body.append(root);
  dispose = createApp(root, { api });
}

afterEach(() => {
  dispose?.();
  dispose = undefined;
  root.replaceChildren();
  root.remove();
  vi.restoreAllMocks();
  history.replaceState(null, "", "/ui/#/search");
});

it("opens editorial collections from a public deep link without enabling private topic views", async () => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({
    default: "eldenring", datasets: [{
      id: "eldenring", available: true, label: "原版", capabilities: { reading_collections: true, wiki_topics: false },
    }],
  });
  const collections = vi.spyOn(api, "wikiCollections").mockResolvedValue({
    dataset_id: "eldenring", build_id: "edition", items: [{
      slug: "sky", title: "夜空", title_en: "Night sky", lead: "群星", lead_en: "Stars", target: 0,
      chapters: [{ label: "星", label_en: "Star", blurb: "星光", blurb_en: "Light", entries: ["er:goods:1"] }],
    }],
  });
  const index = vi.spyOn(api, "wikiTopics");
  const privateTopic = vi.spyOn(api, "readTopic");
  start(api, "/ui/#/topic/collections");
  await vi.waitFor(() => expect(root.querySelector<HTMLAnchorElement>(".collection-group a")?.hash)
    .toBe("#/topic/collections?set=sky"));
  expect(collections).toHaveBeenCalledWith(expect.any(AbortSignal), undefined, true);
  for (const slug of ["quest-choices", "remembrances"]) {
    history.pushState(null, "", "/ui/#/topic/" + slug);
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(root.querySelector(".content-panel [data-state=restricted]")).not.toBeNull();
  }
  expect(collections).toHaveBeenCalledOnce();
  expect(index).not.toHaveBeenCalled();
  expect(privateTopic).not.toHaveBeenCalled();
});

it("loads only the latest dataset when switching during the first entry import", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const detail = vi.spyOn(api, "entryDetail");
  start(api, "/ui/#/entry/er%3Agoods%3A100");
  expect(root.querySelector(".content-panel [data-state=loading]")).not.toBeNull();
  const address = "/ui/?dataset=convergence" + entry;
  history.pushState(null, "", address);
  window.dispatchEvent(new PopStateEvent("popstate"));
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(detail).toHaveBeenCalledOnce();
  expect(detail.mock.calls[0]?.[0]).toBe("er:weapon:dark-moon-greatsword");
  expect(api.datasetId).toBe("convergence");
  expect(location.pathname + location.search + location.hash).toBe(address);
});

it("never mounts an entry after the app was disposed", async () => {
  const mount = vi.spyOn(entries, "mountEntryDetailPage");
  start(new ApiClient({ mode: "fixture" }), "/ui/" + entry);
  dispose!();
  dispose = undefined;
  await import("./entry-detail/page");
  expect(mount).not.toHaveBeenCalled();
});

it("keeps a failed page address intact and offers refresh or return to the original search", async () => {
  vi.spyOn(entries, "mountEntryDetailPage").mockImplementationOnce(() => { throw new Error("failed to initialize"); });
  const api = new ApiClient({ mode: "fixture" });
  start(api, "/ui/?lang=en#/search?q=blade");
  history.pushState(null, "", "/ui/?lang=en" + entry + "?upgrade=4");
  window.dispatchEvent(new PopStateEvent("popstate"));
  await vi.waitFor(() => expect(root.querySelector(".content-panel [data-state=error]")).not.toBeNull());
  expect(location.hash).toBe(entry + "?upgrade=4");
  expect(root.querySelector(".content-panel button")?.textContent).toBe("Refresh page");
  const back = root.querySelector<HTMLAnchorElement>(".content-panel a")!;
  expect(back.hash).toBe("#/search?q=blade");
  expect(back.search).toContain("lang=en");
});

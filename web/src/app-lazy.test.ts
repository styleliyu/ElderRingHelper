import { afterEach, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "./api/client";
import { fixtureEntryDetail } from "./api/fixtures";
import { createApp } from "./app";
import { moveTo, pausePageChange } from "./transition.test-support";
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
  Reflect.deleteProperty(document, "startViewTransition");
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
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
  await vi.dynamicImportSettled();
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

it("starts one read during import and keeps the same loading panel until it resolves", async () => {
  const api = new ApiClient({ mode: "fixture" });
  let finish!: () => void;
  const pending = new Promise(resolve => {
    finish = () => resolve(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  });
  const read = vi.spyOn(api, "entryDetail").mockReturnValueOnce(pending);
  start(api, "/ui/" + entry + "?upgrade_level=0&affinity=heavy&context=shared&anchor=section-weapon");
  const panel = root.querySelector(".content-panel [data-state=loading]");
  expect(panel).not.toBeNull();
  await Promise.resolve();
  expect(read).toHaveBeenCalledOnce();
  expect(read.mock.calls[0]![1]!.toString()).toBe("context=shared&upgrade_level=0&affinity=heavy");
  await vi.dynamicImportSettled();
  expect(root.querySelector(".content-panel [data-state=loading]")).toBe(panel);
  finish();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(read).toHaveBeenCalledOnce();
});

it("aborts an opening read and ignores a late failure after navigating away", async () => {
  const api = new ApiClient({ mode: "fixture" });
  let fail!: () => void;
  const read = vi.spyOn(api, "entryDetail").mockReturnValueOnce(new Promise((_, reject) => {
    fail = () => reject(new Error("late"));
  }));
  start(api, "/ui/" + entry);
  await Promise.resolve();
  const signal = read.mock.calls[0]![2]!;
  expect(signal.aborted).toBe(false);
  history.pushState(null, "", "#/home");
  window.dispatchEvent(new PopStateEvent("popstate"));
  expect(signal.aborted).toBe(true);
  fail();
  await vi.dynamicImportSettled();
  expect(root.querySelector(".wiki-home")).not.toBeNull();
  expect(root.querySelector(".entry-heading, [data-state=error]")).toBeNull();
});

it.each([390, 1280])("retries the exact failed entry read without remounting the page at %i px", async width => {
  vi.stubGlobal("innerWidth", width);
  const api = new ApiClient({ mode: "fixture" });
  const registry = vi.spyOn(api, "datasets");
  const read = vi.spyOn(api, "entryDetail").mockRejectedValueOnce(new Error("offline"));
  const mount = vi.spyOn(entries, "mountEntryDetailPage");
  start(api, "/ui/" + entry + "?upgrade=4&upgrade_level=20");
  await vi.waitFor(() => expect(root.querySelector(".content-panel [data-state=error]")).not.toBeNull());
  expect(read).toHaveBeenCalledOnce();
  const panel = root.querySelector(".content-panel");
  root.querySelector<HTMLButtonElement>(".content-panel [data-state=error] button")!.click();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(read.mock.calls.map(call => call[1]?.toString())).toEqual(["upgrade_level=4", "upgrade_level=4"]);
  expect(root.querySelector(".content-panel")).toBe(panel);
  expect(registry).toHaveBeenCalledOnce();
  expect(mount).toHaveBeenCalledOnce();
});

it("keeps a pending registry and keyboard focus when retrying a single-library entry", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const choices = [{ id: "eldenring", label: "原版", available: true, capabilities: { detail: true } }];
  let finish!: () => void;
  const registry = vi.spyOn(api, "datasets").mockReturnValue(new Promise(resolve => {
    finish = () => resolve({ default: "eldenring", datasets: choices });
  }));
  const failure = new ApiClientError("slow", "http", 429);
  const read = vi.spyOn(api, "entryDetail").mockRejectedValueOnce(failure).mockRejectedValueOnce(failure);
  const mount = vi.spyOn(entries, "mountEntryDetailPage");
  start(api, "/ui/" + entry);
  const retry = () => root.querySelector<HTMLButtonElement>(".entry-error-actions button");
  await vi.waitFor(() => expect(retry()).not.toBeNull());
  const first = retry()!;
  first.focus();
  first.click();
  await vi.waitFor(() => expect(retry()).not.toBe(first));
  expect(read).toHaveBeenCalledTimes(2);
  expect(mount).toHaveBeenCalledOnce();
  expect(document.activeElement).toBe(retry());
  finish();
  expect(await mount.mock.calls[0]![1].allDatasets).toEqual(choices);
  expect(registry).toHaveBeenCalledOnce();
  expect(document.activeElement).toBe(retry());
});

it("waits for refreshed library permissions before remounting a multi-library entry on retry", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const permissions = { default: "eldenring", datasets: [
    { id: "eldenring", label: "原版", available: true, capabilities: { detail: true, entry_links: true } },
    { id: "convergence", label: "法魂", available: true, capabilities: { catalog_names_only: true } },
  ] };
  let refresh!: () => void;
  const registry = vi.spyOn(api, "datasets").mockRejectedValueOnce(new Error("registry unavailable"))
    .mockReturnValueOnce(new Promise(resolve => { refresh = () => resolve(permissions); }));
  const read = vi.spyOn(api, "entryDetail").mockRejectedValueOnce(new Error("offline"));
  const mount = vi.spyOn(entries, "mountEntryDetailPage");
  const address = "/ui/?dataset=eldenring&datasets=eldenring,convergence" + entry + "?upgrade=4";
  start(api, address);
  await vi.waitFor(() => expect(root.querySelector(".entry-error-actions button")).not.toBeNull());
  expect(await mount.mock.calls[0]![1].linksAvailable).toBe(false);
  root.querySelector<HTMLButtonElement>(".entry-error-actions button")!.click();
  await vi.waitFor(() => expect(registry).toHaveBeenCalledTimes(2));
  expect(read).toHaveBeenCalledOnce();
  expect(mount).toHaveBeenCalledOnce();
  refresh();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(mount).toHaveBeenCalledTimes(2);
  const options = mount.mock.calls[1]![1];
  expect(await options.linksAvailable).toBe(true);
  expect(await options.allDatasets).toEqual(permissions.datasets);
  expect(read.mock.calls.map(call => call[1]?.toString())).toEqual(["upgrade_level=4", "upgrade_level=4"]);
  expect(location.pathname + location.search + location.hash).toBe(address);
});

it("ignores retry on the old error panel while switching libraries with the same entry hash", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const read = vi.spyOn(api, "entryDetail").mockRejectedValueOnce(new Error("offline"));
  start(api, "/ui/" + entry);
  await vi.waitFor(() => expect(root.querySelector(".entry-error-actions button")).not.toBeNull());
  const retry = root.querySelector<HTMLButtonElement>(".entry-error-actions button")!;
  const { updates } = pausePageChange();
  moveTo("/ui/?dataset=convergence" + entry);
  expect(updates).toHaveLength(1);
  retry.click();
  expect(read).toHaveBeenCalledOnce();
  expect(updates).toHaveLength(1);
  await updates[0]!();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(api.datasetId).toBe("convergence");
  expect(read).toHaveBeenCalledTimes(2);
});

it("leaves room for late sections until a translated article settles or the reader takes over", async () => {
  const api = new ApiClient({ mode: "fixture" });
  start(api, "/ui/" + entry);
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  vi.stubGlobal("scrollY", 650);
  try {
    root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
    await vi.dynamicImportSettled();
    const shell = root.querySelector<HTMLElement>(".app-shell")!;
    expect(shell.style.minHeight).toBe((650 + innerHeight) + "px");
    expect(shell.style.overflowAnchor).toBe("none");
    window.dispatchEvent(new WheelEvent("wheel", { deltaY: 25 }));
    expect(shell.style.minHeight).toBe("");
    expect(shell.style.overflowAnchor).toBe("");
  } finally {
    vi.unstubAllGlobals();
    localStorage.clear();
  }
});

it.each(["pointerup", "pointercancel"])("keeps the translated click target stable through %s", async end => {
  start(new ApiClient({ mode: "fixture" }), "/ui/" + entry);
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  vi.stubGlobal("scrollY", 288);
  try {
    root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
    await vi.dynamicImportSettled();
    const shell = root.querySelector<HTMLElement>(".app-shell")!;
    const target = shell.querySelector("h1")!;
    target.dispatchEvent(new PointerEvent("pointerdown", { pointerId: 3, bubbles: true }));
    target.dispatchEvent(new PointerEvent("pointerup", { pointerId: 4, bubbles: true }));
    expect(shell.style.minHeight).toBe(288 + innerHeight + "px");
    target.dispatchEvent(new PointerEvent(end, { pointerId: 3, bubbles: true }));
    expect(shell.style.minHeight).toBe(288 + innerHeight + "px");
    await vi.waitFor(() => expect(shell.style.minHeight).toBe(""));
    expect(shell.style.overflowAnchor).toBe("");
  } finally {
    vi.unstubAllGlobals();
    localStorage.clear();
  }
});

it.each(["configuration", "edition", "owner"])("does not reuse a translated detail after a change of %s", async change => {
  const api = new ApiClient({ mode: "fixture" });
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  const read = vi.spyOn(api, "entryDetail").mockResolvedValueOnce(detail);
  start(api, "/ui/" + entry);
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  if (change === "edition") detail.build_id = "another-build";
  else history.replaceState(history.state, "", change === "owner" ? "/ui/?dataset=convergence" + entry : entry + "?upgrade=4");
  root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2));
  if (change === "configuration") expect(read.mock.calls[1]![1]?.get("upgrade_level")).toBe("4");
  localStorage.clear();
});

it("recovers a completed detail if navigation is reversed before the next paint", async () => {
  const api = new ApiClient({ mode: "fixture" });
  let resolve!: (value: unknown) => void;
  const read = vi.spyOn(api, "entryDetail").mockReturnValueOnce(new Promise(done => { resolve = done; }));
  start(api, "/ui/" + entry);
  await vi.dynamicImportSettled();
  const { updates, skip } = pausePageChange();
  moveTo("#/saved");
  expect(updates).toHaveLength(1);
  resolve(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  await vi.dynamicImportSettled();
  moveTo(entry);
  await updates[0]!();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(root.querySelector(".content-panel > .state-panel--loading")).toBeNull();
  expect(location.hash).toBe(entry);
  expect(skip).toHaveBeenCalledOnce();
  expect(read.mock.calls.length).toBeLessThanOrEqual(2);
});

it("ignores disabled chat diagnostics after navigation even before the new page paints", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const details = await api.diagnostics();
  let complete!: () => void;
  vi.spyOn(api, "diagnostics").mockReturnValue(new Promise(done => {
    complete = () => done({ ...details, answering: { ...details.answering, ui_enabled: false } });
  }));
  start(api, "/ui/#/integrations");
  await vi.waitFor(() => expect(root.querySelector(".app-shell")).not.toBeNull());
  const { updates } = pausePageChange();
  moveTo("#/saved");
  complete();
  await vi.dynamicImportSettled();
  expect(location.hash).toBe("#/saved");
  expect(updates).toHaveLength(1);
  await updates[0]!();
  expect(root.querySelector(".app-shell")?.getAttribute("data-page")).toBe("saved");
});

it("claims the canonical entry route before a following hashchange can remount it", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const read = vi.spyOn(api, "entryDetail");
  start(api, "/ui/" + entry.replace("/entry/", "/entity/"));
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  const article = root.querySelector(".entry-heading");
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  await vi.dynamicImportSettled();
  expect(location.hash).toBe(entry);
  expect(root.querySelector(".entry-heading")).toBe(article);
  expect(read).toHaveBeenCalledOnce();
});

it.each(["keyboard", "wheel", "pointer"])("respects %s input during the initial read before restoring focus", async action => {
  const api = new ApiClient({ mode: "fixture" });
  const article = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  let finish!: () => void;
  vi.spyOn(api, "entryDetail").mockReturnValueOnce(new Promise(done => { finish = () => done(article); }));
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  start(api, "/ui/" + entry);
  await vi.dynamicImportSettled();
  history.replaceState({ reading: {
    owner: "eldenring", entity: article.entry.entity_id, build: article.build_id,
    y: 450, focus: "#/search", collapsed: [],
  } }, "", location.href);
  const brand = root.querySelector<HTMLAnchorElement>("header a")!;
  if (action === "keyboard") {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab" }));
    brand.focus();
  } else window.dispatchEvent(new Event(action === "wheel" ? "wheel" : "pointerdown"));
  scroll.mockClear();
  finish();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading")).not.toBeNull());
  expect(document.activeElement).toBe(action === "keyboard" ? brand : document.body);
  expect(scroll).not.toHaveBeenCalledWith({ top: 450, behavior: "instant" });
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

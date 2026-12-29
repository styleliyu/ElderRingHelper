import { afterEach, expect, it, vi } from "vitest";

import { ApiClient } from "./api/client";
import { createApp } from "./app";
import "./entry-detail/page"; // Load the lazy route before timing the navigation assertions.
import type { CatalogResponse } from "./search/catalog";

const root = document.createElement("div");
const draft = "  Unsent5647  ";
const query = () => root.querySelector<HTMLInputElement>("[name=query]")!;
const back = () => root.querySelector<HTMLAnchorElement>(".entry-back");
let dispose: (() => void) | undefined;

function start(url: string, api: ApiClient, hasKey = true) {
  history.replaceState({ p10Navigation: 7 }, "", url);
  vi.stubGlobal("navigation", hasKey ? {
    get currentEntry() { return { key: "visit-" + (history.state?.p10Navigation ?? "initial") }; },
  } : undefined);
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  document.body.append(root);
  dispose = createApp(root, { api });
}

afterEach(() => {
  dispose?.();
  dispose = undefined;
  root.replaceChildren();
  root.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  history.replaceState(null, "", "/ui/#/search");
  localStorage.clear();
  sessionStorage.clear();
});

function edit(value: string) {
  const field = query();
  field.focus();
  field.value = value;
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

async function openResult(selector: string, text?: string) {
  await vi.waitFor(() => expect(root.querySelector(selector)).not.toBeNull());
  const link = root.querySelector<HTMLAnchorElement>(selector)!;
  if (text !== undefined) edit(text);
  const address = location.href;
  link.focus();
  link.click();
  await vi.waitFor(() => expect(back()).not.toBeNull());
  return { id: link.id, address };
}

it.each(["eldenring", "convergence"])("keeps the draft private when returning from %s", async owner => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
    { id: "eldenring", label: "原版", available: true },
    { id: "convergence", label: "法魂", available: true },
  ] });
  const search = vi.spyOn(ApiClient.prototype, "search");
  const suggestions = vi.spyOn(api, "suggestions");
  const push = vi.spyOn(history, "pushState");
  const replace = vi.spyOn(history, "replaceState");
  const store = vi.spyOn(Storage.prototype, "setItem");
  const multi = owner === "convergence";
  vi.stubGlobal("scrollY", 427);
  start(multi ? "/ui/?datasets=eldenring,convergence#/search?q=moon" : "/ui/#/search?q=moon", api);
  const { id, address } = await openResult(multi ? "#dataset-results-convergence .result-link" : ".result-link", draft);
  expect(api.datasetId).toBe(owner);
  vi.mocked(window.scrollTo).mockClear();
  history.back();
  await vi.waitFor(() => expect(document.activeElement?.id).toBe(id));
  expect(window.scrollTo).toHaveBeenCalledWith({ top: 427, behavior: "instant" });
  expect(query().value).toBe(draft);
  expect(location.href).toBe(address);

  const writeText = vi.fn<Clipboard["writeText"]>().mockResolvedValue(undefined);
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
  root.querySelector<HTMLButtonElement>("[data-action=copy-url]")!.click();
  expect(writeText).toHaveBeenCalledWith(address);

  expect(search).toHaveBeenCalled();
  for (const [body] of search.mock.calls) expect(body.query).toBe("moon");
  expect(suggestions).not.toHaveBeenCalled();
  const writes = [push.mock.calls, replace.mock.calls, store.mock.calls, history.state, localStorage, sessionStorage];
  expect(JSON.stringify(writes)).not.toContain(draft.trim());
});

it("honors a cleared draft when revisiting the article via Forward and returning in the app", async () => {
  start("/ui/#/search?q=moon", new ApiClient({ mode: "fixture" }));
  const { id, address } = await openResult(".result-link", draft);
  history.back();
  await vi.waitFor(() => expect(document.activeElement?.id).toBe(id));
  expect(query().value).toBe(draft);
  edit("");
  history.forward();
  await vi.waitFor(() => expect(back()).not.toBeNull());
  back()!.click();
  await vi.waitFor(() => expect(query()?.matches(":focus")).toBe(true));
  expect(query().value).toBe("");
  expect(location.href).toBe(address);
});

it("binds a draft to the newly paged catalog before opening a result", async () => {
  const api = new ApiClient({ mode: "fixture" });
  const page: CatalogResponse = {
    total: 31, offset: 0, limit: 30, facets: {},
    items: [{ id: "er:character:ranni", name: "菈妮", type: "character", dlc: null }],
  };
  vi.spyOn(api, "catalog").mockResolvedValueOnce(page).mockResolvedValue({
    ...page, offset: 30, items: [{ id: "er:weapon:dark-moon-greatsword", name: "暗月大剑", type: "weapon", dlc: null }],
  });
  start("/ui/#/search", api);
  await vi.waitFor(() => expect(root.querySelector(".catalog-pagination")).not.toBeNull());
  edit(draft);
  root.querySelectorAll<HTMLButtonElement>(".catalog-pagination button")[1]!.click();
  const { id } = await openResult('.result-link[href*="dark-moon-greatsword"]');
  back()!.click();
  await vi.waitFor(() => expect(document.activeElement?.id).toBe(id));
  expect(location.hash).toContain("offset=30");
  expect(query().value).toBe(draft);
});

it.each(["new visit", "different dataset", "missing key"])("discards the draft for a %s", async reason => {
  const api = new ApiClient({ mode: "fixture" });
  start("/ui/#/search?q=moon", api, reason !== "missing key");
  const source: unknown = history.state;
  await openResult(".result-link", draft);
  if (reason === "missing key") back()!.click();
  else {
    if (reason === "new visit") vi.stubGlobal("navigation", { currentEntry: { key: "fresh" } });
    const scope = reason === "different dataset" ? "?dataset=convergence" : "";
    history.pushState(source, "", `/ui/${scope}#/search?q=moon`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }
  await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
  expect(api.datasetId).toBe(reason === "different dataset" ? "convergence" : "eldenring");
  expect(query().value).toBe("moon");
});

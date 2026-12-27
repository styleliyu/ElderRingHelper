import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { mountReader } from "./reader";

const source = "er:skill:100";
const weapon = "er:weapon:3000000";
const other = "er:weapon:3000100";
function article(id: string) {
  const result = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  result.entry.entity_id = id;
  result.entry.name_zh = "题名 " + id;
  result.entry.name_en = "Title " + id;
  return result;
}

let owner: AbortController;
beforeEach(() => {
  owner = new AbortController();
  vi.useFakeTimers();
  vi.stubGlobal("innerWidth", 1280);
});
afterEach(() => {
  owner.abort();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
  setLocale("zh");
  history.replaceState(null, "", "/ui/#/search");
});

function setup() {
  const container = document.createElement("main");
  const sections = document.createElement("div");
  const add = (id: string) => {
    const link = document.createElement("a");
    link.href = entryHash(id);
    sections.append(link);
    return link;
  };
  const first = add(weapon);
  const second = add(other);
  const preview = document.createElement("button");
  preview.dataset.previewId = weapon;
  sections.append(preview);
  container.append(sections);
  document.body.append(container);
  const api = new ApiClient();
  const read = vi.spyOn(api, "entryDetail").mockImplementation(async id => article(id));
  mountReader(container, sections, api, article(source), owner.signal);
  const panel = () => container.querySelector<HTMLDialogElement>(".wiki-reader");
  return { container, panel, api, read, first, second, preview, add };
}
function key(link: EventTarget, key: string, altKey = false) {
  link.dispatchEvent(new KeyboardEvent("keydown", { key, altKey, bubbles: true, cancelable: true }));
}

it("does not read a self link, an external address, a configuration or a fly-by", async () => {
  const { first, second, add, read, panel } = setup();
  add(source).focus();
  await vi.advanceTimersByTimeAsync(350);
  first.href = "https://example.invalid/#/entry/other";
  first.focus();
  await vi.advanceTimersByTimeAsync(350);
  second.href += "?upgrade=3";
  second.focus();
  await vi.advanceTimersByTimeAsync(350);
  const brief = add(weapon);
  brief.dispatchEvent(new PointerEvent("pointerover", { pointerType: "mouse", bubbles: true }));
  await vi.advanceTimersByTimeAsync(220);
  brief.dispatchEvent(new PointerEvent("pointerout", { pointerType: "mouse", bubbles: true }));
  await vi.advanceTimersByTimeAsync(420);
  expect(read).not.toHaveBeenCalled();
  expect(panel()).toBeNull();
});

it("uses a single response from focus to pin and never reopens on Escape", async () => {
  const { first, read, panel } = setup();
  first.focus();
  await vi.advanceTimersByTimeAsync(319);
  expect(read).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1);
  expect(panel()?.classList.contains("wiki-reader--floating")).toBe(true);
  expect(panel()?.textContent).toContain("题名 " + weapon);
  panel()!.querySelector("button")!.click();
  expect(panel()?.classList.contains("wiki-reader--side")).toBe(true);
  expect(panel()?.querySelector<HTMLAnchorElement>("a[data-promote]")?.hash).toBe(entryHash(weapon));
  expect(read).toHaveBeenCalledOnce();
  key(document, "Escape");
  await vi.advanceTimersByTimeAsync(600);
  expect(document.activeElement).toBe(first);
  expect(panel()).toBeNull();
  expect(read).toHaveBeenCalledOnce();
});

it("preserves position in an independent side trail and ignores a detached trigger", async () => {
  const { first, panel } = setup();
  first.focus();
  key(first, "Enter", true);
  await vi.advanceTimersByTimeAsync(0);
  const reader = panel()!;
  reader.scrollTop = 86;
  const link = document.createElement("a");
  link.href = entryHash(other);
  reader.querySelector(".wiki-reader__body")!.append(link);
  first.remove();
  link.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(reader.textContent).toContain("题名 " + other);
  expect(reader.querySelector("button")?.textContent).toBe("返回上条");
  reader.querySelector("button")!.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(reader.textContent).toContain("题名 " + weapon);
  expect(reader.scrollTop).toBe(86);
  expect(reader.querySelector("[id]")).toBeNull();
  key(document, "Escape");
  expect(panel()).toBeNull();
});

it("keeps failed reads local and rejects an article from another build before retry", async () => {
  setLocale("en");
  const { panel, read, preview } = setup();
  read.mockResolvedValueOnce({ ...article(weapon), build_id: "other-build" });
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.textContent).toContain("Preview unavailable");
  expect(panel()?.textContent).not.toContain("Title");
  panel()!.querySelector<HTMLButtonElement>(".wiki-reader__status button")!.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.textContent).toContain("Title " + weapon);
  expect(preview.isConnected).toBe(true);
});

it("cancels old previews, ignores late responses and disposes on navigation", async () => {
  const { first, second, read, panel } = setup();
  let resolve!: (detail: EntryDetailResponse) => void;
  read.mockReturnValueOnce(new Promise<EntryDetailResponse>(done => { resolve = done; }));
  first.focus();
  await vi.advanceTimersByTimeAsync(340);
  second.focus();
  await vi.advanceTimersByTimeAsync(340);
  expect(read.mock.calls[0]?.[2]?.aborted).toBe(true);
  resolve(article(weapon));
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.textContent).toContain("题名 " + other);
  owner.abort();
  expect(panel()).toBeNull();
  expect(read.mock.calls[1]?.[2]?.aborted).toBe(true);
});

it("uses a mobile sheet and keeps a browser back operation on the source article", async () => {
  vi.stubGlobal("innerWidth", 390);
  history.replaceState({ p10Navigation: 9 }, "", "/ui/" + entryHash(source));
  const { first, preview, read, panel } = setup();
  first.focus();
  await vi.advanceTimersByTimeAsync(500);
  expect(read).not.toHaveBeenCalled();
  const url = location.href;
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.classList.contains("wiki-reader--sheet")).toBe(true);
  expect(history.state).toEqual({ p10Navigation: 9, previewFor: url });
  history.replaceState({ p10Navigation: 9 }, "", url);
  window.dispatchEvent(new PopStateEvent("popstate"));
  expect(panel()).toBeNull();
  expect(document.activeElement).toBe(preview);
  expect(location.href).toBe(url);
});

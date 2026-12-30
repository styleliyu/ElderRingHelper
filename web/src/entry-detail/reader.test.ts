import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
import { rememberReading } from "../entry-reading";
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

function setup(rememberOrigin?: (trigger: HTMLElement) => void) {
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
  const detail = article(source);
  mountReader(container, sections, api, detail, owner.signal, rememberOrigin);
  const panel = () => container.querySelector<HTMLDialogElement>(".wiki-reader");
  return { container, panel, api, read, first, second, preview, add, detail };
}
function key(link: EventTarget, key: string, altKey = false) {
  link.dispatchEvent(new KeyboardEvent("keydown", { key, altKey, bubbles: true, cancelable: true }));
}

function simulateColumns(trigger: HTMLElement, panel: () => HTMLDialogElement | null) {
  vi.stubGlobal("innerHeight", 900);
  vi.stubGlobal("scrollY", 393);
  const scroll = vi.fn(({ top }: ScrollToOptions) => { vi.stubGlobal("scrollY", top); });
  vi.stubGlobal("scrollTo", scroll);
  // The acquisition card moves below weapon stats when the reader takes a column.
  const top = () => (panel()?.classList.contains("wiki-reader--side") ? 1800 : 771) - window.scrollY;
  vi.spyOn(trigger, "getBoundingClientRect").mockImplementation(() => new DOMRect(50, top(), 84, 21));
  return { scroll, top };
}

it("does not open previews underneath an active lookup dialog", async () => {
  const { read, first, second, panel } = setup();
  const lookup = document.createElement("dialog");
  first.after(lookup);
  first.focus();
  lookup.open = true;
  await vi.advanceTimersByTimeAsync(340);
  lookup.append(second);
  second.focus();
  second.dispatchEvent(new PointerEvent("pointermove", { bubbles: true, pointerType: "mouse" }));
  key(second, "Enter", true);
  await vi.advanceTimersByTimeAsync(340);
  expect(panel()).toBeNull();
  expect(read).not.toHaveBeenCalled();
  lookup.remove();
  first.focus();
  await vi.advanceTimersByTimeAsync(340);
  expect(read).toHaveBeenCalledOnce();
  expect(panel()?.open).toBe(true);
});

it("leaves Escape to the top dialog while an article is pinned", async () => {
  const { preview, panel } = setup();
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  const lookup = document.createElement("dialog");
  document.body.append(lookup);
  lookup.open = true;
  const escape = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  expect(lookup.dispatchEvent(escape)).toBe(true);
  expect(panel()?.open).toBe(true);
  lookup.remove();
  key(document, "Escape");
  expect(panel()?.open).not.toBe(true);
});

it("holds the source link in place on pin and at its latest visible position on close", async () => {
  const { first, panel } = setup();
  const { scroll, top } = simulateColumns(first, panel);
  first.focus();
  await vi.advanceTimersByTimeAsync(340);
  expect(scroll).not.toHaveBeenCalled();
  expect(top()).toBe(378);
  panel()!.querySelector("button")!.click();
  expect(top()).toBe(378);
  expect(scroll).toHaveBeenCalledTimes(1);
  vi.stubGlobal("scrollY", 1349);
  expect(top()).toBe(451);
  key(document, "Escape");
  expect(top()).toBe(451);
  expect(document.activeElement).toBe(first);
  key(first, "Enter", true);
  await vi.advanceTimersByTimeAsync(0);
  expect(top()).toBe(451);
  panel()!.querySelector<HTMLButtonElement>(".wiki-reader__tools button:last-child")!.click();
  expect(top()).toBe(451);
  expect(document.activeElement).toBe(first);
  expect(scroll).toHaveBeenCalledTimes(4);
});

it("keeps the last trigger in place when pinning would exceed the new scroll limit", async () => {
  const { preview, panel } = setup();
  const section = preview.parentElement!;
  const { scroll, top } = simulateColumns(preview, panel);
  scroll.mockImplementation(({ top }: ScrollToOptions) => {
    const limit = 1374 + (parseFloat(section.style.marginBlockEnd) || 0);
    vi.stubGlobal("scrollY", Math.min(top!, limit));
  });
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(top()).toBe(378);
  expect(section.style.marginBlockEnd).toBe("48px");
  key(document, "Escape");
  expect(top()).toBe(378);
  expect(section.style.marginBlockEnd).toBe("");
  expect(document.activeElement).toBe(preview);
});

it("keeps a returning preview button below the sticky directory after scrolling past it", async () => {
  const { preview, panel } = setup();
  const section = preview.parentElement!;
  section.className = "detail-section";
  section.style.scrollMarginTop = "126px";
  const { top } = simulateColumns(preview, panel);
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(top()).toBe(378);
  vi.stubGlobal("scrollY", 2200);
  key(document, "Escape");
  expect(document.activeElement).toBe(preview);
  expect(top()).toBeGreaterThanOrEqual(126);
  expect(top() + 21).toBeLessThanOrEqual(window.innerHeight);
});

it("does not pull the page back on a late response or when navigating away", async () => {
  const { first, read, panel } = setup();
  const { scroll, top } = simulateColumns(first, panel);
  let resolve!: (detail: EntryDetailResponse) => void;
  read.mockImplementationOnce(() => new Promise(done => { resolve = done; }));
  key(first, "Enter", true);
  expect(top()).toBe(378);
  vi.stubGlobal("scrollY", 1900);
  resolve(article(weapon));
  await vi.advanceTimersByTimeAsync(0);
  expect(top()).toBe(-100);
  owner.abort();
  expect(panel()).toBeNull();
  expect(scroll).toHaveBeenCalledTimes(1);
});

it.each(["article", "toolbar"])("keeps focus in the %s while a pinned preview finishes loading", async target => {
  const { preview, first, read, panel } = setup();
  let finish!: () => void;
  read.mockImplementationOnce(() => new Promise(done => { finish = () => done(article(weapon)); }));
  preview.click();
  expect(document.activeElement).toBe(panel()!.querySelector(".wiki-reader__tools button:last-child"));
  const focused = target === "article" ? first : panel()!.querySelector<HTMLAnchorElement>("[data-promote]")!;
  focused.focus();
  finish();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.textContent).toContain("题名 " + weapon);
  expect(document.activeElement).toBe(focused);
});

it("reports the original desktop link only on opening the full article, before navigation", async () => {
  const remember = vi.fn();
  const { container, first, panel } = setup(remember);
  key(first, "Enter", true);
  await vi.advanceTimersByTimeAsync(0);
  expect(remember).not.toHaveBeenCalled();
  const promote = panel()!.querySelector<HTMLAnchorElement>("a[data-promote]")!;
  const navigate = vi.fn();
  container.addEventListener("click", event => {
    if (!event.defaultPrevented && !event.ctrlKey) navigate();
    event.preventDefault();
  });
  promote.dispatchEvent(new MouseEvent("click", { ctrlKey: true, bubbles: true, cancelable: true }));
  expect(remember).not.toHaveBeenCalled();
  promote.click();
  expect(remember).toHaveBeenCalledExactlyOnceWith(first);
  expect(remember).toHaveBeenCalledBefore(navigate);
});

it("saves the mobile button on the source history entry, before pushing the sheet", async () => {
  vi.stubGlobal("innerWidth", 390);
  const remember = vi.fn((trigger: HTMLElement) => {
    history.replaceState({ focus: trigger.dataset.previewId }, "", location.href);
  });
  const { container, panel, preview } = setup(remember);
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(history.state).toEqual({ focus: weapon, previewFor: location.href });
  container.addEventListener("click", event => event.preventDefault());
  panel()!.querySelector<HTMLAnchorElement>("a[data-promote]")!.click();
  expect(remember).toHaveBeenCalledExactlyOnceWith(preview);
});

it("does not save again on narrow promotion if the sheet history marker has changed", async () => {
  vi.stubGlobal("innerWidth", 959);
  const remember = vi.fn();
  const { container, panel, preview } = setup(remember);
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  history.replaceState({}, "", location.href);
  container.addEventListener("click", event => event.preventDefault());
  panel()!.querySelector<HTMLAnchorElement>("a[data-promote]")!.click();
  expect(remember).toHaveBeenCalledExactlyOnceWith(preview);
});

it.each([959, 960])("does not save the origin again for ordinary preview links at %i px", async width => {
  vi.stubGlobal("innerWidth", width);
  const remember = vi.fn();
  const { panel, preview } = setup(remember);
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  const link = document.createElement("a");
  link.href = entryHash(other);
  panel()!.querySelector(".wiki-reader__body")!.append(link);
  link.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.textContent).toContain("题名 " + other);
  expect(remember).toHaveBeenCalledTimes(width < 960 ? 1 : 0);
});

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
  brief.dispatchEvent(new PointerEvent("pointermove", { pointerType: "mouse", bubbles: true }));
  await vi.advanceTimersByTimeAsync(220);
  brief.dispatchEvent(new PointerEvent("pointerout", { pointerType: "mouse", bubbles: true }));
  await vi.advanceTimersByTimeAsync(420);
  expect(read).not.toHaveBeenCalled();
  expect(panel()).toBeNull();
});

it("waits for the mouse to move when a restored link appears under a stationary pointer", async () => {
  const { first, panel, read } = setup();
  const mouse = { pointerType: "mouse", bubbles: true };
  first.dispatchEvent(new PointerEvent("pointerover", mouse));
  await vi.advanceTimersByTimeAsync(500);
  expect(read).not.toHaveBeenCalled();
  expect(panel()).toBeNull();
  first.dispatchEvent(new PointerEvent("pointermove", mouse));
  await vi.advanceTimersByTimeAsync(250);
  first.dispatchEvent(new PointerEvent("pointermove", mouse));
  await vi.advanceTimersByTimeAsync(70);
  expect(read).toHaveBeenCalledOnce();
  expect(panel()?.classList.contains("wiki-reader--floating")).toBe(true);
});

it.each([false, true])("restores a link without reopening its preview, even when delayed (%s)", async delayed => {
  const { container, first, read, panel } = setup();
  const parent = first.parentElement!;
  const detail = article(source);
  history.replaceState({ reading: {
    owner: "eldenring", entity: source, build: detail.build_id, y: 0, collapsed: [], focus: entryHash(weapon),
  } }, "", entryHash(source));
  if (delayed) first.remove();
  const reading = rememberReading(container, "eldenring", detail, history, location);
  try {
    if (delayed) parent.append(first);
    await vi.advanceTimersByTimeAsync(1000);
    expect(document.activeElement).toBe(first);
    expect(read).not.toHaveBeenCalled();
    expect(panel()).toBeNull();
    key(first, "Enter", true);
    await vi.advanceTimersByTimeAsync(0);
    expect(panel()?.classList.contains("wiki-reader--side")).toBe(true);
    key(document, "Escape");
    expect(document.activeElement).toBe(first);
    first.blur();
    first.focus();
    await vi.advanceTimersByTimeAsync(320);
    expect(panel()?.classList.contains("wiki-reader--floating")).toBe(true);
    expect(read).toHaveBeenCalledTimes(2);
  } finally { reading.dispose(); }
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

it.each(["version", "dataset"])("rejects a preview with a mismatched %s even when the build and entry match", async mismatch => {
  const { panel, read, preview } = setup();
  const detail = article(weapon);
  if (mismatch === "version") detail.data_version += ".1";
  else Object.assign(detail, { dataset_id: "convergence" });
  read.mockResolvedValueOnce(detail);
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.querySelector(".wiki-reader__status")?.textContent).toContain("无法读取预览");
  expect(panel()?.querySelector(".wiki-reader__body")).toBeNull();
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

it.each(["button", "anchor", "twice", "direct", "late", "absent", "disabled", "download", "unissued", "marker",
  "library", "build", "entry", "config", "navigation"])(
  "checks the preview trigger and source on a language remount (%s)", async change => {
    vi.stubGlobal("innerWidth", 390);
    const address = "/ui/?dataset=eldenring" + entryHash(source) + "?upgrade=9";
    const original = { p10Navigation: 4 };
    history.replaceState(original, "", address);
    const push = vi.spyOn(history, "pushState");
    const { container, api, read, preview, detail, first } = setup();
    const anchor = change === "anchor" || change === "download";
    const sourceButton = anchor ? first : preview;
    const duplicate = sourceButton.cloneNode(true) as HTMLElement;
    sourceButton.after(duplicate);
    if (anchor) key(duplicate, "Enter", true);
    else duplicate.click();
    await vi.advanceTimersByTimeAsync(0);
    const sheet = structuredClone(history.state);
    expect(sheet).toEqual({ ...original, previewFor: location.href });
    history.replaceState(original, "", address);
    window.dispatchEvent(new PopStateEvent("popstate"));
    owner.abort();
    container.remove();
    owner = new AbortController();
    setLocale("en", false);
    let translated = address.replace("?", "?lang=en&");
    if (change === "twice" || change === "direct") {
      history.replaceState(original, "", translated);
      const english = document.createElement("main");
      mountReader(english, english, api, detail, owner.signal);
      owner.abort();
      owner = new AbortController();
      setLocale("zh", false);
      translated = address;
    }
    if (change === "marker") sheet.previewFor += "-fake";
    if (change === "library") api.setDataset("convergence");
    if (change === "build") detail.build_id += "-revision";
    if (change === "entry") detail.entry.entity_id = other;
    if (change === "config") translated = translated.replace("upgrade=9", "upgrade=8");
    if (change === "navigation") sheet.p10Navigation++;
    history.replaceState(original, "", translated);
    const root = document.createElement("main");
    const sections = document.createElement("section");
    const target = duplicate.cloneNode(true) as HTMLElement;
    if (change === "disabled") target.setAttribute("disabled", "");
    if (change === "download") target.setAttribute("download", "");
    sections.append(sourceButton.cloneNode(true));
    if (change !== "absent") sections.append(target);
    root.append(sections);
    document.body.append(root);
    let finish!: () => void;
    if (change === "late") read.mockImplementationOnce(() => new Promise(done => { finish = () => done(article(weapon)); }));
    const client = change === "unissued" ? { datasetId: api.datasetId, entryDetail: read } as unknown as ApiClient : api;
    mountReader(root, sections, client, detail, owner.signal);
    history.replaceState(change === "direct" ? original : sheet, "", translated);
    const replace = vi.spyOn(history, "replaceState");
    window.dispatchEvent(new PopStateEvent("popstate"));
    await vi.advanceTimersByTimeAsync(0);
    expect(push).toHaveBeenCalledOnce();
    const panel = () => root.querySelector(".wiki-reader--sheet[open]");
    if (change === "anchor" || change === "button" || change === "twice" || change === "late") {
      expect(panel()).toBeTruthy();
      expect(history.state).toEqual({ ...original, previewFor: location.href });
      expect(read).toHaveBeenCalledTimes(2);
      const rebound = history.state;
      history.replaceState(original, "", translated);
      window.dispatchEvent(new PopStateEvent("popstate"));
      expect(document.activeElement).toBe(target);
      if (change === "late") {
        expect(read.mock.calls[1]![2]?.aborted).toBe(true);
        target.blur();
        finish();
        await vi.advanceTimersByTimeAsync(0);
        expect(document.activeElement).toBe(document.body);
      } else {
        history.replaceState(rebound, "", translated);
        window.dispatchEvent(new PopStateEvent("popstate"));
        await vi.advanceTimersByTimeAsync(0);
        expect(panel()).toBeTruthy();
        expect(read).toHaveBeenCalledTimes(3);
        expect(push).toHaveBeenCalledOnce();
        history.replaceState(original, "", translated);
        window.dispatchEvent(new PopStateEvent("popstate"));
        expect(document.activeElement).toBe(target);
      }
    } else {
      expect(read).toHaveBeenCalledOnce();
      expect(replace).not.toHaveBeenCalled();
    }
    expect(panel()).toBeNull();
  },
);

it("uses a mobile sheet and keeps a browser back operation on the source article", async () => {
  vi.stubGlobal("innerWidth", 390);
  history.replaceState({ p10Navigation: 9 }, "", "/ui/" + entryHash(source));
  const { first, preview, read, panel } = setup();
  const detail = article(weapon);
  detail.entry.description = null;
  detail.sections = [];
  detail.catalog_navigation = { filters: [
      { facet: "types", value: "weapon" }, { facet: "regions", value: "Caelid" },
      { facet: "acquisition_types", value: "boss_reward" },
    ], peers: [{ id: other, name: "同类武器" }] };
  read.mockResolvedValueOnce(detail).mockResolvedValueOnce(article(other)).mockResolvedValueOnce(detail);
  first.focus();
  await vi.advanceTimersByTimeAsync(500);
  expect(read).not.toHaveBeenCalled();
  const url = location.href;
  preview.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.classList.contains("wiki-reader--sheet")).toBe(true);
  expect(panel()?.textContent).toContain("首领奖励");
  expect(panel()?.textContent).toContain("盖利德");
  expect(panel()?.querySelector(".catalog-tags a")).toBeNull();
  expect(panel()?.querySelector(".catalog-notice")?.textContent).toContain("暂无词条说明");
  const next = panel()!.querySelector<HTMLAnchorElement>(".catalog-peers a")!;
  expect(next.hash).toBe(entryHash(other));
  next.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.querySelector("h2")?.textContent).toBe("题名 " + other);
  panel()!.querySelector<HTMLButtonElement>(".wiki-reader__tools button")!.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(panel()?.querySelector("h2")?.textContent).toBe("题名 " + weapon);
  expect(panel()?.querySelector(".catalog-peers a")?.textContent).toBe("同类武器");
  expect(history.state).toEqual({ p10Navigation: 9, previewFor: url });
  history.replaceState({ p10Navigation: 9 }, "", url);
  window.dispatchEvent(new PopStateEvent("popstate"));
  expect(panel()).toBeNull();
  expect(document.activeElement).toBe(preview);
  expect(location.href).toBe(url);
});

it("explains missing content in a restricted preview without advertising a full text", async () => {
  setLocale("en");
  const { panel, read, first } = setup();
  const detail = article(weapon);
  detail.entry.description = null;
  detail.sections = [{ kind: "overview", availability: "restricted_by_profile", context: {}, source_refs: [] }];
  read.mockResolvedValueOnce(detail);
  first.focus();
  await vi.advanceTimersByTimeAsync(350);
  expect(panel()?.querySelector(".catalog-notice")?.textContent).toContain("No description");
  expect(panel()?.querySelector("[data-promote]")?.textContent).toBe("Open entry");
  expect(panel()?.querySelector(".catalog-tags, .catalog-peers")).toBeNull();
});

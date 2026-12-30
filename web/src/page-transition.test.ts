import { afterEach, expect, it, vi } from "vitest";
import { pageTransitions } from "./page-transition";

const root = document.createElement("div");
const render = vi.fn();
const completions: (() => void)[] = [];

function install() {
  root.innerHTML = '<div class="app-shell"><main class="content-panel"></main></div>';
  const updates: (() => Promise<void> | void)[] = [];
  const skipTransition = vi.fn();
  const start = vi.fn((update: () => Promise<void> | void) => {
    updates.push(update);
    return { ready: Promise.resolve(), finished: new Promise<void>(resolve => completions.push(resolve)), skipTransition };
  });
  Object.defineProperty(document, "startViewTransition", { value: start, configurable: true });
  return { ...pageTransitions(root), updates, skipTransition, start };
}

afterEach(() => {
  root.remove();
  for (const finish of completions.splice(0)) finish();
  Reflect.deleteProperty(document, "startViewTransition");
  document.documentElement.classList.remove("previous-page");
  delete document.documentElement.dataset.reducedMotion;
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  render.mockClear();
});

it("leaves the incoming page live and restores root capture before the next transition", async () => {
  const { present, updates, cancel } = install();
  const snapshot = () => document.documentElement.classList.contains("previous-page");
  present("first", render);
  expect(snapshot()).toBe(false);
  updates[0]!();
  expect(snapshot()).toBe(true);
  present("next", render);
  expect(snapshot()).toBe(false);
  updates[1]!();
  completions[0]!();
  await Promise.resolve();
  expect(snapshot()).toBe(true);
  completions[1]!();
  await Promise.resolve();
  expect(snapshot()).toBe(false);
  present("last", render);
  updates[2]!();
  cancel();
  expect(snapshot()).toBe(false);
});

it("coalesces matching history events and rejects callbacks from superseded pages", () => {
  const { present, updates, cancel, skipTransition } = install();
  present("article", render);
  present("article", render);
  present("map", render);
  expect(updates).toHaveLength(2);
  expect(skipTransition).toHaveBeenCalledTimes(1);
  updates[0]!();
  expect(render).not.toHaveBeenCalled();
  updates[1]!();
  expect(render).toHaveBeenCalledOnce();
  present("search", render);
  cancel();
  updates[2]!();
  expect(render).toHaveBeenCalledOnce();
});

it("prevents a second activation on outgoing content while leaving navigation available", () => {
  const { present, updates, cancel } = install();
  const main = root.querySelector("main")!;
  const header = document.createElement("header");
  main.before(header);
  document.body.append(root);
  const link = document.createElement("button");
  main.append(link);
  link.focus();
  expect(document.activeElement).toBe(link);
  present("first", render);
  expect(document.activeElement).not.toBe(link);
  expect(main.inert).toBe(true);
  expect(header.inert).toBeFalsy();
  present("next", () => {
    expect(main.inert).toBe(false);
    main.replaceWith(document.createElement("main"));
  });
  updates[0]!();
  expect(main.inert).toBe(true);
  updates[1]!();
  const next = root.querySelector("main")!;
  expect(next.inert).toBeFalsy();
  present("back", render);
  expect(next.inert).toBe(true);
  cancel();
  expect(next.inert).toBe(false);
});

it("ends the captured frame when reading moves and stops listening after the transition", async () => {
  const { present, skipTransition, updates } = install();
  vi.stubGlobal("scrollY", 330);
  present("article", render);
  updates[0]!();
  await Promise.resolve();
  window.dispatchEvent(new Event("scroll"));
  expect(skipTransition).not.toHaveBeenCalled();
  vi.stubGlobal("scrollY", 490);
  window.dispatchEvent(new Event("scroll"));
  expect(skipTransition).toHaveBeenCalledOnce();
  completions.shift()!();
  await Promise.resolve();
  window.dispatchEvent(new Event("scroll"));
  expect(skipTransition).toHaveBeenCalledOnce();
});

it("renders filter changes immediately and invalidates a previously scheduled page", () => {
  const { present, skipTransition, updates, start } = install();
  present("entry", render);
  const filter = vi.fn();
  present("search", filter, false);
  expect(filter).toHaveBeenCalledOnce();
  expect(start).toHaveBeenCalledOnce();
  expect(skipTransition).toHaveBeenCalledOnce();
  updates[0]!();
  expect(render).not.toHaveBeenCalled();
});

it("lets the browser hit-test immediately while holding only the old image through a quick read", async () => {
  const { present, updates } = install();
  const host = root.querySelector("main")!;
  const held = () => document.documentElement.classList.contains("page-waiting");
  present("entry", () => { host.innerHTML = '<div class="state-panel--loading">Module</div>'; });
  expect(updates[0]!()).toBeUndefined();
  host.innerHTML = '<div class="state-panel--loading">Detail</div>';
  await Promise.resolve();
  expect(held()).toBe(true);
  host.innerHTML = "<article>Ready</article>";
  await Promise.resolve();
  expect(held()).toBe(false);
});

it("releases a topic on its final busy state change without needing another DOM insertion", async () => {
  const { present, updates, cancel } = install();
  const host = root.querySelector("main")!;
  present("topic", () => { host.innerHTML = '<article class="topic-page" aria-busy="true">Chapter</article>'; });
  updates[0]!();
  expect(document.documentElement.classList.contains("page-waiting")).toBe(true);
  host.firstElementChild!.removeAttribute("aria-busy");
  await Promise.resolve();
  expect(document.documentElement.classList.contains("page-waiting")).toBe(false);
  cancel();
});

it.each([true, false])("commits the reader's next choice without capturing an intermediate page (waiting=%s)", async waiting => {
  const { present, updates, start, skipTransition } = install();
  const host = root.querySelector("main")!;
  present("saved", () => {
    if (waiting) host.innerHTML = '<div class="state-panel--loading"></div>';
  });
  updates[0]!();
  await Promise.resolve();
  present("search", render);
  expect(skipTransition).toHaveBeenCalledOnce();
  expect(render).toHaveBeenCalledOnce();
  expect(start).toHaveBeenCalledOnce();
  expect(document.documentElement.classList.contains("previous-page")).toBe(false);
  expect(document.documentElement.classList.contains("page-waiting")).toBe(false);
  completions[0]!();
  await Promise.resolve();
  present("reading", render);
  expect(start).toHaveBeenCalledTimes(2);
  updates[1]!();
  expect(render).toHaveBeenCalledTimes(2);
});

it.each([true, false])("releases a pending read on cancellation or deadline (cancel=%s)", async interrupt => {
  vi.useFakeTimers();
  const { present, updates, cancel } = install();
  present("map", () => { root.querySelector("main")!.innerHTML = '<div class="map-loading"></div>'; });
  expect(updates[0]!()).toBeUndefined();
  expect(document.documentElement.classList.contains("page-waiting")).toBe(true);
  if (interrupt) cancel();
  else vi.advanceTimersByTime(150);
  expect(document.documentElement.classList.contains("page-waiting")).toBe(false);
  expect(vi.getTimerCount()).toBe(0);
});

it("releases a held image on browser cancellation without clearing the next page", async () => {
  vi.useFakeTimers();
  const { present, updates } = install();
  const wait = () => { root.querySelector("main")!.innerHTML = '<div class="map-loading"></div>'; };
  present("entry", wait);
  updates[0]!();
  present("map", wait);
  updates[1]!();
  completions.shift()!();
  await Promise.resolve();
  expect(document.documentElement.classList.contains("page-waiting")).toBe(true);
  completions.shift()!();
  await Promise.resolve();
  expect(document.documentElement.classList.contains("page-waiting")).toBe(false);
  expect(vi.getTimerCount()).toBe(0);
});

it("renders directly on first visit, in hidden tabs and with reduced motion or an older browser", () => {
  const { present, start } = install();
  document.documentElement.dataset.reducedMotion = "true";
  present("map", render);
  document.documentElement.dataset.reducedMotion = "false";
  const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
  present("search", render);
  hidden.mockReturnValue(false);
  root.replaceChildren();
  present("entry", render);
  Reflect.deleteProperty(document, "startViewTransition");
  root.innerHTML = '<div class="app-shell"></div>';
  present("home", render);
  expect(start).not.toHaveBeenCalled();
  expect(render).toHaveBeenCalledTimes(4);
});

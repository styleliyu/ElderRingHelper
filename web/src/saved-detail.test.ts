import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { setLocale } from "./i18n";
import { SavedLibrary, savedToggle, type SavedItem } from "./saved";
import { mountSavedDetail } from "./saved-detail";
import { NOTE_LIMIT } from "./saved-progress";

const moonveil: SavedItem = { kind: "entry", id: "er:weapon:9060000", label: "名刀月隐", entryType: "weapon" };
let library: SavedLibrary;
let actions: HTMLElement;
let life: AbortController;

beforeEach(() => {
  library = new SavedLibrary();
  life = new AbortController();
  actions = document.createElement("div");
  document.body.append(actions);
});

afterEach(() => {
  life.abort();
  actions.remove();
  vi.restoreAllMocks();
  window.localStorage.clear();
  setLocale("zh", false);
});

function mount(dataset = "eldenring", item = moonveil): HTMLButtonElement {
  const control = savedToggle(library, dataset, () => ({ ...item }));
  actions.append(control);
  mountSavedDetail(actions, library, dataset, item.id, life.signal);
  return control.querySelector("button")!;
}

function done(): HTMLInputElement {
  return actions.querySelector<HTMLInputElement>(".saved-detail .saved-progress input")!;
}

async function editor(): Promise<HTMLTextAreaElement> {
  actions.querySelector<HTMLElement>(".saved-detail summary")!.click();
  await vi.waitFor(() => expect(actions.querySelector("textarea")).not.toBeNull());
  return actions.querySelector("textarea")!;
}

function enter(field: HTMLTextAreaElement, text: string, composing = false): void {
  field.value = text;
  field.dispatchEvent(new InputEvent("input", { bubbles: true, isComposing: composing }));
}

it("uses only the current library for identical IDs and follows save and unsave immediately", async () => {
  const base = { ...moonveil, completed: true, note: "原版已获得" };
  library.set("eldenring", base, true);
  const other = savedToggle(library, "eldenring", () => moonveil);
  actions.append(other);
  const button = mount("convergence");
  expect(actions.querySelector(".saved-detail")).toBeNull();
  button.click();
  expect(actions.querySelectorAll(".saved-detail")).toHaveLength(1);
  expect(actions.querySelector("textarea")).toBeNull();
  expect(actions.textContent).toContain("想要");
  expect(done().checked).toBe(false);
  expect(done().getAttribute("aria-label")).toContain("法魂");
  const input = await editor();
  expect(input.value).toBe("");
  enter(input, "等拿到法魂版再打");
  done().click();
  expect(actions.textContent).toContain("已获得");
  expect(library.list("eldenring")).toEqual([base]);
  expect(library.list("convergence")).toEqual([{ ...moonveil, completed: true, note: "等拿到法魂版再打" }]);
  other.dispatchEvent(new CustomEvent("savedchange", { bubbles: true, detail: { kind: "entry", id: moonveil.id } }));
  expect(actions.querySelector("textarea")).toBe(input);
  button.click();
  expect(actions.querySelector(".saved-detail")).toBeNull();
  expect(input.value).toBe("");
  enter(input, "late");
  expect(library.list("convergence")).toEqual([]);
  button.click();
  expect(done().checked).toBe(false);
  expect((await editor()).value).toBe("");
});

it("does not publish note text to links, page text, saved events, requests or the global input handler", async () => {
  const send = vi.spyOn(window, "fetch");
  const events: unknown[] = [];
  const privateText = "先调查盖尔坑道\n<em>线索</em> #/feedback?notes=private";
  const share = document.createElement("a");
  share.href = "#/feedback";
  actions.append(share);
  const href = window.location.href;
  actions.addEventListener("savedchange", event => events.push((event as CustomEvent).detail));
  actions.addEventListener("input", event => events.push((event.target as HTMLInputElement).value));
  mount().click();
  const field = await editor();
  expect(field.maxLength).toBe(NOTE_LIMIT);
  expect(field.autocomplete).toBe("off");
  expect(field.spellcheck).toBe(false);
  enter(field, privateText);
  expect(library.list("eldenring")[0]?.note).toBe(privateText);
  expect(actions.innerHTML).not.toContain("先调查");
  expect(actions.querySelector(".saved-detail a")).toBeNull();
  expect(share.hash).toBe("#/feedback");
  expect(window.location.href).toBe(href);
  expect(events).toEqual([{ kind: "entry", id: moonveil.id }]);
  expect(send).not.toHaveBeenCalled();
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  await vi.waitFor(() => expect(actions.querySelector("textarea")).toBeNull());
  expect(document.activeElement).toBe(actions.querySelector("summary"));
  const again = await editor();
  expect(again.value).toBe(privateText);
  enter(again, " ");
  expect(library.list("eldenring")[0]?.note).toBeUndefined();
});

it("keeps unfinished IME input out of storage and lets Escape cancel composition before closing", async () => {
  library.set("eldenring", { ...moonveil, note: "原文" }, true);
  mount();
  const field = await editor();
  const open = actions.querySelector("details")!;
  field.dispatchEvent(new CompositionEvent("compositionstart"));
  enter(field, "原文tui", true);
  expect(library.list("eldenring")[0]?.note).toBe("原文");
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(open.open).toBe(true);
  field.value = "原文追加";
  field.dispatchEvent(new CompositionEvent("compositionend"));
  await Promise.resolve();
  expect(library.list("eldenring")[0]?.note).toBe("原文追加");
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", keyCode: 229 }));
  expect(open.open).toBe(true);
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  expect(open.open).toBe(false);
});

it("supports legacy entries and generic completion labels in English", async () => {
  setLocale("en", false);
  const npc: SavedItem = { kind: "entry", id: "er:npc:ranni", label: "Ranni" };
  window.localStorage.setItem("elden-rag:saved:v1:eldenring:entry:" + npc.id, npc.label);
  mount("eldenring", npc);
  expect(actions.textContent).toContain("Pending");
  done().click();
  expect(actions.textContent).toContain("Completed");
  expect(done().getAttribute("aria-label")).toContain("Ranni");
  const field = await editor();
  enter(field, "a".repeat(NOTE_LIMIT + 15));
  expect(new SavedLibrary().list("eldenring")).toEqual([{ ...npc, completed: true, note: "a".repeat(NOTE_LIMIT) }]);
});

it("uses the existing session fallback and warns when the browser rejects writes", async () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
  mount().click();
  done().click();
  enter(await editor(), "先保留在本次使用中");
  expect(library.list("eldenring")[0]).toMatchObject({ completed: true, note: "先保留在本次使用中" });
  expect(actions.querySelector(".saved-progress-warning")?.textContent).toContain("本次使用");
});

it("refreshes same-library storage changes and releases detached controls and listeners on abort", async () => {
  const button = mount();
  const otherTab = new SavedLibrary();
  otherTab.set("eldenring", moonveil, true);
  const refresh = () => window.dispatchEvent(new StorageEvent("storage", { key: window.localStorage.key(0) }));
  refresh();
  expect(button.getAttribute("aria-pressed")).toBe("true");
  const field = await editor();
  const progress = done();
  field.dispatchEvent(new CompositionEvent("compositionstart"));
  field.value = "未完成输入";
  field.dispatchEvent(new CompositionEvent("compositionend"));
  life.abort();
  progress.click();
  await Promise.resolve();
  expect(library.list("eldenring")).toEqual([moonveil]);
  refresh();
  actions.dispatchEvent(new CustomEvent("savedchange"));
  expect(actions.querySelector(".saved-detail")).toBeNull();
  expect(button.isConnected).toBe(true);
});

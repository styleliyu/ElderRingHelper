import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";

const selected = ["eldenring", "convergence"];
const weapon = { kind: "entry" as const, id: "er:weapon:9060000", label: "名刀月隐", entryType: "weapon" };
const npc = { kind: "entry" as const, id: "er:npc:1", label: "菈妮", entryType: "npc" };
const host = document.createElement("div");
let library: SavedLibrary;
let dispose: (() => void) | undefined;

beforeEach(() => {
  library = new SavedLibrary();
  document.body.append(host);
});
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.replaceChildren();
  host.remove();
  localStorage.clear();
  setLocale("zh", false);
});

function mount() {
  dispose = renderSavedPage(host, library, "eldenring", undefined, undefined, { selected });
}

function populate() {
  library.set("eldenring", { ...weapon, completed: true, note: "洞穴　ＦＰ 36\n夜晚再来" }, true);
  library.set("convergence", { ...weapon, note: "南门取火壶" }, true);
  library.set("eldenring", { ...npc, note: "夜晚推进支线" }, true);
  library.set("convergence", { ...npc, completed: true }, true);
  library.set("eldenring", savedSearch(new URLSearchParams({ q: "名刀月隐" }), selected), true);
}

function visible() {
  return [...host.querySelectorAll<HTMLElement>(".saved-item:not([hidden])")]
    .map(node => [node.dataset.dataset, node.dataset.entityId ?? "search"]);
}

function menu(name: string) {
  return host.querySelector<HTMLSelectElement>(".saved-" + name)!;
}

function choose(name: string, value: string) {
  const select = menu(name);
  select.value = value;
  select.dispatchEvent(new Event("change"));
}

function counts(name: string) {
  return Object.fromEntries([...menu(name).options].map(option =>
    [option.value, Number(/\((\d+)\)$/.exec(option.text)?.[1])]));
}

function toggle() {
  return host.querySelector<HTMLButtonElement>(".saved-notes-only")!;
}

function search(text: string, isComposing = false) {
  const field = host.querySelector<HTMLInputElement>(".saved-find")!;
  field.value = text;
  field.dispatchEvent(new InputEvent("input", { bubbles: true, isComposing }));
  return field;
}

it("counts each multi-library search once and offers progress plus notes under the other filters", () => {
  populate();
  mount();
  expect(counts("source")).toEqual({ "": 5, eldenring: 3, convergence: 3 });
  expect(counts("status")).toEqual({ "": 5, pending: 2, completed: 2, notes: 3, "pending-notes": 2, "completed-notes": 1 });
  choose("status", "completed-notes");
  expect(visible()).toEqual([["eldenring", weapon.id]]);
  expect(counts("source")).toEqual({ "": 1, eldenring: 1, convergence: 0 });
  expect(counts("type")).toMatchObject({ "": 1, weapon: 1, npc: 0, search: 0 });
  expect(host.querySelector(".saved-total")?.textContent).toBe("1 / 5 条");
  expect(host.querySelector(".saved-section__count")?.textContent).toContain("已完成 1");
  choose("source", "convergence");
  expect(visible()).toEqual([]);
  expect(counts("status")).toMatchObject({ completed: 1, "pending-notes": 1, "completed-notes": 0 });
  choose("status", "pending-notes");
  expect(visible()).toEqual([["convergence", weapon.id]]);
  choose("type", "weapon");
  expect(counts("status")).toMatchObject({ "": 1, pending: 1, completed: 0 });
  expect(host.querySelector(".saved-notes-count")?.textContent).toBe("1");
});

it("matches normalized words across fields or exclusively in the note without leaking the query", () => {
  populate();
  mount();
  const outside = vi.fn();
  host.addEventListener("input", outside);
  const url = location.href;
  const before = JSON.stringify(localStorage);
  choose("status", "notes");
  const field = search("月隐   夜晚");
  expect(visible()).toEqual([["eldenring", weapon.id]]);
  toggle().click();
  expect(toggle().getAttribute("aria-pressed")).toBe("true");
  expect(document.activeElement).toBe(field);
  expect(visible()).toEqual([]);
  expect(host.querySelector(".saved-empty")?.textContent).toContain("没有匹配");
  search("夜晚 fp ３６");
  expect(visible()).toEqual([["eldenring", weapon.id]]);
  choose("status", "completed");
  search("DO-NOT-PUBLISH");
  expect(visible()).toEqual([]);
  expect(host.innerHTML).not.toContain("DO-NOT-PUBLISH");
  expect(host.innerHTML).not.toContain("洞穴");
  expect(location.href).toBe(url);
  expect(JSON.stringify(localStorage)).toBe(before);
  expect(outside).not.toHaveBeenCalled();
  host.removeEventListener("input", outside);
  host.querySelector<HTMLButtonElement>(".saved-empty button")!.click();
  expect(visible()).toHaveLength(5);
  expect(field.value).toBe("");
  expect(toggle().getAttribute("aria-pressed")).toBe("false");
});

it("preserves active filters through IME, then Escape clears only the local keyword", () => {
  setLocale("en", false);
  populate();
  mount();
  choose("status", "pending-notes");
  toggle().click();
  expect(toggle().getAttribute("aria-label")).toBe("Notes only");
  expect(menu("status").textContent).toContain("Pending with notes");
  const field = search("南门", true);
  expect(visible()).toHaveLength(2);
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", isComposing: true }));
  expect(field.value).toBe("南门");
  field.dispatchEvent(new CompositionEvent("compositionend"));
  expect(visible()).toEqual([["convergence", weapon.id]]);
  field.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  expect(field.value).toBe("");
  expect(menu("status").value).toBe("pending-notes");
  expect(toggle().getAttribute("aria-pressed")).toBe("true");
  expect(visible()).toHaveLength(2);
});

it("does not expand a filtered removal to unrelated items, including through undo and a progress edit", () => {
  library.set("eldenring", { ...npc, note: "原版" }, true);
  library.set("convergence", { ...weapon, note: "法魂" }, true);
  mount();
  choose("source", "convergence");
  choose("type", "weapon");
  choose("status", "pending-notes");
  const item = host.querySelector<HTMLElement>('.saved-item[data-dataset="convergence"]')!;
  item.querySelector<HTMLButtonElement>(".saved-remove")!.click();
  expect(visible()).toEqual([]);
  expect(menu("source").value).toBe("convergence");
  expect(menu("type").value).toBe("weapon");
  expect(counts("source").convergence).toBe(0);
  expect(host.querySelector(".saved-changes")?.textContent).toContain("法魂");
  host.querySelector<HTMLButtonElement>(".saved-undo")!.click();
  expect(visible()).toEqual([["convergence", weapon.id]]);
  const progress = item.querySelector<HTMLInputElement>(".saved-progress input")!;
  progress.focus();
  progress.click();
  expect(document.activeElement).toBe(menu("status"));
  expect(visible()).toEqual([]);
  expect(counts("status")).toMatchObject({ "pending-notes": 0, "completed-notes": 1 });
  choose("status", "completed-notes");
  expect(visible()).toEqual([["convergence", weapon.id]]);
  expect(library.list("eldenring")).toEqual([{ ...npc, note: "原版" }]);
});

it("keeps the active note editable until closed and offers reset after its last match disappears", async () => {
  library.set("eldenring", { ...weapon, note: "东门" }, true);
  mount();
  toggle().click();
  search("东门");
  host.querySelector<HTMLElement>(".saved-note summary")!.click();
  await vi.waitFor(() => expect(host.querySelector("textarea")).not.toBeNull());
  const editor = host.querySelector("textarea")!;
  editor.value = "";
  editor.dispatchEvent(new Event("input", { bubbles: true }));
  expect(visible()).toHaveLength(1);
  editor.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  await vi.waitFor(() => expect(visible()).toEqual([]));
  expect(toggle().hidden).toBe(false);
  expect(counts("status").notes).toBe(0);
  host.querySelector<HTMLButtonElement>(".saved-reset")!.click();
  expect(visible()).toHaveLength(1);
  expect(toggle().hidden).toBe(true);
});

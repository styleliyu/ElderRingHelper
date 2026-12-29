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

function choices(name: string) {
  return Object.fromEntries([...menu(name).options].map(option => [
    option.value, option.selected ? option.text : Number(/\((\d+)\)$/.exec(option.text)?.[1]),
  ]));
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

it.each(["zh", "en"] as const)("shows only actual progress in group headings and predictions for alternate filters in %s", locale => {
  setLocale(locale, false);
  const en = locale === "en";
  populate();
  mount();
  const entries = host.querySelector<HTMLElement>('.saved-section[data-kind="entry"]')!;
  const searches = host.querySelector<HTMLElement>('.saved-section[data-kind="search"]')!;
  const progress = entries.querySelector<HTMLElement>('h2 [role="status"]')!;
  expect(host.querySelector(".saved-total")).toBeNull();
  expect(host.querySelector(".saved-context-banner__current")?.textContent).toBe(en ? "2 libraries selected" : "已选 2 个资料库");
  expect(entries.querySelector("h2")?.firstChild?.textContent).toBe(en ? "Saved entries" : "收藏词条");
  expect(searches.querySelector("h2")?.textContent).toBe(en ? "Saved filters" : "已保存的筛选");
  expect(searches.querySelector(".saved-section__count")).toBeNull();
  expect(progress.hidden).toBe(false);
  expect(progress.textContent).toBe(en ? "2 completed" : "已完成 2");
  expect(["source", "type", "status"].map(key => menu(key).selectedOptions[0]?.text)).toEqual(
    en ? ["All libraries", "All types", "All states"] : ["所有资料库", "所有类别", "所有状态"],
  );

  choose("type", "search");
  expect(entries.hidden).toBe(true);
  expect(searches.hidden).toBe(false);
  expect(visible()).toEqual([["eldenring", "search"]]);
  expect(choices("type")).toMatchObject({ "": 5, search: en ? "Saved filters" : "已保存的筛选" });
  expect(progress.textContent).toBe("");
  expect(progress.hidden).toBe(true);
  choose("type", "");
  choose("status", "pending");
  expect(entries.hidden).toBe(false);
  expect(searches.hidden).toBe(true);
  expect(progress.hidden).toBe(true);
  expect(visible()).toHaveLength(2);
  expect(choices("status")).toMatchObject({ "": 5, pending: en ? "Pending" : "待完成", completed: 2 });
  host.querySelector<HTMLButtonElement>(".saved-reset")!.click();
  expect(progress.hidden).toBe(false);
  expect(progress.textContent).toBe(en ? "2 completed" : "已完成 2");
  expect(document.activeElement).toBe(host.querySelector(".saved-find"));
});

it("counts each multi-library search once and offers progress plus notes under the other filters", () => {
  populate();
  mount();
  expect(visible()).toHaveLength(5);
  expect(visible().filter(([, id]) => id === "search")).toHaveLength(1);
  expect(choices("source")).toEqual({ "": "所有资料库", eldenring: 3, convergence: 3 });
  expect(choices("status")).toEqual({ "": "所有状态", pending: 2, completed: 2, notes: 3, "pending-notes": 2, "completed-notes": 1 });
  choose("status", "completed-notes");
  expect(visible()).toEqual([["eldenring", weapon.id]]);
  expect(choices("status")).toMatchObject({ "": 5, "completed-notes": "已完成且有笔记" });
  expect(choices("source")).toEqual({ "": "所有资料库", eldenring: 1, convergence: 0 });
  expect(choices("type")).toMatchObject({ "": "所有类别", weapon: 1, npc: 0, search: 0 });
  expect(host.querySelector(".saved-total")).toBeNull();
  expect(host.querySelector(".saved-section__count")?.textContent).toBe("已完成 1");
  choose("source", "convergence");
  expect(visible()).toEqual([]);
  expect(choices("source")).toMatchObject({ "": 1, convergence: "法魂" });
  expect(choices("status")).toMatchObject({ completed: 1, "pending-notes": 1, "completed-notes": "已完成且有笔记" });
  choose("status", "pending-notes");
  expect(visible()).toEqual([["convergence", weapon.id]]);
  choose("type", "weapon");
  expect(choices("status")).toMatchObject({ "": 1, pending: 1, completed: 0, "completed-notes": 0 });
  expect(menu("type").selectedOptions[0]?.text).toBe("武器");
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
  expect(host.querySelector(".saved-notes-count")?.textContent).toBe("0");
  expect(visible()).toEqual([["eldenring", weapon.id]]);
  toggle().click();
  expect(toggle().getAttribute("aria-pressed")).toBe("true");
  expect(document.activeElement).toBe(field);
  expect(toggle().textContent).toBe("仅查笔记");
  expect(host.querySelector(".saved-empty")?.getAttribute("role")).toBe("status");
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
  expect(host.querySelector(".saved-notes-count")?.textContent).toBe("3");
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
  expect(choices("source")).toMatchObject({ "": 0, convergence: "法魂" });
  expect(host.querySelector(".saved-empty h2")?.textContent).toBe("没有匹配的收藏");
  expect(host.querySelector(".saved-changes")?.textContent).toContain("法魂");
  host.querySelector<HTMLButtonElement>(".saved-undo")!.click();
  expect(visible()).toEqual([["convergence", weapon.id]]);
  const progress = item.querySelector<HTMLInputElement>(".saved-progress input")!;
  progress.focus();
  progress.click();
  expect(document.activeElement).toBe(menu("status"));
  expect(visible()).toEqual([]);
  expect(choices("status")).toMatchObject({ "pending-notes": "待完成且有笔记", "completed-notes": 1 });
  choose("status", "completed-notes");
  expect(choices("status")["pending-notes"]).toBe(0);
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
  expect(choices("status").notes).toBe(0);
  host.querySelector<HTMLButtonElement>(".saved-reset")!.click();
  expect(visible()).toHaveLength(1);
  expect(toggle().hidden).toBe(true);
});

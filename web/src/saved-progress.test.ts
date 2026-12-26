import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";
import { confirmBackup, exportBackup, previewBackup } from "./saved-backup";
import { NOTE_LIMIT } from "./saved-progress";

const selected = ["eldenring", "reforged-guide"];
const item = { kind: "entry", id: "er:weapon:99", entryType: "weapon", label: "大剑" } as const;
let host: HTMLElement;
let library: SavedLibrary;
let dispose: (() => void) | undefined;

beforeEach(() => {
  host = document.createElement("section");
  document.body.append(host);
  library = new SavedLibrary();
});
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.remove();
  window.localStorage.clear();
  vi.restoreAllMocks();
  setLocale("zh", false);
});

function row(id: string) {
  return host.querySelector<HTMLLIElement>('li[data-kind="entry"][data-dataset="' + id + '"]')!;
}

async function edit(id: string, value: string) {
  const notes = row(id).querySelector<HTMLDetailsElement>(".saved-note")!;
  notes.open = true;
  await vi.waitFor(() => expect(notes.querySelector("textarea")).not.toBeNull());
  const input = notes.querySelector("textarea")!;
  input.value = value;
  input.dispatchEvent(new Event("input"));
  input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(notes.open).toBe(false);
}

it("keeps progress and notes private to each library, including remove and undo", async () => {
  for (const id of selected) library.set(id, item, true);
  const lookup = vi.fn().mockResolvedValue(new Map());
  const events: unknown[] = [];
  host.addEventListener("savedchange", e => events.push((e as CustomEvent).detail));
  dispose = renderSavedPage(host, library, "eldenring", undefined, {
    forDataset: id => ({ datasetId: id, entrySummaries: lookup }),
  }, { selected });
  const base = row("eldenring");
  const mod = row("reforged-guide");
  const note = "先去风车村\n再打首领";
  expect(host.querySelector("textarea")).toBeNull();
  await edit("reforged-guide", note);
  mod.querySelector<HTMLInputElement>(".saved-progress input")!.click();
  expect(base.querySelector<HTMLInputElement>(".saved-progress input")!.checked).toBe(false);
  expect(new SavedLibrary().list("reforged-guide")).toEqual([{ ...item, completed: true, note }]);
  expect(new SavedLibrary().list("eldenring")).toEqual([item]);
  const search = host.querySelector<HTMLInputElement>(".saved-find")!;
  search.value = "风车村";
  search.dispatchEvent(new Event("input"));
  expect(base.hidden).toBe(true);
  expect(mod.hidden).toBe(false);
  mod.querySelector<HTMLButtonElement>(".saved-remove")!.click();
  expect(library.list("reforged-guide")).toEqual([]);
  host.querySelector<HTMLButtonElement>(".saved-undo")!.click();
  expect(library.list("reforged-guide")[0]).toMatchObject({ note, completed: true });
  expect(JSON.stringify(events)).not.toContain("风车村");
  expect(lookup.mock.calls.map(args => args[0])).toEqual([[item.id], [item.id]]);
  expect(JSON.stringify(lookup.mock.calls)).not.toContain("风车村");
  for (const link of host.querySelectorAll("a")) expect(decodeURIComponent(link.href)).not.toContain("风车村");
});

it("filters completed, pending and annotated entries independently of saved searches", () => {
  setLocale("en", false);
  library.set("eldenring", { ...item, completed: true }, true);
  library.set("reforged-guide", { ...item, note: "Try ranged" }, true);
  library.set("eldenring", savedSearch(new URLSearchParams("q=Blade")), true);
  dispose = renderSavedPage(host, library, "eldenring", undefined, undefined, { selected });
  expect(host.querySelector(".crafting-list-host")).not.toBeNull();
  expect(host.querySelector('[data-kind="search"] .saved-progress')).toBeNull();
  const status = host.querySelector<HTMLSelectElement>(".saved-status")!;
  expect(status.textContent).toContain("With notes");
  const filter = (value: string) => {
    status.value = value;
    status.dispatchEvent(new Event("change"));
    return [...host.querySelectorAll<HTMLElement>("li:not([hidden])")].map(li => li.dataset.dataset);
  };
  expect(filter("completed")).toEqual(["eldenring"]);
  expect(filter("pending")).toEqual(["reforged-guide"]);
  expect(filter("notes")).toEqual(["reforged-guide"]);
  host.querySelector<HTMLButtonElement>(".saved-reset")!.click();
  expect(host.querySelectorAll("li:not([hidden])")).toHaveLength(3);
});

it("keeps untyped legacy records intact and degrades to session-only edits if storage is full", async () => {
  const key = "elden-rag:saved:v1:eldenring:entry:er:npc:1";
  localStorage.setItem(key, "旧译名");
  dispose = renderSavedPage(host, library, "eldenring");
  expect(localStorage.getItem(key)).toBe("旧译名");
  await edit("eldenring", "字".repeat(NOTE_LIMIT + 1));
  expect(new SavedLibrary().list("eldenring")[0]?.note).toHaveLength(NOTE_LIMIT);
  await edit("eldenring", "");
  expect(localStorage.getItem(key)).toBe("旧译名");
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new DOMException("Quota"); });
  row("eldenring").querySelector<HTMLInputElement>(".saved-progress input")!.click();
  expect(host.textContent).toContain("更改仅在本次使用中生效");
  expect(library.list("eldenring")[0]?.completed).toBe(true);
  expect(localStorage.getItem(key)).toBe("旧译名");
});

it("includes notes only when requested and preserves progress on conflicting imports", () => {
  const note = "打完信使\n搜集材料";
  library.set("eldenring", { ...item, note, completed: true }, true);
  const publicBackup = exportBackup(library);
  expect(JSON.parse(publicBackup.text)).toMatchObject({ version: 2, records: [{ completed: true }] });
  expect(publicBackup.text).not.toContain("打完信使");
  const full = exportBackup(library, true);
  expect(JSON.parse(full.text).records[0].note).toBe(note);
  localStorage.clear();
  const plan = previewBackup(full.text, library);
  expect(plan.additions[0]?.item).toMatchObject({ completed: true, note });
  library.set("eldenring", { ...item, note: "本机笔记" }, true);
  expect(confirmBackup(plan, library).added).toBe(0);
  expect(library.list("eldenring")).toEqual([{ ...item, note: "本机笔记" }]);
  expect(previewBackup(full.text, library).duplicates).toBe(1);
});

it("validates versioned note metadata and protects edited items from undoing an import", async () => {
  const record = { dataset: "eldenring", ...item, completed: true, note: "营地" };
  const archive = (version: number, ...records: unknown[]) => JSON.stringify({ format: "elden-rag:saved", version, records });
  expect(previewBackup(archive(1, record), library).skipped).toBe(1);
  const preview = previewBackup(archive(2, record, { ...record, note: { wrong: true } },
    { ...record, completed: "yes" }, { ...record, note: "x".repeat(NOTE_LIMIT + 1) },
    { ...record, note: "C:\\Users\\file" }, { ...record, kind: "search", id: "#/search", entryType: undefined },
  ), library);
  expect(preview.skipped).toBe(5);
  const receipt = confirmBackup(preview, library);
  dispose = renderSavedPage(host, library, "eldenring");
  expect(host.querySelector<HTMLInputElement>(".saved-backup__include-notes")?.checked).toBe(false);
  await edit("eldenring", "改过的路线");
  expect(receipt.undo()).toMatchObject({ removed: 0, changed: 1 });
  expect(library.list("eldenring")[0]).toMatchObject({ note: "改过的路线", completed: true });
});

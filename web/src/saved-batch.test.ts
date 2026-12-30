import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch, type SavedRecord } from "./saved";
import { exportBackup, previewBackup } from "./saved-backup";

const base = "eldenring", mod = "convergence";
const selected = [base, mod];
const blade = { kind: "entry", id: "er:weapon:9060000", entryType: "weapon", label: "名刀月隐" } as const;
const npc = { kind: "entry", id: "er:npc:1", entryType: "npc", label: "菈妮" } as const;
const host = document.createElement("section");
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
  vi.restoreAllMocks();
  localStorage.clear();
  setLocale("zh", false);
});

function mount() {
  dispose = renderSavedPage(host, library, base, undefined, undefined, { selected });
}

function node<T extends HTMLElement = HTMLElement>(selector: string): T {
  return host.querySelector<T>(selector)!;
}

function action(name: string) {
  return node<HTMLButtonElement>(".saved-batch__" + name);
}

function pick(owner: string) {
  return node<HTMLInputElement>(`li[data-dataset="${owner}"][data-entity-id="${blade.id}"] .saved-batch__pick input`);
}

function filter(name: string, value: string) {
  const menu = node<HTMLSelectElement>(".saved-" + name);
  menu.value = value;
  menu.dispatchEvent(new Event("change"));
}

function selectAll() {
  action("toggle").click();
  node(".saved-batch__all input").click();
}

it("selects a single owner of a shared ID, confirms explicitly and leaves search bookmarks untouched", () => {
  setLocale("en", false);
  library.set(base, { ...blade, note: "Base route" }, true);
  library.set(mod, { ...blade, note: "Private variant" }, true);
  const search = savedSearch(new URLSearchParams("q=Moonveil"), selected);
  library.set(base, search, true);
  mount();
  const before = JSON.stringify(localStorage);
  expect(node(".saved-batch").hidden).toBe(true);
  expect(host.querySelector(".saved-batch__pick")).toBeNull();
  action("toggle").click();
  const all = node<HTMLInputElement>(".saved-batch__all input");
  expect(document.activeElement).toBe(all);
  expect(action("toggle").getAttribute("aria-expanded")).toBe("true");
  expect(host.querySelectorAll(".saved-batch__pick")).toHaveLength(2);
  expect(pick(mod).getAttribute("aria-label")).toBe("Select · 名刀月隐 · Convergence · Pending");
  expect(pick(base).getAttribute("aria-label")).toBe("Select · 名刀月隐 · Base Game · Pending");
  for (const owner of selected) {
    const row = pick(owner).closest("li")!;
    expect(row.dataset.dataset).toBe(owner);
    expect(row.dataset.entityId).toBe(blade.id);
    expect(pick(owner).getAttribute("aria-label")).not.toContain(blade.id);
  }
  expect(action("done").disabled).toBe(true);
  pick(mod).click();
  expect(all.indeterminate).toBe(true);
  expect(action("scope").textContent).toContain("1 of 2 selected");
  expect(action("pending").disabled).toBe(true);
  action("done").click();
  expect(document.activeElement).toBe(action("confirm"));
  expect(action("scope").textContent).toContain("Mark 1 as completed?");
  expect(JSON.stringify(localStorage)).toBe(before);
  action("confirm").click();
  expect(document.activeElement).toBe(action("undo"));
  expect(library.list(base)).toEqual([{ ...blade, note: "Base route" }, search]);
  expect(library.list(mod)).toEqual([{ ...blade, note: "Private variant", completed: true }]);
  expect(node<HTMLInputElement>('li[data-dataset="convergence"] .saved-progress input').checked).toBe(true);
  const backup = exportBackup(library);
  expect(backup.text).not.toContain("Private variant");
  expect(previewBackup(backup.text, library)).toMatchObject({ duplicates: 3, skipped: 0 });
  action("undo").click();
  expect(JSON.stringify(localStorage)).toBe(before);
  expect(node<HTMLInputElement>('li[data-dataset="convergence"] .saved-progress input').checked).toBe(false);
});

it("prunes hidden selections, cancels stale confirmations and keeps undo visible after the last match disappears", () => {
  library.set(base, { ...blade, note: "洞穴" }, true);
  library.set(mod, { ...blade, note: "地底" }, true);
  library.set(base, npc, true);
  mount();
  filter("status", "pending-notes");
  selectAll();
  action("done").click();
  expect(action("scope").textContent).toContain("2 条");
  filter("source", mod);
  expect(action("confirm").hidden).toBe(true);
  expect(pick(base)).toBeNull();
  expect(pick(mod).checked).toBe(true);
  filter("source", "");
  expect(pick(base).checked).toBe(false);
  filter("source", mod);
  action("done").click();
  action("confirm").click();
  expect(node(".saved-empty").hidden).toBe(false);
  expect(node(".saved-grid").hidden).toBe(true);
  expect(node(".saved-empty").textContent).toContain("没有匹配");
  expect(library.list(base)).toEqual([{ ...blade, note: "洞穴" }, npc]);
  action("undo").click();
  expect(node(".saved-empty").hidden).toBe(true);
  expect(node<HTMLSelectElement>(".saved-source").value).toBe(mod);
  expect(library.list(mod)).toEqual([{ ...blade, note: "地底" }]);
});

it("counts only actual changes and does not refetch summaries, send notes or change URLs", async () => {
  const lookup = vi.fn().mockResolvedValue(new Map());
  const changes: unknown[] = [];
  const listener = (event: Event) => changes.push((event as CustomEvent).detail);
  host.addEventListener("savedchange", listener);
  library.set(base, { ...blade, completed: true, note: "LOCAL_ONLY" }, true);
  library.set(mod, blade, true);
  dispose = renderSavedPage(host, library, base, undefined, {
    forDataset: datasetId => ({ datasetId, entrySummaries: lookup }),
  }, { selected });
  await Promise.resolve();
  const address = location.href;
  const originalRow = node('li[data-dataset="eldenring"]');
  selectAll();
  action("pending").click();
  expect(action("scope").textContent).toContain("1 条不变");
  action("confirm").click();
  expect(node('li[data-dataset="eldenring"]')).toBe(originalRow);
  expect(library.list(base)).toEqual([{ ...blade, note: "LOCAL_ONLY" }]);
  expect(library.list(mod)).toEqual([blade]);
  action("undo").click();
  expect(lookup.mock.calls.map(args => args[0])).toEqual([[blade.id], [blade.id]]);
  expect(JSON.stringify(changes)).not.toContain("LOCAL_ONLY");
  expect(host.innerHTML).not.toContain("LOCAL_ONLY");
  expect(location.href).toBe(address);
  host.removeEventListener("savedchange", listener);
});

it("compares every record at confirmation and undo, preserving edits and deletions in another tab", () => {
  library.set(base, blade, true);
  library.set(mod, blade, true);
  library.set(base, npc, true);
  mount();
  selectAll();
  action("done").click();
  const other = new SavedLibrary();
  other.set(base, { ...blade, note: "另一页已更新" }, true);
  other.set(base, npc, false);
  action("confirm").click();
  expect(node(".saved-changes").textContent).toContain("跳过 2 条");
  expect(library.list(base)).toEqual([{ ...blade, note: "另一页已更新" }]);
  expect(library.list(mod)).toEqual([{ ...blade, completed: true }]);
  other.set(mod, { ...blade, completed: true, note: "已获得" }, true);
  action("undo").click();
  expect(node(".saved-changes").textContent).toContain("跳过 1 条");
  expect(library.list(mod)).toEqual([{ ...blade, completed: true, note: "已获得" }]);
});

it("handles keyboard cancellation, IME and disposal without applying a pending change", () => {
  library.set(base, blade, true);
  mount();
  selectAll();
  action("done").click();
  const confirm = action("confirm");
  const escape = (isComposing: boolean) => document.activeElement?.dispatchEvent(
    new KeyboardEvent("keydown", { key: "Escape", bubbles: true, isComposing }));
  escape(true);
  expect(confirm.hidden).toBe(false);
  escape(false);
  expect(document.activeElement).toBe(action("done"));
  expect(pick(base).checked).toBe(true);
  escape(false);
  expect(document.activeElement).toBe(action("toggle"));
  expect(node(".saved-batch").hidden).toBe(true);
  selectAll();
  action("done").click();
  dispose?.();
  confirm.click();
  expect(library.list(base)).toEqual([blade]);
});

it("reports the total restored across retries and does not erase a changed bookmark", () => {
  library.set(base, blade, true);
  library.set(base, npc, true);
  library.set(mod, blade, true);
  mount();
  selectAll();
  action("done").click();
  action("confirm").click();
  library.set(base, { ...npc, note: "已更新" }, true);
  vi.spyOn(Storage.prototype, "setItem").mockImplementationOnce(() => { throw new Error("blocked"); });
  action("undo").click();
  expect(action("undo").textContent).toBe("重试撤销");
  expect(node(".saved-changes").textContent).toContain("已恢复 1 条进度");
  action("undo").click();
  expect(node(".saved-changes").textContent).toBe("已恢复 2 条进度 · 已变更或移除，跳过 1 条");
  expect(library.list(base)).toContainEqual({ ...npc, note: "已更新" });
  expect(library.list(mod)).toEqual([blade]);
});

it("keeps failed changes untouched, retries undo, and never rewrites an old untyped label on restore", () => {
  const key = "elden-rag:saved:v1:eldenring:entry:" + blade.id;
  localStorage.setItem(key, "旧名");
  library.set(mod, blade, true);
  mount();
  selectAll();
  action("done").click();
  const write = Storage.prototype.setItem;
  const fail = vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, k, value) {
    if (k !== key || value === "旧名") throw new Error("quota");
    write.call(this, k, value);
  });
  action("confirm").click();
  expect(node(".saved-changes").textContent).toContain("1 条未改动");
  expect(library.list(base)[0]?.completed).toBe(true);
  expect(library.list(mod)).toEqual([blade]);
  action("undo").click();
  expect(action("undo").textContent).toContain("重试撤销");
  fail.mockRestore();
  action("undo").click();
  expect(localStorage.getItem(key)).toBe("旧名");
});

it("keeps updated imports safe from either kind of undo, even after toggling back to the same bytes", () => {
  const row: SavedRecord = { dataset: base, item: blade };
  const receipt = library.mergeNew([row]);
  const batch = library.markProgress([row, row], true);
  expect(batch.updated).toBe(1);
  library.set(base, blade, true);
  library.set(base, { ...blade, completed: true }, true);
  expect(batch.undo()).toEqual({ restored: 0, changed: 1, remaining: 0 });
  library.set(base, blade, true);
  expect(receipt.undo()).toEqual({ removed: 0, changed: 1, remaining: 0 });
  expect(library.list(base)).toEqual([blade]);
});

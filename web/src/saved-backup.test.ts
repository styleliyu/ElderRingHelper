import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";
import { BACKUP_LIMIT, RECORD_LIMIT, confirmBackup, exportBackup, previewBackup } from "./saved-backup";

const ids = ["eldenring", "reforged-guide"];
const entry = { kind: "entry", id: "er:weapon:100", label: "短剑", entryType: "weapon" } as const;
const base = { ...entry, dataset: "eldenring" };
const mod = { ...entry, dataset: "reforged-guide" };
const search = { dataset: "eldenring", kind: "search", label: "带图武器", id: "#/search?type=weapon&illustrated=1" };
const archive = (...records: unknown[]) => JSON.stringify({ format: "elden-rag:saved", version: 1, records });
let library: SavedLibrary;
let host: HTMLElement;
let leave: (() => void) | undefined;

beforeEach(() => {
  library = new SavedLibrary();
  host = document.createElement("div");
  document.body.append(host);
  history.replaceState(null, "", "/ui/?datasets=eldenring,reforged-guide#/saved");
});
afterEach(() => {
  leave?.();
  leave = undefined;
  host.remove();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

it("exports only saved records and moves identical IDs and stable pages to another library", () => {
  localStorage.setItem("elden-rag:settings", "private-settings");
  localStorage.setItem("elden-rag:answering", "private-answer");
  localStorage.setItem("elden-rag:saved:v1:eldenring:setting:token", "private-token");
  localStorage.setItem("elden-rag:saved:v1:eldenring:search:#/search?types=weapon&cursor=private-cursor&offset=60", "旧武器");
  for (const dataset of ids) library.set(dataset, entry, true);
  const filter = savedSearch(new URLSearchParams(
    "type=weapon&illustrated=1&sort=name_desc&show=reforged-guide&page.reforged-guide=4&page.eldenring=3",
  ), ids);
  library.set("eldenring", filter, true);
  const backup = exportBackup(library);
  expect(backup.count).toBe(4);
  expect(backup.text).not.toMatch(/private-|cursor|localhost|http:|api_key/);
  expect(JSON.parse(backup.text)).toMatchObject({ format: "elden-rag:saved", version: 1 });
  expect(backup.text).toContain("illustrated=1");
  expect(backup.text).toContain("offset=60");
  expect(backup.text).toContain("show=reforged-guide&page.eldenring=3&page.reforged-guide=4");
  localStorage.clear();
  const target = new SavedLibrary();
  const plan = previewBackup(backup.text, target);
  expect(plan.additions).toHaveLength(4);
  expect(target.records()).toEqual([]);
  const receipt = confirmBackup(plan, target);
  expect(receipt.added).toBe(4);
  expect(target.has("eldenring", entry)).toBe(true);
  expect(target.has("reforged-guide", entry)).toBe(true);
  expect(target.list("eldenring")).toContainEqual(filter);
  expect(previewBackup(backup.text, target)).toMatchObject({ additions: [], duplicates: 4, skipped: 0 });
  leave = renderSavedPage(host, new SavedLibrary(), "eldenring", undefined, undefined, { selected: ids });
  const jumps = [...host.querySelectorAll<HTMLAnchorElement>(".saved-resume")].map(link => new URL(link.href));
  expect(jumps).toHaveLength(2);
  const multi = jumps.find(url => url.searchParams.has("datasets"))!;
  expect(multi.origin).toBe(location.origin);
  expect(multi.searchParams.get("datasets")).toBe(ids.join(","));
  expect(multi.hash).toContain("illustrated=1");
  expect(multi.hash).toContain("show=reforged-guide&page.eldenring=3&page.reforged-guide=4");
  expect(jumps.find(url => !url.searchParams.has("datasets"))!.hash).toBe("#/search?type=weapon&offset=60");
  expect(host.textContent).toContain("仅带图");
});

it("keeps older labels on duplicate keys and treats legacy and canonical filters as one", () => {
  localStorage.setItem("elden-rag:saved:v1:eldenring:entry:er:weapon:100", "曾用名");
  localStorage.setItem("elden-rag:saved:v1:eldenring:search:#/search?types=weapon&offset=30&illustrated=1", "我的旧筛选");
  const plan = previewBackup(archive(base, search, mod, { ...mod, label: "别名" }, { ...mod, id: "not-a-valid-id" }), library);
  expect(plan).toMatchObject({ duplicates: 3, skipped: 1 });
  expect(plan.additions).toEqual([{ dataset: "reforged-guide", item: entry }]);
  const receipt = confirmBackup(plan, library);
  expect(receipt.added).toBe(1);
  expect(library.list("eldenring").map(x => x.label)).toEqual(expect.arrayContaining(["曾用名", "我的旧筛选"]));
  expect(receipt.undo()).toMatchObject({ removed: 1, remaining: 0 });
  expect(receipt.undo().removed).toBe(0);
  expect(localStorage.getItem("elden-rag:saved:v1:eldenring:entry:er:weapon:100")).toBe("曾用名");
  expect(library.list("reforged-guide")).toEqual([]);
});

it("accepts only local search routes, supported fields, plain records and bounded positions", () => {
  const bad = [
    null, false, [], { ...base, dataset: "../other" }, { ...base, dataset: "constructor" },
    { ...base, id: "https://invalid.test/entry" }, { ...base, id: "er:weapon:../../" },
    { ...base, id: "er:weapon:2", label: "C:\\Users\\test\\local.json" },
    { ...base, label: "http://invalid.test" }, { ...base, entryType: "__proto__" },
    { ...search, id: "https://example.invalid/ui/#/search?q=test" }, { ...search, id: "#/settings" },
    { ...search, id: "#/search?redirect=https%3A%2F%2Fexample.invalid" },
    { ...search, id: "#/search?datasets=reforged-guide,eldenring" },
    { ...search, id: "#/search?datasets=eldenring,eldenring" },
    { ...search, id: "#/search?datasets=eldenring,x&page.unknown=3" },
    { ...search, id: "#/search?type=unknown" }, { ...search, id: "#/search?q=%" },
    { ...search, id: "#/search?numeric=" + encodeURIComponent('{"field":"weight","operator":"eq","value":1,"constructor":{}}') },
    { ...search, position: "q=other" }, { ...search, position: "offset=2000000" },
    { ...search, id: "#/search?q=%2F%2Fexample.com" }, { ...search, id: "#/search?q=first&q=second" },
    { ...search, id: "#/search?q=invalid#fragment" }, { ...search, settings: { secret: "ignored" } },
    JSON.parse('{"__proto__":{"testFlag":true},"kind":"entry","dataset":"eldenring","id":"er:goods:1","label":"无效"}'),
  ];
  expect(previewBackup(archive(base, ...bad), library)).toEqual({
    additions: [{ dataset: "eldenring", item: entry }], duplicates: 0, skipped: bad.length,
  });
  expect(Object.prototype).not.toHaveProperty("testFlag");
  expect(localStorage.length).toBe(0);
  expect(() => previewBackup('{"format":"elden-rag:saved","version":1,"records":[],"__proto__":{}}', library)).toThrow("format");
});

it("rejects invalid, oversized and newer files without changing the current collection", () => {
  library.set("eldenring", entry, true);
  expect(() => previewBackup("{", library)).toThrow("format");
  expect(() => previewBackup(archive(base).replace('"version":1', '"version":4'), library)).toThrow("version");
  expect(() => previewBackup(archive(...Array(RECORD_LIMIT + 1).fill(null)), library)).toThrow("count");
  expect(() => previewBackup("霜".repeat(Math.ceil(BACKUP_LIMIT / 3)), library)).toThrow("size");
  expect(library.list("eldenring")).toEqual([entry]);
});

it("leaves both preexisting and concurrently saved records untouched, including undo", () => {
  const plan = previewBackup(archive(base, mod, search), library);
  library.set("eldenring", { ...entry, label: "另存" }, true);
  const result = confirmBackup(plan, library);
  expect(result.added).toBe(2);
  library.set("reforged-guide", entry, false);
  library.set("reforged-guide", entry, true);
  expect(result.undo()).toEqual({ removed: 1, remaining: 0, changed: 1 });
  expect(library.list("eldenring")).toEqual([{ ...entry, label: "另存" }]);
  expect(library.list("reforged-guide")).toEqual([entry]);
});

it("rolls back a failed import without erasing existing records or installing session-only imports", () => {
  library.set("eldenring", entry, true);
  const plan = previewBackup(archive(base, mod, search), library);
  const write = Storage.prototype.setItem;
  let n = 0;
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, key, value) {
    if (++n === 2) throw new DOMException("Quota exceeded", "QuotaExceededError");
    write.call(this, key, value);
  });
  expect(confirmBackup(plan, library)).toMatchObject({ failed: true, added: 0 });
  expect(localStorage.length).toBe(1);
  expect(library.list("eldenring")).toEqual([entry]);
  expect(library.list("reforged-guide")).toEqual([]);
});

function choose(text: string, size?: number) {
  const input = host.querySelector<HTMLInputElement>(".saved-backup__file")!;
  const bytes = new TextEncoder().encode(text);
  const arrayBuffer = vi.fn(async () => bytes.buffer);
  Object.defineProperty(input, "files", {
    configurable: true, value: [{ name: "test.json", size: size ?? bytes.length, arrayBuffer }],
  });
  input.dispatchEvent(new Event("change"));
  return arrayBuffer;
}

it("previews counts, supports cancellation, merges only after confirmation and refreshes after one undo", async () => {
  library.set("eldenring", entry, true);
  leave = renderSavedPage(host, library, "eldenring", undefined, undefined, { selected: ids });
  host.querySelector<HTMLElement>(".saved-backup__summary")!.click();
  const backup = archive(base, mod, mod, { ...base, id: "" });
  choose(backup);
  await vi.waitFor(() => expect(host.textContent).toContain("新增 1 条 · 重复 2 条 · 跳过 1 条"));
  expect(library.list("reforged-guide")).toEqual([]);
  host.querySelector<HTMLButtonElement>(".saved-backup__cancel")!.click();
  expect(host.querySelector(".saved-backup__confirm")).toBeNull();
  expect(library.records()).toHaveLength(1);
  choose(backup);
  await vi.waitFor(() => expect(host.querySelector(".saved-backup__confirm")).not.toBeNull());
  host.querySelector<HTMLButtonElement>(".saved-backup__confirm")!.click();
  expect(library.records()).toHaveLength(2);
  expect(host.querySelectorAll(".saved-item")).toHaveLength(2);
  host.querySelector<HTMLButtonElement>(".saved-backup__undo")!.click();
  expect(library.records()).toEqual([{ dataset: "eldenring", item: entry }]);
  expect(host.querySelectorAll(".saved-item")).toHaveLength(1);
  expect(host.querySelector(".saved-backup__undo")).toBeNull();
});

it("totals every undo attempt and keeps entries edited after import", async () => {
  leave = renderSavedPage(host, library, "eldenring", undefined, undefined, { selected: ids });
  host.querySelector<HTMLElement>(".saved-backup__summary")!.click();
  choose(archive(base, mod, search));
  await vi.waitFor(() => expect(host.querySelector(".saved-backup__confirm")).not.toBeNull());
  host.querySelector<HTMLButtonElement>(".saved-backup__confirm")!.click();
  library.set("reforged-guide", { ...entry, completed: true }, true);
  vi.spyOn(Storage.prototype, "removeItem").mockImplementationOnce(() => { throw new Error("blocked"); });
  const undo = host.querySelector<HTMLButtonElement>(".saved-backup__undo")!;
  undo.click();
  expect(library.records()).toHaveLength(2);
  expect(undo.textContent).toBe("重试撤销");
  undo.click();
  expect(host.querySelector(".saved-backup__receipt")?.textContent).toBe("已撤销 2 条新增。另有 1 条已更改，未撤销。");
  expect(library.records()).toEqual([{ dataset: "reforged-guide", item: { ...entry, completed: true } }]);
});

it("checks the file limit before reading and ignores stale files on replacement or navigation", async () => {
  setLocale("en", false);
  const dispose = renderSavedPage(host, library, "eldenring");
  const first = choose(archive(base));
  expect(first).toHaveBeenCalledOnce();
  const large = choose("", BACKUP_LIMIT + 1);
  expect(large).not.toHaveBeenCalled();
  await Promise.resolve();
  expect(host.textContent).toContain("Backups are limited");
  expect(host.querySelector(".saved-backup__confirm")).toBeNull();
  choose(archive(base));
  dispose();
  await Promise.resolve();
  expect(host.querySelector(".saved-backup__confirm")).toBeNull();
  expect(library.records()).toHaveLength(0);
});

it("clears private export choices on collapse and cancels pending or reviewed imports without writes", async () => {
  leave = renderSavedPage(host, library, "eldenring");
  const panel = host.querySelector<HTMLDetailsElement>(".saved-backup")!;
  const notes = panel.querySelector<HTMLInputElement>(".saved-backup__include-notes")!;
  const presets = panel.querySelector<HTMLInputElement>(".saved-backup__include-presets")!;
  panel.open = true;
  notes.click();
  presets.click();
  choose(archive(base));
  panel.open = false;
  panel.dispatchEvent(new Event("toggle"));
  await Promise.resolve();
  expect(panel.querySelector(".saved-backup__confirm")).toBeNull();
  panel.open = true;
  expect(notes.checked || presets.checked).toBe(false);
  choose(archive(base));
  await vi.waitFor(() => expect(panel.querySelector(".saved-backup__confirm")).not.toBeNull());
  const confirm = panel.querySelector<HTMLButtonElement>(".saved-backup__confirm")!;
  confirm.focus();
  confirm.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  expect(panel.querySelector(".saved-backup__confirm")).toBeNull();
  expect(document.activeElement).toBe(panel.querySelector(".saved-backup__import"));
  confirm.click();
  expect(library.records()).toHaveLength(0);
});

it("cancels an unread file with Escape and omits zero counts in later previews", async () => {
  leave = renderSavedPage(host, library, "eldenring");
  const panel = host.querySelector<HTMLDetailsElement>(".saved-backup")!;
  panel.open = true;
  const upload = panel.querySelector<HTMLButtonElement>(".saved-backup__import")!;
  const status = panel.querySelector(".saved-backup__status")!;
  upload.focus();
  choose(archive(base));
  expect(status.textContent).toContain("正在读取");
  upload.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  await Promise.resolve();
  expect(status.textContent).toBe("");
  expect(panel.querySelector(".saved-backup__confirm")).toBeNull();
  expect(document.activeElement).toBe(upload);
  choose(archive(base));
  await vi.waitFor(() => expect(status.textContent).toBe("新增 1 条"));
  panel.querySelector<HTMLButtonElement>(".saved-backup__confirm")!.click();
  choose(archive(base));
  await vi.waitFor(() => expect(status.textContent).toBe("重复 1 条"));
  expect(panel.querySelector(".saved-backup__confirm")).toBeNull();
  expect(library.records()).toHaveLength(1);
});

it("备份中途有一条无法读取时保留其他记录，重试可重新取得全部记录", () => {
  for (const id of ids) library.set(id, entry, true);
  vi.spyOn(Storage.prototype, "getItem").mockImplementationOnce(() => { throw new DOMException("blocked"); });
  const partial = exportBackup(library);
  expect(partial.limited).toBe(true);
  expect(partial.count).toBe(ids.length - 1);
  expect(JSON.parse(partial.text).records).toHaveLength(ids.length - 1);
  const retry = exportBackup(library);
  expect(retry.limited).toBe(false);
  expect(retry.count).toBe(ids.length);
});

it("收藏不可读时说明未能读取，不能提示为空", () => {
  library.set("eldenring", entry, true);
  leave = renderSavedPage(host, library, "eldenring");
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new DOMException("blocked"); });
  host.querySelector<HTMLButtonElement>(".saved-backup__export")!.click();
  const status = host.querySelector(".saved-backup__status")!.textContent;
  expect(status).toContain("无法读取");
  expect(status).not.toContain("暂无可导出");
});

it("downloads a local JSON file and revokes its temporary browser URL", () => {
  library.set("eldenring", entry, true);
  const create = vi.fn(() => "blob:local-test");
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static override createObjectURL = create;
    static override revokeObjectURL = revoke;
  });
  let filename = "";
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    filename = this.download;
    expect(this.getAttribute("href")).toBe("blob:local-test");
  });
  leave = renderSavedPage(host, library, "eldenring");
  host.querySelector<HTMLButtonElement>(".saved-backup__export")!.click();
  expect(create).toHaveBeenCalledWith(expect.any(Blob));
  expect(filename).toMatch(/^elden-ring-saved-\d{4}-\d{2}-\d{2}\.json$/);
  expect(revoke).toHaveBeenCalledWith("blob:local-test");
});

it("shows an unavailable source by position without exposing identifiers or the file schema", async () => {
  const missing = "former-collection-guide";
  leave = renderSavedPage(host, library, "eldenring", undefined, undefined, { datasets: [] });
  host.querySelector<HTMLElement>(".saved-backup__summary")!.click();
  choose(archive({ ...base, dataset: missing }));
  await vi.waitFor(() => expect(host.querySelector(".saved-backup__confirm")).not.toBeNull());
  const panel = host.querySelector<HTMLElement>(".saved-backup")!;
  expect(panel.textContent).toContain("暂不可用的资料库");
  expect(panel.textContent).toContain("第 1 项未加载");
  expect(panel.textContent).not.toMatch(/former-collection-guide|JSON|Markdown|MiB|第 3 版/);
  host.querySelector<HTMLButtonElement>(".saved-backup__confirm")!.click();
  expect(library.has(missing, entry)).toBe(true);
  expect(host.textContent).not.toContain(missing);
  host.querySelector<HTMLButtonElement>(".saved-backup__undo")!.click();
  expect(library.list(missing)).toEqual([]);
});

import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { createDatasetPresets } from "./dataset-presets";
import { setLocale } from "./i18n";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";
import { confirmBackup, exportBackup, previewBackup, RECORD_LIMIT } from "./saved-backup";

const key = "elden-rag:dataset-presets:v1";
const selection = "elden-rag:datasets:v1";
const ids = [
  "age-of-night-guide", "onimusha-guide", "the-hollow-throne", "convergence", "reforged-guide",
  "graceborne-guide", "clever-guide", "golden-age-guide", "erte-guide", "eldenring",
];
const all = { name: "全库进度", ids };
const pair = { name: "Build", ids: ["eldenring", "convergence"] };
const reversed = { ...pair, ids: [...pair.ids].reverse() };
const entry = { kind: "entry" as const, label: "名刀月隐", entryType: "weapon", id: "er:weapon:9060000", completed: true };
const saved = { dataset: "eldenring", ...entry };
const host = document.createElement("div");
let library: SavedLibrary;
let dispose: (() => void) | undefined;
const archive = (presets: unknown[], records: unknown[] = []) =>
  JSON.stringify({ format: "elden-rag:saved", version: 3, presets, records });
const store = (rows: unknown[]) => localStorage.setItem(key, JSON.stringify(rows));
const read = () => JSON.parse(localStorage.getItem(key) ?? "[]");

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
  vi.unstubAllGlobals();
  localStorage.clear();
  setLocale("zh", false);
});

it("independently opts into names and notes, migrating a ten-library search, progress and exact preferred order", () => {
  store([all, pair]);
  localStorage.setItem(selection, JSON.stringify(["private-draft"]));
  localStorage.setItem("elden-rag:settings", "private-secret");
  library.set("eldenring", { ...entry, note: "私人路线" }, true);
  const filter = savedSearch(new URLSearchParams(
    "q=Blade&mode=name&sort=name_desc&illustrated=1&show=onimusha-guide&per=24&page.onimusha-guide=4",
  ), ids);
  library.set(ids[0]!, filter, true);
  const previous = exportBackup(library, true);
  expect(JSON.parse(previous.text).version).toBe(2);
  expect(previous.text).not.toContain(all.name);
  expect(exportBackup(library, false, true).text).not.toContain("私人路线");
  const full = exportBackup(library, true, true);
  expect(full).toMatchObject({ count: 2, presetCount: 2, omittedPresets: 0, omittedNotes: 0 });
  expect(JSON.parse(full.text)).toMatchObject({ version: 3, presets: [all, pair] });
  expect(full.text).not.toMatch(/private-draft|private-secret/);
  localStorage.clear();
  localStorage.setItem(selection, JSON.stringify(["eldenring"]));
  const plan = previewBackup(full.text, library);
  expect(plan.additions).toHaveLength(2);
  expect(plan.presets?.additions).toEqual([all, pair]);
  expect(read()).toEqual([]);
  const receipt = confirmBackup(plan, library);
  expect(receipt).toMatchObject({ added: 4, addedPresets: 2, failed: false });
  expect(library.list("eldenring")).toEqual([{ ...entry, note: "私人路线" }]);
  expect(library.list(ids[0]!)).toEqual([filter]);
  expect(read()).toEqual([all, pair]);
  expect(localStorage.getItem(selection)).toBe('["eldenring"]');
  const choices = new Map(ids.map(id => [id, { id, label: id, available: true }]));
  const stage = vi.fn();
  const picker = createDatasetPresets("picker", choices, () => ["eldenring"], stage);
  host.append(picker.toggle, picker.panel);
  picker.toggle.click();
  host.querySelector<HTMLButtonElement>(".dataset-presets__use")!.click();
  expect(stage).toHaveBeenCalledExactlyOnceWith(ids, all.name);
  expect(receipt.undo()).toEqual({ removed: 4, changed: 0, remaining: 0 });
  expect(localStorage.getItem(key)).toBeNull();
  expect(library.records()).toEqual([]);
});

it("recognizes normalized name collisions without reordering or losing offline members", () => {
  const offline = { name: "旧版本", ids: ["missing-library", ...ids] };
  const original = JSON.stringify([pair], null, 2);
  localStorage.setItem(key, original);
  const plan = previewBackup(archive([reversed, { ...pair, name: "ＢＵＩＬＤ" }, offline, offline]), library);
  expect(plan.presets).toMatchObject({ additions: [offline], duplicates: 2, conflicts: 1, skipped: 0 });
  const receipt = confirmBackup(plan, library);
  expect(read()).toEqual([pair, offline]);
  expect(receipt.undo().removed).toBe(1);
  expect(localStorage.getItem(key)).toBe(original);
});

it("leaves new names, edits and unrelated additions from another tab intact on confirm and undo", () => {
  const extra = { name: "远程改名", ids: pair.ids };
  const rival = { name: "另一组", ids: all.ids };
  const plan = previewBackup(archive([pair, all, extra], [saved]), library);
  store([reversed]);
  const receipt = confirmBackup(plan, library);
  expect(receipt).toMatchObject({ added: 3, changedPresets: 1 });
  expect(read()).toEqual([reversed, all, extra]);
  const edited = { ...all, ids: pair.ids };
  store([reversed, edited, extra, rival]);
  library.set("eldenring", { ...entry, note: "本机更新" }, true);
  expect(receipt.undo()).toEqual({ removed: 1, changed: 2, remaining: 0 });
  expect(read()).toEqual([reversed, edited, rival]);
  expect(library.list("eldenring")[0]?.note).toBe("本机更新");
  expect(receipt.undo()).toEqual({ removed: 0, changed: 0, remaining: 0 });
});

it("rejects unsafe names, malformed members, wrong schemas and oversized combined lists as a whole", () => {
  const bad = [
    null, {}, "secret", { ...pair, token: "不要导出" }, { ...pair, name: "  " },
    ...["https://private", "Ｃ：／private", "C:\\private", "api_key=private", "x\nx", "x".repeat(25)]
      .map(name => ({ ...pair, name })),
    ...[["eldenring"], ["a", "a"], ["a", "base"], ["a", "constructor"], [4, "a"], ["b", "x:y"]]
      .map(ids => ({ ...pair, ids })),
    JSON.parse('{"name":"safe","ids":["a","b"],"__proto__":{"pollution":1}}'),
  ];
  store([pair, ...bad]);
  const exported = exportBackup(library, false, true);
  expect(JSON.parse(exported.text).presets).toEqual([pair]);
  expect(exported.omittedPresets).toBe(bad.length);
  localStorage.clear();
  const preview = previewBackup(archive([all, ...bad]), library);
  expect(preview.presets).toMatchObject({ additions: [all], skipped: bad.length });
  expect(Object.prototype).not.toHaveProperty("pollution");
  expect(() => previewBackup(archive(Array(RECORD_LIMIT).fill(null), [saved]), library)).toThrow("count");
  expect(() => previewBackup(archive([all]).replace('"version":3', '"version":2'), library)).toThrow("format");
  expect(() => previewBackup('{"version":3,"format":"elden-rag:saved","records":[]}', library)).toThrow("format");
});

it("does not rewrite a damaged local preset table while still allowing separately previewed saved entries", () => {
  localStorage.setItem(key, "malformed");
  const plan = previewBackup(archive([all], [saved]), library);
  expect(plan.presets).toMatchObject({ blocked: true, skipped: 1, additions: [] });
  expect(confirmBackup(plan, library).added).toBe(1);
  expect(localStorage.getItem(key)).toBe("malformed");
  expect(library.list("eldenring")).toEqual([entry]);
});

it("rolls back new saves if preset persistence fails and permits retrying a failed undo", () => {
  store([pair]);
  library.set("convergence", entry, true);
  const plan = previewBackup(archive([all], [saved]), library);
  const write = Storage.prototype.setItem;
  const blockPresets = () => vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (this: Storage, k, v) {
    if (k === key) throw new Error("quota");
    write.call(this, k, v);
  });
  const reject = blockPresets();
  expect(confirmBackup(plan, library)).toMatchObject({ failed: true, added: 0 });
  expect(library.list("eldenring")).toEqual([]);
  expect(library.list("convergence")).toEqual([entry]);
  expect(read()).toEqual([pair]);
  reject.mockRestore();
  const receipt = confirmBackup(plan, library);
  const retry = blockPresets();
  expect(receipt.undo()).toEqual({ removed: 1, remaining: 1, changed: 0 });
  retry.mockRestore();
  expect(receipt.undo()).toEqual({ removed: 1, remaining: 0, changed: 0 });
  expect(read()).toEqual([pair]);
});

it("supports preset-only files, resets one-time consent and previews missing library names before merging", async () => {
  setLocale("en", false);
  const create = vi.fn(() => "blob:preview");
  vi.stubGlobal("URL", class extends URL {
    static override createObjectURL = create;
    static override revokeObjectURL = vi.fn();
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  store([pair]);
  dispose = renderSavedPage(host, library, "eldenring", undefined, undefined,
    { datasets: [{ id: "eldenring", available: true }] });
  const part = (name: string) => host.querySelector<HTMLInputElement>(".saved-backup__" + name)!;
  part("summary").click();
  expect(part("include-presets").checked).toBe(false);
  part("include-presets").click();
  part("export").click();
  expect(create).toHaveBeenCalledOnce();
  expect(part("include-presets").checked).toBe(false);
  part("export").click();
  expect(create).toHaveBeenCalledOnce();
  const bytes = new TextEncoder().encode(archive([reversed, all, all]));
  Object.defineProperty(part("file"), "files", { value: [{ name: "save.json", size: bytes.length,
    arrayBuffer: async () => bytes.buffer }] });
  part("file").dispatchEvent(new Event("change"));
  await vi.waitFor(() => expect(part("preset-preview")?.textContent).toContain("1 new · 1 duplicate · 1 name conflicts"));
  part("other-sources").querySelector("summary")!.click();
  await vi.waitFor(() => expect(part("preset-preview").textContent).toContain("unavailable"));
  expect(read()).toEqual([pair]);
  part("confirm").click();
  expect(read()).toEqual([pair, all]);
  expect(library.records()).toEqual([]);
  part("undo").click();
  expect(read()).toEqual([pair]);
});

it("recovers session-only presets for export without treating temporary storage as an import destination", async () => {
  vi.resetModules();
  const { savePresets } = await import("./dataset-preset-store");
  const backup = await import("./saved-backup");
  expect(savePresets([pair], false)).toBe(false);
  const file = backup.exportBackup(library, false, true);
  expect(file.presetsLimited).toBe(true);
  expect(JSON.parse(file.text).presets).toEqual([pair]);
  expect(backup.previewBackup(archive([all]), library).presets?.blocked).toBe(true);
});

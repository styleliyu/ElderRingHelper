import { afterEach, expect, it, vi } from "vitest";
import { datasetIds, linkedDatasets } from "./dataset-selection";
import { setLocale } from "./i18n";
import { datasetHref, entryHash, resolveRoute, selectionHref } from "./router";
import { renderSavedPage, SavedLibrary, savedSearch } from "./saved";
import { confirmBackup, exportBackup, previewBackup } from "./saved-backup";
import { savedTarget } from "./saved-query";

const ids = ["eldenring", ...Array.from({ length: 9 }, (_, i) => `fixture-${i + 2}-`.padEnd(48, "x"))];
const choices = ids.map((id, i) => ({ id, label: `测试库 ${i + 1}`, available: true }));
const item = { kind: "entry" as const, id: "er:weapon:9060000", label: "名刀月隐", entryType: "weapon" };
const url = (href: string) => new URL(href, location.href);
const host = document.createElement("div");
let dispose: (() => void) | undefined;

afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.remove();
  host.replaceChildren();
  localStorage.clear();
  history.replaceState(null, "", "/ui/#/saved");
  setLocale("zh", false);
});

function filter(selected = ids) {
  const query = new URLSearchParams({ type: "weapon", illustrated: "1", sort: "name_en_desc", show: ids.at(-1)! });
  ids.forEach((id, i) => query.set(`page.${id}`, String(i + 2)));
  return savedSearch(query, selected);
}

function populate() {
  const library = new SavedLibrary();
  ids.forEach((id, i) => library.set(id, { ...item, completed: i % 2 === 1, note: `本地进度${i}` }, true));
  library.set(ids[0]!, filter(), true);
  return library;
}

it.each([8, 9, 10])("retains %i ordered libraries even when a shared URL lists its active owner separately", n => {
  setLocale("en", false);
  const owner = ids[n - 1]!;
  const selected = [owner, ...ids.slice(0, n - 1)];
  const params = new URLSearchParams({ dataset: owner, datasets: selected.slice(1, 5).join(",") });
  params.append("datasets", ["base", ...selected.slice(5)].join(","));
  history.replaceState(null, "", `/ui/?${params}#/saved`);
  for (const id of [owner, "eldenring", "vanilla", selected.at(-1)!]) {
    const link = url(datasetHref(id, entryHash(item.id)));
    expect(linkedDatasets(link.searchParams)).toEqual(selected);
    expect(link.searchParams.get("dataset")).toBe(datasetIds([id])[0]);
    expect(link.searchParams.get("lang")).toBe("en");
    expect(resolveRoute(link.hash).route).toMatchObject({ kind: "entry", entityId: item.id });
  }
  expect(url(datasetHref("convergence", "#/saved")).searchParams.has("datasets")).toBe(false);
  const canonical = url(selectionHref(owner, ids.slice(0, n), "#/saved"));
  history.replaceState(null, "", canonical);
  expect(linkedDatasets(url(datasetHref(owner, "#/saved")).searchParams)).toEqual(ids.slice(0, n));
});

it("does not pull a prior multi-selection into a single-library share", () => {
  localStorage.setItem("elden-rag:datasets:v1", JSON.stringify(ids));
  history.replaceState(null, "", "/ui/#/saved");
  expect(url(datasetHref("eldenring", entryHash(item.id))).searchParams.has("datasets")).toBe(false);
});

it("round-trips equal IDs, progress and same-label searches differing only at the end of a long selection", () => {
  const original = populate();
  const reordered = [...ids.slice(0, -2), ids.at(-1)!, ids.at(-2)!];
  original.set(ids[0]!, filter(reordered), true);
  const backup = exportBackup(original, true);
  expect(backup).toMatchObject({ skipped: 0, count: ids.length + 2 });
  localStorage.clear();
  const restored = new SavedLibrary();
  const merge = confirmBackup(previewBackup(backup.text, restored), restored);
  expect(merge.added).toBe(ids.length + 2);
  expect(previewBackup(backup.text, restored).duplicates).toBe(ids.length + 2);
  ids.forEach((owner, i) => {
    const entry = restored.list(owner).find(record => record.kind === "entry")!;
    expect(entry).toMatchObject({ ...item, note: `本地进度${i}` });
    expect(Boolean(entry.completed)).toBe(i % 2 === 1);
    const link = url(savedTarget(entry, owner, ids).href);
    expect(link.searchParams.get("dataset") ?? "eldenring").toBe(owner);
    expect(linkedDatasets(link.searchParams)).toEqual(ids);
    expect(link.href).not.toContain(encodeURIComponent("本地进度"));
  });
  for (const selection of [ids, reordered]) {
    const owner = ids[0]!;
    const search = restored.list(owner).find(record => record.id === filter(selection).id)!;
    const resume = url(savedTarget(search, owner, [owner]).resume!);
    expect(linkedDatasets(resume.searchParams)).toEqual(selection);
    const query = resolveRoute(resume.hash).route.query;
    expect(query.get("show")).toBe(ids.at(-1));
    expect(query.get("sort")).toBe("name_en_desc");
    expect(query.get("illustrated")).toBe("1");
    ids.forEach((id, i) => expect(query.get(`page.${id}`)).toBe(String(i + 2)));
  }
  expect(merge.undo().removed).toBe(ids.length + 2);
  expect(restored.records()).toEqual([]);
});

it("lists the last libraries before confirming and keeps missing or unavailable sources in the saved selection", async () => {
  document.body.append(host);
  const backup = exportBackup(populate(), true);
  localStorage.clear();
  const library = new SavedLibrary();
  const registry = choices.slice(1).map((choice, i) => ({ ...choice, available: i !== 2 }));
  const forDataset = vi.fn((datasetId: string) => ({ datasetId, entrySummaries: async () => new Map() }));
  dispose = renderSavedPage(host, library, ids[0]!, undefined, { forDataset }, { selected: ids, datasets: registry });
  const input = host.querySelector<HTMLInputElement>(".saved-backup__file")!;
  const bytes = new TextEncoder().encode(backup.text);
  Object.defineProperty(input, "files", {
    value: [{ name: "backup.json", size: bytes.byteLength, arrayBuffer: async () => bytes.buffer }],
  });
  input.dispatchEvent(new Event("change"));
  await vi.waitFor(() => expect(host.querySelector(".saved-backup__confirm")).not.toBeNull());
  const labels = host.querySelector(".saved-backup__sources > p")!.textContent;
  expect(labels).toContain("测试库 9 × 1");
  expect(labels).toContain("测试库 10 × 1");
  const unavailable = host.querySelector(".saved-backup__other-sources")!;
  expect(unavailable.textContent).toContain("游戏原版 × 2");
  expect(unavailable.textContent).toContain("测试库 4 × 1");
  expect(library.records()).toEqual([]);
  host.querySelector<HTMLButtonElement>(".saved-backup__confirm")!.click();
  expect(library.records()).toHaveLength(ids.length + 1);
  expect(forDataset.mock.calls.map(([id]) => id)).toEqual(registry.filter(d => d.available).map(d => d.id));
  expect(host.querySelectorAll('.saved-item[data-kind="entry"].saved-item--unavailable')).toHaveLength(2);
  const link = host.querySelector<HTMLAnchorElement>(".saved-resume")!;
  expect(linkedDatasets(url(link.href).searchParams)).toEqual(ids);
  expect(resolveRoute(link.hash).route.query.get("show")).toBe(ids.at(-1));
});

it("keeps local progress and recoverable links when the registry is offline", async () => {
  document.body.append(host);
  const library = populate();
  dispose = renderSavedPage(host, library, ids[0]!, undefined, undefined, {
    selected: ids, datasets: Promise.reject(new Error("offline")),
  });
  await vi.waitFor(() => expect(host.querySelector(".saved-context-banner__current")).not.toBeNull());
  const last = host.querySelector<HTMLElement>(`.saved-item[data-dataset="${ids.at(-1)}"]`)!;
  const entry = url(last.querySelector<HTMLAnchorElement>(".saved-item__link")!.href);
  expect(entry.searchParams.get("dataset")).toBe(ids.at(-1));
  expect(linkedDatasets(entry.searchParams)).toEqual(ids);
  last.querySelector<HTMLInputElement>(".saved-progress input")!.click();
  expect(library.list(ids.at(-1)!)[0]!.completed).toBeUndefined();
  expect(library.list(ids.at(-1)!)[0]!.note).toBe("本地进度9");
  expect(exportBackup(library, true).count).toBe(ids.length + 1);
});

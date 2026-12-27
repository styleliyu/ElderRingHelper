import { afterEach, expect, it, vi } from "vitest";
import { ApiClient } from "./api/client";
import { fixtureEntryDetail } from "./api/fixtures";
import type { DatasetChoice, DatasetComparisonItem, DatasetComparisonResponse, EntryDetailResponse } from "./api/types";
import { createApp } from "./app";
import { entryHash } from "./router";
import { setLocale } from "./i18n";
import { selectedDatasets } from "./dataset-selection";

const original = {
  dataset_id: "eldenring", release: "base-1", entity_id: "er:weapon:9060000", name: "名刀月隐", name_en: "Moonveil",
};
const target = {
  dataset_id: "convergence", release: "mod-2", entity_id: "er:weapon:42", name: "月华剑", name_en: "Moon Sword",
};
const replacement = {
  dataset: "onimusha-guide", entity_id: "er:weapon:onimusha-guide-buraitou", name: "舞雷刀", name_en: "Buraitou",
  version: "10-guide-2026-12-26.5", direction: "replaced_by" as const,
};
const choices: DatasetChoice[] = [original, target].map(item => ({
  id: item.dataset_id, label: item.dataset_id, available: true, capabilities: { dataset_comparison: true },
  release: { game: "eldenring", dataset: item.dataset_id, release: item.release },
}));
choices.push({ id: replacement.dataset, label: "鬼武者", available: true, scope: "excerpt", version: replacement.version });
const pair: DatasetComparisonItem = { original, target, status: "matched", fields: [] };
function comparisons(...items: DatasetComparisonItem[]): DatasetComparisonResponse {
  return { dataset_id: original.dataset_id, entity_id: original.entity_id, items };
}
function article(item: { entity_id: string; name: string; name_en: string }) {
  const data = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
  Object.assign(data.entry, { entity_id: item.entity_id, name_zh: item.name, name_en: item.name_en });
  return data;
}

let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  vi.restoreAllMocks();
  document.body.replaceChildren();
  localStorage.clear();
  setLocale("zh", false);
  history.replaceState(null, "", "/ui/#/search");
});

async function start(base = article(original), english = false) {
  const path = "/ui/" + (english ? "?lang=en" : "") + entryHash(original.entity_id) + "?upgrade=4";
  history.replaceState(null, "", path);
  const api = new ApiClient({ mode: "fixture" });
  const mod = api.forDataset("convergence");
  const guide = api.forDataset(replacement.dataset);
  vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: choices });
  const read = vi.spyOn(api, "entryDetail").mockResolvedValue(base);
  const other = vi.spyOn(mod, "entryDetail").mockResolvedValue(article(target));
  const guideRead = vi.spyOn(guide, "entryDetail").mockResolvedValue(article(replacement));
  const scoped = vi.spyOn(api, "forDataset").mockImplementation(id => id === replacement.dataset ? guide : mod);
  const compare = vi.spyOn(api, "datasetComparisons").mockResolvedValue(comparisons(pair));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const root = document.createElement("div"); document.body.append(root);
  dispose = createApp(root, { api });
  await vi.dynamicImportSettled();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  const select = (id: string) => {
    const input = root.querySelector<HTMLSelectElement>(".dataset-picker__single select")!;
    input.value = id;
    input.dispatchEvent(new Event("change"));
  };
  const pick = (selector: string) => root.querySelector<HTMLButtonElement>(".entry-switch " + selector)!.click();
  return { api, root, read, other, guideRead, scoped, compare, select, pick, address: location.href };
}

it("commits one verified link only after the destination loads and reuses its response", async () => {
  const { api, root, read, other, scoped, compare, select, address } = await start();
  const length = history.length;
  let release!: (detail: EntryDetailResponse) => void;
  other.mockReturnValueOnce(new Promise<EntryDetailResponse>(resolve => { release = resolve; }));
  select(target.dataset_id);
  await vi.waitFor(() => expect(other).toHaveBeenCalledOnce());
  expect(location.href).toBe(address);
  expect(api.datasetId).toBe("eldenring");
  expect(history.length).toBe(length);
  expect(compare).toHaveBeenCalledWith(original.entity_id, expect.any(AbortSignal));
  expect(scoped).toHaveBeenCalledWith(target.dataset_id);
  expect(other).toHaveBeenCalledWith(target.entity_id, new URLSearchParams(), expect.any(AbortSignal));
  release(article(target));
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toContain(target.name));
  expect(location.hash).toBe(entryHash(target.entity_id));
  expect(history.length).toBe(length + 1);
  expect(api.datasetId).toBe(target.dataset_id);
  expect(selectedDatasets(new URLSearchParams(), choices)).toEqual([target.dataset_id]);
  expect(read).toHaveBeenCalledOnce();
  expect(other).toHaveBeenCalledOnce();
  expect(root.querySelector(".entry-switch")).toBeNull();
});

it("waits for an explicit choice before opening a guide replacement", async () => {
  const base = article(original);
  base.replacements = [replacement];
  const { root, other, guideRead, compare, select, pick, address, scoped } = await start(base);
  select(replacement.dataset);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch__candidate")?.textContent).toContain("舞雷刀"));
  expect(location.href).toBe(address);
  expect(compare).not.toHaveBeenCalled();
  expect(other).not.toHaveBeenCalled();
  pick(".entry-switch__candidate");
  await vi.waitFor(() => expect(location.hash).toBe(entryHash(replacement.entity_id)));
  expect(scoped).toHaveBeenCalledWith(replacement.dataset);
  expect(guideRead).toHaveBeenCalledOnce();
  expect(other).not.toHaveBeenCalled();
});

it("offers a scoped side-by-side lookup for an unresolved switch and preserves the original address", async () => {
  const { root, select, pick, address, guideRead, other } = await start();
  select(replacement.dataset);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch__reading button")).not.toBeNull());
  pick(".entry-switch__reading button");
  const dialog = root.querySelector<HTMLDialogElement>(".entry-switch dialog")!;
  expect(dialog.open).toBe(true);
  expect([...dialog.querySelectorAll<HTMLOptionElement>(".world-reading__search select option")].map(o => o.value))
    .toEqual([replacement.dataset]);
  expect(guideRead).not.toHaveBeenCalled();
  expect(other).not.toHaveBeenCalled();
  dialog.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, key: "Escape" }));
  dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
  expect(root.querySelector(".entry-switch dialog")).toBeNull();
  expect(document.activeElement).toBe(root.querySelector(".entry-switch__reading button"));
  expect(location.href).toBe(address);
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  expect(root.querySelector(".entry-switch")).toBeNull();
  expect(location.href).toBe(address);
});

it.each([0, 2])("publishes a stable action list on the first render with %i matches", async count => {
  const { root, compare, select, address } = await start();
  compare.mockResolvedValue(count ? comparisons(pair, { ...pair, target: { ...target, entity_id: "er:weapon:84" } })
    : comparisons());
  const trigger = root.querySelector<HTMLButtonElement>(".dataset-picker__trigger")!;
  trigger.focus();
  select(target.dataset_id);
  const actions = root.querySelector(".entry-switch__actions")!;
  const buttons = () => [...actions.querySelectorAll("button")];
  const renders: HTMLButtonElement[][] = [];
  const observer = new MutationObserver(() => {
    const row = buttons();
    if (row.length) renders.push(row);
  });
  observer.observe(actions, { childList: true, subtree: true });
  try {
    await vi.waitFor(() => expect(buttons()).toHaveLength(count + 2));
    const row = buttons();
    expect(renders).toEqual([row]);
    expect(row[count]!.matches(".same-name-trigger")).toBe(true);
    expect(row.at(-1)!.matches(".button--secondary")).toBe(true);
    expect(document.activeElement).toBe(count ? row[0] : row.at(-1));
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(document.activeElement).toBe(trigger);
    expect(location.href).toBe(address);
  } finally { observer.disconnect(); }
});

it("keeps browsing and verified candidates available if the side reader fails", async () => {
  const base = article(original);
  base.replacements = [replacement];
  const { root, select, pick, address } = await start(base);
  vi.spyOn(await import("./entry-detail/name-lookup"), "addNameLookup").mockImplementationOnce(() => {
    throw new Error("Reader unavailable");
  });
  select(replacement.dataset);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch__candidate")).not.toBeNull());
  expect(root.querySelector(".entry-switch__reading")).toBeNull();
  expect(location.href).toBe(address);
  pick(".button--secondary");
  expect(location.hash).toBe("#/search");
  expect(location.search).toContain("dataset=onimusha-guide");
});

it("offers a replacement to read side by side without committing a dataset switch", async () => {
  const base = article(original);
  base.replacements = [replacement];
  const { root, select, pick, address, guideRead } = await start(base);
  select(replacement.dataset);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch__reading button")).not.toBeNull());
  pick(".entry-switch__reading button");
  expect(root.querySelector(".entry-switch .world-reading__suggestion")?.textContent).toContain("舞雷刀");
  expect(guideRead).not.toHaveBeenCalled();
  expect(location.href).toBe(address);
});

it("does not read a nominal match from a client scoped to the wrong library", async () => {
  const { api, root, scoped, read, select, address } = await start();
  scoped.mockReturnValue(api);
  const calls = read.mock.calls.length;
  select(target.dataset_id);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch")?.textContent).toContain("重试"));
  expect(read).toHaveBeenCalledTimes(calls);
  expect(location.href).toBe(address);
});

it("keeps stale replacement evidence out of the switcher and allows a direct browse", async () => {
  const base = article(original);
  base.replacements = [{ ...replacement, version: "10-guide-2026-12-26.3" }];
  const { root, select, pick, other } = await start(base, true);
  select(replacement.dataset);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch")?.textContent).toContain("No verified match"));
  expect(root.querySelector(".entry-switch__candidate")).toBeNull();
  pick(".button--secondary");
  expect(location.search).toContain("dataset=onimusha-guide");
  expect(location.search).toContain("lang=en");
  expect(location.hash).toBe("#/search");
  expect(other).not.toHaveBeenCalled();
});

it("keeps both verified matches visible and never guesses a destination", async () => {
  const { root, compare, other, select, address } = await start();
  compare.mockResolvedValue(comparisons(pair, { ...pair, target: { ...target, entity_id: "er:weapon:84" } }));
  select(target.dataset_id);
  await vi.waitFor(() => expect(root.querySelectorAll(".entry-switch__candidate")).toHaveLength(2));
  expect(location.href).toBe(address);
  expect(other).not.toHaveBeenCalled();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  expect(root.querySelector(".entry-switch")).toBeNull();
});

it("distinguishes removal from unavailable comparisons, rejects wrong editions and can retry", async () => {
  const { root, compare, other, select, pick, address } = await start();
  compare.mockResolvedValueOnce(comparisons({
    original, status: "removed", fields: [], target: { ...target, entity_id: null, name: null, name_en: null },
  })).mockResolvedValueOnce(comparisons({ ...pair, target: { ...target, release: "stale" } }));
  select(target.dataset_id);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch")?.textContent).toContain("已移除"));
  select(target.dataset_id);
  await vi.waitFor(() => expect(root.querySelector(".entry-switch")?.textContent).toContain("重试"));
  expect(other).not.toHaveBeenCalled();
  other.mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(article(original));
  for (const attempt of [1, 2]) {
    pick(".button--quiet");
    await vi.waitFor(() => expect(other).toHaveBeenCalledTimes(attempt));
    expect(root.querySelector(".entry-switch__status")?.textContent).toContain("暂时无法核对");
    expect(location.href).toBe(address);
    expect(root.querySelector(".entry-heading h1")?.textContent).toContain(original.name);
  }
  pick(".button--quiet");
  await vi.waitFor(() => expect(location.hash).toBe(entryHash(target.entity_id)));
});

it("discards a late reply after a second selection", async () => {
  const { select, compare, root, other, address } = await start();
  let resolve!: (data: DatasetComparisonResponse) => void;
  compare.mockReturnValueOnce(new Promise<DatasetComparisonResponse>(done => { resolve = done; }));
  select(target.dataset_id);
  select(replacement.dataset);
  expect(compare.mock.calls[0]![1]!.aborted).toBe(true);
  resolve(comparisons(pair));
  await vi.waitFor(() => expect(root.querySelector(".entry-switch")?.textContent).toContain("暂无可靠的对应"));
  expect(other).not.toHaveBeenCalled();
  expect(location.href).toBe(address);
});

it("keeps the owner and configuration when only widening search coverage", async () => {
  const { root, compare, scoped } = await start();
  root.querySelector<HTMLButtonElement>(".dataset-picker__trigger")!.click();
  root.querySelector<HTMLInputElement>('[name=datasets][value="convergence"]')!.click();
  root.querySelector<HTMLButtonElement>(".dataset-picker__apply")!.click();
  await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
  expect(new URLSearchParams(location.search).get("datasets")).toBe("eldenring,convergence");
  expect(location.hash).toBe(entryHash(original.entity_id) + "?upgrade=4");
  expect(scoped).not.toHaveBeenCalled();
  expect(compare).not.toHaveBeenCalled();
});

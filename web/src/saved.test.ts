import { afterEach, expect, it, vi } from "vitest";
import { SavedLibrary, renderSavedPage, savedSearch, savedToggle } from "./saved";
import { createApp } from "./app";
import { ApiClient } from "./api/client";
import type { DatasetChoice } from "./api/types";

afterEach(() => window.localStorage.clear());

it("点击过时的收藏按钮只校准状态，后续明确点击时才改变收藏", () => {
  const library = new SavedLibrary();
  const other = new SavedLibrary();
  const item = { kind: "entry", id: "er:weapon:123", label: "短剑" } as const;
  const control = savedToggle(library, "eldenring", () => item);
  const toggle = control.querySelector("button")!;
  other.set("eldenring", { ...item, completed: true, note: "路线" }, true);
  toggle.click();
  expect(other.get("eldenring", item)).toMatchObject({ completed: true, note: "路线" });
  expect(toggle.getAttribute("aria-pressed")).toBe("true");
  other.set("eldenring", item, false);
  toggle.click();
  expect(other.get("eldenring", item)).toBeNull();
  expect(toggle.getAttribute("aria-pressed")).toBe("false");
  toggle.click();
  expect(other.get("eldenring", item)).toEqual(item);
  expect(control.querySelector("[role=status]")?.textContent).toBe("");
});

it("读取失败时按钮不覆盖已收藏的笔记或进度，仍支持临时收藏", () => {
  const library = new SavedLibrary();
  const item = { kind: "entry", id: "er:weapon:123", label: "短剑" } as const;
  library.set("eldenring", { ...item, note: "原路线" }, true);
  const control = savedToggle(library, "eldenring", () => item);
  const read = vi.spyOn(Storage.prototype, "getItem");
  try {
    read.mockImplementationOnce(() => { throw new DOMException("blocked"); });
    control.querySelector("button")!.click();
    expect(library.get("eldenring", item)?.note).toBe("原路线");
    expect(control.querySelector("button")?.getAttribute("aria-pressed")).toBe("true");
    read.mockImplementation(() => { throw new DOMException("blocked"); });
    const alt = savedToggle(library, "mod", () => item);
    alt.querySelector("button")!.click();
    expect(alt.querySelector("button")?.getAttribute("aria-pressed")).toBe("true");
    expect(alt.textContent).toContain("本次使用");
    expect(library.get("mod", item)).toEqual(item);
  } finally {
    read.mockRestore();
  }
  expect(new SavedLibrary().get("mod", item)).toBeNull();
});

it("单条收藏暂时不可读时仍能读取同库其余条目", () => {
  const library = new SavedLibrary();
  const items = ["1", "2", "3"].map(id => ({ kind: "entry" as const, id: "er:weapon:" + id, label: id }));
  for (const item of items) library.set("eldenring", item, true);
  const original = Storage.prototype.getItem;
  const read = vi.spyOn(Storage.prototype, "getItem").mockImplementation(function (this: Storage, key) {
    if (key.endsWith(":2")) throw new DOMException("blocked");
    return original.call(this, key);
  });
  try {
    expect(library.list("eldenring")).toEqual([items[0], items[2]]);
  } finally {
    read.mockRestore();
  }
  expect(library.list("eldenring")).toEqual(items);
});

it("restores saved entries and search filters for their own dataset", () => {
  const library = new SavedLibrary();
  const entry = { kind: "entry", id: "er:weapon:123", label: "短剑" } as const;
  const search = savedSearch(new URLSearchParams("type=weapon&offset=60&q=%E5%89%91"));
  const control = savedToggle(library, "convergence", () => entry);
  control.querySelector("button")?.click();
  expect(control.querySelector("button")?.getAttribute("aria-pressed")).toBe("true");
  library.set("convergence", search, true);
  expect(search.id).not.toMatch(/offset|page/);
  const restored = new SavedLibrary();
  expect(restored.list("eldenring")).toEqual([]);
  const page = document.createElement("div");
  renderSavedPage(page, restored, "convergence");
  expect([...page.querySelectorAll("a")].map(link => link.getAttribute("href"))).toEqual(["#/entry/er%3Aweapon%3A123", search.id]);
  page.querySelector<HTMLButtonElement>('button[aria-label="移除：短剑"]')?.click();
  expect(new SavedLibrary().list("convergence")).toEqual([search]);
});

it("restores the live name and type of an untyped v1 entry while preserving the local record", async () => {
  const key = "elden-rag:saved:v1:sample:entry:er:weapon:3";
  localStorage.setItem(key, "旧称");
  const library = new SavedLibrary();
  const page = document.createElement("div");
  const summary = { entity_id: "er:weapon:3", entity_type: "weapon", name_zh: "新名称" };
  const compare = vi.fn(() => document.createElement("button"));
  const api = { entrySummariesWithMissing: vi.fn().mockResolvedValue({
    items: new Map([[summary.entity_id, summary]]), missingIds: [],
  }) };
  const dispose = renderSavedPage(page, library, "sample", compare, api);
  await Promise.resolve();
  expect(page.querySelector(".saved-item__link")?.textContent).toBe("新名称");
  expect(page.querySelector(".saved-item__link")?.getAttribute("href")).toBe("#/entry/er%3Aweapon%3A3");
  expect(page.querySelector(".detail-tag")?.textContent).toBe("武器");
  expect(compare).toHaveBeenCalledWith("er:weapon:3", "新名称", "weapon");
  expect(localStorage.getItem(key)).toBe("旧称");
  page.querySelector<HTMLButtonElement>('[aria-label="移除：新名称"]')!.click();
  expect(localStorage.getItem(key)).toBeNull();
  dispose();
});

it("lets the user keep or remove a missing entry without a broken detail link", async () => {
  const library = new SavedLibrary();
  const item = { kind: "entry", id: "er:weapon:42", label: "旧词条" } as const;
  library.set("sample", item, true);
  const page = document.createElement("div");
  const api = { entrySummariesWithMissing: vi.fn().mockResolvedValue({ items: new Map(), missingIds: [item.id] }) };
  const dispose = renderSavedPage(page, library, "sample", undefined, api);
  await Promise.resolve();
  expect(page.querySelector(".saved-item--unavailable .saved-item__link")?.hasAttribute("href")).toBe(false);
  expect(library.has("sample", item)).toBe(true);
  page.querySelector<HTMLButtonElement>('[aria-label="移除：旧词条"]')!.click();
  expect(library.has("sample", item)).toBe(false);
  dispose();
});

it("keeps a local record usable after an incomplete summary response", async () => {
  const library = new SavedLibrary();
  library.set("eldenring", { kind: "entry", id: "er:weapon:3", label: "旧名称" }, true);
  const api = new ApiClient({ fetcher: async () => new Response(JSON.stringify({
    schema_version: "entry-summary-v1", dataset_id: "eldenring", build_id: "v2", items: [], missing_ids: [],
  })) });
  const check = vi.spyOn(api, "entrySummariesWithMissing");
  const page = document.createElement("div");
  const dispose = renderSavedPage(page, library, "eldenring", undefined, api);
  await expect(check.mock.results[0]?.value).rejects.toMatchObject({ kind: "invalid-response" });
  expect(page.querySelector(".saved-item__link")?.getAttribute("href")).toBe("#/entry/er%3Aweapon%3A3");
  expect(page.querySelector(".saved-item--unavailable")).toBeNull();
  dispose();
});

it("ignores late registry updates after leaving the saved page", async () => {
  const library = new SavedLibrary();
  library.set("eldenring", { kind: "entry", id: "er:weapon:3", label: "旧名称" }, true);
  const page = document.createElement("div");
  const api = { entrySummariesWithMissing: vi.fn() };
  const dispose = renderSavedPage(page, library, "eldenring", undefined, api, {
    datasets: Promise.resolve([{ id: "eldenring", available: true }]),
  });
  dispose();
  await Promise.resolve();
  expect(api.entrySummariesWithMissing).not.toHaveBeenCalled();
});

it("restores legacy saved searches from the first page and removes them under their original key", () => {
  const query = "#/search?types=weapon&cursor=expired&offset=60&weapon_types=4&scope=base";
  const key = "elden-rag:saved:v1:sample:search:" + query;
  localStorage.setItem(key, "旧筛选");
  const page = document.createElement("div");
  const dispose = renderSavedPage(page, new SavedLibrary(), "sample");
  expect(page.querySelector(".saved-item__link")?.getAttribute("href")).toBe("#/search?type=weapon&scope=base&weapon_types=4");
  expect(localStorage.getItem(key)).toBe("旧筛选");
  page.querySelector<HTMLButtonElement>('[aria-label="移除：旧筛选"]')!.click();
  expect(localStorage.getItem(key)).toBeNull();
  dispose();
});

it("shows saved rows immediately and resolves switches only for available datasets", async () => {
  history.replaceState(null, "", "/ui/#/saved");
  const library = new SavedLibrary();
  for (const id of ["eldenring", "withdrawn", "offline", "sample"]) {
    library.set(id, { kind: "entry", id: "er:weapon:42", label: id + "记录" }, true);
  }
  const api = new ApiClient({ mode: "fixture" });
  let finish!: (value: { default: string; datasets: DatasetChoice[] }) => void;
  vi.spyOn(api, "datasets").mockReturnValue(new Promise(resolve => { finish = resolve; }));
  const root = document.createElement("div"); document.body.append(root);
  const dispose = createApp(root, { api });
  try {
    expect(root.querySelector(".saved-item__link")?.textContent).toBe("eldenring记录");
    expect(root.querySelector(".saved-switch-dataset")).toBeNull();
    finish({ default: "eldenring", datasets: [
      { id: "eldenring", label: "游戏原版", available: true },
      { id: "sample", label: "样例资料", available: true },
      { id: "offline", label: "暂离资料", available: false },
    ] });
    await vi.waitFor(() => expect(root.querySelector(".saved-context-banner")?.textContent).toContain("样例资料"));
    expect(root.querySelectorAll(".saved-switch-dataset")).toHaveLength(1);
    expect(root.querySelectorAll(".saved-other-dataset--unavailable")).toHaveLength(2);
    root.querySelector<HTMLButtonElement>(".saved-switch-dataset")!.click();
    expect(api.datasetId).toBe("sample");
    expect(root.querySelector(".saved-item__link")?.textContent).toBe("sample记录");
    expect(library.list("withdrawn")).toHaveLength(1);
  } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
});

it("offers a way back from a withdrawn dataset when the registry lists only the base game", async () => {
  history.replaceState(null, "", "/ui/?dataset=withdrawn#/saved");
  const api = new ApiClient({ mode: "fixture" });
  const library = new SavedLibrary();
  library.set("withdrawn", { kind: "entry", id: "er:weapon:42", label: "个人留档" }, true);
  const root = document.createElement("div"); document.body.append(root);
  const dispose = createApp(root, { api });
  try {
    await vi.waitFor(() => expect(root.querySelector(".dataset-selector select")).not.toBeNull());
    const select = root.querySelector<HTMLSelectElement>(".dataset-selector select")!;
    expect(select.value).toBe("withdrawn");
    expect(select.selectedOptions[0]?.disabled).toBe(true);
    expect(root.querySelector(".saved-item__link")?.textContent).toBe("个人留档");
    expect(root.querySelector(".saved-item__link")?.hasAttribute("href")).toBe(false);
    select.value = "eldenring"; select.dispatchEvent(new Event("change"));
    expect(api.datasetId).toBe("eldenring");
    expect(library.list("withdrawn")).toHaveLength(1);
  } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
});

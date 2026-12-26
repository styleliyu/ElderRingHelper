import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import type { DatasetChoice, EntryIdentity } from "../api/types";
import { addNameLookup } from "./name-lookup";
import { setLocale } from "../i18n";

const base: DatasetChoice = { id: "eldenring", label: "原版", available: true };
const mod: DatasetChoice = { id: "convergence", label: "法魂", available: true };
const unavailable = { id: "other", label: "不可用", available: false };
const entry: EntryIdentity = {
  entity_id: "er:weapon:8", entity_type: "weapon", name_zh: "月隐", name_en: "Moonveil",
  detail_kind: "weapon", subcategory: "", aliases: ["katana"], is_dlc: false, availability: "available",
};

function mount(choices: DatasetChoice[], ids: string[], query: ReturnType<typeof vi.fn>) {
  const controller = new AbortController();
  const root = document.createElement("div");
  document.body.append(root);
  const forDataset = vi.fn((datasetId: string) => ({ datasetId, catalog: query }));
  const api = { datasetId: base.id, forDataset } as unknown as ApiClient;
  addNameLookup(root, entry, api, choices, ids, controller.signal);
  const button = root.querySelector<HTMLButtonElement>(".same-name-trigger")!;
  expect(query).not.toHaveBeenCalled();
  button.click();
  return { controller, root, button, forDataset };
}

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
  setLocale("zh", false);
});

const item = (n: number) => ({ id: "er:weapon:" + n, type: "weapon", name: "月隐", name_en: "Moonveil" });
const extra = (n: number): DatasetChoice[] => Array.from({ length: n }, (_, i) =>
  ({ id: "mod-" + i, label: "资料库 " + i, available: true }));
const group = ".same-name-lookup__group";
const target = ".same-name-lookup__entry";
const action = ".same-name-lookup__footer button";
const status = ".same-name-lookup__status";

it("limits a ten-library search to three requests, jumps to early hits and drops queued work on close", async () => {
  const requests: { resolve: (data: unknown) => void; signal: AbortSignal }[] = [];
  const query = vi.fn((_body, signal: AbortSignal) => new Promise(resolve => requests.push({ resolve, signal })));
  const { root, button, controller } = mount([base, ...extra(9)], [base.id], query);
  expect(requests).toHaveLength(3);
  requests[1]!.resolve({ items: [item(1)], total: 1 });
  await vi.waitFor(() => expect(requests).toHaveLength(4));
  expect(root.querySelector(status)?.textContent).not.toContain("已查");
  const hit = root.querySelector<HTMLAnchorElement>(target)!;
  root.querySelector<HTMLButtonElement>(".same-name-lookup__jump:not([hidden])")!.click();
  expect(document.activeElement).toBe(hit);
  expect(new URL(hit.href).searchParams.get("dataset")).toBe("mod-1");
  root.querySelector("dialog")!.dispatchEvent(new Event("cancel", { cancelable: true }));
  expect(document.activeElement).toBe(button);
  expect(requests.filter((_, i) => i !== 1).every(request => request.signal.aborted)).toBe(true);
  requests[0]!.resolve({ items: [item(2)], total: 1 });
  await Promise.resolve();
  expect(requests).toHaveLength(4);
  button.click();
  expect(requests).toHaveLength(7);
  expect(root.querySelector(target)).toBeNull();
  controller.abort();
  expect(requests.slice(4).every(request => request.signal.aborted)).toBe(true);
});

it("times out stalled datasets independently even if a transport ignores abort", async () => {
  vi.useFakeTimers();
  const query = vi.fn().mockImplementationOnce(() => new Promise(() => {}))
    .mockImplementationOnce(() => new Promise(() => {})).mockImplementationOnce(() => new Promise(() => {}))
    .mockResolvedValue({ total: 1, items: [item(3)] });
  const { root, controller } = mount([base, ...extra(4)], [base.id], query);
  await vi.advanceTimersByTimeAsync(6501);
  expect(query).toHaveBeenCalledTimes(4);
  expect(query.mock.calls.slice(0, 3).every(([, signal]) => signal.aborted)).toBe(true);
  expect(root.querySelectorAll(".same-name-lookup__failures button")).toHaveLength(3);
  expect(root.textContent).toContain("查询超时");
  expect(root.querySelectorAll(target)).toHaveLength(1);
  root.querySelector<HTMLButtonElement>(action)!.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(query).toHaveBeenCalledTimes(5);
  expect(root.querySelectorAll(target)).toHaveLength(2);
  expect(root.querySelectorAll(".same-name-lookup__failures button")).toHaveLength(2);
  controller.abort();
});

it("collapses empty groups to a short list while keeping failed sources independently actionable", async () => {
  const query = vi.fn().mockResolvedValueOnce({ items: [], total: 0 })
    .mockRejectedValueOnce(new Error("network")).mockResolvedValue({ items: [item(8)], total: 1 });
  const { root } = mount([base, ...extra(3), unavailable], [base.id], query);
  await vi.waitFor(() => expect(root.querySelector(status)?.textContent).toContain("已查 2 / 4"));
  expect(root.querySelectorAll(group + ":not([hidden])")).toHaveLength(2);
  const skipped = root.querySelector<HTMLElement>(".same-name-lookup__skipped")!;
  const toggle = root.querySelector<HTMLButtonElement>(".same-name-lookup__toggle")!;
  expect(skipped.hidden).toBe(true);
  toggle.click();
  expect(skipped.hidden).toBe(false);
  expect(skipped.textContent).toContain("无同名词条");
  expect(skipped.textContent).toContain("暂不可用");
  expect(toggle.textContent).toBe("只看命中");
  toggle.click();
  expect(skipped.hidden).toBe(true);
  root.querySelector<HTMLButtonElement>(".same-name-lookup__failures button")!.click();
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(2));
  expect(query).toHaveBeenCalledTimes(4);
  expect(root.querySelectorAll(".same-name-lookup__failures button")).toHaveLength(0);
});

it("appends a verified second page past 100 and focuses the first new entry", async () => {
  const metadata = { build_id: "build-1", dataset_id: mod.id, total: 102, limit: 100 };
  const query = vi.fn().mockResolvedValueOnce({ ...metadata, offset: 0, items: Array.from({ length: 100 }, (_, i) => item(i)) })
    .mockResolvedValueOnce({ ...metadata, offset: 100, items: [item(100), item(101)] });
  const { root } = mount([base, mod], [base.id], query);
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(100));
  const more = root.querySelector<HTMLButtonElement>(action)!;
  more.focus();
  more.click();
  more.click();
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(102));
  expect(query).toHaveBeenCalledTimes(2);
  expect(query.mock.calls[1]?.[0]).toEqual({ exact_names: ["月隐", "Moonveil"], limit: 100, offset: 100 });
  expect(document.activeElement).toBe(root.querySelectorAll(target)[100]);
  expect(root.querySelector(action)).toBeNull();
  expect(root.querySelector(status)?.textContent).toContain("同名 102 条");
});

it.each([
  { build_id: "changed" }, { build_id: undefined }, { dataset_id: "wrong" }, { offset: 0 }, { total: 3 },
  { items: [item(1)] }, { items: [{ ...item(2), name: "月隐刀法", name_en: "Moonveil skill" }] },
])("does not append stale, overlapping or inexact pages and can restart the affected library", async mismatch => {
  const metadata = { build_id: "build-1", dataset_id: mod.id, total: 2, limit: 1 };
  const query = vi.fn().mockResolvedValueOnce({ ...metadata, offset: 0, items: [item(1)] })
    .mockResolvedValueOnce({ ...metadata, offset: 1, items: [item(2)], ...mismatch })
    .mockResolvedValueOnce({ ...metadata, build_id: "new", offset: 0, items: [item(3)], total: 1 });
  const { root } = mount([base, mod], [base.id], query);
  await vi.waitFor(() => expect(root.querySelector(action)?.textContent).toBe("加载更多"));
  root.querySelector<HTMLButtonElement>(action)!.click();
  await vi.waitFor(() => expect(root.querySelector(action)?.textContent).toBe("重新查询"));
  expect(root.querySelectorAll(target)).toHaveLength(1);
  expect(root.querySelector<HTMLAnchorElement>(target)?.hash).toContain("weapon%3A1");
  root.querySelector<HTMLButtonElement>(action)!.click();
  await vi.waitFor(() => expect(root.querySelector<HTMLAnchorElement>(target)?.hash).toContain("weapon%3A3"));
  expect(query.mock.calls[2]?.[0].offset).toBeUndefined();
  expect(root.querySelector(status)?.textContent).toContain("同名 1 条");
});

describe("bilingual name lookup", () => {
  it("uses primary names, preserves the same ID in two datasets and links both comparison slots", async () => {
    const query = vi.fn().mockResolvedValue({ total: 1, items: [
      { id: entry.entity_id, name: "名刀月隐", name_en: "ＭＯＯＮＶＥＩＬ", type: "weapon" },
    ] });
    const { controller, root } = mount([base, mod], [base.id], query);
    await vi.waitFor(() => expect(root.querySelectorAll("dialog a")).toHaveLength(2));
    expect(query).toHaveBeenCalledWith({ exact_names: ["月隐", "Moonveil"], limit: 100 }, expect.any(AbortSignal));
    const [first, second] = [...root.querySelectorAll("dialog a")].map(link => new URL(link.getAttribute("href")!, location.href));
    expect(first!.searchParams.get("dataset")).toBe(mod.id);
    expect(first!.searchParams.get("datasets")).toBe("eldenring,convergence");
    expect(first!.hash).toBe("#/entry/er%3Aweapon%3A8");
    const slots = new URLSearchParams(second!.hash.split("?")[1]);
    expect([slots.get("l_ds"), slots.get("r_ds")]).toEqual([base.id, mod.id]);
    expect([slots.get("l"), slots.get("r")]).toEqual([entry.entity_id, entry.entity_id]);
    controller.abort();
    expect(root.querySelector("dialog")).toBeNull();
  });

  it("limits a multi-selection, handles an offline library and lets a failed lookup retry alone", async () => {
    setLocale("en", false);
    const query = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue({
      total: 1, items: [{ id: "er:skill:7", type: "skill", name: "月隐" }],
    });
    const { root, forDataset } = mount(
      [base, mod, unavailable, { id: "excluded", label: "Not selected", available: true }],
      [mod.id, base.id, unavailable.id], query,
    );
    await vi.waitFor(() => expect(root.textContent).toContain("Retry"));
    expect(root.textContent).toContain("Unavailable");
    expect(forDataset).toHaveBeenCalledExactlyOnceWith(mod.id);
    root.querySelector<HTMLButtonElement>(".same-name-lookup__body button")!.click();
    await vi.waitFor(() => expect(root.querySelectorAll("dialog a")).toHaveLength(1));
    expect(root.textContent).toContain("Checked 1 of 2");
    expect(root.querySelector("dialog a")!.getAttribute("href")).toContain("datasets=convergence%2Celdenring%2Cother");
  });

  it("rejects servers that ignore exact_names and cancels a pending lookup on dismiss", async () => {
    const query = vi.fn().mockResolvedValueOnce({ total: 1, items: [{ id: "1", type: "skill", name: "月隐刀法" }] })
      .mockImplementationOnce(() => new Promise(() => {}));
    const { root, button } = mount([base, mod], [base.id], query);
    await vi.waitFor(() => expect(root.textContent).toContain("未能查询"));
    expect(root.querySelector("dialog a")).toBeNull();
    root.querySelector(".same-name-lookup__body button")!.dispatchEvent(new MouseEvent("click"));
    const signal = query.mock.calls[1]![1] as AbortSignal;
    root.querySelector<HTMLButtonElement>(".same-name-lookup__heading button")!.click();
    expect(signal.aborted).toBe(true);
    expect(document.activeElement).toBe(button);
  });
});

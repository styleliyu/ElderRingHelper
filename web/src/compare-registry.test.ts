import { afterEach, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "./api/client";
import { fixtureSearchResponse } from "./api/fixtures";
import { createApp } from "./app";

const base = { id: "eldenring", label: "游戏原版", available: true };
const mod = { id: "convergence", label: "法魂", available: true };
const id = "er:weapon:dark-moon-greatsword";
const path = "#/compare?l_ds=convergence&l=" + encodeURIComponent(id) + "&r=" + encodeURIComponent(id);
const root = document.createElement("main");
let dispose: (() => void) | undefined;

function start(api: ApiClient, hash = path): void {
  history.replaceState(null, "", "/ui/" + hash);
  document.body.append(root);
  dispose = createApp(root, { api });
}

function visit(hash: string): void {
  history.pushState(null, "", "/ui/" + hash);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

function escapePicker(input: HTMLInputElement, isComposing = false): boolean {
  const key = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true, isComposing });
  input.dispatchEvent(key);
  return key.defaultPrevented;
}

afterEach(() => {
  dispose?.();
  vi.useRealTimers();
  root.replaceChildren();
  root.remove();
  history.replaceState(null, "", "/ui/#/search");
});

it("checks the registry before either side loads and keeps the available slot on direct and return visits", async () => {
  const api = new ApiClient({ mode: "fixture" });
  let ready!: () => void;
  const registry = vi.spyOn(api, "datasets").mockImplementation(() => new Promise(resolve => {
    ready = () => resolve({ default: base.id, datasets: [base, { ...mod, available: false }] });
  }));
  const foreign = vi.spyOn(api, "forDataset");
  const detail = vi.spyOn(api, "entryDetail");
  start(api);
  await vi.dynamicImportSettled();
  expect(detail).not.toHaveBeenCalled();
  expect(foreign).not.toHaveBeenCalled();
  ready();
  for (const visitCount of [1, 2]) {
    if (visitCount === 2) { visit("#/saved"); visit(path); }
    await vi.waitFor(() => expect(detail).toHaveBeenCalledTimes(visitCount));
    expect(root.querySelectorAll(".compare-slot-card__dataset option")).toHaveLength(2);
    expect(root.querySelectorAll(".compare-slot-card__title")).toHaveLength(1);
    expect(root.querySelector(".content-panel")?.textContent).toContain("部分词条所属的资料库不可用");
    expect(foreign).not.toHaveBeenCalled();
    expect(location.hash).toBe(path);
  }
  expect(registry).toHaveBeenCalledOnce();
  root.querySelector<HTMLButtonElement>(".compare-slot-clear")!.click();
  expect(root.querySelector(".content-panel")?.textContent).not.toContain("部分词条所属的资料库不可用");
});

it("never mounts a late comparison after navigation", async () => {
  const api = new ApiClient({ mode: "fixture" });
  let ready!: () => void;
  vi.spyOn(api, "datasets").mockReturnValue(new Promise(resolve => {
    ready = () => resolve({ default: base.id, datasets: [base, mod] });
  }));
  const detail = vi.spyOn(api, "entryDetail");
  const foreign = vi.spyOn(api, "forDataset");
  start(api);
  visit("#/saved");
  ready();
  await vi.waitFor(() => expect(root.querySelector(".dataset-selector select")).not.toBeNull());
  expect(root.querySelector(".compare-workbench")).toBeNull();
  expect(detail).not.toHaveBeenCalled();
  expect(foreign).not.toHaveBeenCalled();
});

it.each([{ choices: [] }, { choices: [{ ...base, available: false }] }])("does not create a picker when the registry confirms no choices", async ({ choices }) => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: base.id, datasets: choices });
  const detail = vi.spyOn(api, "entryDetail");
  const foreign = vi.spyOn(api, "forDataset");
  start(api);
  await vi.waitFor(() => expect(root.querySelector(".content-panel [data-state=restricted]")).not.toBeNull());
  expect(root.querySelector(".compare-picker__input")).toBeNull();
  expect(detail).not.toHaveBeenCalled();
  expect(foreign).not.toHaveBeenCalled();
});

it.each([[404, "只能对比同一资料库中的词条。"], [503, "暂时无法读取资料库列表"]] as const)(
  "keeps current-dataset comparison available for a registry HTTP %i response", async (status, message) => {
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockRejectedValue(new ApiClientError("failure", "http", status));
    const foreign = vi.spyOn(api, "forDataset");
    const detail = vi.spyOn(api, "entryDetail");
    start(api);
    await vi.waitFor(() => expect(root.querySelector(".content-panel")?.textContent).toContain(message));
    expect(detail).toHaveBeenCalledOnce();
    expect(foreign).not.toHaveBeenCalled();
    expect(root.querySelectorAll(".compare-slot-card__dataset option")).toHaveLength(2);
  },
);

it("clears closed candidate lists and cancels in-flight suggestions when changing a comparison slot's dataset", async () => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: base.id, datasets: [base, mod] });
  const child = api.forDataset(mod.id);
  vi.spyOn(api, "forDataset").mockReturnValue(child);
  const pending = vi.spyOn(child, "catalog").mockReturnValue(new Promise(() => {}));
  vi.spyOn(api, "catalog").mockResolvedValue({ items: [{ id, name: "原版剑", type: "weapon" }] });
  start(api, "#/compare");
  await vi.waitFor(() => expect(root.querySelector(".compare-picker__input")).not.toBeNull());
  const input = root.querySelector<HTMLInputElement>(".compare-picker__input")!;
  const select = root.querySelector<HTMLSelectElement>(".compare-slot-card__dataset")!;
  input.focus();
  await vi.waitFor(() => expect(root.querySelector(".compare-picker__option")).not.toBeNull());
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  select.focus();
  select.value = mod.id; select.dispatchEvent(new Event("change"));
  expect(root.querySelector(".compare-picker__option")).toBeNull();
  input.focus();
  expect(pending).toHaveBeenCalledOnce();
  document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
  select.value = base.id; select.dispatchEvent(new Event("change"));
  expect(pending.mock.calls[0]?.[1]?.aborted).toBe(true);
});

it("offers touch retry and reopens dismissed suggestions without refetching on a focused field", async () => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: base.id, datasets: [base] });
  const search = vi.spyOn(api, "search").mockRejectedValueOnce(new Error("offline"));
  start(api, "#/compare");
  await vi.waitFor(() => expect(root.querySelector(".compare-picker__input")).toBeTruthy());
  const input = root.querySelector<HTMLInputElement>(".compare-picker__input")!;
  const list = root.querySelector<HTMLUListElement>(".compare-picker__results")!;
  vi.useFakeTimers();
  input.focus();
  input.value = "blade";
  input.dispatchEvent(new Event("input"));
  await vi.advanceTimersByTimeAsync(220);
  const retry = list.querySelector<HTMLButtonElement>(".compare-picker__status button")!;
  expect(retry.textContent).toBe("重试");
  retry.click();
  await vi.advanceTimersByTimeAsync(0);
  expect(list.hidden).toBe(false);
  expect(list.querySelector(".compare-picker__option")).toBeTruthy();
  expect(escapePicker(input)).toBe(true);
  expect(list.hidden).toBe(true);
  expect(document.activeElement).toBe(input);
  input.click();
  expect(list.hidden).toBe(false);
  expect(input.value).toBe("blade");
  expect(search).toHaveBeenCalledTimes(2);
});

it("reuses visible candidates but searches the new dataset once when refocusing the same text", async () => {
  const api = new ApiClient({ mode: "fixture" });
  vi.spyOn(api, "datasets").mockResolvedValue({ default: base.id, datasets: [base, mod] });
  const child = api.forDataset(mod.id);
  vi.spyOn(api, "forDataset").mockReturnValue(child);
  const original = vi.spyOn(api, "search"), switched = vi.spyOn(child, "search");
  start(api, "#/compare");
  await vi.waitFor(() => expect(root.querySelector(".compare-picker__input")).not.toBeNull());
  const input = root.querySelector<HTMLInputElement>(".compare-picker__input")!;
  const select = root.querySelector<HTMLSelectElement>(".compare-slot-card__dataset")!;
  const list = root.querySelector<HTMLUListElement>(".compare-picker__results")!;
  vi.useFakeTimers();
  input.focus();
  input.value = "blade"; input.dispatchEvent(new Event("input"));
  input.blur(); input.focus();
  await vi.advanceTimersByTimeAsync(219);
  expect(original).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(1);
  expect(original).toHaveBeenCalledOnce();
  expect(list.querySelector(".compare-picker__option")).not.toBeNull();
  expect(escapePicker(input, true)).toBe(false);
  expect(list.hidden).toBe(false);
  expect(escapePicker(input)).toBe(true);
  expect(list.hidden).toBe(true);
  expect(escapePicker(input)).toBe(false);
  select.focus(); input.focus();
  expect(list.hidden).toBe(false);
  expect(original).toHaveBeenCalledOnce();
  expect(escapePicker(input)).toBe(true);
  select.focus(); select.value = mod.id; select.dispatchEvent(new Event("change"));
  expect(input.value).toBe("blade");
  expect(switched).not.toHaveBeenCalled();
  input.focus();
  await vi.advanceTimersByTimeAsync(250);
  expect(switched).toHaveBeenCalledOnce();
  expect(switched.mock.calls[0]?.[0].query).toBe("blade");
  expect(list.querySelector(".compare-picker__option")).not.toBeNull();
});

it("keeps suggestions closed after Escape during a debounce or an in-flight search", async () => {
  const api = new ApiClient({ mode: "fixture" });
  let finish!: () => void;
  const search = vi.spyOn(api, "search").mockImplementation(body => new Promise(resolve => {
    finish = () => resolve(fixtureSearchResponse(body));
  }));
  start(api, "#/compare");
  await vi.waitFor(() => expect(root.querySelector(".compare-picker__input")).not.toBeNull());
  const input = root.querySelector<HTMLInputElement>(".compare-picker__input")!;
  const list = root.querySelector<HTMLUListElement>(".compare-picker__results")!;
  vi.useFakeTimers();
  input.focus();
  input.value = "blade"; input.dispatchEvent(new Event("input"));
  expect(escapePicker(input)).toBe(true);
  await vi.advanceTimersByTimeAsync(250);
  expect(search).not.toHaveBeenCalled();
  expect(list.hidden).toBe(true);
  expect(escapePicker(input)).toBe(false);
  input.blur(); input.focus();
  expect(search).toHaveBeenCalledOnce();
  expect(escapePicker(input)).toBe(true);
  finish();
  await vi.advanceTimersByTimeAsync(0);
  expect(list.hidden).toBe(true);
  input.blur(); input.focus();
  expect(search).toHaveBeenCalledOnce();
  expect(list.hidden).toBe(false);
  expect(list.querySelector(".compare-picker__option")).not.toBeNull();
});

import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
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
const jump = ".same-name-lookup__jump:not([hidden])";

function expectSettled(root: HTMLElement) {
  const message = root.querySelector<HTMLElement>(status)!;
  expect(message.hidden).toBe(true);
  expect(message.textContent).toBe("");
  expect(root.querySelector("dialog")!.textContent).not.toMatch(/已查|同名 \d+ 条|个库待重试|Checked \d|\d+ (?:matches?|to retry)\b/);
}

describe("narrow library reader navigation", () => {
  const url = "/ui/?dataset=eldenring#/entry/er%3Aweapon%3A8?upgrade=9";
  const original = { p10Navigation: 4, reading: { y: 932 } };
  const open = (width = 390) => {
    vi.stubGlobal("innerWidth", width);
    history.replaceState(original, "", url);
    const back = vi.spyOn(history, "back").mockImplementation(() => {});
    const push = vi.spyOn(history, "pushState");
    const request = vi.fn((_body, _signal: AbortSignal) => new Promise(() => {}));
    return { ...mount([base, mod], [base.id], request), request, back, push };
  };
  const visit = (state: unknown) => {
    history.replaceState(state, "", url);
    window.dispatchEvent(new PopStateEvent("popstate", { state }));
  };
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    history.replaceState(null, "", "/ui/");
  });

  it("closes and cancels pending reads on Back, then reopens on Forward without another push", () => {
    const { root, button, request, back, push, controller } = open();
    try {
      const sheet = history.state;
      expect(sheet).toMatchObject({ ...original, lookupFor: { href: location.href, id: root.querySelector("dialog")!.id } });
      expect(push).toHaveBeenCalledTimes(1);
      visit(original);
      expect(root.querySelector("dialog")).toBeNull();
      expect(request.mock.calls[0]![1].aborted).toBe(true);
      expect(document.activeElement).toBe(button);
      expect(back).not.toHaveBeenCalled();
      visit(sheet);
      expect(root.querySelector("dialog[open]")).not.toBeNull();
      expect(root.querySelector(status)?.textContent).toBe("查询中…");
      expect(request).toHaveBeenCalledTimes(2);
      expect(push).toHaveBeenCalledTimes(1);
    } finally { controller.abort(); }
    expect(back).not.toHaveBeenCalled();
  });

  it.each([["zh", 390], ["en", 1440]] as const)("shows the %s no-match state without a summary or empty toolbar", async (locale, width) => {
    vi.stubGlobal("innerWidth", width);
    setLocale(locale, false);
    const { root, controller } = mount([base, mod], [base.id], vi.fn().mockResolvedValue({ total: 0, items: [] }));
    try {
      const message = root.querySelector<HTMLElement>(status)!;
      expect(message.getAttribute("role")).toBe("status");
      expect(message.hidden).toBe(false);
      expect(message.textContent).toBe(locale === "zh" ? "查询中…" : "Checking…");
      const skipped = root.querySelector<HTMLElement>(".same-name-lookup__skipped")!;
      await vi.waitFor(() => expect(skipped.hidden).toBe(false));
      expect(skipped.textContent).toBe(locale === "zh" ? "无同名词条 · 法魂" : "No exact match · Convergence");
      expect(skipped.getAttribute("role")).toBe("status");
      expectSettled(root);
      expect(root.querySelector<HTMLElement>(".same-name-lookup__tools")!.hidden).toBe(true);
      expect(root.querySelector(target)).toBeNull();
      expect(document.activeElement).toBe(root.querySelector(".same-name-lookup__heading button"));
    } finally { controller.abort(); }
  });

  it.each(["cancel", "close", "backdrop"])("consumes just the temporary history item on %s", method => {
    const { root, button, back, controller } = open();
    try {
      const dialog = root.querySelector("dialog")!;
      if (method === "cancel") dialog.dispatchEvent(new Event("cancel", { cancelable: true }));
      if (method === "close") dialog.querySelector("button")!.click();
      if (method === "backdrop") dialog.click();
      expect(root.querySelector("dialog")).toBeNull();
      expect(document.activeElement).toBe(button);
      expect(back).toHaveBeenCalledTimes(1);
      visit(original);
      expect(back).toHaveBeenCalledTimes(1);
    } finally { controller.abort(); }
  });

  it("restores only the originating dialog when the article and the library switch both offer a reader", () => {
    const article = open();
    visit(original);
    const selector = mount([base, mod], [base.id, mod.id], vi.fn().mockResolvedValue({ total: 0, items: [] }));
    try {
      const sheet = history.state;
      visit(original);
      visit(sheet);
      expect(article.root.querySelector("dialog")).toBeNull();
      expect(selector.root.querySelector("dialog[open]")).not.toBeNull();
      expect(article.push).toHaveBeenCalledTimes(2);
    } finally { selector.controller.abort(); article.controller.abort(); }
  });

  it.each([960, 1440])("keeps desktop history untouched at width %i", width => {
    const { root, push, back, controller } = open(width);
    root.querySelector<HTMLButtonElement>("dialog button")!.click();
    controller.abort();
    expect(push).not.toHaveBeenCalled();
    expect(back).not.toHaveBeenCalled();
  });

  it.each(["language", "twice", "direct", "unissued", "marker", "href", "build", "version", "entry", "query",
    "order", "selection", "picker", "disabled", "desktop", "other edition"])(
    "only rebinds an issued sheet to its original article lookup (%s)", change => {
      vi.stubGlobal("innerWidth", 390);
      const address = url.replace("dataset=eldenring", "dataset=eldenring&tag=1&tag=2");
      history.replaceState(original, "", address);
      const push = vi.spyOn(history, "pushState");
      const back = vi.spyOn(history, "back").mockImplementation(() => {});
      const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
      detail.entry = { ...entry };
      const catalog = vi.fn().mockResolvedValue({ total: 0, items: [] });
      const client = () => ({ datasetId: base.id, forDataset: () => ({ datasetId: mod.id, catalog }) }) as unknown as ApiClient;
      const api = client();
      const query = new URLSearchParams("upgrade=9");
      const other = { ...mod, version: "3.0.2/regulation-1" };
      const bind = (owner = api, picker = false, selected = [base.id]) => {
        const life = new AbortController();
        const host = document.createElement("div");
        if (picker) host.className = "entry-switch__reading";
        document.body.append(host);
        const button = addNameLookup(host, detail.entry, owner, [base, other], selected, life.signal, () => ({ detail, query }))!;
        return { host, button, life };
      };
      const previous = bind();
      previous.button.click();
      const sheet = structuredClone(history.state);
      history.replaceState(original, "", address);
      window.dispatchEvent(new PopStateEvent("popstate"));
      previous.life.abort();
      previous.host.remove();
      setLocale("en", false);
      let translated = address.replace("?", "?lang=en&");
      if (change === "twice" || change === "direct") {
        history.replaceState(original, "", translated);
        const english = bind();
        english.life.abort();
        english.host.remove();
        setLocale("zh", false);
        translated = address;
      }
      if (change === "order") translated = translated.replace("tag=1&tag=2", "tag=2&tag=1");
      if (change === "marker") sheet.lookupFor.id += "-fake";
      if (change === "href") sheet.lookupFor.href += "-fake";
      if (change === "build") detail.build_id += "-revision";
      if (change === "version") detail.data_version = "different-version";
      if (change === "other edition") other.version = "3.0.2/regulation-2";
      if (change === "entry") detail.entry.entity_id += "1";
      if (change === "query") query.set("upgrade", "10");
      if (change === "desktop") vi.stubGlobal("innerWidth", 960);
      history.replaceState(original, "", translated);
      const current = bind(change === "unissued" ? client() : api, change === "picker",
        change === "selection" ? [base.id, mod.id] : [base.id]);
      try {
        if (change === "disabled") current.button.disabled = true;
        history.replaceState(change === "direct" ? original : sheet, "", translated);
        const replace = vi.spyOn(history, "replaceState");
        window.dispatchEvent(new PopStateEvent("popstate"));
        const dialog = current.host.querySelector<HTMLDialogElement>("dialog[open]");
        expect(push).toHaveBeenCalledOnce();
        expect(back).not.toHaveBeenCalled();
        if (change === "language" || change === "twice") {
          expect(dialog).toBeTruthy();
          expect(catalog).toHaveBeenCalledTimes(2);
          expect(history.state).toEqual({ ...original, lookupFor: { href: location.href, id: dialog!.id } });
          const rebound = history.state;
          dialog!.querySelector("button")!.click();
          expect(back).toHaveBeenCalledOnce();
          expect(document.activeElement).toBe(current.button);
          history.replaceState(original, "", translated);
          window.dispatchEvent(new PopStateEvent("popstate"));
          history.replaceState(rebound, "", translated);
          window.dispatchEvent(new PopStateEvent("popstate"));
          expect(current.host.querySelector("dialog[open]")).toBe(dialog);
          expect(push).toHaveBeenCalledOnce();
          expect(back).toHaveBeenCalledOnce();
        } else {
          expect(dialog).toBeNull();
          expect(catalog).toHaveBeenCalledOnce();
          expect(replace).not.toHaveBeenCalled();
        }
      } finally { current.life.abort(); }
    },
  );

  it("does not go back after a language or article change", () => {
    const { root, back, controller } = open();
    history.replaceState(history.state, "", "/ui/?lang=en#/entry/er%3Aweapon%3A8");
    root.querySelector<HTMLButtonElement>("dialog button")!.click();
    controller.abort();
    expect(back).not.toHaveBeenCalled();
  });
});

it("limits a ten-library search to three requests, jumps to early hits and drops queued work on close", async () => {
  const requests: { resolve: (data: unknown) => void; signal: AbortSignal }[] = [];
  const query = vi.fn((_body, signal: AbortSignal) => new Promise(resolve => requests.push({ resolve, signal })));
  const { root, button, controller } = mount([base, ...extra(9)], [base.id], query);
  expect(requests).toHaveLength(3);
  requests[1]!.resolve({ items: [item(1)], total: 1 });
  await vi.waitFor(() => expect(requests).toHaveLength(4));
  expect(root.querySelector(status)?.textContent).toBe("查询中…");
  const hit = root.querySelector<HTMLAnchorElement>(target)!;
  const early = root.querySelector<HTMLButtonElement>(jump)!;
  expect(early.textContent).toBe("资料库 1");
  early.click();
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
  const { root, forDataset } = mount([base, ...extra(3), unavailable], [base.id], query);
  await vi.waitFor(() => expect(root.querySelector(target)).toBeTruthy());
  expectSettled(root);
  expect(forDataset.mock.calls.flat()).toEqual(["mod-0", "mod-1", "mod-2"]);
  expect(root.querySelectorAll(group + ":not([hidden])")).toHaveLength(2);
  expect(root.querySelector(jump)?.textContent).toBe("资料库 2");
  expect(new URL(root.querySelector<HTMLAnchorElement>(target)!.href).searchParams.get("dataset")).toBe("mod-2");
  const skipped = root.querySelector<HTMLElement>(".same-name-lookup__skipped")!;
  const toggle = root.querySelector<HTMLButtonElement>(".same-name-lookup__toggle")!;
  expect(skipped.hidden).toBe(true);
  expect(toggle.textContent).toBe("其他资料库");
  expect(toggle.getAttribute("aria-expanded")).toBe("false");
  toggle.click();
  expect(skipped.hidden).toBe(false);
  expect(skipped.textContent).toContain("无同名词条 · 资料库 0");
  expect(skipped.textContent).toContain("暂不可用 · 不可用");
  expect(toggle.textContent).toBe("只看命中");
  expect(toggle.getAttribute("aria-expanded")).toBe("true");
  toggle.click();
  expect(skipped.hidden).toBe(true);
  const retry = root.querySelector<HTMLButtonElement>(".same-name-lookup__failures button")!;
  expect(retry.getAttribute("aria-label")).toBe("重试 · 资料库 1");
  expect(retry.parentElement!.getAttribute("aria-live")).toBe("polite");
  expect(retry.closest(group)?.querySelector("h3 small")).toBeNull();
  retry.click();
  expect(retry.getAttribute("aria-disabled")).toBe("true");
  expect(retry.closest(group)?.getAttribute("aria-busy")).toBe("true");
  expect(root.querySelector(status)?.textContent).toBe("查询中…");
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(2));
  expect(query).toHaveBeenCalledTimes(4);
  expect(forDataset).toHaveBeenLastCalledWith("mod-1");
  expectSettled(root);
  expect(root.querySelectorAll(".same-name-lookup__failures button")).toHaveLength(0);
});

it("appends a verified second page past 100 and focuses the first new entry", async () => {
  const metadata = { build_id: "build-1", dataset_id: mod.id, total: 102, limit: 100 };
  const query = vi.fn().mockResolvedValueOnce({ ...metadata, offset: 0, items: Array.from({ length: 100 }, (_, i) => item(i)) })
    .mockResolvedValueOnce({ ...metadata, offset: 100, items: [item(100), item(101)] });
  const { root } = mount([base, mod], [base.id], query);
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(100));
  const more = root.querySelector<HTMLButtonElement>(action)!;
  expect(more.parentElement!.textContent).toBe("加载更多");
  expect(more.getAttribute("aria-label")).toBe("加载更多 · 法魂");
  more.focus();
  more.click();
  more.click();
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(102));
  expect(query).toHaveBeenCalledTimes(2);
  expect(query.mock.calls[1]?.[0]).toEqual({ exact_names: ["月隐", "Moonveil"], limit: 100, offset: 100 });
  expect(document.activeElement).toBe(root.querySelectorAll(target)[100]);
  expect(root.querySelector(action)).toBeNull();
  expect(root.querySelectorAll<HTMLAnchorElement>(target)[101]!.hash).toBe("#/entry/er%3Aweapon%3A101");
  expectSettled(root);
});

it("appends a late page without taking focus from a reader who moved back to the first match", async () => {
  const page = { build_id: "edition", total: 2 };
  let finish!: () => void;
  const query = vi.fn().mockResolvedValueOnce({ ...page, items: [item(1)] })
    .mockImplementationOnce(() => new Promise(resolve => {
      finish = () => resolve({ ...page, items: [item(2)], offset: 1 });
    }));
  const { root } = mount([base, { ...mod, version: "3.0.2" }], [base.id], query);
  await vi.waitFor(() => expect(root.querySelector(action)).toBeTruthy());
  expect(root.querySelector(group + " h3 small")?.textContent).toBe("3.0.2");
  const more = root.querySelector<HTMLButtonElement>(action)!;
  more.focus();
  more.click();
  expect(more.textContent).toBe("查询中…");
  const first = root.querySelector<HTMLAnchorElement>(target)!;
  first.focus();
  finish();
  await vi.waitFor(() => expect(root.querySelectorAll(target)).toHaveLength(2));
  expectSettled(root);
  expect(document.activeElement).toBe(first);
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
  const footer = root.querySelector(action)!.parentElement!;
  expect(footer.getAttribute("aria-live")).toBe("polite");
  expect(footer.textContent).toContain("版本或分页不一致，未追加。");
  expect(root.querySelectorAll(target)).toHaveLength(1);
  expect(root.querySelector<HTMLAnchorElement>(target)?.hash).toContain("weapon%3A1");
  root.querySelector<HTMLButtonElement>(action)!.click();
  await vi.waitFor(() => expect(root.querySelector<HTMLAnchorElement>(target)?.hash).toContain("weapon%3A3"));
  expect(query.mock.calls[2]?.[0].offset).toBeUndefined();
  expect(root.querySelectorAll(target)).toHaveLength(1);
  expect(root.querySelector(action)).toBeNull();
  expectSettled(root);
});

describe("bilingual name lookup", () => {
  it("identifies a names-only catalog, preserving the entry link without stale hints or comparison", async () => {
    const catalog: DatasetChoice = { id: "golden-age-guide", label: "黄金时代", available: true, scope: "excerpt",
      capabilities: { catalog_names_only: true }, mod_collection: { items: 1, illustrated: 0, with_facts: 1 } };
    const query = vi.fn().mockResolvedValue({ total: 1, items: [
      { ...item(2), disambiguation_hint: "过期说明" },
    ] });
    const { root } = mount([base, catalog], [base.id], query);
    await vi.waitFor(() => expect(root.querySelector(target)).toBeTruthy());
    expect(root.querySelector(group + " h3")?.textContent).toContain("仅名称与分类");
    expect(root.querySelector(group)?.textContent).not.toMatch(/过期说明|并排对比/);
    const link = new URL(root.querySelector<HTMLAnchorElement>(target)!.href);
    expect(link.searchParams.get("dataset")).toBe(catalog.id);
    expect(link.hash).toBe("#/entry/er%3Aweapon%3A2");
  });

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
    expect(root.textContent).toContain("Could not check");
    expectSettled(root);
    expect(forDataset).toHaveBeenCalledExactlyOnceWith(mod.id);
    root.querySelector<HTMLButtonElement>(".same-name-lookup__body button")!.click();
    await vi.waitFor(() => expect(root.querySelectorAll("dialog a")).toHaveLength(1));
    expectSettled(root);
    expect(forDataset.mock.calls.flat()).toEqual([mod.id, mod.id]);
    expect(root.querySelector(jump)?.textContent).toBe("Convergence");
    expect(root.querySelector(".same-name-lookup__toggle")?.textContent).toBe("Other datasets");
    expect(root.querySelector(".same-name-lookup__failures button")).toBeNull();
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

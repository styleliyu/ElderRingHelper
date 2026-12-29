import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "../api/client";
import { setLocale } from "../i18n";
import { SavedLibrary } from "../saved";
import { mountMultiSearchPage } from "./multi";
import { createResultIndex } from "./multi-index";
import { createGroup, groupStatus, node } from "./multi-results";
import { groupOverview } from "./multi-switcher";

function choose(select: HTMLSelectElement, value: string) {
  select.focus();
  select.value = value;
  expect(select.value).toBe(value);
  select.dispatchEvent(new Event("change", { bubbles: true }));
}

function setup() {
  const panels = node("div", "multi-groups");
  const statuses = ["ready", "ready", "loading", "error", "stale", "unavailable", "skipped", "missing-icons", "ready", "ready"];
  const groups = statuses.map((status, i) => {
    const id = "source-" + (i + 1);
    const choice = { id, label: "库" + (i + 1), label_en: "Library " + (i + 1), available: status !== "unavailable" };
    const total = [0, 1, 5, 0, 2, 0, 0, 0, 1, 2][i]!;
    const group = { ...createGroup(choice, vi.fn(), vi.fn()), total };
    groupStatus(group, status, String(total));
    if (total) {
      const list = node("ul", "catalog-results");
      for (let index = 0; index < total; index++) {
        const link = node("a", "result-link", "entry " + index);
        link.href = "#entry";
        list.append(link);
      }
      group.body.append(list);
    }
    group.section.scrollIntoView = vi.fn();
    panels.append(group.section);
    return group;
  });
  const show = vi.fn((id: string) => { index.update(id); });
  const index = createResultIndex(groups, show, groupOverview(panels, groups, show));
  document.body.append(index.jump, panels);
  index.update();
  const fold = (n: number) => groups[n - 1]!.title.querySelector<HTMLButtonElement>(".multi-fold")!;
  const targets = () => [...index.jump.querySelectorAll("optgroup option")].map(option => option.getAttribute("value"));
  return { index, groups, panels, show, targets, fold };
}

afterEach(() => {
  document.body.replaceChildren();
  setLocale("zh", false);
  vi.restoreAllMocks();
});

describe("jumping to groups and folding completed libraries", () => {
  it("indexes only confirmed positive results and keeps the overview on a jump", () => {
    const { index, groups, panels, show, targets } = setup();
    expect(targets()).toEqual(["source-2", "source-9", "source-10"]);
    expect(index.jump.getAttribute("aria-label")).toBe("定位到有结果的资料库");
    expect([...index.jump.querySelectorAll("optgroup option")].map(option => option.textContent)).toEqual(["库2", "库9", "库10"]);
    expect(panels.querySelector<HTMLButtonElement>("#multi-empty-source-1")?.hidden).toBe(false);
    expect(groups[3]!.section.hidden).toBe(false);
    expect(groups[5]!.section.hidden).toBe(false);
    choose(index.jump, "source-10");
    expect(show).not.toHaveBeenCalled();
    expect(index.jump.value).toBe("");
    expect(groups[1]!.section.hidden).toBe(false);
    expect(document.activeElement).toBe(groups[9]!.title);
    expect(groups[9]!.section.scrollIntoView).toHaveBeenCalledWith({ block: "start", behavior: "instant" });
  });

  it("removes folded cards from the compact grid and jumps back to the exact rendered content", () => {
    const { index, groups, panels, fold } = setup();
    const last = groups[9]!;
    const link = last.body.querySelector<HTMLAnchorElement>("a")!;
    link.focus();
    const control = fold(10);
    expect(control.getAttribute("aria-controls")).toBe(last.body.id);
    expect(panels.dataset.columns).toBe("4");
    control.click();
    expect(last.body.hidden).toBe(true);
    expect(control.getAttribute("aria-expanded")).toBe("false");
    expect(document.activeElement).toBe(control);
    expect(last.section.dataset.cards).toBeUndefined();
    expect(panels.dataset.columns).toBe("2");
    expect(index.jump.querySelector('[value="source-10"]')?.textContent).toBe("库10 · 已收起");
    choose(index.jump, "source-10");
    expect(last.body.hidden).toBe(false);
    expect(control.getAttribute("aria-expanded")).toBe("true");
    expect(last.body.querySelector("a")).toBe(link);
    expect(panels.dataset.columns).toBe("4");
  });

  it("keeps a selected library open, including explicitly selected empty and failed sources", () => {
    const { index, groups, show, fold } = setup();
    fold(9).click();
    fold(10).click();
    index.update("source-1");
    expect(groups[0]!.section.hidden).toBe(false);
    expect(fold(1)).toBeNull();
    index.update("source-4");
    expect(groups[3]!.section.hidden).toBe(false);
    expect(fold(4)).toBeNull();
    choose(index.jump, "source-10");
    expect(show).toHaveBeenCalledExactlyOnceWith("source-10");
    expect(groups[9]!.body.hidden).toBe(false);
    expect(fold(10)).toBeNull();
    index.update();
    expect(fold(10).getAttribute("aria-expanded")).toBe("true");
    expect(fold(9).getAttribute("aria-expanded")).toBe("false");
  });

  it("supports expanding every library, refreshing one, and resetting for a fresh search", () => {
    setLocale("en", false);
    const { index, groups, fold, targets } = setup();
    for (const n of [2, 9, 10]) fold(n).click();
    expect(index.jump.disabled).toBe(false);
    expect(index.jump.title).toBe("Jump to a dataset with results");
    expect(index.jump.querySelector('[value=":expand"]')?.textContent).toBe("Expand all");
    expect(index.jump.querySelector('[value="source-10"]')?.textContent).toBe("Library 10 · Collapsed");
    choose(index.jump, ":expand");
    expect(document.activeElement).toBe(index.jump);
    expect(groups.every(g => !g.body.hidden)).toBe(true);
    expect(index.jump.querySelector('[value="source-10"]')?.textContent).toBe("Library 10");
    expect(index.jump.querySelector('[value=":expand"]')).toBeNull();
    fold(2).click();
    groupStatus(groups[1]!, "loading", "…");
    index.update();
    expect(groups[1]!.body.hidden).toBe(false);
    expect(targets()).toEqual(["source-9", "source-10"]);
    groupStatus(groups[1]!, "ready", "1");
    index.update();
    expect(targets()).toEqual(["source-2", "source-9", "source-10"]);
    fold(10).click();
    index.reset();
    index.update();
    expect(groups[9]!.body.hidden).toBe(false);
    expect(fold(10).getAttribute("aria-label")).toContain("Collapse");
    groups.forEach(g => groupStatus(g, "error", "Failed"));
    index.update();
    expect(index.jump.disabled).toBe(true);
    expect(index.jump.getAttribute("aria-label")).toBe("No results to jump to");
    expect(targets()).toHaveLength(0);
  });

  it("aligns a hit after the empty-source banner is removed and ignores superseded jumps", async () => {
    const host = node("main", "");
    document.body.append(host);
    const api = { forDataset: (datasetId: string) => ({
      datasetId,
      catalog: async () => ({
        offset: 0, limit: 6, facets: {}, total: datasetId === "empty" ? 0 : 1,
        items: datasetId === "empty" ? [] : [{ id: "weapon:1", name: "剑", type: "weapon" }],
      }),
    }) } as unknown as ApiClient;
    const dispose = mountMultiSearchPage(host, {
      api, choices: ["empty", "hit"].map(id => ({ id, label: id, available: true })),
      query: new URLSearchParams("show=empty"), navigate: vi.fn(), replaceNavigate: vi.fn(),
      currentUrl: () => location.href, library: new SavedLibrary(), resultActions: () => () => node("button", ""),
      entryHref: (_id, entity) => "#/entry/" + entity, readPosition: () => null, writePosition: vi.fn(),
    });
    try {
      await new Promise(resolve => window.setTimeout(resolve, 0));
      const jump = host.querySelector<HTMLSelectElement>("#multi-jump")!;
      const summary = host.querySelector<HTMLElement>(".multi-summary")!;
      const section = host.querySelector<HTMLElement>("#dataset-results-hit")!;
      const aligned: string[] = [];
      section.scrollIntoView = () => { aligned.push(summary.textContent ?? ""); };
      expect(summary.textContent).toContain("本库没有匹配项");
      choose(jump, "hit");
      await Promise.resolve();
      expect(aligned).toEqual([""]);
      expect(document.activeElement).toBe(section.querySelector("h3"));
      choose(host.querySelector<HTMLSelectElement>("#multi-source")!, "empty");
      await Promise.resolve();
      expect(summary.textContent).toContain("本库没有匹配项");
      choose(jump, "hit");
      jump.focus();
      await Promise.resolve();
      expect(aligned).toEqual([""]);
      expect(document.activeElement).toBe(jump);
    } finally {
      dispose();
    }
  });

  it("preserves pagination, the active source picker and request count in the mounted page", async () => {
    const host = node("main", "");
    document.body.append(host);
    const catalog = vi.fn(async ({ offset, limit }: { offset: number; limit: number }) => ({
      offset, limit, total: 12, facets: {}, items: [{ id: "weapon:" + offset, name: "剑", type: "weapon" }],
    }));
    const api = { forDataset: (datasetId: string) => ({ datasetId, catalog }) } as unknown as ApiClient;
    const navigate = vi.fn();
    const dispose = mountMultiSearchPage(host, {
      api, choices: ["one", "two"].map(id => ({ id, label: id, available: true })),
      query: new URLSearchParams("page.two=2"), navigate, replaceNavigate: vi.fn(),
      currentUrl: () => location.href, library: new SavedLibrary(), resultActions: () => () => node("button", ""),
      entryHref: (_id, entity) => "#/entry/" + entity, readPosition: () => null, writePosition: vi.fn(),
    });
    const settle = () => new Promise(resolve => window.setTimeout(resolve, 0));
    try {
      await settle();
      const jump = host.querySelector<HTMLSelectElement>("#multi-jump")!;
      const picker = host.querySelector<HTMLSelectElement>("#multi-source")!;
      expect(picker.closest(".multi-bar")).toBe(jump.parentElement);
      host.querySelector<HTMLButtonElement>("#dataset-fold-two")!.click();
      choose(jump, "two");
      await settle();
      expect(picker.value).toBe("");
      expect(navigate).not.toHaveBeenCalled();
      expect(host.querySelector<HTMLElement>("#dataset-body-two .result-link")?.dataset.entityId).toBe("weapon:6");
      choose(picker, "one");
      await settle();
      choose(jump, "two");
      await settle();
      expect(navigate).toHaveBeenLastCalledWith("#/search?show=two&page.two=2");
      expect(picker.value).toBe("two");
      expect(host.querySelector("#dataset-fold-two")).toBeNull();
      expect(catalog).toHaveBeenCalledTimes(2);
    } finally {
      dispose();
    }
  });
});

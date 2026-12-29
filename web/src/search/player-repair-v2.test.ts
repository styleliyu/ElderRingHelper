import { beforeEach, describe, expect, it, vi } from "vitest";
import type { CatalogResponse } from "./catalog";
import { resetModDiffSessionState } from "./filters";
import { mountSearchPage } from "./page";

function weaponResponse(): CatalogResponse {
  return {
    total: 2,
    offset: 0,
    limit: 30,
    type_unfiltered_total: 10,
    mod_diff_applicable: true,
    items: [
      { id: "er:weapon:1", name: "新增剑", type: "weapon", dlc: null, mod_diff: "added" },
      { id: "er:weapon:2", name: "改动斧", type: "weapon", dlc: null, mod_diff: "modified" },
    ],
    facets: {
      mod_diff: [
        { value: "added", count: 1 },
        { value: "modified", count: 1 },
        { value: "unchanged", count: 8 },
      ],
    },
  };
}

function mechanicNoDiffResponse(): CatalogResponse {
  return {
    total: 2,
    offset: 0,
    limit: 30,
    type_unfiltered_total: 2,
    mod_diff_applicable: false,
    items: [
      { id: "er:mechanic:m1", name: "百相化身系统", type: "mechanic", dlc: 0 },
      { id: "er:mechanic:m2", name: "弹刀系统", type: "mechanic", dlc: 0 },
    ],
    facets: {
      mod_diff: [],
    },
  };
}

function mechanicNoDiffEmptyWhenFiltered(): CatalogResponse {
  return {
    total: 0,
    offset: 0,
    limit: 30,
    type_unfiltered_total: 2,
    mod_diff_applicable: false,
    items: [],
    facets: {
      mod_diff: [],
    },
  };
}

function flush(): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, 10));
}

describe("player repair v2 cross-category mod_diff and empty states", () => {
  beforeEach(() => {
    resetModDiffSessionState();
    window.sessionStorage.clear();
  });

  it("suspends mod_diff when switching to a category without diff data and restores it on weapons", async () => {
    const requests: Record<string, unknown>[] = [];
    const pushed: string[] = [];
    const replaced: string[] = [];

    const catalog = vi.fn(async (body: Record<string, unknown>) => {
      requests.push(body);
      const types = (body.types as string[] | undefined) ?? [];
      if (types.includes("mechanic")) {
        return body.mod_diff && body.mod_diff !== "all"
          ? mechanicNoDiffEmptyWhenFiltered()
          : mechanicNoDiffResponse();
      }
      return weaponResponse();
    });

    const host = document.createElement("div");
    const dispose = mountSearchPage(host, {
      api: {
        datasetId: "the-hollow-throne",
        search: vi.fn(),
        catalog: catalog as never,
      },
      query: new URLSearchParams("type=weapon&type=shield&type=ammo&category=weapons&mod_diff=changed"),
      navigate: hash => pushed.push(hash),
      replaceNavigate: hash => replaced.push(hash),
      currentUrl: () => "http://127.0.0.1/#",
    });

    await flush();
    expect(requests.at(-1)?.mod_diff).toBe("changed");

    // Switch to mechanics (which has no mod_diff data in this fixture)
    const mechRadio = host.querySelector<HTMLInputElement>('input[name="category"][value="mechanics"]')!;
    mechRadio.checked = true;
    mechRadio.dispatchEvent(new Event("change", { bubbles: true }));
    await flush();
    await flush();

    // Should auto-suspend mod_diff, use replaceNavigate to strip mod_diff, show notice, and display the 2 mechanics
    const lastReq = requests.at(-1)!;
    expect(lastReq.types).toEqual(["mechanic"]);
    expect(lastReq.mod_diff).toBeUndefined();
    expect(replaced.some(h => h.includes("type=mechanic") && !h.includes("mod_diff="))).toBe(true);
    const modDiffSelect = host.querySelector<HTMLSelectElement>('select[name="mod_diff"]')!;
    expect(modDiffSelect.disabled).toBe(true);
    expect(modDiffSelect.value).toBe("all");
    expect(host.querySelector(".filter-notice")?.textContent).toContain("暂时停用差异筛选");
    expect(host.textContent).toContain("百相化身系统");

    // Switch back to weapons -> should automatically restore mod_diff=changed on the first request
    const wepRadio = host.querySelector<HTMLInputElement>('input[name="category"][value="weapons"]')!;
    wepRadio.checked = true;
    wepRadio.dispatchEvent(new Event("change", { bubbles: true }));
    await flush();

    expect(modDiffSelect.disabled).toBe(false);
    expect(modDiffSelect.value).toBe("changed");
    expect(requests.at(-1)?.mod_diff).toBe("changed");
    expect(pushed.at(-1)).toContain("mod_diff=changed");
    dispose();
  });

  it("handles direct legacy links (?type=mechanic&mod_diff=changed) and restores after page reload", async () => {
    const requests: Record<string, unknown>[] = [];
    const replaced: string[] = [];

    const catalog = vi.fn(async (body: Record<string, unknown>) => {
      requests.push(body);
      const types = (body.types as string[] | undefined) ?? [];
      if (types.includes("mechanic")) {
        return body.mod_diff ? mechanicNoDiffEmptyWhenFiltered() : mechanicNoDiffResponse();
      }
      return weaponResponse();
    });

    const host = document.createElement("div");
    const dispose1 = mountSearchPage(host, {
      api: { datasetId: "the-hollow-throne", search: vi.fn(), catalog: catalog as never },
      query: new URLSearchParams("type=mechanic&mod_diff=changed"),
      navigate: vi.fn(),
      replaceNavigate: hash => replaced.push(hash),
      currentUrl: () => "http://127.0.0.1/#",
    });

    await flush();
    await flush();
    expect(replaced.at(-1)).not.toContain("mod_diff=");
    expect(host.textContent).toContain("百相化身系统");
    dispose1();

    // Simulate reload on the cleaned mechanic URL: switching to weapons should still restore mod_diff=changed from sessionStorage
    const host2 = document.createElement("div");
    const dispose2 = mountSearchPage(host2, {
      api: { datasetId: "the-hollow-throne", search: vi.fn(), catalog: catalog as never },
      query: new URLSearchParams("type=mechanic&category=mechanics"),
      navigate: vi.fn(),
      replaceNavigate: vi.fn(),
      currentUrl: () => "http://127.0.0.1/#",
    });
    await flush();

    const wepRadio = host2.querySelector<HTMLInputElement>('input[name="category"][value="weapons"]')!;
    wepRadio.checked = true;
    wepRadio.dispatchEvent(new Event("change", { bubbles: true }));
    await flush();

    expect(requests.at(-1)?.mod_diff).toBe("changed");
    dispose2();
  });

  it("preserves filtering on mixed mod_diff categories and renders distinct empty states with clear-filters button", async () => {
    const requests: Record<string, unknown>[] = [];
    const catalog = vi.fn(async (body: Record<string, unknown>) => {
      requests.push(body);
      const types = (body.types as string[] | undefined) ?? [];
      if (types.includes("mechanic") && body.mod_diff === "unchanged") {
        // Mixed category: has added/modified mechanics, so mod_diff_applicable=true, but unchanged yields 0
        return {
          total: 0,
          offset: 0,
          limit: 30,
          type_unfiltered_total: 13,
          mod_diff_applicable: true,
          items: [],
          facets: { mod_diff: [{ value: "added", count: 7 }, { value: "modified", count: 6 }] },
        } satisfies CatalogResponse;
      }
      if (types.includes("mechanic") && !body.mod_diff) {
        return {
          total: 0,
          offset: 0,
          limit: 30,
          type_unfiltered_total: 0,
          mod_diff_applicable: false,
          items: [],
          facets: {},
        } satisfies CatalogResponse;
      }
      return weaponResponse();
    });

    // 1. Filter intersection empty (type_unfiltered_total > 0) -> shows clear filters button
    const host1 = document.createElement("div");
    const dispose1 = mountSearchPage(host1, {
      api: { datasetId: "the-hollow-throne", search: vi.fn(), catalog: catalog as never },
      query: new URLSearchParams("type=mechanic&category=mechanics&mod_diff=unchanged"),
      navigate: vi.fn(),
      replaceNavigate: vi.fn(),
      currentUrl: () => "http://127.0.0.1/#",
    });
    await flush();
    expect(host1.textContent).toContain("没有符合条件的词条");
    expect(host1.querySelector(".state-panel--empty p")?.textContent).toBe("试试减少筛选条件。");
    const clearBtn = host1.querySelector<HTMLButtonElement>('[data-action="clear-empty-filters"]');
    expect(clearBtn).not.toBeNull();
    clearBtn!.click();
    await flush();
    expect(requests.at(-1)?.mod_diff).toBeUndefined();
    dispose1();

    // 2. Content gap empty (type_unfiltered_total === 0) -> shows explicit "暂未收录机制" without fake filter button
    const host2 = document.createElement("div");
    const dispose2 = mountSearchPage(host2, {
      api: { datasetId: "eldenring", search: vi.fn(), catalog: catalog as never },
      query: new URLSearchParams("type=mechanic&category=mechanics"),
      navigate: vi.fn(),
      replaceNavigate: vi.fn(),
      currentUrl: () => "http://127.0.0.1/#",
    });
    await flush();
    expect(host2.textContent).toContain("本资料库暂未收录机制");
    expect(host2.querySelector(".state-panel--empty p")).toBeNull();
    expect(host2.querySelector('[data-action="browse-all-entries"]')).not.toBeNull();
    expect(host2.querySelector('[data-action="clear-empty-filters"]')).toBeNull();
    dispose2();
  });
});

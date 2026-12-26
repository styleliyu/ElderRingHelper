import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { createApp } from "../app";
import { setLocale } from "../i18n";
import { SavedLibrary, renderSavedPage } from "../saved";
import { mountSearchPage } from "./page";
import type { CatalogResponse } from "./catalog";

afterEach(() => {
  window.localStorage.clear();
  setLocale("zh", false);
  window.history.replaceState(null, "", "/ui/#/search");
});

describe("Batch C: dataset-driven scope capabilities, 390px visible notice & stale saved entries", () => {
  it("renders scope selector for a non-'eldenring' dataset when backend declares content_scope supported", async () => {
    const catalog = vi.fn().mockResolvedValue({
      total: 1,
      offset: 0,
      limit: 30,
      items: [{ id: "er:weapon:200", name: "幽影大剑", type: "weapon", dlc: 1 }],
      facets: {},
      requested_scope: "dlc",
      effective_scope: "dlc",
      scope_adjusted: false,
      scope_adjusted_reason: null,
      scope_capability: {
        supported: true,
        status: "supported",
        supported_scopes: ["all", "base", "dlc"],
        coverage_ratio: 1.0,
        reason: null,
      },
    } satisfies CatalogResponse);

    const container = document.createElement("div");
    document.body.append(container);
    const dispose = mountSearchPage(container, {
      api: { datasetId: "synth-scoped-mod", search: vi.fn(), catalog },
      query: new URLSearchParams("scope=dlc&type=weapon"),
      navigate: vi.fn(),
      replaceNavigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=synth-scoped-mod#/search?scope=dlc&type=weapon",
      scopeCapability: {
        supported: true,
        status: "supported",
        supported_scopes: ["all", "base", "dlc"],
        coverage_ratio: 1.0,
        reason: null,
      },
    });
    try {
      await vi.waitFor(() => expect(catalog).toHaveBeenCalled());
      const scopeSelect = container.querySelector<HTMLSelectElement>("[name=content_scope]");
      expect(scopeSelect).not.toBeNull();
      expect(scopeSelect!.value).toBe("dlc");
      // Must send requested scope=dlc instead of hardcoding 'all' for non-eldenring!
      expect(catalog.mock.calls[0]?.[0]).toMatchObject({ scope: "dlc" });
      expect(container.querySelector(".scope-adjustment-banner")).toBeNull();
    } finally {
      dispose();
      container.remove();
    }
  });

  it("restores scope selector on cold deep-link to a non-'eldenring' dataset once backend confirms support", async () => {
    const catalog = vi.fn().mockResolvedValue({
      total: 1,
      offset: 0,
      limit: 30,
      items: [{ id: "er:weapon:200", name: "幽影大剑", type: "weapon", dlc: 1 }],
      facets: {},
      requested_scope: "dlc",
      effective_scope: "dlc",
      scope_adjusted: false,
      scope_adjusted_reason: null,
      scope_capability: {
        supported: true,
        status: "supported",
        supported_scopes: ["all", "base", "dlc"],
        coverage_ratio: 1.0,
        reason: null,
      },
    } satisfies CatalogResponse);

    const container = document.createElement("div");
    document.body.append(container);
    // Note: scopeCapability NOT passed upfront (simulates cold reload before /v1/datasets resolves)
    const dispose = mountSearchPage(container, {
      api: { datasetId: "synth-scoped-mod", search: vi.fn(), catalog },
      query: new URLSearchParams("scope=dlc&type=weapon"),
      navigate: vi.fn(),
      replaceNavigate: vi.fn(),
      currentUrl: () => "http://localhost/ui/?dataset=synth-scoped-mod#/search?scope=dlc&type=weapon",
    });
    try {
      await vi.waitFor(() => expect(container.querySelector("[name=content_scope]")).not.toBeNull());
      expect(catalog.mock.calls[0]?.[0]).toMatchObject({ scope: "dlc" });
      expect(container.querySelector<HTMLSelectElement>("[name=content_scope]")!.value).toBe("dlc");
      expect(container.querySelector(".scope-adjustment-banner")).toBeNull();
    } finally {
      dispose();
      container.remove();
    }
  });

  it("shows scope fallback notice OUTSIDE the collapsible filter drawer (visible at 390px) in both zh and en", async () => {
    for (const locale of ["zh", "en"] as const) {
      setLocale(locale, false);
      const catalog = vi.fn().mockResolvedValue({
        total: 2,
        offset: 0,
        limit: 30,
        items: [{ id: "er:weapon:100", name: "长剑", type: "weapon", dlc: null }],
        facets: {},
        requested_scope: "dlc",
        effective_scope: "all",
        scope_adjusted: true,
        scope_adjusted_reason: "insufficient_scope_coverage",
        scope_capability: {
          supported: false,
          status: "unsupported",
          supported_scopes: ["all"],
          coverage_ratio: 0.005,
          reason: "insufficient_scope_coverage",
        },
      } satisfies CatalogResponse);

      const container = document.createElement("div");
      document.body.append(container);
      const dispose = mountSearchPage(container, {
        api: { datasetId: "the-hollow-throne", search: vi.fn(), catalog },
        query: new URLSearchParams("scope=dlc&category=weapons"),
        navigate: vi.fn(),
        replaceNavigate: vi.fn(),
        currentUrl: () => "http://localhost/ui/?dataset=the-hollow-throne#/search?scope=dlc&category=weapons",
        scopeCapability: {
          supported: false,
          status: "unsupported",
          supported_scopes: ["all"],
          coverage_ratio: 0.005,
          reason: "insufficient_scope_coverage",
        },
      });
      try {
        await vi.waitFor(() => expect(catalog).toHaveBeenCalled());
        // Scope selector must be hidden when unsupported
        expect(container.querySelector("[name=content_scope]")).toBeNull();
        // Notice must live OUTSIDE .search-filters so 390px mobile sees it without opening the drawer!
        const banner = container.querySelector<HTMLElement>(".scope-adjustment-banner");
        expect(banner).not.toBeNull();
        expect(banner!.hidden).toBe(false);
        expect(banner!.closest(".search-filters")).toBeNull();
        if (locale === "zh") {
          expect(banner!.textContent).toContain("本体");
          expect(banner!.textContent).toContain("全部");
        } else {
          expect(banner!.textContent).toContain("base game and DLC");
          expect(banner!.textContent).toContain("all content");
        }
      } finally {
        dispose();
        container.remove();
      }
    }
  });

  it("preserves scope when switching into another scope-capable dataset via /v1/datasets", async () => {
    window.history.replaceState(null, "", "/ui/#/search?scope=dlc&type=weapon");
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({
      default: "eldenring",
      datasets: [
        {
          id: "eldenring",
          label: "游戏原版",
          available: true,
          capabilities: {
            content_scope: { supported: true, status: "supported", supported_scopes: ["all", "base", "dlc"] },
          },
        },
        {
          id: "synth-scoped-mod",
          label: "支持范围的 Mod",
          available: true,
          capabilities: {
            content_scope: { supported: true, status: "supported", supported_scopes: ["all", "base", "dlc"] },
          },
        },
      ],
    });
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      await vi.waitFor(() => expect(root.querySelector<HTMLSelectElement>("[aria-label='选择资料集']")).not.toBeNull());
      const selector = root.querySelector<HTMLSelectElement>("[aria-label='选择资料集']")!;
      selector.value = "synth-scoped-mod";
      selector.dispatchEvent(new Event("change", { bubbles: true }));
      expect(window.location.search).toBe("?dataset=synth-scoped-mod");
      expect(window.location.hash).toContain("scope=dlc");
      expect(root.querySelector("[name=content_scope]")).not.toBeNull();
    } finally {
      dispose();
      root.remove();
    }
  });

  it("marks removed/unavailable saved entries with an explainable status and disables compare", async () => {
    const library = new SavedLibrary();
    library.set("the-hollow-throne", { kind: "entry", id: "er:goods:8147", label: "[ERROR]“银色泪滴”阿史米", entryType: "item" }, true);
    library.set("the-hollow-throne", { kind: "entry", id: "er:weapon:9080000", label: "蛇骨刀", entryType: "weapon" }, true);

    const api = {
      entrySummaries: vi.fn().mockResolvedValue(
        new Map([
          [
            "er:weapon:9080000",
            { entity_id: "er:weapon:9080000", entity_type: "weapon", name_zh: "蛇骨刀", image: null },
          ],
        ]),
      ),
      entrySummariesWithMissing: vi.fn().mockResolvedValue({
        items: new Map([
          [
            "er:weapon:9080000",
            { entity_id: "er:weapon:9080000", entity_type: "weapon", name_zh: "蛇骨刀", image: null },
          ],
        ]),
        missingIds: ["er:goods:8147"],
      }),
    };

    const host = document.createElement("div");
    const compareEntry = (id: string, label: string) => {
      const btn = document.createElement("button");
      btn.className = "compare-toggle";
      btn.textContent = `对比:${label}`;
      btn.dataset.id = id;
      return btn;
    };
    const dispose = renderSavedPage(host, library, "the-hollow-throne", compareEntry, api as never);
    try {
      await vi.waitFor(() => expect(host.querySelector(".saved-item--unavailable")).not.toBeNull());
      const staleRow = host.querySelector<HTMLLIElement>(".saved-item--unavailable")!;
      expect(staleRow.textContent).toContain("阿史米");
      expect(staleRow.querySelector(".saved-item__status")?.textContent).toContain("未收录");
      expect(staleRow.querySelector<HTMLButtonElement>("button.compare-toggle")?.disabled ?? true).toBe(true);
      // Active entry remains untouched
      const activeRows = [...host.querySelectorAll("li")].filter((li) => !li.classList.contains("saved-item--unavailable"));
      expect(activeRows.some((li) => li.textContent?.includes("蛇骨刀"))).toBe(true);
    } finally {
      dispose();
    }
  });
});

// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ApiClient } from "./api/client";
import type { DetailSection, EntryDetailResponse, EntryIdentity } from "./api/types";
import { createApp } from "./app";
import { entryThumbnail } from "./components/entry-image";
import { renderPublicAcquisitionSection } from "./entry-detail/acquisition-view";
import { renderPublicDatasetDiffSection } from "./entry-detail/diff-view";
import { mountEntryDetailPage } from "./entry-detail/page";
import { renderDetailSection } from "./entry-detail/registry";
import { setLocale } from "./i18n";
import { mountIntegrationsPage } from "./integrations/page";
import { renderSavedPage, SavedLibrary } from "./saved";
import { renderCatalogFilters } from "./search/catalog";
import { createSearchForm } from "./search/filters";
import { parseSearchState } from "./search/state";
import { mountFloatingSettings } from "./settings/floating";
import { BrowserPreferences } from "./settings/preferences";

function makeEntry(overrides: Partial<EntryIdentity> = {}): EntryIdentity {
  const base: EntryIdentity = {
    entity_id: "er:talisman:1000",
    entity_type: "talisman",
    subcategory: "talisman",
    detail_kind: "talisman",
    name_zh: "拉达冈的肖像",
    name_en: "Radagon Icon",
    aliases: [],
    availability: "available",
    is_dlc: false,
    description: "缩短魔法与祷告的咏唱时间。",
  };
  return Object.assign(base, overrides);
}

function makeSection(kind: string, data: Record<string, unknown>, availability: DetailSection["availability"] = "available"): DetailSection {
  return {
    kind,
    availability,
    context: {},
    source_refs: [],
    data,
  };
}

describe("Catalog UX Repair V3 Phase 2", () => {
  afterEach(() => {
    setLocale("zh", false);
    document.body.innerHTML = "";
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("2.1: compacts talisman scalar weight into hero, puts armor poise inline with weight, collapses sections and adds back-to-top", async () => {
    const talismanDetail: EntryDetailResponse = {
      schema_version: "entry-detail-v1",
      build_id: "p5-test",
      profile: "local-full",
      status: "found",
      entry: makeEntry(),
      sections: [
        makeSection("overview", { description: "缩短魔法与祷告的咏唱时间。" }),
        makeSection("equipment", { equipment_type: "talisman", stats: [{ weight: 0.7 }] }),
        makeSection("acquisition", {
          records: [{ acquisition_type: "chest", region_zh: "魔法学院雷亚卢卡利亚", location_zh: "讨论室二楼宝箱" }],
        }),
      ],
      links: { self: "", relations: "", crafting: "", legacy_entity: "" },
    };

    const api = {
      datasetId: "eldenring",
      entryDetail: vi.fn().mockResolvedValue(talismanDetail),
      entrySummaries: vi.fn().mockResolvedValue(new Map()),
      crafting: vi.fn().mockResolvedValue({ schema_version: "crafting-v1", status: "empty", produces: [], used_in: [] }),
    } as unknown as ApiClient;

    const container = document.createElement("div");
    document.body.append(container);
    const dispose = mountEntryDetailPage(container, {
      api,
      entityId: talismanDetail.entry.entity_id,
      query: new URLSearchParams(),
      navigate: vi.fn(),
      currentUrl: () => "http://localhost/#/entry/er%3Atalisman%3A1000",
    });

    await vi.waitFor(() => expect(container.querySelector("h1")?.textContent).toBe("拉达冈的肖像"));
    // Scalar weight is compacted into the hero strip; no empty "装备效果" section card or TOC jump button.
    expect(container.querySelector(".entry-scalar-strip")?.textContent).toContain("0.7");
    expect(container.querySelector('[data-section-kind="equipment"]')).toBeNull();
    expect(container.querySelector(".detail-directory")?.textContent).not.toContain("装备效果");

    // Section collapse toggle works and TOC jump auto-reopens collapsed sections.
    const overviewSec = container.querySelector<HTMLElement>('[data-section-kind="overview"]')!;
    const collapseBtn = overviewSec.querySelector<HTMLButtonElement>(".section-collapse-toggle")!;
    collapseBtn.click();
    expect(overviewSec.classList.contains("detail-section--collapsed")).toBe(true);
    expect(collapseBtn.getAttribute("aria-expanded")).toBe("false");
    const tocButtons = [...container.querySelectorAll<HTMLButtonElement>(".detail-directory button")];
    tocButtons.find((btn) => btn.textContent === "说明")?.click();
    expect(overviewSec.classList.contains("detail-section--collapsed")).toBe(false);

    // Back-to-top button toggles visibility on scroll > 480px.
    const backBtn = document.body.querySelector<HTMLButtonElement>(".back-to-top")!;
    expect(backBtn.hidden).toBe(true);
    Object.defineProperty(window, "scrollY", { value: 640, configurable: true });
    window.dispatchEvent(new Event("scroll"));
    expect(backBtn.hidden).toBe(false);

    dispose();
    expect(document.body.querySelector(".back-to-top")).toBeNull();

    // Armor poise shares the top detail-stat-grid row with weight.
    const armorSection = renderDetailSection(
      makeSection("armor", {
        stats: [{
          projection_version: "p10-equipment-v1",
          weight: 10.6,
          poise: 24,
          defense: { physical: 0, magic: 0 },
          damage_negation: { physical: 13.5 },
          resistances: { poison: 28 },
        }],
      }),
      makeEntry({ entity_id: "er:protector:100", entity_type: "armor", detail_kind: "armor", name_zh: "孤牢铠甲" }),
    );
    const topGrid = armorSection.querySelector(".mechanic-card > .detail-stat-grid")!;
    expect(topGrid.textContent).toContain("重量");
    expect(topGrid.textContent).toContain("强韧度");
    expect(topGrid.textContent).toContain("24");
  });

  it("2.1 & 2.3: collapses long compatible skills with live filter and renders EN skill description", () => {
    const candidates = Array.from({ length: 12 }, (_, idx) => ({
      entity_id: `er:skill:${200 + idx}`,
      name_zh: idx === 5 ? "狮子斩" : `兼容战技 ${idx + 1}`,
      name_en: idx === 5 ? "Lion's Claw" : `Compatible Skill ${idx + 1}`,
      description: idx === 5 ? "向前空翻重斩。" : `战技说明 ${idx + 1}`,
      description_en: idx === 5 ? "Somersault forward and smash foes." : `English skill description ${idx + 1}`,
      classification: "shared",
      is_primary: false,
      slot_role: "compatible_candidate",
      is_default: false,
      is_replaceable: true,
      resolution_status: "resolved",
      canonical_target: `er:skill:${200 + idx}`,
      linked_weapons: [],
      reference_values: [],
      source_refs: [],
    }));
    const skillSection = makeSection("skill", {
      records: [],
      active_slot: {
        capacity: 1,
        state: "resolved",
        active_source: "default",
        is_replaceable: true,
        active_skill: {
          entity_id: "er:skill:114",
          name_zh: "居合",
          name_en: "Unsheathe",
          description: "战技：居合",
          description_en: "Skill: Unsheathe\n\nSkill of swordsmen from the Land of Reeds.",
          classification: "shared",
          is_primary: true,
          slot_role: "default_active",
          is_default: true,
          is_replaceable: true,
          resolution_status: "resolved",
          canonical_target: "er:skill:114",
          linked_weapons: [],
          reference_values: [],
          source_refs: [],
        },
        compatible_candidates: candidates,
      },
    });
    const weaponEntry = makeEntry({ entity_id: "er:weapon:9000000", entity_type: "weapon", detail_kind: "weapon", name_zh: "打刀", name_en: "Uchigatana" });
    const renderedZh = renderDetailSection(skillSection, weaponEntry);
    const disclosure = renderedZh.querySelector<HTMLDetailsElement>(".skill-candidates-disclosure")!;
    expect(disclosure.open).toBe(false);
    expect(renderedZh.querySelector(".skill-candidates-preview, .skill-preview-chip")).toBeNull();
    disclosure.querySelector("summary")!.click();
    expect(disclosure.open).toBe(true);

    // Filter inside candidates narrows cards live.
    const filterInput = renderedZh.querySelector<HTMLInputElement>(".skill-candidates-filter__input")!;
    filterInput.value = "狮子斩";
    filterInput.dispatchEvent(new Event("input"));
    const visibleCards = [...renderedZh.querySelectorAll<HTMLElement>(".skill-list--compact .skill-card")].filter((c) => !c.hidden);
    expect(visibleCards).toHaveLength(1);
    expect(visibleCards[0]!.textContent).toContain("狮子斩");

    // English mode uses description_en rather than leaking Chinese.
    setLocale("en", false);
    const renderedEn = renderDetailSection(skillSection, weaponEntry);
    expect(renderedEn.querySelector(".skill-slot")?.textContent).toContain("Skill: Unsheathe");
    expect(renderedEn.querySelector(".skill-slot")?.textContent).not.toContain("战技：居合");
  });

  it("2.1 & 2.3: aggregates grace-based enemy drops, collapses >5 records, deduplicates EN region prefix, and renders long-text diffs with singular/plural EN", () => {
    // 8 enemy_drop records referencing overlapping Sites of Grace -> aggregated by grace & collapsed past 5.
    const dropRecords = Array.from({ length: 8 }, (_, idx) => ({
      acquisition_type: "enemy_drop",
      location:
        idx < 2
          ? `距赐福“亚基尔湖南方”约 ${110 + idx * 10} 米（直线位置参考）；距赐福“关卡前方”约 ${60 + idx * 5} 米（直线位置参考）`
          : `距赐福“赐福点${idx}”约 ${70 + idx} 米（直线位置参考）`,
    }));
    const acqZh = renderPublicAcquisitionSection(makeSection("acquisition", { records: dropRecords }));
    expect(acqZh.querySelector(".acquisition-aggregate-summary")).not.toBeNull();
    expect(acqZh.querySelectorAll(".acquisition-card").length).toBe(5);
    const moreBtn = acqZh.querySelector<HTMLButtonElement>(".acquisition-more-toggle")!;
    expect(moreBtn).not.toBeNull();
    moreBtn.click();
    expect(acqZh.querySelectorAll(".acquisition-card").length).toBe(8);

    // EN deduplicates "Limgrave · Limgrave :: ..."
    setLocale("en", false);
    const acqEn = renderPublicAcquisitionSection(
      makeSection("acquisition", {
        records: [
          {
            acquisition_type: "merchant",
            region: "Limgrave",
            location: "Limgrave :: Crafting Kit - from Merchant Kalé",
          },
        ],
      }),
    );
    expect(acqEn.textContent).toContain("Limgrave · Crafting Kit - from Merchant Kalé");
    expect(acqEn.textContent).not.toContain("Limgrave · Limgrave ::");

    // Diff view: long text moves into full-width disclosure, and 7 scalar rows -> "Show 1 more change" singular!
    const diffSection = makeSection("dataset_diff", {
      dataset_id: "the-hollow-throne",
      paired_dataset_id: "eldenring",
      status: "modified",
      diff_items: [
        { field: "attackBasePhysics", label: "Phys", vanilla_value: 100, mod_value: 120 },
        { field: "attackBaseMagic", label: "Mag", vanilla_value: 0, mod_value: 10 },
        { field: "attackBaseFire", label: "Fire", vanilla_value: 0, mod_value: 20 },
        { field: "attackBaseThunder", label: "Ltn", vanilla_value: 0, mod_value: 30 },
        { field: "attackBaseDark", label: "Holy", vanilla_value: 0, mod_value: 40 },
        { field: "weight", label: "Weight", vanilla_value: 5, mod_value: 6 },
        { field: "poise", label: "Poise", vanilla_value: 10, mod_value: 15 },
        {
          field: "description",
          label: "Description",
          vanilla_value: "Original multi-line\nlore text that is quite long for a table cell.",
          mod_value: "Revised multi-line\nlore text with added gameplay effects.",
        },
      ],
    });
    const diffEl = renderPublicDatasetDiffSection(diffSection);
    const more = diffEl.querySelector<HTMLButtonElement>(".dataset-diff-more")!;
    const initial = diffEl.querySelectorAll("tbody tr").length;
    expect(more.textContent).toBe("Show more changes");
    more.click();
    expect(diffEl.querySelectorAll("tbody tr")).toHaveLength(initial + 1);
    more.click();
    expect(diffEl.querySelectorAll("tbody tr")).toHaveLength(initial);
    expect(diffEl.querySelector(".diff-long-text")).not.toBeNull();
    expect(diffEl.querySelector(".dataset-diff-table")?.textContent).not.toContain("Original multi-line");
  });

  it("2.2 & 2.3: updates category placeholders, filters long facet groups, removes empty thumbnails, handles header menu Esc, saved cross-dataset hints, chat zh labels, and global settings Esc", async () => {
    // Dynamic search placeholder per category
    const form = createSearchForm(parseSearchState(new URLSearchParams()), "eldenring");
    const queryInput = form.querySelector<HTMLInputElement>('input[name="query"]')!;
    const locRadio = form.querySelector<HTMLInputElement>('input[name="category"][value="locations"]')!;
    locRadio.checked = true;
    locRadio.dispatchEvent(new Event("change", { bubbles: true }));
    expect(queryInput.placeholder).toContain("小黄金树");

    // Long facet group (>10 options) renders in-group search input & expand toggle
    const facetsHost = document.createElement("div");
    const weaponTypeOptions = Array.from({ length: 16 }, (_, i) => ({
      value: String(i + 1),
      count: 10 + i,
      label: i === 14 ? "特殊大刀" : `武器类 ${i + 1}`,
    }));
    renderCatalogFilters(
      facetsHost,
      { total: 100, offset: 0, limit: 30, items: [], facets: { weapon_types: weaponTypeOptions } },
      { ...parseSearchState(new URLSearchParams()), entityTypes: ["weapon"] },
    );
    const facetSearch = facetsHost.querySelector<HTMLInputElement>(".facet-search-input")!;
    expect(facetSearch).not.toBeNull();
    expect(facetsHost.querySelector(".facet-expand-toggle")).not.toBeNull();
    facetSearch.value = "特殊大刀";
    facetSearch.dispatchEvent(new Event("input"));
    const shownFacetLabels = [...facetsHost.querySelectorAll<HTMLLabelElement>(".catalog-options label")].filter((l) => !l.hidden);
    expect(shownFacetLabels).toHaveLength(1);
    expect(shownFacetLabels[0]!.textContent).toContain("特殊大刀");

    // Blank image URL produces no thumbnail slot
    expect(entryThumbnail({ thumbnail: { url: "   ", width: 160, height: 160 }, detail: { url: "", width: 512, height: 512 } }, "空图")).toBeNull();

    // Saved page shows current dataset context, empty CTA, and other dataset switch link
    const lib = new SavedLibrary();
    lib.set("eldenring", { kind: "entry", id: "er:weapon:1", label: "打刀", entryType: "weapon" }, true);
    lib.set("eldenring", { kind: "entry", id: "er:weapon:2", label: "大剑", entryType: "weapon" }, true);
    const savedHost = document.createElement("div");
    const onSwitch = vi.fn();
    renderSavedPage(savedHost, lib, "convergence", undefined, undefined, { onSwitchDataset: onSwitch });
    expect(savedHost.querySelector(".saved-context-banner")?.textContent).toContain("当前显示：法魂 Mod 的收藏");
    expect(savedHost.querySelector(".saved-other-dataset")?.textContent).toBe("游戏原版的收藏 · 切换查看");
    expect(savedHost.querySelector(".saved-empty-cta")?.getAttribute("href")).toBe("#/search");
    savedHost.querySelector<HTMLButtonElement>(".saved-switch-dataset")!.click();
    expect(onSwitch).toHaveBeenCalledWith("eldenring");

    // Integrations (Q&A) localizes labels in ZH and marks unconfigured state
    const chatHost = document.createElement("div");
    const chatApi = {
      diagnostics: vi.fn().mockResolvedValue({ answering: { status: "disabled" }, capabilities: {} }),
    } as unknown as ApiClient;
    const disposeChat = mountIntegrationsPage(chatHost, { api: chatApi, openSettings: vi.fn() });
    await vi.waitFor(() => expect(chatHost.querySelector(".chat-page")).not.toBeNull());
    expect(chatHost.textContent).toContain("图鉴问答");
    expect(chatHost.textContent).toContain("交界地助手");
    expect(chatHost.textContent).not.toContain("EVIDENCE-FIRST CHAT");
    expect(chatHost.textContent).not.toContain("前往设置页");
    expect(chatHost.querySelector(".chat-page--unconfigured")).not.toBeNull();
    disposeChat();

    // Floating settings closes on document-level Escape regardless of focus location
    const settingsHost = document.createElement("div");
    const outerBtn = document.createElement("button");
    document.body.append(settingsHost, outerBtn);
    const settings = mountFloatingSettings(settingsHost, {
      api: chatApi,
      preferences: new BrowserPreferences(),
      background: () => null,
      onAnsweringChange: vi.fn(),
      showApiTab: false,
    });
    settings.open("general");
    expect(document.querySelector(".settings-drawer")).not.toBeNull();
    outerBtn.focus();
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(document.querySelector(".settings-drawer")).toBeNull();
    settings.dispose();

    // App shell moves mod-credit out of site-header and closes header-menu on Escape/outside click
    const appRoot = document.createElement("div");
    document.body.append(appRoot);
    const appApi = {
      datasetId: "convergence",
      setDataset: vi.fn(),
      datasets: vi.fn().mockResolvedValue({
        datasets: [
          { id: "eldenring", label: "游戏原版", available: true },
          { id: "convergence", label: "Convergence", available: true },
        ],
      }),
      health: vi.fn().mockResolvedValue({ status: "ready" }),
      diagnostics: vi.fn().mockResolvedValue({ answering: { ui_enabled: false }, capabilities: {} }),
      catalog: vi.fn().mockResolvedValue({ total: 0, offset: 0, limit: 30, items: [], facets: {} }),
      search: vi.fn(),
      randomEntry: vi.fn(),
    } as unknown as ApiClient;
    window.history.replaceState(null, "", "/?dataset=convergence#/search");
    const disposeApp = createApp(appRoot, { api: appApi });
    await vi.waitFor(() => expect(appRoot.querySelector(".site-header")).not.toBeNull());
    expect(appRoot.querySelector(".site-header .mod-credit")).toBeNull();
    expect(appRoot.querySelector(".mod-credit")).not.toBeNull();
    const headerMenu = appRoot.querySelector<HTMLDetailsElement>(".header-menu")!;
    expect(appRoot.querySelector('.site-nav a[href^="#/compare"]')?.textContent).toContain("对比");
    expect(headerMenu.querySelector('a[href^="#/compare"]')).toBeNull();
    expect(headerMenu.textContent).toContain("关于与数据说明");
    headerMenu.open = true;
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(headerMenu.open).toBe(false);
    headerMenu.open = true;
    document.body.click();
    expect(headerMenu.open).toBe(false);
    disposeApp();
    window.history.replaceState(null, "", "/#/search");
  });
});

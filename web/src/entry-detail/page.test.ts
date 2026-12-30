import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
import { fixtureCrafting, fixtureEntryDetail } from "../api/fixtures";
import type { ReadingMentions } from "../api/reading-mentions";
import type { EntryDetailResponse } from "../api/types";
import { setLocale } from "../i18n";
import { mountEntryDetailPage } from "./page";

function mount(
  api: ApiClient,
  entityId = "er:weapon:dark-moon-greatsword",
  query = new URLSearchParams(),
) {
  const container = document.createElement("main");
  document.body.append(container);
  const navigate = vi.fn();
  const dispose = mountEntryDetailPage(container, {
    api,
    entityId,
    query,
    navigate,
    currentUrl: () => `http://localhost/ui/#/entry/example${query.size ? `?${query.toString()}` : ""}`,
  });
  return { container, navigate, dispose };
}

async function rendered(container: HTMLElement): Promise<void> {
  await vi.waitFor(() => expect(container.querySelector(".entry-heading h1")).not.toBeNull());
}

function openWorkshop(container: HTMLElement) {
  const workshop = container.querySelector<HTMLDetailsElement>("#section-weapon > details.weapon-workshop")!;
  if (!workshop.open) workshop.querySelector<HTMLElement>(":scope > summary")!.click();
  expect(workshop.open).toBe(true);
  return workshop;
}

function guideEntry(datasetId: string, slug: string, next: string) {
  const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
  const id = (key: string) => "er:weapon:" + datasetId + "-" + key;
  detail.entry = { ...detail.entry, entity_id: id(slug), name_zh: slug, description: null };
  detail.links = { self: "#", legacy_entity: "#" };
  detail.sections = [{ kind: "overview", availability: "restricted_by_profile", context: {}, source_refs: [] }];
  detail.catalog_navigation = {
    filters: [{ facet: "types", value: "weapon" }],
    peers: [{ id: id(next), name: next }],
  };
  return detail;
}

function renderGuide(datasetId: string, detail: EntryDetailResponse, peer?: EntryDetailResponse,
  mentions?: { enabled?: boolean; query?: URLSearchParams; data?: ReadingMentions }) {
  const guide = { id: datasetId, label: "图鉴", available: true, scope: "excerpt" as const,
    capabilities: { guide_mentions: mentions?.enabled } };
  const api = { datasetId, entryDetail: vi.fn(async (id: string) => id === detail.entry.entity_id ? detail : peer),
    readingMentions: vi.fn().mockResolvedValue(mentions?.data) };
  const main = document.createElement("main");
  document.body.append(main);
  const compareEntry = vi.fn(() => document.createElement("button"));
  const dispose = mountEntryDetailPage(main, { api: api as unknown as ApiClient, guide, dataset: guide, compareEntry,
    entityId: detail.entry.entity_id, query: mentions?.query ?? new URLSearchParams(), linksAvailable: Promise.resolve(true),
    navigate: vi.fn(), currentUrl: () => location.href });
  return { main, api, compareEntry, dispose: () => { dispose(); main.remove(); } };
}

function mentionedGuide(dataset: string, language: "zh" | "en" = "zh") {
  const detail = guideEntry(dataset, "first", "second");
  delete detail.catalog_navigation;
  detail.profile = "local-full";
  detail.sections[0]!.availability = "available";
  detail.entry.description = "原始引文中的双头剑";
  detail.mod_item = { summary_zh: "🌙与双头剑。", summary_en: "🌙 Twinblade.", facts: [], sources: [] };
  const peer = guideEntry(dataset, "second", "third");
  const text = language === "zh" ? "双头剑" : "Twinblade";
  const data: ReadingMentions = {
    dataset_id: dataset, entity_id: detail.entry.entity_id, build_id: detail.build_id, availability: "available",
    outgoing: [{ id: peer.entry.entity_id, language, text, start: 3 }],
    incoming: { total: 1, next_cursor: null, items: [
      { id: "er:weapon:" + dataset + "-third", name: "第三条", name_en: "Third", entity_type: "weapon" },
    ] },
  };
  const query = new URLSearchParams({ anchor: "section-overview", mention: peer.entry.entity_id });
  return { detail, peer, text, data, query };
}

describe("entry detail page", () => {
  it("keeps More under the finger when the library registry resolves during a press", async () => {
    const api = new ApiClient({ mode: "fixture" });
    const container = document.createElement("main");
    document.body.append(container);
    let release!: () => void;
    const ready = new Promise<void>(resolve => { release = resolve; });
    const allDatasets = ready.then(() => [api.datasetId, "convergence"].map(id =>
      ({ id, label: id, available: true, version: "1.17.1" })));
    const dispose = mountEntryDetailPage(container, { api, entityId: "demo:material:erdleaf-flower", allDatasets,
      query: new URLSearchParams(), currentUrl: () => location.href, navigate: vi.fn() });
    try {
      await rendered(container);
      const more = container.querySelector<HTMLButtonElement>(".entry-more")!;
      more.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, pointerId: 3 }));
      release();
      await allDatasets;
      window.dispatchEvent(new PointerEvent("pointerup", { pointerId: 3 }));
      expect(container.querySelector(".same-name-trigger")).toBeNull();
      more.click();
      expect(more.getAttribute("aria-expanded")).toBe("true");
      expect(more.previousElementSibling?.matches(".same-name-trigger")).toBe(true);
      expect(container.querySelector("dialog[open]")).toBeNull();
    } finally { release(); dispose(); container.remove(); }
  });

  it("keeps a standalone skill's linked weapons accessible when its text is collapsed", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    const entityId = "er:skill:11";
    detail.entry = { ...detail.entry, entity_id: entityId, entity_type: "skill", detail_kind: "skill", name_zh: "裂风" };
    detail.sections = [{ kind: "skill", availability: "available", source_refs: [], context: {}, data: {
      records: [{ entity_id: entityId, name_zh: "裂风", canonical_target: entityId, description: "向前挥剑。",
        classification: "dedicated", linked_weapons: [
          { entity_id: "er:weapon:1", name_zh: "甲" }, { entity_id: "er:weapon:2", name_zh: "乙" },
        ], reference_values: [] }],
    } }];
    const { container, dispose } = mount({ entryDetail: async () => detail } as unknown as ApiClient, entityId);
    try {
      await rendered(container);
      container.querySelector<HTMLButtonElement>("#section-skill .section-collapse-toggle")!.click();
      expect(container.querySelector("#section-skill")?.classList.contains("detail-section--collapsed")).toBe(true);
      const links = container.querySelectorAll<HTMLAnchorElement>(".detail-sections > .skill-weapons a");
      expect([...links].map(link => link.hash)).toEqual(["#/entry/er%3Aweapon%3A1", "#/entry/er%3Aweapon%3A2"]);
    } finally { dispose(); container.remove(); }
  });

  it.each(["click", "dispose"])("waits for a press in a later section before inserting recipes (%s)", async action => {
    const id = "demo:material:erdleaf-flower";
    const api = new ApiClient({ mode: "fixture" });
    let finish!: () => void;
    const pending = new Promise<void>(resolve => { finish = resolve; });
    const crafting = vi.spyOn(api, "crafting").mockImplementation(async <T,>() => {
      await pending;
      return fixtureCrafting(id) as T;
    });
    const { container, dispose } = mount(api, id);
    try {
      await vi.waitFor(() => expect(crafting).toHaveBeenCalledOnce());
      const summary = document.createElement("summary");
      container.querySelector(".detail-sections")!.append(summary);
      summary.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, pointerId: 8 }));
      finish();
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(container.querySelector(".crafting-card")).toBeNull();
      if (action === "dispose") dispose();
      window.dispatchEvent(new PointerEvent("pointerup", { pointerId: 8 }));
      summary.click();
      expect(!!container.querySelector(".crafting-card")).toBe(action === "click");
    } finally { finish(); dispose(); container.remove(); }
  });

  it.each(["routes", "graces"])("keeps a pressed location link stable while %s is pending", async late => {
    const detail = structuredClone(fixtureEntryDetail("er:location:moonlight-altar"));
    const entityId = detail.entry.entity_id = "er:place:10";
    const base = { dataset_id: "eldenring", build_id: detail.build_id, availability: "available", total: 1 };
    let release!: () => void;
    const pending = new Promise<void>(resolve => { release = resolve; });
    const mapPage = vi.fn(async (endpoint: string) => {
      if (endpoint === late) await pending;
      return { ...base, items: [{ identity: "entity", id: "grace", entity_id: entityId }] };
    });
    const container = document.createElement("main");
    document.body.append(container);
    const api = { datasetId: "eldenring", entryDetail: vi.fn().mockResolvedValue(detail), mapPage } as unknown as ApiClient;
    const dispose = mountEntryDetailPage(container, { api, entityId, query: new URLSearchParams(),
      mapAvailable: Promise.resolve(true), currentUrl: () => location.href, navigate: vi.fn() });
    const links = () => [...container.querySelectorAll<HTMLAnchorElement>(".entry-nav-bar .acquisition-map-link")];
    try {
      await vi.waitFor(() => expect(links()).toHaveLength(1));
      const first = links()[0]!;
      first.focus();
      first.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, pointerId: 4 }));
      release();
      await new Promise(resolve => setTimeout(resolve, 0));
      expect(links()).toEqual([first]);
      window.dispatchEvent(new Event("pointercancel"));
      await vi.waitFor(() => expect(links().map(link => link.hash)).toEqual([
        "#/map?place_id=er%3Aplace%3A10", "#/map?grace_id=grace",
      ]));
      expect(links()[1]!.title).toBe("赐福附近的物品");
      expect(document.activeElement).toBe(first);
    } finally { release(); dispose(); container.remove(); }
  });

  it.each([["eldenring", "区域", true, false], ["eldenring", "城内 · 区域", true, true],
    ["another", "区域", false, true]] as const)("routes approved place roles only on the original %s (%s)", async (datasetId, hint, visible, badge) => {
    const detail = structuredClone(fixtureEntryDetail("er:location:moonlight-altar"));
    detail.entry.entity_id = "er:place:10";
    detail.entry.disambiguation_hint = hint;
    detail.place_variants = [{ entity_id: detail.entry.entity_id, kind: "region" }, { entity_id: "er:place:11", kind: "grace" }];
    const api = { datasetId, entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const { container, dispose } = mount(api, detail.entry.entity_id);
    try {
      await rendered(container);
      expect(Boolean(container.querySelector(".entry-heading .place-variants a"))).toBe(visible);
      expect(Boolean(container.querySelector(".entry-badges .detail-tag--location"))).toBe(badge);
    } finally { dispose(); container.remove(); }
  });

  it("keeps public catalog links independent and limits editorial reading to public topics", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    detail.entry.description = null;
    detail.sections = [
      { kind: "overview", availability: "restricted_by_profile", context: {}, source_refs: [] },
      { kind: "acquisition", availability: "no_data", context: {}, source_refs: [] },
    ];
    detail.links = { self: "#", legacy_entity: "#" };
    detail.catalog_navigation = {
      filters: [{ facet: "types", value: "weapon" }, { facet: "weapon_types", value: "5" },
        { facet: "regions", value: "Caelid" }, { facet: "acquisition_types", value: "pickup" }],
      peers: [{ id: "er:weapon:3", name: "同类样例" }],
    };
    const api = { datasetId: "eldenring", entryDetail: vi.fn().mockResolvedValue(detail),
      readTopic: vi.fn(), wikiCollections: vi.fn().mockResolvedValue({
        dataset_id: "eldenring", build_id: detail.build_id, items: [
          { slug: "demo", title: "主题样例", chapters: [{ entries: [detail.entry.entity_id], blurb: "引读样例" }] },
          { slug: "other", title: "另一主题", chapters: [{ entries: [detail.entry.entity_id], blurb: "另一段引读" }] },
        ],
      }) };
    const main = document.createElement("main");
    document.body.append(main);
    const dispose = mountEntryDetailPage(main, { api: api as unknown as ApiClient,
      entityId: detail.entry.entity_id, query: new URLSearchParams(), navigate: vi.fn(),
      currentUrl: () => location.href, topicsAvailable: Promise.resolve("reading") });
    try {
      await vi.waitFor(() => expect(main.textContent).toContain("引读样例"));
      expect(main.textContent).not.toContain("暂未确认获取方式");
      expect(main.querySelector(".entry-catalog .catalog-notice")?.textContent).toContain("暂无词条说明");
      expect(main.textContent).toContain("不能据此确定获取路线");
      expect(main.textContent!.indexOf("引读样例")).toBeLessThan(main.textContent!.indexOf("同类词条"));
      expect(main.querySelectorAll(".catalog-reading")).toHaveLength(1);
      expect(main.querySelectorAll(".catalog-reading a")).toHaveLength(2);
      expect(main.querySelector(".catalog-reading")?.textContent).toContain("另一段引读");
      const preview = main.querySelector<HTMLButtonElement>(".catalog-peers [data-preview-id]")!;
      expect(preview.dataset.previewId).toBe("er:weapon:3");
      expect(preview.getAttribute("aria-label")).toBe("预览同类样例");
      const links = [...main.querySelectorAll<HTMLAnchorElement>(".entry-catalog a")];
      expect(links.map(link => link.hash)).toEqual(expect.arrayContaining([
        "#/search?type=weapon&weapon_types=5", "#/search?type=weapon&regions=Caelid",
        "#/search?type=weapon&acquisition_types=pickup", "#/entry/er%3Aweapon%3A3",
      ]));
      expect(links.every(link => !link.hash.includes("regions=") || !link.hash.includes("acquisition_types="))).toBe(true);
      expect(api.wikiCollections).toHaveBeenCalledWith(expect.anything(), detail.build_id, true, detail.entry.entity_id);
      expect(api.readTopic).not.toHaveBeenCalled();
    } finally { dispose(); main.remove(); }
  });

  it.each(["age-of-night-guide", "golden-age-guide", "erte-guide"])(
    "keeps same-library reading open for restricted entries in %s", async dataset => {
      const detail = guideEntry(dataset, "first", "second");
      const peer = guideEntry(dataset, "second", "third");
      detail.catalog_navigation!.filters.push({ facet: "regions", value: "Caelid" });
      const peers = detail.catalog_navigation!.peers;
      peers.push(peers[0]!, { id: detail.entry.entity_id, name: "自己" },
        { id: "er:weapon:reforged-guide-foreign", name: "跨库" }, { id: "er:weapon:42", name: "原版" },
        { id: "er:shield:" + dataset + "-shield", name: "其他类型" });
      const { main, api, compareEntry, dispose } = renderGuide(dataset, detail, peer);
      try {
        await rendered(main);
        expect(main.querySelectorAll("#section-overview")).toHaveLength(1);
        expect(main.querySelector(".guide-profile")).toBeNull();
        expect(main.querySelector(".catalog-notice")?.textContent).toContain("暂无词条说明");
        expect(main.querySelectorAll(".catalog-tags a")).toHaveLength(1);
        expect(main.querySelector<HTMLAnchorElement>(".catalog-tags a")?.hash).toBe("#/search?type=weapon");
        expect(main.querySelectorAll(".catalog-peers a")).toHaveLength(1);
        expect(main.querySelector(".catalog-peers a")?.textContent).toBe("second");
        expect(compareEntry).not.toHaveBeenCalled();
        main.querySelector<HTMLButtonElement>(".catalog-peers [data-preview-id]")!.click();
        await vi.waitFor(() => expect(main.querySelector(".wiki-reader .catalog-peers a")?.textContent).toBe("third"));
        expect(main.querySelector(".wiki-reader .catalog-notice")).not.toBeNull();
        expect(main.querySelector(".wiki-reader header small")?.textContent).toContain("图鉴");
        expect(main.querySelector(".wiki-reader header small")?.textContent).not.toContain(dataset);
        expect(main.querySelector(".wiki-reader [data-promote]")?.textContent).toBe("打开词条");
        expect(api.entryDetail.mock.calls.map(call => call[0])).toEqual([detail.entry.entity_id, peer.entry.entity_id]);
      } finally { dispose(); }
    },
  );

  it("links guide NPC identities under the catalog's other_npc filter", async () => {
    const dataset = "age-of-night-guide";
    const detail = guideEntry(dataset, "first", "second");
    detail.entry.entity_id = "er:npc:age-of-night-guide-kale";
    detail.entry.entity_type = detail.entry.detail_kind = "npc";
    detail.catalog_navigation = {
      filters: [{ facet: "types", value: "other_npc" }],
      peers: [{ id: "er:npc:age-of-night-guide-finger-reader-enia", name: "解指恩雅" }],
    };
    const { main, dispose } = renderGuide(dataset, detail);
    try {
      await rendered(main);
      expect(main.querySelector<HTMLAnchorElement>(".catalog-tags a")?.hash).toBe("#/search?type=other_npc");
      expect(main.querySelector(".catalog-peers a")?.textContent).toBe("解指恩雅");
    } finally { dispose(); }
  });

  it.each([true, false])("keeps an exit from a restricted guide with no peers (has type: %s)", async hasType => {
    const dataset = "age-of-night-guide";
    const detail = guideEntry(dataset, "first", "second");
    if (hasType) detail.catalog_navigation!.peers = [];
    else delete detail.catalog_navigation;
    const { main, dispose } = renderGuide(dataset, detail);
    try {
      await rendered(main);
      expect(main.querySelector(".catalog-notice")).not.toBeNull();
      expect(main.querySelector<HTMLAnchorElement>(".entry-catalog > a")?.hash).toBe("#/search");
      expect(Boolean(main.querySelector(".catalog-tags a"))).toBe(hasType);
      expect(main.querySelector(".guide-profile, .catalog-peers")).toBeNull();
    } finally { dispose(); }
  });

  it("does not displace local guide text with catalog navigation", async () => {
    const dataset = "age-of-night-guide";
    const detail = guideEntry(dataset, "first", "second");
    detail.entry.description = "本机可读的图鉴说明";
    detail.sections[0]!.availability = "available";
    const { main, dispose } = renderGuide(dataset, detail);
    try {
      await rendered(main);
      expect(main.querySelector(".guide-profile .detail-description")?.textContent).toBe(detail.entry.description);
      expect(main.querySelector(".entry-catalog, .catalog-notice")).toBeNull();
      expect(main.querySelectorAll(".guide-profile#guide-excerpt")).toHaveLength(1);
    } finally { dispose(); }
  });

  it("uses only the readable summary of an illustrated peer, never its search terms", async () => {
    const dataset = "golden-age-guide";
    const detail = guideEntry(dataset, "first", "second");
    const peer = guideEntry(dataset, "second", "third");
    peer.sections[0]!.availability = "available";
    peer.entry.description = "本机摘要 索引关键词";
    peer.mod_item = { summary_zh: "本机摘要", summary_en: "Summary", facts: [], sources: [] };
    const { main, dispose } = renderGuide(dataset, detail, peer);
    try {
      await rendered(main);
      main.querySelector<HTMLButtonElement>(".catalog-peers [data-preview-id]")!.click();
      await vi.waitFor(() => expect(main.querySelector(".wiki-reader .detail-description")?.textContent).toBe("本机摘要"));
      expect(main.querySelector(".wiki-reader")?.textContent).not.toContain("索引关键词");
      expect(main.querySelector(".wiki-reader .catalog-notice, .wiki-reader .catalog-tags")).toBeNull();
    } finally { dispose(); }
  });

  it.each([["zh", true], ["en", false]] as const)(
    "links only the visible %s guide summary, with a backlink and a working preview", async (language, hero) => {
      setLocale(language, false);
      const dataset = "age-of-night-guide";
      const { detail, peer, text, data, query } = mentionedGuide(dataset, language);
      if (hero) detail.mod_item!.facts.push({ label_zh: "武器", label_en: "Weapon", value_zh: "双头剑", value_en: "Twinblade" });
      const { main, api, dispose } = renderGuide(dataset, detail, peer, { enabled: true, query, data });
      try {
        const selector = (hero ? ".entry-heading" : ".guide-profile") + " .detail-description";
        await vi.waitFor(() => expect(main.querySelector("#section-mentions")).not.toBeNull());
        const summary = main.querySelector(selector)!;
        expect(summary.querySelector('a.reading-mention[aria-current="location"]')?.textContent).toBe(text);
        expect(summary.textContent).toBe(language === "zh" ? detail.mod_item!.summary_zh : detail.mod_item!.summary_en);
        if (hero) expect(document.activeElement).toBe(summary);
        expect(main.querySelector(".guide-excerpt .reading-mention, .mod-facts .reading-mention")).toBeNull();
        expect(main.querySelector(".guide-excerpt .detail-description")?.textContent).toBe(detail.entry.description);
        expect(main.querySelector('.entry-detail-content > .detail-directory button[aria-controls="section-mentions"]')).not.toBeNull();
        expect(main.querySelector(".reading-mentions li a")?.getAttribute("href")).toContain(
          "?anchor=section-overview&mention=" + encodeURIComponent(detail.entry.entity_id));
        expect(api.readingMentions).toHaveBeenCalledTimes(1);
        expect(api.entryDetail).toHaveBeenCalledTimes(1);
        summary.querySelector<HTMLButtonElement>("[data-preview-id]")!.click();
        await vi.waitFor(() => expect(main.querySelector(".wiki-reader .wiki-reader__body")).not.toBeNull());
        expect(api.entryDetail.mock.calls[1]![0]).toBe(peer.entry.entity_id);
      } finally { dispose(); setLocale("zh", false); }
    },
  );

  it.each(["reforged-guide", "clever-guide", "graceborne-guide"])(
    "keeps table summaries and keycaps intact while receiving backlinks in %s", async dataset => {
      const { detail, peer, data } = mentionedGuide(dataset);
      const summary = dataset === "reforged-guide" ? "解锁双头剑的制作配方。" : "按下 L1 使用双头剑。";
      detail.mod_item!.summary_zh = summary;
      detail.mod_item!.facts.push({ label_zh: "新增或调整配方", label_en: "Recipe", value_zh: "双头剑", value_en: "Twinblade" });
      detail.entry.description = summary;
      data.outgoing[0]!.start = summary.indexOf("双头剑");
      const { main, dispose } = renderGuide(dataset, detail, peer, { enabled: true, data });
      try {
        await vi.waitFor(() => expect(main.querySelector(".reading-mentions li")).not.toBeNull());
        expect(main.querySelector(".reading-mention")).toBeNull();
        expect(main.querySelector(".mod-facts dd")?.textContent).toBe("双头剑");
        if (dataset === "reforged-guide") expect(main.querySelector(".detail-description")).toBeNull();
        else expect(main.querySelector(".detail-description kbd")?.textContent).toBe("L1");
      } finally { dispose(); }
    },
  );

  it.each([false, true])("does not request guide mentions without both capability and local metadata (%s)", async enabled => {
    const dataset = "age-of-night-guide";
    const { detail, peer, data } = mentionedGuide(dataset);
    if (enabled) delete detail.mod_item;
    const { main, api, dispose } = renderGuide(dataset, detail, peer, { enabled, data });
    try {
      await rendered(main);
      expect(api.readingMentions).not.toHaveBeenCalled();
      expect(main.querySelector(".reading-mentions, .reading-mention")).toBeNull();
    } finally { dispose(); }
  });

  it("compares only loaded weapon values against the pinned configuration and keeps known zeroes", async () => {
    const make = (upgrade: number, context: "pve" | "pvp" = "pve"): EntryDetailResponse => {
      const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
      detail.sections = [{
        kind: "weapon", availability: "available", source_refs: [], context: {},
        data: { available_upgrade_levels: [0, 1, 2], stats: [{
          projection_version: "p10-equipment-v1", context, game_version: "1.17.1",
          upgrade_level: upgrade, affinity: "standard", weight: 5, requirements: { strength: 10 },
          attack_power: { physical: upgrade ? 159.9 : 139.2, fire: upgrade ? 7 : 0, magic: upgrade ? 15 : null },
          guard_absorption: { fire: upgrade ? 32.2 : 34.6 },
        }] },
      }];
      detail.links = { self: "#", legacy_entity: "#" };
      return detail;
    };
    const entryDetail = vi.fn().mockResolvedValueOnce(make(0)).mockResolvedValueOnce(make(1))
      .mockRejectedValueOnce(new Error("offline")).mockResolvedValueOnce(make(2, "pvp"));
    const { container, dispose } = mount({ entryDetail } as unknown as ApiClient);
    const url = location.href;
    try {
      await rendered(container);
      const workshop = openWorkshop(container);
      const toggle = workshop.querySelector<HTMLButtonElement>(".stat-reference-toggle")!;
      const upgrade = workshop.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
      const key = (key: string) => upgrade.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
      toggle.click();
      expect(toggle.getAttribute("aria-pressed")).toBe("true");
      upgrade.focus();
      upgrade.value = "2";
      key("Escape");
      expect(upgrade.value).toBe("0");
      expect(document.activeElement).toBe(upgrade);
      expect(entryDetail).toHaveBeenCalledTimes(1);
      upgrade.value = "1";
      upgrade.blur();
      const deltas = () => [...container.querySelectorAll<HTMLElement>(".stat-delta")].map(node => [
        node.closest(".detail-stat")?.querySelector("dt")?.textContent, node.textContent, node.title,
      ]);
      const expected = [
        ["物理", "+20", "基准值 139"], ["火", "+7", "基准值 0"], ["火", "−2.4 百分点", "基准值 34.6%"],
      ];
      await vi.waitFor(() => expect(deltas()).toEqual(expected));
      expect(container.querySelector(".mechanic-card")?.textContent).toContain("火7");
      expect(container.querySelector(".mechanic-card")?.textContent).toContain("魔力15");
      expect(container.querySelector(".stat-reference-note")?.textContent).toContain("已对照 5 项，3 项变化");
      upgrade.focus();
      key("ArrowUp");
      await vi.waitFor(() => expect(container.querySelector(".stat-refresh-status")?.textContent).toContain("恢复上次选择"));
      expect(upgrade.value).toBe("1");
      expect(document.activeElement).toBe(upgrade);
      expect(deltas()).toEqual(expected);
      key("ArrowUp");
      await vi.waitFor(() => expect(container.querySelector(".stat-reference-note")?.textContent).toContain("数值条件不同"));
      expect(entryDetail).toHaveBeenCalledTimes(4);
      expect(container.querySelector(".stat-delta")).toBeNull();
      toggle.click();
      expect(container.querySelector(".stat-reference-note")?.textContent).toBe("");
    } finally {
      dispose();
      history.replaceState(null, "", url);
    }
  });

  it("starts with player stats and offers keyboard navigation to a shareable section", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    const container = document.createElement("main");
    document.body.append(container);
    const updateQuestAnchor = vi.fn();
    const dispose = mountEntryDetailPage(container, {
      entityId: detail.entry.entity_id,
      api: { entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient,
      query: new URLSearchParams("anchor=section-acquisition"), navigate: vi.fn(), updateQuestAnchor,
      currentUrl: () => location.href,
    });
    try {
      await rendered(container);
      const first = container.querySelector<HTMLButtonElement>(".detail-directory button")!;
      const last = container.querySelector<HTMLButtonElement>(".detail-directory button:last-child")!;
      expect(first.getAttribute("aria-controls")).toBe("section-weapon");
      expect(first.textContent).toBe("武器数值");
      expect(container.querySelector("#section-weapon h2")?.textContent).toBe("武器数值");
      expect(container.querySelector("#section-weapon :is(.stat-toolbar, .weapon-workshop)")).toBeNull();
      expect(document.activeElement).toBe(container.querySelector("#section-acquisition"));
      expect(container.querySelector(".detail-directory [aria-current]")?.textContent).toBe("获取");
      first.focus();
      first.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }));
      expect(document.activeElement).toBe(last);
      last.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true }));
      expect(document.activeElement).toBe(first);
      first.click();
      expect(updateQuestAnchor).toHaveBeenLastCalledWith("section-weapon", undefined);
      expect(document.activeElement).toBe(container.querySelector("#section-weapon"));
    } finally { dispose(); container.remove(); }
  });

  it("keeps weapon configuration separate from estimates and full tables", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    const api = new ApiClient({ datasetId: "eldenring", mode: "fixture" });
    detail.profile = "local-full";
    detail.sections = [{
      kind: "weapon", availability: "available", source_refs: [], context: {},
      data: {
        available_affinities: ["standard", "heavy"], available_upgrade_levels: [0, 1],
        stats: [{ affinity: "standard", upgrade_level: 0, projection_version: "p10-equipment-v1",
          context: "shared", game_version: "1.17.1", requirements: { strength: 10 }, attack_power: { physical: 120 } }],
      },
    }];
    const root = document.createElement("main");
    document.body.append(root);
    const dispose = mountEntryDetailPage(root, {
      api, entityId: detail.entry.entity_id, query: new URLSearchParams(), initialDetail: detail,
      matrixAvailable: Promise.resolve(true), navigate: vi.fn(), currentUrl: () => location.href,
    });
    try {
      await vi.waitFor(() => expect(root.querySelector(".workshop-more")).not.toBeNull());
      const panel = openWorkshop(root);
      expect(panel.querySelector(":scope > .stat-toolbar .weapon-upgrade-selector")).not.toBeNull();
      expect(panel.querySelector(".workshop-plans, .smithing, .elemental-weapons")).toBeNull();
      const more = panel.querySelector<HTMLDetailsElement>(":scope > details.workshop-more")!;
      expect(more.open).toBe(false);
      more.querySelector("summary")!.click();
      expect(more.open).toBe(true);
      expect(more.querySelector(".workshop-attributes")).not.toBeNull();
      expect(more.querySelector(".weapon-matrix")).not.toBeNull();
    } finally { dispose(); root.remove(); }
  });

  it("restores the last loaded stats and selection on failed, stale or incomplete refreshes", async () => {
    function weapon(affinity: string, upgrade: number, power: number): EntryDetailResponse {
      const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
      detail.sections = [{
        kind: "weapon", availability: "available", source_refs: [], context: {},
        data: {
          available_affinities: ["standard", "heavy"], available_upgrade_levels: [0, 5],
          stats: [{ affinity, upgrade_level: upgrade, projection_version: "p10-equipment-v1",
            attack_power: { physical: power } }],
        },
      }];
      detail.links = { self: "#", legacy_entity: "#" };
      return detail;
    }
    let stale!: (detail: EntryDetailResponse) => void;
    const delayed = new Promise<EntryDetailResponse>(resolve => { stale = resolve; });
    const entryDetail = vi.fn()
      .mockResolvedValueOnce(weapon("standard", 0, 120))
      .mockResolvedValueOnce(weapon("heavy", 0, 135))
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ ...weapon("heavy", 5, 155), sections: [] })
      .mockResolvedValueOnce(weapon("standard", 5, 160))
      .mockResolvedValueOnce(delayed)
      .mockResolvedValueOnce(weapon("standard", 5, 165))
      .mockRejectedValueOnce(new Error("offline"));
    const { container, dispose } = mount({ entryDetail } as unknown as ApiClient);
    const original = window.location.href;
    try {
      await rendered(container);
      const workshop = openWorkshop(container);
      const affinity = () => workshop.querySelector<HTMLInputElement>(".weapon-affinity-selector input[type=radio]:checked")?.value;
      const pick = (value: string) => workshop.querySelector<HTMLInputElement>(
        '.weapon-affinity-selector label input[type=radio][value="' + value + '"]',
      )!.click();
      const level = workshop.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
      const status = container.querySelector<HTMLElement>(".stat-refresh-status")!;
      const changeLevel = (value: string) => {
        level.value = value;
        level.dispatchEvent(new Event("change"));
      };
      expect(affinity()).toBe("standard");
      pick("heavy");
      await vi.waitFor(() => expect(container.textContent).toContain("135"));
      const confirmed = location.hash;
      expect(confirmed).toContain("affinity=heavy");
      changeLevel("2");
      expect(level.value).toBe("0");
      expect(entryDetail).toHaveBeenCalledTimes(2);
      expect(location.hash).toBe(confirmed);
      for (let i = 0; i < 3; i++) {
        changeLevel("5");
        await vi.waitFor(() => expect(status.textContent).toContain("恢复上次选择"));
        expect([affinity(), level.value]).toEqual(["heavy", "0"]);
        expect(container.textContent).toContain("135");
        expect(location.hash).toBe(confirmed);
      }
      changeLevel("5");
      pick("standard");
      await vi.waitFor(() => expect(container.textContent).toContain("165"));
      stale(weapon("heavy", 5, 155));
      await delayed;
      expect(status.textContent).toBe("");
      expect([affinity(), level.value]).toEqual(["standard", "5"]);
      expect(container.textContent).toContain("165");
      expect(location.hash).toContain("upgrade=5");
      expect(location.hash).not.toContain("affinity=heavy");
      expect(entryDetail).toHaveBeenCalledTimes(7);
      const latest = location.hash;
      pick("heavy");
      await vi.waitFor(() => expect(status.textContent).toContain("恢复上次选择"));
      expect([affinity(), level.value]).toEqual(["standard", "5"]);
      expect(container.textContent).toContain("165");
      expect(location.hash).toBe(latest);
      expect(entryDetail).toHaveBeenCalledTimes(8);
    } finally {
      dispose();
      history.replaceState(null, "", original);
    }
  });

  it("keeps custom Mod affinity names and selects the concrete old link", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    detail.entry.entity_id = "er:weapon:1000500";
    detail.weapon_affinities = { canonical_entity_id: "er:weapon:1000000",source_refs:[],
      variants:[{entity_id:"er:weapon:1000000",label:"普通"},{entity_id:"er:weapon:1000500",label:"龙人"}] };
    const api={entryDetail:vi.fn().mockResolvedValue(detail)} as unknown as ApiClient;
    const {container,navigate,dispose}=mount(api,detail.entry.entity_id);
    await rendered(container);
    const select = openWorkshop(container).querySelector<HTMLSelectElement>(".weapon-affinity-selector select")!;
    expect(container.querySelector('.detail-directory [aria-controls="section-weapon"]')?.textContent).toBe("武器工坊");
    expect(container.querySelector("#section-weapon h2")?.textContent).toBe("武器工坊");
    expect(container.querySelector(".weapon-upgrade-selector")).toBeNull();
    expect(select.selectedOptions[0]?.textContent).toBe("龙人");
    select.value="er:weapon:1000000";
    select.dispatchEvent(new Event("change"));
    expect(navigate).toHaveBeenCalledWith("#/entry/er%3Aweapon%3A1000000");
    dispose();
  });
  it("keeps unclassified NPC records explicit instead of presenting them as a character", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    detail.entry.entity_type = "npc";
    detail.entry.detail_kind = "npc";
    const api={entryDetail:vi.fn().mockResolvedValue(detail)} as unknown as ApiClient;
    const {container,dispose}=mount(api);
    await rendered(container);
    expect(container.querySelector(".entry-badges")?.textContent).toContain("人物与生物");
    dispose();
  });
  it("keeps a concrete reinforcement link selected and navigates to another preserved level", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    detail.entry.entity_id = "er:goods:110";
    detail.entry.detail_kind = "spirit_ash";
    detail.reinforcement = { canonical_entity_id: "er:goods:100", selected_level: 10,
      variants: Array.from({length: 11}, (_, level) => ({ entity_id: `er:goods:${100 + level}`, upgrade_level: level })), source_refs: [] };
    const api = { entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const { container, navigate, dispose } = mount(api, "er:goods:110");
    await rendered(container);
    const select = container.querySelector<HTMLSelectElement>(".reinforcement-selector select")!;
    expect([...select.options].map(option => option.textContent)).toEqual(Array.from({length: 11}, (_, level) => `+${level}`));
    expect(select.selectedOptions[0]?.textContent).toBe("+10");
    select.value = "er:goods:102";
    select.dispatchEvent(new Event("change"));
    expect(navigate).toHaveBeenCalledWith("#/entry/er%3Agoods%3A102");
    dispose();
  });

  it("labels Mod entries by the selected dataset without claiming a base/DLC origin", async () => {
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
    detail.entry.is_dlc = null;
    const api = { datasetId: "convergence", entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.querySelector(".entry-badges")?.textContent).toContain("法魂 Mod");
    expect(container.querySelector(".entry-badges")?.textContent).not.toContain("归属待确认");
    dispose();
  });

  it("orders a character profile before quests, dialogue and relationships", async () => {
    const detail = fixtureEntryDetail("er:character:ranni")!;
    const base = { availability: "partial" as const, context: {}, source_refs: [{ source_id: "game" }] };
    detail.sections.unshift(
      { ...base, kind: "dialogue_archive", data: { conversations: [], menu_options: [], coverage_note: "内部说明" } },
      { ...base, kind: "biography", data: { paragraphs: ["人物简介正文"], attribution: "内部说明" } },
    );
    const { container, dispose } = mount({ entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient, "er:character:ranni");
    await rendered(container);
    const kinds = [...container.querySelectorAll(".detail-sections > [data-section-kind]")].map(node => node.getAttribute("data-section-kind"));
    expect(kinds[0]).toBe("biography");
    expect(container.querySelector("[data-section-kind=dialogue_archive]")).toBeNull();
    expect(container.querySelector("[data-section-kind=dialogue_archive] input")).toBeNull();
    expect(container.textContent).not.toContain("内部说明");
    const relationDisclosure = container.querySelector('[data-widget="relations"]')?.parentElement;
    expect(relationDisclosure?.tagName).toBe("DETAILS");
    expect((relationDisclosure as HTMLDetailsElement).open).toBe(false);
    dispose();
  });

  it("omits quest titles and placeholders when the API omits the section", async () => {
    const detail = fixtureEntryDetail("er:character:ranni")!;
    detail.sections = detail.sections.filter((section) => section.kind !== "questline");
    const api = { entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    expect(container.querySelector('[data-section-kind="questline"]')).toBeNull();
    expect(container.textContent).not.toContain("支线流程");
    expect(container.textContent).toContain("菈妮");
    dispose();
  });

  it.each([
    ["er:weapon:dark-moon-greatsword", "暗月大剑", "武器数值"],
    ["demo:armor:carian-knight", "卡利亚骑士铠甲", "防具数值"],
    ["er:sorcery:rannis-dark-moon", "菈妮的暗月", "法术消耗与需求"],
    ["er:character:ranni", "菈妮", "人物关系"],
    ["demo:creature:black-knife-assassin", "黑刀刺客", "人物关系"],
    ["er:location:moonlight-altar", "月光祭坛", "地点说明"],
    ["demo:material:smithing-stone", "锻造石", "物品用途"],
    ["demo:consumable:flask", "红露滴圣杯瓶", "用于恢复血量的圣杯瓶。"],
    ["demo:item:map", "地图：宁姆格福", "描绘宁姆格福地形的地图。"],
  ])("renders the player-facing fixture for %s", async (entityId, name, sectionTitle) => {
    const { container, dispose } = mount(new ApiClient({ mode: "fixture" }), entityId);
    await rendered(container);
    expect(container.textContent).toContain(name);
    expect(container.textContent).toContain(sectionTitle);
    expect(container.querySelector('[data-section-kind="generic"]')).toBeNull();
    expect(container.textContent).not.toContain("build_id");
    expect(container.textContent).not.toContain("schema_version");
    dispose();
  });

  it("carries the requested stat context without reviving the old version selector", async () => {
    const entryDetail = vi.fn().mockResolvedValue(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const { container, dispose } = mount({ entryDetail } as unknown as ApiClient, undefined,
      new URLSearchParams("version=old&context=pve&upgrade=10&affinity=keen"));
    await rendered(container);
    expect((entryDetail.mock.calls[0]?.[1] as URLSearchParams).toString()).toBe("context=pve&upgrade_level=10&affinity=keen");
    expect(container.querySelector(".detail-controls")).toBeNull();
    for (const label of ["资料条件", "玩法环境", "更新资料", "清除条件", "复制当前链接"]) {
      expect(container.textContent).not.toContain(label);
    }
    dispose();
  });

  it("keeps zero values, folds evidence, and hides internal source identifiers", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const weapon = response.sections.find((section) => section.kind === "weapon")!;
    const stats = weapon.data?.stats as Record<string, unknown>[];
    stats[0]!.weight = 0;
    stats[0]!.fp_cost = 0;
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.textContent).toContain("0 FP");
    expect(container.querySelector("details:not([open])")).not.toBeNull();
    expect(container.textContent).not.toContain("fixture-game-data");
    dispose();
  });

  it("shows item descriptions without mixing fact summaries into the text", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const overview = response.sections.find((section) => section.kind === "overview")!;
    overview.data!.facts = [{ evidence: "不应混入物品说明的事实摘要" }];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.querySelector("[data-section-kind=overview] h2")?.textContent).toBe("物品说明");
    expect(container.textContent).toContain("侍奉卡利亚女王的月之大剑");
    expect(container.textContent).not.toContain("不应混入物品说明的事实摘要");
    dispose();
  });

  it("removes character overview and redundant relation counts while keeping the relation view", async () => {
    const { container, dispose } = mount(new ApiClient({ mode: "fixture" }), "er:character:ranni");
    await rendered(container);
    expect(container.querySelector('[data-section-kind="overview"]')).toBeNull();
    expect(container.querySelector('[data-section-kind="relationship_summary"]')).toBeNull();
    expect(container.querySelector('[data-widget="relations"]')).not.toBeNull();
    expect(container.textContent).not.toContain("相关记录");
    dispose();
  });

  it("does not show an empty item description placeholder", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    response.entry.description = "";
    response.sections.find(section => section.kind === "overview")!.data = { description: "" };
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);
    expect(container.querySelector('[data-section-kind="overview"]')).toBeNull();
    dispose();
  });

  it("shows Chinese acquisition guidance first and keeps English provenance folded", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const acquisition = response.sections.find((section) => section.kind === "acquisition")!;
    const record = (acquisition.data!.records as Record<string, unknown>[])[0]!;
    record.region = "Liurnia";
    record.location = "Liurnia :: Dark Moon Greatsword - near Cathedral of Manus Celes";
    record.region_zh = "湖之利耶尼亚";
    record.location_zh = "玛努斯·瑟利斯大教堂附近";
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);

    const card = container.querySelector<HTMLElement>(".acquisition-card")!;
    expect(card.querySelector(":scope > p")?.textContent).toBe("湖之利耶尼亚 · 玛努斯·瑟利斯大教堂附近");
    const original = card.querySelector<HTMLElement>(".acquisition-original")!;
    expect(original.closest<HTMLDetailsElement>("details.acquisition-details")!.open).toBe(false);
    expect(original.textContent).toContain("Cathedral of Manus Celes");
    dispose();
  });

  it("deduplicates formal aliases and groups English evidence under Chinese evidence", async () => {
    const response = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    response.entry.aliases = ["暗月大剑", "Dark Moon Greatsword", "月之大剑"];
    const evidence = response.sections.find((section) => section.kind === "evidence")!;
    evidence.data!.items = [
      {
        evidence_id: "zh",
        evidence_type: "chunk",
        text: "暗月大剑\n中文说明",
        context_excerpt: "暗月大剑\n中文说明",
        title: "暗月大剑 · 物品说明（简体中文）",
        language: "zh",
        evidence_kind: "物品说明",
        source_summary: "游戏内文本",
        related_entities: [{ entity_id: response.entry.entity_id, name_zh: "暗月大剑", name_en: "Dark Moon Greatsword", role: "当前词条" }],
        source_refs: [],
      },
      {
        evidence_id: "en",
        evidence_type: "chunk",
        text: "Dark Moon Greatsword\nEnglish description",
        context_excerpt: "Dark Moon Greatsword\nEnglish description",
        title: "Dark Moon Greatsword · 物品说明（英文）",
        language: "en",
        evidence_kind: "物品说明",
        source_summary: "游戏内文本",
        related_entities: [{ entity_id: response.entry.entity_id, name_zh: "暗月大剑", name_en: "Dark Moon Greatsword", role: "当前词条" }],
        source_refs: [],
      },
    ];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api);
    await rendered(container);

    expect(container.textContent).toContain("也称：月之大剑");
    expect(container.textContent).not.toContain("也称：暗月大剑");
    expect(container.querySelectorAll(".detail-evidence")).toHaveLength(1);
    expect(container.textContent).toContain("查看英文原文");
    expect(container.querySelector<HTMLAnchorElement>(".detail-evidence__entity")?.getAttribute("href"))
      .toBe("#/entry/er%3Aweapon%3Adark-moon-greatsword");
    dispose();
  });

  it("shows merged variants and expands the complete dialogue text", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    const evidence = response.sections.find((section) => section.kind === "evidence")!;
    evidence.data!.items = [
      {
        evidence_id: "dialogue",
        evidence_type: "chunk",
        text: "第一句。\n第二句。\n第三句。",
        context_excerpt: "第一句。",
        title: "说话者待确认 · 对话片段 · 与魔女菈妮相关（简体中文）",
        language: "zh",
        evidence_kind: "对话片段",
        source_summary: "游戏内简体中文对话 · 角色台词 · 3 条连续记录",
        complete_text: true,
        merged_evidence_count: 3,
        variant_labels: ["锋利", "雷电"],
        related_entities: [{ entity_id: response.entry.entity_id, name_zh: "魔女菈妮", role: "文本关联词条" }],
        source_refs: [],
      },
    ];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);

    expect(container.textContent).toContain("完整对话");
    expect(container.textContent).not.toContain("已合并");
    expect(container.textContent).toContain("锋利");
    expect(container.querySelector(".detail-evidence__dialogue")?.textContent)
      .toBe("第一句。\n第二句。\n第三句。");
    dispose();
  });

  it("does not turn character facts into a generic overview", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    const overview = response.sections.find((section) => section.kind === "overview")!;
    overview.data!.facts = [{ evidence: "人物事实摘要" }];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    expect(container.querySelector("[data-section-kind=overview]")).toBeNull();
    expect(container.textContent).not.toContain("人物事实摘要");
    dispose();
  });

  it("renders ordered quest stages, evidence states, and safe entity links", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    response.sections.splice(response.sections.length - 1, 0, {
      kind: "questline",
      availability: "partial",
      context: { game_version: "1.16", context: "shared", upgrade_level: null, affinity: null },
      source_refs: [{ source_id: "questpath_lang_zh_cn", kind: "fact", revision: "fixture-quest-v1" }],
      reason: "部分阶段尚未有脚本证据",
      data: {
        quest_id: "er:quest:ranni",
        name_zh: "菈妮的旅程",
        name_en: "Ranni's Journey",
        scope: "base_game",
        characters: [{ entity_id: "er:character:ranni", role: "character", name_zh: "菈妮", name_en: "Ranni" }],
        field_evidence: [{ evidence_id: "quest-evidence-1", field_path: "name_zh", level: "guide", source_refs: [] }],
        stages: [{
          stage_id: "er:quest:ranni:stage:s1",
          display_order: 1,
          title_zh: "与菈妮相会",
          title_en: "Meet Ranni",
          recap_zh: "在高塔与她交谈。",
          recap_en: null,
          next_zh: "前往月光祭坛。",
          next_en: null,
          hint_zh: "先完成必要的会面。",
          hint_en: null,
          warning_zh: "部分后续条件尚未验证。",
          warning_en: null,
          script_verification_status: "unverified",
          conditions: [{ condition_id: "condition-1", condition_type: "guide_instruction", summary_zh: "在夜晚与她交谈。", summary_en: null, operator: "unknown", expected_value: null, field_evidence: [] }],
          state_changes: [{ state_change_id: "state-1", state_type: "guide_outcome", operation: "unknown", summary_zh: "旅程继续。", summary_en: null, resulting_value: null, field_evidence: [] }],
          locations: [{ entity_id: "er:location:moonlight-altar", role: "location", name_zh: "月光祭坛", name_en: "Moonlight Altar" }],
          dialogue_links: [{ dialogue_link_id: "dialogue-1", document_id: "talk-internal-001", speaker_attribution: "unknown", speaker: null, field_evidence: [] }],
          rewards: [{ reward_ref_id: "reward-1", name_zh: "奖励待确认", name_en: null, amount: 1, mapping_status: "unmapped", entity: null, field_evidence: [] }],
          transitions: [{ transition_id: "transition-1", from_stage_id: "er:quest:ranni:stage:s1", to_stage_id: "er:quest:ranni:stage:s2", transition_type: "optional", condition_ids: [], branch_group: null, label_zh: "选择分支", label_en: null, field_evidence: [] }],
          field_evidence: [{ evidence_id: "stage-evidence-1", field_path: "title_zh", level: "unknown", source_refs: [] }],
        }],
      },
    });
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);

    const section = container.querySelector<HTMLElement>('[data-section-kind="questline"]')!;
    expect(section.tagName).toBe("DETAILS");
    expect((section as HTMLDetailsElement).open).toBe(false);
    section.querySelector<HTMLElement>("summary")!.click();
    expect((section as HTMLDetailsElement).open).toBe(true);
    const heading = section.querySelector<HTMLElement>(":scope > summary")!;
    expect(heading.textContent).toBe("支线 · 菈妮的旅程");
    expect(heading.title).toBe("Ranni's Journey");
    expect(section.textContent).not.toContain("部分验证");
    expect(section.textContent).toContain("与菈妮相会");
    expect(section.textContent).not.toContain("攻略提示");
    expect(section.textContent).toContain("触发条件");
    expect(section.textContent).toContain("月光祭坛");
    expect(section.querySelector<HTMLAnchorElement>("a.questline-link[href='#/entry/er%3Alocation%3Amoonlight-altar']")?.getAttribute("href"))
      .toBe("#/entry/er%3Alocation%3Amoonlight-altar");
    expect(section.textContent).not.toContain("talk-internal-001");
    expect(section.textContent).not.toContain("er:quest:ranni:stage:s1");
    expect(section.querySelector("ol[aria-label='支线阶段顺序']")).not.toBeNull();
    expect(section.querySelector(".questline-status")).toBeNull();
    dispose();
  });

  it.each([
    ["empty", "暂无支线资料"],
    ["restricted", "当前资料范围未开放"],
    ["unavailable", "支线资料不可用"],
    ["error", "支线资料读取失败"],
  ] as const)("keeps the questline %s state explicit", async (availability, copy) => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    response.sections.push({
      kind: "questline",
      availability,
      context: {},
      source_refs: [],
      reason: "fixture questline state",
      data: null,
    });
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    if (availability === "empty") expect(container.querySelector('[data-section-kind="questline"]')).toBeNull();
    else expect(container.querySelector('[data-section-kind="questline"]')?.textContent).toContain(copy);
    dispose();
  });

  it("survives restricted and unknown sections without exposing raw payloads", async () => {
    const response = structuredClone(fixtureEntryDetail("demo:item:map"));
    const acquisitionIndex = response.sections.findIndex(section => section.kind === "acquisition");
    response.sections[acquisitionIndex] = {
      ...response.sections[acquisitionIndex]!,
      availability: "restricted_by_profile",
      source_refs: [],
      data: null,
      reason: "private/internal/path.json",
    };
    response.sections.push({
      kind: "future_param_dump",
      availability: "available",
      context: {},
      source_refs: [{ source_id: "private-row-99" }],
      data: { secret_raw_param: "do-not-render" },
    });
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "demo:item:map");
    await rendered(container);
    expect(container.textContent).toContain("当前资料范围未开放");
    expect(container.textContent).toContain("其他资料");
    expect(container.textContent).not.toContain("private/internal/path.json");
    expect(container.textContent).not.toContain("do-not-render");
    expect(container.textContent).not.toContain("private-row-99");
    dispose();
  });

  it("shows safe states for missing entries, timeouts, and unsupported schemas", async () => {
    const missing = { entryDetail: vi.fn().mockRejectedValue(new ApiClientError("raw", "http", 404, "not_found")) } as unknown as ApiClient;
    const missingView = mount(missing);
    await vi.waitFor(() => expect(missingView.container.textContent).toContain("没有找到这个词条"));
    expect(missingView.container.textContent).not.toContain("raw");
    expect(missingView.container.querySelector(".entry-error-actions button")).toBeNull();
    missingView.dispose();

    const timeout = { entryDetail: vi.fn().mockRejectedValue(new ApiClientError("raw timeout", "timeout")) } as unknown as ApiClient;
    const timeoutView = mount(timeout);
    await vi.waitFor(() => expect(timeoutView.container.textContent).toContain("加载时间过长"));
    expect(timeoutView.container.querySelector(".entry-error-actions button")?.textContent).toBe("重试");
    timeoutView.dispose();

    const unsupported = fixtureEntryDetail("demo:item:map");
    unsupported.schema_version = "entry-detail-v99";
    const schemaView = mount({ entryDetail: vi.fn().mockResolvedValue(unsupported) } as unknown as ApiClient);
    await vi.waitFor(() => expect(schemaView.container.textContent).toContain("详情加载失败"));
    expect(schemaView.container.textContent).not.toContain("entry-detail-v99");
    schemaView.dispose();
  });

  it.each([401, 403, 404, 408, 422, 429, 503])("offers a way back and only retries transient HTTP errors (%i)", async status => {
    const read = vi.fn().mockRejectedValueOnce(new ApiClientError("private", "http", status))
      .mockResolvedValue(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const { container, dispose } = mount({ entryDetail: read } as unknown as ApiClient);
    try {
      await vi.waitFor(() => expect(container.querySelector(".entry-error-actions a")?.getAttribute("href")).toBe("#/search"));
      expect(container.textContent).not.toContain("private");
      const retry = container.querySelector<HTMLButtonElement>(".entry-error-actions button");
      if ([408, 429, 503].includes(status)) {
        retry!.focus();
        retry!.click();
        retry!.click();
        expect(retry!.ariaDisabled).toBe("true");
        await rendered(container);
        expect(read).toHaveBeenCalledTimes(2);
        expect(document.activeElement).toBe(container.querySelector(".entry-back"));
      } else {
        expect(retry).toBeNull();
        if (status === 401 || status === 403) expect(container.querySelector('a[href="#/home"]')).not.toBeNull();
      }
    } finally { dispose(); container.remove(); }
  });

  it.each([true, false])("holds retry focus through a second failure only while the player stays (%s)", async stays => {
    const read = vi.fn().mockRejectedValue(new ApiClientError("unavailable", "http", 503));
    const { container, dispose } = mount({ entryDetail: read } as unknown as ApiClient);
    const retry = () => container.querySelector<HTMLButtonElement>(".entry-error-actions button");
    try {
      await vi.waitFor(() => expect(retry()).not.toBeNull());
      const button = retry()!;
      button.focus();
      button.click();
      if (!stays) container.querySelector<HTMLAnchorElement>(".entry-error-actions a")!.focus();
      await vi.waitFor(() => expect(retry()).not.toBe(button));
      expect(read).toHaveBeenCalledTimes(2);
      expect(document.activeElement).toBe(stays ? retry() : container.querySelector(".entry-error-actions a"));
    } finally { dispose(); container.remove(); }
  });

  it("aborts an in-flight request when the route is disposed", () => {
    const entryDetail = vi.fn((_entityId: string, _query: URLSearchParams, _signal?: AbortSignal) =>
      new Promise<EntryDetailResponse>(() => undefined));
    const { dispose } = mount({ entryDetail } as unknown as ApiClient);
    const signal = entryDetail.mock.calls[0]?.[2];
    expect(signal).toBeDefined();
    if (!signal) throw new Error("request signal missing");
    expect(signal.aborted).toBe(false);
    dispose();
    expect(signal.aborted).toBe(true);
  });
});

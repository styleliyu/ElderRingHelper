import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { ProvidedAcquisition, ProvidedItem, ProvidedItems, ProvidedMethod } from "../api/provided-items";
import { rememberReading } from "../entry-reading";
import { setLocale } from "../i18n";
import { entryHash, resolveRoute } from "../router";
import { mountEntryDetailPage } from "./page";
import { mountProvidedItems } from "./provided-items";

const owner = "er:npc:100";
const build = "base-1";
const initialUrl = location.href;
const initialHistory = history.state;

function record(i: number, method: ProvidedMethod = "enemy_drop"): ProvidedAcquisition {
  return {
    acquisition_id: "record:" + i, member_id: "er:goods:" + i, source_member_id: owner,
    method, has_conditions: null, location: "Market square", location_zh: "广场",
  };
}

function item(i: number, method: ProvidedMethod = "enemy_drop"): ProvidedItem {
  return { entity_id: "er:goods:" + i, entity_type: "item", name: "物品" + i, name_en: "Item " + i,
    acquisitions: [record(i, method)] };
}

function page(overrides: Partial<ProvidedItems> = {}): ProvidedItems {
  return {
    dataset_id: "eldenring", entity_id: owner, build_id: build, availability: "available",
    total: 1, record_total: 1, methods: { enemy_drop: 1 }, items: [item(1)], next_cursor: null,
    ...overrides,
  };
}

function start(data = page()) {
  const detail = structuredClone(fixtureEntryDetail("demo:creature:black-knife-assassin"));
  detail.entry.entity_id = owner;
  detail.build_id = build;
  detail.links = { self: "#", legacy_entity: "#" };
  const abort = new AbortController();
  const api = {
    datasetId: "eldenring",
    providedItems: vi.fn<ApiClient["providedItems"]>().mockResolvedValue(data),
    entrySummaries: vi.fn<ApiClient["entrySummaries"]>().mockResolvedValue(new Map()),
  };
  const openItem = vi.fn();
  const attach = vi.fn((section: HTMLElement) => document.body.append(section));
  const mount = () => mountProvidedItems({ api, detail, signal: abort.signal, attach, openItem });
  return { api, detail, attach, openItem, mount, abort };
}

const chapter = () => document.querySelector<HTMLElement>(".provided-items")!;
const visible = () => vi.waitFor(() => expect(chapter()).not.toBeNull());
function click(label: string) {
  [...chapter().querySelectorAll("button")].find(el => el.textContent === label)!.click();
}
function filter(method: ProvidedMethod | "") {
  const select = chapter().querySelector("select")!;
  select.value = method;
  select.dispatchEvent(new Event("change"));
}

afterEach(() => {
  document.body.replaceChildren();
  history.replaceState(initialHistory, "", initialUrl);
  setLocale("zh", false);
  vi.restoreAllMocks();
});

describe("items provided by this entry", () => {
  it("reuses the original drops chapter, preserving encounter caveats and any unbound links", async () => {
    const { api, detail, openItem } = start();
    detail.sections = [{
      kind: "drops", availability: "available", context: {}, source_refs: [],
      data: { direction: "creature_to_items", entities: [1, 2].map(i => ({
        entity_id: "er:goods:" + i, entity_type: "item", name_zh: "物品" + i, name_en: "Item " + i,
      })) },
    }];
    const main = document.createElement("main");
    document.body.append(main);
    const mount = (enabled: boolean) => mountEntryDetailPage(main, {
      api: { ...api, entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient,
      currentUrl: () => location.href, navigate: vi.fn(), entityId: owner, query: new URLSearchParams(),
      providedItemsAvailable: Promise.resolve(enabled), openItem,
    });
    let dispose = mount(false);
    try {
      await vi.waitFor(() => expect(main.querySelectorAll(".drop-relation-item")).toHaveLength(2));
      expect(api.providedItems).not.toHaveBeenCalled();
      dispose();
      dispose = mount(true);
      await visible();
      const drops = main.querySelector('[data-section-kind="drops"]')!;
      expect(drops.contains(chapter())).toBe(true);
      expect(drops.textContent).toContain("具体遭遇与阶段尚未核实");
      expect(drops.textContent?.match(/物品1/g)).toHaveLength(1);
      expect(drops.querySelectorAll(".drop-relation-item")).toHaveLength(1);
      expect(drops.querySelector(".drop-relation-item")?.textContent).toContain("物品2");
      const link = chapter().querySelector("a")!;
      expect(link.hash).toBe(entryHash("er:goods:1") + "?anchor=section-acquisition&record=record%3A1&edition=base-1");
      link.click();
      expect(openItem).toHaveBeenCalledWith(link.hash, "record:1", build);
    } finally {
      dispose();
    }
  });

  it("uses the enclosing drops section’s sticky offset when paging without a filter bar", async () => {
    const meta = { total: 21, record_total: 21, methods: { enemy_drop: 21 } };
    const { api, abort, detail, attach } = start(page({ ...meta, items: [item(21)] }));
    api.providedItems.mockResolvedValueOnce(page({
      ...meta, items: Array.from({ length: 20 }, (_, i) => item(i + 1)), next_cursor: "next",
    }));
    const drops = document.createElement("section");
    drops.className = "detail-section";
    drops.innerHTML = '<h2>掉落</h2><ul class="drop-relation-list"></ul>';
    drops.scrollIntoView = vi.fn();
    document.body.append(drops);
    mountProvidedItems({ api, detail, signal: abort.signal, attach, existingDrops: drops });
    await visible();
    expect(chapter().querySelector(".provided-items__head, h2")).toBeNull();
    expect(drops.scrollIntoView).not.toHaveBeenCalled();
    click("下一页");
    await vi.waitFor(() => expect(chapter().querySelector(".provided-items__title")?.textContent).toContain("物品21"));
    expect(document.activeElement).toBe(chapter().querySelector(".provided-items__list"));
    expect(drops.scrollIntoView).toHaveBeenCalledWith({ behavior: "instant", block: "start" });
    expect(attach).not.toHaveBeenCalled();
    abort.abort();
  });

  it("folds fifty records into one item, preserves exact member links and restores the selected record", async () => {
    history.replaceState({ navigation: 12 }, "", entryHash(owner));
    const acquisitions = Array.from({ length: 50 }, (_, i) => ({
      ...record(i), member_id: "er:goods:42", has_conditions: true,
    }));
    const data = page({ record_total: 50, items: [{ ...item(1), acquisitions }] });
    const first = start(data);
    first.mount();
    await visible();
    expect(first.api.providedItems).toHaveBeenCalledWith(owner, build, {
      method: undefined, limit: 20, cursor: undefined,
    }, expect.any(AbortSignal));
    expect(first.api.entrySummaries).toHaveBeenCalledWith(["er:goods:1"], expect.any(AbortSignal), build);
    expect(chapter().querySelector("h2")?.textContent).toBe("可能掉落");
    expect(chapter().querySelector(".provided-items__head")).toBeNull();
    expect(chapter().querySelector("summary")?.textContent).toContain("物品1");
    expect(chapter().textContent).not.toMatch(/件物品|条记录/);
    expect(chapter().querySelectorAll("summary")).toHaveLength(1);
    expect(chapter().querySelectorAll(".provided-items__records li")).toHaveLength(1);
    expect(chapter().textContent).toContain("广场 · 有获取条件");
    const folded = chapter().querySelector("details")!;
    expect(folded.open).toBe(false);
    folded.open = true;
    const links = folded.querySelectorAll("a");
    expect(links).toHaveLength(50);
    const last = links[49]!;
    expect(last.dataset.acquisitionId).toBe("record:49");
    expect(last.dataset.build).toBe(build);
    expect(last.hash).toBe(entryHash("er:goods:42") + "?anchor=section-acquisition&record=record%3A49&edition=base-1");
    const reading = rememberReading(document.body, "eldenring", first.detail, history, location);
    first.openItem.mockImplementation(() => reading.save());
    try {
      last.focus();
      last.click();
      expect(history.state.reading.focus).toBeUndefined();
    } finally {
      reading.dispose();
    }
    expect(first.openItem).toHaveBeenCalledWith(last.hash, "record:49", build);
    expect(history.state.navigation).toBe(12);
    first.abort.abort();
    document.body.replaceChildren();
    start(data).mount();
    await visible();
    expect(chapter().querySelector("details")?.open).toBe(true);
    expect((document.activeElement as HTMLElement).dataset.acquisitionId).toBe("record:49");
  });

  it("opens the requested acquisition beyond the preview and never applies an origin from another build", async () => {
    const { mount, openItem } = start(page({ items: [{ ...item(1), acquisitions: [record(7)] }] }));
    mount();
    await visible();
    chapter().querySelector("a")!.click();
    const [hash, acquisitionId, current] = openItem.mock.calls[0]!;
    const { route } = resolveRoute(hash);
    if (route.kind !== "entry") throw new Error("Expected a member entry");
    const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    detail.entry.entity_id = route.entityId;
    detail.build_id = build;
    detail.links = { self: "#", legacy_entity: "#" };
    detail.sections = [{
      kind: "acquisition", availability: "available", context: {}, source_refs: [],
      data: { records: Array.from({ length: 8 }, (_, i) => ({
        acquisition_id: "record:" + i, acquisition_type: "enemy_drop", location: "Area " + i,
      })) },
    }];
    const main = document.createElement("main");
    document.body.replaceChildren(main);
    const destination = (version: string) => mountEntryDetailPage(main, {
      api: { entryDetail: vi.fn().mockResolvedValue(detail) } as unknown as ApiClient,
      navigate: vi.fn(), currentUrl: () => location.href, entityId: route.entityId, query: route.query,
      acquisitionOrigin: { hash: entryHash(owner), owner: "eldenring", acquisitionId, build: version },
    });
    let dispose = destination("other");
    try {
      await vi.waitFor(() => expect(document.activeElement?.id).toBe("section-acquisition"));
      expect(main.querySelector(".acquisition-record-missing")?.textContent).toContain("当前版本");
      expect(main.querySelectorAll(".acquisition-card")).toHaveLength(5);
      dispose();
      dispose = destination(current);
      await vi.waitFor(() => expect((document.activeElement as HTMLElement).dataset.acquisitionId).toBe("record:7"));
      expect(main.querySelector(".acquisition-card--target")).toBe(document.activeElement);
      expect(main.querySelector(".entry-back")?.getAttribute("href")).toBe(entryHash(owner));
    } finally {
      dispose();
    }
  });

  it("keeps method filters and cursor pages scoped to the same build and provider", async () => {
    setLocale("en", false);
    history.replaceState({}, "", entryHash(owner));
    const items = Array.from({ length: 20 }, (_, i) => item(i, "merchant"));
    const methods = { merchant: 21, boss_reward: 1 };
    const first = page({ total: 22, record_total: 22, items, methods, next_cursor: "all" });
    const shops = page({ total: 21, record_total: 21, items, methods, next_cursor: "shops" });
    const last = page({ total: 21, record_total: 21, items: [item(21, "merchant")], methods });
    const view = start(first);
    view.api.providedItems.mockImplementation(async (_, __, query) => !query.method ? first : query.cursor ? last : shops);
    view.detail.entry.entity_type = "character";
    view.mount();
    await visible();
    expect([...chapter().querySelectorAll("option")].map(o => o.textContent)).toEqual(["All methods", "Shop listings", "Boss rewards"]);
    expect(chapter().querySelector(".provided-items__head strong")).toBeNull();
    expect(chapter().textContent).toContain("Shop listings · Market square · Conditions unconfirmed");
    expect(chapter().textContent).not.toMatch(/[\u4e00-\u9fff]/);
    filter("merchant");
    await vi.waitFor(() => expect(chapter().querySelector("select")?.value).toBe("merchant"));
    expect(document.activeElement).toBe(chapter().querySelector("select"));
    expect(chapter().querySelectorAll(".provided-items__list > li")).toHaveLength(20);
    expect(chapter().textContent).not.toMatch(/\d+ (items?|records?)\b/);
    click("Next");
    await vi.waitFor(() => expect(chapter().textContent).toContain("2 / 2"));
    expect(document.activeElement).toBe(chapter().querySelector(".provided-items__list"));
    expect(chapter().querySelector(".provided-items__title")?.textContent).toBe("Item 21");
    view.abort.abort();
    document.body.replaceChildren();
    const restored = start(last);
    restored.api.providedItems.mockResolvedValueOnce(last).mockResolvedValueOnce(shops);
    restored.mount();
    await visible();
    expect(restored.api.providedItems.mock.calls[0]![2]).toEqual({ method: "merchant", limit: 20, cursor: "shops" });
    click("Previous");
    await vi.waitFor(() => expect(chapter().textContent).toContain("1 / 2"));
    expect(restored.api.providedItems.mock.calls[1]![2]).toEqual({ method: "merchant", limit: 20, cursor: undefined });
    const changed = start();
    changed.detail.build_id = "different";
    changed.mount();
    expect(changed.api.providedItems.mock.calls[0]![2].method).toBeUndefined();
  });

  it("never fetches inapplicable pages and never mounts denied, stale, or aborted data", async () => {
    const skip = start();
    skip.api.datasetId = "another";
    skip.mount();
    skip.api.datasetId = "eldenring";
    skip.detail.entry.entity_type = "item";
    skip.mount();
    expect(skip.api.providedItems).not.toHaveBeenCalled();
    for (const availability of ["empty", "not_applicable", "no_data"] as const) {
      const view = start(page({ availability, total: 0, record_total: 0, methods: {}, items: [] }));
      view.mount();
      await Promise.resolve();
      expect(view.attach).not.toHaveBeenCalled();
    }
    for (const field of ["dataset_id", "entity_id", "build_id"]) {
      const view = start(page({ [field]: "different" }));
      view.mount();
      await Promise.resolve();
      expect(view.attach).not.toHaveBeenCalled();
    }
    const aborted = start();
    aborted.mount();
    aborted.abort.abort();
    const switched = start();
    switched.mount();
    switched.api.datasetId = "other";
    await Promise.resolve();
    expect(aborted.api.providedItems.mock.calls[0]![3]?.aborted).toBe(true);
    expect(document.body.textContent).toBe("");
  });

  it("keeps the latest filter when an older request finishes later and hides revoked data", async () => {
    const methods = { merchant: 1, enemy_drop: 1 };
    const view = start(page({ methods, total: 2, record_total: 2, items: [item(1), item(2, "merchant")] }));
    let finish!: (result: ProvidedItems) => void;
    view.mount();
    await visible();
    view.api.providedItems.mockReturnValueOnce(new Promise(resolve => { finish = resolve; }))
      .mockResolvedValueOnce(page({ methods }))
      .mockResolvedValueOnce(page({ availability: "no_data", total: 0, record_total: 0, items: [], methods: {} }));
    filter("merchant");
    filter("enemy_drop");
    await vi.waitFor(() => expect(chapter().querySelectorAll(".provided-items__title")).toHaveLength(1));
    expect(view.api.providedItems.mock.calls[1]![3]?.aborted).toBe(true);
    finish(page({ methods, items: [item(2, "merchant")] }));
    await Promise.resolve();
    expect(chapter().textContent).not.toContain("物品2");
    filter("");
    await vi.waitFor(() => expect(chapter().hidden).toBe(true));
    expect(chapter().querySelector("a")).toBeNull();
  });

  it("retries failures without leaking internal errors and drops an expired cursor once", async () => {
    const view = start();
    view.api.providedItems.mockRejectedValueOnce(new Error("private detail")).mockResolvedValueOnce(page({
      items: Array.from({ length: 20 }, (_, i) => item(i)), methods: { enemy_drop: 21 },
      total: 21, record_total: 21, next_cursor: "stale",
    })).mockRejectedValueOnce(new ApiClientError("cursor", "http", 409));
    view.mount();
    await visible();
    expect(chapter().textContent).not.toContain("private");
    click("重试");
    await vi.waitFor(() => expect(chapter().textContent).toContain("下一页"));
    click("下一页");
    await vi.waitFor(() => expect(chapter().querySelectorAll(".provided-items__list > li")).toHaveLength(1));
    expect(chapter().querySelector(".provided-items__title")?.textContent).toContain("物品1");
    expect(chapter().querySelector(".provided-items__pages, .provided-items__head")).toBeNull();
    expect(chapter().textContent).not.toMatch(/件物品|条记录/);
    expect(view.api.providedItems.mock.calls.map(call => call[2].cursor)).toEqual([undefined, undefined, "stale", undefined]);
    expect(view.attach).toHaveBeenCalledOnce();
  });
});

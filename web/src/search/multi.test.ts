import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import type { DatasetChoice, PlayerSearchResponse, SearchRequest } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash, selectionHref } from "../router";
import { SavedLibrary, savedToggle } from "../saved";
import type { SearchPosition } from "./cache";
import type { CatalogResponse } from "./catalog";
import { mountMultiSearchPage } from "./multi";
import { DatasetQueries } from "./multi-query";
import { DatasetRequestQueue } from "./multi-queue";
import { GROUP_SIZE, multiSearchHash, readMultiView } from "./multi-state";
import { parseSearchState } from "./state";

const base: DatasetChoice = { id: "eldenring", label: "原版", available: true, scope: "snapshot",
  capabilities: { catalog: true, visual_search: true, content_scope: {
    supported: true, status: "supported", supported_scopes: ["all", "base", "dlc"],
  } } };
const mod: DatasetChoice = { id: "mod", label: "雾之国", label_en: "Mists", available: true, version: "2.1", scope: "overlay" };
const guide: DatasetChoice = { id: "echo-guide", label: "回响", label_en: "Echo", available: true, scope: "excerpt",
  mod_collection: { items: 8, with_facts: 8, illustrated: 3 } };

interface BrowseRequest {
  scope: string; offset: number; limit: number; types: string[];
  sort?: string; acquisition_types?: string[]; illustrated?: boolean;
}
const catalog = (request: BrowseRequest): CatalogResponse => ({
  total: 14, offset: request.offset, limit: request.limit,
  items: [{ id: "weapon:" + request.offset, name: "青剑", name_en: "Blue Sword", type: "weapon", dlc: null }],
  category_counts: { all: 14, armor: 0, weapons: 12, spells: 2 },
  type_counts: { weapon: 12, incantation: 2 },
  facets: { acquisition_types: [{ value: "merchant", count: 4 }], regions: [{ value: "Limgrave", count: 4 }] },
  numeric_fields: { weapon: ["weight"] },
});
function search(id: string, request: SearchRequest): PlayerSearchResponse {
  const page = request.cursor ? 2 : 1;
  const result = (index: number) => ({ display_name: (request.query === "old" ? "旧剑" : "青剑") + index, group_id: "group-" + index,
    entity_id: "entry-" + index, entity_type: "weapon", article_entity_id: "article-" + index });
  return {
    schema_version: "1", build_id: id + "-version", status: "ok", total: 4, weak_results: [],
    groups: [{ name: "weapon", total: 4, results: [result(page * 2 - 1), result(page * 2)] }],
    ordered_result_ids: [`entry-${page * 2}`, `entry-${page * 2 - 1}`],
    next_cursor: page === 1 ? id + "-cursor" : null,
    facet_scope: page === 1 ? "strong_matches" : null,
    facets: page === 1 ? { acquisition_types: [{ value: "merchant", count: 1 }] } : null,
  };
}

function client(id: string) {
  return {
    datasetId: id,
    catalog: vi.fn(async (request: BrowseRequest, _signal?: AbortSignal) => catalog(request)),
    search: vi.fn(async (request: SearchRequest, _signal?: AbortSignal) => search(id, request)),
    visualSearch: vi.fn(async () => ({ dataset_id: id, build_id: "version", cards: [{
      thumbnail: "/item.webp", match: "strong", entries: [{ id: "weapon:1", type: "weapon", name: "青剑" }],
    }] })),
  };
}

function clients() {
  const vanilla = client(base.id), other = client(mod.id), echo = client(guide.id);
  const byId = new Map([vanilla, other, echo].map(api => [api.datasetId, api]));
  const api = { forDataset: vi.fn((id: string) => byId.get(id)) } as unknown as ApiClient;
  return { vanilla, other, echo, api };
}

it.each([
  { dataset_id: undefined }, { dataset_id: "another" }, { build_id: "" }, { build_id: "  " },
  { build_id: undefined }, { build_id: null }, { cards: null }, { cards: "invalid" },
  { cards: [{}] }, { cards: [null] },
  { cards: [{ match: "strong", entries: [{ type: "weapon", id: "er:weapon:erte-guide-abc", name: "异库" }] }] },
])("never caches visual results without the library, version and cards %j", async patch => {
  const { api, vanilla } = clients();
  const state = parseSearchState(new URLSearchParams("q=青剑&mode=visual"));
  const signal = new AbortController().signal;
  const invalid = { dataset_id: base.id, build_id: "version", cards: [], ...patch };
  if (invalid.dataset_id === undefined) Reflect.deleteProperty(invalid, "dataset_id");
  vanilla.visualSearch.mockResolvedValueOnce(invalid as Awaited<ReturnType<typeof vanilla.visualSearch>>);
  const first = new DatasetQueries(api, base);
  await expect(first.request(state, 1, signal)).rejects.toMatchObject({ kind: "invalid-response" });
  const recovered = await new DatasetQueries(api, base).request(state, 1, signal);
  expect(recovered).toMatchObject({ kind: "visual", data: { dataset_id: base.id, build_id: "version" } });
  expect(await first.request(state, 1, signal)).toBe(recovered);
  expect(vanilla.visualSearch).toHaveBeenCalledTimes(2);
});

it("keeps the newer visual result when an older read finishes after a refresh", async () => {
  const { api, vanilla } = clients();
  const state = parseSearchState(new URLSearchParams("q=青剑&mode=visual"));
  const signal = new AbortController().signal;
  let release!: () => void;
  const wait = new Promise<void>(resolve => { release = resolve; });
  const original = vanilla.visualSearch.getMockImplementation()!;
  vanilla.visualSearch.mockImplementationOnce(async () => {
    await wait;
    return { ...await original(), build_id: "previous" };
  });
  const older = new DatasetQueries(api, base).request(state, 1, signal);
  const replacement = await new DatasetQueries(api, base).request(state, 1, signal, true);
  release();
  await older;
  expect(await new DatasetQueries(api, base).request(state, 1, signal)).toBe(replacement);
  expect(vanilla.visualSearch).toHaveBeenCalledTimes(2);
});

it.each(["cached", "pending"])("ties a %s visual read to the original edition", async stage => {
  const { api, vanilla } = clients();
  const state = parseSearchState(new URLSearchParams("q=青剑&mode=visual"));
  const choice = { ...base, version: "first" };
  const signal = new AbortController().signal;
  const first = new DatasetQueries(api, choice);
  const request = first.request(state, 1, signal);
  if (stage === "cached") await request;
  choice.version = "next";
  await expect(stage === "cached" ? first.request(state, 1, signal) : request)
    .rejects.toMatchObject({ kind: "invalid-response" });
  await expect(new DatasetQueries(api, choice).request(state, 1, signal)).resolves.toMatchObject({ kind: "visual" });
  expect(vanilla.visualSearch).toHaveBeenCalledTimes(2);
});

it("rechecks visual availability before a cache hit and after completing the request", async () => {
  const { api, vanilla } = clients();
  const choice = { ...base, capabilities: { ...base.capabilities, visual_search: true } };
  const queries = new DatasetQueries(api, choice);
  const state = parseSearchState(new URLSearchParams("q=青剑&mode=visual"));
  const signal = new AbortController().signal;
  const original = vanilla.visualSearch.getMockImplementation()!;
  vanilla.visualSearch.mockImplementationOnce(async () => {
    choice.capabilities.visual_search = false;
    return original();
  });
  await expect(queries.request(state, 1, signal)).rejects.toBeInstanceOf(Error);
  choice.capabilities.visual_search = true;
  await expect(queries.request(state, 1, signal)).resolves.toMatchObject({ kind: "visual" });
  choice.capabilities.visual_search = false;
  await expect(queries.request(state, 1, signal)).rejects.toBeInstanceOf(Error);
  await expect(new DatasetQueries(api, { ...base, available: false }).request(state, 1, signal)).rejects.toBeInstanceOf(Error);
  expect(vanilla.visualSearch).toHaveBeenCalledTimes(2);
});

it.each(["visual", "search", "catalog", "inventory"])(
  "cancels a pending %s in a child library even when the original selection is restored",
  async mode => {
    const state = parseSearchState(new URLSearchParams(mode === "visual" ? "mode=visual&q=青剑"
      : mode === "search" ? "q=青剑" : ""));
    const choice = { ...mod, capabilities: base.capabilities };
    let pending!: AbortSignal;
    let finish!: () => void;
    let calls = 0;
    const api = new ApiClient({ fetcher: async (url, init) => {
      expect(String(url)).toContain("/datasets/mod/v1/");
      const body = JSON.parse(String(init?.body));
      const payload = mode === "visual" ? { dataset_id: "mod", build_id: "v", cards: [] }
        : mode === "search" ? search("mod", body) : catalog(body);
      if (++calls === 1) {
        pending = init!.signal!;
        await new Promise<void>(resolve => { finish = resolve; });
      }
      return new Response(JSON.stringify(payload));
    } });
    const action = (queries: DatasetQueries) => {
      const signal = new AbortController().signal;
      return mode === "inventory" ? queries.loadInventory(signal) : queries.request(state, 1, signal);
    };
    const first = new DatasetQueries(api, choice);
    const done = action(first).then(() => false, () => true);
    await vi.waitFor(() => expect(finish).toBeTypeOf("function"));
    api.setDataset("eldenring");
    expect(pending.aborted).toBe(false);
    api.setDataset("other");
    api.setDataset("eldenring");
    finish();
    expect(await done).toBe(true);
    expect(pending.aborted).toBe(true);
    expect(await action(first).then(() => false, () => true)).toBe(true);
    expect(calls).toBe(1);
    const next = new DatasetQueries(api, choice);
    const value = await action(next);
    expect(await action(next)).toBe(value);
    expect(calls).toBe(2);
  },
);

it("releases queued and active child requests on a switch without waiting for an unresponsive reader", async () => {
  const queue = new DatasetRequestQueue();
  const holding: (() => void)[] = [];
  const requests: AbortSignal[] = [];
  const api = new ApiClient({ fetcher: async (_url, init) => {
    requests.push(init!.signal!);
    await new Promise<void>(resolve => { holding.push(resolve); });
    return new Response("{}");
  } });
  const removed: number[] = [];
  const state = parseSearchState(new URLSearchParams("q=青剑"));
  const done = Array.from({ length: 6 }, (_, i) => {
    const query = new DatasetQueries(api, { ...mod, id: "other-" + i }, queue);
    return query.request(state, 1, new AbortController().signal).catch(error => {
      if (error.name === "AbortError") removed.push(i);
    });
  });
  try {
    expect(requests).toHaveLength(4);
    api.setDataset("convergence");
    await new Promise(resolve => setTimeout(resolve, 0));
    expect(removed.sort()).toEqual([0, 1, 2, 3, 4, 5]);
    expect(requests).toHaveLength(4);
    expect(requests.every(signal => signal.aborted)).toBe(true);
  } finally {
    holding.forEach(resolve => resolve());
    await Promise.all(done);
  }
});

function largerRegistry() {
  const choices: DatasetChoice[] = Array.from({ length: 10 }, (_, index) => ({
    id: "lib-" + (index + 1), label: "资料库" + (index + 1), available: true, scope: "snapshot",
  }));
  choices[9]!.label = "一".repeat(32);
  const sources = choices.map(choice => client(choice.id));
  const byId = new Map(sources.map(api => [api.datasetId, api]));
  const api = { forDataset: (id: string) => byId.get(id) } as unknown as ApiClient;
  return { apis: { ...clients(), api }, sources, choices };
}

const cleanup: (() => void)[] = [];
function mount(
  query = "", apis = clients(), choices = [base, mod], restored: SearchPosition | null = null,
) {
  const container = document.createElement("main");
  document.body.append(container);
  const ids = choices.map(choice => choice.id);
  const url = new URL("https://test.invalid/?datasets=" + ids.join(",") + "#/search?" + query);
  const move = (hash: string) => { url.hash = hash; };
  const navigate = vi.fn(move), replaceNavigate = vi.fn(move), writePosition = vi.fn();
  const library = new SavedLibrary();
  const copyText = vi.fn(async (_url: string) => {});
  const dispose = mountMultiSearchPage(container, {
    api: apis.api, query: new URLSearchParams(query), choices, navigate, replaceNavigate,
    library, copyText, currentUrl: () => url.href,
    resultActions: dataset => (id, label, entryType) => savedToggle(library, dataset, () => ({ kind: "entry", id, label, entryType })),
    entryHref: (dataset, id) => selectionHref(dataset, ids, entryHash(id)),
    readPosition: () => restored, writePosition,
  });
  const group = (id: string) => container.querySelector<HTMLElement>(`.multi-group[data-dataset-id="${id}"]`)!;
  const click = (selector: string) => container.querySelector<HTMLButtonElement>(selector)!.click();
  const remove = () => { dispose(); container.remove(); };
  cleanup.push(remove);
  return { ...apis, url, navigate, replaceNavigate, writePosition, copyText, library, container, click, group, remove };
}
const tick = () => new Promise(resolve => window.setTimeout(resolve, 0));
afterEach(() => {
  for (const dispose of cleanup.splice(0)) dispose();
  localStorage.clear();
  setLocale("zh", false);
});

describe("name-only browsing across datasets", () => {
  it("uses the native name filter with independent offsets, visible matches and repeatable sorting", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async request => ({
      ...catalog(request), items: [{
        id: "weapon:1", name: "山泉", name_en: "Spring", type: "weapon", dlc: null, matched_name: "泉水大剑",
      }],
    }));
    const { container, other, vanilla, group, navigate } =
      mount("q=大剑&mode=name&per=12&sort=name_desc&page.mod=2&all=1&cursor=old", apis);
    await tick();
    expect(vanilla.catalog.mock.calls.at(-1)?.[0]).toMatchObject({
      query: "大剑", name_only: true, sort: "name_desc", offset: 0, limit: 12,
    });
    expect(other.catalog.mock.calls.at(-1)?.[0]).toMatchObject({
      query: "大剑", name_only: true, sort: "name_desc", offset: 12,
    });
    expect(other.search).not.toHaveBeenCalled();
    expect(vanilla.visualSearch).not.toHaveBeenCalled();
    expect(group("mod").querySelector(".catalog-matched-name")?.textContent).toContain("泉水大剑");
    const sort = container.querySelector<HTMLSelectElement>(".catalog-sort")!;
    expect(sort.hidden).toBe(false);
    sort.value = "name_en_asc";
    sort.dispatchEvent(new Event("change"));
    await tick();
    expect(other.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ query: "大剑", offset: 0, sort: "name_en_asc" });
    expect(navigate.mock.calls.at(-1)?.[0]).toContain("mode=name");
    expect(navigate.mock.calls.at(-1)?.[0]).not.toContain("cursor");
  });

  it("keeps reversed ranges out of every library and disables image search until corrected", async () => {
    const numeric = encodeURIComponent(JSON.stringify({ field: "weight", operator: "between", value: 8, upper: 4 }));
    const book = { ...base, capabilities: { ...base.capabilities, icon_search: true } };
    const { container, vanilla, other, click } = mount("category=weapons&numeric=" + numeric, clients(), [book, mod]);
    const trigger = container.querySelector<HTMLButtonElement>(".icon-trigger")!;
    const save = container.querySelector<HTMLButtonElement>(".search-actions .save-toggle")!;
    const messages = container.querySelector<HTMLElement>(".search-primary .form-error")!;
    const results = container.querySelector<HTMLElement>(".multi-results")!;
    expect(messages.textContent).toContain("下限不能大于上限");
    expect(trigger.disabled).toBe(true);
    expect(save.disabled).toBe(true);
    expect(results.hidden).toBe(true);
    expect(vanilla.catalog).not.toHaveBeenCalled();
    expect(other.catalog).not.toHaveBeenCalled();
    click(".numeric-remove");
    await tick();
    expect(trigger.disabled).toBe(false);
    expect(save.disabled).toBe(false);
    expect(results.hidden).toBe(false);
    expect(messages.hidden).toBe(true);
    expect(vanilla.catalog).toHaveBeenCalled();
    expect(other.catalog).toHaveBeenCalled();
  });

  it("keeps invalid shared name searches out of blank result controls until corrected", async () => {
    const { container, vanilla, other, url } = mount("mode=name&q=" + "月".repeat(201));
    const field = container.querySelector<HTMLInputElement>("[name=query]")!;
    const results = container.querySelector<HTMLElement>(".multi-results")!;
    const alert = container.querySelector<HTMLElement>(".search-primary .form-error")!;
    expect(alert.hidden).toBe(false);
    expect(results.hidden).toBe(true);
    expect(document.activeElement).toBe(field);
    expect(vanilla.catalog).not.toHaveBeenCalled();
    field.value = "短剑";
    field.dispatchEvent(new Event("input", { bubbles: true }));
    field.form!.requestSubmit();
    await tick();
    expect(alert.hidden).toBe(true);
    expect(results.hidden).toBe(false);
    expect(url.hash).toContain("mode=name");
    expect(other.catalog.mock.calls.at(-1)![0]).toMatchObject({ query: "短剑", name_only: true });
  });

  it("preserves a cross-library pair on a temporary registry failure while rechecking it on retry", async () => {
    const apis = clients();
    for (const api of [apis.vanilla, apis.other]) {
      api.catalog.mockImplementation(async request => ({
        ...catalog(request), build_id: api.datasetId, items: [{ id: "er:weapon:1", name: "青剑", type: "weapon", dlc: null }],
      }));
    }
    const registry = vi.fn().mockRejectedValue(new ApiClientError("timeout", "timeout"));
    apis.api.datasets = registry;
    const { container, click } = mount("", apis);
    await tick();
    click("#multi-reading-toggle");
    await tick();
    const [left, right] = container.querySelectorAll<HTMLSelectElement>(".multi-reading__fields select");
    const read = container.querySelector<HTMLButtonElement>(".multi-reading__fields button")!;
    left!.value = "1";
    left!.dispatchEvent(new Event("change"));
    right!.value = "2";
    right!.dispatchEvent(new Event("change"));
    read.focus();
    read.click();
    await tick();
    expect([left!.value, right!.value]).toEqual(["1", "2"]);
    expect(read.disabled).toBe(false);
    expect(document.activeElement).toBe(read);
    expect(container.querySelector(".multi-reading [role=status]")?.textContent).toContain("重试");
    registry.mockResolvedValueOnce({ datasets: [base] });
    read.click();
    await tick();
    expect(registry).toHaveBeenCalledTimes(2);
    expect([left!.value, right!.value]).toEqual(["", ""]);
    expect(read.disabled).toBe(true);
  });

  it("retries only the submitted keyword when clearing a multi-library name filter", async () => {
    const apis = clients();
    for (const api of [apis.vanilla, apis.other]) api.catalog.mockImplementation(async request =>
      request.types.length ? { ...catalog(request), total: 0, items: [] } : catalog(request));
    const { container, url, click, vanilla, other } = mount("mode=name&q=青剑&category=spells&sort=name_asc&per=12", apis);
    await tick();
    expect(container.querySelector(".multi-summary button")?.textContent).toBe("清除筛选");
    const field = container.querySelector<HTMLInputElement>("[name=query]")!;
    field.value = "未提交的草稿";
    click(".multi-summary button");
    await tick();
    expect(field.value).toBe("未提交的草稿");
    expect(url.hash).toContain("mode=name");
    expect(url.hash).not.toContain("category=");
    for (const api of [vanilla, other]) {
      expect(api.catalog.mock.calls.at(-1)![0]).toMatchObject({ query: "青剑", types: [], sort: "name_asc", limit: 12 });
    }
    click(".filter-reset");
    await tick();
    expect(field.value).toBe("");
    expect(url.hash).not.toContain("q=");
  });

  it("names the keyword explicitly when a multi-library miss has no filters to clear", async () => {
    const apis = clients();
    for (const api of [apis.vanilla, apis.other]) api.catalog.mockImplementation(async request =>
      ({ ...catalog(request), total: 0, items: [] }));
    const { container, click, url } = mount("mode=name&q=不存在", apis);
    await tick();
    expect(container.querySelector(".multi-summary button")?.textContent).toBe("清除关键词");
    click(".multi-summary button");
    await tick();
    expect(url.hash).not.toContain("q=");
    expect(url.hash).toContain("mode=name");
    expect(container.querySelector<HTMLInputElement>("[name=query]")?.value).toBe("");
  });

  it("offers a full-text retry only when the visible name results are empty", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async request => ({ ...catalog(request), total: 0, items: [] }));
    const { container, click, group, navigate } = mount("q=剑&mode=name&show=mod", apis);
    const retry = () => [...container.querySelectorAll<HTMLButtonElement>(".multi-summary button")]
      .find(button => button.textContent === "用综合搜索查找");
    await tick();
    expect(retry()).toBeDefined();
    click("#dataset-tab-all");
    await tick();
    expect(retry()).toBeUndefined();
    expect(group(base.id).querySelector(".result-link")?.textContent).toBe("青剑");
    click("#dataset-tab-mod");
    await tick();
    retry()!.click();
    await tick();
    expect(navigate.mock.calls.at(-1)?.[0]).not.toContain("mode=name");
    expect(apis.other.search.mock.calls.at(-1)?.[0].query).toBe("剑");
    expect(group(mod.id).querySelector(".result-link")?.textContent).toBe("青剑2");
  });

  it("folds empty appearance groups and offers one text search for the same words", async () => {
    const apis = clients();
    for (const api of [apis.vanilla, apis.other]) {
      api.visualSearch.mockResolvedValue({ dataset_id: api.datasetId, build_id: "version", cards: [] });
    }
    const { container, group, navigate, click } = mount("q=制作笔记&mode=visual", apis,
      [base, { ...mod, capabilities: base.capabilities }]);
    await tick();
    const switcher = '[data-action="switch-to-text"]';
    expect(container.querySelectorAll(switcher)).toHaveLength(1);
    expect(container.querySelectorAll(".multi-misses button:not([hidden])")).toHaveLength(2);
    for (const api of [apis.vanilla, apis.other]) {
      expect(group(api.datasetId).hidden).toBe(true);
      expect(group(api.datasetId).textContent).not.toContain("切回综合搜索");
      expect(api.search).not.toHaveBeenCalled();
    }
    click(switcher);
    await tick();
    expect(navigate.mock.calls.at(-1)?.[0]).not.toContain("mode=visual");
    expect(container.querySelector(switcher)).toBeNull();
    for (const api of [apis.vanilla, apis.other]) {
      expect(api.search.mock.calls[0]?.[0].query).toBe("制作笔记");
      expect(group(api.datasetId).hidden).toBe(false);
    }
  });

  it("keeps name and ranked caches separate and does not repeat a primary name as an alias", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async request => ({
      ...catalog(request),
      items: [{ id: "weapon:1", name: "青剑", name_en: "Blue Sword", matched_name: "Blue Sword",
        type: "weapon", dlc: null }],
    }));
    const { group, remove } = mount("q=Blue&mode=name", apis);
    await tick();
    expect(group("mod").querySelector(".catalog-matched-name")).toBeNull();
    remove();
    const { other } = mount("q=Blue", apis);
    await tick();
    expect(other.search.mock.calls[0]?.[0]).toMatchObject({ query: "Blue", limit: 80, limit_per_group: 6 });
  });
});

describe("page size for each selected library", () => {
  it.each(["", "per=0", "per=012", "per=-1", "per=24.5", "per=9000", "per=12&per=24"])(
    "keeps the original six-entry pages for %s", params => {
      const ids = [base.id, mod.id];
      const query = new URLSearchParams(params);
      query.set("page.mod", "2");
      const view = readMultiView(query, ids);
      expect(view.per).toBe(6);
      expect(multiSearchHash(view, ids)).toBe("#/search?page.mod=2");
    },
  );

  it("resets all offsets when changing size while keeping the scope, order and visible library", async () => {
    const { container, navigate, vanilla, other } = mount("sort=name_desc&show=mod&page.mod=2&page.eldenring=2");
    await tick();
    const size = container.querySelector<HTMLSelectElement>("#multi-size")!;
    expect(size.value).toBe("6");
    for (const n of [24, 12, 6]) {
      size.value = String(n);
      size.dispatchEvent(new Event("change"));
      await tick();
      const params = new URLSearchParams(navigate.mock.calls.at(-1)![0].split("?")[1]);
      expect(params.get("per")).toBe(n === 6 ? null : String(n));
      expect(params.get("sort")).toBe("name_desc");
      expect(params.get("show")).toBe("mod");
      expect(params.has("page.mod") || params.has("page.eldenring")).toBe(false);
      for (const api of [vanilla, other]) {
        expect(api.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ offset: 0, limit: n, sort: "name_desc" });
      }
    }
  });

  it("keeps neighboring prefetches, cached results and cursor chains scoped to their original size", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async request => ({
      ...catalog(request), total: 201, items: Array.from({ length: request.limit }, (_, i) => ({
        id: "item:" + (request.offset + i), name: "测试", type: "item", dlc: null, name_en: "Test",
      })),
    }));
    const queries = new DatasetQueries(apis.api, mod);
    const state = parseSearchState(new URLSearchParams());
    const signal = new AbortController().signal;
    for (const [per, page, offset] of [[12, 2, 12], [12, 3, 24], [24, 2, 24], [6, 2, 6]] as const) {
      const result = await queries.request(state, page, signal, false, per);
      if (result.kind !== "catalog") throw new Error("Expected catalog");
      expect(result.data.items).toHaveLength(per);
      expect(result.data.items[0]?.id).toBe("item:" + offset);
      expect(result.data.offset).toBe(offset);
    }
    expect(apis.other.catalog).toHaveBeenCalledTimes(3);
    for (const per of [12, 24, 12] as const) {
      await queries.request({ ...state, query: "blade" }, 2, signal, false, per);
    }
    expect(apis.other.search.mock.calls.map(([body]) => [body.limit_per_group, body.cursor])).toEqual([
      [12, null], [12, "mod-cursor"], [24, null], [24, "mod-cursor"],
    ]);
  });

  it("shares pages for two minutes only within the same application and edition", async () => {
    const first = clients(), second = clients();
    const state = parseSearchState(new URLSearchParams("q=blue"));
    const signal = new AbortController().signal;
    const read = (api = first.api, edition = mod) => new DatasetQueries(api, edition).request(state, 1, signal);
    const clock = vi.spyOn(Date, "now").mockReturnValue(100);
    try {
      const page = await read();
      clock.mockReturnValue(120_099);
      expect(await read()).toBe(page);
      expect(await read(second.api)).not.toBe(page);
      expect(await read(first.api, { ...mod, version: "2.2" })).not.toBe(page);
      expect(first.other.search).toHaveBeenCalledTimes(2);
      expect(second.other.search).toHaveBeenCalledTimes(1);
      clock.mockReturnValue(120_100);
      expect(await read()).not.toBe(page);
      expect(first.other.search).toHaveBeenCalledTimes(3);
    } finally { clock.mockRestore(); }
  });

  it("refreshes a single cursor chain without losing neighboring queries", async () => {
    const { api, other } = clients();
    const queries = new DatasetQueries(api, mod), signal = new AbortController().signal;
    const state = parseSearchState(new URLSearchParams("q=blue"));
    const next = { ...state, query: "green" };
    const old = await queries.request(state, 2, signal);
    const neighbor = await queries.request(next, 2, signal);
    await queries.request(state, 1, signal, true);
    expect(await queries.request(state, 2, signal)).not.toBe(old);
    expect(await queries.request(next, 2, signal)).toBe(neighbor);
    expect(other.search.mock.calls.map(([request]) => [request.query, request.cursor])).toEqual([
      ["blue", null], ["blue", "mod-cursor"], ["green", null], ["green", "mod-cursor"],
      ["blue", null], ["blue", "mod-cursor"],
    ]);
  });

  it("rejects impossible offsets and leaves visual results unpaged", async () => {
    const ids = [base.id, mod.id];
    const params = new URLSearchParams("per=24&page.mod=41668&page.eldenring=41667");
    expect(multiSearchHash(readMultiView(params, ids), ids)).toBe("#/search?per=24&page.eldenring=41667");
    const { container, vanilla } = mount("q=Sword&mode=visual&per=24&page.mod=2");
    await tick();
    expect(container.querySelector<HTMLSelectElement>("#multi-size")!.hidden).toBe(true);
    expect(vanilla.visualSearch).toHaveBeenCalledTimes(1);
  });
});

describe("dynamic dataset selections", () => {
  it("promotes a selected library and a manual retry past slow peers and cancels the queue on exit", async () => {
    const { apis, sources, choices } = largerRegistry();
    const finish: (() => void)[] = [];
    for (const source of sources.slice(0, 4)) {
      source.catalog.mockImplementationOnce(request => new Promise(resolve => {
        finish.push(() => resolve(catalog(request)));
      }));
    }
    sources[9]!.catalog.mockRejectedValueOnce(new ApiClientError("Timeout", "timeout"));
    const { container, click, group, remove } = mount("", apis, choices);
    expect(finish).toHaveLength(4);
    expect(sources.slice(4).every(source => !source.catalog.mock.calls.length)).toBe(true);
    expect(container.querySelectorAll(".multi-tab[data-dataset-id]")).toHaveLength(10);
    const picker = container.querySelector<HTMLSelectElement>(".multi-source")!;
    expect(picker.length).toBe(11);
    click("#dataset-tab-lib-10");
    await tick();
    expect(group("lib-10").dataset.status).toBe("error");
    expect(picker.selectedOptions[0]?.text).toBe(group("lib-10").querySelector("h3")?.textContent);
    click("#multi-next");
    await tick();
    expect(picker.value).toBe("");
    click("#dataset-results-lib-10 .multi-group__notice button");
    await tick();
    expect(group("lib-10").dataset.status).toBe("ready");
    expect(group("lib-5").dataset.status).toBe("loading");
    click("#multi-previous");
    await tick();
    expect(picker.title).toBe(choices[9]!.label);
    const tab = container.querySelector("#dataset-tab-lib-10")!;
    expect(tab.querySelector(".multi-tab__name")?.textContent).toBe(choices[9]!.label);
    expect(tab.textContent).toBe(choices[9]!.label);
    expect(tab.getAttribute("aria-label") ?? tab.textContent).toBe(choices[9]!.label);
    const link = group("lib-10").querySelector<HTMLAnchorElement>(".result-link")!;
    expect(new URL(link.href).searchParams.get("datasets")).toBe(choices.map(choice => choice.id).join(","));
    remove();
    finish.forEach(release => release());
    await tick();
    expect(sources.slice(4, 9).every(source => !source.catalog.mock.calls.length)).toBe(true);
    expect(sources[9]!.catalog).toHaveBeenCalledTimes(2);
  });

  it("preserves keyboard focus in the open issue list when a slower library finishes", async () => {
    const apis = clients();
    let release!: () => void;
    apis.vanilla.catalog.mockImplementationOnce(request => new Promise(resolve => {
      release = () => resolve(catalog(request));
    }));
    apis.other.catalog.mockRejectedValueOnce(new ApiClientError("Timeout", "timeout"));
    const { container, click } = mount("", apis, [base, mod, guide]);
    await tick();
    expect(container.querySelector(".multi-progress")?.textContent).toContain("1/3");
    container.querySelector<HTMLDetailsElement>(".multi-coverage")!.open = true;
    container.querySelector<HTMLButtonElement>("#multi-issue-mod")!.focus();
    release();
    await tick();
    expect(document.activeElement?.id).toBe("multi-issue-mod");
    expect(container.querySelector(".multi-progress")?.textContent).toContain("2/3");
    click("#multi-retry");
    await tick();
    expect(container.querySelectorAll('.multi-group[data-status="ready"]')).toHaveLength(3);
    expect(container.querySelector(".multi-progress.is-complete")?.textContent).toBe("检索完成");
    expect(apis.other.catalog).toHaveBeenCalledTimes(2);
    expect(apis.echo.catalog).toHaveBeenCalledOnce();
  });

  it("keeps quick categories, save and refreshed facet controls independently addressable", async () => {
    const apis = clients();
    let release!: () => void;
    apis.vanilla.search.mockImplementationOnce(request => new Promise(resolve => {
      release = () => resolve(search(base.id, request));
    }));
    const { container } = mount("q=月隐", apis, [base, mod, guide]);
    const form = container.querySelector("form")!;
    const shortcut = form.querySelector<HTMLButtonElement>('button[data-category="all"]')!;
    const save = form.querySelector<HTMLButtonElement>(".save-toggle")!;
    const unique = () => {
      const ids = [...form.querySelectorAll("[id]")].map(el => el.id);
      expect(new Set(ids).size).toBe(ids.length);
      for (const control of [shortcut, save]) expect(document.getElementById(control.id)).toBe(control);
    };
    await tick();
    unique();
    const facet = form.querySelector<HTMLInputElement>('[name=acquisition_types][value=merchant]')!;
    facet.closest("details")!.open = true;
    facet.focus();
    const target = facet.id;
    release();
    await tick();
    unique();
    expect(document.activeElement).toBe(document.getElementById(target));
    expect(document.activeElement?.closest("details")?.open).toBe(true);
    shortcut.focus();
    shortcut.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    expect(document.activeElement).toBe(form.querySelector(".category-quick button:not([hidden]):not([data-category=all])"));
    expect(save.getAttribute("aria-pressed")).toBe("false");
  });

  it("applies filters to all ten libraries without losing the last selected source", async () => {
    const { apis, sources, choices } = largerRegistry();
    const { container, click, navigate } = mount("show=lib-10", apis, choices);
    click("[name=illustrated]");
    await tick();
    expect(container.querySelectorAll('.multi-group[data-status="ready"]')).toHaveLength(10);
    expect(container.querySelector(".multi-progress.is-complete")?.textContent).toBe("检索完成");
    expect(navigate).toHaveBeenLastCalledWith("#/search?illustrated=1&show=lib-10");
    for (const source of sources) expect(source.catalog.mock.calls.at(-1)?.[0].illustrated).toBe(true);
  });

  it("drops queued and active work on a new search, ahead of optional category lookups", async () => {
    const { apis, sources, choices } = largerRegistry();
    const order: string[] = [];
    const late: (() => void)[] = [];
    for (const source of sources) {
      source.search.mockImplementation(async request => {
        const response = search(source.datasetId, request);
        if (request.query === "old") {
          return new Promise<PlayerSearchResponse>(resolve => late.push(() => resolve({ ...response, total: 99 })));
        }
        order.push(source.datasetId);
        return response;
      });
      source.catalog.mockImplementation(async request => {
        order.push("metadata");
        return catalog(request);
      });
    }
    const { container } = mount("q=old", apis, choices);
    expect(late).toHaveLength(4);
    container.querySelector<HTMLInputElement>("[name=query]")!.value = "new";
    container.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await tick();
    expect(order.slice(0, 10)).toEqual(choices.map(choice => choice.id));
    expect(order.slice(10)).toEqual(Array(10).fill("metadata"));
    expect(late).toHaveLength(4);
    for (const source of sources.slice(0, 4)) expect(source.search.mock.calls[0]?.[1]?.aborted).toBe(true);
    late.forEach(release => release());
    await tick();
    expect([...container.querySelectorAll(".multi-group .result-link")].map(link => link.textContent))
      .toEqual(choices.flatMap(() => ["青剑2", "青剑1"]));
    expect(container.querySelectorAll('.multi-group[data-status="ready"]')).toHaveLength(10);
    expect(container.querySelector(".multi-progress.is-complete[role=status]")?.textContent).toBe("检索完成");
    expect(container.querySelector(".multi-heading .count-badge")).toBeNull();
  });

  it("loads a deep-linked group first and rejects obsolete pages without consuming search slots", async () => {
    const { apis, sources, choices } = largerRegistry();
    const { group } = mount("q=blue&show=lib-10&page.lib-9=999", apis, choices);
    expect(sources[9]!.search.mock.invocationCallOrder[0]!).toBeLessThan(sources[0]!.search.mock.invocationCallOrder[0]!);
    await tick();
    expect(sources[8]!.search).not.toHaveBeenCalled();
    expect(group("lib-9").dataset.status).toBe("error");
    expect(group("lib-9").textContent).toContain("返回第一页");
    expect(group("lib-10").dataset.status).toBe("ready");
  });
});

describe("multi-page lifecycle", () => {
  it("normalizes escaped spaces before remembering controls in the current history entry", async () => {
    const { url, container, replaceNavigate, navigate, writePosition } = mount("q=moon%20veil");
    await tick();
    expect(replaceNavigate).toHaveBeenCalledExactlyOnceWith("#/search?q=moon+veil");
    expect(navigate).not.toHaveBeenCalled();
    const input = container.querySelector<HTMLInputElement>("[name=query]")!;
    expect(input.value).toBe("moon veil");
    input.focus();
    expect(writePosition).toHaveBeenLastCalledWith({ hash: url.hash, focus: input.id, scrollY: 0 });
  });

  async function pendingPage() {
    const page = mount("q=blue&show=mod");
    await tick();
    let release!: () => void;
    page.other.search.mockImplementationOnce(request => new Promise(resolve => {
      release = () => resolve(search(mod.id, request));
    }));
    page.click("#dataset-results-mod .multi-pages button:last-child");
    return { ...page, release };
  }

  it.each(["#/entry/article-2", "#/search?q=other", "?datasets=mod,eldenring#/search?q=blue&show=mod"])(
    "ignores a page response after the address changes to %s but before unmount", async destination => {
      const { url, group, navigate, replaceNavigate, release } = await pendingPage();
      const link = group(mod.id).querySelector<HTMLElement>(".result-link")!;
      link.focus();
      const next = new URL(destination, url);
      url.href = next.href;
      release();
      await tick();
      expect(url.href).toBe(next.href);
      expect(navigate).not.toHaveBeenCalled();
      expect(replaceNavigate).not.toHaveBeenCalled();
      expect(document.activeElement).toBe(link);
    },
  );

  it("keeps a late hidden page without an extra history step or a stale position hash", async () => {
    const { click, container, group, navigate, replaceNavigate, writePosition, release } = await pendingPage();
    const tab = container.querySelector<HTMLButtonElement>("#dataset-tab-eldenring")!;
    tab.focus();
    tab.click();
    release();
    await tick();
    const hash = "#/search?q=blue&show=eldenring&page.mod=2";
    expect(navigate).toHaveBeenCalledExactlyOnceWith("#/search?q=blue&show=eldenring");
    expect(replaceNavigate).toHaveBeenCalledExactlyOnceWith(hash);
    expect(writePosition).toHaveBeenLastCalledWith({ hash, focus: tab.id, scrollY: 0 });
    expect(document.activeElement).toBe(tab);
    click("#dataset-tab-mod");
    expect(navigate).toHaveBeenLastCalledWith("#/search?q=blue&show=mod&page.mod=2");
    expect(group(mod.id).querySelector(".result-link")?.textContent).toBe("青剑4");
  });

  it.each(["dataset-tab-eldenring", "multi-previous", "wheel"])(
    "restores a scrolled tab only when the visible group's results can scroll (%s)", async action => {
      const apis = clients();
      let finish!: () => void;
      apis.vanilla.catalog.mockImplementationOnce(() => new Promise(() => {}));
      apis.other.catalog.mockImplementationOnce(request => new Promise(resolve => {
        finish = () => resolve(catalog(request));
      }));
      const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
      const saved = { hash: "#/search?show=mod", scrollY: 413, focus: action === "wheel" ? "multi-previous" : action };
      const { container } = mount("show=mod", apis, [base, mod], saved);
      await tick();
      expect(scroll).not.toHaveBeenCalled();
      if (action === "wheel") container.dispatchEvent(new Event("wheel"));
      finish();
      await tick();
      if (action === "wheel") {
        expect(scroll).not.toHaveBeenCalled();
        expect(document.activeElement).toBe(document.body);
      } else {
        expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: saved.scrollY, behavior: "instant" });
        expect(document.activeElement?.id).toBe(saved.focus);
      }
    },
  );

  it.each([
    ["per=12&page.eldenring=2", ".catalog-page-jump input", "per=12&page.eldenring=2&page.mod=2"],
    ["q=blue&show=mod", ".multi-pages button:last-child", "q=blue&show=mod&page.mod=2"],
  ])("returns to the originating pager after leaving %s", async (query, selector, next) => {
    const first = mount(query);
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    await tick();
    const trigger = first.group("mod").querySelector<HTMLElement>(selector)!;
    const sibling = first.group("eldenring").querySelector<HTMLElement>(selector)!;
    expect(trigger.id).not.toBe(sibling.id);
    vi.stubGlobal("scrollY", 860);
    try {
      if (trigger instanceof HTMLInputElement) {
        trigger.focus();
        trigger.value = "2";
        trigger.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
      } else trigger.click();
    } finally {
      vi.unstubAllGlobals();
    }
    await tick();
    expect(first.navigate).toHaveBeenLastCalledWith("#/search?" + next);
    const previous = first.writePosition.mock.calls.filter(([saved]) => saved.hash === "#/search?" + query).at(-1)?.[0];
    expect(previous).toMatchObject({ focus: trigger.id, scrollY: 860 });
    expect(document.activeElement).toBe(first.group("mod").querySelector("h3"));
    first.remove();

    // A changed card count must not move focus to a different button in the group.
    const apis = clients();
    apis.other.catalog.mockImplementation(async request => {
      const page = catalog(request);
      page.items.push({ ...page.items[0]!, id: "weapon:extra" });
      return page;
    });
    const back = mount(query, apis, [base, mod], previous);
    await tick();
    expect(document.activeElement).toBe(back.group("mod").querySelector(selector));
    expect(scroll).toHaveBeenCalledWith({ top: previous.scrollY, behavior: "instant" });
    expect(back.navigate).not.toHaveBeenCalled();
  });

  it("keeps both catalog page numbers but only focuses the most recent page action", async () => {
    const { click, vanilla, navigate, group, writePosition } = mount();
    await tick();
    let release!: () => void;
    vanilla.catalog.mockImplementationOnce(request => new Promise(resolve => {
      release = () => resolve(catalog(request));
    }));
    click("#dataset-results-eldenring .catalog-pagination button:nth-of-type(2)");
    click("#dataset-results-mod .catalog-pagination button:nth-of-type(2)");
    await tick();
    expect(document.activeElement?.id).toBe("dataset-title-mod");
    release();
    await tick();
    expect(navigate).toHaveBeenLastCalledWith("#/search?page.eldenring=2&page.mod=2");
    expect(writePosition.mock.calls.at(-1)?.[0]).toMatchObject({
      hash: "#/search?page.mod=2", focus: "dataset-title-mod",
    });
    expect(group("eldenring").querySelector<HTMLElement>(".result-link")?.dataset.entityId).toBe("weapon:6");
    expect(document.activeElement?.id).toBe("dataset-title-mod");
  });

  it("finishes a search page without pulling focus away from the next draft", async () => {
    const { click, other, group, container } = mount("q=blue&illustrated=1");
    await tick();
    let release!: () => void;
    other.search.mockImplementationOnce(request => new Promise(resolve => {
      release = () => resolve(search("mod", request));
    }));
    click("#dataset-results-mod .multi-pages button:last-child");
    const input = container.querySelector<HTMLInputElement>("[name=query]")!;
    input.focus();
    input.value = "unfinished";
    input.dispatchEvent(new Event("input", { bubbles: true }));
    release();
    await tick();
    expect(group("mod").querySelector(".result-link")?.textContent).toBe("青剑4");
    expect(other.search.mock.calls.at(-1)?.[0].catalog_filters).toMatchObject({ illustrated: true });
    expect(input.value).toBe("unfinished");
    expect(document.activeElement?.id).toBe(input.id);
  });

  it("does not keep the last browsed page of entries in the inventory cache", async () => {
    const { api, other } = clients();
    const queries = new DatasetQueries(api, mod);
    const signal = new AbortController().signal;
    const state = parseSearchState(new URLSearchParams());
    const result = await queries.request(state, 2, signal);
    expect(result.kind === "catalog" && result.data.items[0]?.id).toBe("weapon:6");
    expect(queries.inventory).toMatchObject({ offset: 0, limit: 1, items: [], total: 14 });
    expect((await queries.loadInventory(signal)).type_counts?.weapon).toBe(12);
    expect(other.catalog).toHaveBeenCalledOnce();
  });

  it.each(["illustrated=1", "q=blue&illustrated=1"])("leaves a valid cached page intact when a refresh is abandoned (%s)", async query => {
    const apis = clients();
    const first = mount(query, apis);
    await tick();
    let late!: () => void;
    if (query.startsWith("q=")) {
      apis.other.search.mockImplementationOnce(request => new Promise(resolve => {
        late = () => resolve({ ...search("mod", { ...request, query: "old" }), total: 99 });
      }));
    } else {
      apis.other.catalog.mockImplementationOnce(request => new Promise(resolve => {
        late = () => resolve({ ...catalog(request), total: 99, items: [{ id: "stale", name: "旧剑", type: "weapon", dlc: null }] });
      }));
    }
    first.click("#dataset-refresh-mod");
    first.remove();
    const back = mount(query, apis);
    late();
    await tick();
    const method = query.startsWith("q=") ? apis.other.search : apis.other.catalog;
    expect(method.mock.calls[1]?.[1]?.aborted).toBe(true);
    expect(method).toHaveBeenCalledTimes(2);
    expect(back.group("mod").dataset.status).toBe("ready");
    expect(back.group("mod").querySelector(".result-link")?.textContent).toBe(query.startsWith("q=") ? "青剑2" : "青剑");
    expect(back.group("mod").textContent).not.toContain("旧剑");
    expect(back.group("mod").querySelector(".multi-group__count")).toBeNull();
    expect(back.container.querySelector(".multi-retry")).toBeNull();
  });
});

describe("multi-dataset catalog", () => {
  it("preserves the correct member, mode, level and affinity when re-scoping matched links", async () => {
    const apis = clients();
    apis.other.search.mockImplementation(async request => {
      const response = search("mod", request);
      const match = response.groups[0]!.results[0]!;
      match.matching_configurations = [
        { entity_id: match.entity_id, affinity: "heavy", upgrade_level: 12, context: "shared" },
        { entity_id: match.entity_id, affinity: "cold", upgrade_level: 12, context: "pve" },
        { entity_id: "some-other-member", affinity: "heavy", upgrade_level: 15, context: "pvp" },
      ];
      return response;
    });
    const { group } = mount("q=青剑", apis);
    await vi.waitFor(() => expect(group("mod").querySelectorAll(".result-configuration-link")).toHaveLength(2));
    const links = [...group("mod").querySelectorAll<HTMLAnchorElement>(".result-configuration-link")];
    const title = links[0]!.closest("li")!.querySelector<HTMLAnchorElement>(".result-link")!;
    expect(title.href).toBe(links[0]!.href);
    expect(title.hash).toBe("#/entry/entry-1?context=shared&upgrade=12&affinity=heavy");
    expect(links[1]?.hash).toBe("#/entry/entry-1?context=pve&upgrade=12&affinity=cold");
    for (const link of links) {
      expect(new URL(link.href).searchParams.get("dataset")).toBe("mod");
      expect(new URL(link.href).searchParams.get("datasets")).toBe("eldenring,mod");
    }
  });

  it("separates identical IDs, merges real coverage and saves each entry under its owner", async () => {
    const { container, group, library, click } = mount();
    await tick();
    expect(container.querySelector(".multi-heading h2")?.textContent).toBe("浏览词条");
    expect(container.querySelectorAll('.multi-group[data-status="ready"]')).toHaveLength(2);
    expect(container.querySelector(".multi-counts")?.textContent).toBe("浏览词条检索完成");
    expect(container.querySelector(".multi-heading .count-badge, .multi-group__count, .multi-tab__count")).toBeNull();
    expect(group("mod").querySelector(".multi-group__info")?.textContent).toContain("2.1");
    expect(container.querySelector<HTMLInputElement>("[value=weapons]")?.disabled).toBe(false);
    expect(container.querySelector<HTMLElement>("button[data-category=weapons]")?.hidden).toBe(false);
    expect(container.querySelector("[value=armor]")?.closest("label")?.hidden).toBe(true);
    const facets = container.querySelector(".catalog-facets");
    expect(facets?.textContent).toContain("购买");
    expect(facets?.textContent).toContain("宁姆格福");
    expect(facets?.textContent).not.toMatch(/\(\d+\)/);
    const links = [...container.querySelectorAll<HTMLAnchorElement>(".result-link")];
    expect(links).toHaveLength(2);
    expect(links[0]!.id).not.toBe(links[1]!.id);
    expect(new URL(links[1]!.href).searchParams.get("dataset")).toBe("mod");
    expect(new URL(links[1]!.href).searchParams.get("datasets")).toBe("eldenring,mod");
    click("#dataset-results-mod .save-toggle");
    expect(library.list("mod")[0]?.id).toBe("weapon:0");
    expect(library.list("eldenring")).toEqual([]);
    expect(group("eldenring").querySelector(".save-toggle")?.getAttribute("aria-pressed")).toBe("false");
    click("button[data-category=weapons]");
    await tick();
    expect(facets?.textContent).toContain("购买 (8)");
    expect(facets?.textContent).toContain("宁姆格福 (8)");
    click("button[data-category=all]");
    await tick();
    expect(facets?.textContent).not.toMatch(/\(\d+\)/);
  });

  it("keeps sibling pages intact, changes the server sort for every group and copies the selection", async () => {
    const { vanilla, other, container, click, group, navigate, library, copyText } = mount("sort=name_desc");
    await tick();
    click("#dataset-results-mod .catalog-pagination button:nth-of-type(2)");
    await tick();
    expect(other.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ offset: GROUP_SIZE, sort: "name_desc" });
    expect(vanilla.catalog).toHaveBeenCalledOnce();
    expect(navigate).toHaveBeenLastCalledWith("#/search?sort=name_desc&page.mod=2");
    click("#dataset-tab-mod");
    expect(group("eldenring").hidden).toBe(true);
    expect(navigate).toHaveBeenLastCalledWith("#/search?sort=name_desc&show=mod&page.mod=2");
    click(".search-actions .save-toggle");
    expect(library.list("eldenring")[0]?.id).toBe("#/search?sort=name_desc&datasets=eldenring%2Cmod");
    expect(library.list("eldenring")[0]?.position).toBe("show=mod&page.mod=2");
    click("[data-action=copy-url]");
    expect(copyText.mock.calls[0]?.[0]).toContain("?datasets=eldenring,mod");
    const sort = container.querySelector<HTMLSelectElement>(".catalog-sort")!;
    sort.value = "name_en_asc";
    sort.dispatchEvent(new Event("change"));
    await tick();
    expect(navigate).toHaveBeenLastCalledWith("#/search?sort=name_en_asc&show=mod");
    for (const api of [vanilla, other]) expect(api.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ offset: 0, sort: "name_en_asc" });
    click("#dataset-tab-all");
    expect(group("eldenring").hidden).toBe(false);
  });

  it("restores a shared catalog page and exact focus from the per-library cache", async () => {
    const apis = clients();
    const first = mount("page.mod=2", apis);
    await tick();
    const link = first.group("mod").querySelector<HTMLAnchorElement>(".result-link")!;
    link.focus();
    const position: SearchPosition = { hash: "#/search?page.mod=2", scrollY: 42, focus: link.id };
    expect(first.writePosition.mock.calls.at(-1)?.[0]).toMatchObject({ hash: position.hash, focus: position.focus });
    first.remove();
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    mount("page.mod=2", apis, [base, mod], position);
    await tick();
    expect(document.activeElement?.id).toBe(link.id);
    expect(scroll).toHaveBeenCalledWith({ top: 42, behavior: "instant" });
    expect(apis.vanilla.catalog).toHaveBeenCalledOnce();
    expect(apis.other.catalog).toHaveBeenCalledOnce();
  });

  it("keeps a compact source picker, keyboard changes and step buttons in sync without refetching", async () => {
    const { container, vanilla, other, click, group, navigate } = mount("show=mod&page.mod=2");
    await tick();
    const picker = container.querySelector<HTMLSelectElement>(".multi-source")!;
    expect(picker.value).toBe("mod");
    expect(picker.selectedOptions[0]?.text).toBe("雾之国");
    expect(group("mod").querySelector(".catalog-page-status")?.textContent).toBe("第 2 页，共 3 页");
    expect(container.querySelector("#multi-next")?.getAttribute("aria-label")).toBe("查看下一组，全部资料库");
    click("#multi-next");
    await tick();
    expect(picker.title).toBe("全部资料库");
    expect(container.querySelector(".multi-heading .count-badge")).toBeNull();
    expect(picker.value).toBe("");
    expect(group("eldenring").hidden).toBe(false);
    picker.value = "eldenring";
    picker.dispatchEvent(new Event("change"));
    await tick();
    expect(group("mod").hidden).toBe(true);
    expect(navigate).toHaveBeenLastCalledWith("#/search?show=eldenring&page.mod=2");
    click("#multi-previous");
    await tick();
    expect(picker.value).toBe("");
    expect(other.catalog).toHaveBeenCalledOnce();
    expect(vanilla.catalog).toHaveBeenCalledOnce();
  });

  it("reuses adjacent catalog pages on repeated turns and localizes the same data on language changes", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async request => ({
      ...catalog(request), total: 45, items: Array.from({ length: request.limit }, (_, index) => ({
        id: "sword/" + (request.offset + index), name: "青剑", name_en: "Blue Sword", type: "weapon", dlc: null,
      })),
    }));
    const first = mount("show=mod", apis);
    await tick();
    for (const offset of [GROUP_SIZE, GROUP_SIZE * 2, GROUP_SIZE * 3]) {
      first.click("#dataset-results-mod .catalog-pagination button:nth-of-type(2)");
      await tick();
      const links = first.group("mod").querySelectorAll<HTMLAnchorElement>(".result-link");
      expect(links).toHaveLength(GROUP_SIZE);
      expect(links[0]?.dataset.entityId).toBe("sword/" + offset);
    }
    first.remove();
    setLocale("en", false);
    const resumed = mount("show=mod&page.mod=4", apis);
    await tick();
    expect(resumed.group("mod").querySelector(".result-link")?.textContent).toBe("Blue Sword");
    expect(resumed.group("mod").querySelector(".multi-group__title")?.textContent).toBe("Mists");
    expect(resumed.container.querySelector<HTMLSelectElement>(".multi-source")?.title).toBe("Mists");
    expect(resumed.container.querySelector(".multi-heading h2")?.textContent).toBe("Browse entries");
    expect(resumed.container.querySelectorAll('.multi-group[data-status="ready"]')).toHaveLength(2);
    expect(resumed.container.querySelector(".multi-counts")?.textContent).toBe("Browse entriesSearch complete");
    expect(resumed.container.querySelector(".multi-heading .count-badge, .multi-group__count, .multi-tab__count")).toBeNull();
    expect(resumed.group("mod").querySelector(".result-link")?.getAttribute("data-entity-id")).toBe("sword/18");
    expect(apis.other.catalog).toHaveBeenCalledTimes(2);
    expect(apis.vanilla.catalog).toHaveBeenCalledOnce();
  });

  it("does not remeasure a restored link when results below it arrive", async () => {
    const apis = clients();
    const finish = new Map<string, () => void>();
    for (const source of [apis.vanilla, apis.echo]) {
      source.catalog.mockImplementationOnce(request => new Promise(resolve => {
        finish.set(source.datasetId, () => resolve(catalog(request)));
      }));
    }
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const saved = { hash: "#/search", scrollY: 550, focus: "search-result-mod:weapon%3A0" };
    mount("", apis, [base, mod, guide], saved);
    await tick();
    const link = document.getElementById(saved.focus)!;
    const measure = vi.spyOn(link, "getBoundingClientRect");
    finish.get(guide.id)!();
    await tick();
    expect(measure).not.toHaveBeenCalled();
    finish.get(base.id)!();
    await tick();
    expect(measure).toHaveBeenCalledOnce();
  });

  it.each(["none", "wheel", "touchstart", "keydown", "focus"])(
    "restores a result immediately and keeps its place as an earlier group arrives unless interrupted (%s)", async action => {
      const apis = clients();
      let finish!: () => void;
      apis.vanilla.catalog.mockImplementationOnce(request => new Promise(resolve => {
        finish = () => resolve(catalog(request));
      }));
      const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
      const adjust = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
      const saved = { hash: "#/search", scrollY: 550, focus: "search-result-mod:weapon%3A0" };
      let top = 210;
      vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function(this: Element) {
        return this.id === saved.focus ? new DOMRect(0, top, 200, 24) : new DOMRect();
      });
      const { group, container } = mount("", apis, [base, mod], saved);
      await tick();
      expect(group("eldenring").dataset.status).toBe("loading");
      expect(document.activeElement?.id).toBe(saved.focus);
      expect(scroll).toHaveBeenCalledWith({ top: saved.scrollY, behavior: "instant" });
      const link = document.getElementById(saved.focus)!;
      const focus = vi.spyOn(link, "focus");
      const input = container.querySelector<HTMLInputElement>("[name=query]")!;
      if (action === "focus") input.focus();
      else if (action !== "none") container.dispatchEvent(new Event(action));
      top += 650;
      finish();
      await tick();
      expect(focus).not.toHaveBeenCalled();
      expect(document.activeElement).toBe(action === "focus" ? input : link);
      if (action === "none") expect(adjust).toHaveBeenCalledExactlyOnceWith({ top: 650, behavior: "instant" });
      else expect(adjust).not.toHaveBeenCalled();
    },
  );
});

describe("multi-dataset search", () => {
  function subset(id: string, n: number): PlayerSearchResponse {
    const sample = search(id, { query: "blade" });
    const original = sample.groups[0]!;
    return {
      ...sample, total: n, next_cursor: null, ordered_result_ids: [],
      groups: n ? [{ ...original, total: n, results: original.results.slice(0, n) }] : [],
    };
  }

  it.each(["below", "above", "visible", "wheel", "touchstart", "focus"])(
    "keeps the translated place and region between the dataset bar and viewport edge (%s)", async position => {
      setLocale("en", false);
      const apis = clients();
      const place = {
        entity_type: "location", entity_id: "er:place:620032", group_id: "liurnia",
        display_name: "画家的破屋", name_en: "Artist's Shack", disambiguation_hint_en: "Liurnia of the Lakes · Site of Grace",
      };
      apis.vanilla.search.mockResolvedValue({ ...subset(base.id, 0), weak_results: [place] });
      apis.other.search.mockResolvedValue({ ...subset(mod.id, 0), weak_results: [place] });
      const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
      const adjust = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
      vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function(this: Element) {
        if (this.matches(".multi-bar")) return new DOMRect(0, 48, 320, 42);
        const top = position === "above" ? 70 : position === "visible" ? 136 : innerHeight - 30;
        if (this.matches(".result-link")) return new DOMRect(0, top, 142, 22);
        if (this.matches(".catalog-result-hint")) return new DOMRect(0, top + 26, 142, 35);
        return new DOMRect();
      });
      const saved = { hash: "#/search?q=shack", scrollY: 325, focus: "search-result-eldenring:er%3Aplace%3A620032" };
      const { group, container } = mount("q=shack", apis, [base, mod], saved);
      const input = container.querySelector<HTMLInputElement>("input[name=query]")!;
      if (position === "focus") input.focus();
      if (position === "wheel" || position === "touchstart") container.dispatchEvent(new Event(position));
      await tick();
      if (["wheel", "touchstart", "focus"].includes(position)) {
        expect(scroll).not.toHaveBeenCalled();
        expect(document.activeElement).toBe(position === "focus" ? input : document.body);
      } else {
        expect(scroll).toHaveBeenCalledExactlyOnceWith({ top: saved.scrollY, behavior: "instant" });
        expect(document.activeElement).toBe(group(base.id).querySelector(".multi-related .result-link"));
        expect(document.activeElement?.closest("li")?.textContent).toContain(place.disambiguation_hint_en);
      }
      if (position === "above" || position === "below") {
        expect(adjust).toHaveBeenCalledExactlyOnceWith({ top: position === "above" ? -20 : 31, behavior: "instant" });
      } else expect(adjust).not.toHaveBeenCalled();
    },
  );

  it("places short groups next to each other, keeps controls mounted and folds only confirmed empty sources", async () => {
    const apis = clients();
    apis.vanilla.search.mockResolvedValue(subset(base.id, 1));
    apis.other.search.mockResolvedValue(subset(mod.id, 2));
    apis.echo.search.mockResolvedValue(subset(guide.id, 0));
    const { container, group, click, navigate, library } = mount("q=blade", apis, [base, mod, guide]);
    await tick();
    const panels = container.querySelector<HTMLElement>(".multi-groups")!;
    const link = group(mod.id).querySelector<HTMLAnchorElement>(".result-link")!;
    const misses = container.querySelector<HTMLElement>(".multi-misses")!;
    expect(panels.dataset.columns).toBe("3");
    expect(group(base.id).dataset.cards).toBe("1");
    expect(group(mod.id).dataset.cards).toBe("2");
    expect(group(guide.id).hidden).toBe(true);
    expect(misses.hidden).toBe(false);
    expect(misses.querySelectorAll("button:not([hidden])")).toHaveLength(1);
    expect(misses.querySelector("button:not([hidden])")?.textContent).toBe("回响");
    link.focus();
    click('.catalog-view [data-layout="list"]');
    click('.catalog-view [data-layout="grid"]');
    expect(document.activeElement).toBe(link);
    click("#dataset-results-mod .save-toggle");
    expect(library.list(mod.id)[0]?.id).toBe("article-1");
    click("#multi-empty-echo-guide");
    expect(navigate).toHaveBeenLastCalledWith("#/search?q=blade&show=echo-guide");
    expect(document.activeElement).toBe(group(guide.id).querySelector("h3"));
    expect(panels.dataset.columns).toBeUndefined();
    expect(misses.hidden).toBe(true);
    expect(group(guide.id).hidden).toBe(false);
    await tick();
    const back = container.querySelector<HTMLButtonElement>(".multi-summary button")!;
    back.focus();
    back.click();
    await tick();
    expect(document.activeElement).toBe(container.querySelector("#dataset-tab-all"));
    expect(panels.dataset.columns).toBe("3");
    expect(group(mod.id).querySelector(".result-link")).toBe(link);
    for (const api of [apis.vanilla, apis.other, apis.echo]) expect(api.search).toHaveBeenCalledOnce();
  });

  it.each(["zh", "en"] as const)("distinguishes related entries from an empty page without counting them (%s)", async lang => {
    setLocale(lang, false);
    const apis = clients();
    const empty = { ...subset(base.id, 0), status: "no_results" as const, query_conditions: { notices: ["地点类型未核实"] } };
    const related = lang === "zh" ? "只找到可能相关的词条，请核对。" : "Only possible matches found. Please check them.";
    const none = lang === "zh" ? "已查资料库中没有匹配项。" : "No matches in the datasets searched.";
    let finish!: (response: PlayerSearchResponse) => void;
    apis.vanilla.search.mockImplementation(async request => request.cursor ? empty : {
      ...empty, weak_results: subset(base.id, 2).groups[0]!.results, next_cursor: "next",
    });
    apis.other.search.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    const { container, group, click } = mount("q=shack", apis);
    const summary = container.querySelector(".multi-summary")!;
    await tick();
    expect(group(mod.id).dataset.status).toBe("loading");
    expect(summary.textContent).toBe("");
    finish(subset(mod.id, 0));
    await tick();
    expect(container.querySelector(".multi-heading .count-badge, .multi-group__body > .catalog-results")).toBeNull();
    expect(group(base.id).querySelectorAll(".multi-related .result-link")).toHaveLength(2);
    expect(summary.textContent).toContain(related);
    expect(summary.textContent).not.toContain(none);
    click("#multi-empty-mod");
    await tick();
    expect(summary.textContent).toContain(lang === "zh" ? "本库没有匹配项。" : "No matches here.");
    expect(summary.textContent).not.toContain(related);
    click(".multi-summary button");
    await tick();
    expect(group(base.id).hidden).toBe(false);
    click("#dataset-pager-eldenring-next");
    await tick();
    expect(group(base.id).querySelector(".multi-related")).toBeNull();
    expect(summary.textContent).toContain(none);
    click("#dataset-pager-eldenring-previous");
    await tick();
    expect(summary.textContent).toContain(related);
    click(".multi-summary button");
    await tick();
    expect(summary.textContent).not.toContain(related);
    expect(group(base.id).querySelector(".multi-related")).toBeNull();
  });

  it("keeps a selected library's suggestions separate from another library's strong matches", async () => {
    const apis = clients();
    apis.vanilla.search.mockResolvedValue({ ...subset(base.id, 0), weak_results: subset(base.id, 1).groups[0]!.results });
    apis.other.search.mockResolvedValue(subset(mod.id, 1));
    const { container, click } = mount("q=blade&show=eldenring", apis);
    await tick();
    const summary = container.querySelector(".multi-summary")!;
    expect(summary.textContent).toContain("只找到可能相关的词条，请核对。");
    expect(summary.textContent).toContain("查看全部资料库");
    click(".multi-summary button");
    await tick();
    expect(summary.textContent).toBe("");
    expect(container.querySelector(".multi-heading .count-badge")).toBeNull();
    expect(container.querySelector("#dataset-results-mod .multi-group__body > .catalog-results .result-link")?.textContent).toBe("青剑1");
    expect(container.querySelector("#dataset-results-eldenring .multi-related .result-link")?.textContent).toBe("青剑1");
  });

  it("keeps suggested entries, offline datasets and failures visible even with no strong hits", async () => {
    const apis = clients();
    apis.vanilla.search.mockResolvedValue({ ...subset(base.id, 0), weak_results: subset(base.id, 1).groups[0]!.results });
    apis.other.search.mockRejectedValueOnce(new Error("offline"));
    const { container, group } = mount("q=blade", apis, [base, mod, { ...guide, available: false }]);
    await tick();
    expect(container.querySelector<HTMLElement>(".multi-misses")?.hidden).toBe(true);
    expect(group(base.id).querySelector(".multi-related .result-link")).not.toBeNull();
    expect(container.querySelector(".multi-summary")?.textContent).toContain("只找到可能相关的词条，请核对。");
    expect(container.querySelector(".multi-coverage summary")?.textContent).toContain("1 库未加载");
    expect(group(mod.id).querySelector(".multi-group__notice button")).not.toBeNull();
    expect(group(guide.id).dataset.status).toBe("unavailable");
    for (const id of [base.id, mod.id, guide.id]) expect(group(id).hidden).toBe(false);
  });

  it("keeps focus while an outstanding dataset makes a four-card overview possible", async () => {
    const apis = clients();
    let first!: (response: PlayerSearchResponse) => void;
    let settle!: (response: PlayerSearchResponse) => void;
    apis.vanilla.search.mockImplementationOnce(() => new Promise(resolve => { first = resolve; }));
    apis.other.search.mockImplementationOnce(() => new Promise(resolve => { settle = resolve; }));
    const { container, group } = mount("q=blade", apis);
    await tick();
    const panels = container.querySelector<HTMLElement>(".multi-groups")!;
    expect(panels.hidden).toBe(true);
    expect(container.querySelector(".multi-progress")?.textContent).toContain("0/2");
    first(subset(base.id, 2));
    await tick();
    const link = group(base.id).querySelector<HTMLAnchorElement>(".result-link")!;
    link.focus();
    expect(panels.hidden).toBe(false);
    expect(panels.dataset.columns).toBe("4");
    expect(group(mod.id).dataset.cards).toBe("2");
    expect(group(mod.id).dataset.status).toBe("loading");
    expect(group(mod.id).hidden).toBe(false);
    settle(subset(mod.id, 2));
    await tick();
    expect(container.querySelector<HTMLElement>(".multi-groups")?.dataset.columns).toBe("4");
    expect(document.activeElement).toBe(link);
  });

  it("keeps the compact grid inert until the filtered groups can replace it together", async () => {
    const apis = clients();
    apis.vanilla.search.mockResolvedValue(subset(base.id, 1));
    apis.other.search.mockResolvedValue(subset(mod.id, 2));
    const { container, group, click } = mount("q=blade", apis);
    await tick();
    const panels = container.querySelector<HTMLElement>(".multi-groups")!;
    const old = group(base.id).querySelector(".result-link")!;
    let settle!: (response: PlayerSearchResponse) => void;
    apis.other.search.mockImplementationOnce(() => new Promise(resolve => { settle = resolve; }));
    click('[name=category][value=weapons]');
    await tick();
    expect(panels.dataset.columns).toBe("3");
    expect(group(base.id).dataset.cards).toBe("1");
    expect(group(base.id).querySelector(".result-link")).toBe(old);
    expect(old.closest("[inert]")).toBe(group(base.id).querySelector(".multi-group__body"));
    expect(group(mod.id).querySelector(".result-link")?.closest("[inert]")).toBeTruthy();
    group(base.id).dispatchEvent(new Event("touchstart", { bubbles: true }));
    settle(subset(mod.id, 0));
    await tick();
    expect(group(base.id).dispatchEvent(new Event("touchend", { bubbles: true, cancelable: true }))).toBe(false);
    expect(old.isConnected).toBe(false);
    expect(group(base.id).querySelector(".result-link")).not.toBeNull();
    expect(panels.querySelector("[inert]")).toBeNull();
    expect(panels.dataset.columns).toBeUndefined();
    expect(group(mod.id).hidden).toBe(true);
    expect(group(mod.id).querySelector(".result-link")).toBeNull();
  });

  it("lets a new search through while a peer is slow and drops outdated rows on failure", async () => {
    const { container, group, other } = mount("q=old");
    await tick();
    let fail!: (error: Error) => void;
    other.search.mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; }));
    container.querySelector<HTMLInputElement>("[name=query]")!.value = "blue";
    container.querySelector("form")!.requestSubmit();
    await vi.waitFor(() => expect(group(base.id).querySelector(".result-link")?.textContent).toBe("青剑2"));
    expect(group(base.id).querySelector("[inert]")).toBeNull();
    expect(group(mod.id).querySelector("[inert]")?.textContent).toContain("旧剑");
    fail(new ApiClientError("timeout", "timeout"));
    await tick();
    expect(group(mod.id).dataset.status).toBe("error");
    expect(group(mod.id).querySelector(".result-link, [inert]")).toBeNull();
    group(mod.id).querySelector<HTMLButtonElement>(".multi-group__notice button")!.click();
    await tick();
    expect(group(mod.id).querySelector(".result-link")?.textContent).toBe("青剑2");
  });

  it("ranks within a dataset, never mixes retained cursors and replays shareable page numbers", async () => {
    const { group, vanilla, other, click, navigate, container, remove } = mount("q=blade");
    await tick();
    expect(container.querySelector<HTMLSelectElement>(".catalog-sort")!.hidden).toBe(true);
    expect(group("mod").querySelector(".result-link")?.getAttribute("data-entity-id")).toBe("article-2");
    expect(container.querySelector(".catalog-facets")?.textContent).toContain("(2)");
    click("#dataset-results-mod .multi-pages button:last-child");
    await tick();
    expect(other.search.mock.calls.at(-1)?.[0].cursor).toBe("mod-cursor");
    expect(vanilla.search).toHaveBeenCalledOnce();
    expect(navigate).toHaveBeenLastCalledWith("#/search?q=blade&page.mod=2");
    expect(group("mod").querySelector(".result-link")?.textContent).toBe("青剑4");
    expect(group("eldenring").querySelector(".result-link")?.textContent).toBe("青剑2");
    remove();
    const fresh = mount("q=blade&page.eldenring=2&cursor=other&offset=12");
    await tick();
    expect(fresh.vanilla.search.mock.calls.map(([body]) => body.cursor)).toEqual([null, "eldenring-cursor"]);
    expect(fresh.other.search.mock.calls.map(([body]) => body.cursor)).toEqual([null]);
    expect(fresh.replaceNavigate).toHaveBeenCalledWith("#/search?q=blade&page.eldenring=2");
  });

  it("shows fast results before a slow failure, never counts offline libraries as misses, retries just one", async () => {
    const apis = clients();
    let fail!: (reason: Error) => void;
    apis.other.search.mockImplementationOnce(() => new Promise((_, reject) => { fail = reject; }));
    const { group, container, click } = mount("q=blade", apis, [base, mod, { ...guide, available: false }]);
    await tick();
    expect(group("mod").dataset.status).toBe("loading");
    expect(group("eldenring").querySelector(".result-link")).not.toBeNull();
    expect(container.querySelector(".multi-progress")?.textContent).toContain("1/3");
    expect(group("echo-guide").dataset.status).toBe("unavailable");
    expect(apis.echo.search).not.toHaveBeenCalled();
    fail(new ApiClientError("timeout", "timeout"));
    await tick();
    expect(group("mod").textContent).toContain("超时");
    expect(group("mod").querySelector(".multi-group__count")?.textContent).toBe("失败");
    click("#dataset-results-mod .multi-group__notice button");
    await tick();
    expect(apis.other.search).toHaveBeenCalledTimes(2);
    expect(apis.vanilla.search).toHaveBeenCalledOnce();
    expect(container.querySelector(".multi-progress")?.textContent).toContain("2/3");
    expect(group("mod").querySelector(".multi-group__count")).toBeNull();
    expect(group("mod").querySelector(".result-link")?.textContent).toBe("青剑2");
  });

  it.each(["", "q=blue"])("keeps the originating pager through repeated retries (%s)", async query => {
    const { other, group, writePosition, navigate } = mount(query);
    await tick();
    const section = group("mod");
    const next = section.querySelector<HTMLButtonElement>("#dataset-pager-mod-next")!;
    const original = section.querySelector(".result-link");
    const method = query ? other.search : other.catalog;
    const failure = new ApiClientError("unavailable", "http", 503);
    method.mockRejectedValueOnce(failure).mockRejectedValueOnce(failure);
    next.focus();
    next.click();
    for (let attempt = 0; attempt < 2; attempt++) {
      await tick();
      const retry = section.querySelector<HTMLButtonElement>(".multi-group__notice button")!;
      expect(document.activeElement).toBe(retry);
      expect(section.querySelector(".result-link")).toBe(original);
      expect(navigate).not.toHaveBeenCalled();
      retry.click();
    }
    await tick();
    const old = query ? "#/search?" + query : "#/search";
    expect(writePosition.mock.calls.filter(([position]) => position.hash === old).at(-1)?.[0].focus).toBe(next.id);
    expect(navigate).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(section.querySelector("h3"));
    expect(section.querySelector(".result-link")).not.toBe(original);
  });

  it.each([false, true])("follows only an individual first-page retry that is still active (%s)", async draft => {
    const apis = clients();
    apis.other.catalog.mockRejectedValueOnce(new ApiClientError("unavailable", "http", 503));
    const { group, container } = mount("", apis);
    await tick();
    const section = group("mod");
    const retry = section.querySelector<HTMLButtonElement>(".multi-group__notice button")!;
    const input = container.querySelector<HTMLInputElement>("input[name=query]")!;
    expect(document.activeElement).not.toBe(retry);
    retry.focus();
    retry.click();
    if (draft) input.focus();
    await tick();
    expect(section.dataset.status).toBe("ready");
    expect(document.activeElement).toBe(draft ? input : section.querySelector("h3"));
  });

  it("retries only temporary failures together, preserving page targets, existing cards and keyboard focus", async () => {
    const apis = clients();
    apis.other.catalog.mockRejectedValueOnce(new ApiClientError("timeout", "timeout"));
    apis.echo.catalog.mockRejectedValueOnce(new ApiClientError("temporary", "http", 503));
    const { container, group, click } = mount("page.mod=2", apis, [base, mod, guide,
      { id: "disabled", label: "不可用库", available: false }]);
    await tick();
    const preserved = group(base.id).querySelector(".result-link");
    expect(container.querySelector(".multi-retry")?.textContent).toBe("重试 2 库");
    expect(container.querySelector(".multi-retry")?.getAttribute("title")).toContain("雾之国");
    click("#multi-retry");
    await tick();
    expect(apis.vanilla.catalog).toHaveBeenCalledOnce();
    expect(apis.other.catalog).toHaveBeenCalledTimes(2);
    expect(apis.other.catalog.mock.calls.at(-1)?.[0].offset).toBe(GROUP_SIZE);
    expect(apis.echo.catalog).toHaveBeenCalledTimes(2);
    expect(group("disabled").dataset.status).toBe("unavailable");
    expect(group(base.id).querySelector(".result-link")).toBe(preserved);
    expect(container.querySelector(".multi-retry")).toBeNull();
    expect(document.activeElement).toBe(container.querySelector(".multi-progress"));
    expect(container.querySelector(".multi-progress")?.textContent).toContain("3/4");
  });

  it("retains existing rows on an expired cursor and restarts only its source", async () => {
    const { group, vanilla, other, click, navigate } = mount("q=blade");
    await tick();
    other.search.mockRejectedValueOnce(new ApiClientError("expired", "http", 409, "cursor_mismatch"));
    click("#dataset-results-mod .multi-pages button:last-child");
    await tick();
    expect(group("mod").dataset.status).toBe("stale");
    expect(group("mod").querySelector(".multi-group__count")?.textContent).toBe("保留上一页");
    expect(group("mod").closest(".multi-results")?.querySelector(".multi-retry")).toBeNull();
    expect(group("mod").querySelector(".result-link")?.textContent).toBe("青剑2");
    expect(navigate).not.toHaveBeenCalled();
    click("#dataset-results-mod .multi-group__notice button");
    await tick();
    expect(other.search.mock.calls.at(-1)?.[0].cursor).toBeNull();
    expect(vanilla.search).toHaveBeenCalledOnce();
    expect(group("mod").dataset.status).toBe("ready");
  });

  it("cancels pending searches and suppresses late returns after typing a new query", async () => {
    const apis = clients();
    let release!: (response: PlayerSearchResponse) => void;
    apis.other.search.mockImplementationOnce(() => new Promise(resolve => { release = resolve; }));
    const { container, group } = mount("q=old", apis);
    const input = container.querySelector<HTMLInputElement>("[name=query]")!;
    input.value = "new";
    container.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await tick();
    release({ ...search("mod", { query: "old" }), total: 100 });
    await tick();
    expect(apis.other.search.mock.calls[0]?.[1]?.aborted).toBe(true);
    expect(apis.other.search.mock.calls.at(-1)?.[0].query).toBe("new");
    expect(group("mod").querySelector(".result-link")?.textContent).toBe("青剑2");
    expect(group("mod").textContent).not.toContain("旧剑");
    expect(group("mod").querySelector(".multi-group__count")).toBeNull();
  });
});

describe("multi-dataset capability boundaries", () => {
  const textOnly = {
    total: 14, illustrated: 0, category_counts: { all: 14, weapons: 12 }, type_counts: { weapon: 12 },
    numeric_fields: {}, category_labels: {}, mod_diff_applicable: false,
    facets: { acquisition_types: [{ value: "merchant", count: 4 }] },
  };

  it("keeps a known text-only dataset selectable without an empty panel and removes just the icon requirement", async () => {
    const { container, group, vanilla, other, click, navigate } = mount(
      "q=blue&illustrated=1&acquisition_types=merchant&per=12", clients(), [
        { ...base, catalog_summary: textOnly }, { ...mod, catalog_summary: { ...textOnly, illustrated: 3 } },
      ],
    );
    await tick();
    expect(group(base.id).hidden).toBe(true);
    expect(group(mod.id).hidden).toBe(false);
    expect(vanilla.search).not.toHaveBeenCalled();
    expect(other.search).toHaveBeenCalledOnce();
    expect(container.querySelector(".multi-coverage summary")?.textContent).toContain("1 库暂无已核实图标");
    expect(container.querySelector("#multi-include-text")).toBeNull();
    click(".multi-coverage summary");
    click("#multi-issue-eldenring");
    await tick();
    expect(group(base.id).hidden).toBe(false);
    expect(document.activeElement).toBe(group(base.id).querySelector("h3"));
    const include = container.querySelector<HTMLButtonElement>("#multi-include-text")!;
    include.focus();
    include.click();
    await tick();
    expect(container.querySelector<HTMLInputElement>("[name=illustrated]")?.checked).toBe(false);
    expect(container.querySelector("#multi-include-text")).toBeNull();
    const hash = new URLSearchParams(navigate.mock.calls.at(-1)?.[0].split("?")[1]);
    expect(Object.fromEntries(hash)).toEqual({ q: "blue", acquisition_types: "merchant", per: "12", show: base.id });
    expect(vanilla.search.mock.calls.at(-1)?.[0]).toMatchObject({
      query: "blue", catalog_filters: { acquisition_types: ["merchant"] }, limit_per_group: 12,
    });
    expect(group(base.id).dataset.status).toBe("ready");
    expect(group(base.id).querySelector(".multi-group__info")?.textContent).toContain("暂无图标");
    expect(group(mod.id).querySelector(".multi-group__info")?.textContent).not.toContain("暂无图标");
  });

  it("offers a focused recovery when every available dataset lacks icons, even with an offline dataset", async () => {
    setLocale("en", false);
    const { container, vanilla, other, group, navigate, click } = mount("illustrated=1&sort=name_en_asc", clients(), [
      { ...base, catalog_summary: textOnly }, { ...mod, catalog_summary: textOnly }, { ...guide, available: false },
    ]);
    await tick();
    expect(group(guide.id).hidden).toBe(false);
    expect(group(base.id).hidden).toBe(true);
    expect(group(mod.id).hidden).toBe(true);
    expect(container.querySelector(".multi-coverage summary")?.textContent).toContain("2 without verified icons");
    expect(container.querySelector("#multi-include-text")?.textContent).toContain("text-only");
    expect(vanilla.catalog).not.toHaveBeenCalled();
    expect(other.catalog).not.toHaveBeenCalled();
    click("#multi-include-text");
    await tick();
    expect(navigate).toHaveBeenLastCalledWith("#/search?sort=name_en_asc");
    expect(group(base.id).hidden).toBe(false);
    expect(group(mod.id).hidden).toBe(false);
    expect(group(base.id).querySelector(".multi-group__info")?.textContent).toContain("No icons");
  });

  it("moves down from the dataset rail to the icon filter action when no result panel is visible", async () => {
    const { container } = mount("illustrated=1", clients(), [
      { ...base, catalog_summary: textOnly }, { ...mod, catalog_summary: textOnly },
    ]);
    await tick();
    expect(container.querySelector(".multi-group:not([hidden])")).toBeNull();
    const all = container.querySelector<HTMLButtonElement>("#dataset-tab-all")!;
    all.focus();
    all.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true }));
    expect(document.activeElement?.id).toBe("multi-include-text");
    expect(document.activeElement?.textContent).toContain("取消“仅带图标”");
  });

  it("distinguishes an empty filtered result and a timed-out source from a verified zero icon inventory", async () => {
    const apis = clients();
    apis.vanilla.catalog.mockImplementationOnce(async req => ({ ...catalog(req), total: 0, items: [], illustrated: 0 }));
    apis.other.catalog.mockRejectedValueOnce(new ApiClientError("Timeout", "timeout"));
    const { container, group, click, other } = mount("illustrated=1", apis, [
      { ...base, capabilities: { ...base.capabilities, icon_search: false } }, mod, { ...guide, catalog_summary: textOnly },
    ]);
    await tick();
    expect(group(guide.id).hidden).toBe(true);
    expect(group(base.id).dataset.status).toBe("ready");
    expect(container.querySelector<HTMLButtonElement>("#multi-empty-eldenring")?.hidden).toBe(false);
    expect(group(mod.id).dataset.status).toBe("error");
    expect(group(mod.id).hidden).toBe(false);
    click("#multi-retry");
    await tick();
    expect(other.catalog).toHaveBeenCalledTimes(2);
    expect(group(mod.id).dataset.status).toBe("ready");
    expect(group(guide.id).hidden).toBe(true);
  });

  it("waits for an unfiltered inventory before summarizing a library with no published icon count", async () => {
    const apis = clients();
    let finish!: () => void;
    apis.vanilla.catalog.mockImplementationOnce(request => new Promise(resolve => {
      finish = () => resolve({ ...catalog(request), illustrated: 0 });
    }));
    const { group, vanilla, container } = mount("acquisition_types=merchant&illustrated=1", apis);
    await tick();
    expect(group(base.id).dataset.status).toBe("loading");
    expect(group(base.id).hidden).toBe(false);
    finish();
    await tick();
    expect(group(base.id).dataset.status).toBe("missing-icons");
    expect(group(base.id).hidden).toBe(true);
    expect(vanilla.catalog).toHaveBeenCalledOnce();
    expect(vanilla.catalog.mock.calls[0]?.[0]).not.toHaveProperty("illustrated");
    expect(container.querySelector("#multi-issue-eldenring")).not.toBeNull();
  });

  it("searches available illustrated collections, skips empty ones explicitly and preserves the filter", async () => {
    const summary = {
      total: 14, illustrated: 7, category_counts: { all: 14, weapons: 12, armor: 0 },
      type_counts: { weapon: 12 }, numeric_fields: {}, category_labels: {},
      mod_diff_applicable: false, facets: {},
    };
    const { container, vanilla, echo, other, group, navigate } = mount("illustrated=1", clients(), [
      { ...base, catalog_summary: summary }, { ...mod, catalog_summary: { ...summary, illustrated: 4 } },
      { ...guide, catalog_summary: { ...summary, illustrated: 0 } },
      { ...base, id: "offline", available: false, catalog_summary: summary },
    ]);
    await tick();
    expect(container.querySelector<HTMLInputElement>(".illustrated-filter [name=illustrated]")?.checked).toBe(true);
    expect(group(base.id).dataset.status).toBe("ready");
    expect(group(mod.id).dataset.status).toBe("ready");
    expect(group("offline").dataset.status).toBe("unavailable");
    expect(group(guide.id).dataset.status).toBe("missing-icons");
    expect(group(guide.id).textContent).toContain("暂无已核实图标");
    expect(group(guide.id).querySelector(".multi-group__notice button")).toBeNull();
    expect(echo.catalog).not.toHaveBeenCalled();
    for (const api of [vanilla, other]) {
      expect(api.catalog).toHaveBeenCalledOnce();
      expect(api.catalog.mock.calls[0]?.[0]).toMatchObject({ illustrated: true });
    }
    container.querySelector<HTMLInputElement>("[name=query]")!.value = "blue";
    container.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await tick();
    expect(navigate).toHaveBeenLastCalledWith("#/search?q=blue&illustrated=1");
    expect(vanilla.search.mock.calls.at(-1)?.[0].catalog_filters).toMatchObject({ illustrated: true });
    expect(echo.search).not.toHaveBeenCalled();
    container.querySelector<HTMLInputElement>("[name=illustrated]")!.click();
    await tick();
    expect(echo.search).toHaveBeenCalledOnce();
    expect(group(guide.id).dataset.status).toBe("ready");
    expect(navigate).toHaveBeenLastCalledWith("#/search?q=blue");
  });
  it("uses registry coverage for a shared query without extra catalog calls and displays only search facet counts", async () => {
    const published = {
      total: 14, illustrated: 7, category_counts: { all: 14, weapons: 12, armor: 0, spells: 2, arts: 0 },
      type_counts: { weapon: 12, incantation: 2 }, numeric_fields: { weapon: ["weight"] }, category_labels: {},
      mod_diff_applicable: false, facets: { acquisition_types: [{ value: "merchant", count: 4 }] },
    };
    const { container, vanilla, echo } = mount("q=blade&acquisition_types=merchant", clients(), [
      { ...base, catalog_summary: published },
      { ...guide, catalog_summary: { ...published, type_counts: { weapon: 12, skill: 2 },
        category_counts: { ...published.category_counts, spells: 0, arts: 2 } } },
    ]);
    await tick();
    for (const api of [vanilla, echo]) {
      expect(api.catalog).not.toHaveBeenCalled();
      expect(api.search).toHaveBeenCalledOnce();
      expect(api.search.mock.calls[0]?.[0].catalog_filters?.acquisition_types).toEqual(["merchant"]);
    }
    expect(container.querySelector<HTMLInputElement>("[value=weapons]")?.disabled).toBe(false);
    for (const id of ["spells", "arts"]) expect(container.querySelector<HTMLElement>(`button[data-category=${id}]`)?.hidden).toBe(false);
    expect(container.querySelector<HTMLElement>("button[data-category=armor]")?.hidden).toBe(true);
    expect(container.querySelector(".catalog-facets")?.textContent).toContain("(2)");
    expect(container.querySelector(".catalog-facets")?.textContent).not.toContain("(8)");
  });

  it("uses strict DLC scope and excludes unsupported datasets without sending broader requests", async () => {
    const { vanilla, other, group, container } = mount("scope=dlc");
    await tick();
    expect(vanilla.catalog.mock.calls[0]?.[0]).toMatchObject({ strict_scope: true, scope: "dlc" });
    expect(other.catalog).not.toHaveBeenCalled();
    expect(group("mod").dataset.status).toBe("skipped");
    expect(container.querySelector(".multi-summary")?.textContent).toContain("雾之国");
  });

  it("accepts verified acquisition filters in guide collections, preserves unknown totals and skips unsupported facets", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async body => ({ ...catalog(body), facets: { acquisition_types: [] } }));
    const { group, echo, other, container } = mount("acquisition_types=merchant", apis, [mod, guide]);
    await tick();
    expect(echo.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ acquisition_types: ["merchant"] });
    expect(other.catalog).toHaveBeenCalledOnce();
    expect(group("mod").dataset.status).toBe("skipped");
    expect(group("echo-guide").dataset.status).toBe("ready");
    expect(container.querySelector<HTMLInputElement>("[name=acquisition_types]")?.checked).toBe(true);
  });

  it("does not remove the numeric filter when a guide does not support it", async () => {
    const numeric = encodeURIComponent(JSON.stringify({ field: "weight", operator: "gt", value: 2 }));
    const { echo, vanilla, group, container } = mount("category=weapons&numeric=" + numeric, clients(), [guide, base]);
    await tick();
    expect(echo.catalog).not.toHaveBeenCalled();
    expect(group(guide.id).dataset.status).toBe("skipped");
    expect(vanilla.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ numeric_conditions: [{ field: "weight", value: 2 }] });
    expect(container.querySelector<HTMLInputElement>("[name=numeric_value]")?.value).toBe("2");
  });

  it("applies category and acquisition changes to every eligible library without submitting a draft query", async () => {
    const { container, vanilla, echo, navigate } = mount("", clients(), [base, guide]);
    await tick();
    container.querySelector<HTMLInputElement>("[name=query]")!.value = "draft";
    container.querySelector<HTMLInputElement>("[name=category][value=weapons]")!.click();
    await tick();
    container.querySelector<HTMLInputElement>("[name=acquisition_types][value=merchant]")!.click();
    await tick();
    for (const api of [vanilla, echo]) {
      const request = api.catalog.mock.calls.at(-1)?.[0];
      expect(request).toMatchObject({ acquisition_types: ["merchant"], offset: 0 });
      expect(request?.types).toContain("weapon");
      expect(api.search).not.toHaveBeenCalled();
    }
    expect(navigate.mock.calls.at(-1)?.[0]).toContain("acquisition_types=merchant");
    expect(container.querySelector<HTMLInputElement>("[name=query]")?.value).toBe("draft");
  });

  it("never presents a broader scope as a match or lets malformed facet data affect siblings", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async body => ({ ...catalog(body), effective_scope: "all", scope_adjusted: true }));
    apis.echo.catalog.mockImplementation(async body => ({ ...catalog(body), facets: { effects: [{ value: "bleed", count: -1 }] } }));
    const { group, container } = mount("scope=base", apis, [base,
      { ...mod, capabilities: base.capabilities }, { ...guide, capabilities: base.capabilities }]);
    await tick();
    expect(group(mod.id).dataset.status).toBe("skipped");
    expect(group(guide.id).dataset.status).toBe("error");
    expect(group(base.id).dataset.status).toBe("ready");
    expect([...container.querySelectorAll(".multi-group .result-link")].map(link => link.textContent)).toEqual(["青剑"]);
    expect(container.querySelector(".multi-heading .count-badge")).toBeNull();
  });

  it("explains the actual subset of regions used per library and skips libraries with no overlap", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async body => ({ ...catalog(body), facets: { regions: [{ value: "Caelid", count: 2 }] } }));
    const { vanilla, other, group } = mount("regions=Limgrave&regions=Liurnia", apis);
    await tick();
    expect(vanilla.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ regions: ["Limgrave"] });
    expect(group(base.id).querySelector(".multi-group__notice")?.textContent).toContain("Limgrave");
    expect(other.catalog).toHaveBeenCalledOnce();
    expect(group(mod.id).dataset.status).toBe("skipped");
  });

  it("does not apply a mod-only filter to the base game", async () => {
    const apis = clients();
    apis.other.catalog.mockImplementation(async body => ({ ...catalog(body), facets: { mod_diff: [{ value: "added", count: 1 }] } }));
    const { vanilla, other, group } = mount("mod_diff=added", apis);
    await tick();
    expect(vanilla.catalog).not.toHaveBeenCalled();
    expect(group(base.id).dataset.status).toBe("skipped");
    expect(other.catalog.mock.calls.at(-1)?.[0]).toMatchObject({ mod_diff: "added" });
  });

  it("keeps appearance queries in supported libraries and provides keyboard access to search and filters in English", async () => {
    setLocale("en", false);
    const { echo, vanilla, group, container, click } = mount("q=blue&mode=visual", clients(), [base, guide]);
    await tick();
    expect(vanilla.visualSearch).toHaveBeenCalledOnce();
    expect(echo.visualSearch).not.toHaveBeenCalled();
    expect(group(guide.id).textContent).toContain("Appearance search unavailable");
    expect(group(base.id).querySelector(".result-link")?.getAttribute("data-entity-id")).toBe("weapon:1");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "/" }));
    expect(document.activeElement).toBe(container.querySelector("[name=query]"));
    click(".filter-orb");
    expect(container.querySelector(".search-filters")?.getAttribute("aria-modal")).toBe("true");
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    expect(container.querySelector(".filter-orb")?.getAttribute("aria-expanded")).toBe("false");
  });

  it("keeps only valid source-specific pages and spotlight IDs, and never serializes unrelated cursors", () => {
    const ids = [base.id, mod.id];
    const params = new URLSearchParams("page.mod=-3&page.unknown=8&page.eldenring=2&show=unknown&cursor=raw");
    expect(multiSearchHash(readMultiView(params, ids), ids)).toBe("#/search?page.eldenring=2");
  });
});

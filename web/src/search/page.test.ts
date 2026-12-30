import { afterEach, describe, expect, it, vi } from "vitest";

import type { ApiClient } from "../api/client";
import { ApiClientError } from "../api/client";
import { fixtureSearchResponse } from "../api/fixtures";
import type { SearchRequest, SearchResponse } from "../api/types";
import { setLocale } from "../i18n";
import { mountSearchPage, searchAnchor } from "./page";

type SearchApi = Pick<ApiClient, "search">;

function apiFrom(handler: (body: SearchRequest, signal?: AbortSignal) => Promise<SearchResponse>): SearchApi {
  return { search: handler } as unknown as SearchApi;
}

function resolvedApi(): SearchApi {
  return apiFrom(async (body) => fixtureSearchResponse(body));
}

function tick(): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, 0));
}

function mount(query: string, api: SearchApi = resolvedApi(), guideDataset?: string) {
  const container = document.createElement("main");
  document.body.append(container);
  const navigate = vi.fn();
  const copyText = vi.fn(async () => undefined);
  const dispose = mountSearchPage(container, {
    ...(guideDataset ? { api: { ...api, datasetId: guideDataset }, guide: true } : { api }),
    query: new URLSearchParams(query),
    navigate,
    currentUrl: () => "http://localhost/ui/#/search?q=%E6%9A%97%E6%9C%88",
    copyText,
  });
  return { container, navigate, copyText, dispose };
}

afterEach(() => setLocale("zh", false));

it.each(["icon", "lookup", "filters"])("returns to the %s launcher instead of a closed modal's fields", kind => {
  const workspace = document.createElement("main");
  const sheet = kind === "filters";
  workspace.innerHTML = `<form><div class="search-primary">
    <input role="combobox" aria-expanded="true" id="suggestions">
    <button id="trigger" ${sheet ? 'class="filter-orb"' : 'aria-haspopup="dialog"'} aria-expanded="true"></button>
  </div></form>
  <${sheet ? 'aside aria-modal="true"' : 'dialog open'} class="${kind === "icon" ? "visual-shared" : kind}">
    <input ${kind === "lookup" ? "" : 'id="draft"'} value="private"><ul></ul>
  </${sheet ? "aside" : "dialog"}>`;
  document.body.append(workspace);
  workspace.querySelector<HTMLInputElement>("input[value=private]")!.focus();
  expect(searchAnchor(workspace)).toEqual({ scrollY: window.scrollY, focus: "trigger" });
  workspace.querySelector<HTMLInputElement>("#suggestions")!.focus();
  expect(searchAnchor(workspace).focus).toBe("suggestions");
  workspace.remove();
});

describe("verified weapon scaling", () => {
  it.each(["zh", "en"] as const)("shows the grade, level and requirements separately in %s", async locale => {
    setLocale(locale, false);
    const response = fixtureSearchResponse({ query: "moon" });
    response.groups[0]!.results[0]!.matching_configurations = [{
      affinity: "standard", context: "pvp", upgrade_level: 15, is_max_upgrade: true,
      scaling_grades: { faith: "S+", intelligence: "B" },
      values: { requirements: { faith: 11 }, weight: 6, status_buildup: { frost: 23 } },
    }];
    const view = mount("q=moon", apiFrom(async () => response));
    await tick();
    const config = view.container.querySelector("details.result-matched-configuration");
    const line = config?.querySelector("p")?.textContent;
    for (const token of locale === "en"
      ? ["Standard +15", "highest recorded upgrade", "PvP", "Faith scaling S+", "Intelligence scaling B", "Faith Req 11"]
      : ["普通 +15", "已收录最高强化", "PvP", "信仰补正 S+", "智力补正 B", "信仰需求 11"]) {
      expect(line).toContain(token);
    }
    expect(line).not.toContain("undefined");
    view.dispose();
  });

  it.each(["zh", "en"] as const)("removes a named subject without dropping weight or category (%s)", async locale => {
    setLocale(locale, false);
    const query = "Black Hammer weight < 5";
    const search = vi.fn(async (request: SearchRequest) => {
      const response = fixtureSearchResponse(request);
      const removed = request.ignored_conditions?.includes("equipment:subject");
      response.query_conditions = {
        applied: [
          ...removed ? [] : [{ id: "equipment:subject", label: "只核对「玄武战锤」", label_en: "Check only “Black Hammer”" }],
          { id: "condition:2", label: "重量小于5", label_en: "Weight below 5" },
        ],
        ...removed ? {} : {
          equipment_subjects: ["Black Hammer"],
          notices: ["没有可核实的配置同时满足这些条件。"],
          notices_en: ["No verified configuration meets all of these conditions."],
        },
      };
      return response;
    });
    const view = mount(`q=${encodeURIComponent(query)}&type=weapon`, apiFrom(search));
    await tick();
    const panel = () => view.container.querySelector(".automatic-conditions")!;
    const title = locale === "en" ? "Check only “Black Hammer”" : "只核对「玄武战锤」";
    const reason = locale === "en" ? "No verified configuration" : "没有可核实的配置";
    expect(panel().textContent).toContain(reason);
    expect(panel().textContent).toContain(title);
    panel().querySelector<HTMLButtonElement>(`button[aria-label*="${title}"]`)!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      query, entity_types: ["weapon"], ignored_conditions: ["equipment:subject"],
    }), expect.any(AbortSignal));
    expect(panel().textContent).not.toContain(title);
    expect(panel().textContent).not.toContain(reason);
    expect(panel().textContent).toContain(locale === "en" ? "Weight below 5" : "重量小于5");
    view.dispose();
  });

  it("translates numeric readings and grouping choices while submitting the original condition IDs", async () => {
    setLocale("en", false);
    const query = "weight < 6 or faith < 10 and strength < 20";
    const search = vi.fn(async (request: SearchRequest) => ({
      ...fixtureSearchResponse(request),
      query_conditions: {
        interpretation: "重量限制或两项能力要求", interpretation_en: "Weight or both requirements",
        choices: [
          { id: "group:and_first", label: "先且", label_en: "Weight or both requirements" },
          { id: "group:or_first", label: "先或", label_en: "Either filter and strength" },
        ],
        applied: [{ id: "condition:0", label: "重量 < 6", label_en: "Weight < 6" }],
        notices: ["两种理解"], notices_en: ["Choose the intended grouping."],
      },
    }));
    const view = mount(`q=${encodeURIComponent(query)}`, apiFrom(search));
    await tick();
    const panel = view.container.querySelector(".automatic-conditions")!;
    expect(panel.textContent).toContain("Interpreted as: Weight or both requirements");
    expect(panel.textContent).toContain("Choose the intended grouping.");
    expect(panel.textContent).not.toMatch(/重量|先且|先或|两种理解/);
    const or = [...panel.querySelectorAll("button")].find(button => button.textContent === "Either filter and strength")!;
    or.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      query, ignored_conditions: ["group:or_first"],
    }), expect.any(AbortSignal));
    view.dispose();
  });

  it("keeps the full query and removes only the requested scaling filter", async () => {
    setLocale("en", false);
    const query = "faith scaling S";
    const response = fixtureSearchResponse({ query });
    response.query_conditions = {
      applied: [{ id: "equipment:scaling:faith", label: "信仰补正 S", label_en: "Faith scaling S" }],
      issues: ["分级表不可用"], issues_en: ["The grade table is unavailable."],
    };
    const search = vi.fn(async () => response);
    const view = mount("q=faith+scaling+S", apiFrom(search));
    await tick();
    expect(view.container.textContent).toContain("The grade table is unavailable.");
    expect(view.container.textContent).not.toContain("分级表不可用");
    view.container.querySelector<HTMLButtonElement>('[aria-label="Remove auto condition: Faith scaling S"]')!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      query, ignored_conditions: ["equipment:scaling:faith"],
    }), expect.any(AbortSignal));
    view.dispose();
  });
});

describe("search question feedback", () => {
  it("shows the applicable binding on each result in a mixed skill search", async () => {
    const result = fixtureSearchResponse({ query: "moon" });
    const first = result.groups[0]?.results[0];
    if (!first) throw new Error("Expected at least one fixture result");
    result.query_conditions = { question: {
      kind: "skill", goals: ["filter"], subjects: ["飞鸟斩"],
      bindings: { [first.entity_id]: ["default_skill", "compatible_ash"] },
    } };
    const view = mount("q=moon", apiFrom(async () => result));
    await tick();
    expect(view.container.querySelector(".result-skill-binding")?.textContent).toContain("自带此战技，也可装配");
    expect(view.container.querySelectorAll(".result-skill-binding")).toHaveLength(1);
    view.dispose();
  });

  it("retries the original wording with only the inferred question removed", async () => {
    const search = vi.fn(async (body: SearchRequest) => ({
      ...fixtureSearchResponse(body),
      query_conditions: {
        question: body.ignored_conditions?.includes("question") ? undefined : {
          kind: "subject", subjects: ["银钟", "晨星"], goals: ["lookup", "detail", "acquisition"],
        },
        applied: [{ id: "condition:0", label: "重量小于5" }],
      },
    }));
    const view = mount("q=银钟和晨星怎么得&type=weapon&category=weapons&scope=dlc&theme=moon&weapon_types=dagger"
      + "&ignore=condition%3A1&ignore=group%3Aor_first&cursor=old", apiFrom(search));
    await tick();
    const note = view.container.querySelector<HTMLElement>(".question-notice")!;
    expect(note.textContent).toContain("已按名称查找「银钟」、「晨星」。本页结果暂无可直达的获取记录。");
    expect(note.querySelector("button")?.textContent).toBe("按原句搜索");
    note.querySelector("button")!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      query: "银钟和晨星怎么得", cursor: null, entity_types: ["weapon"], content_scope: "dlc",
      filters: expect.objectContaining({ theme: "moon" }), catalog_filters: { weapon_types: ["dagger"] },
      ignored_conditions: ["condition:1", "group:or_first", "question"],
    }), expect.any(AbortSignal));
    expect(search.mock.calls.at(-1)![0].automatic_conditions).toBeUndefined();
    const hash = new URLSearchParams(view.navigate.mock.calls.at(-1)![0].split("?")[1]);
    expect(hash.get("category")).toBe("weapons");
    expect(hash.getAll("ignore")).toEqual(["condition:1", "group:or_first", "question"]);
    expect(view.container.querySelector(".question-notice")).toBeNull();
    expect(view.container.querySelector(".automatic-conditions")?.textContent).toContain("重量小于5");
    view.dispose();
  });

  it.each([
    ["zh", "subject", "lookup", "已按名称查找"],
    ["en", "subject", "acquisition", "how to obtain"],
    ["en", "subject", "detail", "details about"],
    ["zh", "default_skill", "lookup", "按自带战技"],
    ["en", "default_skill", "lookup", "default skill"],
    ["zh", "compatible", "lookup", "可装配战灰"],
    ["en", "compatible", "lookup", "can take the"],
    ["zh", "weapon_ashes", "filter", "筛选可装在"],
    ["en", "weapon_ashes", "filter", "Ashes of War compatible with"],
    ["zh", "skill", "lookup", "或可装配对应战灰"],
    ["en", "skill", "lookup", "or can take its Ash of War"],
  ] as const)("explains %s %s %s without claiming a result", async (locale, kind, goal, expected) => {
    setLocale(locale, false);
    const search = vi.fn(async (body: SearchRequest) => ({
      ...fixtureSearchResponse(body), total: 0, groups: [], weak_results: [], next_cursor: null,
      query_conditions: { question: { kind, subjects: ["<b>Silver Bell</b>"], goals: [goal] } },
    }));
    const view = mount("q=silver+bell&type=shield", apiFrom(search));
    await tick();
    const note = view.container.querySelector(".question-notice")!;
    expect(note.textContent).toContain(expected);
    expect(note.textContent).toContain("<b>Silver Bell</b>");
    expect(note.querySelector("b")).toBeNull();
    expect(note.querySelector("button")?.textContent).toBe(locale === "zh" ? "按原句搜索" : "Search the original query");
    note.querySelector("button")!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      ignored_conditions: ["question"], entity_types: ["shield"],
    }), expect.any(AbortSignal));
    view.dispose();
  });

  it.each([
    ["zh", "clarify"], ["en", "clarify"], ["zh", "unsupported"], ["en", "unsupported"],
  ] as const)("shows %s %s once in place of unrelated search instructions", async (locale, kind) => {
    setLocale(locale, false);
    const message = kind === "clarify" ? "请补充数值。" : "无法操作游戏。";
    const message_en = kind === "clarify" ? "Please add a number." : "The library cannot control the game.";
    const response: SearchResponse = {
      ...fixtureSearchResponse({ query: "example" }), groups: [], total: 0, weak_results: [], next_cursor: null,
      status: kind === "clarify" ? "ambiguous" : "no_results",
      query_conditions: {
        question: { kind, subjects: [], goals: [], message, message_en },
        issues: kind === "clarify" ? [message] : [], notices: [message],
      },
    };
    const search = vi.fn(async (body: SearchRequest) => body.ignored_conditions?.includes("question")
      ? fixtureSearchResponse(body) : response);
    const view = mount("q=example&type=weapon&theme=moon&ignore=condition%3A1", apiFrom(search));
    await tick();
    const shown = locale === "zh" ? message : message_en;
    expect(view.container.querySelector(".state-panel--empty p")?.textContent).toBe(shown);
    expect(view.container.textContent?.split(shown)).toHaveLength(2);
    expect(view.container.textContent).not.toContain(locale === "zh" ? message_en : message);
    expect(view.container.textContent).not.toMatch(/未找到匹配词条|No matching entries|多个可能|Multiple possible/);
    expect(view.container.querySelector(".automatic-conditions")).toBeNull();
    const actions = view.container.querySelector(".search-empty-actions")!;
    expect(view.container.querySelector(".state-panel--empty")?.nextElementSibling).toBe(actions);
    const undo = actions.querySelector<HTMLButtonElement>('[data-action="search-original-query"]')!;
    expect(actions.firstElementChild).toBe(undo);
    expect(undo.textContent).toBe(locale === "zh" ? "按原句搜索" : "Search the original query");
    expect(actions.textContent).toContain(locale === "zh" ? "调整筛选" : "Adjust filters");
    expect(actions.textContent).toContain(locale === "zh" ? "清除筛选重试" : "Clear filters & retry");
    expect(actions.querySelector("a")?.getAttribute("href")).toContain("#/feedback?");
    expect(response.query_conditions?.notices).toEqual([message]);
    undo.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      query: "example", ignored_conditions: ["condition:1", "question"], entity_types: ["weapon"],
      filters: expect.objectContaining({ theme: "moon" }),
    }), expect.any(AbortSignal));
    expect(view.container.querySelector(".state-panel--empty")).toBeNull();
    expect(view.container.querySelector(".result-link")).not.toBeNull();
    view.dispose();
  });

  it("localizes partial feedback while retaining independent notices and real filter conflicts", async () => {
    setLocale("en", false);
    const message = "此操作不可用。";
    const message_en = "This action is unavailable.";
    const search = vi.fn(async (body: SearchRequest) => ({
      ...fixtureSearchResponse(body),
      query_conditions: {
        question: body.ignored_conditions?.includes("question") ? undefined
          : { kind: "partial", subjects: [], goals: [], message, message_en },
        applied: [{ id: "condition:0", label: "Weight below 5" }],
        notices: body.ignored_conditions?.includes("question") ? ["Only known weights are sorted."]
          : [message, "Only known weights are sorted."],
        issues: ["Conflicting filters."],
      },
    }));
    const view = mount("q=partial&type=shield&ignore=condition%3A4", apiFrom(search));
    await tick();
    const automatic = view.container.querySelector(".automatic-conditions")!;
    expect(automatic.textContent?.split(message_en)).toHaveLength(2);
    expect(automatic.textContent).not.toContain(message);
    expect(automatic.textContent).toContain("Weight below 5");
    expect(automatic.textContent).toContain("Conflicting filters.");
    expect(automatic.textContent).toContain("Only known weights are sorted.");
    expect(automatic.textContent).toContain("Disable auto conditions and search as text");
    const undo = automatic.querySelector<HTMLButtonElement>(".question-notice button")!;
    expect(undo.previousElementSibling?.textContent).toBe(message_en);
    undo.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      ignored_conditions: ["condition:4", "question"], entity_types: ["shield"],
    }), expect.any(AbortSignal));
    expect(view.container.querySelector(".question-notice")).toBeNull();
    expect(view.container.textContent).toContain("Weight below 5");
    expect(view.container.textContent).toContain("Conflicting filters.");
    view.dispose();
  });

  it("offers a text search within a guide when it has no equipment table", async () => {
    const message = "本指南没有逐件装备数据。";
    const search = vi.fn(async (body: SearchRequest): Promise<SearchResponse> => {
      const response = fixtureSearchResponse(body);
      if (body.ignored_conditions?.includes("question")) return response;
      return {
        ...response, groups: [], weak_results: [], total: 0, status: "no_results", next_cursor: null,
        query_conditions: {
          notices: [message],
          question: { kind: "unsupported", subjects: [], goals: [], message },
        },
      };
    });
    const view = mount("q=哪些装备可以用银钟战灰&ignore=group%3Aor_first", apiFrom(search), "example-guide");
    await tick();
    expect(view.container.textContent?.split(message)).toHaveLength(2);
    const actions = view.container.querySelectorAll<HTMLButtonElement>('[data-action="search-original-query"]');
    expect(actions).toHaveLength(1);
    actions[0]!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({
      query: "哪些装备可以用银钟战灰", ignored_conditions: ["group:or_first", "question"],
    }), expect.any(AbortSignal));
    expect(view.container.textContent).not.toContain(message);
    expect(view.container.querySelector(".result-link")).not.toBeNull();
    view.dispose();
  });

  it.each(["clarify", "unsupported", "partial"])("keeps an undo action for %s without optional copy", async kind => {
    const view = mount("q=test", apiFrom(async body => ({
      ...fixtureSearchResponse(body), groups: [], weak_results: [], total: 0, next_cursor: null,
      query_conditions: { question: { kind, subjects: [], goals: [] } },
    })));
    await tick();
    const actions = view.container.querySelectorAll('[data-action="search-original-query"]');
    expect(actions).toHaveLength(1);
    expect(actions[0]!.textContent).toBe("按原句搜索");
    view.dispose();
  });
});

describe("returning to same-name places", () => {
  const api = apiFrom(async body => {
    const response = fixtureSearchResponse(body);
    const places = (body.cursor ? ["640006", "6410600", "6110600"] : ["611006", "640006"]).map(id => ({
      ...response.groups[0]!.results[0]!, entity_type: "location", entity_id: "er:place:" + id, group_id: id,
      display_name: "隐居商人的破屋", name_en: "Isolated Merchant's Shack", hit_channels: ["exact"],
      disambiguation_hint_en: id.startsWith("64") ? "Greyoll's Dragonbarrow" : "Weeping Peninsula",
    }));
    return { ...response, status: "no_results", total: 0, groups: [], group_totals: {}, ordered_result_ids: [],
      query_conditions: { notices: ["同名地点"], notices_en: ["Same-name places"] },
      weak_total: 4, weak_results: places, next_cursor: body.cursor ? null : "more" };
  });
  afterEach(() => vi.restoreAllMocks());

  it.each(["keyboard", "pointer", "wheel", "keydown", "focus"])("focuses the first new article only on keyboard continuation (%s)", async via => {
    const view = mount("q=shack", api);
    try {
      await tick();
      const button = view.container.querySelector<HTMLButtonElement>(".pagination button")!;
      const input = view.container.querySelector<HTMLInputElement>("input[name=query]")!;
      button.focus();
      button.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: via === "pointer" ? 1 : 0 }));
      if (via === "wheel" || via === "keydown") window.dispatchEvent(new Event(via));
      if (via === "focus") input.focus();
      await tick();
      const links = view.container.querySelectorAll(".weak-results .result-link");
      expect(links).toHaveLength(4);
      expect(links[2]?.id).toBe("search-result-er:place:6410600");
      expect(document.activeElement).toBe(via === "keyboard" ? links[2] : via === "focus" ? input : document.body);
    } finally { view.dispose(); }
  });

  it.each(["below", "visible", "above", "interrupted"])("keeps the translated title and region in view (%s)", async position => {
    setLocale("en", false);
    const root = document.createElement("main");
    const header = document.createElement("header");
    header.className = "site-header";
    document.body.append(header, root);
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const adjust = vi.spyOn(window, "scrollBy").mockImplementation(() => {});
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function(this: Element) {
      if (this === header) return new DOMRect(0, 0, 320, 64);
      if (this.matches(".catalog-result-text")) return new DOMRect(0, 0, 142, innerHeight + 120);
      const top = position === "above" ? 34 : position === "visible" ? 165 : innerHeight - 105;
      if (this.matches(".result-link")) return new DOMRect(0, top, 142, 60);
      if (this.matches(".catalog-result-hint")) return new DOMRect(0, top + 65, 142, 90);
      return new DOMRect();
    });
    const focus = "search-result-er:place:640006";
    const dispose = mountSearchPage(root, {
      api, query: new URLSearchParams("q=shack"), currentUrl: () => "", navigate: vi.fn(),
      readPosition: () => ({ hash: "#/search?q=shack", focus, scrollY: 179 }),
    });
    try {
      if (position === "interrupted") window.dispatchEvent(new Event("touchstart"));
      await tick();
      if (position === "interrupted") {
        expect(scroll).not.toHaveBeenCalled();
        expect(document.activeElement).toBe(document.body);
      } else {
        expect(scroll).toHaveBeenCalledWith({ top: 179, behavior: "instant" });
        expect(document.activeElement?.id).toBe(focus);
        expect(document.activeElement?.closest("li")?.textContent).toContain("Greyoll's Dragonbarrow");
      }
      if (position === "above" || position === "below") {
        expect(adjust).toHaveBeenCalledExactlyOnceWith({ top: position === "above" ? -30 : 50, behavior: "instant" });
      } else expect(adjust).not.toHaveBeenCalled();
    } finally { dispose(); }
  });
});

describe("catalog navigation while results are pending", () => {
  async function pendingCatalog() {
    let finish!: () => void;
    const pending = new Promise<void>(resolve => { finish = resolve; });
    const catalog = vi.fn(async ({ offset, types }: { offset: number; types: string[] }) => {
      if (offset || types.length) await pending;
      const type = types[0] ?? "weapon";
      return {
        total: 90, offset, limit: 30, facets: {},
        items: [{ id: `er:${type}:${offset + 1}`, name: "词条", type, dlc: 0 }],
      };
    });
    const api = { catalog, ...apiFrom(async request => { await pending; return fixtureSearchResponse(request); }) };
    const view = mount("", api);
    await tick();
    const results = view.container.querySelector<HTMLElement>(".search-results")!;
    results.scrollIntoView = vi.fn();
    const input = view.container.querySelector<HTMLInputElement>("[name=query]")!;
    const armor = view.container.querySelector<HTMLInputElement>("[name=category][value=armor]")!;
    const next = results.querySelectorAll<HTMLButtonElement>(".catalog-pagination button")[1]!;
    return { ...view, catalog, results, input, armor, next, finish };
  }

  it.each(["category", "query", "page"])("rejects stale pager clicks and jumps after a new %s", async via => {
    const { results, next, armor, input, navigate, catalog, finish, dispose } = await pendingCatalog();
    try {
      const old = results.querySelector(".result-link")!;
      const jump = results.querySelector<HTMLInputElement>(".catalog-page-jump input")!;
      if (via === "category") armor.click();
      else if (via === "query") {
        input.value = "moon";
        input.form!.requestSubmit();
      } else next.click();
      expect(results.getAttribute("aria-busy")).toBe("true");
      next.click();
      jump.value = "3";
      jump.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      expect(navigate).toHaveBeenCalledTimes(1);
      expect(catalog).toHaveBeenCalledTimes(via === "query" ? 1 : 2);
      expect(old.closest("[inert]")).not.toBeNull();
      expect(jump.closest("[inert]")).not.toBeNull();
      expect(armor.closest("[inert]")).toBeNull();
      finish();
      await tick();
      expect(results.querySelector("[inert]")).toBeNull();
      expect(results.querySelector(".result-link")).not.toBe(old);
      if (via === "category") expect(results.querySelector(".result-link")?.id).toContain("armor:1");
      if (via === "page") expect(results.querySelector(".result-link")?.id).toContain("weapon:31");
      if (via === "query") expect(navigate).toHaveBeenCalledWith("#/search?q=moon");
      next.click();
      expect(navigate).toHaveBeenCalledTimes(1);
    } finally { dispose(); }
  });

  it.each(["none", "focus", "input", "pointerdown", "touchstart", "wheel", "keydown", "scroll"])(
    "only positions a new page if the user has not moved on (%s)", async via => {
      const { results, next, input, finish, dispose } = await pendingCatalog();
      try {
        next.focus();
        next.click();
        if (via === "focus") input.focus();
        else if (via === "input") {
          input.value = "Moon";
          input.dispatchEvent(new Event("input", { bubbles: true }));
        } else if (via !== "none") window.dispatchEvent(new Event(via));
        finish();
        await tick();
        expect(results.querySelector(".result-link")?.id).toContain("weapon:31");
        expect(results.scrollIntoView).toHaveBeenCalledTimes(via === "none" ? 1 : 0);
        expect(document.activeElement).toBe(via === "none" ? results.querySelector("h2") : via === "focus" ? input : document.body);
        if (via === "input") expect(input.value).toBe("Moon");
      } finally { dispose(); }
    },
  );

  it.each([false, true])("distinguishes a queued pager focus scroll from a later movement (%s)", async moved => {
    const { container, results, next, finish, dispose } = await pendingCatalog();
    try {
      vi.stubGlobal("scrollY", 1900);
      next.focus();
      expect(searchAnchor(container).focus).toBe(next.id);
      next.click();
      window.dispatchEvent(new Event("scroll"));
      expect(searchAnchor(container).focus).toBeNull();
      if (moved) {
        vi.stubGlobal("scrollY", 1600);
        window.dispatchEvent(new Event("scroll"));
      }
      finish();
      await tick();
      expect(results.scrollIntoView).toHaveBeenCalledTimes(moved ? 0 : 1);
      expect(document.activeElement).toBe(moved ? document.body : results.querySelector("h2"));
    } finally { vi.unstubAllGlobals(); dispose(); }
  });

  it.each(["deep", "visible", "wheel", "scroll", "indirect", "drawer"])(
    "only reveals an offscreen catalog on direct sidebar category changes (%s)", async via => {
      const { results, armor, container, finish, dispose } = await pendingCatalog();
      try {
        vi.spyOn(results, "getBoundingClientRect").mockReturnValue(new DOMRect(0, via === "visible" ? 150 : -220, 900, 900));
        if (via === "drawer") container.querySelector<HTMLButtonElement>(".filter-orb")!.click();
        if (via === "indirect") container.querySelector<HTMLInputElement>("[name=category]:checked")!.focus();
        else armor.focus();
        armor.click();
        if (via === "wheel" || via === "scroll") window.dispatchEvent(new Event(via));
        finish();
        await tick();
        expect(results.querySelector(".result-link")?.id).toContain("armor:1");
        expect(results.scrollIntoView).toHaveBeenCalledTimes(via === "deep" ? 1 : 0);
        if (via !== "indirect") expect(document.activeElement).toBe(armor);
        if (via === "drawer") {
          expect(results.inert).toBe(true);
          container.querySelector<HTMLButtonElement>(".filter-close")!.click();
          expect(results.inert).toBe(false);
        }
      } finally { dispose(); }
    },
  );

  it("keeps retry and the new pager usable after a failed page request", async () => {
    const { results, next, catalog, finish, navigate, dispose } = await pendingCatalog();
    try {
      catalog.mockRejectedValueOnce(new Error("offline"));
      next.click();
      await tick();
      const retry = results.querySelector<HTMLButtonElement>(".state-panel button")!;
      expect(retry.closest("[inert]")).toBeNull();
      retry.click();
      finish();
      await tick();
      expect(results.querySelector(".result-link")?.id).toContain("weapon:31");
      results.querySelector<HTMLButtonElement>(".catalog-pagination button")!.click();
      await tick();
      expect(navigate).toHaveBeenCalledTimes(2);
      expect(results.querySelector(".result-link")?.id).toContain("weapon:1");
    } finally { dispose(); }
  });

  it("does not turn a touch on retired results into a click on a replacement card", async () => {
    const { results, next, finish, dispose } = await pendingCatalog();
    const touch = (target: Element, type: string) => target.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
    try {
      next.click();
      // An inert child redirects the touch to the result container, even if replaced before touchend.
      expect(touch(results, "touchstart")).toBe(true);
      finish();
      await tick();
      expect(touch(results, "touchend")).toBe(false);
      const link = results.querySelector(".result-link")!;
      expect(touch(link, "touchstart")).toBe(true);
      expect(touch(link, "touchend")).toBe(true);
      expect(touch(results, "touchstart")).toBe(true);
      expect(touch(results, "touchend")).toBe(true);
    } finally { dispose(); }
  });
});

describe("search page", () => {
  it("retries a transient load-more failure once per click without discarding prior rows", async () => {
    let failures = 2;
    const search = vi.fn(async (body: SearchRequest) => {
      if (body.cursor && failures-- > 0) throw new ApiClientError("offline", "network");
      const data = fixtureSearchResponse(body);
      const id = body.cursor ? "second" : "first";
      const row = { ...data.groups[0]!.results[0]!, entity_id: id, article_entity_id: id, group_id: "group:" + id };
      return { ...data, groups: [{ name: row.entity_type, total: 2, results: [row] }], total: 2,
        ordered_result_ids: [id], weak_total: 0, weak_results: [], next_cursor: body.cursor ? null : "second-page" };
    });
    const { container, dispose } = mount("q=剑", apiFrom(search));
    try {
      await tick();
      const first = container.querySelector(".result-link")!;
      const retry = () => container.querySelector<HTMLButtonElement>(".search-append-error button")!;
      const more = container.querySelector<HTMLButtonElement>(".pagination button")!;
      more.focus();
      more.click();
      await tick();
      expect(document.activeElement).toBe(retry());
      expect(container.querySelector(".pagination button:enabled")).toBeNull();
      retry().click();
      retry().click();
      await tick();
      expect(container.querySelectorAll(".search-append-error")).toHaveLength(1);
      expect(search).toHaveBeenCalledTimes(3);
      retry().click();
      await tick();
      expect(search.mock.calls.slice(1).map(([request]) => request.cursor)).toEqual(["second-page", "second-page", "second-page"]);
      expect(container.querySelector(".result-link")).toBe(first);
      expect(container.querySelectorAll(".result-link")).toHaveLength(2);
      expect(retry()).toBeNull();
      expect(document.activeElement).toBe(container.querySelectorAll(".result-link")[1]);
    } finally { dispose(); container.remove(); }
  });

  it("returns focus after a retry without taking it back from a new draft", async () => {
    const search = vi.fn(async (request: SearchRequest) => fixtureSearchResponse(request));
    search.mockRejectedValueOnce(new Error("offline"));
    const { container, dispose } = mount("q=剑", apiFrom(search));
    try {
      await tick();
      const retry = () => container.querySelector<HTMLButtonElement>(".state-panel--error button")!;
      retry().focus();
      retry().click();
      await tick();
      expect(document.activeElement).toBe(container.querySelector(".results-header h2"));
      search.mockRejectedValueOnce(new Error("offline"));
      const input = container.querySelector<HTMLInputElement>("[name=query]")!;
      input.form!.requestSubmit();
      await tick();
      retry().focus();
      retry().click();
      input.focus();
      await tick();
      expect(document.activeElement).toBe(input);
    } finally { dispose(); container.remove(); }
  });

  it.each(["zh", "en"] as const)("appends rows without replacing open configurations or adding totals on cursor expiry (%s)", async lang => {
    setLocale(lang, false);
    const search = vi.fn(async (body: SearchRequest) => {
      if (body.cursor === "expired") throw new ApiClientError("排序结果已过期", "http", 409, "cursor_mismatch");
      const response = fixtureSearchResponse(body);
      const base = response.groups[0]!.results[0]!;
      const row = { ...base, entity_id: body.cursor ? "second" : "first", group_id: body.cursor ? "identity:second" : "identity:first",
        matching_configurations: [{ affinity: "blood", upgrade_level: 0, values: { weight: 1.5 } }] };
      return { ...response, total: 2, groups: [{ name: row.entity_type, total: 2, results: [row] }],
        ordered_result_ids: [row.entity_id], weak_total: 0, weak_results: [], next_cursor: body.cursor ? "expired" : "second-page" };
    });
    const view = mount("q=描述", apiFrom(search));
    await tick();
    const title = view.container.querySelector(".results-header h2");
    expect(title?.textContent).toBe(lang === "zh" ? "搜索结果" : "Search Results");
    expect(view.container.querySelector(".results-header .count-badge")).toBeNull();
    const card = view.container.querySelector<HTMLElement>(".result-groups .catalog-results > li")!;
    card.querySelector<HTMLDetailsElement>("details")!.open = true;
    view.container.querySelector<HTMLButtonElement>(".pagination button")!.click();
    await tick();
    expect([...view.container.querySelectorAll<HTMLElement>(".result-groups .catalog-results > li")].map(row => row.dataset.groupId)).toEqual(["identity:first", "identity:second"]);
    expect(view.container.querySelector(".result-groups .catalog-results > li")).toBe(card);
    expect(card.querySelector("details")!.open).toBe(true);
    expect(view.container.querySelector(".results-header h2")).toBe(title);
    expect(view.container.querySelector(".results-header .count-badge")).toBeNull();
    view.container.querySelector<HTMLButtonElement>(".pagination button")!.click();
    await tick();
    expect(view.container.querySelectorAll(".result-groups .catalog-results > li")).toHaveLength(2);
    expect(view.container.textContent).toContain(lang === "zh" ? "更多结果暂不可用" : "Cannot Load More Results");
    view.container.querySelector<HTMLButtonElement>(".search-append-error button")!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: null }), expect.any(AbortSignal));
    view.dispose();
  });

  it("shows automatic conditions and revokes them without changing manual filters", async () => {
    const search = vi.fn(async (body: SearchRequest) => ({ ...fixtureSearchResponse(body),
      query_conditions: { applied: [{ id: "condition:0", label: "重量小于5" }], issues: ["条件冲突，请调整输入或手动条件。"] } }));
    const view = mount("q=重量小于5的武器&type=weapon", apiFrom(search));
    await tick();
    expect(view.container.textContent).toContain("这些条件尚未执行");
    view.container.querySelector<HTMLButtonElement>('[aria-label="撤销自动条件：重量小于5"]')!.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({ ignored_conditions: ["condition:0"], entity_types: ["weapon"] }), expect.any(AbortSignal));
    const prose = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find(button => button.textContent === "撤销自动条件，仅按描述搜索")!;
    prose.click(); await tick();
    expect(search).toHaveBeenLastCalledWith(expect.objectContaining({ automatic_conditions: false, entity_types: ["weapon"] }), expect.any(AbortSignal));
    view.dispose();
  });

  it("shows each article once and promotes a reference when its main row arrives", async () => {
    const api = apiFrom(async (body) => {
      const response = fixtureSearchResponse(body);
      const base = response.groups[0]!.results[0]!;
      const row = (id: string, article: string) => ({
        ...base, entity_id: id, group_id: `group:${id}`, article_entity_id: article, display_name: "同名配置",
      });
      const main = body.cursor
        ? [row("later", "first"), row("strong", "shared"), row("independent", "independent")]
        : [row("first", "first"), row("copy", "first")];
      const weak = [row("reference", "shared"), row("duplicate-reference", "shared"), row("first-reference", "first")];
      return { ...response, groups: [{ ...response.groups[0]!, results: main }],
        ordered_result_ids: main.map(result => result.entity_id),
        weak_total: weak.length, weak_results: weak, next_cursor: body.cursor ? null : "second-page" };
    });
    const view = mount("q=描述", api);
    await tick();
    expect(view.container.querySelectorAll(".result-groups .result-link")).toHaveLength(1);
    expect(view.container.querySelectorAll(".weak-results .result-link")).toHaveLength(1);
    const more = view.container.querySelector<HTMLButtonElement>(".pagination button")!;
    more.focus();
    more.click();
    await tick();
    const cards = [...view.container.querySelectorAll<HTMLElement>(".result-groups .catalog-results > li")];
    expect(cards.map(card => card.dataset.articleId)).toEqual(["first", "shared", "independent"]);
    expect(document.activeElement).toBe(cards[2]!.querySelector(".result-link"));
    expect(view.container.querySelector(".weak-results")).toBeNull();
    view.dispose();
  });

  it.each(["zh", "en"] as const)("displays unverified place alternatives without a contradictory empty panel in %s", async locale => {
    setLocale(locale, false);
    const api = apiFrom(async body => {
      const response = fixtureSearchResponse(body);
      const suggestion = { ...response.groups[0]!.results[0]!, entity_type: "location", hit_channels: ["exact"] };
      return { ...response, status: "no_results", total: 0, groups: [], group_totals: {},
        query_conditions: { notices: ["未核实地点类型。"], notices_en: ["Unverified place type."] },
        ordered_result_ids: [], weak_total: 1, weak_results: [suggestion] };
    });
    const view = mount("q=Star+Lake+Area", api);
    await tick();
    expect(view.container.textContent).toContain(locale === "zh" ? "未核实地点类型。" : "Unverified place type.");
    expect(view.container.querySelector(".weak-results h2")?.textContent).toBe(locale === "zh" ? "同名地点" : "Places with this name");
    expect(view.container.querySelector(".result-groups, .state-panel--empty, .results-header .count-badge")).toBeNull();
    expect(view.container.querySelector(".weak-results .result-link")).not.toBeNull();
    expect(view.container.querySelector(".search-empty-actions button")).not.toBeNull();
    view.dispose();
  });

  it("shows verified name corrections as suggestions without claiming a match", async () => {
    const api = apiFrom(async (body) => {
      const response = fixtureSearchResponse(body);
      const suggestion = { ...response.groups[0]!.results[0]!, hit_channels: ["fuzzy"] };
      return { ...response, status: "no_results", total: 0, groups: [], group_totals: {},
        ordered_result_ids: [], weak_total: 1, weak_results: [suggestion] };
    });
    const view = mount("q=moon", api);
    await tick();
    expect(view.container.querySelector(".weak-results h2")?.textContent).toBe("你是否想找");
    expect(view.container.textContent).toContain("没有找到这个名称");
    expect(view.container.querySelector(".state-panel--empty p")).toBeNull();
    expect(view.container.querySelector(".result-groups .result-link")).toBeNull();
    expect(view.container.querySelector(".weak-results .result-link")).not.toBeNull();
    view.dispose();
  });

  it("uses the standard catalogue rows with server relevance and no separate search cards", async () => {
    const api = apiFrom(async (body) => {
      const response = fixtureSearchResponse(body);
      const result = response.groups[0]!.results[0]!;
      result.preview = { text: "当前词条的可靠简介", evidence_ids: [result.evidence[0]!.evidence_id], kind: "description" };
      result.equipment_hint = { attack_power: { fire: 171.6 }, status_buildup: { madness: 60 } };
      const other = { ...result, entity_id: "demo:location:1", display_name: "名称匹配地点", entity_type: "location", preview: null, equipment_hint: null };
      response.groups = [{ name: "weapon", total: 1, results: [result] }, { name: "location", total: 1, results: [other] }];
      response.ordered_result_ids = [other.entity_id, result.entity_id];
      return response;
    });
    const view = mount("q=moon", api);
    await tick();
    expect(view.container.querySelector(".result-link")?.textContent).toBe("名称匹配地点");
    expect(view.container.querySelector(".result-preview")).toBeNull();
    expect(view.container.textContent).toContain("基础攻击 火 171.6 · 异常累积 发狂 60");
    expect(view.container.textContent).not.toContain("当前词条的可靠简介");
    expect(view.container.textContent).not.toContain("暂无可靠简介");
    expect(view.container.querySelector(".catalog-results .catalog-result-name")).not.toBeNull();
    expect(view.container.querySelector(".result-card")).toBeNull();
    expect(view.container.querySelector(".result-evidence")).toBeNull();
    expect(view.container.querySelector(".search-results")?.textContent).not.toContain("build");
    view.dispose();
  });
  it("restores filters from the URL and renders safe standard entry links", async () => {
    const publicApi = apiFrom(async (body) => {
      const response = fixtureSearchResponse(body);
      for (const group of response.groups) for (const result of group.results) {
        for (const evidence of result.evidence) {
          evidence.publicly_releasable = true;
          evidence.source_refs = [{ source_type: "repository", publicly_releasable: true }];
        }
      }
      return response;
    });
    const view = mount("q=%E6%9A%97%E6%9C%88&type=weapon&scope=dlc&context=pvp&theme=moon&stat_min=10", publicApi);
    await tick();

    expect(view.container.querySelector<HTMLInputElement>("[name=query]")?.value).toBe("暗月");
    expect(view.container.querySelector<HTMLInputElement>("[name=category][value=weapons]")?.checked).toBe(true);
    expect(view.container.querySelector<HTMLSelectElement>("[name=content_scope]")?.value).toBe("dlc");
    expect(view.container.querySelector(".result-link")?.getAttribute("href")).toBe(
      "#/entry/er%3Aweapon%3Adark-moon-greatsword",
    );
    expect(view.container.querySelector(".catalog-results .catalog-result-name")).not.toBeNull();
    expect(view.container.textContent).not.toContain("名称与主题词同时命中");
    expect(view.container.querySelector(".result-evidence")).toBeNull();
    expect(view.container.textContent).not.toContain("local_dataset");
    expect(view.container.textContent).not.toContain("数值语境");
    expect(view.container.querySelector("[name=stat_context]")).toBeNull();
    view.dispose();
  });

  it("cancels the previous request and prevents a stale response from replacing the latest", async () => {
    const pending = new Map<string, (value: SearchResponse) => void>();
    const signals = new Map<string, AbortSignal | undefined>();
    const api = apiFrom((body, signal) => new Promise((resolve) => {
      pending.set(body.query, resolve);
      signals.set(body.query, signal);
    }));
    const view = mount("", api);
    const form = view.container.querySelector<HTMLFormElement>("form") as HTMLFormElement;
    const input = form.querySelector<HTMLInputElement>("[name=query]") as HTMLInputElement;

    input.value = "第一次";
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    input.value = "第二次";
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    expect(signals.get("第一次")?.aborted).toBe(true);

    const latest = fixtureSearchResponse({ query: "第二次" });
    latest.groups[0]!.results[0]!.display_name = "第二次结果";
    pending.get("第二次")?.(latest);
    await tick();
    expect(view.container.textContent).toContain("第二次结果");

    const stale = fixtureSearchResponse({ query: "第一次" });
    stale.groups[0]!.results[0]!.display_name = "过期结果";
    pending.get("第一次")?.(stale);
    await tick();
    expect(view.container.textContent).not.toContain("过期结果");
    view.dispose();
  });

  it("accepts legacy context links but does not generate internal context on a new submit", async () => {
    const search = vi.fn(async (body: SearchRequest) => fixtureSearchResponse(body));
    const view = mount("q=moon&context=shared", apiFrom(search));
    await tick();
    expect(search).toHaveBeenNthCalledWith(
      1,
      expect.objectContaining({ stat_context: "shared" }),
      expect.any(AbortSignal),
    );

    const form = view.container.querySelector<HTMLFormElement>("form")!;
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await tick();
    expect(search).toHaveBeenLastCalledWith(
      expect.objectContaining({ stat_context: "any" }),
      expect.any(AbortSignal),
    );
    expect(view.navigate).toHaveBeenLastCalledWith("#/search?q=moon");
    view.dispose();
  });

  it("groups filters by player task and synchronizes common category chips", async () => {
    const search = vi.fn(async (body: SearchRequest) => fixtureSearchResponse(body));
    const view = mount("", apiFrom(search));
    expect(view.container.querySelectorAll('[name=category]:checked')).toHaveLength(1);
    expect(view.container.textContent).not.toContain("在哪里 / 如何获得");
    expect(view.container.textContent).toContain("数值条件");
    expect(view.container.textContent).not.toContain("高级匹配");
    expect(view.container.textContent).not.toContain("实体类型与结构化筛选");

    const equipment = [...view.container.querySelectorAll<HTMLLabelElement>(".category-chip")]
      .find((label) => label.textContent === "武器")!;
    equipment.querySelector<HTMLInputElement>("input")!.click();
    const form = view.container.querySelector<HTMLFormElement>("form")!;
    form.querySelector<HTMLInputElement>("[name=query]")!.value = "月";
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await tick();

    expect(search).toHaveBeenCalledWith(
      expect.objectContaining({ entity_types: ["weapon", "shield", "ammo"] }),
      expect.any(AbortSignal),
    );
    expect(view.container.querySelectorAll(".filter-chip").length).toBeGreaterThan(0);
    view.dispose();
  });

  it.each([
    ["无结果", "未找到匹配词条"],
    ["歧义", "找到多个可能的词条"],
    ["弱结果", "可能相关"],
    ["降级", "部分资料暂时无法加载"],
  ])("keeps the %s response state distinct", async (query, expected) => {
    const view = mount(`q=${encodeURIComponent(query)}`);
    await tick();
    expect(view.container.textContent).toContain(expected);
    view.dispose();
  });

  it.each([
    [new ApiClientError("请求超时", "timeout"), "检索超时"],
    [new ApiClientError("无法连接", "network"), "无法连接资料库"],
  ])("renders transport failures without dropping URL state", async (error, expected) => {
    const view = mount("q=test", apiFrom(async () => { throw error; }));
    await tick();
    expect(view.container.textContent).toContain(expected);
    expect(view.container.querySelector<HTMLInputElement>('[name="query"]')?.value).toBe("test");
    view.dispose();
  });

  it("uses the service cursor for pagination and copies the current share URL", async () => {
    const search = vi.fn(async (body: SearchRequest) => fixtureSearchResponse(body));
    const view = mount("q=moon", apiFrom(search));
    await tick();

    view.container.querySelector<HTMLButtonElement>(".pagination button")?.click();
    await tick();
    expect(search).toHaveBeenLastCalledWith(
      expect.objectContaining({ cursor: "fixture-page-2" }),
      expect.any(AbortSignal),
    );
    expect(view.navigate).not.toHaveBeenCalled();

    view.container.querySelector<HTMLButtonElement>("[data-action=copy-url]")?.click();
    await tick();
    expect(view.copyText).toHaveBeenCalledWith("http://localhost/ui/#/search?q=%E6%9A%97%E6%9C%88");
    expect(view.container.textContent).toContain("链接已复制");
    view.dispose();
  });

  it("renders standard rows without exposing local source metadata", async () => {
    const view = mount("q=moon", resolvedApi());
    await tick();
    expect(view.container.querySelector(".catalog-results .result-link")).not.toBeNull();
    expect(view.container.querySelector(".evidence-list")).toBeNull();
    expect(view.container.textContent).not.toContain("local_dataset");
    view.dispose();
  });

});

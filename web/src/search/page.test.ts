import { describe, expect, it, vi } from "vitest";

import type { ApiClient } from "../api/client";
import { ApiClientError } from "../api/client";
import { fixtureSearchResponse } from "../api/fixtures";
import type { SearchRequest, SearchResponse } from "../api/types";
import { mountSearchPage } from "./page";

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

function mount(query: string, api: SearchApi = resolvedApi()) {
  const container = document.createElement("main");
  document.body.append(container);
  const navigate = vi.fn();
  const copyText = vi.fn(async () => undefined);
  const dispose = mountSearchPage(container, {
    api,
    query: new URLSearchParams(query),
    navigate,
    currentUrl: () => "http://localhost/ui/#/search?q=%E6%9A%97%E6%9C%88",
    copyText,
  });
  return { container, navigate, copyText, dispose };
}

describe("search page", () => {
  it("appends standard rows without replacing open configurations and keeps them on cursor expiry", async () => {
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
    const card = view.container.querySelector<HTMLElement>(".result-groups .catalog-results > li")!;
    card.querySelector<HTMLDetailsElement>("details")!.open = true;
    view.container.querySelector<HTMLButtonElement>(".pagination button")!.click();
    await tick();
    expect([...view.container.querySelectorAll<HTMLElement>(".result-groups .catalog-results > li")].map(row => row.dataset.groupId)).toEqual(["identity:first", "identity:second"]);
    expect(view.container.querySelector(".result-groups .catalog-results > li")).toBe(card);
    expect(card.querySelector("details")!.open).toBe(true);
    view.container.querySelector<HTMLButtonElement>(".pagination button")!.click();
    await tick();
    expect(view.container.querySelectorAll(".result-groups .catalog-results > li")).toHaveLength(2);
    expect(view.container.textContent).toContain("更多结果暂不可用");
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
    view.container.querySelector<HTMLButtonElement>(".pagination button")!.click();
    await tick();
    const cards = [...view.container.querySelectorAll<HTMLElement>(".result-groups .catalog-results > li")];
    expect(cards.map(card => card.dataset.articleId)).toEqual(["first", "shared", "independent"]);
    expect(view.container.querySelector(".weak-results")).toBeNull();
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
    expect(view.container.textContent).toContain("没有找到完全匹配的名称");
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
    ["歧义", "查询存在多个合理解释"],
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

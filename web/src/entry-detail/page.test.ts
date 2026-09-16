import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse } from "../api/types";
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
    currentUrl: () => "http://localhost/ui/#/entry/example",
  });
  return { container, navigate, dispose };
}

async function rendered(container: HTMLElement): Promise<void> {
  await vi.waitFor(() => expect(container.querySelector(".entry-heading h1")).not.toBeNull());
}

describe("entry detail page", () => {
  it.each([
    ["er:weapon:dark-moon-greatsword", "暗月大剑", "武器数值"],
    ["demo:armor:carian-knight", "卡利亚骑士铠甲", "防具数值"],
    ["er:sorcery:rannis-dark-moon", "菈妮的暗月", "法术消耗与需求"],
    ["er:character:ranni", "菈妮", "相关记录"],
    ["demo:creature:black-knife-assassin", "黑刀刺客", "相关记录"],
    ["er:location:moonlight-altar", "月光祭坛", "地点说明"],
    ["demo:material:smithing-stone", "锻造石", "物品用途"],
    ["demo:consumable:flask", "红露滴圣杯瓶", "基本资料"],
    ["demo:item:map", "地图：宁姆格福", "基本资料"],
  ])("renders the player-facing fixture for %s", async (entityId, name, sectionTitle) => {
    const { container, dispose } = mount(new ApiClient({ mode: "fixture" }), entityId);
    await rendered(container);
    expect(container.textContent).toContain(name);
    expect(container.textContent).toContain(sectionTitle);
    expect(container.textContent).not.toContain("build_id");
    expect(container.textContent).not.toContain("schema_version");
    dispose();
  });

  it("restores shareable controls and sends the matching REST query", async () => {
    const entryDetail = vi.fn().mockResolvedValue(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
    const api = { entryDetail } as unknown as ApiClient;
    const query = new URLSearchParams("version=1.16&context=pve&upgrade=10&affinity=keen");
    const { container, navigate, dispose } = mount(api, undefined, query);
    await rendered(container);
    expect(entryDetail).toHaveBeenCalledWith(
      "er:weapon:dark-moon-greatsword",
      expect.objectContaining({}),
      expect.any(AbortSignal),
    );
    expect((entryDetail.mock.calls[0]?.[1] as URLSearchParams).toString()).toBe(
      "game_version=1.16&context=pve&upgrade_level=10&affinity=keen",
    );
    const form = container.querySelector("form") as HTMLFormElement;
    (form.elements.namedItem("upgrade") as HTMLInputElement).value = "0";
    form.dispatchEvent(new SubmitEvent("submit", { bubbles: true, cancelable: true }));
    expect(navigate).toHaveBeenCalledWith(expect.stringContaining("upgrade=0"));
    await vi.waitFor(() => expect(entryDetail).toHaveBeenCalledTimes(2));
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

  it("keeps overview facts for characters", async () => {
    const response = structuredClone(fixtureEntryDetail("er:character:ranni"));
    const overview = response.sections.find((section) => section.kind === "overview")!;
    overview.data!.facts = [{ evidence: "人物事实摘要" }];
    const api = { entryDetail: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const { container, dispose } = mount(api, "er:character:ranni");
    await rendered(container);
    expect(container.querySelector("[data-section-kind=overview] h2")?.textContent).toBe("概览");
    expect(container.textContent).toContain("人物事实摘要");
    dispose();
  });

  it("survives restricted and unknown sections without exposing raw payloads", async () => {
    const response = structuredClone(fixtureEntryDetail("demo:item:map"));
    response.sections[0] = {
      ...response.sections[0]!,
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
    missingView.dispose();

    const timeout = { entryDetail: vi.fn().mockRejectedValue(new ApiClientError("raw timeout", "timeout")) } as unknown as ApiClient;
    const timeoutView = mount(timeout);
    await vi.waitFor(() => expect(timeoutView.container.textContent).toContain("加载时间过长"));
    timeoutView.dispose();

    const unsupported = fixtureEntryDetail("demo:item:map");
    unsupported.schema_version = "entry-detail-v99";
    const schemaView = mount({ entryDetail: vi.fn().mockResolvedValue(unsupported) } as unknown as ApiClient);
    await vi.waitFor(() => expect(schemaView.container.textContent).toContain("详情格式与当前页面不兼容"));
    schemaView.dispose();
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

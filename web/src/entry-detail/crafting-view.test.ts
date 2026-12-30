import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
import { fixtureCrafting } from "../api/fixtures";
import type { CraftingResponse } from "../api/types";
import { mountCraftingView } from "./crafting-view";

function mount(entityId: string, api: ApiClient = new ApiClient({ mode: "fixture" }), query = new URLSearchParams()) {
  const container = document.createElement("div");
  document.body.append(container);
  const updateQuery = vi.fn();
  const dispose = mountCraftingView(container, {
    api,
    entityId,
    query,
    gameVersion: "1.16",
    updateQuery,
  });
  return { container, updateQuery, dispose };
}

describe("crafting view", () => {
  it.each([
    ["demo:material:erdleaf-flower", "这种材料可以制作"],
    ["demo:consumable:warming-stone", "制作此物品需要"],
  ])("gives a single recipe direction one heading for %s", async (entityId, title) => {
    const response = fixtureCrafting(entityId);
    const container = document.createElement("div");
    const dispose = mountCraftingView(container, {
      api: { crafting: async () => response } as unknown as ApiClient, entityId, query: new URLSearchParams(),
      gameVersion: "1.16", localBuild: response.build_id, updateQuery: vi.fn(),
    });
    try {
      await vi.waitFor(() => expect(container.querySelector("h2")?.textContent).toBe(title));
      expect(container.querySelector(".crafting-group > h3, .explorer-heading")).toBeNull();
      expect(container.querySelector(".crafting-card .result-link")).not.toBeNull();
    } finally { dispose(); }
  });

  it.each([403, 404, 429, 503])("only offers a retry for a temporary crafting error (%i)", async status => {
    const api = { crafting: vi.fn().mockRejectedValue(new ApiClientError("private response", "http", status)) };
    const view = mount("demo:material:erdleaf-flower", api as unknown as ApiClient);
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".state-panel--error")).not.toBeNull());
      expect(!!view.container.querySelector("button")).toBe(status === 429 || status === 503);
      expect(view.container.textContent).not.toContain("private response");
    } finally { view.dispose(); }
  });

  it("retries a failed read in the same direction without allowing an old trigger to re-open a disposed view", async () => {
    const id = "demo:material:erdleaf-flower";
    const crafting = vi.fn().mockRejectedValueOnce(new Error("offline")).mockResolvedValue(fixtureCrafting(id));
    const view = mount(id, { crafting } as unknown as ApiClient, new URLSearchParams("crafting_direction=outputs"));
    await vi.waitFor(() => expect(view.container.textContent).toContain("重试"));
    const retry = view.container.querySelector<HTMLButtonElement>(".state-panel--error button")!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(view.container.textContent).toContain("温热石"));
    expect(crafting.mock.calls[1]?.[1].get("direction")).toBe("outputs");
    expect(document.activeElement).toBe(view.container);
    view.dispose();
    retry.click();
    expect(crafting).toHaveBeenCalledTimes(2);
  });

  it("shows products reachable from a material with quantities and a detail jump", async () => {
    const view = mount("demo:material:erdleaf-flower");
    await vi.waitFor(() => expect(view.container.textContent).toContain("这种材料可以制作"));
    expect(view.container.textContent).toContain("温热石");
    expect(view.container.textContent).toContain("每次消耗 1 份此材料，制作得到 1 份产物");
    expect(view.container.textContent).toContain("需要制作笔记，名称暂无");
    expect(view.container.querySelector<HTMLAnchorElement>(".crafting-card .result-link")?.hash).toContain("demo%3Aconsumable%3Awarming-stone");
    view.dispose();
  });

  it("shows materials required by a product and preserves direction wording", async () => {
    const view = mount("demo:consumable:warming-stone");
    await vi.waitFor(() => expect(view.container.textContent).toContain("制作此物品需要"));
    expect(view.container.textContent).toContain("落叶花");
    expect(view.container.textContent).toContain("需要 1 份材料，每次制作得到 1 份产物");
    view.dispose();
  });

  it("maps direction controls and pagination to REST query state", async () => {
    const first = fixtureCrafting("demo:material:erdleaf-flower");
    first.note = "实体 er:goods:300 返回 2 条审核制作链接，请使用 next_cursor";
    first.next_cursor = "fixture-crafting-page-2";
    first.is_truncated = true;
    const crafting = vi.fn().mockResolvedValue(first);
    const api = { crafting } as unknown as ApiClient;
    const view = mount("demo:material:erdleaf-flower", api);
    await vi.waitFor(() => expect(view.container.textContent).toContain("查看下一页"));
    expect(view.container.textContent).not.toMatch(/er:goods|next_cursor|审核制作链接/);
    expect(view.container.querySelector(".coverage-note")).toBeNull();
    expect(view.container.textContent).not.toContain("条制作关系");
    expect(view.container.querySelectorAll(".crafting-card")).toHaveLength(first.links.length);
    const inputs = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "由什么制作")!;
    inputs.click();
    await vi.waitFor(() => expect(crafting).toHaveBeenCalledTimes(2));
    expect((crafting.mock.calls[1]?.[1] as URLSearchParams).get("direction")).toBe("inputs");
    expect(view.updateQuery).toHaveBeenCalledWith({ crafting_direction: "inputs", crafting_cursor: null });

    const next = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "查看下一页")!;
    next.click();
    await vi.waitFor(() => expect(crafting).toHaveBeenCalledTimes(3));
    expect((crafting.mock.calls[2]?.[1] as URLSearchParams).get("cursor")).toBe("fixture-crafting-page-2");
    expect(view.updateQuery).toHaveBeenCalledWith({ crafting_cursor: "fixture-crafting-page-2" });
    view.dispose();
  });

  it("keeps direction controls when the selected direction is empty", async () => {
    const populated = fixtureCrafting("demo:material:erdleaf-flower");
    const empty: CraftingResponse = {
      ...populated,
      direction: "inputs",
      status: "empty",
      relationship_state: "empty",
      links: [],
      total_links: 0,
      next_cursor: null,
      is_truncated: false,
      note: "当前方向没有制作记录。",
    };
    const crafting = vi.fn()
      .mockResolvedValueOnce(populated)
      .mockResolvedValueOnce(empty)
      .mockResolvedValueOnce(populated);
    const view = mount(
      "demo:material:erdleaf-flower",
      { crafting } as unknown as ApiClient,
    );
    await vi.waitFor(() => expect(view.container.textContent).toContain("这种材料可以制作"));

    const inputs = [...view.container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "由什么制作")!;
    inputs.click();
    await vi.waitFor(() => expect(view.container.textContent).toContain("当前方向暂无制作记录"));

    const all = [...view.container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "全部")!;
    expect(all).toBeDefined();
    all.click();
    await vi.waitFor(() => expect(crafting).toHaveBeenCalledTimes(3));
    expect((crafting.mock.calls[2]?.[1] as URLSearchParams).get("direction")).toBe("both");
    view.dispose();
  });

  it("distinguishes restricted data from an empty recipe result", async () => {
    const restricted: CraftingResponse = {
      ...fixtureCrafting("demo:material:smithing-stone"),
      status: "restricted_by_profile",
      relationship_state: "restricted",
      note: "当前公开资料范围不包含制作记录。",
    };
    const api = { crafting: vi.fn().mockResolvedValue(restricted) } as unknown as ApiClient;
    const view = mount("demo:material:smithing-stone", api);
    await vi.waitFor(() => expect(view.container.textContent).toContain("当前资料范围未开放制作详情"));
    expect(view.container.textContent).not.toContain("当前方向没有符合条件");
    view.dispose();
  });

  it("omits the crafting section DOM when no recipe relationship exists", async () => {
    const view = mount("demo:material:smithing-stone");
    await vi.waitFor(() => expect(view.container.childElementCount).toBe(0));
    expect(view.container.textContent).toBe("");
    expect(view.container.isConnected).toBe(false);
    expect(view.container.querySelector("[data-section-kind=crafting-links]")).toBeNull();
    view.dispose();
  });

  it.each([
    ["unavailable", "unavailable", "制作关系暂不可用"],
    ["error", "error", "制作关系计算失败"],
  ] as const)("keeps %s relationship failures visible", async (status, relationshipState, copy) => {
    const response: CraftingResponse = {
      ...fixtureCrafting("demo:material:smithing-stone"),
      status,
      relationship_state: relationshipState,
      note: "制作投影状态异常。",
    };
    const api = { crafting: vi.fn().mockResolvedValue(response) } as unknown as ApiClient;
    const view = mount("demo:material:smithing-stone", api);
    await vi.waitFor(() => expect(view.container.textContent).toContain(copy));
    expect(view.container.textContent).toContain("制作投影状态异常");
    view.dispose();
  });
});

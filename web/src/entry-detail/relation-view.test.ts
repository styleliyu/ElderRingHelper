import type cytoscape from "cytoscape";
import type { CytoscapeOptions, ElementDefinition } from "cytoscape";
import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { mountRelationView } from "./relation-view";

function mount(query = new URLSearchParams(), graphLoader: (() => Promise<typeof cytoscape>) | null = null) {
  const container = document.createElement("div");
  document.body.append(container);
  const updateQuery = vi.fn();
  const dispose = mountRelationView(container, {
    api: new ApiClient({ mode: "fixture" }),
    entityId: "er:character:ranni",
    query,
    updateQuery,
    graphLoader,
  });
  return { container, updateQuery, dispose };
}

describe("relation view", () => {
  it("renders the semantic evidence list with explicit fact boundaries", async () => {
    const view = mount();
    await vi.waitFor(() => expect(view.container.querySelectorAll(".relation-card")).toHaveLength(3));
    expect(view.container.textContent).toContain("直接事实");
    expect(view.container.textContent).toContain("剧情推断");
    expect(view.container.textContent).toContain("菈妮 → 双指");
    expect(view.container.querySelector("details:not([open])")).not.toBeNull();
    expect(view.container.textContent).not.toContain("fixture-rel-ranni-blaidd");
    expect(view.container.querySelector("[data-relation-id=fixture-rel-ranni-blaidd]")).not.toBeNull();
    expect(view.container.querySelector("[data-evidence-id=fixture-evidence-fixture-rel-ranni-blaidd]")).not.toBeNull();
    view.dispose();
  });

  it("requests two hops and follows the build-bound next cursor", async () => {
    const view = mount();
    await vi.waitFor(() => expect(view.container.textContent).toContain("扩展到二跳"));
    const twoHop = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "扩展到二跳")!;
    twoHop.click();
    await vi.waitFor(() => expect(view.container.textContent).toContain("共找到 4 条可达关系"));
    expect(view.updateQuery).toHaveBeenCalledWith({ relation_depth: "2", relation_cursor: null });
    const next = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "查看下一页")!;
    next.click();
    await vi.waitFor(() => expect(view.container.textContent).toContain("猎犬骑士达瑞威尔"));
    expect(view.updateQuery).toHaveBeenCalledWith({ relation_cursor: "fixture-relation-page-2" });
    view.dispose();
  });

  it("keeps the list operable when the optional graph is unavailable", async () => {
    const view = mount(new URLSearchParams("relation_view=graph"), null);
    await vi.waitFor(() => expect(view.container.querySelector(".relation-list-view:not([hidden])")).not.toBeNull());
    expect(view.container.querySelectorAll(".relation-card")).toHaveLength(3);
    expect(view.updateQuery).toHaveBeenCalledWith({ relation_view: null });
    view.dispose();
  });

  it("provides keyboard buttons that synchronize selection with the graph", async () => {
    const selected = vi.fn();
    const fakeFactoryMock = vi.fn((_options: CytoscapeOptions) => ({
      on: vi.fn(),
      elements: () => ({ unselect: vi.fn() }),
      getElementById: (id: string) => ({ nonempty: () => true, select: () => selected(id) }),
      destroy: vi.fn(),
    }));
    const fakeFactory = fakeFactoryMock as unknown as typeof cytoscape;
    const view = mount(new URLSearchParams("relation_view=graph"), async () => fakeFactory);
    await vi.waitFor(() => expect(view.container.textContent).toContain("关系图已就绪"));
    const edgeButton = view.container.querySelector<HTMLButtonElement>("[data-graph-kind=edge]")!;
    edgeButton.focus();
    edgeButton.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    expect(selected).toHaveBeenCalledWith(edgeButton.dataset.graphId);
    expect(view.container.querySelector(".graph-selection")?.textContent).toContain("已选择关系");
    expect(document.activeElement).toBe(view.container.querySelector(".graph-selection"));
    const options = fakeFactoryMock.mock.calls[0]?.[0];
    expect(options?.layout).toMatchObject({ name: "breadthfirst", animate: false });
    expect(Array.isArray(options?.elements)).toBe(true);
    const graphEdge = (options?.elements as ElementDefinition[]).find((item) => item.group === "edges");
    expect(graphEdge?.data).toMatchObject({
      id: "fixture-rel-ranni-blaidd",
      evidenceIds: ["fixture-evidence-fixture-rel-ranni-blaidd"],
    });
    view.dispose();
  });
});

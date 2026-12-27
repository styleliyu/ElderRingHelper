import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "../api/client";
import { fixtureRelations } from "../api/fixtures";
import { setLocale } from "../i18n";
import { panelHistory, type PanelHistory } from "../entry-reading";
import { mountRelationView } from "./relation-view";

function mount(
  query = new URLSearchParams("relation_view=list"), api = new ApiClient({ mode: "fixture" }), views?: PanelHistory,
  entityId = "er:character:ranni",
) {
  const container = document.createElement("div");
  document.body.append(container);
  const updateQuery = vi.fn();
  const dispose = mountRelationView(container, {
    api,
    entityId,
    query,
    updateQuery,
    views,
  });
  return { container, updateQuery, dispose };
}

function asBlaidd() {
  const page = structuredClone(fixtureRelations("er:character:ranni"));
  page.edges = page.edges.slice(0, 1);
  page.nodes = page.nodes.slice(0, 2);
  page.nodes[0]!.is_center = false;
  page.nodes[0]!.distance = 1;
  page.center = page.nodes[1]!;
  page.center.is_center = true;
  page.center.distance = 0;
  page.center_entity_id = page.center.entity_id;
  page.total_edges = page.coverage.reachable_relation_count = page.coverage.returned_relation_count = 1;
  return page;
}

function filter(container: HTMLElement, type: string) {
  const select = container.querySelector<HTMLSelectElement>(".relation-type")!;
  select.value = type;
  select.dispatchEvent(new Event("change"));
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
    await vi.waitFor(() => expect(view.container.textContent).toContain("4 条人物关系"));
    expect(view.updateQuery).toHaveBeenCalledWith({ relation_depth: "2", relation_cursor: null });
    const next = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "查看下一页")!;
    next.click();
    await vi.waitFor(() => expect(view.container.textContent).toContain("猎犬骑士达瑞威尔"));
    expect(view.container.querySelectorAll(".relation-card")).toHaveLength(1);
    expect(view.container.querySelector(".relation-pagination button")?.textContent).toBe("上一页");
    view.dispose();
  });

  it("keeps the list operable when the optional graph is unavailable", async () => {
    const unavailable = vi.spyOn(document, "createElementNS").mockImplementationOnce(() => { throw new Error("No SVG"); });
    const view = mount(new URLSearchParams());
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".relation-list-view:not([hidden])")).not.toBeNull());
      expect(view.container.querySelectorAll(".relation-card")).toHaveLength(3);
      expect(view.updateQuery).toHaveBeenCalledWith({ relation_view: "list" });
      expect(view.container.querySelector(".relation-message")?.textContent).toContain("星图暂时无法显示");
    } finally {
      unavailable.mockRestore();
      view.dispose();
    }
  });

  it("keeps the same type and center on failed visits, then restores both on back", async () => {
    const api = new ApiClient({ mode: "fixture" });
    const ranni = fixtureRelations("er:character:ranni");
    const calls = vi.spyOn(api, "relations")
      .mockResolvedValueOnce(ranni)
      .mockResolvedValueOnce({ ...asBlaidd(), build_id: "other-edition" })
      .mockResolvedValueOnce(asBlaidd())
      .mockResolvedValueOnce(ranni);
    const { container, dispose } = mount(undefined, api);
    await vi.waitFor(() => expect(container.querySelector(".relation-type")).not.toBeNull());
    filter(container, "serves");
    expect(container.querySelectorAll(".relation-card")).toHaveLength(2);
    expect(document.activeElement).toBe(container.querySelector(".relation-type"));
    expect(container.textContent).not.toContain("双指");
    expect(calls).toHaveBeenCalledTimes(1);
    container.querySelector<HTMLButtonElement>("[data-recenter='demo:character:blaidd']")!.click();
    await vi.waitFor(() => expect(container.querySelector(".relation-message")?.textContent).toContain("重试"));
    expect(container.querySelector(".relation-center")?.textContent).toContain("菈妮");
    expect(container.querySelector(".relation-back")).toBeNull();
    expect(container.querySelectorAll(".relation-card")).toHaveLength(2);
    container.querySelector<HTMLButtonElement>(".relation-message button")!.click();
    await vi.waitFor(() => expect(container.querySelector(".relation-center")?.textContent).toContain("布莱泽"));
    expect(container.querySelector(".relation-center [data-preview-id='demo:character:blaidd']")).not.toBeNull();
    expect(container.querySelector(".relation-direction")?.textContent).toContain("菈妮 → 半狼布莱泽");
    expect(container.querySelector("[data-preview-id='er:character:ranni']")).toBeNull();
    expect(container.querySelector("[data-recenter='er:character:ranni']")).not.toBeNull();
    container.querySelector<HTMLButtonElement>(".relation-back")!.click();
    await vi.waitFor(() => expect(container.querySelector(".relation-center")?.textContent).toContain("菈妮"));
    expect(container.querySelector<HTMLSelectElement>(".relation-type")?.value).toBe("serves");
    expect(container.querySelectorAll(".relation-card")).toHaveLength(2);
    expect(document.activeElement).toBe(container.querySelector(".relation-center"));
    expect(calls.mock.calls.map(([id]) => id)).toEqual([
      "er:character:ranni", "demo:character:blaidd", "demo:character:blaidd", "er:character:ranni",
    ]);
    dispose();
  });

  it("shows translated actions, directions, evidence and only valid links in list mode", async () => {
    setLocale("en", false);
    const api = new ApiClient({ mode: "fixture" });
    const page = structuredClone(fixtureRelations("er:character:ranni"));
    page.edges[0]!.directionality = "symmetric";
    page.edges[0]!.evidence[0]!.source_url = "https://example.org/evidence";
    page.edges[2]!.evidence[0]!.source_url = "javascript:alert(1)";
    page.edges[2]!.evidence[0]!.source_ref = null;
    vi.spyOn(api, "relations").mockResolvedValueOnce(page);
    const { container, dispose } = mount(undefined, api);
    try {
      await vi.waitFor(() => expect(container.querySelectorAll(".relation-card")).toHaveLength(3));
      expect(container.querySelector(".relation-direction")?.textContent).toContain("Ranni the Witch ↔ Blaidd");
      expect(container.querySelector(".relation-card a")?.getAttribute("href")).toBe("https://example.org/evidence");
      filter(container, "hostile_to");
      expect(container.querySelector(".relation-count")?.textContent).toBe("1 relationship");
      expect(container.querySelector(".relation-assertion")?.textContent).toBe("Lore inference");
      expect(container.querySelector(".relation-inference")?.textContent).toBe(page.edges[2]!.inference_note);
      expect(container.querySelector(".relation-evidence a")).toBeNull();
      expect(container.querySelector("[data-preview-id]")?.getAttribute("aria-label")).toBe("Preview Two Fingers");
      expect(container.querySelector("[data-recenter]")?.getAttribute("aria-label")).toBe("Center on Two Fingers");
    } finally {
      dispose();
      setLocale("zh", false);
    }
  });

  it("cancels a pending recenter when the reader filters the previous view", async () => {
    const api = new ApiClient({ mode: "fixture" });
    const calls = vi.spyOn(api, "relations")
      .mockResolvedValueOnce(fixtureRelations("er:character:ranni"))
      .mockResolvedValueOnce(asBlaidd());
    const { container, dispose } = mount(undefined, api);
    await vi.waitFor(() => expect(container.querySelector(".relation-type")).not.toBeNull());
    container.querySelector<HTMLButtonElement>("[data-recenter='demo:character:blaidd']")!.click();
    expect(container.querySelector("[aria-busy=true]")).not.toBeNull();
    filter(container, "hostile_to");
    expect(calls.mock.calls[1]?.[2]?.aborted).toBe(true);
    await Promise.resolve();
    expect(container.querySelector("[aria-busy=true]")).toBeNull();
    expect(container.querySelector(".relation-message")?.textContent).toBe("");
    expect(container.querySelector(".relation-center")?.textContent).toContain("菈妮");
    expect(container.querySelectorAll(".relation-card")).toHaveLength(1);
    expect(container.querySelector(".relation-assertion")?.textContent).toBe("剧情推断");
    dispose();
  });

  it("renders every first-hop relationship in one star when the API requires multiple pages", async () => {
    const api = new ApiClient({ mode: "fixture" });
    const first = structuredClone(fixtureRelations("er:character:ranni"));
    const tail = structuredClone(first);
    first.edges = first.edges.slice(0, 2);
    first.nodes = first.nodes.slice(0, 3);
    first.next_cursor = "continue";
    Object.assign(first.coverage, { is_complete: false, is_truncated: true, returned_relation_count: 2 });
    tail.edges = tail.edges.slice(2);
    tail.nodes = [tail.nodes[0]!, tail.nodes[3]!];
    tail.coverage.returned_relation_count = 1;
    first.limit = tail.limit = 2;
    vi.spyOn(api, "relations").mockResolvedValueOnce(first).mockResolvedValueOnce(tail);
    const { container, dispose } = mount(new URLSearchParams(), api);
    await vi.waitFor(() => expect(container.querySelectorAll("svg [data-star-edge]")).toHaveLength(3));
    expect(container.querySelectorAll("svg [data-star-node]")).toHaveLength(4);
    expect(container.querySelectorAll("[data-graph-kind=edge]")).toHaveLength(3);
    expect(container.querySelectorAll("[data-graph-kind=node]")).toHaveLength(4);
    expect(container.querySelector(".relation-pagination")).toBeNull();
    expect(container.querySelector(".relation-count")?.textContent).toContain("3 条人物关系");
    expect(container.querySelector("[data-center=true]")?.getAttribute("transform")).toBe("translate(0 0)");
    dispose();
  });

  it("synchronizes keyboard, pointer and evidence selection on the rendered SVG", async () => {
    const view = mount(new URLSearchParams());
    const root = view.container;
    await vi.waitFor(() => expect(root.textContent).toContain("关系图已就绪"));
    const edgeButton = root.querySelector<HTMLButtonElement>("[data-graph-kind=edge]")!;
    edgeButton.focus();
    edgeButton.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    const active = root.querySelector("svg .is-selected");
    expect(active?.getAttribute("data-star-edge")).toBe(edgeButton.dataset.graphId);
    expect(root.querySelector(".graph-selection")?.textContent).toContain("已选择关系");
    expect(root.querySelector("[data-evidence-id=fixture-evidence-fixture-rel-ranni-blaidd]")).not.toBeNull();
    expect(document.activeElement).toBe(root.querySelector(".graph-selection"));
    filter(root, "hostile_to");
    expect(root.querySelectorAll("[data-star-node]")).toHaveLength(2);
    const path = root.querySelector("[data-star-edge] .star-line")!;
    expect(path.getAttribute("stroke-dasharray")).toBeTruthy();
    expect(path.getAttribute("marker-end")).toContain("plot_inference");
    expect(path.hasAttribute("marker-start")).toBe(false);
    const hit = root.querySelector("[data-star-edge] .star-hit")!;
    expect(hit.getAttribute("height")).toBe("20");
    hit.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(root.querySelector(".graph-selection .relation-inference")).not.toBeNull();
    expect(path.getAttribute("marker-end")).toContain("selected");
    const key = root.querySelector<HTMLButtonElement>("[data-graph-id='demo:character:two-fingers']")!;
    key.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true, cancelable: true }));
    expect(root.querySelector(".graph-selection [data-recenter]")).not.toBeNull();
    expect(key.getAttribute("aria-pressed")).toBe("true");
    expect(root.querySelector("svg .is-selected")?.getAttribute("data-star-node")).toBe(key.dataset.graphId);
    root.querySelector("svg [data-center=true] rect")!.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(root.querySelector(".graph-selection [data-recenter]")).toBeNull();
    expect(root.querySelector(".graph-selection")?.textContent).toContain("菈妮");
    expect(key.getAttribute("aria-pressed")).toBe("false");
    view.dispose();
    expect(root.querySelector(".relation-graph-canvas svg")).toBeNull();
  });

  it("offsets parallel edges, draws both arrows on a symmetric fact and scopes arrow IDs", async () => {
    const page = structuredClone(fixtureRelations("er:character:ranni"));
    const next = page.edges[1]!;
    Object.assign(next, page.edges[0], { directionality: "symmetric", relationship_id: "parallel" });
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "relations").mockResolvedValueOnce(page);
    const a = mount(new URLSearchParams(), api);
    const b = mount(new URLSearchParams());
    await vi.waitFor(() => expect(b.container.querySelector(".star-line")).not.toBeNull());
    const direct = a.container.querySelector("[data-star-edge=fixture-rel-ranni-blaidd] .star-line")!;
    const mutual = a.container.querySelector("[data-star-edge=parallel] .star-line")!;
    expect(mutual.getAttribute("d")).not.toBe(direct.getAttribute("d"));
    expect(mutual.getAttribute("marker-start")).toContain("direct_fact");
    expect(mutual.getAttribute("marker-end")).toBe(mutual.getAttribute("marker-start"));
    expect(mutual.hasAttribute("stroke-dasharray")).toBe(false);
    expect(direct.getAttribute("marker-end")).not.toBe(b.container.querySelector(".star-line")?.getAttribute("marker-end"));
    a.dispose();
    b.dispose();
  });

  it("zooms, drags and resets without moving the center node or selecting a drag target", async () => {
    const view = mount(new URLSearchParams());
    await vi.waitFor(() => expect(view.container.querySelector(".star-stage")).not.toBeNull());
    const canvas = view.container.querySelector<HTMLElement>(".relation-graph-canvas")!;
    const stage = canvas.querySelector(".star-stage")!;
    const initial = stage.getAttribute("transform");
    view.container.querySelector<HTMLButtonElement>('[aria-label="放大星图"]')!.click();
    expect(stage.getAttribute("transform")).toContain("scale(1.25)");
    const node = stage.querySelector("[data-star-node] rect")!;
    for (const [type, x] of [["pointerdown", 20], ["pointermove", 70], ["pointerup", 70]] as const) {
      node.dispatchEvent(new PointerEvent(type, { clientX: x, clientY: 30, pointerId: 5, bubbles: true }));
    }
    node.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    expect(stage.querySelector(".is-selected")).toBeNull();
    expect(stage.getAttribute("transform")).toContain("translate(50 0)");
    expect(stage.querySelector("[data-center=true]")?.getAttribute("transform")).toBe("translate(0 0)");
    canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown" }));
    expect(stage.getAttribute("transform")).toContain("translate(50 32)");
    canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "0" }));
    expect(stage.getAttribute("transform")).toBe(initial);
    for (let i = 0; i < 12; i++) canvas.dispatchEvent(new KeyboardEvent("keydown", { key: "+" }));
    expect(view.container.querySelector("output")?.value).toBe("300%");
    expect(view.container.querySelector<HTMLButtonElement>('[aria-label="放大星图"]')!.disabled).toBe(true);
    view.container.querySelector<HTMLButtonElement>(".star-controls button:last-child")!.click();
    expect(view.container.querySelector("output")?.value).toBe("100%");
    view.dispose();
  });

  it.each(["graph", "list"])("restores a Boss to lore identity visit and the return path in %s", async mode => {
    const boss = "er:npc:101";
    const person = "er:identity:story-actor";
    function page(center: string) {
      const response = asBlaidd();
      const [a, b] = response.nodes;
      Object.assign(a!, { entity_id: boss, entity_type: "boss", subcategory: "boss", name_zh: "首领甲",
        is_center: center === boss, distance: center === boss ? 0 : 1 });
      Object.assign(b!, { entity_id: person, entity_type: "character", subcategory: "lore_identity", name_zh: "人物乙",
        is_center: center === person, distance: center === person ? 0 : 1 });
      response.center = center === boss ? a! : b!;
      response.center_entity_id = center;
      Object.assign(response.edges[0]!, { relationship_type: "child_of", source_entity_id: boss,
        target_entity_id: person, path: center === boss ? [boss, person] : [person, boss] });
      response.edges.push({ ...response.edges[0]!, relationship_id: "test-service", relationship_type: "serves" });
      response.total_edges = response.coverage.reachable_relation_count = response.coverage.returned_relation_count = 2;
      return response;
    }
    const before = location.href;
    const state = history.state;
    history.replaceState({}, "", "#/entry/" + encodeURIComponent(boss));
    const views = panelHistory(document.body, "eldenring", "fixture-local-full", boss, history, location);
    const api = new ApiClient({ mode: "fixture" });
    const request = vi.spyOn(api, "relations").mockResolvedValueOnce(page(boss)).mockResolvedValueOnce(page(person))
      .mockResolvedValueOnce(page(person)).mockResolvedValueOnce(page(boss));
    const first = mount(new URLSearchParams({ relation_view: mode }), api, views, boss);
    try {
      await vi.waitFor(() => expect(first.container.querySelector(".relation-type")).not.toBeNull());
      filter(first.container, "child_of");
      if (mode === "graph") first.container.querySelector<HTMLButtonElement>(`[data-graph-id='${person}']`)!.click();
      first.container.querySelector<HTMLButtonElement>(`[data-recenter='${person}']`)!.click();
      await vi.waitFor(() => expect(first.container.querySelector(".relation-back")).not.toBeNull());
      first.dispose();
      const second = mount(undefined, api, views, boss);
      try {
        await vi.waitFor(() => expect(second.container.querySelector(".relation-back")).not.toBeNull());
        expect(second.container.querySelector(".relation-center")?.textContent).toContain("人物乙");
        second.container.querySelector<HTMLButtonElement>(".relation-back")!.click();
        await vi.waitFor(() => expect(second.container.querySelector(".relation-center")?.textContent).toContain("首领甲"));
        expect(second.container.querySelector(".relation-back")).toBeNull();
        expect(second.container.querySelector<HTMLSelectElement>(".relation-type")?.value).toBe("child_of");
        expect(second.container.querySelector(".relation-" + mode + "-view")).not.toBeNull();
        expect(request.mock.calls.map(call => call[0])).toEqual([boss, person, person, boss]);
      } finally {
        second.dispose();
      }
    } finally {
      first.dispose();
      history.replaceState(state, "", before);
    }
  });

  it("restores the saved panel type and mode after leaving and reopening a character entry", async () => {
    const before = location.href;
    const previousState = history.state;
    history.replaceState({}, "", "#/entry/er%3Acharacter%3Aranni");
    const views = panelHistory(document.body, "eldenring", "fixture-local-full", "er:character:ranni", history, location);
    try {
      const first = mount(new URLSearchParams(), undefined, views);
      await vi.waitFor(() => expect(first.container.querySelector(".relation-type")).not.toBeNull());
      filter(first.container, "serves");
      first.dispose();
      const reopened = mount(undefined, undefined, views);
      await vi.waitFor(() => expect(reopened.container.querySelectorAll("[data-star-edge]")).toHaveLength(2));
      expect(reopened.container.querySelector<HTMLSelectElement>(".relation-type")?.value).toBe("serves");
      reopened.dispose();
    } finally {
      history.replaceState(previousState, "", before);
    }
  });
});

import { describe, expect, it, vi } from "vitest";

import { ApiClient, ApiClientError } from "../api/client";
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

function linkedPage() {
  const page = structuredClone(fixtureRelations("er:character:ranni"));
  page.edges[1]!.relationship_id = "rel:iji:serves:ranni";
  const query = new URLSearchParams({
    anchor: "section-relations", relation: page.edges[1]!.relationship_id, edition: page.build_id,
  });
  return { page, query };
}

function manyRelations(depth: 1 | 2 = 1) {
  const { page, query } = linkedPage();
  page.depth = page.coverage.requested_depth = depth;
  page.limit = 200;
  for (let i = 0; i < 15; i++) {
    const id = "er:npc:guard" + i;
    page.nodes.push({ ...page.nodes[1]!, entity_id: id, name_zh: i === 14 ? "远卫" : "近卫" + i, name_en: null });
    page.edges.push({ ...page.edges[0]!, relationship_id: "rel:guard:" + i, target_entity_id: id,
      path: [page.center_entity_id, id] });
  }
  if (depth === 2) {
    const tail = fixtureRelations(page.center_entity_id, new URLSearchParams("depth=2&cursor=fixture-relation-page-2"));
    page.nodes.push(tail.nodes.find(node => node.distance === 2)!);
    page.edges.push(...tail.edges);
  }
  page.total_edges = page.coverage.reachable_relation_count = page.coverage.returned_relation_count = page.edges.length;
  return { page, query };
}

function findName(root: HTMLElement, text: string) {
  const input = root.querySelector<HTMLInputElement>(".relation-name")!;
  input.focus();
  input.value = text;
  input.dispatchEvent(new Event("input"));
  return input;
}

describe("relation view", () => {
  it("中文输入结束才定位星图人物，清空恢复原有关系与输入焦点", async () => {
    const { page, query } = manyRelations();
    const api = new ApiClient({ mode: "fixture" });
    const calls = vi.spyOn(api, "relations").mockResolvedValueOnce(page);
    const { container: root, dispose, updateQuery } = mount(query, api);
    try {
      await vi.waitFor(() => expect(root.querySelector(".graph-selection--target")).not.toBeNull());
      const input = root.querySelector<HTMLInputElement>(".relation-name")!;
      input.focus();
      input.value = "半 狼";
      input.dispatchEvent(new InputEvent("input", { isComposing: true }));
      expect(root.querySelectorAll("[data-star-edge]")).toHaveLength(page.total_edges);
      input.dispatchEvent(new Event("compositionend"));
      expect(document.activeElement).toBe(input);
      expect(root.querySelectorAll("[data-star-edge]")).toHaveLength(1);
      expect(root.querySelector(".is-selected")?.getAttribute("data-star-node")).toBe("demo:character:blaidd");
      expect(root.querySelector(".graph-selection--target")).toBeNull();
      expect(root.querySelector(".relation-direction")?.textContent).toBe("“月之公主”菈妮 → 半狼布莱泽");
      input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter" }));
      expect(document.activeElement).toBe(root.querySelector(".relation-evidence summary"));
      (input.nextElementSibling as HTMLButtonElement).click();
      expect(document.activeElement).toBe(input);
      expect(input.value).toBe("");
      expect(root.querySelector(".is-selected")?.getAttribute("data-star-edge")).toBe(query.get("relation"));
      expect(calls).toHaveBeenCalledTimes(1);
      expect(updateQuery).not.toHaveBeenCalled();
    } finally { dispose(); }
  });

  it("同名人物不合并，按类别只查有依据的关系端点", async () => {
    const { page } = manyRelations();
    page.nodes[4]!.name_zh = page.nodes[5]!.name_zh = "守卫";
    page.edges.at(-1)!.evidence = [];
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "relations").mockResolvedValueOnce(page);
    const { container: root, dispose } = mount(new URLSearchParams(), api);
    try {
      await vi.waitFor(() => expect(root.querySelector(".relation-name")).not.toBeNull());
      findName(root, "守卫");
      expect([...root.querySelectorAll("[data-star-edge]")].map(e => e.getAttribute("data-star-edge")))
        .toEqual(["rel:guard:0", "rel:guard:1"]);
      expect(root.querySelector(".is-selected")).toBeNull();
      root.querySelector<HTMLButtonElement>('[data-graph-id="rel:guard:1"]')!.click();
      expect(root.querySelector("[data-preview-id]")?.getAttribute("data-preview-id")).toBe("er:npc:guard1");
      findName(root, "远卫");
      expect(root.querySelector("[data-star-edge]")).toBeNull();
      findName(root, "菈妮");
      expect(root.querySelector("[data-star-edge]")).toBeNull();
      findName(root, "守卫");
      filter(root, "hostile_to");
      expect(root.textContent).toContain("未找到符合条件的人物");
      expect(root.querySelector<HTMLInputElement>(".relation-name")?.value).toBe("守卫");
      findName(root, "");
      expect(root.querySelectorAll("[data-star-edge]")).toHaveLength(1);
      expect(document.activeElement).toBe(root.querySelector(".relation-name"));
      expect(root.querySelector(".plot_inference")).not.toBeNull();
    } finally { dispose(); }
  });

  it("保留检索词和关系类型，切换视图与深度只展示当前范围内的关系", async () => {
    const { page } = manyRelations();
    const api = new ApiClient({ mode: "fixture" });
    const calls = vi.spyOn(api, "relations").mockResolvedValueOnce(page)
      .mockResolvedValueOnce(manyRelations(2).page).mockResolvedValueOnce(page);
    const { container: root, dispose } = mount(new URLSearchParams(), api);
    const outside = document.createElement("button");
    document.body.append(outside);
    try {
      await vi.waitFor(() => expect(root.querySelector(".relation-name")).not.toBeNull());
      filter(root, "hostile_to");
      findName(root, "半狼");
      root.querySelector<HTMLButtonElement>(".explorer-controls button:last-child")!.click();
      expect(root.textContent).toContain("未找到符合条件的人物");
      root.querySelectorAll<HTMLButtonElement>(".depth-controls button")[1]!.click();
      outside.focus();
      await vi.waitFor(() => expect(root.querySelector(".relation-card")).not.toBeNull());
      expect(document.activeElement).toBe(outside);
      expect(root.querySelectorAll(".relation-card")).toHaveLength(1);
      expect(root.querySelector<HTMLSelectElement>(".relation-type")?.value).toBe("hostile_to");
      expect(root.querySelector(".relation-direction")?.textContent).toBe("半狼布莱泽 → 猎犬骑士达瑞威尔");
      root.querySelector<HTMLButtonElement>(".explorer-controls button")!.click();
      await vi.waitFor(() => expect(root.textContent).toContain("未找到符合条件的人物"));
      expect(root.querySelector<HTMLInputElement>(".relation-name")?.value).toBe("半狼");
      expect(root.querySelector("[data-star-edge]")).toBeNull();
      filter(root, "");
      expect(root.querySelector("[data-star-edge]")?.getAttribute("data-star-edge")).toBe(page.edges[0]!.relationship_id);
      expect(calls).toHaveBeenCalledTimes(3);
    } finally { dispose(); outside.remove(); }
  });

  it("输入取消未完成的换中心，旧页面在切库后不再请求或渲染搜索结果", async () => {
    const { page } = manyRelations();
    const api = new ApiClient({ mode: "fixture" });
    const calls = vi.spyOn(api, "relations").mockResolvedValueOnce(page).mockResolvedValueOnce(asBlaidd());
    const thumbs = vi.spyOn(api, "entrySummaries");
    const { container: root, dispose } = mount(undefined, api);
    try {
      await vi.waitFor(() => expect(root.querySelector(".relation-name")).not.toBeNull());
      root.querySelector<HTMLButtonElement>('[data-recenter="demo:character:blaidd"]')!.click();
      const input = findName(root, "伊吉");
      expect(calls.mock.calls[1]?.[2]?.aborted).toBe(true);
      await Promise.resolve();
      expect(document.activeElement).toBe(input);
      expect(root.querySelector(".relation-center")?.textContent).toContain("菈妮");
      expect(root.querySelector(".relation-direction")?.textContent).toContain("伊吉");
      expect(thumbs).toHaveBeenCalledTimes(1);
      api.setDataset("another");
      findName(root, "近卫");
      root.querySelector<HTMLButtonElement>("[data-recenter]")!.click();
      expect(root.querySelector(".relation-direction")?.textContent).not.toContain("近卫");
      expect(calls).toHaveBeenCalledTimes(2);
    } finally { dispose(); }
  });

  it("跨页查找二跳人物保留原方向，历史回到搜索页，清空回到原页", async () => {
    const { page } = manyRelations(2);
    const query = new URLSearchParams("relation_depth=2");
    const api = new ApiClient({ mode: "fixture" });
    const calls = vi.spyOn(api, "relations").mockResolvedValue(page);
    const before = location.href;
    const state = history.state;
    history.replaceState({}, "", "#/entry/er%3Acharacter%3Aranni?" + query);
    const views = panelHistory(document.body, "eldenring", page.build_id, page.center_entity_id, history, location);
    let view = mount(query, api, views);
    const next = () => view.container.querySelector<HTMLButtonElement>(".relation-pagination button:last-child")!.click();
    const cards = () => [...view.container.querySelectorAll<HTMLElement>(".relation-card")].map(card => card.dataset.relationId);
    const focus = document.createElement("button");
    document.body.append(focus);
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".relation-pagination")).not.toBeNull());
      next();
      const prior = cards();
      findName(view.container, "　");
      expect(cards()).toEqual(prior);
      findName(view.container, "近卫");
      expect(cards()).toHaveLength(12);
      next();
      expect(cards()).toEqual(["rel:guard:12", "rel:guard:13"]);
      view.dispose();
      focus.focus();
      view = mount(query, api, views);
      await vi.waitFor(() => expect(cards()).toEqual(["rel:guard:12", "rel:guard:13"]));
      expect(document.activeElement).toBe(focus);
      expect(view.container.querySelector<HTMLInputElement>(".relation-name")?.value).toBe("近卫");
      const input = findName(view.container, "达瑞威尔");
      expect(cards()).toEqual(["fixture-rel-blaidd-darriwil"]);
      expect(view.container.querySelector(".relation-direction")?.textContent).toBe("半狼布莱泽 → 猎犬骑士达瑞威尔");
      expect(view.container.querySelector(".detail-tag")?.textContent).toBe("间接关联");
      expect(view.container.querySelector(".relation-center")?.textContent).toContain("菈妮");
      expect(view.container.querySelector(".relation-pagination")).toBeNull();
      (input.nextElementSibling as HTMLButtonElement).click();
      expect(cards()).toEqual(prior);
      expect(calls).toHaveBeenCalledTimes(2);
      expect(view.updateQuery).not.toHaveBeenCalled();
    } finally {
      view.dispose();
      focus.remove();
      history.replaceState(state, "", before);
    }
  });

  it("selects the incoming fact above the full star without moving focus or reloading the graph", async () => {
    const { page, query } = linkedPage();
    const api = new ApiClient({ mode: "fixture" });
    const requests = vi.spyOn(api, "relations").mockResolvedValueOnce(page);
    const focus = document.createElement("button");
    document.body.append(focus);
    focus.focus();
    const view = mount(query, api);
    const root = view.container;
    try {
      await vi.waitFor(() => expect(root.querySelector(".graph-selection--target")).not.toBeNull());
      const inspector = root.querySelector(".graph-selection--target")!;
      expect(document.activeElement).toBe(focus);
      expect(root.querySelector(".relation-graph-view")!.firstElementChild).toBe(inspector);
      expect(root.querySelectorAll("[data-star-edge]")).toHaveLength(3);
      expect(root.querySelector("[data-star-edge].is-selected")?.getAttribute("data-star-edge")).toBe(query.get("relation"));
      expect(root.querySelector(".graph-key[aria-pressed=true]")?.getAttribute("data-graph-id")).toBe(query.get("relation"));
      expect(inspector.querySelector(".relation-direction")?.textContent).toBe("军师伊吉 → “月之公主”菈妮");
      expect(inspector.querySelector("[data-preview-id]")?.getAttribute("data-preview-id")).toBe("demo:character:iji");
      inspector.querySelector<HTMLElement>(".relation-evidence summary")!.click();
      expect(inspector.querySelector(".relation-evidence[open]")?.textContent).toContain("审核资料支持");
      root.querySelector<HTMLButtonElement>(".explorer-controls button:last-child")!.click();
      const first = root.querySelector(".relation-list-view")!.firstElementChild!;
      expect(first.matches(".relation-card--target[aria-current=true]")).toBe(true);
      expect(first.getAttribute("data-relation-id")).toBe(query.get("relation"));
      expect(root.querySelectorAll(".relation-card")).toHaveLength(3);
      root.querySelector<HTMLButtonElement>(".explorer-controls button:first-child")!.click();
      expect(root.querySelector(".graph-selection--target")).not.toBeNull();
      filter(root, "serves");
      expect(root.querySelectorAll("[data-star-edge]")).toHaveLength(2);
      expect(root.querySelector(".graph-selection--target, .is-selected")).toBeNull();
      expect(requests).toHaveBeenCalledTimes(1);
    } finally { view.dispose(); focus.remove(); }
  });

  it.each(["edition", "unknown", "anchor", "inference", "source", "evidence", "endpoints"])(
    "falls back to the general star for a mismatched linked relationship (%s)", async failure => {
      const { page, query } = linkedPage();
      const target = page.edges[1]!;
      if (failure === "edition") query.set("edition", "older-build");
      if (failure === "unknown") query.set("relation", "rel:not-here");
      if (failure === "anchor") query.set("anchor", "section-overview");
      if (failure === "inference") Object.assign(target, page.edges[2], { relationship_id: query.get("relation") });
      if (failure === "source") target.source_refs = [];
      if (failure === "evidence") target.evidence = [];
      if (failure === "endpoints") target.target_entity_id = page.nodes[3]!.entity_id;
      const api = new ApiClient({ mode: "fixture" });
      const requests = vi.spyOn(api, "relations").mockResolvedValueOnce(page);
      const view = mount(query, api);
      try {
        await vi.waitFor(() => expect(view.container.querySelector("[data-star-edge]")).not.toBeNull());
        expect(view.container.querySelector(".graph-selection--target, .is-selected, .graph-key[aria-pressed=true]")).toBeNull();
        expect(requests).toHaveBeenCalledTimes(1);
      } finally { view.dispose(); }
    });

  it("restores a confirmed link across reloads and language changes until the reader filters", async () => {
    const { page, query } = linkedPage();
    const before = location.href;
    const state = history.state;
    history.replaceState({}, "", "#/entry/er%3Acharacter%3Aranni?" + query);
    const views = panelHistory(document.body, "eldenring", page.build_id, page.center_entity_id, history, location);
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "relations").mockResolvedValue(page);
    let view = mount(query, api, views);
    const remount = async () => {
      view.dispose();
      view = mount(query, api, views);
      await vi.waitFor(() => expect(view.container.querySelector(".star-stage")).not.toBeNull());
    };
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".graph-selection--target")).not.toBeNull());
      await remount();
      expect(view.container.querySelector(".is-selected")?.getAttribute("data-star-edge")).toBe(query.get("relation"));
      setLocale("en", false);
      await remount();
      expect(view.container.querySelector(".graph-selection--target .relation-direction")?.textContent)
        .toBe("War Counselor Iji → Ranni the Witch");
      filter(view.container, "serves");
      await remount();
      expect(view.container.querySelectorAll("[data-star-edge]")).toHaveLength(2);
      expect(view.container.querySelector(".graph-selection--target, .is-selected")).toBeNull();
    } finally {
      view.dispose();
      setLocale("zh", false);
      history.replaceState(state, "", before);
    }
  });

  it.each(["confirmed", "withdrawn", "different-link"])(
    "rechecks the saved relationship after retrying a failed return to the previous center (%s)", async state => {
      const { page, query } = linkedPage();
      const target = "rel:fixture:serves:blaidd";
      page.edges[0]!.relationship_id = target;
      query.set("relation", target);
      const returned = structuredClone(page);
      if (state === "withdrawn") returned.edges[0]!.evidence = [];
      const api = new ApiClient({ mode: "fixture" });
      const calls = vi.spyOn(api, "relations").mockResolvedValueOnce(page).mockResolvedValueOnce(asBlaidd())
        .mockRejectedValueOnce(new ApiClientError("offline", "network")).mockResolvedValueOnce(returned);
      const { container, dispose } = mount(query, api);
      try {
        await vi.waitFor(() => expect(container.querySelector(".graph-selection--target")).not.toBeNull());
        container.querySelector<HTMLButtonElement>(".graph-selection--target [data-recenter]")!.click();
        await vi.waitFor(() => expect(container.querySelector(".relation-back")).not.toBeNull());
        expect(container.querySelector(".graph-selection--target")).toBeNull();
        container.querySelector<HTMLButtonElement>(".relation-back")!.click();
        await vi.waitFor(() => expect(container.querySelector(".relation-message button")).not.toBeNull());
        expect(container.querySelector(".relation-center")?.textContent).toContain("布莱泽");
        if (state === "different-link") query.set("relation", page.edges[1]!.relationship_id);
        container.querySelector<HTMLButtonElement>(".relation-message button")!.click();
        await vi.waitFor(() => expect(container.querySelector(".relation-back")).toBeNull());
        expect(container.querySelector(".relation-center")?.textContent).toContain("菈妮");
        expect(container.querySelector(".graph-selection--target .relation-card")?.getAttribute("data-relation-id"))
          .toBe(state === "confirmed" ? target : undefined);
        expect(calls).toHaveBeenCalledTimes(4);
      } finally { dispose(); }
    });

  it.each([false, true])("preserves the active or dismissed fact through depth changes (dismissed=%s)", async dismiss => {
    const { page, query } = linkedPage();
    query.set("relation_view", "list");
    const params = new URLSearchParams({ depth: "2" });
    const first = structuredClone(fixtureRelations(page.center_entity_id, params));
    first.edges[1]!.relationship_id = page.edges[1]!.relationship_id;
    params.set("cursor", first.next_cursor!);
    const last = fixtureRelations(page.center_entity_id, params);
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "relations").mockResolvedValueOnce(page).mockResolvedValueOnce(first)
      .mockResolvedValueOnce(last).mockResolvedValueOnce(page);
    const { container, dispose } = mount(query, api);
    try {
      await vi.waitFor(() => expect(container.querySelector(".relation-card--target")).not.toBeNull());
      if (dismiss) filter(container, "serves");
      container.querySelectorAll<HTMLButtonElement>(".depth-controls button")[1]!.click();
      await vi.waitFor(() => expect(container.querySelectorAll(".depth-controls button")[1]?.getAttribute("aria-pressed")).toBe("true"));
      if (dismiss) {
        expect(container.querySelector<HTMLSelectElement>(".relation-type")?.value).toBe("serves");
        expect(container.querySelectorAll(".relation-card")).toHaveLength(2);
        expect(container.querySelector(".relation-pagination, .relation-card--target")).toBeNull();
        filter(container, "");
      }
      await vi.waitFor(() => expect(container.querySelector(".relation-pagination")).not.toBeNull());
      expect(container.querySelector(".relation-pagination span")?.textContent).toBe("1 / 2");
      expect(container.querySelector(".relation-card--target")?.getAttribute("data-relation-id"))
        .toBe(dismiss ? undefined : query.get("relation"));
      container.querySelector<HTMLButtonElement>(".explorer-controls button")!.click();
      await vi.waitFor(() => expect(container.querySelector(".star-stage")).not.toBeNull());
      expect(container.querySelector(".is-selected")?.getAttribute("data-star-edge"))
        .toBe(dismiss ? undefined : query.get("relation"));
    } finally { dispose(); }
  });

  it("keeps a deliberate node selection on return and cancels a late center change", async () => {
    const { page, query } = linkedPage();
    page.edges[0]!.relationship_id = "rel:fixture:serves:blaidd";
    query.set("relation", page.edges[0]!.relationship_id);
    const before = location.href;
    const state = history.state;
    history.replaceState({}, "", "#/entry/er%3Acharacter%3Aranni?" + query);
    const views = panelHistory(document.body, "eldenring", page.build_id, page.center_entity_id, history, location);
    const api = new ApiClient({ mode: "fixture" });
    const requests = vi.spyOn(api, "relations").mockResolvedValueOnce(page).mockResolvedValueOnce(asBlaidd())
      .mockResolvedValueOnce(page);
    let view = mount(query, api, views);
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".graph-selection--target")).not.toBeNull());
      view.container.querySelector<HTMLButtonElement>(".graph-selection--target [data-recenter]")!.click();
      view.container.querySelector<HTMLButtonElement>('[data-graph-id="demo:character:iji"]')!.click();
      expect(requests.mock.calls[1]![2]?.aborted).toBe(true);
      await Promise.resolve();
      expect(view.container.querySelector(".relation-center")?.textContent).toContain("菈妮");
      view.dispose();
      view = mount(query, api, views);
      await vi.waitFor(() => expect(view.container.querySelector(".is-selected")?.getAttribute("data-star-node"))
        .toBe("demo:character:iji"));
      expect(view.container.querySelector(".graph-selection--target")).toBeNull();
      expect(document.activeElement).not.toBe(view.container.querySelector(".graph-selection"));
    } finally {
      view.dispose();
      history.replaceState(state, "", before);
    }
  });

  it("promotes a linked fact from a later list page exactly once", async () => {
    const { page, query } = linkedPage();
    query.set("relation_view", "list");
    const first = structuredClone(page);
    first.edges.splice(1, 1);
    first.next_cursor = "last";
    Object.assign(first.coverage, { is_complete: false, is_truncated: true, returned_relation_count: 2 });
    page.edges = [page.edges[1]!];
    page.coverage.returned_relation_count = 1;
    first.limit = page.limit = 2;
    const api = new ApiClient({ mode: "fixture" });
    const requests = vi.spyOn(api, "relations").mockResolvedValueOnce(first).mockResolvedValueOnce(page);
    const view = mount(query, api);
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".relation-card--target")).not.toBeNull());
      const cards = () => [...view.container.querySelectorAll<HTMLElement>(".relation-card")].map(card => card.dataset.relationId);
      expect(cards()).toEqual([query.get("relation"), first.edges[0]!.relationship_id]);
      view.container.querySelector<HTMLButtonElement>(".relation-pagination button")!.click();
      expect(cards()).toEqual([first.edges[1]!.relationship_id]);
      expect(requests).toHaveBeenCalledTimes(2);
    } finally { view.dispose(); }
  });

  it("never promotes a two-hop fact between other characters", async () => {
    const { query } = linkedPage();
    query.set("relation_depth", "2");
    query.set("relation_view", "list");
    const request = new URLSearchParams({ depth: "2" });
    const first = fixtureRelations("er:character:ranni", request);
    request.set("cursor", first.next_cursor!);
    const last = structuredClone(fixtureRelations("er:character:ranni", request));
    last.edges[0]!.relationship_id = "rel:blaidd:hostile-to:darriwil";
    query.set("relation", last.edges[0]!.relationship_id);
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "relations").mockResolvedValueOnce(first).mockResolvedValueOnce(last);
    const view = mount(query, api);
    try {
      await vi.waitFor(() => expect(view.container.querySelector(".relation-list-view")).not.toBeNull());
      expect(view.container.querySelector(".relation-card--target")).toBeNull();
      expect(view.container.textContent).not.toContain("达瑞威尔");
      view.container.querySelector<HTMLButtonElement>(".relation-pagination button")!.click();
      expect(view.container.textContent).toContain("达瑞威尔");
      expect(view.container.querySelector(".relation-card--target")).toBeNull();
    } finally { view.dispose(); }
  });

  it("renders the semantic evidence list with explicit fact boundaries", async () => {
    const view = mount();
    await vi.waitFor(() => expect(view.container.querySelectorAll(".relation-card")).toHaveLength(3));
    expect(view.container.querySelector(".relation-name")).toBeNull();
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
    await vi.waitFor(() => expect(view.container.textContent).toContain("含间接关联"));
    const twoHop = [...view.container.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "含间接关联")!;
    twoHop.click();
    await vi.waitFor(() => expect(view.container.querySelector(".relation-pagination span")?.textContent).toBe("1 / 2"));
    expect(view.container.querySelectorAll(".relation-card")).toHaveLength(3);
    expect(view.container.querySelector(".relation-count")).toBeNull();
    expect(view.container.querySelector(".relation-evidence summary")?.textContent).toBe("查看依据");
    expect(view.container.textContent).not.toContain("条人物关系");
    expect(view.container.textContent).not.toMatch(/一跳|二跳|审核关系/);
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
      expect(container.querySelectorAll(".relation-card")).toHaveLength(1);
      expect(container.querySelector(".relation-count")).toBeNull();
      expect(container.querySelector(".relation-type")?.textContent).not.toMatch(/· \d/);
      expect(container.querySelector(".relation-evidence summary")?.textContent).toBe("Evidence");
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
    expect(container.querySelector(".relation-count")).toBeNull();
    expect(container.textContent).not.toContain("条人物关系");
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

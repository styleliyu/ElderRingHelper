import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureCharacterDirectory } from "../api/fixtures";
import { createApp } from "../app";

describe("character directory", () => {
  it("shows review boundaries, filters and navigates every candidate page", async () => {
    window.history.replaceState(null, "", "#/characters");
    const api = new ApiClient({ mode: "fixture" });
    const graph = vi.spyOn(api, "characterGraph");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelectorAll(".character-directory-card")).toHaveLength(2));
    expect(root.textContent).toContain("冻结目录 484 项");
    expect(root.textContent).toContain("分类待审 · 关系待审阅");
    expect(root.textContent).not.toContain("er:character:ranni");
    root.querySelector<HTMLButtonElement>(".relation-pagination button")!.click();
    await vi.waitFor(() => expect(root.textContent).toContain("军师伊吉"));
    expect(window.location.hash).toContain("cursor=fixture-character-page-2");
    expect(graph).toHaveBeenCalledTimes(2);

    const form = root.querySelector<HTMLFormElement>(".character-filters")!;
    form.querySelector<HTMLInputElement>("[name=name]")!.value = "菈妮";
    form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(root.querySelectorAll(".character-directory-card")).toHaveLength(1));
    expect(window.location.hash).not.toContain("cursor=");
    expect(root.querySelector<HTMLAnchorElement>(".character-directory-card a")?.href).toContain("#/entry/");
    dispose();
  });

  it("keeps the graph keyboard links when canvas is unavailable", async () => {
    window.history.replaceState(null, "", "#/characters?view=graph");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    await vi.waitFor(() => expect(root.querySelectorAll(".character-directory-graph .graph-key")).toHaveLength(2));
    expect(root.textContent).toContain("此环境不支持图形");
    expect(root.querySelector(".character-directory-graph")?.hasAttribute("hidden")).toBe(false);
    dispose();
  });

  it("shows an unknown review conclusion without describing zero edges as no relationship", async () => {
    window.history.replaceState(null, "", "#/characters");
    const api = new ApiClient({ mode: "fixture" });
    const response = fixtureCharacterDirectory();
    response.nodes[0] = {
      ...response.nodes[0]!, classification: "story_actor", classification_review: "reviewed",
      relation_review: "reviewed", relation_review_result: "unknown", reviewed_edge_count: 0,
      relation_review_note: "当前证据不足，其他剧情关联仍未知。",
    };
    vi.spyOn(api, "characterGraph").mockResolvedValue(response);
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.textContent).toContain("关系尚未明确"));
    expect(root.textContent).toContain("当前证据不足，其他剧情关联仍未知。");
    expect(root.textContent).not.toContain("关系覆盖已审");
    dispose();
  });
});

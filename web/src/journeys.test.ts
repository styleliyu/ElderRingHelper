import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./api/client";
import { createApp } from "./app";

function visit(hash: string): void {
  window.history.replaceState(null, "", hash);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

describe("representative P6 journeys", () => {
  it("traverses search, mechanics, both crafting directions, two-hop relations and answer chat", async () => {
    visit("#/search?q=%E6%9A%97%E6%9C%88");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });

    await vi.waitFor(() => expect(root.textContent).toContain("暗月大剑"));
    expect(root.querySelector<HTMLAnchorElement>(".result-link")?.hash).toContain(
      "er%3Aweapon%3Adark-moon-greatsword",
    );

    visit("#/entry/er%3Aweapon%3Adark-moon-greatsword?context=pve&upgrade=10");
    await vi.waitFor(() => expect(root.querySelector(".content-panel")?.textContent).toContain("物品说明"), { timeout: 4000 });
    expect(root.textContent).toContain("240");
    expect(root.textContent).not.toContain("er:weapon:dark-moon-greatsword");
    expect(root.querySelectorAll("h1")).toHaveLength(1);
    expect(root.querySelector("h1")?.textContent).toBe("暗月大剑");

    visit("#/entry/demo%3Aconsumable%3Awarming-stone?crafting_direction=inputs");
    await vi.waitFor(() => expect(root.textContent).toContain("落叶花"));
    expect(root.textContent).toContain("制作此物品需要");

    visit("#/entry/demo%3Amaterial%3Aerdleaf-flower?crafting_direction=outputs");
    await vi.waitFor(() => expect(root.textContent).toContain("温热石"));
    expect(root.textContent).toContain("这种材料可以制作");

    visit("#/entry/er%3Acharacter%3Aranni?relation_depth=2");
    await vi.waitFor(() => expect(root.textContent).toContain("查看下一页"));
    root.querySelector<HTMLButtonElement>(".relation-pagination button")?.click();
    await vi.waitFor(() => expect(root.textContent).toContain("猎犬骑士达瑞威尔"));
    expect(root.textContent).toContain("剧情推断");
    expect(root.querySelector("[aria-label='相关人物']")).not.toBeNull();

    visit("#/integrations");
    await vi.waitFor(() => expect(root.textContent).toContain("询问交界地"));
    expect(root.textContent).toContain("开启问答");
    expect(root.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(true);
    expect(root.textContent).not.toContain("ELDEN_RAG_DATA_ROOT");

    visit("#entity/er%3Acharacter%3Aranni?relation_depth=1");
    await vi.waitFor(() => expect(window.location.hash).toBe("#/entry/er%3Acharacter%3Aranni?relation_depth=1"));
    await vi.waitFor(() => expect(root.textContent).toContain("“月之公主”菈妮"));

    dispose();
  });
});

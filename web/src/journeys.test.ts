import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./api/client";
import { createApp } from "./app";
import "./entry-detail/page"; // Compile the article route before timing the multi-page interaction.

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
    await vi.dynamicImportSettled();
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
    const relations = () => [...root.querySelectorAll(".relation-list-view .relation-card")].map(card => [
      card.querySelector(".relation-direction")?.textContent,
      card.querySelector("h3")?.textContent,
      card.querySelector(".relation-assertion")?.textContent,
    ]);
    const page = () => root.querySelector(".relation-pagination span")?.textContent;
    await vi.waitFor(() => expect(page()).toBe("1 / 2"));
    expect(relations()).toEqual([
      ["“月之公主”菈妮 → 半狼布莱泽", "侍奉", "直接事实"],
      ["军师伊吉 → “月之公主”菈妮", "侍奉", "直接事实"],
      ["“月之公主”菈妮 → 双指", "敌对", "剧情推断"],
    ]);
    const next = root.querySelector<HTMLButtonElement>(".relation-pagination button")!;
    expect(next.textContent).toBe("查看下一页");
    next.click();
    await vi.waitFor(() => expect(page()).toBe("2 / 2"));
    expect(relations()).toEqual([["半狼布莱泽 → 猎犬骑士达瑞威尔", "敌对", "直接事实"]]);
    expect(root.querySelector(".relation-card .detail-tag")?.textContent).toBe("间接关联");
    const related = root.querySelector("nav[aria-label='相关人物']");
    expect(related).not.toBeNull();
    expect([...related!.querySelectorAll("a")].map(link => [link.textContent, link.hash])).toEqual([
      ["半狼布莱泽", "#/entry/demo%3Acharacter%3Ablaidd"],
      ["猎犬骑士达瑞威尔", "#/entry/demo%3Acharacter%3Adarriwil"],
    ]);

    visit("#/integrations");
    await vi.dynamicImportSettled();
    await vi.waitFor(() => expect(root.querySelector(".chat-setup h2")?.textContent).toContain("图鉴问答未开启"));
    expect(root.querySelector('.chat-setup button[aria-controls="site-settings"]')?.textContent).toBe("打开设置");
    expect(root.querySelector<HTMLInputElement>('main [role="search"] input[type="search"]')?.disabled).toBe(false);
    expect(root.querySelector<HTMLTextAreaElement>("textarea")?.disabled).toBe(true);
    expect(root.textContent).not.toContain("ELDEN_RAG_DATA_ROOT");

    visit("#entity/er%3Acharacter%3Aranni?relation_depth=1");
    await vi.waitFor(() => expect(window.location.hash).toBe("#/entry/er%3Acharacter%3Aranni?relation_depth=1"));
    await vi.waitFor(() => expect(root.textContent).toContain("“月之公主”菈妮"));

    dispose();
  });
});

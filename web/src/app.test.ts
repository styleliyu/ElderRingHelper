import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./api/client";
import { createApp } from "./app";

describe("application shell", () => {
  it("restores a search from detail with no search request and restores history focus", async () => {
    window.history.replaceState(null, "", "#/search?type=weapon&q=moon");
    const api = new ApiClient({ mode: "fixture" });
    const search = vi.spyOn(api, "search");
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
    const link = root.querySelector<HTMLAnchorElement>(".result-link")!;
    link.focus();
    window.history.pushState(null, "", link.href);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await vi.waitFor(() => expect(root.querySelector(".entry-back")).not.toBeNull());
    root.querySelector<HTMLAnchorElement>(".entry-back")!.click();
    await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
    expect(search).toHaveBeenCalledTimes(1);
    expect(document.activeElement?.id).toBe(link.id);
    expect(root.querySelector<HTMLInputElement>("[name=entity_type][value=weapon]")?.checked).toBe(true);
    expect(scroll).toHaveBeenCalled();
    dispose(); scroll.mockRestore();
  });
  it("renders semantic navigation and all state fixtures", async () => {
    window.location.hash = "#/search?fixture=states";
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });

    expect(root.querySelector("nav")?.getAttribute("aria-label")).toBe("主导航");
    expect(root.querySelectorAll("[data-state]")).toHaveLength(5);
    expect(root.querySelectorAll("[aria-current=page]")).toHaveLength(1);
    await Promise.resolve();
    expect(root.querySelector("[data-status=ready]")?.textContent).toBe("资料库已就绪");
    dispose();
  });

  it("renders an explicit unknown-route state", () => {
    window.location.hash = "#/not-a-page";
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    expect(root.querySelector("[data-state=error]")?.textContent).toContain("未知路由");
    dispose();
  });

  it("mounts the typed entry page without presenting the entity id as content", async () => {
    window.location.hash = "#/entry/er%3Aweapon%3Adark-moon-greatsword";
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    await vi.waitFor(() => expect(root.textContent).toContain("暗月大剑"));
    expect(root.textContent).not.toContain("er:weapon:dark-moon-greatsword");
    expect(root.textContent).not.toContain("schema");
    dispose();
  });
});

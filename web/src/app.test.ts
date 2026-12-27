import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./api/client";
import { createApp } from "./app";
import type { AnsweringSettingsResponse } from "./api/types";

describe("application shell", () => {
  it("recovers the same search page and settings after visiting an invalid dataset URL", async () => {
    history.replaceState(null, "", "/ui/#/search?q=blade");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    const visit = (url: string) => {
      history.pushState(null, "", url);
      window.dispatchEvent(new PopStateEvent("popstate"));
    };
    try {
      await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
      visit("/ui/?dataset=bad%20name#/search?q=blade");
      expect(root.textContent).toContain("链接里的资料库不可用，请重新选择");
      visit("/ui/#/search?q=blade");
      expect(root.querySelector(".app-shell")).not.toBeNull();
      root.querySelector<HTMLButtonElement>(".settings-orb")!.click();
      expect(root.querySelector(".settings-drawer__header")).not.toBeNull();
      await vi.waitFor(() => expect(root.querySelector(".result-link")).not.toBeNull());
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("keeps the detail route on dataset switch and never reuses a same-ID foreign entry", async () => {
    window.history.replaceState(null, "", "#/entry/er%3Aweapon%3Adark-moon-greatsword");
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "游戏原版", available: true }, { id: "convergence", label: "法魂 Mod", available: true },
    ] });
    const detail = vi.spyOn(api, "entryDetail");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.dynamicImportSettled();
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
    const calls = detail.mock.calls.length;
    const selector = root.querySelector<HTMLSelectElement>('[aria-label="选择资料集"]')!;
    const heading = root.querySelector(".entry-heading");
    const address = location.href;
    const length = history.length;
    const preferences = localStorage.getItem("elden-rag:datasets:v1");
    selector.value = "convergence"; selector.dispatchEvent(new Event("change", { bubbles: true }));
    await vi.waitFor(() => expect(root.querySelector(".entry-switch")?.textContent).toContain("暂无可靠的对应词条"));
    expect(location.href).toBe(address);
    expect(history.length).toBe(length);
    expect(localStorage.getItem("elden-rag:datasets:v1")).toBe(preferences);
    expect(api.datasetId).toBe("eldenring");
    expect(detail).toHaveBeenCalledTimes(calls);
    expect(root.querySelector(".entry-heading")).toBe(heading);
    root.querySelector<HTMLButtonElement>(".entry-switch__close")!.click();
    expect(root.querySelector(".entry-switch")).toBeNull();
    expect(document.activeElement).toBe(root.querySelector(".dataset-picker__trigger"));
    dispose(); root.remove(); window.history.replaceState(null, "", "#/search");
  });
  it("offers random exploration directly on the homepage and opens the returned entry", async () => {
    window.history.replaceState(null, "", "#/search");
    const api = new ApiClient({ mode: "fixture" });
    const random = vi.spyOn(api, "randomEntry");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    expect(root.textContent).not.toMatch(/旧版 Demo|资料留在你的设备上|只读 · 本地优先/);
    expect(root.querySelector(".auxiliary-tools .settings-orb")).not.toBeNull();
    expect(root.querySelector(".auxiliary-tools .random-exploration button")?.textContent).toBe("随机词条");
    root.querySelector<HTMLButtonElement>(".random-exploration button")!.click();
    await vi.waitFor(() => expect(window.location.hash).toMatch(/^#\/entry\//));
    expect(random.mock.calls[0]![0]).toBeUndefined();
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
    dispose();
  });
  it("keeps a header settings dialog outside the inert page and restores its trigger", () => {
    window.history.replaceState(null, "", "#/search");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    const trigger = root.querySelector<HTMLButtonElement>(".settings-orb")!;
    trigger.focus(); trigger.click();
    const dialog = root.querySelector<HTMLElement>('[role="dialog"]')!;
    expect(dialog.closest(".app-shell")).toBeNull();
    expect(root.querySelector<HTMLElement>(".app-shell")!.inert).toBe(true);
    dialog.querySelector<HTMLButtonElement>(".settings-drawer__header button")!.click();
    expect(document.activeElement).toBe(trigger);
    expect(root.querySelector<HTMLElement>(".app-shell")!.inert).toBe(false);
    dispose();
  });
  it("keeps a disabled homepage random entry visible with an explanation", async () => {
    window.history.replaceState(null, "", "#/search");
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = await api.diagnostics();
    vi.spyOn(api, "diagnostics").mockResolvedValue({ ...diagnostics,
      capabilities: { ...diagnostics.capabilities, random_entry: false } });
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector<HTMLButtonElement>(".random-exploration button")!.disabled).toBe(true));
    expect(root.querySelector<HTMLElement>(".random-exploration")!.hidden).toBe(false);
    expect(root.querySelector(".random-exploration")?.textContent).toContain("随机探索暂未启用");
    dispose();
  });
  it("uses one homepage form for browsing and searching without mode tabs", async () => {
    window.history.replaceState(null, "", "#/search?view=catalog");
    const root = document.createElement("div");document.body.append(root);
    const api = new ApiClient({ mode: "fixture" });
    const base = { offset: 0, limit: 30, items: [], facets: { types: [{ value: "weapon", count: 406 }] } };
    api.catalog = vi.fn().mockResolvedValueOnce({ ...base, total: 4553 }).mockResolvedValue({ ...base, total: 406 });
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".search-results h2")?.textContent).toBe("共 4553 个词条"));
    expect(root.querySelector(".explorer-controls")).toBeNull();
    expect(root.querySelectorAll("form")).toHaveLength(1);
    const input = root.querySelector<HTMLInputElement>('[name=category][value=weapons]')!;
    input.click();
    root.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(root.querySelector(".search-results h2")?.textContent).toBe("共 406 个词条"));
    expect(window.location.hash).toContain("type=weapon");
    dispose();
  });
  it("opens settings without navigating or discarding the search draft", () => {
    window.history.replaceState(null, "", "#/search?view=search");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    const input = root.querySelector<HTMLInputElement>('.search-query input')!;
    input.value = "还没有提交的搜索";
    const trigger = root.querySelector<HTMLButtonElement>(".settings-orb")!;
    trigger.focus(); trigger.click();
    root.querySelector('[role="dialog"]')!.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(window.location.hash).toBe("#/search?view=search");
    expect(input.value).toBe("还没有提交的搜索");
    expect(document.activeElement).toBe(trigger);
    dispose();
  });

  it("updates the chat provider from global settings without clearing the thread", async () => {
    window.history.replaceState(null, "", "#/integrations");
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = await api.diagnostics();
    vi.spyOn(api, "diagnostics").mockResolvedValue({ ...diagnostics, profile: "local-full" });
    const state: AnsweringSettingsResponse = {
      provider: "deepseek", display_name: "DeepSeek", base_url: "https://api.deepseek.com",
      models: ["deepseek-flash", "deepseek-v4-pro"], selected_model: "deepseek-flash", configured: false,
      source: "none", active_provider: null, active_model: null, session_only: true, local_only: true,
      search_ready: true, recovery_commands: [], session_status: "missing",
    };
    vi.spyOn(api, "answeringSettings").mockResolvedValue(state);
    vi.spyOn(api, "configureAnswering").mockResolvedValue({ ...state, configured: true, source: "session", session_status: "active" });
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector("textarea")).not.toBeNull());
    const thread = root.querySelector(".chat-thread")!;
    [...root.querySelectorAll("button")].find((button) => button.textContent === "问答设置")!.click();
    await vi.waitFor(() => expect(root.querySelector('input[type="password"]')).not.toBeNull());
    root.querySelector<HTMLInputElement>('input[type="password"]')!.value = "local-test-value";
    root.querySelector(".settings-form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    await vi.waitFor(() => expect(root.querySelector<HTMLTextAreaElement>("textarea")!.disabled).toBe(false));
    expect(root.querySelector(".chat-thread")).toBe(thread);
    expect(thread.textContent).toContain("可以直接查本地图鉴");
    expect(thread.textContent).toContain("已开启问答，现在可以提问");
    root.querySelector<HTMLAnchorElement>('.settings-actions a')!.click();
    expect(root.querySelector('[role="dialog"]')).toBeNull();
    expect(root.querySelector(".chat-thread")).toBe(thread);
    vi.mocked(api.answeringSettings).mockResolvedValue({ ...state, configured: true, source: "session", session_status: "active" });
    vi.spyOn(api, "clearAnsweringSettings").mockResolvedValue(state);
    [...root.querySelectorAll("button")].find((button) => button.textContent === "问答设置")!.click();
    await vi.waitFor(() => expect(root.querySelector('input[type="password"]')).not.toBeNull());
    [...root.querySelectorAll("button")].find((button) => button.textContent === "清除本次网页配置")!.click();
    await vi.waitFor(() => expect(root.querySelector<HTMLTextAreaElement>("textarea")!.disabled).toBe(true));
    expect(root.querySelector(".chat-thread")).toBe(thread);
    expect(thread.textContent).toContain("已开启问答，现在可以提问");
    expect(root.querySelector(".chat-setup")).not.toBeNull();
    dispose();
  });
  it("opens random entries repeatedly and hides the disabled capability", async () => {
    window.history.replaceState(null, "", "#/entry/er%3Aweapon%3Adark-moon-greatsword");
    const api = new ApiClient({ mode: "fixture" });
    const random = vi.spyOn(api, "randomEntry");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    root.querySelector<HTMLButtonElement>(".random-exploration button")!.click();
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")).not.toBeNull());
    const firstId = decodeURIComponent(window.location.hash.split("/")[2]!);
    root.querySelector<HTMLButtonElement>(".random-exploration button")!.click();
    await vi.waitFor(() => expect(decodeURIComponent(window.location.hash.split("/")[2]!)).not.toBe(firstId));
    expect(random.mock.calls[1]![0]).toBe(firstId);
    dispose();
    const diagnostics = await api.diagnostics();
    vi.spyOn(api, "diagnostics").mockResolvedValue({ ...diagnostics,
      capabilities: { ...diagnostics.capabilities, random_entry: false } });
    const disposeDisabled = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector<HTMLElement>(".random-exploration")!.hidden).toBe(true));
    disposeDisabled();
  });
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
    expect(root.querySelector<HTMLInputElement>("[name=category][value=weapons]")?.checked).toBe(true);
    expect(scroll).toHaveBeenCalled();
    dispose(); scroll.mockRestore();
  });
  it("renders semantic navigation and all state fixtures", async () => {
    window.location.hash = "#/search?view=search&fixture=states";
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });

    expect(root.querySelector("nav")?.getAttribute("aria-label")).toBe("主导航");
    expect(root.querySelector('.site-nav [href="#/integrations"]')).toBeNull();
    await vi.waitFor(() => expect([...root.querySelectorAll(".site-nav a:not([hidden])")].map((link) => link.textContent))
      .toEqual(["搜索", "收藏", "问答", "对比"]));
    expect(root.querySelector(".random-exploration button")?.textContent).toBe("随机词条");
    expect(root.querySelector(".settings-orb")).not.toBeNull();
    expect(root.querySelectorAll("[data-state]")).toHaveLength(5);
    expect(root.querySelectorAll(".site-nav [aria-current=page]")).toHaveLength(1);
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

  it("renders the ICP beian link in the site footer", () => {
    window.location.hash = "#/search";
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    const link = root.querySelector<HTMLAnchorElement>("footer.site-footer a.site-footer__beian");
    expect(link).not.toBeNull();
    expect(link?.textContent).toBe("皖ICP备2026039197号-2");
    expect(link?.href).toBe("https://beian.miit.gov.cn/");
    expect(link?.target).toBe("_blank");
    expect(link?.rel).toContain("noopener");
    dispose();
  });

  it.each(["#/search", "#/search?q=moon"])("keeps the original form and requests while resolving disabled Q&A on %s", async hash => {
    window.history.replaceState(null, "", hash);
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = await api.diagnostics();
    let confirm!: () => void;
    const pending = new Promise<typeof diagnostics>(resolve => {
      confirm = () => resolve({ ...diagnostics, answering: { ...diagnostics.answering, ui_enabled: false } });
    });
    const read = vi.spyOn(api, "diagnostics").mockReturnValue(pending);
    const catalog = vi.spyOn(api, "catalog").mockResolvedValue({ items: [], total: 0, offset: 0, limit: 30, facets: {} });
    const search = vi.spyOn(api, "search");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      const input = root.querySelector<HTMLInputElement>(".search-query input")!;
      input.value = "未提交的搜索";
      expect(root.querySelector('.site-nav [href="#/integrations"]')).toBeNull();
      root.querySelector<HTMLButtonElement>(".settings-orb")!.click();
      const dialog = root.querySelector('[role="dialog"]')!;
      expect(dialog.querySelector("#settings-tab-api")).toBeNull();
      confirm();
      await pending;
      await vi.waitFor(() => expect(catalog).toHaveBeenCalledOnce());
      expect(root.querySelector(".search-query input")).toBe(input);
      expect(input.value).toBe("未提交的搜索");
      expect(root.querySelector('[role="dialog"]')).toBe(dialog);
      expect(root.querySelector('.site-nav [href="#/integrations"]')).toBeNull();
      expect(read).toHaveBeenCalledOnce();
      expect(search).toHaveBeenCalledTimes(hash.includes("?q=") ? 1 : 0);
    } finally { dispose(); root.remove(); }
  });

  it("hides Q&A nav and API settings when ui_answering is disabled (online mode)", async () => {
    window.history.replaceState(null, "", "#/integrations");
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = await api.diagnostics();
    vi.spyOn(api, "diagnostics").mockResolvedValue({
      ...diagnostics,
      answering: { ...diagnostics.answering, ui_enabled: false },
    });
    const readSettings = vi.spyOn(api, "answeringSettings");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    expect(root.querySelector("textarea")).toBeNull();
    await vi.waitFor(() => {
      expect(window.location.hash).toBe("#/search");
      const labels = [...root.querySelectorAll(".site-nav a:not([hidden])")].map((node) => node.textContent);
      expect(labels).toEqual(["搜索", "收藏", "对比"]);
    });
    expect(readSettings).not.toHaveBeenCalled();
    root.querySelector<HTMLButtonElement>(".settings-orb")!.click();
    expect(root.querySelector("#settings-tab-api")).toBeNull();
    expect(root.querySelector('[name="sendShortcut"]')).toBeNull();
    dispose();
    window.history.replaceState(null, "", "#/search");
  });

  it("keeps a direct Q&A link closed if the service cannot confirm access", async () => {
    window.history.replaceState(null, "", "#/integrations?settings=1");
    const api = new ApiClient({ mode: "fixture" });
    const read = vi.spyOn(api, "diagnostics").mockRejectedValue(new Error("offline"));
    const readSettings = vi.spyOn(api, "answeringSettings");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      await vi.waitFor(() => expect(root.querySelector('.content-panel [data-state=error] a')?.getAttribute("href")).toBe("#/search"));
      expect(root.querySelector('textarea, [role="dialog"], .site-nav [href="#/integrations"]')).toBeNull();
      expect(read).toHaveBeenCalledOnce();
      expect(readSettings).not.toHaveBeenCalled();
    } finally { dispose(); root.remove(); window.history.replaceState(null, "", "#/search"); }
  });

  it("rechecks Q&A access before opening a shared settings link for a different dataset", async () => {
    window.history.replaceState(null, "", "/ui/#/saved");
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = await api.diagnostics();
    const read = vi.spyOn(api, "diagnostics")
      .mockResolvedValueOnce({ ...diagnostics, answering: { ...diagnostics.answering, ui_enabled: true } })
      .mockResolvedValueOnce({ ...diagnostics, answering: { ...diagnostics.answering, ui_enabled: false } });
    const readSettings = vi.spyOn(api, "answeringSettings");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      await vi.waitFor(() => expect(root.querySelector('.site-nav [href="#/integrations"]')).not.toBeNull());
      history.pushState(null, "", "/ui/?dataset=convergence#/integrations?settings=1");
      window.dispatchEvent(new PopStateEvent("popstate"));
      expect(root.querySelector('textarea, [role="dialog"], .site-nav [href="#/integrations"]')).toBeNull();
      await vi.waitFor(() => expect(location.hash).toBe("#/search"));
      expect(location.search).toBe("?dataset=convergence");
      expect(root.querySelector('.site-nav [href="#/integrations"]')).toBeNull();
      expect(read).toHaveBeenCalledTimes(2);
      expect(readSettings).not.toHaveBeenCalled();
    } finally { dispose(); root.remove(); window.history.replaceState(null, "", "/ui/#/search"); }
  });

  it("switches to English UI via header toggle and displays English entry names first", async () => {
    window.history.replaceState(null, "", "#/entry/er%3Aweapon%3Adark-moon-greatsword");
    const api = new ApiClient({ mode: "fixture" });
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("暗月大剑"));
    const langToggle = root.querySelector<HTMLButtonElement>(".lang-toggle")!;
    expect(langToggle.querySelector(".lang-toggle__opt--active")?.textContent).toBe("中");
    langToggle.click();
    expect(window.location.search).toContain("lang=en");
    expect(document.documentElement.lang).toBe("en");
    expect(root.querySelector(".lang-toggle__opt--active")?.textContent).toBe("EN");
    expect(root.querySelector(".brand")?.textContent).toContain("Lands Between");
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("Dark Moon Greatsword"));
    expect(root.querySelector(".entry-name-en")).toBeNull();
    // Reset back to Chinese so later tests start cleanly.
    root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
    expect(document.documentElement.lang).toBe("zh-CN");
    dispose();
    window.history.replaceState(null, "", "#/search");
  });
});

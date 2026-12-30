import { describe, expect, it, vi } from "vitest";

import { ApiClient } from "./api/client";
import { fixtureEntryDetail } from "./api/fixtures";
import { createApp } from "./app";
import * as entries from "./entry-detail/page";
import type { AnsweringSettingsResponse } from "./api/types";

describe("application shell", () => {
  it("retries a failed directory lookup in place without presenting a permission error or losing map filters", async () => {
    const url = "/ui/?dataset=eldenring#/map?q=moon";
    history.replaceState(null, "", url);
    const api = new ApiClient({ mode: "fixture" });
    const registry = vi.spyOn(api, "datasets").mockRejectedValueOnce(new Error("offline")).mockResolvedValue({
      default: "eldenring", datasets: [{ id: "eldenring", label: "原版", available: true, capabilities: { map_routes: true } }],
    });
    const map = vi.spyOn(api, "mapPage").mockReturnValue(new Promise(() => {}));
    const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      expect(root.querySelector(".site-header")).not.toBeNull();
      expect(root.querySelector(".map-loading")).not.toBeNull();
      await vi.waitFor(() => expect(root.querySelector(".state-panel--error")?.textContent).toContain("暂时无法读取资料库列表"));
      expect(root.textContent).not.toContain("暂未开放地点查询");
      expect(map).not.toHaveBeenCalled();
      const retry = root.querySelector<HTMLButtonElement>(".content-panel button")!;
      retry.click();
      retry.click();
      const pending = root.querySelector(".map-loading");
      expect(pending).not.toBeNull();
      await vi.dynamicImportSettled();
      await vi.waitFor(() => expect(map).toHaveBeenCalledOnce());
      expect(registry).toHaveBeenCalledTimes(2);
      expect(root.querySelector(".map-loading")).toBe(pending);
      expect(root.querySelector(".nav-places")).not.toBeNull();
      expect(location.pathname + location.search + location.hash).toBe(url);
    } finally { dispose(); root.remove(); scroll.mockRestore(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("lets a reader retry the library list while keeping unsubmitted search text", async () => {
    history.replaceState(null, "", "/ui/?dataset=eldenring#/search");
    const api = new ApiClient({ mode: "fixture" });
    const registry = vi.spyOn(api, "datasets").mockRejectedValueOnce(new Error("offline")).mockResolvedValue({
      default: "eldenring", datasets: [{ id: "eldenring", label: "原版", available: true }],
    });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    const field = () => root.querySelector<HTMLInputElement>(".search-bar [name=query]")!;
    try {
      expect(root.querySelector(".atlas-heading__meta")?.textContent).toBe("原版图鉴");
      await vi.waitFor(() => expect(root.querySelector(".dataset-selector-host button")).not.toBeNull());
      expect(root.querySelector(".atlas-heading__meta")?.textContent).toBe("原版图鉴");
      field().value = "等我输入完";
      field().setSelectionRange(1, 4);
      root.querySelector<HTMLButtonElement>(".dataset-selector-host button")!.click();
      await vi.waitFor(() => expect(root.querySelector(".dataset-picker__trigger")).not.toBeNull());
      expect(field().value).toBe("等我输入完");
      expect([field().selectionStart, field().selectionEnd]).toEqual([1, 4]);
      expect(JSON.stringify(history.state)).not.toContain("等我输入完");
      expect(registry).toHaveBeenCalledTimes(2);
      expect(location.hash).toBe("#/search");
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it.each(["click", "pointercancel", "blur", "dispose"])("keeps late navigation links still until %s", async end => {
    history.replaceState(null, "", "/ui/?dataset=eldenring#/search");
    const api = new ApiClient({ mode: "fixture" });
    const report = await api.diagnostics();
    const info = vi.spyOn(api, "diagnostics").mockResolvedValue({
      ...report, answering: { ...report.answering, ui_enabled: true },
    });
    const registry = vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "原版", available: true, capabilities: { map_routes: true } },
    ] });
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = vi.fn(createApp(root, { api }));
    const saved = root.querySelector<HTMLAnchorElement>('.site-nav a[href="#/saved"]')!;
    const pointer = (type: string) => saved.dispatchEvent(new PointerEvent(type, {
      bubbles: true, isPrimary: true, pointerType: "touch", pointerId: 3,
    }));
    const links = () => [...root.querySelectorAll<HTMLAnchorElement>(".site-nav a")].map(a => a.hash);
    const initial = links();
    try {
      pointer("pointerdown");
      await vi.dynamicImportSettled();
      expect(registry).toHaveBeenCalledOnce();
      expect(info).toHaveBeenCalled();
      expect(links()).toEqual(initial);
      if (end === "dispose") {
        dispose();
        pointer("pointercancel");
        expect(root.querySelector(".nav-places")).toBeNull();
        return;
      }
      if (end === "click") {
        pointer("pointerup");
        expect(links()).toEqual(initial);
        saved.click();
        await vi.waitFor(() => expect(location.hash).toBe("#/saved"));
      } else if (end === "pointercancel") pointer(end);
      else window.dispatchEvent(new Event(end));
      await vi.waitFor(() => expect(links()).toEqual(["#/search", "#/map", "#/saved", "#/integrations", "#/compare"]));
    } finally {
      if (!dispose.mock.calls.length) dispose();
      root.remove();
      history.replaceState(null, "", "/ui/#/search");
    }
  });

  it("only reuses the last comparison for an address without explicit slots", async () => {
    const item = encodeURIComponent("er:weapon:dark-moon-greatsword");
    const url = "/ui/?dataset=eldenring#/compare";
    history.replaceState(null, "", url + "?l=" + item + "&r=" + item + "&r_upgrade=5");
    const api = new ApiClient({ mode: "fixture" });
    const get = vi.spyOn(api, "entryDetail");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    const open = async (query: string, count: number) => {
      history.pushState(null, "", url + query);
      window.dispatchEvent(new PopStateEvent("popstate"));
      await vi.dynamicImportSettled();
      await vi.waitFor(() => {
        expect(root.querySelectorAll("[data-compare-side]")).toHaveLength(2);
        expect(root.querySelectorAll("a.compare-slot-card__title")).toHaveLength(count);
      });
    };
    try {
      await vi.dynamicImportSettled();
      await vi.waitFor(() => expect(root.querySelectorAll("a.compare-slot-card__title")).toHaveLength(2));
      await open("", 2);
      get.mockClear();
      await open("?r_ds=bad%2Fsource&r=" + item, 0);
      expect(get).not.toHaveBeenCalled();
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("translates a settled comparison in place and reloads on a new visit", async () => {
    const id = "er:weapon:dark-moon-greatsword";
    const url = "/ui/?dataset=eldenring#/compare?l=" + encodeURIComponent(id) + "&r=" + encodeURIComponent(id) + "&r_upgrade=5";
    history.replaceState(null, "", url);
    const api = new ApiClient({ mode: "fixture" });
    const get = vi.spyOn(api, "entryDetail");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    const ready = async () => {
      await vi.dynamicImportSettled();
      await vi.waitFor(() => expect(root.querySelectorAll("a.compare-slot-card__title")).toHaveLength(2));
    };
    const changeLanguage = () => root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
    try {
      await ready();
      expect(get).toHaveBeenCalledTimes(2);
      const link = root.querySelector<HTMLAnchorElement>('[data-compare-side="right"] a.compare-slot-card__title')!;
      link.addEventListener("click", event => event.preventDefault(), { once: true });
      link.click();
      const view = history.state.compareView;
      expect(view.side).toBe(1);
      history.replaceState({ ...history.state, compareView: { ...view, raw: true, independent: true } }, "");
      vi.stubGlobal("scrollY", 925);
      try {
        changeLanguage();
        expect(root.querySelector<HTMLElement>(".app-shell")!.style.minHeight).toBe(925 + innerHeight + "px");
      } finally { vi.unstubAllGlobals(); }
      await ready();
      await vi.waitFor(() => expect(root.querySelector<HTMLElement>(".app-shell")!.style.minHeight).toBe(""));
      expect(get).toHaveBeenCalledTimes(2);
      expect(history.state.compareView).toMatchObject({ pair: view.pair, raw: true, independent: true });
      expect(history.state.compareView.side).toBeUndefined();
      expect(document.activeElement?.classList.contains("compare-slot-card__title")).toBe(false);
      changeLanguage();
      await ready();
      expect(get).toHaveBeenCalledTimes(2);
      history.pushState(null, "", "/ui/#/saved");
      window.dispatchEvent(new PopStateEvent("popstate"));
      await vi.dynamicImportSettled();
      history.pushState(null, "", url);
      window.dispatchEvent(new PopStateEvent("popstate"));
      await ready();
      expect(get).toHaveBeenCalledTimes(4);
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("keeps the right slot and fills the left vacancy without swapping the comparison", async () => {
    const left = "er:weapon:9000000", right = "er:weapon:9060000";
    history.replaceState(null, "", "/ui/?dataset=eldenring#/compare?r_ds=eldenring&r=" + encodeURIComponent(right) + "&r_upgrade=10");
    const api = new ApiClient({ mode: "fixture" });
    const detail = (id: string) => {
      const data = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword"));
      data.entry.entity_id = id;
      return data;
    };
    vi.spyOn(api, "entryDetail").mockResolvedValueOnce(detail(right)).mockResolvedValueOnce(detail(left));
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    const check = (both = false) => {
      expect(root.querySelectorAll('.site-header a[href^="#/compare"]')).toHaveLength(1);
      const link = root.querySelector<HTMLAnchorElement>('.site-nav a[href^="#/compare"]')!;
      const query = new URLSearchParams(link.hash.split("?")[1]);
      expect(query.get("r")).toBe(right);
      expect(query.get("r_upgrade")).toBe("10");
      expect(query.get("l")).toBe(both ? left : null);
      expect(link.textContent).toContain(both ? "2/2" : "1/2");
    };
    try {
      await vi.dynamicImportSettled();
      await vi.waitFor(() => expect(root.querySelector('[data-compare-side="right"] a.compare-slot-card__title')).not.toBeNull());
      check();
      history.pushState(null, "", "#/entry/" + encodeURIComponent(left));
      window.dispatchEvent(new PopStateEvent("popstate"));
      await vi.dynamicImportSettled();
      await vi.waitFor(() => expect(root.querySelector(".entry-heading .compare-toggle")).not.toBeNull());
      check();
      const pick = root.querySelector<HTMLButtonElement>(".entry-heading .compare-toggle")!;
      pick.click();
      check(true);
      pick.click();
      check();
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("keeps the selected shield's confirmed affinity, upgrade and context in the primary comparison link", async () => {
    const mount = vi.spyOn(entries, "mountEntryDetailPage");
    const id = "er:weapon:30030000";
    history.replaceState(null, "", `/ui/?dataset=eldenring#/entry/${encodeURIComponent(id)}?context=shared&upgrade=25&affinity=heavy`);
    const api = new ApiClient({ mode: "fixture" });
    const shield = (affinity: string, upgrade: number) => {
      const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
      detail.entry = { ...detail.entry, entity_id: id, entity_type: "shield", detail_kind: "shield", name_zh: "半坏木盾" };
      detail.sections = [{
        kind: "weapon", availability: "available", source_refs: [], context: {},
        data: {
          available_affinities: ["standard", "heavy"], available_upgrade_levels: [0, 25],
          stats: [{ affinity, upgrade_level: upgrade, context: "shared", guard_boost: 40 }],
        },
      }];
      return detail;
    };
    vi.spyOn(api, "entryDetail")
      .mockResolvedValueOnce(shield("heavy", 25))
      .mockResolvedValueOnce(shield("standard", 25))
      .mockResolvedValueOnce(shield("standard", 0));
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    const links = (affinity: string, upgrade: number) => {
      expect(root.querySelectorAll('.site-header a[href^="#/compare"]')).toHaveLength(1);
      const link = root.querySelector<HTMLAnchorElement>('.site-nav a[href^="#/compare"]')!;
      expect(Object.fromEntries(new URLSearchParams(link.hash.split("?")[1]))).toEqual({
        l_ds: "eldenring", l: id, l_affinity: affinity, l_upgrade: String(upgrade), l_context: "shared",
      });
    };
    try {
      await vi.dynamicImportSettled();
      await vi.waitFor(() => expect(root.querySelector(".entry-heading .compare-toggle")).not.toBeNull());
      root.querySelector<HTMLButtonElement>(".entry-heading .compare-toggle")!.click();
      links("heavy", 25);
      const workshop = root.querySelector<HTMLDetailsElement>("#section-weapon > details.weapon-workshop")!;
      if (!workshop.open) workshop.querySelector<HTMLElement>(":scope > summary")!.click();
      const affinity = () => root.querySelector<HTMLInputElement>(".weapon-affinity-selector input[type=radio]:checked")?.value;
      expect(affinity()).toBe("heavy");
      workshop.querySelector<HTMLInputElement>('.weapon-affinity-selector label input[type=radio][value="standard"]')!.click();
      await vi.waitFor(() => links("standard", 25));
      expect(affinity()).toBe("standard");
      const upgrade = workshop.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")!;
      expect(upgrade.value).toBe("25");
      upgrade.focus();
      upgrade.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true }));
      links("standard", 25);
      await vi.waitFor(() => links("standard", 0));
      window.dispatchEvent(new PopStateEvent("popstate", { state: history.state }));
      await vi.dynamicImportSettled();
      expect(root.querySelector(".weapon-upgrade-selector input")).toBe(upgrade);
      expect(api.entryDetail).toHaveBeenCalledTimes(3);
      expect(mount).toHaveBeenCalledTimes(1);
      root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
      await vi.dynamicImportSettled();
      expect(affinity()).toBe("standard");
      expect(root.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")?.value).toBe("0");
      expect(api.entryDetail).toHaveBeenCalledTimes(3);
      root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
      await vi.dynamicImportSettled();
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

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
      expect(root.querySelector(".state-panel h2")?.textContent).toBe("资料库不可用");
      expect(root.textContent).toContain("请选择其他资料库。");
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
    const base = { offset: 0, limit: 30, facets: { types: [{ value: "weapon", count: 406 }] } };
    const weapon = { id: "er:weapon:1", name: "测试武器", type: "weapon", dlc: 0 };
    const spell = { id: "er:spell:2", name: "测试魔法", type: "spell", dlc: 0 };
    api.catalog = vi.fn().mockResolvedValueOnce({ ...base, total: 4553, items: [spell, weapon] })
      .mockResolvedValue({ ...base, total: 406, items: [weapon] });
    const dispose = createApp(root, { api });
    const catalog = () => root.querySelector(".search-results")!;
    await vi.waitFor(() => expect(catalog().textContent).toContain(spell.name));
    expect(catalog().querySelector("h2")?.textContent).toBe("词条");
    expect(catalog().querySelector(".catalog-page-status")?.textContent).toBe("第 1 页，共 152 页");
    expect(root.querySelector(".explorer-controls")).toBeNull();
    expect(root.querySelectorAll("form")).toHaveLength(1);
    const input = root.querySelector<HTMLInputElement>('[name=category][value=weapons]')!;
    input.click();
    root.querySelector("form")!.dispatchEvent(new Event("submit", { cancelable: true }));
    await vi.waitFor(() => expect(catalog().querySelector(".catalog-page-status")?.textContent).toBe("第 1 页，共 14 页"));
    expect(catalog().textContent).toContain(weapon.name);
    expect(catalog().textContent).not.toContain(spell.name);
    expect(catalog().querySelector("h2")?.textContent).toBe("词条");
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
    const consent = root.querySelector<HTMLInputElement>(".settings-consent input")!;
    expect(consent.checked).toBe(false);
    consent.click();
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
    [...root.querySelectorAll("button")].find((button) => button.textContent === "清除本次密钥")!.click();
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

  it.each([
    ["production", false, "live", 0],
    ["production", false, "fixture", 4],
    ["development", true, "live", 4],
    ["test", false, "live", 4],
  ] as const)("keeps search available and scopes state examples to %s / DEV=%s / API=%s", (mode, dev, apiMode, count) => {
    vi.stubEnv("MODE", mode);
    vi.stubEnv("DEV", dev);
    vi.stubEnv("VITE_API_MODE", apiMode);
    history.replaceState(null, "", "/ui/#/search?view=search&fixture=states");
    const root = document.createElement("div");
    document.body.append(root);
    let dispose: (() => void) | undefined;
    try {
      dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
      expect(root.querySelector('form[role="search"]')).not.toBeNull();
      expect(root.querySelectorAll(".state-grid [data-state]")).toHaveLength(count);
    } finally {
      dispose?.();
      vi.unstubAllEnvs();
    }
  });

  it.each([
    ["zh", "无法打开这个链接", "链接可能已过期，或页面尚未发布。", "返回检索"],
    ["en", "Could not open this link", "This link may be outdated or unavailable.", "Back to Search"],
  ])("renders an explicit unknown-route state in %s", (locale, title, message, label) => {
    history.replaceState(null, "", `/ui/?lang=${locale}#/not-a-page`);
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api: new ApiClient({ mode: "fixture" }) });
    try {
      const panel = root.querySelector("[data-state=error]");
      expect(panel?.querySelector("h2")?.textContent).toBe(title);
      expect(panel?.querySelector("p")?.textContent).toBe(message);
      expect(panel?.querySelector('a[href="#/search"]')?.textContent).toBe(label);
    } finally {
      dispose();
      history.replaceState(null, "", "/ui/#/search");
    }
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
    window.history.replaceState({ p10Navigation: 21 }, "", "#/integrations?settings=1&from=bookmark");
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
      expect(location.hash).toContain("settings=1");
      const retry = root.querySelector<HTMLButtonElement>('.content-panel [data-state=error] button')!;
      read.mockRestore();
      const resumed = vi.spyOn(api, "diagnostics");
      retry.click();
      await vi.waitFor(() => expect(resumed).toHaveBeenCalledOnce());
      await vi.waitFor(() => expect(root.querySelector("textarea")).not.toBeNull());
      expect(root.querySelector(".content-panel [data-state=error]")).toBeNull();
      expect(location.hash).toBe("#/integrations?from=bookmark");
      expect(history.state.p10Navigation).toBe(21);
      expect(root.querySelector('[role="dialog"]')).not.toBeNull();
      root.querySelector<HTMLButtonElement>(".settings-drawer__header button")!.click();
      window.dispatchEvent(new PopStateEvent("popstate"));
      expect(root.querySelector('[role="dialog"]')).toBeNull();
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
    const read = vi.spyOn(api, "entryDetail");
    const root = document.createElement("div");
    document.body.append(root);
    const dispose = createApp(root, { api });
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("暗月大剑"));
    const langToggle = root.querySelector<HTMLButtonElement>(".lang-toggle")!;
    expect(langToggle.querySelector(".lang-toggle__opt--active")?.textContent).toBe("中");
    langToggle.focus();
    langToggle.click();
    expect(window.location.search).toContain("lang=en");
    expect(document.documentElement.lang).toBe("en");
    expect(root.querySelector(".lang-toggle__opt--active")?.textContent).toBe("EN");
    expect(root.querySelector(".brand")?.textContent).toContain("Lands Between");
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("Dark Moon Greatsword"));
    expect(document.activeElement).toBe(root.querySelector(".lang-toggle"));
    expect(root.querySelector(".entry-name-en")).toBeNull();
    // Reset back to Chinese so later tests start cleanly.
    root.querySelector<HTMLButtonElement>(".lang-toggle")!.click();
    expect(document.documentElement.lang).toBe("zh-CN");
    await vi.waitFor(() => expect(root.querySelector(".entry-heading h1")?.textContent).toBe("暗月大剑"));
    expect(document.activeElement).toBe(root.querySelector(".lang-toggle"));
    expect(read).toHaveBeenCalledOnce();
    dispose();
    window.history.replaceState(null, "", "#/search");
  });
});

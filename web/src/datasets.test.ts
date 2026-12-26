import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./api/client";
import { createApp } from "./app";
import { datasetDisplayLabel, setLocale } from "./i18n";
import { fixtureDiagnostics, fixtureEntryDetail, fixtureHealth } from "./api/fixtures";
import { SavedLibrary } from "./saved";

const response = (body: unknown) => new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

describe("dataset boundaries", () => {
  it("keeps the fresh shell cache after late failures during an A-B-A switch", async () => {
    history.replaceState(null, "", "/ui/#/saved");
    const api = new ApiClient({ mode: "fixture" });
    let failOldDiagnostics!: () => void;
    let failOldHealth!: () => void;
    const diagnostics = vi.spyOn(api, "diagnostics").mockResolvedValue(fixtureDiagnostics)
      .mockImplementationOnce(() => new Promise((_, reject) => { failOldDiagnostics = () => reject(new Error("cancelled")); }));
    const health = vi.spyOn(api, "health").mockResolvedValue(fixtureHealth)
      .mockImplementationOnce(() => new Promise((_, reject) => { failOldHealth = () => reject(new Error("cancelled")); }));
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    const visit = (url: string): void => {
      history.pushState(null, "", url);
      window.dispatchEvent(new PopStateEvent("popstate"));
    };
    try {
      visit("/ui/?dataset=convergence#/saved");
      visit("/ui/#/saved");
      failOldDiagnostics();
      failOldHealth();
      await Promise.resolve();
      visit("/ui/#/saved?refresh=1");
      expect(diagnostics).toHaveBeenCalledTimes(3);
      expect(health).toHaveBeenCalledTimes(3);
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("cancels registry discovery when disposing the app", async () => {
    history.replaceState(null, "", "/ui/#/saved");
    const api = new ApiClient({ mode: "fixture" });
    const registry = vi.spyOn(api, "datasets").mockReturnValue(new Promise(() => {}));
    const dispose = createApp(document.createElement("div"), { api });
    await Promise.resolve();
    dispose();
    expect(registry.mock.calls[0]?.[0]?.aborted).toBe(true);
  });

  it("does not reattribute a search reference on a feedback dataset switch", async () => {
    history.replaceState(null, "", "/ui/?lang=zh&other=private#/feedback?search=%23%2Fsearch%3Fq%3Dtest");
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "游戏原版", available: true }, { id: "convergence", label: "法魂 Mod", available: true },
    ] });
    const diagnostics = vi.spyOn(api, "diagnostics").mockResolvedValue({
      ...fixtureDiagnostics, capabilities: { ...fixtureDiagnostics.capabilities, site_feedback: true },
    });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    const reference = () => root.querySelector<HTMLTextAreaElement>("[name=feedback-urls]")?.value;
    try {
      await vi.waitFor(() => expect(reference()).toContain("#/search?q=test"));
      const select = root.querySelector<HTMLSelectElement>(".dataset-selector select")!;
      const first = reference()!;
      select.value = "convergence";
      select.dispatchEvent(new Event("change"));
      await vi.waitFor(() => expect(reference()).toBe(""));
      expect(location.hash).toBe("#/feedback");
      expect(first).not.toContain("other=private");
      expect(diagnostics).toHaveBeenCalledTimes(2);
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it.each(["integrations", "feedback", "entry/er%3Aweapon%3Adark-moon-greatsword"])(
    "shares one diagnostics request between the shell and %s", async route => {
      history.replaceState(null, "", "/ui/#/" + route);
      const api = new ApiClient({ mode: "fixture" });
      const diagnostics = vi.spyOn(api, "diagnostics").mockResolvedValue({
        ...fixtureDiagnostics, capabilities: { ...fixtureDiagnostics.capabilities, site_feedback: true, entry_feedback: true },
      });
      const root = document.createElement("div"); document.body.append(root);
      const dispose = createApp(root, { api });
      try {
        const entry = route.startsWith("entry/");
        if (entry) await vi.dynamicImportSettled();
        const selector = entry ? ".content-panel .entry-feedback form" : ".content-panel form";
        await vi.waitFor(() => expect(root.querySelector(selector)).not.toBeNull());
        expect(diagnostics).toHaveBeenCalledTimes(1);
      } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
    },
  );

  it("shares the initial search diagnostics but rechecks on refresh and return", async () => {
    history.replaceState(null, "", "/ui/#/search?q=blade");
    const api = new ApiClient({ mode: "fixture" });
    const diagnostics = vi.spyOn(api, "diagnostics").mockResolvedValue(fixtureDiagnostics);
    const search = vi.spyOn(api, "search");
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    const ready = () => expect(root.querySelector(".search-results .result-link")).not.toBeNull();
    try {
      await vi.waitFor(ready);
      expect(diagnostics).toHaveBeenCalledTimes(1);
      root.querySelector<HTMLButtonElement>("[data-action=refresh-search]")!.click();
      await vi.waitFor(() => expect(search).toHaveBeenCalledTimes(2));
      expect(diagnostics).toHaveBeenCalledTimes(2);
      diagnostics.mockResolvedValue({ ...fixtureDiagnostics, build_id: "next-release" });
      for (const hash of ["#/saved", "#/search?q=blade"]) {
        history.pushState(null, "", "/ui/" + hash);
        window.dispatchEvent(new PopStateEvent("popstate"));
      }
      await vi.waitFor(ready);
      expect(diagnostics).toHaveBeenCalledTimes(3);
      expect(search).toHaveBeenCalledTimes(3);
    } finally { dispose(); root.remove(); history.replaceState(null, "", "/ui/#/search"); }
  });

  it("binds saved and feedback actions to the selected spirit upgrade inside equipment", async () => {
    history.replaceState(null, "", "/ui/?dataset=convergence#/entry/er%3Agoods%3A100");
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "diagnostics").mockResolvedValue({
      ...fixtureDiagnostics, capabilities: { ...fixtureDiagnostics.capabilities, entry_feedback: true },
    });
    const report = vi.spyOn(api, "entryFeedback").mockResolvedValue({ receipt_id: "r", status: "submitted" });
    vi.spyOn(api, "entryDetail").mockImplementation(async id => {
      const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
      const level = id.endsWith("110") ? 10 : 0;
      detail.entry.entity_id = id;
      detail.entry.detail_kind = "spirit_ash";
      detail.entry.name_zh = "测试骨灰+" + level;
      detail.sections = [{ ...detail.sections[0]!, kind: "equipment",
        data: { equipment_type: "spirit_ash", stats: [{ fp_cost: 7, upgrade_level: level }] } }];
      detail.reinforcement = { canonical_entity_id: "er:goods:100", selected_level: level, source_refs: [],
        variants: [{ entity_id: "er:goods:100", upgrade_level: 0 }, { entity_id: "er:goods:110", upgrade_level: 10 }] };
      return detail as never;
    });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      const selector = '.detail-section .reinforcement-selector select';
      await vi.waitFor(() => expect(root.querySelector(selector)).not.toBeNull());
      const select = root.querySelector<HTMLSelectElement>(selector)!;
      select.value = "er:goods:110"; select.dispatchEvent(new Event("change"));
      await vi.waitFor(() => expect(location.hash).toContain("110"));
      await vi.waitFor(() => expect(root.querySelector(".entry-feedback form")).not.toBeNull());
      root.querySelector<HTMLButtonElement>(".entry-actions .save-toggle")!.click();
      root.querySelector<HTMLTextAreaElement>(".entry-feedback textarea")!.value = "请核对强化等级";
      root.querySelector(".entry-feedback form")!.dispatchEvent(new Event("submit", { cancelable: true }));
      expect(report.mock.calls[0]?.[0].entity_id).toBe("er:goods:110");
      expect(new SavedLibrary().list("convergence").map(item => item.id)).toEqual(["er:goods:110"]);
      expect(root.querySelector(".entry-heading h1")?.textContent).toContain("+10");
    } finally {
      dispose(); root.remove(); localStorage.clear(); history.replaceState(null, "", "/ui/#/search");
    }
  });

  it("uses the registered English label for a third dataset", () => {
    setLocale("en", false);
    try {
      expect(datasetDisplayLabel("sample", "样例", "Sample")).toBe("Sample");
      expect(datasetDisplayLabel("sample", "样例")).toBe("sample");
    } finally { setLocale("zh", false); }
    expect(datasetDisplayLabel("sample", "样例", "Sample")).toBe("样例");
  });
  it("reloads the detail when reinforcement navigation selects another concrete entity", async () => {
    window.history.replaceState(null, "", "/ui/?dataset=convergence#/entry/er%3Agoods%3A100");
    const api = new ApiClient({ mode: "fixture" });
    const load = vi.spyOn(api, "entryDetail").mockImplementation(async (id) => {
      const detail = structuredClone(fixtureEntryDetail("er:weapon:dark-moon-greatsword")!);
      detail.entry.entity_id = id; detail.entry.detail_kind = "spirit_ash";
      detail.reinforcement = { canonical_entity_id: "er:goods:100", selected_level: id.endsWith("110") ? 10 : 0,
        variants: Array.from({length:11}, (_,level) => ({entity_id:`er:goods:${100+level}`,upgrade_level:level})), source_refs:[] };
      return detail as never;
    });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, {api});
    try {
      await vi.waitFor(() => expect(root.querySelector(".reinforcement-selector select")).not.toBeNull());
      const select = root.querySelector<HTMLSelectElement>(".reinforcement-selector select")!;
      select.value = "er:goods:110"; select.dispatchEvent(new Event("change"));
      await vi.waitFor(() => expect(root.querySelector<HTMLSelectElement>(".reinforcement-selector select")?.value).toBe("er:goods:110"));
      expect(load.mock.calls.map(call => call[0])).toEqual(["er:goods:100", "er:goods:110"]);
      expect(window.location.search).toBe("?dataset=convergence");
      expect(window.location.hash).toContain("110");
    } finally { dispose(); root.remove(); window.history.replaceState(null,"","/ui/#/search"); }
  });

  it("scopes every request while keeping discovery on the root API", async () => {
    const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => response({ status: "ready" }));
    const api = new ApiClient({ fetcher });
    api.setDataset("convergence");
    await api.health(); await api.answer({ query: "晨星剑" }); await api.datasets();
    expect(fetcher.mock.calls.map(call => call[0])).toEqual([
      "/datasets/convergence/v1/health", "/datasets/convergence/v1/answer", "/v1/datasets?include_unavailable=true",
    ]);
    expect(api.healthUrl).toBe("/datasets/convergence/v1/health");
    expect(() => api.setDataset("../eldenring")).toThrow();
  });

  it("aborts old dataset requests before selecting another dataset", async () => {
    const fetcher = vi.fn<typeof fetch>((_url, options) => new Promise((_resolve, reject) => {
      options?.signal?.addEventListener("abort", () => reject(new DOMException("cancelled", "AbortError")), { once: true });
    }));
    const api = new ApiClient({ fetcher });
    const pending = api.health();
    const assertion = expect(pending).rejects.toThrow("请求已取消");
    api.setDataset("convergence");
    await assertion;
  });

  it("updates the URL, clears incompatible scope, and restores dataset through browser history", async () => {
    window.history.replaceState(null, "", "/ui/#/search");
    const api = new ApiClient({ mode: "fixture" });
    vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets: [
      { id: "eldenring", label: "艾尔登法环", available: true }, { id: "convergence", label: "法魂", available: true },
    ] });
    const root = document.createElement("div"); document.body.append(root);
    const dispose = createApp(root, { api });
    try {
      await vi.waitFor(() => expect(root.querySelector("[aria-label='选择资料集']")).not.toBeNull());
      const select = root.querySelector<HTMLSelectElement>("[aria-label='选择资料集']")!;
      select.value = "convergence"; select.dispatchEvent(new Event("change", { bubbles: true }));
      expect(api.datasetId).toBe("convergence");
      expect(window.location.search).toBe("?dataset=convergence");
      expect(root.querySelector("[name=content_scope]")).toBeNull();
      expect(root.textContent).not.toContain("整合包全部内容");
      const search = root.querySelector<HTMLInputElement>("[name=query]")!;
      expect(search.placeholder).toBe("名称或描述，例如：月、腐败、恢复专注值");
      expect(root.querySelector(`#${search.getAttribute("aria-describedby")}`)?.textContent).toContain("留空浏览所选范围");
      window.history.back();
      await vi.waitFor(() => expect(api.datasetId).toBe("eldenring"));
      expect(window.location.search).toBe("");
    } finally { dispose(); root.remove(); window.history.replaceState(null, "", "/ui/#/search"); }
  });
});

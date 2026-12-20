import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./api/client";
import { createApp } from "./app";
import { datasetDisplayLabel, setLocale } from "./i18n";
import { fixtureEntryDetail } from "./api/fixtures";

const response = (body: unknown) => new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

describe("dataset boundaries", () => {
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
      "/datasets/convergence/v1/health", "/datasets/convergence/v1/answer", "/v1/datasets",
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

import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DatasetChoice, DatasetComparisonField, DatasetComparisonResponse, WeaponDetailData } from "../api/types";
import { createApp } from "../app";
import { setLocale } from "../i18n";

const id = "er:weapon:dark-moon-greatsword";
const detail = "#/entry/er%3Aweapon%3Adark-moon-greatsword";
const path = "#/dataset-comparisons/er%3Aweapon%3Adark-moon-greatsword";
const choices: DatasetChoice[] = [
  { id: "eldenring", label: "游戏原版", available: true, capabilities: { dataset_comparison: true },
    release: { game: "eldenring", dataset: "eldenring", release: "base-1" } },
  { id: "convergence", label: "法魂", available: true, capabilities: { dataset_comparison: true },
    release: { game: "eldenring", dataset: "convergence", release: "mod-2" } },
  { id: "the-hollow-throne", label: "重回巅峰", available: true, capabilities: { dataset_comparison: true },
    release: { game: "eldenring", dataset: "the-hollow-throne", release: "tht-3" } },
];
const original = {
  dataset_id: "eldenring", release: "base-1", entity_id: id, name: "暗月大剑", name_en: "Dark Moon Greatsword",
};
const target = {
  dataset_id: "convergence", release: "mod-2", entity_id: "er:weapon:2", name: "月华剑", name_en: "Moon Sword",
};
const field: DatasetComparisonField = {
  slot: { field: "weight", form: "base", affinity: "standard", level: 0, context: "shared", unit: "weight", route: null },
  comparison: "modified", original_state: "known", target_state: "known", original_value: 0, target_value: 3.5,
};
const payload: DatasetComparisonResponse = {
  dataset_id: "eldenring", entity_id: id,
  items: [
    { original, target, status: "matched", fields: [
      field,
      { ...field, slot: { ...field.slot, field: "requirements.strength", unit: "attribute_points" },
        comparison: "uncompared", original_value: 12, target_state: null, target_value: null },
    ] },
    { original, status: "removed", fields: [],
      target: { dataset_id: "the-hollow-throne", release: "tht-3", entity_id: null, name: null, name_en: null } },
  ],
};

let dispose: (() => void) | undefined;
function start(url = path, datasets = choices, api = new ApiClient({ mode: "fixture" })) {
  window.history.replaceState(null, "", "/ui/" + url);
  vi.spyOn(api, "datasets").mockResolvedValue({ default: "eldenring", datasets });
  const load = vi.spyOn(api, "datasetComparisons").mockResolvedValue(payload);
  const root = document.createElement("div");
  document.body.append(root);
  dispose = createApp(root, { api });
  return { root, api, load };
}

afterEach(() => {
  dispose?.();
  window.history.replaceState(null, "", "/ui/");
  setLocale("zh", false);
  vi.unstubAllGlobals();
});

describe("cross-dataset comparison", () => {
  it.each([
    { affinity: "cold", level: 3, expected: "?upgrade=3&affinity=cold" },
    { affinity: "standard", level: 10, expected: "?upgrade=10&affinity=standard" },
    { affinity: "standard", level: 0, expected: "?upgrade=0&affinity=standard" },
  ])("links from the canonical detail using confirmed $affinity +$level without prefetching a comparison", async ({
    affinity, level, expected,
  }) => {
    const api = new ApiClient({ mode: "fixture" });
    const response = structuredClone(fixtureEntryDetail(id));
    const stats = response.sections.find(section => section.kind === "weapon")!.data!.stats as WeaponDetailData["stats"];
    Object.assign(stats[0]!, { affinity, upgrade_level: level });
    const read = vi.spyOn(api, "entryDetail").mockResolvedValue(response);
    const { root, load } = start(detail + "?upgrade=3&affinity=cold&unrelated=1", choices, api);
    await vi.dynamicImportSettled();
    await vi.waitFor(() => expect(root.querySelector(".dataset-comparison-link")).not.toBeNull());
    expect(read.mock.calls[0]?.[0]).toBe(id);
    expect(read.mock.calls[0]?.[1]?.toString()).toBe("upgrade_level=3&affinity=cold");
    const link = root.querySelector<HTMLAnchorElement>(".dataset-comparison-link")!;
    expect(link.hash).toBe(path + expected);
    expect(root.querySelector(".compare-toggle")).not.toBeNull();
    expect(load).not.toHaveBeenCalled();
  });

  it("hides the entry link when comparisons are not available", async () => {
    const { root, load } = start(detail, [{ id: "eldenring", label: "原版", available: true }]);
    await vi.waitFor(() => expect(root.querySelector(".entry-heading")).not.toBeNull());
    expect(root.querySelector(".dataset-comparison-link")).toBeNull();
    expect(load).not.toHaveBeenCalled();
  });

  it("renders reviewed links, distinct missing values and zero, but never a removed link", async () => {
    const { root, load } = start(path + "?upgrade=3&affinity=cold");
    await vi.waitFor(() => expect(root.querySelectorAll("main table")).toHaveLength(2));
    expect(load).toHaveBeenCalledTimes(1);
    expect(load).toHaveBeenCalledWith(id, expect.any(AbortSignal));
    const links = [...root.querySelectorAll<HTMLAnchorElement>("main a")].map(link => link.href);
    expect(links.some(href => href.endsWith(detail + "?upgrade=3&affinity=cold"))).toBe(true);
    expect(links.some(href => href.endsWith("?dataset=convergence#/entry/er%3Aweapon%3A2"))).toBe(true);
    expect(links.some(href => href.includes("dataset=the-hollow-throne"))).toBe(false);
    expect(root.textContent).toContain("已移除");
    expect(root.textContent).toContain("力气需求");
    expect(root.textContent).toContain("未收录");
    expect(root.textContent).toContain("tht-3");
    expect(root.textContent).toContain("较原版 +3.5");
    expect(root.querySelector("tr[data-comparison=uncompared]")?.textContent).not.toContain("较原版");
    const hash = root.querySelector<HTMLAnchorElement>(".version-pair__link")!.hash;
    const query = new URLSearchParams(hash.split("?")[1]);
    expect(query.get("l_upgrade")).toBe("3");
    expect(query.get("l_affinity")).toBe("cold");
    expect(query.has("r_upgrade")).toBe(false);
    expect(query.has("r_affinity")).toBe(false);
    expect([...root.querySelectorAll("tbody td")].map(cell => cell.textContent)).toEqual(
      expect.arrayContaining(["0", "3.5", "12"]),
    );
  });

  it("keeps only the originating Mod configuration and excludes unverified differences", async () => {
    const suffix = "?context=shared&upgrade=0&affinity=heavy";
    const { root, load } = start("?dataset=convergence&lang=en#/dataset-comparisons/er%3Aweapon%3A2" + suffix);
    load.mockResolvedValue({ dataset_id: target.dataset_id, entity_id: target.entity_id, items: [
      { original, target, status: "matched", fields: [
        field, { ...field, original_state: "unknown" },
        { ...field, slot: { ...field.slot, unit: "unknown" } },
        { ...field, comparison: "uncompared" },
      ] },
    ] });
    await vi.waitFor(() => expect(root.querySelector(".version-pair__link")).not.toBeNull());
    const sources = [...root.querySelectorAll<HTMLAnchorElement>("thead a")];
    expect(sources[0]!.hash).toBe(detail);
    expect(sources[1]!.hash).toBe("#/entry/er%3Aweapon%3A2" + suffix);
    const link = root.querySelector<HTMLAnchorElement>(".version-pair__link")!;
    const query = new URLSearchParams(link.hash.split("?")[1]);
    expect(Object.fromEntries(query)).toEqual({
      l_ds: "eldenring", l: id, r_ds: "convergence", r: target.entity_id, r_context: "shared", r_upgrade: "0", r_affinity: "heavy",
    });
    const notes = [...root.querySelectorAll("tbody th small")].map(cell => cell.textContent);
    expect(notes.filter(note => note?.includes("vs. base"))).toEqual(["Changed · vs. base +3.5"]);
    expect(root.textContent).toContain("Unknown");
  });

  it("keeps the original on the left from a Mod and shares a clean English link", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const { root, load } = start("?dataset=convergence&lang=en&other=hidden#/dataset-comparisons/er%3Aweapon%3A2");
    load.mockResolvedValue({ dataset_id: target.dataset_id, entity_id: target.entity_id,
      items: [{ original, target, status: "matched", fields: [field] }] });
    await vi.waitFor(() => expect(root.querySelector("main table")).not.toBeNull());
    const sources = [...root.querySelectorAll<HTMLAnchorElement>("thead a")];
    expect(sources.map(link => link.textContent)).toEqual(["Dark Moon Greatsword", "Moon Sword"]);
    expect(sources[0]!.href).toContain("/ui/?lang=en" + detail);
    expect(sources[1]!.href).toContain("/ui/?dataset=convergence&lang=en#/entry/er%3Aweapon%3A2");
    expect(root.textContent).toContain("Weight");
    root.querySelector<HTMLButtonElement>('main [data-action="copy-url"]')!.click();
    await vi.waitFor(() => expect(root.textContent).toContain("Link copied"));
    expect(writeText).toHaveBeenCalledWith(window.location.origin + "/ui/?dataset=convergence&lang=en#/dataset-comparisons/er%3Aweapon%3A2");
  });

  it("opens the confirmed ID pair and filters changed fields without hiding a removed target", async () => {
    const { root } = start();
    await vi.waitFor(() => expect(root.querySelectorAll(".version-pair__link")).toHaveLength(1));
    const link = root.querySelector<HTMLAnchorElement>(".version-pair__link")!;
    const query = new URLSearchParams(link.hash.split("?")[1]);
    expect(query.get("l_ds")).toBe(original.dataset_id);
    expect(query.get("l")).toBe(original.entity_id);
    expect(query.get("r_ds")).toBe(target.dataset_id);
    expect(query.get("r")).toBe(target.entity_id);
    const toggle = root.querySelector<HTMLButtonElement>(".version-pair__actions button")!;
    toggle.click();
    expect(root.querySelectorAll("tr[data-comparison]:not([hidden])")).toHaveLength(1);
    expect(root.querySelector('tr[data-comparison="modified"]')?.hasAttribute("hidden")).toBe(false);
    expect(root.querySelector('td[colspan="3"]')?.textContent).toContain("移除了该词条");
    toggle.click();
    expect(root.querySelectorAll("tr[data-comparison]:not([hidden])")).toHaveLength(2);
  });

  it("explains a disabled deep link without calling the endpoint", async () => {
    const { root, load } = start(path, [{ id: "eldenring", label: "原版", available: true }]);
    await vi.waitFor(() => expect(root.textContent).toContain("跨库对照未启用"));
    expect(load).not.toHaveBeenCalled();
  });

  it("does not interpret missing comparisons as removals", async () => {
    const { root, load } = start();
    load.mockResolvedValue({ ...payload, items: [] });
    await vi.waitFor(() => expect(root.textContent).toContain("暂无已核验的对应词条"));
    expect(root.textContent).not.toContain("已移除");
  });

  it("keeps entry links when no fields are reviewed without implying equality", async () => {
    const { root, load } = start();
    load.mockResolvedValue({ ...payload, items: [{ original, target, status: "matched", fields: [] }] });
    await vi.waitFor(() => expect(root.textContent).toContain("暂无可对照的字段"));
    expect(root.querySelectorAll("thead a")).toHaveLength(2);
    expect(root.textContent).not.toContain("相同");
  });

  it("retains distinct targets in a single Mod, accepts false and hides values from unknown states", async () => {
    const { root, load } = start();
    const alt = { ...target, name: "另一形态", entity_id: "er:weapon:3" };
    load.mockResolvedValue({ ...payload, items: [target, alt].map(entry => ({
      original, target: entry, status: "matched", fields: [
        { ...field, original_value: false, target_state: "unknown", target_value: "hidden" },
        { ...field, original_state: "absent", original_value: null, target_state: "na", target_value: null },
      ],
    })) });
    await vi.waitFor(() => expect(root.querySelectorAll("main table")).toHaveLength(2));
    expect(root.textContent).toContain("另一形态");
    expect(root.textContent).not.toContain("hidden");
    expect([...root.querySelectorAll("tbody td")].map(cell => cell.textContent)).toEqual(
      expect.arrayContaining(["否", "未知", "无此项", "不适用"]),
    );
  });

  it.each([404, 503])("distinguishes HTTP %i and retries a temporary failure", async status => {
    const { root, load } = start();
    load.mockRejectedValueOnce(new ApiClientError("sensitive details", "http", status));
    await vi.waitFor(() => expect(root.textContent).toContain(status === 404 ? "未找到词条" : "跨库对照暂不可用"));
    expect(root.textContent).not.toContain("sensitive details");
    if (status === 503) {
      root.querySelector<HTMLButtonElement>("main .state-panel button")!.click();
      await vi.waitFor(() => expect(root.querySelector("main table")).not.toBeNull());
      expect(load).toHaveBeenCalledTimes(2);
    }
  });

  it.each([
    { ...payload, dataset_id: target.dataset_id },
    { ...payload, entity_id: "another" },
    { ...payload, items: [{ original: { ...original, entity_id: "another" }, target, status: "matched" as const, fields: [] }] },
    { ...payload, items: [{ original, target: { ...target, dataset_id: "withdrawn" }, status: "matched" as const, fields: [] }] },
    { ...payload, items: [{ original, target: { ...target, release: "old" }, status: "matched" as const, fields: [] }] },
  ])("rejects a mismatched or withdrawn comparison", async result => {
    const { root, load } = start();
    load.mockResolvedValue(result);
    await vi.waitFor(() => expect(root.textContent).toContain("对照资料不匹配"));
    expect(root.textContent).not.toContain("月华剑");
  });

  it("aborts the active comparison on switching and never looks up a foreign same-ID entry", async () => {
    const { root, api, load } = start();
    let resolve!: (data: DatasetComparisonResponse) => void;
    load.mockImplementation(() => new Promise(done => { resolve = done; }));
    await vi.waitFor(() => expect(load).toHaveBeenCalledTimes(1));
    const signal = load.mock.calls[0]![1]!;
    const select = root.querySelector<HTMLSelectElement>('[aria-label="选择资料集"]')!;
    select.value = "convergence";
    select.dispatchEvent(new Event("change"));
    expect(signal.aborted).toBe(true);
    expect(api.datasetId).toBe("convergence");
    expect(window.location.hash).toMatch(/^#\/search/);
    resolve(payload);
    await vi.waitFor(() => expect(root.querySelector("main form")).not.toBeNull());
    expect(load).toHaveBeenCalledTimes(1);
    expect(root.textContent).not.toContain("月华剑");
  });
});

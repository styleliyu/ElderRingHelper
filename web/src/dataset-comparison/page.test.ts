import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient, ApiClientError } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import "../entry-detail/page";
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

const fullFields: DatasetComparisonField[] = [
  ...payload.items[0]!.fields,
  { ...field, slot: { ...field.slot, field: "requirements.dexterity", unit: "attribute_points" },
    comparison: "equal", original_value: 12, target_value: 12 },
  { ...field, slot: { ...field.slot, field: "requirements.intelligence", unit: "attribute_points" },
    comparison: "inherited", original_value: 20, target_value: 20 },
  { ...field, slot: { ...field.slot, field: "stamina_cost", unit: "stamina" },
    original_state: "absent", original_value: null, target_value: 6 },
  { ...field, slot: { ...field.slot, field: "fp_cost", unit: "fp" },
    comparison: "uncompared", target_state: "unknown", target_value: "hidden" },
];

function filter(input: HTMLInputElement, text: string) {
  input.value = text;
  input.dispatchEvent(new Event("input"));
}

function visibleFields(pair: Element) {
  return [...pair.querySelectorAll("tbody tr:not([hidden]) th")].map(cell => cell.firstChild?.textContent);
}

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
    expect(root.querySelectorAll("main thead")[1]?.querySelector("small")?.textContent).toBe("v3");
    expect(root.textContent).not.toContain("tht-3");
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
    expect(root.querySelector(".version-pair input")).toBeNull();
    expect(root.querySelectorAll(".version-pair__actions button")).toHaveLength(1);
    const toggle = root.querySelector<HTMLButtonElement>(".version-pair__actions button")!;
    expect(toggle.textContent).toBe("只看改动");
    toggle.click();
    expect(root.querySelectorAll("tr[data-comparison]:not([hidden])")).toHaveLength(1);
    expect(root.querySelector('tr[data-comparison="modified"]')?.hasAttribute("hidden")).toBe(false);
    expect(root.querySelector('td[colspan="3"]')?.textContent).toContain("移除了该词条");
    toggle.click();
    expect(root.querySelectorAll("tr[data-comparison]:not([hidden])")).toHaveLength(2);
  });

  it("filters reviewed fields and pending rows separately and clears an empty search in place", async () => {
    const { root, load } = start(path + "?upgrade=3&affinity=cold");
    load.mockResolvedValue({ ...payload, items: [
      { original, target, status: "matched", fields: fullFields }, payload.items[1]!,
    ] });
    await vi.waitFor(() => expect(root.querySelectorAll(".version-pair")).toHaveLength(2));
    const pair = root.querySelector(".version-pair")!;
    const input = pair.querySelector<HTMLInputElement>('input[type="search"]')!;
    expect(input.getAttribute("aria-label")).toContain("月华剑 · 搜索对照项目或强化等级");
    const controls = [...pair.querySelectorAll<HTMLButtonElement>("button")];
    const changed = controls.find(control => control.textContent === "只看改动")!;
    const pending = controls.find(control => control.textContent === "只看未比对")!;
    const reset = controls.find(control => control.textContent === "清除筛选")!;
    expect(reset.hidden).toBe(true);
    const link = pair.querySelector<HTMLAnchorElement>(".version-pair__link")!.href;
    changed.click();
    expect(visibleFields(pair)).toEqual(["重量", "精力消耗"]);
    expect(changed.getAttribute("aria-pressed")).toBe("true");
    pending.click();
    expect(changed.getAttribute("aria-pressed")).toBe("false");
    expect(pending.getAttribute("aria-pressed")).toBe("true");
    expect(visibleFields(pair)).toEqual(["力气需求（点）", "专注消耗"]);
    filter(input, "  力气  普通＋０ ");
    expect(visibleFields(pair)).toEqual(["力气需求（点）"]);
    filter(input, "hidden");
    expect(visibleFields(pair)).toEqual([]);
    expect(pair.textContent).not.toContain("hidden");
    filter(input, "重量");
    expect(pair.querySelector('[role="status"]')?.textContent).toContain("没有匹配");
    expect(reset.hidden).toBe(false);
    expect(root.querySelector("td[colspan]")?.textContent).toContain("移除了该词条");
    reset.click();
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("");
    expect(reset.hidden).toBe(true);
    expect(pair.querySelector('[role="status"]')?.textContent).toBe("");
    expect(pair.querySelector('[aria-pressed="true"]')).toBeNull();
    expect(visibleFields(pair)).toHaveLength(fullFields.length);
    changed.click();
    filter(input, "重量");
    input.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    expect(document.activeElement).toBe(input);
    expect(input.value).toBe("");
    expect(visibleFields(pair)).toHaveLength(fullFields.length);
    expect(pair.querySelector<HTMLAnchorElement>(".version-pair__link")!.href).toBe(link);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("matches exact supplied levels without matching deltas or changing a same-name pair", async () => {
    const { root, load } = start();
    const fields: DatasetComparisonField[] = [0, 1, 2, 10, 11, 12].map(level => ({
      ...field, slot: { ...field.slot, affinity: "cold", level }, target_value: 1,
    }));
    load.mockResolvedValue({ ...payload, items: [target, { ...target, entity_id: "er:weapon:3" }].map(entry => ({
      original, target: entry, status: "matched", fields,
    })) });
    await vi.waitFor(() => expect(root.querySelectorAll(".version-pair")).toHaveLength(2));
    const [one, two] = root.querySelectorAll(".version-pair");
    const input = one!.querySelector<HTMLInputElement>("input")!;
    filter(input, "重量 寒冷+1");
    expect(visibleFields(one!)).toEqual(["重量"]);
    expect(one!.querySelector("tbody tr:not([hidden]) th")?.textContent).toContain("寒冷 · +1 ·");
    expect(visibleFields(two!)).toHaveLength(fields.length);
    expect(one!.querySelector("[aria-pressed]")).toBeNull();
    filter(input, "+3");
    expect(visibleFields(one!)).toEqual([]);
    filter(input, "");
    expect(visibleFields(one!)).toHaveLength(fields.length);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("does not treat unknown, unavailable or unrecorded values as equal", async () => {
    const { root, load } = start();
    const states = ["unknown", "na", "uncollected", null, "known", "unknown"] as const;
    load.mockResolvedValue({ ...payload, items: [{ original, target, status: "matched",
      fields: fullFields.map((entry, index) => ({
        ...entry, comparison: "equal", target_state: states[index] ?? null, target_value: null,
      })) }] });
    await vi.waitFor(() => expect(root.querySelector("main table")).not.toBeNull());
    const pair = root.querySelector(".version-pair")!;
    expect(pair.querySelectorAll('tr[data-comparison="uncompared"]')).toHaveLength(states.length);
    expect(pair.textContent).not.toMatch(/相同|有改动|改动 0 项/);
    expect(pair.querySelector("[aria-pressed]")).toBeNull();
  });

  it.each([
    { ...choices[1]!, capabilities: { dataset_comparison: true, catalog_names_only: true } },
    { ...choices[1]!, id: "example-guide", scope: "excerpt" as const,
      release: { game: "eldenring", dataset: "example-guide", release: target.release } },
  ])("rejects a guide or names-only target despite a comparison flag for $id", async choice => {
    const { root, load } = start(path, [choices[0]!, choice]);
    load.mockResolvedValue({ ...payload, items: [{
      original, target: { ...target, dataset_id: choice.id }, status: "matched", fields: fullFields,
    }] });
    await vi.waitFor(() => expect(root.textContent).toContain("对照资料不匹配"));
    expect(root.querySelector(".version-pair")).toBeNull();
    expect(root.textContent).not.toContain(target.name);
  });

  it("rejects a comparison deep link owned by a names-only library before making requests", async () => {
    const { root, load } = start(path, [{
      ...choices[0]!, capabilities: { dataset_comparison: true, catalog_names_only: true },
    }, choices[1]!]);
    await vi.waitFor(() => expect(root.textContent).toContain("跨库对照未启用"));
    expect(load).not.toHaveBeenCalled();
  });

  it("explains a disabled deep link without calling the endpoint", async () => {
    const { root, load } = start(path, [{ id: "eldenring", label: "原版", available: true }]);
    await vi.waitFor(() => expect(root.textContent).toContain("跨库对照未启用"));
    expect(root.textContent).toContain("手动选择两个同类词条");
    expect(load).not.toHaveBeenCalled();
  });

  it.each(["disabled", "offline"])("returns to the selected Mod and its settings when %s", async reason => {
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    const scope = "?dataset=convergence&datasets=eldenring%2Cconvergence";
    const settings = "?context=shared&upgrade=0&affinity=heavy";
    const { root, api, load } = start(scope + path + settings,
      choices.map(choice => ({ ...choice, capabilities: { dataset_comparison: false } })));
    if (reason === "offline") vi.mocked(api.datasets).mockRejectedValue(new Error("Offline"));
    await vi.waitFor(() => expect(root.textContent).toContain(reason === "offline" ? "无法获取资料库列表" : "跨库对照未启用"));
    expect(root.querySelector("main .state-panel a")).not.toBeNull();
    const link = root.querySelector<HTMLAnchorElement>("main .state-panel a")!;
    expect(link.href).toBe(location.origin + "/ui/" + scope + detail + settings);
    link.click();
    expect(api.datasetId).toBe("convergence");
    expect(location.hash).toBe(detail + settings);
    expect(load).not.toHaveBeenCalled();
  });

  it("opens only the base game when recovering from a withdrawn owner in a multi-library link", async () => {
    const { root, api, load } = start("?dataset=withdrawn&datasets=withdrawn%2Celdenring%2Cconvergence&lang=en" + path);
    await vi.waitFor(() => expect(root.textContent).toContain("Browse the base game"));
    const link = root.querySelector<HTMLAnchorElement>("main .state-panel a")!;
    link.click();
    expect(api.datasetId).toBe("eldenring");
    expect(location.hash).toBe("#/search");
    expect(location.search).toBe("?lang=en");
    expect(root.querySelector(".app-shell")?.getAttribute("data-selection")).toBe("eldenring");
    expect(load).not.toHaveBeenCalled();
  });

  it.each([true, false])("isolates a conflicting removal without hiding another Mod (removed first %s)", async first => {
    const { root, load } = start();
    const removed = { original, status: "removed" as const, fields: [],
      target: { ...target, entity_id: null, name: null, name_en: null } };
    const pair = payload.items[0]!;
    const other = { ...target, dataset_id: "the-hollow-throne", release: "tht-3", name: "另一把剑" };
    load.mockResolvedValue({ ...payload, items: [
      ...(first ? [removed, pair] : [pair, removed]),
      { original, target: other, status: "matched", fields: [] },
    ] });
    await vi.waitFor(() => expect(root.querySelector(".version-pair__link")).not.toBeNull());
    expect(root.querySelectorAll(".version-pair__link")).toHaveLength(1);
    expect(root.querySelector(".version-pair__link")?.getAttribute("href")).toContain("r_ds=the-hollow-throne");
    expect(root.textContent).toContain("对照资料不匹配");
    expect(root.textContent).not.toContain("已移除");
    expect(root.textContent).not.toContain(target.name);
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
    await vi.waitFor(() => expect(root.textContent).toContain("暂无可对照的项目"));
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

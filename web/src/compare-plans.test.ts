import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { EntryDetailResponse } from "./api/types";
import { compareSlotsHash, mountComparison, type CompareDatasetChoice, type CompareSlot } from "./compare";
import {
  currentComparisonPlan, PLAN_PREFIX, readComparisonPlans, readPlanDetails, writeComparisonPlan,
} from "./compare-plans";
import type { Slots } from "./compare-state";
import { setLocale } from "./i18n";

const base: CompareDatasetChoice = { id: "eldenring", label: "原版", available: true, version: "1.0" };
const mod: CompareDatasetChoice = { id: "convergence", label: "法魂", available: true, version: "2.0" };
const registry = new Map([[base.id, base], [mod.id, mod]]);
const pair: [CompareSlot, CompareSlot] = [
  { dataset: base.id, id: "same", upgrade: 25, affinity: "cold", context: "pvp" },
  { dataset: mod.id, id: "same", upgrade: 10, affinity: "heavy", context: "pvp" },
];
const host = document.createElement("div");
let dispose: (() => void) | undefined;

function weapon(source: string, id = "same", query = new URLSearchParams()) {
  return {
    entry: { entity_id: id, entity_type: "weapon", detail_kind: "weapon",
      name_zh: source === base.id ? "原版剑" : "法魂剑", name_en: source === base.id ? "Base sword" : "Mod sword" },
    data_version: "1", build_id: "build-1",
    sections: [{ kind: "weapon", data: {
      stats: [{ context: query.get("context") ?? "pve", upgrade_level: Number(query.get("upgrade_level")),
        affinity: query.get("affinity") ?? "standard", weight: 5 }],
    } }],
  } as unknown as EntryDetailResponse;
}

function mount(slots: Slots = pair, datasets = [base, mod], read =
  async (dataset: string, id: string, query: URLSearchParams, _signal: AbortSignal) => weapon(dataset, id, query)) {
  dispose?.();
  document.body.append(host);
  const entryDetail = vi.fn(read);
  const client = (datasetId: string): ApiClient => ({
    datasetId, forDataset: client,
    entryDetail: (id: string, query: URLSearchParams, signal: AbortSignal) => entryDetail(datasetId, id, query, signal),
  }) as unknown as ApiClient;
  const changed = vi.fn();
  const synced = vi.fn();
  dispose = mountComparison(host, client(base.id), {
    slots, selectedDatasets: [mod.id, base.id], defaultDataset: base.id, datasets, onSlotsChange: changed, onSlotsRead: synced,
  });
  return { entryDetail, changed, synced };
}

function action(name: string) {
  return host.querySelector<HTMLButtonElement>('[data-action="' + name + '"]')!;
}

function field() {
  return host.querySelector<HTMLInputElement>(".compare-plan-name")!;
}

function records() {
  return [...readComparisonPlans().plans.values()];
}

async function save() {
  await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
  action("comparison-plans").click();
  action("save-comparison").click();
}

afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.remove();
  host.replaceChildren();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  setLocale("zh", false);
  const storage = window.localStorage;
  for (const key of Object.keys(storage)) if (key.startsWith(PLAN_PREFIX)) storage.removeItem(key);
});

describe("local comparison plans", () => {
  it("round trips an explicitly shared slot without overriding the other context", async () => {
    const selected: Slots = [{ ...pair[0], context: "shared" }, pair[1]];
    mount(selected);
    await save();
    expect(records()[0]?.slots).toMatchObject(selected);
    const { changed } = mount([null, null]);
    action("comparison-plans").click();
    action("load-plan").click();
    await vi.waitFor(() => expect(changed.mock.calls.at(-1)?.[1]).toBe(compareSlotsHash(selected)));
  });

  it("allows excerpt releases with real stats and keeps legacy text-only guides unavailable", async () => {
    const left = { ...base, scope: "excerpt" as const };
    const right = { ...mod, scope: "excerpt" as const };
    const legacy = { ...right, id: "reforged-guide" };
    const sources = new Map([[left.id, left], [right.id, right], [legacy.id, legacy]]);
    const a = { dataset: left.id, id: "same" };
    const b = { dataset: right.id, id: "same" };
    const result = currentComparisonPlan([a, b], [weapon(left.id), weapon(right.id)], sources, false);
    expect(result.plan?.sources.map(source => source.guide)).toEqual([false, false]);
    const read = vi.fn(async (slot: CompareSlot) => weapon(slot.dataset));
    const restored = await readPlanDetails(result.plan!, sources, read);
    expect("plan" in restored && restored.plan.slots.map(slot => slot.dataset)).toEqual([left.id, right.id]);
    expect(read.mock.calls.map(([slot]) => slot.dataset)).toEqual([left.id, right.id]);
    const unsupported = currentComparisonPlan([a, { ...b, dataset: legacy.id }], [weapon(left.id), weapon(legacy.id)], sources, false);
    expect(unsupported.issue).toContain("不再支持");
  });

  it("recovers both dataset-specific IDs and settings, updates the link and avoids a second detail request", async () => {
    mount();
    await save();
    expect(records()[0]?.name).toBe("原版剑 ⇄ 法魂剑");
    expect(host.textContent).toContain("此配置已保存");
    expect(action("save-comparison").closest("form")?.hidden).toBe(true);
    const { entryDetail, changed, synced } = mount([null, null], [mod, base]);
    action("comparison-plans").click();
    expect(host.textContent).toContain("选好左右两个词条后即可保存");
    expect(entryDetail).not.toHaveBeenCalled();
    action("load-plan").click();
    await vi.waitFor(() => expect(changed).toHaveBeenCalledOnce());
    expect(entryDetail.mock.calls.map(([dataset, id, query]) => [dataset, id, Object.fromEntries(query)]))
      .toEqual([
        [base.id, "same", { context: "pvp", upgrade_level: "25", affinity: "cold" }],
        [mod.id, "same", { context: "pvp", upgrade_level: "10", affinity: "heavy" }],
      ]);
    expect([...host.querySelectorAll<HTMLSelectElement>(".compare-slot-card__dataset")].map(item => item.value))
      .toEqual([base.id, mod.id]);
    expect(changed.mock.calls[0]?.[1]).toBe(compareSlotsHash(pair));
    expect(synced.mock.calls.at(-1)?.[0]).toMatchObject(pair);
    expect(host.querySelector("table")).not.toBeNull();
    expect(records()).toHaveLength(1);
  });

  it("renames and confirms deletion without losing a separate plan for the opposite order", async () => {
    mount();
    await save();
    action("rename-plan").click();
    const rename = host.querySelector<HTMLInputElement>(".compare-plan-row input")!;
    rename.value = "   ";
    action("confirm-rename").click();
    expect(host.textContent).toContain("请输入方案名称");
    rename.value = "  进攻配置  ";
    action("confirm-rename").click();
    expect(records()[0]?.name).toBe("进攻配置");
    host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
    field().value = "进攻配置";
    action("save-comparison").click();
    expect(records()).toHaveLength(1);
    expect(host.textContent).toContain("已有同名方案");
    field().value = "反向对比";
    action("save-comparison").click();
    expect(records()).toHaveLength(2);
    action("delete-plan").click();
    action("cancel-edit").click();
    expect(records()).toHaveLength(2);
    action("delete-plan").click();
    action("confirm-delete").click();
    expect(records()).toHaveLength(1);
  });

  it("never requests an unavailable dataset or substitutes a different one", async () => {
    mount();
    await save();
    const { entryDetail, changed } = mount([null, null], [base]);
    action("comparison-plans").click();
    expect(action("load-plan").disabled).toBe(true);
    expect(host.textContent).toContain("资料库不可用");
    expect(host.textContent).toContain("法魂");
    expect(host.textContent).not.toContain("convergence");
    action("load-plan").click();
    expect(entryDetail).not.toHaveBeenCalled();
    expect(changed).not.toHaveBeenCalled();
    expect(records()).toHaveLength(1);
  });

  it("marks changed revisions, reads the current build and allows an explicit version refresh", async () => {
    mount();
    await save();
    setLocale("en", false);
    const { changed } = mount([null, null], [base, { ...mod, version: "3.0" }]);
    action("comparison-plans").click();
    expect(action("load-plan").textContent).toBe("Load current version");
    action("load-plan").click();
    await vi.waitFor(() => expect(changed).toHaveBeenCalledOnce());
    expect(host.textContent).toContain("The data changed");
    expect(host.textContent).toContain("Mod sword");
    expect(records()[0]?.sources[1].revision).toBe("2.0");
    expect(action("save-comparison").textContent).toBe("Update plan version");
    action("save-comparison").click();
    expect(records()).toHaveLength(1);
    expect(records()[0]?.sources[1].revision).toBe("3.0");
  });

  it("preserves current slots if a version no longer supports the requested setting", async () => {
    mount();
    await save();
    const { changed } = mount([{ dataset: base.id, id: "working" }, null], [base, mod],
      async (dataset, id, query) => weapon(dataset, id, dataset === mod.id ? new URLSearchParams() : query));
    action("comparison-plans").click();
    action("load-plan").click();
    await vi.waitFor(() => expect(host.textContent).toContain("当前对比未改变"));
    expect(changed).not.toHaveBeenCalled();
    expect(host.querySelector<HTMLAnchorElement>(".compare-slot-card__title")?.hash).toContain("working");
    expect(host.querySelectorAll(".compare-slot-card__title")).toHaveLength(1);
  });

  it("aborts a pending plan read when the player edits a slot", async () => {
    mount();
    await save();
    const { entryDetail, changed } = mount([{ dataset: base.id, id: "working" }, null], [base, mod],
      (dataset, id, query) => id === "same" ? new Promise<EntryDetailResponse>(() => {}) : Promise.resolve(weapon(dataset, id, query)));
    action("comparison-plans").click();
    action("load-plan").click();
    host.querySelector<HTMLButtonElement>(".compare-slot-clear")!.click();
    expect(entryDetail.mock.calls.filter(call => call[1] === "same").map(call => call[3].aborted)).toEqual([true, true]);
    expect(changed).toHaveBeenCalledWith([null, null], "#/compare");
  });

  it("skips malformed records, flags a quota failure and never displays a false save", async () => {
    const broken = PLAN_PREFIX + "invalid";
    window.localStorage.setItem(broken, "{bad");
    mount();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("quota"); });
    await save();
    expect(host.textContent).toContain("已跳过 1 条无效记录");
    expect(host.textContent).toContain("本机保存失败");
    expect(records()).toHaveLength(0);
    expect(window.localStorage.getItem(broken)).toBe("{bad");
  });

  it("offers copying rather than claiming persistence when browser storage is blocked", async () => {
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => { throw new Error("blocked"); });
    mount();
    await vi.waitFor(() => expect(host.querySelector("table")).not.toBeNull());
    action("comparison-plans").click();
    expect(host.textContent).toContain("无法读取本机存储");
    expect(action("save-comparison").closest("form")?.hidden).toBe(true);
    expect(action("copy-comparison").hidden).toBe(false);
  });
});

it("binds enemy phases by stable variant when their order changes, and fails closed on removal", async () => {
  function enemy(id: string, variants: string[]) {
    return {
      build_id: "a", entry: { entity_id: id, name_zh: id, detail_kind: "boss", entity_type: "boss" },
      sections: [{ kind: "enemy", data: { stats: variants.map(variant_id => ({ variant_id, hp: 50 })) } }],
    } as unknown as EntryDetailResponse;
  }
  const result = currentComparisonPlan([{ dataset: base.id, id: "boss1", phase: 1 }, { dataset: mod.id, id: "boss2" }],
    [enemy("boss1", ["first", "second"]), enemy("boss2", ["other"])], registry, false);
  expect(result.plan).toBeDefined();
  const plan = result.plan!;
  const restored = await readPlanDetails(plan, registry,
    async slot => enemy(slot.id, slot.dataset === base.id ? ["second", "first"] : ["other"]));
  expect("plan" in restored && restored.plan.slots[0].phase).toBe(0);
  const missing = await readPlanDetails(plan, registry, async slot => enemy(slot.id, ["other"]));
  expect("issue" in missing && missing.issue).toContain("已不可用");
  expect(writeComparisonPlan({ ...plan, slots: [{ ...plan.slots[0], dataset: "../fake" }, plan.slots[1]] })).toContain("无效");
});

it("rejects duplicate slots, malformed settings and unsupported sources while allowing curated text plans", async () => {
  const a = { dataset: base.id, id: "same" };
  const result = currentComparisonPlan([a, { ...a, upgrade: 0, affinity: "standard" }],
    [weapon(base.id), weapon(base.id)], registry, false);
  expect(result.issue).toContain("相同词条");
  const guide: CompareDatasetChoice = { id: "clever-guide", label: "Clever", available: true, scope: "excerpt",
    mod_collection: { items: 5, with_facts: 5, illustrated: 0 } };
  const choices = new Map([...registry, [guide.id, guide] as const]);
  const b = { dataset: guide.id, id: "same" };
  const text = weapon(guide.id);
  text.sections = [];
  text.mod_item = { summary_zh: "资料", summary_en: "Facts", facts: [], sources: [] };
  const accepted = currentComparisonPlan([a, b], [weapon(base.id), text], choices, false);
  expect(accepted.plan).toBeDefined();
  const refused = currentComparisonPlan([a, { ...b, upgrade: 3 }], [weapon(base.id), text], choices, false);
  expect(refused.issue).toContain("不支持");
  choices.set(guide.id, { ...guide, capabilities: { detail: false } });
  const read = vi.fn(async () => text);
  const invalid = await readPlanDetails(accepted.plan!, choices, read);
  expect("issue" in invalid && invalid.issue).toContain("不再支持");
  expect(read).not.toHaveBeenCalled();
});

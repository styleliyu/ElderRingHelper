import { afterEach, describe, expect, it, vi } from "vitest";
import type { ApiClient } from "./api/client";
import type { DetailStat, EntryDetailResponse } from "./api/types";
import { mountComparison, type CompareSlot } from "./compare";
import * as attack from "./compare-attack";
import { PLAN_PREFIX, readComparisonPlans } from "./compare-plans";
import { attributeChecker, checkRequirements, comparisonThresholds } from "./compare-requirements";
import { renderComparisonData } from "./compare-table";
import { setLocale } from "./i18n";
import { clearPlayerStats, readPlayerStats } from "./player-stats";

const left = { strength: 14, dexterity: 20, intelligence: 0, faith: 0, arcane: 0 };
const right = { strength: 17, dexterity: 11, intelligence: 0, faith: 3, arcane: 0 };
const scores = { strength: 10, dexterity: 7, faith: 1 };
const pair: [CompareSlot, CompareSlot] = [{ dataset: "eldenring", id: "same" }, { dataset: "sample", id: "same" }];

function detail(requirements: DetailStat["requirements"], kind = "weapon", extra: DetailStat = {}): EntryDetailResponse {
  const type = kind === "spell" ? "sorcery" : kind;
  return {
    build_id: "example", entry: { name_zh: "示例", entity_id: "same", entity_type: type, detail_kind: type },
    sections: [{ kind, availability: "available", data: { stats: [{ requirements, ...extra }] } }],
  } as unknown as EntryDetailResponse;
}

const host = document.createElement("div");
let dispose: (() => void) | undefined;
afterEach(() => {
  dispose?.();
  dispose = undefined;
  host.replaceChildren();
  host.remove();
  vi.unstubAllGlobals();
  setLocale("zh", false);
  clearPlayerStats();
  for (const key of Object.keys(localStorage)) if (key.startsWith(PLAN_PREFIX)) localStorage.removeItem(key);
});

describe("attribute requirements", () => {
  it("uses the higher threshold for each attribute instead of charging the same deficit twice", () => {
    const rows = comparisonThresholds("weapon", pair, [detail(left), detail(right)]);
    expect(checkRequirements(rows, scores, "left")).toMatchObject({ minimum: 17, exact: true });
    expect(checkRequirements(rows, scores, "right")).toMatchObject({ minimum: 13, exact: true });
    expect(checkRequirements(rows, scores, "both")).toMatchObject({
      exact: true, minimum: 22, gaps: [
        { attribute: "strength", amount: 7 }, { attribute: "dexterity", amount: 13 }, { attribute: "faith", amount: 2 },
      ],
    });
    expect(checkRequirements(rows, { strength: 17, dexterity: 20, faith: 8 }, "both"))
      .toMatchObject({ exact: true, minimum: 0, gaps: [] });
  });

  it("keeps incomplete source fields and unanswered inputs separate, including explicit zeroes", () => {
    const rows = comparisonThresholds("weapon", pair, [detail({ ...left, dexterity: null }), detail(right)]);
    expect(checkRequirements(rows, { ...scores, strength: 0 }, "left")).toMatchObject({
      exact: false, minimum: 14, unanswered: [], missing: ["dexterity"],
    });
    expect(checkRequirements(rows, { dexterity: 5 }, "both")).toMatchObject({
      exact: false, minimum: 6, missing: ["dexterity"], unanswered: ["strength", "faith"],
      gaps: [{ attribute: "dexterity", amount: 6, lowerBound: true }],
    });
    expect(checkRequirements(rows, {}, "both")).toMatchObject({ exact: false, minimum: 0, gaps: [] });
  });

  it("treats omitted spell attributes as unknown and respects the explicit three-field magic schema", () => {
    const rows = comparisonThresholds("spell", pair, [
      detail({ intelligence: 45 }, "spell"), detail({ intelligence: 20, faith: 8, arcane: 0 }, "spell"),
    ]);
    expect(rows.map(row => row.attribute)).toEqual(["intelligence", "faith", "arcane"]);
    const player = { intelligence: 30, faith: 12 };
    expect(checkRequirements(rows, player, "left")).toMatchObject({ minimum: 15, exact: false, missing: ["faith", "arcane"] });
    expect(checkRequirements(rows, player, "right")).toMatchObject({ minimum: 0, exact: true });
    expect(checkRequirements(rows, player, "both")).toMatchObject({ minimum: 15, exact: false });
  });

  it("ignores malformed and unavailable fields, conflicting variants, text, scaling and unverified guide data", () => {
    const invalid = detail({ strength: "20", dexterity: -1, intelligence: 2.3, faith: null, arcane: 5 }, "weapon",
      { not_applicable_fields: ["requirements.arcane"], scaling: { strength: "S" }, weight: 14 });
    const guide = detail(right);
    guide.mod_item = { summary_zh: "需要 10 点力气", summary_en: "10 strength", sources: [], facts: [] };
    const checker = attributeChecker();
    expect(checker.render("weapon", pair, [invalid, guide], ["A", "B"])).toBeNull();
    const conflict = detail({ strength: 15 });
    (conflict.sections[0]!.data!.stats as DetailStat[]).push({ requirements: { strength: 12 } });
    expect(checker.render("weapon", pair, [invalid, conflict], ["A", "B"])).toBeNull();
    const unavailable = detail(left);
    unavailable.sections[0]!.availability = "restricted";
    expect(checker.render("weapon", pair, [unavailable, detail([18, 2])], ["A", "B"])).toBeNull();
    expect(checker.render("skill", pair, [detail(left), detail(right)], ["A", "B"])).toBeNull();
    expect(checker.render("weapon", [{ ...pair[0], context: "pvp" }, { ...pair[1], upgrade: 12 }],
      [detail(left, "weapon", { context: "pve" }), detail(right, "weapon", { upgrade_level: 10 })], ["A", "B"])).toBeNull();
  });
});

function enter(key: string, value: string) {
  const field = host.querySelector<HTMLInputElement>('[data-attribute="' + key + '"]')!;
  field.value = value;
  field.dispatchEvent(new Event("input", { bubbles: true }));
  return field;
}
const outcome = (goal: string) => host.querySelector('[data-goal="' + goal + '"]')!;

it("retries a failed attack calculation using the latest points without closing the requirement panel", async () => {
  const read = vi.spyOn(attack, "readComparisonAttack")
    .mockRejectedValueOnce(new Error("offline"))
    .mockResolvedValue({
      fields: ["strength"],
      render(player) {
        const table = document.createElement("table");
        table.textContent = String(player.strength);
        return table;
      },
    });
  try {
    document.body.append(host);
    const panel = attributeChecker().render("weapon", [pair[0], pair[0]], [detail(left), detail(right)],
      ["A", "B"], { datasetId: "eldenring" } as ApiClient)!;
    host.append(panel);
    panel.open = true;
    await vi.waitFor(() => expect(panel.textContent).toContain("重试"));
    const field = enter("strength", "29");
    const retry = [...panel.querySelectorAll("button")].find(control => control.textContent.includes("重试"))!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(panel.querySelector(".compare-attack-result")?.textContent).toBe("29"));
    expect(field.value).toBe("29");
    expect(read).toHaveBeenCalledTimes(2);
    expect(retry.isConnected).toBe(false);
    expect(document.activeElement).toBe(panel.querySelector("summary"));
    enter("strength", "101");
    expect(field.getAttribute("aria-invalid")).toBe("true");
    expect(panel.querySelector(".compare-attack-result")?.textContent).toBe("");
    expect(panel.querySelector(".requirement-error")?.hasAttribute("hidden")).toBe(false);
  } finally {
    read.mockRestore();
  }
});

it("returns focus to the local attribute summary after clearing saved values and keeps the current input", () => {
  document.body.append(host);
  const panel = attributeChecker().render("weapon", [pair[0], pair[0]], [detail(left), detail(right)], ["A", "B"])!;
  host.append(panel);
  panel.open = true;
  const player = panel.querySelector<HTMLDetailsElement>(".requirement-player")!;
  player.open = true;
  const action = (text: string) => [...player.querySelectorAll("button")].find(button => button.textContent === text)!;
  const strength = enter("strength", "24");
  action("保存已填属性").click();
  expect(readPlayerStats()).toEqual({ strength: 24 });
  enter("strength", "14");
  action("载入属性").click();
  expect(strength.value).toBe("24");
  action("清除本机属性").click();
  expect(readPlayerStats()).toBeNull();
  expect(strength.value).toBe("24");
  expect(document.activeElement).toBe(player.querySelector("summary"));
  expect(player.textContent).toContain("已清除本机属性");
  enter("strength", "20");
  expect(player.textContent).not.toContain("已清除本机属性");
});

describe("curated mod entries", () => {
  const guidePair: [CompareSlot, CompareSlot] = [
    { dataset: "reforged-guide", id: "one" }, { dataset: "reforged-guide", id: "two" },
  ];
  function guide(stats: Record<string, number>, kind = "weapon"): EntryDetailResponse {
    return {
      ...detail({ strength: 99 }, kind, { scaling: { dexterity: "B" }, weight: 99 }),
      mod_item: { summary_zh: "需要 99 点力气", summary_en: "Needs 99 strength", facts: [],
        sources: [{ url: "https://example.invalid/", revision: "r1", locator: "row" }] },
      mod_stats: stats,
    };
  }

  it("uses only verified positive integer thresholds and never substitutes a base-game stat", () => {
    const a = guide({ "requirements.strength": 27, "requirements.dexterity": 13, "requirements.arcane": 0,
      "requirements.faith": -1, "requirements.intelligence": 2.5, "scaling.faith": 20, weight: 12.5 });
    const b = guide({ "requirements.strength": 15, "requirements.dexterity": 21, "requirements.faith": 8 });
    const panel = attributeChecker().render("weapon", guidePair, [a, b], ["A", "B"])!;
    host.append(panel);
    expect(panel.open).toBe(false);
    expect(panel.textContent).toContain("所需点数为下限");
    expect([...panel.querySelectorAll("input")].map(input => input.dataset.attribute)).toEqual(["strength", "dexterity", "faith"]);
    expect(panel.textContent).toContain("左 未知 · 右 8");
    enter("strength", "10");
    enter("dexterity", "12");
    enter("faith", "2");
    expect(outcome("left").textContent).toContain("至少还需 18 点");
    expect(outcome("right").textContent).toContain("至少还需 20 点");
    expect(outcome("both").textContent).toContain("至少还需 32 点");
    expect(outcome("both").textContent).toContain("完整总数未知");
    expect(outcome("both").textContent).toContain("需求未知 · 智力、信仰、感应");
  });

  it("keeps all spell guide totals as lower bounds without changing the ordinary side", () => {
    setLocale("en", false);
    const a = guide({ "requirements.intelligence": 15, "requirements.faith": 7, "requirements.arcane": 8 }, "spell");
    const b = detail({ intelligence: 9, faith: 5, arcane: 0 }, "spell");
    const panel = attributeChecker().render("spell", [guidePair[0], pair[0]], [a, b], ["A", "B"])!;
    host.append(panel);
    expect(panel.textContent).toContain("lower bounds");
    enter("intelligence", "11");
    enter("faith", "7");
    expect(outcome("both").textContent).toContain("Enter your stats");
    enter("arcane", "8");
    expect(outcome("left").textContent).toContain("At least 4 points needed");
    expect(outcome("both").textContent).toContain("At least 4 points needed");
    expect(outcome("right").textContent).toContain("Requirements met");
    enter("intelligence", "20");
    expect(outcome("left").textContent).toContain("Listed requirements met");
    expect(outcome("both").textContent).toContain("Exact total unknown");
    expect(outcome("both").getAttribute("data-result")).toBe("unknown");
  });

  it("does not expose the checker for guide text, weight, FP, malformed data or unsupported types", () => {
    const a = guide({ weight: 5, fp_cost: 7, "requirements.strength": 0, "requirements.faith": NaN });
    const b = guide({ "requirements.arcane": "8" } as unknown as Record<string, number>);
    const checker = attributeChecker();
    expect(checker.render("weapon", guidePair, [a, b], ["A", "B"])).toBeNull();
    a.mod_stats = { "requirements.strength": 15 };
    expect(checker.render("armor", guidePair, [a, b], ["A", "B"])).toBeNull();
    expect(checker.render("weapon", guidePair, [detail(left), detail(right)], ["A", "B"])).toBeNull();
    const ordinary = { ...detail({}), mod_stats: a.mod_stats };
    expect(checker.render("weapon", pair, [ordinary, detail({})], ["A", "B"])).toBeNull();
  });

  it("aligns bilingual acquisition and requirement facts, keeping richer source values once", () => {
    setLocale("en", false);
    const a = guide({ weight: 12.5, "requirements.strength": 27 });
    const b = guide({ weight: 8.2, "requirements.strength": 16 });
    a.mod_item!.facts = [
      { label_zh: "能力需求", label_en: "Requirements", value_zh: "力气 27", value_en: "Str 27" },
      { label_zh: "重量", label_en: "Weight", value_zh: "12.50", value_en: "12.50" },
      { label_zh: "获取方式", label_en: "How to obtain", value_zh: "商人", value_en: "Merchant" },
    ];
    b.mod_item!.facts = [{ label_zh: "获取方式", label_en: "Acquisition", value_zh: "宝箱", value_en: "Chest" }];
    renderComparisonData(host, [a, b], guidePair, ["A", "B"], "weapon", true);
    const facts = host.querySelector<HTMLTableElement>(".comparison-table--facts")!;
    const rows = [...facts.querySelectorAll("tbody tr")].map(row => [...row.children].map(cell => cell.textContent));
    expect(rows).toContainEqual(["Weight", "12.50", "8.2"]);
    expect(rows).toContainEqual(["How to obtain", "Merchant", "Chest"]);
    expect(rows).toContainEqual(["Requirements", "Str 27", expect.stringContaining("16")]);
    expect(rows).toHaveLength(5);
    expect(facts.dataset.delta).toBe("false");
    const stats = host.querySelector<HTMLTableElement>('table[data-delta="true"]')!;
    expect([...stats.querySelectorAll("tbody td:last-child")].map(cell => cell.textContent)).toEqual(["-4.3", "-11"]);
    stats.querySelector<HTMLButtonElement>('[data-compare-baseline="right"]')!.click();
    expect([...stats.querySelectorAll("tbody td:last-child")].map(cell => cell.textContent)).toEqual(["+4.3", "+11"]);
    expect(facts.textContent).toContain("12.50");
  });

  it("compares ordinary spells to a guide without merging skill FP or dropping costs with qualifiers", () => {
    const a = guide({ fp_cost: 16, "requirements.intelligence": 11 }, "spell");
    const b = detail({ intelligence: 15 }, "spell", { fp_cost: 10 });
    a.mod_item!.facts = [
      { label_zh: "消耗 FP", label_en: "FP cost", value_zh: "16（追加 4）", value_en: "16 (+4)" },
      { label_zh: "战技消耗 FP", label_en: "Skill FP cost", value_zh: "7", value_en: "7" },
    ];
    renderComparisonData(host, [a, b], [guidePair[0], pair[0]], ["A", "B"], "spell", true);
    const rows = [...host.querySelectorAll("tbody tr")].map(row => [...row.children].map(cell => cell.textContent));
    expect(rows).toContainEqual(["消耗 FP", "16（追加 4）", "10"]);
    expect(rows).toContainEqual(["战技消耗 FP", "7", "暂无数据"]);
    expect(rows).toContainEqual(["能力需求", "智力 11", "智力 15"]);
    const costs = [...host.querySelectorAll('table[data-delta="true"] tbody tr')].map(row => row.lastElementChild?.textContent);
    expect(costs).toEqual(["暂无数据", "+4"]);
  });

  it("subtracts explicit spell costs only, preserves native zeroes and skips unknown guide values", () => {
    const a = guide({ fp_cost: 9, weight: 21, "requirements.intelligence": 18, "requirements.faith": 0 }, "spell");
    const b = detail({ intelligence: 0, faith: 11 }, "spell", { fp_cost: 21, weight: 33 });
    renderComparisonData(host, [a, b], [guidePair[0], pair[0]], ["A", "B"], "spell", true);
    const rows = [...host.querySelectorAll('table[data-delta="true"] tbody tr')].map(row =>
      [...row.children].map(cell => cell.textContent));
    expect(rows).toEqual([
      ["消耗 FP", "9", "21", "+12"], ["智力需求", "18", "0", "-18"], ["信仰需求仅右侧", "暂无数据", "11", "暂无数据"],
    ]);
  });

  it("keeps guide facts visible without deriving differences from unsourced numbers", () => {
    const a = guide({ weight: 13.5 });
    const b = guide({ weight: 12.5 });
    a.mod_item!.sources = [];
    renderComparisonData(host, [a, b], guidePair, ["A", "B"], "weapon", true);
    expect(host.querySelector(".comparison-notice")?.textContent).toContain("来源");
    expect(host.querySelector(".comparison-table--facts")).not.toBeNull();
    expect(host.querySelector(".comparison-baseline")).toBeNull();
  });

  it("keeps unsupported guide costs and different guide revisions out of the numeric comparison", () => {
    const a = guide({ fp_cost: 7, weight: 13.5 });
    const b = guide({ fp_cost: 5 });
    renderComparisonData(host, [a, b], guidePair, ["A", "B"], "weapon", true);
    expect(host.querySelector(".comparison-baseline")).toBeNull();
    host.replaceChildren();
    b.mod_stats!.weight = 12.5;
    a.mod_item!.facts = [{ label_zh: "资料版本", label_en: "Source version", value_zh: "1.1", value_en: "1.1" }];
    b.mod_item!.facts = [{ label_zh: "资料版本", label_en: "Source version", value_zh: "1.2", value_en: "1.2" }];
    renderComparisonData(host, [a, b], guidePair, ["A", "B"], "weapon", true);
    expect(host.querySelector(".comparison-baseline")).toBeNull();
    expect(host.textContent).toContain("同一资料库的两个词条版本不同，已隐藏差值。");
    expect(host.querySelector(".comparison-table--facts")?.textContent).toContain("1.2");
  });
});

it("starts collapsed, requests just the relevant inputs, updates and clears results without assuming missing stats are zero", () => {
  const panel = attributeChecker().render("weapon", pair, [detail(left), detail(right)], ["A", "B"])!;
  document.body.append(host);
  host.append(panel);
  expect(panel.open).toBe(false);
  panel.open = true;
  expect([...panel.querySelectorAll("input")].map(input => input.dataset.attribute)).toEqual(["strength", "dexterity", "faith"]);
  expect(outcome("both").textContent).toContain("总数未知");
  expect(outcome("left").textContent).not.toContain("信仰");
  enter("strength", "10");
  enter("dexterity", "7");
  const invalid = enter("faith", "-2");
  expect(invalid.getAttribute("aria-invalid")).toBe("true");
  expect(outcome("both").textContent).toContain("至少还需 20 点");
  expect(outcome("both").textContent).toContain("待填写 · 信仰");
  expect(outcome("left").textContent).toContain("还需 17 点");
  enter("faith", "1");
  expect(outcome("both").textContent).toContain("还需 22 点");
  expect(outcome("right").textContent).toContain("还需 13 点");
  panel.querySelector("button")!.click();
  expect(document.activeElement).toBe(panel.querySelector("input"));
  expect(outcome("both").textContent).toContain("总数未知");
  expect(panel.querySelector('[aria-invalid="true"]')).toBeNull();
});

it("renders partial comparisons in English without claiming that an unrecorded threshold is met", () => {
  setLocale("en", false);
  const panel = attributeChecker().render("spell", pair, [
    detail({ intelligence: 24, faith: 0, arcane: 0 }, "spell"), detail(null, "spell"),
  ], ["One", "Two"])!;
  host.append(panel);
  expect(host.querySelector("summary")?.textContent).toBe("Check my attributes");
  expect(host.querySelectorAll("input")).toHaveLength(1);
  enter("intelligence", "30");
  expect(outcome("left").textContent).toContain("Requirements met");
  expect(outcome("right").textContent).toContain("Unknown requirements");
  expect(outcome("both").textContent).toContain("Total unknown");
  expect(outcome("both").textContent).not.toContain("Requirements met");
});

it("keeps scores in the page only across swaps and saved plan loads, including copies and API calls", async () => {
  const read = vi.fn(async (dataset: string, _id: string, _query: URLSearchParams) => detail(dataset === "sample" ? right : left));
  const api = (datasetId: string): ApiClient => ({
    datasetId, forDataset: api, entryDetail: (id: string, query: URLSearchParams) => read(datasetId, id, query),
  }) as unknown as ApiClient;
  const copy = vi.fn().mockResolvedValue(undefined);
  const changed = vi.fn();
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: copy } });
  document.body.append(host);
  dispose = mountComparison(host, api("eldenring"), {
    slots: pair, defaultDataset: "eldenring", onSlotsChange: changed,
    datasets: pair.map(({ dataset }) => ({ id: dataset, label: dataset, available: true })),
  });
  await vi.waitFor(() => expect(host.querySelector(".compare-requirements")).not.toBeNull());
  const panel = host.querySelector<HTMLDetailsElement>(".compare-requirements")!;
  panel.open = true;
  enter("strength", "61379");
  enter("dexterity", "7");
  enter("faith", "2");
  expect(read).toHaveBeenCalledTimes(2);
  expect(changed).not.toHaveBeenCalled();
  const click = (action: string) => host.querySelector<HTMLButtonElement>('[data-action="' + action + '"]')!.click();
  click("comparison-plans");
  click("save-comparison");
  expect(readComparisonPlans().plans.size).toBe(1);
  host.querySelector<HTMLButtonElement>(".compare-swap")!.click();
  expect(panel.open).toBe(true);
  expect(outcome("right").textContent).toContain("还需 13 点");
  click("load-plan");
  await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(4));
  await vi.waitFor(() => expect(outcome("left").textContent).toContain("还需 13 点"));
  click("copy-comparison");
  expect(copy).toHaveBeenCalledOnce();
  const sent = [copy.mock.calls, changed.mock.calls, [...readComparisonPlans().plans], read.mock.calls.map(row => row[2].toString())];
  expect(JSON.stringify(sent)).not.toContain("61379");
  expect(window.location.href).not.toContain("61379");
  expect(host.querySelector<HTMLInputElement>('[data-attribute="strength"]')?.value).toBe("61379");
});

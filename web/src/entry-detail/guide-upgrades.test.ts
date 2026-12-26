import { afterEach, expect, it } from "vitest";
import type { ModItemFact } from "../api/types";
import { setLocale } from "../i18n";
import { guideUpgrades } from "./guide-upgrades";

const source = "onimusha-guide";

function fact(label_zh: string, label_en: string, value_zh: string, value_en: string): ModItemFact {
  return { label_zh, label_en, value_zh, value_en };
}

function rows(element: HTMLElement) {
  return [...element.querySelectorAll("tbody tr")].map(row => [...row.children].map(cell => cell.textContent));
}

const base = fact("基础攻击力", "Base attack", "物理 125 · 魔力 50 · 圣 75", "Physical 125 · Magic 50 · Holy 75");
const five = fact("攻击力 +5", "Attack +5", "物理 215 · 魔力 86 · 圣 129", "Physical 215 · Magic 86 · Holy 129");
const ten = fact("攻击力 +10", "Attack +10", "物理 306 · 魔力 122 · 圣 183", "Physical 306 · Magic 122 · Holy 183");

afterEach(() => setLocale("zh", false));

it("switches between recorded attack levels without consuming material or guard rows", () => {
  const facts = [base, ten, five, fact("强化", "Upgrade", "失色锻造石 +10", "Somber Smithing Stones +10"),
    fact("防御强度（基础／+10）", "Guard boost (base / +10)", "30 / 33", "30 / 33")];
  const original = structuredClone(facts);
  const { element, keys } = guideUpgrades(facts, "weapon", source)!;
  expect(keys).toEqual(new Set(["基础攻击力", "攻击力 +5", "攻击力 +10"]));
  const buttons = [...element.querySelectorAll("button")];
  expect(buttons.map(button => button.textContent)).toEqual(["+5", "+10"]);
  expect(buttons.map(button => button.type)).toEqual(["button", "button"]);
  expect(buttons[1]?.getAttribute("aria-pressed")).toBe("true");
  expect(rows(element)).toEqual([["物理", "125", "306", "+181"], ["魔力", "50", "122", "+72"], ["圣", "75", "183", "+108"]]);
  buttons[0]!.click();
  expect(buttons.map(button => button.getAttribute("aria-pressed"))).toEqual(["true", "false"]);
  expect(element.querySelector("thead th:nth-child(3)")?.textContent).toBe("+5");
  expect(rows(element)[0]).toEqual(["物理", "125", "215", "+90"]);
  expect(facts).toEqual(original);
});

it("uses the reported +12 and +25 shield values in English without creating a +10", () => {
  setLocale("en", false);
  const { element } = guideUpgrades([
    fact("基础攻击力", "Base attack", "物理 75", "Physical 75"),
    fact("攻击力 +25", "Attack +25", "物理 183", "Physical 183"),
    fact("攻击力 +12", "Attack +12", "物理 127", "Physical 127"),
  ], "shield", source)!;
  expect(element.textContent).not.toMatch(/[\u3400-\u9fff]/);
  expect(element.querySelectorAll("button")).toHaveLength(2);
  expect(element.querySelector('[data-level="10"]')).toBeNull();
  expect(rows(element)).toEqual([["Physical", "75", "183", "+108"]]);
  element.querySelector<HTMLButtonElement>('[data-level="12"]')!.click();
  expect(rows(element)).toEqual([["Physical", "75", "127", "+52"]]);
});

it("only uses the first form with explicit matching Lv1 evidence and keeps the separate form rows", () => {
  const physical = fact("基础物理（初／二／终阶）", "Base Physical (Lv1 / Lv2 / MAX)", "75 / 100 / 125", "75 / 100 / 125");
  const lightning = fact("基础雷（初／二／终阶）", "Base Lightning (Lv1 / Lv2 / MAX)", "75 / 100 / 125", "75 / 100 / 125");
  const marker = fact("对应外观", "Illustrated form", "初阶", "Lv1");
  const first = fact("初阶攻击力 +5", "Lv1 attack +5", "物理 129 · 雷 129", "Physical 129 · Lightning 129");
  const max = fact("初阶攻击力 +10", "Lv1 attack +10", "物理 183 · 雷 183", "Physical 183 · Lightning 183");
  const { element, keys } = guideUpgrades([physical, lightning, marker, max, first], "weapon", source)!;
  expect(element.textContent).toContain("初阶攻击力");
  expect(keys).toEqual(new Set(["初阶攻击力 +5", "初阶攻击力 +10"]));
  expect(rows(element)[1]).toEqual(["雷", "75", "183", "+108"]);
  for (const sample of [
    [physical, lightning, marker], [physical, lightning, max, first], [marker, first, max],
    [marker, physical, first, ten], [physical, marker, { ...first, label_en: "Attack +5" }],
    [marker, first, { ...physical, value_en: "75 / 125 / 150" }], [physical, first, { ...marker, value_zh: "二阶" }],
  ]) expect(guideUpgrades(sample, "weapon", source)).toBeNull();
});

it("allows a distinct upgraded-form label and keeps absent damage types and changes unknown", () => {
  const { element } = guideUpgrades([
    fact("基础攻击力", "Base attack", "物理 100 · 火 20", "Fire 20 · Physical 100"),
    fact("强化后攻击力 +10", "Attack +10", "物理 95 · 雷 30", "Physical 95 · Lightning 30"),
  ], "weapon", source)!;
  expect(rows(element)).toEqual([
    ["物理", "100", "95", "-5"], ["火", "20", "未列", "未列"], ["雷", "未列", "30", "未列"],
  ]);
  expect(element.querySelector("button")).toBeNull();
});

it("keeps explicit all-type zeroes distinct from missing values", () => {
  const { element } = guideUpgrades([fact("基础攻击力", "Base attack", "全属性 0", "All types 0"),
    fact("攻击力 +25", "Attack +25", "全属性 0", "All types 0")], "weapon", source)!;
  expect(rows(element)).toHaveLength(5);
  for (const row of rows(element)) expect(row.slice(1)).toEqual(["0", "0", "0"]);
});

it("falls back to written facts for unsupported, ambiguous or conflicting evidence", () => {
  expect(guideUpgrades([base, ten], "weapon", "reforged-guide")).toBeNull();
  expect(guideUpgrades([base, ten], "armor", source)).toBeNull();
  for (const sample of [
    [base], [five, ten], [base, ten, ten], [base, base, ten],
    [base, ten, { ...five, value_en: "Physical 215 · Magic 86 · Holy 120" }],
    [base, ten, { ...five, label_en: "Attack +10" }], [base, { ...ten, value_en: "" }],
    [base, fact("攻击力 +5", "Attack +5", "物理 50 · 物理 50", "Physical 50 · Physical 50")],
    [base, fact("攻击力 +5", "Attack +5", "物理 42%", "Physical 42%")],
    [base, fact("攻击力 +5", "Attack +5", "物理 41.5", "Physical 41.5")],
    [base, fact("攻击力 +5", "Attack +5", "物理 120（暂定）", "Physical 120 (tentative)")],
    [fact("攻击属性", "Attack types", "资料页和强化表不一致", "Base values conflict"), ten],
  ]) expect(guideUpgrades(sample, "weapon", source)).toBeNull();
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { fixtureEntryDetail } from "../api/fixtures";
import type { EntryDetailResponse, GuideSmithing } from "../api/types";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { guideSmithing } from "./guide-smithing";

const dataset = "reforged-guide";
const guide = "er:mechanic:reforged-guide-armament-upgrading";
const hewg = "er:npc:reforged-guide-smithing-master-hewg";
const source = "https://err.fandom.com/wiki/Armament_Upgrading";
const material = "er:material:reforged-guide-";

function sheet(): GuideSmithing {
  const tiers: GuideSmithing["tiers"] = [];
  for (const track of ["regular", "somber"] as const) {
    const span = track === "regular" ? 3 : 1;
    const prices = track === "regular"
      ? [200, 600, 1000, 1400, 2000, 2800, 3600, 4400, 50000]
      : [500, 1500, 2500, 3500, 5000, 6000, 8000, 10000, 12000, 50000];
    for (const [index, price] of prices.entries()) {
      const last = index === prices.length - 1;
      const slug = last ? "ancient-dragon-smithing-stone" : "smithing-stone-" + (index + 1);
      tiers.push({
        track, entity_id: material + (track === "regular" ? "" : "somber-") + slug,
        first_level: index * span + 1, last_level: index * span + (last ? 1 : span),
        per_level: last ? 1 : 3, unit_runes: price, requires_elden_beast: last,
      });
    }
  }
  return { revision: "2026-10-02 · r13856", source_url: source, guide_id: guide, tiers };
}

function detail(id = guide, data = sheet()): EntryDetailResponse {
  const fixture = fixtureEntryDetail("er:weapon:dark-moon-greatsword")!;
  return {
    ...fixture, guide_smithing: data,
    entry: { ...fixture.entry, entity_id: id, entity_type: id.split(":")[1]! },
  };
}

function mount(id = guide, data = sheet(), version: Partial<Pick<EntryDetailResponse, "build_id" | "data_version">> = {}) {
  const budget = guideSmithing({ ...detail(id, data), ...version }, dataset) as HTMLDetailsElement;
  document.body.append(budget);
  const field = (key: string) => budget.querySelector<HTMLSelectElement>(`.guide-smithing__${key}`)!;
  const select = (key: string, value: string | number) => {
    field(key).value = String(value);
    field(key).dispatchEvent(new Event("change", { bubbles: true }));
  };
  const quantity = (index: number) => budget.querySelectorAll("input")[index]!;
  const own = (index: number, amount: string | number) => {
    const input = quantity(index);
    input.focus();
    input.value = String(amount);
    input.dispatchEvent(new Event("input", { bubbles: true }));
    expect(document.activeElement).toBe(input);
  };
  const total = () => budget.querySelector('[role="status"]')!.textContent;
  const hint = () => budget.querySelector(".guide-smithing__hint")!.textContent;
  const reset = () => budget.querySelector<HTMLButtonElement>(".guide-smithing__reset")!;
  const expand = () => {
    budget.open = true;
    budget.dispatchEvent(new Event("toggle"));
  };
  return { budget, field, select, quantity, own, total, hint, reset, expand };
}

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  setLocale("zh", false);
  document.body.replaceChildren();
});

describe("Reforged upgrade budget", () => {
  it("quotes the two reviewed routes, links the actual materials, and qualifies Hewg's prices", () => {
    const { budget, field, select, total } = mount();
    expect(budget.open).toBe(true);
    expect(field("target").value).toBe("25");
    expect(total()).toContain("194,000 卢恩");
    expect(total()).toContain("共需 73 块 · 缺 73 块");
    const links = () => Array.from(budget.querySelectorAll<HTMLAnchorElement>("tbody a"), a => a.hash);
    expect(links()).toEqual(sheet().tiers.slice(0, 9).map(row => entryHash(row.entity_id)));
    expect(budget.querySelector(`a[href="${entryHash(hewg)}"]`)).toBeTruthy();
    expect(budget.textContent).toContain("完成对应阶强化");
    expect(budget.textContent).toContain("击败艾尔登之兽后才能无限购买");
    expect(budget.textContent).toContain("折扣或额外费用");
    const citation = budget.querySelector(`a[href="${source}"]`);
    expect(citation?.textContent).toContain("r13856");
    expect(citation?.closest("details")?.open).toBe(false);
    expect(citation?.closest("details")?.querySelector("summary")?.textContent).toBe("来源");
    expect(budget.querySelectorAll("p.guide-smithing__note")[1]?.textContent).toBe("按修古原价估算，不含折扣或额外费用。");
    select("track", "somber");
    expect(field("target").value).toBe("10");
    expect(total()).toContain("197,000 卢恩");
    expect(total()).toContain("共需 28 块 · 缺 28 块");
    expect(links()).toEqual(sheet().tiers.slice(9).map(row => entryHash(row.entity_id)));
  });

  it("charges only the requested levels, applies surplus at its own tier, and remembers each track", () => {
    const { select, field, total, own, quantity, budget } = mount();
    select("current", 2);
    select("target", 5);
    expect(total()).toContain("4,200 卢恩");
    expect(budget.querySelectorAll("tbody tr")).toHaveLength(2);
    own(0, 2);
    own(1, 8);
    expect(total()).toContain("200 卢恩");
    expect(total()).toContain("共需 9 块 · 缺 1 块");
    select("track", "somber");
    select("current", 8);
    expect(total()).toContain("86,000 卢恩");
    own(0, 3);
    expect(total()).toContain("50,000 卢恩");
    select("track", "regular");
    expect([field("current").value, field("target").value]).toEqual(["2", "5"]);
    expect([quantity(0).value, quantity(1).value]).toEqual(["2", "8"]);
    budget.querySelector("button")!.click();
    expect(total()).toContain("4,200 卢恩");
    select("track", "somber");
    expect(total()).toContain("50,000 卢恩");
    own(1, 1);
    expect(total()).toContain("补购约 0 卢恩");
    select("current", 10);
    expect(field("target").options).toHaveLength(1);
    expect(budget.querySelector("table")!.hidden).toBe(true);
    expect(total()).toContain("无需材料");
  });

  it("uses the sheet's per-level quantity and price and avoids misleading totals on invalid input", () => {
    const data = sheet();
    data.tiers[0]!.unit_runes = 201;
    data.tiers[0]!.per_level = 2;
    const { select, total, quantity, own } = mount(guide, data);
    select("target", 1);
    expect(total()).toContain("402 卢恩");
    for (const bad of [-1, 1.5, Number.MAX_SAFE_INTEGER + 1]) {
      own(0, bad);
      expect(quantity(0).getAttribute("aria-invalid")).toBe("true");
      expect(total()).toBe("已有数量请填 0 或正整数。");
    }
    own(0, "");
    expect(quantity(0).getAttribute("aria-invalid")).toBe("false");
    expect(total()).toContain("402 卢恩");
  });

  it("restores both tracks after a material visit and a language switch, without sharing the material's plan", () => {
    const first = mount();
    expect(first.reset().hidden).toBe(true);
    expect(first.hint()).toBe("");
    expect(sessionStorage.length).toBe(0);
    first.select("current", 2);
    first.select("target", 5);
    first.own(0, 2);
    first.own(1, 8);
    first.select("track", "somber");
    first.select("current", 8);
    first.own(0, 3);
    first.select("track", "regular");
    expect(first.hint()).toContain("已暂存到本标签页");
    first.budget.remove();

    const stoneId = material + "smithing-stone-2";
    const stone = mount(stoneId);
    expect(stone.budget.querySelector("table")).toBeNull();
    stone.expand();
    expect([stone.field("current").value, stone.field("target").value]).toEqual(["3", "6"]);
    expect(stone.total()).toContain("5,400 卢恩");
    stone.own(0, 2);
    stone.budget.remove();

    setLocale("en", false);
    const back = mount();
    expect(back.hint()).toContain("Restored the upgrade budget for this tab");
    expect([back.field("current").value, back.field("target").value]).toEqual(["2", "5"]);
    expect([back.quantity(0).value, back.quantity(1).value]).toEqual(["2", "8"]);
    expect(back.total()).toContain("200 runes");
    back.select("track", "somber");
    back.budget.remove();
    const reload = mount();
    expect(reload.field("track").value).toBe("somber");
    expect(reload.field("current").value).toBe("8");
    expect(reload.total()).toContain("50,000 runes");
    reload.reset().click();
    expect(document.activeElement).toBe(reload.field("track"));
    expect(reload.reset().hidden).toBe(true);
    expect(reload.field("track").value).toBe("regular");
    expect(reload.total()).toContain("194,000 runes");
    expect(mount().hint()).toBe("");
    reload.select("track", "somber");
    expect(reload.total()).toContain("197,000 runes");
    const revisit = mount(stoneId);
    revisit.expand();
    expect(revisit.total()).toContain("4,200 runes");
    revisit.select("track", "somber");
    revisit.reset().click();
    expect(revisit.total()).toContain("5,400 runes");
  });

  it("isolates the build, catalog version and sheet revision, and only saves valid input", () => {
    const version = { build_id: "a", data_version: "v1" };
    const first = mount(guide, sheet(), version);
    first.own(0, 2);
    first.own(0, -1);
    expect(mount(guide, sheet(), { ...version, build_id: "b" }).quantity(0).value).toBe("");
    expect(mount(guide, sheet(), { ...version, data_version: "v2" }).quantity(0).value).toBe("");
    expect(mount(guide, { ...sheet(), revision: "r2" }, version).quantity(0).value).toBe("");
    const reload = mount(guide, sheet(), version);
    expect(reload.quantity(0).value).toBe("2");
    expect(reload.hint()).toContain("已恢复本标签页的强化预算");
    const clear = reload.budget.querySelector<HTMLButtonElement>(".guide-smithing__clear")!;
    clear.focus();
    clear.click();
    expect(document.activeElement).toBe(reload.quantity(0));
    expect(sessionStorage.length).toBe(0);
    const unknown = mount(guide, sheet(), { build_id: "" });
    unknown.own(0, 2);
    expect(sessionStorage.length).toBe(0);
    expect(unknown.hint()).toContain("刷新后不保留");
  });

  it("drops corrupt or out-of-range drafts without disturbing unrelated records", () => {
    mount().own(0, 2);
    const key = sessionStorage.key(0)!;
    const saved = JSON.parse(sessionStorage.getItem(key)!);
    sessionStorage.setItem("other-entry", "keep");
    for (const bad of [
      "{", "null", JSON.stringify({ ...saved, track: "unknown" }),
      JSON.stringify({ ...saved, plans: { ...saved.plans, regular: { from: 3, to: 1 } } }),
      JSON.stringify({ ...saved, plans: { ...saved.plans, somber: { from: 0, to: 11 } } }),
      JSON.stringify({ ...saved, owned: { unknown: 1 } }),
      ...[-1, 1.5, "3", Number.MAX_SAFE_INTEGER + 1].map(amount =>
        JSON.stringify({ ...saved, owned: { [material + "smithing-stone-1"]: amount } })),
    ]) {
      sessionStorage.setItem(key, bad);
      const fresh = mount();
      expect(fresh.hint()).toBe("");
      expect(fresh.total()).toContain("194,000 卢恩");
      expect(sessionStorage.getItem(key)).toBeNull();
      fresh.budget.remove();
    }
    expect(sessionStorage.getItem("other-entry")).toBe("keep");
  });

  it.each(["blocked", "quota"])("keeps the calculator and reset usable if session storage fails (%s)", failure => {
    const fail = () => { throw new DOMException("Storage unavailable"); };
    if (failure === "blocked") vi.spyOn(window, "sessionStorage", "get").mockImplementation(fail);
    else {
      mount().own(0, 1);
      vi.spyOn(Storage.prototype, "setItem").mockImplementation(fail);
    }
    const state = mount();
    state.own(0, 2);
    expect(state.total()).toContain("193,600 卢恩");
    expect(state.hint()).toContain("刷新后不保留");
    if (failure === "quota") expect(sessionStorage.length).toBe(0);
    state.reset().click();
    expect(state.total()).toContain("194,000 卢恩");
  });

  it.each([
    [hewg, "regular", "0", "25"],
    [material + "smithing-stone-6", "regular", "15", "18"],
    [material + "somber-smithing-stone-7", "somber", "6", "7"],
    [material + "ancient-dragon-smithing-stone", "regular", "24", "25"],
    [material + "somber-ancient-dragon-smithing-stone", "somber", "9", "10"],
  ])("starts collapsed on %s and opens the relevant track and levels", (id, track, current, target) => {
    setLocale("en", false);
    const { budget, field, quantity } = mount(id);
    expect(budget.open).toBe(false);
    expect(budget.querySelector("table")).toBeNull();
    expect(budget.querySelector("summary")?.textContent).toBe("Weapon upgrade budget");
    budget.open = true;
    budget.dispatchEvent(new Event("toggle"));
    expect([field("track").value, field("current").value, field("target").value]).toEqual([track, current, target]);
    expect(quantity(0).getAttribute("aria-label")).toContain("owned");
    expect(budget.textContent).toContain("Elden Beast");
    expect(budget.querySelector(`a[href="${entryHash(id)}"]`)).toBeNull();
  });

  it("omits unrelated entries, missing sheets and mismatched or incomplete tables", () => {
    expect(guideSmithing(detail(), "eldenring")).toBeNull();
    expect(guideSmithing(detail("er:material:reforged-guide-other"), dataset)).toBeNull();
    expect(guideSmithing({ ...detail(), guide_smithing: null }, dataset)).toBeNull();
    const changes: ((data: GuideSmithing) => void)[] = [
      data => { data.source_url = "https://other.example.org"; },
      data => { data.guide_id = "er:mechanic:foreign-guide-upgrading"; },
      data => { data.tiers.pop(); },
      data => { data.tiers[1]!.first_level = 3; },
      data => { data.tiers[1]!.entity_id = data.tiers[0]!.entity_id; },
      data => { data.tiers[8]!.requires_elden_beast = false; },
      data => { data.tiers[9]!.unit_runes = -1; },
      data => { data.tiers[9]!.per_level = 3.5; },
    ];
    for (const change of changes) {
      const data = sheet();
      change(data);
      expect(guideSmithing(detail(guide, data), dataset)).toBeNull();
    }
  });
});

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { ApiClient } from "../api/client";
import { fixtureEntryDetail } from "../api/fixtures";
import type { DetailStat } from "../api/types";
import { attributes, matrixFields, type MatrixRow, type WeaponMatrix } from "../api/weapon-matrix";
import { panelHistory, type PanelHistory } from "../entry-reading";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { growthChart, matrixCells } from "./matrix-table";
import { mountEntryDetailPage } from "./page";
import { mountWeaponMatrix } from "./weapon-matrix";
import { workshopAffinities } from "./workshop-affinities";

const id = "er:weapon:1";
function zeros(fields: readonly string[]) {
  return Object.fromEntries(fields.map(field => [field, 0]));
}
function matrix(): WeaponMatrix {
  const rows: MatrixRow[] = [];
  const affinities = ["standard", "heavy"];
  const levels = [0, 1, 2, 3];
  for (const affinity of affinities) {
    for (const level of levels) {
      const index = rows.length + 1;
      rows.push({
        member_id: id, affinity, upgrade_level: level, applicability: "recorded",
        fact_id: "matrix:" + String(index).padStart(64, "0"),
        attack_power: { ...zeros(matrixFields.attack_power), physical: 100 + index },
        requirements: { ...zeros(attributes), strength: 12 },
        scaling_grades: { ...Object.fromEntries(attributes.map(key => [key, "-"])), strength: "D" },
        scaling_coefficients: { ...zeros(attributes), strength: .3 + index / 100, dexterity: .01 },
        status_buildup: zeros(matrixFields.status_buildup), not_applicable_fields: [],
      });
    }
  }
  return {
    entity_id: id, build_id: "b1", dataset_id: "eldenring", game_version: "1.17.1", context: "shared",
    availability: "available", rows, affinities, upgrade_levels: levels,
  };
}

const initial = { affinity: "standard", level: 0 };
const stat = { context: "shared" as const, game_version: "1.17.1", affinity: "standard", upgrade_level: 0, attack_power: { physical: 101 } };

function article(data: WeaponMatrix, row: MatrixRow) {
  const detail = fixtureEntryDetail("er:weapon:dark-moon-greatsword");
  detail.entry.entity_id = id;
  detail.build_id = data.build_id;
  detail.sections = [{
    kind: "weapon", availability: "available", context: {}, source_refs: [],
    data: { equipment_type: "weapon", detail_kind: "weapon", available_affinities: data.affinities,
      available_upgrade_levels: data.upgrade_levels, stats: [{ ...stat, ...row }] },
  }];
  return detail;
}

async function openArticleMatrix(root: HTMLElement) {
  await vi.waitFor(() => expect(root.querySelector("#section-weapon > details.weapon-workshop")).not.toBeNull());
  const workshop = root.querySelector<HTMLDetailsElement>("#section-weapon > details.weapon-workshop")!;
  if (!workshop.open) workshop.querySelector<HTMLElement>(":scope > summary")!.click();
  await vi.waitFor(() => expect(workshop.querySelector(".weapon-matrix")).not.toBeNull());
  const panel = workshop.querySelector<HTMLDetailsElement>(".weapon-matrix")!;
  if (!panel.open) panel.querySelector<HTMLElement>(":scope > summary")!.click();
  await vi.waitFor(() => expect(panel.querySelector("table")).not.toBeNull());
  return panel;
}

function checkedAffinity(root: HTMLElement) {
  return root.querySelector<HTMLInputElement>(".weapon-affinity-selector input[type=radio]:checked")?.value;
}

async function pendingArticle(owner = "eldenring") {
  const data = matrix();
  data.dataset_id = owner;
  const api = new ApiClient({ datasetId: owner, fetcher: async () => Response.json(data) });
  let finish!: (value: ReturnType<typeof article>) => void;
  const delayed = new Promise<ReturnType<typeof article>>(resolve => { finish = resolve; });
  const read = vi.spyOn(api, "entryDetail").mockReturnValueOnce(delayed);
  const root = document.createElement("main");
  document.body.append(root);
  const onConfiguration = vi.fn();
  const url = location.href;
  const old = history.state;
  history.replaceState({}, "", (owner === "eldenring" ? "" : "?dataset=" + owner) + entryHash(id));
  const dispose = mountEntryDetailPage(root, {
    api, entityId: id, initialDetail: article(data, data.rows[0]!), query: new URLSearchParams(),
    currentUrl: () => location.href, navigate: vi.fn(), matrixAvailable: Promise.resolve(true), onConfiguration,
  });
  onTestFinished(() => {
    dispose();
    history.replaceState(old, "", url);
  });
  const panel = await openArticleMatrix(root);
  const choose = (key: string) => panel.querySelector<HTMLButtonElement>(`.matrix-select[data-key="${key}"]`)!;
  const complete = async (row: number) => {
    finish(article(data, data.rows[row]!));
    await delayed;
  };
  return { api, root, panel, read, onConfiguration, choose, data, complete };
}

let controller = new AbortController();
function setup(data = matrix(), shield = false, initialStat: DetailStat = stat, views?: PanelHistory) {
  const fetcher = vi.fn<typeof fetch>(async () => Response.json(data));
  const api = new ApiClient({ fetcher });
  const section = document.createElement("section");
  document.body.append(section);
  const select = vi.fn();
  const state = mountWeaponMatrix(section, {
    api, id, build: "b1", version: "1.17.1", title: shield ? "Shield" : "示例剑", initial, initialStat,
    compare: () => document.createElement("button"),
    signal: controller.signal, select, shield, views,
  });
  const open = async () => {
    section.querySelector("details")!.open = true;
    await vi.waitFor(() => expect(section.querySelector("table")).toBeTruthy());
  };
  const click = (selector: string) => section.querySelector<HTMLButtonElement>(selector)!.click();
  return { api, section, click, fetcher, state, open, select };
}

afterEach(() => {
  controller.abort();
  controller = new AbortController();
  setLocale("zh", false);
  document.body.replaceChildren();
});

const guard = { physical: 100, magic: 45, fire: 101.25, lightning: 0, holy: 105 };
const shieldStat: DetailStat = { ...stat, guard_absorption: guard, guard_boost: 60.72 };

function shieldMatrix(): WeaponMatrix {
  const data = matrix();
  data.equipment_type = "shield";
  for (const row of data.rows) {
    const heavy = row.affinity === "heavy";
    row.guard_absorption = { ...guard, magic: heavy ? 47.5 : 45 };
    row.guard_boost = heavy ? 55.5 : row.upgrade_level ? 62.25 : 60.72;
  }
  return data;
}

describe("shield guard matrices", () => {
  it("retains exact guard parameters and fact identity while changing affinity and level from a single batch", async () => {
    const data = shieldMatrix();
    const { section, click, open, select, state, fetcher } = setup(data, true, shieldStat);
    expect(fetcher).not.toHaveBeenCalled();
    expect(section.querySelector(".weapon-matrix summary")?.textContent).toBe("各质变与强化等级数值表");
    await open();
    expect(section.querySelector(".weapon-matrix summary")?.textContent).toBe("各质变与强化等级数值表");
    expect(section.querySelector('select, [data-axis="growth"], .matrix-chart')).toBeNull();
    expect([...section.querySelectorAll("thead th")].map(th => th.textContent))
      .toEqual(["质变", "物理", "魔力", "火焰", "雷电", "圣", "防御强度"]);
    expect([...section.querySelectorAll(".matrix-selected td")].map(td => td.textContent))
      .toEqual(["100%", "45%", "101.25%", "0%", "105%", "60.72 点"]);
    expect(section.querySelector<HTMLTableCellElement>(".matrix-selected td:last-child")?.title).toBe("60.72 点");
    expect(section.querySelector<HTMLElement>(".matrix-selected")?.dataset).toMatchObject({
      member: id, fact: data.rows[0]!.fact_id,
    });
    expect(section.textContent).toContain("表中减伤率可能超过 100%，实战减伤尚未核实。");
    expect(section.querySelectorAll(".matrix-note")).toHaveLength(1);
    expect(section.textContent).not.toMatch(/这些组合在游戏中|1\.17\.1/);
    const pin = section.querySelector<HTMLButtonElement>(".matrix-pin[data-key=standard]")!;
    pin.focus();
    pin.click();
    expect(document.activeElement).toBe(section.querySelector(".matrix-reference .matrix-pin"));
    expect(section.querySelector("td:not(:last-child) small")).toBeNull();
    expect(section.querySelector("tr:has([data-key=heavy]) td:nth-child(3)")?.textContent).toBe("47.5%");
    expect(section.textContent).not.toContain("百分点");
    expect(section.querySelector(".matrix-down")?.textContent).toBe("−5.22 点");
    click(".matrix-select[data-key=heavy]");
    expect(select).toHaveBeenCalledWith(expect.objectContaining({ affinity: "heavy", level: 0 }));
    expect(section.querySelector(".matrix-selected .matrix-select")?.textContent).toBe("普通");
    state.update({ affinity: "heavy", level: 0 }, { ...shieldStat, affinity: "heavy",
      guard_absorption: { ...guard, magic: 47.5 }, guard_boost: 55.5 });
    expect(section.querySelector(".matrix-selected .matrix-select")?.textContent).toBe("厚重");
    click("[data-axis=level]");
    expect(section.querySelector(".matrix-reference")).toBeNull();
    expect(section.querySelectorAll("tbody tr")).toHaveLength(4);
    click('.matrix-select[data-key="3"]');
    expect(select).toHaveBeenLastCalledWith(expect.objectContaining({ affinity: "heavy", level: 3 }));
    expect(fetcher).toHaveBeenCalledOnce();
  });

  it("keeps missing guard values, inapplicable fields and ambiguous members separate", async () => {
    setLocale("en", false);
    const data = shieldMatrix();
    data.availability = "partial";
    const base = data.rows[0]!;
    base.guard_absorption = { ...guard, magic: null, fire: null };
    base.guard_boost = null;
    base.not_applicable_fields = ["guard_absorption.fire", "guard_boost"];
    const other = data.rows[4]!;
    other.applicability = "ambiguous";
    other.guard_absorption = Object.fromEntries(matrixFields.attack_power.map(key => [key, null]));
    other.guard_boost = other.fact_id = null;
    const { section, open } = setup(data, true, { ...shieldStat, guard_absorption: base.guard_absorption, guard_boost: null });
    await open();
    expect(section.querySelector("caption")?.textContent).toContain("Guard Boost");
    expect([...section.querySelectorAll(".matrix-selected td")].map(td => td.textContent))
      .toEqual(["100%", "Unknown", "N/A", "0%", "105%", "N/A"]);
    expect(section.textContent).toContain("Ambiguous variant");
    expect(section.querySelectorAll("[data-fact]")).toHaveLength(1);
    expect(section.querySelectorAll(".matrix-select")).toHaveLength(1);
    expect(section.querySelector("td small")).toBeNull();
  });

  it("restores a pinned level and discards a saved scaling chart on shields", async () => {
    setLocale("en", false);
    const currentUrl = window.location.href;
    const old = window.history.state;
    try {
      window.history.replaceState({}, "", entryHash(id));
      const views = panelHistory(document.body, "eldenring", "b1", id, window.history, window.location);
      views.write("matrix", { axis: "growth", attribute: "strength", metric: "attack_power", open: true, pinned: "1" });
      const first = setup(shieldMatrix(), true, shieldStat, views);
      await vi.waitFor(() => expect(first.section.querySelector("table")).toBeTruthy());
      expect(first.section.querySelector('.matrix-views [aria-pressed="true"]')?.textContent).toBe("Affinities");
      expect(first.section.querySelector(".matrix-chart, .matrix-reference")).toBeNull();
      first.click(".matrix-pin[data-key=heavy]");
      expect(first.section.querySelector(".matrix-selected td:nth-child(3)")?.textContent).toBe("45%");
      expect(first.section.querySelector("td:not(:last-child) small")).toBeNull();
      expect(first.section.textContent).not.toMatch(/\bpp\b|percentage points/i);
      first.click("[data-axis=level]");
      first.click('.matrix-pin[data-key="1"]');
      first.section.remove();
      const back = setup(shieldMatrix(), true, shieldStat, views);
      await vi.waitFor(() => expect(back.section.querySelector(".matrix-reference")).toBeTruthy());
      expect(back.section.querySelector(".matrix-reference .matrix-select")?.textContent).toBe("+1");
      expect(back.section.querySelector(".matrix-selected .matrix-down")?.textContent).toBe("−1.53 pts");
    } finally {
      window.history.replaceState(old, "", currentUrl);
    }
  });

  it("does not compare mismatched defense values or coordinates, even if attack values agree", async () => {
    const { section, open, state } = setup(shieldMatrix(), true, shieldStat);
    await open();
    for (const change of [{ guard_boost: 60 }, { guard_absorption: { ...guard, holy: 100 } }, { upgrade_level: 1 }]) {
      state.update(initial, { ...shieldStat, ...change });
      expect(section.querySelector("table")).toBeNull();
      expect(section.textContent).toContain("数值与装备详情不符，无法对照。");
      state.update(initial, shieldStat);
      expect(section.querySelector("table")).toBeTruthy();
    }
  });

  it.each([false, true])("will not read a different equipment type when shield mode is %s", async shield => {
    const { section } = setup(shield ? matrix() : shieldMatrix(), shield, shieldStat);
    section.querySelector("details")!.open = true;
    await vi.waitFor(() => expect(section.textContent).toContain("暂无可核对的配置"));
    expect(section.querySelector("table, .matrix-views")).toBeNull();
  });
});

function chooseMeasure(root: Element, value: string) {
  const select = root.querySelector<HTMLSelectElement>(".matrix-controls select")!;
  select.focus();
  select.value = value;
  expect(select.value).toBe(value);
  select.dispatchEvent(new Event("change"));
  return select;
}

describe("single-stat affinity comparisons", () => {
  it("同级质变换档时保留对照位置，核实前禁用旧选项，读取失败后能用键盘重试", async () => {
    const previousVisit = { url: location.href, state: history.state };
    onTestFinished(() => history.replaceState(previousVisit.state, "", previousVisit.url));
    history.replaceState({}, "", entryHash(id));
    const data = matrix();
    data.equipment_type = "weapon";
    data.upgrade_levels = [0];
    data.rows = data.rows.filter(row => !row.upgrade_level);
    const reply = {
      matrix: data,
      options: data.rows.map(({ affinity, fact_id }) => ({
        affinity, fact_id, source_revision: "current", media: [], ashes: null, attack_scaling: null,
      })),
    };
    const host = document.createElement("section");
    document.body.append(host);
    const api = new ApiClient();
    const read = vi.spyOn(api, "affinityOptions").mockResolvedValue(reply);
    const select = vi.fn();
    const views = panelHistory(document.body, "eldenring", data.build_id, id, history, location);
    const attach = () => workshopAffinities(host, api, data.build_id, data.affinities, controller.signal, select, undefined, views);
    const update = attach();
    const current = (index: number) => ({
      config: { id, level: 0, affinity: data.rows[index]!.affinity },
      stat: { ...stat, ...data.rows[index]! }, points: null, revision: "current",
    });
    update(current(0));
    const panel = host.querySelector("details")!;
    const summary = panel.querySelector("summary")!;
    panel.open = true;
    await vi.waitFor(() => expect(host.querySelector("button")?.textContent).toBe("厚重"));
    const previous = host.querySelector("button")!;
    previous.focus();
    previous.click();
    expect(select).toHaveBeenCalledWith("heavy");
    update(null);
    expect(panel.hidden).toBe(false);
    expect(panel.open).toBe(true);
    expect(document.activeElement).toBe(summary);
    expect(previous.isConnected).toBe(true);
    expect(panel.querySelector<HTMLElement>(":scope > div")!.inert).toBe(true);
    previous.click();
    expect(select).toHaveBeenCalledOnce();
    read.mockRejectedValueOnce(new Error("offline"));
    update(current(1));
    expect(previous.isConnected).toBe(true);
    await vi.waitFor(() => expect(host.querySelector("button")?.textContent).toBe("重试"));
    const retry = host.querySelector("button")!;
    retry.focus();
    retry.click();
    await vi.waitFor(() => expect(host.querySelector("button")?.textContent).toBe("普通"));
    expect(document.activeElement).toBe(summary);
    expect(panel.querySelector<HTMLElement>(":scope > div")!.inert).toBe(false);
    expect(panel.querySelector("strong")?.textContent).toBe("厚重（当前）");
    expect(views.read("workshopAffinities")).toBe(true);
    const attempted = host.querySelector("button")!;
    attempted.focus();
    attempted.click();
    expect(select).toHaveBeenLastCalledWith("standard");
    update(null);
    update(current(1));
    await vi.waitFor(() => expect(host.querySelector("button")).not.toBe(attempted));
    const restored = host.querySelector("button")!;
    expect(restored.textContent).toBe("普通");
    expect(document.activeElement).toBe(restored);
    restored.click();
    update(null);
    update(current(0));
    await vi.waitFor(() => expect(panel.querySelector("strong")?.textContent).toBe("普通（当前）"));
    expect(document.activeElement).toBe(panel.querySelector("strong"));
    expect(panel.querySelector("strong")!.tabIndex).toBe(-1);
    const outside = document.createElement("button");
    host.append(outside);
    panel.querySelector("button")!.click();
    update(null);
    outside.focus();
    update(current(1));
    await vi.waitFor(() => expect(panel.querySelector("strong")?.textContent).toBe("厚重（当前）"));
    expect(document.activeElement).toBe(outside);
    outside.remove();
    update();
    expect(panel.hidden).toBe(true);
    expect(host.querySelector("button")).toBeNull();
    panel.remove();
    attach()(current(1));
    const reopened = host.querySelector("details")!;
    expect(reopened.open).toBe(true);
    await vi.waitFor(() => expect(reopened.querySelector("strong")?.textContent).toBe("厚重（当前）"));
    reopened.open = false;
    await vi.waitFor(() => expect(views.read("workshopAffinities")).toBe(false));
  });

  it("distinguishes fire affinities and omits a second copy of the value relative to zero", async () => {
    const data = matrix();
    for (const [key, fire, strength, faith] of [["fire", 163.856, .34, 0], ["flame_art", 186.466, .16, .34]] as const) {
      data.affinities.push(key);
      const source = data.rows[0]!;
      data.rows.push({ ...source, affinity: key, fact_id: "matrix:" + (faith ? "c" : "f").repeat(64),
        attack_power: { ...source.attack_power, fire },
        scaling_coefficients: { ...source.scaling_coefficients, strength, faith } });
    }
    const { section, open, click } = setup(data);
    await open();
    chooseMeasure(section, "attack_power.fire");
    expect(section.querySelector("tbody td")?.textContent).toBe("186.466");
    expect(section.querySelector("caption")?.textContent).toBe("+0");
    expect(section.querySelector("caption")?.hidden).toBe(true);
    expect(section.querySelector("td small")).toBeNull();
    expect(section.querySelector(".matrix-select[data-key=flame_art]")?.textContent).toBe("焰术（信仰）");
    expect(section.querySelector(".matrix-select[data-key=fire]")?.textContent).toBe("火焰（力气）");
    click(".matrix-pin[data-key=fire]");
    expect(section.querySelector("caption")?.hidden).toBe(false);
    expect(section.querySelector(".matrix-up")?.textContent).toBe("+22.61");
    expect(section.querySelector(".matrix-down")?.textContent).toBe("−163.856");
    click(".matrix-pin[data-key=heavy]");
    expect(section.querySelector("td small")).toBeNull();
  });

  it("shows only same-level leaders and real deltas, keeping the confirmed selection until the article changes", async () => {
    const data = matrix();
    data.rows[4]!.attack_power.physical = 105.25;
    data.rows[5]!.attack_power.physical = 99;
    const { section, open, state, click, select, fetcher } = setup(data);
    await open();
    const scroll = section.querySelector<HTMLElement>(".matrix-scroll")!;
    scroll.scrollTop = 90;
    scroll.scrollLeft = 10;
    const measure = chooseMeasure(section, "attack_power.physical");
    expect(document.activeElement).toBe(measure);
    expect(section.querySelector(".matrix-scroll")?.scrollTop).toBe(0);
    expect(section.querySelectorAll("thead th")).toHaveLength(2);
    expect(section.querySelector("caption")?.textContent).toBe("+0 · 相对 普通 101");
    const first = () => section.querySelector("tbody tr")!;
    expect(first().querySelector(".matrix-peak")?.textContent).toBe("已知最高");
    expect(first().querySelector("td")?.textContent).toBe("105.25+4.25");
    expect(select).not.toHaveBeenCalled();
    const peak = first().querySelector<HTMLButtonElement>(".matrix-select")!;
    expect(peak.getAttribute("aria-label")).toBe("查看厚重 +0 · 已知最高");
    peak.focus();
    peak.click();
    expect(select).toHaveBeenCalledWith(expect.objectContaining({ affinity: "heavy", level: 0 }));
    expect(section.querySelector(".matrix-selected td")?.textContent).toBe("101");
    expect(section.querySelector(".matrix-reference")).toBeNull();
    state.update({ affinity: "heavy", level: 0 }, { ...stat, ...data.rows[4] });
    expect(document.activeElement).toBe(first().querySelector(".matrix-select"));
    expect(section.querySelector(".matrix-reference .matrix-select")?.textContent).toBe("普通");
    expect(first().matches(".matrix-selected")).toBe(true);
    expect(first().querySelector("td")?.textContent).toBe("105.25+4.25");
    state.update({ affinity: "heavy", level: 1 }, { ...stat, ...data.rows[5] });
    expect(first().querySelector(".matrix-select")?.textContent).toBe("普通");
    expect(section.querySelector("caption")?.textContent).toBe("+1 · 相对 普通 102");
    expect(section.querySelector(".matrix-selected td")?.textContent).toBe("99−3");
    chooseMeasure(section, "attack_power");
    expect(section.querySelector(".matrix-peak")).toBeNull();
    expect(section.querySelectorAll("thead th")).toHaveLength(6);
    expect(section.querySelector(".matrix-reference")).not.toBeNull();
    click(".matrix-pin[data-key=standard]");
    expect(section.querySelector(".matrix-reference, td small")).toBeNull();
    expect(fetcher).toHaveBeenCalledOnce();
  });

  it("groups tied coefficients and ignores foreign, ambiguous and missing variants", async () => {
    setLocale("en", false);
    const data = matrix();
    data.availability = "partial";
    const heavy = data.rows[4]!;
    heavy.scaling_coefficients.strength = 0.4967999999999999;
    data.affinities.push("keen", "cold", "blood", "fire");
    data.rows.push(
      { ...heavy, affinity: "keen", fact_id: "matrix:" + "a".repeat(64),
        scaling_coefficients: { ...heavy.scaling_coefficients, strength: 0.4968000000000001 } },
      { ...heavy, affinity: "cold", fact_id: null, applicability: "ambiguous",
        scaling_coefficients: { ...heavy.scaling_coefficients, strength: 5 } },
      { ...heavy, affinity: "blood", member_id: "er:weapon:2", fact_id: "matrix:" + "b".repeat(64),
        scaling_coefficients: { ...heavy.scaling_coefficients, strength: 10 } },
    );
    const { section, open, click, select } = setup(data);
    await open();
    const measure = chooseMeasure(section, "scaling_coefficients.strength");
    expect(measure.selectedOptions[0]?.text).toBe("Strength · Scaling");
    expect(section.querySelectorAll(".matrix-peak")).toHaveLength(2);
    expect(section.querySelector(".matrix-peak")?.textContent).toContain("Tied");
    expect([...section.querySelectorAll(".matrix-select")].map(button => button.textContent))
      .toEqual(["Heavy", "Keen", "Standard"]);
    expect(section.querySelector("td")?.textContent).toBe("D\u20020.4968+0.1868");
    expect(section.textContent).toContain("Ambiguous variant");
    expect(section.textContent).toContain("Not recorded");
    click(".matrix-pin[data-key=heavy]");
    expect(section.querySelector("tbody tr:nth-child(2) td small")).toBeNull();
    click("tbody tr:nth-child(2) .matrix-select");
    expect(select).toHaveBeenCalledWith(expect.objectContaining({ affinity: "keen", level: 0 }));
  });

  it("distinguishes zero, a sole measurement, omitted fields and a missing baseline without inventing a peak", async () => {
    const data = matrix();
    data.availability = "partial";
    data.rows[0]!.status_buildup.frost = null;
    data.rows[4]!.status_buildup.frost = 65;
    data.rows[0]!.status_buildup.bleed = data.rows[4]!.status_buildup.bleed = null;
    data.rows[4]!.not_applicable_fields.push("status_buildup.bleed");
    const { section, open } = setup(data);
    await open();
    for (const [field, message, values] of [
      ["poison", "已知值均为 0", ["0", "0"]],
      ["frost", "仅一项有记录", ["未收录", "65"]],
      ["bleed", "暂无已知值", ["未收录", "不适用"]],
    ] as const) {
      chooseMeasure(section, "status_buildup." + field);
      expect(section.querySelector("caption")?.textContent).toContain(message);
      expect([...section.querySelectorAll("td")].map(td => td.textContent)).toEqual(values);
      expect(section.querySelector(".matrix-peak, td small")).toBeNull();
    }
  });

  it("restores the chosen status only for the same history scope and drops invalid targets", async () => {
    const url = location.href;
    const old = history.state;
    onTestFinished(() => history.replaceState(old, "", url));
    history.replaceState({}, "", entryHash(id));
    const views = panelHistory(document.body, "eldenring", "b1", id, history, location);
    const data = matrix();
    data.rows[4]!.status_buildup.bleed = 55;
    const first = setup(data, false, stat, views);
    await first.open();
    chooseMeasure(first.section, "status_buildup.bleed");
    first.click("button[data-axis=level]");
    expect(first.section.querySelector("optgroup, .matrix-peak")).toBeNull();
    first.click("button[data-axis=affinity]");
    expect(first.section.querySelector("tbody td")?.textContent).toBe("55");
    expect(first.section.querySelector(".matrix-up")).toBeNull();
    first.section.remove();
    expect(panelHistory(document.body, "eldenring", "b2", id, history, location).read("matrix")).toBeUndefined();
    expect(panelHistory(document.body, "convergence", "b1", id, history, location).read("matrix")).toBeUndefined();
    const back = setup(data, false, stat, views);
    await vi.waitFor(() => expect(back.section.querySelector(".matrix-peak")).not.toBeNull());
    expect(back.section.querySelector("select")?.value).toBe("status_buildup.bleed");
    back.section.remove();
    views.write("matrix", { ...views.read("matrix")!, target: "physical" });
    const invalid = setup(data, false, stat, views);
    await vi.waitFor(() => expect(invalid.section.querySelector("select")?.value).toBe("status_buildup"));
    expect(invalid.section.querySelectorAll("thead th")).toHaveLength(8);
  });

  it("lets the confirmed row cancel a pending peak choice, and ignores stale controls after a library change", async () => {
    const { api, panel, choose, read, complete, onConfiguration } = await pendingArticle();
    chooseMeasure(panel, "attack_power.physical");
    choose("heavy").click();
    choose("standard").click();
    await complete(4);
    expect(read.mock.calls[0]?.[2]?.aborted).toBe(true);
    expect(onConfiguration).not.toHaveBeenCalled();
    expect(panel.querySelector(".matrix-selected td")?.textContent).toBe("101");
    api.setDataset("convergence");
    choose("heavy").click();
    expect(read).toHaveBeenCalledOnce();
  });

  it("commits a peak through the article, keeping its URL, keyboard focus and original value in sync", async () => {
    const { panel, choose, complete, onConfiguration, root } = await pendingArticle();
    chooseMeasure(panel, "attack_power.physical");
    const peak = choose("heavy");
    peak.focus();
    peak.click();
    expect(location.hash).toBe(entryHash(id));
    expect(panel.querySelector(".matrix-reference")).toBeNull();
    await complete(4);
    await vi.waitFor(() => expect(onConfiguration).toHaveBeenCalledOnce());
    expect(location.hash).toContain("affinity=heavy");
    expect(location.hash).toContain("upgrade=0");
    expect(checkedAffinity(root)).toBe("heavy");
    expect(document.activeElement).toBe(choose("heavy"));
    expect(panel.querySelector(".matrix-selected td")?.textContent).toBe("105+4");
    expect(panel.querySelector(".matrix-reference td")?.textContent).toBe("101");
    expect(panel.querySelector("caption")?.textContent).toContain("相对 普通 101");
  });
});

describe("weapon matrices", () => {
  it("keeps the latest upgrade in the workshop and matrix after an older request completes", async () => {
    const { root, panel, read, complete, data, onConfiguration } = await pendingArticle();
    read.mockResolvedValueOnce(article(data, data.rows[2]!));
    const increase = root.querySelector<HTMLButtonElement>('.upgrade-control [aria-label="提高强化等级"]')!;
    increase.click();
    increase.click();
    await vi.waitFor(() => expect(location.hash).toContain("upgrade=2"));
    await complete(1);
    expect(read.mock.calls[0]?.[2]?.aborted).toBe(true);
    expect(onConfiguration).toHaveBeenCalledOnce();
    expect(root.querySelector(".weapon-workshop > summary strong")?.textContent).toBe("普通 +2");
    expect(panel.querySelector(".matrix-selected td")?.textContent).toBe("103");
    expect(location.hash).toContain("upgrade=2");
  });

  it("keeps the same upgrade pinned between the table and curve, but never as an affinity", async () => {
    const { section, click, open, fetcher } = setup();
    await open();
    click("[data-axis=level]");
    click('.matrix-pin[data-key="3"]');
    const pinned = () => section.querySelector(".matrix-reference .matrix-select")?.textContent;
    click("button[data-axis=growth]");
    expect(pinned()).toBe("+3");
    expect(section.querySelector(".matrix-selected .matrix-down")?.textContent).toBe("−0.03");
    click("button[data-axis=level]");
    expect(pinned()).toBe("+3");
    expect(section.querySelector(".matrix-selected .matrix-down")?.textContent).toBe("−3");
    click("button[data-axis=affinity]");
    expect(pinned()).toBeUndefined();
    expect(fetcher).toHaveBeenCalledOnce();
  });

  it("keeps the last rows in view across measures even when the pinned differences change row heights", async () => {
    const { section, click, open, state } = setup();
    await open();
    click("[data-axis=level]");
    click('.matrix-pin[data-key="3"]');
    const scroll = () => section.querySelector<HTMLElement>(".matrix-scroll")!;
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(100);
    vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockImplementation(function (this: HTMLElement) {
      return this.querySelector("td small") ? 300 : 200;
    });
    scroll().scrollTop = 200;
    scroll().scrollLeft = 23;
    for (const [value, top] of [["requirements", 100], ["attack_power", 200]] as const) {
      const metric = section.querySelector("select")!;
      metric.focus();
      metric.value = value;
      metric.dispatchEvent(new Event("change"));
      expect(scroll().scrollTop).toBe(top);
      expect(scroll().scrollLeft).toBe(23);
      expect(document.activeElement).toBe(section.querySelector("select"));
      expect(section.querySelector(".matrix-selected .matrix-select")?.textContent).toBe("+0");
    }
    state.update({ affinity: "heavy", level: 0 }, { ...stat, affinity: "heavy", attack_power: { physical: 105 } });
    expect(scroll().scrollTop).toBe(200);
    expect(section.querySelector(".matrix-selected td")?.textContent).toBe("105−3");
    click("button[data-axis=growth]");
    expect(scroll().scrollTop).toBe(200);
  });

  it.each(["affinity", "level", "growth"])("cancels a late change when the confirmed %s row is chosen again", async axis => {
    const { root, panel, choose, read, complete, onConfiguration } = await pendingArticle();
    panel.querySelector<HTMLButtonElement>(`button[data-axis=${axis}]`)!.click();
    const original = location.href;
    const back = choose(axis === "affinity" ? "standard" : "0");
    back.click();
    expect(read).not.toHaveBeenCalled();
    choose(axis === "affinity" ? "heavy" : "1").click();
    expect(panel.closest('[aria-busy="true"]')).not.toBeNull();
    back.focus();
    back.click();
    await complete(axis === "affinity" ? 4 : 1);
    expect(panel.querySelector(".matrix-selected td span")?.textContent).toBe(axis === "growth" ? "0.31" : "101");
    expect(read).toHaveBeenCalledOnce();
    expect(read.mock.calls[0]?.[2]?.aborted).toBe(true);
    expect(onConfiguration).not.toHaveBeenCalled();
    expect(location.href).toBe(original);
    expect(checkedAffinity(root)).toBe("standard");
    expect(root.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")?.value).toBe("0");
    expect(root.querySelector(".stat-refresh-status")?.textContent).toBe("");
    expect(panel.closest('[aria-busy="true"]')).toBeNull();
    expect(document.activeElement).toBe(back);
  });

  it("ignores a late article configuration from a previous dataset", async () => {
    const { api, choose, complete, onConfiguration, root } = await pendingArticle();
    choose("heavy").click();
    api.setDataset("convergence");
    await complete(4);
    expect(onConfiguration).not.toHaveBeenCalled();
    expect(location.hash).toBe(entryHash(id));
    expect(root.querySelector(".stat-refresh-status")?.textContent).toBe("");
  });

  it.each(["eldenring", "convergence"])("accepts a newer level after reversing an affinity in %s", async owner => {
    const { root, panel, choose, read, complete, data, onConfiguration } = await pendingArticle(owner);
    const search = location.search;
    choose("heavy").click();
    choose("standard").click();
    expect(read.mock.calls[0]?.[2]?.aborted).toBe(true);
    expect(panel.closest('[aria-busy="true"]')).toBeNull();
    read.mockResolvedValueOnce(article(data, data.rows[2]!));
    panel.querySelector<HTMLButtonElement>("button[data-axis=level]")!.click();
    choose("2").click();
    await vi.waitFor(() => expect(onConfiguration).toHaveBeenCalledOnce());
    await complete(4);
    expect(read).toHaveBeenCalledTimes(2);
    expect(onConfiguration).toHaveBeenCalledOnce();
    expect(location.search).toBe(search);
    expect(location.hash).toContain("affinity=standard");
    expect(location.hash).toContain("upgrade=2");
    expect(root.querySelector<HTMLInputElement>(".weapon-upgrade-selector input")?.value).toBe("2");
    expect(panel.querySelector(".matrix-selected td")?.textContent).toBe("103");
  });

  it.each(["scrollend", "link"])("restores both scroll axes for the same history entry and selected fact after %s", async event => {
    const url = location.href;
    const old = history.state;
    onTestFinished(() => history.replaceState(old, "", url));
    history.replaceState({}, "", entryHash(id));
    const views = panelHistory(document.body, "eldenring", "b1", id, history, location);
    vi.spyOn(HTMLDivElement.prototype, "clientHeight", "get").mockReturnValue(100);
    const height = vi.spyOn(HTMLDivElement.prototype, "scrollHeight", "get").mockReturnValue(300);
    const first = setup(matrix(), false, stat, views);
    await first.open();
    first.click("[data-axis=level]");
    first.click('.matrix-pin[data-key="3"]');
    const scroll = first.section.querySelector<HTMLElement>(".matrix-scroll")!;
    scroll.scrollTop = 200;
    scroll.scrollLeft = 44;
    if (event === "scrollend") scroll.dispatchEvent(new Event("scrollend"));
    else {
      const link = document.createElement("a");
      link.href = "#/compare";
      document.body.append(link);
      link.onclick = e => e.preventDefault();
      link.click();
    }
    first.section.remove();
    expect(panelHistory(document.body, "convergence", "b1", id, history, location).read("matrix")).toBeUndefined();
    expect(panelHistory(document.body, "eldenring", "b2", id, history, location).read("matrix")).toBeUndefined();
    height.mockReturnValue(500);
    const back = setup(matrix(), false, stat, views);
    await vi.waitFor(() => expect(back.section.querySelector(".matrix-reference")).not.toBeNull());
    const restored = back.section.querySelector<HTMLElement>(".matrix-scroll")!;
    expect([restored.scrollTop, restored.scrollLeft]).toEqual([400, 44]);
    back.section.remove();
    const changed = matrix();
    changed.rows[0]!.fact_id = "matrix:" + "a".repeat(64);
    const other = setup(changed, false, stat, views);
    await vi.waitFor(() => expect(other.section.querySelector(".matrix-reference")).not.toBeNull());
    const fresh = other.section.querySelector<HTMLElement>(".matrix-scroll")!;
    expect([fresh.scrollTop, fresh.scrollLeft]).toEqual([0, 0]);
  });

  it.each(["button[data-axis=level]", "select", ".matrix-heading button", ".matrix-scroll"])(
    "keeps focus on %s when a pending affinity selection completes after switching views", async selector => {
      const data = matrix();
      const original = location.href;
      const originalState = history.state;
      const root = document.createElement("main");
      document.body.append(root);
      const api = new ApiClient({ fetcher: async input => {
        const url = new URL(String(input), location.href);
        if (url.pathname.endsWith("/matrix")) return Response.json(data);
        if (url.pathname.endsWith("/detail") && url.searchParams.get("affinity") === "heavy") {
          return Response.json(article(data, data.rows[4]!));
        }
        return new Response(null, { status: 404 });
      } });
      const dispose = mountEntryDetailPage(root, {
        api, entityId: id, initialDetail: article(data, data.rows[0]!), query: new URLSearchParams(),
        currentUrl: () => location.href, navigate: vi.fn(), matrixAvailable: Promise.resolve(true),
        compareEntry: () => document.createElement("button"),
      });
      try {
        const panel = await openArticleMatrix(root);
        panel.querySelector<HTMLButtonElement>(".matrix-select[data-key=heavy]")!.click();
        panel.querySelector<HTMLButtonElement>("button[data-axis=level]")!.click();
        panel.querySelector<HTMLElement>(selector)!.focus();
        expect(panel.querySelector(".matrix-heading")?.textContent).toContain("普通 +0");
        await vi.waitFor(() => expect(panel.querySelector(".matrix-heading")?.textContent).toContain("厚重 +0"));
        expect(location.hash).toContain("affinity=heavy");
        expect(checkedAffinity(root)).toBe("heavy");
        expect(panel.querySelector(".matrix-selected td")?.textContent).toBe("105");
        expect(document.activeElement).toBe(panel.querySelector(selector));
      } finally {
        dispose();
        history.replaceState(originalState, "", original);
      }
    },
  );

  it("drops an unavailable reference and hides comparison until the article has a recorded row again", async () => {
    const data = matrix();
    data.availability = "partial";
    data.rows = data.rows.filter(row => row.affinity !== "heavy" || row.upgrade_level !== 3);
    const { section, click, open, state } = setup(data);
    await open();
    click("[data-axis=level]");
    click('.matrix-pin[data-key="3"]');
    expect(section.querySelector(".matrix-reference")).not.toBeNull();
    const outside = document.createElement("button");
    document.body.append(outside);
    outside.focus();
    state.update({ affinity: "heavy", level: 3 }, { ...stat, affinity: "heavy", upgrade_level: 3 });
    expect(section.querySelector(".matrix-reference, .matrix-heading button, td small")).toBeNull();
    expect(section.querySelector(".matrix-selected")?.textContent).toContain("未收录此组合");
    state.update(initial, stat);
    expect(section.querySelector(".matrix-heading button")).not.toBeNull();
    expect(section.querySelector(".matrix-reference")).toBeNull();
    expect(document.activeElement).toBe(outside);
  });

  it("ignores a cancelled matrix request when the client switches datasets", async () => {
    const { section, fetcher, api } = setup();
    fetcher.mockImplementationOnce(async () => {
      api.setDataset("convergence");
      return Response.json(matrix());
    });
    section.querySelector("details")!.open = true;
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledOnce());
    expect(section.querySelector("table, .weapon-matrix__status button")).toBeNull();
    expect(section.textContent).not.toContain("读取失败");
  });

  it("hides floating-point noise between equal scaling paths without losing small real changes", async () => {
    const data = matrix();
    data.rows[0]!.scaling_coefficients.strength = 0.4967999999999999;
    data.rows[4]!.scaling_coefficients.strength = 0.4968000000000001;
    data.rows[4]!.scaling_coefficients.dexterity = 0.0101;
    const { section, open, click } = setup(data);
    await open();
    const metric = section.querySelector("select")!;
    metric.value = "scaling_coefficients";
    metric.dispatchEvent(new Event("change"));
    click(".matrix-pin[data-key=standard]");
    const row = section.querySelector(".matrix-select[data-key=heavy]")!.closest("tr")!;
    expect(row.querySelectorAll("td")[0]?.querySelector("small")).toBeNull();
    expect(row.querySelectorAll("td")[1]?.querySelector("small")?.textContent).toBe("+0.0001");
  });

  it("uses the displayed precision in attack and scaling tooltips while keeping actual fractions", async () => {
    const data = matrix();
    data.rows[0]!.attack_power.physical = 100 * 1.13;
    data.rows[0]!.attack_power.fire = 112.9992;
    data.rows[0]!.scaling_coefficients.strength = 0.1 + 0.2;
    const { section, open, click } = setup(data, false, { ...stat, attack_power: { physical: 100 * 1.13 } });
    await open();
    const cells = section.querySelectorAll<HTMLTableCellElement>(".matrix-selected td");
    expect(cells[0]?.title).toBe("113");
    expect(cells[2]?.title).toBe("112.9992");
    expect(section.textContent).toContain("基础攻击力不含属性补正。表中保留小数，装备详情中的基础攻击力和防御强度向下取整。");
    expect(section.querySelectorAll(".matrix-note")).toHaveLength(1);
    click("[data-axis=growth]");
    expect(section.querySelector("circle.is-current title")?.textContent).toBe("+0 · 0.3");
  });

  it("excludes the whole repainted body from page anchoring without changing the surrounding article", async () => {
    const style = document.createElement("style");
    style.textContent = readFileSync(resolve(process.cwd(), "src/entry-detail/weapon-matrix.css"), "utf8");
    document.body.append(style);
    const { section, click, open } = setup();
    await open();
    click("[data-axis=level]");
    const body = section.querySelector<HTMLElement>(".weapon-matrix__body")!;
    expect(getComputedStyle(body).overflowAnchor).toBe("none");
    expect(getComputedStyle(section).overflowAnchor).not.toBe("none");
    click('.matrix-pin[data-key="3"]');
    expect(body.contains(document.activeElement)).toBe(true);
    expect(getComputedStyle(document.documentElement).overflowAnchor).not.toBe("none");
  });

  it("keeps the pin in place as comparison rows grow and shrink, even on taps without focus", async () => {
    const { section, click, open } = setup();
    await open();
    click("[data-axis=level]");
    const pin = '.matrix-pin[data-key="3"]';
    const frame = () => section.querySelector<HTMLElement>(".matrix-scroll")!;
    frame().scrollTop = 100;
    frame().scrollLeft = 32;
    const geometry = vi.spyOn(HTMLButtonElement.prototype, "getBoundingClientRect").mockImplementation(() => {
      const extra = frame().querySelectorAll("td small").length * 18;
      return new DOMRect(0, 200 + extra - frame().scrollTop, 40, 40);
    });
    try {
      for (const top of [154, 100]) {
        click(pin);
        expect(frame().scrollTop).toBe(top);
        expect(frame().scrollLeft).toBe(32);
        expect(document.activeElement).toBe(section.querySelector(pin));
      }
    } finally { geometry.mockRestore(); }
  });

  it("loads only on expansion and shares one batch across both axes, pinning and chart views", async () => {
    const { section, click, state, open, fetcher, select } = setup();
    expect(fetcher).not.toHaveBeenCalled();
    await open();
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/entries/er%3Aweapon%3A1/matrix");
    expect(section.querySelectorAll("tbody tr")).toHaveLength(2);
    click(".matrix-pin[data-key=standard]");
    expect(section.querySelector(".matrix-up")?.textContent).toBe("+4");
    click(".matrix-select[data-key=heavy]");
    expect(select).toHaveBeenCalledWith(expect.objectContaining({ affinity: "heavy", level: 0 }));
    expect(section.querySelector(".matrix-selected .matrix-select")?.textContent).toBe("普通");
    state.update({ affinity: "heavy", level: 0 }, { ...stat, affinity: "heavy", attack_power: { physical: 105 } });
    expect(section.querySelector(".matrix-selected .matrix-select")?.textContent).toBe("厚重");
    click("[data-axis=level]");
    expect(section.querySelectorAll("tbody tr")).toHaveLength(4);
    expect(section.querySelector(".matrix-reference")).toBeNull();
    click("[data-axis=growth]");
    expect(section.querySelectorAll(".matrix-chart circle")).toHaveLength(4);
    expect(section.querySelectorAll("tbody tr")).toHaveLength(4);
    const field = section.querySelector("select")!;
    field.value = "dexterity";
    field.dispatchEvent(new Event("change"));
    expect(section.querySelector("figcaption")?.textContent).toContain("0.01");
    expect(section.querySelector("td")?.textContent).toBe("-\u20020.01");
    expect(fetcher).toHaveBeenCalledOnce();
  });

  it("distinguishes real zero, omission, absence and an unresolved member without computing false deltas", async () => {
    const data = matrix();
    data.availability = "partial";
    data.rows[0]!.attack_power.fire = null;
    data.rows[0]!.attack_power.holy = null;
    data.rows[0]!.not_applicable_fields.push("attack_power.holy");
    data.rows[4]!.applicability = "ambiguous";
    data.rows[4]!.fact_id = null;
    const { section, open } = setup(data);
    await open();
    const values = [...section.querySelectorAll(".matrix-selected td")].map(cell => cell.textContent);
    expect(values).toEqual(["101", "0", "未收录", "0", "不适用"]);
    expect(section.textContent).toContain("无法确定对应装备");
    expect(section.querySelectorAll(".matrix-select")).toHaveLength(1);
    expect(section.querySelectorAll("[data-fact]")).toHaveLength(1);
    expect(section.querySelectorAll("td small")).toHaveLength(0);
  });

  it("breaks a coefficient series across missing values, missing levels and other members", () => {
    const data = matrix();
    data.rows[1]!.scaling_coefficients.strength = null;
    const cells = matrixCells(data, initial, { axis: "growth", metric: "attack_power", attribute: "strength" });
    const chart = growthChart(cells, "strength", 0);
    expect(chart.querySelectorAll("circle")).toHaveLength(3);
    expect(chart.querySelector("path")?.getAttribute("d")?.match(/M/g)).toHaveLength(2);
    cells[2]!.row!.member_id = "er:weapon:2";
    expect(growthChart(cells, "strength", 0).querySelectorAll("circle")).toHaveLength(2);
    expect(growthChart([cells[0]!, cells[3]!], "strength", 0).querySelector("path")?.getAttribute("d")).not.toContain("L");
    expect(growthChart([cells[0]!], "strength", 0).querySelector("svg")).toBeNull();
  });

  it("never extrapolates a lone +0 row or renders a comparison with conflicting article data", async () => {
    setLocale("en");
    const data = matrix();
    data.rows = data.rows.slice(0, 1);
    data.availability = "partial";
    data.upgrade_levels = [0];
    data.affinities = ["standard"];
    const { open, section, state } = setup(data);
    await open();
    expect(section.querySelectorAll("tbody tr")).toHaveLength(1);
    expect(section.querySelector(".matrix-views")).toBeNull();
    expect(section.textContent).toContain("Partial data");
    state.update(initial, { ...stat, attack_power: { physical: 999 } });
    expect(section.querySelector("table")).toBeNull();
    expect(section.textContent).toContain("Comparison paused");
  });

  it("keeps retry inside the matrix and discards a stale retry after navigation", async () => {
    const { section, fetcher } = setup();
    fetcher.mockRejectedValueOnce(new Error("offline"));
    section.querySelector("details")!.open = true;
    await vi.waitFor(() => expect(section.querySelector(".weapon-matrix__status button")).toBeTruthy());
    const retry = section.querySelector<HTMLButtonElement>(".weapon-matrix__status button")!;
    retry.focus();
    retry.click();
    expect(document.activeElement).toBe(section.querySelector(".weapon-matrix > summary"));
    controller.abort();
    await vi.waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(section.querySelector("table")).toBeNull();
  });

  it.each([
    { context: "pvp" }, { build_id: "b2" }, { game_version: "1.16" }, { dataset_id: "mod" }, { entity_id: "er:weapon:2" },
    { rows: [matrix().rows[0], matrix().rows[0]] }, { rows: [{ ...matrix().rows[0], fact_id: null }] },
    { rows: [{ ...matrix().rows[0], attack_power: null }] }, { upgrade_levels: [0, 1, 3, 2] }, { rows: [] },
  ])("rejects corrupt or foreign data %#", async changes => {
    const api = new ApiClient({ fetcher: async () => Response.json({ ...matrix(), ...changes }) });
    await expect(api.weaponMatrix(id, "b1", "1.17.1")).rejects.toMatchObject({ kind: "invalid-response" });
  });
});

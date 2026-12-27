import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { attributes, matrixFields, type MatrixRow, type WeaponMatrix } from "../api/weapon-matrix";
import { panelHistory, type PanelHistory } from "../entry-reading";
import { setLocale } from "../i18n";
import { entryHash } from "../router";
import { growthChart, matrixCells } from "./matrix-table";
import { mountWeaponMatrix } from "./weapon-matrix";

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
let controller = new AbortController();
function setup(data = matrix(), shield = false, initialStat: DetailStat = stat, views?: PanelHistory) {
  const fetcher = vi.fn<typeof fetch>(async () => Response.json(data));
  const api = new ApiClient({ fetcher });
  const section = document.createElement("section");
  document.body.append(section);
  const select = vi.fn();
  const state = mountWeaponMatrix(section, {
    api, id, build: "b1", version: "1.17.1", title: shield ? "Shield" : "示例剑", initial, initialStat,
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
    await open();
    expect(section.querySelector('select, [data-axis="growth"], .matrix-chart')).toBeNull();
    expect([...section.querySelectorAll("thead th")].map(th => th.textContent))
      .toEqual(["质变", "物理", "魔力", "火焰", "雷电", "圣", "防御强度"]);
    expect([...section.querySelectorAll(".matrix-selected td")].map(td => td.textContent))
      .toEqual(["100%", "45%", "101.25%", "0%", "105%", "60.72 点"]);
    expect(section.querySelector<HTMLTableCellElement>(".matrix-selected td:last-child")?.title).toBe("60.72 点");
    expect(section.querySelector<HTMLElement>(".matrix-selected")?.dataset).toMatchObject({
      member: id, fact: data.rows[0]!.fact_id,
    });
    expect(section.textContent).toContain("实战减伤尚未核实");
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
      expect(section.textContent).toContain("配置与正文不一致");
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

describe("weapon matrices", () => {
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
    expect(section.textContent).toContain("成员待核对");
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
    section.querySelector<HTMLButtonElement>(".weapon-matrix__status button")!.click();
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

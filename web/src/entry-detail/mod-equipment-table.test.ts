import { afterEach, expect, it, vi } from "vitest";
import type { DetailStat } from "../api/types";
import { modTable, validRows, type ModEquipmentData, type ModView } from "./mod-equipment-table";

type Row = ModEquipmentData["rows"][number];
const row = (affinity: string, upgrade_level: number, physical: number): Row => ({
  affinity, upgrade_level, attack_power: { physical }, scaling_coefficients: {}, requirements: { strength: 16 },
  status_buildup: {}, guard_absorption: {}, guard_boost: null, slot_member: affinity === "standard" ? "er:weapon:1" : "er:weapon:2",
});
const data: ModEquipmentData = {
  entity_id: "er:weapon:1", dataset_id: "the-hollow-throne", game_version: "1", build_id: "build",
  equipment_type: "weapon", context: "shared",
  rows: [row("standard", 0, 110.7), row("heavy", 0, 103), row("standard", 5, 143), row("heavy", 5, 131)],
  slots: {
    "er:weapon:1": {
      default: { entity_id: "er:skill:1", name: "箭步" },
      alternatives: [{ ash: { entity_id: "er:gem:3", name: "战灰：突刺" }, skill: { entity_id: "er:skill:3", name: "突刺" } }],
    },
    "er:weapon:2": { default: { entity_id: "er:skill:2", name: "上捞斩" }, alternatives: [] },
  },
};
const stat = (i: number): DetailStat => data.rows[i]!;
afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

it("retains focus and the preview for the confirmed slot only, including a wrapped table header", () => {
  const choose = vi.fn();
  const update = modTable(document.body, data, "test", choose);
  expect(update(stat(0))?.slot?.default.name).toBe("箭步");
  expect(document.querySelector("tbody td")!.textContent).toBe("110.7");
  expect(document.querySelector(".mod-table")!.textContent).toContain("表中保留小数，详情向下取整");
  const preview = document.querySelector(".mod-table__slot select") as HTMLSelectElement;
  expect([...preview.options].map(option => option.text)).toEqual(["可换战灰", "战灰：突刺"]);
  preview.value = "er:gem:3";
  preview.dispatchEvent(new Event("change"));
  preview.focus();
  update(stat(2));
  expect(document.activeElement).toBe(preview);
  expect(document.querySelector<HTMLSelectElement>(".mod-table__slot select")!.value).toBe("er:gem:3");
  const target = document.querySelector<HTMLButtonElement>('button[aria-pressed="false"]')!;
  target.focus();
  target.click();
  expect(choose).toHaveBeenCalledWith("heavy", 5);
  expect(document.querySelector("tbody [aria-pressed=true]")?.textContent).toBe("普通");
  const scroller = document.querySelector<HTMLElement>(".mod-table__scroll")!;
  scroller.scrollTop = 100;
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(function (this: HTMLElement) {
    return this.tagName === "THEAD" ? 64 : 0;
  });
  expect(update(stat(3))?.slot?.default.name).toBe("上捞斩");
  expect(document.activeElement).toBe(document.querySelector("tbody [aria-pressed=true]"));
  expect(document.activeElement?.textContent).toBe("厚重");
  expect(scroller.scrollTop).toBeLessThanOrEqual(36);
  expect(document.querySelector(".mod-table__slot select")).toBeNull();
  expect(document.querySelector(".mod-table__slot")?.textContent).not.toContain("突刺");
});

it("rejects conflicting rows, unknown skill bindings and statistics from a different configuration", () => {
  const valid = (info: ModEquipmentData) => validRows(info, [0, 5], ["standard", "heavy"]);
  expect(valid(data)).toBe(true);
  expect(valid({ ...data, rows: [...data.rows, data.rows[0]!] })).toBe(false);
  expect(valid({ ...data, slots: { ...data.slots, "er:weapon:3": data.slots["er:weapon:1"]! } })).toBe(false);
  const update = modTable(document.body, data, "test", vi.fn());
  expect(update({ ...stat(0), attack_power: { physical: 999 } })).toBeUndefined();
});

it("starts with a useful value for an all-magic affinity while keeping manual zero comparisons available", () => {
  const magic = [row("magic", 0, 0), row("magic", 5, 0)];
  magic[0]!.attack_power.magic = 120;
  magic[1]!.attack_power.magic = 165;
  const update = modTable(document.body, { ...data, rows: [...data.rows, ...magic] }, "test", vi.fn());
  update(magic[0]!);
  const [axis, metric] = document.querySelectorAll<HTMLSelectElement>(".mod-table__controls select");
  axis!.value = "level";
  axis!.dispatchEvent(new Event("change"));
  expect(document.querySelector("tbody td")!.textContent).toBe("120");
  metric!.selectedIndex = 0;
  metric!.dispatchEvent(new Event("change"));
  update(magic[1]!);
  expect(document.querySelector("tbody td")!.textContent).toBe("0");
});

it("restores only the verified preview and controls, keeping typed attributes out of the saved view", () => {
  const state: ModView = { open: true };
  const remember = vi.fn();
  const mount = () => modTable(document.body, data, "return", vi.fn(), state, remember);
  const initial = mount();
  initial(stat(0));
  const field = document.querySelector<HTMLInputElement>(".mod-points input")!;
  field.value = "17";
  field.dispatchEvent(new Event("input"));
  const points = document.querySelector<HTMLDetailsElement>(".mod-points")!;
  points.open = true;
  points.dispatchEvent(new Event("toggle"));
  const select = (selector: string, value: string) => {
    const control = document.querySelector<HTMLSelectElement>(selector)!;
    control.value = value;
    control.dispatchEvent(new Event("change"));
  };
  select(".mod-table__controls select", "level");
  select(".mod-table__controls select:last-child", "1");
  select(".mod-table__slot select", "er:gem:3");
  expect(remember).toHaveBeenCalled();
  expect(state).toEqual({ open: true, points: true, axis: "level", metric: 1,
    preview: { member: "er:weapon:1", affinity: "standard", ash: "er:gem:3" } });
  const back = mount();
  back(stat(2));
  expect(document.querySelector<HTMLDetailsElement>(".mod-points")?.open).toBe(true);
  const restored = document.querySelector<HTMLInputElement>(".mod-points input")!;
  expect(restored.value).toBe("17");
  expect([...document.querySelectorAll("select")].map(item => item.value)).toEqual(["er:gem:3", "level", "1"]);
  expect(document.querySelectorAll(".mod-table__slot span a")).toHaveLength(2);
  expect(document.querySelector(".mod-table__slot span a")?.getAttribute("href")).toContain("er%3Agem%3A3");
  document.querySelector<HTMLButtonElement>(".mod-points button")!.click();
  expect(document.activeElement).toBe(restored);
  expect(restored.value).toBe("");
  back(stat(3));
  expect(state.preview).toBeUndefined();
  back(stat(0));
  expect(document.querySelector<HTMLSelectElement>(".mod-table__slot select")?.value).toBe("");
});

it("does not use a standard skill for unverified affinities or unknown options from a previous view", () => {
  const state: ModView = { axis: "invalid", metric: 200, preview: {
    member: "er:weapon:1", affinity: "standard", ash: "er:gem:90",
  } };
  const fire = { ...row("fire", 0, 97), scaling_coefficients: { strength: 0.7 }, slot_member: null };
  const update = modTable(document.body, { ...data, rows: [...data.rows, fire] }, "empty", vi.fn(), state);
  update(stat(0));
  expect(state.preview).toBeUndefined();
  expect(state.metric).toBeUndefined();
  expect(document.querySelector<HTMLSelectElement>(".mod-table__controls select")?.value).toBe("affinity");
  update(fire);
  expect(document.querySelector("tbody button[aria-pressed=true]")?.getAttribute("aria-label")).toBe("查看火焰（力气） +0");
  expect(document.querySelector(".mod-table__slot")?.textContent).toContain("当前质变的战技未收录");
  expect(document.querySelector(".mod-table__slot a, .mod-table__slot select")).toBeNull();
});

it("keeps the current level within the scroller after changing axes or measures", () => {
  const update = modTable(document.body, data, "axis", vi.fn());
  update(stat(2));
  const scroll = document.querySelector<HTMLElement>(".mod-table__scroll")!;
  const [axis, metric] = document.querySelectorAll<HTMLSelectElement>(".mod-table__controls select");
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return new DOMRect(0, this.matches('button[aria-pressed="true"]') ? 480 : 0, 92, 44);
  });
  for (const control of [axis!, metric!]) {
    scroll.scrollTop = 0;
    control.selectedIndex = 1;
    control.dispatchEvent(new Event("change"));
    expect(scroll.scrollTop).toBeGreaterThan(300);
    expect(scroll.querySelector('button[aria-pressed="true"]')?.textContent).toBe("+5");
  }
});

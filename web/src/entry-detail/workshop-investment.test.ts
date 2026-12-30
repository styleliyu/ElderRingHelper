import { expect, it, onTestFinished, vi } from "vitest";
import type { DetailStat } from "../api/types";
import type { PlayerStats } from "../player-stats";
import { attackEstimate } from "./workshop-attack";
import { workshopInvestment, type InvestmentDraft, type InvestmentSource } from "./workshop-investment";

const start = { strength: 20, dexterity: 15 };

function source(points: PlayerStats, level = 2): InvestmentSource {
  const stat: DetailStat = {
    projection_version: "p10-equipment-v1", context: "shared", game_version: "1.17.1",
    affinity: "standard", upgrade_level: level,
    attack_power: { physical: 100, magic: 0, fire: 0, lightning: 0, holy: 0 },
    requirements: { strength: 12, dexterity: 10, intelligence: 0, faith: 0, arcane: 0 },
    scaling_coefficients: { strength: 1.5, dexterity: .5 },
  };
  const scaling = {
    curves: [Array.from({ length: 99 }, (_, i) => (i + 1) / 100)],
    channels: { physical: { strength: 0, dexterity: 0 } },
  };
  return { stat, points, scaling, estimate: attackEstimate(stat, scaling, points, false)! };
}

function mount(restored?: InvestmentDraft) {
  const host = document.createElement("div");
  document.body.append(host);
  onTestFinished(() => host.remove());
  const applied = vi.fn((points: PlayerStats) => { investment.update(source(points)); });
  const save = vi.fn();
  const investment = workshopInvestment(host, applied, restored, save);
  const panel = host.querySelector("details")!;
  const tryPoints = panel.querySelector("button")!;
  const budget = panel.querySelector("input")!;
  const [first, second, choices] = panel.querySelectorAll("select");
  return { host, panel, tryPoints, budget, first: first!, second: second!, choices: choices!, applied, save, ...investment };
}

it("返回加点试填时可撤回，属性或强化已变时不套用旧点数", async () => {
  const current = mount();
  current.update(source(start));
  current.panel.open = true;
  await vi.waitFor(() => expect(current.tryPoints.hidden).toBe(false));
  current.budget.value = "4";
  current.budget.dispatchEvent(new Event("input", { bubbles: true }));
  current.tryPoints.click();
  const applied = current.applied.mock.calls[0]![0];
  expect(applied.strength! + applied.dexterity!).toBe(39);
  const draft = current.capture()!;
  expect(draft.undo?.previous).toEqual(start);
  const returned = mount(draft);
  returned.update();
  returned.update(source(applied));
  expect(returned.panel.open).toBe(true);
  expect(returned.budget.value).toBe("4");
  expect(returned.tryPoints.textContent).toBe("撤回试填");
  returned.tryPoints.click();
  expect(returned.applied).toHaveBeenCalledWith(start);
  expect(returned.capture()?.undo).toBeUndefined();
  for (const next of [source(applied, 3), source({ ...applied, dexterity: 40 })]) {
    const changed = mount(draft);
    changed.update(next);
    expect(changed.capture()?.undo).toBeUndefined();
    expect(changed.tryPoints.textContent).toBe("试填点数");
  }
});

it("试填收起选项时将撤回按钮保持在原位，撤回展开后同样可见", async () => {
  const current = mount();
  current.update(source(start));
  current.panel.open = true;
  await vi.waitFor(() => expect(current.tryPoints.hidden).toBe(false));
  const scroll = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const y = vi.spyOn(window, "scrollY", "get").mockReturnValue(600);
  onTestFinished(() => { scroll.mockRestore(); y.mockRestore(); });
  const rect = (top: number) => new DOMRect(80, top, 90, 46);
  vi.spyOn(current.tryPoints, "getBoundingClientRect")
    .mockReturnValueOnce(rect(136)).mockReturnValueOnce(rect(-28))
    .mockReturnValueOnce(rect(136)).mockReturnValueOnce(rect(300));
  current.tryPoints.click();
  expect(document.activeElement).toBe(current.tryPoints);
  expect(scroll).toHaveBeenLastCalledWith({ top: 436, behavior: "instant" });
  y.mockReturnValue(436);
  current.tryPoints.click();
  expect(document.activeElement).toBe(current.tryPoints);
  expect(scroll).toHaveBeenLastCalledWith({ top: 600, behavior: "instant" });
});

it("返回加点列表保持所选补正顺序和分配方案，空预算不能试填", async () => {
  const current = mount();
  current.update(source(start));
  current.panel.open = true;
  await vi.waitFor(() => expect(current.choices.options.length).toBeGreaterThan(2));
  current.first.value = "dexterity";
  current.first.dispatchEvent(new Event("change", { bubbles: true }));
  current.choices.selectedIndex = 2;
  current.choices.dispatchEvent(new Event("change", { bubbles: true }));
  const restored = mount(current.capture());
  restored.update(source(start));
  await vi.waitFor(() => expect(restored.save).toHaveBeenCalled());
  expect(restored.first.value).toBe("dexterity");
  expect(restored.second.value).toBe("strength");
  expect(restored.choices.selectedIndex).toBe(2);
  restored.budget.value = "";
  restored.budget.dispatchEvent(new Event("input", { bubbles: true }));
  expect(restored.tryPoints.hidden).toBe(true);
  expect(restored.choices.hidden).toBe(true);
  const empty = mount(restored.capture());
  empty.update(source(start));
  expect(empty.budget.value).toBe("");
  expect(empty.tryPoints.hidden).toBe(true);
});

import { expect, it } from "vitest";
import type { DetailStat } from "../api/types";
import type { PlayerStats } from "../player-stats";
import { attackEstimate } from "./workshop-attack";
import { castingEstimate } from "./workshop-casting";
import { estimateStatus } from "./workshop-status";

const requirements = { strength: 16, dexterity: 13, intelligence: 10, faith: 0, arcane: 0 };
const stat: DetailStat = {
  projection_version: "p10-equipment-v1", context: "shared", game_version: "1.17.1",
  affinity: "standard", upgrade_level: 12, requirements,
  attack_power: { physical: 100, magic: 0, fire: 0, lightning: 0, holy: 0 },
  status_buildup: { bleed: 40 },
  scaling_coefficients: { strength: 1, intelligence: 1, arcane: 1 },
};
const curve = Array.from({ length: 99 }, (_, index) => index / 98);
const points = { strength: 50, dexterity: 13, intelligence: 50, arcane: 50 };

function estimates(row: DetailStat, scores: PlayerStats = points, twoHanded = false, values = curve) {
  const attack = attackEstimate(row, {
    curves: [values], channels: { physical: { strength: 0 } },
  }, scores, twoHanded);
  const status = estimateStatus(row, {
    curves: [values], channels: { bleed: 0 },
  }, scores, twoHanded);
  const cast = castingEstimate(row, {
    sorcery: true, incantation: false, spell_scaling: { curve: values, attributes: ["intelligence"] },
  }, scores, twoHanded);
  return [attack?.attack.physical, status?.bleed, cast?.value];
}

const none = [undefined, undefined, undefined];
const bleed = { base: 40, value: 60, bonus: 20 };

it("在有效点数下分别使用攻击、出血与施法补正，双手持仅降低力气门槛", () => {
  expect(estimates(stat)).toEqual([150, bleed, 150]);
  expect(estimates(stat, { ...points, strength: 11 })).toEqual(none);
  expect(estimates(stat, { ...points, strength: 10 }, true)).toEqual(none);
  expect(estimates(stat, { ...points, strength: 11 }, true))
    .toEqual([100 + 100 * (15 / 98), bleed, undefined]);
  expect(estimates(stat, { ...points, dexterity: 12 }, true)).toEqual(none);
});

it("三项估算对缺失、被省略或非法的需求及点数一致停止计算", () => {
  for (const change of [
    { game_version: "unknown" }, { projection_version: "unknown" }, { context: null },
    { requirements: { ...requirements, faith: undefined } },
    { requirements: { ...requirements, dexterity: 12.5 } },
    { requirements: { ...requirements, arcane: -1 } },
    { not_applicable_fields: ["requirements"] },
    { not_applicable_fields: ["requirements.faith"] },
    { not_applicable_fields: [5] as unknown as string[] },
  ]) expect(estimates({ ...stat, ...change })).toEqual(none);
  for (const faith of [0, 1.5, 100, NaN]) {
    expect(estimates(stat, { ...points, faith })).toEqual(none);
  }
});

it("单项省略只影响对应结果，截断或回落的曲线不参与估算", () => {
  expect(estimates({ ...stat, not_applicable_fields: ["scaling_coefficients.strength"] }))
    .toEqual([undefined, bleed, 150]);
  expect(estimates({ ...stat, not_applicable_fields: ["status_buildup.bleed"] }))
    .toEqual([150, undefined, 150]);
  expect(estimates({ ...stat, not_applicable_fields: ["scaling_coefficients.intelligence"] }))
    .toEqual([150, bleed, undefined]);
  expect(estimates(stat, points, false, curve.slice(1))).toEqual(none);
  for (const value of [-1, 0.1, NaN, Infinity]) {
    const invalid = curve.slice();
    invalid[85] = value;
    expect(estimates(stat, points, false, invalid)).toEqual(none);
  }
});

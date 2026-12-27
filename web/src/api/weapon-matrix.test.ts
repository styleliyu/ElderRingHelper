import { describe, expect, it, vi } from "vitest";
import { ApiClient } from "./client";
import { attributes, guardFields, matchesMatrix, matrixFields, type MatrixRow, type WeaponMatrix } from "./weapon-matrix";

const id = "er:weapon:30000", build = "local-1", version = "1.17.1";
const empty = (fields: readonly string[]) => Object.fromEntries(fields.map(field => [field, null]));
const row: MatrixRow = {
  member_id: id, affinity: "standard", upgrade_level: 0, applicability: "recorded", fact_id: "matrix:" + "a".repeat(64),
  attack_power: empty(matrixFields.attack_power), requirements: empty(attributes),
  scaling_coefficients: empty(attributes), scaling_grades: empty(attributes), status_buildup: empty(matrixFields.status_buildup),
  not_applicable_fields: [], guard_boost: 60.72,
  guard_absorption: { physical: 74, magic: 0, fire: 101.25, lightning: null, holy: 105 },
};
const data: WeaponMatrix = {
  dataset_id: "eldenring", build_id: build, game_version: version, context: "shared", equipment_type: "shield",
  entity_id: id, availability: "partial", affinities: ["standard"], upgrade_levels: [0], rows: [row],
};
const valid = (patch: Partial<MatrixRow>) => matchesMatrix({ ...data, rows: [{ ...row, ...patch }] },
  "eldenring", id, build, version);

describe("shield matrix transport", () => {
  it("keeps percentage readings over 100, fractional boost and explicit zero on the same matrix endpoint", async () => {
    const fetcher = vi.fn<typeof fetch>(async () => Response.json(data));
    const api = new ApiClient({ fetcher });
    await expect(api.weaponMatrix(id, build, version)).resolves.toEqual(data);
    expect(fetcher.mock.calls[0]?.[0]).toBe("/v1/entries/er%3Aweapon%3A30000/matrix");
    await expect(api.weaponMatrix(id, "wrong", version)).rejects.toMatchObject({ kind: "invalid-response" });
    expect(valid({ guard_absorption: empty(guardFields), guard_boost: 0 })).toBe(true);
    expect(valid({ guard_boost: null, not_applicable_fields: ["guard_boost", "guard_absorption.lightning"] })).toBe(true);
  });

  it("refuses a weapon, foreign build, non-vanilla dataset or different member carrying shield readings", () => {
    for (const equipment_type of [undefined, null, "weapon"] as const) {
      expect(matchesMatrix({ ...data, equipment_type }, "eldenring", id, build, version)).toBe(false);
    }
    expect(matchesMatrix({ ...data, dataset_id: "other" }, "other", id, build, version)).toBe(false);
    expect(matchesMatrix({ ...data, game_version: "other" }, "eldenring", id, build, "other")).toBe(false);
    expect(valid({ member_id: "er:weapon:30001" })).toBe(false);
    expect(valid({ guard_absorption: undefined })).toBe(false);
    expect(valid({ guard_boost: undefined })).toBe(false);
    expect(valid({ guard_absorption: { physical: 0 } })).toBe(false);
    expect(valid({ not_applicable_fields: ["guard_absorption.magic"] })).toBe(false);
    expect(valid({ not_applicable_fields: ["guard_boost"] })).toBe(false);
    for (const value of [-1, Infinity, NaN]) {
      expect(valid({ guard_boost: value })).toBe(false);
      expect(valid({ guard_absorption: { ...row.guard_absorption, magic: value } })).toBe(false);
    }
  });

  it("requires evidence for a recorded cell, and clears readings and locators on ambiguous cells", () => {
    const unknown = { guard_absorption: empty(guardFields), guard_boost: null };
    expect(valid(unknown)).toBe(false);
    for (const applicability of ["ambiguous", "unavailable"] as const) {
      expect(valid({ ...unknown, applicability, fact_id: null })).toBe(true);
      expect(valid({ applicability, fact_id: null })).toBe(false);
      expect(valid({ ...unknown, applicability })).toBe(false);
    }
    expect(matchesMatrix({ ...data, rows: [row, row] }, "eldenring", id, build, version)).toBe(false);
    const missing = { ...data, affinities: ["standard", "heavy"] };
    expect(matchesMatrix(missing, "eldenring", id, build, version)).toBe(true);
    expect(matchesMatrix({ ...missing, availability: "available" }, "eldenring", id, build, version)).toBe(false);
    expect(matchesMatrix({ ...data, availability: "no_data" }, "eldenring", id, build, version)).toBe(false);
    expect(matchesMatrix({ ...data, availability: "no_data", rows: [], affinities: [], upgrade_levels: [],
      equipment_type: null, game_version: null }, "eldenring", id, build, version)).toBe(true);
  });
});

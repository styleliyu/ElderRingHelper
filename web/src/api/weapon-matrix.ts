import { AFFINITY_LABELS_ZH } from "../i18n";

export const attributes = ["strength", "dexterity", "intelligence", "faith", "arcane"] as const;
export const matrixFields = {
  attack_power: ["physical", "magic", "fire", "lightning", "holy"],
  scaling_coefficients: attributes,
  requirements: attributes,
  status_buildup: ["bleed", "frost", "poison", "scarlet_rot", "sleep", "madness", "death_blight"],
} as const;
export const guardFields = matrixFields.attack_power;
export type Measure = keyof typeof matrixFields;
export type Attribute = typeof attributes[number];
type Values = Record<string, number | null>;

export interface MatrixRow extends Record<Measure, Values> {
  member_id: string;
  fact_id: string | null;
  applicability: "recorded" | "ambiguous" | "unavailable";
  affinity: string;
  upgrade_level: number;
  scaling_grades: Record<string, string | null>;
  guard_absorption?: Values;
  guard_boost?: number | null;
  not_applicable_fields: string[];
}

export interface WeaponMatrix {
  dataset_id: string;
  build_id: string;
  game_version: string | null;
  entity_id: string;
  equipment_type?: "weapon" | "shield" | null;
  context: "shared";
  availability: "available" | "partial" | "no_data" | "not_applicable";
  affinities: string[];
  upgrade_levels: number[];
  rows: MatrixRow[];
}

function validValues(row: MatrixRow, shield: boolean): boolean {
  if (!Array.isArray(row.not_applicable_fields) || !row.not_applicable_fields.every(key => typeof key === "string")) return false;
  const valid = (value: unknown, group: string, field?: string) => value === null || (
    typeof value === "number" && Number.isFinite(value) && value >= 0 && !row.not_applicable_fields.includes(group)
    && (!field || !row.not_applicable_fields.includes(group + "." + field)));
  for (const group of Object.keys(matrixFields) as Measure[]) {
    for (const field of matrixFields[group]) {
      if (!valid(row[group]?.[field], group, field)) return false;
    }
  }
  if (shield) {
    const rates = row.guard_absorption;
    if (!rates || Object.keys(rates).length !== guardFields.length
      || !guardFields.every(field => valid(rates[field], "guard_absorption", field))
      || !valid(row.guard_boost, "guard_boost")) return false;
    const known = row.guard_boost !== null || guardFields.some(field => rates[field] !== null);
    if (known !== (row.applicability === "recorded")) return false;
  } else if (row.guard_absorption !== undefined || row.guard_boost !== undefined) return false;
  return attributes.every(field => {
    const grade = row.scaling_grades?.[field];
    return grade === null || (typeof grade === "string" && /^(?:S\+\+|[SABCDE][+-]?|U|-)$/.test(grade));
  });
}

export function matchesMatrix(data: WeaponMatrix, dataset: string, id: string, build: string, version: string) {
  if (data?.dataset_id !== dataset || data.entity_id !== id || data.build_id !== build || data.context !== "shared"
    || !Array.isArray(data.affinities) || !Array.isArray(data.upgrade_levels) || !Array.isArray(data.rows)) return false;
  if (data.availability === "no_data" || data.availability === "not_applicable") {
    return !data.rows.length && !data.affinities.length && !data.upgrade_levels.length;
  }
  const shield = data.equipment_type === "shield";
  if (shield ? dataset !== "eldenring" || version !== "1.17.1" || !/^er:weapon:[1-9]\d{0,9}$/.test(id)
    : data.equipment_type !== undefined && data.equipment_type !== "weapon") return false;
  const { affinities, upgrade_levels: levels, rows } = data;
  if (!["available", "partial"].includes(data.availability) || data.game_version !== version
    || !affinities.length || !levels.length || !rows.length
    || (shield && data.availability === "available" && rows.length !== affinities.length * levels.length)
    || new Set(affinities).size !== affinities.length
    || !affinities.every(key => typeof key === "string" && Object.hasOwn(AFFINITY_LABELS_ZH, key))
    || !levels.every((n, i) => Number.isSafeInteger(n) && n >= 0 && n <= 25 && (!i || levels[i - 1]! < n))) return false;
  const cells = new Set<string>();
  const facts = new Set<string>();
  for (const row of rows) {
    if (!row || !affinities.includes(row.affinity) || !levels.includes(row.upgrade_level) || !validValues(row, shield)
      || (shield && row.member_id !== id)
      || typeof row.member_id !== "string" || !row.member_id) return false;
    const key = row.affinity + "/" + row.upgrade_level;
    if (cells.has(key)) return false;
    cells.add(key);
    if (row.applicability === "recorded") {
      if (typeof row.fact_id !== "string" || !/^matrix:[a-f0-9]{64}$/.test(row.fact_id) || facts.has(row.fact_id)) return false;
      facts.add(row.fact_id);
    } else if (data.availability !== "partial" || row.fact_id !== null || !["ambiguous", "unavailable"].includes(row.applicability)) {
      return false;
    }
  }
  return true;
}

import type { ApiClient } from "../api/client";
import type { DetailStat } from "../api/types";
import { matrixFields, type MatrixRow } from "../api/weapon-matrix";
import type { PlayerStats } from "../player-stats";
import { floorDisplayedStat } from "../stat-display";
import { supportsTwoHanded, weaponConditions } from "./weapon-effects";
import { attackEstimate } from "./workshop-attack";

function matchesArticle(row: MatrixRow, stat: DetailStat) {
  return (["attack_power", "scaling_coefficients", "requirements"] as const).every(group => {
    const values = stat[group];
    return values && !Array.isArray(values) && matrixFields[group].every(field => {
      const actual = values[field], expected = row[group][field];
      if (stat.not_applicable_fields?.some(key => key === group || key === group + "." + field)) {
        return expected == null;
      }
      return expected == null ? actual == null : typeof actual === "number" && Math.abs(actual - expected) <= 1e-7;
    });
  });
}

export async function smithingAttack(
  api: ApiClient, build: string, stat: DetailStat, current: MatrixRow, from: MatrixRow, to: MatrixRow, signal: AbortSignal,
) {
  const active = () => !signal.aborted && api.datasetId === "eldenring";
  if (!active() || !api.weaponEffects || [current, from, to].some(row =>
    row.guard_absorption !== undefined || row.guard_boost !== undefined) || !matchesArticle(current, stat)) return;

  async function endpoint(row: MatrixRow) {
    const config = { id: row.member_id, affinity: row.affinity, level: row.upgrade_level };
    const raw = await api.weaponEffects(config.id, config.affinity, config.level, signal);
    if (!active()) return;
    const conditions = weaponConditions(raw, build, config, stat);
    if (!conditions?.attack_scaling) return;
    const detail: DetailStat = {
      ...row, context: stat.context, game_version: stat.game_version, projection_version: stat.projection_version,
    };
    return {
      detail, scaling: conditions.attack_scaling, revision: conditions.source_revision,
      twoHanded: supportsTwoHanded(conditions),
    };
  }

  const [start, end] = await Promise.all([endpoint(from), endpoint(to)]);
  if (!active() || !start || !end || start.revision !== end.revision) return;
  return (points: PlayerStats, twoHanded = false) => {
    if (!active() || (twoHanded && !(start.twoHanded && end.twoHanded))) return;
    const a = attackEstimate(start.detail, start.scaling, points, twoHanded);
    const b = attackEstimate(end.detail, end.scaling, points, twoHanded);
    if (!a || !b) return;
    // The character panel rounds each damage type before adding the displayed values.
    const rows = matrixFields.attack_power.map(field => ({
      field, start: floorDisplayedStat(a.attack[field]), end: floorDisplayedStat(b.attack[field]),
    }));
    const before = rows.reduce((sum, row) => sum + row.start, 0);
    const after = rows.reduce((sum, row) => sum + row.end, 0);
    if (Number.isSafeInteger(before) && Number.isSafeInteger(after)) return { rows, before, after };
  };
}

import { element, textLink } from "../dom";
import type { MatchedConfiguration, PlayerSearchResponse, PlayerSearchResult } from "../api/types";
import { attributes, matrixFields } from "../api/weapon-matrix";
import { detailHash } from "../entry-detail/state";
import {
  AFFINITY_LABELS_ZH, isEn, localizeAffinity, MECHANIC_LABELS_EN, MECHANIC_LABELS_ZH,
  STAT_FILTER_LABELS_EN, STAT_FILTER_LABELS_ZH, t,
} from "../i18n";
import { playerName } from "./player-display";

const configurationFields = new Set([
  "weight", "fp_cost", "stamina_cost", ...attributes, ...matrixFields.status_buildup,
]);

function fieldName(key: string): string {
  if (!configurationFields.has(key)) return "";
  if (isEn()) return STAT_FILTER_LABELS_EN[key] ?? MECHANIC_LABELS_EN[key] ?? "";
  if (key === "strength") return "力量";
  if (key === "death_blight") return "死诞";
  return STAT_FILTER_LABELS_ZH[key] ?? MECHANIC_LABELS_ZH[key] ?? "";
}

function configurationLabel(row: MatchedConfiguration, displayName: string): string {
  const title = playerName(row.entity_name);
  const name = title && title !== displayName ? title + " · " : "";
  const key = row.affinity ?? row.form_affinity;
  const affinity = key
    ? Object.hasOwn(AFFINITY_LABELS_ZH, key) ? localizeAffinity(key) : t("未标明质变", "Unspecified affinity")
    : t("基础数值", "Base stats");
  const level = row.upgrade_level == null ? "" : ` +${row.upgrade_level}`;
  const maximum = row.is_max_upgrade ? t("（已收录最高强化）", " (highest recorded upgrade)") : "";
  const context = row.context === "pvp" ? "PvP" : row.context === "pve" ? "PvE" : t("通用数值", "General Stats");
  return `${name}${affinity}${level}${maximum} · ${context}`;
}

function configurationValues(row: MatchedConfiguration): string[] {
  const grades = Object.entries(row.scaling_grades ?? {}).flatMap(([field, grade]) => {
    const stat = fieldName(field);
    if (!stat || !/^(?:S\+\+|[SABCDE][+-]?|U|-)$/.test(grade)) return [];
    return [t(`${stat}补正 ${grade}`, `${stat} scaling ${grade}`)];
  });
  const values = Object.entries(row.values ?? {}).flatMap(([key, value]) => {
    if (typeof value === "number") {
      const label = fieldName(key);
      return label ? [`${label} ${value}`] : [];
    }
    if (!value || typeof value !== "object") return [];
    return Object.entries(value).flatMap(([field, n]) => {
      const stat = STAT_FILTER_LABELS_EN[`${key}.${field}`];
      if (!stat || typeof n !== "number") return [];
      return [isEn() ? `${stat} ${n}` : `${fieldName(field)}${key === "requirements" ? "需求" : "积累"} ${n}`];
    });
  });
  return [...grades, ...values];
}

export function configurationHash(result: PlayerSearchResult, row: MatchedConfiguration): string | undefined {
  const { entity_id: id, context, upgrade_level: level } = row;
  const affinity = row.affinity ?? row.form_affinity;
  // Some Mods record affinity on a specific member while the source stat has a null axis.
  if (row.form_affinity != null && (id !== result.entity_id || row.form_affinity !== affinity)) return;
  if (!["weapon", "shield"].includes(result.entity_type) || !id
    || (id !== result.entity_id && id !== result.article_entity_id)
    || !affinity || !Object.hasOwn(AFFINITY_LABELS_ZH, affinity)
    || level == null || !Number.isSafeInteger(level) || level < 0 || level > 25
    || (context !== "shared" && context !== "pve" && context !== "pvp")) return;
  return detailHash(id, { affinity, upgradeLevel: level, context, gameVersion: "" });
}

type Conditions = PlayerSearchResponse["query_conditions"];

function matchingEffects(row: MatchedConfiguration, conditions: Conditions): string[] {
  if (!Array.isArray(row.branches) || !Array.isArray(conditions?.clauses) || conditions.issues?.length) return [];
  const effects = new Set<string>();
  for (const index of row.branches) {
    const clause = conditions.clauses[index];
    if (!Number.isSafeInteger(index) || index < 0 || !Array.isArray(clause)) continue;
    for (const part of clause) {
      if (part?.kind !== "effect" || !part.label) continue;
      const active = conditions.applied?.find(item => item.id.startsWith("condition:") && item.label === part.label);
      if (active) effects.add(isEn() && active.label_en ? active.label_en : active.label);
    }
  }
  return [...effects];
}

export function matchingConfigurations(result: PlayerSearchResult, conditions?: Conditions): HTMLElement {
  const { matching_configurations: rows = [], display_name: displayName } = result;
  const details = element("details", "result-matched-configuration");
  const summary = element("summary");
  const title = t("符合条件的数值", "Matching stats");
  const first = rows[0];
  const effects = first ? matchingEffects(first, conditions) : [];
  if (first && rows.length === 1 && effects.length && result.entity_type === "talisman"
    && first.context === "shared" && first.upgrade_level == null && !first.affinity && !first.scaling_grades) {
    return element("p", "result-matched-configuration", [...effects, ...configurationValues(first)].join(" · "));
  }
  summary.textContent = first && (first.is_max_upgrade || first.scaling_grades || configurationHash(result, first))
    ? `${title} · ${configurationLabel(first, displayName)}`
    : title;
  if (effects.length) summary.append(" · " + effects.join(" · "));
  details.append(summary);
  for (const row of rows) {
    const item = element("p", "muted");
    const href = configurationHash(result, row);
    const label = configurationLabel(row, displayName);
    if (href) {
      const link = textLink(href, label, "result-configuration-link");
      item.append(link);
    } else item.append(label);
    const values = [...configurationValues(row), ...(rows.length > 1 ? matchingEffects(row, conditions) : [])].join(" · ");
    if (values) item.append(t("：", ": "), values);
    details.append(item);
  }
  return details;
}

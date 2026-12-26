import type { MatchedConfiguration } from "../api/types";
import { AFFINITY_LABELS_ZH, isEn, localizeAffinity, MECHANIC_LABELS_EN, STAT_FILTER_LABELS_EN, t } from "../i18n";
import { playerName } from "./player-display";

const namesZh: Record<string, string> = {
  weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗",
  strength: "力量", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
  bleed: "出血", frost: "冻伤", poison: "中毒", scarlet_rot: "猩红腐败", sleep: "催眠", madness: "发狂", death_blight: "死诞",
};
const namesEn: Record<string, string> = {
  weight: "Weight", fp_cost: "FP Cost", stamina_cost: "Stamina Cost", ...MECHANIC_LABELS_EN,
};

function fieldName(key: string): string {
  return Object.hasOwn(namesZh, key) ? (isEn() ? namesEn[key] : namesZh[key]) ?? "" : "";
}

function configurationLabel(row: MatchedConfiguration, displayName: string): string {
  const title = playerName(row.entity_name);
  const name = title && title !== displayName ? title + " · " : "";
  const affinity = row.affinity
    ? Object.hasOwn(AFFINITY_LABELS_ZH, row.affinity) ? localizeAffinity(row.affinity) : t("未标明质变", "Unspecified affinity")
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

export function matchingConfigurations(rows: MatchedConfiguration[], displayName: string): HTMLDetailsElement {
  const details = document.createElement("details");
  details.className = "result-matched-configuration";
  const summary = document.createElement("summary");
  const title = t("符合条件的数值", "Matching stats");
  const first = rows[0];
  summary.textContent = first && (first.is_max_upgrade || first.scaling_grades)
    ? `${title} · ${configurationLabel(first, displayName)}`
    : title;
  details.append(summary);
  for (const row of rows) {
    const item = document.createElement("p");
    item.className = "muted";
    item.textContent = [configurationLabel(row, displayName), configurationValues(row).join(" · ")]
      .filter(Boolean).join(t("：", ": "));
    details.append(item);
  }
  return details;
}

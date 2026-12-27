import type { MatchedConfiguration, PlayerSearchResult } from "../api/types";
import { detailHash } from "../entry-detail/state";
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

export function matchingConfigurations(result: PlayerSearchResult): HTMLDetailsElement {
  const { matching_configurations: rows = [], display_name: displayName } = result;
  const details = document.createElement("details");
  details.className = "result-matched-configuration";
  const summary = document.createElement("summary");
  const title = t("符合条件的数值", "Matching stats");
  const first = rows[0];
  summary.textContent = first && (first.is_max_upgrade || first.scaling_grades || configurationHash(result, first))
    ? `${title} · ${configurationLabel(first, displayName)}`
    : title;
  details.append(summary);
  for (const row of rows) {
    const item = document.createElement("p");
    item.className = "muted";
    const href = configurationHash(result, row);
    const label = configurationLabel(row, displayName);
    if (href) {
      const link = document.createElement("a");
      link.className = "result-configuration-link";
      link.href = href;
      link.textContent = label;
      item.append(link);
    } else item.append(label);
    const values = configurationValues(row).join(" · ");
    if (values) item.append(t("：", ": "), values);
    details.append(item);
  }
  return details;
}

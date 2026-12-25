import type { MatchedConfiguration } from "../api/types";
import { AFFINITY_LABELS_ZH, isEn, localizeAffinity, MECHANIC_LABELS_EN, t } from "../i18n";

const namesZh: Record<string, string> = {
  weight: "重量", fp_cost: "专注值消耗", stamina_cost: "精力消耗",
  strength: "力量", dexterity: "灵巧", intelligence: "智力", faith: "信仰", arcane: "感应",
  bleed: "出血", frost: "冻伤", poison: "中毒", scarlet_rot: "猩红腐败", sleep: "催眠", madness: "发狂", death_blight: "死诞",
};
const namesEn: Record<string, string> = {
  weight: "Weight", fp_cost: "FP Cost", stamina_cost: "Stamina Cost", ...MECHANIC_LABELS_EN,
};

function fieldName(key: string): string {
  return (isEn() ? namesEn[key] : namesZh[key]) ?? key;
}

function configurationLabel(row: MatchedConfiguration, displayName: string): string {
  const name = row.entity_name && row.entity_name !== displayName ? row.entity_name + " · " : "";
  const affinity = row.affinity
    ? Object.hasOwn(AFFINITY_LABELS_ZH, row.affinity) ? localizeAffinity(row.affinity) : t("匹配配置", "Matched Config")
    : t("原始配置", "Base Config");
  const level = row.upgrade_level == null ? "" : ` +${row.upgrade_level}`;
  const maximum = row.is_max_upgrade ? t("（已收录最高强化）", " (highest recorded upgrade)") : "";
  const context = row.context === "pvp" ? "PvP" : row.context === "pve" ? "PvE" : t("通用数值", "General Stats");
  const branches = row.branches?.map(i => i + 1) ?? [];
  const branch = branches.length ? t(
    ` · 命中自动条件分支 ${branches.join("、")}`, ` · Matched auto-filter branch ${branches.join(", ")}`,
  ) : "";
  return `${name}${affinity}${level}${maximum} · ${context}${branch}`;
}

function configurationValues(row: MatchedConfiguration): string[] {
  const grades = Object.entries(row.scaling_grades ?? {}).map(([field, grade]) => {
    const stat = fieldName(field);
    return t(`${stat}补正 ${grade}`, `${stat} scaling ${grade}`);
  });
  const values = Object.entries(row.values ?? {}).flatMap(([key, value]) => {
    if (typeof value === "number") return [`${fieldName(key)} ${value}`];
    if (!value || typeof value !== "object") return [];
    return Object.entries(value)
      .filter(([, n]) => typeof n === "number")
      .map(([field, n]) => isEn()
        ? `${fieldName(field)} ${key === "requirements" ? "Req" : "Buildup"} ${n}`
        : `${fieldName(field)}${key === "requirements" ? "需求" : "积累"} ${n}`);
  });
  return [...grades, ...values];
}

export function matchingConfigurations(rows: MatchedConfiguration[], displayName: string): HTMLDetailsElement {
  const details = document.createElement("details");
  details.className = "result-matched-configuration";
  const summary = document.createElement("summary");
  const title = t("匹配配置", "Matching Configurations");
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

import type { DatasetChoice } from "./api/types";
import { datasetDisplayLabel, t } from "./i18n";

export function isGuideDataset(choice?: Pick<DatasetChoice, "id" | "scope">): boolean {
  return choice?.scope === "excerpt" && choice.id.endsWith("-guide");
}

export function guideScope(): string {
  return t(
    "可查名称、别名和有来源的玩法说明。战技仅列已核实的关联，暂无完整的装备数值和战灰兼容表。",
    "Search names, aliases and sourced guides. Skill links are verified individually. Full item stats and Ash of War compatibility tables are unavailable.",
  );
}

export function guideQuery(query: URLSearchParams): URLSearchParams {
  const unsupported = ["mode", "scope", "mod_diff", "numeric", "context", "stat_field", "stat_min", "stat_max"];
  if (!unsupported.some(key => query.has(key))) return query;
  const params = new URLSearchParams(query);
  for (const key of [...unsupported, "cursor", "offset"]) params.delete(key);
  return params;
}

export function renderDatasetSelector(
  host: HTMLElement, choices: DatasetChoice[], current: string, change: (dataset: string) => void,
): void {
  host.replaceChildren();
  const active = choices.find(choice => choice.id === current);
  const name = datasetDisplayLabel(current, active?.label, active?.label_en);
  if (!choices.length || (choices.length === 1 && active?.available)) {
    const label = document.createElement("span");
    label.className = "dataset-label";
    label.title = label.textContent = name;
    host.append(label);
    return;
  }

  const label = document.createElement("label");
  label.className = "dataset-selector";
  const select = document.createElement("select");
  select.setAttribute("aria-label", t("选择资料集", "Select dataset"));
  select.title = name;
  if (!active) {
    const unknown = new Option(t("不可用的数据集：", "Unavailable dataset: ") + current, current, false, true);
    unknown.disabled = true;
    select.append(unknown);
  }
  const ordinary = document.createElement("optgroup");
  ordinary.label = t("游戏与 Mod", "Game and mods");
  const guides = document.createElement("optgroup");
  guides.label = t("玩法指南", "Gameplay guides");
  const grouped = choices.some(isGuideDataset);
  for (const choice of choices) {
    const full = datasetDisplayLabel(choice.id, choice.label, choice.label_en);
    const option = new Option(full, choice.id, false, choice.id === current);
    if (isGuideDataset(choice)) {
      option.label = full.replace(/\s*·\s*(?:玩法指南|Gameplay Guide)$/iu, "").replace(/^Elden Ring\s+/iu, "") || full;
      option.title = full;
    }
    option.disabled = !choice.available;
    const parent = !grouped ? select : isGuideDataset(choice) ? guides : ordinary;
    parent.append(option);
  }
  if (ordinary.childElementCount) select.append(ordinary);
  if (guides.childElementCount) select.append(guides);
  select.value = current;
  select.addEventListener("change", () => change(select.value));
  label.append(select);
  host.append(label);
}

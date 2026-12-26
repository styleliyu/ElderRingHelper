import type {
  DatasetChoice, DatasetComparisonField, DatasetComparisonItem,
} from "../api/types";
import { compareSlotsHash } from "../compare-state";
import { datasetDisplayLabel, displayEntryNames, localizeAffinity, t } from "../i18n";
import { datasetHref, entryHash } from "../router";

const FIELDS = new Map<string, [string, string]>([
  ["weight", ["重量", "Weight"]],
  ["requirements.strength", ["力气需求", "Strength required"]],
  ["requirements.dexterity", ["灵巧需求", "Dexterity required"]],
  ["requirements.intelligence", ["智力需求", "Intelligence required"]],
  ["requirements.faith", ["信仰需求", "Faith required"]],
  ["requirements.arcane", ["感应需求", "Arcane required"]],
  ["fp_cost", ["专注消耗", "FP cost"]],
  ["stamina_cost", ["精力消耗", "Stamina cost"]],
]);
const STATUS: Record<DatasetComparisonField["comparison"], [string, string]> = {
  modified: ["有改动", "Changed"], equal: ["相同", "Equal"],
  inherited: ["沿用原版", "Inherited"], uncompared: ["未比对", "Not compared"],
};

function configuration(slot: DatasetComparisonField["slot"]): string {
  const form = slot.form === "base" ? t("基础形态", "Base form") : slot.form;
  const mode = slot.context === "shared" ? t("通用", "Shared") : slot.context === "pvp" ? "PvP" : "PvE";
  return [form, localizeAffinity(slot.affinity), `+${slot.level}`, mode, slot.route].filter(Boolean).join(" · ");
}

function valueCell(state: DatasetComparisonField["original_state"], value: DatasetComparisonField["original_value"]): HTMLTableCellElement {
  const cell = document.createElement("td");
  if (state === "known" && value !== null) {
    cell.textContent = typeof value === "boolean" ? (value ? t("是", "Yes") : t("否", "No")) : String(value);
    return cell;
  }
  cell.className = "muted";
  switch (state) {
    case "absent": cell.textContent = t("无此项", "Absent"); break;
    case "na": cell.textContent = t("不适用", "Not applicable"); break;
    case "unknown": cell.textContent = t("未知", "Unknown"); break;
    default: cell.textContent = t("未收录", "Not recorded");
  }
  return cell;
}

function header(entry: DatasetComparisonItem["target"], datasets: Map<string, DatasetChoice>): HTMLTableCellElement {
  const cell = document.createElement("th");
  cell.scope = "col";
  const choice = datasets.get(entry.dataset_id);
  const dataset = datasetDisplayLabel(entry.dataset_id, choice?.label, choice?.label_en);
  const label = document.createElement("span");
  label.textContent = dataset;
  cell.append(label);
  if (entry.entity_id !== null) {
    const link = document.createElement("a");
    link.href = datasetHref(entry.dataset_id, entryHash(entry.entity_id));
    link.textContent = displayEntryNames(entry.name, entry.name_en).primary;
    link.setAttribute("aria-label", [dataset, link.textContent, t("词条详情", "Entry details")].join(" · "));
    cell.append(link);
  } else {
    const removed = document.createElement("strong");
    removed.textContent = t("已移除", "Removed");
    cell.append(removed);
  }
  const release = document.createElement("small");
  release.textContent = entry.release;
  cell.append(release);
  return cell;
}

function fieldRow(field: DatasetComparisonField, showConfig: boolean): HTMLTableRowElement {
  const row = document.createElement("tr");
  row.dataset.comparison = field.comparison;
  const label = document.createElement("th");
  label.scope = "row";
  const { slot } = field;
  const names = FIELDS.get(slot.field);
  const unit = slot.unit === "attribute_points" ? t("（点）", " (points)")
    : ["weight", "fp", "stamina"].includes(slot.unit) ? "" : ` (${slot.unit})`;
  label.textContent = (names ? t(...names) : slot.field.replace(/[._]/g, " ")) + unit;
  const status = document.createElement("small");
  status.textContent = t(...STATUS[field.comparison]);
  label.append(status);
  if (showConfig) {
    const config = document.createElement("small");
    config.textContent = configuration(slot);
    label.append(config);
  }
  row.append(label, valueCell(field.original_state, field.original_value), valueCell(field.target_state, field.target_value));
  return row;
}

export function renderComparison(item: DatasetComparisonItem, datasets: Map<string, DatasetChoice>): HTMLElement {
  const table = document.createElement("table");
  const target = datasets.get(item.target.dataset_id);
  const label = datasetDisplayLabel(item.target.dataset_id, target?.label, target?.label_en);
  table.setAttribute("aria-label", t(`原版与${label}对照`, `Base game vs. ${label}`));
  const fields = document.createElement("th");
  fields.scope = "col";
  fields.textContent = t("对照项目", "Field");
  const configs = new Set(item.fields.map(field => configuration(field.slot)));
  if (configs.size === 1) {
    const common = document.createElement("small");
    common.textContent = [...configs][0]!;
    fields.append(common);
  }
  table.createTHead().insertRow().append(fields, header(item.original, datasets), header(item.target, datasets));
  const body = table.createTBody();
  if (item.status === "removed" || !item.fields.length) {
    const note = body.insertRow().insertCell();
    note.colSpan = 3;
    note.textContent = item.status === "removed"
      ? t("经核验，该 Mod 在此版本中移除了该词条。", "This entry was confirmed removed in this mod release.")
      : t("已核验对应关系，暂无可对照的字段。", "The match is verified. No fields are available for comparison.");
  } else {
    for (const field of item.fields) body.append(fieldRow(field, configs.size > 1));
  }
  const section = document.createElement("section");
  section.className = "version-pair";
  if (item.status === "matched" && item.target.entity_id) {
    const tools = document.createElement("div");
    tools.className = "version-pair__actions";
    if (item.fields.length) {
      const changed = item.fields.filter(field => field.comparison === "modified").length;
      const pending = item.fields.filter(field => field.comparison === "uncompared").length;
      const summary = document.createElement("span");
      summary.className = "version-pair__count";
      summary.textContent = [
        t("共 " + item.fields.length + " 项", item.fields.length + " fields"),
        t("改动 " + changed + " 项", changed + " changed"),
        pending ? t("未比对 " + pending + " 项", pending + " unreviewed") : "",
      ].filter(Boolean).join(" · ");
      tools.append(summary);
      if (changed && changed < item.fields.length) {
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "button button--quiet";
        toggle.setAttribute("aria-pressed", "false");
        toggle.textContent = t("只看改动", "Changes only");
        toggle.onclick = () => {
          const filter = toggle.getAttribute("aria-pressed") !== "true";
          toggle.setAttribute("aria-pressed", String(filter));
          for (const row of body.rows) row.hidden = filter && row.dataset.comparison !== "modified";
        };
        tools.append(toggle);
      }
    }
    const pairLink = document.createElement("a");
    pairLink.className = "text-link version-pair__link";
    pairLink.textContent = t("在对比页并排查看", "Open side by side");
    pairLink.href = compareSlotsHash([
      { dataset: item.original.dataset_id, id: item.original.entity_id },
      { dataset: item.target.dataset_id, id: item.target.entity_id },
    ]);
    tools.append(pairLink);
    section.append(tools);
  }
  section.append(table);
  return section;
}

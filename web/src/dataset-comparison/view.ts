import { button, element } from "../dom";
import type {
  DatasetChoice, DatasetComparisonField, DatasetComparisonItem,
} from "../api/types";
import { compareSlotsHash, type CompareSlot } from "../compare-state";
import { datasetVersion } from "../dataset-selection";
import { detailHash, type DetailPageState } from "../entry-detail/state";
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

function reviewedDifference(field: DatasetComparisonField): string {
  const { slot, original_value: left, target_value: right } = field;
  const units = slot.field === "weight" ? "weight" : slot.field === "fp_cost" ? "fp"
    : slot.field === "stamina_cost" ? "stamina" : "attribute_points";
  if (field.comparison !== "modified" || field.original_state !== "known" || field.target_state !== "known"
      || !FIELDS.has(slot.field) || slot.unit !== units || !slot.affinity || !slot.form
      || !Number.isInteger(slot.level) || slot.level < 0 || !["shared", "pve", "pvp"].includes(slot.context)
      || typeof left !== "number" || typeof right !== "number" || !Number.isFinite(left) || !Number.isFinite(right)
      || left < 0 || right < 0 || left === right) return "";
  const diff = right - left;
  const amount = Number(diff.toFixed(5)) || Number(diff.toPrecision(3));
  return t("较原版 ", "vs. base ") + (amount > 0 ? "+" : "") + amount;
}

function valueCell(state: DatasetComparisonField["original_state"], value: DatasetComparisonField["original_value"]): HTMLTableCellElement {
  const cell = element("td");
  if (state === "known" && value != null) {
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

interface Origin {
  dataset: string;
  state: DetailPageState;
}

function header(entry: DatasetComparisonItem["target"], datasets: Map<string, DatasetChoice>, origin?: Origin): HTMLTableCellElement {
  const cell = element("th");
  cell.scope = "col";
  const choice = datasets.get(entry.dataset_id);
  const dataset = datasetDisplayLabel(entry.dataset_id, choice?.label, choice?.label_en);
  const label = element("span", undefined, dataset);
  cell.append(label);
  if (entry.entity_id !== null) {
    const link = element("a");
    link.href = datasetHref(entry.dataset_id, origin?.dataset === entry.dataset_id
      ? detailHash(entry.entity_id, origin.state) : entryHash(entry.entity_id));
    link.textContent = displayEntryNames(entry.name, entry.name_en).primary;
    link.setAttribute("aria-label", [dataset, link.textContent, t("词条详情", "Entry details")].join(" · "));
    cell.append(link);
  } else {
    const removed = element("strong", undefined, t("已移除", "Removed"));
    cell.append(removed);
  }
  const version = choice && datasetVersion(choice);
  if (version) cell.append(element("small", undefined, version));
  return cell;
}

function comparable(state: DatasetComparisonField["original_state"], value: DatasetComparisonField["original_value"]) {
  return state === "absent" || (state === "known" && value != null);
}

function fieldRow(field: DatasetComparisonField, config: string, shared: boolean) {
  const row = element("tr");
  const comparison = comparable(field.original_state, field.original_value) && comparable(field.target_state, field.target_value)
    ? field.comparison : "uncompared";
  row.dataset.comparison = comparison;
  const label = element("th");
  label.scope = "row";
  const { slot } = field;
  const names = FIELDS.get(slot.field);
  const unit = slot.unit === "attribute_points" ? t("（点）", " (points)")
    : ["weight", "fp", "stamina"].includes(slot.unit) ? "" : ` (${slot.unit})`;
  label.textContent = (names ? t(...names) : slot.field.replace(/[._]/g, " ")) + unit;
  const key = (label.textContent + " " + config).normalize("NFKC").toLowerCase();
  const status = element("small", undefined, [t(...STATUS[comparison]), reviewedDifference(field)].filter(Boolean).join(" · "));
  label.append(status);
  if (!shared) label.append(element("small", undefined, config));
  row.append(label, valueCell(field.original_state, field.original_value), valueCell(field.target_state, field.target_value));
  return { row, comparison, key, level: slot.level };
}

function fieldFilters(tools: HTMLElement, rows: ReturnType<typeof fieldRow>[], label: string) {
  const long = rows.length >= 5;
  const states = new Set(rows.map(row => row.comparison));
  if (!long && (!states.has("modified") || states.size === 1)) return;
  const search = element("input");
  const notice = element("span");
  const toggles: HTMLButtonElement[] = [];
  let active = "";
  function apply(next = active) {
    active = next;
    for (const toggle of toggles) toggle.setAttribute("aria-pressed", String(toggle.value === active));
    const terms = search.value.normalize("NFKC").trim().toLowerCase().split(/\s+|(?=\+)/);
    let found = false;
    for (const { row, comparison, key, level } of rows) {
      row.hidden = (!!active && comparison !== active)
        || !terms.every(term => /^\+?\d+$/.test(term) ? +term === level : key.includes(term));
      if (!row.hidden) found = true;
    }
    reset.hidden = !active && !search.value;
    notice.textContent = found ? "" : t("没有匹配的对照项目", "No matching fields");
  }
  const reset = button(t("清除筛选", "Clear filters"), () => {
    search.value = "";
    apply("");
    search.focus({ preventScroll: true });
  });
  if (long) {
    search.type = "search";
    search.placeholder = t("搜索对照项目或强化等级", "Search fields or settings");
    search.setAttribute("aria-label", label + " · " + search.placeholder);
    search.oninput = () => apply();
    search.onkeydown = event => {
      if (event.key !== "Escape" || event.isComposing || reset.hidden) return;
      event.preventDefault();
      event.stopPropagation();
      reset.click();
    };
    tools.append(search);
  }
  if (states.size > 1) {
    for (const mode of ["modified", "uncompared"] as const) {
      if (!states.has(mode) || (!long && mode === "uncompared")) continue;
      const toggle = button(mode === "modified" ? t("只看改动", "Changes only") : t("只看未比对", "Not compared only"),
        () => apply(active === mode ? "" : mode));
      toggle.value = mode;
      toggle.setAttribute("aria-pressed", "false");
      toggles.push(toggle);
      tools.append(toggle);
    }
  }
  if (long) {
    reset.hidden = true;
    notice.setAttribute("role", "status");
    tools.append(reset, notice);
  }
}

export function renderComparison(item: DatasetComparisonItem, datasets: Map<string, DatasetChoice>, origin?: Origin): HTMLElement {
  const table = element("table");
  const target = datasets.get(item.target.dataset_id);
  const label = datasetDisplayLabel(item.target.dataset_id, target?.label, target?.label_en);
  table.setAttribute("aria-label", t(`原版与${label}对照`, `Base game vs. ${label}`));
  const fields = element("th");
  fields.scope = "col";
  fields.textContent = t("对照项目", "Field");
  const compared = item.status === "matched" ? item.fields : [];
  const configs = compared.map(field => configuration(field.slot));
  const shared = new Set(configs).size === 1;
  if (shared) fields.append(element("small", undefined, configs[0]!));
  table.createTHead().insertRow().append(fields, header(item.original, datasets, origin), header(item.target, datasets, origin));
  const body = table.createTBody();
  const rows = compared.map((field, i) => fieldRow(field, configs[i]!, shared));
  if (!rows.length) {
    const note = body.insertRow().insertCell();
    note.colSpan = 3;
    note.textContent = item.status === "removed"
      ? t("经核验，该 Mod 在此版本中移除了该词条。", "This entry was confirmed removed in this mod release.")
      : t("已确认是同一词条，暂无可对照的项目。", "The match is verified. No fields are available for comparison.");
  } else {
    body.append(...rows.map(field => field.row));
  }
  const section = element("section", "version-pair");
  if (item.status === "matched" && item.target.entity_id) {
    const tools = element("div", "version-pair__actions");
    fieldFilters(tools, rows, label + " · " + displayEntryNames(item.target.name, item.target.name_en).primary);
    const pairLink = element("a", "text-link version-pair__link", t("在对比页并排查看", "Open side by side"));
    const slot = (dataset: string, id: string): CompareSlot => {
      if (origin?.dataset !== dataset) return { dataset, id };
      const { context, affinity, upgradeLevel } = origin.state;
      return { dataset, id, context: context || undefined, affinity: affinity || undefined, upgrade: upgradeLevel ?? undefined };
    };
    pairLink.href = compareSlotsHash([
      slot(item.original.dataset_id, item.original.entity_id),
      slot(item.target.dataset_id, item.target.entity_id),
    ]);
    tools.append(pairLink);
    if (origin && (origin.state.upgradeLevel != null || origin.state.affinity || origin.state.context)) {
      const note = element("small", "version-pair__scope");
      note.textContent = t("并排查看保留来源词条的配置，另一侧可单独调整。",
        "This table uses reviewed settings. Side-by-side view keeps your source settings and lets you adjust the other entry.");
      tools.append(note);
    }
    section.append(tools);
  }
  section.append(table);
  return section;
}

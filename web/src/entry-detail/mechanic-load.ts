import type { DetailSourceReference, DetailStat, EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { loadBand, loadBandGuide } from "../loadout-weight";
import { element } from "./matrix-table";
import { questCue, type QuestCue } from "./quest-wording";
import { hasItemDescription } from "./registry";

const VERSION = "1.17.1";
const WEIGHT_BUILD = "exe 2.7.1.0; Steam build 25080141";
const MENU = "vanilla:MenuValueTableParam:50..53";
const LABELS = "vanilla:GR_MenuText:10510..10516,30401";

export const loadExamples: readonly string[] = [
  "er:weapon:9060000", "er:protector:1000000", "er:weapon:31000000", "er:accessory:1032",
];

function readable(detail: EntryDetailResponse) {
  return detail.schema_version === "entry-detail-v1" && detail.status === "found" && detail.profile === "local-full"
    && !!detail.build_id && !!detail.data_version && !detail.mod_item && Array.isArray(detail.sections)
    && (!("dataset_id" in detail) || detail.dataset_id === "eldenring")
    && ["available", "partial"].includes(detail.entry?.availability);
}

function parameter(ref: DetailSourceReference, version: string) {
  return ref?.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
    && ref.game_version === version && /^sha256:[0-9a-f]{64}$/.test(ref.revision ?? "");
}

export function confirmsDescription(detail: EntryDetailResponse, cue: string | QuestCue) {
  const [section, duplicate] = detail.sections.filter(item => item.kind === "overview");
  const description = section?.data?.description;
  return !duplicate && section?.availability === "available" && section.context?.context === "shared"
    && section.context.game_version === WEIGHT_BUILD && typeof description === "string"
    && description === detail.entry.description
    && section.source_refs?.some(ref => ref?.source_id === "local_game_zh_text" && ref.kind === "fact"
      && ref.game_version === WEIGHT_BUILD && /^sha256:[0-9a-f]{64}$/.test(ref.revision ?? ""))
    && section.source_refs.some(ref => parameter(ref, WEIGHT_BUILD))
    && matchesDescription(description.replace(/\s/g, ""), cue);
}

function matchesDescription(description: string, cue: string | QuestCue) {
  return typeof cue === "string" ? description.includes(cue) : questCue(description, cue) !== undefined;
}

function equipment(detail: EntryDetailResponse, current?: DetailStat) {
  if (!readable(detail)) return;
  const { entity_type: type, entity_id: id, detail_kind, subcategory } = detail.entry;
  if (type !== detail_kind || type !== subcategory || !["weapon", "shield", "armor", "talisman"].includes(type)) return;
  const armor = type === "armor";
  const charm = type === "talisman";
  const identifier = armor ? /^er:protector:\d{1,10}$/ : charm ? /^er:accessory:\d{1,10}$/ : /^er:weapon:\d{1,10}$/;
  if (!identifier.test(id)) return;
  const kind = armor ? "armor" : charm ? "equipment" : "weapon";
  const matches = detail.sections.filter(section => section?.kind === kind);
  const section = matches[0];
  const data = section?.data;
  const version = charm && section?.context?.game_version === WEIGHT_BUILD ? WEIGHT_BUILD : VERSION;
  if (matches.length !== 1 || !section || !["available", "partial"].includes(section.availability)
    || section.context?.game_version !== version || section.context.context !== "shared"
    || data?.equipment_type !== type || ((kind === "weapon" || data.detail_kind != null) && data.detail_kind !== type)
    || !Array.isArray(data.stats) || data.stats.length !== 1 || !Array.isArray(section.source_refs)) return;
  const stat: DetailStat | undefined = kind === "weapon" ? current ?? data.stats[0] : data.stats[0];
  if (stat?.game_version !== version || stat.context !== "shared" || (!charm && stat.projection_version !== "p10-equipment-v1")
    || !Array.isArray(stat.source_refs) || !stat.source_refs.some(ref => parameter(ref, version)
      && section.source_refs.some(other => parameter(other, version) && ref.revision === other.revision))
    || (stat.not_applicable_fields != null && (!Array.isArray(stat.not_applicable_fields) || stat.not_applicable_fields.includes("weight")))
    || typeof stat.weight !== "number" || !Number.isFinite(stat.weight) || stat.weight <= 0) return;
  if (charm) {
    // The compact title contains the weight, so the description is the stable chapter.
    const overview = detail.sections.find(item => item.kind === "overview");
    if (stat.affinity != null || stat.upgrade_level != null || section.context.affinity != null
      || section.context.upgrade_level != null || !overview || !hasItemDescription(overview, detail.entry, detail.sections)) return;
    return { anchor: "section-overview", weight: stat.weight, type };
  }
  return { anchor: "section-" + kind, weight: stat.weight, type };
}

export function loadEvidence(
  detail: EntryDetailResponse, current?: DetailStat,
): { anchor: string; note: string } | undefined {
  const item = equipment(detail, current);
  if (!item) return;
  const type = item.type === "armor" ? t("防具", "Armor") : item.type === "shield" ? t("盾牌", "Shield")
    : item.type === "talisman" ? t("护符", "Talisman") : t("武器", "Weapon");
  if (item.type === "talisman" && /^er:accessory:103[012]$/.test(detail.entry.entity_id)
    && confirmsDescription(detail, "提升装备重量的上限")) {
    return { anchor: item.anchor, note: t(`护符重 ${item.weight}，也能提高装备重量上限。换上后要一起看总重量和上限。`,
      `Weighs ${item.weight} and raises max equip load. Check the new total and maximum together.`) };
  }
  return {
    anchor: item.anchor,
    note: t(`${type}参数所列重量为 ${item.weight}，装备后计入总重量。`,
      `${type} stats list a weight of ${item.weight}. It counts toward equip load when equipped.`),
  };
}

function isLoadRule(rule: EntryDetailResponse) {
  if (!readable(rule) || rule.entry.entity_id !== "er:mechanic:vanilla-equip-load"
    || rule.entry.entity_type !== "mechanic" || rule.entry.detail_kind !== "mechanic") return false;
  const sections = rule.sections.filter(item => item?.kind === "mechanic");
  const section = sections[0];
  const data = section?.data;
  return sections.length === 1 && section?.availability === "available" && section.context?.game_version === VERSION
    && section.context.context === "shared" && data?.dataset_id === "eldenring" && data.mode === "standard"
    && data.evidence_level === "game_param" && Array.isArray(section.source_refs) && [MENU, LABELS].every(id => section.source_refs.some(
      ref => ref?.source_id === id && ref.kind === "fact" && ref.revision === VERSION && ref.game_version === VERSION,
    ));
}

function input(parent: HTMLElement, title: string, minimum: string) {
  const label = element("label", title);
  const field = element("input");
  field.type = "number";
  field.inputMode = "decimal";
  field.min = minimum;
  field.step = "0.1";
  label.append(field);
  parent.append(label);
  return field;
}

export function loadControl(
  rule: EntryDetailResponse, examples: readonly EntryDetailResponse[] = [],
): HTMLElement | undefined {
  if (!isLoadRule(rule)) return;
  const box = element("fieldset", undefined, "mechanic-links__load");
  box.append(element("legend", t("试算装备重量", "Check equip load")));
  const current = input(box, t("当前重量", "Current load"), "0");
  const limit = input(box, t("重量上限", "Maximum load"), "0.1");
  const changes = element("select");
  changes.append(new Option(t("保持当前装备", "No change"), "0"));
  const seen = new Set<string>();
  for (const example of examples) {
    if (example.build_id !== rule.build_id || example.data_version !== rule.data_version) continue;
    const item = equipment(example);
    if (!item || !Number.isSafeInteger(item.weight * 10) || seen.has(example.entry.entity_id)) continue;
    const { name_zh, name_en } = example.entry;
    if (!name_zh?.trim() && !name_en?.trim()) continue;
    const name = displayEntryNames(name_zh, name_en).primary;
    seen.add(example.entry.entity_id);
    changes.append(
      new Option(t(`装备 ${name} (+${item.weight})`, `Equip ${name} (+${item.weight})`), String(item.weight)),
      new Option(t(`卸下 ${name} (−${item.weight})`, `Unequip ${name} (−${item.weight})`), String(-item.weight)),
    );
  }
  if (seen.size) {
    const label = element("label", t("试换一件", "Try one item"));
    label.append(changes);
    box.append(label);
  }
  const result = element("output");
  result.setAttribute("aria-live", "polite");
  box.append(result, loadBandGuide());
  if (seen.size) {
    const reminder = element("small", t("试换只加减重量。上限有变时，请填写换装后的上限。",
      "Only weight is added or removed. Enter the new maximum if it changes."), "muted");
    reminder.hidden = true;
    changes.addEventListener("change", () => { reminder.hidden = changes.value === "0"; });
    box.append(reminder);
  }

  function update() {
    const before = current.valueAsNumber * 10;
    const max = limit.valueAsNumber * 10;
    const total = before + Number(changes.value) * 10;
    if (!current.value && !limit.value) {
      result.value = "";
    } else if (!Number.isSafeInteger(before) || before < 0 || !Number.isSafeInteger(max) || max <= 0 || !Number.isSafeInteger(total)) {
      result.value = t("请输入当前重量和大于零的上限，最多一位小数。", "Enter a nonnegative load and a positive maximum, up to one decimal place.");
    } else if (total < 0) {
      result.value = t("这件装备比当前总重量还重，无法卸下。", "This item weighs more than your current load.");
    } else {
      const gap = Math.abs(max - total) / 10;
      const balance = total > max ? t(`超出上限 ${gap}`, `${gap} over the maximum`) : t(`剩余 ${gap}`, `${gap} remaining`);
      const { label, percent, ceiling } = loadBand(total / 10, max / 10);
      const band = t(label, ceiling === 30 ? "Light" : ceiling === 70 ? "Medium" : ceiling === 100 ? "Heavy" : "Overloaded");
      const rounded = Number(percent.toFixed(2));
      const sign = rounded === percent || ![30, 70, 100].includes(rounded) ? "" : percent < rounded ? "<" : ">";
      result.value = t(`总重量 ${total / 10} / ${max / 10} · ${balance}`, `Load ${total / 10} / ${max / 10} · ${balance}`)
        + ` · ${sign}${rounded}% · ${band}`;
    }
  }
  current.oninput = limit.oninput = changes.onchange = update;
  update();
  return box;
}

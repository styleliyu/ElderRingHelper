import type { DetailSourceReference, DetailStat, EntryDetailResponse } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { element } from "./matrix-table";

const VERSION = "1.17.1";
const MENU = "vanilla:MenuValueTableParam:50..53";
const LABELS = "vanilla:GR_MenuText:10510..10516,30401";

export const loadExamples: readonly string[] = ["er:weapon:9060000", "er:protector:1000000", "er:weapon:31000000"];

function readable(detail: EntryDetailResponse) {
  return detail.schema_version === "entry-detail-v1" && detail.status === "found" && detail.profile === "local-full"
    && !!detail.build_id && !!detail.data_version && !detail.mod_item && Array.isArray(detail.sections)
    && ["available", "partial"].includes(detail.entry?.availability);
}

function parameter(ref: DetailSourceReference) {
  return ref?.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
    && ref.game_version === VERSION && /^sha256:[0-9a-f]{64}$/.test(ref.revision ?? "");
}

function equipment(detail: EntryDetailResponse, current?: DetailStat) {
  if (!readable(detail)) return;
  const { entity_type: type, entity_id: id, detail_kind, subcategory } = detail.entry;
  if (type !== detail_kind || type !== subcategory || !["weapon", "shield", "armor"].includes(type)) return;
  const armor = type === "armor";
  if (!(armor ? /^er:protector:\d{1,10}$/ : /^er:weapon:\d{1,10}$/).test(id)) return;
  // Shield stats are rendered in the weapon chapter. Compact talismans have no equipment anchor.
  const kind = armor ? "armor" : "weapon";
  const matches = detail.sections.filter(section => section?.kind === kind);
  const section = matches[0];
  const data = section?.data;
  if (matches.length !== 1 || !section || !["available", "partial"].includes(section.availability)
    || section.context?.game_version !== VERSION || section.context.context !== "shared"
    || data?.equipment_type !== type || ((!armor || data.detail_kind != null) && data.detail_kind !== type)
    || !Array.isArray(data.stats) || data.stats.length !== 1
    || !Array.isArray(section.source_refs) || !section.source_refs.some(parameter)) return;
  const stat: DetailStat | undefined = armor ? data.stats[0] : current ?? data.stats[0];
  if (stat?.game_version !== VERSION || stat.context !== "shared" || stat.projection_version !== "p10-equipment-v1"
    || !Array.isArray(stat.source_refs) || !stat.source_refs.some(parameter)
    || (stat.not_applicable_fields != null && (!Array.isArray(stat.not_applicable_fields) || stat.not_applicable_fields.includes("weight")))
    || typeof stat.weight !== "number" || !Number.isFinite(stat.weight) || stat.weight <= 0) return;
  return { anchor: "section-" + kind, weight: stat.weight, type };
}

export function loadEvidence(
  detail: EntryDetailResponse, current?: DetailStat,
): { anchor: string; note: string } | undefined {
  const item = equipment(detail, current);
  if (!item) return;
  const type = item.type === "armor" ? t("防具", "Armor") : item.type === "shield" ? t("盾牌", "Shield") : t("武器", "Weapon");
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
  box.append(result, element("p", t(
    "游戏显示轻、中、重、过重四档。这里只比较重量，档位请在游戏中确认。",
    "The game shows Light, Medium, Heavy and Overloaded. Check your load category in game.",
  ), "mechanic-links__note"));

  function update() {
    // The menu rows identify labels only. Do the weight arithmetic in integer tenths.
    const before = current.valueAsNumber * 10;
    const max = limit.valueAsNumber * 10;
    const total = before + Number(changes.value) * 10;
    if (!Number.isSafeInteger(before) || before < 0 || !Number.isSafeInteger(max) || max <= 0 || !Number.isSafeInteger(total)) {
      result.value = t("请输入当前重量和大于零的上限，最多一位小数。", "Enter a nonnegative load and a positive maximum, up to one decimal place.");
    } else if (total < 0) {
      result.value = t("这件装备比当前总重量还重，无法卸下。", "This item weighs more than your current load.");
    } else {
      const gap = Math.abs(max - total) / 10;
      const balance = total > max ? t(`超出上限 ${gap}`, `${gap} over the maximum`) : t(`剩余 ${gap}`, `${gap} remaining`);
      result.value = t(`总重量 ${total / 10} / ${max / 10} · ${balance}`, `Load ${total / 10} / ${max / 10} · ${balance}`);
    }
  }
  current.oninput = limit.oninput = changes.onchange = update;
  update();
  return box;
}

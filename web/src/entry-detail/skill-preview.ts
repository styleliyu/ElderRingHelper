import type { EntryDetailResponse, EntryLinks, EntrySummaryItem, SkillData, SkillRecord } from "../api/types";
import { element, textLink } from "../dom";
import { displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import { weaponTypeLabel } from "../search/catalog";
import "./skill-preview.css";

type Item = EntryLinks["items"][number];
type ReaderSource = Partial<Omit<EntryDetailResponse, "entry">> & {
  build_id: string;
  entry?: Partial<EntryDetailResponse["entry"]>;
};

export interface SkillPreviewContext {
  readonly dataset: string;
  readonly build: string;
  readonly sourceId: string;
  readonly targetId: string;
  readonly targetType: Item["entity_type"];
  readonly binding: Readonly<Item["bindings"][number]>;
  readonly ashes: ReadonlyMap<string, string | null>;
}

const previews = new WeakMap<Element, SkillPreviewContext>();
const captions = new WeakMap<EntryLinks, Map<string, string | null>>();

function ashNames(result: EntryLinks) {
  let names = captions.get(result);
  if (!names) {
    names = new Map();
    captions.set(result, names);
  }
  return names;
}

// The list obtains these summaries for the same response and build. Never share names across pages or datasets.
export function bindSkillPreviewAshes(
  result: EntryLinks, items: ReadonlyMap<string, EntrySummaryItem>, missingIds: readonly string[],
): void {
  if (result.availability !== "available" || result.kind !== "ash_compatible") return;
  const names = ashNames(result);
  for (const [id, item] of items) {
    names.set(id, item?.entity_id === id && item.entity_type === "ash_of_war" ? nameOf(item) ?? null : null);
  }
  for (const id of missingIds) names.set(id, null);
}

export function bindSkillPreview(element: HTMLElement, result: EntryLinks, item: Item): void {
  previews.delete(element);
  if (result.availability !== "available" || !Array.isArray(result.items) || !result.items.includes(item)
    || !result.build_id?.trim() || !result.dataset_id?.trim() || result.dataset_id.endsWith("-guide")
    || !Array.isArray(result.weapon_types) || !Array.isArray(item.bindings)) return;

  const incoming = result.direction === "in";
  if (incoming ? !["weapon", "shield"].includes(item.entity_type)
    : result.direction !== "out" || item.entity_type !== "skill") return;
  const weapon = incoming ? item.id : result.entity_id;
  const other = incoming ? result.entity_id : item.id;
  // A primary article may group other configurations. Only the exact member can explain this preview.
  const matches = item.bindings.filter(row => row?.weapon_id === weapon);
  const binding = matches[0];
  if (matches.length !== 1 || !binding || binding.source_kind !== "equipment_binding" || !binding.edge_id?.trim()
    || !/^er:weapon:\d+$/.test(weapon) || !/^er:skill:\d+$/.test(binding.skill_id)
    || (other !== binding.skill_id && !(incoming && other === binding.ash_id))
    || typeof binding.replaceable !== "boolean" || (item.weapon_type !== null && binding.weapon_type !== item.weapon_type)
    || (binding.weapon_type !== null && !result.weapon_types.includes(binding.weapon_type))) return;

  if (result.kind === "built_in") {
    if (binding.slot_role !== "default_active" || binding.ash_id !== null
      || !["slot", "infusion_enabled"].includes(binding.replacement_basis)
      || (binding.replacement_basis === "infusion_enabled" && !binding.replaceable)) return;
  } else if (result.kind !== "ash_compatible" || binding.slot_role !== "compatible_candidate"
    || binding.replacement_basis !== "slot" || binding.replaceable !== true
    || !binding.ash_id || !/^er:gem:\d+$/.test(binding.ash_id)) return;

  previews.set(element, {
    dataset: result.dataset_id, build: result.build_id, sourceId: result.entity_id,
    targetId: item.id, targetType: item.entity_type, binding: { ...binding }, ashes: ashNames(result),
  });
}

export function readSkillPreview(trigger?: Element | null): SkillPreviewContext | undefined {
  return trigger ? previews.get(trigger) : undefined;
}

function visible(detail: ReaderSource, context: SkillPreviewContext, id: string): detail is EntryDetailResponse {
  const entry = detail.entry;
  return detail.schema_version === "entry-detail-v1" && detail.status === "found" && detail.profile === "local-full"
    && detail.build_id === context.build && (!("dataset_id" in detail) || detail.dataset_id === context.dataset)
    && entry?.entity_id === id && entry.detail_kind === entry.entity_type
    && (entry.availability === "available" || entry.availability === "partial")
    && Array.isArray(detail.sections) && !detail.mod_item;
}

function sharedSection(detail: EntryDetailResponse, kind: string) {
  const sections = detail.sections.filter(section => section?.kind === kind);
  const section = sections[0];
  if (sections.length === 1 && section?.availability === "available" && section.data
    && section.context?.context === "shared" && section.context.game_version?.trim()) return section;
}

function resolved(row: SkillRecord | null | undefined, id: string, owner?: string): row is SkillRecord {
  if (row?.entity_id !== id || row.resolution_status !== "resolved") return false;
  // A dedicated skill may use the exact weapon's skill anchor as its canonical article.
  return row.canonical_target === id || (owner !== undefined && row.classification === "dedicated"
    && row.canonical_target === owner + "#skill-" + id.slice("er:skill:".length));
}

function matchingSlot(data: SkillData, binding: SkillPreviewContext["binding"]) {
  const slot = data.active_slot;
  const active = slot?.default_skill;
  if (!slot || slot.state !== "resolved" || slot.capacity !== 1 || slot.active_source !== "default"
    || !active || !/^er:skill:\d+$/.test(active.entity_id) || slot.is_replaceable !== binding.replaceable
    || !Array.isArray(data.records) || data.records.length !== 1) return;
  for (const row of [active, slot.active_skill, data.records[0]]) {
    if (!resolved(row, active.entity_id, binding.weapon_id) || row.slot_role !== "default_active"
      || row.is_default !== true || row.is_primary !== true
      || (row.binding_kind !== "built_in" && row.binding_kind !== "variant")
      || row.is_replaceable !== slot.is_replaceable) return;
  }
  if (binding.slot_role === "default_active") {
    if (active.entity_id === binding.skill_id) return { active, skill: active };
    return;
  }
  if (binding.skill_id === active.entity_id || !Array.isArray(slot.compatible_candidates)) return;
  const matches = slot.compatible_candidates.filter(row => row?.entity_id === binding.skill_id);
  const skill = matches[0];
  if (matches.length === 1 && resolved(skill, binding.skill_id) && skill.binding_kind === "ash_compatible"
    && skill.slot_role === "compatible_candidate" && skill.is_default === false && skill.is_primary === false
    && skill.is_replaceable === true && skill.compatibility_category?.trim()
    && (!slot.compatibility_category || slot.compatibility_category === skill.compatibility_category)) return { active, skill };
}

function nameOf(row: Pick<SkillRecord, "name_zh" | "name_en">) {
  if ([row.name_zh, row.name_en].some(name => name != null && typeof name !== "string")) return;
  if (row.name_zh?.trim() || row.name_en?.trim()) return displayEntryNames(row.name_zh, row.name_en).primary;
}

export function renderSkillPreview(
  context: SkillPreviewContext | undefined, source: ReaderSource, target: EntryDetailResponse, dataset: string,
): HTMLElement | undefined {
  if (!context || context.dataset !== dataset || !visible(source, context, context.sourceId)
    || !visible(target, context, context.targetId) || target.entry.entity_type !== context.targetType
    || !source.data_version?.trim() || target.data_version !== source.data_version) return;

  const { binding } = context;
  const incoming = context.targetType !== "skill";
  const equipment = incoming ? target : source;
  const other = incoming ? source : target;
  const ash = other.entry.entity_type === "ash_of_war";
  if (!["weapon", "shield"].includes(equipment.entry.entity_type) || equipment.entry.entity_id !== binding.weapon_id
    || (ash ? other.entry.entity_id !== binding.ash_id
      : other.entry.entity_type !== "skill" || other.entry.entity_id !== binding.skill_id)) return;

  const section = sharedSection(equipment, "skill");
  const origin = sharedSection(other, ash ? "overview" : "skill");
  if (!section || !origin || section.context.game_version !== origin.context.game_version) return;
  if (!ash) {
    const records = (origin.data as SkillData).records;
    const owner = binding.slot_role === "default_active" ? binding.weapon_id : undefined;
    if (!Array.isArray(records) || records.length !== 1 || !resolved(records[0], binding.skill_id, owner)) return;
  }
  const match = matchingSlot(section.data as SkillData, binding);
  const sourceName = nameOf(source.entry);
  if (!match || !sourceName) return;
  const skillName = ash ? nameOf(match.skill) : nameOf(other.entry);
  if (!skillName) return;

  const box = element("div", "skill-preview");
  const heading = element("strong");
  const note = element("span");
  const category = weaponTypeLabel(binding.weapon_type);
  if (category) note.append(category, " · ");
  if (binding.ash_id) {
    const ashName = ash ? sourceName : context.ashes.get(binding.ash_id);
    if (ashName === null) return;
    if (incoming) {
      heading.append(t("可装战技 · ", "Compatible skill · "), ash ? textLink(entryHash(binding.skill_id), skillName) : skillName);
    } else {
      heading.append(t(sourceName + "可装此战技", "Compatible with " + sourceName));
    }
    note.append(ash ? sourceName : textLink(entryHash(binding.ash_id), ashName ?? t("对应战灰", "Matching Ash of War")));
    const defaultName = nameOf(match.active);
    if (defaultName && match.active.name_zh !== "无战技" && match.active.name_en !== "No Skill") {
      note.append(t("可替换自带的", " can replace "), textLink(entryHash(match.active.entity_id), defaultName));
    } else {
      note.append(t("可装入战技槽", " fits this skill slot"));
    }
  } else {
    heading.append(incoming ? t("自带战技 · ", "Default skill · ") + skillName
      : t(sourceName + "自带此战技", "Default skill of " + sourceName));
    note.append(binding.replacement_basis === "infusion_enabled" ? t("支持质变", "Supports affinities")
      : binding.replaceable ? t("战技可替换", "Skill can be replaced") : t("战技不可替换", "Fixed skill"));
  }
  box.append(heading, note);
  return box;
}

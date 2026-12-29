import { enchantmentGroup } from "../api/enchantment-medium";
import { originalGameSource } from "../api/local-crafting";
import type { EntryDetailResponse } from "../api/types";
import { text } from "../api/wiki-validation";
import { configLabel, type Config } from "../entry-detail/mechanic-configuration";
import { records } from "../entry-detail/section-data";
import { CLASS_GEAR_SLOT_LABELS_EN, displayEntryNames, t } from "../i18n";
import { entryHash } from "../router";
import type { ReverseContext, ReverseGroup, ReverseRow } from "./reverse-links";

type Source = Pick<ReverseContext, "api" | "book" | "detail">;
type Reader = (ctx: ReverseContext) => Promise<ReverseGroup[]>;
interface ChapterGroup {
  title: string;
  rows: { id: string; anchor?: string; label: string; note?: string }[];
}

const goods = /^er:goods:[1-9]\d{0,9}$/;
const weapon = /^er:weapon:[1-9]\d{0,9}$/;
const armor = /^er:protector:[1-9]\d{0,9}$/;
const mechanic = /^er:mechanic:vanilla-[a-z0-9-]+$/;

export function localEdition({ api, book, detail }: Source) {
  return api.datasetId === "eldenring" && originalGameSource(book)
    && (!book.release || book.release.release === "1.17.1")
    && detail.profile === "local-full" && detail.schema_version === "entry-detail-v1" && detail.status === "found"
    && (!("dataset_id" in detail) || detail.dataset_id === book.id)
    && !!detail.build_id?.trim() && !!detail.data_version && !detail.catalog_navigation && !detail.mod_item
    && ["available", "partial"].includes(detail.entry.availability);
}

function startingGear(detail: EntryDetailResponse): ChapterGroup[] {
  const id = detail.entry.entity_id;
  if (!/^er:class:30(?:0\d|1[01])$/.test(id) || detail.entry.is_dlc !== false) return [];
  const [section, other] = detail.sections.filter(item => item.kind === "starting_class");
  const data = section?.data;
  if (!section || other || section.availability !== "available" || data?.dataset_id !== "eldenring"
    || !Number.isSafeInteger(data.level) || section.source_refs?.length !== 1) return [];
  const source = section.source_refs[0];
  if (!source || source.source_id !== "eldenring:CharaInitParam:" + id.split(":")[2] || source.kind !== "fact"
    || source.usage_restrictions !== "local-full" || source.game_version !== "eldenring-2.7.1.0"
    || !/^sha256:[0-9a-f]{64}$/.test(source.revision ?? "")) return [];
  const groups: ChapterGroup[] = [];
  function add(title: string, values: unknown, slots: RegExp, ids: RegExp) {
    const items = records(values).filter(item => text(item.slot) && slots.test(item.slot));
    const rows: ChapterGroup["rows"] = [];
    for (const { slot, slot_label, name, name_en, entity_id, quantity } of items) {
      if (!text(slot) || !text(slot_label) || !text(entity_id) || !ids.test(entity_id)
        || !text(name) || !text(name_en) || items.filter(item => item.slot === slot).length !== 1) continue;
      const kind = t(slot_label, CLASS_GEAR_SLOT_LABELS_EN[slot] ?? CLASS_GEAR_SLOT_LABELS_EN[slot_label] ?? "");
      const count = typeof quantity === "number" && Number.isSafeInteger(quantity) && quantity > 1 ? "× " + quantity : "";
      rows.push({ label: displayEntryNames(name, name_en).primary, id: entity_id,
        note: [kind, count].filter(Boolean).join(" · ") });
    }
    if (rows.length) groups.push({ title, rows });
  }
  add(t("初始武器与盾牌", "Starting weapons and shields"), data.starting_equipment, /^(?:(?:left|right)_hand(?:_2)?|ammo)$/, weapon);
  add(t("初始防具", "Starting armor"), data.starting_equipment, /^(?:helm|chest|gauntlets|legs)$/, armor);
  add(t("初始法术", "Starting spells"), data.starting_spells, /^spell_[1-7]$/, goods);
  add(t("初始道具", "Starting items"), data.starting_items, /^item_(?:[1-9]|1[0-6])$/, goods);
  return groups;
}

function chapterLinks(detail: EntryDetailResponse): ChapterGroup[] {
  const { entity_type: type, entity_id: id, detail_kind: kind, availability } = detail.entry;
  if (availability !== "available" || type !== kind) return [];
  if (type === "class") return startingGear(detail);
  const groups: ChapterGroup[] = [];
  const spell = ["sorcery", "incantation"].includes(type) && goods.test(id);
  const equipped = type === "armor" ? armor.test(id) : ["weapon", "shield"].includes(type) && weapon.test(id);
  if (detail.entry.is_dlc === false && (spell || equipped)) {
    const rows = (detail.starting_gear_links ?? []).filter(link => link.entity_type === "class"
      && link.kind === (spell ? "starting_spells" : "starting_equipment") && /^er:class:300\d$/.test(link.entity_id)
      && text(link.name_zh) && text(link.name_en)).map(link => ({
      label: displayEntryNames(link.name_zh, link.name_en).primary, id: link.entity_id, anchor: "section-starting-class",
    }));
    if (rows.length) groups.push({ title: spell ? t("初始法术所属职业", "Starting spell for")
      : t("初始装备所属职业", "Starting gear for"), rows });
  }
  const rule = type === "mechanic" && mechanic.test(id);
  const itemTypes = ["material", "consumable", "item"];
  if (rule || (itemTypes.includes(type) && goods.test(id))) {
    const rows = (detail.mechanic_links ?? []).filter(link => link.rule_language === "zh"
      && text(link.name_zh) && text(link.name_en) && (rule
        ? itemTypes.includes(link.entity_type) && goods.test(link.entity_id)
        : link.entity_type === "mechanic" && mechanic.test(link.entity_id))).map(link => ({
      label: displayEntryNames(link.name_zh, link.name_en).primary, id: link.entity_id, anchor: rule ? undefined : "section-mechanic",
    }));
    if (rows.length) groups.push({ title: rule ? t("规则中提到的物品", "Items mentioned in the rule")
      : t("用途与规则", "Rules in Chinese"), rows });
  }
  return groups;
}

export async function enchantmentTrial(ctx: ReverseContext) {
  if (!localEdition(ctx) || ctx.book.capabilities?.weapon_matrix !== true || !ctx.api.weaponEffects) return;
  const { planQuery } = await import("../entry-detail/workshop-plans");
  return (config: Config, coating: string) => {
    const plan = planQuery({ ...config, ash: "", coating }, ctx.detail.build_id);
    return [{ label: t("在工坊试配", "Try in workshop"),
      href: ctx.page(entryHash(config.id) + "?" + plan + "&anchor=section-weapon") }];
  };
}

async function readEnchantments(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { api, detail, signal, href } = ctx;
  const { selectedWeapon, weaponConditions } = await import("../entry-detail/weapon-effects");
  const selection = selectedWeapon(detail, detail);
  if (!selection || !ctx.current() || !api.weaponEffects || ctx.book.capabilities?.weapon_matrix !== true) return [];
  const { config, stat } = selection;
  const raw = await api.weaponEffects(config.id, config.affinity, config.level, signal);
  if (!ctx.current()) return [];
  const row = weaponConditions(raw, detail.build_id, config, stat);
  if (!row?.can_enchant) return [];
  const trial = await enchantmentTrial(ctx);
  if (!ctx.current() || selectedWeapon(detail, detail)?.stat !== stat) return [];
  const greases: ReverseRow[] = [], spells: ReverseRow[] = [];
  for (const ref of row.links) {
    const kind = enchantmentGroup(ref.id);
    if (!kind) continue;
    const spell = kind === "sorcery" || kind === "incantation";
    const rows = spell ? spells : greases;
    rows.push({ label: displayEntryNames(ref.name, ref.name_en).primary, href: href(ref.id),
      note: spell ? t("需右手持武器并满足施法条件", "Hold the weapon in your right hand and meet the casting requirements.") : undefined,
      related: trial?.(config, ref.id) });
  }
  const label = configLabel(config);
  return [
    { title: t("可用油脂", "Compatible greases") + " · " + label, rows: greases },
    { title: t("右手附魔法术", "Right-hand weapon spells") + " · " + label, rows: spells },
  ].filter(group => group.rows.length);
}

export function readingRelations(source: Source): Reader[] {
  if (!localEdition(source)) return [];
  const { api, book, detail } = source;
  const { entity_type: type, entity_id: id, detail_kind: kind } = detail.entry;
  const reads: Reader[] = [];
  if (book.capabilities?.entry_links === true) {
    const groups = chapterLinks(detail);
    if (groups.length) reads.push(async ({ href }) => groups.map(group => ({
      title: group.title,
      rows: group.rows.map(({ id, anchor, ...item }) => ({ ...item, href: href(id, anchor) })),
    })));
  }
  if (type === "weapon" && kind === type && weapon.test(id) && book.capabilities?.weapon_matrix === true
    && api.weaponEffects && detail.sections.some(section => section.kind === "weapon" && section.data
      && ["available", "partial"].includes(section.availability))) reads.push(readEnchantments);
  return reads;
}

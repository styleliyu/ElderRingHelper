import { validItemMentions, type QuestItemMention } from "../api/quest-places";
import { count, fields, optional, text } from "../api/wiki-validation";
import { t } from "../i18n";

export type Locale = "zh" | "en";

interface TextItem {
  item_id: string;
  entity_type: string;
  name: string;
  name_en: string | null;
  zh: QuestItemMention | null;
  en: QuestItemMention | null;
}

export interface TextMatch extends QuestItemMention {
  entity_id: string;
  entity_type: string;
  name: string;
  name_en: string | null;
  character_id: string;
  character_name: string;
  character_name_en: string | null;
}

const types = new Map([
  ["weapon", ["weapon", "shield"]], ["protector", ["armor"]], ["accessory", ["talisman"]], ["gem", ["ash_of_war"]],
  ["goods", ["item", "material", "sorcery", "incantation", "consumable", "spirit_ash"]],
]);

export function questItemId(id: unknown, type: unknown): id is string {
  return text(id, 192) && /^er:[a-z_]+:[0-9]+$/.test(id) && typeof type === "string"
    && types.get(id.split(":")[1]!)?.includes(type) === true;
}

function mention(value: unknown, id: string): value is QuestItemMention {
  const rows = [value];
  return validItemMentions(rows, id, []) && rows[0]!.characters.length === 1;
}

function validItem(value: unknown): value is TextItem {
  if (!fields(value, ["item_id", "entity_type", "name", "name_en", "zh", "en"])
    || !questItemId(value.item_id, value.entity_type)
    || !text(value.name) || !optional(value.name_en)) return false;
  const { zh, en } = value;
  if (zh !== null && !mention(zh, value.item_id)) return false;
  if (en !== null && !mention(en, value.item_id)) return false;
  if (!zh || !en) return !!(zh || en);
  return zh.stage_id === en.stage_id && zh.display_order === en.display_order && zh.scope === en.scope
    && zh.quest_id === en.quest_id && zh.characters[0]!.member_id === en.characters[0]!.member_id
    && zh.characters[0]!.entity_id === en.characters[0]!.entity_id;
}

export function questTextDirectory(data: unknown, build: string, locale: Locale) {
  if (!fields(data, ["dataset_id", "build_id", "availability", "total", "items"])
    || data.dataset_id !== "eldenring" || data.build_id !== build || !count(data.total)
    || !Array.isArray(data.items) || data.items.length !== data.total
    || data.availability !== (data.total ? "available" : "empty")) throw new Error("Invalid text mention directory");
  const seen = new Set<string>();
  const names = new Map<string, TextItem>();
  const clues: TextMatch[] = [];
  for (const item of data.items) {
    if (!validItem(item)) throw new Error("Invalid text mention");
    const prior = names.get(item.item_id);
    if (prior && (item.name !== prior.name || item.name_en !== prior.name_en
      || item.entity_type !== prior.entity_type)) throw new Error("Inconsistent item");
    names.set(item.item_id, item);
    const step = item[locale];
    // Each locale already accounts for the article's field-by-field fallback.
    if (!step) continue;
    const key = [item.item_id, step.stage_id, step.characters[0]!.member_id].join("/");
    if (seen.has(key)) throw new Error("Duplicate text mention");
    seen.add(key);
    const actor = step.characters[0]!;
    clues.push({
      ...step, entity_id: item.item_id, entity_type: item.entity_type, name: item.name, name_en: item.name_en,
      character_id: actor.member_id, character_name: actor.name, character_name_en: actor.name_en,
    });
  }
  return clues;
}

export function mentionNote(step: TextMatch, locale: Locale) {
  const blocks = step.mention_fields.map(field => ({
    next: t("步骤", "Step"), warning: t("提醒", "Warning"), hint: t("补充", "Notes"), recap: t("回顾", "Stage Recap"),
  })[field]);
  const action = step.interaction === "give" ? "交出" : step.interaction === "receive" ? "获得"
    : step.interaction === "purchase" ? "购买" : "";
  return [locale === "zh" && action, blocks.join(" / "),
    !step.mention_languages.includes(locale) && t("英文原文", "Chinese text")].filter(Boolean).join(" · ");
}

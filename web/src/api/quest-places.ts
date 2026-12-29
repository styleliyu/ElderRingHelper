import type { QuestCharacter, QuestChoiceStage } from "./wiki-topics";
import { count, fields, optional, text as label, type Row } from "./wiki-validation";
import type { RewardStep } from "./types";

export function validRewardPath(step: RewardStep): boolean {
  if (step.relation === undefined && step.checks === undefined) return true;
  if ((step.relation !== "guide_item" && step.relation !== "reward") || !Array.isArray(step.checks)) return false;
  const seen = new Set([step.stage_id]);
  for (const row of step.checks) {
    if (!fields(row, ["stage_id", "display_order", "has_warning", "alternatives"])
      || !identifier(row.stage_id, /^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$/)
      || !row.stage_id.startsWith(step.quest_id + ":stage:") || seen.has(row.stage_id)
      || !count(row.display_order) || typeof row.has_warning !== "boolean" || !Array.isArray(row.alternatives)
      || !row.alternatives.every(choice => fields(choice, ["kind", "label_zh", "label_en", "evidence_level"])
        && ["optional", "exclusive", "failure"].some(kind => kind === choice.kind)
        && ["guide", "reviewed_derivation", "game_script", "unknown"].some(level => level === choice.evidence_level)
        && optional(choice.label_zh) && optional(choice.label_en))) return false;
    seen.add(row.stage_id);
  }
  return true;
}

interface StepFields extends Pick<QuestChoiceStage,
  "stage_id" | "display_order" | "title_zh" | "title_en" | "script_verification_status"> {
  quest_id: string;
  quest_name: string;
  quest_name_en: string | null;
  scope: "base_game" | "dlc";
  has_warning: boolean;
  characters: QuestCharacter[];
}

export type QuestPlaceStep = StepFields & { location_id: string } & (
  { relation: "stage_location"; evidence_level: "reviewed_derivation"; mention_languages: [] }
  | { relation: "text_mention"; evidence_level: "guide"; mention_languages: ("zh" | "en")[] }
);

export interface QuestItemMention extends StepFields {
  interaction?: "give" | "receive" | "purchase" | "mention" | null;
  item_id: string;
  relation: "text_mention";
  evidence_level: "guide";
  mention_languages: ("zh" | "en")[];
  mention_fields: ("recap" | "next" | "hint" | "warning")[];
}

export interface QuestPlaces {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  availability: "available" | "empty" | "no_data" | "not_applicable";
  total: number;
  items: QuestPlaceStep[];
}

const identifier = (value: unknown, format: RegExp): value is string =>
  typeof value === "string" && value.length <= 192 && format.test(value);
export const isQuestPlaceId = (value: unknown): value is string =>
  identifier(value, /^er:(?:place|location):[A-Za-z0-9][A-Za-z0-9._:-]*$/);
const characterId = (value: unknown): value is string =>
  identifier(value, /^er:npc:[A-Za-z0-9][A-Za-z0-9._:-]*$/);

const stepFields = [
  "quest_id", "quest_name", "quest_name_en", "scope", "stage_id", "display_order",
  "title_zh", "title_en", "has_warning", "evidence_level", "script_verification_status", "relation", "characters",
  "mention_languages",
];
const locationFields = [...stepFields, "location_id"];
const itemFields = [...stepFields, "item_id", "mention_fields"];
const actionFields = [...itemFields, "interaction"];

function validRelation(step: Row) {
  const languages = step.mention_languages;
  if (!Array.isArray(languages)) return false;
  if (step.relation === "stage_location") return step.evidence_level === "reviewed_derivation" && !languages.length;
  return step.relation === "text_mention" && step.evidence_level === "guide"
    && languages.length > 0 && languages.length <= 2 && new Set(languages).size === languages.length
    && languages.every(language => language === "zh" || language === "en");
}

function validStep(step: Row) {
  if (!validRelation(step)
    || !identifier(step.quest_id, /^er:quest:[a-z0-9][a-z0-9._-]*$/)
    || !label(step.quest_name) || !optional(step.quest_name_en) || (step.scope !== "base_game" && step.scope !== "dlc")
    || !identifier(step.stage_id, /^er:quest:[a-z0-9][a-z0-9._-]*:stage:[a-z0-9][a-z0-9._-]*$/)
    || !step.stage_id.startsWith(step.quest_id + ":stage:")
    || typeof step.display_order !== "number" || !Number.isSafeInteger(step.display_order) || step.display_order < 0
    || !optional(step.title_zh) || !optional(step.title_en) || !(step.title_zh || step.title_en)
    || typeof step.has_warning !== "boolean"
    || !["unverified", "partial", "verified", "conflicted"].some(status => status === step.script_verification_status)
    || !Array.isArray(step.characters) || !step.characters.length) return false;
  const seen = new Set<string>();
  for (const actor of step.characters) {
    if (!fields(actor, ["entity_id", "member_id", "name", "name_en"]) || !characterId(actor.entity_id)
      || !characterId(actor.member_id) || !label(actor.name) || !optional(actor.name_en) || seen.has(actor.member_id)) return false;
    seen.add(actor.member_id);
  }
  return true;
}

function placeStep(step: unknown): step is QuestPlaceStep {
  return fields(step, locationFields) && isQuestPlaceId(step.location_id) && validStep(step);
}

export function validItemMentions(value: unknown, itemId: string, rewards: { stage_id: string }[]): value is QuestItemMention[] {
  if (!Array.isArray(value)) return false;
  const stages = new Set(rewards.map(row => row.stage_id));
  for (const row of value) {
    if ((!fields(row, itemFields) && !fields(row, actionFields))
      || (row.interaction != null && !["give", "receive", "purchase", "mention"].some(kind => kind === row.interaction))
      || row.item_id !== itemId || row.relation !== "text_mention" || !validStep(row)
      || typeof row.stage_id !== "string" || stages.has(row.stage_id)
      || !Array.isArray(row.mention_fields) || !row.mention_fields.length
      || new Set(row.mention_fields).size !== row.mention_fields.length
      || !row.mention_fields.every(field => ["recap", "next", "hint", "warning"].includes(field))) return false;
    stages.add(row.stage_id);
  }
  return consistentSteps(value);
}

export function isQuestPlaces(
  data: unknown, datasetId: string, entityId: string, buildId: string,
): data is QuestPlaces {
  if (datasetId !== "eldenring" || !isQuestPlaceId(entityId) || !label(buildId)
    || !fields(data, ["dataset_id", "build_id", "entity_id", "availability", "total", "items"])
    || data.dataset_id !== datasetId || data.entity_id !== entityId || data.build_id !== buildId
    || !Array.isArray(data.items) || data.items.length !== data.total) return false;
  if (!data.total) return data.availability === "empty" || data.availability === "no_data"
    || data.availability === "not_applicable";
  return data.availability === "available" && data.items.every(placeStep) && consistentSteps(data.items);
}

function consistentSteps(rows: (QuestPlaceStep | QuestItemMention)[]) {
  const pairs = new Set<string>(), quests = new Map<string, StepFields>(), stages = new Map<string, StepFields>();
  const names = new Map<string, QuestCharacter>(), owners = new Map<string, string>();
  for (const row of rows) {
    const pair = ("location_id" in row ? row.location_id : row.item_id) + "/" + row.stage_id;
    if (pairs.has(pair)) return false;
    pairs.add(pair);
    const quest = quests.get(row.quest_id);
    if (quest && (quest.scope !== row.scope || quest.quest_name !== row.quest_name
      || quest.quest_name_en !== row.quest_name_en)) return false;
    quests.set(row.quest_id, row);
    const stage = stages.get(row.stage_id);
    if (stage && (stage.display_order !== row.display_order || stage.title_zh !== row.title_zh
      || stage.title_en !== row.title_en || stage.has_warning !== row.has_warning
      || stage.script_verification_status !== row.script_verification_status)) return false;
    stages.set(row.stage_id, row);
    for (const actor of row.characters) {
      const prior = names.get(actor.entity_id);
      if (prior && (prior.name !== actor.name || prior.name_en !== actor.name_en)) return false;
      names.set(actor.entity_id, actor);
      for (const id of [actor.entity_id, actor.member_id]) {
        if (owners.has(id) && owners.get(id) !== actor.entity_id) return false;
        owners.set(id, actor.entity_id);
      }
    }
  }
  return true;
}

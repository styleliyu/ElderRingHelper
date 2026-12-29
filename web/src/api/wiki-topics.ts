import { count, fields, optional, text, type Row } from "./wiki-validation";
import { covers } from "../topics/playstyles";

export type TopicId = "remembrances" | "quest-choices";
export interface TopicSummary {
  id: TopicId;
  availability: "available" | "empty" | "no_data";
  total: number;
  article_total: number;
  relation_total: number;
}

interface Edition {
  dataset_id: "eldenring";
  build_id: string;
}

export interface WikiTopics extends Edition {
  items: TopicSummary[];
}

export interface TopicChapter {
  label: string;
  label_en: string;
  blurb: string;
  blurb_en: string;
  entries: string[];
}

export interface Collection {
  slug: string;
  title: string;
  title_en: string;
  lead: string;
  lead_en: string;
  chapters: TopicChapter[];
  target: number;
}

export interface TopicCollections extends Edition {
  items: Collection[];
}

export interface TopicDirectory extends TopicCollections {
  names: Record<string, string>;
}

export type CollectionRecord = {
  acquisition_id: string;
  acquisition_type: string;
  region: string | null;
  region_zh: string | null;
};

export interface CollectionAcquisitions extends Edition {
  slug: string;
  items: { entity_id: string; records: CollectionRecord[] }[];
}

export type RemembranceRequirement =
  | { entity_id: string; currency: null; quantity: number }
  | { entity_id: null; currency: "runes"; quantity: number };

export interface RemembranceAcquisition {
  member_id: string;
  acquisition_id: string;
  requirements: RemembranceRequirement[];
}

interface NamedArticle {
  entity_id: string;
  name: string;
  name_en: string | null;
}

type Scope = "base" | "dlc" | "unknown";
export interface RemembranceReward extends NamedArticle {
  scope: Scope;
  entity_type: "weapon" | "incantation" | "sorcery" | "ash_of_war" | "talisman" | "item";
  acquisitions: RemembranceAcquisition[];
}

export interface RemembranceGroup extends NamedArticle {
  scope: Scope;
  pending_custom_rewards: number;
  rewards: RemembranceReward[];
}

export interface RemembranceTopic extends Edition, TopicSummary {
  id: "remembrances";
  items: RemembranceGroup[];
}

type Evidence = "guide" | "game_script" | "reviewed_derivation";
export interface QuestChoiceStage {
  stage_id: string;
  display_order: number;
  title_zh: string | null;
  title_en: string | null;
  recap_zh: string | null;
  recap_en: string | null;
  next_zh: string | null;
  next_en: string | null;
  warning_zh: string | null;
  warning_en: string | null;
  script_verification_status: "unverified" | "partial" | "verified" | "conflicted";
  evidence_level: Evidence;
}

export interface QuestChoice {
  transition_id: string;
  kind: "exclusive" | "failure";
  label_zh: string | null;
  label_en: string | null;
  evidence_level: Evidence;
  target: QuestChoiceStage;
}

export interface QuestCharacter extends NamedArticle {
  member_id: string;
}

export interface QuestChoiceGroup {
  quest_id: string;
  quest_name: string;
  quest_name_en: string | null;
  scope: "base_game" | "dlc";
  characters: QuestCharacter[];
  source: QuestChoiceStage;
  choices: QuestChoice[];
}

export interface QuestChoiceTopic extends Edition, TopicSummary {
  id: "quest-choices";
  items: QuestChoiceGroup[];
}

const entity = (id: unknown): id is string =>
  typeof id === "string" && id.length <= 192 && /^er:[a-z0-9_]+:[A-Za-z0-9][A-Za-z0-9._:-]*$/.test(id);
const scope = (value: unknown) => value === "base" || value === "dlc" || value === "unknown";
const evidence = (level: unknown) =>
  level === "guide" || level === "reviewed_derivation" || level === "game_script";
const editionFields = ["dataset_id", "build_id", "items"];
const summaryFields = ["id", "availability", "total", "article_total", "relation_total"];
const namedFields = ["entity_id", "name", "name_en"];
const named = (row: Row): row is Row & NamedArticle =>
  entity(row.entity_id) && text(row.name) && optional(row.name_en);

function edition(row: Row, datasetId: string, buildId?: string) {
  return datasetId === "eldenring" && row.dataset_id === datasetId && text(row.build_id)
    && (buildId === undefined || row.build_id === buildId);
}

function summary(value: unknown, id: TopicId, detail = false): value is Row & TopicSummary {
  if (!fields(value, detail ? [...editionFields, ...summaryFields] : summaryFields) || value.id !== id
    || !count(value.total) || !count(value.article_total) || !count(value.relation_total)) return false;
  if (value.availability === "available") {
    return value.total > 0 && value.article_total > 0 && value.relation_total >= value.total
      && (id !== "remembrances" || value.article_total <= value.relation_total);
  }
  return (value.availability === "empty" || value.availability === "no_data")
    && !value.total && !value.article_total && !value.relation_total;
}

export function matchesWikiTopics(data: unknown, datasetId: string, buildId?: string): data is WikiTopics {
  return fields(data, editionFields) && edition(data, datasetId, buildId)
    && Array.isArray(data.items) && data.items.length === 2
    && summary(data.items[0], "remembrances") && summary(data.items[1], "quest-choices");
}

export function matchesCollections(data: unknown, datasetId: string, buildId?: string): data is TopicCollections {
  if (!fields(data, editionFields) || !edition(data, datasetId, buildId) || !Array.isArray(data.items)) return false;
  const slugs = new Set<string>();
  for (const item of data.items) {
    if (!fields(item, ["slug", "title", "title_en", "lead", "lead_en", "chapters", "target"])
      || !text(item.slug, 72) || !/^[a-z]+(?:-[a-z0-9]+)*$/.test(item.slug) || slugs.has(item.slug)
      || !text(item.title) || !text(item.title_en) || !text(item.lead) || !text(item.lead_en)
      || !count(item.target) || !Array.isArray(item.chapters) || !item.chapters.length) return false;
    slugs.add(item.slug);
    const ids = new Set<string>();
    for (const chapter of item.chapters) {
      if (!fields(chapter, ["label", "label_en", "blurb", "blurb_en", "entries"])
        || !text(chapter.label) || !text(chapter.label_en) || !text(chapter.blurb) || !text(chapter.blurb_en)
        || !Array.isArray(chapter.entries) || !chapter.entries.length) return false;
      for (const id of chapter.entries) {
        if (!entity(id) || ids.has(id)) return false;
        ids.add(id);
      }
    }
    if (item.target && ids.size !== item.target) return false;
  }
  return true;
}

export function matchesDirectory(data: unknown, datasetId: string): data is TopicDirectory {
  if (!fields(data, [...editionFields, "names"])) return false;
  const { names, ...collections } = data;
  if (!matchesCollections(collections, datasetId) || !names || typeof names !== "object" || Array.isArray(names)) return false;
  const visible = new Set(collections.items.flatMap(card => card.chapters.flatMap(chapter => chapter.entries)));
  return Object.entries(names).every(([id, name]) => visible.has(id) && name !== id && text(name));
}

export function hasItemRoutes(series: Collection) {
  return series.target > 0 || !series.slug.startsWith("legendary-") && Object.hasOwn(covers, series.slug);
}

export function matchesCollectionAcquisitions(
  data: unknown, dataset: string, build: string, series: Collection,
): data is CollectionAcquisitions {
  if (!fields(data, [...editionFields, "slug"]) || !edition(data, dataset, build)
    || data.slug !== series.slug || !hasItemRoutes(series) || !Array.isArray(data.items)) return false;
  const entries = series.chapters.flatMap(ch => ch.entries);
  if (!entries.length || entries.length !== data.items.length || series.target && series.target !== entries.length) return false;
  const seen = new Set<string>();
  for (const [index, item] of data.items.entries()) {
    if (!fields(item, ["entity_id", "records"]) || item.entity_id !== entries[index] || !Array.isArray(item.records)) return false;
    for (const row of item.records) {
      if (!fields(row, ["acquisition_id", "acquisition_type", "region", "region_zh"])
        || !optional(row.region) || !optional(row.region_zh) || !text(row.acquisition_type) || !/^[a-z_]+$/.test(row.acquisition_type)
        || typeof row.acquisition_id !== "string" || !/^[A-Za-z0-9._:-]{1,192}$/.test(row.acquisition_id)
        || seen.has(row.acquisition_id)) return false;
      const recipe = !series.target && row.acquisition_type === "crafting" && /^p10-crafting:er:recipe:\d+$/.test(row.acquisition_id);
      if (!recipe && !row.acquisition_id.endsWith(":" + item.entity_id)) return false;
      seen.add(row.acquisition_id);
    }
  }
  return true;
}

function validCosts(costs: unknown, material: string) {
  if (!Array.isArray(costs) || costs.length > 2) return false;
  const seen = new Set<string>();
  for (const cost of costs) {
    if (!fields(cost, ["entity_id", "currency", "quantity"]) || !count(cost.quantity) || !cost.quantity) return false;
    const key = cost.currency === "runes" && cost.entity_id === null ? "runes"
      : cost.currency === null && cost.entity_id === material && cost.quantity === 1 ? material : null;
    if (!key || seen.has(key)) return false;
    seen.add(key);
  }
  return seen.has(material);
}

const rewardFamilies: Record<RemembranceReward["entity_type"], string> = {
  weapon: "weapon", incantation: "goods", sorcery: "goods", ash_of_war: "gem", talisman: "accessory", item: "goods",
};
function validReward(id: string, kind: unknown) {
  return typeof kind === "string" && Object.hasOwn(rewardFamilies, kind)
    && /^er:[a-z]+:\d{1,10}$/.test(id) && id.split(":")[1] === rewardFamilies[kind as RemembranceReward["entity_type"]];
}

export function matchesRemembranceTopic(
  data: unknown, datasetId: string, buildId: string,
): data is RemembranceTopic {
  if (!text(buildId) || !summary(data, "remembrances", true) || !edition(data, datasetId, buildId)
    || !Array.isArray(data.items) || data.items.length !== data.total) return false;
  const materials = new Set<string>(), shopSlots = new Set<string>(), rewards = new Map<string, Row>();
  const owners = new Map<string, string>();
  let pairs = 0;
  for (const group of data.items) {
    if (!fields(group, [...namedFields, "scope", "pending_custom_rewards", "rewards"]) || !named(group)
      || !/^er:goods:\d{1,10}$/.test(group.entity_id) || materials.has(group.entity_id) || !scope(group.scope)
      || !count(group.pending_custom_rewards) || !Array.isArray(group.rewards) || !group.rewards.length) return false;
    materials.add(group.entity_id);
    const options = new Set<string>();
    for (const item of group.rewards) {
      if (!fields(item, [...namedFields, "scope", "entity_type", "acquisitions"]) || !named(item)
        || !scope(item.scope) || !validReward(item.entity_id, item.entity_type) || options.has(item.entity_id)
        || !Array.isArray(item.acquisitions) || !item.acquisitions.length) return false;
      const prior = rewards.get(item.entity_id);
      if (prior && (prior.name !== item.name || prior.name_en !== item.name_en
        || prior.entity_type !== item.entity_type || prior.scope !== item.scope)) return false;
      options.add(item.entity_id);
      rewards.set(item.entity_id, item);
      for (const row of item.acquisitions) {
        if (!fields(row, ["member_id", "acquisition_id", "requirements"]) || !entity(row.member_id)
          || !validReward(row.member_id, item.entity_type)
          || typeof row.acquisition_id !== "string" || row.acquisition_id.length > 192
          || !validCosts(row.requirements, group.entity_id)) return false;
        const anchor = /^p10-shop:(\d{6}):(er:.+)$/.exec(row.acquisition_id);
        if (!anchor?.[1] || anchor[2] !== row.member_id || shopSlots.has(anchor[1])) return false;
        shopSlots.add(anchor[1]);
        for (const id of [item.entity_id, row.member_id]) {
          if (owners.has(id) && owners.get(id) !== item.entity_id) return false;
          owners.set(id, item.entity_id);
        }
      }
    }
    pairs += options.size;
  }
  for (const id of materials) if (owners.has(id)) return false;
  return rewards.size === data.article_total && pairs === data.relation_total;
}

const stageFields = ["stage_id", "display_order", "title_zh", "title_en", "recap_zh", "recap_en",
  "next_zh", "next_en", "warning_zh", "warning_en", "script_verification_status", "evidence_level"];
function validStage(stage: unknown, quest: string, known: Map<string, Row>): stage is Row & QuestChoiceStage {
  if (!fields(stage, stageFields) || typeof stage.stage_id !== "string" || stage.stage_id.length > 192
    || !stage.stage_id.startsWith(quest + ":stage:")
    || !/^[a-z0-9][a-z0-9._-]*$/.test(stage.stage_id.slice(quest.length + ":stage:".length))
    || !count(stage.display_order) || !evidence(stage.evidence_level)
    || !["unverified", "partial", "verified", "conflicted"].some(status => status === stage.script_verification_status)
    || !optional(stage.title_zh) || !optional(stage.title_en) || !(stage.title_zh || stage.title_en)
    || ![stage.recap_zh, stage.recap_en, stage.next_zh, stage.next_en, stage.warning_zh, stage.warning_en]
      .every(value => optional(value, 1024))) return false;
  const existing = known.get(stage.stage_id);
  if (existing && !stageFields.every(k => existing[k] === stage[k])) return false;
  known.set(stage.stage_id, stage);
  return true;
}

export function matchesQuestChoiceTopic(
  data: unknown, datasetId: string, buildId: string,
): data is QuestChoiceTopic {
  if (!text(buildId) || !summary(data, "quest-choices", true) || !edition(data, datasetId, buildId)
    || !Array.isArray(data.items) || data.items.length !== data.total) return false;
  const stages = new Map<string, Row>(), characters = new Map<string, NamedArticle>();
  const quests = new Map<string, Row>();
  const members = new Map<string, string>();
  const origins = new Set<string>(), transitions = new Set<string>();
  for (const group of data.items) {
    if (!fields(group, ["quest_id", "quest_name", "quest_name_en", "scope", "characters", "source", "choices"])
      || typeof group.quest_id !== "string" || group.quest_id.length > 192 || !/^er:quest:[a-z0-9][a-z0-9._-]*$/.test(group.quest_id)
      || !text(group.quest_name) || !optional(group.quest_name_en)
      || (group.scope !== "base_game" && group.scope !== "dlc")
      || !Array.isArray(group.characters) || !group.characters.length
      || !validStage(group.source, group.quest_id, stages) || origins.has(group.source.stage_id)
      || !Array.isArray(group.choices) || !group.choices.length) return false;
    origins.add(group.source.stage_id);
    const quest = quests.get(group.quest_id);
    if (quest && (quest.scope !== group.scope || quest.quest_name !== group.quest_name
      || quest.quest_name_en !== group.quest_name_en)) return false;
    quests.set(group.quest_id, group);
    const actors = new Set<string>();
    for (const actor of group.characters) {
      if (!fields(actor, [...namedFields, "member_id"]) || !named(actor) || !actor.entity_id.startsWith("er:npc:")
        || !entity(actor.member_id) || !actor.member_id.startsWith("er:npc:") || actors.has(actor.member_id)) return false;
      const prior = characters.get(actor.entity_id);
      if (prior && (prior.name !== actor.name || prior.name_en !== actor.name_en)) return false;
      for (const id of [actor.entity_id, actor.member_id]) {
        if (members.has(id) && members.get(id) !== actor.entity_id) return false;
        members.set(id, actor.entity_id);
      }
      actors.add(actor.member_id);
      characters.set(actor.entity_id, actor);
    }
    for (const edge of group.choices) {
      if (!fields(edge, ["transition_id", "kind", "label_zh", "label_en", "evidence_level", "target"])
        || typeof edge.transition_id !== "string" || edge.transition_id.length > 192
        || !/^er:quest-transition:[a-z0-9][a-z0-9._:-]*$/.test(edge.transition_id) || transitions.has(edge.transition_id)
        || (edge.kind !== "exclusive" && edge.kind !== "failure") || !evidence(edge.evidence_level)
        || !optional(edge.label_zh) || !optional(edge.label_en) || !validStage(edge.target, group.quest_id, stages)
        || edge.target.stage_id === group.source.stage_id) return false;
      transitions.add(edge.transition_id);
    }
  }
  return characters.size === data.article_total && transitions.size === data.relation_total;
}

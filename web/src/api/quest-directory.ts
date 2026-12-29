import type { ApiClient } from "./client";
import { count, fields, text } from "./wiki-validation";

export interface QuestRecord {
  quest_id: string;
  name: string;
  scope: "base_game" | "dlc";
  characters: { member_id: string; entity_id: string; name: string }[];
  stages: {
    stage_id: string; display_order: number; title: string; warning: string | null;
    choice: boolean; failure: boolean;
  }[];
}

export interface QuestDirectory {
  id: "directory";
  build_id: string;
  items: QuestRecord[];
}

export const characterId = (id: unknown): id is string => typeof id === "string" && /^er:npc:\d+$/.test(id);
export const questId = (id: unknown): id is string => typeof id === "string" && /^er:quest:[a-z0-9][a-z0-9._-]*$/.test(id);
export const stageOf = (id: unknown, quest: string): id is string =>
  typeof id === "string" && id.startsWith(quest + ":stage:") && /:stage:[a-z0-9][a-z0-9._-]*$/.test(id);

function record(value: unknown): value is QuestRecord {
  if (!fields(value, ["quest_id", "name", "scope", "characters", "stages"])
    || !questId(value.quest_id) || !text(value.name) || (value.scope !== "base_game" && value.scope !== "dlc")
    || !Array.isArray(value.characters) || !value.characters.length || !Array.isArray(value.stages) || !value.stages.length) return false;
  const seen = new Set<string>();
  for (const person of value.characters) {
    if (!fields(person, ["member_id", "entity_id", "name"]) || !text(person.name)
      || !characterId(person.member_id) || !characterId(person.entity_id) || seen.has(person.member_id)) return false;
    seen.add(person.member_id);
  }
  let order = 0;
  for (const step of value.stages) {
    if (!fields(step, ["stage_id", "display_order", "title", "warning", "choice", "failure"])
      || !stageOf(step.stage_id, value.quest_id) || seen.has(step.stage_id) || !text(step.title)
      || !count(step.display_order) || order >= step.display_order
      || typeof step.choice !== "boolean" || typeof step.failure !== "boolean"
      || (step.warning !== null && (typeof step.warning !== "string" || !text(step.warning.replace(/\s+/g, " "), 4096)))) return false;
    seen.add(step.stage_id);
    order = step.display_order;
  }
  return true;
}

export async function readDirectory(api: Pick<ApiClient, "questDirectory">, build: string, signal: AbortSignal): Promise<QuestDirectory> {
  const data = await api.questDirectory(signal);
  if (!fields(data, ["dataset_id", "build_id", "items"]) || data.dataset_id !== "eldenring" || !build || data.build_id !== build
    || !Array.isArray(data.items) || !data.items.every(record)
    || new Set(data.items.map(r => r.quest_id)).size !== data.items.length) throw new Error("Quest directory changed");
  return { id: "directory", build_id: build, items: data.items };
}

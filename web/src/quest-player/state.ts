import type { QuestlineData, QuestTransitionData } from "../api/types";

export type StageStatus = "completed" | "not_completed" | "unknown";
export type ConditionStatus = "met" | "not_met" | "unknown";
export type SpoilerLevel = "low" | "stage" | "full";
export interface Progress {
  current: string | null;
  stages: Record<string, StageStatus>;
  conditions: Record<string, ConditionStatus>;
  branches: Record<string, boolean>;
  spoiler: SpoilerLevel;
  revealed: string[];
}
export const emptyProgress = (): Progress => ({ current: null, stages: {}, conditions: {}, branches: {}, spoiler: "low", revealed: [] });
export const conditionKey = (stage: string, condition: string): string => JSON.stringify([stage, condition]);
export function transitions(quest: QuestlineData): QuestTransitionData[] {
  return quest.stages.flatMap(stage => stage.transitions);
}

export function conflicts(quest: QuestlineData, state: Progress): string[] {
  const groups = new Map<string, QuestTransitionData[]>();
  for (const edge of transitions(quest)) {
    if (edge.transition_type !== "exclusive") continue;
    const key = edge.branch_group || edge.from_stage_id;
    groups.set(key, [...groups.get(key) ?? [], edge]);
  }
  const result: string[] = [];
  for (const edges of groups.values()) {
    const chosen = edges.filter(edge => state.branches[edge.transition_id]);
    const completed = new Set(edges.filter(edge => edge.to_stage_id && state.stages[edge.to_stage_id] === "completed").map(edge => edge.to_stage_id));
    if (chosen.length > 1 || completed.size > 1 || chosen.some(edge => [...completed].some(id => id !== edge.to_stage_id))) {
      result.push("互斥分支记录冲突，请复核；候选下一步已暂停。");
    }
  }
  return result;
}

export interface Candidate { edge: QuestTransitionData; status: "ready" | "unknown" | "blocked" }
export function candidates(quest: QuestlineData, state: Progress): Candidate[] {
  if (conflicts(quest, state).length || !state.current) return [];
  return transitions(quest).filter(edge => edge.from_stage_id === state.current).map(edge => {
    const source = state.stages[edge.from_stage_id] ?? "unknown";
    const sourceStage = quest.stages.find(stage => stage.stage_id === edge.from_stage_id)!;
    const conditions = edge.condition_ids.map(id => sourceStage.conditions.some(c => c.condition_id === id)
      ? state.conditions[conditionKey(edge.from_stage_id, id)] ?? "unknown" : "unknown");
    let status: Candidate["status"] = source === "not_completed" || conditions.includes("not_met") ? "blocked"
      : source === "unknown" || conditions.includes("unknown") ? "unknown" : "ready";
    if (status === "ready" && ["exclusive", "failure", "optional"].includes(edge.transition_type) && !state.branches[edge.transition_id]) status = "unknown";
    if (edge.to_stage_id && !quest.stages.some(stage => stage.stage_id === edge.to_stage_id)) status = "unknown";
    return { edge, status };
  });
}

export function validProgress(value: unknown, quest: QuestlineData): value is Progress {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const p = value as Progress;
  if (Object.keys(p).sort().join() !== "branches,conditions,current,revealed,spoiler,stages") return false;
  const ids = new Set(quest.stages.map(stage => stage.stage_id));
  const conditions = new Set(quest.stages.flatMap(stage => stage.conditions.map(c => conditionKey(stage.stage_id, c.condition_id))));
  const edges = new Set(transitions(quest).map(edge => edge.transition_id));
  const mapValid = (map: unknown, keys: Set<string>, allowed: unknown[]): boolean => map !== null && typeof map === "object" && !Array.isArray(map)
    && Object.entries(map).every(([key, value]) => keys.has(key) && allowed.includes(value));
  return (p.current === null || ids.has(p.current)) && ["low", "stage", "full"].includes(p.spoiler)
    && mapValid(p.stages, ids, ["completed", "not_completed", "unknown"])
    && mapValid(p.conditions, conditions, ["met", "not_met", "unknown"])
    && Array.isArray(p.revealed) && p.revealed.every(id => ids.has(id)) && new Set(p.revealed).size === p.revealed.length
    && mapValid(p.branches, edges, [true, false]);
}

/** Bind all supplied semantics, including free text and evidence; never persist the text itself. */
export async function semanticFingerprint(quest: QuestlineData): Promise<string> {
  const canonical = (value: unknown): unknown => Array.isArray(value) ? value.map(canonical)
    : value !== null && typeof value === "object" ? Object.fromEntries(Object.entries(value).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0).map(([k, v]) => [k, canonical(v)])) : value;
  const bytes = new TextEncoder().encode(JSON.stringify(canonical(quest)));
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), byte => byte.toString(16).padStart(2, "0")).join("");
}

import type { EntryDetailResponse } from "./api/types";
import {
  canonicalAffinity, compareGroupForType, comparisonDatasetName, enemyStats, entryType, weaponStat,
  type CompareDatasetChoice,
} from "./compare-fields";
import { normalizeDatasetParam, validSetup, type CompareSlot, type Slots } from "./compare-state";
import { comparisonSetup } from "./compare-workshop";
import { datasetReferenceLabel, isGuideDataset } from "./dataset-selection";
import { t } from "./i18n";
import { entryLabel } from "./saved-label";

export const PLAN_PREFIX = "elden-rag:compare-plans:v1:";
export const PLAN_NAME_LIMIT = 100;

type Pair<T> = [T, T];
type Registry = ReadonlyMap<string, CompareDatasetChoice>;

interface PlanSource {
  revision: string;
  build: string;
  canonicalId: string;
  guide: boolean;
  variant?: string;
}

export interface ComparisonPlan {
  name: string;
  slots: Pair<CompareSlot>;
  sources: Pair<PlanSource>;
}

export type PlanCandidate = { plan: ComparisonPlan; issue?: never } | { plan?: never; issue: string };
export type PlanRestore =
  | { plan: ComparisonPlan; details: Pair<EntryDetailResponse>; changed: boolean }
  | { issue: string };

function revision(choice: CompareDatasetChoice): string {
  return [...new Set([choice.release?.release, choice.version].filter(Boolean))].join(" · ");
}

function validText(value: unknown): value is string {
  return typeof value === "string" && Boolean(value.trim()) && !/[\u0000-\u001f]/.test(value);
}

function validIndex(value: unknown, max: number): boolean {
  return value === undefined || (typeof value === "number" && Number.isInteger(value) && value >= 0 && value <= max);
}

function validSlot(slot: CompareSlot): boolean {
  return Boolean(slot && validText(slot.dataset) && normalizeDatasetParam(slot.dataset, "") === slot.dataset
    && validText(slot.id) && validText(slot.label) && validText(slot.type) && compareGroupForType(slot.type)
    && validIndex(slot.upgrade, 25) && validIndex(slot.phase, 999)
    && (slot.setup === undefined || validSetup(slot)) && !("points" in slot)
    && (slot.affinity === undefined || (validText(slot.affinity) && slot.affinity.length <= 40))
    && (slot.context === undefined || slot.context === "shared" || slot.context === "pve" || slot.context === "pvp"));
}

function validPlan(value: ComparisonPlan): boolean {
  return Boolean(value && validText(value.name) && value.name.length <= PLAN_NAME_LIMIT
    && Array.isArray(value.slots) && value.slots.length === 2 && value.slots.every(validSlot)
    && Array.isArray(value.sources) && value.sources.length === 2
    && value.sources.every((source, index) => {
      const slot = value.slots[index]!;
      return source && typeof source.revision === "string" && typeof source.build === "string"
        && validText(source.canonicalId) && typeof source.guide === "boolean"
        && (!slot.setup || (!source.guide && source.canonicalId === slot.id && source.build === slot.setup.build))
        && (source.variant === undefined || validText(source.variant));
    })
    && compareGroupForType(value.slots[0].type) === compareGroupForType(value.slots[1].type));
}

function slotKey(slot: CompareSlot, source: PlanSource) {
  return [slot.dataset, slot.id, slot.upgrade ?? 0, canonicalAffinity(slot.affinity),
    source.variant || slot.phase || 0, slot.context ?? "pve",
    ...(slot.setup ? [slot.setup.build, slot.setup.ash, slot.setup.coating] : [])];
}

export function planKey(plan: ComparisonPlan): string {
  return PLAN_PREFIX + JSON.stringify(plan.slots.map((slot, index) => slotKey(slot, plan.sources[index]!)));
}

export function readComparisonPlans() {
  const plans = new Map<string, ComparisonPlan>();
  let invalid = 0;
  try {
    const storage = window.localStorage;
    for (let i = 0; i < storage.length; i++) {
      const key = storage.key(i);
      if (!key?.startsWith(PLAN_PREFIX)) continue;
      const raw = storage.getItem(key);
      if (!raw) { invalid++; continue; }
      try {
        const value = JSON.parse(raw) as ComparisonPlan;
        if (validPlan(value) && key === planKey(value)) plans.set(key, value);
        else invalid++;
      } catch { invalid++; }
    }
  } catch {
    return { plans, invalid, blocked: true };
  }
  return { plans, invalid, blocked: false };
}

export function writeComparisonPlan(plan: ComparisonPlan, previous?: ComparisonPlan): string {
  if (!validPlan(plan)) return t("方案名称或词条配置无效。", "The name or configuration is invalid.");
  const key = planKey(plan);
  try {
    const storage = window.localStorage;
    const saved = storage.getItem(key);
    if (saved !== (previous ? JSON.stringify(previous) : null)) {
      return t("本机记录已变化，请重新打开方案列表。", "Local data changed. Reopen the plan list.");
    }
    storage.setItem(key, JSON.stringify(plan));
    return "";
  } catch {
    return t("本机保存失败。请检查存储权限或剩余空间，亦可复制对比链接。", "Could not save. Check browser storage and free space, or copy the comparison link.");
  }
}

export function removeComparisonPlan(plan: ComparisonPlan): string {
  const key = planKey(plan);
  try {
    const storage = window.localStorage;
    if (storage.getItem(key) !== JSON.stringify(plan)) {
      return t("本机记录已变化，请重新打开方案列表。", "Local data changed. Reopen the plan list.");
    }
    storage.removeItem(key);
    return "";
  } catch {
    return t("未能删除本机方案，请检查浏览器存储权限。", "Could not delete this plan. Check browser storage permissions.");
  }
}

function sourceIssue(id: string, registry: Registry, saved?: PlanSource): string {
  const choice = registry.get(id);
  const label = choice ? comparisonDatasetName(choice) : datasetReferenceLabel(id);
  if (!choice?.available || (choice.release && (choice.release.dataset !== id || choice.release.game !== "eldenring"))) {
    return t("资料库不可用 · ", "Dataset unavailable · ") + label;
  }
  if (choice.capabilities?.detail === false || (isGuideDataset(choice) && !choice.mod_collection?.items)
      || (saved && saved.guide !== Boolean(choice.mod_collection))) {
    return t("该资料库不再支持这类对比 · ", "Comparison unavailable in this dataset · ") + label;
  }
  return "";
}

export function planStatus(plan: ComparisonPlan, registry: Registry) {
  let changed = false;
  for (const side of [0, 1] as const) {
    const slot = plan.slots[side];
    const issue = sourceIssue(slot.dataset, registry, plan.sources[side]);
    if (issue) return { issue, changed };
    changed ||= plan.sources[side].revision !== revision(registry.get(slot.dataset)!);
  }
  return { issue: "", changed };
}

export function currentComparisonPlan(
  slots: Slots, details: Pair<EntryDetailResponse | undefined>, registry: Registry, failed: boolean,
): PlanCandidate {
  if (!slots[0] || !slots[1]) return { issue: t("选好左右两个词条后即可保存。", "Choose both entries to save a plan.") };
  if (failed) return { issue: t("请先重试读取失败的词条。", "Retry the unavailable entry before saving.") };
  if (!details[0] || !details[1]) return { issue: t("正在读取配置…", "Loading settings…") };
  const group = compareGroupForType(entryType(details[0]));
  if (!group || group !== compareGroupForType(entryType(details[1]))) {
    return { issue: t("仅支持保存同类词条的对比。", "Choose two entries of a comparable type.") };
  }
  const pair: Pair<CompareSlot> = [{ ...slots[0] }, { ...slots[1] }];
  const sources: PlanSource[] = [];
  const titles: string[] = [];
  for (const side of [0, 1] as const) {
    const slot = pair[side];
    const detail = details[side]!;
    const issue = sourceIssue(slot.dataset, registry);
    if (issue) return { issue };
    const choice = registry.get(slot.dataset)!;
    slot.label = entryLabel(slot.id, detail.entry.name_zh, detail.entry.name_en);
    slot.type = entryType(detail);
    const guide = Boolean(choice.mod_collection);
    const phase = enemyStats(detail)[slot.phase ?? 0];
    const stat = weaponStat(detail);
    const extras = comparisonSetup(slot, detail);
    const hasWeaponSetting = slot.upgrade != null || Boolean(slot.affinity);
    const unsupported = !validSlot(slot)
      || (slot.setup && (!extras || detail.entry.entity_type !== slot.type || detail.entry.entity_id !== slot.id
        || detail.build_id !== slot.setup.build || stat?.upgrade_level !== slot.upgrade
        || stat?.affinity !== slot.affinity || stat?.context !== "shared"))
      || (guide && (hasWeaponSetting || slot.phase || slot.context))
      || (group !== "weapon" && hasWeaponSetting)
      || (group !== "enemy" && slot.phase)
      || (group === "enemy" && !guide && !phase)
      || (group === "weapon" && !guide && (!stat
        || (slot.upgrade != null && slot.upgrade !== stat.upgrade_level)
        || (slot.affinity && canonicalAffinity(slot.affinity) !== canonicalAffinity(stat.affinity))
        || (stat.context && stat.context !== "shared" && stat.context !== (slot.context ?? "pve"))));
    if (unsupported) return {
      issue: t("当前资料不支持此配置，请重置或更换词条。", "These settings are unavailable. Reset them or choose a different entry."),
    };
    titles.push([slot.label, extras?.ash, extras?.coating].filter(Boolean).join(" · "));
    sources.push({
      revision: revision(choice), build: detail.build_id ?? "", canonicalId: detail.entry.entity_id, guide,
      ...(phase?.variant_id ? { variant: phase.variant_id } : {}),
    });
  }
  if (JSON.stringify(slotKey(pair[0], sources[0]!)) === JSON.stringify(slotKey(pair[1], sources[1]!))) {
    return { issue: t("两侧为相同词条和配置，请更换其中一侧。", "Both entries and settings are identical. Change one side.") };
  }
  return { plan: {
    name: titles.map(title => title.length > 48 ? title.slice(0, 47) + "…" : title).join(" ⇄ "),
    slots: pair, sources: [sources[0]!, sources[1]!],
  } };
}

export async function readPlanDetails(
  saved: ComparisonPlan, registry: Registry, read: (slot: CompareSlot) => Promise<EntryDetailResponse>,
): Promise<PlanRestore> {
  const status = planStatus(saved, registry);
  if (status.issue) return { issue: status.issue };
  const slots: Pair<CompareSlot> = [{ ...saved.slots[0] }, { ...saved.slots[1] }];
  let details: Pair<EntryDetailResponse>;
  try {
    details = await Promise.all([read(slots[0]), read(slots[1])]);
  } catch {
    return { issue: t("无法读取方案中的词条。请重试，或检查该版本是否仍收录该词条。",
      "Could not load a saved entry. Retry or check whether it is still available in this release.") };
  }
  for (const side of [0, 1] as const) {
    const source = saved.sources[side];
    const detail = details[side];
    if (!Array.isArray(detail?.sections) || detail.entry?.entity_id !== source.canonicalId || entryType(detail) !== slots[side].type) {
      return { issue: t("词条身份或类型已变更，请重新选择。", "The entry identity or type changed. Choose the entries again.") };
    }
    if (source.variant) {
      const phase = enemyStats(detail).findIndex(stat => stat.variant_id === source.variant);
      if (phase < 0) return { issue: t("原先选择的阶段或形态已不可用。", "The saved phase or variant is unavailable.") };
      slots[side].phase = phase;
    }
  }
  const candidate = currentComparisonPlan(slots, details, registry, false);
  if (!candidate.plan) return candidate;
  const changed = status.changed || saved.sources.some((source, i) => source.build !== candidate.plan!.sources[i]!.build);
  return { plan: { ...candidate.plan, name: saved.name }, details, changed };
}

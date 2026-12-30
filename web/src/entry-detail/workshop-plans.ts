import { AFFINITY_LABELS_ZH } from "../i18n";
import { enchantmentGroup } from "../api/enchantment-medium";
import type { Config } from "./mechanic-configuration";
import { attributes } from "../api/weapon-matrix";
import type { PlayerStats } from "../player-stats";
import { fieldName } from "./matrix-table";

let weaponTools: typeof import("./weapon-effects") | undefined;
export const loadWeaponTools = async () => weaponTools ??= await import("./weapon-effects");
export const loadShieldTools = () => import("./shield-ashes");

export interface WorkshopPlan extends Config {
  ash: string;
  coating: string;
}

export interface WorkshopAsh {
  id: string;
  skill_id: string;
}

export const validAshId = (id: unknown) => typeof id === "string" && /^er:gem:[1-9]\d{0,9}$/.test(id);

export function validAshList(ashes: unknown): ashes is WorkshopAsh[] {
  if (!Array.isArray(ashes) || ashes.length > 116) return false;
  const ids = new Set<string>(), skills = new Set<string>();
  for (const ash of ashes) {
    if (!validAshId(ash?.id) || typeof ash.skill_id !== "string" || !/^er:skill:[1-9]\d{0,9}$/.test(ash.skill_id)
      || ids.has(ash.id) || skills.has(ash.skill_id)) return false;
    ids.add(ash.id);
    skills.add(ash.skill_id);
  }
  return true;
}

export function validWorkshopPlan(plan: WorkshopPlan) {
  return typeof plan.affinity === "string" && Object.hasOwn(AFFINITY_LABELS_ZH, plan.affinity)
    && Number.isSafeInteger(plan.level) && plan.level >= 0 && plan.level <= 25
    && (plan.ash === "" || validAshId(plan.ash))
    && typeof plan.coating === "string" && (!plan.coating || !!enchantmentGroup(plan.coating));
}

export function requestedPlan(params: URLSearchParams | undefined, build: string, config: Config) {
  if (!params || !build || params.get("setup") !== build || params.get("affinity") !== config.affinity
    || params.get("upgrade") !== String(config.level)
    || ["setup", "ash", "coating", "affinity", "upgrade"].some(key => params.getAll(key).length > 1)) return;
  const plan = { ...config, ash: params.get("ash") ?? "", coating: params.get("coating") ?? "" };
  return validWorkshopPlan(plan) ? plan : undefined;
}

export function planQuery(plan: WorkshopPlan, build: string) {
  const query = new URLSearchParams({ affinity: plan.affinity, upgrade: String(plan.level), setup: build });
  if (plan.ash) query.set("ash", plan.ash);
  if (plan.coating) query.set("coating", plan.coating);
  return query;
}

export interface SavedPlan extends WorkshopPlan { title: string; points?: PlayerStats }

export function validPlanPoints(value: unknown): value is PlayerStats {
  if (!value || typeof value !== "object" || Array.isArray(value) || !Object.keys(value).length) return false;
  return Object.entries(value).every(([name, amount]) => attributes.some(key => key === name)
    && Number.isInteger(amount) && amount >= 1 && amount <= 99);
}

export const planProfile = (points?: PlayerStats) => attributes.filter(key => points?.[key] !== undefined)
  .map(key => fieldName(key) + " " + points![key]).join(" · ");

export const workshopPrefix = (build: string) => "elden-rag:workshop:v1:" + build + ":";

export function savedPlans(build: string, id: string): SavedPlan[] {
  const value = JSON.parse(localStorage.getItem(workshopPrefix(build) + id) ?? "[]");
  return Array.isArray(value) ? value.filter(item => item?.id === id && typeof item.title === "string" && validWorkshopPlan(item)
    && (item.points === undefined || validPlanPoints(item.points))) : [];
}

import { AFFINITY_LABELS_ZH } from "../i18n";
import { enchantmentGroup } from "../api/enchantment-medium";
import type { Config } from "./mechanic-configuration";
import { attributes } from "../api/weapon-matrix";
import type { PlayerStats } from "../player-stats";
import { fieldName } from "./matrix-table";

export interface WorkshopPlan extends Config {
  ash: string;
  coating: string;
}

function valid(plan: WorkshopPlan) {
  return typeof plan.affinity === "string" && Object.hasOwn(AFFINITY_LABELS_ZH, plan.affinity)
    && Number.isSafeInteger(plan.level) && plan.level >= 0 && plan.level <= 25
    && typeof plan.ash === "string" && (!plan.ash || /^er:gem:[1-9]\d{0,9}$/.test(plan.ash))
    && typeof plan.coating === "string" && (!plan.coating || !!enchantmentGroup(plan.coating));
}

export function requestedPlan(params: URLSearchParams | undefined, build: string, config: Config) {
  if (!params || !build || params.get("setup") !== build || params.get("affinity") !== config.affinity
    || params.get("upgrade") !== String(config.level)
    || ["setup", "ash", "coating", "affinity", "upgrade"].some(key => params.getAll(key).length > 1)) return;
  const plan = { ...config, ash: params.get("ash") ?? "", coating: params.get("coating") ?? "" };
  return valid(plan) ? plan : undefined;
}

export function planQuery(plan: WorkshopPlan, build: string) {
  const query = new URLSearchParams({ affinity: plan.affinity, upgrade: String(plan.level), setup: build });
  if (plan.ash) query.set("ash", plan.ash);
  if (plan.coating) query.set("coating", plan.coating);
  return query;
}

export interface SavedPlan extends WorkshopPlan { title: string; points?: PlayerStats }

function validPoints(value: unknown): value is PlayerStats {
  if (!value || typeof value !== "object" || Array.isArray(value) || !Object.keys(value).length) return false;
  return Object.entries(value).every(([name, amount]) => attributes.some(key => key === name)
    && Number.isInteger(amount) && amount >= 1 && amount <= 99);
}

export const planProfile = (points?: PlayerStats) => attributes.filter(key => points?.[key] !== undefined)
  .map(key => fieldName(key) + " " + points![key]).join(" · ");

export const workshopPrefix = (build: string) => "elden-rag:workshop:v1:" + build + ":";

export function savedPlans(build: string, id: string): SavedPlan[] {
  const value = JSON.parse(localStorage.getItem(workshopPrefix(build) + id) ?? "[]");
  return Array.isArray(value) ? value.filter(item => item?.id === id && typeof item.title === "string" && valid(item)
    && (item.points === undefined || validPoints(item.points))) : [];
}

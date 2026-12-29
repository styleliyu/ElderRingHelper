import type { DetailStat } from "../api/types";
import { AFFINITY_LABELS_ZH, localizeAffinity } from "../i18n";
import { detailHash } from "./state";
import { planQuery, requestedPlan, type WorkshopPlan } from "./workshop-plans";

const weaponId = /^er:weapon:[0-9]{1,10}$/;

export interface Config {
  id: string;
  affinity: string;
  level: number;
}

// A section echoes the requested encounter. Its shared stat is usable in a
// specific encounter only if the equipment has no encounter-specific rows.
export function sharedEquipmentContext(requested: unknown, available: unknown) {
  return requested === "shared" || ((requested === "pve" || requested === "pvp")
    && Array.isArray(available) && available.length === 1 && available[0] === "shared");
}

export function currentConfig(id: string, stat?: DetailStat): Config | undefined {
  if (!weaponId.test(id) || stat?.game_version !== "1.17.1" || stat.context !== "shared"
    || !stat.affinity || !Object.hasOwn(AFFINITY_LABELS_ZH, stat.affinity)
    || stat.upgrade_level == null || !Number.isSafeInteger(stat.upgrade_level)
    || stat.upgrade_level < 0 || stat.upgrade_level > 25
    || !stat.source_refs?.some(ref => ref.source_id === "local_regulation" && (ref.kind == null || ref.kind === "fact")
      && ref.game_version === "1.17.1" && /^sha256:[a-f0-9]{64}$/.test(ref.revision ?? ""))) return;
  return { id, affinity: stat.affinity, level: stat.upgrade_level };
}

export function sameOriginBuild(query: URLSearchParams | undefined, build: string) {
  if (!query || !build || (query.has("from_weapon") && query.has("from_entry"))) return false;
  const fields = ["from_build", "from_weapon", "from_entry", "from_upgrade", "from_affinity", "from_ash", "from_coating"];
  if (fields.some(field => query.getAll(field).length > 1)) return false;
  if (query.has("from_build")) return query.get("from_build") === build;
  return !query.has("from_ash") && !query.has("from_coating");
}

export function fromArticle(query?: URLSearchParams, field = "from_weapon", build?: string): Config | undefined {
  if (build !== undefined && !sameOriginBuild(query, build)) return;
  const id = query?.get(field);
  const affinity = query?.get("from_affinity");
  const level = query?.get("from_upgrade");
  if (id && weaponId.test(id) && affinity && Object.hasOwn(AFFINITY_LABELS_ZH, affinity)
    && level && /^(?:[0-9]|1[0-9]|2[0-5])$/.test(level)) return { id, affinity, level: Number(level) };
}

export function originPlan(query: URLSearchParams | undefined, build: string, config: Config) {
  if (!query || !sameOriginBuild(query, build) || query.get("from_build") !== build
    || (query.get("from_entry") ?? query.get("from_weapon")) !== config.id) return;
  const params = new URLSearchParams({ setup: build });
  for (const field of ["affinity", "upgrade", "ash", "coating"]) {
    const value = query.get("from_" + field);
    if (value != null) params.set(field, value);
  }
  return requestedPlan(params, build, config);
}

export function ruleQuery(
  id: string, build: string, config?: Config, plan?: WorkshopPlan, field = "from_entry",
) {
  const params = new URLSearchParams({ anchor: "section-mechanic", [field]: id, from_build: build });
  if (!config || config.id !== id) return params;
  params.set("from_affinity", config.affinity);
  params.set("from_upgrade", String(config.level));
  if (plan && plan.id === id && config.affinity === plan.affinity && config.level === plan.level) {
    if (plan.ash) params.set("from_ash", plan.ash);
    if (plan.coating) params.set("from_coating", plan.coating);
  }
  return params;
}

export function configLabel(config: Config) {
  return `${localizeAffinity(config.affinity)} +${config.level}`;
}

export function weaponHref(config: Config, build?: string, plan?: WorkshopPlan, anchor = "section-weapon") {
  if (plan && build && plan.id === config.id && plan.level === config.level && plan.affinity === config.affinity) {
    const query = planQuery(plan, build);
    query.set("context", "shared");
    query.set("anchor", anchor);
    return "#/entry/" + encodeURIComponent(config.id) + "?" + query;
  }
  return detailHash(config.id, { gameVersion: "", context: "shared", affinity: config.affinity, upgradeLevel: config.level })
    + "&anchor=" + anchor;
}

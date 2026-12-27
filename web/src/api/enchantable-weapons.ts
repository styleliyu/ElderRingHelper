import { AFFINITY_LABELS_ZH } from "../i18n";

export interface EnchantableWeaponsQuery {
  limit: number;
  affinity?: string;
  weaponType?: number;
  cursor?: string;
}

export interface EnchantableWeapon {
  entity_id: string;
  member_id: string;
  entity_type: "weapon";
  name: string;
  name_en: string | null;
  weapon_type: number | null;
  affinities: string[];
}

export interface EnchantableWeapons {
  dataset_id: string;
  build_id: string;
  entity_id: string;
  game_version: "1.17.1" | null;
  context: "shared";
  upgrade_level: 0;
  hand: "right" | "unspecified" | null;
  source_revision: string | null;
  availability: "available" | "empty" | "no_data" | "not_applicable";
  total: number;
  affinities: string[];
  weapon_types: number[];
  items: EnchantableWeapon[];
  next_cursor: string | null;
}

const hands: Record<string, EnchantableWeapons["hand"]> = {
  "er:goods:1400": "unspecified", "er:goods:4460": "right", "er:goods:6960": "right",
};
const record = (x: unknown): x is Record<string, unknown> =>
  !!x && typeof x === "object" && !Array.isArray(x);
const count = (x: unknown): x is number => typeof x === "number" && Number.isSafeInteger(x) && x >= 0;
const category = (x: unknown): x is number => count(x) && x <= 255;
const affinity = (x: unknown): x is string => typeof x === "string" && Object.hasOwn(AFFINITY_LABELS_ZH, x);
const cursor = (x: unknown): x is string => typeof x === "string" && /^[A-Za-z0-9_-]{1,2048}$/.test(x);
const label = (x: unknown): x is string =>
  typeof x === "string" && !!x.trim() && !/[\x00-\x1f\x7f]|[a-z]:[\\/]|:\/\/|\\|[<>]/i.test(x);
const unique = <T>(x: unknown, accepts: (v: unknown) => v is T): x is T[] =>
  Array.isArray(x) && x.every(accepts) && new Set(x).size === x.length;

export function matchesEnchantableWeapons(
  data: unknown, datasetId: string, entityId: string, buildId: string, query: EnchantableWeaponsQuery,
): data is EnchantableWeapons {
  const { limit, affinity: selected, weaponType, cursor: previous } = query;
  if (datasetId !== "eldenring" || !label(buildId) || !Object.hasOwn(hands, entityId)
    || !count(limit) || limit < 1 || limit > 50 || (selected !== undefined && !affinity(selected))
    || (weaponType !== undefined && !category(weaponType)) || (previous !== undefined && !cursor(previous))
    || !record(data) || data.dataset_id !== datasetId || data.entity_id !== entityId || data.build_id !== buildId
    || data.context !== "shared" || data.upgrade_level !== 0 || !count(data.total)
    || !unique(data.affinities, affinity) || !unique(data.weapon_types, category) || !Array.isArray(data.items)) return false;
  const { items, total, availability, next_cursor: next, affinities, weapon_types: types } = data;
  if (availability === "no_data" || availability === "not_applicable") {
    return !total && !items.length && next === null && !affinities.length && !types.length
      && data.game_version === null && data.hand === null && data.source_revision === null;
  }
  if (data.game_version !== "1.17.1" || data.hand !== hands[entityId] || typeof data.source_revision !== "string"
    || !/^sha256:[a-f0-9]{64}$/.test(data.source_revision)) return false;
  if (availability === "empty") {
    return !total && !items.length && next === null
      && (selected !== undefined || weaponType !== undefined || (!affinities.length && !types.length));
  }
  const minimum = items.length + (previous === undefined ? 0 : limit);
  if (availability !== "available" || !items.length || items.length > limit || minimum > total
    || (next !== null && (!cursor(next) || next === previous || items.length !== limit || minimum >= total))
    || (next === null && (previous === undefined ? items.length !== total : (total - items.length) % limit !== 0))) return false;
  const seen = new Set<string>();
  for (const row of items) {
    if (!record(row) || row.entity_type !== "weapon" || typeof row.entity_id !== "string"
      || !/^er:weapon:[1-9]\d{0,9}$/.test(row.entity_id) || seen.has(row.entity_id) || row.member_id !== row.entity_id
      || !label(row.name) || (row.name_en !== null && !label(row.name_en))
      || (row.weapon_type !== null && (!category(row.weapon_type) || !types.includes(row.weapon_type)))
      || (weaponType !== undefined && row.weapon_type !== weaponType)
      || !unique(row.affinities, affinity) || !row.affinities.length || !row.affinities.every(a => affinities.includes(a))
      || (selected !== undefined && (row.affinities.length !== 1 || row.affinities[0] !== selected))) return false;
    seen.add(row.entity_id);
  }
  return true;
}

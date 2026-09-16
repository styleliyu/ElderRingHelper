import type { DetailContextValue } from "../api/types";

export interface DetailPageState {
  gameVersion: string;
  context: DetailContextValue | "";
  upgradeLevel: number | null;
  affinity: string;
}

const CONTEXTS = new Set<DetailContextValue>(["shared", "pve", "pvp"]);

function clean(value: string | null): string {
  return value?.trim() ?? "";
}

export function parseDetailState(query: URLSearchParams): DetailPageState {
  const context = clean(query.get("context"));
  const upgrade = clean(query.get("upgrade"));
  const parsedUpgrade = upgrade && /^\d+$/.test(upgrade) ? Number(upgrade) : null;
  return {
    gameVersion: clean(query.get("version")),
    context: CONTEXTS.has(context as DetailContextValue) ? context as DetailContextValue : "",
    upgradeLevel: parsedUpgrade !== null && Number.isSafeInteger(parsedUpgrade) ? parsedUpgrade : null,
    affinity: clean(query.get("affinity")),
  };
}

export function serializeDetailState(state: DetailPageState): URLSearchParams {
  const query = new URLSearchParams();
  if (state.gameVersion) query.set("version", state.gameVersion);
  if (state.context) query.set("context", state.context);
  if (state.upgradeLevel !== null) query.set("upgrade", String(state.upgradeLevel));
  if (state.affinity) query.set("affinity", state.affinity);
  return query;
}

export function toDetailRequestQuery(state: DetailPageState): URLSearchParams {
  const query = new URLSearchParams();
  if (state.gameVersion) query.set("game_version", state.gameVersion);
  if (state.context) query.set("context", state.context);
  if (state.upgradeLevel !== null) query.set("upgrade_level", String(state.upgradeLevel));
  if (state.affinity) query.set("affinity", state.affinity);
  return query;
}

export function detailHash(entityId: string, state: DetailPageState): string {
  const query = serializeDetailState(state);
  const suffix = query.size ? `?${query.toString()}` : "";
  return `#/entry/${encodeURIComponent(entityId)}${suffix}`;
}

export function validateDetailState(state: DetailPageState): string | null {
  if (state.gameVersion.length > 40) return "版本名称过长，请缩短后重试。";
  if (state.affinity.length > 40) return "质变名称过长，请缩短后重试。";
  if (state.upgradeLevel !== null && (state.upgradeLevel < 0 || state.upgradeLevel > 25)) {
    return "强化等级应在 0 到 25 之间。";
  }
  return null;
}

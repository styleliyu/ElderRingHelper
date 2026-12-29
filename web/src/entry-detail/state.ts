import type { DetailContextValue } from "../api/types";
import { t } from "../i18n";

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
  const upgrade = clean(query.get("upgrade") ?? query.get("upgrade_level"));
  const parsedUpgrade = upgrade && /^\d+$/.test(upgrade) ? Number(upgrade) : null;
  return {
    gameVersion: "",
    context: CONTEXTS.has(context as DetailContextValue) ? context as DetailContextValue : "",
    upgradeLevel: parsedUpgrade !== null && Number.isSafeInteger(parsedUpgrade) ? parsedUpgrade : null,
    affinity: clean(query.get("affinity")),
  };
}

export function serializeDetailState(state: DetailPageState): URLSearchParams {
  const query = new URLSearchParams();
  if (state.context) query.set("context", state.context);
  if (state.upgradeLevel !== null) query.set("upgrade", String(state.upgradeLevel));
  if (state.affinity) query.set("affinity", state.affinity);
  return query;
}

export function entryLoading() {
  return {
    kind: "loading" as const, title: t("正在整理词条", "Loading Entry"),
    message: t("正在读取资料。", "Fetching entry data…"),
  };
}

export function toDetailRequestQuery(state: DetailPageState): URLSearchParams {
  const query = new URLSearchParams();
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
  if (state.affinity.length > 40) return t("质变名称过长，请缩短后重试。", "Affinity name is too long.");
  if (state.upgradeLevel !== null && (state.upgradeLevel < 0 || state.upgradeLevel > 25)) {
    return t("强化等级应在 0 到 25 之间。", "Upgrade level must be between 0 and 25.");
  }
  return null;
}

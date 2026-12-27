import type { ApiClient } from "../api/client";
import { itemTypes } from "../api/map-routes";
import { aliasKey, entryTypeLabel } from "../entry-detail/entry-controls";
import { displayEntryNames, t } from "../i18n";
import type { SearchState } from "./state";

const items = new Map([
  ["武器", "weapon"], ["weapons", "weapon"], ["护符", "talisman"], ["talismans", "talisman"],
  ["防具", "armor"], ["armor", "armor"], ["战灰", "ash_of_war"], ["ashes of war", "ash_of_war"],
  ["魔法", "sorcery"], ["sorceries", "sorcery"], ["祷告", "incantation"], ["incantations", "incantation"],
  ["骨灰", "spirit_ash"], ["spirit ashes", "spirit_ash"], ["材料", "material"], ["materials", "material"],
  ["盾牌", "shield"], ["shields", "shield"],
]);

function nearbyQuery(text: string) {
  const query = text.normalize("NFKC").replace(/[?？。]+\s*$/u, "").trim();
  const zh = query.match(/^(.+?)(?:赐福)?\s*(?:附近|周边|(?:直线\s*)?(\d{1,5})\s*米(?:以)?内)\s*(?:有|的)?(?:哪些|什么)?\s*(.*)$/u);
  const en = zh ? null : query.match(/^(.+?)\s+(?:near|around|within\s+(\d{1,5})\s*(?:m|metres?|meters?)\s+of)\s+(.+)$/iu);
  const name = (zh?.[1] ?? en?.[3])?.trim();
  const term = (zh?.[3] ?? en?.[1])?.trim().toLowerCase() ?? "";
  const radius = zh?.[2] ?? en?.[2];
  if (radius && (Number(radius) < 1 || Number(radius) > 10000 || /[\d.]$/.test(name ?? ""))) return;
  const type = items.get(term);
  if (!name || name.length > 120 || (!type && !/^(?:物品|道具|东西|items?|loot)?$/.test(term))) return;
  return { name, type, distance: radius ? Number(radius) : undefined };
}

export async function nearbyShortcut(
  state: Pick<SearchState, "query" | "contentScope" | "entityTypes">, api: Partial<Pick<ApiClient, "datasetId" | "mapPage">>,
  enabled: Promise<boolean> | undefined, signal: AbortSignal,
) {
  const match = nearbyQuery(state.query);
  if (!match || state.entityTypes.length > 1 || api.datasetId !== "eldenring" || !api.mapPage
    || !enabled || !await enabled || signal.aborted) return;
  const selected = state.entityTypes[0];
  if (selected && (!itemTypes.some(type => type === selected) || match.type && match.type !== selected)) return;
  const type = match.type ?? selected;
  const filters = new URLSearchParams();
  if (state.contentScope !== "all") filters.set("scope", state.contentScope);
  if (type) filters.set("entity_type", type);
  const request = new URLSearchParams(filters);
  request.set("q", match.name);
  request.set("limit", "50");
  const data = await api.mapPage("graces", request, signal);
  if (signal.aborted || data.dataset_id !== "eldenring" || api.datasetId !== data.dataset_id
    || data.availability !== "available" || !data.items.length) return;
  const key = aliasKey(match.name);
  const exact = data.items.filter(group => [group.name, group.name_en].some(name => aliasKey(name) === key));
  const single = !data.next_cursor && exact.length === 1 && exact[0]?.identity === "entity" ? exact[0] : undefined;
  if (match.distance) filters.set("within_m", String(match.distance));
  if (!single) {
    filters.set("view", "graces");
    filters.set("q", match.name);
    return { href: "#/map?" + filters, label: t(`按赐福查找 · ${match.name}`, `Find a Site of Grace · ${match.name}`) };
  }
  filters.set("grace_id", single.id);
  const place = displayEntryNames(single.name, single.name_en).primary;
  const kind = type ? entryTypeLabel(type) : t("物品", "Items");
  if (match.distance) return {
    href: "#/map?" + filters,
    label: t(`${place}直线 ${match.distance} 米内的${kind}`, `${kind} within ${match.distance} m of ${place}`),
  };
  return {
    href: "#/map?" + filters,
    label: t(`${place}附近的${kind}（${single.article_total}）`, `${kind} near ${place} (${single.article_total})`),
  };
}

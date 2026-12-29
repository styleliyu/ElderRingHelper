import type { EntryDetailResponse } from "./types";

// 与 weapon_effects.py 的逐项核准名单一致。庆典油脂和坚盾油脂不能靠物品分类区分。
const reviewed = [
  ["grease", false, [1400, 1410, 1420, 1430, 1440, 1450, 1460, 1470, 1480, 1490]],
  ["drawstring", false, [1500, 1510, 1520, 1530, 1540, 1550, 1560, 1590]],
  ["grease", true, [2001400, 2001410, 2001420, 2001430, 2001450, 2001480, 2001600]],
  ["drawstring", true, [2001500, 2001510, 2001520, 2001530, 2001550]],
  ["sorcery", false, [4460, 4490, 4660]],
  ["incantation", false, [6250, 6320, 6770, 6960, 6970, 7230]],
] as const;

type EnchantmentGroup = (typeof reviewed)[number][0];
const media = new Map<string, { group: EnchantmentGroup; dlc: boolean }>();
for (const [group, dlc, ids] of reviewed) {
  for (const id of ids) media.set("er:goods:" + id, { group, dlc });
}

export const enchantmentCount = media.size;

export function enchantmentGroup(id: string): EnchantmentGroup | undefined {
  return media.get(id)?.group;
}

export function isEnchantmentMedium(detail: EntryDetailResponse): boolean {
  const { entity_id: id, entity_type: type, detail_kind, is_dlc, availability } = detail.entry;
  const medium = media.get(id);
  if (!medium || is_dlc !== medium.dlc) return false;
  const kind = medium.group === "grease" || medium.group === "drawstring" ? "consumable" : medium.group;
  return typeof detail.build_id === "string" && !!detail.build_id.trim() && !detail.mod_item
    && detail.status === "found" && detail.profile === "local-full" && detail.schema_version === "entry-detail-v1"
    && type === kind && detail_kind === kind && (availability === "available" || availability === "partial");
}

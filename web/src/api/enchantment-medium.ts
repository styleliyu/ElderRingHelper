import type { EntryDetailResponse } from "./types";

const media: Record<string, string> = {
  "er:goods:1400": "consumable", "er:goods:4460": "sorcery", "er:goods:6960": "incantation",
};

export function isEnchantmentMedium(detail: EntryDetailResponse): boolean {
  const { entity_id: id, entity_type: type, detail_kind, is_dlc, availability } = detail.entry;
  return Boolean(detail.build_id) && !detail.mod_item && detail.status === "found" && detail.profile === "local-full"
    && detail.schema_version === "entry-detail-v1" && Object.hasOwn(media, id) && media[id] === type
    && detail_kind === type && is_dlc !== true && (availability === "available" || availability === "partial");
}

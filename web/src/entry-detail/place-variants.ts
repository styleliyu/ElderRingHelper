import type { EntryDetailResponse } from "../api/types";
import { element as node } from "../dom";
import { t } from "../i18n";
import { entryHash } from "../router";

export function placeVariants(detail: EntryDetailResponse): { nav: HTMLElement; currentLabel: string } | undefined {
  const { entry, place_variants: variants } = detail;
  if (detail.profile === "local-full" && detail.status === "found" && entry?.entity_type === "location") {
    return placeLinks(variants, entry.entity_id, false);
  }
}

export function placeLinks(variants: EntryDetailResponse["place_variants"], currentId: string, onCard: boolean) {
  if (!Array.isArray(variants) || variants.length < 2 || variants.length > 3) return;
  const labels = new Map([
    ["region", t("区域", "Area")],
    ["landmark", t("地图地标", "Landmark")],
    ["grace", t("赐福", "Site of Grace")],
  ]);
  const ids = new Set<string>();
  const caption = t("同名地点", "Same place name");
  const nav = node("nav", "place-variants catalog-tags");
  nav.setAttribute("aria-label", caption);
  const row = node("div", "detail-tag-list");
  if (!onCard) row.append(node("small", "", caption));
  let currentLabel: string | undefined;
  for (const variant of variants) {
    const id = variant?.entity_id;
    const label = labels.get(variant?.kind);
    if (!label || typeof id !== "string" || !/^er:place:[1-9]\d{0,19}$/.test(id) || ids.has(id)) return;
    labels.delete(variant.kind);
    ids.add(id);
    if (id === currentId) {
      currentLabel = label;
      if (onCard) continue;
      const current = node("span", "detail-tag", t("当前 · ", "Current · ") + label);
      current.setAttribute("aria-current", "page");
      row.append(current);
    } else {
      const link = node("a", "detail-tag text-link", label + " →");
      link.href = entryHash(id);
      row.append(link);
    }
  }
  if (!currentLabel) return;
  nav.append(row);
  return { nav, currentLabel };
}

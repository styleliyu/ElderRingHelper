import type { DatasetChoice } from "./api/types";
import { matrixFields } from "./api/weapon-matrix";
import { formLabel, type BossForm } from "./boss-forms";
import { isNameOnlyCatalog } from "./dataset-selection";
import { element, textLink } from "./dom";
import { elementalWeaponsPanel, type ElementalWeaponsOptions } from "./elemental-weapons";
import { STAT_FILTER_LABELS_ZH } from "./i18n";
import { selectionHref } from "./router";
import { searchHash } from "./search/state";

export function bossWeaponLookup(choice: DatasetChoice | undefined, row: BossForm, key: string,
  source?: Pick<ElementalWeaponsOptions, "api" | "build" | "signal">) {
  if (choice?.id !== "eldenring" || !choice.available || isNameOnlyCatalog(choice)
    || choice.capabilities?.entry_links !== true || choice.capabilities.catalog !== true
    || choice.capabilities.detail !== true || (choice.scope && choice.scope !== "snapshot")) return;
  const { release, catalog_summary: catalog } = choice;
  if (release && (release.game !== "eldenring" || release.dataset !== choice.id)) return;
  if ((release?.release ?? choice.version) !== row.member.game_version) return;
  if (row.member.basis === "healthbar" && row.member.instance_count !== 1) return;
  if (source && source.api.datasetId !== choice.id) return;
  const reading = row.values.get(key)?.value;
  if (reading == null || reading === 999) return;

  if (!matrixFields.status_buildup.some(status => status === key)) {
    if (!source || choice.capabilities.weapon_matrix !== true) return;
    return elementalWeaponsPanel({ ...source, field: key, version: row.member.game_version });
  }
  const field = "status_buildup." + key;
  const label = STAT_FILTER_LABELS_ZH[field];
  const fields = catalog?.numeric_fields?.weapon;
  const effects = catalog?.facets?.effects;
  if (!label || (catalog?.type_counts?.weapon ?? 0) <= 0 || !Array.isArray(fields) || !fields.includes(field)
    || !Array.isArray(effects) || !effects.some(option => option.value === key && option.count > 0)) return;

  const hash = searchHash({
    query: "", category: "weapons", entityTypes: ["weapon"], contentScope: "all",
    statContext: "any", requireAllTerms: false, filters: {},
    catalogFilters: { numeric_conditions: [{ field, operator: "gt", value: 0 }] },
  });
  const link = textLink(selectionHref(choice.id, [choice.id], hash), "查相应武器");
  link.setAttribute("aria-label", ["查相应武器", formLabel(row), label + "大于零"].join(" · "));
  const lookup = element("p", "boss-forms__weapons");
  lookup.append(link, element("span", undefined, label + " > 0 · 仅按目录数值筛选，不代表实战效果。"));
  return lookup;
}

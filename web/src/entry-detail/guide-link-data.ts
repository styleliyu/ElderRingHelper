import type { EntryDetailResponse, GuideLink } from "../api/types";
import type { CheckedRecipe } from "../crafting-list-store";
import { fixedRecipe, supportsRecipeLink } from "./guide-recipes-math";

export function isRecipeLink(link: GuideLink): boolean {
  return link.kind === "recipe_unlock" || link.kind === "crafting_ingredient";
}

export function hasText(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function displayable(link: GuideLink, entry: EntryDetailResponse["entry"], dataset: string): boolean {
  if (link?.source_type !== "mod_guide" || (link.direction !== "incoming" && link.direction !== "outgoing")) return false;
  if (isRecipeLink(link)) {
    if (!supportsRecipeLink(entry, link, dataset)) return false;
  } else if (link.kind !== "related") {
    if (!["default_skill", "fixed_skill", "compatible_ash"].includes(link.kind)) return false;
    const source = link.direction === "outgoing" ? entry.entity_type : link.entity_type;
    const target = link.direction === "outgoing" ? link.entity_type : entry.entity_type;
    if ((source !== "weapon" && source !== "shield")
      || target !== (link.kind === "compatible_ash" ? "ash_of_war" : "skill")) return false;
  }
  const prefix = "er:" + link.entity_type + ":" + dataset + "-";
  if (!hasText(link.entity_id) || link.entity_id === entry.entity_id || !link.entity_id.startsWith(prefix)
    || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(link.entity_id.slice(prefix.length))) return false;
  if (link.evidence_id !== entry.entity_id && link.evidence_id !== link.entity_id) return false;
  return [link.name_zh, link.name_en, link.evidence_zh, link.evidence_en].every(hasText)
    && ((link.qualifier_zh == null && link.qualifier_en == null)
      || (hasText(link.qualifier_zh) && hasText(link.qualifier_en)));
}

export function verifiedGuideLinks(detail: EntryDetailResponse, dataset: string): GuideLink[] {
  if (!Array.isArray(detail.guide_links)) return [];
  const seen = new Set<string>();
  return detail.guide_links.filter(link => {
    if (!displayable(link, detail.entry, dataset)) return false;
    const key = JSON.stringify([link.kind, link.direction, link.entity_id, link.evidence_id,
      link.evidence_zh, link.evidence_en, link.qualifier_zh, link.qualifier_en,
      link.recipe?.output_quantity, link.recipe?.ingredient_quantity, link.name_zh, link.name_en]);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function checkedGuideRecipe(
  detail: EntryDetailResponse, dataset: string, links = verifiedGuideLinks(detail, dataset),
): CheckedRecipe | null {
  if (detail.status !== "found" || !hasText(detail.build_id) || !Array.isArray(detail.guide_links)) return null;
  if (detail.guide_links.some(link => link?.kind === "crafting_ingredient"
    && link.direction === "outgoing" && !displayable(link, detail.entry, dataset))) return null;
  const ingredients = links.filter(link => link.kind === "crafting_ingredient" && link.direction === "outgoing");
  const rows = fixedRecipe(detail.entry, ingredients);
  return rows ? { dataset, build_id: detail.build_id, entry: detail.entry, rows } : null;
}

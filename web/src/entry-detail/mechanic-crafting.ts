import type { DetailSection, EntryDetailResponse } from "../api/types";
import { t } from "../i18n";
import { hasDetailContent, hasItemDescription } from "./registry";
import { confirmsDescription } from "./mechanic-load";
import type { Evidence } from "./mechanic-evidence";

export const craftingExamples: readonly string[] = [
  "er:goods:300", "er:goods:8500", "er:goods:9300", "er:goods:9500", "er:goods:9510",
];

const recipeVersion = "1.17.1";
const gameBuild = "exe 2.7.1.0; Steam build 25080141";
const goods = /^er:goods:[0-9]{1,10}$/;
const containers = new Set(["er:goods:9500", "er:goods:9501", "er:goods:2009500"]);
const ingredients = new Set(["items.crafting", "items.crafting.animals", "items.crafting.minerals", "items.crafting.plants"]);

function revision(refs: unknown, source: string, version: string): string | undefined {
  if (!Array.isArray(refs)) return;
  const matches = refs.filter(ref => ref?.source_id === source);
  const ref = matches[0];
  if (matches.length === 1 && ref.kind === "fact" && ref.game_version === version
    && typeof ref.revision === "string" && /^sha256:[a-f0-9]{64}$/.test(ref.revision)) return ref.revision;
}

function recipeSize(section: DetailSection, product: string) {
  const records = section.data?.records;
  if (!Array.isArray(records)) return;
  const recipes = records.filter(row => row?.acquisition_type === "crafting");
  const recipe = recipes[0];
  if (recipes.length !== 1 || typeof recipe.acquisition_id !== "string"
    || !/^p10-crafting:er:recipe:[0-9]+$/.test(recipe.acquisition_id)
    || (recipe.game_version != null && recipe.game_version !== recipeVersion)) return;
  // A mixed acquisition section can take its version from a different route.
  for (const source of ["detail_recipes", "detail_recipe_edges"]) {
    const id = revision(recipe.source_refs, source, recipeVersion);
    if (!id || revision(section.source_refs, source, recipeVersion) !== id) return;
  }
  const parts = recipe.requirements;
  if (!Array.isArray(parts) || !parts.length || !parts.every(part =>
    typeof part?.entity_id === "string" && goods.test(part.entity_id) && part.entity_id !== product
    && Number.isSafeInteger(part.quantity) && part.quantity > 0
    && (part.mapping_status == null || part.mapping_status === "mapped"))) return;
  if (new Set(parts.map(part => part.entity_id)).size === parts.length) return parts.length;
}

export function craftingEvidence(detail: EntryDetailResponse): Evidence | undefined {
  const { entry, sections } = detail;
  const { entity_id: id, entity_type: kind, subcategory } = entry;
  if (detail.schema_version !== "entry-detail-v1" || detail.status !== "found" || detail.profile !== "local-full"
    || !detail.build_id || entry.availability !== "available" || !goods.test(id) || entry.detail_kind !== kind
    || !["item", "consumable", "material"].includes(kind)) return;

  const acquisition = sections.find(section => section.kind === "acquisition");
  if (kind !== "material" && acquisition?.availability === "available" && acquisition.context.context === "shared"
    && [recipeVersion, gameBuild].includes(acquisition.context.game_version ?? "")) {
    const count = recipeSize(acquisition, id);
    if (count) return {
      anchor: "section-acquisition",
      note: t(`配方列出 ${count} 种材料。请在游戏内确认是否已解锁。`,
        `The recipe lists ${count} ingredient${count === 1 ? "" : "s"}. Check in game to see if it’s unlocked.`),
    };
  }

  const overview = sections.find(section => section.kind === "overview");
  if (!overview || overview.context.context !== "shared" || ![gameBuild, recipeVersion].includes(overview.context.game_version ?? "")
    || !revision(overview.source_refs, "local_regulation", gameBuild)
    || !hasDetailContent(overview, entry, sections) || !hasItemDescription(overview, entry, sections)) return;
  const anchor = "section-overview";
  if (kind === "item" && subcategory === "items.tools.crafting" && id === "er:goods:8500") {
    return { anchor, note: t("这是制作工具。部分配方还需要制作笔记。", "This is the Crafting Kit. Some recipes also require a cookbook.") };
  }
  if (kind === "item" && subcategory === "items.cookbooks") {
    return { anchor, note: t("这是制作笔记。请在游戏内核对已解锁的配方。", "This is a cookbook. Check your unlocked recipes in game.") };
  }
  if (kind === "consumable" && subcategory === "items.tools.pots" && containers.has(id)) {
    return { anchor, note: t("这是制作用的壶。制作前请确认有同类空壶。", "This is a crafting container. Check for an empty pot of this type.") };
  }
  if (kind === "consumable" && id === "er:goods:9510" && confirmsDescription(detail, "制作调香类道具所需的容器")) {
    return { anchor, note: t("调制香药需要空调香瓶，使用香药后可再用。", "A Perfume Bottle can be reused after its contents are consumed.") };
  }
  if ((kind === "material" || kind === "consumable") && ingredients.has(subcategory)) {
    return { anchor, note: t("制作材料", "Ingredient"), label: t("制作与容器规则", "Crafting and containers") };
  }
}

import type { ApiClient } from "../api/client";
import type {
  CraftingLink, CraftingResponse, DetailSection, DetailSourceReference, EntryDetailResponse, EntryIdentity,
} from "../api/types";
import type { CatalogResponse } from "../search/catalog";

export interface VanillaRecipe {
  dataset: "eldenring";
  build_id: string;
  entry: EntryIdentity;
  rows: { link: { entity_id: string; name_zh: string; name_en: string }; input: number; output: number }[];
  recipeId: string;
  unlock?: { id: string; name: string };
  requiresNote: boolean;
}

const version = "1.17.1";
const gameBuild = "exe 2.7.1.0; Steam build 25080141";
const goods = /^er:goods:[1-9]\d{0,9}$/;
const weapon = /^er:weapon:[1-9]\d{0,9}$/;
const digest = /^sha256:[a-f0-9]{64}$/;
const materialCategories = new Set(["items.crafting", "items.crafting.animals", "items.crafting.minerals", "items.crafting.plants"]);
const limit = 50;

type Edge = CraftingLink & { unlock_event_flag?: number | null };
type NamedEntry = EntryIdentity & { name_zh: string; name_en: string };
type Role = "product" | "ammo" | "material" | "book";

function text(value: unknown): value is string {
  return typeof value === "string" && !!value && value.trim() === value && !/[\u0000-\u001f\u007f]/.test(value);
}

function sameBuild(data: { build_id: string; dataset_id?: string }, build: string) {
  return data.build_id === build && (data.dataset_id == null || data.dataset_id === "eldenring");
}

function revision(refs: DetailSourceReference[], source: string, edition = version) {
  if (!Array.isArray(refs)) return;
  const [ref, duplicate] = refs.filter(item => item?.source_id === source);
  if (!ref || duplicate || ref.game_version !== edition || (ref.kind !== "fact"
    && !(source === "detail-recipes" && ref.kind == null))) return;
  if (typeof ref.revision === "string" && digest.test(ref.revision)) return ref.revision;
}

function section(detail: EntryDetailResponse, kind: string) {
  const [row, duplicate] = detail.sections.filter(item => item.kind === kind);
  if (!row || duplicate || row.availability !== "available" || row.context.context !== "shared"
    || row.context.upgrade_level != null || row.context.affinity != null) return;
  return row;
}

function ammunition(detail: EntryDetailResponse, overview: DetailSection) {
  const data = section(detail, "weapon");
  const stats = data?.data?.stats;
  return overview.context.game_version === version && revision(overview.source_refs, "detail_recipe_ammo_candidates")
    && data?.context.game_version === version && data.data?.equipment_type === "weapon" && data.data.detail_kind === "ammo"
    && Array.isArray(stats) && stats.length === 1 && stats[0]?.projection_version === "p10-equipment-v1"
    && stats[0].game_version === version && stats[0].context === "shared"
    && data.source_refs.some(ref => ref.source_id === "local_regulation" && ref.game_version === version
      && (ref.kind == null || ref.kind === "fact") && digest.test(ref.revision ?? ""));
}

function identity(detail: EntryDetailResponse, id: string, build: string, role: Role) {
  const entry = detail?.entry as EntryIdentity & {
    game_id?: string; verification_status?: string; identity_id?: string | null; identity_primary?: boolean;
  };
  const ammo = role === "ammo";
  if (detail?.schema_version !== "entry-detail-v1" || detail.status !== "found" || detail.profile !== "local-full"
    || !sameBuild(detail, build) || !text(detail.data_version) || detail.catalog_navigation || detail.mod_item
    || entry?.entity_id !== id || entry.availability !== "available" || !text(entry.name_zh) || !text(entry.name_en)
    || entry.verification_status !== "verified_by_game_id" || (entry.identity_id != null && entry.identity_primary !== true)
    || entry.game_id !== (ammo ? "Weapon:" : "Goods:") + id.split(":")[2]) return;
  const overview = section(detail, "overview");
  if (!overview) return;
  if (ammo) {
    if (entry.entity_type !== "weapon" || entry.detail_kind !== "ammo" || !["arrow", "bolt"].includes(entry.subcategory)
      || !ammunition(detail, overview)) return;
  } else {
    if (!goods.test(id) || entry.detail_kind !== entry.entity_type
      || ![version, gameBuild].includes(overview.context.game_version ?? "")) return;
    if (role === "material" && (!["material", "consumable"].includes(entry.entity_type)
      || !materialCategories.has(entry.subcategory))) return;
    if (role === "book" && (entry.entity_type !== "item" || entry.subcategory !== "items.cookbooks")) return;
    if (role === "product" && !["item", "consumable"].includes(entry.entity_type)) return;
  }
  const sources = ammo ? [] : ["local_game_zh_text", "local_game_en_text", "local_regulation"]
    .map(key => revision(overview.source_refs, key, gameBuild));
  if (sources.some(value => !value)) return;
  return { entry: entry as NamedEntry, sources: sources.join("/") };
}

function inputs(page: CraftingResponse, product: NamedEntry, build: string) {
  const links: Edge[] = page?.links;
  if (page?.schema_version !== "crafting-links-v1" || page.profile !== "local-full" || !sameBuild(page, build)
    || page.entity_id !== product.entity_id || page.game_version !== version || page.direction !== "inputs"
    || page.status !== "ok" || page.relationship_state !== "available" || page.is_truncated !== false
    || page.next_cursor != null || page.limit !== limit || !Array.isArray(links) || links.length > limit
    || links.length !== page.total_links) return;
  const first = links[0];
  if (!first || !/^er:recipe:[1-9]\d{0,9}$/.test(first.recipe_id) || !Number.isSafeInteger(first.output_quantity)
    || first.output_quantity <= 0 || !["not_required", "mapped", "unmapped"].includes(first.unlock_status)) return;
  const requiresNote = first.unlock_status !== "not_required";
  const book = first.unlock_entity_id;
  if (first.unlock_status === "mapped" ? !book || !goods.test(book) || book === product.entity_id : book != null) return;
  const flag = first.unlock_event_flag;
  if (requiresNote ? flag == null || !Number.isSafeInteger(flag) || flag < 0 : flag != null) return;
  const source = revision(first.source_refs, "detail-recipes");
  if (!source) return;
  const materials = new Set<string>();
  const slots = new Set<string>();
  for (const row of links) {
    const id = row.material_entity_id;
    if (row.recipe_id !== first.recipe_id || row.direction !== "inputs" || row.relation_type !== "crafts_into"
      || row.game_version !== version || row.source_entity_id !== id || !goods.test(id) || materials.has(id)
      || id === product.entity_id || id === book || row.material_game_id !== "Goods:" + id.slice("er:goods:".length)
      || row.product_entity_id !== product.entity_id || row.target_entity_id !== product.entity_id
      || row.product_game_id !== (product.detail_kind === "ammo" ? "Weapon:" : "Goods:") + product.entity_id.split(":")[2]
      || row.product_name_zh !== product.name_zh || row.product_name_en !== product.name_en
      || !text(row.material_name_zh) || !text(row.material_name_en) || !Number.isSafeInteger(row.quantity) || row.quantity <= 0
      || row.output_quantity !== first.output_quantity || row.unlock_status !== first.unlock_status
      || row.unlock_entity_id !== book || row.unlock_event_flag !== flag || row.source_refs.length !== 1
      || revision(row.source_refs, "detail-recipes") !== source || slots.has(row.relation_id)
      || !row.relation_id.startsWith(first.recipe_id + ":ingredient:")
      || !/^er:recipe:[1-9]\d{0,9}:ingredient:[1-9]\d{0,9}$/.test(row.relation_id)) return;
    materials.add(id);
    slots.add(row.relation_id);
  }
  const slot = (row: Edge) => Number(row.relation_id.split(":").at(-1));
  const ordered = [...links].sort((a, b) => slot(a) - slot(b));
  return { links: ordered, recipeId: first.recipe_id, source, requiresNote, book };
}

function matchesAcquisition(detail: EntryDetailResponse, recipe: NonNullable<ReturnType<typeof inputs>>) {
  const acquisition = section(detail, "acquisition");
  const records = acquisition?.data?.records;
  if (!acquisition || ![version, gameBuild].includes(acquisition.context.game_version ?? "")
    || !Array.isArray(records)) return false;
  const [record, duplicate] = records.filter(row => row?.acquisition_type === "crafting");
  if (!record || duplicate || record.acquisition_id !== "p10-crafting:" + recipe.recipeId
    || (record.game_version != null && record.game_version !== version)) return false;
  for (const key of ["detail_recipes", "detail_recipe_edges"]) {
    const hash = revision(record.source_refs, key);
    if (!hash || hash !== revision(acquisition.source_refs, key)
      || (key === "detail_recipe_edges" && hash !== recipe.source)) return false;
  }
  const parts = record.requirements;
  if (!Array.isArray(parts) || parts.length !== recipe.links.length
    || new Set(parts.map(part => part?.entity_id)).size !== parts.length) return false;
  for (const row of recipe.links) {
    const part = parts.find(item => item?.entity_id === row.material_entity_id);
    if (!part || part.quantity !== row.quantity || part.output_quantity !== row.output_quantity
      || (part.mapping_status != null && part.mapping_status !== "mapped")) return false;
  }
  const notes = record.prerequisites ?? [];
  if (!Array.isArray(notes)) return false;
  return recipe.book ? notes.length === 1 && notes[0]?.entity_id === recipe.book
    && notes[0].recipe_id === recipe.recipeId && notes[0].mapping_status === "mapped" : notes.length === 0;
}

async function listed(api: ApiClient, entries: NamedEntry[], build: string, signal: AbortSignal) {
  // The catalogue accepts up to two titles. Only the exact article ID establishes visibility.
  for (let i = 0; i < entries.length; i += 2) {
    if (signal.aborted || api.datasetId !== "eldenring") return false;
    const pair = entries.slice(i, i + 2);
    const page = await api.catalog<CatalogResponse & { build_id: string; dataset_id?: string }>({
      exact_names: pair.map(entry => entry.name_zh), scope: "all", offset: 0, limit: 100,
    }, signal);
    if (signal.aborted || api.datasetId !== "eldenring" || !sameBuild(page, build) || page.scope_adjusted
      || (page.effective_scope && page.effective_scope !== "all") || page.offset !== 0
      || !Array.isArray(page.items) || page.items.length !== page.total) return false;
    for (const entry of pair) {
      const [item, duplicate] = page.items.filter(row => row.id === entry.entity_id);
      if (!item || duplicate || item.mod_item || item.name !== entry.name_zh || item.name_en !== entry.name_en
        || item.type !== entry.detail_kind) return false;
    }
  }
  return true;
}

export async function loadVanillaRecipe(
  api: ApiClient, id: string, build: string, signal: AbortSignal,
  options?: { throwOnError: boolean },
): Promise<VanillaRecipe | undefined> {
  const active = () => !signal.aborted && api.datasetId === "eldenring";
  const ammo = weapon.test(id);
  if (!active() || !text(build) || (!ammo && !goods.test(id))) return;
  const read = (key: string, include = "overview") => api.entryDetail<EntryDetailResponse>(
    key, new URLSearchParams({ include, game_version: version, context: "shared" }), signal,
  );
  try {
    const detail = await read(id, ammo ? "overview,weapon" : "overview,acquisition");
    const product = identity(detail, id, build, ammo ? "ammo" : "product");
    if (!active() || !product || detail.links.crafting !== "/v1/entries/" + encodeURIComponent(id) + "/crafting") return;
    const query = new URLSearchParams({ direction: "inputs", game_version: version, limit: String(limit) });
    const page = await api.crafting<CraftingResponse>(id, query, signal);
    const recipe = inputs(page, product.entry, build);
    // Supplemental ammunition has a dedicated overview source and weapon section,
    // but no separate acquisition record in the vanilla detail build.
    if (!active() || !recipe || (!ammo && !matchesAcquisition(detail, recipe))) return;

    const keys = recipe.links.map(row => row.material_entity_id);
    if (recipe.book) keys.push(recipe.book);
    const details = await Promise.all(keys.map(key => read(key)));
    if (!active()) return;
    const entries = [product.entry];
    let sources = product.sources;
    let unlock: VanillaRecipe["unlock"];
    const rows: VanillaRecipe["rows"] = [];
    for (const [index, other] of details.entries()) {
      const key = keys[index]!;
      const book = key === recipe.book;
      const verified = identity(other, key, build, book ? "book" : "material");
      if (!verified || other.data_version !== detail.data_version || (sources && verified.sources !== sources)) return;
      sources = verified.sources;
      const { entry } = verified;
      entries.push(entry);
      if (book) {
        unlock = { id: key, name: entry.name_zh };
        continue;
      }
      const link = recipe.links[index]!;
      if (link.material_name_zh !== entry.name_zh || link.material_name_en !== entry.name_en) return;
      rows.push({
        link: { entity_id: key, name_zh: entry.name_zh, name_en: entry.name_en },
        input: link.quantity, output: link.output_quantity,
      });
    }
    if (!await listed(api, entries, build, signal) || !active()) return;
    return {
      dataset: "eldenring", build_id: build, entry: product.entry, rows, recipeId: recipe.recipeId,
      requiresNote: recipe.requiresNote, ...(unlock && { unlock }),
    };
  } catch (error) {
    if (options?.throwOnError && active()) throw error;
    return undefined;
  }
}

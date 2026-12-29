import { ApiClientError } from "../api/client";
import type { CraftingLink, CraftingResponse, SkillLinkItem, SkillLinkKind } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import { skillPairRecord } from "../router";
import type { LookupApi, LookupTarget } from "./icon-lookup";
import { ownsEntry } from "./multi-icon-source";
import type { ReverseGroup, ReverseRow } from "./reverse-links";

export type PairTarget = LookupTarget & { build: string; revision?: string | null };
type Page<T> = { items: T[]; total: number; next?: string | null };
class IncompletePage extends Error {}

function sources(row: CraftingLink) {
  return row.source_refs.filter(s => s.source_id?.trim() && s.source_id === s.source_id.trim()
    && s.revision?.trim() && s.revision === s.revision.trim() && (s.kind == null || s.kind === "fact")
    && (!s.game_version || s.game_version === row.game_version));
}

// A partial intersection cannot establish either a count or an empty result.
async function complete<T>(read: (cursor?: string) => Promise<Page<T>>, key: (row: T) => string) {
  const values = new Map<string, T>();
  const seen = new Set<string>();
  let cursor: string | undefined, total: number | undefined;
  for (let i = 0; i < 4; i++) {
    const page = await read(cursor);
    total ??= page.total;
    if (!Number.isSafeInteger(total) || total !== page.total || (!page.items.length && total)) break;
    for (const item of page.items) {
      const id = key(item);
      if (!id || values.has(id)) throw new Error();
      values.set(id, item);
    }
    if (page.next == null && values.size === total) return values;
    if (!page.next || values.size >= total || seen.has(page.next)) break;
    cursor = page.next;
    seen.add(cursor);
  }
  throw new IncompletePage();
}

export function equipmentSkillLinks(
  api: LookupApi, target: PairTarget, kind: SkillLinkKind, signal: AbortSignal, current: () => boolean,
  weaponType?: number,
) {
  const { owner, build, id, type } = target;
  const direction = type === "skill" ? "in" : "out";
  const active = () => !signal.aborted && api.datasetId === owner && current();
  const edges = new Set<string>();
  return complete<SkillLinkItem>(async cursor => {
    if (!active() || !api.entryLinks || !["weapon", "shield", "skill"].includes(type)
      || !ownsEntry(owner, id, type) || !build.trim()) throw new Error();
    const page = await api.entryLinks(id, build, { kind, direction, limit: 100, cursor, weaponType }, signal);
    if (!active() || page.dataset_id !== owner || page.entity_id !== id || page.build_id !== build
      || page.kind !== kind || page.direction !== direction || (page.total && page.availability !== "available")) throw new Error();
    for (const row of page.items) {
      if (!ownsEntry(owner, row.id, row.entity_type)) throw new Error();
      for (const binding of row.bindings) {
        if (!binding.edge_id.trim() || edges.has(binding.edge_id)) throw new Error();
        edges.add(binding.edge_id);
      }
    }
    return { items: page.items, total: page.total, next: page.next_cursor };
  }, row => row.id);
}

function craftingPage(
  target: Pick<PairTarget, "owner" | "build" | "id">, direction: "inputs" | "outputs", api: LookupApi, signal: AbortSignal,
) {
  const { owner, build, id } = target;
  return complete<CraftingLink>(async cursor => {
    if (signal.aborted || api.datasetId !== owner || !api.crafting) throw new Error();
    const query = new URLSearchParams({ direction, limit: "200" });
    if (cursor) query.set("cursor", cursor);
    const d = await api.crafting<CraftingResponse>(id, query, signal);
    if (signal.aborted || api.datasetId !== owner || ("dataset_id" in d && d.dataset_id !== owner)
      || d.entity_id !== id || d.build_id !== build
      || d.schema_version !== "crafting-links-v1" || d.profile !== "local-full" || d.direction !== direction
      || !Array.isArray(d.links) || d.links.length > 200 || d.is_truncated !== (d.next_cursor != null)
      || (d.next_cursor != null && !d.next_cursor.trim())
      || (d.total_links ? d.status !== "ok" || d.relationship_state !== "available"
        : d.status !== "empty" || d.relationship_state !== "empty")) throw new Error();
    for (const row of d.links) {
      if (!row.recipe_id?.trim() || row.recipe_id !== row.recipe_id.trim() || !row.relation_id?.trim() || row.direction !== direction
        || row.relation_type !== "crafts_into" || row.source_entity_id !== row.material_entity_id
        || row.target_entity_id !== row.product_entity_id || row.product_entity_id === row.material_entity_id
        || (direction === "inputs" ? row.product_entity_id : row.material_entity_id) !== id
        || !ownsEntry(owner, row.product_entity_id, "item") || !ownsEntry(owner, row.material_entity_id, "material")
        || !row.game_version?.trim() || (d.game_version != null && d.game_version !== row.game_version)
        || ![row.quantity, row.output_quantity].every(n => Number.isSafeInteger(n) && n > 0)
        || !sources(row).length) throw new Error();
    }
    return { items: d.links, total: d.total_links, next: d.next_cursor };
  }, row => direction === "outputs" ? row.recipe_id : row.relation_id);
}

function checkMaterialIds(rows: CraftingLink[]) {
  const games = new Map<string, string>(), entries = new Map<string, string>();
  for (const { material_entity_id: id, material_game_id: game } of rows) {
    if (game == null) continue;
    if (!game.trim() || (games.has(game) && games.get(game) !== id)
      || (entries.has(id) && entries.get(id) !== game)) throw new Error();
    games.set(game, id);
    entries.set(id, game);
  }
}

function sameRecipe(rows: CraftingLink[], build?: string) {
  const first = rows[0];
  if (!first || rows.some(row => row.recipe_id !== first.recipe_id || row.product_entity_id !== first.product_entity_id
    || row.game_version !== first.game_version || row.output_quantity !== first.output_quantity
    || row.unlock_status !== first.unlock_status || row.unlock_entity_id !== first.unlock_entity_id
    || row.product_game_id !== first.product_game_id)) return false;
  // A shared source must cover every ingredient. Pairwise overlaps need not share one revision.
  return sources(first).some(source => (!build || (!/^(build|release):/.test(source.source_id)
    && source.revision !== "unversioned" && source.revision !== build))
    && rows.every(row => sources(row).some(s => s.source_id === source.source_id && s.revision === source.revision)));
}

export async function sharedRecipes(materials: readonly PairTarget[], api: LookupApi, signal: AbortSignal) {
  const first = materials[0];
  if (!first || materials.length < 2 || !first.build.trim() || first.owner.endsWith("-guide")
    || new Set(materials.map(item => item.id)).size !== materials.length
    || materials.some(item => item.owner !== first.owner || item.build !== first.build || item.revision !== first.revision
      || item.type !== "material" || !ownsEntry(item.owner, item.id, item.type))) throw new Error();
  const groups = new Map<string, CraftingLink[]>();
  const edges = new Set<string>();
  const versions = new Set<string>();
  const pages = await Promise.all(materials.map(item => craftingPage(item, "outputs", api, signal)));
  if (signal.aborted || api.datasetId !== first.owner) throw new Error();
  if (materials.length > 2) checkMaterialIds(pages.flatMap(page => [...page.values()]));
  for (const page of pages) {
    for (const [recipe, link] of page) {
      if (edges.has(link.relation_id)) throw new Error();
      edges.add(link.relation_id);
      versions.add(link.game_version);
      const rows = groups.get(recipe) ?? [];
      rows.push(link);
      groups.set(recipe, rows);
    }
  }
  const matches: CraftingLink[][] = [];
  for (const rows of groups.values()) {
    const shared = rows.length === materials.length;
    if ((shared || materials.length > 2) && !sameRecipe(rows, materials.length > 2 ? first.build : undefined)) throw new Error();
    if (shared) matches.push(rows);
  }
  if (versions.size > 1 && (!matches.length || materials.length > 2)) throw new Error();
  return matches;
}

export async function recipeIngredients(
  material: PairTarget, matched: CraftingLink[], api: LookupApi, signal: AbortSignal,
) {
  const recipe = matched[0]!;
  const product = { owner: material.owner, build: material.build, id: recipe.product_entity_id };
  const inputs = await craftingPage(product, "inputs", api, signal).catch(error => {
    if (error instanceof IncompletePage || (error instanceof ApiClientError && ["network", "timeout"].includes(error.kind))) return;
    throw error;
  });
  if (!inputs) return;
  const rows = [...inputs.values()].filter(link => link.recipe_id === recipe.recipe_id);
  checkMaterialIds([...matched, ...rows]);
  if (new Set(rows.map(link => link.material_entity_id)).size !== rows.length
    || !sameRecipe([...matched, ...rows], material.build)) throw new Error();
  for (const link of matched) {
    const input = inputs.get(link.relation_id);
    if (!input || input.recipe_id !== recipe.recipe_id || input.material_entity_id !== link.material_entity_id
      || input.material_game_id !== link.material_game_id || input.quantity !== link.quantity) throw new Error();
  }
  return rows;
}

export async function compatibleWeapons(target: PairTarget, api: LookupApi, signal: AbortSignal) {
  const { owner, build, id } = target;
  const active = () => !signal.aborted && api.datasetId === owner;
  const observed = new Set<string>();
  let ashes: string[] | undefined;
  const weapons = await complete<SkillLinkItem>(async cursor => {
    if (!active() || !api.entryLinks) throw new Error();
    const d = await api.entryLinks(id, build, { kind: "ash_compatible", direction: "in", limit: 100, cursor }, signal);
    if (!active() || d.dataset_id !== owner || d.entity_id !== id || d.build_id !== build
      || d.kind !== "ash_compatible" || d.direction !== "in" || d.items.length > 100
      || (d.next_cursor != null && !d.next_cursor.trim())
      || d.availability !== (d.total ? "available" : "empty")) throw new Error();
    if (!cursor) ashes = d.ash_ids;
    else if (d.ash_ids?.length !== ashes?.length || d.ash_ids?.some(ash => !ashes?.includes(ash))) throw new Error();
    for (const item of d.items) {
      if (!ownsEntry(owner, item.id, item.entity_type) || !item.bindings.length
        || !["weapon", "shield"].includes(item.entity_type)) throw new Error();
      for (const v of item.bindings) {
        if (!v.edge_id?.trim() || v.skill_id !== id || v.slot_role !== "compatible_candidate" || v.replaceable !== true
          || v.source_kind !== "equipment_binding" || !v.ash_id?.startsWith("er:gem:") || !ownsEntry(owner, v.ash_id, "ash_of_war")
          || !(v.weapon_id.startsWith("er:weapon:") || (item.entity_type === "shield" && v.weapon_id.startsWith("er:shield:")))
          || !ownsEntry(owner, v.weapon_id, item.entity_type)) throw new Error();
        observed.add(v.ash_id);
      }
    }
    return { items: d.items, total: d.total, next: d.next_cursor };
  }, item => item.id);
  if (ashes && (observed.size !== ashes.length || ashes.some(id => !observed.has(id)))) throw new Error();
  return weapons;
}

export async function commonLinks(
  a: PairTarget, b: PairTarget, api: LookupApi, signal: AbortSignal, href: (id: string) => string,
): Promise<ReverseGroup> {
  const { owner, build, type } = a;
  if (!build || build !== b.build || a.revision !== b.revision || owner !== b.owner || owner.endsWith("-guide")
    || api.datasetId !== owner || a.id === b.id || type !== b.type || signal.aborted) throw new Error();
  const rows: ReverseRow[] = [];
  if (type === "material") {
    for (const matched of await sharedRecipes([a, b], api, signal)) {
      const x = matched[0]!, y = matched[1]!;
      rows.push({
        label: displayEntryNames(x.product_name_zh ?? "", x.product_name_en).primary + " × " + x.output_quantity,
        href: href(x.product_entity_id) + "?anchor=section-crafting",
        note: a.name + " × " + x.quantity + " + " + b.name + " × " + y.quantity,
      });
    }
    return { rows, title: t("共同配方", "Shared recipes") };
  }
  if (type !== "skill") throw new Error();
  const query = new URLSearchParams([
    ["anchor", "section-skill"], ["skill", a.id], ["skill", b.id], ["edition", build],
  ]);
  if (!skillPairRecord(query)) throw new Error();
  const [first, second] = await Promise.all([compatibleWeapons(a, api, signal), compatibleWeapons(b, api, signal)]);
  for (const [id, x] of first) {
    const y = second.get(id);
    if (x.entity_type !== "weapon" || y?.entity_type !== "weapon") continue;
    for (const left of x.bindings) {
      const right = y.bindings.find(v => v.weapon_id === left.weapon_id);
      if (!right) continue;
      if (left.edge_id === right.edge_id || left.ash_id === right.ash_id) throw new Error();
      rows.push({
        label: displayEntryNames(x.name, x.name_en).primary,
        href: href(left.weapon_id) + "?" + query,
        related: [left, right].map((binding, index) => ({
          label: t("战灰 · ", "Ash · ") + (index ? b : a).name, href: href(binding.ash_id!),
        })),
      });
      break;
    }
  }
  return { rows, title: t("两种战技均适用的武器", "Weapons compatible with either skill") };
}

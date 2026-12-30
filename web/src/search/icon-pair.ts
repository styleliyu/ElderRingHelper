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
const goods = /^er:goods:[1-9]\d{0,19}$/;

function sources(row: CraftingLink) {
  // Recipe arrows and bolts are Weapon records. Only the versioned recipe importer attests those edges.
  const ammo = row.product_entity_id.startsWith("er:weapon:");
  return row.source_refs.filter(s => s.source_id?.trim() && s.source_id === s.source_id.trim()
    && s.revision?.trim() && s.revision === s.revision.trim() && (s.kind == null || s.kind === "fact")
    && (s.game_version == null || s.game_version === row.game_version)
    && (!ammo || (s.source_id === "detail-recipes" && s.game_version === row.game_version
      && /^sha256:[a-f0-9]{64}$/.test(s.revision))));
}

function goodsId(id: string, game?: string | null) {
  return goods.test(id) && (game == null || game === "Goods:" + id.slice(9));
}

function productId({ product_entity_id: id, product_game_id: game }: CraftingLink) {
  return goodsId(id, game) || (/^er:weapon:[1-9]\d{0,19}$/.test(id) && game === "Weapon:" + id.slice(10));
}

// Keep evidence only for the duration of a lookup. Leave the caller's retry and navigation signal intact.
export async function readRelationGroup<T>(signal: AbortSignal, read: (active: AbortSignal) => Promise<T>) {
  if (signal.aborted) throw new Error();
  const group = new AbortController();
  const cancel = () => group.abort();
  signal.addEventListener("abort", cancel, { once: true });
  try {
    return await read(group.signal);
  } catch (error) {
    cancel();
    throw error;
  } finally {
    signal.removeEventListener("abort", cancel);
    evidence.delete(group.signal);
  }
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

function equipmentId(id: string, type: string, pair: boolean) {
  // The two-item reader accepts zero-based equipment IDs. Group reads require positive IDs.
  const parts = /^er:(weapon|shield):(0|[1-9]\d{0,19})$/.exec(id);
  return parts && (parts[1] === "weapon" || type === "shield") && (pair || parts[2] !== "0");
}

function sameInventory<T>(first?: T[], next?: T[]) {
  if (!first || !next) return first === next;
  const ids = new Set(next);
  return first.length === next.length && ids.size === next.length && first.every(id => ids.has(id));
}

function bind<T>(map: Map<string, T>, id: string, value: T) {
  if (map.has(id) && map.get(id) !== value) throw new Error();
  map.set(id, value);
}

export function checkSkillOwners(target: LookupTarget, kind: SkillLinkKind, row: SkillLinkItem,
  owners: Map<string, string>, skills: Map<string, string>) {
  const incoming = target.type === "skill" || target.type === "ash_of_war";
  bind(owners, row.id, row.id);
  for (const v of row.bindings) {
    bind(owners, incoming ? v.weapon_id : v.skill_id, row.id);
    // Default skills may be members of a grouped article. Compatible ashes identify an exact skill.
    if (kind === "built_in") continue;
    if (!v.ash_id || (target.type === "skill" && v.skill_id !== target.id)
      || (target.type === "ash_of_war" && v.ash_id !== target.id)) throw new Error();
    bind(skills, v.ash_id, v.skill_id);
  }
}

// A screenshot panel uses one signal for all its forward and reverse reads.
// A pair or multi-selection gets a fresh signal from readRelationGroup on every retry.
class SkillEvidence {
  readonly articles = new Map<string, string>();
  readonly owners = new Map<string, string>();
  readonly categories = new Map<string, number | null>();
  readonly skills = new Map<string, string>();
  readonly edges = new Map<string, string>();
  constructor(readonly owner: string, readonly build: string) {}
}
const evidence = new WeakMap<AbortSignal, SkillEvidence>();

function discardEvidence(this: AbortSignal) {
  evidence.delete(this);
}

export async function equipmentSkillLinks(
  api: LookupApi, target: PairTarget, kind: SkillLinkKind, signal: AbortSignal, current: () => boolean,
  weaponType?: number, pair = true,
) {
  const { owner, build, id, type } = target;
  const incoming = type === "skill", direction = incoming ? "in" : "out";
  const skill = /^er:skill:[1-9]\d{0,19}$/;
  const equipment = (key: string, role: string) => ["weapon", "shield"].includes(role) && equipmentId(key, role, pair);
  const active = () => !signal.aborted && api.datasetId === owner && current();
  if (!active() || !(incoming ? skill.test(id) : equipment(id, type))) throw new Error();
  let group = evidence.get(signal);
  if (!group) {
    group = new SkillEvidence(owner, build);
    evidence.set(signal, group);
    signal.addEventListener("abort", discardEvidence, { once: true });
  }
  if (group.owner !== owner || group.build !== build) throw new Error();
  const { articles, owners, categories, skills, edges } = group;
  const seen = new Set<string>(), observed = new Set<string>();
  let ashes: string[] | undefined, types: number[] | undefined;
  const items = await complete<SkillLinkItem>(async cursor => {
    if (!active() || !api.entryLinks || !ownsEntry(owner, id, type) || !build.trim()) throw new Error();
    const page = await api.entryLinks(id, build, { kind, direction, limit: 100, cursor, weaponType }, signal);
    if (!active() || page.dataset_id !== owner || page.entity_id !== id || page.build_id !== build
      || page.kind !== kind || page.direction !== direction || page.items.length > 100
      || (page.next_cursor != null && !page.next_cursor.trim())
      || page.availability !== (page.total ? "available" : "empty")) throw new Error();
    // These inventories describe the entire lookup, not just the current page.
    if (!cursor) { ashes = page.ash_ids; types = page.weapon_types; }
    if (!sameInventory(ashes, page.ash_ids) || !sameInventory(types, page.weapon_types)) throw new Error();
    for (const row of page.items) {
      if (!row.name.trim() || !row.bindings.length || (incoming ? !equipment(row.id, row.entity_type)
        : row.entity_type !== "skill" || !skill.test(row.id))) throw new Error();
      // A member can differ from its article, but cannot also belong to another article on a later page.
      checkSkillOwners(target, kind, row, owners, skills);
      bind(articles, row.id, JSON.stringify([row.entity_type, row.name, row.name_en]));
      for (const v of row.bindings) {
        if (!v.edge_id.trim() || seen.has(v.edge_id) || v.source_kind !== "equipment_binding"
          || !equipmentId(v.weapon_id, incoming ? row.entity_type : type, pair) || !skill.test(v.skill_id)
          || (weaponType !== undefined && v.weapon_type !== weaponType)
          || (row.weapon_type !== null && row.weapon_type !== v.weapon_type)) throw new Error();
        seen.add(v.edge_id);
        bind(edges, v.edge_id, JSON.stringify([
          v.weapon_id, v.skill_id, v.ash_id, v.slot_role, v.replaceable, v.replacement_basis,
        ]));
        bind(categories, v.weapon_id, v.weapon_type);
        if (kind === "built_in") {
          if (v.slot_role !== "default_active" || v.ash_id !== null) throw new Error();
        } else {
          if (v.slot_role !== "compatible_candidate" || v.replaceable !== true
            || v.replacement_basis !== "slot" || !v.ash_id || !/^er:gem:[1-9]\d{0,19}$/.test(v.ash_id)) throw new Error();
          observed.add(v.ash_id);
        }
      }
    }
    return { items: page.items, total: page.total, next: page.next_cursor };
  }, row => row.id);
  if (!active() || (incoming && ashes && (observed.size !== ashes.length || ashes.some(id => !observed.has(id))))) throw new Error();
  return items;
}

export function compatibleWeapons(target: PairTarget, api: LookupApi, signal: AbortSignal, pair = true) {
  return equipmentSkillLinks(api, target, "ash_compatible", signal, () => true, undefined, pair);
}

function craftingPage(
  target: Pick<PairTarget, "owner" | "build" | "id">, direction: "inputs" | "outputs", api: LookupApi, signal: AbortSignal,
  versions?: Set<string>,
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
    if (d.game_version != null) versions?.add(d.game_version);
    for (const row of d.links) {
      if (!row.recipe_id?.trim() || row.recipe_id !== row.recipe_id.trim() || !row.relation_id?.trim() || row.direction !== direction
        || row.relation_type !== "crafts_into" || row.source_entity_id !== row.material_entity_id
        || row.target_entity_id !== row.product_entity_id || row.product_entity_id === row.material_entity_id
        || (direction === "inputs" ? row.product_entity_id : row.material_entity_id) !== id
        || !productId(row) || !goodsId(row.material_entity_id, row.material_game_id)
        || !row.game_version?.trim() || (d.game_version != null && d.game_version !== row.game_version)
        || ![row.quantity, row.output_quantity].every(n => Number.isSafeInteger(n) && n > 0)
        || !sources(row).length) throw new Error();
    }
    return { items: d.links, total: d.total_links, next: d.next_cursor };
  }, row => direction === "outputs" ? row.recipe_id : row.relation_id);
}

function unlockFlag(row: CraftingLink) {
  return "unlock_event_flag" in row ? row.unlock_event_flag : null;
}

function sameRecipe(rows: CraftingLink[], build: string) {
  const first = rows[0];
  if (!first || rows.some(row => row.recipe_id !== first.recipe_id || row.product_entity_id !== first.product_entity_id
    || row.product_name_zh !== first.product_name_zh || row.product_name_en !== first.product_name_en
    || row.game_version !== first.game_version || row.output_quantity !== first.output_quantity
    || row.unlock_status !== first.unlock_status || row.unlock_entity_id !== first.unlock_entity_id
    || unlockFlag(row) !== unlockFlag(first) || row.product_game_id !== first.product_game_id)) return false;
  // A shared source must cover every ingredient. Pairwise overlaps need not share one revision.
  return sources(first).some(source => !/^(build|release):/.test(source.source_id)
    && source.revision !== "unversioned" && source.revision !== build
    && rows.every(row => sources(row).some(s => s.source_id === source.source_id && s.revision === source.revision)));
}

export async function sharedRecipes(materials: readonly PairTarget[], api: LookupApi, signal: AbortSignal) {
  const first = materials[0];
  if (!first || materials.length < 2 || !first.build.trim() || first.owner.endsWith("-guide")
    || new Set(materials.map(item => item.id)).size !== materials.length
    || materials.some(item => item.owner !== first.owner || item.build !== first.build || item.revision !== first.revision
      || item.type !== "material" || !goods.test(item.id))) throw new Error();
  const groups = new Map<string, CraftingLink[]>();
  const edges = new Set<string>();
  const versions = new Set<string>();
  const pages = await readRelationGroup(signal, active =>
    Promise.all(materials.map(item => craftingPage(item, "outputs", api, active, versions))));
  if (signal.aborted || api.datasetId !== first.owner) throw new Error();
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
    if ((shared || materials.length > 2) && !sameRecipe(rows, first.build)) throw new Error();
    if (shared) matches.push(rows);
  }
  if (versions.size > 1) throw new Error();
  return matches;
}

export async function recipeIngredients(
  material: PairTarget, matched: CraftingLink[], api: LookupApi, signal: AbortSignal,
) {
  const recipe = matched[0]!;
  const product = { owner: material.owner, build: material.build, id: recipe.product_entity_id };
  const inputs = await craftingPage(product, "inputs", api, signal).catch(error => {
    if (signal.aborted || api.datasetId !== material.owner) throw error;
    if (error instanceof IncompletePage || (error instanceof ApiClientError && ["network", "timeout"].includes(error.kind))) return;
    throw error;
  });
  if (!inputs) return;
  const rows = [...inputs.values()].filter(link => link.recipe_id === recipe.recipe_id);
  if (new Set(rows.map(link => link.material_entity_id)).size !== rows.length
    || !sameRecipe([...matched, ...rows], material.build)) throw new Error();
  for (const link of matched) {
    const input = inputs.get(link.relation_id);
    if (!input || input.recipe_id !== recipe.recipe_id || input.material_entity_id !== link.material_entity_id
      || input.material_name_zh !== link.material_name_zh || input.material_name_en !== link.material_name_en
      || input.material_game_id !== link.material_game_id || input.quantity !== link.quantity) throw new Error();
  }
  return rows;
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
  return sharedWeapons([a, b], api, signal, href);
}

interface Member {
  article: SkillLinkItem;
  ashes: Map<string, string>;
}

export async function sharedWeapons(
  targets: PairTarget[], api: LookupApi, signal: AbortSignal, href: (id: string) => string,
): Promise<ReverseGroup> {
  const pair = targets.length === 2;
  const query = new URLSearchParams({ anchor: "section-skill" });
  if (pair) {
    for (const target of targets) query.append("skill", target.id);
    query.set("edition", targets[0]!.build);
    if (!skillPairRecord(query)) throw new Error();
  }
  const lists = await readRelationGroup(signal, active =>
    Promise.all(targets.map(target => compatibleWeapons(target, api, active, pair))));
  if (signal.aborted || api.datasetId !== targets[0]!.owner) throw new Error();
  const members = new Map<string, Member>();
  for (const list of lists) {
    for (const row of list.values()) {
      for (const { weapon_id, skill_id, ash_id } of row.bindings) {
        if (!ash_id) throw new Error();
        const member = members.get(weapon_id) ?? { article: row, ashes: new Map<string, string>() };
        if (!member.ashes.has(skill_id)) member.ashes.set(skill_id, ash_id);
        members.set(weapon_id, member);
      }
    }
  }

  // A shared article alone does not prove that one configuration accepts every skill.
  const rows = new Map<string, ReverseRow>();
  for (const [id, { article, ashes }] of members) {
    if (article.entity_type !== "weapon" || ashes.size !== targets.length) continue;
    if (rows.has(article.id) && (pair || id !== article.id)) continue;
    rows.set(article.id, {
      label: displayEntryNames(article.name, article.name_en).primary,
      href: href(id) + "?" + query,
      note: !pair && id !== article.id ? t("仅核实了其中一项配置。", "One configuration verified.") : undefined,
      related: targets.map(item => ({ label: t("战灰 · ", "Ash · ") + item.name, href: href(ashes.get(item.id)!) })),
    });
  }
  const title = pair ? t("两种战技均适用的武器", "Weapons compatible with either skill")
    : t(`${targets.length} 种战技均可选装的武器`, `Weapons compatible with all ${targets.length} skills`);
  return { title, rows: [...rows.values()] };
}

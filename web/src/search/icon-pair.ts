import type { CraftingLink, CraftingResponse, SkillLinkItem } from "../api/types";
import { displayEntryNames, t } from "../i18n";
import type { LookupApi, LookupTarget } from "./icon-lookup";
import { ownsEntry } from "./multi-icon-source";
import type { ReverseGroup, ReverseRow } from "./reverse-links";

export type PairTarget = LookupTarget & { build: string; revision?: string | null };
type Page<T> = { items: T[]; total: number; next?: string | null };

function sources(row: CraftingLink) {
  return row.source_refs.filter(s => s.source_id && s.revision && s.kind !== "opinion"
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
  throw new Error();
}

export async function commonLinks(
  a: PairTarget, b: PairTarget, api: LookupApi, signal: AbortSignal, href: (id: string) => string,
): Promise<ReverseGroup> {
  const { owner, build, type } = a;
  if (!build || build !== b.build || a.revision !== b.revision || owner !== b.owner || owner.endsWith("-guide")
    || api.datasetId !== owner || a.id === b.id || type !== b.type || signal.aborted) throw new Error();
  const valid = (data: { entity_id: string; build_id: string }, id: string) => !signal.aborted
    && api.datasetId === owner && data.entity_id === id && data.build_id === build;
  const rows: ReverseRow[] = [];
  if (type === "material") {
    const outputs = (id: string) => complete<CraftingLink>(async cursor => {
      const query = new URLSearchParams({ direction: "outputs", limit: "200" });
      if (cursor) query.set("cursor", cursor);
      const d = await api.crafting!<CraftingResponse>(id, query, signal);
      if (!valid(d, id) || d.schema_version !== "crafting-links-v1" || d.profile !== "local-full"
        || d.direction !== "outputs" || d.is_truncated !== !!d.next_cursor
        || (d.total_links ? d.status !== "ok" || d.relationship_state !== "available"
          : d.status !== "empty" || d.relationship_state !== "empty")) throw new Error();
      for (const row of d.links) {
        if (!row.relation_id || row.direction !== "outputs" || row.relation_type !== "crafts_into"
          || row.material_entity_id !== id || row.source_entity_id !== id || row.target_entity_id !== row.product_entity_id
          || !ownsEntry(owner, row.product_entity_id, "item") || row.product_entity_id === id || !row.game_version
          || ![row.quantity, row.output_quantity].every(n => Number.isSafeInteger(n) && n > 0)
          || !sources(row).length) throw new Error();
      }
      return { items: d.links, total: d.total_links, next: d.next_cursor };
    }, row => row.recipe_id);
    const [first, second] = await Promise.all([outputs(a.id), outputs(b.id)]);
    for (const [recipe, x] of first) {
      const y = second.get(recipe);
      if (!y) continue;
      if (x.product_entity_id !== y.product_entity_id || x.relation_id === y.relation_id
        || x.game_version !== y.game_version || x.output_quantity !== y.output_quantity
        || x.unlock_status !== y.unlock_status || x.unlock_entity_id !== y.unlock_entity_id
        || !sources(x).some(s => sources(y).some(r => r.source_id === s.source_id && r.revision === s.revision))) {
        throw new Error();
      }
      rows.push({
        label: displayEntryNames(x.product_name_zh ?? "", x.product_name_en).primary + " × " + x.output_quantity,
        href: href(x.product_entity_id) + "?anchor=section-crafting",
        note: a.name + " × " + x.quantity + " + " + b.name + " × " + y.quantity,
      });
    }
    return { rows, title: t("共同配方", "Shared recipes") };
  }
  if (type !== "skill") throw new Error();
  const weapons = (id: string) => complete<SkillLinkItem>(async cursor => {
    const d = await api.entryLinks!(id, build, { kind: "ash_compatible", direction: "in", limit: 100, cursor }, signal);
    if (!valid(d, id) || d.dataset_id !== owner || d.kind !== "ash_compatible" || d.direction !== "in"
      || d.availability !== (d.total ? "available" : "empty")) throw new Error();
    for (const item of d.items) {
      if (!ownsEntry(owner, item.id, item.entity_type) || !item.bindings.length || item.bindings.some(v =>
        !v.edge_id || v.skill_id !== id || v.slot_role !== "compatible_candidate" || !v.replaceable
        || v.source_kind !== "equipment_binding" || !v.ash_id?.startsWith("er:gem:") || !ownsEntry(owner, v.ash_id, "ash_of_war")
        || !v.weapon_id.startsWith("er:weapon:") || !ownsEntry(owner, v.weapon_id, "weapon"))) throw new Error();
    }
    return { items: d.items, total: d.total, next: d.next_cursor };
  }, item => item.id);
  const [first, second] = await Promise.all([weapons(a.id), weapons(b.id)]);
  for (const [id, x] of first) {
    const y = second.get(id);
    if (x.entity_type !== "weapon" || y?.entity_type !== "weapon") continue;
    for (const left of x.bindings) {
      const right = y.bindings.find(v => v.weapon_id === left.weapon_id);
      if (!right) continue;
      if (left.edge_id === right.edge_id || left.ash_id === right.ash_id) throw new Error();
      rows.push({
        label: displayEntryNames(x.name, x.name_en).primary,
        href: href(left.weapon_id) + "?anchor=section-skill-links",
        related: [left, right].map((binding, index) => ({
          label: t("战灰 · ", "Ash · ") + (index ? b : a).name, href: href(binding.ash_id!),
        })),
      });
      break;
    }
  }
  return { rows, title: t("两种战技均适用的武器", "Weapons compatible with either skill") };
}

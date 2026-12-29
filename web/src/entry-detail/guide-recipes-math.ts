import type { EntryIdentity, GuideLink } from "../api/types";

const GOODS = new Set(["item", "consumable", "material"]);

export function supportsRecipeLink(entry: EntryIdentity, link: GuideLink, dataset: string): boolean {
  const prefix = `er:${entry.entity_type}:${dataset}-`;
  if (typeof entry.entity_id !== "string" || !entry.entity_id.startsWith(prefix)
    || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(entry.entity_id.slice(prefix.length))) return false;
  const [output, other] = link.direction === "outgoing" ? [entry, link] : [link, entry];
  if (!GOODS.has(output.entity_type)) return false;
  if (link.kind === "recipe_unlock") return other.entity_type === "item" && link.recipe == null;
  return link.kind === "crafting_ingredient" && GOODS.has(other.entity_type) && link.evidence_id === output.entity_id;
}

interface Ingredient {
  link: GuideLink;
  input: number;
  output: number;
  position: number;
  count: number;
}

export type RecipeRows = Ingredient[];

function positive(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function materialTerms(quote: string, name: string, output: number) {
  const header = name + " ×" + output + " ← ";
  if (!quote.startsWith(header)) return [];
  return quote.slice(header.length).split(" + ").map(term => {
    const match = /^(.+) ×([1-9]\d*)$/.exec(term);
    if (!match || match[1]!.includes(" ×") || match[1]!.includes(" ← ")) return null;
    return { name: match[1]!, amount: Number(match[2]) };
  });
}

// The two citations identify the same ordered list. Quantities come only from the structured edge.
export function ingredient(entry: EntryIdentity, link: GuideLink): Ingredient | null {
  if (link.kind !== "crafting_ingredient" || !link.recipe) return null;
  const { output_quantity: output, ingredient_quantity: input } = link.recipe;
  if (!positive(output) || !positive(input) || link.qualifier_zh !== "×" + input || link.qualifier_en !== "×" + input) return null;
  const [product, material] = link.direction === "outgoing" ? [entry, link] : [link, entry];
  if (!product.name_zh || !product.name_en || !material.name_zh || !material.name_en) return null;
  const zh = materialTerms(link.evidence_zh, product.name_zh, output);
  const en = materialTerms(link.evidence_en, product.name_en, output);
  if (zh.length !== en.length) return null;
  const seen = new Set<string>();
  let position = -1;
  for (let index = 0; index < zh.length; index++) {
    const z = zh[index], e = en[index];
    if (!z || !e || !positive(z.amount) || z.amount !== e.amount) return null;
    const key = JSON.stringify([z.name, e.name]);
    if (seen.has(key)) return null;
    seen.add(key);
    if (z.name === material.name_zh && e.name === material.name_en && z.amount === input) position = index;
  }
  if (position < 0) return null;
  return { link, input, output, position, count: zh.length };
}

export function fixedRecipe(entry: EntryIdentity, edges: GuideLink[]): Ingredient[] | null {
  const first = edges[0];
  if (!first || new Set(edges.map(edge => edge.entity_id)).size !== edges.length) return null;
  const rows: Ingredient[] = [];
  for (const edge of edges) {
    if (edge.direction !== "outgoing" || edge.evidence_zh !== first.evidence_zh || edge.evidence_en !== first.evidence_en) return null;
    const row = ingredient(entry, edge);
    if (!row || row.count !== edges.length) return null;
    rows.push(row);
  }
  rows.sort((a, b) => a.position - b.position);
  return rows.every((row, index) => row.position === index) ? rows : null;
}

export function batchTotals(rows: readonly Pick<Ingredient, "input" | "output">[], target: string) {
  const wanted = Number(target);
  if (!rows.length || !/^\d+$/.test(target) || !positive(wanted)) return null;
  const output = rows[0]!.output;
  if (!positive(output) || rows.some(row => row.output !== output || !positive(row.input))) return null;
  const batches = Math.floor((wanted - 1) / output) + 1;
  const produced = output * batches;
  const required = rows.map(row => row.input * batches);
  if (!positive(produced) || !required.every(positive)) return null;
  return { batches, produced, surplus: produced - wanted, required };
}

export function stockQuantity(owned: string): number | null {
  if (!owned) return 0;
  const amount = Number(owned);
  return /^\d+$/.test(owned) && Number.isSafeInteger(amount) ? amount : null;
}

export function stillNeeded(required: number, owned: string): number | null {
  const amount = stockQuantity(owned);
  return amount === null ? null : Math.max(0, required - amount);
}

import { ApiClient } from "../api/client";
import { originalGameSource } from "../api/local-crafting";
import type { EntryDetailResponse } from "../api/types";
import { displayEntryNames, localizedName, t } from "../i18n";
import type { LookupApi } from "./icon-lookup";
import { recipeIngredients, sharedRecipes, sharedWeapons, type PairTarget } from "./icon-pair";
import type { ReverseGroup, ReverseLink, ReverseRow } from "./reverse-links";

type Href = (id: string) => string;
type Target = PairTarget & { crop?: string };

function localReader(api: LookupApi, owner: string) {
  if (import.meta.env.VITE_API_MODE === "fixture" || !["eldenring", "convergence", "the-hollow-throne"].includes(owner)
    || !(api instanceof ApiClient) || api.datasetId !== owner) return;
  return api.localReader();
}

export function canReadShared(api: LookupApi, owner: string) {
  return !!localReader(api, owner);
}

export async function checkRelationLibrary(api: ApiClient, first: Target, signal: AbortSignal) {
  const { owner, build } = first;
  if (signal.aborted || api.datasetId !== owner || !build.trim()) throw new Error();
  const [registry, state] = await Promise.all([api.datasets(signal), api.diagnostics(signal)]);
  const [book, duplicate] = registry.datasets.filter(item => item.id === owner);
  if (signal.aborted || api.datasetId !== owner || registry.default !== "eldenring" || duplicate
    || book?.available !== true || book.api_prefix !== (owner === "eldenring" ? "" : "/datasets/" + owner)
    || (owner === "eldenring" && !originalGameSource(book)) || (book.release && book.release.dataset !== owner)
    || book.capabilities?.detail !== true || book.capabilities.entry_links !== true
    || book.capabilities.catalog_names_only || (first.crop !== undefined && book.capabilities.icon_search === false)
    || state.status !== "ready" || state.profile !== "local-full"
    || state.capabilities?.detail !== true || state.detail?.status !== "ready" || state.detail.build_id !== build) throw new Error();
  if (first.type === "material" && (state.detail.crafting_ready !== true
    || ![state.detail.recipes, state.detail.recipe_ingredients].every(n =>
      typeof n === "number" && Number.isSafeInteger(n) && n > 0))) throw new Error();
}

export function verifyRelationTarget(target: Target, detail: EntryDetailResponse) {
  const { owner, id, type, build, revision } = target;
  if (detail.schema_version !== "entry-detail-v1" || detail.status !== "found" || detail.profile !== "local-full"
    || ("dataset_id" in detail && detail.dataset_id !== owner) || detail.build_id !== build || detail.mod_item
    || typeof detail.data_version !== "string" || !detail.data_version.trim()
    || (revision !== undefined && revision !== detail.data_version)
    || detail.entry?.entity_id !== id || detail.entry.entity_type !== type
    || !["available", "partial"].includes(detail.entry.availability)
    || (type === "material" && !detail.links?.crafting)) throw new Error();
  const name = displayEntryNames(detail.entry.name_zh ?? "", detail.entry.name_en).primary;
  // A crop records the displayed article name, while a text pick may start from an alias.
  if (target.crop !== undefined && (!target.crop.trim() || name !== target.name
    || !(detail.entry.name_zh?.trim() || detail.entry.name_en?.trim()))) throw new Error();
  return {
    ...target, name, revision: detail.data_version,
    complete: detail.entry.availability === "available" && name === target.name,
  };
}

async function recipes(targets: Target[], api: LookupApi, signal: AbortSignal, href: Href) {
  const names = new Map(targets.map(item => [item.id, item.name]));
  const rows: ReverseRow[] = [];
  for (const matched of await sharedRecipes(targets, api, signal)) {
    const recipe = matched[0]!;
    const inputs = await recipeIngredients(targets[0]!, matched, api, signal);
    const name = localizedName(recipe.product_name_zh, recipe.product_name_en, "成品", "Product");
    const quantities = matched.map(link => names.get(link.material_entity_id) + " × " + link.quantity);
    const extra = inputs?.filter(link => !names.has(link.material_entity_id));
    const other = extra?.map(link => localizedName(link.material_name_zh, link.material_name_en, "名称待核", "Unknown ingredient")
      + " × " + link.quantity);
    const note = !other ? t("完整用料暂未核实，其他材料请查看成品。", "Check the product for other ingredients.")
      : other.length ? t("另需 ", "Also needed per batch (not selected) · ") + other.join(" + ")
        : t("已选到配方列出的全部材料种类。", "All listed ingredient types are selected.");
    rows.push({
      label: t(`每批制得 ${name} × ${recipe.output_quantity}`, `Makes ${name} × ${recipe.output_quantity} per batch`),
      href: href(recipe.product_entity_id) + "?anchor=section-crafting&crafting_direction=inputs",
      note: t("每批用量 · ", "Per batch · ") + quantities.join(" + ") + t("。", ". ") + note,
    });
  }
  return { title: t("共同配方", "Shared recipes"), rows };
}

export function separateSharedAshes(group: ReverseGroup): ReverseLink[] {
  const links = group.rows[0]?.related;
  if (!links?.length || group.rows.some(row => row.related?.length !== links.length
    || row.related.some((link, i) => link.href !== links[i]!.href || link.label !== links[i]!.label))) return [];
  group.rows = group.rows.map(({ related, ...row }) => row);
  return links;
}

export async function sharedRelations(
  targets: readonly Target[], source: LookupApi, signal: AbortSignal, href: Href,
  known?: readonly EntryDetailResponse[],
): Promise<ReverseGroup> {
  const first = targets[0];
  const entryId = first?.type === "material" ? /^er:goods:[1-9]\d{0,19}$/ : /^er:skill:[1-9]\d{0,19}$/;
  if (!first || targets.length < 3 || signal.aborted || !first.build.trim()
    || (!first.crop && targets.length > 6)
    || (known && known.length !== targets.length) || !["material", "skill"].includes(first.type)
    || new Set(targets.map(item => item.id)).size !== targets.length
    || targets.some(item => item.owner !== first.owner || item.build !== first.build || item.type !== first.type
      || item.revision !== first.revision || !!item.crop !== !!first.crop || !entryId.test(item.id))) throw new Error();
  const api = localReader(source, first.owner);
  if (!api) throw new Error();
  const check = async () => {
    if (signal.aborted || source.datasetId !== first.owner) throw new Error();
    await checkRelationLibrary(api, first, signal);
    if (signal.aborted || source.datasetId !== first.owner) throw new Error();
  };
  await check();
  const details = known ?? await Promise.all(targets.map(item =>
    api.entryDetail<EntryDetailResponse>(item.id, new URLSearchParams(), signal)));
  const entries = targets.map((target, i) => verifyRelationTarget(target, details[i]!));
  if (signal.aborted || source.datasetId !== first.owner || new Set(entries.map(item => item.revision)).size !== 1) throw new Error();
  const labeled = entries.map((item, i) => entries.some(other => other !== item && item.name === other.name)
    ? { ...item, name: item.name + "（" + (item.crop || t(`第 ${i + 1} 项`, `Pick ${i + 1}`)) + "）" } : item);
  const read = first.type === "material" ? recipes : sharedWeapons;
  // localReader pins its own dataset. Stop pagination when the originating view switches libraries.
  const group = await read(labeled, {
    get datasetId() { return source.datasetId; },
    entryLinks: api.entryLinks.bind(api), crafting: api.crafting.bind(api),
  }, signal, href);
  if (!group.rows.length && entries.some(item => !item.complete)) throw new Error();
  await check();
  return group;
}

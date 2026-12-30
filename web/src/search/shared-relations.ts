import { ApiClient } from "../api/client";
import { checkCraftingLibrary, originalGameSource } from "../api/local-crafting";
import type { EntryDetailResponse, SkillLinkItem } from "../api/types";
import { displayEntryNames, localizedName, t } from "../i18n";
import type { LookupApi } from "./icon-lookup";
import { compatibleWeapons, recipeIngredients, sharedRecipes, type PairTarget } from "./icon-pair";
import type { ReverseGroup, ReverseLink, ReverseRow } from "./reverse-links";

type Href = (id: string) => string;
type Target = PairTarget & { crop?: string };

export function sharedReader(api: LookupApi, owner: string) {
  if (import.meta.env.VITE_API_MODE === "fixture" || !["eldenring", "convergence", "the-hollow-throne"].includes(owner)
    || !(api instanceof ApiClient) || api.datasetId !== owner) return;
  return api.localReader();
}

export function canReadShared(api: LookupApi, owner: string) {
  return !!sharedReader(api, owner);
}

export async function checkRelationLibrary(api: ApiClient, first: Target, signal: AbortSignal) {
  if (first.type === "material") return checkCraftingLibrary(api, first, signal);
  const { owner, build } = first;
  const [registry, state] = await Promise.all([api.datasets(signal), api.diagnostics(signal)]);
  const [book, duplicate] = registry.datasets.filter(item => item.id === owner);
  if (signal.aborted || api.datasetId !== owner || registry.default !== "eldenring" || duplicate
    || book?.available !== true || book.api_prefix !== (owner === "eldenring" ? "" : "/datasets/" + owner)
    || (owner === "eldenring" && !originalGameSource(book)) || (book.release && book.release.dataset !== owner)
    || book.capabilities?.detail !== true || book.capabilities.entry_links !== true
    || book.capabilities.catalog_names_only || (first.crop != null && book.capabilities.icon_search === false)
    || state.status !== "ready" || state.profile !== "local-full"
    || state.capabilities?.detail !== true || state.detail?.status !== "ready" || state.detail.build_id !== build) throw new Error();
}

export function verifiedRelationEntry(target: Target, detail: EntryDetailResponse) {
  const { owner, id, type, build, revision } = target;
  if (detail.schema_version !== "entry-detail-v1" || detail.status !== "found" || detail.profile !== "local-full"
    || ("dataset_id" in detail && detail.dataset_id !== owner) || detail.build_id !== build || detail.mod_item
    || !detail.data_version?.trim() || (revision !== undefined && revision !== detail.data_version)
    || detail.entry?.entity_id !== id || detail.entry.entity_type !== type
    || !["available", "partial"].includes(detail.entry.availability)
    || (type === "material" && !detail.links?.crafting)) throw new Error();
  const name = displayEntryNames(detail.entry.name_zh ?? "", detail.entry.name_en).primary;
  return {
    ...target, name, revision: detail.data_version,
    complete: detail.entry.availability === "available" && name === target.name,
  };
}

async function recipes(targets: Target[], api: ApiClient, signal: AbortSignal, href: Href) {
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
      : other.length ? t("另需 ", "Also needed · ") + other.join(" + ")
        : t("材料种类已齐。", "All ingredient types selected.");
    rows.push({
      label: t(`每批制得 ${name} × ${recipe.output_quantity}`, `Makes ${name} × ${recipe.output_quantity} per batch`),
      href: href(recipe.product_entity_id) + "?anchor=section-crafting&crafting_direction=inputs",
      note: quantities.join(" + ") + t("。", ". ") + note,
    });
  }
  return { title: t("共同配方", "Shared recipes"), rows };
}

interface Member {
  article: SkillLinkItem;
  category: number | null;
  ashes: Map<string, string>;
}

function equipmentId(id: string, type: string) {
  return /^er:weapon:[1-9]\d{0,19}$/.test(id) || (type === "shield" && /^er:shield:[1-9]\d{0,19}$/.test(id));
}

async function weapons(targets: Target[], api: ApiClient, signal: AbortSignal, href: Href) {
  const lists = await Promise.all(targets.map(target => compatibleWeapons(target, api, signal)));
  const members = new Map<string, Member>();
  const articles = new Map<string, SkillLinkItem>();
  const skills = new Map<string, string>();
  const edges = new Set<string>();
  for (const list of lists) {
    for (const row of list.values()) {
      const prior = articles.get(row.id);
      if ((prior && (prior.entity_type !== row.entity_type || prior.name !== row.name || prior.name_en !== row.name_en))
        || !row.name.trim() || !equipmentId(row.id, row.entity_type)) throw new Error();
      articles.set(row.id, row);
      for (const binding of row.bindings) {
        const { edge_id, weapon_id, skill_id, ash_id, weapon_type } = binding;
        if (edges.has(edge_id) || !equipmentId(weapon_id, row.entity_type) || binding.replacement_basis !== "slot"
          || !ash_id || !/^er:gem:[1-9]\d{0,19}$/.test(ash_id)
          || (skills.has(ash_id) && skills.get(ash_id) !== skill_id)) throw new Error();
        edges.add(edge_id);
        skills.set(ash_id, skill_id);
        const member = members.get(weapon_id) ?? { article: row, category: weapon_type, ashes: new Map<string, string>() };
        if (member.article.id !== row.id || member.category !== weapon_type) throw new Error();
        if (!member.ashes.has(skill_id)) member.ashes.set(skill_id, ash_id);
        members.set(weapon_id, member);
      }
    }
  }

  // A shared article alone does not prove that one configuration accepts every skill.
  const rows = new Map<string, ReverseRow>();
  for (const [id, { article, ashes }] of members) {
    if (articles.has(id) && id !== article.id) throw new Error();
    if (article.entity_type !== "weapon" || ashes.size !== targets.length) continue;
    if (rows.has(article.id) && id !== article.id) continue;
    rows.set(article.id, {
      label: displayEntryNames(article.name, article.name_en).primary,
      href: href(id) + "?anchor=section-skill",
      note: id !== article.id ? t("仅核实了其中一项配置。", "One configuration verified.") : undefined,
      related: targets.map(item => ({ label: t("战灰 · ", "Ash · ") + item.name, href: href(ashes.get(item.id)!) })),
    });
  }
  const title = t(`${targets.length} 种战技均可选装的武器`, `Weapons compatible with all ${targets.length} skills`);
  return { title, rows: [...rows.values()] };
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
    || (known && known.length !== targets.length) || !["material", "skill"].includes(first.type)
    || new Set(targets.map(item => item.id)).size !== targets.length
    || targets.some(item => item.owner !== first.owner || item.build !== first.build || item.type !== first.type
      || item.revision !== first.revision || !entryId.test(item.id))) throw new Error();
  const api = sharedReader(source, first.owner);
  if (!api) throw new Error();
  const check = async () => {
    await checkRelationLibrary(api, first, signal);
    if (signal.aborted || source.datasetId !== first.owner) throw new Error();
  };
  await check();
  const details = known ?? await Promise.all(targets.map(item =>
    api.entryDetail<EntryDetailResponse>(item.id, new URLSearchParams(), signal)));
  const entries = targets.map((target, i) => verifiedRelationEntry(target, details[i]!));
  if (signal.aborted || source.datasetId !== first.owner || new Set(entries.map(item => item.revision)).size !== 1) throw new Error();
  const labeled = entries.map((item, i) => entries.some(other => other !== item && item.name === other.name)
    ? { ...item, name: item.name + "（" + (item.crop || t(`第 ${i + 1} 项`, `Pick ${i + 1}`)) + "）" } : item);
  const read = first.type === "material" ? recipes : weapons;
  const group = await read(labeled, api, signal, href);
  if (!group.rows.length && entries.some(item => !item.complete)) throw new Error();
  await check();
  return group;
}

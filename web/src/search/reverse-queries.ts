import type { CraftingResponse, RewardStep } from "../api/types";
import type { QuestItemMention, QuestPlaceStep } from "../api/quest-places";
import { graceForPlace } from "../api/grace-lookup";
import { acquisitionHash } from "../router";
import { acquisitionLocationLabel, formatRegionAndLocation } from "../entry-detail/acquisition-view";
import { questStageAnchor } from "../entry-detail/quest-text";
import { configLabel, weaponHref } from "../entry-detail/mechanic-configuration";
import { displayEntryNames, localizedName, t } from "../i18n";
import { ownsEntry } from "./multi-icon-source";
import type { ReverseContext, ReverseGroup, ReverseRow } from "./reverse-links";
import { briefClue, methodLabel } from "./reverse-sources";

function sameEdition(ctx: ReverseContext, data: { dataset_id: string; build_id: string; entity_id?: string }) {
  if (!ctx.current() || data.dataset_id !== ctx.book.id || data.build_id !== ctx.detail.build_id
    || ("entity_id" in data && data.entity_id !== ctx.detail.entry.entity_id)) throw new Error();
}

export async function readMap(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { api, detail, book, signal, href, page } = ctx;
  const { entity_id: id, entity_type: type } = detail.entry;
  const place = type === "location";
  const query = new URLSearchParams({ [place ? "place_id" : "entity_id"]: id });
  const all = { label: t("在地图中查看全部", "See all on the map"), href: page("#/map?" + query) };
  if (place) query.set("group_by", "article");
  query.set("limit", "4");
  const data = await api.mapPage!("routes", query, signal);
  sameEdition(ctx, data);
  if (data.availability !== "available") return [];
  const rows = data.items.map((row): ReverseRow => {
    if (!ownsEntry(book.id, row.entity_id, row.entity_type) || (place ? row.place_id !== id
      : ![row.entity_id, row.member_id].includes(id))) throw new Error();
    const method = row.source_kind === "place_link" ? t("地点关联", "Place reference") : methodLabel(row.method);
    const conditions = row.has_conditions ? t("有获取条件", "Requirements apply") : "";
    const map = page("#/map?" + new URLSearchParams({ route_id: row.route_id }));
    const related = [{ label: t("地图线索", "Map clue"), href: map }];
    if (place) return {
      label: displayEntryNames(row.name, row.name_en).primary,
      href: row.acquisition_id && row.member_id ? page(acquisitionHash(row.member_id, row.acquisition_id, data.build_id)) : href(row.entity_id),
      note: [method, conditions].filter(Boolean).join(" · "), related,
    };
    const location = acquisitionLocationLabel(row);
    const region = localizedName(row.region_zh, row.region, "", "");
    const status = row.region_status === "derived" ? t("地区推定", "Inferred region")
      : row.region_status === "unconfirmed" ? t("地区待核实", "Unconfirmed region") : "";
    const label = formatRegionAndLocation(region, location) || t("地点待核实", "Location unconfirmed");
    const direct = row.place_id && ownsEntry(book.id, row.place_id, "location") ? href(row.place_id) : undefined;
    return { label: briefClue(label), href: direct ?? map, note: [method, status, conditions].filter(Boolean).join(" · "),
      related: direct ? related : undefined };
  });
  return [{ title: place ? t("此地物品", "Items here") : t("获取地点与线索", "Locations and clues"),
    rows, total: place ? data.article_total : data.total, all }];
}

export async function readGrace(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { api, detail, book, signal, page } = ctx;
  const group = await graceForPlace(api.mapPage!.bind(api), detail.entry, detail.build_id, signal);
  if (!group || !ctx.current()) return [];
  const query = new URLSearchParams({ grace_id: group.id });
  const all = { label: t("查看附近的全部物品", "All nearby items"), href: page("#/map?" + query) };
  query.set("group_by", "article");
  query.set("limit", "4");
  const result = await api.mapPage!("routes", query, signal);
  sameEdition(ctx, result);
  if (result.availability !== "available" || result.total !== group.total || result.article_total !== group.article_total) return [];
  const rows = result.items.map((item): ReverseRow => {
    const ref = item.grace_refs?.find(ref => ref.id === group.id && ref.entity_id === detail.entry.entity_id);
    if (!ref || !item.acquisition_id || !item.member_id || !ownsEntry(book.id, item.member_id, item.entity_type)) throw new Error();
    const near = Math.min(...ref.distances_m);
    return {
      label: displayEntryNames(item.name, item.name_en).primary,
      note: methodLabel(item.method) + t(` · 最近直线约 ${near} 米`, ` · Closest straight-line estimate ${near} m`),
      href: page(acquisitionHash(item.member_id, item.acquisition_id, result.build_id)),
    };
  });
  return [{ title: t("赐福附近的物品", "Items near this Site of Grace"), rows, total: result.article_total, all }];
}

export async function readProvider(ctx: ReverseContext, hasDrops: boolean): Promise<ReverseGroup[]> {
  const { api, detail, book, signal, href } = ctx;
  const seen = new Set<string>();
  const cursors = new Set<string>();
  async function load(cursor?: string, total?: number): Promise<ReverseGroup> {
    if (!ctx.current()) throw new Error();
    const data = await api.providedItems!(detail.entry.entity_id, detail.build_id, { limit: 4, cursor }, signal);
    sameEdition(ctx, data);
    if ((total != null && (data.total !== total || data.availability !== "available"))
      || (data.next_cursor && cursors.has(data.next_cursor))) throw new Error();
    const rows = data.items.map((item): ReverseRow => {
      if (!ownsEntry(book.id, item.entity_id, item.entity_type) || seen.has(item.entity_id)
        || item.acquisitions.some(record => !ownsEntry(book.id, record.member_id, item.entity_type)
          || !ownsEntry(book.id, record.source_member_id, detail.entry.entity_type))) throw new Error();
      const methods = new Set(item.acquisitions.map(record => methodLabel(record.method)));
      const first = item.acquisitions[0]!;
      const location = acquisitionLocationLabel({ ...first, region: null, region_zh: null });
      const conditions = item.acquisitions.some(record => record.has_conditions === true)
        ? t("有获取条件", "Requirements apply") : "";
      return {
        label: displayEntryNames(item.name, item.name_en).primary,
        href: ctx.page(acquisitionHash(first.member_id, first.acquisition_id, data.build_id)),
        note: [...methods, briefClue(location), conditions].filter(Boolean).join(" · "),
      };
    });
    if (data.availability !== "available" && rows.length) throw new Error();
    for (const item of data.items) seen.add(item.entity_id);
    if (data.next_cursor) cursors.add(data.next_cursor);
    return { title: t("可获得的物品", "Obtainable items"), rows, total: data.total,
      all: hasDrops ? { label: t("查看词条掉落记录", "View drop records"), href: href(detail.entry.entity_id, "section-drops") } : undefined,
      more: data.next_cursor ? () => load(data.next_cursor!, data.total) : undefined };
  }
  return [await load()];
}

function questCaveats(step: Pick<RewardStep, "script_verification_status" | "has_warning">) {
  const status = step.script_verification_status === "conflicted" ? t("资料有分歧", "Sources disagree")
    : step.script_verification_status === "partial" ? t("部分条件待核实", "Some conditions unverified")
      : step.script_verification_status === "unverified" ? t("触发条件待核实", "Triggers unverified") : "";
  return [status, step.has_warning ? t("有注意事项", "Check warnings") : ""];
}

export async function readEnchantableWeapons(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { api, detail, signal, href, page } = ctx;
  const id = detail.entry.entity_id;
  const data = await api.enchantableWeapons!(id, detail.build_id, { limit: 4 }, signal);
  sameEdition(ctx, data);
  if (data.availability !== "available") return [];
  const rows = data.items.map(item => {
    const affinity = item.affinities.includes("standard") ? "standard" : item.affinities[0];
    if (!affinity || !ownsEntry(ctx.book.id, item.member_id, "weapon")) throw new Error();
    const config = { id: item.member_id, affinity, level: data.upgrade_level };
    return {
      label: displayEntryNames(item.name, item.name_en).primary,
      href: page(weaponHref(config)),
      note: [configLabel(config), data.hand === "right" ? t("右手武器", "Right-hand weapon") : ""].filter(Boolean).join(" · "),
    };
  });
  return [{
    title: t("可附魔武器", "Enchantable weapons"), rows, total: data.total,
    all: { label: t("按质变和武器类型筛选", "Filter by affinity and weapon type"), href: href(id, "section-enchantable-weapons") },
  }];
}

export async function readQuestPlaces(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { api, detail, signal } = ctx;
  const data = await api.questPlaces!(detail.entry.entity_id, detail.build_id, signal);
  sameEdition(ctx, data);
  if (data.availability !== "available") return [];
  return questReferences(ctx, data.items, t("支线中提到此地", "Quest steps mentioning this place"));
}

function questReferences(ctx: ReverseContext, steps: (QuestPlaceStep | QuestItemMention)[], title: string): ReverseGroup[] {
  const { href } = ctx;
  const stages = new Map<string, ReverseRow>();
  const mentions = new Map<string, ReverseRow>();
  for (const step of steps) {
    const [actor, ...others] = step.characters;
    if (!actor || step.characters.some(person => !ownsEntry(ctx.book.id, person.member_id, "character"))) throw new Error();
    const rows = step.relation === "stage_location" ? stages : mentions;
    const name = displayEntryNames(actor.name, actor.name_en).primary;
    const index = t(`第 ${step.display_order} 步`, `Step ${step.display_order}`);
    const anchor = questStageAnchor(step.stage_id);
    rows.set(step.stage_id, {
      label: [name, index, localizedName(step.title_zh, step.title_en, "", "")].filter(Boolean).join(" · "),
      href: href(actor.member_id, anchor),
      note: [
        step.relation === "text_mention" ? step.mention_languages.map(lang => lang === "zh"
          ? t("中文正文", "Chinese text") : t("英文正文", "English text")).join(" / ") : "",
        ...questCaveats(step),
      ].filter(Boolean).join(" · "),
      related: others.map(person => ({
        label: displayEntryNames(person.name, person.name_en).primary, href: href(person.member_id, anchor),
      })),
    });
  }
  for (const key of stages.keys()) mentions.delete(key);
  return [
    { title: t("支线步骤地点", "Quest step locations"), rows: [...stages.values()] },
    { title, rows: [...mentions.values()] },
  ].filter(group => group.rows.length);
}

function questStep(ctx: ReverseContext, step: RewardStep): ReverseRow {
  const { book, href } = ctx;
  const prefix = step.quest_id + ":stage:";
  if (!ownsEntry(book.id, step.character_id, "character") || !ownsEntry(book.id, step.reward_id, ctx.detail.entry.entity_type)
    || !step.stage_id.startsWith(prefix) || step.branches.some(b => !b.stage_id.startsWith(prefix) || b.stage_id === step.stage_id)) {
    throw new Error();
  }
  const quest = displayEntryNames(step.quest_name, step.quest_name_en).primary;
  const character = displayEntryNames(step.character_name, step.character_name_en).primary;
  const title = localizedName(step.title_zh, step.title_en, "查看此步", "View step");
  const index = t(`第 ${step.display_order} 步`, `Step ${step.display_order}`);
  const related = step.branches.map(branch => ({
    label: [branch.kind === "exclusive" ? t("互斥选择", "Exclusive choice")
      : branch.kind === "failure" ? t("失败分支", "Failure branch") : t("可选分支", "Optional branch"),
    localizedName(branch.label_zh, branch.label_en, "", "")].filter(Boolean).join(" · "),
    href: href(step.character_id, questStageAnchor(branch.stage_id)),
  }));
  if (step.reward_id !== ctx.detail.entry.entity_id) {
    related.push({ label: t("奖励对应配置", "Awarded variant"), href: href(step.reward_id) });
  }
  return { label: [quest, index, title].join(" · "), href: href(step.character_id, questStageAnchor(step.stage_id)),
    note: [character, step.amount ? "× " + step.amount : "", ...questCaveats(step)].filter(Boolean).join(" · "), related };
}

export async function readQuests(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { api, detail, signal } = ctx;
  const data = await api.questRewards!(detail.entry.entity_id, detail.build_id, signal);
  sameEdition(ctx, data);
  const groups = questReferences(ctx, data.mentions, t("提到此物品的支线", "Quests mentioning this item"));
  if (data.availability === "available") {
    groups.unshift({ title: t("支线奖励来源", "Quest reward sources"), rows: data.items.map(step => questStep(ctx, step)) });
  }
  return groups;
}

export async function readCrafting(ctx: ReverseContext): Promise<ReverseGroup[]> {
  const { detail, api, signal, href, book } = ctx;
  const id = detail.entry.entity_id;
  const query = new URLSearchParams({ direction: "both", limit: "4" });
  const data = await api.crafting!<CraftingResponse>(id, query, signal);
  if (!ctx.current() || data.schema_version !== "crafting-links-v1" || data.profile !== detail.profile
    || data.entity_id !== id || data.build_id !== detail.build_id || data.direction !== "both" || data.status === "error") {
    throw new Error();
  }
  if (data.status !== "ok" || data.relationship_state !== "available") return [];
  const rows = data.links.map((link): ReverseRow => {
    const input = link.direction === "inputs";
    const other = input ? link.material_entity_id : link.product_entity_id;
    if (link.relation_type !== "crafts_into" || !["inputs", "outputs"].includes(link.direction)
      || (input ? link.product_entity_id : link.material_entity_id) !== id || other === id
      || link.source_entity_id !== link.material_entity_id || link.target_entity_id !== link.product_entity_id
      || !ownsEntry(book.id, other, "item") || !Number.isSafeInteger(link.quantity) || link.quantity < 1
      || !Number.isSafeInteger(link.output_quantity) || link.output_quantity < 1) throw new Error();
    const label = input ? localizedName(link.material_name_zh, link.material_name_en, "查看材料", "View material")
      : localizedName(link.product_name_zh, link.product_name_en, "查看产物", "View product");
    const kind = input ? t("所需材料", "Ingredient") : t("可制作产物", "Crafted item");
    const note = t(`${kind} · 消耗 ${link.quantity} 份，制得 ${link.output_quantity} 份`,
      `${kind} · Uses ${link.quantity}, yields ${link.output_quantity}`);
    const related = link.unlock_status === "mapped" && link.unlock_entity_id && ownsEntry(book.id, link.unlock_entity_id, "item")
      ? [{ label: t("解锁笔记", "Required cookbook"), href: href(link.unlock_entity_id) }] : undefined;
    return { label, href: href(other), note, related };
  });
  return [{ title: t("制作关系", "Crafting"), rows, total: data.total_links,
    all: { label: t("查看全部制作关系", "All crafting links"), href: href(id, "section-crafting") } }];
}

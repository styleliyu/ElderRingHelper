import type { DetailSourceReference, DetailStat, EntryDetailResponse } from "../api/types";
import { t } from "../i18n";
import { craftingEvidence, craftingExamples } from "./mechanic-crafting";
import { confirmsDescription, loadEvidence, loadExamples } from "./mechanic-load";
import { hasDetailContent, hasItemDescription } from "./registry";

const VERSION = "1.17.1";
const BUILD = "exe 2.7.1.0; Steam build 25080141";
const goods = /^er:goods:\d{1,10}$/;
const reward = /^er:(?:goods|weapon|gem|accessory):\d{1,10}$/;

// Match full sentences within the verified local description.
const descriptionCues = {
  hpInsteadOfFp: [15, 0x978037518114034cn],
  noFpCost: [14, 0x3e867e5223bfa3c7n],
  runeArcWithoutGreatRune: [26, 0x57f2fb0e4a01461fn],
  unrestoredGreatRune: [10, 0xe669ea9d07dcb457n],
} as const;

export interface Evidence {
  anchor: string;
  note: string;
  material?: string;
}

function overview(note: string): Evidence {
  return { anchor: "section-overview", note };
}

function parameter(ref: DetailSourceReference) {
  return ref?.source_id === "local_regulation" && ref.kind === "fact" && ref.game_version === BUILD
    && /^sha256:[a-f0-9]{64}$/.test(ref.revision ?? "");
}

function goodsOverview({ entry, sections }: EntryDetailResponse) {
  if (!goods.test(entry.entity_id) || entry.entity_type !== entry.detail_kind) return false;
  const section = sections.find(item => item.kind === "overview");
  return section?.context?.context === "shared" && section.context.game_version === BUILD
    && section.source_refs?.some(parameter) && hasDetailContent(section, entry, sections)
    && hasItemDescription(section, entry, sections);
}

function exchangeMaterial(refs: DetailSourceReference[], parts: unknown, raw = false): string | undefined {
  if (!Array.isArray(refs) || !refs.some(parameter) || !refs.some(ref => ref?.kind === "fact"
    && ref.source_id === "p10_archipelago_vanilla_tables" && ref.game_version == null && /^[a-f0-9]{40}$/.test(ref.revision ?? ""))
    || !Array.isArray(parts) || !parts.length || parts.length > 2) return;
  const material = parts.find(part => goods.test(part?.entity_id) && part.quantity === 1 && part.currency == null);
  if (!material || (raw && !/^EquipMtrlSetParam:\d+:1$/.test(material.evidence_id))) return;
  if (parts.length === 2) {
    const runes = parts.find(part => part?.currency === "runes" && part.entity_id == null);
    if (!runes || !Number.isSafeInteger(runes.quantity) || runes.quantity <= 0
      || (raw && !/^ShopLineupParam:\d+:value$/.test(runes.evidence_id))) return;
  }
  return material.entity_id;
}

function progression(detail: EntryDetailResponse): Evidence | undefined {
  const { entity_id: id, entity_type: type, subcategory: category } = detail.entry;
  const acquisition = detail.sections.find(item => item.kind === "acquisition");
  const records = acquisition?.data?.records;
  if (reward.test(id) && acquisition?.context?.context === "shared" && [VERSION, BUILD].includes(acquisition.context.game_version ?? "")
    && ["available", "partial"].includes(acquisition.availability) && Array.isArray(records)) {
    for (const record of records) {
      if (record?.acquisition_type !== "remembrance_exchange" || typeof record.acquisition_id !== "string"
        || (record.game_version != null && ![VERSION, BUILD].includes(record.game_version))) continue;
      const match = /^p10-shop:(\d{6}):(.+)$/.exec(record.acquisition_id);
      const slot = Number(match?.[1]);
      // The stock projection excludes test stock and the unresolved custom bundle.
      if (match?.[2] !== id || slot < 101898 || slot > 101948 || slot === 101932) continue;
      const material = exchangeMaterial(record.source_refs, record.requirements);
      if (material && material !== id) return {
        anchor: "section-acquisition", material,
        note: t("这条兑换记录需要追忆。额外费用见获取条件。",
          "This exchange requires a Remembrance. Check acquisition for any extra costs."),
      };
    }
  }
  if (!goodsOverview(detail)) return;
  if (type === "consumable" && category === "items.remembrances" && Array.isArray(detail.remembrance_rewards)
    && detail.remembrance_rewards.some(row => reward.test(row?.entity_id) && row.entity_id !== id
      && exchangeMaterial(row.source_refs, row.requirements, true) === id)) {
    return { ...overview(t("兑换记录将这份追忆列为材料。可对照兑换和复制规则。",
      "This Remembrance is an exchange material. See the exchange and duplication rules.")), material: id };
  }
  if (type === "material" && ["items.reinforcement.smithing", "items.reinforcement.somber"].includes(category)) {
    return overview(t("锻造材料。具体武器所需的种类与数量请查看强化条件。",
      "Smithing material. Check the weapon’s reinforcement requirements for the type and amount."));
  }
  if (type === "consumable" && category === "items.growth.rebirth") {
    return overview(t("重新诞生所用的材料。", "A material used for rebirth."));
  }
}

function summoning(detail: EntryDetailResponse) {
  const { entity_id: id, entity_type: type, subcategory: category } = detail.entry;
  if (!goodsOverview(detail)) return;
  if (type === "spirit_ash" && category === type) {
    if (confirmsDescription(detail, descriptionCues.hpInsteadOfFp)) {
      return overview(t("召唤这种灵魂会消耗血量，不扣专注值。", "Summoning this spirit costs HP instead of FP."));
    }
    if (confirmsDescription(detail, descriptionCues.noFpCost)) {
      return overview("召唤这种灵魂不消耗专注值。");
    }
    return overview(t("骨灰类物品。召唤前先确认所在区域允许召唤。", "Spirit Ash. Check that summoning is allowed in the area."));
  }
  if (type === "item" && category === "items.multiplayer" && id === "er:goods:8158") {
    return overview(t("召唤骨灰时使用的道具。", "The bell used to summon spirits."));
  }
  if (type === "material" && category === "items.reinforcement.glovewort") {
    if (confirmsDescription(detail, "能将有名字的骨灰强化")) {
      return overview(t("调灵时用来强化有名字的骨灰。", "Used to upgrade renowned Spirit Ashes."));
    }
    if (confirmsDescription(detail, "能将骨灰强化")) {
      return overview(t("调灵时用来强化普通骨灰。", "Used to upgrade standard Spirit Ashes."));
    }
    return overview(t("调灵用材料。不同骨灰需要的铃兰种类可能不同。",
      "Spirit tuning material. The required type of glovewort depends on the Spirit Ash."));
  }
}

function spiritBlessing(detail: EntryDetailResponse) {
  const { entity_id: id, entity_type: type, subcategory, is_dlc } = detail.entry;
  if (!goodsOverview(detail)) return;
  if (id === "er:goods:2010100" && is_dlc && type === "material") {
    return overview(t("提升灵灰庇佑的材料，仅在幽影之地生效。", "Raises the Revered Spirit Ash Blessing in the Realm of Shadow."));
  }
  if ((type === "spirit_ash" && subcategory === type)
    || (type === "item" && subcategory === "items.mounts.whistles" && id === "er:goods:130")) {
    return overview(t("在幽影之地，灵灰庇佑适用于召唤的灵魂与灵马。",
      "In the Realm of Shadow, the blessing applies to summoned spirits and the spectral steed."));
  }
}

function scadutree(detail: EntryDetailResponse) {
  const { entity_id: id, entity_type: type, subcategory, is_dlc } = detail.entry;
  if (id === "er:goods:2010000" && type === "material" && is_dlc && subcategory === "items.growth.shadow" && goodsOverview(detail)) {
    return overview(t("提升幽影树庇佑的材料，仅在幽影之地生效。", "Raises the Scadutree Blessing in the Realm of Shadow."));
  }
}

function physick(detail: EntryDetailResponse) {
  const { entity_id: id, entity_type: type, subcategory } = detail.entry;
  if (!goodsOverview(detail)) return;
  if (type === "item" && subcategory === "items.tears") {
    return overview(t("结晶露滴，可用于调配灵药。", "A Crystal Tear used to mix the Wondrous Physick."));
  }
  if ((id === "er:goods:250" && type === "consumable") || (id === "er:goods:251" && type === "item")) {
    if (confirmsDescription(detail, "目前里头空无一物")) return overview("空瓶可在赐福休息时补满，再选两块露滴调配。");
    return overview(t("调配灵药时使用的圣杯瓶。", "The flask used to mix the Wondrous Physick."));
  }
  if (subcategory === "items.consumables.healing" && ((type === "item" && /^er:goods:10[05]0$/.test(id))
    || (type === "consumable" && /^er:goods:10[05]1$/.test(id)))) {
    if (confirmsDescription(detail, "目前里头空无一物")) return overview("空瓶可在赐福休息时补充，也可重新分配红、蓝瓶的次数。");
    if (id === "er:goods:1001" && confirmsDescription(detail, "使用能恢复血量")) return overview("恢复血量。可在赐福增加红瓶的分配次数。");
    if (id === "er:goods:1051" && confirmsDescription(detail, "使用能恢复专注值")) return overview("恢复专注值。可在赐福增加蓝瓶的分配次数。");
    return overview(t("红露滴或蓝露滴圣杯瓶，参见圣杯瓶的分配规则。", "See the charge allocation rules for Crimson and Cerulean flasks."));
  }
}

function runes(detail: EntryDetailResponse) {
  const { entity_id: id, entity_type: type, subcategory } = detail.entry;
  if (!goodsOverview(detail)) return;
  if (type === "consumable" && subcategory === "items.runes" && id === "er:goods:190") {
    if (confirmsDescription(detail, descriptionCues.runeArcWithoutGreatRune)) {
      return overview(t("装备大卢恩后使用可激活恩惠。没有装备时，只会略微提高血量上限。",
        "Activates an equipped Great Rune. With none equipped it slightly raises maximum HP."));
    }
    return overview(t("用于启用已装备的大卢恩效果。", "Used to activate the effect of an equipped Great Rune."));
  }
  if (type === "item" && subcategory === "items.great_runes" && /^er:goods:(?:19[1-6]|814[89]|815[0-3])$/.test(id)) {
    if (confirmsDescription(detail, descriptionCues.unrestoredGreatRune)) {
      return overview(t("尚未复原。先按物品说明前往对应的神授塔。", "Restore its power at the Divine Tower mentioned in the description."));
    }
    if (confirmsDescription(detail, "透过恩惠的效力")) {
      return overview(t("在赐福装备，再使用卢恩弯弧激活恩惠。", "Equip at a Site of Grace, then use a Rune Arc to activate it."));
    }
    return overview(t("查看恢复力量、装备和使用卢恩弯弧的条件。",
      "See how to restore power, equip a Great Rune and use a Rune Arc."));
  }
}

const combatCharms = new Map([
  ["er:accessory:8040", "以双手共持武器时的攻击"], ["er:accessory:2130", "蓄力攻击"],
  ["er:accessory:2180", "跳跃攻击"], ["er:accessory:2200", "防御反击"],
]);

function guarding(detail: EntryDetailResponse, current?: DetailStat) {
  if (detail.entry.entity_type === "talisman") {
    const action = combatCharms.get(detail.entry.entity_id);
    if (action && loadEvidence(detail) && confirmsDescription(detail, "能强化" + action + "。")) {
      return overview("强化" + action + "。");
    }
    return;
  }
  if (detail.entry.entity_type !== "shield" || !loadEvidence(detail, current)) return;
  const stats = detail.sections.find(item => item.kind === "weapon")?.data?.stats;
  const stat: DetailStat | undefined = current ?? (Array.isArray(stats) ? stats[0] : undefined);
  const boost = stat?.guard_boost;
  if (typeof boost === "number" && Number.isFinite(boost) && boost > 0 && !stat?.not_applicable_fields?.includes("guard_boost")) {
    const shown = Number(boost.toFixed(5));
    return { anchor: "section-weapon", note: t(`盾牌参数列出防御强度 ${shown}，可对照防御与反击规则。`,
      `This shield has ${shown} Guard Boost. See the rules for guarding and guard counters.`) };
  }
}

export interface Mechanic {
  id: string;
  sources: string[];
  rules: number;
  examples: readonly string[];
  match: (detail: EntryDetailResponse, current?: DetailStat) => Evidence | undefined;
}

function tutorial(key: string, ids: string, rules: number, examples: number[], match: Mechanic["match"], dlc = false): Mechanic {
  return { id: "er:mechanic:vanilla-" + key, sources: ["vanilla:TutorialBody" + (dlc ? "_dlc01:" : ":") + ids],
    rules, examples: examples.map(id => "er:goods:" + id), match };
}

export const mechanics: Mechanic[] = [
  tutorial("remembrance-and-reinforcement", "402370,402380,402390,402400", 4, [2950, 2004700, 10100, 8185], progression),
  { ...tutorial("crafting-and-containers", "301560,301570,301580", 3, [], craftingEvidence), examples: craftingExamples },
  tutorial("spirit-summoning", "301550,302390,402330", 3, [207000, 233000, 8158, 10900, 10910], summoning),
  { id: "er:mechanic:vanilla-equip-load", sources: ["vanilla:MenuValueTableParam:50..53", "vanilla:GR_MenuText:10510..10516,30401"],
    rules: 2, examples: loadExamples, match: loadEvidence },
  { ...tutorial("two-hand-and-combat", "201100,301160,302400,302410,302490", 5, [], guarding),
    examples: ["er:weapon:3000000", "er:weapon:31000000", ...combatCharms.keys()] },
  tutorial("wondrous-physick", "301020,301590,402230,402360", 4, [250, 11000, 11010, 1001, 1051], physick),
  tutorial("great-runes", "302500,402350", 2, [190, 8148, 191], runes),
  tutorial("revered-spirit-ash", "302610,402610", 2, [2010100, 2200000, 130], spiritBlessing, true),
  tutorial("scadutree-blessing", "302600,402600", 2, [2010000], scadutree, true),
];

export function confirmsRule(detail: EntryDetailResponse, mechanic: Mechanic) {
  const [section, duplicate] = detail.sections.filter(item => item.kind === "mechanic");
  const data = section?.data;
  return !duplicate && detail.entry.entity_id === mechanic.id && detail.entry.entity_type === "mechanic" && detail.entry.detail_kind === "mechanic"
    && section?.availability === "available" && section.context?.game_version === VERSION && section.context.context === "shared"
    && data?.dataset_id === "eldenring" && data.mode === "standard"
    && data.evidence_level === (mechanic.match === loadEvidence ? "game_param" : "game_text")
    && mechanic.sources.every(id => section.source_refs?.some(ref => ref?.source_id === id && ref.kind === "fact"
      && ref.revision === VERSION && ref.game_version === VERSION))
    && Array.isArray(data.rules) && data.rules.length === mechanic.rules
    && data.rules.every(row => typeof row?.title === "string" && row.title.trim()
      && typeof row.description === "string" && row.description.trim());
}

import { GUIDE_TOPICS } from "./guide-topics";

export type Locale = "zh" | "en";

const LOCALE_STORAGE_KEY = "elden-rag:locale:v1";

let activeLocale: Locale = "zh";

export function detectInitialLocale(search = typeof window !== "undefined" ? window.location.search : ""): Locale {
  const param = new URLSearchParams(search).get("lang");
  if (param === "en" || param === "zh") return param;
  try {
    const stored = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    if (stored === "en" || stored === "zh") return stored;
  } catch {
    /* Ignore blocked storage. */
  }
  return "zh";
}

export function getLocale(): Locale {
  return activeLocale;
}

export function isEn(): boolean {
  return activeLocale === "en";
}

export function setLocale(locale: Locale, persist = true): void {
  activeLocale = locale;
  if (typeof document !== "undefined") {
    document.documentElement.lang = locale === "en" ? "en" : "zh-CN";
    document.documentElement.dataset.locale = locale;
  }
  if (persist) {
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
    } catch {
      /* Ignore blocked storage. */
    }
  }
}

export function t(zh: string, en: string): string {
  return activeLocale === "en" ? en : zh;
}

export function displayEntryNames(
  nameZh: string | null | undefined,
  nameEn: string | null | undefined,
): { primary: string; secondary: string | null } {
  const zh = nameZh?.trim() || "";
  const en = nameEn?.trim() || "";
  return {
    primary: t(zh || en || "未命名词条", en || zh || "Untitled Entry"),
    secondary: !isEn() && zh && en && en !== zh ? en : null,
  };
}

export function localizedName(
  nameZh: string | null | undefined,
  nameEn: string | null | undefined,
  fallbackZh: string,
  fallbackEn: string,
): string {
  const zh = nameZh?.trim() || "";
  const en = nameEn?.trim() || "";
  return t(zh || en || fallbackZh, en || zh || fallbackEn);
}

export function datasetDisplayLabel(datasetId: string, fallbackZh?: string, fallbackEn?: string): string {
  const fallback = isEn() ? fallbackEn : fallbackZh;
  if (fallback && (isEn() || /[\u3400-\u9fff]/u.test(fallback))) return fallback;
  if (datasetId === "eldenring") return t("游戏原版", "Base Game");
  if (datasetId === "convergence") return t("法魂 Mod", "Convergence Mod");
  if (datasetId === "the-hollow-throne") return t("重回巅峰 Mod", "The Hollow Throne Mod");
  return fallback || datasetId;
}

function bilingualLabels(pairs: Record<string, readonly [string, string]>) {
  const zh: Record<string, string> = {};
  const en: Record<string, string> = {};
  for (const [key, [chinese, english]] of Object.entries(pairs)) {
    zh[key] = chinese;
    en[key] = english;
  }
  return [zh, en] as const;
}

export const CATEGORY_LABELS_EN: Record<string, string> = {
  all: "All",
  classes: "Classes",
  weapons: "Weapons",
  armor: "Armor",
  talismans: "Talismans",
  arts: "Ashes & Skills",
  spells: "Spells",
  spirits: "Spirit Ashes",
  characters: "Characters",
  creatures: "Creatures & Bosses",
  locations: "Locations",
  items: "Items",
  mechanics: "Mechanics",
};

export const ENTITY_TYPES = [
  ["weapon", "武器"],
  ["ammo", "箭与弩箭"],
  ["shield", "盾牌"],
  ["armor", "防具"],
  ["talisman", "护符"],
  ["sorcery", "魔法"],
  ["incantation", "祷告"],
  ["character", "人物"],
  ["other_npc", "其他 NPC"],
  ["npc", "其他 NPC"],
  ["creature", "生物"],
  ["boss", "首领"],
  ["location", "地点"],
  ["material", "材料"],
  ["consumable", "消耗品"],
  ["item", "一般物品"],
  ["ash_of_war", "战灰"],
  ["spirit_ash", "骨灰"],
  ["skill", "战技"],
  ["class", "职业"],
  ["mechanic", "机制"],
] as const;

export const SEARCH_TYPE_LABELS_ZH: Record<string, string> = Object.fromEntries(ENTITY_TYPES);

export const ENTRY_TYPE_LABELS_ZH: Record<string, string> = {
  ...SEARCH_TYPE_LABELS_ZH,
  npc: "人物与生物", ammo: "弹药", spell: "法术", item: "物品",
};

export const ENTITY_TYPE_LABELS_EN: Record<string, string> = {
  other_npc: "Other NPC",
  npc: "Other NPC",
  weapon: "Weapon",
  ammo: "Ammo",
  shield: "Shield",
  armor: "Armor",
  talisman: "Talisman",
  sorcery: "Sorcery",
  incantation: "Incantation",
  spell: "Spell",
  character: "Character",
  creature: "Creature",
  boss: "Boss",
  material: "Material",
  consumable: "Consumable",
  item: "Item",
  location: "Location",
  ash_of_war: "Ash of War",
  spirit_ash: "Spirit Ash",
  skill: "Skill",
  class: "Class",
  mechanic: "Mechanic",
};

export const [WEAPON_TYPE_LABELS_ZH, WEAPON_TYPE_LABELS_EN] = bilingualLabels({
  1: ["短剑", "Dagger"],
  3: ["直剑", "Straight Sword"],
  5: ["大剑", "Greatsword"],
  7: ["特大剑", "Colossal Sword"],
  9: ["曲剑", "Curved Sword"],
  11: ["大曲剑", "Curved Greatsword"],
  13: ["刀", "Katana"],
  14: ["双头剑", "Twinblade"],
  15: ["刺剑", "Thrusting Sword"],
  16: ["重刺剑", "Heavy Thrusting Sword"],
  17: ["斧", "Axe"],
  19: ["大斧", "Greataxe"],
  21: ["锤", "Hammer"],
  23: ["大锤", "Great Hammer"],
  24: ["连枷", "Flail"],
  25: ["矛", "Spear"],
  28: ["大矛", "Great Spear"],
  29: ["戟", "Halberd"],
  31: ["镰刀", "Reaper"],
  33: ["徒手", "Unarmed"],
  35: ["拳头", "Fist"],
  37: ["钩爪", "Claw"],
  39: ["软鞭", "Whip"],
  41: ["特大武器", "Colossal Weapon"],
  50: ["小弓", "Light Bow"],
  51: ["长弓", "Bow"],
  53: ["大弓", "Greatbow"],
  55: ["弩", "Crossbow"],
  56: ["弩炮", "Ballista"],
  57: ["法杖", "Glintstone Staff"],
  59: ["双施法触媒", "Dual Catalyst"],
  61: ["圣印记", "Sacred Seal"],
  65: ["小盾", "Small Shield"],
  67: ["中盾", "Medium Shield"],
  69: ["大盾", "Greatshield"],
  81: ["箭", "Arrow"],
  83: ["大箭", "Greatarrow"],
  85: ["弩箭", "Bolt"],
  86: ["弩炮箭", "Greatbolt"],
  87: ["火把", "Torch"],
  88: ["格斗术", "Hand-to-Hand"],
  89: ["调香瓶", "Perfume Bottle"],
  90: ["突刺盾", "Thrusting Shield"],
  91: ["投掷剑", "Throwing Blade"],
  92: ["反手剑", "Backhand Blade"],
  93: ["轻大剑", "Light Greatsword"],
  94: ["大刀", "Great Katana"],
  95: ["兽爪", "Beast Claw"],
});

// Keep canonical attributes and aliases in their entry display order.
const MECHANIC_NAMES = {
  physical: ["物理", "Physical"],
  strike: ["打击", "Strike"],
  slash: ["斩击", "Slash"],
  pierce: ["突刺", "Pierce"],
  magic: ["魔力", "Magic"],
  fire: ["火", "Fire"],
  lightning: ["雷", "Lightning"],
  holy: ["圣", "Holy"],
  strength: ["力气", "Strength"],
  str: ["力气", "STR"],
  dexterity: ["灵巧", "Dexterity"],
  dex: ["灵巧", "DEX"],
  intelligence: ["智力", "Intelligence"],
  int: ["智力", "INT"],
  faith: ["信仰", "Faith"],
  fai: ["信仰", "FAI"],
  arcane: ["感应", "Arcane"],
  arc: ["感应", "ARC"],
  bleed: ["出血", "Bleed"],
  blood_loss: ["出血", "Blood Loss"],
  frost: ["冻伤", "Frostbite"],
  poison: ["中毒", "Poison"],
  scarlet_rot: ["猩红腐败", "Scarlet Rot"],
  rot: ["腐败", "Scarlet Rot"],
  sleep: ["催眠", "Sleep"],
  madness: ["发狂", "Madness"],
  death_blight: ["死亡咒死", "Death Blight"],
} as const;
export const [MECHANIC_LABELS_ZH, MECHANIC_LABELS_EN] = bilingualLabels(MECHANIC_NAMES);

// Order follows the numeric affinity IDs used by dataset comparisons.
export const AFFINITIES = [
  ["standard", "普通", "Standard"],
  ["heavy", "厚重", "Heavy"],
  ["keen", "锋利", "Keen"],
  ["quality", "优质", "Quality"],
  ["fire", "火焰", "Fire"],
  ["flame_art", "焰术", "Flame Art"],
  ["lightning", "雷电", "Lightning"],
  ["sacred", "神圣", "Sacred"],
  ["magic", "魔力", "Magic"],
  ["cold", "寒冷", "Cold"],
  ["poison", "毒", "Poison"],
  ["blood", "血", "Blood"],
  ["occult", "神秘", "Occult"],
] as const;

export const AFFINITY_LABELS_ZH: Record<string, string> = Object.fromEntries(
  AFFINITIES.map(([key, zh]) => [key, zh]),
);

export const AFFINITY_ZH_TO_EN: Record<string, string> = {
  ...Object.fromEntries(AFFINITIES.map(([, zh, en]) => [zh, en])),
  "辉石": "Glint",
  "龙人": "Dragonkin",
  "重力": "Gravity",
  "黄金": "Golden",
  "龙装": "Draconic",
  "野兽": "Bestial",
  "黑夜": "Night",
  "熔岩": "Lava",
  "癫狂": "Frenzy",
  "死亡": "Death",
  "狩猎神祇": "Godslayer",
  "冰霜": "Frost",
  "异端": "Aberrant",
  "血焰": "Bloodflame",
  "腐败": "Rotten",
  "风暴": "Storm",
  "密契": "Mystic",
};

export const AFFINITY_LABELS_EN: Record<string, string> = {
  ...Object.fromEntries(AFFINITIES.map(([key, , en]) => [key, en])),
  ...AFFINITY_ZH_TO_EN,
};

export function localizeAffinity(raw: string): string {
  const key = raw.replace(/^affinity:/, "").trim();
  return (isEn() ? AFFINITY_LABELS_EN : AFFINITY_LABELS_ZH)[key] ?? key;
}

export const FACET_LABELS_EN: Record<string, string> = {
  craftable: "Has a recipe", ingredient: "Used in crafting", needs_book: "Requires a cookbook", recipe_book: "Cookbooks",
  fixed_art: "Equipment with a fixed skill", default_art: "Equipment with a default skill",
  custom_art: "Equipment with a compatible Ash", bound_art: "Skills or Ashes with known equipment",
  ...Object.fromEntries(GUIDE_TOPICS.map(([id, , en]) => [id, en])),
  head: "Head",
  body: "Chest",
  arms: "Arms",
  legs: "Legs",
  ...ENTITY_TYPE_LABELS_EN,
  bleed: "Bleed",
  frost: "Frostbite",
  poison: "Poison",
  scarlet_rot: "Scarlet Rot",
  sleep: "Sleep",
  madness: "Madness",
  death_blight: "Death Blight",
  boss_reward: "Boss Reward",
  chest: "Chest",
  crafting: "Crafting",
  enemy_drop: "Enemy Drop",
  merchant: "Merchant",
  pickup: "Pickup",
  author_guide: "Author’s Guide",
  map_lot: "World Pickup",
  quest_reward: "Quest Reward",
  remembrance_exchange: "Remembrance",
  dragon_communion_exchange: "Dragon Communion",
  ash_duplication: "Ash Duplication",
  unknown: "Other",
};

// Some filter names differ from the terms on detailed stat cards.
const FILTER_NAMES_ZH: Record<string, string> = { strength: "力量", sleep: "睡眠", death_blight: "死亡" };

function statFilters(prefix: string, keys: (keyof typeof MECHANIC_NAMES)[], zhSuffix: string, enSuffix: string) {
  return Object.fromEntries(keys.map(key => {
    const [zh, en] = MECHANIC_NAMES[key];
    return [prefix + "." + key, [(FILTER_NAMES_ZH[key] ?? zh) + zhSuffix, en + enSuffix] as const];
  }));
}

export const [STAT_FILTER_LABELS_ZH, STAT_FILTER_LABELS_EN] = bilingualLabels({
  ...statFilters("requirements", ["strength", "dexterity", "intelligence", "faith", "arcane"], "需求", " Req"),
  weight: ["重量", "Weight"],
  fp_cost: ["专注值消耗", "FP Cost"],
  stamina_cost: ["精力消耗", "Stamina Cost"],
  ...statFilters("status_buildup", [
    "bleed", "frost", "poison", "scarlet_rot", "sleep", "madness", "death_blight",
  ], "累积", " Buildup"),
});

export const MOD_DIFF_BADGE_LABELS_EN: Record<string, string> = {
  added: "Mod Added",
  modified: "Mod Changed",
  unchanged: "Unchanged",
  partial: "Partial Diff",
};

export const DIFF_FIELD_LABELS_EN: Record<string, string> = {
  attackBasePhysics: "Base Physical Attack",
  attackBaseMagic: "Base Magic Attack",
  attackBaseFire: "Base Fire Attack",
  attackBaseThunder: "Base Lightning Attack",
  attackBaseDark: "Base Holy Attack",
  attackBaseStamina: "Stamina Damage",
  correctStrength: "Strength Scaling",
  correctAgility: "Dexterity Scaling",
  correctMagic: "Intelligence Scaling",
  correctFaith: "Faith Scaling",
  correctLuck: "Arcane Scaling",
  properStrength: "Strength Req",
  properAgility: "Dexterity Req",
  properMagic: "Intelligence Req",
  properFaith: "Faith Req",
  properLuck: "Arcane Req",
  weight: "Weight",
  throwAtkRate: "Critical",
  poise: "Poise",
  defensePhysics: "Physical Negation",
  defenseMagic: "Magic Negation",
  defenseFire: "Fire Negation",
  defenseThunder: "Lightning Negation",
  defenseDark: "Holy Negation",
  mpCost: "FP Cost",
  staminaCost: "Stamina Cost",
  slotLength: "Memory Slots",
  bleed: "Blood Loss Buildup",
  frost: "Frostbite Buildup",
  poison: "Poison Buildup",
  scarlet_rot: "Scarlet Rot Buildup",
  sleep: "Sleep Buildup",
  madness: "Madness Buildup",
  death_blight: "Death Blight Buildup",
  description: "Description",
  canMountWepTypes: "Compatible Weapon Types",
  configurableWepAttrs: "Configurable Affinities",
  consumeMP: "FP Cost",
  defaultWepAttr: "Default Affinity",
  isSpecialSwordArt: "Unique Skill Flag",
  maxNum: "Max Held",
  maxRepositoryNum: "Max Stored",
  name_en: "English Name",
  name_zh: "Chinese Name",
  refId: "Effect Param ID",
  swordArtsParamId: "Bound Skill ID",
};

export const [RELATION_LABELS_ZH, RELATION_LABELS_EN] = bilingualLabels({
  same_identity: ["同一身份", "Same Identity"],
  child_of: ["子女", "Child Of"],
  sibling_of: ["手足", "Sibling Of"],
  spouse_of: ["配偶", "Spouse Of"],
  consort_of: ["伴侣", "Consort Of"],
  friend_of: ["朋友", "Friend Of"],
  companion_of: ["同伴", "Companion Of"],
  serves: ["侍奉", "Serves"],
  hostile_to: ["敌对", "Hostile To"],
  allied_with: ["结盟", "Allied With"],
  family_of: ["亲属", "Family Of"],
  associated_with: ["相关", "Associated With"],
  mentor_of: ["指导", "Mentor Of"],
  quest_associated_with: ["支线关联", "Quest Associated"],
  key_event_co_participant: ["共同参与关键事件", "Shared Key Event"],
});

export const [ACQUISITION_LABELS_ZH, ACQUISITION_LABELS_EN] = bilingualLabels({
  boss_reward: ["首领奖励", "Boss Reward"],
  chest: ["宝箱", "Chest"],
  crafting: ["制作", "Crafting"],
  enemy_drop: ["敌人掉落", "Enemy Drop"],
  author_guide: ["作者说明", "Author’s Guide"],
  merchant: ["购买", "Merchant"],
  pickup: ["拾取", "Pickup"],
  map_lot: ["地图拾取", "World Pickup"],
  quest_reward: ["支线奖励", "Quest Reward"],
  remembrance_exchange: ["追忆兑换", "Remembrance Exchange"],
  dragon_communion_exchange: ["龙飨兑换", "Dragon Communion Exchange"],
  ash_duplication: ["战灰复制", "Ash of War Duplication"],
  unknown: ["其他获取方式", "Acquisition Clue"],
  starting_equipment: ["初始装备", "Starting Equipment"],
  starting: ["初始装备", "Starting Gear"],
  drop: ["敌人掉落", "Enemy Drop"],
  purchase: ["购买", "Purchase"],
  reward: ["奖励", "Reward"],
  quest: ["任务", "Quest"],
});

export const [SKILL_CLASSIFICATION_LABELS_ZH, SKILL_CLASSIFICATION_LABELS_EN] = bilingualLabels({
  dedicated: ["专属战技", "Unique Skill"],
  shared: ["通用战技", "Standard Skill"],
  unresolved: ["待确认", "Unconfirmed"],
});

export const [ENEMY_PHASE_LABELS_ZH, ENEMY_PHASE_LABELS_EN] = bilingualLabels({
  boss_phase_1: ["一阶段", "Phase 1"],
  boss_phase_2: ["二阶段", "Phase 2"],
  beast_clergyman: ["野兽祭司", "Beast Clergyman"],
  black_blade: ["黑剑玛利喀斯", "Maliketh, the Black Blade"],
  blade_of_miquella: ["一阶段 · 米凯拉的锋刃", "Phase 1 · Blade of Miquella"],
  goddess_of_rot: ["二阶段 · 腐败女神", "Phase 2 · Goddess of Rot"],
  first_elden_lord_phase_1: ["一阶段 · 葛孚雷", "Phase 1 · Godfrey"],
  hoarah_loux: ["二阶段 · 荷莱·露", "Phase 2 · Hoarah Loux"],
  first_elden_lord_phase_2: ["黄金幻影 · 葛孚雷", "Golden Shade · Godfrey"],
});

export const CLASS_GEAR_SLOT_LABELS_EN: Record<string, string> = {
  right_hand: "Right Hand",
  right_hand_2: "Right Hand 2",
  left_hand: "Left Hand",
  left_hand_2: "Left Hand 2",
  ammo: "Ammo",
  helm: "Helm",
  chest: "Chest",
  gauntlets: "Gauntlets",
  legs: "Legs",
  "右手武器": "Right Hand",
  "右手副武器": "Right Hand 2",
  "左手装备": "Left Hand",
  "左手副装备": "Left Hand 2",
  "箭矢": "Arrows",
  "弩箭": "Bolts",
  "头盔": "Helm",
  "铠甲": "Chest",
  "臂甲": "Gauntlets",
  "腿甲": "Legs",
  "初始法术": "Starting Spell",
  "携带道具": "Starting Item",
};

export const GEOGRAPHY_NOTES_EN: Record<string, string> = {
  "宝箱": "Chest",
  "宝箱；触发条件参见获取方式": "Chest. See acquisition details when available.",
  "场景宝物；触发条件参见获取方式": "Field treasure. See acquisition details when available.",
  "场景事件奖励；触发条件参见获取方式": "Event reward. See acquisition details when available.",
  "场景事件奖励，触发条件未确认。": "Event reward. Trigger conditions are unconfirmed.",
  "出现场所": "Encounter location",
};

export const SOURCE_GROUP_LABELS_EN: Record<string, string> = {
  "游戏文本": "In-Game Text",
  "物品说明": "Item Descriptions",
  "结构化数值": "Structured Stats",
  "攻略流程": "Quest & Guides",
  "其他": "Other",
  "未归属": "Unattributed",
};

export const FACTION_LABELS_EN: Record<string, string> = {
  academy: "Raya Lucaria Academy",
  albinauric: "Albinaurics",
  ancient_dragon: "Ancient Dragons",
  black_knife: "Black Knife Assassins",
  carian: "Carian Royal Family",
  death: "Those Who Live in Death",
  dragon_communion: "Dragon Communion",
  finger: "Two Fingers & Finger Maidens",
  fire_monks: "Fire Monks & Flame of Ruin",
  frenzy: "Frenzied Flame",
  godrick: "Stormveil / Godrick",
  golden_order: "Golden Order",
  haligtree: "Miquella's Haligtree",
  hornsent: "Hornsent",
  jarburg: "Jarburg",
  limgrave_successors: "Limgrave Heirs",
  messmer: "Messmer's Crusade",
  miquella: "Followers of Miquella",
  mohg: "Mohgwyn Dynasty",
  nomadic: "Nomadic Merchants",
  primeval: "Primeval Sorcerers",
  ranni: "Ranni's Faction",
  redmane: "Redmane Army",
  rot: "Scarlet Rot",
  roundtable: "Roundtable Hold",
  trina: "St. Trina's Followers",
  unaffiliated: "Unaffiliated",
  volcano: "Volcano Manor",
};

export const ITEM_CATEGORY_LABELS_EN: Record<string, string> = {
  "items.consumables": "Consumables",
  "items.consumables.healing": "Healing Items",
  "items.consumables.buffs": "Buffs & Tonics",
  "items.consumables.cures": "Status Cures",
  "items.consumables.throwing": "Throwables & Pots",
  "items.consumables.grease": "Weapon Greases",
  "items.consumables.perfume": "Perfumes",
  "items.reusable": "Reusable Items",
  "items.reusable.flasks": "Sacred & Physick Flasks",
  "items.reusable.observation": "Lanterns & Spyglasses",
  "items.reusable.special": "Special Reusable Tools",
  "items.reusable.transformation": "Transformations",
  "items.runes": "Golden Runes",
  "items.crafting": "Crafting Materials",
  "items.crafting.plants": "Plants & Mushrooms",
  "items.crafting.animals": "Fauna Materials",
  "items.crafting.minerals": "Minerals & Crystals",
  "items.reinforcement": "Upgrade Materials",
  "items.reinforcement.smithing": "Smithing Stones",
  "items.reinforcement.somber": "Somber Smithing Stones",
  "items.reinforcement.glovewort": "Glovewort",
  "items.growth": "Progression & Upgrades",
  "items.growth.flasks": "Golden Seeds & Sacred Tears",
  "items.growth.shadow": "Scadutree Fragments & Revered Spirit Ash",
  "items.growth.slots": "Memory Stones & Talisman Pouches",
  "items.growth.rebirth": "Respec Items",
  "items.tools": "Tools & Containers",
  "items.tools.crafting": "Crafting Kit",
  "items.tools.whetblades": "Whetblades",
  "items.tools.tailoring": "Tailoring Tools & Needles",
  "items.tools.pots": "Cracked & Ritual Pots",
  "items.tools.perfume": "Perfume Bottles",
  "items.tears": "Crystal Tears",
  "items.cookbooks": "Cookbooks",
  "items.spellbooks": "Prayerbooks & Scrolls",
  "items.maps": "Map Fragments",
  "items.documents": "Notes & Documents",
  "items.documents.letters": "Letters & Messages",
  "items.documents.intelligence": "Lore & Info Notes",
  "items.documents.clues": "Map Clues",
  "items.documents.paintings": "Paintings",
  "items.documents.instructions": "System & Guide Notes",
  "items.documents.classes": "Class Guides",
  "items.keys": "Key Items",
  "items.remembrances": "Remembrances",
  "items.great_runes": "Great Runes",
  "items.bell_bearings": "Bell Bearings",
  "items.gestures": "Gestures",
  "items.multiplayer": "Multiplayer Items",
  "items.mounts": "Torrent / Mounts",
  "items.mounts.whistles": "Steed Whistles",
  "items.mounts.variants": "Mount Skins",
  "items.mounts.food": "Rowa Raisins",
  "items.spell_runes": "Spell Runes",
  "items.relics": "Relics",
  "items.unresolved": "Uncategorized",
};

export const IMAGE_VARIANT_ZH_TO_EN: Record<string, string> = {
  "默认": "Default",
  "男款": "Body Type A",
  "女款": "Body Type B",
  "A 型": "Type A",
  "B 型": "Type B",
};

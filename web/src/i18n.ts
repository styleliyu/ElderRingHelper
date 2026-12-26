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
  if (activeLocale === "en") {
    if (en) return { primary: en, secondary: null };
    return { primary: zh || "Untitled Entry", secondary: null };
  }
  if (zh) return { primary: zh, secondary: en && en !== zh ? en : null };
  return { primary: en || "未命名词条", secondary: null };
}

export function localizedName(
  nameZh: string | null | undefined,
  nameEn: string | null | undefined,
  fallbackZh: string,
  fallbackEn: string,
): string {
  const zh = nameZh?.trim() || "";
  const en = nameEn?.trim() || "";
  if (activeLocale === "en") return en || zh || fallbackEn;
  return zh || en || fallbackZh;
}

export function datasetDisplayLabel(datasetId: string, fallbackZh?: string, fallbackEn?: string): string {
  if (activeLocale === "en") {
    if (fallbackEn) return fallbackEn;
    if (datasetId === "eldenring") return "Base Game";
    if (datasetId === "convergence") return "Convergence Mod";
    if (datasetId === "the-hollow-throne") return "The Hollow Throne Mod";
    return datasetId;
  }
  if (datasetId === "eldenring") {
    return fallbackZh && /[\u3400-\u9fff]/u.test(fallbackZh) ? fallbackZh : "游戏原版";
  }
  if (datasetId === "convergence") {
    return fallbackZh && /[\u3400-\u9fff]/u.test(fallbackZh) ? fallbackZh : "法魂 Mod";
  }
  if (datasetId === "the-hollow-throne") {
    return fallbackZh && /[\u3400-\u9fff]/u.test(fallbackZh) ? fallbackZh : "重回巅峰 Mod";
  }
  if (fallbackZh) return fallbackZh;
  return datasetId;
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

export const WEAPON_TYPE_LABELS_EN: Record<string, string> = {
  1: "Dagger",
  3: "Straight Sword",
  5: "Greatsword",
  7: "Colossal Sword",
  9: "Curved Sword",
  11: "Curved Greatsword",
  13: "Katana",
  14: "Twinblade",
  15: "Thrusting Sword",
  16: "Heavy Thrusting Sword",
  17: "Axe",
  19: "Greataxe",
  21: "Hammer",
  23: "Great Hammer",
  24: "Flail",
  25: "Spear",
  28: "Great Spear",
  29: "Halberd",
  31: "Reaper",
  33: "Unarmed",
  35: "Fist",
  37: "Claw",
  39: "Whip",
  41: "Colossal Weapon",
  50: "Light Bow",
  51: "Bow",
  53: "Greatbow",
  55: "Crossbow",
  56: "Ballista",
  57: "Glintstone Staff",
  59: "Dual Catalyst",
  61: "Sacred Seal",
  65: "Small Shield",
  67: "Medium Shield",
  69: "Greatshield",
  81: "Arrow",
  83: "Greatarrow",
  85: "Bolt",
  86: "Greatbolt",
  87: "Torch",
  88: "Hand-to-Hand",
  89: "Perfume Bottle",
  90: "Thrusting Shield",
  91: "Throwing Blade",
  92: "Backhand Blade",
  93: "Light Greatsword",
  94: "Great Katana",
  95: "Beast Claw",
};

export const MECHANIC_LABELS_EN: Record<string, string> = {
  physical: "Physical",
  magic: "Magic",
  fire: "Fire",
  lightning: "Lightning",
  holy: "Holy",
  strength: "Strength",
  dexterity: "Dexterity",
  intelligence: "Intelligence",
  faith: "Faith",
  arcane: "Arcane",
  str: "STR",
  dex: "DEX",
  int: "INT",
  fai: "FAI",
  arc: "ARC",
  bleed: "Bleed",
  blood_loss: "Blood Loss",
  frost: "Frostbite",
  poison: "Poison",
  rot: "Scarlet Rot",
  scarlet_rot: "Scarlet Rot",
  sleep: "Sleep",
  madness: "Madness",
  death_blight: "Death Blight",
  strike: "Strike",
  slash: "Slash",
  pierce: "Pierce",
};

export const AFFINITY_LABELS_EN: Record<string, string> = {
  standard: "Standard",
  heavy: "Heavy",
  keen: "Keen",
  quality: "Quality",
  fire: "Fire",
  flame_art: "Flame Art",
  lightning: "Lightning",
  sacred: "Sacred",
  magic: "Magic",
  cold: "Cold",
  poison: "Poison",
  blood: "Blood",
  occult: "Occult",
  // Convergence extended affinities (zh key -> English)
  "普通": "Standard",
  "厚重": "Heavy",
  "锋利": "Keen",
  "优质": "Quality",
  "火焰": "Fire",
  "焰术": "Flame Art",
  "雷电": "Lightning",
  "神圣": "Sacred",
  "魔力": "Magic",
  "寒冷": "Cold",
  "毒": "Poison",
  "血": "Blood",
  "神秘": "Occult",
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

export const AFFINITY_LABELS_ZH: Record<string, string> = {
  standard: "普通",
  heavy: "厚重",
  keen: "锋利",
  quality: "优质",
  fire: "火焰",
  flame_art: "焰术",
  lightning: "雷电",
  sacred: "神圣",
  magic: "魔力",
  cold: "寒冷",
  poison: "毒",
  blood: "血",
  occult: "神秘",
};

export function localizeAffinity(raw: string): string {
  const key = raw.replace(/^affinity:/, "").trim();
  if (activeLocale === "en") {
    return AFFINITY_LABELS_EN[key] ?? AFFINITY_ZH_TO_EN[key] ?? key;
  }
  return AFFINITY_LABELS_ZH[key] ?? key;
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

export const STAT_FILTER_LABELS_EN: Record<string, string> = {
  "requirements.strength": "Strength Req",
  "requirements.dexterity": "Dexterity Req",
  "requirements.intelligence": "Intelligence Req",
  "requirements.faith": "Faith Req",
  "requirements.arcane": "Arcane Req",
  weight: "Weight",
  fp_cost: "FP Cost",
  stamina_cost: "Stamina Cost",
  "status_buildup.bleed": "Bleed Buildup",
  "status_buildup.frost": "Frostbite Buildup",
  "status_buildup.poison": "Poison Buildup",
  "status_buildup.scarlet_rot": "Scarlet Rot Buildup",
  "status_buildup.sleep": "Sleep Buildup",
  "status_buildup.madness": "Madness Buildup",
  "status_buildup.death_blight": "Death Blight Buildup",
};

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

export const RELATION_LABELS_EN: Record<string, string> = {
  same_identity: "Same Identity",
  child_of: "Child Of",
  sibling_of: "Sibling Of",
  spouse_of: "Spouse Of",
  consort_of: "Consort Of",
  friend_of: "Friend Of",
  companion_of: "Companion Of",
  serves: "Serves",
  hostile_to: "Hostile To",
  allied_with: "Allied With",
  family_of: "Family Of",
  associated_with: "Associated With",
  mentor_of: "Mentor Of",
  quest_associated_with: "Quest Associated",
  key_event_co_participant: "Shared Key Event",
};

export const ACQUISITION_LABELS_EN: Record<string, string> = {
  pickup: "Pickup",
  author_guide: "Author’s Guide",
  map_lot: "World Pickup",
  chest: "Chest",
  merchant: "Merchant",
  enemy_drop: "Enemy Drop",
  boss_reward: "Boss Reward",
  remembrance_exchange: "Remembrance Exchange",
  dragon_communion_exchange: "Dragon Communion Exchange",
  ash_duplication: "Ash of War Duplication",
  quest_reward: "Quest Reward",
  crafting: "Crafting",
  starting_equipment: "Starting Equipment",
  unknown: "Acquisition Clue",
  drop: "Enemy Drop",
  purchase: "Purchase",
  reward: "Reward",
  quest: "Quest",
  starting: "Starting Gear",
};

export const QUEST_TRANSITION_LABELS_EN: Record<string, string> = {
  normal: "Next Step",
  optional: "Optional Branch",
  exclusive: "Exclusive Branch",
  failure: "Failure Branch",
  terminal: "Quest End",
};

export const SKILL_CLASSIFICATION_LABELS_EN: Record<string, string> = {
  dedicated: "Unique Skill",
  shared: "Standard Skill",
  unresolved: "Unconfirmed",
};

export const ENEMY_PHASE_LABELS_EN: Record<string, string> = {
  boss_phase_1: "Phase 1",
  boss_phase_2: "Phase 2",
  beast_clergyman: "Beast Clergyman",
  black_blade: "Maliketh, the Black Blade",
  blade_of_miquella: "Phase 1 · Blade of Miquella",
  goddess_of_rot: "Phase 2 · Goddess of Rot",
  first_elden_lord_phase_1: "Phase 1 · Godfrey",
  hoarah_loux: "Phase 2 · Hoarah Loux",
  first_elden_lord_phase_2: "Golden Shade · Godfrey",
};

export const CLASS_STAT_LABELS_EN: Record<string, string> = {
  vigor: "Vigor",
  mind: "Mind",
  endurance: "Endurance",
  strength: "Strength",
  dexterity: "Dexterity",
  intelligence: "Intelligence",
  faith: "Faith",
  arcane: "Arcane",
};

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

export const GEOGRAPHY_GROUP_LABELS_EN: Record<string, string> = {
  region: "Region",
  contains: "Sub-locations",
  item: "Items Found Here",
  location: "Related Locations",
  quest: "Related Questlines",
  enemy: "Enemies Here",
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

export const AFFINITY_ZH_TO_EN: Record<string, string> = {
  "普通": "Standard",
  "厚重": "Heavy",
  "锋利": "Keen",
  "优质": "Quality",
  "火焰": "Fire",
  "焰术": "Flame Art",
  "雷电": "Lightning",
  "神圣": "Sacred",
  "魔力": "Magic",
  "寒冷": "Cold",
  "毒": "Poison",
  "血": "Blood",
  "神秘": "Occult",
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

export const IMAGE_VARIANT_ZH_TO_EN: Record<string, string> = {
  "默认": "Default",
  "男款": "Body Type A",
  "女款": "Body Type B",
  "A 型": "Type A",
  "B 型": "Type B",
};

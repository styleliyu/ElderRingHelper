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
    if (en) return { primary: en, secondary: zh && zh !== en ? zh : null };
    return { primary: zh || "Untitled Entry", secondary: null };
  }
  if (zh) return { primary: zh, secondary: en && en !== zh ? en : null };
  return { primary: en || "未命名词条", secondary: null };
}

export function datasetDisplayLabel(datasetId: string, fallbackZh?: string): string {
  if (activeLocale === "en") {
    if (datasetId === "eldenring") return "Base Game";
    if (datasetId === "convergence") return "Convergence Mod";
    return datasetId;
  }
  if (fallbackZh) return fallbackZh;
  if (datasetId === "eldenring") return "游戏原版";
  if (datasetId === "convergence") return "法魂 Mod";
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
};

export const ENTITY_TYPE_LABELS_EN: Record<string, string> = {
  npc: "NPC / Creature",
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
};

export const FACET_LABELS_EN: Record<string, string> = {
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
  quest_reward: "Quest Reward",
  remembrance_exchange: "Remembrance",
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
};

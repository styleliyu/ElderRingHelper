import { enchantmentGroup } from "../api/enchantment-medium";
import type { DetailStat } from "../api/types";
import { workshopPicker } from "./workshop-picker";
import { displayEntryNames, isEn, t } from "../i18n";
import { fieldName } from "./matrix-table";

const casting = ["intelligence", "faith", "arcane"] as const;

interface SpellCost {
  requirements: Record<typeof casting[number], number>;
  fp: number;
  slots: number;
}

interface Coating {
  field: string | null;
  amount: number | null;
  seconds: number | null;
  effect: string | null;
}

export interface EffectLink {
  id: string;
  name: string;
  name_en: string | null;
  coating?: Coating | null;
  spell_cost?: SpellCost | null;
  spell_bonus?: {
    field: "magic" | "fire" | "holy" | "lightning" | "poison" | "frost";
    amount: number; attribute?: "intelligence" | "faith";
  } | null;
}

export function spellCost(item?: EffectLink) {
  if (!item) return;
  const group = enchantmentGroup(item.id);
  const cost = item.spell_cost;
  if ((group !== "sorcery" && group !== "incantation") || !cost?.requirements
      || !Number.isSafeInteger(cost.fp) || cost.fp < 0 || !Number.isSafeInteger(cost.slots) || cost.slots < 1
      || Object.keys(cost.requirements).length !== casting.length
      || !casting.every(key => Number.isSafeInteger(cost.requirements[key])
        && cost.requirements[key] >= 0 && cost.requirements[key] <= 99)) return;
  return cost;
}

const kinds = {
  grease: ["油脂", "Grease"], drawstring: ["附绳油脂", "Drawstring grease"],
  sorcery: ["右手魔法", "Right-hand sorceries"], incantation: ["右手祷告", "Right-hand incantations"],
} as const;

export function fixedBonus(item: EffectLink) {
  const group = enchantmentGroup(item.id);
  if (!item.coating || (group !== "grease" && group !== "drawstring")) return;
  const { field, amount } = item.coating;
  if (typeof field !== "string" || !amount || !Number.isSafeInteger(amount) || amount < 0) return;
  const key = ["magic", "fire", "lightning", "holy"].includes(field) ? "attack_power"
    : ["poison", "bleed", "sleep", "frost", "scarlet_rot"].includes(field) ? "status_buildup" : null;
  if (key) return { key, field, amount } as const;
}

function spellBuildup(item: EffectLink) {
  const bonus = item.spell_bonus;
  if (!bonus || bonus.attribute !== undefined || !Number.isSafeInteger(bonus.amount) || bonus.amount <= 0
    || !spellCost(item)) return;
  if ((item.id === "er:goods:4490" && bonus.field === "frost")
    || (item.id === "er:goods:7230" && bonus.field === "poison")) {
    return { key: "status_buildup", field: bonus.field, amount: bonus.amount } as const;
  }
}

// Start from the confirmed uncoated stat each time, never from a previous preview.
export function projectCoating(stat: DetailStat, item?: EffectLink, spellAttack?: number) {
  const bonus = item && (fixedBonus(item) ?? spellBuildup(item) ??
    (item.spell_bonus?.attribute && spellAttack && Number.isSafeInteger(spellAttack) && spellAttack > 0
      ? { key: "attack_power" as const, field: item.spell_bonus.field, amount: spellAttack } : undefined));
  if (!bonus || stat.game_version !== "1.17.1" || stat.context !== "shared") return;
  const { key, field, amount } = bonus;
  if (stat.not_applicable_fields?.some(name => name === key || name === key + "." + field)) return;
  const base = stat[key]?.[field];
  if (typeof base !== "number" || !Number.isFinite(base) || base < 0 || base > Number.MAX_SAFE_INTEGER - amount) return;
  const adjusted: DetailStat = { ...stat, [key]: { ...stat[key], [field]: base + amount } };
  return { adjusted, field };
}

export function coatingPicker(host: HTMLElement, links: EffectLink[], selected: string,
  choose: (item?: EffectLink) => void) {
  const choices = Object.entries(kinds).flatMap(([kind, title]) => links
    .filter(item => enchantmentGroup(item.id) === kind)
    .map((item, index) => {
      const buildup = spellBuildup(item);
      const fixed = buildup ?? fixedBonus(item);
      const time = item.coating?.seconds;
      const effect = item.coating?.effect;
      const cost = spellCost(item);
      const note = [
        fixed ? fieldName(fixed.field) + (buildup ? t("累积", " buildup") : "") + " +" + fixed.amount : "",
        !buildup && !isEn() && typeof effect === "string" ? effect : "",
        time && Number.isFinite(time) && time > 0 ? time + t(" 秒", " s") : "",
        ...(cost ? casting.filter(key => cost.requirements[key]).map(key => fieldName(key) + " " + cost.requirements[key]) : []),
        cost && cost.fp + " FP", cost && cost.slots + " 个记忆格",
        kind === "sorcery" ? "需魔法触媒" : kind === "incantation" ? "需祷告触媒" : "",
      ].filter(Boolean).join(" · ");
      return {
        item, id: item.id, title: displayEntryNames(item.name, item.name_en).primary,
        group: index ? "" : t(title[0], title[1]), note,
      };
    }));
  workshopPicker(host, "coating", t("附魔", "Enchantment"), t("不附魔", "None"), choices, selected,
    choice => choose(choice?.item));
}

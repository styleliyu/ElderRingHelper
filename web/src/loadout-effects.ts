import type { WearableItem } from "./api/wearable-effects";
import { element } from "./dom";
import { MECHANIC_LABELS_ZH } from "./i18n";
import { resistanceGroups } from "./loadout-source";
import "./loadout-effects.css";

export interface EffectEntry {
  id: string;
  name: string;
  item?: WearableItem;
  pending?: boolean;
}

type Mode = "shared" | "pve" | "pvp";
type EffectSource = Pick<WearableItem, "modifiers">;

export const wearableAttributes = [
  ["vigor", "生命力"], ["mind", "集中力"], ["endurance", "耐力"], ["strength", "力气"],
  ["dexterity", "灵巧"], ["intelligence", "智力"], ["faith", "信仰"], ["arcane", "感应"],
] as const;
export const resourceRates = [
  ["hp_rate", "血量上限"], ["fp_rate", "专注值上限"], ["stamina_rate", "精力上限"],
] as const;
export const wearableRates = [
  ...resourceRates, ["equip_load_rate", "负重上限"], ["poise_damage_rate", "受到的削韧伤害"],
] as const;
const damage = [
  ["physical", "普通物理"], ["strike", "打击"], ["slash", "斩击"], ["pierce", "突刺"],
  ["magic", "魔力"], ["fire", "火"], ["lightning", "雷"], ["holy", "圣"],
] as const;

export function variesByOpponent({ modifiers: m }: WearableItem) {
  return Object.keys({ ...m.damage_rates_pve, ...m.damage_rates_pvp }).some(key => m.damage_rates_pve[key] !== m.damage_rates_pvp[key])
    || m.traits.some(trait => trait.pvp != null && trait.value !== trait.pvp);
}

function signed(value: number) {
  return value === 0 ? "0" : (value > 0 ? "+" : "−") + Math.abs(value);
}

function percentage(rate: number | null | undefined) {
  if (rate == null || !Number.isFinite(rate) || rate < 0) return;
  const change = Number(((rate - 1) * 100).toFixed(3));
  return change ? signed(change) + "%" : undefined;
}

function byOpponent(pve: string | undefined, pvp: string | undefined, mode: Mode) {
  if (pve === pvp) return pve;
  if (mode === "pve") return pve && pve + "（对敌人）";
  if (mode === "pvp") return pvp && pvp + "（对玩家）";
  return [pve && "对敌人 " + pve, pvp && "对玩家 " + pvp].filter(Boolean).join("，");
}

function passiveValues(item: EffectSource, mode: Mode) {
  const values: { text: string; cost: boolean }[] = [];
  const m = item.modifiers;
  if (m.scope !== "passive" && m.scope !== "partial") return values;
  const points = new Map<number, string[]>();
  function add(name: string, n?: number) {
    if (!n || !Number.isSafeInteger(n)) return;
    const names = points.get(n) ?? [];
    names.push(name);
    points.set(n, names);
  }
  for (const [key, name] of wearableAttributes) add(name, m.attributes[key]);
  for (const [name, , [a, b]] of resistanceGroups) {
    if (!b || m.resistances[a] === m.resistances[b]) add(name, m.resistances[a]);
    else {
      add(MECHANIC_LABELS_ZH[a] + "抗性", m.resistances[a]);
      add(MECHANIC_LABELS_ZH[b] + "抗性", m.resistances[b]);
    }
  }
  for (const [n, names] of points) {
    values.push({ text: names.join("、") + (names.length > 1 ? " 各 " : " ") + signed(n), cost: n < 0 });
  }
  for (const [key, name] of wearableRates) {
    const rate = m[key];
    const amount = percentage(rate);
    if (rate != null && amount) values.push({ text: name + " " + amount, cost: key === "poise_damage_rate" ? rate > 1 : rate < 1 });
  }

  const groups = new Map<string, string[]>();
  for (const [key, label] of damage) {
    const pve = percentage(m.damage_rates_pve[key]), pvp = percentage(m.damage_rates_pvp[key]);
    const change = byOpponent(pve, pvp, mode);
    if (!change) continue;
    const names = groups.get(change) ?? [];
    names.push(label);
    groups.set(change, names);
  }
  for (const [change, names] of groups) {
    const allPhysical = damage.slice(0, 4).every(([, name]) => names.includes(name));
    const subject = names.length === damage.length ? "各类" :
      (allPhysical ? ["物理", ...names.slice(4)] : names).join("、");
    values.push({ text: "受到的" + subject + "伤害 " + change, cost: change.includes("+") });
  }
  return values;
}

export function wearableTraitValue(trait: WearableItem["modifiers"]["traits"][number], mode: Mode = "shared") {
  const { condition, label, cost, unit, value, pvp } = trait;
  const format = (n: number) => signed(n) + (unit === "percent" ? "%" : "");
  const amount = value == null || unit === "text" ? undefined
    : pvp == null ? format(value) : byOpponent(format(value), format(pvp), mode);
  const text = (condition ? condition + "，" : "") + label + (amount ? " " + amount : "");
  return { text, cost };
}

export function wearableValues(item: EffectSource, mode: Mode = "shared") {
  const values = passiveValues(item, mode);
  for (const trait of item.modifiers.traits ?? []) {
    const value = wearableTraitValue(trait, mode);
    if (!values.some(row => row.text === value.text)) values.push(value);
  }
  return values;
}

// Keep an entire effect sentence, including its trigger and any drawback. Never turn text into a modifier.
export function wearableExcerpt(item: WearableItem) {
  if (item.modifiers.traits?.length) return;
  const source = item.description?.trim().replaceAll("\r", "");
  if (!source) return;
  const split = source.indexOf("\n\n");
  const intro = item.entity_type === "talisman" && split > 0 && split <= 96
    ? source.slice(0, split).replaceAll("\n", "") : undefined;
  if (intro && item.modifiers.scope !== "partial") return intro;
  const body = source.slice(split < 0 ? 0 : split + 2).replaceAll("\n", "");
  const sentences = body.match(/[^。！？]+[。！？]/g)?.filter(sentence =>
    /能(?:大幅|些微|缓慢|借此)?(?:提升|降低|强化|减少|恢复|增加)|缓慢恢复周围|也会降低/.test(sentence));
  const text = sentences?.join("");
  return text && text.length <= 96 ? text : intro;
}

function effectRow(entry: EffectEntry, change: "换上" | "卸下" | "", mode: Mode) {
  const item = !entry.pending && entry.item?.entity_id === entry.id ? entry.item : undefined;
  const scope = item?.modifiers.scope;
  const hasTraits = !!item?.modifiers.traits?.length;
  if (scope === "none" && !hasTraits) return;
  const row = element("div");
  const name = element("dt");
  const info = element("dd");
  if (change) name.append(element("small", change === "换上" ? "is-new" : "muted", change));
  name.append(entry.name);
  row.append(name, info);
  if (!item) {
    info.append(element("span", "muted", entry.pending ? "读取中…" : "效果尚未确认"));
    return row;
  }
  for (const { text, cost } of wearableValues(item, mode)) info.append(element("span", cost ? "is-cost" : "", text));
  if (!hasTraits && scope !== "passive") {
    const quote = wearableExcerpt(item);
    const hint = scope === "partial" ? "其他效果未计入" : scope === "conditional" ? "触发条件见物品说明" : "效果尚未确认";
    const suffix = scope === "partial" ? "（仅列已知数值）" : "（未计入）";
    info.append(element("span", "muted", quote ? quote + suffix : hint));
  }
  return info.childElementCount ? row : undefined;
}

export function loadoutEffects() {
  const panel = element("details", "loadout-effects");
  const title = element("summary", undefined, "装备效果");
  const rows = element("dl");
  panel.hidden = true;
  panel.open = true;
  panel.append(title, rows);
  function update(current: readonly EffectEntry[], next?: readonly EffectEntry[], mode: Mode = "shared") {
    const before = new Set(current.map(entry => entry.id));
    const after = new Set(next?.map(entry => entry.id) ?? before);
    const fragment = document.createDocumentFragment();
    for (const entry of next ?? []) {
      if (before.has(entry.id)) continue;
      const row = effectRow(entry, "换上", mode);
      if (row) fragment.append(row);
    }
    for (const entry of current) {
      if (after.has(entry.id)) continue;
      const row = effectRow(entry, "卸下", mode);
      if (row) fragment.append(row);
    }
    for (const entry of current) {
      if (!after.has(entry.id)) continue;
      const row = effectRow(entry, "", mode);
      if (row) fragment.append(row);
    }
    rows.replaceChildren(fragment);
    panel.hidden = !rows.childElementCount;
  }
  return { panel, update };
}

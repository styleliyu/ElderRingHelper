import type { ApiClient } from "./api/client";
import type { DatasetChoice, EntryDetailResponse } from "./api/types";
import type { WearableItem, WearableModifiers } from "./api/wearable-effects";
import { comparisonBlocker } from "./compare-basis";
import type { CompareSlot } from "./compare-state";
import type { NumericRowSpec, TextRowSpec } from "./compare-table";
import { element, textLink } from "./dom";
import { wearableEquipment, wearablePermitted } from "./entry-detail/wearable";
import { displayEntryNames, isEn, t } from "./i18n";
import { wearableExcerpt, wearableValues } from "./loadout-effects";
import { validWearable } from "./loadout-gear";
import { entryHash, selectionHref } from "./router";
import "./compare-wearables.css";

type Pair<T> = [T, T];
type Mode = "shared" | "pve" | "pvp";
const owner = "eldenring";
const parts = { head: "头部", body: "身体", arms: "手部", legs: "腿部" };

export interface WearableComparison {
  numbers: NumericRowSpec[];
  text: TextRowSpec[];
  parts?: Pair<string>;
  note?: string;
  preview: boolean;
  selectMode?: (set: (mode: Mode) => void) => HTMLLabelElement;
  trial: (side: 0 | 1, name: string) => HTMLAnchorElement;
}

function splitModes({ modifiers: m }: WearableItem) {
  const keys = new Set([...Object.keys(m.damage_rates_pve), ...Object.keys(m.damage_rates_pvp)]);
  return [...keys].some(key => m.damage_rates_pve[key] !== m.damage_rates_pvp[key])
    || m.traits.some(trait => trait.pvp != null && trait.value !== trait.pvp);
}

function modeSelector(mode: Mode, set: (mode: Mode) => void) {
  const field = element("label", "field", "装备效果");
  const select = element("select");
  select.dataset.compareControl = "wearable-mode";
  for (const [key, name] of [["shared", "全部场景"], ["pve", "对敌人"], ["pvp", "对玩家"]] as const) {
    select.append(new Option(name, key, false, key === mode));
  }
  select.onchange = () => set(select.value === "pvp" ? "pvp" : select.value === "pve" ? "pve" : "shared");
  field.append(select);
  return field;
}

// Compare only two recorded changes to the same stat. Leave everything else,
// including conditional effects and costs, to the shared loadout formatter.
function commonBonuses(a: WearableModifiers, b: WearableModifiers, mode: Mode) {
  const rows: NumericRowSpec[] = [];
  if (![a, b].every(m => m.scope === "partial" || m.scope === "passive")) return rows;
  function bonus(label: string, x: number, y: number, lower = false, unit = "") {
    const bad = lower ? x > 0 || y > 0 : x < 0 || y < 0;
    const good = lower ? x < 0 || y < 0 : x > 0 || y > 0;
    rows.push({
      label, keywords: label + (bad ? " 代价" : "") + (good ? " 加成" : ""), unit, signed: true,
      left: x, right: y, polarity: lower ? "lower" : "higher",
    });
  }
  for (const [key, label] of [
    ["hp_rate", "血量上限"], ["fp_rate", "专注值上限"], ["stamina_rate", "精力上限"],
    ["equip_load_rate", "负重上限"], ["poise_damage_rate", "受到的削韧伤害"],
  ] as const) {
    const x = a[key], y = b[key];
    if (x == null || y == null || (x === 1 && y === 1)) continue;
    bonus(label, (x - 1) * 100, (y - 1) * 100, key === "poise_damage_rate", "%");
    a[key] = b[key] = null;
  }
  for (const [key, label] of [
    ["strength", "力气"], ["dexterity", "灵巧"], ["intelligence", "智力"], ["faith", "信仰"],
    ["arcane", "感应"], ["vigor", "生命力"], ["mind", "集中力"], ["endurance", "耐力"],
  ] as const) {
    const x = a.attributes[key], y = b.attributes[key];
    if (x == null || y == null || (!x && !y)) continue;
    bonus(label + "变化", x, y);
    delete a.attributes[key];
    delete b.attributes[key];
  }
  for (const [label, keys] of [
    ["免疫力", ["poison", "scarlet_rot"]], ["健壮度", ["bleed", "frost"]],
    ["理智度", ["sleep", "madness"]], ["抗死度", ["death_blight"]],
  ] as const) {
    const x = a.resistances[keys[0]], y = b.resistances[keys[0]];
    if (x == null || y == null || keys.some(k => x !== a.resistances[k] || y !== b.resistances[k])) continue;
    bonus(label + "加成", x, y);
    for (const key of keys) {
      delete a.resistances[key];
      delete b.resistances[key];
    }
  }
  for (const [keys, label] of [
    [["physical", "strike", "slash", "pierce"], "物理"], [["magic"], "魔力"],
    [["fire"], "火"], [["lightning"], "雷"], [["holy"], "圣"],
  ] as const) {
    const same = (values: WearableModifiers["damage_rates_pve"]) =>
      keys.every(key => values[key] === values[keys[0]]) ? values[keys[0]] : undefined;
    const [x, y] = [same(a.damage_rates_pve), same(b.damage_rates_pve)];
    const [u, v] = [same(a.damage_rates_pvp), same(b.damage_rates_pvp)];
    if ((mode !== "pvp" && (x == null || y == null)) || (mode !== "pve" && (u == null || v == null))) continue;
    const subject = "受到的" + label + "伤害";
    const both = mode === "shared" && x === u && y === v;
    if (mode !== "pvp" && x != null && y != null && (x !== 1 || y !== 1)) {
      bonus(subject + (both ? "" : " · 对敌人"), (x - 1) * 100, (y - 1) * 100, true, "%");
    }
    if (mode !== "pve" && !both && u != null && v != null && (u !== 1 || v !== 1)) {
      bonus(subject + " · 对玩家", (u - 1) * 100, (v - 1) * 100, true, "%");
    }
    for (const key of keys) {
      for (const m of [a, b]) {
        delete m.damage_rates_pve[key];
        delete m.damage_rates_pvp[key];
      }
    }
  }
  return rows;
}

function copyModifiers({ modifiers: m }: WearableItem): WearableModifiers {
  return { ...m, attributes: { ...m.attributes }, resistances: { ...m.resistances }, damage_rates_pve: { ...m.damage_rates_pve },
    damage_rates_pvp: { ...m.damage_rates_pvp } };
}

function effects(item: WearableItem, m: WearableModifiers, mode: Mode, detail: EntryDetailResponse) {
  const values = wearableValues({ modifiers: m }, mode);
  const rows = (cost: boolean) => values.filter(row => row.cost === cost).map(row => row.text).join("\n");
  const excerpt = !isEn() && ["conditional", "partial", "unverified"].includes(m.scope)
    ? wearableExcerpt(item) : undefined;
  const original = detail.entry.description?.replace(/[\r\n]/g, "");
  return { gain: rows(false), cost: rows(true), extra: excerpt && original?.includes(excerpt) ? excerpt : "" };
}

function presentation(items: Pair<WearableItem>, details: Pair<EntryDetailResponse>, mode: Mode,
  selected: string[]): WearableComparison {
  const [left, right] = items;
  const a = copyModifiers(left), b = copyModifiers(right);
  const numbers = commonBonuses(a, b, mode);
  const text: TextRowSpec[] = [];
  const row = (label: string, aliases: string, x: string, y: string) => {
    if (x || y) text.push({ label, keywords: [label, aliases, x, y].join(" "), left: x, right: y });
  };
  const l = effects(left, a, mode, details[0]), r = effects(right, b, mode, details[1]);
  const armor = left.entity_type === "armor";
  const conflict = !armor && left.entity_id !== right.entity_id && !!left.conflict_group
    && left.conflict_group === right.conflict_group;
  const preview = [l, r].every(effect => !!(numbers.length || effect.gain || effect.cost || effect.extra));
  row("额外效果", "加成 触发 条件", l.gain, r.gain);
  row("代价", "负面 消耗", l.cost, r.cost);
  row("效果说明", "条件 触发", l.extra, r.extra);
  if (!armor) {
    const others = (item: WearableItem) => item.conflicts
      .filter(other => !conflict || !items.some(i => i.entity_id === other.entity_id))
      .map(other => textLink(selectionHref(owner, selected, entryHash(other.entity_id)),
        displayEntryNames(other.name, other.name_en).primary));
    const links: Pair<HTMLAnchorElement[]> = [others(left), others(right)];
    const [x, y] = links.map(list => list.map(link => link.textContent).join("、"));
    if (x || y) text.push({ label: conflict ? "也不可同戴" : "不可同戴",
      keywords: ["不可同戴", "互斥", "冲突", x, y].join(" "), left: x ?? "", right: y ?? "", links });
  }
  return {
    numbers, text, preview,
    selectMode: mode !== "shared" || items.some(splitModes) ? set => modeSelector(mode, set) : undefined,
    parts: left.armor_slot && right.armor_slot ? [parts[left.armor_slot], parts[right.armor_slot]] : undefined,
    note: conflict ? "这两枚护符不能同时佩戴。" : undefined,
    trial(side, name) {
      const params = new URLSearchParams({ try: items[side].entity_id, edition: details[side].build_id });
      if (mode !== "shared") params.set("mode", mode);
      const label = armor ? t("试穿", "Try on") : t("试配", "Try on");
      const link = textLink(selectionHref(owner, selected, "#/saved?" + params), label, "text-link comparison-trial");
      link.setAttribute("aria-label", label + " · " + name);
      return link;
    },
  };
}

export function wearableComparison() {
  let current: {
    controller: AbortController;
    details: Pair<EntryDetailResponse>;
    items?: ReadonlyMap<string, WearableItem>;
    pending: boolean;
  } | undefined;

  function reset() {
    current?.controller.abort();
    current = undefined;
  }

  function read(api: ApiClient, book: DatasetChoice | undefined, selected: string[],
    slots: Pair<CompareSlot>, details: Pair<EntryDetailResponse>, redraw: () => void) {
    const kind = details[0].entry.entity_type;
    if ((kind !== "armor" && kind !== "talisman") || !selected.includes(owner) || !wearablePermitted(book)
      || api.datasetId !== owner || comparisonBlocker(kind, slots, details)
      || slots.some((slot, index) => slot.dataset !== owner || slot.id !== details[index]!.entry.entity_id
        || slot.setup || slot.phase != null || slot.upgrade != null || slot.affinity)) return;
    const local = api.localReader?.();
    const [l, r] = details.map(wearableEquipment);
    if (!l || !r || l.kind !== r.kind || local?.datasetId !== owner || !local.wearableEffects
      || (kind === "armor" && (!l.slot || !r.slot))) return;
    if (!current || !details.every(detail => current!.details.includes(detail))) {
      reset();
      const controller = new AbortController();
      current = { controller, details, pending: true };
      const ids = [...new Set(slots.map(slot => slot.id))];
      void local.wearableEffects(ids, details[0].build_id, controller.signal).catch(() => undefined).then(items => {
        if (controller.signal.aborted || current?.controller !== controller) return;
        current.pending = false;
        if (wearablePermitted(book) && api.datasetId === owner && local.datasetId === owner) current.items = items;
        redraw();
      });
    }
    if (current.pending) return "pending" as const;
    const checked = (side: 0 | 1, gear: typeof l) => {
      const id = slots[side].id;
      const item = current?.items?.get(id);
      if (gear && item?.entity_id === id && item.entity_type === kind
        && validWearable(item, gear.stat, gear.slot)
        && (gear.legacy || gear.confirmed.some(ref => ref.revision === item.source_revision))) return item;
    };
    const left = checked(0, l), right = checked(1, r);
    if (!left || !right || left.source_revision !== right.source_revision) return;
    const mode = slots[0].context ?? slots[1].context ?? "shared";
    return presentation([left, right], details, mode, selected);
  }
  return { read, reset };
}
